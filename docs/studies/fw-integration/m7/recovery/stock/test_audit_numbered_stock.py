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
                        native_numbered_anchors="anchors",
                        windows_release_checker_response="release-response", windows_release_checker_wait="release-checker-wait",
                        supervisor_terminal="terminal", operator="outside")
        holder = dict(pid=31, start_ticks=7, start_utc="start")
        supervisor = dict(pid=41, start_ticks=9)
        checker = dict(pid=51, start_filetime_100ns=audit.FILETIME_UNIX_EPOCH + 12_000)
        waiting = dict(operator_request_sha256="request", observer_admission_sha256="admission",
                       scope_plan_sha256="plan", registration_sha256="registration")
        self.documents = {
            "archive_input": {"roots": {"attempt": {"path": "/attempt"}, "watch": {"path": "/watch"},
                                        "outside": {"path": "/outside"}},
                              "refs": {"operator_request": "request", "accounting": "accounting", "finish": "finish",
                                       "closure": "windows-close", "host_exit": "host-exit", "outside_teardown": "windows-outside",
                                       "anchors": "anchors", "release": "windows-release",
                                       "observer_admission": "admission", "operators_release": "release-response",
                                       "release_armed": "release-armed", "release_ready": "release-ready",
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
                              supervisor=supervisor, invocation_id="invocation", group="/scope", utc_ns=1_100_000),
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
            "release-armed": dict(schema="fw-m7-stock-numbered-native-release-check-armed-v1",
                                  checker=checker.copy(), at_utc_ns=1_300_000, not_after_utc_ns=2_500_000, **waiting),
            "release-ready": dict(schema="fw-m7-stock-numbered-native-release-ready-v1", armed_sha256="release-armed",
                                  ready_utc_ns=1_400_000, not_after_utc_ns=2_000_000, **waiting),
            "release-response": dict(schema="fw-m7-stock-numbered-native-operators-live-v1", stage="release",
                                     checker=checker.copy(), registration_sha256="registration", started_utc_ns=1_500_000,
                                     observed_utc_ns=1_600_000, release_check_armed_sha256="release-armed",
                                     release_ready_sha256="release-ready"),
            "windows-release": dict(schema="fw-m7-stock-native-windows-release-v1", operator_request_sha256="request",
                                    scope_plan_sha256="plan", launch_approval_sha256="approval",
                                    registration_sha256="registration", at_unix_ms=1),
            "anchors": dict(schema="fw-m7-stock-numbered-native-anchor-v1", operator_request_sha256="request",
                            scope_plan_sha256="plan", launch_approval_sha256="approval", windows_release_sha256="windows-release",
                            windows_release_rendezvous=dict(
                armed_sha256="release-armed", ready_sha256="release-ready", response_sha256="release-response",
                checker=checker.copy()), fifo={name: {"utc_ns": stamp, "monotonic_before_ns": stamp,
                                                       "monotonic_after_ns": stamp + 10} for name, stamp in
                    (("write_lower", 1_700_000), ("write_upper", 1_800_000), ("fence_after", 1_900_000))}),
            "release-checker-wait": dict(schema="fw-m7-stock-numbered-native-release-check-wait-v1", checker=checker.copy(),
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
                              numbered_anchors_sha256="anchors", windows_accounting_check_sha256="accounting", native_power_shell_helpers=3,
                              native_git_sessions=11, heartbeat_archive={"ordered_sha256": "ordered", "count": 81},
                              detached_clock={"before": {"utc_ns": 13_000_000}},
                              windows_release_rendezvous={"response_sha256": "release-response",
                                                          "checker_wait_sha256": "release-checker-wait"})
        self.archive = SimpleNamespace(
            parse=self.parse, review=Mock(return_value=archive_result),
            utc_ns=lambda key: {"start": 1_000_000, "other start": 1_100_000, "release time": 12_000_000,
                                "cutoff": 1_000_000 + audit.ORDINARY_RESERVATION_NS,
                                "other cutoff": 1_000_001 + audit.ORDINARY_RESERVATION_NS}[key]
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

    def reseal(self, value):
        pin = sha256(audit.canonical(value)).hexdigest()
        self.documents[pin] = deepcopy(value)
        return pin

    def approve_checker_fixture(self, *, armed=None, ready=None, response=None, wait=None, anchors=None):
        rows = self.documents["archive_input"]["refs"]
        armed = deepcopy(armed or self.documents["release-armed"])
        ready = deepcopy(ready or self.documents["release-ready"])
        response = deepcopy(response or self.documents["release-response"])
        wait = deepcopy(wait or self.documents["release-checker-wait"])
        anchors = deepcopy(anchors or self.documents["anchors"])
        rows["release_armed"] = ready["armed_sha256"] = response["release_check_armed_sha256"] = self.reseal(armed)
        rows["release_ready"] = response["release_ready_sha256"] = self.reseal(ready)
        rows["operators_release"] = wait["response_sha256"] = self.reseal(response)
        rows["release_checker_wait"] = self.reseal(wait)
        anchors["windows_release_rendezvous"].update(armed_sha256=rows["release_armed"], ready_sha256=rows["release_ready"],
                                                     response_sha256=rows["operators_release"], checker=armed["checker"])
        rows["anchors"] = self.reseal(anchors)
        for name, key in (("native_completion_clock", "evidence_sha256"), ("native_release", "verified_evidence_sha256")):
            self.documents[name][key]["native_numbered_anchors"] = rows["anchors"]
        for name, key in (("response", "operators_release"), ("wait", "release_checker_wait")):
            evidence_key = "windows_release_checker_" + name
            self.documents["native_completion_clock"]["evidence_sha256"][evidence_key] = rows[key]
            self.documents["native_release"]["verified_evidence_sha256"][evidence_key] = rows[key]
        self.reseal_current_clock_and_release()
        self.archive.review.return_value["windows_release_rendezvous"] = {
            "response_sha256": rows["operators_release"], "checker_wait_sha256": rows["release_checker_wait"]}
        self.archive.review.return_value["numbered_anchors_sha256"] = rows["anchors"]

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

    def test_agreeing_request_and_completion_cannot_extend_the_ordinary_slot(self):
        self.documents["request"]["reservation_not_after_utc"] = "other cutoff"
        self.documents["native_completion_clock"]["holder_cutoff_utc"] = "other cutoff"
        self.reseal_current_clock_and_release()
        with self.assertRaisesRegex(ValueError, "holder generation or slot"):
            self.review()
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
        poll = deepcopy(self.documents["release-checker-wait"])
        poll["samples"][-1]["utc_ns"] = 11_500_000
        self.approve_checker_fixture(wait=poll)
        with self.assertRaisesRegex(ValueError, "out of order or outside"):
            self.review()
        self.archive.review.assert_not_called()

    def test_resealed_response_and_wait_swaps_leave_original_a_evidence_unchanged(self):
        self.approve_checker_fixture()
        self.review()
        self.archive.review.reset_mock()
        trusted = ("native_completion_clock", "native_release")
        approved_a = {key: deepcopy(self.refs[key]) for key in trusted}
        rows = self.documents["archive_input"]["refs"]
        originals = rows.copy()
        for swap in ("response", "wait", "both"):
            with self.subTest(swap=swap):
                response = deepcopy(self.documents[originals["operators_release"]])
                wait = deepcopy(self.documents[originals["release_checker_wait"]])
                if swap in {"response", "both"}:
                    response["observed_utc_ns"] += 200
                    rows["operators_release"] = self.reseal(response)
                    wait["response_sha256"] = rows["operators_release"]
                    anchors = deepcopy(self.documents[originals["anchors"]])
                    anchors["windows_release_rendezvous"]["response_sha256"] = rows["operators_release"]
                    rows["anchors"] = self.reseal(anchors)
                if swap in {"wait", "both"}:
                    wait["tool_wait_observed_utc_ns"] += 200
                rows["release_checker_wait"] = self.reseal(wait)
                manifest = deepcopy(self.documents["archive_input"])
                self.refs["archive_input"]["sha256"] = self.reseal(manifest)
                self.assertEqual({key: self.refs[key] for key in trusted}, approved_a)
                with self.assertRaisesRegex(ValueError, "substitutes.*response or wait"):
                    self.review()
                rows.update(originals)
        self.archive.review.assert_not_called()

    def test_resealed_checker_generation_must_be_born_after_approval_slot_and_linux_admission(self):
        for born in (900_000, 1_050_000):
            with self.subTest(born=born):
                armed, response, wait = (deepcopy(self.documents[name]) for name in
                                         ("release-armed", "release-response", "release-checker-wait"))
                for row in (armed, response, wait):
                    row["checker"]["start_filetime_100ns"] = audit.FILETIME_UNIX_EPOCH + born // 100
                self.approve_checker_fixture(armed=armed, response=response, wait=wait)
                with self.assertRaisesRegex(ValueError, "out of order or outside"):
                    self.review()
        self.archive.review.assert_not_called()

    def test_resealed_checker_requires_its_actual_generation(self):
        wait = deepcopy(self.documents["release-checker-wait"])
        wait["checker"]["start_filetime_100ns"] += 1
        self.approve_checker_fixture(wait=wait)
        with self.assertRaisesRegex(ValueError, "generation.*do not join"):
            self.review()
        self.archive.review.assert_not_called()

    def test_resealed_checker_response_and_wait_require_integer_in_slot_clocks(self):
        for invalid in (True, 3_000_000.0, 3_000_000.5):
            with self.subTest(invalid=invalid):
                wait = deepcopy(self.documents["release-checker-wait"])
                wait["tool_wait_observed_utc_ns"] = invalid
                self.approve_checker_fixture(wait=wait)
                with self.assertRaisesRegex(ValueError, "positive integer UTC"):
                    self.review()
        for stamp in (900_000, 1_000_000 + audit.ORDINARY_RESERVATION_NS):
            with self.subTest(stamp=stamp):
                wait = deepcopy(self.documents["release-checker-wait"])
                wait["tool_wait_observed_utc_ns"] = stamp - 200
                wait["samples"][0]["utc_ns"] = stamp - 100
                wait["samples"][1]["utc_ns"] = stamp
                self.approve_checker_fixture(wait=wait)
                with self.assertRaisesRegex(ValueError, "out of order or outside"):
                    self.review()
        response = deepcopy(self.documents["release-response"])
        response["observed_utc_ns"] = 1_600_000.0
        self.approve_checker_fixture(response=response)
        with self.assertRaisesRegex(ValueError, "positive integer UTC"):
            self.review()
        self.archive.review.assert_not_called()

    def test_resealed_checker_response_must_precede_fifo_write(self):
        anchors = deepcopy(self.documents["anchors"])
        anchors["fifo"]["write_lower"]["utc_ns"] = 1_550_000
        self.approve_checker_fixture(anchors=anchors)
        with self.assertRaisesRegex(ValueError, "FIFO.*out of order"):
            self.review()
        self.archive.review.assert_not_called()

    def test_resealed_fifo_anchor_cannot_replace_original_anchor_and_a_receipts(self):
        self.approve_checker_fixture()
        self.review()
        self.archive.review.reset_mock()
        rows = self.documents["archive_input"]["refs"]
        baseline = {name: deepcopy(self.refs[name]) for name in ("native_completion_clock", "native_release")}
        checker_pins = {key: rows[key] for key in ("operators_release", "release_checker_wait")}
        anchors = deepcopy(self.documents[rows["anchors"]])
        anchors["fifo"]["fence_after"]["utc_ns"] = 2_100_000
        rows["anchors"] = self.reseal(anchors)
        self.refs["archive_input"]["sha256"] = self.reseal(self.documents["archive_input"])
        self.archive.review.return_value["numbered_anchors_sha256"] = rows["anchors"]
        self.assertEqual({key: rows[key] for key in checker_pins}, checker_pins)
        self.assertEqual({key: self.refs[key] for key in baseline}, baseline)
        with self.assertRaisesRegex(ValueError, "independently retained original FIFO anchor"):
            self.review()
        self.archive.review.assert_not_called()

    def test_original_selected_fifo_must_precede_terminal_on_both_clocks_and_match_approval(self):
        for key, value in (("utc_ns", 2_100_000), ("monotonic_after_ns", 2_100_000), ("utc_ns", True)):
            with self.subTest(key=key, value=value):
                anchors = deepcopy(self.documents["anchors"])
                anchors["fifo"]["fence_after"][key] = value
                self.approve_checker_fixture(anchors=anchors)
                with self.assertRaisesRegex(ValueError, "precede the original Linux terminal|integer UTC"):
                    self.review()
        anchors = deepcopy(self.documents["anchors"])
        anchors["launch_approval_sha256"] = "another original approval"
        self.approve_checker_fixture(anchors=anchors)
        with self.assertRaisesRegex(ValueError, "generation.*do not join"):
            self.review()
        self.archive.review.assert_not_called()

    def test_declared_new_cohort_cannot_relabel_an_old_b06_d1(self):
        draft = {"comparison": binding("report", "report"), "comparison_input": binding("input", "input")}
        source = dict(schema="fw-m7-stock-compare-input-v3", wing="b06", registration_cohort_sha256=audit.COHORT_SHA,
                      observer_census_schema=audit.CENSUS_SCHEMA, ui_environment_sha256="e" * 64, ui_runtime_sha256="a" * 64,
                      d1={}, d2={})
        report = dict(schema="fw-m7-stock-direct-comparison-v3", wing="b06", registration_cohort_sha256=audit.COHORT_SHA,
                      registration_cohort_revision=audit.COHORT_REVISION, input_manifest_sha256="input",
                      prior_registration_cohort_sha256=audit.PRIOR_COHORT_SHA, observer_census_schema=audit.CENSUS_SCHEMA,
                      disposition="pending_independent_engineering_review",
                      proofs={arm: {"registration_sha256": value} for arm, value in audit.REGISTRATIONS["b06"].items()})
        mock_archive = SimpleNamespace(read_bound=lambda *args: audit.canonical(report), unique=dict,
                                       parse=lambda *args: source)
        self.assertEqual(audit.comparison_inputs(mock_archive, draft), (report, source))
        for row, key, bad in ((report, "prior_registration_cohort_sha256", "stale"),
                              (report, "observer_census_schema", "v1"),
                              (source, "observer_census_schema", "v1"),
                              (source, "ui_runtime_sha256", "bad")):
            with self.subTest(key=key, value=bad):
                original = row[key]
                row[key] = bad
                with self.assertRaisesRegex(ValueError, "fresh cohort"):
                    audit.comparison_inputs(mock_archive, draft)
                row[key] = original
        with self.subTest(encoding="noncanonical"):
            mock_archive.read_bound = lambda *args: json.dumps(report).encode()
            with self.assertRaisesRegex(ValueError, "fresh cohort"):
                audit.comparison_inputs(mock_archive, draft)
            mock_archive.read_bound = lambda *args: audit.canonical(report)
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
