"""Exercise M2 request supervision and publication with child-process solver doubles."""

from copy import deepcopy
from pathlib import Path
import os
import subprocess
import sys
from threading import Event
from time import perf_counter, sleep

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
        bare, = prepared.vsm_airplane.wings
        tip_y = float(bare.xsecs[-1].xyz_le[1])
        strip.update(surface="wing right", leading_edge_xyz_m=[0., tip_y + .02, 0.], force_body_n=[0., 0., 0.])
        totals = dict(lift_n=9., force_body_n=[0., 0., -9.], force_wind_n=[0., 0., -9.],
                      trefftz_induced_drag_n=1., coefficients={"CDff": .01}, moment_body_about_cg_nm=[0., 0., 0.])
        loads = dict(condition=prepared.geometry["condition"], state={"cg_xyz_m": [0., 0., 0.]}, support="direct",
                     axes={"method": 1}, totals=totals, closure={"tolerance_n": 1.},
                     solver=prepared.bindings["solver"], strips=[strip])
        counts = dict(requested_cases=1, scheduled_tasks=1, native_invocations=1, operating_points=1,
                      retries=0, lifting_line_attempts=0)
        artifacts = dict.fromkeys(m2.AVL_REFERENCE_SOURCES + m2.PROFILE_REFERENCE_SOURCES, b"native")
        return fw_successor_native.NativeResult(loads, artifacts, counts)

    def avl(prepared, result):
        from hashlib import sha256

        observed = {key: result.loads[key] for key in ("solver", "state", "condition", "support", "axes")}
        coefficients = {f"{coefficient}{variable}": 0. for coefficient in ("CL", "CY", "CD", "Cl", "Cm", "Cn")
                        for variable in ("a", "b", "p", "q", "r", "d01", "d02")}
        coefficients.update(CDffd01=0., CDffd02=0., ed01=0., ed02=0.)
        moments = [{"strip_id": 1, "quarter_chord_xyz_m": [0., .1, 0.],
                    "moment_body_about_quarter_chord_nm": [0., 0., 0.],
                    "moment_body_about_reference_nm": [0., 0., 0.]}]
        zeros = [0., 0., 0.]
        return dict(
            observed, schema="fw-successor-avl-reference-v1",
            source_sha256={name: sha256(b"native").hexdigest() for name in m2.AVL_REFERENCE_SOURCES},
            counts=result.counts, force=dict(body_n=[0., 0., -9.], wind_n=[0., 0., -9.], closure=result.loads["closure"]),
            moment=dict(strips=moments, body_about_reference_nm=zeros, body_about_cg_nm=zeros,
                        strip_sum_body_about_reference_nm=zeros, strip_residual_body_nm=zeros, tolerance_nm=1.),
            reference=dict(dimensions=dict(area_m2=1., span_m=1., chord_m=1.), point_geometry_m=zeros,
                           actual_cg_geometry_m=zeros),
            mesh=dict(lattice_sha256={"airplane.avl": sha256(b"native").hexdigest()},
                      surfaces=[dict(name="wing right", strips=1, chordwise_panels=12)]),
            stability=dict(coefficients=coefficients, neutral_point_x_geometry_m=.1),
            induced_drag=dict(coefficient=.01, force_n=1., q_area_n=100.),
        )

    def profile(prepared, result, *, cutoff):
        from hashlib import sha256

        return dict(schema="fw-successor-profile-v1", status="unsupported", condition=dict(prepared.geometry["condition"], mach=.04),
                    policy=IDENTITIES["profile"]["policy"], counts={"lifting_line_attempts": 0, "xfoil_attempts": 0},
                    coverage=dict(total_strips=1, supported_strips=0, missing_strip_ids=[1], complete=False,
                                  total_area_m2=1., supported_area_m2=0., area_fraction=0.),
                    drag_budget=dict(supports_dependent_power=False, profile_drag_n=None, total_drag_n=None,
                                     known_profile_drag_n=0., trefftz_induced_drag_n=1., tip_blend_and_fin_profile_drag_n=None,
                                     omissions=["installation"], reasons=["missing section support"]),
                    source_sha256={name: sha256(b"native").hexdigest() for name in m2.PROFILE_REFERENCE_SOURCES},
                    strips=[dict(strip_id=1, section_cd=None, profile_drag_n=None, reason="support",
                                 surface="wing right", region="tip_blend_or_fin",
                                 leading_edge_xyz_m=result.loads["strips"][0]["leading_edge_xyz_m"], area_m2=1.,
                                 chord_m=1., target_cl=1., mach=.04, reynolds=8e4)],
                    timing_s={"total": .01})

    def vsm(prepared, speed_ms, *, cutoff, on_progress):
        from planeopt.fw_successor_vsm_work import ACTIVE_VSM_WORK, VSMDispatch

        if mode == "stop_vsm":
            ledger = VSMDispatch(ACTIVE_VSM_WORK, on_progress)
            ledger.begin_angle(ACTIVE_VSM_WORK.angles_deg[0])
            ledger.invoke()
            ledger.invoke(retry=True)
            pid_file.touch()
            sleep(120)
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
                if method == "avl" and mode == "bad_moments":
                    evidence["moment"]["strips"][0]["quarter_chord_xyz_m"] = [0.]
                if method == "avl" and mode == "missing_avl_force":
                    evidence["force"].pop("body_n")
                if method == "avl" and mode == "missing_derivative":
                    evidence["stability"]["coefficients"].pop("CLa")
                if method == "avl" and mode == "fabricated_moments":
                    for key in ("body_about_reference_nm", "body_about_cg_nm", "strip_sum_body_about_reference_nm"):
                        evidence["moment"][key] = [0., 2., 0.]
                if method == "profile" and mode == "partial_tip":
                    evidence["drag_budget"]["tip_blend_and_fin_profile_drag_n"] = 0.
                if method == "profile" and mode in {"bad_total", "bad_tip", "relabeled_tip"}:
                    row = evidence["strips"][0]
                    row.update(section_cd=.1, profile_drag_n=.5)
                    if mode == "relabeled_tip":
                        row["region"] = "wing"
                    evidence["status"] = "complete"
                    evidence["coverage"].update(supported_strips=1, missing_strip_ids=[], complete=True)
                    evidence["drag_budget"].update(supports_dependent_power=True, known_profile_drag_n=.5,
                                                   profile_drag_n=.5, total_drag_n=2. if mode == "bad_total" else 1.5,
                                                   tip_blend_and_fin_profile_drag_n={"bad_total": .5, "bad_tip": .4, "relabeled_tip": 0.}[mode])
                if method == "profile" and mode == "bad_digest":
                    evidence["source_sha256"]["strips.txt"] = "1" * 64
                if method == "profile" and mode == "bad_profile_geometry":
                    evidence["strips"][0]["area_m2"] *= 2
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
    ("bad_moments", "Inconsistent M2 avl reference evidence"),
    ("missing_avl_force", "Malformed M2 avl reference evidence"),
    ("bad_total", "Inconsistent M2 profile reference evidence"),
    ("missing_derivative", "Inconsistent M2 avl reference evidence"),
    ("fabricated_moments", "Inconsistent M2 avl reference evidence"),
    ("bad_tip", "Inconsistent M2 profile reference evidence"),
    ("relabeled_tip", "Inconsistent M2 profile reference evidence"),
    ("partial_tip", "Inconsistent M2 profile reference evidence"),
    ("bad_digest", "Inconsistent M2 profile reference evidence"),
    ("bad_profile_geometry", "Inconsistent M2 profile reference evidence"),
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


def test_stop_and_save_retains_partial_vsm_dispatch(case, injected, monkeypatch):
    started, options = injected
    monkeypatch.setenv("FW_M2_TEST_MODE", "stop_vsm")
    stop = Event()
    cruise_loaded = Event()
    records = []

    def observe(event):
        if event["event"] == "loads":
            cruise_loaded.set()

    async def exercise():
        async with anyio.create_task_group() as tasks:
            async def request():
                result = await service.run_successor_request(
                    case[0], "b19", case[1], anyio.Lock(), stop_and_save=stop, event=observe, **options,
                )
                records.append(result)

            tasks.start_soon(request)
            with anyio.fail_after(30):
                while not started.exists() or not cruise_loaded.is_set():
                    await anyio.sleep(.01)
            stop.set()

    anyio.run(exercise)
    record, = records
    saved = read_successor_run(case[0], record["run_id"])
    vsm = saved["references"]["vsm"]
    assert saved["reason_code"] == "stop_and_save"
    assert vsm["status"] == "interrupted" and "samples" not in vsm
    assert vsm["dispatch"]["requested_angle_dispatches"] == 1
    assert vsm["dispatch"]["native_invocations"] == 2
    assert vsm["dispatch"]["retries"] == 1
    assert saved["cases"][-1]["solver_dispatch"] == vsm["dispatch"]
    assert saved["solver_call_count"] == 3
    assert saved["solver_counts"]["retries"] == 1


def test_m2_defers_cruise_references_until_loads_are_observed(case, injected, monkeypatch):
    _, options = injected
    monkeypatch.setenv("FW_M2_TEST_MODE", "gap")
    completed_loads = service._completed_loads
    withheld = False

    def miss_first_loads_poll(worker, cutoff):
        nonlocal withheld
        payload = completed_loads(worker, cutoff)
        if payload is not None and not withheld:
            end = perf_counter() + 3.
            while worker.read("reference-avl-completion") is None and perf_counter() < end:
                sleep(.005)
            assert worker.read("reference-avl-completion") is not None
            withheld = True
            return None
        return payload

    monkeypatch.setattr(service, "_completed_loads", miss_first_loads_poll)
    events = []
    result = run(case, event=events.append, **options)
    chronology = [event["event"] for event in events]
    assert withheld and chronology.index("loads") < chronology.index("avl") < chronology.index("profile")
    assert result["references"]["avl"]["status"] == "complete"
