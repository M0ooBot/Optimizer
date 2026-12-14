import unittest

import numpy as np

from tools.aero29.cfd.ananda_holdout_score import interpolate
from tools.aero29.cfd.compare_sa import interpolate_model, pitch_secant
from tools.aero29.cfd.sa_reduce import fraction_below, range_drift, strip_values


class TestSAReintegration(unittest.TestCase):
    def test_triangle_area_has_two_quadratic_branches(self):
        vertices = np.asarray([[0., 1., 2.]])
        self.assertAlmostEqual(fraction_below(vertices, 0.5)[0], 0.125)
        self.assertAlmostEqual(fraction_below(vertices, 1.0)[0], 0.5)
        self.assertAlmostEqual(fraction_below(vertices, 1.5)[0], 0.875)

    def test_strip_conserves_mixed_forces_and_finite_tip_caps(self):
        vertices = np.asarray([[-1., 0., 1.], [1., 1., 1.], [-1., -1., -1.]])
        weights = np.asarray([[4., 2.], [1., -2.], [1., 3.]])
        strips = strip_values(vertices, weights, [-2., -0.5, 0.5, 2.])
        np.testing.assert_allclose(strips.sum(axis=0), weights.sum(axis=0))
        np.testing.assert_allclose(strips[:, 0], [1.5, 3., 1.5])

    def test_strip_weights_repeated_vertices(self):
        vertices = np.asarray([[0., 0., 1.], [0., 1., 1.]])
        np.testing.assert_allclose(fraction_below(vertices, 0.5), [0.75, 0.25])

    def test_settling_reports_drift_and_range_independently(self):
        stats = range_drift([2., 1., 5., 4.])
        self.assertEqual(stats["range"], 4.)
        self.assertEqual(stats["last_half_minus_first_half"], 3.)

    def test_pitch_secant_uses_body_normal_force_with_nose_up_positive(self):
        common = {"moment_reference_m": [0., 0.01, -0.3]}
        ref = {"chord_m": 0.25}
        low = {
            "case": "low",
            "conditions": {"alpha_deg": 2.},
            "reference": ref,
            "terminal": {**common, "force_xyz_n": [0., 6., 0.], "nose_up_pitch_nm": 0.02,
                         "cl": 0.4, "cm": 0.01},
        }
        high = {
            "case": "high",
            "conditions": {"alpha_deg": 6.},
            "reference": ref,
            "terminal": {**common, "force_xyz_n": [0., 8., 0.], "nose_up_pitch_nm": -0.08,
                         "cl": 0.6, "cm": -0.03},
        }
        result = pitch_secant(low, high)
        self.assertAlmostEqual(result["neutral_point_body_normal_force_aft_m"], 0.35)
        self.assertAlmostEqual(result["neutral_point_cl_projection_aft_m"], 0.35)
        self.assertAlmostEqual(result["static_margin_body_normal_force"], 0.2)
    def test_match_avoids_bridge_across_refused_angle(self):
        first = dict(alpha_deg=4., cl=0.5, lift_n=2., inner_60pct_semispan_n=1.)
        middle = dict(alpha_deg=5., cl=0.6, lift_n=3., inner_60pct_semispan_n=1.)
        last = dict(alpha_deg=6., cl=0.7, lift_n=4., inner_60pct_semispan_n=2.)
        result = interpolate_model((first, middle, last), .65)
        self.assertAlmostEqual(result["inner_60pct_share"], 3 / 7)
        middle["section_incidence_guard"] = {"status": "outside_model_range"}
        self.assertIn("status", interpolate_model((first, middle, last), .65))
    def test_interpolates_measured_drag_only_in_range(self):
        low = dict(alpha_deg=3.04, CL=.647, CD=.0719, CM=-.1483)
        high = dict(alpha_deg=4.29, CL=.730, CD=.0813, CM=-.1408)
        result = interpolate(low, high, 4.)
        self.assertAlmostEqual(result["CL"], .710744)
        self.assertAlmostEqual(result["CD"], .0791192)
        self.assertAlmostEqual(result["CM"], -.14254)
        with self.assertRaises(ValueError):
            interpolate(low, high, 5.)

if __name__ == "__main__":
    unittest.main()
