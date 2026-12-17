"""Synthetic joins for the detached numbered Windows comparison audit."""

from pathlib import Path
import json
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock

import audit_numbered_stock as audit


def binding(name, digest):
    return {"path": "/" + name, "sha256": digest}


class AuditTests(TestCase):
    def setUp(self):
        self.refs = {name: binding(name, name) for name in
                     ("archive_input", "native_completion_clock", "native_release")}
        self.proof = {
            "launch_proofs": {"submit": {
                "approval_sha256": "approval", "plan_sha256": "plan", "operator_request_sha256": "request",
                "observer_admission_sha256": "admission", "operator_closure_sha256": "outside",
            }},
            "registration_sha256": "registration", "result_sha256": "result", "capture_sha256": "capture",
            "supervisor_receipts_sha256": {"submit": "terminal"}, "observer_closures_sha256": {"submit": "closure"},
        }
        self.source = {"capture_sha256": "capture", "supervision": {"submit": binding(
            "attempt/supervisor/supervisor-receipt.json", "terminal"
        ) | {"closure_sha256": "closure", "approval": binding("approval", "approval"), "operator_closure_sha256": "outside"}}}
        evidence = dict(windows_accounting="accounting", observer_closure="closure", controller_capture="capture",
                        native_sameboot="sameboot",
                        supervisor_terminal="terminal", operator="outside")
        self.documents = {
            "archive_input": {"roots": {"attempt": {"path": "/attempt"}},
                              "refs": {"operator_request": "request", "accounting": "accounting"}},
            "approval": dict(phase="submit", wing="b06", configuration="stock-direct-v1",
                             registration_sha256="registration", observer_admission_sha256="admission",
                             operator_request_sha256="request", plan_sha256="plan"),
            "accounting": dict(status="observed_clear", linux_supervisor_terminal_sha256="terminal",
                               linux_observer_closure_sha256="closure"),
            "request": dict(phase="submit", wing="b06", configuration="stock-direct-v1",
                            registration_sha256="registration", cohort={"sha256": "private-cohort"}),
            "sameboot": dict(schema="fw-m7-stock-private-native-continuity-check-v1",
                             operator_request_sha256="request", approval_sha256="approval", plan_sha256="plan",
                             supervisor_terminal_sha256="terminal", observer_closure_sha256="closure",
                             cohort_sha256="private-cohort", registration_sha256="registration",
                             windows_accounting_check_sha256="accounting"),
            "native_completion_clock": dict(schema="fw-m7-native-outside-completion-clock-v1", utc_ns=11,
                                           monotonic_before_ns=17, monotonic_after_ns=18, holder_start_utc="start",
                                           holder_cutoff_utc="cutoff", holder_pid=31, holder_start_ticks=7,
                                           evidence_sha256=evidence),
            "native_release": dict(schema="fw-m7-stock-native-outside-joined-review-v1", registration_consumed=True,
                                   outside_completion_clock_sha256="native_completion_clock",
                                   status="verified-ordinary-completed", registration_sha256="registration",
                                   operator_request_sha256="request", scope_plan_sha256="plan",
                                   launch_approval_sha256="approval", saved_result_sha256="result",
                                   verified_evidence_sha256=evidence.copy(), holder_release_utc="release time",
                                   holder_release_source="A operator confirmation"),
        }
        archive_result = dict(schema="fw-m7-stock-numbered-native-detached-archive-v1",
                              status="verified_numbered_windows_evidence", archive_input_sha256="archive_input",
                              registration_sha256="registration", operator_request_sha256="request",
                              scope_plan_sha256="plan", launch_approval_sha256="approval",
                              windows_accounting_check_sha256="accounting", native_power_shell_helpers=3,
                              native_git_sessions=11, heartbeat_archive={"ordered_sha256": "ordered", "count": 81},
                              detached_clock={"before": {"utc_ns": 13}})
        self.archive = SimpleNamespace(
            parse=lambda path, pin: self.documents[pin], review=Mock(return_value=archive_result),
            utc_ns=lambda key: {"start": 1, "release time": 12, "cutoff": 15}[key]
        )

    def review(self):
        return audit.review_arm(self.archive, "b06", "d1", self.refs, self.proof, self.source)

    def test_original_arm_and_release_join(self):
        result = self.review()
        self.assertEqual(result["archive_ordered_sha256"], "ordered")
        self.assertEqual(result["observer_admission_sha256"], "admission")
        self.assertEqual(result["native_git_sessions"], 11)
        self.assertNotIn("/attempt", str(result))
        self.archive.review.assert_called_once_with(Path("/archive_input"), "archive_input")

    def test_foreign_attempt_admission_and_release_hold_before_archive_replay(self):
        scenarios = (
            ("archive_input", "roots", {"attempt": {"path": "/different"}}),
            ("approval", "observer_admission_sha256", "different"),
            ("native_release", "status", "held"),
            ("native_release", "holder_release_source", "unconfirmed"),
            ("native_completion_clock", "monotonic_after_ns", 10),
            ("sameboot", "plan_sha256", "different"),
            ("native_release", "verified_evidence_sha256", {"windows_accounting": "different"}),
        )
        for document, key, replacement in scenarios:
            with self.subTest(document=document, key=key):
                original = self.documents[document][key]
                self.documents[document][key] = replacement
                with self.assertRaises(ValueError):
                    self.review()
                self.documents[document][key] = original
        self.archive.review.assert_not_called()

    def test_declared_new_cohort_cannot_relabel_an_old_b06_d1(self):
        draft = {"comparison": binding("report", "report"), "comparison_input": binding("input", "input")}
        source = {"schema": "fw-m7-stock-compare-input-v3", "wing": "b06", "registration_cohort_sha256": audit.COHORT_SHA}
        report = dict(schema="fw-m7-stock-direct-comparison-v3", wing="b06", registration_cohort_sha256=audit.COHORT_SHA,
                      registration_cohort_revision=audit.COHORT_REVISION, input_manifest_sha256="input",
                      disposition="pending_independent_engineering_review",
                      proofs={arm: {"registration_sha256": value} for arm, value in audit.REGISTRATIONS["b06"].items()})
        mock_archive = SimpleNamespace(read_bound=lambda *args: json.dumps(report).encode(), unique=dict,
                                       parse=lambda *args: source)
        self.assertEqual(audit.comparison_inputs(mock_archive, draft), (report, source))
        report["proofs"]["d1"]["registration_sha256"] = "f4baf37f0b7577f20ec4e9497bf96dba3b86f2d6a75c94538bd93f6cb20ba7d3"
        with self.assertRaisesRegex(ValueError, "fresh cohort"):
            audit.comparison_inputs(mock_archive, draft)

    def test_held_or_misattributed_detached_result_cannot_supply_windows_credit(self):
        capsule = self.archive.review.return_value
        for key, replacement in (("status", "held"), ("scope_plan_sha256", "another"),
                                 ("native_git_sessions", 10), ("launch_approval_sha256", "another")):
            with self.subTest(key=key):
                original = capsule[key]
                capsule[key] = replacement
                with self.assertRaisesRegex(ValueError, "detached"):
                    self.review()
                capsule[key] = original


if __name__ == "__main__":
    main()
