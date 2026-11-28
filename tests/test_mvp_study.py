from dataclasses import replace

import pytest

from planeopt import mvp_study
from planeopt.mvp_inputs import (
    ComponentMass, LandingGear, MassCase, MassResult, Part, Pod, Range, WorkbookInputs,
)
from planeopt.mvp_study import KG_PER_LB, StudyConfig, run_study


class _Power:
    def operating_point(self, *args, **kwargs):
        return {"violations": []}


class _Controls:
    def evaluate(self, *, include_roll, include_yaw, **kwargs):
        keys = {"R9"} | ({"R7"} if include_roll else set()) | ({"R10"} if include_yaw else set())
        return {key: {"status": "pass", "expected_margin": .05, "worst_margin": .01,
                      "detail": "fixture authority"} for key in keys}


def _inputs():
    part = Part("Airframe", "fixed", Range(.9, 1., 1.1), "fixture", None, None, (0., 0., 0.),
                None, None, None, None, None, None, None)
    gear = LandingGear("taildragger", None, None, None, (0., 0., 0.), 3., Range(.01, .01, .01),
                       Range(.01, .02, .03), "fixture")
    return WorkbookInputs({"frame": part}, gear, {
        case: MassCase({"frame": None}) for case in ("empty", "loaded")
    }, Pod(None, None, None))


def _mass(case, payload, level, component):
    empty = _inputs().parts["frame"].mass_kg.at(level)
    # The varying mass and its vertical CG move together.
    return MassResult(empty + payload, (.1 + (empty - 1) + payload / 10, 0., -.1 - empty / 10), (),
                      (ComponentMass("frame", empty, (0., 0., 0.), "fixture"),))


def _config():
    return StudyConfig(
        airplane=object(), inputs=_inputs(), mass=_mass, power=lambda variations: _Power(),
        power_ranges={}, motors=(object(), object()), bodies=(), flight_options={}, controls=lambda _: _Controls(),
        fixed_requirements={key: {"status": "passes", "reason": "fixture"} for key in ("R1", "R2", "R8")},
        max_mass_kg=1.6, curve_da_ft=(-1000., 3000.), coarse_intervals=6,
    )


def _flight(_, mass, cg, _power, _motors, _gear, *, checks, **options):
    margins = {
        "R3": 1.9 - mass - (.05 if options.get("friction_level") == "high" else 0),
        "R4": 1.08 - options.get("electrical_power_factor", 1.),
        "R5": 1.,
        "R6": 1.,
        "R11": 1.,
    }
    if .124 <= cg[0] < .138:
        margins["R5"] = -.01
    ground = {"distance_m": 45.7 - margins["R3"], "reached_liftoff": True}
    return {"requirements": {
        key: {"status": "passes" if margin >= 0 else "fails", "margin": margin,
              "units": mvp_study.UNITS[key], "reason": "fixture margin"}
        for key, margin in margins.items() if key in checks
    }, "ground": ground, "stall": {"approach_speed_ms": 9., "cl_max_3d": 1.},
        "trims": {"slow": {"deflection_deg": 0.}}}


def test_study_solves_payload_levels_and_uncapped_runway_curve(monkeypatch):
    monkeypatch.setattr(mvp_study, "evaluate_flight_case", _flight)
    result = run_study(_config())
    assert result.payload["expected_lb"] == pytest.approx(.6 / KG_PER_LB)
    assert result.payload["levels"]["expected"]["reason"] == "R1 weight cap"
    assert result.payload["levels"]["expected"]["non_monotonic_scan"]
    assert result.payload["low_lb"] == pytest.approx(.5 / KG_PER_LB)
    assert result.payload["high_lb"] == pytest.approx(.7 / KG_PER_LB)
    assert result.requirements["R4"]["status"] == "passes at expected, fails at an extreme"
    assert result.requirements["R4"]["variation"]["kind"] == "assumed model band"
    assert result.requirements["R4"]["variation"]["input"] == "Propulsion electrical power"
    assert {r["da_ft"] for r in result.density_altitude} == {-1000., -500., 1300., 3000.}
    assert [r["markers"] for r in result.density_altitude] == [[], ["cold day"], ["design day"], []]
    assert all(r["takeoff_mass_lb"] == pytest.approx(1.9 / KG_PER_LB, abs=.003) for r in result.density_altitude)
    assert result.flights["loaded"]["mass_kg"] == pytest.approx(1.6)
    assert result.flights["cold_day"]["loaded"]["mass_kg"] == pytest.approx(1.6)
    assert "R11" not in result.flights["cold_day"]["loaded"]["requirements"]
    assert set(result.requirements) == set(mvp_study.REQUIREMENTS)


def test_failed_spar_blocks_legal_payload_but_not_runway_curve(monkeypatch):
    monkeypatch.setattr(mvp_study, "evaluate_flight_case", _flight)
    cfg = _config()
    fixed = {**cfg.fixed_requirements, "R8": {"status": "fails", "reason": "spar discontinuity"}}
    result = run_study(replace(cfg, fixed_requirements=fixed))
    assert result.payload["status"] == "no passing sample"
    assert result.payload["reason"] == "R8 spar discontinuity"
    assert all(r["payload_lb"] is None and r["takeoff_mass_lb"] > 0 for r in result.density_altitude)


def test_missing_mass_does_not_dispatch_null_cg_to_controls(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("Incomplete mass should not start flight or control models")

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", fail)
    cfg = replace(_config(), controls=fail, power=None, power_gap="Designer approval pending",
                  mass=lambda *args: MassResult(None, None, ("Wing mass",), ()))
    result = run_study(cfg)
    assert result.payload["status"] == "cannot assess"
    assert "approval pending" in result.payload["reason"]
    assert result.requirements["R9"]["status"] == "cannot assess"
    assert all(r["takeoff_mass_lb"] is None for r in result.density_altitude)


def test_single_case_cannot_establish_legal_p1(monkeypatch):
    monkeypatch.setattr(mvp_study, "evaluate_flight_case", _flight)
    original = _config()
    inputs = replace(original.inputs, cases={"empty": original.inputs.cases["empty"]})
    result = run_study(replace(original, mass_cases=("empty",), inputs=inputs))
    assert result.payload["status"] == "cannot assess"
    assert result.requirements["R11"]["status"] == "cannot assess"
    assert list(result.flights) == ["empty", "cold_day"]
    assert list(result.flights["cold_day"]) == ["empty"]



def test_cg_components_stay_linked_and_rotation_only_checks_forward_loaded(monkeypatch):
    calls = []
    original = _flight

    def tracked(airplane, mass, cg, power, motors, gear, *, checks, **options):
        if "R6" in checks:
            calls.append((mass, tuple(cg), checks, options["r6_components"]))
        return original(airplane, mass, cg, power, motors, gear, checks=checks, **options)

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", tracked)
    cfg = _config()
    fixed = {**cfg.fixed_requirements, "R8": {"status": "fails", "reason": "spar discontinuity"}}
    run_study(replace(cfg, fixed_requirements=fixed))
    assert any(mass == pytest.approx(.9) and cg[2] == pytest.approx(-.19)
               and components == ("slow",) and "R5" not in checks
               for mass, cg, checks, components in calls)
    assert any(mass == pytest.approx(1.1) and cg[2] == pytest.approx(-.21)
               and components == ("fast",) and "R5" in checks
               for mass, cg, checks, components in calls)
    assert any(mass == pytest.approx(1.5) and components == ("slow", "rotation")
               for mass, _, _, components in calls)
    assert all("rotation" not in components for mass, _, _, components in calls if mass <= 1.1)


def test_yaw_retains_joint_envelope_and_permits_combined_equality(monkeypatch):
    monkeypatch.setattr(mvp_study, "evaluate_flight_case", _flight)

    class JointControls(_Controls):
        def evaluate(self, *, include_yaw, case, pitch_trim_deg, **kwargs):
            result = super().evaluate(include_yaw=include_yaw, **kwargs)
            if include_yaw:
                yaw = 6.75
                result["R10"] = dict(
                    status="fail", expected_margin=10. - abs(yaw + pitch_trim_deg),
                    worst_margin=-1., detail="Fixture exceeded by 1° at the joint model extreme",
                    surfaces=[{"surface": "ruddervator_left", "beta_deg": 10., "yaw_deg": yaw,
                               "travel": {"min_deflection_deg": -10., "max_deflection_deg": 10.}}],
                    case=case,
                )
            return result

    result = run_study(replace(_config(), controls=lambda _: JointControls()))
    yaw = result.requirements["R10"]
    assert yaw["expected_status"] == "passes"
    assert yaw["status"] == "passes at expected, fails at an extreme"
    assert yaw["variation"]["input"] == "Joint AVL authority ±25% and pitch trim ±2°"
    separate = [edge for edge in yaw["extremes"]
                if edge["variation"]["input"] in {"Pitch-control trim", "AVL roll and yaw authority"}]
    assert all(edge["status"] == "passes" for edge in separate)
    assert mvp_study._Study._yaw_residual(yaw, 3.25, 1.)["status"] == "passes"
    assert mvp_study._Study._yaw_residual(yaw, 0., .675)["status"] == "fails"


def test_payload_range_uses_only_applicable_trim_at_each_mass_edge(monkeypatch):
    fast_nominal_payloads = []

    def scoped(airplane, mass, cg, power, motors, gear, *, checks, **options):
        result = _flight(airplane, mass, cg, power, motors, gear, checks=checks, **options)
        if "R6" not in checks:
            return result
        components = options["r6_components"]
        if cg[2] == pytest.approx(-.2) and components == ("fast",):
            fast_nominal_payloads.append(mass - 1.)
        if cg[2] == pytest.approx(-.19) and "fast" in components:
            result["requirements"]["R6"].update(
                status="fails", margin=-1., reason="Fast trim failure at the forward CG",
            )
        return result

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", scoped)
    result = run_study(_config())
    forward = next(edge for edge in result.payload["extremes"]
                   if edge["variation"]["input"] == "frame mass" and edge["variation"]["level"] == "low")
    assert forward["status"] == "bounded"
    assert forward["payload_lb"] == pytest.approx(.7 / KG_PER_LB)
    assert any(payload == pytest.approx(.7) for payload in fast_nominal_payloads)
