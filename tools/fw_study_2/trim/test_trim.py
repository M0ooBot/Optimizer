import numpy as np
import pytest

from tools.fw_study_2.trim.avl import Ledger, LimitReached, aero_geometry, derivatives, transfer
from tools.fw_study_2.trim.intervals import challenges, subdivide
from tools.fw_study_2.trim.models import error_summary


def test_moment_transfer_uses_geometry_axes_once():
    coefficients = dict(CXtot=.03, CYtot=.02, CZtot=-.5, Cltot=.01, Cmtot=.02, Cntot=.03)
    force, moment = aero_geometry(coefficients, 20, .3, 1.)
    assert np.allclose(force, [-.6, .4, 10.])
    assert np.allclose(moment, [-.2, .12, -.6])
    first, second = np.array([.30, 0., 0.]), np.array([.31, .02, -.01])
    at_cg = transfer(force, moment, first, second)
    assert np.allclose(at_cg, [-.404, .214, -.616])
    assert np.allclose(transfer(force, at_cg, second, first), moment)


def test_stability_parser_uses_named_columns_after_labels():
    raw = ("blah\n 5.3 0.02 | z' force CL : CLa, CLb\n -.28 0. | y  mom. Cm : Cma, Cmb\n"
           " 0.02 -.00001 | z' force CL : CLd*\n .322 | Neutral point  Xnp\n")
    assert derivatives(raw) == dict(CLa=5.3, CLb=.02, Cma=-.28, CLd01=.02, CLd02=-.00001, Xnp=.322)


def test_near_zero_and_relative_comparisons_are_independent():
    result = error_summary({"near": .0001, "far": .8}, {"near": 0., "far": .79}, {"near": .0002, "far": .0002})
    assert result["near"]["passed"] and not result["far"]["passed"]


def test_limit_counts_admitted_attempts_only():
    ledger = Ledger(avl=179)
    ledger.charge("avl")
    with pytest.raises(LimitReached):
        ledger.charge("avl")
    assert ledger.avl == 180


def test_bounded_challenges_never_join_gaps_or_make_false_classifications():
    for result in challenges():
        assert result["false_exclusions"] == result["false_inclusions"] == 0
        assert result["splits"] <= 16
        assert not any(interval.disposition == "feasible" and interval.lo < .46 < .54 < interval.hi
                       for interval in result["intervals"] if result["name"] == "missing")


def test_sampled_failure_does_not_exclude_uncertified_interval():
    unresolved = subdivide(lambda x: -.1, [0., 1.], slope=None)
    assert unresolved["intervals"][0].disposition == "uncertified"



def test_operating_point_rejection_cannot_publish_an_equilibrium(monkeypatch):
    from types import SimpleNamespace

    from tools.fw_study_2.trim.equilibrium import NoEvidence, Trim

    trim = Trim.__new__(Trim)
    trim.ledger = Ledger()
    trim.reports = []
    trim.eval_count = 0
    trim.case = SimpleNamespace(mode="level")
    monkeypatch.setattr(trim, "ready", lambda: None)
    monkeypatch.setattr(trim, "seed", lambda: np.array([5., 4., .5]))
    monkeypatch.setattr(trim, "measure", lambda *args: (np.zeros(3), {}, None, None))
    def refuse(_):
        raise NoEvidence("Operating point rejected")
    monkeypatch.setattr(trim, "operating_evidence", refuse)
    result, _, _ = trim.run(None, "direct")
    assert result["status"] == "unresolved"
    assert result["stop_reason"] == "Operating point rejected"


def test_tighter_lipschitz_enclosure_certifies_each_analytic_region():
    for result in challenges(tighter_bound=True):
        assert result["false_exclusions"] == result["false_inclusions"] == result["missed_regions"] == 0
        assert result["splits"] <= 16
