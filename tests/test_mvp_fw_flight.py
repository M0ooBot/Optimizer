"""Production flying-wing physics screens and model-evidence behavior."""

from math import tan, radians
from pathlib import Path
import shutil
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np
import psutil
import pytest
from scipy.optimize import brentq

from planeopt import aero
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_controls import ControlSolveError
from planeopt.mvp_evaluate import _eligibility
from planeopt.mvp_flight import ThrustInstallation
from planeopt.mvp_fw_avl import (
    _SESSIONS, AVLValidityError, FlyingWingAVL, _validity_gap, avl_process_memory, avl_session_scope,
    avl_sessions_enabled,
)
from planeopt.mvp_fw_checks import (
    fit_loading_exponent, full_roll_travel, mixing_travel_check, pitch_trim_check, roll_authority_check,
    roll_setting, roll_settings, span_loading, static_margin_check,
)
from planeopt.mvp_fw_flight import AVLTrimModel, ll_comparison
from planeopt.mvp_fw_study import HandLaunchResult, _Study, _aggregate, _physical_travel


WARM = Atmosphere.from_pressure_temperature(99500., 293.15)
TRAVEL = {side: {"min": -20., "max": 20.} for side in ("elevon_left", "elevon_right")}
PITCH = {"pitch_trim_band": 2., "trim_throw_max": 1/3}
SEMISPAN, ROOT_CHORD, ELEVON_START, HINGE = .52, .32, .208, .78


@pytest.fixture
def avl_path():
    executable = shutil.which("avl") or Path.home() / ".local/bin/avl"
    if not Path(executable).is_file():
        pytest.skip("AVL executable unavailable")
    return str(executable)


def _wing(*, airfoil, taper=.5, washout=0., sweep=25., elevon_start=ELEVON_START):
    section_y = (0., elevon_start, SEMISPAN)
    wing = asb.Wing(name="main", symmetric=True, xsecs=[
        asb.WingXSec(
            xyz_le=[y * tan(radians(sweep)), y, 0.],
            chord=ROOT_CHORD * (1 - (1 - taper) * y / SEMISPAN),
            twist=-washout * y / SEMISPAN, airfoil=asb.Airfoil(airfoil),
            control_surfaces=([asb.ControlSurface(name="elevon", hinge_point=HINGE)]
                              if index == 1 else []),
        )
        for index, y in enumerate(section_y)
    ])
    airplane = asb.Airplane(wings=[wing])
    hinge_points = [np.asarray(section.xyz_le) + (section.chord * HINGE, 0., 0.)
                    for section in wing.xsecs[1:]]
    axis = hinge_points[1] - hinge_points[0]
    geometry = SimpleNamespace(hinge_fractions=(None, HINGE, HINGE),
                               hinge_direction_asb=axis / np.linalg.norm(axis))
    return SimpleNamespace(airplane=airplane, bare_airplane=airplane, fw_geometry=geometry)


def test_unreflexed_avl_wing_exceeds_pitch_limit_and_pusher_height_changes_equilibrium(avl_path):
    candidate = _wing(airfoil="naca4412")
    avl = FlyingWingAVL(candidate, avl_path)
    cg = (.155, 0., 0.)
    low = ThrustInstallation.from_motors([((-1., 0., 0.), (.45, 0., .01))])
    high = ThrustInstallation.from_motors([((-1., 0., 0.), (.45, 0., .06))])
    low_trim = AVLTrimModel(avl, candidate.airplane, WARM, low).trim(9., .70, cg, 3.)
    high_trim = AVLTrimModel(avl, candidate.airplane, WARM, high).trim(9., .70, cg, 3.)
    result = pitch_trim_check(high_trim, PITCH, TRAVEL)
    assert result["provisional_status"] == "fail"
    assert result["status"] == "open"
    assert f"{high_trim['deflection_deg']:+.2f}°" in result["reason"]
    assert high_trim["thrust_pitch_nm"] - low_trim["thrust_pitch_nm"] == pytest.approx(-3 * .05, rel=.02)
    assert abs(low_trim["pitch_residual_nm"]) < 2e-4
    assert abs(high_trim["normal_force_residual_n"]) < 2e-4
    assert high_trim["deflection_deg"] < low_trim["deflection_deg"]


def test_the_avl_reservation_covers_a_running_session(avl_path):
    if not avl_sessions_enabled():
        pytest.skip("AVL sessions are switched off")
    candidate = _wing(airfoil="mh45")
    avl = FlyingWingAVL(candidate, avl_path)
    with avl_session_scope():
        avl.run(12., WARM.asb(), (.10, 0., 0.), alpha=3., pitch=-2.)
        held = psutil.Process(_SESSIONS.get().session.process.pid).memory_info().rss
    assert held < avl_process_memory(candidate.airplane) < 3 * held


def test_native_avl_trim_uses_one_call_and_matches_iterative_equilibrium(avl_path, monkeypatch):
    candidate = _wing(airfoil="naca0012")
    avl = FlyingWingAVL(candidate, avl_path)
    run = avl.run
    calls = []

    def count(*args, **kwargs):
        calls.append(kwargs)
        return run(*args, **kwargs)

    monkeypatch.setattr(avl, "run", count)
    cg = (.10, 0., 0.)
    native = AVLTrimModel(avl, candidate.airplane, WARM, None).trim(12., .70, cg, 0.)
    assert len(calls) == 1 and calls[0]["cm"] == 0.
    monkeypatch.setattr(avl, "trim_coefficients", None)
    calls.clear()
    iterative = AVLTrimModel(avl, candidate.airplane, WARM, None).trim(12., .70, cg, 0.)
    assert len(calls) > 1
    for key in ("alpha_deg", "deflection_deg"):
        assert native[key] == pytest.approx(iterative[key], abs=.01)
    for key in ("static_margin", "neutral_point_x_m", "aircraft_cl"):
        assert native[key] == pytest.approx(iterative[key], abs=2e-5)
    for key in ("normal_force_residual_n", "pitch_residual_nm"):
        assert native[key] == pytest.approx(0., abs=2e-4)


@pytest.mark.parametrize("mode", ("unsupported", "residual", "numerical bounds", "validity", "powered", "climb"))
def test_native_avl_trim_falls_back_to_physical_balance(mode):
    from planeopt.mvp_flight import GRAVITY

    speed, mass = 12., .7
    s_ref = .25
    target = mass * GRAVITY / (.5 * WARM.rho * speed**2 * s_ref)
    calls = []

    def run(*args, alpha, pitch):
        calls.append("fixed")
        return dict(CL=target + .08 * (alpha - 5.), Cm=.02 * (pitch + 3.),
                    CLa=.08 / radians(1), Cma=0., Cmd01=.02, Xnp=.1)

    def trim_coefficients(*args, **kwargs):
        calls.append("native")
        if mode == "unsupported":
            raise ControlSolveError("AVL does not support PM")
        if mode == "validity":
            # AVL converged on a state past its validity range; the believable
            # trim is still inside the search box.
            raise AVLValidityError("AVL trim at alpha 57.1° is outside the model's 20° validity range")
        # This stand-in has no validity check, so the trim's own box rejects alpha 21°.
        alpha = 21. if mode == "numerical bounds" else 5.
        cl = target + 3e-5 if mode == "residual" else target
        return dict(alpha=alpha, pitch=-3., CL=cl, Cm=0.)

    installation = None
    if mode == "powered":
        installation = ThrustInstallation.from_motors([((-1., 0., 0.), (.2, 0., 0.))])
    model = AVLTrimModel(SimpleNamespace(run=run, trim_coefficients=trim_coefficients),
                         SimpleNamespace(s_ref=s_ref, c_ref=.2), WARM, installation)
    model.drag = lambda *args: 0.
    result = model.trim(speed, mass, (.1, 0., 0.), .25 if installation else 0., climb=mode == "climb")
    assert calls[-1] == "fixed"
    assert ("native" in calls) == (mode not in ("powered", "climb"))
    assert result["deflection_deg"] == pytest.approx(-3.)
    assert abs(result["normal_force_residual_n"]) < 2e-5


def test_w3_provisional_failure_does_not_resolve_conflicting_models():
    sample = {"deflection_deg": -10., "ll_full": {"valid": True, "meshes": [{"deflection_deg": -2.}]}}
    result = pitch_trim_check(sample, PITCH, TRAVEL)
    assert result["provisional_status"] == "fail"
    assert result["status"] == "open"
    assert "Independent AVL and lifting-line" in result["reason"]


def _trim_verdict(check, sample, *, day, pack, phase, mode, travel, full_roll=None):
    study = _Study.__new__(_Study)
    study.setup = SimpleNamespace(quantities={"pitch_trim_throw": PITCH, "control_mixing_travel": {}},
                                  study={"full_roll_deg": full_roll})
    study.rows = {check: []}
    study.travel = travel
    tag = f"{day} {pack} {phase} power {mode}"
    study.add(check, tag, study.trim_rows(None, sample, phase)[check])
    return _aggregate(study.rows[check], "Required flight evidence is missing")


def _authoritative_trim_study(quantities):
    study = _Study.__new__(_Study)
    study.avl_pitch_authority = True
    study.power, study.power_gap, study.defer_ll = None, "Installed power model is unavailable", True
    study.setup = SimpleNamespace(quantities=quantities)
    study.travel = TRAVEL
    return study


@pytest.mark.parametrize("airfoil, cl, cg_x, status, reason", [
    # AVL converges at alpha 54.7° with elevon −41.6°, which the linear model cannot believe.
    ("mh45", 2.2, .15, "open", "Native AVL trim at alpha 54.7° is outside the model's 20° validity range"),
    # AVL trims natively at alpha 19.0°, inside the validity range, so no search runs.
    ("mh45", 1.0, .15, "pass", "AVL symmetric elevon -9.09°"),
    # A believable trim beyond the installed ±20° travel remains a verdict.
    ("naca4412", None, .10, "fail", "AVL symmetric elevon -28.61°"),
])
def test_w3_reports_a_trim_outside_avl_validity_as_open_and_keeps_travel_verdicts(
        avl_path, airfoil, cl, cg_x, status, reason):
    from planeopt.mvp_flight import GRAVITY

    candidate = _wing(airfoil=airfoil, washout=3. if airfoil == "mh45" else 0.)
    model = AVLTrimModel(FlyingWingAVL(candidate, avl_path), candidate.airplane, WARM, None)
    q_s = .5 * WARM.rho * 12.**2 * float(candidate.airplane.s_ref)
    mass = .70 if cl is None else cl * q_s / GRAVITY
    study = _authoritative_trim_study({"pitch_trim_throw": {**PITCH, "trim_throw_max": 1.}})
    pair, evidence, solved = study._trim_pair("warm", model, "cruise", "pack_aft",
                                              SimpleNamespace(mass_kg=mass, cg_xyz_m=(cg_x, 0., 0.)),
                                              {"launch": None, "cruise": 12., "fast": None}, None)
    row = next(row for check, tag, row in evidence if check == "pitch_trim_throw" and tag.endswith("power off"))
    assert row["status"] == status
    assert reason in row["reason"]
    assert row["evidence_resolved"] == (status != "open")
    assert solved == ([] if status == "open" else ["off"])


def _linear_trim_model(alpha_trim, pitch_trim, *, native=True):
    """A linear stand-in AVL whose trim at the 0.7 kg, 12 m/s case is alpha_trim and pitch_trim.

    Its native trim applies AVL's validity range as FlyingWingAVL does.
    """
    from planeopt.mvp_flight import GRAVITY

    s_ref, calls = .25, []
    target = .7 * GRAVITY / (.5 * WARM.rho * 12.**2 * s_ref)
    slopes = dict(CLa=.08 / radians(1), Cma=-.008 / radians(1), Cmd01=.02, Xnp=.1)

    def run(*args, alpha, pitch):
        calls.append("fixed")
        return dict(CL=target + .08 * (alpha - alpha_trim) - .01 * (pitch - pitch_trim),
                    Cm=-.008 * (alpha - alpha_trim) + .02 * (pitch - pitch_trim), **slopes)

    def trim_coefficients(*args, cl, cm):
        calls.append("native")
        # Invert the linear model for the requested lift and moment.
        matrix = np.array([[.08, -.01], [-.008, .02]])
        delta = np.linalg.solve(matrix, [cl - target, cm])
        result = dict(alpha=alpha_trim + delta[0], pitch=pitch_trim + delta[1], CL=cl, Cm=cm, **slopes)
        if reason := _validity_gap(result, cl=cl, cm=cm):
            raise AVLValidityError(reason)
        return result

    avl = SimpleNamespace(run=run, **({"trim_coefficients": trim_coefficients} if native else {}))
    return AVLTrimModel(avl, SimpleNamespace(s_ref=s_ref, c_ref=.2), WARM, None), calls


def _stand_in_power_off_w3(model):
    study = _authoritative_trim_study({"pitch_trim_throw": {**PITCH, "trim_throw_max": 1.}})
    _, evidence, _ = study._trim_pair("warm", model, "cruise", "pack_aft",
                                      SimpleNamespace(mass_kg=.7, cg_xyz_m=(.1, 0., 0.)),
                                      {"launch": None, "cruise": 12., "fast": None}, None)
    return next(row for check, tag, row in evidence if check == "pitch_trim_throw" and tag.endswith("power off"))


@pytest.mark.parametrize("native", (True, False))
def test_w3_fails_a_believable_trim_beyond_installed_travel(native):
    # Alpha 10° and elevon −60° are inside AVL's validity range but far beyond ±20° travel.
    model, calls = _linear_trim_model(10., -60., native=native)
    row = _stand_in_power_off_w3(model)
    assert row["status"] == "fail"
    assert row["evidence_resolved"]
    assert "AVL symmetric elevon -60.00°" in row["reason"]
    assert row["deflection_deg"] == pytest.approx(-60., abs=1e-3)
    assert calls[0] == ("native" if native else "fixed")


@pytest.mark.parametrize("native", (True, False))
def test_avl_trim_accepts_alpha_inside_the_validity_range(native):
    model, calls = _linear_trim_model(19., -3., native=native)
    result = model.trim(12., .7, (.1, 0., 0.), 0.)
    assert result["alpha_deg"] == pytest.approx(19., abs=1e-3)
    assert result["deflection_deg"] == pytest.approx(-3., abs=1e-3)
    if native:
        assert calls == ["native"]


@pytest.mark.parametrize("alpha, pitch, reason", [
    (25., -3., "Native AVL trim at alpha 25.0° is outside the model's 20° validity range"),
    (5., -100., "Native AVL trim at elevon -100.0° is outside the model's ±90° validity range"),
])
def test_w3_reports_a_stand_in_trim_outside_avl_validity_as_open(alpha, pitch, reason):
    model, calls = _linear_trim_model(alpha, pitch)
    row = _stand_in_power_off_w3(model)
    assert row["status"] == "open"
    assert not row["evidence_resolved"]
    assert "AVL trim unresolved" in row["reason"]
    assert reason in row["reason"]
    # The bounded search ran after the native trim and found nothing believable.
    assert calls[0] == "native" and "fixed" in calls


@pytest.mark.parametrize("cl, status", [(1.4, "open"), (.5, "pass")])
def test_w5_reports_a_lift_matched_state_outside_avl_validity_as_open(avl_path, cl, status):
    candidate = _wing(airfoil="mh45", washout=3.)
    model = AVLTrimModel(FlyingWingAVL(candidate, avl_path), candidate.airplane, WARM, None)
    study = _authoritative_trim_study({"helix_angle": {"wingtip_helix_min": .07}})
    sample = dict(deflection_deg=-4., speed_ms=12., cg_xyz_m=(.15, 0., 0.), aircraft_cl=cl)
    row = study.roll_row(model, sample, 2., full_roll=7.)
    assert row["status"] == status
    if status == "open":
        # The first roll setting, −6° elevon at negative helix, solves alpha 25.2° for CL 1.4.
        assert row["reason"] == "AVL lift-matched state at alpha 25.2° is outside the model's 20° validity range"
        assert row["margin"] is None and not row["evidence_resolved"]


def test_unreflexed_untwisted_wing_fails_pitch_and_static_margin_with_both_solvers(avl_path):
    candidate = _wing(airfoil="naca4412", taper=1., sweep=9., elevon_start=.4)
    model = AVLTrimModel(FlyingWingAVL(candidate, avl_path), candidate.airplane, WARM, None)
    # The aft CG is intentional. This rejection fixture isolates the pitch
    # throw screen and does not represent a stable candidate. Both solvers
    # need about 10° of elevon there, within the 2° they may differ by.
    sample = model.trim(12., .70, (.2665, 0., 0.), 0.)
    sample["ll_full"] = ll_comparison(candidate.airplane, WARM, None, sample, travel=TRAVEL)
    case = "warm pack_aft cruise power off"
    result = _trim_verdict("pitch_trim_throw", sample, day="warm", pack="pack_aft", phase="cruise",
                           mode="off", travel=TRAVEL)
    assert sample["ll_full"]["valid"]
    assert all(mesh["deflection_deg"] > 20 / 3 + 2 for mesh in sample["ll_full"]["meshes"])
    assert result["status"] == "fail" and result["provisional_status"] == "fail"
    assert result["case"] == case and result["reason"].startswith(case)
    assert f"{sample['deflection_deg']:+.2f}°" in result["reason"]
    ahead = model.coefficients(12., (.075, 0., 0.), sample["alpha_deg"], sample["deflection_deg"])
    assert -ahead["Cma"] / ahead["CLa"] > 0 > sample["static_margin"]
    assert sample["cg_xyz_m"][0] > sample["neutral_point_x_m"]
    stability = static_margin_check(sample, dict(static_margin_min=.04, static_margin_max=.15,
                                                 static_margin_band=.03))
    assert stability["status"] == "fail" and stability["evidence_resolved"]


def test_ll_comparison_resolves_an_equilibrium_at_installed_travel(monkeypatch):
    from planeopt import mvp_fw_flight

    calls = []
    root = SimpleNamespace(xyz_le=(0., 0., 0.))
    airplane = SimpleNamespace(s_ref=.3, c_ref=.2, wings=[SimpleNamespace(xsecs=[root])])
    sample = dict(speed_ms=12., cg_xyz_m=(.10, 0., 0.), mass_kg=.70,
                  motor_forces_xyz_n=[], climb_angle_deg=0., thrust_pitch_nm=0.,
                  alpha_deg=1., deflection_deg=2.)
    target_cl = sample["mass_kg"] * mvp_fw_flight.GRAVITY / (.5 * WARM.rho * 12**2 * airplane.s_ref)
    target_pitch = 20.

    def evaluate(airplane, speed, atmosphere, cg, alpha, pitch, strips, *, ruled):
        assert ruled
        calls.append((strips, alpha, pitch))
        assert -20. <= pitch <= 20.
        return dict(CL=target_cl + .1 * (alpha - 2),
                    Cm=.03 * (pitch - target_pitch) - .01 * (alpha - 2), CD=.03)

    monkeypatch.setattr(mvp_fw_flight, "_ll", evaluate)
    result = ll_comparison(airplane, WARM, None, sample, travel=TRAVEL, ruled=True)
    assert result["valid"]
    assert all(mesh["deflection_deg"] == pytest.approx(20., abs=1e-4) for mesh in result["meshes"])
    assert all(mesh["static_margin"] == pytest.approx(.1) for mesh in result["meshes"])
    assert len(calls) == len(set(calls))

    calls.clear()
    target_pitch = 22.
    result = ll_comparison(airplane, WARM, None, sample, travel=TRAVEL, ruled=True)
    coarse, fine = result["meshes"]
    assert not result["valid"]
    for mesh in (coarse, fine):
        assert mesh["deflection_deg"] == pytest.approx(20.)
        assert abs(mesh["pitch_coefficient_residual"]) > mvp_fw_flight.FIT_TOL
        assert "elevon stop" in mesh["reason"]
    assert {strip for strip, _, _ in calls} == {
        mvp_fw_flight.WING_LL_STRIPS, mvp_fw_flight.MESH_CHECK_STRIPS,
    }


def test_w2_ll_neutral_point_tracks_independent_pitch_curve_and_avl(avl_path):
    candidate = _wing(airfoil="naca4412", taper=1., sweep=0.)
    airplane = candidate.airplane
    speed, alpha, deflection = 9., 5.8, -13.
    model = AVLTrimModel(FlyingWingAVL(candidate, avl_path), airplane, WARM, None)

    def pitch_slope(x):
        # Fit independent held-control Cm(alpha) at each reference location.
        angles = alpha + np.linspace(-.5, .5, 5)
        moments = [float(aero._run_ll(airplane, speed, attack, deflection, x, "elevon", 8,
                                      atmosphere=WARM)["Cm"]) for attack in angles]
        return float(np.polyfit(angles, moments, 1)[0])

    ll_neutral_point = brentq(pitch_slope, .04, .10, xtol=1e-5)
    avl = model.coefficients(speed, (.08, 0., 0.), alpha, deflection)
    assert avl["Xnp"] == pytest.approx(ll_neutral_point, abs=.03 * airplane.c_ref)

    def margin(x):
        sample = dict(speed_ms=speed, cg_xyz_m=(x, 0., 0.), mass_kg=.70,
                      motor_forces_xyz_n=[], climb_angle_deg=0., thrust_pitch_nm=0.,
                      alpha_deg=alpha, deflection_deg=deflection)
        return ll_comparison(airplane, WARM, None, sample, same_geometry=False)["meshes"][0]["static_margin"]

    assert margin(.04) > margin(.10)
    assert brentq(margin, .04, .10, xtol=1e-5) == pytest.approx(ll_neutral_point, abs=.005 * airplane.c_ref)


def test_mixed_travel_names_governing_surface_when_separate_commands_fit():
    travel = {**TRAVEL, "elevon_left": {"min": -13., "max": 20.}}
    sample = {"deflection_deg": -6., "ll_full": {"valid": True, "meshes": [{"deflection_deg": -6.}]}}
    for command in (sample["deflection_deg"], -10., 10.):
        assert all(limit["min"] <= command <= limit["max"] for limit in travel.values())
    case = "warm pack_forward launch power on"
    result = _trim_verdict("control_mixing_travel", sample, day="warm", pack="pack_forward",
                           phase="launch", mode="on", travel=travel, full_roll=10.)
    assert result["status"] == "fail"
    assert result["case"] == case and result["reason"].startswith(case)
    assert result["governing_surface"] == "elevon_left"
    assert "elevon_left" in result["reason"] and "-16.00°" in result["reason"]


def test_mixed_travel_requires_one_pitch_offset_for_all_commands():
    travel = {"elevon_left": {"min": -19., "max": 20.},
              "elevon_right": {"min": -20., "max": 19.}}
    sample = {"deflection_deg": 0., "ll_full": {"valid": True, "meshes": [{"deflection_deg": 0.}]}}
    result = mixing_travel_check(sample, travel, 2., 19.5)
    assert result["status"] == "fail"
    assert result["best_margin"] == pytest.approx(-.5)


@pytest.mark.parametrize("pitch, travel, command, side, edge", [
    (-5., TRAVEL, 13., "elevon_right", -20.),
    (5., TRAVEL, 13., "elevon_left", 20.),
    (-5.17, {**TRAVEL, "elevon_left": {"min": -13.28, "max": 20.}}, 6.11, "elevon_left", -13.28),
])
def test_finned_w4_derives_signed_limit_and_accepts_exact_stops(pitch, travel, command, side, edge):
    sample = {"deflection_deg": pitch}
    full_roll = full_roll_travel(sample, travel, 2.)
    assert full_roll == pytest.approx(command)
    row = mixing_travel_check(sample, travel, 2., full_roll, avl_authoritative=True)
    assert row["status"] == "pass"
    assert row["margin"] == 0.
    assert row["governing_surface"] == side
    assert row["governing_roll_direction"] in (-1, 1)
    assert row["governing_deflection_deg"] == pytest.approx(edge)


@pytest.mark.parametrize("pitch, margin, verdict", [(-19., -1., "open"), (-23., -5., "fail")])
def test_w4_overrun_preserves_signed_margin_and_band_verdict(pitch, margin, verdict):
    sample = {"deflection_deg": pitch}
    signed_travel = full_roll_travel(sample, TRAVEL, 2.)
    assert signed_travel == margin
    row = mixing_travel_check(sample, TRAVEL, 2., 0., avl_authoritative=True)
    assert row["status"] == verdict
    assert row["margin"] == margin
    assert row["evidence_resolved"]


@pytest.mark.parametrize("sample, travel", [({}, TRAVEL), ({"deflection_deg": 5.}, None)])
def test_w4_opens_for_unavailable_trim_or_travel(sample, travel):
    assert mixing_travel_check(sample, travel, 2., 0., avl_authoritative=True)["status"] == "open"
    with pytest.raises(ValueError, match="unavailable"):
        full_roll_travel(sample, travel, 2.)


def test_w5_rejects_roll_that_exceeds_the_fixed_w4_command():
    def coefficients(speed, cg, alpha, pitch, *, roll, helix, cl):
        return {"Cl": .01 * roll - helix, "Cl_roll": .01}

    model = SimpleNamespace(coefficients=coefficients)
    sample = dict(deflection_deg=1., speed_ms=8., cg_xyz_m=(.1, 0., 0.), aircraft_cl=.4)
    quantities = {"wingtip_helix_min": .07}
    for cap, status in [(7., "pass"), (6.5, "fail")]:
        row = roll_authority_check(model, sample, quantities, TRAVEL, 2.,
                                   full_roll=cap, avl_authoritative=True)
        assert row["status"] == status
        assert {sample["helix"] for sample in row["samples"]} == {-.07, .07}
        assert all(sample["available_roll_range_deg"] == [-cap, cap] for sample in row["samples"])


def test_w5_precomputed_settings_match_the_in_order_solve_and_stop_at_the_same_setting():
    calls = []

    def coefficients(speed, cg, alpha, pitch, *, roll, helix, cl):
        calls.append((pitch, helix, roll))
        return {"Cl": .01 * roll - helix, "Cl_roll": .01}

    model = SimpleNamespace(coefficients=coefficients)
    sample = dict(deflection_deg=1., speed_ms=8., cg_xyz_m=(.1, 0., 0.), aircraft_cl=.4)
    quantities = {"wingtip_helix_min": .07}
    settings = roll_settings(sample, quantities, TRAVEL, 2., full_roll=7.)
    assert [(delta, helix) for delta, _, helix, *_ in settings] == [
        (delta, helix) for delta in (-2., 0., 2.) for helix in (-.07, .07)]
    serial = roll_authority_check(model, sample, quantities, TRAVEL, 2., full_roll=7., avl_authoritative=True)
    in_order = len(calls)
    # Settings solved out of order give the same row when read in setting order.
    solved = [roll_setting(model, sample, setting) for setting in reversed(settings)][::-1]
    assert roll_authority_check(model, sample, quantities, TRAVEL, 2., full_roll=7., avl_authoritative=True,
                                solved=solved) == serial
    assert len(calls) == 2 * in_order

    # The first open row or exception in setting order decides, whatever later settings hold.
    opened = (False, {"status": "open", "reason": "second setting"})
    assert roll_authority_check(model, sample, quantities, TRAVEL, 2., solved=[
        solved[0], opened, ValueError("third setting"), *solved[3:]]) is opened[1]
    with pytest.raises(ValueError, match="^third setting$"):
        roll_authority_check(model, sample, quantities, TRAVEL, 2., solved=[
            solved[0], ValueError("third setting"), opened, *solved[3:]])


@pytest.mark.parametrize("margin, status", [(.10, "pass"), (.06, "open"), (-.01, "fail"), (None, "open")])
def test_finned_w2_retains_the_three_percentage_point_band(margin, status):
    row = static_margin_check({"static_margin": margin}, dict(static_margin_min=.04, static_margin_max=.15,
                                                              static_margin_band=.03), avl_authoritative=True)
    assert row["status"] == status
    assert row["evidence_resolved"] == (margin is not None)


def test_matching_cad_and_workbook_cannot_enlarge_locked_throw():
    travel = {side: {"min": -30., "max": 30.} for side in TRAVEL}
    candidate = SimpleNamespace(manifest={"elevons": {
        side: {"travel_deg": limits} for side, limits in travel.items()
    }})
    inputs = SimpleNamespace(control_travel={side: SimpleNamespace(
        positive_direction="trailing_edge_down", min_deflection_deg=limits["min"],
        max_deflection_deg=limits["max"],
    ) for side, limits in travel.items()})
    with pytest.raises(ValueError, match="locked ±20° throw"):
        _physical_travel(candidate, inputs, locked_throw=20.)


def test_library_cruise_guards_carry_into_primary_measure_qualification():
    study = _Study.__new__(_Study)
    study.library_rows = {"cruise_lift_margin": [], "tip_reynolds": []}
    study.stall_levels = {"warm": {level: {"cl_at_first_section_stall": 1.}
                                  for level in ("low", "expected", "high")}}
    candidate = _wing(airfoil="naca4412", taper=.4)
    candidate.fw_geometry.fin_rows = ()
    study.setup = SimpleNamespace(candidate=candidate)
    study.cruise_lift_margin("warm", "pack_aft", {"aircraft_cl": .75, "power": {}})
    study.tip_reynolds("warm", WARM, 10.)

    lift, = study.library_rows["cruise_lift_margin"]
    assert lift["status"] == "fail" and lift["margin"] == pytest.approx(-.05)
    tip, = study.library_rows["tip_reynolds"]
    assert tip["status"] == "fail" and tip["reynolds"] == pytest.approx(WARM.reynolds(10., .128))
    verdict = _eligibility({"W1": {"status": "passes"}}, {"W1": {"type": "must"}},
                           ["case"], {"case": {}}, {"tip_reynolds": {"status": "fails"}})
    assert verdict["eligibility"] == "ineligible" and verdict["blockers"] == ["tip_reynolds"]


def test_hand_launch_climb_screen_cannot_pass_outside_installed_throw():
    study = _Study.__new__(_Study)
    study.travel = TRAVEL
    study.setup = SimpleNamespace(study={"climb_angle_max_deg": 15.}, quantities={
        "hand_launch_screen": {"launch_speed_max": 10., "thrust_to_weight_min": .5, "climb_rate_min": 1.5},
    })
    study.rows = {"hand_launch_screen": []}
    study.power_point = lambda speed, atmosphere: {"motor_thrusts_n": [5.]}
    model = SimpleNamespace(atmosphere=WARM, trim=lambda *args, **kwargs: {
        "climb_angle_deg": 12., "climb_rate_ms": 2., "deflection_deg": 22.,
    })
    study.hand_launch("warm", model, SimpleNamespace(mass_kg=.70, cg_xyz_m=(.1, 0., 0.)), 9.5)
    verdict, = study.rows["hand_launch_screen"]
    assert verdict["status"] == "open"
    assert verdict["screens"]["climb_rate"]["status"] == "fail"
    assert verdict["screens"]["climb_rate"]["margin"] == -2.


def test_hand_launch_keeps_a_labelled_launch_point_when_climb_trim_fails():
    study = _Study.__new__(_Study)
    study.travel = TRAVEL
    study.setup = SimpleNamespace(study={"climb_angle_max_deg": 15.}, quantities={
        "hand_launch_screen": {"launch_speed_max": 10., "thrust_to_weight_min": .5, "climb_rate_min": 1.5},
    })

    def trim(*args, **kwargs):
        raise ValueError("No steady axial/normal force equilibrium at the given climb speed")

    for label in ({}, {"propeller_table": {"status": "held"}}):
        study.rows = {"hand_launch_screen": []}
        study.power_point = lambda speed, atmosphere, label=label: {"motor_thrusts_n": [5.], **label}
        study.hand_launch("cold", SimpleNamespace(atmosphere=WARM, trim=trim),
                          SimpleNamespace(mass_kg=.70, cg_xyz_m=(.1, 0., 0.)), 9.5)
        climb = study.rows["hand_launch_screen"][0]["screens"]["climb_rate"]
        assert climb["status"] == "open" and climb["reason"].startswith("No steady")
        assert ("full_power" in climb) == bool(label)


def _climb_screen(model, thrust, *, speed=9.5, climb_rate_min=1.5):
    study = _Study.__new__(_Study)
    study.travel = TRAVEL
    study.setup = SimpleNamespace(study={"climb_angle_max_deg": 15.}, quantities={
        "hand_launch_screen": {"launch_speed_max": 10., "thrust_to_weight_min": .5, "climb_rate_min": climb_rate_min},
    })
    study.rows = {"hand_launch_screen": []}
    study.power_point = lambda speed, atmosphere: {"motor_thrusts_n": [thrust]}
    study.hand_launch("warm", model, SimpleNamespace(mass_kg=.70, cg_xyz_m=(.15, 0., 0.)), speed)
    verdict, = study.rows["hand_launch_screen"]
    assert verdict["status"] == "open" and "designer approval" in verdict["reason"]
    return verdict["screens"]["climb_rate"]


def test_climb_at_the_model_angle_limit_bounds_a_steeper_climb_from_below():
    def run(speed, atmosphere, cg, *, alpha, pitch):
        return dict(CL=.15 + .075 * alpha + .02 * pitch, Cm=.02 - .008 * alpha - .01 * pitch, CLa=.075 / radians(1),
                    Cma=-.008 / radians(1), CLd01=.02, Cmd01=-.01, Xnp=.2)

    installation = ThrustInstallation.from_motors([((-1., 0., 0.), (.40, 0., .0))])
    model = AVLTrimModel(SimpleNamespace(run=run), SimpleNamespace(s_ref=.25, c_ref=.25), WARM, installation)
    model.drag = lambda speed, cg, alpha, pitch, q_s: q_s * (.025 + 2e-4 * alpha**2)
    weight = .70 * 9.80665
    bound = 9.5 * np.sin(radians(15.))

    # Thrust below what 15° needs: the solved climb is reported as before, with no bound.
    short = _climb_screen(model, 2.)
    direct = model.trim(9.5, .70, (.15, 0., 0.), [2.], climb=True)
    assert 0 < direct["climb_angle_deg"] < 15.
    assert short["reason"] == (f"Full-throttle climb rate {direct['climb_rate_ms']:.3g} m/s; minimum 1.5 m/s")
    assert "climb_rate_lower_bound_ms" not in short
    assert short["climb"]["climb_rate_ms"] == pytest.approx(direct["climb_rate_ms"])

    # A steady climb exists above 15°, and it is faster than the bound.
    steep = _climb_screen(model, 4.)
    direct = model.trim(9.5, .70, (.15, 0., 0.), [4.], climb=True)
    assert direct["climb_angle_deg"] > 15. and direct["climb_rate_ms"] > bound
    # Thrust above drag plus weight leaves no steady climb at all.
    vertical = _climb_screen(model, 12.)
    with pytest.raises(ValueError):
        model.trim(9.5, .70, (.15, 0., 0.), [12.], climb=True)
    for screen, thrust in ((steep, 4.), (vertical, 12.)):
        assert screen["status"] == "pass"
        assert screen["climb_rate_lower_bound_ms"] == pytest.approx(bound)
        assert screen["margin"] == pytest.approx(bound - 1.5)
        assert "at least 2.46 m/s, limited by the model's 15° climb angle" in screen["reason"]
        climb = screen["climb"]
        assert climb["climb_angle_deg"] == pytest.approx(15.)
        # Lift and pitch balance at 15°, and the axial forces leave thrust over.
        assert climb["lift_n"] + climb["thrust_up_n"] == pytest.approx(weight * np.cos(radians(15.)), abs=2e-3)
        assert abs(climb["pitch_residual_nm"]) < 2e-4
        assert climb["excess_thrust_n"] == pytest.approx(
            climb["thrust_forward_n"] - climb["drag_n"] - weight * np.sin(radians(15.)))
        assert 0 < climb["excess_thrust_n"] < thrust
        # Reduced thrust holds the limit angle in steady flight.
        steady = screen["steady_climb"]
        assert steady["climb_angle_deg"] == pytest.approx(15.) and 0 < steady["thrust_share"] < 1
        assert steady["thrust_forward_n"] == pytest.approx(
            steady["drag_n"] + weight * np.sin(radians(15.)), abs=1e-3 * weight)


@pytest.mark.parametrize("held, status, reason", [
    (dict(excess_thrust_n=2., deflection_deg=-4.), "pass", "at least 2.46 m/s"),
    (dict(excess_thrust_n=-.1, deflection_deg=-4.), "open", "No steady axial/normal force equilibrium"),
    (dict(excess_thrust_n=2., deflection_deg=-22.), "open", "needs -22.00° elevon, beyond the installed travel"),
    # Full thrust trims inside the travel, but the steady climb at less thrust does not.
    (dict(excess_thrust_n=2., deflection_deg=19.49, steady_deg=22.2), "open",
     "The steady climb at the model's 15° limit, at 78% of full thrust, needs +22.20° elevon"),
    (dict(excess_thrust_n=2., deflection_deg=-4., steady_deg=ValueError("AVL trim unresolved")), "open",
     "The steady climb at the model's 15° limit is unresolved: AVL trim unresolved"),
    (ValueError("AVL trim unresolved"), "open", "No steady axial/normal force equilibrium"),
])
def test_climb_without_a_steady_solution_needs_a_trimmed_surplus_at_the_limit(held, status, reason):
    calls = []

    def trim(speed, mass_kg, cg, thrusts, *, climb=False, path_angle_deg=None, guess=None):
        calls.append((climb, path_angle_deg, sum(thrusts)))
        if climb:
            raise ValueError("No steady axial/normal force equilibrium at the given climb speed")
        assert path_angle_deg == 15.
        if isinstance(held, Exception):
            raise held
        thrust, surplus = sum(thrusts), held["excess_thrust_n"]
        pitch = held["deflection_deg"] if thrust == 9. else held.get("steady_deg", held["deflection_deg"])
        if isinstance(pitch, Exception):
            raise pitch
        return dict(climb_angle_deg=15., climb_rate_ms=9.5 * np.sin(radians(15.)), alpha_deg=5., deflection_deg=pitch,
                    thrust_forward_n=thrust, excess_thrust_n=thrust - 9. + surplus)

    model = SimpleNamespace(atmosphere=WARM, trim=trim)
    climb = _climb_screen(model, 9.)
    assert climb["status"] == status and reason in climb["reason"]
    assert any(direct for direct, _, _ in calls) is (status != "pass")
    assert calls.count((False, 15., 9.)) == 1
    # A bound below the criterion settles nothing.
    if status == "pass":
        calls.clear()
        short = _climb_screen(model, 9., climb_rate_min=3.)
        assert short["status"] == "open" and "does not settle" in short["reason"]
        assert calls[0] == (True, None, 9.)


def test_marginal_thrust_surplus_at_the_angle_limit_keeps_the_direct_climb():
    def trim(speed, mass_kg, cg, thrusts, *, climb=False, path_angle_deg=None, guess=None):
        thrust = sum(thrusts)
        if climb:
            return dict(climb_angle_deg=12., climb_rate_ms=2., alpha_deg=5., deflection_deg=-4.)
        return dict(climb_angle_deg=15., climb_rate_ms=speed * np.sin(radians(15.)), alpha_deg=5.,
                    deflection_deg=-4., thrust_forward_n=thrust, excess_thrust_n=thrust - 9. + .0001)

    result = _climb_screen(SimpleNamespace(atmosphere=WARM, trim=trim), 9.)
    assert result["status"] == "pass"
    assert result["value"] == 2.
    assert "climb_rate_lower_bound_ms" not in result
    assert result["climb"]["climb_angle_deg"] == 12.


def test_roll_authority_checks_both_signed_helix_targets_in_band(avl_path):
    candidate = _wing(airfoil="mh45", washout=3.)
    model = AVLTrimModel(FlyingWingAVL(candidate, avl_path), candidate.airplane, WARM, None)
    sample = model.trim(9., .70, (.15, 0., 0.), 0.)
    sample["ll_full"] = {"valid": True, "meshes": [{"deflection_deg": sample["deflection_deg"]}]}
    result = roll_authority_check(model, sample, {"wingtip_helix_min": .07}, TRAVEL, 2.)
    assert result["status"] == "pass"
    assert len(result["samples"]) == 6
    assert {row["helix"] for row in result["samples"]} == {-.07, .07}
    # The roll solve accepts a residual up to and including two units of AVL's last printed decimal.
    assert max(abs(row["roll_residual"]) for row in result["samples"]) <= 2e-5


def test_roll_setting_reuses_exact_endpoint_and_final_root_solves():
    calls = []

    def coefficients(speed, cg, alpha, pitch, *, roll, helix, cl):
        calls.append(roll)
        return {"Cl": roll**3 - helix, "Cl_roll": .5}

    model = SimpleNamespace(coefficients=coefficients)
    sample = {"speed_ms": 8., "cg_xyz_m": (.15, 0., 0.), "aircraft_cl": .4}
    resolved, row = roll_setting(model, sample, (0., -3., .07, -1., 1.))
    assert resolved and row["required_roll_deg"] == pytest.approx(.07**(1 / 3), abs=1e-4)
    assert -1. in calls and 1. in calls
    assert len(calls) == len(set(calls))


@pytest.mark.slow
def test_untwisted_tapered_wing_stalls_near_tip_and_washout_moves_station_inboard():
    study = _Study.__new__(_Study)
    study.out = HandLaunchResult()
    study.precomputed_stalls = {}
    study.stall_levels, study.stalls, study.launch_speeds = {}, {}, {}
    study.warm_day = "warm"
    quantities = {"stall_speed": {"stall_speed_max": 8.},
                  "stall_location": {"stall_semispan_max": .6, "elevon_section_lift_fraction_max": .9}}
    verdicts = []
    for washout in (0., 3.):
        study.rows = {"stall_speed": [], "stall_location": []}
        study.setup = SimpleNamespace(candidate=_wing(airfoil="mh45", taper=.3, washout=washout),
                                      quantities=quantities, launch_to_stall=1.2)
        study.stall("warm", WARM, dict(low=.70, expected=.70, high=.70))
        verdicts.append(_aggregate(study.rows["stall_location"], "Required flight evidence is missing"))
    straight, washed = verdicts
    assert straight["status"] == "fail" and straight["case"] == "warm"
    assert straight["critical_semispan_fraction"] > .85
    station_mm = abs(straight["critical_y"]) * 1000
    assert straight["reason"].startswith(f"warm: First stall at {station_mm:.1f} mm")
    assert straight["critical_station"]["airfoil"] in straight["reason"]
    assert washed["critical_semispan_fraction"] < straight["critical_semispan_fraction"]


def test_elliptical_loading_exponent():
    eta = np.linspace(.01, .99, 50)
    result = fit_loading_exponent(eta, 1.4 * np.sqrt(1 - eta**2))
    assert result["exponent"] == pytest.approx(.5, abs=.05)
    assert result["normalized_rms_error"] < .001


def test_untwisted_elliptical_planform_reports_near_elliptical_loading():
    tip_ratio = .05
    stations = np.sin(np.linspace(0., np.arccos(tip_ratio), 7))
    root_chord, semispan = .22, .6
    airfoil = asb.Airfoil("naca0012")
    sections = []
    for station in stations:
        chord = root_chord * np.sqrt(1 - station**2)
        controls = [asb.ControlSurface(name="elevon", hinge_point=.8)] if station > .6 else []
        sections.append(asb.WingXSec(xyz_le=[(root_chord - chord) / 4, station * semispan, 0.],
                                    chord=chord, airfoil=airfoil, control_surfaces=controls))
    airplane = asb.Airplane(wings=[asb.Wing(symmetric=True, xsecs=sections)])
    cruise = dict(cg_xyz_m=[root_chord / 4, 0., 0.], deflection_deg=0., speed_ms=18., alpha_deg=4.)
    result = span_loading(airplane, WARM, cruise)
    assert result["exponent"] == pytest.approx(.5, abs=.05)
    assert result["normalized_rms_error"] < .02


def test_ll_differential_elevons_change_circulation_and_reverse_roll():
    from planeopt.mvp_fw_flight import _ll, _ll_elevon_airplane, ll_elevon_roll

    airplane = _wing(airfoil="naca4412", washout=3.).bare_airplane
    cg = (.155, 0., 0.)
    sample = dict(speed_ms=12., cg_xyz_m=cg, alpha_deg=3., deflection_deg=-4.)
    original = _ll(airplane, 12., WARM, cg, 3., -4.)
    lattices = []
    for command in (0., 1., -1.):
        configured = _ll_elevon_airplane(airplane, -4., command)
        lattice = aero._lifting_line_model(configured, 12., 3., atmosphere=WARM,
                                          xyz_ref=cg, spanwise_resolution=8)
        result = lattice.run()
        y = lattice.vortex_centers[:, 1]
        assert len(np.unique(y.round(10))) == len(y)
        assert min(y) < 0 < max(y)
        lattices.append(lattice.vortex_strengths[np.argsort(y)])
        if command == 0.:
            assert result["Cl"] == pytest.approx(0., abs=1e-10)
            for key in ("CL", "CD", "Cm"):
                assert result[key] == pytest.approx(original[key], abs=1e-10)
    neutral, plus, minus = lattices
    assert plus == pytest.approx(minus[::-1], abs=1e-10)
    assert np.linalg.norm(plus - neutral) > .02

    coarse = ll_elevon_roll(airplane, WARM, sample, TRAVEL)
    fine = ll_elevon_roll(airplane, WARM, sample, TRAVEL, strips=16)
    assert -.006 < coarse["Cl_roll_per_deg"] < -.002
    assert coarse["Cl_roll_per_deg"] == pytest.approx(fine["Cl_roll_per_deg"], rel=.05)
    left, symmetric, right = coarse["samples"]
    assert left["Cl"] == pytest.approx(-right["Cl"], abs=1e-10)
    assert symmetric["Cl"] == pytest.approx(0., abs=1e-10)
    assert (right["right_elevon_deg"], right["left_elevon_deg"]) == (-3., -5.)


def test_cruise_tracks_ll_roll_at_real_avl_trim_and_marks_invalid_solver_open(avl_path, monkeypatch):
    import json

    candidate = _wing(airfoil="naca4412")
    model = AVLTrimModel(FlyingWingAVL(candidate, avl_path), candidate.airplane, WARM, None)
    sample = model.trim(12., .70, (.155, 0., 0.), 0.)
    study = _Study.__new__(_Study)
    study.setup = SimpleNamespace(candidate=candidate)
    study.out = SimpleNamespace(tracked={"ll_elevon_roll": {}, "I24": {}, "pitch_damping": {}})
    study.travel = TRAVEL
    study.add = lambda *args: None
    study.thresholds = lambda name: {}

    study.cruise("warm", "fixture", model, None, sample, {"reason": "No powered cruise"})
    tag = "warm fixture cruise"
    report = json.loads(json.dumps(study.out.tracked))
    roll = report["ll_elevon_roll"][tag]
    assert roll["status"] == "resolved"
    assert roll["pitch_deg"] == sample["deflection_deg"] != 0.
    assert roll["alpha_deg"] == sample["alpha_deg"]
    assert roll["Cl_roll_per_deg"] * sample["avl"]["Cl_roll"] > 0.
    assert report["I24"][tag]["elevon_yaw"]["Cl_delta_a_per_deg"] == sample["avl"]["Cl_roll"]

    def invalid(*args, **kwargs):
        raise ValueError("Nonfinite LL result")

    monkeypatch.setattr(aero, "_lifting_line_model", invalid)
    study.cruise("warm", "fixture", model, None, sample, {"reason": "No powered cruise"})
    assert study.out.tracked["ll_elevon_roll"][tag]["status"] == "open"
    assert study.out.tracked["ll_elevon_roll"][tag]["reason"] == "Nonfinite LL result"
