"""Exercise the candidate campaign with ordinary in-memory MCP responses."""

import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
from subprocess import DEVNULL, Popen
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import candidate_mcp as campaign
import launch_candidate
from test_launch_study import INERT_CONTROLLER, INERT_OBSERVER


class CandidateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.calls, self.lifetimes, self.publications = [], [], []
        self.raw_plan = b"reviewed operator plan"
        self.plan = dict(purpose="nominal", transport_timeout_s=14400, cpu_affinity=list(range(8)),
                         arms={arm: dict(configuration=configuration, package_model_sha256="a" * 64)
                               for arm, configuration in (("d", campaign.DIRECT), ("r", campaign.REDUCED))})
        inputs = {"workbook": "b" * 64}
        self.workload = dict(id="b19", starting_arm="d", input_hashes=inputs, arms={})
        self.plan["workloads"] = [self.workload]
        self.designs = []
        for arm in ("d", "r"):
            directory = self.root / arm
            (directory / "flying-wing-1").mkdir(parents=True)
            self.designs.append(directory)
            self.workload["arms"][arm] = dict(arm=arm, designs_root=str(directory))
        self.fail_arm = self.block_arm = None
        self.interrupt_arm = self.interrupt_start = self.interrupt_cleanup = None

    def load_plan(self, *_):
        return self.raw_plan, self.plan, self.root, self.designs

    def load_slot(self, _, slot):
        arm = slot["arm"]
        configuration = self.plan["arms"][arm]["configuration"]
        request = dict(name="screen_design", arguments=dict(design_folder="flying-wing-1", configuration=configuration))
        preview = dict(engine="fw-successor-routine-v1", revision=self.workload["id"], configuration={"id": configuration},
                       plan_fingerprint=arm + "-arm", plan_fingerprint_input={"arm": arm},
                       work_bounds={"cases": 3 if arm == "d" else 4},
                       resources={"cpu_slots": 8 if self.plan["purpose"] == "nominal" else 2, "memory_mib": 12288})
        return campaign.transport.canonical(request), campaign.transport.canonical(preview), request, preview

    def admit(self, path, planned, preview=None):
        return dict(scratch_free_bytes=10 * campaign.GIB, windows_c_free_bytes=3 * campaign.GIB,
                    public_free_bytes=20 * campaign.GIB, public_reserve_bytes=planned * campaign.MIN_FREE,
                    service_admission_mib=12000 if path.name == self.block_arm else 12288)

    @asynccontextmanager
    async def server(self, arm, slot, root, directory, slots):
        name = slot["arm"]
        self.lifetimes.append(("start", name, slots))
        self.assertEqual(slots, 8 if self.plan["purpose"] == "nominal" else 2)
        if name == self.interrupt_start:
            asyncio.current_task().cancel()
            await asyncio.sleep(0)

        async def call_tool(tool, *, arguments, progress_callback, read_timeout_seconds):
            self.calls.append(name)
            self.assertEqual(tool, "screen_design")
            self.assertEqual(arguments["configuration"], arm["configuration"])
            self.assertEqual(read_timeout_seconds.total_seconds(), 14400)
            _, _, _, preview = self.load_slot(root, slot)
            event = dict(event="plan_ready", plan_fingerprint=preview["plan_fingerprint"], work_bounds=preview["work_bounds"])
            await progress_callback(1, 2, json.dumps(event))
            if name == self.interrupt_arm:
                asyncio.current_task().cancel()
                await asyncio.sleep(0)
            status = "partial" if name == self.fail_arm else "completed"
            result = {key: preview[key] for key in ("engine", "configuration", "revision", "plan_fingerprint", "plan_fingerprint_input")}
            result.update(status=status, bindings=dict(solver=dict(executable_sha256=campaign.transport.STOCK_SHA),
                          model_sha256=arm["package_model_sha256"], input_hashes=self.workload["input_hashes"]))
            return SimpleNamespace(structuredContent=result, isError=False)

        try:
            yield SimpleNamespace(call_tool=call_tool)
        finally:
            self.lifetimes.append(("close", name))
            if name == self.interrupt_cleanup:
                asyncio.current_task().cancel()
                await asyncio.sleep(0)

    def saved(self, path, preview, design, seen):
        self.publications.append((path.name, preview["work_bounds"]["cases"], design))
        return {"run_id": path.name}

    async def run_mock(self, name):
        return await campaign.run_campaign(self.root / "plan", "pinned", self.root / name,
                    observer_alive=lambda: None, inputs=(self.load_plan, self.load_slot),
                    server_factory=self.server, admit=self.admit, publication=self.saved)

    async def test_nominal_campaign_starts_each_server_once_and_preserves_different_work(self):
        report = await self.run_mock("nominal")
        self.assertTrue(report["completed"])
        self.assertEqual(self.calls, list("drrddrrd"))
        self.assertEqual(self.lifetimes, [("start", "d", 8), ("start", "r", 8), ("close", "r"), ("close", "d")])
        self.assertEqual([count for _, count, _ in self.publications], [3, 4, 4, 3, 3, 4, 4, 3])
        self.assertFalse(report["eligible_timing_claim"])
        data = (self.root / "nominal/b19/cold-r/capture.jsonl").read_bytes().splitlines()
        self.assertEqual([json.loads(row)["record"] for row in data], ["submission", "event", "response"])

    async def test_other_workload_rotates_and_cpu_control_only_runs_cold_pair(self):
        self.workload.update(id="b06", starting_arm="r")
        self.assertTrue((await self.run_mock("b06"))["completed"])
        self.assertEqual(self.calls, list("rddrrddr"))
        self.calls.clear()
        self.plan.update(purpose="constrained", cpu_affinity=[14, 15, 16, 17])
        self.workload.update(id="b19", starting_arm="d")
        self.assertTrue((await self.run_mock("constrained"))["completed"])
        self.assertEqual(self.calls, ["d", "r"])
        self.assertIn(("start", "d", 2), self.lifetimes)

    async def test_changed_admission_refuses_submission_and_leaves_no_later_work(self):
        self.block_arm = "r"
        report = await self.run_mock("blocked")
        self.assertFalse(report["completed"])
        self.assertEqual(self.calls, ["d"])
        self.assertEqual(len(report["not_run"]), 6)
        trace = [json.loads(row) for row in (self.root / "blocked/b19/cold-r/capture.jsonl").read_bytes().splitlines()]
        self.assertEqual([row["record"] for row in trace], ["dispatch_blocked"])
        self.assertEqual(self.lifetimes[-2:], [("close", "r"), ("close", "d")])

    async def test_partial_keeps_structured_receipt_and_stops_after_first_attempt(self):
        self.fail_arm = "d"
        report = await self.run_mock("partial")
        self.assertFalse(report["completed"])
        self.assertEqual(self.calls, ["d"])
        self.assertEqual(len(report["not_run"]), 7)
        self.assertEqual(report["attempts"][0]["status"], "partial")
        self.assertIn("result", report["attempts"][0]["artifacts"])

    async def test_cancelled_submission_retains_received_progress_and_true_attempt(self):
        self.interrupt_arm = "r"
        report = await self.run_mock("interrupted")
        self.assertFalse(report["completed"])
        self.assertEqual(self.calls, ["d", "r"])
        row = report["attempts"][1]
        self.assertTrue(row["interrupted"])
        self.assertEqual(row["status"], "transport_failed")
        self.assertNotIn("result", row["artifacts"])
        self.assertEqual(len(report["not_run"]), 6)
        self.assertNotIn(row["id"], {slot["id"] for slot in report["not_run"]})
        root = self.root / "interrupted"
        frames = [json.loads(line) for line in (root / row["artifacts"]["capture"]["path"]).read_bytes().splitlines()]
        self.assertEqual([frame["record"] for frame in frames], ["submission", "event", "transport_failed"])
        self.assertEqual(frames[-1]["reason"], row["failure"])
        original, = (root / row["wire_capture"]["path"]).read_bytes().splitlines()
        self.assertEqual(json.loads(original)["raw_message"], frames[1]["raw_message"])
        observed = [json.loads(line) for line in (root / "boundaries.jsonl").read_bytes().splitlines()]
        terminal, = (event for event in observed if event.get("id") == row["id"] and event["event"] == "transport_failure")
        self.assertEqual(terminal["at_ns"], frames[-1]["at_ns"])
        self.assertEqual(self.lifetimes[-2:], [("close", "r"), ("close", "d")])

    async def test_cancelled_startup_records_failure_before_any_submission(self):
        self.interrupt_start = "d"
        report = await self.run_mock("startup")
        self.assertFalse(report["completed"])
        self.assertEqual(report["attempts"], [])
        self.assertEqual(len(report["not_run"]), 8)
        rows = [json.loads(line)["event"] for line in (self.root / "startup/boundaries.jsonl").read_bytes().splitlines()]
        self.assertIn("startup_failed", rows)
        self.assertNotIn("submission", rows)

    async def test_cancelled_cleanup_cannot_qualify_completed_receipts(self):
        self.interrupt_cleanup = "r"
        report = await self.run_mock("cleanup")
        self.assertFalse(report["completed"])
        self.assertTrue(report["cleanup_failed"])
        self.assertEqual(len(report["attempts"]), 8)
        self.assertEqual(self.lifetimes[-2:], [("close", "r"), ("close", "d")])

    def test_stock_reduction_is_only_enabled_on_r_server(self):
        slot = dict(designs_root="designs", catalog="catalog")
        def pin(root, binding):
            return root / binding
        arm = dict(server_python="python", stock_executable="stock", configuration=campaign.DIRECT,
                   flow5=dict(worker="flow5", libraries=["a", "b", "c"]))
        with (patch.object(campaign.transport, "pinned_file", side_effect=pin),
              patch.object(campaign.transport, "resolved_dir", side_effect=pin)):
            _, direct = campaign.server_cli(arm, slot, self.root, 8)
            _, reduced = campaign.server_cli(arm | {"configuration": campaign.REDUCED}, slot, self.root, 2)
        self.assertNotIn("--routine-experiment", direct)
        self.assertEqual(reduced[-2:], ["--routine-experiment", campaign.REDUCED])
        self.assertEqual(reduced[reduced.index("--cpu-limit") + 1], "2")
        self.assertEqual(reduced[reduced.index("--routine-scheduler") + 1], "static-v1")

    def test_saved_hashes_and_commit_clock_bind_to_ordinary_receipt(self):
        capture = self.root / "attempt"
        capture.mkdir()
        design = self.designs[1] / "flying-wing-1"
        run_id = "fw_routine-" + "a" * 32
        route = design / "runs" / run_id
        route.mkdir(parents=True)
        target = route / "result.json"
        target.write_bytes(b"saved bytes")
        scheduler = route / "scheduler.json"
        scheduler.write_bytes(b"scheduler")
        policy = {"reductions": ["powered", "roll"]}
        result = dict(run_id=run_id, status="completed", result=str(target), result_path=str(target),
                      configuration={"id": campaign.REDUCED}, bindings={"experiment": policy},
                      scheduler_evidence={"file": "scheduler.json", "sha256": campaign.transport.digest(scheduler)})
        (capture / "result.json").write_bytes(campaign.transport.canonical(result))
        event = dict(event="committed", run_id=run_id, status=result["status"], result=result["result"])
        (capture / "capture.jsonl").write_bytes(campaign.transport.canonical(dict(record="event", at_ns=123, event=event)) + b"\n")
        retained = campaign.bind_publication(capture, {"policy": policy}, design, set())
        self.assertEqual(retained["commit_received_ns"], 123)
        self.assertEqual(retained["saved_result_sha256"], campaign.transport.digest(target))
        with self.assertRaisesRegex(ValueError, "Reduced policy"):
            campaign.bind_publication(capture, {"policy": {}}, design, set())

    def test_resource_gate_validates_both_physical_affinities(self):
        root = dict(pid=1, start_ticks=2)
        header = dict(record="header", schema=launch_candidate.guard.SCHEMA, budget_mib=12288, interval_ns=500_000_000,
                      monotonic_origin_ns=1, roots=[root], observer_affinity_cpus=[18])
        sample = dict(record="sample", started_monotonic_ns=2, finished_monotonic_ns=3, observer_in_sampled_tree=False,
                      roots=[root | {"state": "present"}], complete_sample=True, scan_complete=True,
                      processes=[root | dict(relation="root", identity_verified=True, affinity_cpu_ranges=[[14, 17]])],
                      host={"available_mib": 18000})
        self.assertTrue(launch_candidate.initial_sample([header, sample], 1, 18, [14, 15, 16, 17]))
        self.assertFalse(launch_candidate.initial_sample([header, sample], 1, 18, list(range(8))))
        with self.assertRaisesRegex(ValueError, "did not bind"):
            launch_candidate.initial_sample([header, sample], 3, 18, [14, 15, 16, 17])

    @unittest.skipUnless(sys.platform == "linux" and hasattr(os, "pidfd_open"), "Needs Linux descriptor passing")
    def test_supervisor_releases_inert_controller_only_after_constrained_sample(self):
        args = SimpleNamespace(plan=self.root / "private-plan", expected_plan_sha256="pinned", observer_cpu=18,
                               samples=self.root / "samples.jsonl", output=self.root / "capture", disk_tmp=self.root)
        self.plan["cpu_affinity"] = [14, 15, 16, 17]
        for failure in (False, True):
            with self.subTest(failure=failure):
                args.samples = self.root / f"resource-{failure}.jsonl"
                mark = self.root / f"release-{failure}"

                def start_inert(argv, **kwargs):
                    if argv[6].endswith("candidate_mcp.py"):
                        self.assertEqual(argv[:3], ["taskset", "-c", "14,15,16,17"])
                        self.assertEqual(argv[-2], "--candidate-gate-fd")
                        script = [INERT_CONTROLLER, str(campaign.HERE), argv[-1], str(mark)]
                    else:
                        self.assertEqual(argv[:3], ["taskset", "-c", "18"])
                        self.assertTrue(argv[6].endswith("sample.py"))
                        root = argv[argv.index("--root") + 1]
                        observer = INERT_OBSERVER.replace("[[0, 7]]", "[[14, 17]]").replace(
                            "budget_mib=12288,", "budget_mib=12288, interval_ns=500_000_000,")
                        script = [observer, root, "18", str(args.samples), "fail" if failure else "success"]
                    return Popen([sys.executable, "-I", "-B", "-c", *script], stderr=DEVNULL, **kwargs)

                with (patch.object(launch_candidate, "approved_inputs", return_value=(self.load_plan, self.load_slot)),
                      patch.object(launch_candidate.os, "sched_getaffinity", return_value={14, 15, 16, 17, 18}),
                      patch.object(launch_candidate, "Popen", side_effect=start_inert)):
                    if failure:
                        with self.assertRaisesRegex(ValueError, "observer.*exited|ended before release"):
                            launch_candidate.launch(args)
                        self.assertFalse(mark.exists())
                    else:
                        launch_candidate.launch(args)
                        self.assertEqual(mark.read_text(), "inert request")


if __name__ == "__main__":
    unittest.main()
