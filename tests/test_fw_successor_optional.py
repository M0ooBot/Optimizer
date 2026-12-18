"""Solver-free controls for the dormant optional stock policies."""

from copy import deepcopy

import pytest

from planeopt.fw_successor_optional import RollEstimateStream, optional_policy, optional_work_counts, plan_optional
from planeopt.fw_successor_roster import build_roster
from planeopt.fw_successor_routine_plan import (
    RoutinePlan, _aliases, _counts, _diagnostics, _direct_cases, _opening,
)


def direct_plan():
    atmosphere = dict(day="d", temperature_k=293., pressure_pa=101325., density_kg_m3=1.2,
                      dynamic_viscosity_pa_s=1.8e-5)
    placements = [dict(id=name, battery_x_m=x, cg_xyz_m=[x, 0., 0.], mass_kg=1.)
                  for name, x in (("forward", .1), ("mid", .2), ("aft", .3))]
    mission = dict(
        primary=dict(id="day", mass_case="expected", atmosphere=atmosphere, placements=placements),
        grid=["forward", "mid", "aft"], cruise_placements=["forward", "aft"], forward="forward", aft="aft",
        static=True, cruise=dict(speed_m_s=13., source="public"), low_speed=dict(speed_m_s=8., source="public"),
        fast=dict(speed_m_s=16., source="public"),
        launch=[dict(id="one", speed_m_s=8., source="public"), dict(id="same", speed_m_s=8., source="public")],
        climb_path_limit_deg=12., climb_target_m_s=1., routine_declaration="fw-routine-declaration-v1",
        quantities={"pitch_trim_throw": {"pitch_trim_band": 2.}, "helix_angle": {"wingtip_helix_min": .07}},
        reference={}, flow5_geometry_qualified=False,
    )
    roster = build_roster(mission)
    opening = _opening(roster, mission, True)
    aliases = _aliases(roster, opening)
    direct = _direct_cases(roster, aliases)
    diagnostics = _diagnostics(mission, roster, True)
    counts, bounds, resources = _counts(roster, direct, diagnostics, 5, 9000)
    preview = dict(configuration="stock-direct-v1", opening=[key for key in opening if key not in aliases],
                   aliases=aliases, cases=[*direct, *diagnostics], resources=resources, work_bounds=bounds,
                   counts=counts, methods={}, plan_fingerprint="stock-direct-proof")
    return RoutinePlan(mission, roster, preview)


@pytest.mark.parametrize(("name", "switches"), [
    ("stock-powered-v1", ("powered",)), ("stock-roll-v1", ("roll",)),
    ("stock-reduced-v1", ("powered", "roll")),
])
def test_optional_plan_declares_caps_and_keeps_stock_direct_plan(name, switches):
    baseline = direct_plan()
    before = deepcopy(baseline)
    policy = optional_policy(name)
    planned = plan_optional(baseline, policy)
    assert baseline == before and planned.mission == before.mission and planned.roster == before.roster
    assert planned.preview["configuration"] == name
    assert planned.preview["policy"]["reductions"] == list(switches)
    assert planned.preview["plan_fingerprint"] == plan_optional(before, policy).preview["plan_fingerprint"]
    source = {row["case_id"]: row for row in before.preview["cases"]}
    current = {row["case_id"]: row for row in planned.preview["cases"]}
    assert source.keys() == current.keys()
    assert current["low-speed.vsm"] == source["low-speed.vsm"]
    assert current["flow5.climb"] == source["flow5.climb"]
    full = current["day.launch.one.full"]
    if "powered" in switches:
        assert full["depends_on"] == ["day.launch.one.off"]
        assert "day.launch.one.off" in planned.preview["opening"]
        assert "day.launch.one.full" not in planned.preview["opening"]
        assert full["max_native_invocations"] == 3
        assert full["method_bounds"] == dict(native_points=3, electrical_lookups=4,
                                             local_iterations_per_solve=8, local_iterations=72)
        assert planned.preview["work_bounds"]["native_processes_started"] < before.preview["work_bounds"]["native_processes_started"]
    else:
        assert planned.preview["opening"] == before.preview["opening"]
        assert full["max_native_invocations"] == 12
        assert full["depends_on"] == []
    assert full["direct_recheck_native_limit"] == 12
    assert full["direct_recheck_depends_on"] == []
    roll = current["day.launch.one.full.roll.minus.low"]
    assert roll["max_native_invocations"] == roll["direct_recheck_native_limit"] == 9
    assert ("method_bounds" in roll) == ("roll" in switches)
    if "roll" in switches:
        assert planned.preview["work_bounds"]["possible_roll_estimates"] == 48
        assert {row["condition"]["role"] for row in planned.roster if row["phase"] == "roll"} == {"one", "same"}


def test_optional_activation_never_changes_the_public_gate():
    from planeopt.fw_successor_routine_bindings import require_configuration

    configurations = ("stock-powered-v1", "stock-roll-v1", "stock-reduced-v1")
    assert len({str(optional_policy(name).binding()) for name in configurations}) == 3
    for name in configurations:
        with pytest.raises(ValueError, match="reserved"):
            require_configuration(name)
    require_configuration("stock-direct-v1")
    with pytest.raises(ValueError, match="Unknown optional"):
        optional_policy("stock-direct-v1")


def test_retraction_and_final_estimate_reference_follow_bound_basis():
    row = next(row for row in direct_plan().roster if row["phase"] == "roll")
    key = row["id"]
    stream = RollEstimateStream([row])
    events = []

    def observe(state_sha="a", cap=10., selected=None):
        stream.update(
            records={row["parent"]: {"observation_hashes": {"full": state_sha}}},
            estimates={key: dict(status="estimated", required_roll_deg=-2., travel_margin_deg=8.)},
            direct=selected or {}, common_deg=cap, authority="direct aerodynamic diagnostic",
            at=len(events), emit=lambda **event: events.append(event),
        )

    observe()
    observe()
    assert len(events) == 1
    first, = events
    assert first["source_sha256"] == "a" and first["sign"] == row["sign"]
    assert first["observation_kind"] == "signed-roll-estimate" and "milestone" not in first
    observe(state_sha="b", cap=7., selected={key: "direct near signed limit"})
    assert [event["event"] for event in events] == ["observation", "retraction", "observation"]
    assert events[1]["observation_id"] == first["observation_id"]
    assert events[2]["observation_id"] != first["observation_id"]
    assert events[2]["diagnostic_common_roll_deg"] == 7.
    assert stream.final_observation(key) == events[2]["observation_id"]
    assert stream.final_observation(key) is None
    observe()
    assert len(events) == 3


def test_provisional_estimates_preserve_payload_snapshot_and_direct_finalization():
    row = next(row for row in direct_plan().roster if row["phase"] == "roll")
    key = row["id"]
    stream = RollEstimateStream([row])
    events = []
    estimate = dict(status="estimated", available_roll_range_deg=[-10., 10.])

    def publish():
        stream.update(records={row["parent"]: {"observation_hashes": {"full": "a"}}}, estimates={key: estimate},
                      direct={}, common_deg=10., authority="primary", at=len(events), emit=lambda **v: events.append(v))

    publish()
    estimate["available_roll_range_deg"][0] = -8.
    assert events[0]["estimate"]["available_roll_range_deg"] == [-10., 10.]
    publish()
    assert [event["event"] for event in events] == ["observation", "retraction", "observation"]
    events[2]["estimate"]["available_roll_range_deg"][0] = -100.
    publish()
    assert len(events) == 3
    stream.retract(key, reason="direct probe settled", at=3., emit=lambda **v: events.append(v), finalize=True)
    publish()
    assert len(events) == 4 and events[-1]["event"] == "retraction"


def test_optional_work_ledger_rejects_invented_native_work_or_unbounded_prediction():
    policy = optional_policy("stock-reduced-v1")
    powered = dict(phase="cruise", dispatch_gap=None, mode="level", execution="dispatched",
                   state=dict(status="supported", direct_evaluations=3,
                              powered_prediction=dict(power_lookups=4, local_iterations=72)),
                   counts=dict(operating_points=3, direct_evaluations=3))
    roll = dict(phase="roll", dispatch_gap=None, execution="estimate-only", state={}, counts={})
    rows = {"powered": powered, "roll": roll}
    bounds = {key: policy.case_bounds(row) for key, row in rows.items()}
    counts = optional_work_counts(rows, rows, bounds, policy)
    assert counts["powered_prediction"]["native_points"] == 3
    assert counts["selective_roll"]["estimate_only"] == 1

    powered["state"]["powered_prediction"]["local_iterations"] = 73
    with pytest.raises(ValueError, match="exceeded its saved allowance"):
        optional_work_counts(rows, rows, bounds, policy)
    powered["state"]["powered_prediction"]["local_iterations"] = 72
    roll["counts"]["process_starts"] = 1
    with pytest.raises(ValueError, match="Estimate-only roll case claims direct work"):
        optional_work_counts(rows, rows, bounds, policy)
    roll["counts"].clear()
    bounds["roll"] = policy.case_bounds(roll, direct_recheck=True)
    with pytest.raises(ValueError, match="did not satisfy its recheck"):
        optional_work_counts(rows, rows, bounds, policy)


@pytest.mark.parametrize("off_cg", [False, True])
def test_cruise_pairs_have_separate_limits_for_powered_prediction_and_recheck(off_cg):
    from planeopt.fw_successor_routine_report import investigation_scope
    from planeopt.fw_successor_runtime import _allowances

    policy = optional_policy("stock-powered-v1")
    source = direct_plan()
    key = "day.cruise.forward.level"
    row = next(row for row in source.roster if row["id"] == key)
    if off_cg:
        row["condition"]["native_reference_xyz_m"] = [0., 0., 0.]
    preview = plan_optional(source, policy).preview
    cases = {case["case_id"]: case for case in preview["cases"]}
    limits = dict(direct_points=3, profile_baseline_points=int(off_cg), profile_signed_points=6)
    assert cases[key]["avl_limits"] == limits
    assert cases[key]["max_native_invocations"] == 9 + off_cg
    assert cases[key]["direct_recheck_native_limit"] == 18 + off_cg
    assert preview["work_bounds"]["avl_limits"]["profile_signed_points"] == 4 * 6
    assert all(not case["avl_limits"]["profile_signed_points"] for case in cases.values()
               if "avl_limits" in case and (case["category"] != "cruise" or case["alias_of"]))
    _, recheck = investigation_scope(preview, [key], {row["seed"]: {"state": {"status": "supported"}}})
    assert recheck["avl_limits"] == dict(limits, direct_points=12)
    assert recheck["native_processes_started"] == 18 + off_cg
    for explicit in (False, True):
        runtime = _allowances(source.roster, dict(vsm=None, flow5=False), {key}, {}, 4096,
                              policy=policy, rechecked={key} if explicit else set())
        assert runtime["avl_points_by_case"] == {key: (18 if explicit else 9) + off_cg}
        assert runtime["avl_limits_by_case"][key] == (recheck["avl_limits"] if explicit else limits)

    bound = policy.case_bounds(row)
    state = dict(status="supported", direct_evaluations=3,
                 powered_prediction=dict(power_lookups=3, local_iterations=24))
    counts = dict(operating_points=9 + off_cg, direct_evaluations=9 + off_cg,
                  profile_baseline_points=int(off_cg), profile_signed_points=6)
    record = dict(row, state=state, counts=counts)
    work = optional_work_counts({key: record}, [key], {key: bound}, policy)
    assert work["powered_prediction"]["native_points"] == work["powered_prediction"]["direct_checks"] == 3
    counts["profile_signed_points"] = 7
    with pytest.raises(ValueError, match="Profile derivative work"):
        optional_work_counts({key: record}, [key], {key: bound}, policy)
    counts["profile_signed_points"] = 5
    with pytest.raises(ValueError, match="Direct work"):
        optional_work_counts({key: record}, [key], {key: bound}, policy)


def test_grid_alias_cannot_displace_a_pending_cruise_producer():
    plan = direct_plan()
    grid = "day.grid.forward.off"
    cruise = "day.cruise.forward.off"
    aliases = _aliases(plan.roster, [grid, cruise])
    assert aliases[grid] == cruise
    cases = {row["case_id"]: row for row in _direct_cases(plan.roster, aliases)}
    assert cases[grid]["max_native_invocations"] == 0
    assert cases[cruise]["max_native_invocations"] == 18


def test_joint_recheck_prices_only_one_set_of_signs_for_equivalent_prerequisites():
    from planeopt.fw_successor_routine_report import investigation_scope

    plan = direct_plan()
    grid = "day.grid.forward.off"
    cruise = "day.cruise.forward.off"
    alias = "day.cruise.equivalent.off"
    plan.roster.append(dict(next(row for row in plan.roster if row["id"] == cruise), id=alias))
    cases = _direct_cases(plan.roster, _aliases(plan.roster, [grid, cruise]))
    preview = dict(plan.preview, cases=cases)
    scope, limits = investigation_scope(preview, [grid, alias, cruise], {})
    assert scope == [grid, alias, cruise]
    assert limits["task_dispatches"] == 1
    assert limits["logical_cases"] == 3
    assert limits["native_processes_started"] == 18
    assert limits["avl_limits"] == dict(direct_points=12, profile_baseline_points=0, profile_signed_points=6)
    _, grid_only = investigation_scope(preview, [grid], {cruise: dict(state=dict(status="supported"))})
    assert grid_only["native_processes_started"] == 12
    assert grid_only["avl_limits"]["profile_signed_points"] == 0
