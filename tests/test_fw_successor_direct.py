"""Deterministic direct-solve policy tests. Stock native parity uses direct_capture.py."""

from types import SimpleNamespace

import pytest

from planeopt.fw_successor_direct import DirectEvaluator
from planeopt.fw_successor_profile import PRIMARY_WINDOW, SENSITIVITY_WINDOW
from planeopt.mvp_flight import ThrustInstallation


AIR = dict(pressure_pa=101325., temperature_k=288.15)
CONDITION = dict(cg_xyz_m=[.306, 0., .0075], mass_kg=.9, atmosphere=AIR, speed_m_s=8.,
                 climb_path_limit_deg=15.)


class InstalledPowerDouble:
    def __init__(self, maximum):
        self.maximum = maximum
        self.calls = []
        self.violations = []

    def operating_point(self, speed, atmosphere, *, required_thrust_n, **options):
        self.calls.append((speed, atmosphere.temperature_k, required_thrust_n, options))
        thrust = self.maximum if required_thrust_n is None else required_thrust_n
        return dict(thrust_n=thrust, motor_thrusts_n=[thrust], electrical_power_w=2. + 12. * thrust,
                    duty_fraction=thrust / self.maximum, violations=list(self.violations))


def make_evaluator(*, maximum=7., max_trim_states=12, window=PRIMARY_WINDOW):
    dimensions = dict(area_m2=.25, span_m=1.3, chord_m=.28)
    analysis = SimpleNamespace(xyz_ref=CONDITION["cg_xyz_m"], airplane=SimpleNamespace(wings=[]))
    prepared = SimpleNamespace(geometry={"reference_dimensions": dimensions, "installation": {"W9": "open"}},
                               avl=analysis, bindings={"solver": {"executable": "", "executable_sha256": ""}})
    power = InstalledPowerDouble(maximum)
    installation = ThrustInstallation.from_motors([((-.995, 0., .099874921777), (.50, 0., .02))])
    return DirectEvaluator(prepared, power, installation, auxiliary_power_w=2.,
                           max_trim_states=max_trim_states, profile_window=window)


def fake_states(evaluator, monkeypatch, residual, *, normal=0.):
    calls = []

    def sample(condition, mode, alpha, pitch, gamma, thrust, power):
        calls.append((mode, alpha, pitch, gamma, thrust, power))
        result = dict(status="supported", state_id=len(calls), alpha_deg=alpha, elevator_deg=pitch,
                      gamma_deg=gamma, thrust_n=thrust, normal_residual_n=normal, pitch_residual_nm=0.,
                      axial_excess_n=residual(gamma, thrust), counts={"operating_points": 1},
                      motor_forward_n=thrust, power=power, loads={"state": {"weight_n": 8.825985}})
        return result, alpha, pitch

    monkeypatch.setattr(evaluator, "_trim_state", sample)
    return calls


def test_static_zero_native_calls_and_actual_thrust_vector():
    evaluator = make_evaluator()
    state = evaluator.static(CONDITION)
    assert state["status"] == "supported"
    assert state["thrust_to_weight"] == pytest.approx(7. * .995 / (.9 * 9.80665))
    assert state["thrust_body_n"][2] < 0.
    assert state["thrust_moment_body_nm"][1] < 0.
    assert evaluator.power.calls[0][0] == 0.
    assert evaluator.counts["native_invocations"] == 0


def test_full_gap_does_not_erase_or_supply_independent_steady(monkeypatch):
    evaluator = make_evaluator()
    calls = fake_states(evaluator, monkeypatch, lambda gamma, thrust: None if thrust == 7. else thrust - 2.6)
    missing = evaluator.trim(CONDITION, "full")
    steady = evaluator.trim(CONDITION, "steady", initial=missing)
    assert missing["status"] == "unresolved"
    assert missing["axial_excess_n"] is None
    assert steady["status"] == "supported"
    assert steady["climb_rate_m_s"] == pytest.approx(2.07055236)
    assert steady["thrust_n"] == pytest.approx(2.6)
    assert all(call[3] == 15. for call in calls)
    assert evaluator.power.calls[0][2] is None
    assert sum(call[2] is None for call in evaluator.power.calls) == 1


def test_steady_followup_below_cap_and_level_shortfall(monkeypatch):
    evaluator = make_evaluator(maximum=2.)
    fake_states(evaluator, monkeypatch, lambda gamma, thrust: thrust - .5 - .14 * gamma)
    steady = evaluator.trim(CONDITION, "steady")
    assert steady["status"] == "supported"
    assert 0 < steady["gamma_deg"] < 15.
    fake_states(evaluator, monkeypatch, lambda gamma, thrust: thrust - 3.)
    level = evaluator.trim(CONDITION, "level")
    assert level["status"] == "unresolved"
    assert level["insufficient_thrust"]
    assert level["axial_excess_n"] == -1.


def test_bad_seed_and_exhausted_budget(monkeypatch):
    evaluator = make_evaluator(max_trim_states=2)
    calls = fake_states(evaluator, monkeypatch, lambda gamma, thrust: 0., normal=1.)
    monkeypatch.setattr(evaluator, "_correct_angles", lambda state: (state["alpha_deg"] + .1, 1.))
    bad = evaluator.trim(CONDITION, "level", initial={"alpha_deg": float("nan")})
    assert bad["status"] == "unresolved"
    assert not calls and not evaluator.power.calls
    exhausted = evaluator.trim(CONDITION, "level")
    assert exhausted["status"] == "unresolved"
    assert exhausted["gap"] == "Bounded direct trim allowance exhausted"
    assert len(exhausted["attempts"]) == len(calls) == 2


def test_electrical_violation_and_distinct_lookup_identity(monkeypatch):
    primary = make_evaluator()
    sensitivity = make_evaluator(window=SENSITIVITY_WINDOW)
    assert primary.mission_bindings["profile"]["sha256"] != sensitivity.mission_bindings["profile"]["sha256"]
    calls = fake_states(primary, monkeypatch, lambda gamma, thrust: 0.)
    primary.power.violations.append("motor_current_a")
    result = primary.trim(CONDITION, "full")
    assert result["status"] == "unresolved" and "power" in result["gap"]
    assert not calls
