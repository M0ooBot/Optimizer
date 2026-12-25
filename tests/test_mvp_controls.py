from pathlib import Path
import shutil
import sys

import aerosandbox as asb
import numpy as np
import pytest

from planeopt import mvp_controls
from planeopt.cli import load_aircraft
from planeopt.mvp_controls import ControlEvaluator, _ExactControlAVL, vertical_tail_volume
from planeopt.mvp_inputs import ControlTravel


FIXTURE = Path(__file__).resolve().parents[1] / "aircraft" / "vtail_sample"
CG = (0.445, 0.0, 0.003)
LIMITS = dict(helix_min=.07, sideslip_deg=10., Vv_min=.030)
STATE = dict(speed_mps=9.1, target_cl=0.65, cg_xyz_m=CG, pitch_trim_deg=-4.75)


@pytest.fixture
def plane():
    aircraft, _ = load_aircraft(FIXTURE)
    plane = aircraft.geometry()
    plane.c_ref = plane.wings[0].mean_aerodynamic_chord()
    # Installed aileron spans two controlled intervals and reaches the tip.
    for section in plane.wings[0].xsecs[2:4]:
        section.control_surfaces = [
            asb.ControlSurface(name="aileron", hinge_point=0.75, symmetric=False)
        ]
    return plane


def travel(aileron_limit=20.0, tail_limit=20.0):
    limits = {"aileron": aileron_limit, "ruddervator": tail_limit}
    return {
        identifier: ControlTravel(identifier, "trailing_edge_down", -limit, limit, "test fixture")
        for kind, limit in limits.items()
        for side in ("right", "left")
        for identifier in (f"{kind}_{side}",)
    }


@pytest.mark.parametrize("right_gain", [20, 0])
def test_export_marks_section_boundaries_once_with_physical_gains(plane, right_gain):
    wing = plane.wings[0]
    # Set a straight hinge in absolute x; leave one inactive interval beyond
    # the explicitly sampled outboard boundary.
    wing.xsecs[3].control_surfaces = []
    for section in wing.xsecs[1:3]:
        fraction = (0.54 - section.xyz_le[0]) / section.chord
        section.control_surfaces = [
            asb.ControlSurface(name="aileron", hinge_point=fraction, symmetric=False)
        ]
    avl = _ExactControlAVL(
        airplane=plane,
        gains={"aileron_right": right_gain, "aileron_left": -15, "ruddervator_right": -8,
               "ruddervator_left": 8},
        op_point=asb.OperatingPoint(velocity=9.1),
    )
    output = avl.write_avl()
    surfaces = [surface.split("\nSECTION\n") for surface in output.split("\nSURFACE\n")[1:]]
    assert len(surfaces) == 4
    for surface in surfaces[:2]:
        assert "\nCOMPONENT\n1\n" in surface[0]
        assert "YDUPLICATE" not in surface[0]
    sections = []
    for surface in surfaces:
        sections.append([
            [line.split() for line in section.splitlines() if line.startswith("all_deflections ")]
            for section in surface[1:]
        ])
    wing_right, wing_left, tail_right, tail_left = sections
    for cards, surface, expected_gain in zip(
        (wing_right, wing_left), avl.airplane.wings[:2], (right_gain, -15), strict=True,
    ):
        assert [len(at_station) for at_station in cards] == [0, 1, 1, 1, 0]
        for at_station, xsec in zip(cards[1:4], surface.xsecs[1:4], strict=True):
            _, gain, fraction, _, _, _, duplicate = at_station[0]
            assert float(gain) == expected_gain
            assert float(duplicate) == 1
            assert xsec.xyz_le[0] + float(fraction) * xsec.chord == pytest.approx(0.54)
    assert all(float(card[0][1]) == -8 for card in tail_right)
    assert all(float(card[0][1]) == 8 for card in tail_left)
    for right, left in ((0, 1), (2, 3)):
        assert avl.airplane.wings[right].xsecs[0].xyz_le[1] == 0
        assert avl.airplane.wings[right].xsecs[-1].xyz_le[1] > 0
        assert avl.airplane.wings[left].xsecs[0].xyz_le[1] < 0
        assert avl.airplane.wings[left].xsecs[-1].xyz_le[1] == 0
    assert not plane.wings[0].xsecs[3].control_surfaces


def test_effective_tail_volume_uses_true_area_and_current_cg(plane):
    result = vertical_tail_volume(plane, CG, LIMITS["Vv_min"])
    tail = plane.wings[1]
    effective_area = tail.area() * np.sin(np.radians(38)) ** 2
    assert result["effective_vertical_area_m2"] == pytest.approx(effective_area)
    expected = effective_area * (tail.aerodynamic_center()[0] - CG[0]) / (plane.s_ref * plane.b_ref)
    assert result["effective_vertical_tail_volume"] == pytest.approx(expected)
    assert result["status"] == "pass"
    assert vertical_tail_volume(plane, (CG[0] + 0.2, *CG[1:]), LIMITS["Vv_min"])["status"] == "fail"


def test_kinked_tail_volume_weights_each_interval_area_cant_and_arm(plane):
    tail = plane.wings[1]
    airfoil = tail.xsecs[0].airfoil
    tail.xsecs = [
        asb.WingXSec(xyz_le=xyz, chord=0.30, airfoil=airfoil)
        for xyz in [(0.8, 0, 0.03), (0.9, 0.24, 0.10), (1.0, 0.54, 0.50)]
    ]
    # The intervals span 0.25 m and 0.50 m with distinct rises. Constant chord
    # puts the sectional quarter-chord at each midpoint.
    areas = [2 * 0.30 * length for length in (0.25, 0.50)]
    projected_areas = [areas[0] * (0.07 / 0.25) ** 2, areas[1] * (0.40 / 0.50) ** 2]
    arms = [0.85 + 0.075 - CG[0], 0.95 + 0.075 - CG[0]]
    expected = (projected_areas[0] * arms[0] + projected_areas[1] * arms[1]) / (plane.s_ref * plane.b_ref)
    result = vertical_tail_volume(plane, CG, LIMITS["Vv_min"])
    assert result["true_tail_area_m2"] == pytest.approx(sum(areas))
    assert result["effective_vertical_area_m2"] == pytest.approx(sum(projected_areas))
    assert result["sectional_quarter_mac_arms_m"] == pytest.approx(arms)
    assert result["effective_vertical_tail_volume"] == pytest.approx(expected)


def test_inverted_tail_has_explicit_yaw_verdict(plane):
    tail = plane.wings[1]
    for section in tail.xsecs:
        section.xyz_le[2] *= -1
    result = ControlEvaluator(plane, travel(), **LIMITS, avl_command=sys.executable).evaluate(
        **STATE, include_roll=False,
    )
    assert result["R9"]["status"] == "pass"
    assert result["R10"]["status"] == "cannot_assess"
    assert "Inverted V-tail" in result["R10"]["detail"]


def test_missing_avl_has_explicit_verdict_but_still_checks_tail_geometry(plane, tmp_path):
    result = ControlEvaluator(plane, travel(), **LIMITS, avl_command=str(tmp_path / "missing-avl")).evaluate(**STATE)
    assert result["R7"]["status"] == "cannot_assess"
    assert result["R10"]["status"] == "cannot_assess"
    assert "executable" in result["R10"]["detail"]
    assert result["R9"]["status"] == "pass"


def test_each_avl_run_may_take_a_minute_on_an_overloaded_machine(plane, monkeypatch):
    limits = []

    def run_avl(executable, directory, keystrokes, timeout):
        limits.append(timeout)
        raise ValueError("stand-in")

    monkeypatch.setattr(mvp_controls, "run_avl", run_avl)
    ControlEvaluator(plane, travel(), **LIMITS, avl_command=sys.executable).evaluate(**STATE)
    assert set(limits) == {60}


def test_real_avl_checks_both_directions_and_reuses_with_new_pitch(plane):
    executable = shutil.which("avl") or shutil.which(str(Path.home() / ".local/bin/avl"))
    if executable is None:
        pytest.skip("AVL executable unavailable")
    evaluator = ControlEvaluator(plane, travel(tail_limit=15), **LIMITS, avl_command=executable)
    result = evaluator.evaluate(**STATE)
    assert result["R7"]["status"] == "pass", result["R7"]
    assert result["R7"]["roll_damping"] < 0
    right, left = result["R7"]["directions"]
    assert right["helix"] == pytest.approx(-0.2, abs=0.02)
    assert left["helix"] == pytest.approx(-right["helix"], abs=1e-4)
    assert left["full_deflection_Cl"] == pytest.approx(-right["full_deflection_Cl"], abs=2e-5)
    assert max(abs(x["roll_residual"]) for x in (right, left)) <= 5e-5
    assert result["R10"]["status"] == "fail", result["R10"]
    assert result["R10"]["expected_margin"] > 0 > result["R10"]["worst_margin"]
    yaw = result["R10"]["yaw_cases"]
    assert [sample["beta_deg"] for sample in yaw] == [-10, 10]
    assert [sample["right_yaw_deg"] for sample in yaw] == pytest.approx([7.8, -7.8], abs=0.5)
    assert max(abs(sample["yaw_residual"]) for sample in yaw) <= 5e-5
    assert all(s["matched_cl"] == pytest.approx(0.65) for s in (*yaw, right, left))

    # Individual pitch and yaw commands fit the workbook travel. Moving the
    # CG only slightly and applying the new pitch trim makes their sum fail.
    shifted = (CG[0], 0.0, CG[2] + plane.c_ref * 0.005)
    second = evaluator.evaluate(**(STATE | dict(
        speed_mps=8.7, cg_xyz_m=shifted, pitch_trim_deg=-9, case="aft CG approach",
    )))
    assert second["R7"]["provenance"]["reused"]
    r10 = second["R10"]
    assert r10["provenance"]["reused"]
    assert r10["provenance"]["solved_cg_xyz_m"] == list(CG)
    assert r10["provenance"]["requested_cg_xyz_m"] == list(shifted)
    assert r10["expected_margin"] < 0
    assert all(row["yaw_only_residual_deg"] > 0 for row in r10["surfaces"])
    assert "ruddervator_" in r10["detail"]
    assert "aft CG approach" in r10["detail"]
    assert "beyond travel" in r10["detail"]
    assert "combined pitch and yaw" in r10["detail"]

    farther = (CG[0] + plane.c_ref * 0.02, *CG[1:])
    third = evaluator.evaluate(**(STATE | dict(cg_xyz_m=farther)), include_roll=False)
    assert not third["R10"]["provenance"]["reused"]
    assert "CG moved" in third["R10"]["provenance"]["reason"]
    assert third["R10"]["provenance"]["solved_cg_xyz_m"] == list(farther)


@pytest.mark.parametrize(("claf", "helix"), [("1", .143), ("thickness", .149)])
def test_real_avl_balances_asymmetric_aileron_travel(plane, claf, helix):
    executable = shutil.which("avl") or shutil.which(str(Path.home() / ".local/bin/avl"))
    if executable is None:
        pytest.skip("AVL executable unavailable for asymmetric aileron regression")
    limits = travel()
    for key in ("aileron_right", "aileron_left"):
        limits[key] = ControlTravel(key, "trailing_edge_down", -20, 10, "test fixture")
    result = ControlEvaluator(plane, limits, **LIMITS, avl_command=executable, claf=claf).evaluate(
        **STATE, include_yaw=False,
    )["R7"]
    assert result["status"] == "pass", result
    right, left = result["directions"]
    assert right["direction"] == "right_down"
    assert right["deflection_deg"] == {"aileron_right": 10, "aileron_left": -20}
    assert left["direction"] == "left_down"
    assert left["deflection_deg"] == {"aileron_right": -20, "aileron_left": 10}
    assert right["helix"] == pytest.approx(-helix, abs=0.002)
    assert left["helix"] == pytest.approx(-right["helix"], abs=1e-4)
    assert right["full_deflection_Cl"] < 0
    assert left["full_deflection_Cl"] == pytest.approx(-right["full_deflection_Cl"], abs=2e-5)
    assert max(abs(row["roll_residual"]) for row in (right, left)) <= 5e-5


@pytest.mark.parametrize("cg", [None, (0.445, None, 0.003), (0.445, 0.0), (0.445, 0.0, float("inf"))])
def test_unavailable_cg_has_explicit_verdicts(plane, cg):
    result = ControlEvaluator(plane, travel(), **LIMITS).evaluate(**(STATE | dict(cg_xyz_m=cg)))
    assert set(result) == {"R7", "R9", "R10"}
    assert all(v["status"] == "cannot_assess" and "candidate CG" in v["detail"]
               for v in result.values())


@pytest.mark.parametrize(
    ("right_max", "left_min", "expected_status", "worst_status", "expected_mode", "worst_mode"),
    [
        (8, -6, "fail", "fail", "yaw alone", "combined pitch and yaw"),
        (12, -8, "pass", "fail", "yaw alone", "yaw alone"),
        (12, -12, "pass", "pass", "combined pitch and yaw", "combined pitch and yaw"),
    ],
)
def test_ruddervator_zero_residual_distinguishes_yaw_from_combined_travel(
    plane, right_max, left_min, expected_status, worst_status, expected_mode, worst_mode,
):
    limits = travel(tail_limit=12)
    limits["ruddervator_right"] = ControlTravel(
        "ruddervator_right", "trailing_edge_down", -12, right_max, "test fixture",
    )
    limits["ruddervator_left"] = ControlTravel(
        "ruddervator_left", "trailing_edge_down", left_min, 12, "test fixture",
    )
    evaluator = ControlEvaluator(plane, limits, **LIMITS)
    # The combined right command reaches its limit first in iteration order.
    # In a tie an exhausted yaw-only command on the left still governs.
    yaw = [dict(beta_deg=-10, right_yaw_deg=6, left_yaw_deg=-6)]
    result = evaluator._mix(yaw, pitch=2, case="approach", provenance={})
    assert result["expected_status"] == expected_status
    assert result["status"] == result["worst_status"] == worst_status
    assert result["expected_governing"]["mode"] == expected_mode
    assert result["worst_governing"]["mode"] == worst_mode
    if result["expected_margin"] == 0 and expected_status == "fail":
        assert result["expected_governing"]["surface"] == "ruddervator_left"
    if result["worst_margin"] == 0 and worst_status == "fail":
        assert result["worst_governing"]["surface"] == "ruddervator_left"
        assert "no travel remaining" in result["detail"]
