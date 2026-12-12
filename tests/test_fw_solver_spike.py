"""Regression checks for the FW-0 investigation's elevon and load evidence."""

import runpy
import shutil
from pathlib import Path

import aerosandbox as asb
import pytest

probe = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/fw_solver_spike.py"))


def test_fw_probe_elevon_cards_span_only_the_main_wing_interval():
    airplane = probe["fixture"]()
    assert len(airplane.wings) == 1
    assert 1.075 < 2 * airplane.wings[0].xsecs[-1].xyz_le[1] < 1.125
    model = probe["ElevonAVL"](airplane=airplane, op_point=asb.OperatingPoint(velocity=12))
    sections = model.write_avl().split("SECTION\n")[1:]
    assert [section.count("CONTROL\n") for section in sections] == [0, 2, 2, 0, 0]
    for section in sections[1:3]:
        assert "pitch 1 0.78 0 0 0 1" in section
        assert "roll 1 0.78 0 0 0 -1" in section


def test_fw_probe_avl_modes_have_expected_sign_and_balance():
    executable = shutil.which("avl") or shutil.which(str(Path.home() / ".local/bin/avl"))
    if executable is None:
        pytest.skip("The FW-0 roll-balance check requires AVL")
    args = probe["fixture"](), 9.5, 0.15, probe["Atmosphere"].from_density_altitude(150), executable
    matched = probe["matched_avl"](*args)
    assert matched["Cm_per_pitch_deg"] < 0
    assert abs(matched["Cm"]) <= 1e-5
    assert matched["Cnb"] > 0
    assert matched["Clb"] < 0
    roll = probe["helix_threshold"](*args, matched["trim_deg"])
    for case in roll.values():
        negative, positive = case["directions"].values()
        assert negative["needed_roll_deg"] > 0 > positive["needed_roll_deg"]
        assert negative["needed_roll_deg"] == pytest.approx(-positive["needed_roll_deg"], abs=1e-3)
        for direction in (negative, positive):
            assert abs(direction["needed_roll_deg"]) < case["available_deg"]
            assert max(abs(direction[side]) for side in ("right_deg", "left_deg")) <= 20
            assert abs(direction["Cl_residual"]) <= 2e-5


def test_fw_probe_reports_bad_fin_mesh_and_outboard_first_stall():
    warm = probe["Atmosphere"].from_pressure_temperature(
        probe["Atmosphere"].from_density_altitude(150).pressure_pa, 293.15,
    )

    def full_point():
        probe["ll_point"](probe["fixture"](), 12, 0.153, warm, 4, probe["CORES"][0], 5, 0)
        return {}

    bad_fin = probe["attempt"](full_point)
    assert "Nonfinite" in bad_fin["error"]
    bare = probe["fixture"](None)
    stall = probe["stall"](bare, warm, 16, 0)
    assert stall["speed_ms"] < 8
    assert stall["station_fraction"] > 0.6
    assert stall["elevon_mid_ratio"] > 0.9
