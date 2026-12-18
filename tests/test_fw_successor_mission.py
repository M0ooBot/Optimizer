"""Deterministic checks for M3 direct mission dispatch and interpretation."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from planeopt.fw_successor_mission import (
    build_roster, full_day_guard, merge_mission_batches, observation_summary, run_mission,
)


FIXTURE = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m0/plan-b19.json"
QUANTITIES = {
    "pitch_trim_throw": {"pitch_trim_band": 2., "trim_throw_max": 1/3},
    "static_margin_window": {"static_margin_min": .04, "static_margin_max": .15, "static_margin_band": .03},
    "helix_angle": {"wingtip_helix_min": .07},
    "hand_launch_screen": {"thrust_to_weight_min": .5},
}
BINDING = {"mesh": 12, "polar": "primary"}


class Direct:
    quantities = QUANTITIES

    def __init__(self):
        self.calls = []

    def trim(self, condition, mode, initial):
        self.calls.append((condition, mode))
        incomplete = condition["speed_m_s"] == 8 and mode in ("full", "level")
        return self.state(condition, 4., 0.) | dict(
            status="unresolved" if incomplete else "supported", aero_status="supported",
            thrust_to_weight=.7, climb_rate_m_s=2., mode=mode,
            normal_residual_n=0., pitch_residual_nm=0.,
            gap="Missing strip" if incomplete else None,
        )

    def evaluate(self, condition, alpha, pitch, *, aileron_deg, p_rad_s, target_cl, with_profile):
        assert target_cl == .7
        assert with_profile is False
        helix = p_rad_s/(2*condition["speed_m_s"])
        return self.state(condition, pitch, -helix + .01*aileron_deg)

    def state(self, condition, pitch, roll):
        q = .5 * condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"]**2
        derivatives = dict(CLa=4., Cma=-.40, Cld02=.01, Cnd02=0.)
        return dict(status="supported", alpha_deg=0., elevator_deg=pitch,
                    avl=dict(reference={"dimensions": {"area_m2": 1., "span_m": 1.}},
                             stability={"coefficients": derivatives}),
                    loads={"strips": [{"lift_n": 9.}],
                           "totals": {"lift_n": 9., "coefficients": {"CLtot": .7},
                                      "moment_body_about_cg_nm": [roll*q, 0., 0.]}},
                    counts=dict(native_invocations=1, operating_points=1))


@pytest.fixture
def mission():
    return json.loads(FIXTURE.read_text())


def test_primary_roster_and_signed_matrix(mission):
    jobs = build_roster(mission)
    assert jobs[0]["id"] == "warm-expected.static"
    launch = [case for case in jobs if case["primary"] and case["phase"] == "launch"]
    assert len(launch) == 8
    assert {row["condition"]["speed_m_s"] for row in launch} == {8, 10}
    assert len([case for case in jobs if case["phase"] == "grid"]) == 9
    roll = [case for case in jobs if case["phase"] == "roll"]
    assert len(roll) == 48
    assert {(row["sign"], row["edge"]) for row in roll} == {
        (sign, edge) for sign in (-1, 1) for edge in ("low", "nominal", "high")}
    assert len({case["context"] for case in jobs}) == 6
    assert sum(case["dispatch_gap"] is not None for case in jobs) == 16
    mission["launch"] = []
    mission["cruise"]["speed_m_s"] = 13
    jobs = build_roster(mission)
    assert not {case["phase"] for case in jobs} & {"launch", "roll"}
    assert {row["condition"]["speed_m_s"] for row in jobs if row["phase"] in ("grid", "cruise")} == {13}


def test_split_workers_reproduce_mission_and_require_bindings(mission):
    roster = build_roster(mission)
    expected = run_mission(mission, Direct(), bindings=BINDING)
    nonroll = {row["id"] for row in roster if row["phase"] != "roll"}
    roll = {row["id"] for row in roster if row["phase"] == "roll"}
    first = run_mission(mission, Direct(), scope=nonroll, bindings=BINDING)
    second = run_mission(mission, Direct(), scope=roll, prior=first, bindings=BINDING)
    merged = merge_mission_batches(mission, [observation_summary(second), observation_summary(first)])
    assert merged["omitted"] == []
    assert merged["report"] == expected["report"]
    assert merged["records"].keys() == expected["records"].keys()
    assert set(merged["records"]) == nonroll | roll
    with pytest.raises(ValueError, match="Required mission dispatches absent"):
        merge_mission_batches(mission, [first])
    with pytest.raises(ValueError, match="Duplicate mission dispatches"):
        merge_mission_batches(mission, [first, first])
    six_panel = run_mission(mission, Direct(), scope=[], bindings={"mesh": 6, "polar": "primary"})
    with pytest.raises(ValueError, match="Incompatible"):
        merge_mission_batches(mission, [first, six_panel], require_complete=False)
    other_polar = run_mission(mission, Direct(), scope=[], bindings={"mesh": 12, "polar": "sensitivity"})
    with pytest.raises(ValueError, match="Incompatible"):
        merge_mission_batches(mission, [first, other_polar], require_complete=False)
    affected = merged["records"]["warm-expected.launch.initial.level.roll.plus.high"]
    assert affected["state"]["required_roll_deg"] == pytest.approx(7.)
    assert affected["state"]["status"] == "supported"
    assert affected["state"]["assessment"] == "unresolved"
    assert affected["state"]["parent_supported"] is False
    good = merged["records"]["warm-expected.launch.initial.steady.roll.minus.low"]
    assert good["state"]["required_roll_deg"] == pytest.approx(-7.)
    assert good["state"]["travel_margin_deg"] == pytest.approx(7.)
    assert merged["report"]["requirements"]["W4"]["assessment"] == "unresolved"
    assert merged["report"]["requirements"]["W5"]["assessment"] == "unresolved"
    assert merged["report"]["grid"]["proposed_station_m"] is None


def test_full_day_guard_independent_of_fixed_speed_dispatch(mission):
    contexts = [mission["primary"], *mission["variations"]]
    supported = {row["id"]: dict(context=row["id"], run_id="run1", status="supported",
                                stall_speed_m_s=7.5) for row in contexts}
    assert {row["status"] for row in full_day_guard(contexts, supported, "run1").values()} == {"supported"}
    supported["warm-high"]["run_id"] = "old-run"
    guarded = full_day_guard(contexts, supported, "run1")
    assert guarded["warm"]["status"] == "unresolved"
    assert guarded["cold"]["status"] == "supported"
    scope = {"warm-expected.cruise.pack_forward.off", "warm-expected.launch.initial.off"}
    baseline = run_mission(mission, Direct(), scope=scope)
    pending = run_mission(mission, Direct(), scope=scope, day_stall=supported, run_id="run1")
    assert baseline["records"].keys() == pending["records"].keys() == scope
    for case in scope:
        assert baseline["records"][case]["state"] == pending["records"][case]["state"]


def test_w2_and_w3_marginal_include_favorable_equality(mission):
    class Boundary(Direct):
        def trim(self, condition, mode, initial):
            state = super().trim(condition, mode, initial)
            state["avl"]["stability"]["coefficients"]["Cma"] = -.04
            state["elevator_deg"] = 20/3 + 2.
            return state

    scope = {"warm-expected.cruise.pack_forward.off"}
    result = run_mission(mission, Boundary(), scope=scope)
    checks = result["records"][next(iter(scope))]["checks"]
    assert checks["W2"]["assessment"] == "marginal"
    assert checks["W2"]["best_margin"] == 0
    assert checks["W3"]["assessment"] == "marginal"
    assert checks["W3"]["best_margin"] == 0


def test_merge_rejects_different_parent_with_same_common_cap(mission):
    roster = build_roster(mission)
    trims = {job["id"] for job in roster if job["phase"] != "roll"}
    parents = run_mission(mission, Direct(), scope=trims, bindings=BINDING)
    parent = "warm-expected.launch.initial.off"
    roll = run_mission(mission, Direct(), scope={f"{parent}.roll.plus.nominal"},
                       prior=parents, bindings=BINDING)
    different = deepcopy(parents)
    different["records"][parent]["state"]["alpha_deg"] += .001
    with pytest.raises(ValueError, match="different or absent parent observation"):
        merge_mission_batches(mission, [different, roll], require_complete=False)


def test_merge_rejects_reuse_from_different_or_absent_source(mission):
    primary = mission["primary"]
    forward = next(p for p in primary["placements"] if p["id"] == mission["forward"])
    grid = next(p for p in primary["placements"] if p["id"] == mission["grid"][0])
    grid.update({key: value for key, value in forward.items() if key != "id"})
    source = "warm-expected.cruise.pack_forward.off"
    derived = f'warm-expected.grid.{grid["id"]}.off'
    origin = run_mission(mission, Direct(), scope={source}, bindings=BINDING)
    reuse = run_mission(mission, Direct(), scope={derived}, prior=origin, bindings=BINDING)
    assert reuse["records"][derived]["execution"] == "reused"
    assert merge_mission_batches(mission, [origin, reuse], require_complete=False)
    with pytest.raises(ValueError, match="different or absent source"):
        merge_mission_batches(mission, [reuse], require_complete=False)
    different = deepcopy(origin)
    different["records"][source]["state"]["alpha_deg"] += .001
    with pytest.raises(ValueError, match="different or absent source"):
        merge_mission_batches(mission, [different, reuse], require_complete=False)


def test_day_eligibility_and_launch_speed_criterion_leave_fixed_roster(mission):
    contexts = [mission["primary"], *mission["variations"]]
    samples = {row["id"]: dict(context=row["id"], run_id="run2", status="supported",
                              stall_speed_m_s=9. if row["id"] == "warm-expected" else 7.)
               for row in contexts}
    case = "warm-expected.launch.initial.off"
    quantities = QUANTITIES | {"hand_launch_screen": {
        "thrust_to_weight_min": .5, "launch_speed_max": 10,
    }}
    class Supported(Direct):
        def trim(self, condition, mode, initial):
            return super().trim(condition, mode, initial) | {"status": "supported", "gap": None}

    result = run_mission(mission, Supported(), quantities=quantities, run_id="run2", day_stall=samples)
    assert result["records"][case]["execution"] == "dispatched"
    assert result["records"][case]["stall_eligibility"]["status"] == "below_or_at_stall"
    assert result["report"]["day_guards"]["warm"]["status"] == "supported"
    w4 = result["report"]["requirements"]["W4"]
    assert not w4["missing_cases"] and not w4["blocked_days"]
    assert case in w4["stall_ineligible_cases"]
    assert w4["common_roll_deg"] is None
    expected_only = {"warm-expected": samples["warm-expected"]}
    grid = run_mission(mission, Supported(), quantities=quantities,
                       day_stall=expected_only, run_id="run2")["report"]
    assert grid["day_guards"]["warm"]["status"] == "unresolved"
    assert grid["grid"]["guard"] == "valid"
    partial_criterion = grid["launch_speed_criterion"]["warm-expected"]
    assert partial_criterion["assessment"] == "unresolved"
    assert partial_criterion["conditional_assessment"] == "fail"
    assert partial_criterion["margin_m_s"] == pytest.approx(-.8)
    criterion = result["report"]["launch_speed_criterion"]["warm-expected"]
    assert criterion["assessment"] == "fail"
    assert criterion["launch_speed_m_s"] == pytest.approx(10.8)
    duplicate = dict(contexts[0], id="copy")
    with pytest.raises(ValueError, match="Duplicate stall context"):
        full_day_guard([*contexts, duplicate], samples, "run2")
    mission["variations"].append(duplicate)
    with pytest.raises(ValueError, match="Duplicate mission"):
        build_roster(mission)


def test_endurance_uses_pack_chemical_demand(mission):
    from types import SimpleNamespace

    class Powered(Direct):
        power = SimpleNamespace(reserve_energy_wh=20.)

        def trim(self, condition, mode, initial):
            return super().trim(condition, mode, initial) | {"power": {"chemical_power_w": 90.}}

    cruise = "warm-expected.cruise.pack_forward.level"
    quantities = QUANTITIES | {"cruise_endurance": {"cruise_duration_min": 480}}
    record = run_mission(mission, Powered(), quantities=quantities, scope={cruise})["records"][cruise]
    assert record["checks"]["W11"]["value"] == 800
    assert record["checks"]["W11"]["margin"] == 320


def test_grid_keeps_unresolved_derivatives_ahead_of_marginal_pitch(mission):
    class MissingSlope(Direct):
        def trim(self, condition, mode, initial):
            state = super().trim(condition, mode, initial)
            del state["avl"]["stability"]["coefficients"]["CLa"]
            return state | {"elevator_deg": 6.}

    grid = "warm-expected.grid.grid-0.off"
    result = run_mission(mission, MissingSlope(), scope={grid})
    assert result["records"][grid]["checks"]["W3"]["assessment"] == "marginal"
    assert result["report"]["grid"]["cases"][grid] == "unresolved"


@pytest.mark.parametrize("residual", [{"normal_residual_n": .004}, {"pitch_residual_nm": -.0004}])
def test_roll_skips_unbalanced_parent_iterates(mission, residual):
    class Unbalanced(Direct):
        def trim(self, condition, mode, initial):
            state = super().trim(condition, mode, initial)
            return state | residual

        def evaluate(self, *args, **kwargs):
            pytest.fail("Unbalanced parent must never dispatch a roll solve")

    parent = "warm-expected.launch.initial.level"
    roll = f"{parent}.roll.minus.nominal"
    record = run_mission(mission, Unbalanced(), scope={parent, roll})["records"][roll]
    assert record["state"]["status"] == "unresolved"
    assert record["state"]["attempts"] == []
    assert record["counts"]["direct_evaluations"] == 0
