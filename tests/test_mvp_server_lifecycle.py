"""The study server must stop what it starts, keep answering and reply briefly."""

import asyncio
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from threading import Event, Thread
from time import perf_counter, sleep, time
from types import SimpleNamespace

import psutil
import pytest

import planeopt
from planeopt import propulsion
from planeopt.mvp_candidate import content_hash
from planeopt.mvp_fw_avl import default_avl_command
from planeopt.mvp_runtime import (
    ComputeSettings, EvaluationCancelled, EvaluationRuntime, InfrastructureFailure, infrastructure_failure,
    map_process_cases,
)
from planeopt.mvp_server import (
    SNAPSHOT_LOCK, SNAPSHOT_MINIMUM_AGE_SECONDS, SNAPSHOT_PREFIX, compare, comparison_summary, evaluation_summary,
    input_snapshot, run_in_thread, save_run, server,
)
from test_fw_bundle_contract import EXAMPLE
from test_mvp_fw_candidate import _bound_evidence
from test_mvp_fw_service import fw_design  # noqa: F401
from test_mvp_service import CATALOG, _candidate, design, server_parameters  # noqa: F401

PACKAGE = Path(planeopt.__file__).resolve().parent

# An evaluation of the revision "slow" holds two case workers. Each starts a child that stands in
# for AVL and keeps a temporary directory. One worker sleeps and the other never leaves Python.
SLOW_STUDY = '''
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
from planeopt import mvp_evaluate, mvp_server
from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime, map_process_cases

def held_case(task):
    folder, index = task
    files = tempfile.mkdtemp(prefix="fw-avl-")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], cwd=files)
    report = Path(folder, f"held-{os.getpid()}.part")
    report.write_text(json.dumps([os.getpid(), child.pid]))
    report.rename(report.with_suffix(".json"))
    while True:
        if index:
            time.sleep(.1)

def hold(folder):
    return map_process_cases(held_case, [(str(folder), index) for index in range(2)], worker_memory_bytes=1)

evaluate = mvp_evaluate.evaluate

def slow_evaluate(local, revision, *rest):
    return hold(os.environ["HELD_REPORTS"]) if revision == "slow" else evaluate(local, revision, *rest)

if __name__ == "__main__":
    if sys.argv[1:] == ["hold"]:
        with EvaluationRuntime(ComputeSettings("custom", 2, False)).scope():
            hold(os.environ["HELD_REPORTS"])
    else:
        mvp_evaluate.evaluate = slow_evaluate
        mvp_server.main()
'''


@pytest.fixture
def held(tmp_path):
    """A script with held case workers, the folder of their reports and their temporary directory."""
    if EvaluationRuntime(ComputeSettings("custom", 2, False)).cpu_limit < 2:
        pytest.skip("Case workers need two CPUs")
    script = tmp_path / "slow_study.py"
    script.write_text(SLOW_STUDY, encoding="utf-8")
    reports, temporary = tmp_path / "reports", tmp_path / "temporary"
    reports.mkdir()
    temporary.mkdir()
    environment = {"HELD_REPORTS": str(reports), "TMPDIR": str(temporary), "TEMP": str(temporary), "TMP": str(temporary)}
    yield SimpleNamespace(script=script, reports=reports, temporary=temporary, environment=environment)
    for process in _processes(reports):
        process.kill()


def _processes(reports):
    found = []
    for report in reports.glob("held-*.json"):
        for pid in json.loads(report.read_text()):
            try:
                process = psutil.Process(pid)
                if process.status() != psutil.STATUS_ZOMBIE:
                    found.append(process)
            except psutil.NoSuchProcess:
                pass
    return found


def _wait_for(condition, seconds=60):
    deadline = perf_counter() + seconds
    while not condition():
        if perf_counter() > deadline:
            return False
        sleep(.02)
    return True


def test_killing_the_evaluating_process_ends_its_case_workers(held):
    environment = {**os.environ, **held.environment, "PYTHONPATH": str(PACKAGE.parent)}
    parent = subprocess.Popen([sys.executable, str(held.script), "hold"], env=environment, stdin=subprocess.DEVNULL)
    try:
        assert _wait_for(lambda: len(_processes(held.reports)) == 4)
        # With a venv launcher the evaluating process is the launcher's child.
        evaluating = psutil.Process(json.loads(next(held.reports.glob("held-*.json")).read_text())[0]).parent()
        assert any(held.temporary.rglob("fw-avl-*"))
        evaluating.kill()
        assert _wait_for(lambda: not _processes(held.reports), seconds=10)
        assert _wait_for(lambda: not any(held.temporary.rglob("fw-avl-*")), seconds=10)
    finally:
        parent.kill()
        parent.wait(timeout=30)


def test_step_distance_workers_end_with_the_process_that_started_them(tmp_path):
    """They run outside the evaluation's case workers, so they watch their parent themselves."""
    script = tmp_path / "distances.py"
    script.write_text('''
import os, time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from planeopt import mvp_loft

mvp_loft.load_step_skin = lambda step: None

def wait(folder):
    Path(folder, f"held-{os.getpid()}.part").write_text(f"[{os.getpid()}]")
    Path(folder, f"held-{os.getpid()}.part").rename(Path(folder, f"held-{os.getpid()}.json"))
    time.sleep(300)

if __name__ == "__main__":
    with ProcessPoolExecutor(2, get_context("spawn"), mvp_loft.init_distance_worker, ("skin.step",)) as pool:
        list(pool.map(wait, [os.environ["HELD_REPORTS"]] * 2))
''', encoding="utf-8")
    environment = {**os.environ, "HELD_REPORTS": str(tmp_path), "PYTHONPATH": str(PACKAGE.parent)}
    parent = subprocess.Popen([sys.executable, str(script)], env=environment, stdin=subprocess.DEVNULL)
    try:
        assert _wait_for(lambda: len(_processes(tmp_path)) == 2)
        psutil.Process(json.loads(next(tmp_path.glob("held-*.json")).read_text())[0]).parent().kill()
        assert _wait_for(lambda: not _processes(tmp_path), seconds=10)
    finally:
        parent.kill()
        parent.wait(timeout=30)
        for process in _processes(tmp_path):
            process.kill()


def _end_abruptly(value):
    os._exit(value)


def test_a_dead_case_worker_names_memory_and_the_cpu_limit():
    runtime = EvaluationRuntime(ComputeSettings("custom", 2, False))
    if runtime.cpu_limit < 2:
        pytest.skip("Case workers need two CPUs")
    with runtime.scope(), pytest.raises(InfrastructureFailure, match="ran out of memory.*lower cpu_limit"):
        map_process_cases(_end_abruptly, [1, 1], worker_memory_bytes=1)


# A flying-wing study whose named step kills its case worker, as the system does when memory runs out.
DYING_STUDY = '''
import os, time
from pathlib import Path
from threading import Thread
from planeopt import mvp_fw_study, mvp_runtime, mvp_server

def wing_stall(*args, **kwargs):
    return dict(v_stall_ms=7.5, cl_at_first_section_stall=1., critical_semispan_fraction=.3, critical_y=.15,
                critical_station={"airfoil": "controlled section"}, elevon_section_lift_fraction=.65)

def ll_comparison(*args, same_geometry, meshes, **kwargs):
    return dict(valid=False, same_geometry=same_geometry, meshes=[
        dict(strips_per_interval=strips, valid=False, reason="Not run") for strips in meshes])

# The stall and the diagnostics are controlled, so that the dying task is soon the last one.
mvp_fw_study.wing_stall, mvp_fw_study.ll_comparison = wing_stall, ll_comparison
mvp_fw_study.prepare_wing_stall = wing_stall
mvp_fw_study.finish_wing_stall = lambda prepared: prepared
mvp_fw_study.span_loading = mvp_fw_study.ll_elevon_roll = lambda *args: {}
mvp_fw_study._Study.recommend_cg = lambda self: dict(status="open", reason="Not scanned")
if step := os.environ["DYING_STEP"]:
    solve = getattr(mvp_fw_study._Study, step)

    dying, alone = (Path(os.environ["DYING_FOLDER"], name) for name in ("dying", "alone"))

    def die_last(*args):
        """The first task to come here ends its worker once every other task has finished."""
        try:
            dying.touch(exist_ok=False)
        except FileExistsError:
            return solve(*args)
        while not alone.exists():
            time.sleep(.05)
        os._exit(9)

    setattr(mvp_fw_study._Study, step, die_last)

    class Scheduler(mvp_runtime._ProcessScheduler):
        """Tells the dying task when it has been the only one for a second."""

        def __init__(self, runtime):
            super().__init__(runtime)
            Thread(target=self.watch, daemon=True).start()

        def watch(self):
            quiet = 0
            while quiet < 20:
                time.sleep(.05)
                quiet = quiet + 1 if dying.exists() and self.running == 1 and not self.pending else 0
            alone.touch()

    mvp_runtime._ProcessScheduler = Scheduler

if __name__ == "__main__":
    mvp_server.main()
'''


@pytest.mark.parametrize("step, reason", [
    # The full-throttle trims only add W3 rows and the roll settings only W5 rows, whose handlers
    # record solver errors as open evidence.
    ("_full_trim", "case worker process ended abruptly.*ran out of memory.*lower cpu_limit"),
    ("_roll_setting", "case worker process ended abruptly.*ran out of memory.*lower cpu_limit"),
    ("", "AVL process was ended by SIGKILL.*ran out of memory.*lower cpu_limit"),
])
def test_a_dead_worker_or_avl_fails_the_run_instead_of_opening_a_check(fw_design, tmp_path, step, reason):  # noqa: F811
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    if sys.platform == "win32":
        pytest.skip("The stand-in AVL is a POSIX shell script")
    if EvaluationRuntime(ComputeSettings("custom", 2, False)).cpu_limit < 2:
        pytest.skip("Case workers need two CPUs")
    executable = default_avl_command()
    if executable is None:
        pytest.skip("AVL executable unavailable")
    if not step:
        executable = tmp_path / "avl"
        executable.write_text("#!/bin/sh\nkill -9 $$\n", encoding="utf-8")
        executable.chmod(0o755)
    script = tmp_path / "dying_study.py"
    script.write_text(DYING_STUDY, encoding="utf-8")
    # Evidence bound to this workbook and approved parts give the study a mass and power to trim with.
    workbook = content_hash((fw_design / "workbook.xlsx").read_bytes())
    _bound_evidence(fw_design / "geometry" / EXAMPLE.name, edit_spar=lambda source: source.update(workbook_sha256=workbook))
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    for path in CATALOG.glob("*.json"):
        entry = {**json.loads(path.read_bytes()), "approval": "approved"}
        (catalog / path.name).write_text(json.dumps(entry), encoding="utf-8")
    parameters = server_parameters(
        "--designs-root", str(fw_design.parent), "--catalog", str(catalog), "--compute-mode", "custom",
        "--cpu-limit", "4",
        env={"DYING_STEP": step, "DYING_FOLDER": str(tmp_path),
             "PATH": os.pathsep.join([str(Path(executable).parent), os.environ["PATH"]])})
    parameters.args[:2] = [str(script)]

    async def exercise():
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(minutes=5)) as client:
                await client.initialize()
                return await client.call_tool("evaluate_candidate", {
                    "design_folder": fw_design.name, "candidate_revision": EXAMPLE.name})

    result = asyncio.run(exercise())
    assert result.isError and re.search(reason, str(result.content)), result.content
    assert list((fw_design / "runs").iterdir() if (fw_design / "runs").exists() else ()) == []


def test_a_run_whose_worker_died_is_never_saved(design):  # noqa: F811
    """A handler that recorded the failure as an open row cannot publish it."""
    runtime = EvaluationRuntime(ComputeSettings("custom", 2, False))
    if runtime.cpu_limit < 2:
        pytest.skip("Case workers need two CPUs")
    with runtime.scope():
        with pytest.raises(InfrastructureFailure):
            map_process_cases(_end_abruptly, [1], worker_memory_bytes=1)
        with pytest.raises(InfrastructureFailure, match="ran out of memory.*lower cpu_limit"):
            save_run(design, dict(kind="evaluation", requirements={"W3": {"status": "open"}}), "evaluation")
    assert not list((design / "runs").iterdir())


def _swallowed_avl_failure(value):
    try:
        raise infrastructure_failure("An AVL process was ended by SIGKILL")
    except InfrastructureFailure:
        return value


def test_a_failure_swallowed_inside_a_case_worker_still_fails_the_run():
    runtime = EvaluationRuntime(ComputeSettings("custom", 2, False))
    if runtime.cpu_limit < 2:
        pytest.skip("Case workers need two CPUs")
    with runtime.scope(), pytest.raises(InfrastructureFailure, match="SIGKILL"):
        map_process_cases(_swallowed_avl_failure, [1, 2], worker_memory_bytes=1)
    with pytest.raises(InfrastructureFailure, match="SIGKILL"):
        runtime.check()


def test_cancelled_and_disconnected_evaluations_stop_while_the_server_answers(design, held):  # noqa: F811
    pytest.importorskip("mcp")
    from mcp import ClientSession, McpError, types
    from mcp.client.stdio import stdio_client

    _candidate(design, "slow")
    parameters = server_parameters("--designs-root", str(design.parent), "--catalog", str(CATALOG),
                                   "--compute-mode", "custom", "--cpu-limit", "2", env=held.environment)
    parameters.args[:2] = [str(held.script)]
    runs = design / "runs"

    async def until(condition):
        assert await asyncio.to_thread(_wait_for, condition)

    async def exercise():
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=90)) as client:
                await client.initialize()

                def evaluate(revision):
                    return asyncio.create_task(client.call_tool("evaluate_candidate", {
                        "design_folder": design.name, "candidate_revision": revision}))

                request = client._request_id
                slow = evaluate("slow")
                await until(lambda: len(_processes(held.reports)) == 4)
                # The second evaluation waits for the first while the server answers.
                waiting = evaluate("pending")
                start = perf_counter()
                await client.send_ping()
                assert perf_counter() - start < 5
                assert not slow.done() and not waiting.done()

                await client.send_notification(types.ClientNotification(types.CancelledNotification(
                    params=types.CancelledNotificationParams(requestId=request))))
                with pytest.raises(McpError, match="cancelled"):
                    await slow
                result = await waiting
                assert not result.isError, result.content
                # The waiting evaluation started only once the cancelled one was gone.
                assert not _processes(held.reports)
                assert not any(held.temporary.iterdir())
                assert [path.name for path in runs.iterdir()] == [result.structuredContent["run_id"]]

                last = evaluate("slow")
                await until(lambda: len(_processes(held.reports)) == 4)
                last.cancel()

    asyncio.run(exercise())
    assert _wait_for(lambda: not _processes(held.reports), seconds=10)
    assert len(list(runs.iterdir())) == 1


def test_cancelled_call_ends_even_when_its_work_never_started():
    """A cancellation that arrives before the work's thread starts must not leave the call waiting for it."""
    anyio = pytest.importorskip("anyio")
    started, ended = [], []

    async def exercise():
        with anyio.CancelScope() as scope:
            scope.cancel()
            await run_in_thread(lambda: started.append("pre-cancelled"))
        assert scope.cancelled_caught
        # A running call can be stopped even while it holds the only default thread token.
        limiter = anyio.to_thread.current_default_thread_limiter()
        limiter.total_tokens = 1
        entered, stopped = Event(), Event()

        def work():
            started.append("running")
            entered.set()
            assert stopped.wait(5.)

        async with anyio.create_task_group() as tasks:
            tasks.start_soon(run_in_thread, work, stopped.set)
            assert await asyncio.to_thread(entered.wait, 5.)
            tasks.cancel_scope.cancel()
        assert stopped.is_set()

    # A shielded wait ignores any timeout, so a regression is bounded from outside the event loop.
    runner = Thread(target=lambda: ended.append(asyncio.run(exercise())), daemon=True)
    runner.start()
    runner.join(30)
    assert ended == [None] and started == ["running"]


def test_direct_cancellation_does_not_start_work_waiting_for_a_thread_token():
    anyio = pytest.importorskip("anyio")
    entered, release = Event(), Event()
    ran = []

    def hold_only_token():
        entered.set()
        assert release.wait(5.)

    async def exercise():
        limiter = anyio.to_thread.current_default_thread_limiter()
        limiter.total_tokens = 1
        holding = asyncio.create_task(anyio.to_thread.run_sync(hold_only_token))
        try:
            assert await asyncio.to_thread(entered.wait, 5.)
            waiting = asyncio.create_task(run_in_thread(lambda: ran.append(True)))
            with anyio.fail_after(2.):
                while limiter.statistics().tasks_waiting != 1:
                    await anyio.sleep(.01)
            waiting.cancel()
            assert (await asyncio.wait([waiting], timeout=2.))[0] == {waiting}
            with pytest.raises(asyncio.CancelledError):
                await waiting
        finally:
            release.set()
            await holding

    asyncio.run(exercise())
    assert not ran


def test_a_stop_callback_failure_still_waits_for_the_work_to_end():
    pytest.importorskip("anyio")
    running, release, stop_failed = Event(), Event(), Event()

    def work():
        running.set()
        assert release.wait(5.)

    def stop():
        stop_failed.set()
        raise OSError("Test stop callback failed")

    async def exercise():
        call = asyncio.create_task(run_in_thread(work, stop))
        try:
            assert await asyncio.to_thread(running.wait, 5.)
            call.cancel()
            assert await asyncio.to_thread(stop_failed.wait, 2.)
            assert (await asyncio.wait([call], timeout=.05))[1] == {call}
        finally:
            release.set()
            with pytest.raises(ExceptionGroup) as errors:
                await call
            error, = errors.value.exceptions
            assert isinstance(error, OSError) and str(error) == "Test stop callback failed"

    asyncio.run(exercise())


# Evaluations that wait to be cancelled or return at once, so that many cancellations can be timed.
STUB_STUDY = '''
import time
from planeopt import fingerprint, mvp_evaluate, mvp_server
from planeopt.mvp_runtime import active_runtime

def stub(local, revision, *rest):
    while revision == "held":
        active_runtime().check_cancelled()
        time.sleep(.0005)
    return dict(kind="evaluation", revision=revision, requirements={})

mvp_evaluate.evaluate = stub
fingerprint.require_unchanged_package = lambda: None
mvp_server.main()
'''


def test_a_queued_call_cancelled_as_the_running_one_stops_never_blocks_the_next(design, tmp_path):  # noqa: F811
    """The queued call takes the evaluation lock while its own cancellation is on the way."""
    pytest.importorskip("mcp")
    from mcp import ClientSession, types
    from mcp.client.stdio import stdio_client

    for revision in ("held", "quick"):
        _candidate(design, revision)
    script, catalog = tmp_path / "stub_study.py", tmp_path / "catalog"
    script.write_text(STUB_STUDY, encoding="utf-8")
    catalog.mkdir()
    parameters = server_parameters("--designs-root", str(design.parent), "--catalog", str(catalog),
                                   "--compute-mode", "custom", "--cpu-limit", "1")
    parameters.args[:2] = [str(script)]
    trials, finished = 400, 0

    async def exercise():
        nonlocal finished
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=20)) as client:
                await client.initialize()

                async def evaluate(revision):
                    request = client._request_id
                    call = asyncio.create_task(client.call_tool("evaluate_candidate", {
                        "design_folder": design.name, "candidate_revision": revision}))
                    while client._request_id == request:
                        await asyncio.sleep(0)
                    return call, types.ClientNotification(types.CancelledNotification(
                        params=types.CancelledNotificationParams(requestId=request)))

                for trial in range(trials):
                    (running, cancel_running), (queued, cancel_queued) = await evaluate("held"), await evaluate("held")
                    await asyncio.sleep(.004)
                    await client.send_notification(cancel_running)
                    # Sweep the second cancellation across the moment the queued call gets the lock.
                    deadline = perf_counter() + (trial % 100) * 5e-5
                    while perf_counter() < deadline:
                        await asyncio.sleep(0)
                    await client.send_notification(cancel_queued)
                    await asyncio.gather(running, queued, return_exceptions=True)
                    quick, _ = await evaluate("quick")
                    result = await quick
                    assert not result.isError, result.content
                    finished += 1

    asyncio.run(exercise())
    assert finished == trials
    assert len(list((design / "runs").iterdir())) == trials


def test_server_refuses_to_evaluate_after_its_code_or_tables_change(design, tmp_path):  # noqa: F811
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    source = tmp_path / "installed"
    shutil.copytree(PACKAGE, source / "planeopt", ignore=shutil.ignore_patterns("__pycache__"))
    parameters = server_parameters("--designs-root", str(design.parent), "--catalog", str(CATALOG))
    parameters.env["PYTHONPATH"], parameters.cwd = str(source), source

    async def exercise():
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=90)) as client:
                await client.initialize()

                async def evaluate():
                    return await client.call_tool("evaluate_candidate", {
                        "design_folder": design.name, "candidate_revision": "pending"})

                assert not (await evaluate()).isError
                for name in ("mvp_flight.py", "data/props/apc_11x6.json"):
                    path = source / "planeopt" / name
                    original = path.read_bytes()
                    path.write_bytes(original + b"\n")
                    refused = await evaluate()
                    assert refused.isError
                    assert "code changed on disk; restart the server" in str(refused.content)
                    path.write_bytes(original)
                assert not (await evaluate()).isError

    asyncio.run(exercise())
    assert len(list((design / "runs").iterdir())) == 2


def test_server_refuses_a_propeller_table_override(design, tmp_path, monkeypatch):  # noqa: F811
    pytest.importorskip("mcp")
    monkeypatch.setenv(propulsion.PROPS_DIR_ENV, str(tmp_path))
    with pytest.raises(ValueError, match=propulsion.PROPS_DIR_ENV):
        server(design.parent, CATALOG)
    started = subprocess.run(
        [sys.executable, "-m", "planeopt.mvp_server", "--designs-root", str(design.parent), "--catalog", str(CATALOG)],
        env={**os.environ, "PYTHONPATH": str(PACKAGE.parent)}, stdin=subprocess.DEVNULL, capture_output=True,
        text=True, timeout=60,
    )
    assert started.returncode == 2
    assert propulsion.PROPS_DIR_ENV in started.stderr and "Traceback" not in started.stderr


def test_unknown_design_folder_has_a_clean_message(design):  # noqa: F811
    pytest.importorskip("mcp")
    service = server(design.parent, CATALOG)
    for tool, arguments in (("evaluate_candidate", {"candidate_revision": "pending"}),
                            ("compare_candidates", {"evaluation_ids": ["one", "two"]})):
        with pytest.raises(Exception, match="Unknown design folder 'missing'"):
            asyncio.run(service.call_tool(tool, {"design_folder": "missing", **arguments}))


def _hand_launch_record(revision, *, lift_margin="fails"):
    cases = [{"case": f"warm case {index}", "status": "pass", "detail": "x" * 200} for index in range(100)]
    blockers = ["W6"] + ["cruise_lift_margin"] * (lift_margin == "fails")
    return dict(
        kind="evaluation", revision=revision, departure="hand_launch", not_checked=["Slipstream"],
        comparison_conditions={"mass_cases": ["pack_aft"], "model_digest": "a",
                               "study_speeds": {"cruise_speed_ms": 12., "fast_speed_ms": 18.}},
        requirements={f"W{index}": dict(status="passes", reason="Measured", type="must", criteria=["check"],
                                        margin=1., cases=cases) for index in range(1, 13)},
        library_checks={"cruise_lift_margin": dict(status=lift_margin, reason="Lift share 0.75", cases=cases),
                        "other_library_check": dict(status="passes", reason="Inside", cases=cases)},
        recommended_cg={"status": "bounded", "min_mm": 1., "max_mm": 2., "flight_release_blockers": blockers,
                        "flight_release_status": "blocked", "cruise_trim_cases_deg": {"warm": 1.}},
        tracked={"pitch_authority": {"solver": "AVL"}, "ll_elevon_roll": {"warm": cases}},
        primary_measure=dict(expected=7., low=6.5, high=7.5, eligibility="ineligible", reason="Estimate",
                             eligibility_reason="A must requirement failed", blockers=blockers),
        runtime=dict(setting={"mode": "all"}, effective_cpu_limit=8, peak_concurrent_workers=8, wall_seconds=30.,
                     machine={"platform": "test"}, stages=[
                         {"stage": f"stage_{index % 20}", "labels": {"case": index}, "calls": 2,
                          "inclusive_seconds": 1., "exclusive_seconds": float(index % 20)} for index in range(1700)]),
    )


def test_replies_stay_short_and_name_the_saved_files(tmp_path):
    record = _hand_launch_record("one")
    path = tmp_path / "result.json"
    summary = evaluation_summary({**record, "run_id": "evaluation-1"}, path)
    assert len(json.dumps(summary, indent=2)) < 30_000 < len(json.dumps(record))
    assert summary["result"] == str(path)
    assert summary["requirements"]["W1"] == dict(status="passes", reason="Measured", type="must", criteria=["check"],
                                                 margin=1.)
    assert summary["library_checks"]["cruise_lift_margin"] == dict(status="fails", reason="Lift share 0.75")
    assert "cruise_trim_cases_deg" not in summary["recommended_cg"]
    assert summary["recommended_cg"]["flight_release_blockers"] == ["W6", "cruise_lift_margin"]
    assert summary["tracked"] == {"pitch_authority": {"solver": "AVL"}}
    stages = summary["runtime"]["largest_stages"]
    assert summary["runtime"]["wall_seconds"] == 30. and "stages" not in summary["runtime"]
    assert len(stages) == 10
    assert stages[0] == {"stage": "stage_19", "calls": 170, "exclusive_seconds": 19. * 85}


def test_comparison_reply_is_short_and_its_page_lists_library_blockers(design):  # noqa: F811
    ids = [save_run(design, record, "evaluation")["run_id"] for record in (
        _hand_launch_record("one"), _hand_launch_record("two", lift_margin="passes"))]
    record = compare(design, ids)
    folder = design / "runs" / record["run_id"]
    assert json.loads((folder / "result.json").read_text(encoding="utf-8")) == record
    reply = comparison_summary(record, folder / "result.json")
    assert len(json.dumps(reply, indent=2)) < 30_000 < len(json.dumps(record))
    assert [Path(reply[key]).is_file() for key in ("html", "result")] == [True, True]
    assert [row["status"] for row in reply["requirements"]["W1"]] == ["passes", "passes"]
    html = Path(record["html"]).read_text(encoding="utf-8")
    assert '<th scope="row">cruise_lift_margin</th>' in html and "Lift share 0.75" in html
    assert "other_library_check" not in html

    # Without a library blocker the page has only the declared requirements.
    ids = [save_run(design, _hand_launch_record(name, lift_margin="passes"), "evaluation")["run_id"]
           for name in ("one", "two")]
    assert "cruise_lift_margin" not in Path(compare(design, ids)["html"]).read_text(encoding="utf-8")


def _launch_row():
    """W10 as the study records it, with the launch speed above its limit on both days."""
    def screens(speed):
        return dict(
            launch_speed=dict(status="fail", value=speed, limit=10., units="m/s", margin=10. - speed, speed_ms=speed,
                              reason=f"Launch speed {speed} m/s; maximum 10 m/s"),
            thrust_to_weight=dict(status="pass", value=1.3, limit=.5, units="ratio", margin=.8, static_power={"rpm": 1},
                                  reason="Static thrust-to-weight 1.3 ratio; minimum 0.5 ratio"),
            climb_rate=dict(status="open", limit=1.5, margin=None, reason="Climb did not trim"),
        )

    reason = "Hand-launch screening requires designer approval"
    cases = [dict(case=day, status="open", reason=f"{day}: {reason}", screens=screens(speed))
             for day, speed in (("warm", 11.2), ("cold", 10.8))]
    return dict(status="open", reason=cases[0]["reason"], type="must", criteria=["hand_launch_screen"], case="warm",
                screens=cases[0]["screens"], cases=cases)


def test_replies_and_page_show_each_hand_launch_screen(design):  # noqa: F811
    record = _hand_launch_record("one")
    record["requirements"]["W10"] = _launch_row()
    # WingBuilder's spar verdict on a full export lists its checks as booleans.
    record["requirements"]["W8"] = dict(status="passes", reason="Spar checks passed", type="must", criteria=["spar"],
                                        checks={"straight": True, "wall_clearance": True})
    screens = evaluation_summary({**record, "run_id": "evaluation-1"}, design)["requirements"]["W10"]["screens"]
    assert screens.keys() == {"warm", "cold"}
    assert screens["cold"]["launch_speed"] == dict(status="fail", value=10.8, limit=10., units="m/s",
                                                   reason="Launch speed 10.8 m/s; maximum 10 m/s")
    assert screens["warm"]["climb_rate"] == dict(status="open", value=None, limit=1.5, units=None,
                                                 reason="Climb did not trim")
    # A requirement that bundles the screen with another check shows it too.
    bundled = dict(status="fails", reason="Other check", checks={"stall_speed": {"status": "fails"},
                                                                 "hand_launch_screen": _launch_row()})
    summary = evaluation_summary(dict(requirements={"launch": bundled, "W1": record["requirements"]["W1"]}), design)
    assert summary["requirements"]["launch"]["screens"] == screens
    assert "screens" not in summary["requirements"]["W1"]

    second = _hand_launch_record("two")
    second["requirements"]["W10"] = _launch_row()
    saved = compare(design, [save_run(design, item, "evaluation")["run_id"] for item in (record, second)])
    rows = comparison_summary(saved, design)["requirements"]["W10"]
    assert [row["screens"] for row in rows] == [screens, screens]
    html = Path(saved["html"]).read_text(encoding="utf-8")
    assert html.count("<strong>fail</strong> &middot; Launch speed 11.2 m/s; maximum 10 m/s") == 2
    assert html.count("cold thrust to weight") == 2


def test_comparison_reply_carries_each_candidates_gaps(design):  # noqa: F811
    first, second = _hand_launch_record("one"), _hand_launch_record("two")
    point = dict(case="warm", status="held", rpm_beyond_data=4757., re_beyond_data=3.6e4, j_beyond_data=None)
    first["tracked"]["propeller_table_hold"] = dict(policy="hold_top_re", checks={
        "hand_launch_screen": [point, {**point, "status": "extrapolated", "rpm_beyond_data": 12.}]})
    first["not_checked"] = ["Slipstream", "Propeller performance outside the table"]
    record = compare(design, [save_run(design, item, "evaluation")["run_id"] for item in (first, second)])
    reply = comparison_summary(record, design)
    assert reply["not_checked"] == ["Slipstream"]
    one, two = reply["candidates"]
    assert one["not_checked"] == ["Propeller performance outside the table"] and two["not_checked"] == []
    assert one["propeller_table_hold"] == dict(policy="hold_top_re", checks={"hand_launch_screen": dict(
        points=2, statuses=["extrapolated", "held"], rpm_beyond_data_max=4757., re_beyond_data_max=3.6e4,
        j_beyond_data_max=None)})
    assert "propeller_table_hold" not in two
    html = Path(record["html"]).read_text(encoding="utf-8")
    assert "Propeller performance outside the table" in html and "Slipstream" in html


def test_records_that_differ_only_in_the_cross_check_compare_and_show_it(design):  # noqa: F811
    """Each outcome of the cross-check, including records saved before the setting existed."""
    def report(*valid):
        return {"same_geometry": True, "valid": all(valid), "meshes": [
            {"strips_per_interval": strips, "valid": mesh} for strips, mesh in zip((8, 16), valid, strict=True)]}

    resolved, half, unresolved = report(True, True), report(True, False), report(False, False)
    skipped = dict(requested="auto", effective="off", reason="Automatic setting skips it for a light export")
    ran = dict(requested="on", effective="on", reason="Turned on for this evaluation")
    skip = dict(status="not run", reason=skipped["reason"])

    def record(name, reports, setting):
        result = _hand_launch_record(name)
        off, on = ({"deflection_deg": -3., "ll_full": item} for item in reports)
        result["flight_evidence"] = {"warm": {"cases": {
            "fore launch": {"off": off, "on": on, "full": {"deflection_deg": -3.}},
            "fore cruise": {"off": {"reason": "Cruise speed is unavailable"}}}}}
        return {**result, **({"pitch_cross_check": setting} if setting else {})}

    untrimmed = _hand_launch_record("untrimmed") | {"pitch_cross_check": ran}
    records = [record("ran", (resolved, resolved), ran), record("mixed", (resolved, half), ran),
               record("failed", (half, unresolved), ran), record("skipped", (skip, skip), skipped),
               record("archived", (unresolved, unresolved), None), untrimmed]
    ids = [save_run(design, item, "evaluation")["run_id"] for item in records]
    saved = compare(design, ids)
    notes = [note["pitch_cross_check"] for note in comparison_summary(saved, design)["candidates"]]
    # The evaluation reply says the same.
    assert notes == [evaluation_summary(item, design)["pitch_cross_check"] for item in records]
    none_valid = "Ran on 2 pitch trims without a single valid comparison"
    results = ["Ran on 2 pitch trims, all with a valid comparison", "Ran on 2 pitch trims, 1 with a valid comparison",
               none_valid, "Not run", none_valid, "Not run: no pitch trim was resolved"]
    assert [(note["status"], note["resolved_trims"], note["attempted_trims"], note["valid_trims"])
            for note in notes] == [("resolved", 2, 2, 2), ("partly resolved", 2, 2, 1), ("unresolved", 2, 2, 0),
                                   ("not run", 2, 0, 0), ("unresolved", 2, 2, 0), ("not run", 0, 0, 0)]
    assert [note["result"] for note in notes] == results
    assert notes[4]["requested"] is None and notes[4]["reason"] == "Saved before this setting existed"
    html = " ".join(Path(saved["html"]).read_text(encoding="utf-8").split())
    row = html.split("Lifting-line pitch cross-check</th>")[1].split("</tr>")[0]
    assert [cell.split("</small>")[0].strip() for cell in row.split("<td>")[1:]] == [
        f"{note['result']}<small>{note['reason']}" for note in notes]


@pytest.mark.parametrize("setting", ["auto", "on", "off"])
def test_the_server_passes_the_cross_check_setting_to_the_evaluation(fw_design, setting):  # noqa: F811
    pytest.importorskip("mcp")
    service = server(fw_design.parent, CATALOG)
    asyncio.run(service.call_tool("evaluate_candidate", {
        "design_folder": fw_design.name, "candidate_revision": "pending", "pitch_cross_check": setting}))
    run, = (fw_design / "runs").iterdir()
    assert json.loads((run / "result.json").read_bytes())["pitch_cross_check"]["requested"] == setting


def test_mcp_advertises_and_checks_the_cross_check_values(design):  # noqa: F811
    pytest.importorskip("mcp")
    from planeopt.mvp_fw_study import PITCH_CROSS_CHECK_SETTINGS

    service = server(design.parent, CATALOG)
    tool, = (tool for tool in asyncio.run(service.list_tools()) if tool.name == "evaluate_candidate")
    schema = tool.inputSchema["properties"]["pitch_cross_check"]
    assert tuple(schema["enum"]) == PITCH_CROSS_CHECK_SETTINGS and schema["default"] == "auto"
    with pytest.raises(Exception, match="pitch_cross_check\n.*Input should be 'auto', 'on' or 'off'"):
        asyncio.run(service.call_tool("evaluate_candidate", {
            "design_folder": design.name, "candidate_revision": "pending", "pitch_cross_check": "sometimes"}))
    assert not (design / "runs").exists()


def test_a_cancelled_comparison_stops_and_saves_nothing(design):  # noqa: F811
    ids = [save_run(design, _hand_launch_record(name), "evaluation")["run_id"] for name in ("one", "two")]
    for allowed in range(9):
        calls = iter(range(allowed))

        def check():
            if next(calls, None) is None:
                raise EvaluationCancelled

        # Two records, two candidates' three plots and the publication each check once.
        with pytest.raises(EvaluationCancelled):
            compare(design, ids, check)
    assert {path.name for path in (design / "runs").iterdir()} == set(ids)


SNAPSHOT_OWNER = '''
import sys, tempfile
from planeopt.mvp_server import input_snapshot

tempfile.tempdir = sys.argv[1]
with input_snapshot() as inputs:
    inputs.mkdir()
    print(inputs.parent, flush=True)
    sys.stdin.read()
'''


def test_a_server_keeps_a_snapshot_while_another_process_holds_its_lock(design, tmp_path, monkeypatch):  # noqa: F811
    """Servers in separate containers can share a temporary folder without seeing each other's process IDs."""
    pytest.importorskip("mcp")
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))

    def age(folder, seconds=2 * SNAPSHOT_MINIMUM_AGE_SECONDS):
        os.utime(folder, (time() - seconds,) * 2)

    owner = subprocess.Popen([sys.executable, "-c", SNAPSHOT_OWNER, str(tmp_path)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True,
                             env={**os.environ, "PYTHONPATH": str(PACKAGE.parent)})
    try:
        held = Path(owner.stdout.readline().strip())
        assert held.parent == tmp_path and held.name.startswith(SNAPSHOT_PREFIX)
        assert str(owner.pid) not in held.name
        age(held)
        server(design.parent, CATALOG)
        assert (held / "inputs").is_dir()
    finally:
        owner.kill()
        owner.communicate(timeout=30)

    # The lock ended with its process. A recent snapshot, or one that never had a lock, is kept all the same.
    unlocked, other = tmp_path / f"{SNAPSHOT_PREFIX}unlocked", tmp_path / "planeopt-other"
    for folder in (unlocked, other):
        folder.mkdir()
        age(folder)
    (other / SNAPSHOT_LOCK).touch()
    age(other)
    age(held, SNAPSHOT_MINIMUM_AGE_SECONDS / 2)
    server(design.parent, CATALOG)
    assert held.is_dir()
    age(held)
    server(design.parent, CATALOG)
    assert {path.name for path in tmp_path.iterdir() if path.name.startswith("planeopt-")} == {
        unlocked.name, other.name}


def test_an_input_snapshot_removes_itself_and_keeps_its_lock_out_of_the_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    with input_snapshot() as inputs:
        assert not inputs.exists()
        assert [path.name for path in inputs.parent.iterdir()] == [SNAPSHOT_LOCK]
    assert not list(tmp_path.iterdir())


def test_records_do_not_name_the_machine():
    assert EvaluationRuntime(ComputeSettings()).report()["machine"].keys() == {"platform"}


def test_refused_comparison_names_the_differing_conditions(design):  # noqa: F811
    first, second = _hand_launch_record("one"), _hand_launch_record("two")
    second["comparison_conditions"]["model_digest"] = "b"
    second["comparison_conditions"]["study_speeds"]["cruise_speed_ms"] = 13.
    ids = [save_run(design, record, "evaluation")["run_id"] for record in (first, second)]
    with pytest.raises(ValueError, match="differ between evaluations: model_digest, study_speeds.cruise_speed_ms$"):
        compare(design, ids)
