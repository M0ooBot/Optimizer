"""Synthetic coverage, provenance and supervised-launch controls. No solver processes."""

from contextlib import nullcontext, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import coverage_data as data
import run_coverage as operator


def fixture():
    screen = {"pairs": [], "executables": {"d": data.original.STOCK, "ad": data.original.PRIVATE},
              "runtime_libraries": {"lib.so": "example"}}
    loft = {}
    for wing in data.WINGS:
        groups = {name: [] for name in data.PARTITIONS}
        additions = sorted((case, str(index)) for case, ordinals in data.ADDITIONS[wing].items() for index in ordinals)
        for phase, (old_count, _, omitted_count) in zip(data.PHASES, data.PHASE_COUNTS[wing], strict=True):
            for category, count in (("accepted", old_count), ("omitted", omitted_count)):
                groups[category].extend(dict(wing=wing, case=f"control.{phase}.{category}-{n}", ordinal="1") for n in range(count))
        groups["addition"] = [dict(wing=wing, case=case, ordinal=ordinal) for case, ordinal in additions]
        for number, row in enumerate(row for group in groups.values() for row in group):
            row.update(sequence=2 * number + 1, reap_sequence=2 * number + 2, attempt=f"avl:process-{number:04d}:start-{number:04d}",
                       returned=True, exit=0, status="returned", retry=False, raw_only=(number % 2 == 0), historical_process_s=1.,
                       scheduler_start_row=2 * number + 1, scheduler_reap_row=2 * number + 2, worker="process-0001",
                       original_case={"support": "direct"},
                       tag=f"{wing}-{row['case']}-{row['ordinal']}")
            if row in groups["addition"]:
                row["files"] = {name: "0" * 64 for name in data.original.REQUIRED_INPUTS | data.original.REQUIRED_OUTPUTS}
            else:
                row.update(deck_sha256="0" * 64, command_sha256="1" * 64)
        screen["pairs"].extend(groups["accepted"])
        saved, scheduler, count = data.original.BINDINGS[wing]
        loft[wing] = dict(source=dict(attempt_id=data.run_id(wing), result_sha256=saved, scheduler_sha256=scheduler,
                                     public_wire_sha256=data.PUBLIC_PINS[wing][0], audit_sha256=data.PUBLIC_PINS[wing][1], native_count=count),
                          partition=groups, historical_pitch=[], analytical_stops=[], powered_failures=[])
    return screen, loft


class CoverageTests(unittest.TestCase):
    def test_wire_reproduces_existing_public_projection_and_rejects_receipt_mutation(self):
        event = dict(schema="fw-routine-event-v1", event="submitted", sequence=1,
                     elapsed_s=0, counters={}, engine="fw-successor-routine-v1")
        wire = data.original.encode(dict(at_ns=200, raw_message=json.dumps(event)))
        projection = [dict(record="progress", at_ns=200, event=event)]
        self.assertEqual(list(data.pair_wire(wire, projection, {"cases": []})), [(event, event)])
        projection[0]["at_ns"] += 1
        with self.assertRaisesRegex(ValueError, "exact public progress projection"):
            list(data.pair_wire(wire, projection, {"cases": []}))

    def test_partition_rejects_missing_or_substituted_ordinal(self):
        screen, loft = fixture()
        rosters = loft["b06"]["partition"]
        rows = [row for group in rosters.values() for row in group]
        self.assertEqual(data.partition(rows, "b06", screen["pairs"]), rosters)
        rows = deepcopy(rows)
        selected = next(row for row in rows if row["case"] == "warm-expected.launch.initial.steady.roll.plus.high")
        selected["ordinal"] = "21"
        with self.assertRaisesRegex(ValueError, "original ordinal"):
            data.partition(rows, "b06", screen["pairs"])

    def test_case_worker_and_reap_match_but_derived_state_is_optional(self):
        case = "warm-high.launch.initial.level"
        start = dict(event="native_started", attempt_id="avl:13:21", case_id=case, worker_pid=8, pid=13,
                     start_ticks=21, operating_point=32, command_sha256="c" * 64, lattice_sha256="a" * 64,
                     method="avl", at=2.)
        reap = start | dict(event="native_finished", status="returned", point_returned=True, returncode=0, at=3.)
        public_start = start | dict(worker_pid="process-0010", attempt_id="avl:process-0001:start-0001", sequence=5)
        public_reap = public_start | dict(event="native_finished", sequence=6)
        accounted = dict(event="case_accounted", case_id=case, support="unresolved", sequence=7)
        scheduler = dict(events=dict(native_and_observations=[start, reap]))
        index = dict(evidence_index={case: dict(attempts={"32": dict(native={
            "commands.txt": start["command_sha256"], "airplane.avl": start["lattice_sha256"]})})},
                     work=dict(method_counts=dict(avl=dict(native_attempts_started=1, native_attempts_reaped=1))))
        wire = [(start, public_start), (reap, public_reap), (accounted, accounted)]
        row, = data.original_attempts(index, scheduler, wire, 1)
        self.assertTrue(row["raw_only"])
        self.assertEqual(row["original_case"]["support"], "unresolved")
        self.assertEqual((row["sequence"], row["reap_sequence"], row["scheduler_start_row"]), (5, 6, 1))
        wrong = [(start, public_start), (reap | {"worker_pid": 9}, public_reap), (accounted, accounted)]
        with self.assertRaisesRegex(ValueError, "native identity, worker or deck"):
            list(data.original_attempts(index, scheduler, wrong, 1))

    def test_analytical_stops_stay_outside_avl_denominator(self):
        reason = "No signed differential travel interval at this pitch"
        events = [dict(event="case_accounted", case_id=case, sequence=index, status="fail")
                  for index, case in enumerate(data.STOPS, 1)]
        state = dict(gap=reason, assessment="fail", status="supported", available_roll_range_deg=[.2, -.2])
        saved = {"cases": [dict(case_id=case, reason=reason) for case in data.STOPS],
                 "mission_result": {"records": {case: dict(state=state, counts=dict(process_starts=0)) for case in data.STOPS}},
                 "evidence_index": {case: {"attempts": {}} for case in data.STOPS}}
        self.assertEqual([row["native_starts"] for row in data.stop_rows("b06", [(e, e) for e in events], [], saved)], [0, 0])
        with self.assertRaisesRegex(ValueError, "unexpectedly has a native attempt"):
            data.stop_rows("b06", [(e, e) for e in events], [dict(case=data.STOPS[0])], saved)

    def test_powered_failed_assessment_retains_completed_raw_attempt(self):
        reason = "Signed roll travel does not bracket a balanced command"
        state = dict(gap=reason, assessment="fail", status="supported", available_roll_range_deg=[-0., 0.])
        saved = {"mission_result": {"records": {
            case: dict(state=state, counts=dict(process_starts=1)) for case in data.POWERED_FAILURES}}}
        rows = [dict(case=case, ordinal=str(data.ADDITIONS["b06"][case][0]), returned=True, exit=0, raw_only=True)
                for case in data.POWERED_FAILURES]
        records = data.powered_failures("b06", rows, saved)
        self.assertEqual(len(records), 6)
        self.assertTrue(all(row["raw_only"] and row["assessment"] == "fail" for row in records))
        rows[0]["returned"] = False
        with self.assertRaisesRegex(ValueError, "failed assessment"):
            data.powered_failures("b06", rows, saved)

    def test_pitch_counts_one_physical_change_and_keeps_omissions(self):
        screen, loft = fixture()
        groups = loft["b19"]["partition"]
        distinct_additions = list({row["case"]: row for row in groups["addition"]}.values())
        chosen = groups["accepted"][:1] + distinct_additions[:2] + groups["omitted"][:13]
        flags = []
        for row in chosen:
            case = row["case"]
            origin = dict(case_id=case, support="direct", saved_result_sha256=data.original.BINDINGS["b19"][0])
            measured = dict(d_case_id=case, r_case_id=case, d=1.2e-6, r=-1.2e-6, d_source=origin,
                            r_source=origin | {"saved_result_sha256": "f" * 64}, units="N m",
                            native_axes_match=True, native_reference_match=True, includes_zero=False)
            flags.extend([measured | {"field": "pitch_residual_nm"}, measured | {"field": "body_y_moment_nm"}])
        audit = dict(pairs=[dict(round="warm-1", attempts=[data.run_id("b19"), "b19-warm-1-r"],
                                 saved_comparison=dict(signed_pitch_load_changes=flags))],
                     attempts=[dict(id="b19-warm-1-r", saved=dict(saved_result_sha256="f" * 64))])
        result = data.historical_pitch("b19", audit, groups)
        self.assertEqual(len(result), 16)
        self.assertEqual(sum(row["historically_sampled"] == "uncovered" for row in result), 13)
        flags[1]["r"] = 1e-8
        with self.assertRaisesRegex(ValueError, "physical comparison"):
            data.historical_pitch("b19", audit, groups)

    def test_prepare_replay_and_supervised_close_through_cli(self):
        screen, loft = fixture()
        with TemporaryDirectory() as directory:
            workspace = Path(directory).resolve()
            ref, result, samples = workspace / "reference", workspace / "result", workspace / "samples.jsonl"
            source = workspace / "original" / "runs" / "synthetic"
            source.mkdir(parents=True)
            shared = ["--common", str(workspace), "--holder", str(workspace / "holder.json"),
                      "--backing-root", str(workspace), "--disposition", data.DISPOSITION]
            mocks = {"data.read_screen": patch.object(data, "read_screen", return_value=screen),
                     "data.load_wing": patch.object(data, "load_wing", side_effect=lambda wing, *_: loft[wing]),
                     "data.stage_attempt": patch.object(data, "stage_attempt", return_value=7),
                     "operator.verify_authority": patch.object(operator, "verify_authority", return_value=(workspace, {})),
                     "operator.verify_holder": patch.object(operator, "verify_holder"),
                     "operator.mount": patch.object(operator, "mount", return_value=["mock", "ext4"]),
                     "operator.backing_volume": patch.object(operator, "backing_volume", return_value=workspace),
                     "native.verify_binaries": patch.object(operator.native, "verify_binaries", return_value=(
                         screen["executables"], screen["runtime_libraries"])),
                     "native.launch_gate": patch.object(operator.native, "launch_gate", return_value=nullcontext(lambda: None)),
                     "native.compare_pair": patch.object(operator.native, "compare_pair"),
                     "operator.admitted_environment": patch.object(operator, "admitted_environment")}
            from contextlib import ExitStack
            with ExitStack() as stack:
                for mock in mocks.values():
                    stack.enter_context(mock)
                stack.enter_context(patch.object(operator, "writable_root"))
                exact = dict(full_log_sha256="a" * 64, done_sha256="b" * 64, exit=0, operating_points=1)
                invocations = stack.enter_context(patch.object(operator.native, "invoke", return_value=exact | {"peak_rss_kib": 24}))
                out = StringIO()
                with redirect_stdout(out):
                    operator.main(["prepare", *shared, "--output", str(ref), "--b19", str(source), "--b06", str(source),
                                   "--b19-wire", str(workspace), "--b06-wire", str(workspace)])
                prep = json.loads(out.getvalue())
                self.assertEqual(prep["staged_attempts"], 36)
                self.assertEqual(len(invocations.mock_calls), 0)
                review_output = StringIO()
                with redirect_stdout(review_output):
                    operator.main(["review", "--reference", str(ref), "--manifest-sha256", prep["manifest_sha256"], "--full-roster"])
                review_record = json.loads(review_output.getvalue())
                self.assertEqual(review_record["partition"]["b19"]["omitted"], 248)
                self.assertEqual(len(review_record["added_roster"]), 36)
                self.assertEqual(sum(len(rows) for wing in review_record["full_roster"].values() for rows in wing.values()), 511)

                def mock_supervise(_args, _script, argv, gate):
                    # The real supervisor releases the child after an observed sample.
                    operator.main([*argv, gate, "12"])
                    samples.write_bytes(b"synthetic terminal record")

                with patch.object(operator.native, "supervise", side_effect=mock_supervise), redirect_stdout(StringIO()):
                    operator.main(["replay", *shared, "--output", str(result), "--reference", str(ref),
                                   "--stock", str(workspace), "--private", str(workspace), "--rebuild-report", str(workspace),
                                   "--samples", str(samples), "--disk-tmp", str(workspace), "--observer-cpu", "19",
                                   "--manifest-sha256", prep["manifest_sha256"]])
                report = json.loads((result / "report.json").read_bytes())
                observer = json.loads((result / "observer.json").read_bytes())
                self.assertEqual(len(invocations.mock_calls), 72)
                self.assertEqual(report["status"], "exact_native_match")
                self.assertEqual(report["omitted"], 455)
                self.assertEqual(report["pairs"][0]["exact"], exact)
                self.assertEqual(observer["report_sha256"], operator.native.hash_path(result / "report.json"))


if __name__ == "__main__":
    unittest.main()
