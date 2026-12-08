from pathlib import Path

import numpy as np
import pytest
import yaml

from planeopt.atmosphere import STANDARD_ATMOSPHERE
from planeopt.mvp_flight import ThrustInstallation
from planeopt.mvp_inputs import Range, evaluate_mass, read_workbook
from planeopt.mvp_power import InstalledPower, catalog_parts


ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "designs/flying-wing-1"


def test_flying_wing_pack_cases_and_distributed_inertias():
    intent = yaml.safe_load((DESIGN / "intent.yaml").read_text(encoding="utf-8"))
    inputs = read_workbook(DESIGN / "workbook.xlsx", intent)
    assert inputs.gear is None and inputs.pod is None
    assert inputs.motor_ids == ("motor",)
    assert set(inputs.control_travel) == {"elevon_left", "elevon_right"}
    entries = catalog_parts(ROOT / "data/catalog")
    catalog_mass = {
        key: Range(*(part["mass_kg"][level] for level in ("low", "expected", "high")))
        for key, part in entries.items()
    }
    surfaces = {
        key: [(0.03, (0.17, -0.25, 0.0)), (0.03, (0.17, 0.25, 0.0))]
        for key in ("outer_panel", "centre_section", "fin", "elevon")
    }
    spars = {"wing_spar": [(0.45, (0.20, -0.25, 0.0)), (0.45, (0.20, 0.25, 0.0))]}
    forward, aft = [
        evaluate_mass(inputs, key, catalog_masses_kg=catalog_mass,
                      surface_mass_elements=surfaces, spar_mass_elements=spars)
        for key in ("pack_forward", "pack_aft")
    ]
    assert not forward.missing and not aft.missing
    assert forward.mass_kg == aft.mass_kg
    assert (aft.cg_xyz_m[0] - forward.cg_xyz_m[0]) * forward.mass_kg == pytest.approx(
        catalog_mass["tattu-funfly-1300"].expected * .045
    )
    mass = {part.component_id: part.mass_kg for part in forward.components}
    y_squared = sum(mass[key] * .25**2 for key in (*surfaces, *spars))
    y_squared += (mass["servo_elevon_left"] + mass["servo_elevon_right"]) * .052**2
    z_squared = sum(part.mass_kg * ((part.station_xyz_m or (0, 0, 0))[2] - forward.cg_xyz_m[2])**2
                    for part in forward.components)
    assert forward.inertia_kg_m2[0][0] == pytest.approx(y_squared + z_squared)
    assert np.min(np.linalg.eigvalsh(forward.inertia_kg_m2)) > 0
    assert aft.inertia_kg_m2[2][2] != forward.inertia_kg_m2[2][2]


def test_pusher_thrust_point_height_changes_pitch_moment_by_thrust_times_height():
    thrust = 8.5
    cg = (0.12, 0.0, 0.0)
    low = ThrustInstallation.from_motors([((-1, 0, 0), (0.40, 0, 0.01))])
    high = ThrustInstallation.from_motors([((-1, 0, 0), (0.40, 0, 0.06))])
    force, raised_moment = high.loads([thrust], cg)
    _, original_moment = low.loads(thrust, cg)
    assert force[0] == pytest.approx((-thrust, 0, 0))
    assert (raised_moment - original_moment)[0, 1] == pytest.approx(-thrust * 0.05, rel=.02)


def test_single_pusher_catalog_requires_approval_and_runs_as_proxy():
    entries = catalog_parts(ROOT / "data/catalog")
    channels = [("cobra-2808-30", "aero-naut-camcarbon-8x4-folding", "skywalker-20-mini")]
    with pytest.raises(ValueError, match="Designer approval pending"):
        InstalledPower.from_catalog(entries, channels, "tattu-funfly-1300", usable_energy_multiplier=.8)
    power = InstalledPower.from_catalog(entries, channels, "tattu-funfly-1300",
                                        usable_energy_multiplier=.8, allow_proposed=True)
    point = power.operating_point(0, STANDARD_ATMOSPHERE, auxiliary_power_w=2)
    assert point["motor_thrusts_n"] == [point["thrust_n"]]
    assert point["propeller_calibration"] == "uncalibrated"
    assert point["rpm"] <= 16000
