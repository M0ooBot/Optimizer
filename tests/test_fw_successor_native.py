"""Native AVL M1 contracts, including the optional pinned real B19 cases."""

from os import environ
from pathlib import Path
import sys
from time import perf_counter

import aerosandbox as asb
import pytest

from planeopt import aero
from planeopt import fw_successor_native as native


@pytest.fixture(autouse=True)
def no_lifting_line(monkeypatch):
    attempted = []

    def reject(*args, **kwargs):
        attempted.append(True)
        raise AssertionError("successor attempted lifting-line work")

    monkeypatch.setattr(asb.LiftingLine, "run", reject)
    monkeypatch.setattr(asb.NonlinearLiftingLine, "run", reject)
    monkeypatch.setattr(aero, "_lifting_line_model", reject)
    yield
    assert attempted == []


def test_expired_cutoff_prevents_preparation_or_dispatch(tmp_path):
    with pytest.raises(TimeoutError, match="cutoff"):
        native.run_native(None, tmp_path, cutoff=perf_counter() - 1)
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def b19():
    if not (path := environ.get("PLANEOPT_M1_B19_DESIGN")):
        pytest.skip("Set PLANEOPT_M1_B19_DESIGN to the verified B19 export's design directory")
    return Path(path)


@pytest.mark.parametrize(("fins", "count"), [(True, 380), (False, 308)])
def test_native_b19(b19, tmp_path, fins, count):
    prepared = native.prepare_native(b19, "b19", fins=fins)
    result = native.run_native(prepared, tmp_path)
    assert list(tmp_path.iterdir()) == []
    assert result.counts["native_invocations"] == result.counts["operating_points"] == 1
    assert result.counts["lifting_line_attempts"] == result.counts["retries"] == 0
    geometry, loads = prepared.geometry, result.loads
    assert loads["solver"]["avl_version"] == "3.52"
    assert loads["condition"]["fins"] is fins
    assert loads["condition"]["speed_ms"] == 12.
    assert loads["condition"]["power_mode"] == "off"
    assert geometry["mass"]["mass_kg"] == pytest.approx(.919195773)
    assert loads["state"]["cg_xyz_m"] == geometry["mass"]["cg_xyz_m"]
    assert geometry["installation"]["W9"] == "open"
    assert geometry["installation"]["motor"]["station_xyz_m"] == pytest.approx((.3947, 0., .016))
    assert geometry["installation"]["propeller_disc"]["station_xyz_m"] == pytest.approx((.427, 0., .016))
    assert geometry["installation"]["propeller_disc"]["diameter_mm"] == 254.
    assert loads["totals"]["lift_n"] == pytest.approx(loads["state"]["weight_n"], abs=.002)
    assert loads["totals"]["trefftz_induced_drag_n"] > 0
    assert len(loads["strips"]) == count
    assert all(row["edge_start_xyz_m"] != row["edge_end_xyz_m"] for row in loads["strips"])
    closure = loads["closure"]
    for label in ("body_strip_residual_n", "wind_strip_residual_n", "axes_residual_n"):
        assert max(map(abs, closure[label])) <= closure["tolerance_n"]
    assert {"airplane.avl", "commands.txt", "cpoml.dat", "stdout.txt", "strips.txt", "body.txt", "totals.txt"} <= (
        result.artifacts.keys()
    )
    assert b"airplane.avl.af0" in result.artifacts["airplane.avl"]
    assert b"native-avl-" not in result.artifacts["airplane.avl"]

    q, weight, target = (loads["state"][name] for name in ("q_pa", "weight_n", "target_cl"))
    artifacts = result.artifacts
    corruptions = [
        (dict(stability=artifacts["stability.txt"].replace(b" Cma =", b" Bad =")), "stability derivative"),
        (dict(totals=artifacts["totals.txt"].replace(b"# Strips   =", b"# Damaged  =")), "Strips count"),
        (dict(totals=artifacts["totals.txt"].replace(b"# Surfaces =   2", b"# Surfaces =   3"),
              stability=artifacts["stability.txt"].replace(b"# Surfaces =   2", b"# Surfaces =   3")),
         "surface or strip counts disagree"),
        ({"cpoml": b"\n".join(artifacts["cpoml.dat"].splitlines()[:-2])}, "pressure elements"),
    ]
    for changes, message in corruptions:
        altered = dict(artifacts)
        for name, raw in changes.items():
            altered["cpoml.dat" if name == "cpoml" else name + ".txt"] = raw
        with pytest.raises(ValueError, match=message):
            native._loads(prepared, altered, q, weight, target)



@pytest.fixture
def prepared(tmp_path):
    from hashlib import sha256

    executable = tmp_path / "solver"
    executable.write_bytes(b"test solver")

    class Lattice:
        def write_avl(self, path):
            return "test lattice"

        def _default_keystroke_file_contents(self):
            return []

    geometry = dict(condition=dict(density_kg_m3=1.2, speed_ms=12.),
                    mass=dict(mass_kg=1.), reference_dimensions=dict(area_m2=.25))
    solver = dict(executable=str(executable), executable_sha256=sha256(executable.read_bytes()).hexdigest())
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    return native.PreparedNative(geometry, dict(solver=solver), Lattice()), work_dir


class TestProcess:
    __test__ = False

    def __init__(self, code=0):
        self.returncode = code
        self.killed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def communicate(self, *_args, **_kwargs):
        pass

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed = True

    def wait(self):
        if self.killed:
            self.returncode = native._KILL_RETURNCODE
        return self.returncode


def test_missing_native_output_has_no_fallback(prepared, monkeypatch):
    model, work_dir = prepared
    events = []

    def incomplete(_command, **_kwargs):
        assert events == ["before"]
        events.append("spawn")
        return TestProcess()

    monkeypatch.setattr(native.subprocess, "Popen", incomplete)
    with pytest.raises(ValueError, match="omitted required outputs"):
        native.run_native(model, work_dir, on_before_invocation=lambda: events.append("before"),
                          on_invocation=lambda: events.append("invocation"))
    assert events == ["before", "spawn", "invocation"]
    assert list(work_dir.iterdir()) == []


@pytest.mark.parametrize(("corruption", "message"), [
    ("empty stability", "empty required outputs"),
    ("nonempty stability", "total force axes"),
    ("missing version", "AVL version banner"),
])
def test_rejects_corrupt_or_empty_required_output(prepared, monkeypatch, corruption, message):
    model, work_dir = prepared

    def incomplete(_command, *, cwd, stdout, **_kwargs):
        for name in ("stability.txt", "totals.txt", "body.txt", "strips.txt", "cpoml.dat"):
            (cwd / name).write_text("invalid" if corruption != "empty stability" or name != "stability.txt" else "")
        if corruption != "missing version":
            stdout.write(b"Athena Vortex Lattice  Program      Version  3.52\n")
            stdout.flush()
        return TestProcess()

    monkeypatch.setattr(native.subprocess, "Popen", incomplete)
    with pytest.raises(ValueError, match=message):
        native.run_native(model, work_dir)


def test_cutoff_after_pre_spawn_callback_prevents_invocation(prepared, monkeypatch):
    model, work_dir = prepared
    now = [0.]
    invocations = []
    monkeypatch.setattr(native, "perf_counter", lambda: now[0])
    monkeypatch.setattr(native.subprocess, "Popen", lambda *a, **k: pytest.fail("spawned after cutoff"))
    with pytest.raises(native.NativeCutoff):
        native.run_native(model, work_dir, cutoff=1., on_before_invocation=lambda: now.__setitem__(0, 2.),
                          on_invocation=lambda: invocations.append(1))
    assert not invocations


def test_failed_spawn_is_not_an_invocation(prepared, monkeypatch):
    model, work_dir = prepared
    invocations = []

    def failed_spawn(*_args, **_kwargs):
        raise OSError("spawn failure")

    monkeypatch.setattr(native.subprocess, "Popen", failed_spawn)
    with pytest.raises(OSError, match="spawn failure"):
        native.run_native(model, work_dir, on_invocation=lambda: invocations.append(1))
    assert not invocations


@pytest.mark.parametrize(("returncode", "cutoff", "error"), [
    (42, 1., RuntimeError),
    (None, 1., native.NativeCutoff),
    (None, None, native.subprocess.TimeoutExpired),
    (None, 5., native.subprocess.TimeoutExpired),
])
def test_exit_and_wait_timeout_classification(prepared, monkeypatch, returncode, cutoff, error):
    model, work_dir = prepared
    now = [0.]
    invocations = []

    class TestWait(TestProcess):
        def communicate(self, _deck, *, timeout):
            assert timeout == (1. if cutoff == 1. else 3.)
            now[0] = timeout + .05
            raise native.subprocess.TimeoutExpired("AVL", timeout)

    process = TestWait(returncode)
    monkeypatch.setattr(native, "TIMEOUT_S", 3.)
    monkeypatch.setattr(native, "perf_counter", lambda: now[0])
    monkeypatch.setattr(native.subprocess, "Popen", lambda *a, **k: process)
    with pytest.raises(error) as raised:
        native.run_native(model, work_dir, cutoff=cutoff, on_invocation=lambda: invocations.append(1))
    if returncode is not None:
        assert "exited with code 42" in str(raised.value)
    else:
        assert process.returncode == native._KILL_RETURNCODE
    assert invocations == [1]
    assert list(work_dir.iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows termination status")
@pytest.mark.parametrize(("already_exited", "error", "message"), [
    (False, native.NativeCutoff, "Native cruise work cutoff expired"),
    (True, RuntimeError, "AVL exited with code 1"),
])
def test_windows_timeout_reaps_process(prepared, monkeypatch, already_exited, error, message):
    model, work_dir = prepared
    events = []

    class TimedOutProcess(TestProcess):
        def communicate(self, _deck, *, timeout):
            raise native.subprocess.TimeoutExpired("AVL", timeout)

        def kill(self):
            events.append("kill")
            if already_exited:
                self.returncode = 1

        def wait(self):
            events.append("wait")
            self.returncode = 1
            return self.returncode

    process = TimedOutProcess(None)
    monkeypatch.setattr(native.subprocess, "Popen", lambda *a, **k: process)
    with pytest.raises(error, match=message):
        native.run_native(model, work_dir, cutoff=perf_counter() + 1.)
    assert events == ["kill", "wait"]


def test_crash_between_timeout_poll_and_kill_stays_a_crash(prepared, monkeypatch):
    model, work_dir = prepared

    class CrashingAtTimeout(TestProcess):
        def communicate(self, _deck, *, timeout):
            raise native.subprocess.TimeoutExpired("AVL", timeout)

        def kill(self):
            # The process independently faults between poll() and the signal reaching it.
            self.returncode = -11

    process = CrashingAtTimeout(None)
    monkeypatch.setattr(native.subprocess, "Popen", lambda *a, **k: process)
    with pytest.raises(RuntimeError, match="AVL exited with code -11"):
        native.run_native(model, work_dir, cutoff=perf_counter() + 1.)
