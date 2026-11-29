from dataclasses import replace
from pathlib import Path
import shutil

import aerosandbox as asb
import pytest

from planeopt import mvp_study
from planeopt.cli import load_aircraft
from planeopt.mvp_controls import ControlEvaluator
from planeopt.mvp_inputs import ControlTravel
from test_mvp_study import _config, _flight, _mass


def test_study_uses_real_avl_at_configured_approach_lift(monkeypatch):
    executable = shutil.which("avl") or shutil.which(str(Path.home() / ".local/bin/avl"))
    if executable is None:
        pytest.skip("Study integration requires the AVL executable")
    path = Path(__file__).resolve().parents[1] / "aircraft" / "vtail_sample"
    aircraft, _ = load_aircraft(path)
    airplane = aircraft.geometry()
    airplane.c_ref = airplane.wings[0].mean_aerodynamic_chord()
    for section in airplane.wings[0].xsecs[2:4]:
        section.control_surfaces = [
            asb.ControlSurface(name="aileron", hinge_point=.75, symmetric=False)
        ]
    travel = {
        key: ControlTravel(key, "trailing_edge_down", -20., 20., "Study integration fixture")
        for key in ("aileron_right", "aileron_left", "ruddervator_right", "ruddervator_left")
    }

    def mass(case, payload, level, component):
        return replace(_mass(case, payload, level, component), cg_xyz_m=(.445, 0., .003))

    config = _config()
    gear = replace(config.inputs.gear, pivot_xyz_m=(.6, 0., -.3),
                   main_left_xyz_m=(.6, -.1, -.3), main_right_xyz_m=(.6, .1, -.3))
    approach_ratio = 1.45
    monkeypatch.setattr(mvp_study, "evaluate_flight_case", _flight)
    result = mvp_study.run_study(replace(
        config, airplane=airplane, inputs=replace(config.inputs, gear=gear), mass=mass,
        controls=lambda atmosphere: ControlEvaluator(airplane, travel, atmosphere=atmosphere,
                                                      avl_command=executable, helix_min=.07,
                                                      sideslip_deg=10., Vv_min=.03),
        flight_options={**config.flight_options, "approach_to_stall": approach_ratio},
    ))
    roll = result.flights["loaded"]["requirements"]["R7"]
    assert roll["status"] == "passes"
    right, left = roll["directions"]
    assert right["helix"] == pytest.approx(-left["helix"], abs=1e-4)
    assert right["matched_cl"] == pytest.approx(1. / approach_ratio**2, abs=1e-5)
    assert result.payload["status"] == "bounded"
