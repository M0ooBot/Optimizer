"""Exercise the study wrapper with an in-process fake MCP transport."""

from contextlib import asynccontextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import persistent_mcp as wrapper


RAW_EVENT = '{ "event": "submitted", "data": "spacing is retained" }'
MODEL = "1" * 64
INPUTS = {"intent": "2" * 64}


class TransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        stock = self.bind("stock", b"test stock executable")
        self.enterContext(patch.object(wrapper, "STOCK_SHA", stock["sha256"]))
        python = self.bind("python", b"test installed python")
        wheel = self.bind("wheel.whl", b"test wheel")
        arm = dict(method=wrapper.STOCK_METHOD, stock_executable=stock, server_python=python,
                   wheel=wheel, package_model_sha256=MODEL)
        self.plan = {"schema": wrapper.PLAN_SCHEMA, "handoff": {"name": "DIRECT", "commit": "a" * 40},
                     "arms": {name: dict(arm) for name in wrapper.ARMS}, "workloads": []}
        self.preview = {}
        for label, starting in (("first", "baseline"), ("second", "candidate")):
            configuration = dict(id=wrapper.CONFIGURATION, fingerprint="a" * 64)
            compute = {"mode": "custom", "cpu_limit": 8, "use_accelerators": False}
            request = {"name": "screen_design", "arguments": dict(
                engine=wrapper.ENGINE, configuration=wrapper.CONFIGURATION,
                candidate_revision=label, design_folder=label, compute=compute)}
            resources = dict(workers=5, cpu_slots=8, memory_mib=12288, math_threads_per_worker=1)
            prepared = dict(configuration=configuration, cases=[], work_bounds={}, resource_policy=resources)
            plan_sha = sha256(json.dumps(prepared, sort_keys=True, allow_nan=False).encode()).hexdigest()
            preview = dict(schema="fw-routine-preview-v1", engine=wrapper.ENGINE, configuration=configuration,
                           revision=label, resources=resources, plan_fingerprint=plan_sha,
                           plan_fingerprint_input=prepared, cases=[], work_bounds={})
            self.preview[label] = preview
            request_ref = self.bind(f"{label}-request.json", wrapper.canonical(request))
            preview_ref = self.bind(f"{label}-preview.json", wrapper.canonical(preview))
            (self.root / f"{label}-catalog").mkdir()
            arms = {}
            for name in wrapper.ARMS:
                designs = f"{label}-{name}-designs"
                (self.root / designs).mkdir()
                arms[name] = dict(request=request_ref, preview=preview_ref, designs_root=designs,
                                  catalog=f"{label}-catalog")
            self.plan["workloads"].append(dict(id=label, starting_arm=starting, input_hashes=INPUTS, arms=arms))
        self.calls, self.lifetimes, self.timeouts = [], [], []
        self.failure = False
        self.wrong_binary = False
        self.wrong_progress_plan = False
        self.partial = False
        self.unknown_status = False
        self.cleanup_error = False

    def bind(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return {"path": name, "sha256": sha256(data).hexdigest()}

    def write_plan(self):
        binding = self.bind("plan.json", wrapper.canonical(self.plan))
        return self.root / binding["path"], binding["sha256"]

    @asynccontextmanager
    async def server(self, arm, slot, root, directory, cpu_slots):
        self.assertEqual(cpu_slots, 8)
        self.assertEqual(arm["method"], wrapper.STOCK_METHOD)
        key = (directory.parent.name, directory.name.removeprefix("server-"))
        self.lifetimes.append(("start", key))

        async def call_tool(name, *, arguments, progress_callback, read_timeout_seconds):
            self.assertEqual(name, "screen_design")
            self.assertEqual(arguments["design_folder"], key[0])
            self.timeouts.append(read_timeout_seconds.total_seconds())
            self.calls.append(key)
            await progress_callback(1, 2, RAW_EVENT)
            if self.failure:
                raise TimeoutError("synthetic disconnect")
            preview = self.preview[key[0]]
            await progress_callback(2, 2, json.dumps({"event": "plan_ready", "work_bounds": preview["work_bounds"],
                                                    "plan_fingerprint": "wrong" if self.wrong_progress_plan
                                                    else preview["plan_fingerprint"]}))
            result = {field: preview[field] for field in
                      ("engine", "configuration", "revision", "plan_fingerprint", "plan_fingerprint_input")}
            status = "unknown" if self.unknown_status else "partial" if self.partial else "completed"
            result.update(status=status, bindings={
                "input_hashes": INPUTS, "model_sha256": MODEL,
                "solver": {"executable_sha256": "0" * 64 if self.wrong_binary else wrapper.STOCK_SHA},
            })
            return SimpleNamespace(structuredContent=result, isError=False)

        try:
            yield SimpleNamespace(call_tool=call_tool)
        finally:
            self.lifetimes.append(("stop", key))
            if self.cleanup_error:
                raise RuntimeError("synthetic cleanup failure")

    async def campaign(self, *, pilot_only=False, before_dispatch=None):
        path, digest = self.write_plan()
        self.output = self.root / "output"
        return await wrapper.run_campaign(path, digest, self.output, pilot_only=pilot_only, server_factory=self.server,
                                          before_dispatch=before_dispatch)

    def make_pilot(self):
        self.plan["purpose"] = wrapper.PILOT_PURPOSE
        self.plan["handoff"] = dict(name="DIRECT", commit=wrapper.DIRECT_HANDOFF, service_revision=wrapper.CORRECTED_SERVICE)
        self.plan["workloads"] = self.plan["workloads"][:1]
        arm = self.plan["arms"]["baseline"]
        self.plan["arms"] = {"baseline": arm}
        self.enterContext(patch.object(wrapper, "CORRECTED_WHEEL", arm["wheel"]["sha256"]))
        dependency_roots = [self.root / name for name in ("qa", "uv")]
        for path in dependency_roots:
            path.mkdir()
        arm["dependency_paths"] = self.bind("reviewed.pth", ("\n".join(map(str, dependency_roots)) + "\n").encode())
        arm["flow5"] = dict(worker=self.bind("flow5", b"worker"), libraries=[
            self.bind(f"flow-lib-{i}", bytes([i])) for i in range(3)])
        workload = self.plan["workloads"][0]
        slot = workload["arms"]["baseline"]
        workload["arms"] = {"baseline": slot}
        request = json.loads((self.root / slot["request"]["path"]).read_bytes())
        request["arguments"]["candidate_revision"] = "b19"
        preview = self.preview["first"]
        preview["revision"] = "b19"
        preview["methods"] = {"methods_used": ["bare neutral VSM", "flow5 thick panel comparison"]}
        slot["request"] = self.bind("pilot-request.json", wrapper.canonical(request))
        self.enterContext(patch.object(wrapper, "PILOT_REQUEST_SHA", slot["request"]["sha256"]))
        slot["preview"] = self.bind("pilot-preview.json", wrapper.canonical(preview))
        return slot, preview

    async def test_cold_and_three_alternations_rotate_and_keep_one_server_per_arm(self):
        result = await self.campaign()
        first = ("baseline", "candidate", "candidate", "baseline", "baseline", "candidate", "candidate", "baseline")
        second = tuple("baseline" if arm == "candidate" else "candidate" for arm in first)
        self.assertEqual(self.calls, [("first", arm) for arm in first] + [("second", arm) for arm in second])
        self.assertEqual(self.timeouts, [14_400] * 16)
        self.assertEqual(len([item for item in self.lifetimes if item[0] == "start"]), 4)
        self.assertEqual(len([item for item in self.lifetimes if item[0] == "stop"]), 4)
        self.assertFalse(result["eligible_timing_claim"])
        self.assertEqual(result["not_run"], [])
        boundaries = {(row.get("id"), row["event"]): row for row in map(json.loads,
                      (self.output / "boundaries.jsonl").read_bytes().splitlines())}
        captures = []
        for row in result["attempts"]:
            capture = row["artifacts"]["capture"]
            source = self.output / capture["path"]
            self.assertEqual(wrapper.digest(source), capture["sha256"])
            entries = [json.loads(line) for line in source.read_bytes().splitlines()]
            self.assertEqual([r["record"] for r in entries], ["submission", "event", "event", "response"])
            self.assertEqual(entries[0]["clock_id"], result["clock_id"])
            self.assertEqual(entries[1]["raw_message"], RAW_EVENT)
            self.assertEqual(entries[1]["event"], json.loads(RAW_EVENT))
            self.assertEqual(entries[-1]["result_sha256"], row["artifacts"]["result"]["sha256"])
            self.assertEqual(wrapper.digest(self.output / row["wire_capture"]["path"]), row["wire_capture"]["sha256"])
            for event, entry in (("submission", entries[0]), ("response", entries[-1])):
                self.assertEqual(boundaries[row["id"], event]["at_ns"], entry["at_ns"])
            captures.append((entries[0]["at_ns"], entries[-1]["at_ns"]))
        self.assertTrue(all(left[1] <= right[0] for left, right in zip(captures, captures[1:])))

    async def test_transport_failure_preserves_trace_and_stops_other_dispatches(self):
        self.plan["transport_timeout_s"] = 2_400
        self.failure = True
        result = await self.campaign()
        row, = result["attempts"]
        self.assertIn("synthetic disconnect", row["failure"])
        self.assertEqual(len(result["not_run"]), 15)
        self.assertEqual(self.calls, [("first", "baseline")])
        self.assertEqual(self.timeouts, [2_400])
        self.assertEqual(self.lifetimes, [("start", self.calls[0]), ("stop", self.calls[0])])
        data = (self.output / row["artifacts"]["capture"]["path"]).read_bytes()
        self.assertEqual(json.loads(data.splitlines()[-1])["record"], "transport_failed")
        boundaries = [json.loads(raw)["event"] for raw in (self.output / "boundaries.jsonl").read_bytes().splitlines()]
        self.assertEqual(boundaries.count("submission"), 1)
        self.assertIn("cleanup_end", boundaries)

    async def test_structured_partial_reply_is_preserved_without_qualification(self):
        self.partial = True
        result = await self.campaign()
        self.assertEqual(len(result["attempts"]), 16)
        self.assertTrue(all(row["status"] == "partial" and row["failure"] is None for row in result["attempts"]))
        self.assertFalse(result["eligible_timing_claim"])

    async def test_mismatched_stock_hash_preserves_reply_and_stops(self):
        self.wrong_binary = True
        result = await self.campaign()
        row, = result["attempts"]
        self.assertIn("stock binary", row["failure"])
        self.assertTrue((self.output / row["artifacts"]["result"]["path"]).exists())
        self.assertEqual(len(result["not_run"]), 15)

    async def test_mismatched_live_plan_is_retained_as_invalid_and_stops(self):
        self.wrong_progress_plan = True
        result = await self.campaign()
        row, = result["attempts"]
        self.assertIn("Live plan_ready differs", row["wire_errors"][0])
        self.assertEqual(len(result["not_run"]), 15)
        data = (self.output / row["wire_capture"]["path"]).read_bytes()
        self.assertEqual(json.loads(json.loads(data.splitlines()[-1])["raw_message"])["plan_fingerprint"], "wrong")

    async def test_unknown_structured_status_is_not_a_normal_reply(self):
        self.unknown_status = True
        result = await self.campaign()
        row, = result["attempts"]
        self.assertIn("Unrecognized routine reply status", row["failure"])
        self.assertTrue((self.output / row["artifacts"]["result"]["path"]).exists())
        self.assertEqual(len(result["not_run"]), 15)

    async def test_unregistered_velocity_and_shared_design_roots_rejected(self):
        self.plan["arms"]["candidate"]["method"] = "avl-velsum64-v1"
        with self.assertRaisesRegex(ValueError, "only the installed stock"):
            await self.campaign()
        self.plan["arms"]["candidate"]["method"] = wrapper.STOCK_METHOD
        arms = self.plan["workloads"][0]["arms"]
        arms["candidate"]["designs_root"] = arms["baseline"]["designs_root"]
        with self.assertRaisesRegex(ValueError, "share writable design roots"):
            await self.campaign()
        self.assertEqual(self.lifetimes, [])

    async def test_explicit_b19_pilot_submits_one_cold_request_without_comparison(self):
        self.make_pilot()
        with self.assertRaisesRegex(ValueError, "selected mode"):
            await self.campaign()
        result = await self.campaign(pilot_only=True)
        self.assertEqual(result["purpose"], wrapper.PILOT_PURPOSE)
        self.assertFalse(result["eligible_timing_claim"])
        self.assertEqual(self.calls, [("first", "baseline")])
        self.assertEqual(self.lifetimes, [("start", self.calls[0]), ("stop", self.calls[0])])
        row, = result["attempts"]
        self.assertEqual(row["round"], "cold")
        self.assertEqual(self.timeouts, [14_400])

    async def test_pilot_rejects_old_service_missing_diagnostic_and_nonnominal_preview(self):
        slot, preview = self.make_pilot()
        self.plan["handoff"]["service_revision"] = "a" * 40
        with self.assertRaisesRegex(ValueError, "corrected DIRECT"):
            await self.campaign(pilot_only=True)
        self.plan["handoff"]["service_revision"] = wrapper.CORRECTED_SERVICE
        methods = preview["methods"]["methods_used"]
        methods.remove("flow5 thick panel comparison")
        slot["preview"] = self.bind("pilot-preview.json", wrapper.canonical(preview))
        with self.assertRaisesRegex(ValueError, "both diagnostics"):
            await self.campaign(pilot_only=True)
        methods.append("flow5 thick panel comparison")
        preview["resources"]["workers"] = 1
        preview["plan_fingerprint"] = sha256(json.dumps(preview["plan_fingerprint_input"], sort_keys=True,
                                                        allow_nan=False).encode()).hexdigest()
        slot["preview"] = self.bind("pilot-preview.json", wrapper.canonical(preview))
        with self.assertRaisesRegex(ValueError, "requires five workers"):
            await self.campaign(pilot_only=True)
        self.assertEqual(self.lifetimes, [])

    async def test_pilot_observer_refusal_writes_no_submission_and_closes_session(self):
        self.make_pilot()

        def expired_observer():
            raise ValueError("observer exited")

        result = await self.campaign(pilot_only=True, before_dispatch=expired_observer)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.lifetimes, [("start", ("first", "baseline")), ("stop", ("first", "baseline"))])
        self.assertIsNone(result["attempts"][0]["started_utc_ns"])
        self.assertIn("observer exited", result["attempts"][0]["failure"])
        records = [json.loads(line)["event"] for line in (self.output / "boundaries.jsonl").read_bytes().splitlines()]
        self.assertIn("dispatch_blocked", records)
        self.assertNotIn("submission", records)

    async def test_completed_pilot_with_cleanup_failure_is_explicitly_marked(self):
        self.make_pilot()
        self.cleanup_error = True
        result = await self.campaign(pilot_only=True)
        self.assertEqual(result["attempts"][0]["status"], "completed")
        self.assertTrue(result["cleanup_failed"])

    def test_python_venv_invocation_keeps_lexical_entrypoint(self):
        target = self.root / "python"
        lexical = self.root / "venv" / "bin" / "python"
        binding = {"path": str(lexical), "sha256": wrapper.digest(target)}
        with patch.object(Path, "resolve", return_value=target):
            self.assertEqual(wrapper.pinned_file(self.root, binding), lexical)

    def test_solver_free_venv_probe_rejects_wrong_target_and_installed_payload(self):
        prefix = self.root / "venv"
        purelib = prefix / "lib" / "site-packages"
        package = purelib / "planeopt"
        package.mkdir(parents=True)
        (prefix / "pyvenv.cfg").write_text("test venv")
        init = package / "__init__.py"
        init.write_bytes(b"installed exact file\n")
        wheel = self.root / "test-package.whl"
        with ZipFile(wheel, "w") as archive:
            archive.writestr("planeopt/__init__.py", init.read_bytes())
        python = prefix / "bin" / "python"
        probe = dict(prefix=str(prefix), purelib=str(purelib), origin=str(init))
        with patch.object(wrapper.subprocess, "check_output", return_value=wrapper.canonical(probe)) as execute:
            wrapper.verify_installed_package(python, wheel)
            execute.assert_called_once_with([str(python), "-I", "-c", wrapper.VENV_PROBE], timeout=30)
        probe["prefix"] = str(self.root)
        with patch.object(wrapper.subprocess, "check_output", return_value=wrapper.canonical(probe)):
            with self.assertRaisesRegex(ValueError, "reviewed venv"):
                wrapper.verify_installed_package(python, wheel)
        init.write_bytes(b"changed\n")
        with self.assertRaisesRegex(ValueError, "bytes differ"):
            wrapper.verify_wheel_payload(wheel, package)
        (package / "extra.py").write_text("unrecorded code")
        with self.assertRaisesRegex(ValueError, "inventory differs"):
            wrapper.verify_wheel_payload(wheel, package)

    def test_executable_dependency_line_is_refused_before_python_starts(self):
        path = self.root / "unreviewable.pth"
        path.write_text(f"{self.root}\nimport somebody\n", encoding="utf-8")
        with patch.object(wrapper.subprocess, "check_output") as launch:
            with self.assertRaisesRegex(ValueError, "literal absolute paths"):
                wrapper.verify_installed_package(self.root / "python", self.root / "wheel.whl", path)
            launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
