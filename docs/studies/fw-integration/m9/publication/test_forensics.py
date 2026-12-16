from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import unittest

import forensics


def packed(raw):
    return dict(data=b64encode(raw).decode(), length=len(raw), sha256=sha256(raw).hexdigest(), encoding="base64")


def control(mode, *, cpu_time=.5, mesh=.1, duration="0.044", lift=5.):
    vsm = dict(started=0., finished=4., counts={"native_calls": 1},
               samples=[dict(id="polar:0", alpha_deg=0., wall_seconds=cpu_time, lift_n=lift)],
               timing_s=dict(preparation=1., polar_preparation=.5, sweep=2., total=3.))
    vsm_raw = forensics.strict.canonical(vsm) + b"\n"
    timings = dict(input_seconds=.01, xfoil_seconds=.02, mesh_seconds=mesh, solve_seconds=.2,
                   export_seconds=.02, wall_seconds=.8)
    log = f"Connecting triangular panels...   done in {duration} s\n".encode()
    worker_files = {"bracket/worker.json": packed(forensics.strict.canonical(timings)), "bracket/worker.log": packed(log)}
    choice = dict(case_id="wing", state_id=1)
    binding = choice | dict(state_sha256="original-state", lift_n=5.)
    native = {"airplane.avl": "deck", "commands.txt": "command"}
    lineage = dict(selected=choice, comparison_binding=binding, source_case_id="wing", observation_hashes={"full": "original-state"},
                   native_attempts=[dict(worker_attempt_ordinal="4", native_sha256=native)])
    flow = dict(attempt_id="flow5:cruise:bracket:81", source_case_id="wing", pid=81, operating_points=5,
                work_id="flow5.cruise.bracket", method="flow5", case_id="flow5.cruise")
    events = [dict(event="vsm_progress", case_id="low-speed.vsm", at=1., count=1),
              dict(event="native_started", at=1., operating_point=4, command_sha256="command", lattice_sha256="deck",
                   case_id="wing", method="avl"),
              dict(event="native_started", at=2., **flow),
              dict(event="native_finished", at=3., status="returned", operating_points_completed=5, **flow)]
    facts = dict(flow5_sha256="opaque", decision_sha256="original", native={"wing": [{"files": native}]},
                 cases=[dict(case_id="wing", source_case="wing")],
                 flow5_files={"cruise": {key: item["sha256"] for key, item in worker_files.items()}},
                 vsm_sha256=sha256(forensics.strict.canonical(forensics.strict.physical(vsm, {}))).hexdigest())
    supplement = dict(schema="fw-m9-publication-forensics-v1", issues=[], flow5_worker_files={"cruise": worker_files},
                      flow5_source_lineage={"cruise": lineage}, native_source_events=events,
                      case_source_ids={"wing": ["ref"]}, vsm=packed(vsm_raw))
    outcome = dict(mode=mode, published=mode == forensics.strict.PUBLISH, committed_receipt=None,
                   facts=facts, facts_sha256=sha256(forensics.strict.canonical(facts)).hexdigest(), forensics=supplement,
                   publication_or_check_ns=2)
    frames = [dict(record="event", event=dict(event="case_accounted", case_id="wing", source_ids=["ref"]))]
    return dict(outcome=outcome, deployment="bound", pins={}, interval={}, frames=frames, result=None)


class PublicationForensicsTests(unittest.TestCase):
    def test_original_interval_uses_sealed_duration_and_explicitly_lacks_hook_endpoints(self):
        ns = forensics.NS
        frames = [dict(record="submission", at_ns=2*ns, child_ready_ns=ns, clock="monotonic_ns", clock_id="bound"),
                  dict(record="event", at_ns=11*ns, event=dict(event="committed", elapsed_s=8.)),
                  dict(record="response", at_ns=12*ns), dict(record="publication_control", at_ns=13*ns)]
        outcome = dict(publication_or_check_ns=2*ns, facts_sha256="bound", status="full_published")
        audit = outcome | dict(structured_receipt_s=10., committed_event_s=9.)
        wire = dict(timing=dict(evidence_staging_s=1.5, elapsed_s=4., committed_receipt_s=8.))
        proof = forensics.verify_interval(forensics.driver.FULL, outcome, audit, frames, wire)
        self.assertEqual(proof["recorded_interval_ns"], 2*ns)
        self.assertFalse(proof["absolute_hook_endpoints_retained"])
        for changed in (outcome | {"publication_or_check_ns": 2*ns + 1}, outcome | {"publication_or_check_ns": -1}):
            with self.assertRaisesRegex(ValueError, "sealed audit"):
                forensics.verify_interval(forensics.driver.FULL, changed, audit, frames, wire)
        with self.assertRaisesRegex(ValueError, "stage or commit"):
            forensics.verify_interval(forensics.driver.FULL, outcome, audit, frames,
                                      {"timing": wire["timing"] | {"evidence_staging_s": 2.5}})
        sink_outcome = outcome | dict(status="study_sink_incomplete", committed_receipt=None)
        sink_audit = sink_outcome | dict(structured_receipt_s=None)
        sink_frames = [frames[0], frames[-1]]
        self.assertEqual(forensics.verify_interval(forensics.driver.SINK, sink_outcome, sink_audit, sink_frames,
                                                   None)["recorded_interval_ns"], 2*ns)
        with self.assertRaisesRegex(ValueError, "claims an ordinary"):
            forensics.verify_interval(forensics.driver.SINK, sink_outcome, sink_audit, sink_frames, wire)

    def test_timing_only_buckets_cannot_waive_original_rejection(self):
        full = control(forensics.strict.PUBLISH)
        sink = control(forensics.strict.SINK, cpu_time=.6, mesh=.12, duration="0.046")
        observed = forensics.report(full, sink)
        self.assertEqual(observed["strict_pair_status"], "rejected")
        self.assertNotIn("strict_result", observed)
        channels = {item["pointer"]: item["diagnostic"] for item in observed["diagnostic"]["changed_strict_facts"]}
        self.assertEqual(channels["/vsm_sha256"]["status"], "timings_only")
        self.assertEqual(channels["/flow5_files/cruise/bracket~1worker.json"]["status"], "timings_only")
        log = channels["/flow5_files/cruise/bracket~1worker.log"]
        self.assertEqual(log["status"], "timings_only")
        self.assertEqual(log["timing_differences"][0]["full_seconds"], "0.044")

    def test_physical_and_opaque_differences_remain_unexplained(self):
        full = control(forensics.strict.PUBLISH)
        sink = control(forensics.strict.SINK, lift=6.)
        facts = sink["outcome"]["facts"]
        facts["flow5_sha256"] = "different whole flow"
        facts["decision_sha256"] = "different decisions"
        sink["outcome"]["facts_sha256"] = sha256(forensics.strict.canonical(facts)).hexdigest()
        result = forensics.report(full, sink)
        channels = {row["pointer"]: row["diagnostic"] for row in result["diagnostic"]["changed_strict_facts"]}
        self.assertEqual(channels["/decision_sha256"]["status"], "unexplained_strict_fact")
        self.assertEqual(channels["/flow5_sha256"]["status"], "whole_flow5_object_not_reconstructible_from_supplement")
        self.assertEqual(channels["/vsm_sha256"]["other"][0]["pointer"], "/samples/0/lift_n")

    def test_corrupt_supplement_is_not_a_new_gate_and_missing_files_are_visible(self):
        full = control(forensics.strict.PUBLISH)
        sink = control(forensics.strict.SINK)
        evidence = sink["outcome"]["forensics"]
        evidence["flow5_worker_files"]["cruise"].pop("bracket/worker.log")
        replay = forensics.report(full, sink)
        self.assertEqual(replay["strict_pair_status"], "matched")
        self.assertEqual(replay["diagnostic"]["missing_worker_files"], [[], [("cruise", "bracket/worker.log")]])
        edited = deepcopy(sink)
        edited["outcome"]["forensics"]["vsm"]["length"] += 1
        replay = forensics.report(full, edited)
        self.assertEqual(replay["strict_pair_status"], "matched")
        self.assertEqual(replay["diagnostic"]["status"], "unverified_supplemental_evidence")

    def test_clock_cannot_be_classified_after_wrong_native_source_receipt(self):
        full, sink = control(forensics.strict.PUBLISH), control(forensics.strict.SINK, mesh=.12)
        sink["outcome"]["forensics"]["native_source_events"][-1]["source_case_id"] = "other-wing"
        result = forensics.report(full, sink)
        row, = result["diagnostic"]["changed_strict_facts"]
        self.assertEqual(row["diagnostic"]["status"], "unverified_supplemental_channel")
        self.assertEqual(result["strict_pair_status"], "rejected")


if __name__ == "__main__":
    unittest.main()
