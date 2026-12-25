"""A persistent stock AVL session must reproduce the fresh-subprocess result of every state."""

import math
import os
from pathlib import Path
import random
import re
import subprocess
import sys
from time import perf_counter, sleep

import aerosandbox as asb
import numpy as np
import psutil
import pytest

from planeopt import mvp_controls, mvp_fw_avl, mvp_fw_study
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_controls import AVL_CLAF_THICKNESS, AVL_CLAF_UNIT, ControlSolveError, _CardAVL
from planeopt.mvp_fw_avl import (
    AVL_ALPHA_LIMIT_DEG, AVL_SESSIONS_ENV, AVLValidityError, FlyingWingAVL, _AVLSession, _validity_gap,
    avl_execution, avl_session_scope,
)
from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime, InfrastructureFailure
from tests.test_mvp_fw_flight import WARM, _wing

COLD = Atmosphere.from_pressure_temperature(101325., 268.15)
CG = (.15, 0., 0.)


@pytest.fixture
def avl_path():
    executable = mvp_fw_avl.default_avl_command()
    if executable is None:
        pytest.skip("AVL executable unavailable")
    return executable


@pytest.fixture
def without_validity_limit(monkeypatch):
    """Let converged states beyond AVL's validity range through.

    These tests check that a session reproduces stock AVL itself, and the
    states far past stall are the ones that exposed earlier session faults.
    """
    monkeypatch.setattr(mvp_fw_avl, "_validity_gap", lambda result, *, cl, cm: None)


def _states(cg=CG):
    """Every kind of state production asks for, in an order that changes each setting."""
    return [
        # Stationary pitch states, as trims, W2 and the lateral checks use them.
        dict(speed=12., atmosphere=WARM, cg=cg, alpha=3., pitch=-2.),
        dict(speed=12., atmosphere=WARM, cg=cg, alpha=3.1, pitch=-2.),
        # Native trim to a lift and pitch moment target, then a stationary state.
        dict(speed=12., atmosphere=WARM, cg=cg, cl=.35, cm=0.),
        dict(speed=9., atmosphere=COLD, cg=cg, alpha=5., pitch=-4.),
        # CL-matched roll states at both helix signs, with and without a roll command.
        dict(speed=9., atmosphere=COLD, cg=cg, pitch=-4., roll=0., helix=.07, cl=.5),
        dict(speed=9., atmosphere=COLD, cg=cg, pitch=-4., roll=-6., helix=-.07, cl=.5),
        dict(speed=9., atmosphere=COLD, cg=cg, pitch=-2., roll=4.5, helix=.07, cl=.5),
        # Native trim with a nonzero moment target, then plain states again.
        dict(speed=18., atmosphere=WARM, cg=cg, cl=.15, cm=.004),
        dict(speed=18., atmosphere=WARM, cg=cg, alpha=0., pitch=0.),
        dict(speed=12., atmosphere=WARM, cg=cg, alpha=3., pitch=-2.),
    ]


def _run(avl, state):
    state = dict(state)
    return avl.run(state.pop("speed"), state.pop("atmosphere").asb(), state.pop("cg"), **state)


def _assert_identical(session, fresh):
    """Compare bit for bit. Equality alone treats a zero of either sign as the same value."""
    assert session.keys() == fresh.keys()
    for key, value in fresh.items():
        if np.ndim(value) or isinstance(value, (list, tuple)):
            actual, expected = np.asarray(session[key], dtype=float), np.asarray(value, dtype=float)
            np.testing.assert_array_equal(actual, expected, err_msg=key)
            np.testing.assert_array_equal(np.signbit(actual), np.signbit(expected), err_msg=key)
        elif isinstance(value, float) and np.isnan(value):
            assert np.isnan(session[key]), key
        else:
            assert session[key] == value, key
            assert type(session[key]) is type(value), key
            if isinstance(value, float):
                assert math.copysign(1., session[key]) == math.copysign(1., value), key


def _raw_outputs(monkeypatch):
    """Record the stability output text that every fresh or session state parses."""
    texts = []
    parse = asb.AVL.parse_unformatted_data_output

    def recorded(s, *args, **kwargs):
        texts.append(s)
        return parse(s, *args, **kwargs)

    monkeypatch.setattr(asb.AVL, "parse_unformatted_data_output", staticmethod(recorded))
    return texts


def _avl_children():
    return [child for child in psutil.Process().children(recursive=True)
            if child.is_running() and child.status() != psutil.STATUS_ZOMBIE and child.name().startswith("avl")]


def _sessions(monkeypatch):
    started = []
    original = _AVLSession.__init__

    def counted(self, *args):
        original(self, *args)
        started.append(self.process)

    monkeypatch.setattr(_AVLSession, "__init__", counted)
    return started


def _fresh_runs(monkeypatch):
    """Count states that fall back to a fresh subprocess."""
    calls = []
    original = _CardAVL.run

    def counted(self, *args, **kwargs):
        calls.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(_CardAVL, "run", counted)
    return calls


@pytest.mark.parametrize("claf, inside_cl, state, reason", [
    # The MH45 wing at 12 m/s converges far past stall for these lift targets.
    (AVL_CLAF_UNIT, 1.04, dict(cl=2.2, cm=0.), "AVL trim at alpha 54.7° is outside the model's 20° validity range"),
    # Only the thickness rule's lattice is known to converge to 90°.
    (AVL_CLAF_THICKNESS, 1.12, dict(cl=2.76, cm=0.), "AVL trim at alpha 90.0° is outside the model's 20° validity range"),
    (AVL_CLAF_UNIT, 1.04, dict(cl=1.4, pitch=-4.),
     "AVL lift-matched state at alpha 24.7° is outside the model's 20° validity range"),
])
def test_converged_state_beyond_alpha_validity_is_unresolved_in_fresh_and_session_paths(
        avl_path, monkeypatch, claf, inside_cl, state, reason):
    candidate = _wing(airfoil="mh45", washout=3.)
    beyond = dict(speed=12., atmosphere=WARM, cg=CG, **state)
    inside = dict(speed=12., atmosphere=WARM, cg=CG, cl=inside_cl, cm=0.)
    match = f"^{re.escape(reason)}$"
    with pytest.raises(AVLValidityError, match=match):
        _run(FlyingWingAVL(candidate, avl_path, claf=claf), beyond)
    fresh = _run(FlyingWingAVL(candidate, avl_path, claf=claf), inside)
    assert 19.5 < fresh["alpha"] < AVL_ALPHA_LIMIT_DEG
    fresh_runs = _fresh_runs(monkeypatch)
    runtime = EvaluationRuntime(ComputeSettings("custom", 1, False))
    avl = FlyingWingAVL(candidate, avl_path, claf=claf)
    with runtime.scope(), avl_session_scope():
        with pytest.raises(AVLValidityError, match=match):
            _run(avl, beyond)
        _assert_identical(_run(avl, inside), fresh)
    # The session solved both states; no fresh subprocess decided either.
    assert not fresh_runs


@pytest.mark.parametrize("result, cl, cm, reason", [
    ({"alpha": 10., "pitch": -182.4}, .5, 0., "AVL trim at elevon -182.4° is outside the model's ±90° validity range"),
    ({"alpha": 10., "pitch": 90.}, .5, 0., None),
    ({"alpha": 20., "pitch": -4.}, .5, None, None),
    ({"alpha": -20.06, "pitch": -4.}, .5, None,
     "AVL lift-matched state at alpha -20.1° is outside the model's 20° validity range"),
    # Prescribed angles and commands are inputs, not solved states.
    ({"alpha": 35., "pitch": 120.}, None, None, None),
    ({"alpha": 35., "pitch": 3.}, None, 0., None),
])
def test_validity_limits_only_solved_alpha_and_elevon(result, cl, cm, reason):
    assert _validity_gap(result, cl=cl, cm=cm) == reason


def test_session_states_match_fresh_subprocess_results(avl_path, monkeypatch):
    candidate = _wing(airfoil="mh45", washout=3.)
    states = _states()
    states[0].update(roll=1.5, helix=.02)
    states[1].update(roll=1.5, helix=-.02, atmosphere=COLD)
    raw = _raw_outputs(monkeypatch)
    fresh = [_run(FlyingWingAVL(candidate, avl_path), state) for state in states]
    fresh_raw = raw[:]
    raw.clear()
    started = _sessions(monkeypatch)
    initialization = []
    send = _AVLSession._send

    def record_initialization(self, keystrokes):
        if "x" in keystrokes:
            initialization.append("i" in keystrokes)
        send(self, keystrokes)

    monkeypatch.setattr(_AVLSession, "_send", record_initialization)
    runtime = EvaluationRuntime(ComputeSettings("custom", 1, False))
    avl = FlyingWingAVL(candidate, avl_path)
    with runtime.scope(), avl_session_scope():
        session = [_run(avl, state) for state in states]
        assert len(_avl_children()) == 1
    for index, (actual, expected) in enumerate(zip(session, fresh, strict=True)):
        _assert_identical(actual, expected)
        assert actual["alpha"] == expected["alpha"], index
    # Keep the pitch and roll only for the second, fully prescribed state.
    assert initialization == [True, False, *([True] * (len(fresh) - 2))]
    # AVL printed the same stability output, down to the sign of each zero.
    assert raw == fresh_raw
    # One process served every state of the lattice and CG.
    assert len(started) == 1
    assert runtime.cache_hits["avl_session_state"] == len(fresh) - 1
    assert not _avl_children()


def test_a_session_serves_one_lattice_and_moment_reference(avl_path, monkeypatch):
    candidate = _wing(airfoil="mh45", washout=3.)
    aft = (.17, 0., .004)
    order = [CG, aft, CG]
    fresh = {cg: [_run(FlyingWingAVL(candidate, avl_path), state) for state in _states(cg)[:3]] for cg in (CG, aft)}
    # The moment reference changes the pitching moment and its derivatives.
    assert fresh[CG][0]["Cm"] != fresh[aft][0]["Cm"] and fresh[CG][0]["Cmq"] != fresh[aft][0]["Cmq"]
    started = _sessions(monkeypatch)
    avl = FlyingWingAVL(candidate, avl_path)
    with avl_session_scope():
        for cg in order:
            for actual, expected in zip([_run(avl, state) for state in _states(cg)[:3]], fresh[cg], strict=True):
                _assert_identical(actual, expected)
            # A new CG starts a new session and the previous one has quit.
            assert sum(process.poll() is None for process in started) == 1
    assert len(started) == len(order)
    assert all(process.poll() is not None for process in started)

    session = _AVLSession(avl.executable, "lattice")
    try:
        with pytest.raises(RuntimeError, match="only its own lattice"):
            session.run(avl.executable, "other lattice", [], 1.)
        Path(session.directory.name, "state0.st").write_text("", encoding="utf-8")
        with pytest.raises(RuntimeError, match="must be new"):
            session.run(avl.executable, "lattice", [], 1.)
    finally:
        session.close()
    assert not Path(session.directory.name).exists()


def test_unconverged_trim_gives_the_fresh_error_and_a_fresh_session(avl_path, monkeypatch):
    candidate = _wing(airfoil="mh45", washout=3.)
    impossible = dict(speed=12., atmosphere=WARM, cg=CG, cl=4., cm=0.)
    with pytest.raises(ControlSolveError) as fresh_error:
        _run(FlyingWingAVL(candidate, avl_path), impossible)
    expected = _run(FlyingWingAVL(candidate, avl_path), _states()[2])
    started = _sessions(monkeypatch)
    fresh_runs = _fresh_runs(monkeypatch)
    avl = FlyingWingAVL(candidate, avl_path)
    with avl_session_scope():
        _run(avl, _states()[0])
        begun = perf_counter()
        with pytest.raises(ControlSolveError) as session_error:
            _run(avl, impossible)
        # The session sees AVL's missing solution at once instead of waiting
        # for its timeout, and one fresh subprocess decides the state.
        assert perf_counter() - begun < 5
        assert len(fresh_runs) == 1
        assert str(session_error.value) == str(fresh_error.value)
        # The unsolved state closed its session, so the next state starts from a fresh AVL.
        assert started[0].poll() is not None
        _assert_identical(_run(avl, _states()[2]), expected)
    assert len(started) == 2
    assert len(fresh_runs) == 1
    assert not _avl_children()


@pytest.mark.parametrize("warm, target", [
    *((dict(speed=12., atmosphere=WARM, alpha=alpha, pitch=pitch), dict(speed=12., atmosphere=WARM, cl=cl, cm=0.))
      for alpha, pitch, cl in ((10., -5., 2.76), (-5., 5., 2.76), (-20., 20., 2.70), (-20., 20., 2.75))),
    (dict(speed=9., atmosphere=WARM, cl=2.379443667437986, cm=-.01563260400667552),
     dict(speed=18., atmosphere=COLD, cl=-.2767353675421018, cm=-.02700408886828023)),
])
def test_a_trim_after_a_distant_state_iterates_from_the_fresh_start(avl_path, monkeypatch, without_validity_limit,
                                                                     warm, target):
    """Each state clears AVL's operating variables, so a trim does not start from the previous solution.

    Without that reset the first four trims found no solution after the warm
    state, although they converge from a fresh start. The last converged to
    alpha -86.5 deg and an elevon command of 8631 deg instead of the fresh
    alpha -5.4 deg and 8.4 deg. The faults were found on the thickness rule's
    lattice, so these states keep it.
    """
    candidate = _wing(airfoil="mh45", washout=3.)
    warm, target = dict(warm, cg=CG), dict(target, cg=CG)
    expected = _run(FlyingWingAVL(candidate, avl_path, claf=AVL_CLAF_THICKNESS), target)
    started = _sessions(monkeypatch)
    fresh_runs = _fresh_runs(monkeypatch)
    avl = FlyingWingAVL(candidate, avl_path, claf=AVL_CLAF_THICKNESS)
    with avl_session_scope():
        _run(avl, warm)
        _assert_identical(_run(avl, target), expected)
        # The session solved the trim itself.
        assert not fresh_runs
        assert started[0].poll() is None
    assert len(started) == 1
    assert not _avl_children()


def _random_state(rng, kind, wide=False):
    state = dict(speed=rng.choice([9., 12., 18.]), atmosphere=rng.choice([WARM, COLD]), cg=CG)
    if kind == "stationary":
        limit = 20. if wide else 12.
        return dict(state, alpha=rng.uniform(-limit, limit), pitch=rng.uniform(-20., 20.),
                    roll=rng.choice([0., rng.uniform(-15., 15.)]), helix=rng.choice([0., rng.uniform(-.1, .1)]))
    if kind == "trim":
        # A third of the lift targets lie near or beyond the edge of AVL's solvable range.
        cl = rng.uniform(2.3, 2.95) if rng.random() < 1 / 3 else rng.uniform(-.3, 2.8)
        return dict(state, cl=cl, cm=rng.choice([0., rng.uniform(-.03, .03)]))
    return dict(state, cl=rng.uniform(.05, 1.6), pitch=rng.uniform(-12., 6.), roll=rng.uniform(-15., 15.),
                helix=rng.choice([1, -1]) * rng.uniform(0., .1))


def _outcome(avl, state):
    try:
        return _run(avl, state)
    except ControlSolveError as error:
        return str(error)


def test_random_states_after_random_states_match_fresh_subprocess_results(avl_path, monkeypatch,
                                                                          without_validity_limit):
    """Whatever state comes before, a session state gives the fresh result or error.

    The seeded states span the edge of the thickness rule's solvable range, so they keep its lattice.
    """
    rng = random.Random(20261211)
    candidate = _wing(airfoil="mh45", washout=3.)
    pairs = [(_random_state(rng, rng.choice(["stationary", "stationary", "trim", "roll"]), wide=True),
              _random_state(rng, rng.choice(["stationary", "trim", "trim", "roll"]))) for _ in range(20)]
    fresh = [_outcome(FlyingWingAVL(candidate, avl_path, claf=AVL_CLAF_THICKNESS), target) for _, target in pairs]
    started = _sessions(monkeypatch)
    fresh_runs = _fresh_runs(monkeypatch)
    avl = FlyingWingAVL(candidate, avl_path, claf=AVL_CLAF_THICKNESS)
    served = []
    with avl_session_scope():
        for (warm, target), expected in zip(pairs, fresh, strict=True):
            before = len(fresh_runs)
            _outcome(avl, warm)
            sessions, after_warm = len(started), len(fresh_runs)
            actual = _outcome(avl, target)
            if isinstance(expected, str):
                assert actual == expected
                continue
            _assert_identical(actual, expected)
            if after_warm == before:
                # The warm state left its session open, and that session solved the target.
                assert (len(started), len(fresh_runs)) == (sessions, after_warm)
                served.append(target)
    # Trims and CL-matched roll states, near the lift limit too, followed distant states.
    assert len(served) >= 15
    assert sum(state.get("cm") is not None for state in served) >= 5
    assert any(state.get("cm") is not None and state["cl"] > 2.3 for state in served)
    assert any(state.get("helix") and state.get("cm") is None for state in served)
    assert not _avl_children()


def test_a_session_stays_in_step_after_an_unconverged_state(avl_path, monkeypatch):
    candidate = _wing(airfoil="mh45", washout=3.)
    impossible = dict(speed=12., atmosphere=WARM, cg=CG, cl=4., cm=0.)
    with pytest.raises(ControlSolveError) as fresh_error:
        _run(FlyingWingAVL(candidate, avl_path), impossible)
    following = [_states()[index] for index in (0, 2, 4, 0)]
    fresh = [_run(FlyingWingAVL(candidate, avl_path), state) for state in following]
    # Production closes a session after an unsolved or rejected state and lets a
    # fresh run decide. Keep it open here, until the scope ends, to show that the
    # refused output leaves no keystroke for the next state to misread.
    keep = [True]
    close = mvp_fw_avl._Sessions.close
    monkeypatch.setattr(mvp_fw_avl._Sessions, "close", lambda self: None if keep[0] else close(self))
    started = _sessions(monkeypatch)
    fresh_runs = _fresh_runs(monkeypatch)
    avl = FlyingWingAVL(candidate, avl_path)
    with avl_session_scope():
        try:
            for _ in range(2):
                with pytest.raises(ControlSolveError) as session_error:
                    _run(avl, impossible)
                assert str(session_error.value) == str(fresh_error.value)
            # Each unsolved state went to one fresh subprocess and no valid state did.
            assert len(fresh_runs) == 2
            for actual, expected in zip([_run(avl, state) for state in following], fresh, strict=True):
                _assert_identical(actual, expected)
            assert started[0].poll() is None
        finally:
            keep[0] = False
    assert len(started) == 1
    assert len(fresh_runs) == 2
    assert not _avl_children()


def _fake_avl(tmp_path, body):
    path = tmp_path / "avl"
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


@pytest.mark.parametrize("enabled", ["0", "1"])
@pytest.mark.parametrize("body, reason", [
    ("exit 3", "ended abnormally with exit code 3.*lower cpu_limit"),
    ("echo 'End of file' >&2; exit 2", "ended abnormally with exit code 2. It reported: End of file"),
    ("kill -9 $$", "ended by SIGKILL.*ran out of memory.*lower cpu_limit"),
    ("cat > /dev/null; exec sleep 60", "did not finish a state within 1 s"),
    (None, "could not run"),
])
def test_a_dead_or_silent_avl_fails_the_evaluation_without_orphans(tmp_path, monkeypatch, body, reason, enabled):
    """Such an AVL says nothing about the candidate, so no solver handler may record it as an open state."""
    if sys.platform == "win32":
        pytest.skip("The stand-in AVL is a POSIX shell script")
    executable = _fake_avl(tmp_path, body or "exit 0")
    analysis = FlyingWingAVL.analysis

    def quick(self, *args, **kwargs):
        state = analysis(self, *args, **kwargs)
        state.timeout = 1
        return state

    monkeypatch.setattr(FlyingWingAVL, "analysis", quick)
    monkeypatch.setenv(AVL_SESSIONS_ENV, enabled)
    avl = FlyingWingAVL(_wing(airfoil="naca0012"), executable)
    if body is None:
        Path(executable).unlink()
    runtime = EvaluationRuntime(ComputeSettings("custom", 1, False))
    with runtime.scope(), avl_session_scope():
        with pytest.raises(InfrastructureFailure, match=reason) as failure:
            _run(avl, _states()[0])
        assert not isinstance(failure.value, mvp_fw_study._ERRORS)
        # The evaluation stays unusable even if a handler swallows the exception.
        with pytest.raises(InfrastructureFailure, match=reason):
            runtime.check()
    assert not _avl_children()


def test_a_fresh_avl_run_gets_longer_than_a_session_state(monkeypatch):
    """An overloaded machine slows AVL many times over, which must not count as a hung AVL."""
    limits = []

    def fresh(executable, directory, keystrokes, timeout):
        limits.append(("fresh", timeout))
        raise ValueError("stand-in")

    def in_session(self, executable, lattice, keystrokes, timeout, **kwargs):
        limits.append(("session", timeout))

    for module in (mvp_controls, mvp_fw_avl):
        monkeypatch.setattr(module, "run_avl", fresh)
    monkeypatch.setattr(mvp_fw_avl._Sessions, "run", in_session)
    avl = FlyingWingAVL(_wing(airfoil="naca0012"), "avl")
    with avl_session_scope(), pytest.raises(ControlSolveError):
        _run(avl, _states()[0])
    assert limits == [("session", 45), ("fresh", 60)]


def test_an_avl_that_quits_without_output_found_no_solution(tmp_path):
    if sys.platform == "win32":
        pytest.skip("The stand-in AVL is a POSIX shell script")
    runtime = EvaluationRuntime(ComputeSettings("custom", 1, False))
    avl = FlyingWingAVL(_wing(airfoil="naca0012"), _fake_avl(tmp_path, "cat > /dev/null"))
    with runtime.scope(), pytest.raises(ControlSolveError, match="AVL found no solution for the state$"):
        _run(avl, _states()[0])
    runtime.check()


@pytest.mark.parametrize("state", [0, 2, 5, 7])
def test_fresh_run_matches_aerosandbox(avl_path, state):
    """`_CardAVL.run` replaces AeroSandbox's subprocess handling and nothing else."""
    results = []
    for run in (_CardAVL.run, asb.AVL.run):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(_CardAVL, "run", run)
            results.append(_run(FlyingWingAVL(_wing(airfoil="mh45", washout=3.), avl_path), _states()[state]))
    _assert_identical(*results)


def test_a_session_whose_avl_died_gives_the_fresh_result(avl_path, monkeypatch):
    """Writing to a dead AVL fails differently on each platform. The state still runs fresh."""
    candidate = _wing(airfoil="naca0012")
    first, second = _states()[:2]
    monkeypatch.setenv(AVL_SESSIONS_ENV, "0")
    fresh = _run(FlyingWingAVL(candidate, avl_path), second)
    monkeypatch.setenv(AVL_SESSIONS_ENV, "1")
    fresh_runs = _fresh_runs(monkeypatch)
    avl = FlyingWingAVL(candidate, avl_path)
    with avl_session_scope():
        _run(avl, first)
        session = mvp_fw_avl._SESSIONS.get().session
        session.process.kill()
        session.process.wait(timeout=10)
        _assert_identical(_run(avl, second), fresh)
        assert mvp_fw_avl._SESSIONS.get().session is None
    assert len(fresh_runs) == 1
    assert not Path(session.directory.name).exists()
    assert not _avl_children()


def test_avl_quits_when_its_worker_exits(avl_path, tmp_path):
    record = tmp_path / "avl.pid"
    script = f"""
import os
from planeopt.mvp_fw_avl import FlyingWingAVL, avl_session_scope, _SESSIONS
from tests.test_mvp_fw_flight import WARM, _wing
avl = FlyingWingAVL(_wing(airfoil="naca0012"), {avl_path!r})
with avl_session_scope():
    avl.run(12., WARM.asb(), (.15, 0., 0.), alpha=3., pitch=-2.)
    open({str(record)!r}, "w").write(str(_SESSIONS.get().session.process.pid))
    os._exit(0)
"""
    # The worker exits without cleanup, so its AVL files stay in this test's directory.
    environment = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path),
                   **{name: str(tmp_path) for name in ("TMPDIR", "TEMP", "TMP")}}
    subprocess.run([sys.executable, "-c", script], check=True, timeout=60, env=environment,
                   cwd=Path(__file__).parent.parent)
    pid = int(record.read_text())
    for _ in range(100):
        if not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
            break
        sleep(.05)
    else:
        pytest.fail("AVL kept running after its worker exited")


def test_the_switch_runs_fresh_subprocesses_and_is_recorded(avl_path, monkeypatch):
    started = _sessions(monkeypatch)
    candidate = _wing(airfoil="naca0012")
    monkeypatch.setenv(AVL_SESSIONS_ENV, "0")
    assert avl_execution() == "fresh stock AVL subprocess per state"
    with avl_session_scope():
        fresh = _run(FlyingWingAVL(candidate, avl_path), _states()[0])
    assert not started
    monkeypatch.delenv(AVL_SESSIONS_ENV)
    assert avl_execution().startswith("persistent stock AVL session")
    with avl_session_scope():
        _assert_identical(_run(FlyingWingAVL(candidate, avl_path), _states()[0]), fresh)
    assert len(started) == 1
