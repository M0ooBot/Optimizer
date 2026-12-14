"""Native AVL M1 contracts, including the optional pinned real B19 cases."""

from os import environ
from pathlib import Path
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


def test_missing_native_output_has_no_fallback(tmp_path, b19, monkeypatch):
    from subprocess import CompletedProcess

    prepared = native.prepare_native(b19, "b19")
    launched = []
    events = []

    def incomplete(command, **kwargs):
        assert events == ["dispatch"]
        launched.append(command)
        return CompletedProcess(command, 0)

    monkeypatch.setattr(native.subprocess, "run", incomplete)
    with pytest.raises(ValueError, match="omitted required outputs"):
        native.run_native(prepared, tmp_path, on_invocation=lambda: events.append("dispatch"))
    assert len(launched) == 1
    assert list(tmp_path.iterdir()) == []


