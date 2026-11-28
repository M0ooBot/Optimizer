from pathlib import Path
import shutil

import aerosandbox as asb
import numpy as np
import pytest

from planeopt.cli import load_aircraft
from planeopt.mvp_controls import ControlEvaluator, _ExactControlAVL, vertical_tail_volume
from planeopt.mvp_inputs import ControlTravel


FIXTURE = Path(__file__).resolve().parents[1] / "aircraft" / "vtail_sample"
CG = (0.445, 0.0, 0.003)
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


def test_export_marks_section_boundaries_once_with_physical_gains(plane):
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
        gains={"aileron_right": 20, "aileron_left": -15, "ruddervator_right": -8,
               "ruddervator_left": 8},
        op_point=asb.OperatingPoint(velocity=9.1),
    )
    output = avl.write_avl()
    surfaces = [surface.split("\nSECTION\n") for surface in output.split("\nSURFACE\n")[1:]]
    assert len(surfaces) == 3
    sections = []
    for surface in surfaces:
        sections.append([
            [line.split() for line in section.splitlines() if line.startswith("all_deflections ")]
            for section in surface[1:]
        ])
    wing_cards, right_cards, left_cards = sections
    assert [len(cards) for cards in wing_cards] == [0, 1, 1, 1, 0]
    for card, xsec in zip(wing_cards[1:4], wing.xsecs[1:4], strict=True):
        _, gain, fraction, _, _, _, duplicate = card[0]
        assert float(gain) * float(duplicate) == -15
        assert xsec.xyz_le[0] + float(fraction) * xsec.chord == pytest.approx(0.54)
    assert all(float(card[0][1]) == -8 for card in right_cards)
    assert all(float(card[0][1]) == 8 for card in left_cards)
    assert avl.airplane.wings[2].xsecs[0].xyz_le[1] < 0
    assert avl.airplane.wings[2].xsecs[-1].xyz_le[1] == 0
    assert not plane.wings[0].xsecs[3].control_surfaces


def test_effective_tail_volume_uses_true_area_and_current_cg(plane):
    result = vertical_tail_volume(plane, CG)
    tail = plane.wings[1]
    effective_area = tail.area() * np.sin(np.radians(38)) ** 2
    assert result["effective_vertical_area_m2"] == pytest.approx(effective_area)
    expected = effective_area * (tail.aerodynamic_center()[0] - CG[0]) / (plane.s_ref * plane.b_ref)
    assert result["effective_vertical_tail_volume"] == pytest.approx(expected)
    assert result["status"] == "pass"
    assert vertical_tail_volume(plane, (CG[0] + 0.2, *CG[1:]))["status"] == "fail"


def test_missing_avl_has_explicit_verdict_but_still_checks_tail_geometry(plane, tmp_path):
    result = ControlEvaluator(plane, travel(), avl_command=str(tmp_path / "missing-avl")).evaluate(**STATE)
    assert result["R7"]["status"] == "cannot_assess"
    assert result["R10"]["status"] == "cannot_assess"
    assert "executable" in result["R10"]["detail"]
    assert result["R9"]["status"] == "pass"


def test_real_avl_checks_both_directions_and_reuses_with_new_pitch(plane):
    executable = shutil.which("avl") or shutil.which(str(Path.home() / ".local/bin/avl"))
    if executable is None:
        pytest.skip("AVL executable unavailable")
    evaluator = ControlEvaluator(plane, travel(tail_limit=15), avl_command=executable)
    result = evaluator.evaluate(**STATE)
    assert result["R7"]["status"] == "pass", result["R7"]
    assert result["R7"]["roll_damping"] < 0
    right, left = result["R7"]["directions"]
    assert right["helix"] == pytest.approx(-0.2, abs=0.02)
    assert left["helix"] == pytest.approx(0.2, abs=0.02)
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


@pytest.mark.parametrize("cg", [None, (0.445, None, 0.003), (0.445, 0.0), (0.445, 0.0, float("inf"))])
def test_unavailable_cg_has_explicit_verdicts(plane, cg):
    result = ControlEvaluator(plane, travel()).evaluate(**(STATE | dict(cg_xyz_m=cg)))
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
    evaluator = ControlEvaluator(plane, limits)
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
