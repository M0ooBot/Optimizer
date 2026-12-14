"""Regression checks for the synthetic sweep and span integration."""

import unittest

import numpy as np

from tools.aero29.history.loading import first_guarded_curve, matched_lift, overlap, state_totals
from tools.aero29.history.sweep_sections import sweep_sections


class HistoricalAuditTests(unittest.TestCase):
    def test_sweep_moves_only_outer_wing_and_carries_fins(self):
        def row(station, cad_y, x_cad, chord):
            return [station, {"le_mm": [cad_y, 0., x_cad], "chord_mm": chord, "profile": [[1., 0.], [0., 0.]]}]

        sections = {
            "wing": [row(0., 0., 0., 400.), row(100., -100., -50., 300.),
                     row(200., -200., -109., 250.)],
            "fin": [row(0., -200., -109., 250.), row(40., -220., -155., 90.)],
        }
        manifest = {
            "wing_key": "wing",
            "centre_section": {"outer_station_mm": 100.},
            "tip_fin": {"sections_key": "fin", "joint_plane_right": {"point_mm": [-200., 0., -109.]}},
            "elevons": {
                "elevon_right": {"hinge_start_mm": [-120., 0., -62.], "hinge_end_mm": [-180., 0., -95.]},
                "elevon_left": {"hinge_start_mm": [120., 0., -62.], "hinge_end_mm": [180., 0., -95.]},
            },
        }
        changed, relocated = sweep_sections(sections, manifest, -0.14)
        self.assertEqual(changed["wing"][:2], sections["wing"][:2])
        self.assertEqual(changed["wing"][-1][1]["le_mm"], [-200., 0., -95.])
        self.assertEqual(changed["fin"][0][1], changed["wing"][-1][1])
        self.assertEqual(changed["fin"][1][1]["le_mm"], [-220., 0., -141.])
        self.assertEqual(changed["fin"][1][1]["profile"], sections["fin"][1][1]["profile"])
        self.assertEqual(relocated["tip_fin"]["joint_plane_right"]["point_mm"], [-200., 0., -95.])
        self.assertAlmostEqual(relocated["elevons"]["elevon_right"]["hinge_start_mm"][2], -59.2)
        self.assertAlmostEqual(relocated["elevons"]["elevon_left"]["hinge_end_mm"][2], -83.8)
        self.assertEqual(sections["fin"][0][1]["le_mm"], [-200., 0., -109.])
        self.assertEqual(manifest["tip_fin"]["joint_plane_right"]["point_mm"], [-200., 0., -109.])

    def test_partial_strip_integration_and_low_lift_suppression(self):
        left = np.array([-.2, -.1, 0., .1])
        right = np.array([-.1, 0., .1, .2])
        force = np.array([1., 2., 2., 1.])
        self.assertAlmostEqual(overlap(left, right, force, -.15, .15), 5.)
        self.assertAlmostEqual(state_totals(left, right, force, 6., .2)["within_150_mm_share"], 5. / 6.)
        self.assertIsNone(state_totals(left, right, force * 0, 0., .2)["within_150_mm_share"])

    def test_matched_lift_interpolates_only_between_ordered_samples(self):
        common = {"lt": np.array([0.]), "rt": np.array([1.]), "pitch_deg": 0.}
        start = {**common, "cl": .1, "alpha_deg": 2., "lift_n": 1.,
                 "f": np.array([1.]), "section_cl": np.array([.1])}
        end = {**common, "cl": .3, "alpha_deg": 6., "lift_n": 3.,
               "f": np.array([3.]), "section_cl": np.array([.3])}
        match = matched_lift([start, end], .2)
        self.assertAlmostEqual(match["f"][0], 2.)
        self.assertAlmostEqual(match["alpha_deg"], 4.)
        self.assertIsNone(matched_lift([start, end], .35))
        with self.assertRaisesRegex(ValueError, "strictly"):
            matched_lift([end, start], .2)

    def test_guarded_interval_cannot_bridge_a_refused_sample(self):
        refused = {"section_incidence_guard": {"status": "outside_model_range"}}
        self.assertEqual(first_guarded_curve([0, 4, 6, 8], [{}, {}, refused, {}]), [0, 4])
        self.assertEqual(first_guarded_curve([0, 4], [refused, {}]), [4])


if __name__ == "__main__":
    unittest.main()