import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.fw_study_1b.compare.core import direction, folded_edges, folded_loads, reserve_value
from tools.fw_study_1b.compare.reduce import demand_for, event_comparisons, matched_interpolation, stability_matrix
from tools.fw_study_1b.measurements.reduce import interpolate_observation, inverse_angle
from tools.fw_study_1b.measurements.rpi import interval_field, model_angle, score_interval


class CommonLoadTests(unittest.TestCase):
    def test_folded_strip_crosses_centerline_and_regional_edges(self):
        edges=folded_edges(1.,(.3,.85))
        native=[{"y_lo_m":-1.,"y_hi_m":.1,"lift_n":1.1},
                {"y_lo_m":.1,"y_hi_m":1.,"lift_n":.9}]
        values,loads=folded_loads(native,edges,2.,(.3,.85))
        self.assertTrue(values["span_loads_supported"])
        self.assertAlmostEqual(sum(loads),2.)
        self.assertAlmostEqual(values["outer_lift_share"],.4)
        self.assertAlmostEqual(values["elevon_lift_share"],.55)

    def test_positive_native_force_signs_are_not_enforced(self):
        edges=folded_edges(1.,(.3,.85))
        rows=[{"y_lo_m":-1.,"y_hi_m":0.,"lift_n":-1.},
              {"y_lo_m":0.,"y_hi_m":1.,"lift_n":2.}]
        valid,folded=folded_loads(rows,edges,1.,(.3,.85))
        self.assertTrue(valid["span_loads_supported"])
        self.assertAlmostEqual(sum(folded),1.)
        invalid,_=folded_loads(rows,edges,2.,(.3,.85))
        self.assertFalse(invalid["span_loads_supported"])

    def test_ratio_needs_matching_supported_peak_and_coefficients(self):
        case={"cl_local":.9,"cl_peak":1.,"peak_supported":True,"operating_confidence":.5,
              "peak_confidence":.5,"cl_convention":"streamwise"}
        self.assertAlmostEqual(reserve_value(case),.9)
        self.assertIsNone(reserve_value(dict(case,peak_supported=False)))
        self.assertIsNone(reserve_value(dict(case,peak_confidence=.49)))
        self.assertIsNone(reserve_value(dict(case,cl_convention="")))

    def test_falling_nonlinear_response_cannot_recover_reserve(self):
        edges=folded_edges(1.,(.3,.85))
        common={"lift_n":1.,"cl_local":.8,"cl_peak":1.,"peak_supported":True,
                "cl_convention":"crossflow","angle_margin_deg":-.1}
        rows=[dict(common,y_lo_m=-1.,y_hi_m=0.),dict(common,y_lo_m=0.,y_hi_m=1.)]
        state,_=folded_loads(rows,edges,2.,(.3,.85))
        self.assertAlmostEqual(state["whole_max_u"],.8)
        self.assertIsNone(state["whole_reserve"])


class MatchTests(unittest.TestCase):
    def test_gap_breaks_connected_branch(self):
        def trial(alpha,cl,eligible=True):
            return dict(alpha_deg=alpha,cl=cl,load_branch_supported=eligible,sweep_order=alpha,span_loads_supported=True)
        rows=[trial(0.,.02),trial(1.,.04),trial(2.,.07,False),trial(3.,.10),trial(4.,.12)]
        self.assertIsNone(matched_interpolation(rows,.11))
        self.assertIsNone(matched_interpolation(rows,.06))
        low,high,f=matched_interpolation(rows,.03)
        self.assertAlmostEqual(f,.5)
        self.assertEqual((low["alpha_deg"],high["alpha_deg"]),(0.,1.))

    def test_direct_weight_uses_recomputed_force_residual(self):
        state=dict(method="B",variant="base",scope="common",configuration="B-primary",resolution="primary",
                   branch="independent",speed_ms=8.,demand_target="weight",demand_residual_n=0.,lift_n=8.9,
                   direct_match_permitted=True,span_loads_supported=True,failure_reason="")
        match,reference=demand_for([state],"weight",9.,.25,1.2)
        self.assertFalse(match["numerical_match"])
        self.assertIsNone(reference)
        self.assertEqual(match["failure_reason"],"direct_load_residual_disagrees_with_audited_demand")

    def test_unqualified_first_passage_stays_visible_and_cannot_anchor_speed(self):
        event=dict(method="C",variant="base",speed_ms=11.5,event_supported=True,
                   whole_wing_event_supported=False,event_alpha_deg=7.,event_alpha_bracket_deg=[6.9,7.1],
                   event_y_m=.3,event_lift_n=9.2,reason="unresolved_rival_strip")
        with TemporaryDirectory() as directory:
            path=Path(directory)/"events.json"
            path.write_text(json.dumps([event]),encoding="utf-8")
            first,speed=event_comparisons([path],.5)
        self.assertEqual((first["event_alpha_lo_deg"],first["event_alpha_hi_deg"]),(6.9,7.1))
        self.assertEqual(first["event_eta"],.6)
        self.assertFalse(first["qualified_match"])
        self.assertFalse(speed["qualified_match"])
        self.assertEqual(speed["failure_reason"],"no_supported_high_speed_anchor")

    def test_fixed_band_and_consistent_settings(self):
        self.assertEqual(direction(.02,.03,.02),"inconclusive")
        self.assertEqual(direction(-.02,.02,.02),"tie")
        self.assertEqual(direction(-.05,-.03,.02),"decrease")
        common=dict(method="B",variant="sweep_fwd",speed_ms=8,target="cl_0.05",quantity="outer_lift_share",
                    configuration="base",branch="independent",meaningful_band=.02,
                    numerical_pair=True,qualified_pair=True)
        rows=[dict(common,resolution="primary",delta=-.031,pair_direction="decrease"),
              dict(common,resolution="secondary",delta=.032,pair_direction="increase")]
        combined,=stability_matrix(rows)
        self.assertEqual(combined["sign_stability"],"reversal")

    def test_observed_and_inverse_interpolations_do_not_bridge_gaps(self):
        self.assertEqual(interpolate_observation([(0.,0.,1),(4.,.4,2)],2.),(None,()))
        self.assertIsNone(inverse_angle([(0.,.1,True),(2.,.3,False),(4.,.6,True)],.5))
        self.assertAlmostEqual(inverse_angle([(0.,.1,True),(2.,.3,True),(4.,.5,True)],.4),3.)

    def test_rpi_censoring_and_signed_interval_distance(self):
        self.assertIsNone(score_interval(None,14.,12.))
        self.assertEqual(score_interval(14.,16.,15.),0.)
        self.assertEqual(score_interval(14.,16.,19.),3.)
        self.assertEqual(interval_field("[14, 16]"),(14.,16.))
        self.assertEqual(model_angle({"alpha_interval_deg":[14.,16.]}),15.)
