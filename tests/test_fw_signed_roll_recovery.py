"""Solver-free controls for the public signed-roll recovery."""

from math import copysign

import pytest

from planeopt.fw_successor_mission_roll import ROLL_CALL_LIMIT, solve_roll
from planeopt.fw_successor_reduction import ROLL_COMMAND_BAND_DEG, roll_schedule


BAND = 2.
HELIX = .07
TRAVEL = {side: {"min": -20., "max": 20.} for side in ("elevon_left", "elevon_right")}


def parent(pitch, forecast_command, *, supported=True):
    return dict(
        status="supported" if supported else "unresolved",
        elevator_deg=pitch, alpha_deg=0., normal_residual_n=0., pitch_residual_nm=0.,
        reference_dimensions=dict(span_m=2., area_m2=1.),
        loads=dict(totals=dict(lift_n=9., coefficients=dict(CLtot=.5))),
        avl=dict(stability=dict(coefficients=dict(
            Clp=-1., Cnp=0., Clr=0., Cnr=0., Cld02=HELIX / forecast_command,
            Cnd02=0., CLa=4., CLd01=0.,
        ))),
    )


def roll_row(name, sign, edge="high", speed=8.):
    return dict(
        id=f"{name}.{sign}.{edge}", parent=name, phase="roll", sign=sign, edge=edge,
        condition=dict(speed_m_s=speed, atmosphere=dict(density_kg_m3=1.25)),
    )


class MatchedLiftProbe:
    """Imitate the native matched-lift moment without dispatching a solver."""

    def __init__(self, required_roll_deg):
        self.required_roll_deg = required_roll_deg
        self.calls = []

    def evaluate(self, condition, alpha, pitch, *, aileron_deg, p_rad_s, target_cl, with_profile):
        assert target_cl == .5 and not with_profile
        self.calls.append(aileron_deg)
        target = copysign(self.required_roll_deg, p_rad_s)
        moment_scale = condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"] ** 2
        moment = (aileron_deg - target) * .01 * moment_scale
        return dict(
            status="supported", alpha_deg=alpha,
            loads=dict(totals=dict(lift_n=9., moment_body_about_cg_nm=[moment, 0., 0.])),
            avl=dict(stability=dict(coefficients=dict(Cld02=.01))),
        )


@pytest.mark.parametrize("sign", [-1, 1])
def test_b06_empty_interval_does_not_exclude_feasible_failures(sign):
    # M9 timing/b06/LAUNCH_ROLL.md reports the reduced high-edge commands
    # and forecasts. The matched-lift double independently supplies the
    # published direct deficits as a regression control.
    forecasts = {
        "off": (20.28510, 6.963472547628383),
        "level": (19.50982, 6.962568129608033),
        "full": (10.93135, 6.943278007369731),
        "steady": (16.61601, 6.951290393762846),
    }
    measured_deficits = {"level": 6.967208410937321, "full": 6.943467685021624,
                         "steady": 6.9542942135620995}
    records = {key: {"state": parent(pitch - BAND, demand)} for key, (pitch, demand) in forecasts.items()}
    roster = [roll_row(key, sign) for key in records]
    _, original = roll_schedule(roster, records, TRAVEL, BAND, HELIX, 0., signed=True)
    assert list(original) == [roster[0]["id"]]
    estimates, selected = roll_schedule(roster, records, TRAVEL, BAND, HELIX, 0., recover=True)
    assert estimates[roster[0]["id"]]["status"] == "unsupported"
    assert "travel_margin_deg" not in estimates[roster[0]["id"]]

    direct = {}
    for row in roster:
        key = row["parent"]
        probe = MatchedLiftProbe(measured_deficits.get(key, 1.))
        result = solve_roll(probe, row["condition"], records[key]["state"], BAND, sign, TRAVEL, BAND, HELIX, 0.)
        direct[key] = result
        assert result["assessment"] == "fail"
        if key == "off":
            assert result["travel_margin_deg"] == pytest.approx(-.5702)
            assert result["available_roll_range_deg"] == pytest.approx([.2851, -.2851])
            assert not probe.calls
        else:
            assert result["travel_margin_deg"] == pytest.approx(-measured_deficits[key])
            assert result["available_roll_range_deg"] == [0., 0.]
            assert result["endpoint_residuals"][0] == result["endpoint_residuals"][1]
            assert len(probe.calls) == 1

    assert set(selected) == {row["id"] for row in roster}
    assert min(direct, key=lambda key: direct[key]["travel_margin_deg"]) == "level"


def test_b19_near_ties_keep_direct_coverage_and_parent_authority_gap():
    # M8 timed/saved_decisions.md records all 48 probes, including 12 cases
    # without parent authority. The close commands here model that coverage.
    groups = [(sign, edge, speed) for sign in (-1, 1) for edge in ("low", "nominal", "high")
              for speed in (8., 10.)]
    roles = ("off", "level", "full", "steady")
    records = {
        f"{speed}.{role}": {"state": parent(0., 7.5 + i * .02, supported=role != "steady")}
        for speed in (8., 10.) for i, role in enumerate(roles)
    }
    roster = [roll_row(f"{speed}.{role}", sign, edge, speed) for sign, edge, speed in groups for role in roles]
    common = 10.2747
    _, selected = roll_schedule(roster, records, TRAVEL, BAND, HELIX, common, recover=True)
    assert set(selected) == {row["id"] for row in roster} and len(selected) == 48

    offsets = {"low": -BAND, "nominal": 0., "high": BAND}
    unresolved = []
    for row in roster:
        probe = MatchedLiftProbe(common - 2.63962)
        result = solve_roll(probe, row["condition"], records[row["parent"]]["state"],
                            offsets[row["edge"]], row["sign"], TRAVEL, BAND, HELIX, common)
        assert 0 < len(probe.calls) <= ROLL_CALL_LIMIT
        assert result["travel_margin_deg"] == pytest.approx(2.63962)
        if result["assessment"] == "unresolved":
            unresolved.append(row["id"])
            assert result["authority_gap"] == "Parent trim has unresolved propulsion or aerodynamic support"
        else:
            assert result["assessment"] == "pass"
    assert len(unresolved) == 12


@pytest.mark.parametrize("sign", [-1, 1])
def test_asymmetric_positive_forecasts_outside_band_still_need_verification(sign):
    travel = {"elevon_left": {"min": -17., "max": 18.},
              "elevon_right": {"min": -19., "max": 20.}}
    records = {"a": {"state": parent(12., 2.)}, "b": {"state": parent(-12., 2.)}}
    roster = [roll_row(key, sign, edge="nominal") for key in records]
    estimates, selected = roll_schedule(roster, records, travel, BAND, HELIX, 10., recover=True)
    margins = {row["parent"]: estimates[row["id"]]["travel_margin_deg"] for row in roster}
    assert min(margins.values()) > 0.
    assert abs(margins["a"] - margins["b"]) > ROLL_COMMAND_BAND_DEG
    assert min(margins, key=margins.get) == ("a" if sign < 0 else "b")
    assert set(selected) == {row["id"] for row in roster}


@pytest.mark.parametrize("assessment", ["pass", "unresolved"])
def test_recovery_reranks_on_settlement_and_drops_a_stale_travel_benchmark(assessment):
    records = {key: {"state": parent(0., command), "observation_hashes": {"full": key}}
               for key, command in (("a", 4.), ("b", 3.), ("c", 2.))}
    roster = [roll_row(key, 1, edge="nominal") for key in records]
    basis = "diagnostic travel"
    _, initial = roll_schedule(roster, records, TRAVEL, BAND, HELIX, 10., recover=True, authority=basis)
    first, second, third = initial
    assert (first, second, third) == tuple(row["id"] for row in roster)
    assert initial[third] == "Signed forecast cannot rule out a limiting case"

    records["a"]["state"]["status"] = "supported" if assessment == "pass" else "unresolved"
    records[first] = dict(execution="dispatched", counts=dict(direct_evaluations=2), state=dict(
        status="supported", assessment=assessment, parent_supported=assessment == "pass",
        travel_margin_deg=9.5, parent_state_sha256="a",
        diagnostic_common_roll_deg=10., authority_basis=basis,
    ))
    _, settled = roll_schedule(roster, records, TRAVEL, BAND, HELIX, 10., recover=True, authority=basis)
    assert list(settled) == [second, third]
    expected = ("Limiting or near-tied signed forecast requires direct verification"
                if assessment == "pass" else initial[third])
    assert settled[third] == expected

    _, tightened = roll_schedule(roster, records, TRAVEL, BAND, HELIX, 8., recover=True, authority=basis)
    assert list(tightened) == [first, second, third]
    assert tightened[third] == initial[third]


@pytest.mark.parametrize("name", ["stock-direct-v2", "stock-powered-v2", "stock-roll-v2", "stock-reduced-v2"])
@pytest.mark.parametrize("control", ["empty_interval", "authority_gap"])
def test_simulated_routine_retains_signed_evidence_under_each_switch(tmp_path, monkeypatch, name, control):
    from planeopt import fw_successor_mission as mission_model, fw_successor_runtime as runtime
    from planeopt import fw_successor_reduction_powered as powered
    from test_fw_successor_optional_runtime import DirectDouble, _options, fixture

    calls = fixture(monkeypatch)
    powered_calls = []
    delivered_direct_calls = []
    forecast_margins = {
        "off": (18.28510, 6.963472547628383),
        "level": (17.50982, 6.962568129608033),
        "full": (8.93135, 6.943278007369731),
        "steady": (14.61601, 6.951290393762846),
    }
    original_trim = DirectDouble.trim

    def trim(self, condition, mode, initial, *, delivered_thrust=False):
        delivered_direct_calls.append((mode, delivered_thrust))
        base = original_trim(self, condition, mode, initial)
        if condition.get("role") not in ("one", "same"):
            return base
        pitch_edge, command = forecast_margins[mode] if control == "empty_interval" else (2., 7.5)
        supported = control != "authority_gap" or mode != "steady"
        return {**base, **parent(pitch_edge - BAND, command, supported=supported)}

    def trim_powered(evaluator, row, seed, *, fallback, travel, recover_seedless=False):
        powered_calls.append(recover_seedless)
        return dict(evaluator.trim(row["condition"], row["mode"], seed), direct_evaluations=0,
                    powered_prediction=dict(power_lookups=1, local_iterations=0))

    def roll(evaluator, condition, state, offset, sign, travel, band, target, common):
        return solve_roll(MatchedLiftProbe(6.96), condition, state, offset, sign, travel, band, target, common)

    monkeypatch.setattr(DirectDouble, "trim", trim)
    monkeypatch.setattr(powered, "trim_powered", trim_powered)
    monkeypatch.setattr(mission_model, "solve_roll", roll)
    mission, roster, options = _options(tmp_path)(name)
    result = runtime.run_routine(mission, roster, output=tmp_path / name, run_id=name, **options)

    assert result["status"] == "completed" and result["counts"]["avl"]["native_attempts_started"] == 0
    rows = {key: row for key, row in result["mission"]["records"].items() if row["phase"] == "roll"}
    assert len(rows) == 48
    assert all(row["execution"] == "dispatched" for row in rows.values())
    assert all(row["counts"]["direct_evaluations"] <= ROLL_CALL_LIMIT for row in rows.values())
    assert all(result["allowances"]["avl_points_by_case"][key] == ROLL_CALL_LIMIT for key in rows)
    if name in ("stock-powered-v2", "stock-reduced-v2"):
        assert powered_calls and all(powered_calls)
    else:
        assert not powered_calls
        assert any(delivered for _, delivered in delivered_direct_calls)
        assert all(delivered == (mode in ("level", "full", "steady")) for mode, delivered in delivered_direct_calls)
    if control == "empty_interval":
        for role in ("one", "same"):
            for direction in ("minus", "plus"):
                stop = rows[f"day.launch.{role}.off.roll.{direction}.high"]["state"]
                assert stop["travel_margin_deg"] == pytest.approx(-.5702)
                assert stop["attempts"] == [] and stop["assessment"] == "fail"
                for mode in ("level", "full", "steady"):
                    evidence = rows[f"day.launch.{role}.{mode}.roll.{direction}.high"]["state"]
                    assert evidence["travel_margin_deg"] == pytest.approx(-6.96)
                    assert len(evidence["attempts"]) == 1 and evidence["assessment"] == "fail"
    else:
        assert sum(row["state"]["assessment"] == "unresolved" for row in rows.values()) == 12
        assert all(row["counts"]["direct_evaluations"] > 0 for row in rows.values())

    if name in ("stock-roll-v2", "stock-reduced-v2"):
        accounted = result["counts"]["selective_roll"]
        assert accounted["direct_settings"] == 48 and accounted["estimate_only"] == 0
        assert accounted["analytical_stops"] == (4 if control == "empty_interval" else 0)
        events = result["trace"]["native_and_observations"]
        offered = {event["observation_id"] for event in events
                   if event.get("observation_kind") == "signed-roll-estimate"}
        retracted = {event["observation_id"] for event in events if event["event"] == "retraction"}
        assert offered and offered == retracted
    assert set(rows) <= {key for key, _, _ in calls}

    delivered_direct_calls.clear()
    powered_calls.clear()
    key = "day.launch.one.level"
    recheck = runtime.run_routine(
        mission, roster, output=tmp_path / "recheck", run_id="recheck",
        selected=[key], prior=result, **options,
    )
    assert recheck["status"] == "completed"
    assert recheck["allowances"]["avl_points_by_case"][key] == 12
    assert delivered_direct_calls == [("level", True)] and not powered_calls


def test_versioned_recovery_schema_and_operator_gate():
    import json
    from pathlib import Path

    from planeopt.fw_successor_routine_bindings import ENGINE, RoutineServerSettings, require_configuration

    jsonschema = pytest.importorskip("jsonschema")
    from referencing import Registry, Resource

    study = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m7"
    legacy = json.loads((study / "contract/experimental-v1.json").read_bytes())
    recovery = json.loads((study / "recovery/experimental-v2.json").read_bytes())
    stock = json.loads((study / "contract/schema-v1.json").read_bytes())
    registry = Registry().with_resource(
        "https://schemas.planeopt.invalid/fw-routine/schema-v1.json", Resource.from_contents(stock),
    )
    validator = jsonschema.Draft202012Validator(recovery, registry=registry)
    original_validator = jsonschema.Draft202012Validator(legacy, registry=registry)
    validator.check_schema(recovery)
    new = ("stock-direct-v2", "stock-powered-v2", "stock-roll-v2", "stock-reduced-v2")
    operator = RoutineServerSettings(experiments=new)
    for name in new:
        request = dict(name="screen_design", arguments=dict(
            engine=ENGINE, configuration=name, candidate_revision="b06", design_folder="flying-wing-1",
        ))
        validator.validate(request)
        assert not original_validator.is_valid(request)
        with pytest.raises(ValueError, match="reserved"):
            require_configuration(name)
        policy = require_configuration(name, operator)
        assert policy.configuration == name
        assert policy.binding()["direct_powered_method"] == "stock-avl-direct-delivered-thrust-v2"
        request["arguments"]["configuration"] = name.replace("-v2", "-v1")
        if name != "stock-direct-v2":
            original_validator.validate(request)
        assert not validator.is_valid(request)
