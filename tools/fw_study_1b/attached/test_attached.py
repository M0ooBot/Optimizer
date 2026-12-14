"""Small regression checks for the independent attached-demand reduction."""

import unittest

import aerosandbox as asb
import numpy as np

from tools.fw_study_1b.attached.events import branch_refusal, first_event_brackets, load_bracket, speed_brackets
from tools.fw_study_1b.attached.polars import ALPHAS, Fits, positive_branch_path, sampled_peak
from tools.fw_study_1b.attached.run import hi_supported
from tools.fw_study_1b.attached.source_sensitivity import xfoil_peak


def state(alpha, force, margins, *, passes=True, operating=True):
    return dict(
        case=dict(alpha_deg=float(alpha), lift_n=force, numerical_state_valid=force is not None,
                  attached_domain_supported=passes, all_strip_peaks_supported=passes,
                  record_id=f"test-{alpha}"),
        strips=[dict(y_m=.1*(i+1), operating_polar_supported=operating,
                     peak_supported=True, cl_margin=margin) for i, margin in enumerate(margins)],
    )


class AttachedTest(unittest.TestCase):
    def test_peak_ties_and_confidence(self):
        angles = np.arange(6.)
        lift = np.array([.5, .9, .8, .7, .9, .5])
        points = np.column_stack((lift, np.full_like(lift, .9)))
        self.assertEqual(sampled_peak(angles, points)[1], "ambiguous_peak")
        self.assertEqual(xfoil_peak(angles, lift)[1], "ambiguous_sampled_peak")
        points[4, 0] = .6
        points[2, 1] = .49
        self.assertEqual(sampled_peak(angles, points)[1], "peak_or_flank_confidence")
        points[2, 1] = .5
        self.assertEqual(sampled_peak(angles, points), (1, "ok"))
        points[2, 0] = np.nan
        self.assertEqual(sampled_peak(angles, points)[1], "missing_peak_flank")

    def test_operating_branch_gap(self):
        conf = np.ones_like(ALPHAS)
        peak_index = int(np.searchsorted(ALPHAS, 14.))
        conf[np.searchsorted(ALPHAS, 7.)] = .49
        self.assertEqual(positive_branch_path(5., conf, peak_index), "low_confidence_on_branch")
        self.assertEqual(positive_branch_path(33., conf, peak_index), "angle_outside_grid")

    def test_algebraic_load_across_gap(self):
        low = state(0, 0., [1.])
        missing = state(1, None, [], passes=False)
        later = state(2, 2., [.7])
        high = state(3, 3., [.4])
        self.assertIsNone(load_bracket([low, missing, later], 1.5))
        self.assertEqual(load_bracket([low, missing, later, high], 2.5), (later, high))
        self.assertEqual(branch_refusal([low, missing, later, high], 3.),
                         (1., "unavailable numerical state"))
        self.assertEqual(branch_refusal([low, later, state(3, 1.5, [.4])], 3.),
                         (3., "nonincreasing direct lift"))

    def test_rank_actual_same_strip_passages(self):
        first = state(2, 3., [.2, .05, .4])
        second = state(3, 4., [-.01, -.05, .2])
        candidates = first_event_brackets([first, second])
        self.assertEqual([row["strip"] for row in candidates], [1, 0])
        self.assertAlmostEqual(candidates[0]["interpolated_incidence_deg"], 2.5)
        second["strips"][-1]["operating_polar_supported"] = False
        self.assertFalse(hi_supported(second, {0, 1}))
        self.assertTrue(hi_supported(second, {0, 1, 2}))

    def test_speed_bracket_retains_unsupported_anchor(self):
        values = [dict(speed_ms=8., event_lift_n=6., whole_wing_supported=True),
                  dict(speed_ms=9., event_lift_n=10., whole_wing_supported=True),
                  dict(speed_ms=10.)]
        self.assertTrue(speed_brackets(values, 9.)[0]["supported"])
        self.assertFalse(speed_brackets(values, 9.)[0]["connected_from_highest_speed"])

    def test_vectorized_neuralfoil_matches_scalar(self):
        foil = asb.Airfoil("naca0012").to_kulfan_airfoil(n_weights_per_side=8)
        alpha = np.array([0., 2.5, 8., 14., 18.])
        reynolds = np.linspace(65_000., 200_000., len(alpha))
        vector_model = Fits(np.array([foil.upper_weights]), np.array([foil.lower_weights]),
                            np.array([foil.leading_edge_weight]), np.array([foil.TE_thickness]),
                            np.array([foil.max_thickness()]), np.zeros(1), np.ones(1), np.zeros((1, 1, 2)),
                            np.array([.1]))
        actual = vector_model.evaluate(np.zeros(len(alpha), dtype=int), alpha, reynolds)
        scalar = foil.get_aero_from_neuralfoil(alpha, reynolds, model_size="large", mach=0., n_crit=9.,
                                              xtr_upper=1., xtr_lower=1.)
        np.testing.assert_allclose(actual[:, 0], scalar["CL"], atol=1e-13, rtol=0.)
        np.testing.assert_allclose(actual[:, 1], scalar["analysis_confidence"], atol=1e-13, rtol=0.)


if __name__ == "__main__":
    unittest.main()
