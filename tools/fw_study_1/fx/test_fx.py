import unittest

from tools.fw_study_1.fx.run import pd, sampled_peak


class PeakTests(unittest.TestCase):
    def test_both_adjacent_flanks_required(self):
        grid = pd.Series([0.7, 1.3, float("nan"), 0.8], index=[12, 14, 16, 18])
        peak = sampled_peak(grid)
        self.assertEqual(peak["peak_status"], "unsupported adjacent flank")
        self.assertEqual(peak["peak_CL"], 1.3)

    def test_tied_maximum_is_unresolved_even_when_separated(self):
        grid = pd.Series([0.7, 1.3, 0.8, 1.3, 0.5], index=[12, 14, 16, 18, 20])
        self.assertEqual(sampled_peak(grid)["peak_status"], "tied maximum")

    def test_unique_peak_with_flanks_is_bounded(self):
        grid = pd.Series([0.7, 1.3, 0.8], index=[12, 14, 16])
        self.assertEqual(sampled_peak(grid)["peak_status"], "bounded")

    def test_endpoint_cannot_pass(self):
        grid = pd.Series([0.7, 1.3, 1.35], index=[16, 18, 20])
        self.assertEqual(sampled_peak(grid)["peak_status"], "endpoint maximum")
