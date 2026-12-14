import unittest

import numpy as np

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


if __name__ == "__main__":
    unittest.main()
