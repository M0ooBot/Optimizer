"""Pinned public, in-memory controls for the exact two-worker comparison."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from control_checks import (
    SLOTS, audit_pairs, check_control_scope, compare_cases, compare_projections, control_projection,
    nominal_projection,
)


class ControlPhysics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report, cls.attempts, cls.pair = control_projection()
        cls.nominal, cls.baselines = nominal_projection()

    def pair_fixture(self):
        # The integration path verifies each side's independent inventory on
        # the original bodies. These in-memory tests isolate the pair checks.
        fields = {row["d"]: sorted(row["metrics"]) for row in self.pair["matched_cases"]}
        return {slot: {"metric_inventory": fields, "diagnostics": {}, "W3": {"governor": "x"},
                       "W4": {"governor": "x"}, "W5": {"governor": "x"}, "warnings": {},
                       "diagnostic_warning_basis": {}} for slot in SLOTS}

    def test_pinned_projection_matches_all_nominal_pairs(self):
        for label, baseline in self.baselines.items():
            with self.subTest(label=label):
                self.assertEqual(compare_projections(self.pair, baseline), {"eligible": 8, "selected": 4})
                for arm, entry in zip("dr", self.attempts.values(), strict=True):
                    after = compare_cases(entry["cases"], self.nominal[f"b19-{label}-{arm}"]["cases"])
                    self.assertEqual(after["dense_case_object_sha256"], 146)
                    self.assertEqual(after["observation_hashes"], 125)
        result = audit_pairs(self.pair_fixture())
        self.assertEqual(result["magnitudes"], {"within": 821, "compared": 1095})
        self.assertEqual(result["pitch_crossings"], 16)
        self.assertEqual(result["duplicate_pitch_fields"], 32)
        self.assertEqual(result["unbounded_residual_crossings"], {"axial_excess_n": 29, "normal_residual_n": 18})
        self.assertFalse(result["strict_sign_agreement"])
        self.assertFalse(result["eligible_timing_claim"])

    def test_identical_public_id_does_not_hide_changed_physics(self):
        case = "warm-expected.cruise.pack_aft.level"
        current = deepcopy(self.attempts[SLOTS[0]]["cases"])
        current[case]["values"]["pitch_residual_nm"] *= -1
        with self.assertRaisesRegex(ValueError, "changed original physical evidence values"):
            compare_cases(current, self.nominal[SLOTS[0]]["cases"])

    def test_revised_eligible_state_only_disagrees_with_selected_source(self):
        current = deepcopy(self.pair)
        info = current["diagnostic_readback"]["flow5"][0]["selection"]["cruise"]
        info["selected"]["state_id"] += 1
        with self.assertRaisesRegex(ValueError, "selected local state identity"):
            compare_projections(current, self.baselines["cold"])

    def test_diagnostic_forces_are_not_run_local_metadata(self):
        current = deepcopy(self.pair)
        readback = current["diagnostic_readback"]["flow5"][0]["comparisons"]["cruise"]
        readback["induced_drag_delta_n"] *= -1
        with self.assertRaisesRegex(ValueError, "diagnostic numerical evidence differs"):
            compare_projections(current, self.baselines["cold"])

    def test_detached_signed_source_with_nominal_run_digest(self):
        report = deepcopy(self.report)
        change = report["pairs"][0]["saved_comparison"]["signed_pitch_load_changes"][0]
        change["d_source"]["saved_result_sha256"] = self.nominal[SLOTS[0]]["saved_result_sha256"]
        with patch("control_checks.control_projection", return_value=(report, self.attempts, self.pair)):
            with self.assertRaisesRegex(ValueError, "signed original pointer"):
                audit_pairs(self.pair_fixture())

    def test_admissible_near_tie_cannot_replace_the_actual_limit(self):
        current = deepcopy(self.pair)
        group = current["signed_roll_governors"][0]["8 m/s, -1, low"]
        group["diagnostic_governor"]["case_id"] = "warm-expected.launch.initial.level.roll.minus.low"
        with self.assertRaisesRegex(ValueError, "signed_roll_governors differs"):
            compare_projections(current, self.baselines["cold"])

    def test_control_cannot_count_as_nominal_timing_evidence(self):
        report = deepcopy(self.report)
        report["nominal_timing_evidence_complete"] = True
        with self.assertRaisesRegex(ValueError, "incorrectly credited as nominal timing"):
            check_control_scope(report, self.attempts, {"cold": self.pair})

    def test_omitted_role_metric_is_not_equal(self):
        current = deepcopy(self.pair)
        row = next(entry for entry in current["matched_cases"] if entry["d"] == "warm-expected.cruise.pack_aft.level")
        row["metrics"].pop("moment_body_nm")
        with patch("control_checks.control_projection", return_value=(self.report, self.attempts, current)):
            with self.assertRaisesRegex(ValueError, "control metric or verdict inventory"):
                audit_pairs(self.pair_fixture())


if __name__ == "__main__":
    from saved import configure_git

    configure_git()
    unittest.main()
