import aerosandbox as asb
import pytest

from planeopt import aero
from planeopt.atmosphere import STANDARD_ATMOSPHERE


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


def test_section_stall_and_trip_respond_to_the_tip_airfoil():
    def plane(tip):
        wing = asb.Wing(
            name="main", symmetric=True,
            xsecs=[
                asb.WingXSec(chord=0.24, airfoil=asb.Airfoil("naca2412")),
                asb.WingXSec(xyz_le=[0.05, 1.0, 0.1], chord=0.22, airfoil=asb.Airfoil(tip)),
            ],
        )
        return asb.Airplane(wings=[wing], s_ref=0.55)

    baseline, mixed = plane("naca2412"), plane("naca0012")
    stall = [aero.critical_stall_speed(p, 20.0) for p in (baseline, mixed)]
    trip = [aero.tripped_cd_delta(p, 11.0, 0.6) for p in (baseline, mixed)]
    assert stall[1]["v_stall_ms"] > stall[0]["v_stall_ms"]
    assert stall[0]["critical_station"]["index"] == 0
    assert stall[1]["critical_station"]["index"] == 1
    assert stall[1]["critical_station"]["xyz_m"] == pytest.approx([.025, .5, .05])
    assert stall[1]["critical_station"]["airfoil"] == "50% naca2412, 50% naca0012"
    assert stall[1]["ratios_at_stall"][1] == pytest.approx(1, abs=1e-5)
    assert trip[1]["dcd_total"] < trip[0]["dcd_total"]
    for aircraft, result in zip((baseline, mixed), stall, strict=True):
        assert result["method"] == "schrenk_neuralfoil_estimate"
        assert result["first_section_validated"] is False
        dynamic_pressure = 0.5 * STANDARD_ATMOSPHERE.rho * result["v_stall_ms"] ** 2
        assert result["cl_at_first_section_stall"] == pytest.approx(
            20.0 / (dynamic_pressure * aircraft.wings[0].area("xy"))
        )
