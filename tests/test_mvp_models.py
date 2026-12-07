import subprocess
import sys

import aerosandbox as asb
import pytest

from planeopt import aero, fingerprint, massmodel, propulsion, solve
from planeopt.types import MissionSpec, PointMass


def test_types_import_without_loading_aerosandbox():
    subprocess.run(
        [sys.executable, "-c", "import planeopt.types, sys; assert 'aerosandbox' not in sys.modules"],
        check=True,
    )


def test_propulsion_density_override_matches_an_explicit_measured_state(sample_aircraft):
    from planeopt.atmosphere import Atmosphere, STANDARD_ATMOSPHERE

    state = Atmosphere.from_pressure_temperature(80000.0, STANDARD_ATMOSPHERE.temperature_k)
    pt = sample_aircraft.powertrain()
    derived = propulsion.solve(12.0, 2.0, pt, rho=state.rho)
    measured = propulsion.solve(12.0, 2.0, pt, atmosphere=state)
    assert derived["re_75"] == pytest.approx(measured["re_75"])
    chain = propulsion.chain(12.0, measured["rpm"] / 60.0, pt, rho=state.rho)
    assert chain["thrust_n"] == pytest.approx(measured["thrust_n"])


def test_trim_density_override_reaches_lifting_line(sample_aircraft, monkeypatch):
    received = []

    def lifting_line(airplane, V, alpha, deflection, x_cg, control_name, *, atmosphere, **kwargs):
        received.append(atmosphere.rho)
        return {"CL": alpha, "Cm": deflection, "CD": 0.1}

    monkeypatch.setattr(aero, "_run_ll", lifting_line)
    aero.trim(sample_aircraft.geometry(), 12.0, 12.0, 0.4, [], rho=1.0)
    assert received and all(rho == pytest.approx(1.0) for rho in received)


def test_run_rejects_the_unknown_pitch_name(sample_aircraft, sample_mission, monkeypatch, tmp_path):
    monkeypatch.setattr(type(sample_aircraft), "pitch_control_name", "typo")
    with pytest.raises(ValueError, match="unknown control surface 'typo'"):
        solve.run(sample_aircraft, sample_mission, runs_root=tmp_path, v_sweep=(11.0, 12.0, 1.0))


def test_density_altitude_and_pressure_temperature_agree():
    from planeopt.atmosphere import Atmosphere, STANDARD_ATMOSPHERE

    cold = Atmosphere.from_density_altitude(-304.8)
    hot = Atmosphere.from_pressure_temperature(87000, 306)
    equivalent = Atmosphere.from_pressure_temperature(cold.pressure_pa, cold.temperature_k)
    assert cold.rho > STANDARD_ATMOSPHERE.rho > hot.rho
    assert cold.temperature_k > STANDARD_ATMOSPHERE.temperature_k
    assert cold.rho == pytest.approx(equivalent.rho)
    assert cold.mu == pytest.approx(equivalent.mu)
    op_point = asb.OperatingPoint(velocity=12.0, atmosphere=hot.asb())
    assert op_point.reynolds(0.24) == pytest.approx(hot.reynolds(12.0, 0.24))


def test_propeller_reynolds_uses_the_same_air_properties():
    from planeopt.atmosphere import Atmosphere, STANDARD_ATMOSPHERE

    hot = Atmosphere.from_pressure_temperature(87000, 306)
    prop = propulsion.PropTable("apc_11x7e")
    assert prop.reynolds(0.5, 100, atmosphere=hot) / prop.reynolds(0.5, 100) == pytest.approx(
        (hot.rho / hot.mu) / (STANDARD_ATMOSPHERE.rho / STANDARD_ATMOSPHERE.mu)
    )


def test_reference_uses_mac_and_horizontal_projection(sample_aircraft):
    plane = sample_aircraft.geometry(None)
    wing = plane.wings[0]
    assert plane.c_ref == pytest.approx(wing.mean_aerodynamic_chord())
    assert plane.b_ref == pytest.approx(2 * max(abs(section.xyz_le[1]) for section in wing.xsecs))


def test_mass_totals_and_moment_reference_include_vertical_cg():
    from planeopt.reference import moment_reference

    parts = [PointMass("battery", 1.0, 0.3, z_m=0.04), PointMass("motor", 3.0, 0.1)]
    totals = massmodel.totals(parts)
    assert totals["z_cg_m"] == pytest.approx(0.01)
    assert moment_reference(totals["x_cg_m"], totals["z_cg_m"]) == pytest.approx(
        [0.15, 0.0, 0.01]
    )


@pytest.mark.parametrize("solver", ["aerosandbox", "neuralfoil", "avl"])
def test_solver_upgrade_changes_checkpoint_fingerprint(monkeypatch, solver, sample_aircraft):
    mission = MissionSpec(name="m", objective="endurance")
    before = {"aerosandbox": "4.2.10", "neuralfoil": "0.3.3", "avl": "3.40"}
    after = {**before, solver: "99.0"}
    monkeypatch.setattr(fingerprint, "solver_versions", lambda: before, raising=False)
    original = fingerprint.model_fingerprint(sample_aircraft, mission)
    monkeypatch.setattr(fingerprint, "solver_versions", lambda: after)
    assert fingerprint.model_fingerprint(sample_aircraft, mission) != original
