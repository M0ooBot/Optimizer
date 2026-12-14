"""Offline regression tests for the FX comparison table."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.aero29.report import build

BASELINE = "tunnel/ananda-full-size-predictions.csv"
CSV_ROWS = build.csv_rows
READ_TEXT = Path.read_text


def fx_table():
    references = build.fx_references()
    return build.fx_table(references, build.fx_cfd_predictions(references))


class FxReportTest(unittest.TestCase):
    def override_baseline(self, baseline):
        return patch.object(
            build, "csv_rows",
            side_effect=lambda path: baseline if path == BASELINE else CSV_ROWS(path),
        )

    def test_frozen_branches_are_separate_and_total_inviscid_drag_is_blank(self):
        table = fx_table()
        for value in ("0.53505", "0.52980", "0.71074", "0.71522"):
            self.assertIn(value, table)
        self.assertIn("<td>1.01078</td><td></td><td>-0.21115</td>", table)
        self.assertIn("<td>0.76255</td><td></td><td>-0.17363</td>", table)

    def test_true_size_sa_shares_one_table_row_and_reports_reynolds_shift(self):
        references = build.fx_references()
        cfd = build.fx_cfd_predictions(references)
        table = build.fx_table(references, cfd)
        self.assertIn(
            "OpenFOAM SA, true size (1,004,018 cells)</th>"
            "<td>0.75271</td><td>0.07854</td><td>-0.16627</td>"
            "<td>0.77465</td><td>0.07924</td><td>-0.17263</td>",
            table,
        )
        self.assertIn("+0.0219", build.fx_same_grid_note(references, cfd))

    def test_companion_table_uses_attached_lift_and_matched_lift_drag(self):
        table = build.companion_table()
        self.assertIn("VSM rib</th><td>0.11152 / 0.01606</td>", table)
        self.assertIn("<td>0.03102 / 0.01012 (8/10)</td>", table)
        self.assertIn("<td>0.02525 / 0.00311</td>", table)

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
                        fx_table()
        with self.override_baseline([*baseline, baseline[0]]):
            with self.assertRaisesRegex(ValueError, "Duplicate FX"):
                fx_table()

    def test_baseline_keeps_missing_and_refused_visible(self):
        baseline = CSV_ROWS(BASELINE)
        with self.override_baseline([baseline[0] | {"status": "failed"}, *baseline[2:]]):
            table = fx_table()
        self.assertIn("Unscored (failed)", table)
        self.assertIn("<td>Missing</td>", table)

    def override_score(self, change):
        def read(path, *args, **kwargs):
            text = READ_TEXT(path, *args, **kwargs)
            if path.name != "fx63137-holdout-score.json":
                return text
            data = json.loads(text)
            change(data["cfd_comparisons"])
            return json.dumps(data)

        return patch.object(Path, "read_text", read)

    def test_cfd_rejects_duplicate_score(self):
        with self.override_score(lambda cases: cases.append(cases[0])):
            with self.assertRaisesRegex(ValueError, "Duplicate FX"):
                fx_table()

    def test_cfd_rejects_mesh_mismatch_between_score_and_reduction(self):
        with self.override_score(lambda cases: cases[0].update(point_grid_sha256="wrong")):
            with self.assertRaisesRegex(ValueError, "mesh hashes differ"):
                fx_table()


if __name__ == "__main__":
    unittest.main()
