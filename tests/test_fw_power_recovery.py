"""Check seedless powered recovery using scripted stock trim observations."""

from types import SimpleNamespace

import pytest

from planeopt import fw_successor_direct as direct
from planeopt.fw_results_adapters import _routine_propulsion_consistent
from planeopt.fw_successor_mission import _assess
from planeopt.fw_successor_reduction_powered import (
    DIRECT_CHECK_LIMIT, POWER_LOOKUP_LIMIT, trim_powered,
)
from planeopt.fw_successor_runtime_worker import describe_state
from planeopt.mvp_flight import ThrustInstallation, _forward_up
from test_fw_m4_powered_prediction import seed
from test_fw_successor_direct import CONDITION, make_evaluator


TRAVEL = {side: {"min": -20., "max": 20.} for side in ("left", "right")}
QUANTITIES = {"pitch_trim_throw": {"pitch_trim_band": 2., "trim_throw_max": 1 / 3}}
DESIGN_ROW = dict(id="design-high.launch.initial.level", phase="launch", mode="level", condition=CONDITION)
BAD_OFF = dict(mode="off", status="unresolved", aero_status="unresolved", alpha_deg=28., elevator_deg=24.,
               gap="Native solution outside attached-flow angle or combined command bounds")


def scripted_evaluator(monkeypatch, measurements):
    evaluator = make_evaluator()
    measurements = iter(measurements)
    commands = []

    def capture(condition, alpha, pitch, *args):
        assert condition is CONDITION
        commands.append((alpha, pitch))
        if abs(pitch) > 20.:
            raise ValueError("State outside attached-flow angle or combined command bounds")
        evaluator.session.operating_points += 1
        return alpha, pitch, next(measurements)

    def forces(condition, captured, gamma, thrust, power, with_profile):
        alpha, pitch, (normal, moment, drag) = captured
        return dict(status="supported", gap=None, state_id=evaluator.session.operating_points, alpha_deg=alpha,
                    elevator_deg=pitch, gamma_deg=gamma, thrust_n=thrust, normal_residual_n=normal,
                    pitch_residual_nm=moment, axial_excess_n=thrust-drag if with_profile and drag else None,
                    modeled_drag_n=drag if with_profile else None, counts={"operating_points": 1},
                    motor_forward_n=thrust, power=power, electrical_power_w=power["electrical_power_w"],
                    throttle=power["duty_fraction"])

    monkeypatch.setattr(evaluator, "_capture", capture)
    monkeypatch.setattr(evaluator, "_forces", forces)
    return evaluator, commands


def test_seedless_design_cannot_claim_w3_without_profile_moment(monkeypatch):
    evaluator, commands = scripted_evaluator(monkeypatch, [
        (-1.6, .15, .5), (.015, -.003, .5), (2.00133e-5, -7.35460e-6, None),
    ])
    correction = iter([(7.4, 19.5), (7.42256, 19.77053)])
    monkeypatch.setattr(evaluator, "_correct_angles", lambda state: next(correction))

    result = trim_powered(evaluator, DESIGN_ROW, BAD_OFF, travel=TRAVEL, recover_seedless=True)

    assert commands == [(10., 5.), (7.4, 19.5), (7.42256, 19.77053)]
    assert result["direct_evaluations"] == evaluator.counts["operating_points"] == 3
    assert [attempt["state_id"] for attempt in result["attempts"]] == [1, 2, 3]
    ledger = result["powered_prediction"]
    assert ledger["initialization"] == "bounded direct recovery"
    assert ledger["local_iterations"] == 0
    assert ledger["power_lookups"] == len(evaluator.power.calls) == 2
    assert "seed" in ledger["recovery_reason"]
    assert result["status"] == "unresolved"
    assert result["aero_status"] == "unresolved"
    assert result["gap"] == "Incomplete matched strip profile drag"
    assert result["axial_excess_n"] is None
    assert result["power"] is None
    assert result["attempted_power"]["thrust_n"] == .8
    assert result["electrical_power_w"] is None
    w3 = _assess(DESIGN_ROW, result, QUANTITIES, TRAVEL, evaluator, None)["W3"]
    assert w3["assessment"] == "unresolved"


def test_seedless_warm_retains_the_trial_and_followup_bound_gap(monkeypatch):
    evaluator, commands = scripted_evaluator(monkeypatch, [(-1.66402, .15385988012422358, .5)])
    monkeypatch.setattr(evaluator, "_correct_angles", lambda state: (8., 21.))
    row = dict(DESIGN_ROW, id="warm-high.launch.initial.level")

    result = trim_powered(evaluator, row, BAD_OFF, fallback=BAD_OFF, travel=TRAVEL, recover_seedless=True)

    assert commands == [(10., 5.), (8., 21.)]
    assert evaluator.counts["operating_points"] == 1
    assert result["direct_evaluations"] == 2
    measured, rejected = result["attempts"]
    assert measured["state_id"] == 1
    assert measured["pitch_residual_nm"] == .15385988012422358
    assert rejected["gap"] == result["gap"] == "State outside attached-flow angle or combined command bounds"
    assert "state_id" not in rejected
    assert result["aero_status"] == "unresolved"
    assert result["status"] == "unresolved"
    assert _assess(row, result, QUANTITIES, TRAVEL, evaluator, None)["W3"]["assessment"] == "unresolved"


def test_seedless_recovery_obeys_native_and_electrical_allowances(monkeypatch):
    evaluator, commands = scripted_evaluator(monkeypatch, [(0., 0., 5.)] * DIRECT_CHECK_LIMIT)
    # Distinct installed thrust targets on every call consume the whole electrical bound.
    monkeypatch.setattr(evaluator, "_projection", lambda result, cg, available: 10.)

    result = trim_powered(evaluator, DESIGN_ROW, None, travel=TRAVEL, recover_seedless=True)

    assert result["status"] == "unresolved"
    assert result["gap"] == "Bounded direct trim allowance exhausted"
    assert len(commands) == len(result["attempts"]) == result["direct_evaluations"] == DIRECT_CHECK_LIMIT
    assert result["powered_prediction"]["power_lookups"] == len(evaluator.power.calls) == POWER_LOOKUP_LIMIT
    assert result["powered_prediction"]["local_iterations"] == 0


def test_seedless_recovery_keeps_the_installed_stop_check(monkeypatch):
    evaluator, _ = scripted_evaluator(monkeypatch, [(0., 0., .8)])
    stops = {side: {"min": -4., "max": 4.} for side in TRAVEL}

    result = trim_powered(evaluator, DESIGN_ROW, None, travel=stops, recover_seedless=True)

    assert result["status"] == "unresolved"
    assert result["gap"] == "Installed signed control stop exceeded"
    assert result["aero_status"] == "supported"
    assert result["powered_prediction"]["outcome"] == "control-limit"
    assert result["signed_pitch_travel_margin_deg"] == {"left": -1., "right": -1.}
    assert result["attempted_power"]["thrust_n"] == .8
    assert result["power"] is None


def test_original_powered_route_keeps_the_seed_initialization_gap(monkeypatch):
    evaluator, commands = scripted_evaluator(monkeypatch, [])

    result = trim_powered(evaluator, DESIGN_ROW, BAD_OFF, travel=TRAVEL)

    assert commands == []
    assert result["status"] == "unresolved"
    assert result["gap"] == "Compatible mission seed with supported aerodynamic loads unavailable"
    assert result["powered_prediction"]["outcome"] == "initialization-gap"
    assert result["powered_prediction"]["power_lookups"] == len(evaluator.power.calls) == 1


@pytest.mark.parametrize(("derivatives", "reason", "iterations"), [
    ({"CLa": 0.}, "Local powered derivatives unavailable", 0),
    ({"Cma": 0., "Cmd01": 0.}, "Singular matrix", 1),
])
def test_unusable_supported_seed_keeps_prediction_work_and_recovers(monkeypatch, derivatives, reason, iterations):
    evaluator, commands = scripted_evaluator(monkeypatch, [(0., 0., .8)])
    evaluator.installation = ThrustInstallation.from_motors([([-1., 0., 0.], CONDITION["cg_xyz_m"])])
    initial = seed()
    initial["pitch_residual_nm"] = .1
    initial["avl"]["stability"]["coefficients"].update(derivatives)

    result = trim_powered(evaluator, DESIGN_ROW, initial, travel=TRAVEL, recover_seedless=True)

    ledger = result["powered_prediction"]
    assert result["status"] == "supported"
    assert commands == [(10., 5.)]
    assert ledger["recovery_reason"] == reason
    assert ledger["recovery_from"] == "mission parent"
    assert ledger["local_iterations"] == ledger["prediction_solves"][0]["iterations"] == iterations
    assert ledger["power_lookups"] == len(evaluator.power.calls) == 2
    assert [call[2] for call in evaluator.power.calls] == [None, .8]
    assert result["direct_evaluations"] == evaluator.counts["operating_points"] == 1


def test_incomplete_drag_can_seed_a_prediction_but_cannot_verify_it(monkeypatch):
    evaluator, commands = scripted_evaluator(monkeypatch, [(0., 0., None)])
    initial = seed(None)

    result = trim_powered(evaluator, DESIGN_ROW, initial, travel=TRAVEL, recover_seedless=True)

    ledger = result["powered_prediction"]
    assert ledger["initialization"] == "mission parent with incomplete drag"
    assert ledger["outcome"] == "support-gap"
    assert ledger["predictions"][0]["purpose"] == "support"
    assert "recovery_reason" not in ledger
    assert len(commands) == 1
    assert result["aero_status"] == "unresolved"
    assert result["status"] == "unresolved"


@pytest.mark.parametrize("recovery", [False, True])
def test_applied_thrust_drives_loads_and_correction_with_a_distinct_setpoint(monkeypatch, recovery):
    evaluator = make_evaluator()
    point_model = evaluator.power.operating_point
    installation = evaluator.installation
    cg = CONDITION["cg_xyz_m"]
    weight = CONDITION["mass_kg"] * direct.GRAVITY
    aero_condition = {"speed_ms": CONDITION["speed_m_s"]}
    prepared = SimpleNamespace(geometry={"condition": aero_condition})
    installation_geometry = {"motor": {
        "thrust_axis_xyz": list(installation.axes[0]), "thrust_point_xyz_m": list(installation.points[0]),
    }}
    delivered = []
    drag = 1.

    def offset_power(*args, required_thrust_n, **kwargs):
        power = point_model(*args, required_thrust_n=required_thrust_n, **kwargs)
        if required_thrust_n is not None:
            offset = .012 if not delivered else .004
            applied = required_thrust_n + offset
            power.update(thrust_n=applied, motor_thrusts_n=[applied])
            delivered.append(applied)
        return power

    def capture(condition, alpha, pitch, *args):
        evaluator.session.operating_points += 1
        forces, moments = installation.loads([delivered[-1]], cg)
        _, motor_up = _forward_up(forces[0], alpha)
        body = direct.body_to_stability(alpha).T @ [-.2, 0., motor_up-weight]
        native = SimpleNamespace(counts={}, loads={
            "state": dict(alpha_deg=alpha, pitch_deg=pitch, roll_deg=0., cg_xyz_m=cg, weight_n=weight),
            "totals": dict(force_body_n=body.tolist(), drag_n=.2, trefftz_induced_drag_n=.1, lift_n=weight-motor_up),
        })
        avl = {"moment": {"body_about_cg_nm": [0., -moments[0][1] + .002, 0.]}}
        return prepared, native, avl

    monkeypatch.setattr(evaluator.power, "operating_point", offset_power)
    monkeypatch.setattr(evaluator, "_capture", capture)
    monkeypatch.setattr(direct, "run_profile", lambda *args, **kwargs: dict(
        status="complete", force_body_n=direct.body_to_stability(10.)[0] * (.1 - drag),
        moment_body_about_cg_nm=[0., -.002, 0.]))
    if recovery:
        result = trim_powered(evaluator, DESIGN_ROW, None, recover_seedless=True, travel=TRAVEL)
    else:
        result = evaluator.trim(CONDITION, mode="level", delivered_thrust=True)

    forward_per_n, _ = _forward_up(installation.axes[0], 10.)
    second_setpoint = drag / forward_per_n
    assert result["status"] == "supported"
    assert result["pitch_residual_nm"] == pytest.approx(0.)
    assert result["modeled_drag_n"] == pytest.approx(drag)
    assert [call[2] for call in evaluator.power.calls] == pytest.approx([None, .8, second_setpoint])
    assert result["requested_thrust_n"] == pytest.approx(second_setpoint)
    assert result["thrust_n"] == pytest.approx(second_setpoint + .004)
    assert [attempt["thrust_n"] for attempt in result["attempts"]] == pytest.approx(delivered)
    assert [attempt["requested_thrust_n"] for attempt in result["attempts"]] == pytest.approx([.8, second_setpoint])
    forces, moments = installation.loads([delivered[-1]], cg)
    case = describe_state(DESIGN_ROW, dict(result, aerodynamic_input=aero_condition), installation_geometry)
    installed = case["installed_propulsion"]
    assert installed["requested_thrust_n"] == result["requested_thrust_n"]
    assert installed["thrust_n"] == result["thrust_n"]
    assert installed["thrust_body_n"] == pytest.approx(forces[0] * [-1, 1, -1])
    assert installed["thrust_moment_body_nm"] == pytest.approx(moments[0] * [-1, 1, -1])
    assert installed["thrust_point_geometry_m"] == installation_geometry["motor"]["thrust_point_xyz_m"]
    assert _routine_propulsion_consistent(case, {"power_mode": "level"}, aero_condition)
