"""Exercise M2 request supervision and publication with child-process solver doubles."""

from copy import deepcopy
from pathlib import Path
import os
import subprocess
import sys
from threading import Event
from time import sleep

import anyio
import pytest

from planeopt import fw_successor_m2 as m2, fw_successor_service as service
from planeopt.fw_successor_store import read_successor_run
from test_fw_successor_m2 import PLAN
from test_fw_successor_service import assert_nothing_published, case, executable, run


IDENTITIES = {"profile": {"policy": {"engine": "test"}}, "vsm": {"status": "available", "solver": {}}}


def install_doubles():
    """The compute subprocess calls this through its test-specific sitecustomize."""
    from planeopt import fw_successor_avl, fw_successor_native, fw_successor_profile, fw_successor_vsm

    mode = os.environ["FW_M2_TEST_MODE"]
    pid_file = Path(os.environ["FW_M2_TEST_PID"])

    def native(prepared, directory, *, cutoff, on_invocation):
        on_invocation()
        if mode in {"blocked_crash", "blocked"}:
            with subprocess.Popen(["sleep", "120"]) as child:
                pid_file.write_text(str(child.pid))
                child.wait()
        strip = dict.fromkeys((
            "strip_id", "surface", "leading_edge_xyz_m", "edge_start_xyz_m", "edge_end_xyz_m", "area_m2", "chord_m",
            "span_width_m", "cl_local", "cl_normal", "cd_local", "force_body_n", "force_wind_n",
        ), 1)
        loads = dict(condition=prepared.geometry["condition"], state={"cg": 1}, support="direct",
                     axes={"method": 1}, totals={"lift_n": 9.}, closure={"tolerance_n": 1.},
                     solver=prepared.bindings["solver"], strips=[strip])
        counts = dict(requested_cases=1, scheduled_tasks=1, native_invocations=1, operating_points=1,
                      retries=0, lifting_line_attempts=0)
        artifacts = dict.fromkeys(("totals.txt", "stability.txt", "body.txt", "strips.txt", "cpoml.dat"), b"native")
        return fw_successor_native.NativeResult(loads, artifacts, counts)

    def avl(prepared, result):
        from hashlib import sha256

        observed = {key: result.loads[key] for key in ("solver", "state", "condition", "support")}
        return dict(observed, schema="fw-successor-avl-reference-v1",
                    source_sha256={"totals.txt": sha256(b"native").hexdigest()}, counts=result.counts,
                    force={"force_n": 9.}, moment={"strips": [{"strip_id": 1, "moment_nm": 0.}]},
                    reference={"center": 0.}, mesh={"panels": 1}, stability={"cm_a": -1.},
                    induced_drag={"force_n": 1.})

    def profile(prepared, result, *, cutoff):
        from hashlib import sha256

        return dict(schema="fw-successor-profile-v1", status="unsupported", condition=prepared.geometry["condition"],
                    policy=IDENTITIES["profile"]["policy"], counts={"lifting_line_attempts": 0, "xfoil_attempts": 0},
                    coverage=dict(total_strips=1, supported_strips=0, missing_strip_ids=[1], complete=False,
                                  total_area_m2=1., supported_area_m2=0., area_fraction=0.),
                    drag_budget=dict(supports_dependent_power=False, profile_drag_n=None, total_drag_n=None,
                                     omissions=["installation"], reasons=["missing section support"]),
                    source_sha256={"strips.txt": sha256(b"native").hexdigest()},
                    strips=[{"strip_id": 1, "section_cd": None, "profile_drag_n": None, "reason": "support"}],
                    timing_s={"total": .01})

    def vsm(prepared, speed_ms, *, cutoff):
        if mode == "blocked_crash":
            while not pid_file.is_file():
                sleep(.005)
            raise RuntimeError("injected VSM crash")
        if mode == "malformed":
            return {"status": "complete"}
        raise ArithmeticError("injected low-speed numerical gap")

    run_methods = m2.run_references

    def references(prepared, mission, enabled, cutoff, cruise, publish, **kwargs):
        def publish_present(method, evidence):
            if mode != "missing" or method != "profile":
                publish(method, evidence)
        return run_methods(prepared, mission, enabled, cutoff, cruise, publish_present, **kwargs)

    m2.reference_identities = lambda *args: IDENTITIES
    m2.run_references = references
    fw_successor_native.run_native = native
    fw_successor_avl.enrich_avl = avl
    fw_successor_profile.run_profile = profile
    fw_successor_vsm.run_vsm = vsm


@pytest.fixture
def injected(case, monkeypatch):
    if len(os.sched_getaffinity(0)) < 2:
        pytest.skip("Needs two CPUs for independent cruise and VSM branches")
    folder = case[0].parent
    pidfile = folder / "fake-avl.pid"
    tests = Path(__file__).parent
    path = os.pathsep.join((str(folder), str(tests), os.environ.get("PYTHONPATH", "")))
    (folder / "sitecustomize.py").write_text(
        "import sys\nif 'compute' in sys.orig_argv and 'planeopt.fw_successor_worker' in sys.orig_argv:\n"
        "    from test_fw_successor_m2_service import install_doubles\n    install_doubles()\n", encoding="utf-8"
    )
    monkeypatch.setenv("PYTHONPATH", path)
    monkeypatch.setenv("FW_M2_TEST_PID", str(pidfile))
    monkeypatch.setattr(m2, "reference_identities", lambda *args: IDENTITIES)
    mission = folder / "mission.json"
    mission.write_bytes(PLAN.read_bytes())
    avl = executable(case, "exit 99")
    return pidfile, {"mission": mission, "avl_command": avl}


@pytest.mark.parametrize("mode, message", [
    ("blocked_crash", "vsm branch RuntimeError"),
    ("malformed", "Malformed M2 vsm reference evidence"),
    ("missing", "omitted reference evidence for profile"),
])
def test_m2_rejects_crash_and_malformed_or_missing_completion(case, injected, monkeypatch, mode, message):
    pidfile, options = injected
    monkeypatch.setenv("FW_M2_TEST_MODE", mode)
    with pytest.raises((RuntimeError, ValueError), match=message):
        run(case, time_limit_s=30 if mode == "blocked_crash" else None, **options)
    assert_nothing_published(case)
    if mode == "blocked_crash":
        assert pidfile.is_file()
        assert not Path("/proc", pidfile.read_text()).exists()


def test_m2_publishes_scoped_gaps_and_refuses_stale_parent(case, injected, monkeypatch):
    _, options = injected
    monkeypatch.setenv("FW_M2_TEST_MODE", "gap")
    events = []
    result = run(case, event=events.append, **options)
    assert [event["event"] for event in events if event["event"] != "vsm"] == ["geometry", "loads", "avl", "profile"]
    saved = read_successor_run(case[0], result["run_id"])
    assert saved["status"] == "inconclusive" and saved["reason_code"] == "reference_support_gap"
    assert saved["cases"][0]["status"] == "completed"
    assert saved["references"]["vsm"]["reason"] == "numerical_failure"
    assert saved["references"]["profile"]["drag_budget"]["total_drag_n"] is None
    old = deepcopy(saved)
    old["bindings"]["m2"]["methods"]["profile"]["policy"] = {"engine": "old"}
    with pytest.raises(ValueError, match="different M2 mission or method bindings"):
        run(case, parent=old, **options)
    assert list((case[0] / "runs").iterdir()) == [Path(saved["result_path"]).parent]


def test_m2_changed_mission_after_geometry_refuses_publication(case, injected, monkeypatch):
    _, options = injected
    monkeypatch.setenv("FW_M2_TEST_MODE", "gap")

    def mutate(event):
        if event["event"] == "loads":
            mission = options["mission"]
            mission.write_bytes(mission.read_bytes() + b"\n")

    with pytest.raises(ValueError, match="mission changed after snapshot"):
        run(case, event=mutate, **options)
    assert_nothing_published(case)


@pytest.mark.parametrize("action", ["stop", "cancel"])
def test_m2_stop_and_cancel_reap_blocked_avl(case, injected, monkeypatch, action):
    pidfile, options = injected
    monkeypatch.setenv("FW_M2_TEST_MODE", "blocked")
    stop = Event()
    records = []

    async def exercise():
        async with anyio.create_task_group() as tasks:
            async def request():
                result = await service.run_successor_request(
                    case[0], "b19", case[1], anyio.Lock(), stop_and_save=stop, **options,
                )
                records.append(result)
            tasks.start_soon(request)

            with anyio.fail_after(30):
                while not pidfile.exists():
                    await anyio.sleep(.01)
            if action == "cancel":
                tasks.cancel_scope.cancel()
            else:
                stop.set()

    anyio.run(exercise)
    assert not Path("/proc", pidfile.read_text()).exists()
    if action == "stop":
        saved, = records
        assert saved["reason_code"] == "stop_and_save"
        assert saved["cases"][0]["status"] == "interrupted"
    else:
        assert records == []
        assert_nothing_published(case)
