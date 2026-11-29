from dataclasses import replace
from math import sqrt
from types import SimpleNamespace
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
    gear = LandingGear("tricycle", (.35, -.1, -.3), (.35, .1, -.3), (-.1, 0., -.3),
                       (.35, 0., -.3), 3., Range(.01, .01, .01),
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
        airplane=SimpleNamespace(s_ref=1.), inputs=_inputs(), mass=_mass, power=lambda variations: _Power(),
        power_ranges={}, motors=(object(), object()), bodies=(), controls=lambda _: _Controls(),
        flight_options=dict(approach_to_stall=1.3, ground_roll_max_m=45.7, static_margin_window=(.08, .15),
                            stall_max_ms=7.),
        fixed_requirements={key: {"status": "passes", "reason": "fixture"} for key in ("R1", "R2", "R8")},
        liftoff_pitch_deg=8., gear_stability_min_deg=8.,
        max_mass_kg=1.6, curve_da_ft=(-1000., 3000.), coarse_intervals=6,
        design_da_ft=1300., cold_da_ft=-500., design_temperature_c=20., cold_temperature_c=5.,
    )


def _flight(airplane, mass, cg, _power, _motors, _gear, *, checks, **options):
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
    area = airplane.s_ref
    speed = sqrt(2 * mass * mvp_study.GRAVITY / (options["atmosphere"].rho * area))
    return {"requirements": {
        key: {"status": "passes" if margin >= 0 else "fails", "margin": margin,
              "units": mvp_study.UNITS[key], "reason": "fixture margin"}
        for key, margin in margins.items() if key in checks
    }, "ground": ground, "stall": {
        "approach_speed_ms": speed * options["approach_to_stall"],
        "cl_at_first_section_stall": 1., "v_stall_ms": speed,
    },
        "trims": {"slow": {"deflection_deg": 0.}}}


def test_study_solves_payload_levels_and_uncapped_runway_curve(monkeypatch):
    monkeypatch.setattr(mvp_study, "evaluate_flight_case", _flight)
    result = run_study(_config())
    assert result.payload["expected_lb"] == pytest.approx(.24 / KG_PER_LB, abs=.003)
    assert result.payload["reason"].startswith("R5")
    assert result.payload["non_monotonic_scan"]
    assert result.payload["failing_must"] == "R5"
    assert result.payload["failing_interval"]["lower_payload_kg"] == pytest.approx(.24, abs=.001)
    assert result.payload["low_lb"] == pytest.approx(.24 / KG_PER_LB, abs=.003)
    assert result.payload["high_lb"] == pytest.approx(.5 / KG_PER_LB)
    assert result.requirements["R4"]["status"] == "passes at expected, fails at an extreme"
    assert result.requirements["R4"]["variation"]["kind"] == "assumed model band"
    assert result.requirements["R4"]["variation"]["input"] == "Propulsion electrical power"
    assert {r["da_ft"] for r in result.density_altitude} == {-1000., -500., 1300., 3000.}
    assert [r["markers"] for r in result.density_altitude] == [[], ["cold day"], ["design day"], []]
    assert all(r["takeoff_mass_lb"] == pytest.approx(1.9 / KG_PER_LB, abs=.003) for r in result.density_altitude)
    assert result.flights["loaded"]["mass_kg"] == pytest.approx(1.24, abs=.001)
    cold = next(row for row in result.density_altitude if "cold day" in row["markers"])
    assert cold["payload_lb"] == pytest.approx(.6 / KG_PER_LB)
    assert result.flights["cold_day"]["loaded"]["mass_kg"] == pytest.approx(1.24, abs=.001)
    assert result.flights["cold_day"]["loaded"]["payload_kg"] == result.flights["loaded"]["payload_kg"]
    assert result.flights["cold_day"]["loaded"]["selection"] == "Loaded case at the design-day P1"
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



def test_cg_components_stay_linked_and_rotation_only_checks_loaded(monkeypatch):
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
    assert any(mass == pytest.approx(1.6) and components == ("slow", "fast", "rotation")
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
        if cg[2] == pytest.approx(-.19) and "fast" in components and mass <= 1.5:
            result["requirements"]["R6"].update(
                status="fails", margin=-1., reason="Fast trim failure at the forward CG",
            )
        return result

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", scoped)
    result = run_study(_config())
    forward = next(edge for edge in result.payload["extremes"]
                   if edge["variation"]["input"] == "frame mass" and edge["variation"]["level"] == "low")
    assert forward["status"] == "bounded"
    assert forward["payload_lb"] == pytest.approx(.24 / KG_PER_LB, abs=.003)
    assert max(fast_nominal_payloads) > .5
    assert max(fast_nominal_payloads) <= .6 + 1e-9


def test_off_design_payload_only_checks_runway_and_takeoff_power(monkeypatch):
    def limited(airplane, mass, cg, power, motors, gear, *, checks, **options):
        result = _flight(airplane, mass, cg, power, motors, gear, checks=checks, **options)
        if "R11" in checks and mass > 1.15:
            result["requirements"]["R11"].update(status="fails", margin=-.2, reason="Fixture stall limit")
        return result

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", limited)
    result = run_study(_config())
    assert result.payload["expected_lb"] == pytest.approx(.15 / KG_PER_LB, abs=.003)
    for point in result.density_altitude:
        if "design day" not in point["markers"]:
            assert point["payload_lb"] == pytest.approx(.6 / KG_PER_LB)
            assert point["payload"]["flight_checks"] == ["R3"]


def test_mass_edges_use_their_solved_payload_and_never_fly_illegal_mass(monkeypatch):
    def tracked(airplane, mass, cg, power, motors, gear, *, checks, **options):
        if checks != {"R3"}:
            assert mass <= 1.6 + 1e-9
        return _flight(airplane, mass, cg, power, motors, gear, checks=checks, **options)

    def without_gap(airplane, mass, cg, power, motors, gear, *, checks, **options):
        result = tracked(airplane, mass, cg, power, motors, gear, checks=checks, **options)
        if "R5" in checks:
            result["requirements"]["R5"].update(status="passes", margin=1.)
        return result

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", without_gap)
    result = run_study(_config())
    loaded_edge = next(row for row in result.requirements["R4"]["extremes"]
                       if row["case"] == "loaded" and row["variation"]["input"] == "frame mass"
                       and row["variation"]["level"] == "high")
    assert loaded_edge["mass_kg"] == pytest.approx(1.6)
    assert loaded_edge["payload_kg"] == pytest.approx(.5)


def test_worst_compares_dimensionless_margin_across_requirements():
    shallow = dict(status="fails", units="MAC", margin=-.01, fractional_margin=-.02)
    severe = dict(status="fails", units="Wh", margin=-2., fractional_margin=-.5)
    unscaled = dict(status="fails", units="A", margin=-100.)
    assert mvp_study._worst([unscaled, shallow, severe]) is severe
    unscaled_severe = dict(status="fails", units="m/s", margin=-4.)
    assert mvp_study._worst([unscaled_severe, unscaled]) is unscaled_severe


def test_empty_aircraft_above_limit_at_mass_edge_is_grounded(monkeypatch):
    cfg = replace(_config(), max_mass_kg=1.05)

    def tracked(airplane, mass, cg, power, motors, gear, *, checks, **options):
        if checks != {"R3"}:
            assert mass <= cfg.max_mass_kg + 1e-9
        return _flight(airplane, mass, cg, power, motors, gear, checks=checks, **options)

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", tracked)
    result = run_study(cfg)
    high = next(edge for edge in result.payload["extremes"]
                if edge["variation"]["input"] == "frame mass" and edge["variation"]["level"] == "high")
    assert high["status"] == "no passing sample"
    assert high["failing_must"] == "R1"
    assert high["empty_mass_kg"] == pytest.approx(1.1)
    assert "empty aircraft exceeds" in high["reason"]


def test_unvalidated_stall_leaves_runway_mass_unresolved(monkeypatch):
    def diagnostic(*args, **kwargs):
        result = _flight(*args, **kwargs)
        result["stall"]["first_section_validated"] = False
        if "R11" in result["requirements"]:
            result["requirements"]["R11"].update(status="cannot assess", diagnostic={"margin": 1.})
        return result

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", diagnostic)
    result = run_study(_config())
    assert result.payload["status"] == "cannot assess"
    assert all(point["takeoff_mass_lb"] is None and point["payload_lb"] is None
               for point in result.density_altitude)
    loaded = result.flights["loaded"]
    roll = loaded["runway_roll"]["conditional_roll"]
    assert roll["status"] == "passes"
    assert "Schrenk" in roll["speed_basis"]
    assert "Schrenk" in result.requirements["R11"]["speed_basis"]
    for key in ("R4", "R5", "R6", "R7", "R10"):
        row = result.requirements[key]
        assert row["status"] == "cannot assess"
        diagnosis = loaded["requirements"][key]["conditional_evidence"]
        assert diagnosis["status"] == "passes"
        assert diagnosis["speed_basis"] == row["speed_basis"] == roll["speed_basis"]
    assert result.requirements["R9"]["status"] == "passes across the range"


def test_unstable_empty_gear_blocks_p1_but_retains_runway_evidence(monkeypatch):
    monkeypatch.setattr(mvp_study, "evaluate_flight_case", _flight)
    config = _config()
    gear = replace(config.inputs.gear, pivot_xyz_m=(.08, 0., -.3),
                   main_left_xyz_m=(.08, -.1, -.3), main_right_xyz_m=(.08, .1, -.3))
    result = run_study(replace(config, inputs=replace(config.inputs, gear=gear)))
    assert result.payload["status"] == "no passing sample"
    assert result.payload["failing_must"] == "R3"
    assert result.flights["empty"]["ground_support"]["status"] == "fails"
    assert result.flights["empty"]["runway_roll"]["status"] == "passes"
    assert all(point["payload_lb"] is None and point["takeoff_mass_lb"] > 0
               for point in result.density_altitude)


def test_avionics_range_reaches_energy_check_and_payload_search(monkeypatch):
    def avionics(*args, checks, **options):
        result = _flight(*args, checks=checks, **options)
        if "R4" in checks:
            margin = 7. - options["avionics_power_w"]
            result["requirements"]["R4"].update(
                status="passes" if margin >= 0 else "fails", margin=margin,
                reason="Fixture net energy after avionics and BEC load",
            )
        return result

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", avionics)
    config = _config()
    config = replace(config, flight_options={**config.flight_options, "avionics_power_w": 5.},
                     avionics_power_w_range=Range(3., 5., 9.))
    result = run_study(config)
    high = next(edge for edge in result.payload["extremes"]
                if edge["variation"]["input"] == "Avionics and BEC power"
                and edge["variation"]["level"] == "high")
    assert high["status"] == "no passing sample"
    assert high["failing_must"] == "R4"
    assert any(row["variation"]["input"] == "Avionics and BEC power" and row["margin"] == -2.
               for row in result.requirements["R4"]["extremes"])
    for requirement in ("R3", "R5", "R6", "R10"):
        assert any(row["variation"]["input"] == "Avionics and BEC power"
                   for row in result.requirements[requirement]["extremes"])


def test_lighter_mass_edge_can_resolve_when_expected_empty_mass_fails_r1(monkeypatch):
    monkeypatch.setattr(mvp_study, "evaluate_flight_case", _flight)
    cfg = _config()
    fixed = {**cfg.fixed_requirements, "R1": {"status": "fails", "reason": "Expected empty mass exceeds cap"}}
    result = run_study(replace(cfg, max_mass_kg=.95, fixed_requirements=fixed))
    assert result.payload["status"] == "no passing sample"
    assert result.payload["expected_lb"] is None
    assert result.payload["low_lb"] is None
    assert result.payload["high_lb"] == pytest.approx(.05 / KG_PER_LB)
    assert result.payload["levels"]["high"]["variation"]["input"] == "frame mass"


def test_lighter_mass_edge_checks_trim_at_its_actual_payload(monkeypatch):
    def limited(airplane, mass, cg, power, motors, gear, *, checks, **options):
        result = _flight(airplane, mass, cg, power, motors, gear, checks=checks, **options)
        if "R5" in checks:
            result["requirements"]["R5"].update(status="passes", margin=1.)
        if ("R6" in checks and "fast" in options["r6_components"]
                and cg[2] == pytest.approx(-.19) and mass > 1.54):
            result["requirements"]["R6"].update(status="fails", margin=-1., reason="Fast trim fails")
        return result

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", limited)
    result = run_study(_config())
    low_mass = next(edge for edge in result.payload["extremes"]
                    if edge["variation"]["input"] == "frame mass" and edge["variation"]["level"] == "low")
    assert low_mass["payload_kg"] == pytest.approx(.64, abs=.001)
    assert low_mass["failing_must"] == "R6"
    for key in ("R5", "R6", "R10"):
        row = next(edge for edge in result.requirements[key]["extremes"]
                   if edge["case"] == "loaded" and edge["variation"]["input"] == "frame mass"
                   and edge["variation"]["level"] == "low")
        assert row["payload_kg"] == low_mass["payload_kg"]


def test_runway_force_margin_is_normalized_by_aircraft_weight():
    study = mvp_study._Study(_config())
    row = {"R3": {"units": "N", "margin": -2.}}
    study._normalize(row, {"mass_kg": 1.5})
    assert row["R3"]["fractional_margin"] == pytest.approx(-2. / (1.5 * 9.80665))


def test_avl_reference_stall_can_leave_roll_and_yaw_unresolved(monkeypatch):
    config = _config()

    def reference_unvalidated(airplane, mass, cg, power, motors, gear, *, checks, **options):
        result = _flight(airplane, mass, cg, power, motors, gear, checks=checks, **options)
        result["stall"]["first_section_validated"] = not (
            checks == {"R11"} and mass == config.max_mass_kg and tuple(cg) == (0., 0., 0.)
        )
        return result

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", reference_unvalidated)
    result = run_study(config)
    assert result.flights["loaded"]["stall"]["first_section_validated"]
    assert result.payload["status"] == "cannot assess"
    for key in ("R7", "R10"):
        assert result.requirements[key]["status"] == "cannot assess"
        row = result.flights["loaded"]["requirements"][key]
        assert "AVL reference" in row["reason"]
        assert row["conditional_evidence"]["status"] == "passes"
    assert result.requirements["R9"]["status"] == "passes across the range"



@pytest.mark.parametrize("edge_status", ["fails", "cannot assess"])
def test_p1_summary_includes_scan_issues_that_only_appear_at_mass_edge(monkeypatch, edge_status):
    def edge_gap(airplane, mass, cg, power, motors, gear, *, checks, **options):
        result = _flight(airplane, mass, cg, power, motors, gear, checks=checks, **options)
        if "R5" in checks:
            r5 = result["requirements"]["R5"]
            r5.update(status="passes", margin=1.)
            if cg[2] == pytest.approx(-.21) and 1.15 < mass < 1.25:
                r5.update(status=edge_status, margin=-.01 if edge_status == "fails" else None,
                          reason="Fixture edge gap")
        return result

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", edge_gap)
    payload = run_study(_config()).payload
    assert not payload["levels"]["expected"]["non_monotonic_scan"]
    assert payload["levels"]["expected"]["unassessed_sample"] is None
    assert payload["non_monotonic_scan"] == (edge_status == "fails")
    issue, = payload["scan_issues"]
    assert issue["variation"]["input"] == "frame mass"
    assert issue["variation"]["level"] == "high"
    if edge_status == "fails":
        assert issue["non_monotonic_scan"]
        assert issue["failing_interval"]["lower_payload_kg"] == pytest.approx(.05, abs=.001)
        assert issue["failing_must"] == "R5"
    else:
        assert issue["unassessed_sample"]["payload_kg"] == pytest.approx(.5 / 6)
        assert issue["unassessed_sample"]["reason"] == "R5 Fixture edge gap"



@pytest.mark.parametrize("error_source", ["trim", "errors"])
def test_reliability_limited_approach_leaves_yaw_unresolved_and_assesses_roll(monkeypatch, error_source):
    reason = "Aircraft CL 0.900 exceeds the lifting-line reliability limit of 0.85"

    def high_cl(*args, **kwargs):
        flight = _flight(*args, **kwargs)
        if error_source == "trim":
            flight["trims"]["slow"]["ll_reliability_issue"] = reason
        else:
            flight["trims"].pop("slow")
            flight["errors"] = {"slow": reason}
        return flight

    class RollOnlyControls(_Controls):
        def evaluate(self, *, include_yaw, pitch_trim_deg, **kwargs):
            assert not include_yaw
            assert pitch_trim_deg is None
            return super().evaluate(include_yaw=include_yaw, **kwargs)

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", high_cl)
    result = run_study(replace(_config(), controls=lambda _: RollOnlyControls()))
    loaded = result.flights["loaded"]["requirements"]
    assert loaded["R7"]["status"] == "passes"
    assert loaded["R10"]["status"] == "cannot assess"
    assert reason in loaded["R10"]["reason"]



def test_gear_tip_back_angle_can_govern_r3_with_passing_roll(monkeypatch):
    monkeypatch.setattr(mvp_study, "evaluate_flight_case", _flight)
    config = _config()
    gear = replace(config.inputs.gear, pivot_xyz_m=(.11, 0., -.3),
                   main_left_xyz_m=(.11, -.1, -.3), main_right_xyz_m=(.11, .1, -.3))
    result = run_study(replace(config, inputs=replace(config.inputs, gear=gear)))
    assert result.payload["status"] == "no passing sample"
    assert result.payload["failing_must"] == "R3"

    flight = result.flights["empty"]
    support = flight["ground_support"]
    runway = flight["requirements"]["R3"]
    assert flight["runway_roll"]["status"] == "passes"
    assert 0. < support["stability_angle_deg"] < support["required_angle_deg"]
    assert runway["status"] == "fails"
    assert runway["units"] == "deg"
    assert runway["fractional_margin"] == pytest.approx(support["angle_margin_deg"] / config.gear_stability_min_deg)



@pytest.mark.parametrize("missing_cg", [False, True])
def test_payload_summary_exposes_extreme_that_cannot_start_scan(monkeypatch, missing_cg):
    def flight(airplane, mass, cg, power, motors, gear, *, checks, **options):
        result = _flight(airplane, mass, cg, power, motors, gear, checks=checks, **options)
        if "R5" in checks:
            result["requirements"]["R5"].update(status="passes", margin=1.)
            if not missing_cg and mass == pytest.approx(1.1) and cg[2] == pytest.approx(-.21):
                result["requirements"]["R5"].update(status="cannot assess", margin=None, reason="Fixture trim gap")
        return result

    def mass(case, payload, level, component):
        row = _mass(case, payload, level, component)
        if missing_cg and level == "high":
            return replace(row, cg_xyz_m=None, missing=("Fixture CG",))
        return row

    monkeypatch.setattr(mvp_study, "evaluate_flight_case", flight)
    payload = run_study(replace(_config(), mass=mass)).payload
    assert payload["status"] == "cannot assess"
    assert payload["expected_lb"] == pytest.approx(.6 / KG_PER_LB)
    assert payload["low_lb"] is payload["high_lb"] is None
    issue, = payload["scan_issues"]
    assert issue["variation"]["input"] == "frame mass"
    assert issue["variation"]["level"] == "high"
    if missing_cg:
        assert issue["unassessed_sample"] is None
        assert issue["blocking_reason"] == "Missing mass or CG (Fixture CG)"
    else:
        assert issue["unassessed_sample"] == {
            "case": "empty", "payload_kg": 0., "reason": "R5 Fixture trim gap",
        }
