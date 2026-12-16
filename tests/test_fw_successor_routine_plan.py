"""Exercise solver-free routine planning and the shared declaration boundary."""

from copy import deepcopy
from dataclasses import dataclass
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from planeopt import fw_successor_routine_declaration as declaration_module
from planeopt.fw_successor_plan import build_plan
from planeopt.fw_successor_roster import build_roster
from planeopt.fw_successor_routine_plan import plan_routine
from planeopt.mvp_evaluate import _read_bound_inputs
from planeopt.mvp_inputs import MassCase, MassResult


M0 = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m0"


def point(speed, *, name=None):
    fields = dict(speed_m_s=speed, source="public test procedure", rationale="declared test point")
    return dict(fields, id=name) if name else fields


def declaration(revision, **phases):
    return dict(schema="fw-routine-declaration-v1", revision=revision, **phases)


def _mass_setup(candidate, inputs, catalog, hashes, *, hand_launch):
    def mass(case, payload, level):
        battery = inputs.cases[case].placements["battery"]
        value, offset = {"low": (.9, -.0001), "expected": (1., 0.), "high": (1.1, .0001)}[level]
        x = .25 + .2 * battery[0] + offset
        return MassResult(value, (x, .005, .02), (), (),
                          ((value, 0., 0.), (0., value, 0.), (0., 0., value)))

    return mass, {}


def _installation(bound, case):
    return dict(
        motor=dict(part_id="motor", station_xyz_m=(.29, 0., .012), thrust_point_xyz_m=(.31, 0., .012),
                   thrust_axis_xyz=(-1., 0., 0.)),
        propeller_disc=dict(part_id="prop", station_xyz_m=(.31, 0., .012), diameter_mm=210.),
        cutout=dict(state="unresolved"), W9="open", model="uncut",
    )


@dataclass(frozen=True)
class Workbook:
    cases: dict
    control_travel: dict
    parts: dict
    power_channels: tuple


@pytest.fixture
def inputs(monkeypatch):
    def station(x):
        return MassCase(dict(battery=(x, .005, .02), motor=None, prop=None))

    limits = dict(min=-17., max=17.)
    wing = SimpleNamespace(xsecs=[SimpleNamespace(xyz_le=(.04, 0., 0.))],
                           _compute_xyz_te_of_WingXSec=lambda index: (.55, 0., 0.))
    manifest = dict(study=dict(cruise_speed_ms=13., fast_speed_ms=18.),
                    elevons={name: dict(travel_deg=limits.copy()) for name in ("elevon_left", "elevon_right")})
    candidate = SimpleNamespace(revision="example", fw_geometry=SimpleNamespace(fin_rows=[{}]),
                                bare_airplane=SimpleNamespace(wings=[wing]), export_mode="light",
                                airplane=SimpleNamespace(wings=[wing], s_ref=.7, b_ref=1.4, c_ref=.38),
                                manifest=manifest)
    shape = Workbook(
        cases=dict(leading=station(.08), trailing=station(.09)),
        control_travel={name: SimpleNamespace(min_deflection_deg=-17., max_deflection_deg=17.,
                                              positive_direction="trailing_edge_down")
                        for name in ("elevon_left", "elevon_right")},
        parts={key: SimpleNamespace(station_xyz_m=(.3, 0., .012)) for key in ("motor", "prop")},
        power_channels=(("motor", "prop", "esc"),),
    )
    flight = dict(
        field_elevation=dict(value=200, unit="m"), design_day=dict(temperature=dict(value=27, unit="degC")),
        warm_day=dict(temperature=dict(value=3, unit="degC")),
        climb_angle_max=dict(value=18., unit="deg"), avionics_power=dict(low=.5, expected=1., high=1.5, unit="W"),
    )
    checks = dict(
        pitch_trim_throw=dict(pitch_trim_band=1.8, elevon_throw=17.),
        helix_angle=dict(wingtip_helix_min=.055),
        hand_launch_screen=dict(climb_rate_min=1.2),
        envelope_fit=dict(propeller_disc_clearance_min=12.),
        lateral_directional=dict(cn_beta_min=.05),
    )
    monkeypatch.setattr(declaration_module, "_mass_setup", _mass_setup)
    monkeypatch.setattr(declaration_module, "_installation", _installation)
    return SimpleNamespace(
        hand_launch=True, candidate=candidate, inputs=shape,
        declared={f"REQ-{i}": (check,) for i, check in enumerate(checks)},
        quantities=checks, catalog={}, intent=dict(design_id="example-wing", flight_cases=flight),
        hashes={name: name * 2 for name in ("workbook.xlsx", "candidate.json", "intent.yaml", "catalog")},
    )


def plan(inputs, *, workers=4, **phases):
    return plan_routine(inputs, "example", declaration=declaration("example", **phases),
                        workers=workers, memory_mib=8192)


def test_repeated_speed_retains_named_roles_and_distinct_signed_settings(inputs):
    assessed = plan(inputs, launch=[point(13, name="first"), point(13, name="second")], low_speed=point(9))
    assert assessed.mission["primary"]["id"] == "design-expected"
    assert assessed.mission["installation"]["cutout"]["required_disc_clearance_mm"] == 12
    assert assessed.mission["signed_control_stops_deg"]["right"] == [-17, 17]
    assert assessed.mission["climb_path_limit_deg"] == 18
    assert assessed.mission["climb_target_m_s"] == 1.2
    assert assessed.preview["opening"][:5] == [
        "design-expected.cruise.leading.off", "design-expected.cruise.trailing.off",
        "design-expected.launch.first.full", "design-expected.launch.second.full", "low-speed.vsm",
    ]
    assert assessed.preview["aliases"]["design-expected.launch.first.off"] == "design-expected.cruise.leading.off"
    assert assessed.preview["aliases"]["design-expected.launch.second.off"] == "design-expected.cruise.leading.off"
    rows = {row["id"]: row for row in assessed.roster}
    signed = [row for row in rows.values() if row["phase"] == "roll"]
    assert len(signed) == 48
    assert {row["condition"]["role"] for row in signed} == {"first", "second"}
    assert {row["condition"]["signed_helix_target"] for row in signed} == {-.055, .055}
    assert {row["condition"]["pitch_offset_deg"] for row in signed} == {-1.8, 0., 1.8}
    assert {row["condition"]["power_mode"] for row in signed} == {"off"}
    assert {row["condition"]["parent_power_mode"] for row in signed} == {"off", "level", "full", "steady"}
    public = {case["case_id"]: case for case in assessed.preview["cases"]}
    for case in public.values():
        assert set(case["depends_on"]) <= public.keys()
    assert public["design-expected.launch.second.off"]["depends_on"] == ["design-expected.cruise.leading.off"]
    assert not public["design-expected.launch.second.full"]["depends_on"]
    assert {group["requirement"] for group in assessed.preview["coverage"]} == set(inputs.declared)
    assert public["flow5.cruise"]["reason_code"] == "flow5_geometry_unqualified"
    required_roll = [row["id"] for row in assessed.roster if row["w4_nominal"]
                     or row["primary"] and row["phase"] == "launch"]
    assert public["design-expected.launch.second.steady.roll.plus.high"]["depends_on"] == list(
        dict.fromkeys(["design-expected.launch.second.steady", *required_roll])
    )
    assert assessed.preview["work_bounds"]["vsm_native_invocations"] > 0
    assert assessed.preview["work_bounds"]["native_processes_started"] == sum(
        case["max_native_invocations"] for case in public.values() if case["category"] != "vsm"
    )
    json.dumps(assessed.preview, allow_nan=False)


def test_alternate_grid_and_missing_speed_keep_independent_phases(inputs):
    original = plan(inputs, launch=[point(10, name="known")])
    assert len(original.mission["grid"]) == 5
    inputs.inputs.cases["trailing"].placements["battery"] = (.11, .005, .02)
    phases = dict(launch=[point(None, name="missing"), point(11, name="known")])
    expanded = plan(inputs, **phases)
    assert len(expanded.mission["grid"]) == 13
    affected = [case for case in expanded.preview["cases"] if case["condition"].get("role") == "missing"]
    assert affected and all(case["gap"] and case["max_native_invocations"] == 0 for case in affected)
    assert "design-expected.launch.known.full" in expanded.preview["opening"]
    assert "low-speed.vsm" not in expanded.preview["opening"]
    fewer = plan(inputs, workers=1, **phases)
    assert fewer.roster == expanded.roster
    for key in ("opening", "work_bounds", "aliases"):
        assert fewer.preview[key] == expanded.preview[key]
    omitted = plan(inputs)
    assert not any(row["phase"] in ("launch", "roll") for row in omitted.roster)
    assert any(gap.get("requirement") == "REQ-1" and "launch" in gap["reason"] for gap in omitted.preview["gaps"])


def test_empty_installed_grid_and_tied_temperature_keep_a_stable_mission(inputs):
    del inputs.inputs.cases["trailing"]
    inputs.intent["flight_cases"]["warm_day"]["temperature"]["value"] = 27
    result = plan(inputs, launch=[point(8, name="new")], low_speed=point(None))
    assert result.mission["primary"]["id"] == "design-expected"
    assert result.mission["grid"] == []
    assert "distinct workbook battery stations" in result.mission["grid_gap"]
    assert result.mission["diagnostic_gaps"]["low-speed.vsm"]
    assert any(row["phase"] == "cruise" and not row["dispatch_gap"] for row in result.roster)


def test_inconsistent_revision_and_export_speeds_refused(inputs):
    with pytest.raises(ValueError, match="bound revision"):
        plan_routine(inputs, "example", declaration=declaration("other"), workers=1, memory_mib=8192)
    with pytest.raises(ValueError, match="conflicts with the bound export"):
        plan(inputs, cruise=point(50))
    with pytest.raises(ValueError, match="Duplicate routine launch"):
        plan(inputs, launch=[point(8, name="dup"), point(9, name="dup")])
    with pytest.raises(ValueError, match="positive"):
        plan(inputs, launch=[point(-8, name="negative")])


@pytest.mark.parametrize(("mutation", "message"), [
    ("limit", "climb path limit"),
    ("day_mass", "Duplicate mission atmosphere and mass context"),
    ("context_id", "Duplicate mission context ID"),
    ("placement", "Duplicate mission placement ID"),
    ("empty_grid", "CG grid must be nonempty"),
])
def test_shared_historical_declaration_boundary(mutation, message):
    mission = json.loads((M0 / "plan-b19.json").read_bytes())
    protocol = json.loads((M0 / "plan-protocol.json").read_bytes())
    mission["climb_path_limit_deg"] = 89.99
    assert build_plan(mission, protocol, vsm_work=None)
    assert build_roster(mission)
    if mutation == "limit":
        mission["climb_path_limit_deg"] = 90
    elif mutation == "day_mass":
        mission["variations"].append(dict(deepcopy(mission["primary"]), id="duplicate-context"))
    elif mutation == "context_id":
        mission["variations"][0]["id"] = mission["primary"]["id"]
    elif mutation == "placement":
        mission["primary"]["placements"].append(deepcopy(mission["primary"]["placements"][0]))
    else:
        mission["grid"] = []
    with pytest.raises(ValueError, match=message):
        build_roster(mission)
    with pytest.raises(ValueError, match=message):
        build_plan(mission, protocol, vsm_work=None)


def test_verified_b19_direct_control():
    root = os.environ.get("PLANEOPT_M7_B19_INPUTS")
    if not root:
        pytest.skip("Set PLANEOPT_M7_B19_INPUTS to the verified B19 input bundle")
    root = Path(root)
    bound = _read_bound_inputs(root / "designs/flying-wing-1", "b19", None, None, root / "catalog", "auto")
    result = plan_routine(
        bound, "b19", declaration=declaration("b19", launch=[point(8, name="initial"), point(10, name="established")],
                                             low_speed=point(8)), workers=5, memory_mib=8192,
    )
    assert len(result.roster) == 147
    assert result.preview["counts"]["by_category"]["roll"]["logical_cases"] == 48
    assert len(result.mission["grid"]) == 9
    assert [result.mission[phase]["speed_m_s"] for phase in ("cruise", "fast", "low_speed")] == [12, 16, 8]
    assert result.preview["aliases"] == {"warm-expected.grid.grid-0.off": "warm-expected.cruise.pack_forward.off"}
    assert result.preview["opening"] == [
        "warm-expected.cruise.pack_forward.off", "warm-expected.cruise.pack_aft.off",
        "warm-expected.launch.initial.full", "warm-expected.launch.established.full", "low-speed.vsm",
        "warm-expected.grid.grid-8.off", "warm-expected.launch.initial.off", "warm-expected.launch.established.off",
    ]
    assert result.mission["flow5_geometry_qualified"]
    assert result.mission["diagnostic_gaps"]["flow5.climb"] == "The qualified flow5 worker is unavailable"
    assert result.mission["installation"]["cutout"]["required_disc_clearance_mm"] == 15
    assert result.mission["installation"]["interference"]["disc"] == "possible_overlap"
    assert result.mission["installation"]["W9"] == "open"
