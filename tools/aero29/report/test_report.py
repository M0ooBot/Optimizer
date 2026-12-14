"""Offline regression tests for the FX comparison table."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.aero29.report import build

BASELINE = "tunnel/ananda-full-size-predictions.csv"
CSV_ROWS = build.csv_rows
READ_TEXT = Path.read_text


class FxReportTest(unittest.TestCase):
    def override_baseline(self, baseline):
        return patch.object(
            build, "csv_rows",
            side_effect=lambda path: baseline if path == BASELINE else CSV_ROWS(path),
        )

    def test_frozen_branches_are_separate_and_total_inviscid_drag_is_blank(self):
        table = build.fx_table()
        for value in ("0.53505", "0.52980", "0.71074", "0.71522"):
            self.assertIn(value, table)
        self.assertIn("<td>1.01078</td><td></td><td>-0.21115</td>", table)
        self.assertIn("<td>0.76255</td><td></td><td>-0.17363</td>", table)

    def test_baseline_rejects_wrong_identity_condition_geometry_and_duplicate(self):
        baseline = CSV_ROWS(BASELINE)
        for updates in (
            {"solver": "unexpected"},
            {"alpha_deg": "6"},
            {"model": "different-airfoil"},
            {"Re_MAC": "90000"},
            {"c_ref_m": "0.0762"},
        ):
            with self.subTest(updates=updates):
                with self.override_baseline([baseline[0] | updates, *baseline[1:]]):
                    with self.assertRaises(ValueError):
                        build.fx_table()
        with self.override_baseline([*baseline, baseline[0]]):
            with self.assertRaisesRegex(ValueError, "Duplicate FX"):
                build.fx_table()

    def test_baseline_keeps_missing_and_refused_visible(self):
        baseline = CSV_ROWS(BASELINE)
        with self.override_baseline([baseline[0] | {"status": "failed"}, *baseline[2:]]):
            table = build.fx_table()
        self.assertIn("Unscored (failed)", table)
        self.assertIn("<td>Missing</td>", table)

    def test_cfd_rejects_duplicate_score(self):
        def duplicated(path, *args, **kwargs):
            text = READ_TEXT(path, *args, **kwargs)
            if path.name != "fx63137-holdout-score.json":
                return text
            data = json.loads(text)
            data["cfd_comparisons"].append(data["cfd_comparisons"][0])
            return json.dumps(data)

        with patch.object(Path, "read_text", duplicated):
            with self.assertRaisesRegex(ValueError, "Duplicate FX"):
                build.fx_table()


if __name__ == "__main__":
    unittest.main()
