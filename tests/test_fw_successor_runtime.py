"""Reconcile routine execution, signed control evidence and installed propulsion."""

from concurrent.futures import Future
from types import SimpleNamespace

import pytest

from planeopt.fw_m5_schedule import run_ready_queue
from planeopt.fw_successor_mission import _signed_roll_governors, run_mission
from planeopt.fw_successor_reduction import roll_schedule
from planeopt.fw_successor_runtime import _Ledger, _count_work
from planeopt.fw_successor_runtime_evidence import put_evidence, read_evidence
from planeopt.fw_successor_runtime_worker import RoutineEvaluator, describe_state
from planeopt.mvp_flight import ThrustInstallation


def test_installed_propulsion_is_separate_from_native_forces():
    installation = {"motor": {"thrust_axis_xyz": [-1., 0., 0.], "thrust_point_xyz_m": [.5, 0., .1]}}
    condition = dict(model="inviscid AVL without propulsion", speed_ms=12.)
    prepared = SimpleNamespace(geometry={"installation": installation, "condition": condition})
    native = SimpleNamespace(counts={}, loads={
        "condition": condition,
        "state": {"alpha_deg": 0., "pitch_deg": 0., "roll_deg": 0., "cg_xyz_m": [0., 0., 0.], "weight_n": 10.},
        "totals": {"force_body_n": [-.4, 0., -10.], "drag_n": .4, "lift_n": 10.},
    })
    aero = {"moment": {"body_about_cg_nm": [0., .3, 0.]}}
    evaluator = object.__new__(RoutineEvaluator)
    evaluator.prepared = prepared
    evaluator.installation = ThrustInstallation.from_motors([([-1., 0., 0.], [.5, 0., .1])])
    evaluator.session = SimpleNamespace(operating_points=1)
    received = []
    evaluator.state_sink = lambda number, state: received.append(state)
    evaluator.installed_mode = "level"
    powered = evaluator._forces({}, (prepared, native, aero), 0., 3.,
                                dict(thrust_n=3., electrical_power_w=12.), False)
    installed = describe_state({"phase": "cruise", "mode": "level"}, powered, installation)["installed_propulsion"]
    assert installed["thrust_body_n"] == [3., 0., 0.]
    assert installed["thrust_moment_body_nm"] == pytest.approx([0., -.3, 0.])
    assert installed["thrust_point_geometry_m"] == [.5, 0., .1]
    assert installed["electrical_power_w"] == 12.
    assert powered["force_body_n"] == pytest.approx([2.6, 0., -10.])
    assert powered["pitch_residual_nm"] == pytest.approx(0.)
    assert powered["aerodynamic_input"] == native.loads["condition"]
    assert "power_mode" not in native.loads["condition"]
    assert received[-1]["installed_propulsion"]["electrical_equilibrium_supported"] is False

    evaluator.installed_mode = "off"
    off = evaluator._forces({}, (prepared, native, aero), 0., 0., None, False)
    assert off["installed_propulsion"]["mode"] == "off"
    assert off["installed_propulsion"]["thrust_body_n"] == [0., 0., 0.]
    assert off["force_body_n"] == native.loads["totals"]["force_body_n"]
    assert off["pitch_residual_nm"] == .3


def test_both_signs_retain_their_own_limiting_parent_and_tightening(monkeypatch):
    from planeopt import fw_successor_reduction as reduction

    rows = [dict(id=f"{name}.{sign}.{edge}", parent=name, phase="roll", sign=sign, edge=edge,
                 condition={"speed_m_s": 11.})
            for name in ("a", "b") for sign in (-1, 1) for edge in ("low", "nominal", "high")]
    previous = {name: {"state": {"case": name}} for name in ("a", "b")}

    def estimate(row, state, _travel, _band, _target, common):
        limiting = (state["case"] == "a") == (row["sign"] == 1)
        margin = (0.4 if limiting else .9) + common - 8
        return dict(status="estimated", travel_margin_deg=margin, local_travel_margin_deg=margin)

    monkeypatch.setattr(reduction, "estimate_roll", estimate)
    estimates, chosen = roll_schedule(rows, previous, {}, 2., .07, 8., signed=True)
    assert set(chosen) == {row["id"] for row in rows if (row["parent"] == "a") == (row["sign"] == 1)}
    _, tightened = roll_schedule(rows, previous, {}, 2., .07, 7., signed=True, previous_common=8.)
    assert set(tightened) == {row["id"] for row in rows}

    direct = {key: {"execution": "dispatched", "state": dict(entry, assessment="pass")}
              for key, entry in estimates.items()}
    result = _signed_roll_governors(rows, direct)
    assert {(row["sign"], row["governing"]["parent"]) for row in result} == {(-1, "b"), (1, "a")}
    assert all(row["coverage"] == "complete" and len(row["ties"]) == 3 for row in result)
    del direct["a.1.high"]
    assert next(item for item in _signed_roll_governors(rows, direct) if item["sign"] == 1)["coverage"] == "partial"


def test_raw_decks_and_artifact_faults_cannot_confirm_a_completed_case(tmp_path):
    (tmp_path / "objects").mkdir()
    commands = put_evidence(tmp_path, b"oper\nx\n")
    lattice = put_evidence(tmp_path, b"native lattice")
    assert read_evidence(tmp_path, commands) == b"oper\nx\n"
    evidence = {"case": {"attempts": {1: {"native": {"commands.txt": commands, "airplane.avl": lattice}}}}}
    mission = {"records": {"case": {"counts": {"operating_points": 1, "process_starts": 1}}}}
    start = dict(event="native_started", method="avl", case_id="case", attempt_id="avl:42:6",
                 command_sha256=commands["sha256"], lattice_sha256=lattice["sha256"])
    end = dict(start, event="native_finished")
    allowance = {"avl_points_by_case": {"case": 1}}
    assert _count_work([start, end], mission, evidence, allowance, partial=False)["avl"]["native_attempts_started"] == 1
    with pytest.raises(ValueError, match="command and lattice"):
        _count_work([dict(start, lattice_sha256="mismatched"), end], mission, evidence, allowance, partial=False)
    with pytest.raises(ValueError, match="starts and cleanup"):
        _count_work([start], mission, evidence, allowance, partial=False)
    with pytest.raises(ValueError, match="allowance"):
        _count_work([start, end], mission, evidence, {"avl_points_by_case": {"case": 0}}, partial=False)
    (tmp_path / commands["file"]).write_bytes(b"edited")
    with pytest.raises(ValueError, match="differ"):
        read_evidence(tmp_path, commands)


def test_group_cleanup_never_reports_a_returned_point():
    ledger = _Ledger(None, None)
    ledger.emit("native_started", attempt_id="avl:5:7", case_id="case", work_id="case", method="avl", pid=5)
    ledger.account_group_cleanup()
    assert [event["event"] for event in ledger.events] == ["native_started", "native_finished"]
    assert ledger.events[-1]["status"] == "cancelled" and ledger.events[-1]["point_returned"] is False


def test_opening_aliases_and_gap_accounting_follow_one_declared_roster():
    from planeopt.fw_successor_roster import build_roster

    atmosphere = dict(day="d", temperature_k=293., pressure_pa=101325., density_kg_m3=1.2,
                      dynamic_viscosity_pa_s=1.8e-5)
    location = dict(id="front", battery_x_m=.1, cg_xyz_m=[.1, 0., 0.], mass_kg=1.)
    mission = dict(
        primary=dict(id="day", mass_case="expected", atmosphere=atmosphere, placements=[location]),
        grid=["front"], cruise_placements=["front"], forward="front", aft="front", static=False,
        cruise=dict(speed_m_s=13., source="public"), low_speed=None, fast=None,
        launch=[dict(id="one", speed_m_s=13., source="public"), dict(id="two", speed_m_s=None, source="missing")],
        climb_path_limit_deg=12., climb_target_m_s=1., routine_declaration="fw-routine-declaration-v1",
        quantities={}, reference={},
    )
    roster = build_roster(mission)
    first = "day.launch.one.full"
    second = "day.cruise.front.off"
    submissions, accounted = [], []

    class Fake:
        mission_bindings = {"fake": True}
        quantities = {}

        def trim(self, condition, mode, initial):
            if mode == "full":
                assert initial is None
            return dict(status="supported", mode=mode, elevator_deg=0., loads={"test": True})

    def batch(key, prior=None):
        result = run_mission(mission, Fake(), roster=roster, scope=[key], prior=prior, routine=True)
        return result, {key: {"case": None, "attempts": {}}}

    def submit(ids, prior, _evidence, *, memory_mib):
        assert memory_mib > 0
        key, = ids
        submissions.append(key)
        result, paths = batch(key, prior)
        future = Future()
        future.set_result((result, paths, dict(started=0., finished=0.)))
        return future

    def emit(event, **value):
        if event == "case_accounted":
            accounted.append(value)

    queue = run_ready_queue(mission, roster=roster, opening=[first, second], routine=True,
                            workers=1, memory_mib=2048, switches=(), emit=emit, drain=lambda: None,
                            flow_enabled=False, vsm_enabled=False, submit_case=submit,
                            submit_sweep=None, submit_flow=None, settle_gap=batch)
    assert submissions[:2] == [first, second]
    by_id = {event["case_id"]: event for event in accounted}
    assert len(by_id) == len(accounted) == len(roster)
    assert by_id["day.grid.front.off"]["execution"] == "reused"
    assert by_id["day.launch.one.off"]["execution"] == "reused"
    assert by_id["day.launch.two.off"]["execution"] == "declared-gap"
    assert "day.launch.two.off" not in submissions
    assert queue["observations"]["complete_cg"]["source_ids"] == [
        "day.grid.front.off", "day.cruise.front.off", "day.cruise.front.level",
    ]

    deadline_reached = False

    def submit_until_deadline(ids, prior, evidence, *, memory_mib):
        nonlocal deadline_reached
        if ids == [second]:
            deadline_reached = True
            future = Future()
            future.set_exception(TimeoutError("Request worker deadline expired"))
            return future
        return submit(ids, prior, evidence, memory_mib=memory_mib)

    stopped = run_ready_queue(
        mission, roster=roster, opening=[first, second], routine=True, workers=1, memory_mib=2048,
        switches=(), emit=lambda **_: None, drain=lambda: None, flow_enabled=False, vsm_enabled=False,
        submit_case=submit_until_deadline, submit_sweep=None, submit_flow=None, settle_gap=batch,
        stopping=lambda: deadline_reached,
    )
    assert stopped["stopped"]
    assert set(stopped["evidence"]) == {first}


def test_child_retains_declared_roll_gaps_and_unrelated_flow5():
    from planeopt.fw_successor_runtime import _diagnostic_results, _selection

    rows = [
        dict(id="powered", phase="cruise", w4_nominal=True, dispatch_gap=None, primary=True),
        dict(id="gap", phase="roll", parent="powered", dispatch_gap="Missing pitch band"),
        dict(id="probe", phase="roll", parent="powered", dispatch_gap=None),
    ]
    observations = {row["id"]: dict(execution="declared-gap" if row["dispatch_gap"] else "dispatched",
                                     shared_from=None, observation_hashes={"full": row["id"]}) for row in rows}
    parent = dict(mission={"records": observations}, vsm=None, flow5={
        "enabled": True, "comparisons": {"cruise": {}, "climb": {}},
        "selection": {"cruise": dict(considered_cases=["powered"], status="selected"),
                      "climb": dict(considered_cases=["other"], status="selected")},
    })
    selected, stale, prior = _selection(rows, ["powered", "powered"], parent)
    assert selected == {"powered"} and stale == {"probe"}
    assert set(prior["records"]) == {"gap"}
    changes = dict(batches=[{"records": {"powered": dict(observation_hashes={"full": "new"})}}])
    _, flow5 = _diagnostic_results({}, changes, {"gaps": {}}, {}, parent)
    assert flow5["selection"]["cruise"]["invalidated_by"] == ["powered"]
    assert set(flow5["comparisons"]) == {"climb"}
    assert "invalidated_by" not in flow5["selection"]["climb"]
    assert set(parent["flow5"]["comparisons"]) == {"cruise", "climb"}
    _, unmatched = _diagnostic_results({}, changes, {"gaps": {"flow5.cruise": "No qualified contour"}}, {}, parent)
    assert unmatched == parent["flow5"]
