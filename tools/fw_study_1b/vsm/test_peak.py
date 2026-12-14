"""Regression tests of peak eligibility and method C's same-strip passage."""

import unittest

import numpy as np

from tools.fw_study_1b.geometry.fixtures import common_bin_edges
from tools.fw_study_1b.rpi.geometry import CONDITIONS, MEAN_CHORD, SEMISPAN, planform
from tools.fw_study_1b.vsm.peak import ALPHA_FINE, earlier_rival_coverage, first_passage, supported_peak


def strip(i, margin, utilization, alpha=5.):
    return dict(strip_id=i, y_m=.05 * (i + 1), angle_margin_deg=margin,
                utilization=utilization, alpha_section_deg=alpha)


def state(alpha, *strips, valid=True):
    return dict(case=dict(alpha_deg=alpha, speed_ms=8., cl=.05 * alpha, numerical_state_valid=valid,
                          event_eligible=all(x["angle_margin_deg"] is not None for x in strips)),
                strips=list(strips))


class TestMethodC(unittest.TestCase):
    def setUp(self):
        self.alpha = ALPHA_FINE
        self.cl = 1.25 - .006 * (self.alpha - 10.10)**2
        self.conf = np.ones(len(self.alpha))

    def test_two_below_one_values_still_bracket_peak_passage(self):
        peak = supported_peak(self.cl, self.conf, 10., .95)
        self.assertTrue(peak.supported)
        self.assertAlmostEqual(peak.alpha, 10.10)
        below, above = 9.95, 10.15
        assert peak.cl is not None
        path = [state(4.0, strip(1, peak.alpha - below, np.interp(below, self.alpha, self.cl) / peak.cl)),
                state(4.3, strip(1, peak.alpha - above, np.interp(above, self.alpha, self.cl) / peak.cl))]
        self.assertTrue(all(row["strips"][0]["utilization"] < 1 for row in path))
        self.assertIsNotNone(first_passage(path))
        self.assertTrue(earlier_rival_coverage(path, path[-1]))

    def test_endpoint_flank_tie_and_confidence_abstain(self):
        end = supported_peak(self.alpha + 30., self.conf, 0., .99)
        self.assertEqual(end.reason, "lookup_endpoint")
        gap = self.cl.copy()
        gap[np.argmin(abs(self.alpha - 10.15))] = np.nan
        self.assertEqual(supported_peak(gap, self.conf, 0., .99).reason, "missing_fine_flank")
        tied = np.maximum(1.25 - .006 * (self.alpha - 10.)**2,
                          1.25 - .006 * (self.alpha - 15.)**2)
        self.assertEqual(supported_peak(tied, self.conf, 0., .99).reason, "ambiguous_coarse_peak")
        low = self.conf.copy()
        low[np.argmin(abs(self.alpha - 10.10))] = .3
        self.assertEqual(supported_peak(self.cl, low, 0., .99).reason, "low_peak_or_flank_confidence")
        self.assertEqual(supported_peak(self.cl, self.conf, 0., np.nan).reason, "low_operating_confidence")

    def test_first_same_strip_is_not_selected_by_utilization_ranking(self):
        path = [state(3, strip(1, .4, .94), strip(2, .6, .97)),
                state(4, strip(1, -.3, .92), strip(2, -.1, .99))]
        result = first_passage(path)
        self.assertIsNotNone(result)
        self.assertEqual([p["strip_id"] for p in result[-1]], [1, 2])

    def test_early_discontinuity_cannot_be_bridged(self):
        path = [state(2, strip(1, 2., .8)), state(3, strip(1, 1., .9), valid=False),
                state(4, strip(1, .2, .98)), state(5, strip(1, -.2, .99))]
        self.assertIsNone(first_passage(path))

    def test_earlier_rival_gap_prevents_whole_wing_attribution(self):
        path = [state(2, strip(1, 2., .8), strip(2, None, None)),
                state(3, strip(1, .2, .96), strip(2, .1, .99)),
                state(4, strip(1, -.2, .97), strip(2, -.3, .98))]
        result = first_passage(path)
        self.assertEqual([p["strip_id"] for p in result[-1]], [1])
        self.assertFalse(earlier_rival_coverage(path, path[-1]))

    def test_folded_bins_snap_the_exact_outer_boundary(self):
        span = .47370781515834216
        boundaries = (.23946, .45317)
        edges = common_bin_edges(span, boundaries)
        self.assertEqual(len(edges), 23)
        self.assertIn(.6 * span, edges)
        self.assertTrue(all(item in edges for item in boundaries))
        self.assertGreater(min(np.diff(edges)), 1e-5)

    def test_rpi_rounding_variant_preserves_mean_chord_and_halfspan(self):
        for specimen in CONDITIONS:
            a, b = (planform(specimen, variant) for variant in ("nominal", "te_sweep_rounding"))
            self.assertAlmostEqual(a.projected_area, 2 * MEAN_CHORD * SEMISPAN)
            self.assertAlmostEqual(b.projected_area, a.projected_area)
            np.testing.assert_array_equal(a.y, b.y)
            np.testing.assert_allclose(a.le[:, 0], b.le[:, 0], atol=1e-15)


if __name__ == "__main__":
    unittest.main()
