"""Disposable fault controls for the initial installed B06 case audit."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest

from installed_cases import (
    SEED, audit, check_cg_stall_and_installation, check_inventory, check_native_diff,
    check_parent_bridge, check_pitch_and_static_margin, check_roll, check_stability_and_warnings,
    load_public,
)


class InstalledCasesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arms, cls.raw, cls.approval, cls.ledger = load_public()
        cls.cases = {tag: check_inventory(tag, arm, cls.raw[tag], cls.approval) for tag, arm in cls.arms.items()}

    def test_public_audit(self):
        result = audit(self.arms, self.raw, self.approval, self.ledger)
        self.assertEqual(result["case_rows"], 477)
        self.assertEqual(result["electrical_demand"]["matched_rows"], 42)

    def test_duplicate_case_even_if_projection_digest_reissued(self):
        raw, arm = self.raw["v2"], deepcopy(self.arms["v2"])
        lines = raw.splitlines(keepends=True)
        lines[1] = lines[0]
        raw = b"".join(lines)
        arm["points"]["sha256"] = sha256(raw).hexdigest()
        with self.assertRaisesRegex(ValueError, "duplicate or missing role"):
            check_inventory("v2", arm, raw, self.approval)

    def test_unrelated_run_even_if_projection_digest_reissued(self):
        raw, arm = self.raw["v2"], deepcopy(self.arms["v2"])
        lines = raw.splitlines(keepends=True)
        row = json.loads(lines[0])
        row["run_id"] = self.arms["edit"]["identity"]["run_id"]
        lines[0] = json.dumps(row).encode() + b"\n"
        raw = b"".join(lines)
        arm["points"]["sha256"] = sha256(raw).hexdigest()
        with self.assertRaisesRegex(ValueError, "owner"):
            check_inventory("v2", arm, raw, self.approval)

    def test_common_wrong_w2_governor_detected_in_both_parent_arms(self):
        for tag in ("v1", "v2"):
            with self.subTest(tag=tag):
                arm = deepcopy(self.arms[tag])
                arm["requirements"]["W2"]["governing_case"] = "design-low.cruise.pack_aft.level"
                with self.assertRaisesRegex(ValueError, "formal governor"):
                    check_pitch_and_static_margin(tag, arm, self.cases[tag])

    def test_conditional_failure_disappearance_detected(self):
        rows = deepcopy(self.cases["v2"])
        rows[SEED]["checks"]["W3"] = {"assessment": "unresolved", "evidence_resolved": False}
        with self.assertRaisesRegex(ValueError, "conditional W3 failure"):
            check_pitch_and_static_margin("v2", self.arms["v2"], rows)

    def test_exact_sign_flip_detected(self):
        rows = deepcopy(self.cases["v2"])
        state = rows["warm-expected.launch.initial.off.roll.plus.low"]["state"]
        state["endpoint_residuals"] = [-value for value in state["endpoint_residuals"]]
        with self.assertRaisesRegex(ValueError, "reversed endpoint residuals"):
            check_roll("v2", self.arms["v2"], rows)

    def test_published_asymmetry_in_failure_basis_detected_if_masked(self):
        rows = deepcopy(self.cases["edit"])
        key = "warm-expected.launch.initial.level.roll.minus.high"
        rows[key]["state"]["endpoint_residuals"] = self.cases["v2"][key]["state"]["endpoint_residuals"]
        with self.assertRaisesRegex(ValueError, "empty interval arithmetic or basis"):
            check_roll("edit", self.arms["edit"], rows)

    def test_internally_valid_warning_for_wrong_criterion_does_not_fill_missing_w12(self):
        arm = deepcopy(self.arms["v2"])
        w6 = next(row for row in arm["warnings"] if row["criterion"] == "W6")
        w12_index = next(index for index, row in enumerate(arm["warnings"]) if row["criterion"] == "W12")
        arm["warnings"][w12_index] = deepcopy(w6)
        with self.assertRaisesRegex(ValueError, "stability warning roster"):
            check_stability_and_warnings("v2", arm, self.cases["v2"])

    def test_w9_closure_rejected(self):
        arm = deepcopy(self.arms["edit"])
        arm["installation"]["W9"] = "closed"
        with self.assertRaisesRegex(ValueError, "installation or open cutout"):
            check_cg_stall_and_installation("edit", arm, self.cases["edit"], self.approval)

    def test_parent_bridge_rejects_stale_physical_condition(self):
        rows = deepcopy(self.cases["v2"])
        key = "warm-expected.cruise.pack_aft.level"
        rows[key]["condition"]["cg_xyz_m"] = self.cases["edit"][key]["condition"]["cg_xyz_m"]
        with self.assertRaisesRegex(ValueError, "parent bridge case, condition or decision drift"):
            check_parent_bridge(self.cases["v1"], rows)

    def test_native_difference_catches_duplicate_event_line(self):
        ledger = deepcopy(self.ledger)
        first = ledger["roles"][0]["parent_event_lines"]
        first[1]["native_started"] = first[0]["native_started"]
        bases = {tag: check_roll(tag, self.arms[tag], self.cases[tag])[0] for tag in ("v2", "edit")}
        with self.assertRaisesRegex(ValueError, "duplicated event line"):
            check_native_diff(self.arms, self.cases, bases, ledger)


if __name__ == "__main__":
    unittest.main()
