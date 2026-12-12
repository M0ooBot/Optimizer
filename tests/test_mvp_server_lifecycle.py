"""The study server must stop what it starts."""

import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter, sleep
from types import SimpleNamespace

import psutil
import pytest

import planeopt
from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime, map_process_cases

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


def _end_abruptly(value):
    os._exit(value)


def test_a_dead_case_worker_names_memory_and_the_cpu_limit():
    runtime = EvaluationRuntime(ComputeSettings("custom", 2, False))
    if runtime.cpu_limit < 2:
        pytest.skip("Case workers need two CPUs")
    with runtime.scope(), pytest.raises(RuntimeError, match="ran out of memory.*lower cpu_limit"):
        map_process_cases(_end_abruptly, [1, 1], worker_memory_bytes=1)
