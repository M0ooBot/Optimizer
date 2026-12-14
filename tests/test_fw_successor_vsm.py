import json
from types import SimpleNamespace

import numpy as np
import pytest

from planeopt.fw_successor_native import NativeCutoff
from planeopt.fw_successor_vsm import ANGLE_RAD, ANGLES_DEG, REFRESH_LIMIT, _NativeSweep, _track
from planeopt.fw_successor_vsm_work import ACTIVE_VSM_WORK, VSMBudgetExhausted, VSMDispatch
from planeopt.fw_successor_vsm_events import qualify_events, section_peak


def state(index, cl, *, supported=True, margins=(2., 3.), history="primary"):
    return dict(id=f"{history}:{index}", history=history, continuation_parent=f"{history}:{index - 1}",
                alpha_deg=2. * index, speed_ms=8., cl=cl, lift_n=10 * cl, lift_to_weight=cl,
                operating_supported=supported, strips=[
                    dict(strip_id=i, y_m=.1 + i, alpha_section_deg=10. - margin if margin is not None else 4.,
                         peak={"alpha_deg": 10.} if margin is not None else None, angle_margin_deg=margin)
                    for i, margin in enumerate(margins)
                ])


def test_independent_local_and_wing_bounding_samples():
    rows = [state(0, .1), state(1, .2, margins=(0., 1.)), state(2, .18, margins=(-1., -1.))]
    result = qualify_events(rows)
    assert result["local"]["angle_bracket_deg"] == [0., 2.]
    assert result["local"]["earliest_whole_wing_supported"]
    assert result["local"]["crossings"][0]["strip_id"] == 0
    assert result["wing"]["angle_bracket_deg"] == [0., 4.]
    assert result["wing"]["sources"][1]["lift_n"] == 2.
    json.dumps(result, allow_nan=False)


def test_local_rival_gap_keeps_whole_wing_open_but_wing_peak_independent():
    rows = [state(0, .1, margins=(2., None)), state(1, .2, margins=(-1., 2.)), state(2, .18)]
    result = qualify_events(rows)
    assert result["local"]["status"] == "local_crossing_only"
    assert result["local"]["angle_bracket_deg"] == [0., 2.]
    assert not result["local"]["earliest_whole_wing_supported"]
    assert result["wing"]["status"] == "bracketed"


@pytest.mark.parametrize("rows,reason", [
    ([state(0, .1), state(1, .2)], "sweep_endpoint"),
    ([state(0, .1), state(1, .2), state(2, .17, supported=False)], "missing_or_incompatible_flank"),
    ([state(0, .1), state(1, .2), state(2, .17, history="fresh")], "missing_or_incompatible_flank"),
    ([state(0, .1), state(1, .2), state(2, .2)], "rise_or_fall_unresolved"),
])
def test_wing_peak_refuses_endpoint_gap_history_and_tie(rows, reason):
    event = qualify_events(rows)["wing"]
    assert event["status"] == "unresolved"
    assert event["reason"] == reason
    assert "angle_bracket_deg" not in event


def test_earlier_history_gap_blocks_first_local_claim():
    rows = [state(0, .1), state(1, .2, supported=False), state(2, .18), state(3, .16, margins=(0., 1.))]
    event = qualify_events(rows)["local"]
    assert event == dict(status="unresolved", reason="unsupported_state", earlier_rival_gap=False)


def test_actual_section_peak_requires_finite_and_confident_flanks_and_connected_support():
    grid = np.arange(21) * .05
    cl = 2 - (grid - .5)**2
    confidence = np.ones(len(grid))
    peak, reason = section_peak(cl, confidence, grid, .125)
    assert reason == "supported"
    assert peak["alpha_deg"] == .5
    confidence[9] = .3
    assert section_peak(cl, confidence, grid, .25) == (None, "confidence_gap_to_peak")
    assert section_peak(grid, confidence, grid, .25) == (None, "lookup_endpoint")
    cl[9] = np.nan
    assert section_peak(cl, confidence, grid, .25) == (None, "missing_fine_flank")


def test_numerical_gap_retained_and_next_state_starts_from_zero():
    class Solver:
        cutoff = None
        wing = SimpleNamespace(speed=8.)

        def evaluate(self, row, seed):
            if row["alpha_deg"] == 2.:
                raise ArithmeticError("Injected")
            row.update(numerical_status="converged", operating_supported=True, strips=[])
            return object()

    first, failure, restart = _track(Solver(), ANGLES_DEG[:3], history="controlled")
    assert first["initialization"] == restart["initialization"] == "zero_gamma"
    assert failure["continuation_parent"] == first["id"]
    assert failure["failure_reason"] == "solver_numerical_error"
    assert restart["continuation_parent"] is None


def test_expired_cutoff_makes_no_invocation():
    solver = SimpleNamespace(cutoff=0.)
    with pytest.raises(NativeCutoff):
        _track(solver, ANGLES_DEG, history="controlled")


def _controlled_refresh_sweep(fail_calls=()):
    sweep = object.__new__(_NativeSweep)
    sweep.cutoff = None
    sweep.wing = SimpleNamespace(speed=8., rho=1., mu=1e-5)
    sweep.body = SimpleNamespace(panels=[SimpleNamespace()])
    sweep.y = np.array([.2])
    sweep.chord = np.array([.3])
    sweep.tangent = np.array([[0., 1., 0.]])
    table_re = []
    calls = []

    def lookup(re):
        table_re.append(float(re[0]))
        return np.zeros((1, len(ANGLE_RAD), 3))

    def solve(body, gamma_distribution):
        calls.append(gamma_distribution)
        if len(calls) in fail_calls:
            raise np.linalg.LinAlgError("transient native numerical failure")
        return dict(gamma_distribution=np.array([1.]), gamma_converged=True)

    def compute(gamma):
        return np.zeros(1), np.array([8. + len(table_re)]), np.ones(1)

    def evidence(row, result, drag, lift, effective, next_re, cl, gamma, used_re, *flags):
        row.update(numerical_status="reynolds_not_converged", next_re=float(next_re[0]), table_re=float(used_re[0]))

    sweep.solver = SimpleNamespace(compute_aerodynamic_quantities=compute, gamma_loop=lambda: None, solve=solve)
    sweep._lookup, sweep._evidence = lookup, evidence
    return sweep, table_re, calls


def test_exhausted_reynolds_refresh_reports_the_table_actually_solved():
    sweep, table_re, calls = _controlled_refresh_sweep()
    row = dict(alpha_deg=0.)
    assert sweep.evaluate(row, None) is None
    assert len(calls) == len(table_re) == REFRESH_LIMIT
    assert row["table_re"] == table_re[-1]
    assert row["next_re"] > row["table_re"]


@pytest.mark.parametrize("failure_at, expected_retries", [(1, 1), (8, 0)])
def test_retry_and_reynolds_refresh_share_per_angle_native_cap(failure_at, expected_retries):
    sweep, tables, calls = _controlled_refresh_sweep((failure_at,))
    dispatch = VSMDispatch(ACTIVE_VSM_WORK)
    row, = _track(sweep, ANGLES_DEG[:1], history="guarded", dispatch=dispatch)
    assert len(calls) == row["native_work"]["native_calls"] == REFRESH_LIMIT
    assert len(tables) == REFRESH_LIMIT - expected_retries
    assert row["native_work"]["retries"] == dispatch.retries == expected_retries
    assert row["native_work"]["reynolds_updates"] == len(tables) - 1
    assert row["numerical_status"] == ("reynolds_not_converged" if expected_retries
                                       else "solver_numerical_error")
    with pytest.raises(VSMBudgetExhausted):
        dispatch.invoke()
    assert len(calls) == REFRESH_LIMIT


def test_request_exhaustion_refuses_thirteenth_angles_extra_work():
    sweep, _, calls = _controlled_refresh_sweep()
    dispatch = VSMDispatch(ACTIVE_VSM_WORK)
    base = _track(sweep, ANGLES_DEG, history="base", dispatch=dispatch)
    refined = _track(sweep, (1., 3., 5., 7.), history="refined", dispatch=dispatch, refinement=True)
    assert len(base + refined) == ACTIVE_VSM_WORK.angle_limit == 13
    assert len(calls) == dispatch.native == ACTIVE_VSM_WORK.native_limit == 104
    for angles, refinement in (((9.,), True), ((18.,), False)):
        with pytest.raises(VSMBudgetExhausted):
            _track(sweep, angles, history="excess", dispatch=dispatch, refinement=refinement)
    with pytest.raises(VSMBudgetExhausted):
        dispatch.invoke(retry=True)
    assert len(calls) == 104
