"""Mock the corrected routine's post-computation publication boundary."""

from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import study_sink as study


WORKER_JSON = b'{ "state" : "ok" }\r\n'
WORKER_LOG = b"worker finished \xff\r\n"


class PublicationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        (self.root / ".m9-publication-study").write_bytes(study.STUDY_MARKER)
        self.source = self.root / "fw_successor_routine_service.py"
        self.source.write_bytes(b"stand-in approved service source\n")
        self.wheel = self.root / "test.whl"
        with ZipFile(self.wheel, "w") as archive:
            archive.writestr("planeopt/fw_successor_routine_service.py", self.source.read_bytes())
        self.enterContext(patch.object(study, "WHEEL_SHA", study.digest(self.wheel)))
        self.service = SimpleNamespace(__name__=study.SERVICE, __file__=str(self.source),
                                       save_routine_run=self.publish)
        self.original = self.service.save_routine_run
        self.events, self.scratches = [], []
        self.failed = False

    def publish(self, design, record, *, snapshot, scratch, runtime, check, commit, parent, parent_route):
        self.events.append("publisher")
        check()
        target = design / "runs" / record["run_id"] / "result.json"
        if self.failed:
            raise RuntimeError("mock publish failure")

        def persist():
            target.parent.mkdir(parents=True)
            target.write_text("published", encoding="utf-8")

        commit(persist)
        raw_vsm = (json.dumps(runtime["vsm"], ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()
        return {"status": "completed", "result": str(target), "vsm": {"blob": sha256(raw_vsm).hexdigest()}}

    def write_object(self, scratch, data):
        sha = sha256(data).hexdigest()
        member = f"objects/{sha}"
        (scratch / member).write_bytes(data)
        return {"file": member, "length": len(data), "sha256": sha}

    async def run_control(self, mode, *, label=None, lift=1., stock=study.STOCK_SHA, corrupt=False, stop=False,
                          mutation=None):
        design = self.root / (label or mode)
        design.mkdir()

        async def invoke():
            with TemporaryDirectory(dir=self.root) as temporary:
                scratch = Path(temporary).resolve()
                self.scratches.append(scratch)
                (scratch / "objects").mkdir()
                deck = self.write_object(scratch, b"identical native deck\n")
                command = self.write_object(scratch, b"identical native commands\n")
                airfoil = self.write_object(scratch, b"changed contour" if mutation == "airfoil" else b"contour")
                if corrupt:
                    (scratch / command["file"]).write_bytes(b"different bytes")
                flow_artifact = b"mapped flow5 native strip data\n"
                phase = scratch / "flow5" / "cruise"
                (phase / "bracket").mkdir(parents=True)
                flow_files = {"strip.dat": flow_artifact, "bracket/worker.json": WORKER_JSON,
                              "bracket/worker.log": b"different output\n" if mutation == "worker-log" else WORKER_LOG}
                for name, raw in flow_files.items():
                    (phase / name).write_bytes(raw)
                status = "partial" if stop else "completed"
                run_id = "fw_routine-" + f"{len(self.scratches):032x}"
                state = dict(lift_n=lift, run_id=run_id, state_id=len(self.scratches),
                             dense_loads=[3.] if mutation == "dense" else [1., 2.])
                state_sha = sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
                row = dict(id="wing-off", execution="dispatched", counts={"process_starts": 1},
                           observation_hashes={"full": state_sha}, state=state)
                dense = self.write_object(scratch, study.canonical(row))
                attempt = self.write_object(scratch, study.canonical({"status": "changed" if mutation == "attempt" else "ok"}))
                record = dict(status=status, engine="fw-successor-routine-v1", configuration={"id": "stock-direct-v1"},
                              bindings={"model_sha256": study.MODEL_SHA, "solver": {"executable_sha256": stock}},
                              run_id=run_id, plan_fingerprint="pinned", revision="b19", work={
                                  "actual": dict(logical_cases_planned=1, logical_cases_accounted=1,
                                                 native_processes_started=1, native_processes_reaped=1),
                                  "method_counts": {"avl": {"process_starts": 1, "native_s": float(len(self.scratches))}},
                              }, cases=[dict(case_id="wing-off", condition={"speed_m_s": 12}, category="cruise",
                                             operation="off", depends_on=[], support="direct", source_ids=[run_id + ":native"])])
                runtime = dict(status=status, mission={"identity": sha256(run_id.encode()).hexdigest(),
                               "report": {"requirement": "changed" if mutation == "report" else "met"},
                               "records": {"wing-off": dict(row, state={"lift_n": lift})}},
                               evidence={"wing-off": {"case": dense, "attempts": {str(len(self.scratches)): {
                                   "native": {"airplane.avl": deck, "commands.txt": command, "airplane.avl.af1": airfoil},
                                   "states": [attempt],
                               }}}}, flow5={"selection": {"cruise": {"selected": {"case_id": "wing-off",
                                                                                "state_id": state["state_id"]}}},
                                            "comparisons": {"cruise": {"case_id": "wing-off", "status": "compared",
                                   "binding": None if mutation == "flow-unbound" else {
                                               "case_id": "wing-off", "state_sha256": state_sha,
                                               "state_id": -1 if mutation == "flow-source" else state["state_id"]},
                                   "lift_n": lift + (2 if mutation == "flow" else 0),
                                   "artifacts": {name: sha256(raw).hexdigest() for name, raw in flow_files.items()},
                               }}}, vsm={"status": "unresolved", "samples": [0.1, None],
                                         "events": ["changed" if mutation == "vsm" else "stall"]},
                               trace={"native_and_observations": [
                                   {"event": "native_started", "case_id": "wing-off", "attempt_id": run_id + ":native"},
                                   {"event": "native_finished", "case_id": "wing-off", "attempt_id": run_id + ":native"},
                                   {"event": "vsm_progress", "count": 1},
                                   {"event": "native_started", "case_id": "unrelated"},
                               ]})

                def check():
                    self.events.append("recheck")

                def commit(operation):
                    self.events.append("commit")
                    operation()

                self.events.append("numerical-work-complete")
                result = self.service.save_routine_run(design, record, snapshot=scratch, scratch=scratch,
                                                       runtime=runtime, check=check, commit=commit)
                self.events.append("ordinary-committed-reply")
                return result

        return await study.run_arm(self.service, invoke, wheel=self.wheel, mode=mode,
                                   design=design, study_root=self.root)

    async def test_pair_keeps_numerical_and_native_work_identical_without_sink_commit(self):
        full = await self.run_control(study.PUBLISH)
        self.assertEqual(self.events, ["numerical-work-complete", "publisher", "recheck", "commit", "ordinary-committed-reply"])
        self.events.clear()
        sink = await self.run_control(study.SINK)
        self.assertEqual(self.events, ["numerical-work-complete", "recheck"])
        self.assertEqual(sink["status"], "study_sink_incomplete")
        self.assertIsNone(sink["committed_receipt"])
        self.assertFalse((self.root / study.SINK / "runs").exists())
        self.assertEqual(len(list((self.root / study.PUBLISH).rglob("result.json"))), 1)
        comparison = study.compare(full, sink)
        self.assertEqual(comparison["compared_scope"], "publication-only")
        self.assertFalse(comparison["eligible_service_timing"])
        self.assertTrue(all(not path.exists() for path in self.scratches))
        self.assertIs(self.service.save_routine_run, self.original)

    async def test_changed_numerical_state_prevents_pair_qualification(self):
        full = await self.run_control(study.PUBLISH)
        sink = await self.run_control(study.SINK, lift=2.)
        with self.assertRaisesRegex(ValueError, "Numerical work"):
            study.compare(full, sink)

    async def test_both_controls_retain_exact_diagnostics_and_source_lineage_after_the_interval(self):
        real_retain = study.retain_forensics

        def clock():
            self.events.append("clock")
            return self.events.count("clock") * 17

        def retain(record, runtime, scratch, facts, published):
            self.assertEqual(self.events[-1], "clock")
            self.assertEqual(self.events.count("clock"), 2)
            self.events.append("retention")
            return real_retain(record, runtime, scratch, facts, published)

        results = []
        for mode in (study.PUBLISH, study.SINK):
            self.events.clear()
            with (patch.object(study, "monotonic_ns", side_effect=clock),
                  patch.object(study, "retain_forensics", side_effect=retain)):
                outcome = await self.run_control(mode)
            self.assertEqual(outcome["publication_or_check_ns"], 17)
            witness = outcome["forensics"]
            self.assertEqual(witness["issues"], [])
            entries = witness["flow5_worker_files"]["cruise"]
            self.assertEqual(set(entries), {"bracket/worker.json", "bracket/worker.log"})
            for name, expected in (("bracket/worker.json", WORKER_JSON), ("bracket/worker.log", WORKER_LOG)):
                self.assertEqual(b64decode(entries[name]["data"], validate=True), expected)
                self.assertEqual(entries[name]["sha256"], outcome["facts"]["flow5_files"]["cruise"][name])
                self.assertEqual(entries[name]["length"], len(expected))
            vsm = b64decode(witness["vsm"]["data"], validate=True)
            self.assertEqual(vsm, b'{"status":"unresolved","samples":[0.1,null],"events":["stall"]}\n')
            chosen = witness["flow5_source_lineage"]["cruise"]
            self.assertEqual(chosen["source_case_id"], "wing-off")
            self.assertEqual(chosen["selected"]["state_id"], len(self.scratches))
            self.assertEqual(chosen["comparison_binding"]["state_sha256"], chosen["observation_hashes"]["full"])
            native_event = witness["native_source_events"][0]
            self.assertEqual(witness["case_source_ids"]["wing-off"], [native_event["attempt_id"]])
            self.assertEqual([row["event"] for row in witness["native_source_events"]],
                             ["native_started", "native_finished", "vsm_progress"])
            self.assertNotIn("forensics", outcome["facts"])
            results.append(outcome)
        self.assertNotEqual(results[0]["forensics"], results[1]["forensics"])
        self.assertEqual(study.compare(*results)["publication_delta_ns"], 0)

    async def test_optional_retention_failure_does_not_change_parity(self):
        full = await self.run_control(study.PUBLISH)
        with patch.object(study, "FORENSIC_BYTE_LIMIT", 1):
            sink = await self.run_control(study.SINK)
        self.assertEqual(sink["forensics"]["vsm"], None)
        self.assertEqual(len(sink["forensics"]["issues"]), 3)
        self.assertEqual(sink["forensics"]["flow5_worker_files"], {"cruise": {}})
        self.assertEqual(study.compare(full, sink)["compared_scope"], "publication-only")

    async def test_distinct_raw_worker_log_is_retained_even_when_original_parity_rejects(self):
        full = await self.run_control(study.PUBLISH)
        sink = await self.run_control(study.SINK, mutation="worker-log")
        entry = sink["forensics"]["flow5_worker_files"]["cruise"]["bracket/worker.log"]
        self.assertEqual(b64decode(entry["data"]), b"different output\n")
        with self.assertRaisesRegex(ValueError, "Numerical work"):
            study.compare(full, sink)

    async def test_dense_attempt_artifact_and_diagnostic_changes_fail_parity(self):
        full = await self.run_control(study.PUBLISH)
        for mutation in ("airfoil", "dense", "attempt", "flow", "vsm", "report"):
            with self.subTest(mutation=mutation):
                sink = await self.run_control(study.SINK, label=mutation, mutation=mutation)
                with self.assertRaisesRegex(ValueError, "Numerical work"):
                    study.compare(full, sink)

    async def test_mutation_to_both_retained_summaries_does_not_validate(self):
        full = await self.run_control(study.PUBLISH)
        sink = await self.run_control(study.SINK)
        full["facts"]["revision"] = sink["facts"]["revision"] = "different"
        with self.assertRaisesRegex(ValueError, "Numerical work"):
            study.compare(full, sink)

    async def test_flow_comparison_must_use_the_selected_dense_source(self):
        for mutation in ("flow-source", "flow-unbound"):
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, "Flow5 comparison differs"):
                await self.run_control(study.SINK, label=mutation, mutation=mutation)
        self.assertNotIn("commit", self.events)

    async def test_partial_wrong_stock_and_corrupt_bytes_fail_without_a_commit(self):
        for label, arguments, match in (("partial", {"stop": True}, "complete corrected"),
                                        ("wrong-stock", {"stock": "0" * 64}, "complete corrected"),
                                        ("corrupt", {"corrupt": True}, "evidence object differs")):
            with self.subTest(label=label):
                with self.assertRaisesRegex(ValueError, match):
                    await self.run_control(study.SINK, label=label, **arguments)
                self.assertFalse((self.root / label / "runs").exists())
                self.assertIs(self.service.save_routine_run, self.original)
        self.assertNotIn("commit", self.events)
        self.assertTrue(all(not path.exists() for path in self.scratches))

    async def test_normal_publisher_error_remains_a_failure_and_restores_hook(self):
        self.failed = True
        with self.assertRaisesRegex(RuntimeError, "mock publish failure"):
            await self.run_control(study.PUBLISH)
        self.assertNotIn("commit", self.events)
        self.assertTrue(all(not path.exists() for path in self.scratches))
        self.assertIs(self.service.save_routine_run, self.original)

    async def test_unapproved_service_fails_before_the_invocation(self):
        self.source.write_bytes(b"different installed code")
        with self.assertRaisesRegex(ValueError, "Installed routine service differs"):
            await self.run_control(study.SINK)
        self.assertEqual(self.events, [])


if __name__ == "__main__":
    unittest.main()
