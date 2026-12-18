from math import cos, radians, sin

import pytest

from planeopt.fw_successor_direct import AXIAL_TOL_N, GRAVITY, NORMAL_TOL_N, PITCH_TOL_NM
from planeopt.fw_successor_reduction_powered import (
    LOCAL_ITERATION_LIMIT, POWER_LOOKUP_LIMIT, TOTAL_LOCAL_ITERATION_LIMIT, trim_powered,
)
from planeopt.mvp_flight import ThrustInstallation, _forward_up


class LocalEvaluator:
    installation = ThrustInstallation.from_motors([((-.8, 0., .6), (.2, 0., .05))])

    def __init__(self, drags, maximum=5.):
        self.drags = iter(drags)
        self.checks = self.power_lookups = 0
        self.maximum = maximum

    def _inputs(self, condition):
        return 10., 1., [0., 0., 0.], None

    def _power(self, condition, required=None):
        self.power_lookups += 1
        thrust = self.maximum if required is None else required
        return dict(thrust_n=thrust, motor_thrusts_n=[thrust], violations=[])

    def _capture(self, condition, alpha, pitch, *args):
        self.checks += 1
        assert self.checks <= 3
        return alpha, pitch

    def _forces(self, condition, captured, gamma, thrust, power, with_profile):
        alpha, pitch = captured
        forces, moments = self.installation.loads([thrust], [0., 0., 0.])
        forward, up = _forward_up(forces.sum(axis=0), alpha)
        lift = GRAVITY + radians(alpha - 5.) * 10. + .1*pitch
        motor_moment = moments[0][1]
        drag = next(self.drags)
        return dict(seed(drag), alpha_deg=alpha, elevator_deg=pitch, power=power, gamma_deg=gamma,
                    thrust_n=thrust, thrust_moment_body_nm=[0., motor_moment, 0.], state_id=self.checks,
                    lift_n=lift, normal_residual_n=lift + up - GRAVITY*cos(radians(gamma)),
                    pitch_residual_nm=-radians(alpha - 5.) - .3*pitch + motor_moment,
                    axial_excess_n=None if drag is None else forward - drag - GRAVITY*sin(radians(gamma)))


def seed(drag=.5):
    return dict(alpha_deg=5., elevator_deg=0., lift_n=GRAVITY, pitch_residual_nm=0.,
                thrust_moment_body_nm=[0., 0., 0.], modeled_drag_n=drag, aero_status="supported",
                counts={}, avl=dict(reference=dict(dimensions=dict(area_m2=1., chord_m=1.)),
                                    stability=dict(coefficients=dict(CLa=10., CLd01=.1, Cma=-1., Cmd01=-.3))),
                loads=dict(state=dict(q_pa=1.)))


def run(drags, mode="level", initial=.5, maximum=5., cap=15.):
    evaluator = LocalEvaluator(drags, maximum)
    row = dict(mode=mode, condition=dict(climb_path_limit_deg=cap))
    outcome = trim_powered(evaluator, row, seed(initial))
    assert len(outcome["attempts"]) == outcome["direct_evaluations"] == evaluator.checks
    accounting = outcome["powered_prediction"]
    assert accounting["power_lookups"] == evaluator.power_lookups <= POWER_LOOKUP_LIMIT
    assert accounting["local_iterations"] == sum(solve["iterations"] for solve in accounting["prediction_solves"])
    assert accounting["local_iterations"] <= TOTAL_LOCAL_ITERATION_LIMIT
    assert all(0 <= solve["iterations"] <= LOCAL_ITERATION_LIMIT for solve in accounting["prediction_solves"])
    return outcome


@pytest.mark.parametrize(("drags", "expected", "check_count"),
                         [([.5], "first-pass", 1), ([.6, .6], "corrected", 2),
                          ([.6, .7, .8], "exhausted", 3), ([None], "support-gap", 1)])
def test_powered_first_pass_correction_exhaustion_and_gap(drags, expected, check_count):
    outcome = run(drags)
    assert outcome["powered_prediction"]["outcome"] == expected
    assert len(outcome["attempts"]) == check_count
    if expected in ("first-pass", "corrected"):
        assert outcome["status"] == "supported"
        assert abs(outcome["normal_residual_n"]) <= NORMAL_TOL_N
        assert abs(outcome["pitch_residual_nm"]) <= PITCH_TOL_NM
        assert abs(outcome["axial_excess_n"]) <= AXIAL_TOL_N
        assert outcome["power"] is not None
    else:
        assert outcome["status"] == "unresolved"
        assert outcome["power"] is None
    if expected == "support-gap":
        assert outcome["aero_status"] == "unresolved"


def test_delivered_available_thrust_is_checked_before_insufficient_outcome():
    outcome = run([.5], maximum=.2)
    assert outcome["insufficient_thrust"]
    assert outcome["thrust_n"] == .2
    assert outcome["axial_excess_n"] < -AXIAL_TOL_N
    assert outcome["power"] is None
    assert outcome["available_power"]["thrust_n"] == .2


def test_full_thrust_gap_is_independent_of_steady_support():
    full = run([None], mode="full", initial=None)
    steady = run([.5, .5, .5], mode="steady", initial=None)
    assert full["axial_excess_n"] is None
    assert full["status"] == "unresolved"
    assert steady["status"] == "supported"
    assert steady["powered_prediction"]["predictions"][0]["purpose"] == "support"
    assert steady["climb_rate_m_s"] == pytest.approx(10. * sin(radians(15.)))


def test_steady_path_can_be_interior_at_full_thrust():
    outcome = run([.5], mode="steady", maximum=1.5)
    assert outcome["status"] == "supported"
    assert outcome["thrust_n"] == 1.5
    assert 0. < outcome["gamma_deg"] < 15.


def test_availability_and_each_throttled_correction_are_charged():
    accounting = run([.6, .7, .8])["powered_prediction"]
    assert accounting["power_lookups"] == accounting["power_lookup_allowance"] == 4
    assert [solve["variable"] for solve in accounting["prediction_solves"]] == ["thrust"] * 3


def test_clamped_steady_path_charges_thrust_path_and_fixed_local_solves():
    outcome = run([.5], mode="steady", maximum=.2)
    assert outcome["insufficient_thrust"]
    assert outcome["direct_evaluations"] == 1
    accounting = outcome["powered_prediction"]
    assert accounting["power_lookups"] == 1
    assert [solve["variable"] for solve in accounting["prediction_solves"]] == ["thrust", "path", "fixed"]
    assert all(solve["iterations"] > 0 for solve in accounting["prediction_solves"])
