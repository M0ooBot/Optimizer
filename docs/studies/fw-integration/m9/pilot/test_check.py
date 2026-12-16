"""Offline checks of the nominal verifier against the pinned archive and mock readers."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import check


class NominalCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.members = check.reference(os.environ.get("FW_M9_TEST_GIT", "git"))

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.plan_path = self.root / "private-plan.json"
        self.wire_path = self.root / "private-wire.json"
        self.design = self.root / "private-design"
        self.request, self.index, _, _ = check.direct.exchange(self.members, check.direct.DIRECT_SCREEN)
        _, self.preview, _, _ = check.direct.exchange(self.members, check.direct.DIRECT_PREVIEW)
        self.route = self.design / "runs" / self.index["run_id"]
        self.route.mkdir(parents=True)
        self.scheduler = self.route / "scheduler.json"
        self.scheduler.write_bytes(b"synthetic scheduler fixture")
        self.index = {key: value for key, value in self.index.items() if key not in {"result", "result_path"}}
        receipt_only = self.index["timing"].pop("committed_receipt_s")
        self.private_fields = {"blob_index", "evidence_index", "solver_deployment"}
        self.index.update(dict.fromkeys(self.private_fields, {"private": str(self.root)}))
        self.assertTrue(any("reason_code" in case and case["reason_code"] is None for case in self.index["cases"]))
        self.index["scheduler_evidence"]["sha256"] = check.transport.digest(self.scheduler)
        (self.route / "result.json").write_text(json.dumps(self.index), encoding="utf-8")
        self.wire = self.project(self.index | dict.fromkeys(("result", "result_path"), str(self.route / "result.json")))
        self.wire["timing"] = self.wire["timing"] | {"committed_receipt_s": receipt_only}
        self.wire_path.write_text(json.dumps(self.wire), encoding="utf-8")
        self.workload = dict(id="b19", arms={"baseline": {}}, input_hashes=self.index["bindings"]["input_hashes"])
        self.pinned_reader = Mock(return_value=(self.index, self.route, check.transport.digest(self.route / "result.json")))
        self.pinned_list = Mock(return_value={"runs": [{"run_id": self.index["run_id"]}]})

    def project(self, index):
        public = {key: value for key, value in index.items() if key not in self.private_fields}
        public["cases"] = [{k: v for k, v in case.items() if (k, v) != ("reason_code", None)} for case in index["cases"]]
        return public

    def safe(self, result):
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertEqual(result["eligible_service_timing_pairs"], 0)
        return result

    def test_exact_plan_report_and_mismatches(self):
        arm = dict(wheel={}, package_model_sha256="a" * 64)
        plan = dict(workloads=[self.workload], arms={"baseline": arm})
        raw = b"verified operator plan fixture"
        expected = check.hash_bytes(raw)
        with (patch.object(check.transport, "load_plan", return_value=(raw, plan, self.root, [])) as load,
              patch.object(check.transport, "load_request", return_value=(b"request", b"preview", self.request, self.preview)),
              patch.object(check.transport, "pinned_file", return_value=self.root / "wheel"),
              patch.object(check, "package_model_sha", return_value=arm["package_model_sha256"]),
              patch.object(check, "reference", return_value=self.members)):
            result = self.safe(check.check_plan(self.plan_path, expected, "git"))
            self.assertTrue(result["passed"])
            self.assertEqual(result["operator_plan_sha256"], expected)
            load.assert_called_once_with(self.plan_path, expected, pilot_only=True)
            self.workload["input_hashes"] = {"private-path": "different"}
            self.preview["methods"] = {"private": str(self.root)}
            result = self.safe(check.check_plan(self.plan_path, expected, "git"))
            self.assertFalse(result["passed"])
            self.assertEqual(result["differing_fields"], ["methods", "input_hashes"])

    def test_unreadable_private_plan_is_redacted(self):
        result = self.safe(check.check_plan(self.plan_path, "a" * 64, "git"))
        self.assertEqual(result["issue"], "reviewed_plan_or_pins_invalid")

    def test_saved_index_and_listing_are_checked(self):
        with patch.object(check, "saved_readers", return_value=(self.pinned_reader, self.pinned_list, self.project)):
            result = self.safe(check.check_saved(self.wire_path, self.design))
            self.assertTrue(result["passed"])
            self.assertTrue(result["run_listed"])
            self.assertEqual(result["saved_scheduler_sha256"], self.index["scheduler_evidence"]["sha256"])
            self.pinned_reader.assert_called_once_with(self.design, self.index["run_id"])
            self.pinned_list.return_value = {"runs": []}
            result = self.safe(check.check_saved(self.wire_path, self.design))
            self.assertEqual(result["issue"], "saved_result_or_run_listing_invalid")

    def test_mutated_wire_and_scheduler_each_fail(self):
        with patch.object(check, "saved_readers", return_value=(self.pinned_reader, self.pinned_list, self.project)):
            self.scheduler.write_bytes(str(self.root).encode())
            result = self.safe(check.check_saved(self.wire_path, self.design))
            self.assertEqual(result["issue"], "saved_scheduler_digest_invalid")
            self.wire_path.write_text(json.dumps(self.wire | {"status": "partial"}), encoding="utf-8")
            result = self.safe(check.check_saved(self.wire_path, self.design))
            self.assertEqual(result["issue"], "saved_result_or_run_listing_invalid")

    def test_only_ordinary_receipt_timing_may_extend_the_public_projection(self):
        with patch.object(check, "saved_readers", return_value=(self.pinned_reader, self.pinned_list, self.project)):
            for update in ({"committed_receipt_s": -1}, {"committed_receipt_s": True}, {"other_timing": 1}):
                with self.subTest(update=update):
                    wire = self.wire | {"timing": self.wire["timing"] | update}
                    self.wire_path.write_text(json.dumps(wire), encoding="utf-8")
                    result = self.safe(check.check_saved(self.wire_path, self.design))
                    self.assertEqual(result["issue"], "saved_result_or_run_listing_invalid")

    def test_archive_is_hash_pinned(self):
        with patch.object(check.subprocess, "check_output", return_value=b"changed"):
            with self.assertRaises(ValueError):
                check.reference("git")


if __name__ == "__main__":
    unittest.main()
