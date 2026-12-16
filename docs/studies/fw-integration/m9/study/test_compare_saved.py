import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import compare_saved as compare


class SavedComparisonTests(unittest.TestCase):
    def test_worker_attempt_labels_and_sampled_resources_are_separate_from_comparison(self):
        def work(earlier, later):
            binding = {"attempts": {later: {"native": {"airplane.avl": "second"}, "state": "s2"},
                                    earlier: {"native": {"airplane.avl": "first"}, "state": "s1"}}}
            with patch.object(compare, "read_object", side_effect=lambda _, key: {
                    "s1": {"pitch_residual_nm": -0.01, "elapsed_s": 41},
                    "s2": {"pitch_residual_nm": 0.02, "elapsed_s": 50},
            }[key]):
                return compare.summarize_attempts({}, binding, {})

        first, first_states, first_ordinals = work("4", "28")
        second, second_states, second_ordinals = work("906", "1480")
        self.assertEqual(first, second)
        self.assertEqual(first_states, second_states)
        self.assertEqual(first["1"]["airplane.avl"], "first")

        before = dict(groups={"work": "same"}, cases={"case": {"attempt_states": compare.object_sha(first_states)}},
                      avl_files={"case": first}, flow5_files={}, worker_attempt_ordinals={"case": first_ordinals},
                      sampled_resource_observations={"sampled_cpu_s": 10})
        after = before | {"avl_files": {"case": second}, "worker_attempt_ordinals": {"case": second_ordinals},
                          "sampled_resource_observations": {"sampled_cpu_s": 15}}
        report = compare.analyze(before, after)
        self.assertEqual(report["status"], "matched")
        self.assertEqual(report["different_worker_attempt_ordinals"], {"case": {"mcp": ["4", "28"], "api": ["906", "1480"]}})

    def test_distinguishes_case_channels_global_groups_and_individual_native_bytes(self):
        before = dict(groups={"warnings": "old"}, cases={"case": {"settled": "original", "dense": "same"}},
                      avl_files={"case": {"1": {"airplane.avl": "same", "commands.txt": "old"}}},
                      flow5_files={"cruise": {"result.csv": "original"}}, worker_attempt_ordinals={})
        after = before | {"groups": {"warnings": "changed"}, "cases": {"case": {"settled": "changed", "dense": "same"}},
                          "avl_files": {"case": {"1": {"airplane.avl": "same", "commands.txt": "changed"}}},
                          "flow5_files": {"cruise": {"result.csv": "changed"}}}
        delta = compare.analyze(before, after)
        self.assertEqual(delta["status"], "differences_found")
        self.assertEqual(delta["changed_groups"], {"warnings": {"mcp_sha256": "old", "api_sha256": "changed"}})
        self.assertEqual(set(delta["changed_cases"]["case"]), {"settled"})
        self.assertEqual(delta["changed_native_artifacts"]["avl"], [
            {"artifact": ["case", "1", "commands.txt"], "mcp_sha256": "old", "api_sha256": "changed"},
        ])
        self.assertEqual(len(delta["changed_native_artifacts"]["flow5"]), 1)

    def test_bindings_reject_a_changed_capture_audit_or_attempt_before_opening_payloads(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            audit = root / "audit.json"
            attempt = root / "attempt.json"
            for artifact in (audit, attempt):
                artifact.write_bytes(b'{"original":true}')
            pin = compare.digest(audit.read_bytes())
            for artifact in (audit, attempt):
                artifact.write_bytes(b'{"original":false}')
            with self.assertRaisesRegex(ValueError, "Retained audit.json differs"):
                compare.ordinary_capture(root, "any-plan", pin)
            with self.assertRaisesRegex(ValueError, "Retained attempt.json differs"):
                compare.pilot_capture(root, pin)

    def test_ordinary_capture_checks_its_exact_mode_and_refuses_publication_artifact(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            private = root / "private"
            private.mkdir()
            encode = compare.transport.canonical
            mode = compare.study.ORDINARY
            plan = encode({"study_mode": mode})
            pin = compare.digest(plan)
            response = {"status": "completed"}
            header = {"record": "submission", "schema": compare.study.SCHEMA, "mode": mode,
                      "observer_checked_at_submission": True}
            artifacts = {"operator-plan.json": plan, "request.json": b"{}", "preview.json": b"{}",
                         "response.json": encode(response), "capture.jsonl": encode(header) + b"\n",
                         "wire.jsonl": b"\n".join(map(encode, ({"record": "ready", "mode": mode, "plan_sha256": pin},
                                                              {"record": "response", "result": response}))) + b"\n"}
            for name, raw in artifacts.items():
                (private / name).write_bytes(raw)
            audit = {"mode": mode, "status": "completed", "child_cleanup": "exited", "event_reconciliation": "passed",
                     "plan_sha256": pin,
                     "private_artifact_sha256": {name: compare.digest(raw) for name, raw in artifacts.items()}}
            audit_bytes = encode(audit)
            (root / "audit.json").write_bytes(audit_bytes)
            loaded, frames = compare.ordinary_capture(root, pin, compare.digest(audit_bytes))
            self.assertEqual(json.loads(loaded["response"]), response)
            self.assertEqual(frames[0]["kind"], "normal")
            replacement = encode(audit | {"mode": compare.study.FULL})
            (root / "audit.json").write_bytes(replacement)
            with self.assertRaisesRegex(ValueError, "unhooked ordinary API"):
                compare.ordinary_capture(root, pin, compare.digest(replacement))
            wrong_mode_plan = encode({"study_mode": compare.study.FULL})
            wrong_pin = compare.digest(wrong_mode_plan)
            wrong_wire = b"\n".join(map(encode, ({"record": "ready", "mode": mode, "plan_sha256": wrong_pin},
                                                        {"record": "response", "result": response}))) + b"\n"
            wrong_audit = encode(audit | {"plan_sha256": wrong_pin,
                                         "private_artifact_sha256": audit["private_artifact_sha256"] |
                                         {"operator-plan.json": wrong_pin, "wire.jsonl": compare.digest(wrong_wire)}})
            (private / "operator-plan.json").write_bytes(wrong_mode_plan)
            (private / "wire.jsonl").write_bytes(wrong_wire)
            (root / "audit.json").write_bytes(wrong_audit)
            with self.assertRaisesRegex(ValueError, "plan does not authorize"):
                compare.ordinary_capture(root, wrong_pin, compare.digest(wrong_audit))


if __name__ == "__main__":
    unittest.main()
