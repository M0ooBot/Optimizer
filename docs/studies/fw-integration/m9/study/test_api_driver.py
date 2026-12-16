import asyncio
from contextlib import nullcontext, redirect_stderr
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import api_driver as study
from bind_mode import bind_mode


PLAN_SHA = "a" * 64
REQUEST = {"name": "screen_design", "arguments": {"candidate_revision": "b19"}}
PREVIEW = {"plan_fingerprint": "example", "revision": "b19"}
EVENT = {"event": "committed", "sequence": 2, "status": "completed", "run_id": "fixture"}
RESULT = {"status": "completed", "run_id": "fixture", "cases": [{"case_id": "roll", "reason_code": None}]}
READY = {"record": "ready", "mode": study.ORDINARY, "plan_sha256": PLAN_SHA}


class Pipe:
    def __init__(self, rows):
        self.input = BytesIO(b"".join(study.transport.canonical(row) + b"\n" for row in rows))
        self.submitted = BytesIO()
        self.closed = False

    async def readline(self):
        return self.input.readline()

    async def read(self, n):
        return self.input.read(n)

    def write(self, data):
        self.submitted.write(data)

    async def drain(self):
        pass

    def close(self):
        self.closed = True


def simulated_child(rows, returncode=0):
    pipe = Pipe(rows)
    return SimpleNamespace(stdin=pipe, stdout=pipe, wait=AsyncMock(return_value=returncode), returncode=returncode)


def publication_facts(mode):
    sink = mode == study.SINK
    facts = {"evidence": [1, 2], **PREVIEW}
    return {"mode": "publication-sink" if sink else "full-publish",
            "status": "study_sink_incomplete" if sink else "full_published", "published": not sink,
            "committed_receipt": None, "eligible_service_timing": False, "facts": facts,
            "facts_sha256": study.sha256(study.transport.canonical(facts)).hexdigest(),
            "publication_or_check_ns": 10 if sink else 200}


class ExchangeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.wire = []

    def emit(self, **row):
        self.wire.append(row)

    async def test_ordinary_preserves_progress_before_response_and_never_calls_hook(self):
        async def invoke(event):
            event(EVENT)
            return RESULT

        forbidden_hook = AsyncMock(side_effect=AssertionError("The ordinary path installed a study hook"))
        await study.exchange(study.ORDINARY, invoke, self.emit, hook=forbidden_hook)
        forbidden_hook.assert_not_called()
        self.assertEqual(self.wire, [{"record": "event", "event": EVENT},
                                     {"record": "response", "result": RESULT}])

    async def test_full_publication_preserves_exact_ordinary_result(self):
        async def invoke(event):
            event(EVENT)
            return RESULT

        async def hook(call):
            self.assertIs(await call(), RESULT)
            return publication_facts(study.FULL)

        await study.exchange(study.FULL, invoke, self.emit, hook=hook)
        self.assertEqual([row["record"] for row in self.wire], ["event", "response", "publication_control"])
        self.assertIs(self.wire[1]["result"], RESULT)

    async def test_sink_keeps_progress_and_private_control_only(self):
        class SinkFinished(BaseException):
            pass

        async def invoke(event):
            event({"event": "case_settled"})
            raise SinkFinished()

        async def hook(call):
            with self.assertRaises(SinkFinished):
                await call()
            return publication_facts(study.SINK)

        await study.exchange(study.SINK, invoke, self.emit, hook=hook)
        self.assertEqual([row["record"] for row in self.wire], ["event", "publication_control"])

    async def test_sink_rejects_result_or_commit_from_regressed_hook(self):
        async def invoke_result(_):
            return RESULT

        async def invoke_commit(event):
            event(EVENT)

        async def broken_hook(call):
            await call()
            return publication_facts(study.SINK)

        with self.assertRaisesRegex(ValueError, "structured result"):
            await study.exchange(study.SINK, invoke_result, self.emit, hook=broken_hook)
        with self.assertRaises(ExceptionGroup) as failure:
            await study.exchange(study.SINK, invoke_commit, self.emit, hook=broken_hook)
        self.assertIn("attempted a committed event", str(failure.exception.exceptions[0]))
        self.assertEqual(self.wire, [])

    async def test_service_exception_retains_progress_without_a_response(self):
        async def invoke(event):
            event({"event": "work_started"})
            raise RuntimeError("solver fixture failure")

        with self.assertRaisesRegex(RuntimeError, "solver fixture failure"):
            await study.exchange(study.ORDINARY, invoke, self.emit)
        self.assertEqual(self.wire, [{"record": "event", "event": {"event": "work_started"}}])


class InstalledApiSeamTests(unittest.IsolatedAsyncioTestCase):
    async def test_reviewed_arguments_reach_the_installed_function_without_a_hook(self):
        class Scope:
            cancel_called = False

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

            def cancel(self):
                self.cancel_called = True

        async def screen(*args, **kwargs):
            kwargs["event"](EVENT)
            return RESULT

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            interpreter = Path(sys.executable)
            pin = lambda name: {"path": str(root / name)}
            arm = {"server_python": {"path": str(interpreter)}, "wheel": pin("wheel"),
                   "stock_executable": pin("stock"),
                   "flow5": {"worker": pin("flow"), "libraries": [pin(name) for name in ("a", "b", "c")]}}
            request = {"name": "screen_design", "arguments": {"design_folder": "B19",
                       "candidate_revision": "b19", "engine": study.transport.ENGINE,
                       "configuration": study.transport.CONFIGURATION, "mission_declaration": {"mission": "b19"},
                       "compute": {"mode": "custom", "cpu_limit": 8, "use_accelerators": False}}}
            plan = (None, None, root, None, arm, {"catalog": "catalog"}, root / "B19", None, None, request, PREVIEW)
            screen_mock = AsyncMock(side_effect=screen)
            lock = object()
            server_settings = Mock(return_value=object())
            runtime = Mock(side_effect=lambda *args, **kwargs: (args, kwargs))
            in_memory_install = {"anyio": SimpleNamespace(CancelScope=Scope, Lock=lambda: lock),
                                 "planeopt": SimpleNamespace(fingerprint=SimpleNamespace(
                                     _package_digest=lambda: bytes.fromhex(study.MODEL_SHA))),
                                 "planeopt.fw_successor_routine_bindings": SimpleNamespace(
                                     RoutineServerSettings=server_settings),
                                 "planeopt.mvp_runtime": SimpleNamespace(ComputeSettings=runtime),
                                 "planeopt.mvp_screen_service": SimpleNamespace(screen_design_request=screen_mock),
                                 "planeopt.mvp_server": SimpleNamespace(remove_abandoned_snapshots=Mock()),
                                 "planeopt.propulsion": SimpleNamespace(PROPS_DIR_ENV="m9_test_inactive_prop_env")}
            wire = BytesIO()
            submit = BytesIO(study.transport.canonical({"record": "submit", "request": request}) + b"\n")
            loop = asyncio.get_running_loop()
            with (patch.dict(sys.modules, in_memory_install), patch.dict(os.environ, study.transport.THREADS),
                  patch.object(study, "assert_affinity"), patch.object(study, "approved_plan", return_value=plan),
                  patch.object(study, "publication_hook") as hook, patch.object(loop, "add_signal_handler"),
                  patch.object(loop, "remove_signal_handler"),
                  patch.object(study.transport, "pinned_file", side_effect=lambda _, binding: Path(binding["path"])),
                  patch.object(study.transport, "resolved_dir", return_value=root / "catalog")):
                code = await study.child(root / "plan.json", PLAN_SHA, study.ORDINARY, None, wire, submit)
            self.assertEqual(code, 0)
            hook.assert_not_called()
            server_settings.assert_called_once_with(root / "stock", study.transport.STOCK_SHA, root / "flow",
                                                   (root / "a", root / "b", root / "c"))
            args, kwargs = screen_mock.await_args
            self.assertEqual(args, (root / "B19", "b19", root / "catalog", lock, ((), request["arguments"]["compute"])))
            self.assertEqual(kwargs["engine"], study.transport.ENGINE)
            self.assertEqual(kwargs["configuration"], study.transport.CONFIGURATION)
            self.assertEqual(kwargs["mission_declaration"], {"mission": "b19"})
            self.assertEqual(kwargs["server_compute"], (("custom", 8, False), {}))
            self.assertIs(kwargs["routine_settings"], server_settings.return_value)
            self.assertEqual([json.loads(line)["record"] for line in wire.getvalue().splitlines()],
                             ["ready", "event", "response"])


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    async def capture(self, process, mode=study.ORDINARY, observer_alive=None):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.output = Path(self.scratch.name)
        self.wire, self.receipts = BytesIO(), BytesIO()
        clock = iter((10, 20, 30, 40, 50, 60))
        return await study.capture(process, mode, PLAN_SHA, REQUEST, PREVIEW, self.output,
                                   self.wire, self.receipts, clock=lambda: next(clock),
                                   observer_alive=observer_alive or Mock())

    async def test_exact_request_and_distinct_receipt_boundaries(self):
        exchange = [READY, {"record": "event", "event": EVENT}, {"record": "response", "result": RESULT}]
        process = simulated_child(exchange)
        def assert_unsubmitted():
            self.assertEqual(process.stdin.submitted.getvalue(), b"")
            self.assertEqual(self.receipts.getvalue(), b"")

        observer = Mock(side_effect=assert_unsubmitted)
        rows, result, outcome = await self.capture(process, observer_alive=observer)
        observer.assert_called_once_with()
        self.assertEqual(rows[0]["schema"], study.SCHEMA)
        self.assertIs(rows[0]["observer_checked_at_submission"], True)
        self.assertEqual([row["at_ns"] for row in rows], [20, 30, 40])
        self.assertEqual([json.loads(line) for line in self.wire.getvalue().splitlines()], exchange)
        self.assertEqual(result, RESULT)
        self.assertIsNone(outcome)
        self.assertTrue(process.stdin.closed)
        self.assertEqual(json.loads(process.stdin.submitted.getvalue()), {"record": "submit", "request": REQUEST})
        self.assertEqual(study.transport.digest(self.output / "response.json"), rows[-1]["result_sha256"])

    async def test_early_exit_remains_a_failed_capture_with_raw_event(self):
        process = simulated_child([READY, {"record": "event", "event": EVENT}], returncode=2)
        with self.assertRaisesRegex(ValueError, "exited unsuccessfully"):
            await self.capture(process)
        self.assertIn(b'"committed"', self.wire.getvalue())
        self.assertFalse((self.output / "response.json").exists())

    async def test_cancellation_signals_child_and_drains_raw_output(self):
        process = simulated_child([{"record": "event", "event": EVENT}])
        process.returncode = None
        process.terminate = Mock()
        wire = BytesIO()
        self.assertEqual(await study.reap_child(process, wire), "terminated")
        process.terminate.assert_called_once()
        process.wait.assert_awaited_once()
        self.assertTrue(process.stdin.closed)
        self.assertEqual(json.loads(wire.getvalue()), {"record": "event", "event": EVENT})

    async def test_startup_binding_fails_before_submitting(self):
        process = simulated_child([dict(READY, plan_sha256="different")])
        observer = Mock()
        with self.assertRaisesRegex(ValueError, "startup"):
            await self.capture(process, observer_alive=observer)
        observer.assert_not_called()
        self.assertEqual(process.stdin.submitted.getvalue(), b"")

    async def test_dead_observer_prevents_request_and_submission_record(self):
        process = simulated_child([READY])
        observer = Mock(side_effect=RuntimeError("observer ended"))
        with self.assertRaisesRegex(RuntimeError, "observer ended"):
            await self.capture(process, observer_alive=observer)
        observer.assert_called_once_with()
        self.assertEqual(process.stdin.submitted.getvalue(), b"")
        self.assertEqual(self.receipts.getvalue(), b"")
        self.assertEqual(json.loads(self.wire.getvalue()), READY)

    async def test_capture_rejects_sink_response_and_late_events(self):
        response = {"record": "response", "result": RESULT}
        process = simulated_child([dict(READY, mode=study.SINK), response])
        with self.assertRaisesRegex(ValueError, "Unexpected structured receipt"):
            await self.capture(process, study.SINK)
        self.assertFalse((self.output / "response.json").exists())
        process = simulated_child([READY, response, {"record": "event", "event": EVENT}])
        with self.assertRaisesRegex(ValueError, "terminal record"):
            await self.capture(process)

    async def test_offline_sink_audit_has_no_receipt(self):
        sink = publication_facts(study.SINK)
        process = simulated_child([dict(READY, mode=study.SINK), {"record": "publication_control", "outcome": sink}])
        rows, result, outcome = await self.capture(process, study.SINK)
        with patch.object(study.transport, "validate_response", side_effect=AssertionError("sink is not a receipt")):
            report = study.audit_capture(study.SINK, rows, REQUEST, PREVIEW, result, outcome, {}, {})
        self.assertFalse(report["eligible_service_timing"])
        self.assertIsNone(report["structured_receipt_s"])
        self.assertEqual(report["status"], "study_sink_incomplete")

    async def test_ordinary_strict_audit_failure_does_not_rewrite_response(self):
        process = simulated_child([READY, {"record": "event", "event": EVENT},
                                   {"record": "response", "result": RESULT}])
        rows, result, outcome = await self.capture(process)
        measure = SimpleNamespace(SCHEMA="fw-m9-client-capture-v1",
                                  attempt_report=Mock(side_effect=ValueError("strict reject")))
        with patch.object(study.transport, "validate_response"), patch.dict(sys.modules, measure=measure):
            report = study.audit_capture(study.ORDINARY, rows, REQUEST, PREVIEW, result, outcome, {}, {})
        self.assertEqual(report["event_reconciliation"], "strict_validation_failed")
        self.assertEqual(report["case_reason_code_invalid"], 1)
        self.assertEqual(json.loads((self.output / "response.json").read_bytes()), RESULT)
        self.assertAlmostEqual(report["structured_receipt_s"] - report["committed_event_s"], 1e-8)
        self.assertFalse(report["eligible_service_timing"])


class PrivatePathAndComparisonTests(unittest.TestCase):
    def test_mode_binder_help_works_in_isolated_python(self):
        command = [sys.executable, "-I", "-B", str(study.HERE / "bind_mode.py"), "--help"]
        result = run(command, capture_output=True, text=True, check=True)
        self.assertIn("--mode", result.stdout)

    def test_cli_requires_live_supervisor_before_starting_controller(self):
        flags = ["api_driver.py", "--mode", study.ORDINARY, "--plan", "plan.json",
                 "--plan-sha256", PLAN_SHA, "--output", "capture"]
        with patch.object(sys, "argv", flags), patch.object(study, "run_with_signals") as runner:
            with redirect_stderr(StringIO()) as error, self.assertRaises(SystemExit):
                study.main()
        self.assertIn("validated resource observer", error.getvalue())
        runner.assert_not_called()

    def test_cli_forwards_shared_gate_probe_to_controller(self):
        flags = ["api_driver.py", "--mode", study.ORDINARY, "--plan", "plan.json",
                 "--plan-sha256", PLAN_SHA, "--output", "capture", "--study-gate-fd", "42"]
        observer = Mock()
        gate = Mock(return_value=nullcontext(observer))
        module = SimpleNamespace(launch_gate=gate)
        with (patch.object(sys, "argv", flags), patch.dict(sys.modules, launch_pilot=module),
              patch.object(study, "run_with_signals", new_callable=AsyncMock, return_value=0) as runner):
            self.assertEqual(study.main(), 0)
        gate.assert_called_once_with(42)
        runner.assert_awaited_once_with(Path("plan.json"), PLAN_SHA, study.ORDINARY, Path("capture"), None,
                                        observer_alive=observer)

    def test_plan_binding_validates_new_exact_bytes_and_never_rebinds(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base, output = folder / "pilot.json", folder / "study.json"
            original = b'{"workload":"b19"}\n'
            base.write_bytes(original)

            def validate(candidate, pin, mode):
                self.assertEqual(candidate.parent, folder)
                self.assertEqual(pin, study.transport.digest(candidate))
                self.assertEqual(mode, study.FULL)
                self.assertEqual(json.loads(candidate.read_bytes()), {"workload": "b19", "study_mode": study.FULL})

            with patch("bind_mode.approved_plan", side_effect=validate) as approved:
                pin = bind_mode(base, output, study.FULL)
            approved.assert_called_once()
            self.assertEqual(study.transport.digest(output), pin)
            self.assertEqual(base.read_bytes(), original)
            with self.assertRaisesRegex(ValueError, "unbound"):
                bind_mode(output, folder / "rebound.json", study.SINK)
            with patch("bind_mode.approved_plan", side_effect=ValueError("staged pin mismatch")):
                with self.assertRaisesRegex(ValueError, "staged pin mismatch"):
                    bind_mode(base, folder / "failed.json", study.SINK)
            self.assertCountEqual(list(folder.iterdir()), [base, output])

    def test_plan_mode_and_model_rejected_before_staging(self):
        binding = {"arms": {"baseline": {"package_model_sha256": study.MODEL_SHA}}, "study_mode": study.ORDINARY}
        for mode, model in ((study.FULL, study.MODEL_SHA), (study.ORDINARY, "bad")):
            binding["arms"]["baseline"]["package_model_sha256"] = model
            with patch.object(study.transport, "load_plan", return_value=(b"", binding, None, None)):
                with self.assertRaisesRegex(ValueError, "mode or corrected model"):
                    study.approved_plan(Path("reviewed.json"), PLAN_SHA, mode)

    def test_public_staging_can_be_separate_from_private_output(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            public = root / "public-stage"
            catalog = public / "catalog"
            design = public / "designs" / "B19"
            private = root / "private-capture"
            catalog.mkdir(parents=True)
            design.mkdir(parents=True)
            hook = study.publication_hook()
            (public / ".m9-publication-study").write_bytes(hook.STUDY_MARKER)
            self.assertEqual(study.checked_paths(private, design, catalog, study.FULL, public), (private, public))
            for wrong in (design / "output", catalog / "output", root):
                with self.assertRaisesRegex(ValueError, "fresh private"):
                    study.checked_paths(wrong, design, catalog, study.ORDINARY, None)
            self.assertEqual(study.checked_paths(private, design, catalog, study.ORDINARY, None), (private, None))

    def test_offline_comparison_checks_exact_bound_facts(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            request_raw = study.transport.canonical(REQUEST)
            preview_raw = study.transport.canonical(PREVIEW)
            request_sha = study.sha256(request_raw).hexdigest()
            preview_sha = study.sha256(preview_raw).hexdigest()
            input_hashes = {"public": "fixture"}
            pins = {}
            for mode in (study.FULL, study.SINK):
                folder = root / mode
                private = folder / "private"
                private.mkdir(parents=True)
                plan = {"study_mode": mode, "purpose": study.transport.PILOT_PURPOSE,
                        "handoff": {"commit": study.transport.DIRECT_HANDOFF,
                                    "service_revision": study.transport.CORRECTED_SERVICE},
                        "arms": {"baseline": {"wheel": {"sha256": study.transport.CORRECTED_WHEEL},
                                              "stock_executable": {"sha256": study.transport.STOCK_SHA},
                                              "package_model_sha256": study.MODEL_SHA,
                                              "dependency_paths": {"sha256": "paths"},
                                              "flow5": {"worker": {"sha256": "worker"}, "libraries": []}}},
                        "workloads": [{"input_hashes": input_hashes, "arms": {"baseline": {
                            "request": {"sha256": request_sha}, "preview": {"sha256": preview_sha}}}}]}
                plan_raw = study.transport.canonical(plan)
                plan_sha = study.sha256(plan_raw).hexdigest()
                outcome = publication_facts(mode)
                files = {"operator-plan.json": plan_raw, "request.json": request_raw, "preview.json": preview_raw,
                         "publication-control.json": study.transport.canonical(outcome)}
                wire = [dict(READY, mode=mode, plan_sha256=plan_sha)]
                events = [dict(EVENT)] if mode == study.FULL else [{"event": "case_settled"}]
                records = [{"record": "submission", "schema": study.SCHEMA, "clock": "monotonic_ns", "mode": mode,
                            "observer_checked_at_submission": True,
                            "at_ns": 2, "child_ready_ns": 1, "request_sha256": request_sha, "preview_sha256": preview_sha}]
                for event in events:
                    row = {"record": "event", "event": event}
                    wire.append(row)
                    records.append(dict(row, at_ns=3))
                if mode == study.FULL:
                    files["response.json"] = study.transport.canonical(RESULT)
                    wire.append({"record": "response", "result": RESULT})
                    records.append({"record": "response", "at_ns": 4,
                                    "result_sha256": study.sha256(files["response.json"]).hexdigest()})
                wire.append({"record": "publication_control", "outcome": outcome})
                records.append({"record": "publication_control", "at_ns": 5,
                                "outcome_sha256": study.sha256(files["publication-control.json"]).hexdigest()})
                files["wire.jsonl"] = b"\n".join(map(study.transport.canonical, wire))
                files["capture.jsonl"] = b"\n".join(map(study.transport.canonical, records))
                inventory = {name: study.transport.save(private / name, data)["sha256"] for name, data in files.items()}
                audit = {"mode": mode, "child_cleanup": "exited", "eligible_service_timing": False,
                         "private_artifact_sha256": inventory, "plan_sha256": plan_sha}
                retained = study.transport.save(folder / "audit.json", study.transport.canonical(audit))
                pins[mode] = (plan_sha, retained["sha256"])
            args = (root / study.FULL, root / study.SINK, pins[study.FULL], pins[study.SINK])
            with patch.object(study.transport, "PILOT_REQUEST_SHA", request_sha), patch.object(study.transport,
                                                                                            "validate_response"):
                report = study.compare_publication(*args)
                self.assertEqual(report["publication_delta_ns"], 190)
                self.assertFalse(report["eligible_service_timing"])
                with self.assertRaisesRegex(ValueError, "Audit differs"):
                    study.compare_publication(*args[:3], (pins[study.SINK][0], "SYNTHETIC_WRONG_AUDIT"))
                (root / study.SINK / "private" / "publication-control.json").write_bytes(b"{}")
                with self.assertRaisesRegex(ValueError, "Private artifact differs"):
                    study.compare_publication(*args)


if __name__ == "__main__":
    unittest.main()
