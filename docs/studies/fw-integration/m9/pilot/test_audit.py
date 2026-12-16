"""Synthetic launcher capture around pinned public B19 client events. No service starts."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import audit
import public_m7


def encoded(document):
    return audit.transport.canonical(document)


def jsonl(documents):
    return b"".join(encoded(row) + b"\n" for row in documents)


class PilotAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.members = public_m7.direct_members()

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.samples_path = self.root / "private-samples.jsonl"
        self.scheduler_path = self.root / "private-scheduler.json"
        self.private = "/home/private-operator/do-not-publish"
        self.request_raw = self.members[f"{public_m7.DIRECT_SCREEN}/request.json"]
        self.preview_raw = self.members[f"{public_m7.DIRECT_PREVIEW}/response.json"]
        request, result, events, receipt = public_m7.exchange(self.members, public_m7.DIRECT_SCREEN)
        preview = json.loads(self.preview_raw)
        self.scheduler = {"events": {"pool": [dict(event=f"pool_{kind}", job=self.private, at=tick)
                                                for tick, kind in enumerate(("submit", "start", "finish"))]}}
        self.scheduler_path.write_bytes(encoded(self.scheduler))
        result["scheduler_evidence"]["sha256"] = self.hash(encoded(self.scheduler))
        for case in result["cases"]:
            if "reason_code" in case and case["reason_code"] is None:
                del case["reason_code"]
        self.result_raw = encoded(result)
        arm = dict(method=audit.transport.STOCK_METHOD,
                   stock_executable=dict(sha256=audit.transport.STOCK_SHA, path=self.private),
                   wheel=dict(sha256=audit.transport.CORRECTED_WHEEL, path=self.private),
                   package_model_sha256=result["bindings"]["model_sha256"],
                   dependency_paths=dict(sha256="a" * 64, path=self.private), flow5=dict(libraries=[{}, {}, {}]))
        workload = dict(id="b19", starting_arm="baseline", input_hashes=result["bindings"]["input_hashes"],
                        arms={"baseline": dict(request=dict(sha256=self.hash(self.request_raw), path=self.private),
                                               preview=dict(sha256=self.hash(self.preview_raw), path=self.private))})
        plan = dict(schema=audit.transport.PLAN_SCHEMA, purpose=audit.transport.PILOT_PURPOSE,
                    handoff=dict(name="DIRECT", commit=audit.transport.DIRECT_HANDOFF,
                                 service_revision=audit.transport.CORRECTED_SERVICE),
                    arms={"baseline": arm}, workloads=[workload])
        self.plan_raw = encoded(plan) + b"\n"
        self.plan_sha = self.hash(self.plan_raw)
        self.begin = 5_000_000_000
        self.finish = self.begin + round(receipt["received_s"] * 1e9)
        epoch = 30_000_000_000
        root, clock = 111, "test-clock"
        self.identity = dict(pid=root, start_ticks=12345)
        self.header = dict(record="header", schema=audit.sample.SCHEMA, roots=[self.identity],
                           observer_affinity_cpus=[19], budget_mib=12288, interval_ns=500_000_000,
                           monotonic_origin_ns=self.begin - 1_000_000_000)
        self.sample_rows = [self.sample(self.begin - 800_000_000), self.sample(self.begin + 500_000_000),
                            self.sample(self.finish - 100_000_000), self.sample(self.finish + 900_000_000, absent=True)]
        self.resource_end = dict(record="end", state="tracked_processes_absent")
        self.received = []
        self.wire = []
        for original in events:
            event = {key: val for key, val in original.items() if key != "received_s"}
            entry = dict(at_ns=self.begin + round(original["received_s"] * 1e9), raw_message=encoded(event).decode())
            self.wire.append(entry)
            self.received.append(dict(record="event", **entry, event=event))
        self.capture = [dict(record="submission", at_ns=self.begin, schema=audit.measure.SCHEMA,
                             clock="monotonic_ns", clock_id=clock, kind="normal", delivery="ordinary",
                             request_sha256=audit.measure.object_sha(request), preview_sha256=audit.measure.object_sha(preview)),
                        *self.received, dict(record="response", at_ns=self.finish, result_sha256=self.hash(self.result_raw))]
        common = dict(workload="b19", arm="baseline")
        attempt = dict(**common, id=audit.ATTEMPT, round="cold")
        self.boundaries = [
            dict(event="campaign_start", at_ns=self.begin - 500_000_000, client_pid=root, clock_id=clock),
            dict(event="server_start", at_ns=self.begin - 450_000_000, **common),
            dict(event="server_ready", at_ns=self.begin - 50_000_000, **common),
            dict(event="submission", at_ns=self.begin, utc_ns=epoch, **attempt),
            dict(event="response", at_ns=self.finish, status="completed", **attempt),
            dict(event="cleanup_start", at_ns=self.finish + 50_000_000, **common),
            dict(event="cleanup_end", at_ns=self.finish + 100_000_000, **common),
            dict(event="campaign_end", at_ns=self.finish + 110_000_000, client_pid=root, clock_id=clock),
        ]
        self.attempt = dict(**attempt, status="completed", started_utc_ns=epoch, failure=None, wire_errors=[])
        self.index = dict(schema="fw-m9-transport-capture-v1", purpose=audit.transport.PILOT_PURPOSE,
                          clock_id=clock, plan_sha256=self.plan_sha, eligible_timing_claim=False,
                          not_run=[], cleanup_failed=False, attempts=[self.attempt])

    hash = staticmethod(audit.measure.hash_bytes)

    def sample(self, timestamp, *, absent=False):
        processes = [] if absent else [self.identity | dict(relation="root", identity_verified=True,
                                                            affinity_cpu_ranges=[[0, 7]])]
        return dict(record="sample", started_monotonic_ns=timestamp, finished_monotonic_ns=timestamp + 100_000,
                    roots=[self.identity | {"state": "absent" if absent else "present"}], processes=processes,
                    observer_in_sampled_tree=False, complete_sample=not absent, scan_complete=True,
                    sampled_tree_rss_mib=None if absent else 8500, known_rss_subtotal_mib=None if absent else 8500,
                    budget_minus_rss_mib=None if absent else 3788, budget_minus_rss_and_unused_claims_mib=None,
                    cadence_slots_missed=0, host=dict(available_mib=15333))

    def materialize(self):
        blobs = dict(operator_plan=self.plan_raw, request=self.request_raw, preview=self.preview_raw,
                     capture=jsonl(self.capture), wire=jsonl(self.wire), boundaries=jsonl(self.boundaries),
                     server_log=self.private.encode())
        if self.result_raw is not None:
            blobs["result"] = self.result_raw
        self.attempt["artifacts"] = {key: dict(path=audit.FILES[key].as_posix(), sha256=self.hash(blobs[key]))
                                     for key in ("request", "preview", "capture", "result") if key in blobs}
        self.attempt["wire_capture"] = dict(path=audit.FILES["wire"].as_posix(), sha256=self.hash(blobs["wire"]))
        blobs.update(attempt=encoded(self.attempt) + b"\n", capture_index=encoded(self.index) + b"\n")
        for key, raw in blobs.items():
            path = self.root / audit.FILES[key]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.samples_path.write_bytes(jsonl([self.header, *self.sample_rows, self.resource_end]))

    def audit(self, *, scheduler=False, expected=None):
        report = audit.audit(self.root, self.samples_path, self.plan_sha if expected is None else expected,
                             19, self.scheduler_path if scheduler else None)
        self.assertNotIn(self.private, json.dumps(report, allow_nan=False))
        self.assertEqual(report["eligible_service_timing_pairs"], 0)
        self.assertFalse(report["eligible_timing_claim"])
        return report

    def test_archived_events_inside_synthetic_launcher_round_trip(self):
        self.materialize()
        report = self.audit(scheduler=True)
        self.assertEqual(report["issues"], [])
        self.assertTrue(report["reconciled"])
        self.assertTrue(report["resources"]["sampled_tree_cleanup_confirmed"])
        self.assertEqual(report["resources"]["request"]["complete_samples"], 2)
        self.assertEqual(report["resources"]["request"]["peak_sampled_tree_rss_mib"], 8500)
        self.assertEqual(report["client"]["external_work_by_method"]["avl"]["process_starts"], 275)
        self.assertEqual(report["client"]["vsm_library_calls"], 17)
        self.assertAlmostEqual(report["client"]["response_after_commit_s"], 6.828970893, places=7)
        self.assertEqual(set(report["count_deltas_vs_m7_direct"]["work"].values()), {0})
        self.assertEqual(report["scheduler"]["pool_dispatches"], 1)
        self.assertEqual(report["original_sha256"]["server_log"], self.hash(self.private.encode()))

    def test_original_byte_and_independent_plan_changes(self):
        self.materialize()
        self.assertIn("reviewed_plan_digest_mismatch", self.audit(expected="0" * 64)["issues"])
        wire = self.root / audit.FILES["wire"]
        wire.write_bytes(wire.read_bytes() + b" ")
        self.assertIn("attempt_artifact_digest_mismatch", self.audit()["issues"])

    def test_rehashed_wire_and_boundary_mutations_still_fail(self):
        self.wire[2]["at_ns"] += 1
        self.materialize()
        self.assertIn("raw_wire_mismatch", self.audit()["issues"])
        self.wire[2]["at_ns"] -= 1
        self.boundaries[3]["at_ns"] += 1
        self.materialize()
        self.assertIn("submission_boundary_mismatch", self.audit()["issues"])

    def test_observer_root_and_restoration_are_checked(self):
        header = deepcopy(self.header)
        self.header["roots"][0] = dict(pid=522, start_ticks=12)
        self.materialize()
        self.assertIn("resource_header_mismatch", self.audit()["issues"])
        self.header = header
        self.resource_end["state"] = "observer_stopped"
        self.materialize()
        self.assertIn("observer_cleanup_unconfirmed", self.audit()["issues"])

    def test_observer_value_cannot_spill_private_path(self):
        self.sample_rows[1]["sampled_tree_rss_mib"] = self.private
        self.sample_rows[2]["sampled_tree_rss_mib"] = self.private
        self.materialize()
        self.assertIn("invalid_resource_numeric_value", self.audit()["issues"])
        self.assertEqual(self.audit()["original_sha256"]["resource_samples"], self.hash(self.samples_path.read_bytes()))

    def test_blocked_dispatch_and_missing_index_stay_auditable(self):
        blocked = dict(record="dispatch_blocked", at_ns=self.begin, reason=self.private)
        self.capture, self.wire, self.result_raw = [blocked], [], None
        self.attempt.update(status="transport_failed", started_utc_ns=None, failure=self.private)
        self.boundaries[3].update(event="dispatch_blocked", status="transport_failed")
        self.boundaries.pop(4)
        self.materialize()
        report = self.audit()
        self.assertEqual(report["client"]["status"], "dispatch_blocked")
        self.assertEqual(report["issues"], ["pilot_incomplete"])
        (self.root / audit.FILES["capture_index"]).unlink()
        report = self.audit()
        self.assertIn("missing_capture_index", report["issues"])
        self.assertIn("capture", report["original_sha256"])

    def test_transport_and_scheduler_cleanup_failures_are_visible(self):
        self.index["cleanup_failed"] = True
        self.boundaries[-2]["event"] = "cleanup_failed"
        self.materialize()
        self.scheduler_path.write_bytes(b"wrong " + self.private.encode())
        report = self.audit(scheduler=True)
        self.assertFalse(report["transport_cleanup_confirmed"])
        self.assertIn("transport_cleanup_failed", report["issues"])
        self.assertIn("scheduler_digest_mismatch", report["issues"])

    def test_corrected_reason_code_and_scheduler_order(self):
        result = json.loads(self.result_raw)
        next(case for case in result["cases"] if case["support"] == "direct")["reason_code"] = None
        self.scheduler["events"]["pool"][2]["at"] = 0
        scheduler_raw = encoded(self.scheduler)
        self.scheduler_path.write_bytes(scheduler_raw)
        result["scheduler_evidence"]["sha256"] = self.hash(scheduler_raw)
        self.result_raw = encoded(result)
        self.capture[-1]["result_sha256"] = self.hash(self.result_raw)
        self.materialize()
        report = self.audit(scheduler=True)
        self.assertEqual(report["client"]["invalid_case_reason_codes"], 1)
        self.assertIn("invalid_corrected_case_reason_code", report["issues"])
        self.assertIn("scheduler_dispatch_clock_mismatch", report["issues"])


if __name__ == "__main__":
    unittest.main()
