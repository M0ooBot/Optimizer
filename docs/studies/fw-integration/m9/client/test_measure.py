"""Offline checks of receipt timing, trace reconciliation and attempt accounting."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from measure import HERE, SCHEMA, ReceiptLog, attempt_report, band, campaign, canonical, decode, example, hash_bytes, object_sha, summarize_pairs, launch_binding


def fixture():
    root = HERE / "fixture"
    return (decode((root / "events.jsonl").read_bytes()),
            *(json.loads((root / name).read_bytes()) for name in ("request.json", "preview.json", "response.json")))


def frames(events, request, preview, result=None, *, kind="normal", delivery="ordinary"):
    header = dict(schema=SCHEMA, record="submission", at_ns=1_000_000_000, clock="monotonic_ns", kind=kind,
                  delivery=delivery, request_sha256=object_sha(request), preview_sha256=object_sha(preview))
    progress = [dict(record="event", at_ns=(n + 2) * 1_000_000_000, event=event) for n, event in enumerate(events)]
    reply = [dict(record="response", at_ns=(len(events) + 3) * 1_000_000_000, result_sha256=object_sha(result))] if result else []
    return [header, *progress, *reply]


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.events, self.request, self.preview, self.result = fixture()

    def server(self):
        return attempt_report(self.events, self.request, self.preview, self.result, server_only=True)

    def test_pinned_example_can_complete_without_qualifying_for_timing(self):
        result = example()
        self.assertEqual(result["status"], "completed")
        self.assertIn("synthetic_or_server_clock_only", result["exclusion_reasons"])
        self.assertEqual(result["work"]["native_retries_started"], 1)
        self.assertEqual(result["work"]["native_reuses"], 1)
        self.assertTrue(all(v is None for v in result["observations_s"].values()))

    def test_sample_capture_uses_client_clock_and_final_result_receipt(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "capture.jsonl"
            with patch("measure.monotonic_ns", side_effect=[k * 10**9 for k in range(1, len(self.events) + 3)]):
                with ReceiptLog(path, self.request, self.preview, kind="synthetic", delivery="ordinary") as log:
                    for event in self.events:
                        log.received(event)
                    log.response(self.result)
            observed = attempt_report(decode(path.read_bytes()), self.request, self.preview, self.result)
        self.assertEqual(observed["final_response_s"], 27.)
        self.assertEqual(observed["commit_event_s"], 26.)
        self.assertEqual(observed["observations_s"]["committed_receipt"], 27.)
        self.assertEqual(observed["observations_s"]["provisional_cg"], 23.)
        self.assertEqual(observed["observations_s"]["complete_cg"], 25.)
        self.assertIsNone(observed["observations_s"]["launch"])
        self.assertEqual(observed["observation_history"][2]["retraction"]["replacement_id"], "cg.2")
        self.assertIn("synthetic_or_server_clock_only", observed["exclusion_reasons"])

    def test_bad_retraction_retry_alias_and_counters_fail(self):
        clean = deepcopy(self.events)
        for index, field, value, reason in ((23, "replacement_id", "absent", "promised"),
                                            (19, "retry_of", "attempt-1", "Retry"),
                                            (7, "work_id", "unmatched", "reuse"),
                                            (11, "source_ids", ["attempt-2"], "unbound native")):
            with self.subTest(field=field):
                self.events = deepcopy(clean)
                self.events[index][field] = value
                with self.assertRaisesRegex(ValueError, reason):
                    self.server()
        self.events = clean
        self.events[7]["counters"]["native_processes_started"] += 1
        with self.assertRaisesRegex(ValueError, "work delta"):
            self.server()

    def test_client_regression_invalid_binding_and_unclosed_commit(self):
        args = self.request, self.preview, self.result
        capture = frames(self.events, *args)
        capture[2]["at_ns"] = 1
        with self.assertRaisesRegex(ValueError, "Nonmonotonic"):
            attempt_report(capture, *args)
        capture = frames(self.events, *args)
        capture[-1]["result_sha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "reply digest"):
            attempt_report(capture, *args)
        capture = frames(self.events[:10], self.request, self.preview)
        absent = attempt_report(capture, self.request, self.preview)
        self.assertEqual(absent["status"], "incomplete")
        self.assertEqual(absent["pending_attempts"], ["attempt-1", "attempt-2"])
        self.assertIn("no_completed_client_receipt", absent["exclusion_reasons"])

    def test_truncated_native_work_cannot_commit(self):
        terminal = dict(self.events[-1], sequence=11, counters=self.events[9]["counters"])
        with self.assertRaisesRegex(ValueError, "precedes cleanup"):
            attempt_report(self.events[:10] + [terminal], self.request, self.preview, server_only=True)

    def test_failed_and_partial_are_auditable_and_ineligible(self):
        failed = dict(self.events[0], sequence=2, event="not_started", reason_code="deadline_before_admission")
        observed = attempt_report(frames(self.events[:1] + [failed], self.request, self.preview), self.request, self.preview)
        self.assertEqual(observed["status"], "not_started")
        self.assertEqual(observed["terminal"]["reason_code"], "deadline_before_admission")
        terminal = dict(self.events[-1], sequence=20, status="partial", counters=self.events[18]["counters"])
        result = self.result
        result["status"] = "partial"
        result["work"]["actual"] = terminal["counters"]
        row = result["cases"][3]
        row.update(support="missing", reason_code="cutoff_before_retry")
        del row["source_ids"]
        result["gaps"].append(dict(case_id=row["case_id"], reason_code=row["reason_code"]))
        observed = attempt_report(frames(self.events[:19] + [terminal], self.request, self.preview, result),
                                  self.request, self.preview, result)
        self.assertEqual(observed["status"], "partial")
        self.assertIsNotNone(observed["observations_s"]["committed_receipt"])
        self.assertIn("no_completed_client_receipt", observed["exclusion_reasons"])

    def test_structured_not_started_reply_binds_to_terminal_without_committing(self):
        terminal = dict(self.events[0], sequence=2, elapsed_s=.02, event="not_started", reason_code="deadline_before_work")
        events = [self.events[0], terminal]
        result = dict(engine=self.preview["engine"], configuration=self.preview["configuration"]["id"],
                      revision=self.preview["revision"], status="not_started", reason_code=terminal["reason_code"],
                      reason="The request deadline passed during snapshot and planning", run_id=None, result=None,
                      work={"actual": terminal["counters"].copy()}, timing={})

        def audit(reply, trace=events):
            capture = frames(trace, self.request, self.preview, reply)
            return attempt_report(capture, self.request, self.preview, reply)

        observed = audit(result)
        self.assertEqual(observed["status"], "not_started")
        self.assertEqual(observed["terminal"]["reason_code"], "deadline_before_work")
        self.assertIsNotNone(observed["final_response_s"])
        self.assertIsNone(observed["commit_event_s"])
        self.assertIsNone(observed["observations_s"]["committed_receipt"])
        self.assertIsNone(observed["target_miss_s"]["committed_receipt"])
        self.assertIn("no_completed_client_receipt", observed["exclusion_reasons"])

        for field, value in (("status", "completed"), ("reason_code", "different"), ("revision", "other"),
                             ("configuration", "different-v1"), ("run_id", "committed"), ("result", "saved.json")):
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, "Not-started response differs"):
                    audit(result | {field: value})
        changed = deepcopy(result)
        changed["work"]["actual"]["native_processes_started"] = 1
        with self.assertRaisesRegex(ValueError, "Not-started work ledger differs"):
            audit(changed)

        geometry = self.events[:5]
        after_geometry = dict(terminal, sequence=6, elapsed_s=.05, counters=geometry[-1]["counters"])
        prepared = result | {"work": {"actual": after_geometry["counters"]}}
        observed = audit(prepared, [*geometry, after_geometry])
        self.assertEqual(observed["status"], "not_started")
        self.assertIsNotNone(observed["observations_s"]["geometry"])
        self.assertIsNone(observed["observations_s"]["committed_receipt"])

        for prefix_length in (6, 7):
            prefix = self.events[:prefix_length]
            invalid_terminal = dict(terminal, sequence=prefix_length + 1, elapsed_s=.07,
                                    counters=prefix[-1]["counters"])
            invalid_result = result | {"work": {"actual": invalid_terminal["counters"]}}
            with self.subTest(prefix_length=prefix_length):
                with self.assertRaisesRegex(ValueError, "work beyond geometry preparation"):
                    audit(invalid_result, [*prefix, invalid_terminal])

    def test_false_complete_cg_fails_even_when_cited_subset_is_accounted(self):
        events = deepcopy(self.events[:14])
        false_cg = dict(self.events[-2], sequence=15, elapsed_s=0.15, source_ids=["grid.forward.off"],
                        counters=events[-1]["counters"])
        with self.assertRaisesRegex(ValueError, "missing accounted grid or cruise"):
            attempt_report(events + [false_cg], self.request, self.preview, server_only=True)

    def test_wrong_milestone_phase_and_mismatched_declaration_fail(self):
        clean = deepcopy(self.events)
        for index, milestone, sources in ((4, "geometry", ["absent"]),
                                          (17, "launch", ["geometry"]),
                                          (17, "launch", ["launch.initial.full"]),
                                          (24, "complete_cg", ["geometry"])):
            self.events = deepcopy(clean)
            self.events[index].update(milestone=milestone, source_ids=sources)
            with self.subTest(milestone=milestone, sources=sources):
                with self.assertRaisesRegex(ValueError, "applicable case evidence"):
                    self.server()
        self.events = clean
        self.request["arguments"]["mission_declaration"]["low_speed"]["speed_m_s"] = 99
        with self.assertRaisesRegex(ValueError, "speed has no matching preview case"):
            self.server()

    def test_launch_speed_and_stable_role_are_bound(self):
        self.assertEqual(self.server()["declared_launch_cases"], {"initial": ["launch.initial.full"]})
        point = self.request["arguments"]["mission_declaration"]["launch"][0]
        point["speed_m_s"] = 9
        with self.assertRaisesRegex(ValueError, "Declared launch speed for initial differs"):
            self.server()
        point["speed_m_s"] = 8
        point["id"] = "established"
        with self.assertRaisesRegex(ValueError, "preview role initial is absent"):
            self.server()

    def test_explicit_launch_identity_and_opaque_preview_exclusion(self):
        launch = {"category": "launch", "condition": {"launch_id": "initial", "speed_m_s": 8}}
        declaration = {"launch": [{"id": "initial", "speed_m_s": 8}]}
        self.assertEqual(launch_binding(declaration, {"opaque": launch}), ({"initial": ["opaque"]}, []))
        launch["condition"]["launch_id"] = "other"
        with self.assertRaisesRegex(ValueError, "Conflicting preview launch identity"):
            launch_binding(declaration, {"launch.initial.full": launch})
        launch["condition"].pop("launch_id")
        preview = deepcopy(self.preview)
        row = next(row for row in preview["cases"] if row["category"] == "launch")
        row["condition"].pop("speed_m_s")
        initial_events = self.events[:5]
        data = frames(initial_events, self.request, preview)
        result = attempt_report(data, self.request, preview)
        self.assertIn("declared_launch_unbound_to_preview", result["exclusion_reasons"])
        self.assertEqual(result["unbound_launch"], ["no preview speed for launch.initial.full"])

    def test_summary_keeps_pair_arithmetic_and_absolute_misses_distinct(self):
        samples = [dict(baseline={"committed_receipt": 700}, candidate={"committed_receipt": 340}),
                   dict(baseline={"committed_receipt": 710}, candidate={"committed_receipt": 330}),
                   dict(baseline={"committed_receipt": 750}, candidate={"committed_receipt": 320})]
        result = summarize_pairs(samples)["committed_receipt"]
        self.assertEqual(result["seconds_change"]["median"], -380)
        self.assertEqual(result["absolute_miss_s"]["candidate"]["median"], 30)
        self.assertEqual(result["band"], "resolution_or_explicit_approval")

    def test_advancement_band_edges(self):
        self.assertEqual([band(v) for v in (-4.99, -5., 9.99, 10., -20., 20.01)],
                         ["normal_variation", "review", "review", "investigation_and_justification",
                          "investigation_and_justification", "resolution_or_explicit_approval"])


class CampaignTests(unittest.TestCase):
    def test_alternation_pairs_and_exclusion_preserve_attempts(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)

            def write(name, payload):
                (root / name).write_bytes(payload)
                return dict(path=name, sha256=hash_bytes(payload))

            arms = {"baseline": {"configuration_fingerprint": "0" * 64},
                    "candidate": {"configuration_fingerprint": "1" * 64}}
            rounds = ["cold", "warm-1", "warm-2", "warm-3"]
            protocol = dict(revision="standalone-test-rev", design_folder="example-wing", starting_arm="baseline",
                            rounds=rounds, pair_parity={})
            manifest = dict(schema="fw-m9-client-campaign-v1", arms=arms, workloads={"standalone": protocol}, attempts=[])
            for group, name in enumerate(rounds):
                order = tuple(arms) if group % 2 == 0 else tuple(reversed(arms))
                hashes = {}
                for variant in order:
                    label = f"{name}-{variant}"
                    events, request, preview, response = fixture()
                    request["arguments"]["candidate_revision"] = preview["revision"] = response["revision"] = protocol["revision"]
                    request["arguments"]["mission_declaration"]["revision"] = protocol["revision"]
                    preview["configuration"]["fingerprint"] = response["configuration"]["fingerprint"] = arms[variant]["configuration_fingerprint"]
                    response["run_id"] = events[-1]["run_id"] = label
                    response["evidence"]["result"] = response["result"] = events[-1]["result"] = f"runs/{label}/result.json"
                    hashes[variant] = object_sha(response)
                    records = frames(events, request, preview, response)
                    if variant == "baseline":
                        for row in records[1:]:
                            row["at_ns"] *= 2
                    paths = {key: write(f"{label}.{key}.json", canonical(doc)) for key, doc in
                             (("request", request), ("preview", preview), ("result", response))}
                    paths["capture"] = write(f"{label}.jsonl", b"\n".join(map(canonical, records)))
                    manifest["attempts"].append(dict(id=label, workload="standalone", round=name, arm=variant,
                                                     started_utc_ns=len(manifest["attempts"]), artifacts=paths))
                protocol["pair_parity"][name] = write(f"{name}.parity.json", canonical(dict(
                    decision="passed", synthetic=False, result_sha256=[hashes["baseline"], hashes["candidate"]])))
            filename = root / "manifest.json"
            filename.write_bytes(canonical(manifest))
            paired = campaign(filename)["workloads"]["standalone"]
            self.assertFalse(paired["timing_sample_complete"])
            self.assertEqual(paired["usable_warm_pairs"], 0)
            self.assertEqual(paired["warm"], {})
            self.assertIn("awaiting_reviewed_direct_handoff", paired["pairs"][0]["exclusion_reasons"])
            self.assertTrue(any("synthetic_or_server_clock_only" in r for r in paired["pairs"][0]["exclusion_reasons"]))
            binding = dict(schema="fw-m9-direct-timing-approval-v1", decision="approved", handoff="DIRECT",
                           handoff_commit="1" * 40, service_revision="2" * 40, service_package_sha256="3" * 64,
                           manifest_sha256=hash_bytes(filename.read_bytes()))
            signed_input = write("approval.json", canonical(binding))
            pinned = campaign(filename, root / signed_input["path"], signed_input["sha256"])
            self.assertIsNotNone(pinned["direct_approval"])
            self.assertFalse(pinned["workloads"]["standalone"]["timing_sample_complete"])
            distrust = campaign(filename, root / signed_input["path"], "0" * 64)
            self.assertIn("approval", distrust["timing_eligibility_error"])
            capture = manifest["attempts"][-2]["artifacts"]["capture"]["path"]
            (root / capture).write_bytes(b"{}\n")
            checked = campaign(filename)
            self.assertEqual(len(checked["attempts"]), 8)
            self.assertEqual(checked["attempts"][-2]["audit"]["status"], "invalid_capture")
            self.assertFalse(checked["workloads"]["standalone"]["timing_sample_complete"])
            self.assertEqual(checked["workloads"]["standalone"]["usable_warm_pairs"], 0)


if __name__ == "__main__":
    unittest.main()
