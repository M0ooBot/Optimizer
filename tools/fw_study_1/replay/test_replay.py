"""Regression cases for the archived window and final polar evidence."""

import csv
import gzip
import json
from pathlib import Path
import unittest

from tools.fw_study_1.replay.numerics import sampled_peak
from tools.fw_study_1.replay.run import compare_archive
from tools.fw_study_1.taper.compare import measurement

STUDY = Path(__file__).resolve().parents[3] / "docs/studies/fw-study-1"


def read_raw(name):
    with gzip.open(STUDY / f"replay/{name}-raw.json.gz", "rt", encoding="utf-8") as stream:
        return json.load(stream)["data"]


class TestB19Replay(unittest.TestCase):
    def test_archive_comparison_counts_numeric_array_items(self):
        saved = [{"half_panels": 32, "curves": [{"samples": [dict(local_re_min=35_800)],
                 "crossings": {"1.0": {"alpha_bracket": [6, 7]}}}]}]
        replay = [{"half_panels": 32, "curves": [{"samples": [dict(local_re_min=35_800)],
                   "crossings": {1.0: {"alpha_bracket": [6, 8]}}}]}]
        result = compare_archive(replay, saved)
        self.assertEqual(result["shared_numeric_fields"], ["alpha_bracket", "half_panels", "local_re_min"])
        self.assertEqual(result["max_abs_delta"]["alpha_bracket"], 1)
        self.assertEqual(len(result["differences"]), 1)
        self.assertEqual(result["differences"][0]["path"][-2:], ("alpha_bracket", 1))

    def test_exact_replay_final_alpha_gap_with_zero_trial_counter(self):
        outer = read_raw("exact")
        states = [s for item in outer for c in item["curves"] for s in c["samples"]]
        self.assertEqual(len(states), 221)
        self.assertEqual(sum(r["final_alpha_above_table_panels"] > 0 for r in states), 113)
        self.assertEqual(sum(r["final_panels_low_confidence"] > 0 for r in states), 143)
        self.assertTrue(all(r["solver_converged"] and not r["w7_eligible"] for r in states))
        self.assertTrue(all(r["polar_queries_clipped"] == 0 for r in states))

    def test_refined_endpoint_denominator_and_crossflow_units(self):
        for curve in read_raw("refined"):
            with self.subTest(half_panels=curve["half_panels"]):
                bracket = curve["diagnostic_crossing"]
                self.assertTrue(all(bracket["endpoint_polar_screens"]))
                self.assertFalse(bracket["w7_eligible"])
                self.assertIsNone(curve["wider_crossing"])
                angle = bracket["alpha_bracket_deg"][-1]
                s = next(r for r in curve["samples"] if r["alpha_deg"] == angle)
                i = s["limiting_panel"]
                p = s["strips"]
                self.assertGreater(p["model_utilization"][i], 1.)
                self.assertLess(p["lookup_utilization"][i], 1.)
                self.assertAlmostEqual(p["model_peak_alpha_deg"][i], 24.)
                self.assertAlmostEqual(p["lookup_peak_alpha_deg"][i], 32.)
                self.assertTrue(p["lookup_peak_boundary"][i])
                self.assertAlmostEqual(p["cl_section"][i], p["section_cl_from_gamma"][i], places=4)
                self.assertEqual(s["max_re_reconstruction_error"], 0.)
                self.assertLess(abs(s["lift_closure_direct_n"]), 1e-10)
                self.assertLess(abs(s["drag_closure_n"]), 1e-10)

    def test_native_trial_and_final_angle_counts_are_distinct(self):
        data = json.loads((STUDY / "replay/native-angle-queries.json").read_bytes())
        for case in data["cases"]:
            self.assertFalse(case["parity"]["differences"])
            self.assertTrue(all(s["polar_refresh_rows_clamped"] == 0 for s in case["samples"]))
            if case["speed_ms"] == 8.0:
                self.assertTrue(all(s["above_lookup"] == 0 for s in case["samples"]))
            else:
                first = next(s for s in case["samples"] if s["above_lookup"] > 0)
                self.assertEqual(first["alpha_deg"], 9)
                self.assertEqual(first["final_alpha_above_table_panels"], 2)
                self.assertGreater(first["above_lookup"], first["final_alpha_above_table_panels"])

    def test_peak_tie_and_unsupported_neighbour(self):
        rows = [dict(lift_n=lift, cl=lift, alpha_deg=i, solver_converged=True, final_polar_screen_passes=True)
                for i, lift in enumerate([1., 2., 1., 2., 1.])]
        peak = sampled_peak(rows)
        self.assertTrue(peak["tied_largest_sample"])
        self.assertFalse(peak["supported_adjacent_flanks"])
        rows[3]["lift_n"] = 1.5
        self.assertTrue(sampled_peak(rows)["supported_adjacent_flanks"])
        rows[2]["final_polar_screen_passes"] = False
        self.assertFalse(sampled_peak(rows)["supported_adjacent_flanks"])

    def test_taper_markers_and_no_measurement_extrapolation(self):
        with (STUDY / "taper/figure7-observations.csv").open(newline="", encoding="utf-8") as stream:
            all_rows = list(csv.DictReader(stream))
        self.assertEqual(len(all_rows), 98)
        one = [dict(alpha_deg=float(r["alpha_deg"]), marker=int(r["marker"]), cl=float(r["cl"]))
               for r in all_rows if (r["taper"], r["reynolds_mean_chord"]) == ("0.2", "100000")]
        self.assertEqual(len(one), 8)
        self.assertAlmostEqual(one[-1]["alpha_deg"], 12.895118, places=5)
        self.assertAlmostEqual(one[-1]["cl"], 0.932732, places=5)
        self.assertEqual(measurement(one, 14), (None, []))
        self.assertEqual(measurement(one, one[0]["alpha_deg"]), (one[0]["cl"], [1, 1]))


if __name__ == "__main__":
    unittest.main()
