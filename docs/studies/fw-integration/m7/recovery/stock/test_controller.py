"""Small synthetic controller receipt, cancellation-channel and evidence-binding tests."""

import asyncio
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import controller as control


STUB = "a" * 64
RUN = "fw_routine-" + "a" * 32


def capture(config=control.preflight.D2):
    counters = dict.fromkeys(control.preflight.COUNTERS, 0)
    bounds = dict(logical_cases=1, task_dispatches=1, native_processes_started=1, max_native_operating_points=1,
                  native_retries_started=0)
    preimage = dict(mission_sha256=STUB)
    preview = dict(engine=control.preflight.ENGINE, revision="b06", configuration={"id": config, "fingerprint": STUB},
                   plan_fingerprint=STUB, plan_fingerprint_input=preimage, work_bounds=bounds)
    events = []

    def event(name, increments=None, **fields):
        for key, value in (increments or {}).items():
            counters[key] += value
        sequence = len(events) + 1
        if config != control.preflight.D1 or name == "submitted":
            fields["configuration"] = config
        events.append(dict(progress=float(sequence), at_ns=10 + sequence, utc_ns=100 + sequence, event={
            "sequence": sequence, "schema": "fw-routine-event-v1", "event": name, "elapsed_s": float(sequence),
            "counters": counters.copy(), **fields,
        }))

    event("submitted", engine=preview["engine"])
    event("plan_ready", {"logical_cases_planned": 1}, plan_fingerprint=STUB, work_bounds=bounds)
    event("case_dispatched", {"logical_cases_dispatched": 1})
    attempt = dict(attempt_id="one", case_id="geometry", work_id="geometry", method="AVL", pid=123)
    event("native_started", {"native_processes_started": 1, "native_operating_points_attempted": 1}, **attempt)
    event("native_finished", {"native_processes_reaped": 1, "native_operating_points_completed": 1}, **attempt)
    event("case_accounted", {"logical_cases_accounted": 1})
    event("committed", run_id=RUN, status="completed", result="/private/result.json")
    response = dict(status="completed", result="/private/result.json", run_id=RUN,
                    work={"bounds": bounds, "actual": counters.copy()})
    state = dict(submission={"at_ns": 10}, reply={"at_ns": 20})
    return events, preview, response, state


def saved_fixture(root):
    run = root / "inputs/designs/flying-wing-1/runs" / RUN
    run.mkdir(parents=True)
    scheduler = run / "scheduler.json"
    scheduler.write_bytes(b"test scheduler")
    path = run / "result.json"
    _, preview, response, _ = capture()
    inputs = {"candidate.json": STUB}
    snapshots = {"designs/flying-wing-1/geometry/b06/candidate.json": STUB}
    methods = {"vsm": {"status": "available"}}
    mission = {"test": "bound mission"}
    declaration = {"test": "sealed declaration"}
    mission_sha = control.preflight.identity(mission)
    preview["plan_fingerprint_input"]["mission_sha256"] = mission_sha
    preview["policy"] = {"configuration": control.preflight.D2, "reductions": []}
    bindings = dict(engine=preview["engine"], revision="b06", configuration=preview["configuration"],
                    methods=methods, input_hashes=inputs, snapshot_hashes=snapshots, mission_sha256=mission_sha,
                    mission_declaration_sha256=control.preflight.identity(declaration), model_sha256=STUB,
                    solver={"executable_sha256": control.preflight.AVL}, experiment=preview["policy"])
    response.update(revision="b06", configuration=preview["configuration"], input_hashes=inputs,
                    plan_fingerprint=preview["plan_fingerprint"], plan_fingerprint_input=preview["plan_fingerprint_input"],
                    parent_run_id=None, investigation=None, omissions=[], mission=mission,
                    mission_declaration=declaration, bindings=bindings, result=str(path), result_path=str(path),
                    scheduler_evidence={"file": "scheduler.json", "sha256": control.preflight.checksum(scheduler)})
    loaded = dict(prepared={"model_sha256": STUB}, preview=preview, input_hashes=inputs, snapshot_hashes=snapshots,
                  request={"name": "screen_design", "arguments": {"design_folder": "flying-wing-1",
                                                                  "mission_declaration": declaration}})
    installed = dict(model_bindings=methods, native={"avl": {"sha256": control.preflight.AVL}})
    saved = response | dict(schema="fw-routine-result-v1", kind="mission", design_folder="flying-wing-1",
                            solver_deployment=installed["native"])
    del saved["result_path"]
    path.write_bytes(control.preflight.canonical(saved))
    return run, loaded, response, installed


class ControllerControls(TestCase):
    def test_reconciles_complete_progress_and_retains_original_clock(self):
        for configuration in (control.preflight.D1, control.preflight.D2, control.preflight.R2):
            events, preview, response, state = capture(configuration)
            self.assertEqual(control.validate_events(events, preview, response, state), {"at_ns": 17, "utc_ns": 107})

    def test_rejects_preview_drift_native_mismatch_and_late_commit(self):
        for drift in ("plan", "reap", "clock", "receipt"):
            events, preview, response, state = capture()
            if drift == "plan":
                events[1]["event"]["plan_fingerprint"] = "foreign"
            elif drift == "reap":
                events[4]["event"]["pid"] = 111
            elif drift == "clock":
                state["reply"]["at_ns"] = 16
            else:
                events[-1]["event"]["result"] = "/foreign/result.json"
            with self.subTest(drift=drift), self.assertRaises(control.ControllerError):
                control.validate_events(events, preview, response, state)

    def test_not_started_requires_zero_native_and_no_commit(self):
        events, preview, _, state = capture()
        self.assertIsNone(control.validate_events(events[:1], preview, {"status": "not_started"}, state))
        with self.assertRaises(control.ControllerError):
            control.validate_events(events, preview, {"status": "not_started"}, state)

    def test_committed_saved_result_binds_independent_expected_tree(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            run, loaded, response, installed = saved_fixture(root)
            control.clean_support(loaded, response, installed)
            reported, expected = control.saved_expected(root, loaded, response, installed)
            self.assertEqual(reported, run)
            self.assertEqual(expected["schema"], control.TREE_EXPECTED)
            self.assertEqual(expected["result_sha256"], control.preflight.checksum(run / "result.json"))
            self.assertEqual(expected["input_hashes"], loaded["input_hashes"])
            self.assertEqual(expected["snapshot_hashes"], loaded["snapshot_hashes"])
            response["result_path"] = str(run / "other.json")
            with self.assertRaisesRegex(control.ControllerError, "canonical destination"):
                control.saved_expected(root, loaded, response, installed)

    def test_rejects_changed_scheduler_and_wrong_snapshot_or_v2_policy(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            run, loaded, response, installed = saved_fixture(root)
            for field in ("snapshot_hashes", "experiment"):
                altered = deepcopy(response)
                altered["bindings"][field] = {}
                with self.assertRaises(control.ControllerError):
                    control.clean_support(loaded, altered, installed)
            (run / "scheduler.json").write_bytes(b"changed")
            with self.assertRaisesRegex(control.ControllerError, "scheduler index"):
                control.saved_expected(root, loaded, response, installed)

    def test_admission_requires_same_registration_and_cgroup(self):
        value = dict(schema=control.ADMISSION, registration_sha256=STUB, hard_receipt_timeout_s=5400,
                     cleanup_timeout_s=30, holder={"path": "/fake/lock", "owner": "Example", "host": socket.gethostname(),
                                                  "pid": 101, "start_ticks": 4, "start_utc": "2026-12-17T00:00:00+00:00"},
                     supervisor={"pid": 102, "start_ticks": 5}, cgroup={"path": "/example.scope",
                     "memory_max_bytes": control.MEMORY, "swap_max_bytes": 0, "cpu_affinity": control.preflight.CPUS})
        control.review_admission(value, STUB)
        with self.assertRaisesRegex(control.ControllerError, "registration"):
            control.review_admission(value, "b" * 64)
        value["cgroup"]["path"] = "/"
        with self.assertRaisesRegex(control.ControllerError, "resource scope"):
            control.review_admission(value, STUB)

    def test_seqpacket_defines_exact_one_shot_go_and_stop(self):
        entry = {"holder": {"path": "/fake/lock"}, "supervisor": {}, "cgroup": {"path": "/example.scope"}}
        first, second = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with first, second:
            checked = control.Guard(entry, first.fileno(), Event())
            checked.control = first
            first.setblocking(False)
            self.assertIsNone(checked.packet())
            second.send(b"GO\n")
            self.assertEqual(checked.packet(), b"GO\n")
            second.send(b"STOP\n")
            self.assertEqual(checked.packet(), b"STOP\n")
            second.shutdown(socket.SHUT_WR)
            self.assertEqual(checked.packet(), b"")

    def test_consumption_record_prevents_retry_in_another_capture(self):
        with TemporaryDirectory() as directory:
            parent = Path(directory)
            root, first, second = (parent / name for name in ("arm", "first", "second"))
            for path in (root, first, second):
                path.mkdir()
            guard = SimpleNamespace(lease=(7, 42, 1001, b'{"owner":"public fixture"}'))
            with patch.object(control, "process_identity", return_value={"pid": 17, "start_ticks": 1}):
                control.start_record(root, first, STUB, STUB, guard)
                with self.assertRaises(FileExistsError):
                    control.start_record(root, second, STUB, STUB, guard)
            self.assertTrue((first / "started.json").is_file())
            self.assertFalse((second / "started.json").exists())

    def test_watchdog_sends_exact_cancellation_or_cancels_startup(self):
        class EndPoll(Exception):
            pass

        @contextmanager
        def move_on_after(_time):
            yield SimpleNamespace(cancel_called=False)

        async def finish_iteration(_time):
            raise EndPoll

        fake_anyio = SimpleNamespace(move_on_after=move_on_after, sleep=finish_iteration)
        for active in (True, False):
            rows, notices = [], []
            scope = SimpleNamespace(cancelled=False)
            scope.cancel = lambda: setattr(scope, "cancelled", True)
            state = {"scope": scope, "deadline_ns": 1}
            if active:
                state |= {"request_id": 36, "submission": {"at_ns": 1}, "session": "mock-session"}

            async def cancellation(session, request_id, reason):
                notices.append((session, request_id, reason))
                state["scope"] = None  # The fake session finishes after the notification.

            def boundary(event, **fields):
                rows.append((event, fields))

            guard = SimpleNamespace(check=lambda: None)
            with patch.dict(sys.modules, {"anyio": fake_anyio}), self.assertRaises(EndPoll):
                asyncio.run(control.watch(guard, {"cleanup_timeout_s": 2}, state, boundary, cancellation))
            if active:
                self.assertEqual(notices, [("mock-session", 36, "ordinary_receipt_timeout")])
                self.assertEqual(rows[-1], ("cancel_notice_sent", {"request_id": 36}))
            else:
                self.assertEqual(notices, [])
                self.assertTrue(scope.cancelled)
                self.assertEqual(rows[-1], ("stop_requested", {"reason": "server_startup_timeout"}))

    def test_delayed_stdio_start_denies_stop_or_timeout_before_submission(self):
        class EndPoll(Exception):
            pass

        class MockCancelScope:
            def __enter__(self):
                self.task = asyncio.current_task()
                self.cancelled_caught = False
                self.cancel_called = False
                return self

            def cancel(self):
                self.cancel_called = True
                self.task.cancel()

            def __exit__(self, exc_type, _result, _trace):
                self.cancelled_caught = self.cancel_called and exc_type is asyncio.CancelledError
                return self.cancelled_caught

        async def finish_iteration(_time):
            raise EndPoll

        async def scenario(reason, ignores_cancellation):
            entered = asyncio.Event()
            state = {"deadline_ns": 100}
            ticks = [10]
            stop_flag = [False]
            submitted = []
            notices = []

            def check():
                if stop_flag[0]:
                    raise control.ControllerError("supervisor_stop")

            async def cancel_notice(*_):
                notices.append("unexpected cancellation without a request")

            @control.asynccontextmanager
            async def delayed_stdio(_server, _output):
                entered.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    if not ignores_cancellation:
                        raise
                yield "mock-server"

            async def launch():
                async with control.supervised_stdio(state, guard, delayed_stdio, {}, None) as server:
                    submitted.append(server)

            guard = SimpleNamespace(check=check)
            mock_anyio = SimpleNamespace(CancelScope=MockCancelScope, sleep=finish_iteration)
            with (patch.dict(sys.modules, {"anyio": mock_anyio}),
                  patch.object(control, "monotonic_ns", side_effect=lambda: ticks[0])):
                task = asyncio.create_task(launch())
                await entered.wait()
                self.assertIsNotNone(state["scope"])
                if reason == "supervisor_stop":
                    stop_flag[0] = True
                else:
                    ticks[0] = 101
                with self.assertRaises(EndPoll):
                    await control.watch(guard, {"cleanup_timeout_s": 2}, state, lambda *a, **k: None, cancel_notice)
                self.assertEqual(state["stop"], reason)
                with self.assertRaisesRegex(control.ControllerError, reason):
                    await task
            self.assertEqual(submitted, [])
            self.assertEqual(notices, [])
            self.assertIsNone(state["scope"])

        for reason in ("supervisor_stop", "server_startup_timeout"):
            for swallowed in (False, True):
                with self.subTest(reason=reason, cancelled_start_returned=swallowed):
                    asyncio.run(scenario(reason, swallowed))

    def test_latched_stop_and_elapsed_startup_deadline_reject_submission(self):
        guard = SimpleNamespace(check=lambda: None)
        with self.assertRaisesRegex(control.ControllerError, "supervisor_stop"):
            control.allow_startup_or_submission({"stop": "supervisor_stop", "deadline_ns": 100}, guard)
        state = {"deadline_ns": 100}
        with (patch.object(control, "monotonic_ns", return_value=101),
              self.assertRaisesRegex(control.ControllerError, "server_startup_timeout")):
            control.allow_startup_or_submission(state, guard)
        self.assertEqual(state["stop_at_ns"], 100)

    def test_cleanup_requires_empty_scope_observed_by_exact_deadline(self):
        async def run(observed):
            reading = [90]
            populations = iter(([1234], []))
            rows = []

            async def delayed_view(_time):
                reading[0] = observed

            guard = SimpleNamespace(others=lambda: next(populations))
            with (patch.dict(sys.modules, {"anyio": SimpleNamespace(sleep=delayed_view)}),
                  patch.object(control, "monotonic_ns", side_effect=lambda: reading[0])):
                clean = await control.clean_processes(guard, 100, lambda kind, **fields: rows.append((kind, fields)))
            self.assertEqual(rows, [("cleanup_checked", {"cleanup_deadline_ns": 100, "observed_ns": observed,
                                                          "deadline_met": observed <= 100, "remaining": []})])
            return clean

        self.assertTrue(asyncio.run(run(99)))
        self.assertTrue(asyncio.run(run(100)))
        self.assertFalse(asyncio.run(run(101)))

    def test_reservation_helper_digest_is_checked_before_executing(self):
        foreign = b"raise AssertionError('wrong bytes executed')"
        with (patch.object(control.subprocess, "check_output", return_value=foreign) as git,
              self.assertRaisesRegex(control.ControllerError, "reservation helper digest")):
            control.load_holder("mock-git")
        self.assertEqual(git.call_args.args[0],
                         ("mock-git", "show", f"{control.HOLDER_REVISION}:{control.HOLDER_PATH}"))
        trusted = b'pinned_origin = __file__\n'
        with (patch.object(control.subprocess, "check_output", return_value=trusted),
              patch.object(control, "HOLDER_SHA256", control.preflight.digest(trusted))):
            holder = control.load_holder("mock-git")
        self.assertEqual(holder.pinned_origin, str(control.REPO / control.HOLDER_PATH))

    def test_exact_registration_and_input_closure_is_rechecked_at_submission(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs"
            inputs.mkdir()
            source = inputs / "original.txt"
            source.write_text("original")
            spec = {"client_bytecode_root": "/private/empty", "python": {"path": "/venv/bin/python"},
                    "stock_avl": {"path": "/native/avl"}, "flow5_worker": {"path": "/native/flow"},
                    "flow5_libraries": {name: {"path": "/native/" + name} for name in control.preflight.LIBRARIES}}
            server = control.preflight.server_spec(root, spec, control.preflight.D2)
            request = {"name": "screen_design", "arguments": {"preview": False}}
            preview_sha = control.preflight.write_json(root / "preview-response.json", {"synthetic": True})
            receipt_sha = control.preflight.write_json(root / "preview-receipt.json",
                                                       {"files": {"preview-response.json": preview_sha}})
            prepared = dict(configuration=control.preflight.D2, deployment=spec, server_cwd={},
                            bytecode_prefixes={}, input_tree=control.preflight.folder_inventory(inputs),
                            preflight_sha256=control.preflight.checksum(Path(control.preflight.__file__)))
            record = dict(prepared_sha256=control.preflight.write_json(root / "prepared.json", prepared),
                          preview_receipt_sha256=receipt_sha,
                          screen_request_sha256=control.preflight.write_json(root / "screen-request.json", request),
                          controller_sha256=control.preflight.checksum(Path(control.__file__)))
            registration_sha = control.preflight.write_json(root / "registration.json", record)
            loaded = dict(registration=record, prepared=prepared, request=request, server=server)
            guard = SimpleNamespace(go=True, check=lambda: None)
            with patch.multiple(control.preflight, check_server_cwd=lambda *a: None,
                                check_bytecode_roots=lambda *a, **k: None, verify_python_context=lambda *a: None):
                control.pre_dispatch(root, registration_sha, loaded, guard)
                with self.assertRaisesRegex(control.ControllerError, "artifact changed"):
                    control.pre_dispatch(root, STUB, loaded, guard)
                source.write_text("changed without re-registration")
                with self.assertRaisesRegex(control.ControllerError, "staged public inputs changed"):
                    control.pre_dispatch(root, registration_sha, loaded, guard)
