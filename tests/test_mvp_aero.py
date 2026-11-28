import aerosandbox as asb
import pytest

from planeopt import aero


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
        return asb.Airplane(wings=[wing])

    baseline, mixed = plane("naca2412"), plane("naca0012")
    stall = [aero.critical_stall_speed(p, 20.0) for p in (baseline, mixed)]
    trip = [aero.tripped_cd_delta(p, 11.0, 0.6) for p in (baseline, mixed)]
    assert stall[0]["v_stall_ms"] != pytest.approx(stall[1]["v_stall_ms"])
    assert trip[0]["dcd_total"] != pytest.approx(trip[1]["dcd_total"])
