import json
import math
from pathlib import Path

import aerosandbox as asb
import pytest

from planeopt import aero
from planeopt.atmosphere import Atmosphere, STANDARD_ATMOSPHERE


def test_margin_holds_the_selected_control_at_trim(sample_aircraft):
    plane = sample_aircraft.geometry(None)
    control = sample_aircraft.pitch_control_name
    cases = [
        aero.static_margin(plane, 10.5, 0.47664, plane.c_ref, deflection, control, alpha0=6)
        for deflection in (0.0, -4.0)
    ]
    assert abs(cases[1]["static_margin"] - cases[0]["static_margin"]) > 0.03


def test_trim_rejects_unknown_pitch_control(sample_aircraft):
    with pytest.raises(ValueError, match="rudderavtor"):
        aero.trim(sample_aircraft.geometry(None), 10.5, 17.6, 0.45, [],
                  control_name="rudderavtor")


def test_vertical_cg_reaches_lifting_line(sample_aircraft):
    plane = sample_aircraft.geometry(None)
    control = sample_aircraft.pitch_control_name
    for z_cg in (-0.03, 0.03):
        run = aero._run_ll(plane, 10.5, 8.0, -4.0, 0.45, control, z_cg=z_cg)
        expected = asb.LiftingLine(
            airplane=plane.with_control_deflections({control: -4.0}),
            op_point=asb.OperatingPoint(velocity=10.5, alpha=8.0),
            xyz_ref=[0.45, 0.0, z_cg], vortex_core_radius=aero.LL_VORTEX_CORE_RADIUS,
        ).run()
        assert run["Cm"] == pytest.approx(expected["Cm"], abs=1e-10)


def _section_test_airplane(tip_airfoil="naca2412", *, washout=0.0):
    wing = asb.Wing(
        name="main", symmetric=True,
        xsecs=[
            asb.WingXSec(chord=0.24, airfoil=asb.Airfoil("naca2412")),
            asb.WingXSec(
                xyz_le=[0.05, 1.0, 0.1], chord=0.22, airfoil=asb.Airfoil(tip_airfoil),
                twist=-washout,
            ),
        ],
    )
    # Deliberately distinct from projected wing area.
    return asb.Airplane(wings=[wing], s_ref=0.55)


def test_section_stall_and_trip_respond_to_the_tip_airfoil():
    baseline, mixed = _section_test_airplane(), _section_test_airplane("naca0012")
    stall = [aero.critical_stall_speed(p, 20.0) for p in (baseline, mixed)]
    trip = [aero.tripped_cd_delta(p, 11.0, 0.6) for p in (baseline, mixed)]
    assert stall[1]["v_stall_ms"] > stall[0]["v_stall_ms"]
    assert stall[1]["critical_station"]["surface"] == "main"
    assert "naca0012" in stall[1]["critical_station"]["airfoil"]
    assert trip[1]["dcd_total"] < trip[0]["dcd_total"]
    for aircraft, result in zip((baseline, mixed), stall, strict=True):
        assert result["method"] == "lifting_line_critical_section"
        assert result["first_section_validated"] is True
        dynamic_pressure = 0.5 * STANDARD_ATMOSPHERE.rho * result["v_stall_ms"] ** 2
        cl_stall = 20.0 / (dynamic_pressure * aircraft.s_ref)
        assert result["cl_at_first_section_stall"] == pytest.approx(cl_stall)
        i = result["critical_station"]["index"]
        assert result["critical_station"]["xyz_m"][1] == result["stations_y"][i]
        assert result["stations_cl_at_stall"][i] == pytest.approx(
            result["stations_cl_max"][i], abs=2e-5
        )
        assert max(result["ratios_at_stall"]) == pytest.approx(1, abs=2e-5)


def test_stall_uses_trim_mesh_twist_and_case_control():
    wing = _section_test_airplane().wings[0]
    tail = asb.Wing(
        name="tail", symmetric=True,
        xsecs=[
            asb.WingXSec(
                xyz_le=[0.8, 0.0, 0.05], chord=0.18, airfoil=asb.Airfoil("naca0009"),
                control_surfaces=[asb.ControlSurface(name="pitch", hinge_point=0.7)],
            ),
            asb.WingXSec(xyz_le=[0.84, 0.4, 0.25], chord=0.12, airfoil=asb.Airfoil("naca0009")),
        ],
    )
    plane = asb.Airplane(wings=[wing, tail], s_ref=0.46)
    washed_out = asb.Airplane(wings=[_section_test_airplane(washout=4.0).wings[0], tail], s_ref=0.46)
    neutral = aero.critical_stall_speed(plane, 20., spanwise_resolution=6)
    tail_up = aero.critical_stall_speed(
        plane, 20., spanwise_resolution=6, control_deflections={"pitch": -5.},
    )
    washout = aero.critical_stall_speed(washed_out, 20., spanwise_resolution=6)
    assert len(neutral["stations_y"]) == 12
    assert neutral["stations_y"] == pytest.approx(tail_up["stations_y"])
    assert tail_up["v_stall_ms"] > neutral["v_stall_ms"]
    assert tail_up["stations_cl_basic"][0] > neutral["stations_cl_basic"][0]
    assert washout["stations_cl_basic"][5] < neutral["stations_cl_basic"][5]
    assert tail.xsecs[0].control_surfaces[0].deflection == 0.
    with pytest.raises(ValueError, match="typo"):
        aero.critical_stall_speed(plane, 20., control_deflections={"typo": 10.})


def test_section_lift_band_is_centered_on_unscaled_local_polars():
    plane = _section_test_airplane()
    atmosphere = Atmosphere.from_density_altitude(900.)
    cases = [
        aero.critical_stall_speed(plane, 20., atmosphere=atmosphere, section_factor=factor)
        for factor in (.9, 1., 1.1)
    ]
    assert cases[0]["v_stall_ms"] > cases[1]["v_stall_ms"] > cases[2]["v_stall_ms"]
    assert aero.critical_stall_speed(plane, 20., atmosphere=atmosphere) == cases[1]
    for case, factor in zip(cases, (.9, 1., 1.1), strict=True):
        i = case["critical_station"]["index"]
        assert case["stations_cl_max"][i] == pytest.approx(factor * case["cl_max_2d"])
        assert case["stations_re"][i] == pytest.approx(case["critical_station"]["re"])
        assert case["stations_re"][i] == pytest.approx(atmosphere.reynolds(
            case["v_stall_ms"], case["critical_station"]["chord_normal_chord_m"],
        ))


def test_design_record_stall_agrees_with_effective_angle_reference():
    data = json.loads((Path(__file__).resolve().parents[1]
                       / "tools/data/mvp_stall_validation.json").read_text(encoding="utf-8"))
    geometry = data["geometry"]
    foil = asb.Airfoil(geometry["profile"])
    semispan = geometry["projected_span_m"] / 2
    wing = asb.Wing(name="main", symmetric=True, xsecs=[
        asb.WingXSec(chord=geometry["root_chord_m"], airfoil=foil),
        asb.WingXSec(
            xyz_le=[0., semispan, semispan * math.tan(math.radians(geometry["dihedral_deg"]))],
            chord=geometry["tip_chord_m"], airfoil=foil,
        ),
    ])
    plane = asb.Airplane(wings=[wing], s_ref=geometry["s_ref_m2"])
    stall = aero.critical_stall_speed(plane, geometry["mass_kg"] * 9.80665)
    assert stall["spanwise_resolution"] == 4
    assert stall["v_stall_ms"] == pytest.approx(data["effective_angle_stall"]["v_stall_ms"], rel=.02)
    assert stall["critical_y"] == pytest.approx(data["critical_section_stall"][0]["critical_abs_y_m"])
    assert stall["stations_cl_at_stall"] == pytest.approx([
        basic + additional * stall["cl_at_first_section_stall"]
        for basic, additional in zip(stall["stations_cl_basic"], stall["stations_cl_additional"], strict=True)
    ])


def test_critical_stall_checks_the_declared_main_wing_when_tail_is_larger():
    main = _section_test_airplane().wings[0]
    foil = asb.Airfoil("naca0009")
    tail = asb.Wing(name="oversized tail", symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=[1., 0., 0.], chord=.45, airfoil=foil),
        asb.WingXSec(xyz_le=[1., .8, .3], chord=.25, airfoil=foil),
    ])
    assert tail.area("xy") > main.area("xy")
    plane = asb.Airplane(wings=[main, tail], s_ref=main.area("xy"))
    stall = aero.critical_stall_speed(plane, 20.)
    assert stall["critical_station"]["surface"] == "main"
    assert max(stall["stations_y"]) == pytest.approx(.9267766953)


def test_section_loading_rejects_a_post_stall_linearization_sample():
    wing = asb.Wing(name="wing", symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=[0., y, 0.], chord=chord, twist=twist, airfoil=asb.Airfoil("sd7037"))
        for y, chord, twist in ((0., .30, 0.), (.65, .24, 0.), (1., .20, 15.))
    ])
    with pytest.raises(ValueError, match="attached-flow"):
        aero.critical_stall_speed(asb.Airplane(wings=[wing]), 1.588 * 9.80665)
