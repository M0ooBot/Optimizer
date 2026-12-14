"""Frozen M0 planner policy and work-accounting regressions."""

from copy import deepcopy
from dataclasses import replace
import json

import pytest

from planeopt.fw_successor_plan import build_plan as build_native_plan
from planeopt.fw_successor_vsm_work import ACTIVE_VSM_WORK
from tools.fw_successor_plan import DEFAULTS, _variant


@pytest.fixture
def inputs():
    return (json.loads((DEFAULTS / "plan-b19.json").read_bytes()),
            json.loads((DEFAULTS / "plan-protocol.json").read_bytes()))


def _rows(plan):
    return {row["id"]: row for row in plan["rows"]}


def build_plan(*args, **kwargs):
    return build_native_plan(*args, vsm_work=None, **kwargs)


def test_b19_roster_and_compatible_forward_reuse(inputs):
    plan = build_plan(*inputs)
    rows = _rows(plan)
    assert len([r for r in rows.values() if r["operation"] == "cg-estimate"]) == 9
    assert [r["physical_condition"]["speed_m_s"] for r in rows.values()
            if r["id"].startswith("launch.") and r["id"].endswith(".steady")] == [8, 10]
    assert len([r for r in rows.values()
                if r["id"].startswith("launch.") and r["operation"] in ("off", "powered")]) == 8
    aliases = {row["requested_case_id"]: row for row in plan["shared_cases"]}
    assert aliases["cruise.grid-0.off"]["satisfied_by"] == "cruise.pack_forward.off"
    assert aliases["cruise.grid-0.off"]["placement"] == "grid-0"
    assert rows["cruise.pack_aft.off"]["physical_condition"]["placement"]["cg_xyz_m"][0] == 0.3105596737884891
    assert rows["cruise.grid-8.off"]["physical_condition"]["placement"]["cg_xyz_m"][0] == 0.30994499710195594
    assert rows["geometry"]["physical_condition"]["installation"]["W9"] == "open"
    assert {r["physical_condition"]["mass_case"] for r in rows.values()
            if r["id"].startswith("variation.")} == {"low", "expected", "high"}
    assert {r["physical_condition"]["atmosphere"]["day"] for r in rows.values()
            if r["id"].startswith("variation.")} == {"warm", "cold"}
    assert rows["static"]["physical_condition"]["speed_m_s"] == 0
    assert rows["fast.powered"]["physical_condition"]["speed_m_s"] == 16
    assert rows["low-speed.vsm"]["physical_condition"]["speed_m_s"] == 8
    assert rows["flow5.cruise"]["dependencies"] == ["cruise.pack_forward.powered", "cruise.pack_aft.powered"]
    assert rows["flow5.climb"]["dependencies"] == ["launch.initial.steady", "launch.established.steady"]


def test_finite_counters_include_all_simultaneous_branches(inputs):
    plan = build_plan(*inputs)
    nominal, maximum = plan["nominal_work"], plan["request_maximum"]
    assert (nominal["roll_commands"], maximum["roll_commands"], maximum["roll_corrections"]) == (12, 24, 48)
    assert (nominal["direct_cg_checks"], maximum["direct_cg_checks"]) == (2, 9)
    assert (nominal["vsm_samples"], maximum["vsm_samples"]) == (9, 13)
    assert maximum["powered_corrections"] == 18
    assert maximum["local_trim_iterations"] == 486
    assert maximum["retries"] == 8
    assert maximum["native_invocations"] == 163
    assert maximum["native_operating_points"] == 171
    assert all(maximum[key] >= nominal[key] for key in nominal)
    rows = _rows(plan)
    flow = rows["flow5.cruise"]["nominal"]
    assert (flow["task_dispatches"], flow["native_invocations"], flow["native_operating_points"]) == (1, 2, 6)
    for row in rows.values():
        assert set(row["dependencies"]) <= rows.keys()
        assert row["method"] and row["support_needed"] and row["expected_outputs"]
    assert plan["required_cases"] == sum(r["schedule"] != "refinement"
                                         for r in [*rows.values(), *plan["shared_cases"]])
    assert plan["resources"]["maximum_concurrent_memory_mib"] <= 8192


@pytest.mark.parametrize(
    ("variant", "launch_speeds", "roll_count", "cruise", "fast"),
    [("changed-speed", {9}, 6, 13, 17), ("no-launch", set(), 0, 12, 16),
     ("missing-speed", {10}, 6, 12, 16)],
)
def test_mission_changes_derive_conditions(inputs, variant, launch_speeds, roll_count, cruise, fast):
    mission, protocol = inputs
    plan = build_plan(_variant(deepcopy(mission), variant), protocol)
    rows = _rows(plan)
    assert {r["physical_condition"]["speed_m_s"] for r in rows.values()
            if r["id"].endswith(".steady") and r["schedule"] != "gap"} == launch_speeds
    assert plan["nominal_work"]["roll_commands"] == roll_count
    assert rows["cruise.pack_forward.off"]["physical_condition"]["speed_m_s"] == cruise
    assert rows["fast.off"]["physical_condition"]["speed_m_s"] == fast
    if variant == "missing-speed":
        assert rows["launch.initial.steady"]["schedule"] == "gap"
        assert rows["launch.initial.steady"]["nominal"]["native_invocations"] == 0
    if variant == "no-launch":
        assert "flow5.climb" not in rows


def test_legacy_stall_and_worker_count_do_not_change_work(inputs):
    first = build_plan(*inputs, archived_stall_estimate=3)
    second = build_plan(*inputs, workers=1, archived_stall_estimate=203)
    assert first.pop("resources") != second.pop("resources")
    assert first == second


def test_inconsistent_limits_refused_before_timing(inputs):
    mission, protocol = inputs
    with pytest.raises(ValueError, match="cannot fit alone"):
        build_plan(mission, protocol, memory_mib=100)
    protocol["limits"]["max_cg_stations"] = 8
    with pytest.raises(ValueError, match="nonempty, unique and within"):
        build_plan(mission, protocol)


def test_same_speed_distinct_launch_purposes_share_the_work(inputs):
    mission, protocol = inputs
    mission["launch"][0]["speed_m_s"] = float(mission["launch"][1]["speed_m_s"])
    plan = build_plan(mission, protocol)
    rows = _rows(plan)
    aliases = {row["requested_case_id"]: row for row in plan["shared_cases"]}
    assert rows["launch.initial.steady"]["physical_condition"]["purpose"] == "initial climb"
    assert aliases["launch.established.steady"]["physical_condition"]["purpose"] == "established climb"
    assert aliases["launch.established.steady"]["satisfied_by"] == "launch.initial.steady"
    assert aliases["launch.established.roll.0.0.+1"]["satisfied_by"] == "launch.initial.roll.0.0.+1"
    assert plan["nominal_work"]["roll_commands"] == 6
    assert plan["request_maximum"]["roll_commands"] == 12


def test_same_physical_cruise_launch_trim_shares_across_phases(inputs):
    mission, protocol = inputs
    mission["launch"][0]["speed_m_s"] = mission["cruise"]["speed_m_s"]
    plan = build_plan(mission, protocol)
    aliases = {row["requested_case_id"]: row for row in plan["shared_cases"]}
    assert aliases["launch.initial.off"]["satisfied_by"] == "cruise.pack_forward.off"
    assert aliases["launch.initial.level"]["satisfied_by"] == "cruise.pack_forward.powered"


def test_primary_alias_is_rechecked_at_each_secondary_placement(inputs):
    rows = _rows(build_plan(*inputs))
    split = rows["variation.warm-low.cruise.grid-0.off"]
    forward = rows["variation.warm-low.cruise.pack_forward.off"]
    assert split["physical_condition"]["placement"]["cg_xyz_m"] != forward["physical_condition"]["placement"]["cg_xyz_m"]
    assert split["dependencies"] == forward["dependencies"] == ["cruise.pack_forward.off"]
    aliases = {row["requested_case_id"]: row for row in build_plan(*inputs)["shared_cases"]}
    assert aliases["variation.cold-expected.cruise.grid-0.off"]["satisfied_by"] == (
        "variation.cold-expected.cruise.pack_forward.off")


def test_common_travel_receives_conditional_cg_trim_outcomes(inputs):
    rows = _rows(build_plan(*inputs))
    common = rows["controls.common-travel"]
    assert len(common["skippable_dependencies"]) == 7
    assert all(name.startswith("cg.") and rows[name]["schedule"] == "refinement"
               for name in common["skippable_dependencies"])
    assert set(common["skippable_dependencies"]) < set(common["dependencies"])
    assert "controls.common-travel" in rows["launch.initial.roll.1.0.+1"]["dependencies"]
    assert "controls.common-travel" not in rows["launch.initial.roll.0.0.+1"]["dependencies"]
    seen = set()
    for row in rows.values():
        assert set(row["dependencies"]) <= seen
        seen.add(row["id"])


@pytest.mark.parametrize("invalid_speed", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_speeds_emit_json_safe_gaps(inputs, invalid_speed):
    mission, protocol = inputs
    mission["launch"][0]["speed_m_s"] = invalid_speed
    plan = build_plan(mission, protocol)
    json.dumps(plan, allow_nan=False)
    affected = _rows(plan)["launch.initial.off"]
    assert affected["schedule"] == "gap"
    assert affected["physical_condition"]["speed_m_s"] is None
    assert _rows(plan)["fast.off"]["schedule"] == "required"



def test_mandatory_named_cruise_trim_satisfies_coincident_grid_refinement(inputs):
    mission, protocol = inputs
    original = build_plan(*inputs)
    for context in (mission["primary"], *mission["variations"]):
        placements = {row["id"]: row for row in context["placements"]}
        placements["pack_aft"].update(placements["grid-4"], id="pack_aft")

    plan = build_plan(mission, protocol)
    rows = _rows(plan)
    aliases = {row["requested_case_id"]: row for row in plan["shared_cases"]}
    assert rows["cruise.pack_aft.off"]["direct_cg_check"]
    assert "cg.grid-4.estimate" in rows
    assert "cg.grid-4.direct" not in rows
    assert aliases["cg.grid-4.direct"]["satisfied_by"] == "cruise.pack_aft.off"
    assert aliases["cg.grid-4.direct"]["physical_condition"]["placement"]["id"] == "grid-4"
    assert plan["required_cases"] == original["required_cases"]
    assert plan["nominal_work"]["direct_cg_checks"] == 3
    assert plan["request_maximum"]["direct_cg_checks"] == 9
    assert plan["request_maximum"]["task_dispatches"] == original["request_maximum"]["task_dispatches"] - 1
    assert plan["request_maximum"]["native_invocations"] == original["request_maximum"]["native_invocations"] - 3
    common = rows["controls.common-travel"]
    assert "cruise.pack_aft.off" in common["dependencies"]
    assert len(common["skippable_dependencies"]) == 6


@pytest.mark.parametrize("native_per_angle", [7, 8])
def test_native_vsm_ledger_counts_attempts_separately_from_angles(inputs, native_per_angle):
    work = replace(ACTIVE_VSM_WORK, native_per_angle=native_per_angle)
    m0 = build_plan(*inputs)
    m3 = build_native_plan(*inputs, vsm_work=work)
    old, new = _rows(m0), _rows(m3)
    case = new.pop("low-speed.vsm")
    old.pop("low-speed.vsm")
    assert new == old
    expected = 13 * native_per_angle
    assert case["vsm_dispatch_limits"] == m3["request_vsm_limits"] == work.limits()
    assert case["nominal"]["vsm_samples"] == 9
    assert case["maximum_without_recoveries"]["vsm_samples"] == 13
    assert case["maximum_without_recoveries"]["native_invocations"] == expected
    assert m3["request_maximum"]["native_invocations"] - m0["request_maximum"]["native_invocations"] == expected - 13


def test_native_vsm_planner_rejects_mismatched_protocol(inputs):
    with pytest.raises(ValueError, match="planner and native VSM protocols disagree"):
        build_native_plan(*inputs, vsm_work=replace(ACTIVE_VSM_WORK, refinements=1))


def test_active_planner_defaults_to_native_vsm_protocol(inputs):
    assert build_native_plan(*inputs)["request_vsm_limits"]["native_invocations"] == 104
