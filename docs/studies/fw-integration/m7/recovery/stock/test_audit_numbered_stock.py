"""Synthetic joins for the detached numbered Windows comparison audit."""

from copy import deepcopy
from hashlib import sha256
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
                     ("archive_input", "native_completion_clock", "native_release", "native_pidfd_exit", "native_linux_postexit")}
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
                        native_sameboot="sameboot", pidfd_exit="native_pidfd_exit", linux_postexit="native_linux_postexit",
                        supervisor_terminal="terminal", operator="outside")
        holder = dict(pid=31, start_ticks=7, start_utc="start")
        supervisor = dict(pid=41, start_ticks=9)
        self.documents = {
            "archive_input": {"roots": {"attempt": {"path": "/attempt"}, "watch": {"path": "/watch"},
                                        "outside": {"path": "/outside"}},
                              "refs": {"operator_request": "request", "accounting": "accounting", "finish": "finish",
                                       "closure": "windows-close", "host_exit": "host-exit", "outside_teardown": "windows-outside",
                                       "observer_admission": "admission", "operators_release": "release-response",
                                       "release_checker_wait": "release-checker-wait"}},
            "approval": dict(phase="submit", wing="b06", configuration="stock-direct-v1",
                             registration_sha256="registration", observer_admission_sha256="admission",
                             operator_request_sha256="request", plan_sha256="plan", supervisor=supervisor,
                             invocation_id="invocation", unit="unit"),
            "accounting": dict(status="observed_clear", linux_supervisor_terminal_sha256="terminal",
                               linux_observer_closure_sha256="closure"),
            "request": dict(phase="submit", wing="b06", configuration="stock-direct-v1",
                            registration_sha256="registration", cohort={"sha256": "private-cohort"},
                            holder=holder.copy(), reservation_not_after_utc="cutoff"),
            "sameboot": dict(schema="fw-m7-stock-private-native-continuity-check-v1",
                             operator_request_sha256="request", approval_sha256="approval", plan_sha256="plan",
                             supervisor_terminal_sha256="terminal", observer_closure_sha256="closure",
                             cohort_sha256="private-cohort", registration_sha256="registration",
                             windows_accounting_check_sha256="accounting",
                             after_close={"epoch": dict(boot_id="boot", utc_ns=10_500_000,
                                                        monotonic_before_ns=10_550_000, monotonic_after_ns=10_600_000)}),
            "outside": dict(status="observed_clear", supervisor_receipt_sha256="terminal", closure_sha256="closure",
                            registration_sha256="registration", plan_sha256="plan", unit="unit",
                            observer_admission_sha256="admission", operator_request_sha256="request",
                            verified_at_monotonic_s=.0105),
            "plan": dict(holder=holder.copy(), schema="fw-m7-stock-supervisor-plan-v1", mode="submit",
                         registration_sha256="registration", cgroup={"path": "/scope"},
                         trusted_development={"admission_sha256": "admission"}),
            "admission": dict(schema="fw-m7-stock-observer-admission-v1", holder={"pid": 31, "start_ticks": 7},
                              supervisor=supervisor, invocation_id="invocation", group="/scope"),
            "terminal": dict(mode="submit", plan_sha256="plan", registration_sha256="registration", utc_ns=2_000_000,
                             at_ns=2_000_000, result=dict(status="completed", cleanup_verified=True, exit_code=0)),
            "closure": dict(status="observed_clear", issue=None, processes_remaining=[], supervisor=supervisor,
                            invocation_id="invocation", terminal_sha256="terminal", admission_sha256="admission",
                            utc_ns=3_000_000, at_ns=3_000_000),
            "native_pidfd_exit": dict(schema="fw-m7-exit-watch-observed-v1", supervisor=supervisor,
                                     invocation_id="invocation", admission_sha256="admission", plan_sha256="plan",
                                     boot_id="boot", clock=dict(utc_ns=3_000_000, monotonic_before_ns=3_000_000,
                                                                monotonic_after_ns=3_010_000)),
            "native_linux_postexit": dict(schema="fw-m7-stock-renewed-native-outside-linux-cleanup-v1", boot_id="boot",
                                          status="scope-and-known-generations-absent", observer_reported_status="observed_clear",
                                          supervisor_generation=supervisor, invocation_id="invocation", source_scope="/scope",
                                          observer_admission_sha256="admission", supervisor_terminal_sha256="terminal",
                                          observer_closure_sha256="closure", pidfd_observed_sha256="native_pidfd_exit",
                                          scans=[dict(group_present=False, known_remaining=[],
                                                      at_utc_ns=value, at_monotonic_ns=value)
                                                 for value in (4_000_000, 4_500_000)]),
            "finish": dict(linux_observer_exit=0, linux_supervisor_terminal_sha256="terminal",
                           linux_observer_closure_sha256="closure", at_unix_ms=4),
            "windows-close": dict(status="observed_clear", linux_finish_sha256="finish", at_unix_ms=5),
             "host-exit": dict(exit_code=0, exit_unix_ms=6),
            "windows-outside": dict(observer_actual_exit_code=0, observer_actual_exit_utc_ns=7_000_000,
                            observer_wait_observed_utc_ns=8_000_000,
                            samples=[dict(utc_ns=value, known_pid_present=[], unreadable_candidates=0)
                                     for value in (9_000_000, 10_000_000)]),
            "release-checker-wait": dict(schema="fw-m7-stock-numbered-native-release-check-wait-v1",
                                         registration_sha256="registration", response_sha256="release-response",
                                         actual_tool_exit_code=0, tool_wait_observed_utc_ns=3_000_000,
                                         samples=[dict(utc_ns=value, original_absent=True, possible_survivor=False)
                                                  for value in (3_100_000, 3_200_000)]),
            "native_completion_clock": dict(schema="fw-m7-native-outside-completion-clock-v1", utc_ns=11_000_000,
                                           monotonic_before_ns=11_000_000, monotonic_after_ns=11_200_000, holder_start_utc="start",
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
                              detached_clock={"before": {"utc_ns": 13_000_000}},
                              windows_release_rendezvous={"checker_wait_sha256": "release-checker-wait"})
        self.archive = SimpleNamespace(
            parse=self.parse, review=Mock(return_value=archive_result),
            utc_ns=lambda key: {"start": 1_000_000, "other start": 1_100_000, "release time": 12_000_000,
                                "cutoff": 15_000_000, "other cutoff": 16_000_000}[key]
        )

    def parse(self, path, pin):
        value = self.documents[pin]
        if len(pin) == 64:
            self.assertEqual(sha256(audit.canonical(value)).hexdigest(), pin)
        return value

    def reseal_current_clock_and_release(self):
        for name in ("native_completion_clock", "native_release"):
            value = deepcopy(self.documents[name])
            if name == "native_release":
                value["outside_completion_clock_sha256"] = self.refs["native_completion_clock"]["sha256"]
            pin = sha256(audit.canonical(value)).hexdigest()
            self.documents[pin] = value
            self.refs[name]["sha256"] = pin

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

    def test_resealed_foreign_holder_or_changed_slot_bound_is_rejected(self):
        clock = self.documents["native_completion_clock"]
        scenarios = (("holder_pid", 42), ("holder_start_ticks", 8), ("holder_start_utc", "other start"),
                     ("holder_cutoff_utc", "other cutoff"))
        for key, replacement in scenarios:
            with self.subTest(key=key):
                old = clock[key]
                clock[key] = replacement
                self.reseal_current_clock_and_release()
                with self.assertRaisesRegex(ValueError, "holder generation or slot"):
                    self.review()
                clock[key] = old
        self.archive.review.assert_not_called()

    def test_resealed_premature_completion_compared_to_each_original_closure(self):
        clock = self.documents["native_completion_clock"]
        for utc, message in ((4_200_000, "original Linux"), (9_500_000, "original Windows")):
            with self.subTest(utc=utc):
                clock["utc_ns"] = utc
                self.reseal_current_clock_and_release()
                with self.assertRaisesRegex(ValueError, message):
                    self.review()
        self.archive.review.assert_not_called()

    def test_resealed_late_operator_closure_cannot_predate_completion(self):
        operator = deepcopy(self.documents["outside"])
        operator["verified_at_monotonic_s"] = .0115
        pin = sha256(audit.canonical(operator)).hexdigest()
        self.documents[pin] = operator
        self.proof["launch_proofs"]["submit"]["operator_closure_sha256"] = pin
        self.source["supervision"]["submit"]["operator_closure_sha256"] = pin
        self.documents["native_completion_clock"]["evidence_sha256"]["operator"] = pin
        self.documents["native_release"]["verified_evidence_sha256"]["operator"] = pin
        self.reseal_current_clock_and_release()
        with self.assertRaisesRegex(ValueError, "operator closure.*after outside completion"):
            self.review()
        self.archive.review.assert_not_called()

    def test_resealed_premature_monotonic_completion_before_original_operator_check(self):
        clock = self.documents["native_completion_clock"]
        clock["monotonic_before_ns"] = 10_300_000
        clock["monotonic_after_ns"] = 10_350_000
        self.reseal_current_clock_and_release()
        with self.assertRaisesRegex(ValueError, "operator closure.*after outside completion"):
            self.review()
        self.archive.review.assert_not_called()

    def test_late_windows_checker_absence_cannot_follow_a_completion(self):
        poll = self.documents["release-checker-wait"]
        poll["samples"][-1]["utc_ns"] = 11_500_000
        pin = sha256(audit.canonical(poll)).hexdigest()
        self.documents[pin] = poll
        self.documents["archive_input"]["refs"]["release_checker_wait"] = pin
        with self.assertRaisesRegex(ValueError, "original Windows release checker wait"):
            self.review()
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
