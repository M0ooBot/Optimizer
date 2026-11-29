from dataclasses import replace
from pathlib import Path

import aerosandbox as asb
import numpy as np
import pytest
import yaml

from planeopt.mvp_flight import (
    GRAVITY,
    LongitudinalModel,
    ThrustInstallation,
    evaluate_flight_case,
    powered_trim,
    ground_departure,
    rotation_check,
)
from planeopt.mvp_evaluate import flight_policy, requirement_values
from planeopt.mvp_inputs import LandingGear, Range, evaluate_mass, read_workbook
from planeopt.mvp_power import TwinPower, catalog_parts

INTENT = yaml.safe_load((Path(__file__).resolve().parents[1] / "designs/sae-adv-2027/intent.yaml").read_bytes())
POLICY = flight_policy(INTENT["flight_cases"], requirement_values({r["id"]: r for r in INTENT["requirements"]}))


def run_flight(*args, **kwargs):
    return evaluate_flight_case(*args, **(POLICY[3] | {"liftoff_pitch_deg": 8.} | kwargs))


MOTORS = [((-1., 0., 0.), (.02, y, .02)) for y in (-.45, .45)]
PIVOT = (.13, 0., -.14)
GEAR = LandingGear(
    "tricycle", (.13, -.2, -.14), (.13, .2, -.14), (-.1, 0., -.14),
    PIVOT, 2., Range(.001, .0013, .002), Range(.025, .035, .05), "test fixture",
)


@pytest.fixture(scope="module")
def power():
    entries = catalog_parts(Path(__file__).resolve().parents[1] / "data" / "catalog")
    return TwinPower.from_catalog(
        entries, "cobra-2808-30", "apc-8x4e", "skywalker-20-mini", "tattu-funfly-1300",
        allow_proposed=True, usable_energy_multiplier=POLICY[0],
    )


def airplane(chord=.26):
    control = asb.ControlSurface(name="ruddervator", hinge_point=.65)
    wing = asb.Wing(
        name="main",
        symmetric=True,
        xsecs=[
            asb.WingXSec(chord=chord, airfoil=asb.Airfoil("naca2412")),
            asb.WingXSec(xyz_le=[.03, 1., .02], chord=chord * .8,
                         twist=-1., airfoil=asb.Airfoil("naca2412")),
        ],
    )
    tail = asb.Wing(
        name="V-tail",
        symmetric=True,
        xsecs=[
            asb.WingXSec(xyz_le=[.66, 0., .04], chord=.14,
                         airfoil=asb.Airfoil("naca0012"), control_surfaces=[control]),
            asb.WingXSec(xyz_le=[.69, .26, .17], chord=.10, airfoil=asb.Airfoil("naca0012")),
        ],
    )
    return asb.Airplane(wings=[wing, tail])


def test_raising_motors_changes_powered_trim_and_moment_by_force_times_arm(power):
    plane = airplane()
    cg = (.10, .015, .02)
    raise_m = .045
    base = LongitudinalModel(plane, ThrustInstallation.from_motors(MOTORS))
    raised = LongitudinalModel(plane, ThrustInstallation.from_motors(
        (axis, (x, y, z + raise_m)) for axis, (x, y, z) in MOTORS
    ))
    normal_trim, high_trim = [powered_trim(model, power, 11., 1.588, cg) for model in (base, raised)]
    assert normal_trim["thrust_pitch_nm"] == pytest.approx(0.)
    assert high_trim["thrust_pitch_nm"] == pytest.approx(-high_trim["thrust_n"] * raise_m, rel=.02)
    for point in (normal_trim, high_trim):
        assert point["normal_force_residual_n"] == pytest.approx(0., abs=1e-5)
        assert point["axial_force_residual_n"] == pytest.approx(0., abs=1e-5)
        assert point["pitch_residual_nm"] == pytest.approx(0., abs=1e-5)
        assert point["static_margin"] is not None
        assert point["cg_xyz_m"] == list(cg)
    # Independent benchmark: 0.723 N forward at a 45 mm arm gives -0.0325 N m.
    assert high_trim["thrust_pitch_nm"] == pytest.approx(-.0325, rel=.02)
    assert high_trim["deflection_deg"] < normal_trim["deflection_deg"] - .1


def test_canted_installation_uses_full_xyz_reference():
    cant = np.radians(7.)
    motors = [
        ((-np.cos(cant), 0., np.sin(cant)), (.032, y, .054)) for y in (-.45, .45)
    ]
    forces, moments = ThrustInstallation.from_motors(motors).loads(6., (.14, .08, -.02))
    for (axis, (x, y, z)), force, moment in zip(motors, forces, moments, strict=True):
        assert force == pytest.approx(np.multiply(axis, 3.))
        assert moment[0] == pytest.approx((y - .08) * force[2])
        assert moment[1] == pytest.approx((z + .02) * force[0] - (x - .14) * force[2])
        assert moment[2] == pytest.approx(-(y - .08) * force[0])


def test_forward_cg_crosses_rotation_limit_and_reports_governing_term():
    plane = airplane()
    model = LongitudinalModel(plane, ThrustInstallation.from_motors(MOTORS))
    inputs = {"ground_pitch_deg": 2., "liftoff_ms": 8., "full_thrust_n": 8.,
              "pitch_travel_deg": 25.}
    aft = rotation_check(model, 1.588, (.123, 0., .0), PIVOT, **inputs)
    forward = rotation_check(model, 1.588, (.075, 0., .0), PIVOT, **inputs)
    assert aft["can_rotate"]
    assert not forward["can_rotate"]
    assert forward["margin_nm"] == pytest.approx(sum(forward["terms_nm"].values()))
    assert forward["terms_nm"]["weight about main-wheel contact (forward CG)"] < (
        aft["terms_nm"]["weight about main-wheel contact (forward CG)"]
    )
    assert forward["governing_term"] in forward["terms_nm"]
    assert forward["forward_cg_limit_x_m"] == pytest.approx(aft["forward_cg_limit_x_m"], abs=1e-7)
    assert forward["cg_xyz_m"][0] < forward["forward_cg_limit_x_m"] < aft["cg_xyz_m"][0]


def test_small_wing_fails_r11_and_names_critical_station(power):
    result = run_flight(
        airplane(.12), 1.588, (.09, 0., .015), power, MOTORS, GEAR,
        cruise_speed_ms=14.5, fast_speed_ms=16., pitch_travel_deg=(-25., 30.), approach_s=20.,
        ground_stations=7,
    )
    r11 = result["requirements"]["R11"]
    assert result["stall"]["first_section_validated"]
    assert r11["status"] == "fails"
    assert r11["margin"] == pytest.approx(min(7 - result["stall"]["v_stall_ms"],
                                            9.1 - result["stall"]["approach_speed_ms"]))
    assert r11["critical_station"]["surface"] == "main"
    station = r11["critical_station"]["index"]
    assert r11["critical_station"]["xyz_m"][1] == pytest.approx(result["stall"]["stations_y"][station])
    assert result["stall"]["stations_cl_at_stall"][station] == pytest.approx(
        result["stall"]["stations_cl_max"][station], rel=.001)
    assert "station" in r11["reason"]
    assert result["stall"]["approach_speed_ms"] == pytest.approx(1.3 * result["stall"]["v_stall_ms"])
    roll = result["ground"]
    speed = .7 * roll["liftoff_ms"]
    angle = np.radians(GEAR.ground_pitch_deg)
    model = LongitudinalModel(
        airplane(.12), ThrustInstallation.from_motors(MOTORS),
        gear_drag_area_m2=GEAR.drag_area_m2.expected,
    )
    loading = model.loads(speed, GEAR.ground_pitch_deg, 0., PIVOT)
    thrust = power.operating_point(speed, model.atmosphere)["thrust_n"]
    normal = max(0., 1.588 * GRAVITY - loading["lift_n"] - thrust * np.sin(angle))
    net_force = thrust * np.cos(angle) - loading["drag_n"] - GEAR.rolling_friction.expected * normal
    hand_distance = 1.588 * roll["liftoff_ms"]**2 / (2 * net_force)
    assert roll["distance_m"] == pytest.approx(hand_distance, rel=.1)
    assert set(result["trims"]) == {"slow", "cruise", "fast"}
    assert result["mission"]["energy_wh"] > 0.
    assert sum(s["time_s"] for s in result["mission"]["segments"].values()) == pytest.approx(240.)
    assert result["requirements"]["R4"]["margin"] == pytest.approx(
        power.reserve_energy_wh - result["mission"]["energy_wh"]
    )


def test_pack_current_limit_reduces_takeoff_thrust_and_roll_remains_feasible(power):
    limited = replace(power, pack_current_a=5.)
    result = run_flight(
        airplane(), 1.588, (.1, 0., .015), limited, MOTORS, GEAR,
        cruise_speed_ms=10., fast_speed_ms=14., pitch_travel_deg=25., approach_s=20.,
        ground_stations=7, checks={"R3", "R4"},
    )
    assert result["ground"]["reached_liftoff"]
    assert result["ground"]["peak_current_a"] == pytest.approx(limited.pack_current_a)
    assert result["requirements"]["R3"]["status"] == "passes"
    assert any("pack_cell_rating_a" in p["limits"] for p in result["ground"]["limiting_points"])
    assert not result["ground"]["power_violations"]



def test_payload_station_changes_powered_trim_at_fixed_mass(power):
    path = Path(__file__).resolve().parents[1] / "designs" / "sae-adv-2027" / "workbook.xlsx"
    inputs = read_workbook(path)
    # Complete the draft with fixed benchmark stations in the test plane's datum.
    inputs = replace(inputs, parts={
        key: replace(part, station_xyz_m=(.095, 0., .025)) for key, part in inputs.parts.items()
    })
    motors = [inputs.parts[key] for key in ("motor_left", "motor_right")]
    model = LongitudinalModel(airplane(), ThrustInstallation.from_motors(motors))
    payload_kg = .25
    positions = [(.03, 0., .005), (.19, 0., .035)]
    masses, trims = [], []
    loaded = inputs.cases["loaded"]
    for station in positions:
        changed = replace(inputs, cases={
            **inputs.cases,
            "loaded": replace(loaded, placements={**loaded.placements, "payload": station}),
        })
        mass = evaluate_mass(
            changed, "loaded", payload_kg=payload_kg,
            surface_areas_m2={"wing": .5, "tail": .10},
            spar_lengths_m={"wing_spar": 1.2, "tail_spar": .4},
            spar_stock_linear_mass_kg_m={"wing_spar": Range(.02, .025, .03)},
        )
        assert not mass.missing
        masses.append(mass)
        trim = powered_trim(model, power, 11., mass.mass_kg, mass.cg_xyz_m)
        assert trim["power_issue"] is None
        trims.append(trim)

    first, second = masses
    assert first.mass_kg == pytest.approx(second.mass_kg)
    expected_shift = payload_kg * (np.array(positions[1]) - positions[0]) / first.mass_kg
    assert np.array(second.cg_xyz_m) - first.cg_xyz_m == pytest.approx(expected_shift)
    assert abs(trims[0]["deflection_deg"] - trims[1]["deflection_deg"]) > .1


def test_full_throttle_benchmark_classifies_partial_duty_fit_failure(power):
    result = run_flight(
        airplane(), 1.35, (.10, 0., .015), power, MOTORS, GEAR,
        cruise_speed_ms=24., fast_speed_ms=25., pitch_travel_deg=25., approach_s=20.,
        climb_speed_ms=11., drag_factor=16., ground_stations=5, checks={"R4"},
    )
    cruise = result["trims"]["cruise"]
    assert result["trims"]["slow"]["power_issue"] is None
    assert cruise["power"] is None
    assert cruise["power_limit_confirmed"]
    assert cruise["thrust_margin_n"] == pytest.approx(
        cruise["full_throttle"]["thrust_n"] - cruise["thrust_n"]
    )
    assert cruise["thrust_margin_n"] < 0.
    assert result["requirements"]["R4"]["status"] == "fails"
    assert "exceeds full-throttle thrust" in result["requirements"]["R4"]["reason"]

    low_drag = LongitudinalModel(
        airplane(), ThrustInstallation.from_motors(MOTORS), drag_factor=.02,
    )
    low = powered_trim(low_drag, power, 11., 1.35, (.10, 0., .015))
    assert low["power"] is None
    assert low["thrust_margin_n"] > 0.
    assert not low["power_limit_confirmed"]
    assert "outside the fitted propeller domain" in low["power_issue"]


def test_ground_support_accounts_for_pitch_height_and_which_end_has_one_wheel():
    angles = dict(liftoff_pitch_deg=8., minimum_angle_deg=8.)
    gear = replace(GEAR, ground_pitch_deg=0.)
    assert gear.longitudinal_support((.10, 0, .0), **angles)["margin"] == pytest.approx(.03)
    assert gear.longitudinal_support((.15, 0, .0), **angles)["status"] == "fails"
    assert gear.longitudinal_support(None, **angles)["status"] == "cannot assess"
    pitched = replace(gear, ground_pitch_deg=10.)
    assert pitched.longitudinal_support((.12, 0, .0), **angles)["tip_back_margin_deg"] < 0.
    taildragger = replace(gear, layout="taildragger", steerable_xyz_m=(.5, 0, -.14))
    assert taildragger.longitudinal_support((.20, 0, 0), **angles)["status"] == "passes"


def test_declared_approach_limit_and_liftoff_ratio_reach_real_flight(power):
    cfg = dict(checks={"R3", "R11"}, approach_to_stall=1.4, liftoff_to_stall=1.2,
               stall_max_ms=50., approach_speed_max_ms=4., ground_stations=5)
    r = run_flight(airplane(), 1.3, (.1, 0., .02), power, MOTORS, GEAR, **cfg)
    stall = r["stall"]["v_stall_ms"]
    assert r["requirements"]["R11"]["status"] == "fails"
    assert "approach" in r["requirements"]["R11"]["reason"].lower()
    assert r["stall"]["approach_speed_ms"] == pytest.approx(1.4 * stall)
    assert r["ground"]["liftoff_ms"] == pytest.approx(1.2 * stall)


def test_rotation_transfers_scaled_drag_and_pod_drag_to_the_pivot():
    plane = airplane()
    model = LongitudinalModel(plane, ThrustInstallation.from_motors(MOTORS))
    pod = {"length_m": .4, "wetted_area_m2": .15, "form_factor": 1.3}
    def rotate(m):
        return rotation_check(m, 1.35, (.1, 0., .02), PIVOT, 0., 9., 8., 25.)["margin_nm"]
    baseline = rotate(model)
    assert rotate(replace(model, drag_factor=1.15)) > baseline
    assert rotate(replace(model, bodies=(pod,))) > baseline


def test_mission_energy_charges_auxiliary_load_pack_loss_and_caps_climb(power):
    cfg = dict(approach_s=20., climb_speed_ms=13., fast_speed_ms=17., cruise_speed_ms=14.,
               ground_stations=5, checks={"R4"})
    def run(aux, angle):
        return run_flight(airplane(), 1.35, (.10, 0., .015), power, MOTORS, GEAR,
                                    avionics_power_w=aux, climb_angle_max_deg=angle, **cfg)
    baseline = run(0., 10.)["mission"]
    flight = run(5., 10.)
    loaded = flight["mission"]
    assert loaded["climb_angle_deg"] == pytest.approx(10.)
    assert loaded["climb_power_point"]["duty_fraction"] < 1.
    assert loaded["climb_power_point"]["pack_loss_w"] > 0.
    assert loaded["energy_wh"] - baseline["energy_wh"] >= 5 * 240 / 3600
    for name, point in (("climb", loaded["climb_power_point"]), ("circuits", flight["trims"]["cruise"]["power"]),
                        ("approach", flight["trims"]["slow"]["power"])):
        segment = loaded["segments"][name]
        hours = segment["time_s"] / 3600
        delivered_wh = point["pack_voltage_v"] * point["pack_current_a"] * hours
        assert segment["energy_wh"] - delivered_wh == pytest.approx(point["pack_current_a"]**2 * power.resistance_ohm * hours)


def test_burst_rating_requires_the_integrated_roll_to_fit_its_duration(power):
    model = LongitudinalModel(airplane(), ThrustInstallation.from_motors(MOTORS))
    short = replace(power, esc_peak_duration_s=.01,
                    train=replace(power.train, esc_continuous_current_a=8.))
    long = replace(short, esc_peak_duration_s=20.)
    def run(pack):
        return ground_departure(model, pack, 1.35, 7., 2., .035, stations=7, liftoff_to_stall=POLICY[3]["liftoff_to_stall"])
    continuous, burst = run(short), run(long)
    assert continuous["esc_rating"] == "continuous"
    assert continuous["peak_trial"]["modeled_time_s"] > .01
    assert burst["esc_rating"] == "peak"
    assert burst["time_s"] <= 20.
    assert burst["distance_m"] < continuous["distance_m"]


@pytest.mark.parametrize(("layout", "cg_x", "single_x", "mode"), [
    ("tricycle", .129, -.1, "tip-back"),
    ("taildragger", .131, .5, "nose-over"),
])
def test_main_wheel_stability_requires_rotation_clearance(layout, cg_x, single_x, mode):
    gear = replace(GEAR, layout=layout, ground_pitch_deg=0., steerable_xyz_m=(single_x, 0., -.14))
    result = gear.longitudinal_support((cg_x, 0., 0.), liftoff_pitch_deg=11., minimum_angle_deg=8.)
    assert result["status"] == "fails" and result["units"] == "deg"
    assert result["stability_mode"] == mode
    assert result["required_angle_deg"] == 11.
    assert result["margin"] == pytest.approx(np.degrees(np.arctan(.001 / .14)) - 11.)


@pytest.mark.parametrize("motor_height, expected", [(.02, "fails"), (-.16, "cannot assess")])
def test_high_lift_rotation_preserves_ground_failure_or_conditional_liftoff(power, motor_height, expected):
    motors = [(axis, (x, y, motor_height)) for axis, (x, y, z) in MOTORS]
    result = run_flight(airplane(), 1.35, (.115, 0., .015), power, motors, GEAR,
                        checks={"R6"}, r6_components={"rotation"}, pitch_travel_deg=25.)
    row, rotation = result["requirements"]["R6"], result["rotation"]
    assert rotation["ground_attitude_cl"] < rotation["ll_reliable_cl"] < rotation["required_aircraft_cl"]
    assert row["status"] == expected
    if expected == "cannot assess":
        assert rotation["margin_nm"] > 0 and "CL" in row["reason"]
    else:
        assert rotation["margin_nm"] < 0


def test_high_cl_approach_cannot_certify_trim_or_mission(power):
    flight = run_flight(airplane(), 1.35, (.10, 0., .015), power, MOTORS, GEAR, approach_to_stall=1.02,
                        cruise_speed_ms=12., fast_speed_ms=14., pitch_travel_deg=25., approach_s=20.,
                        checks={"R5", "R4", "R6"}, r6_components={"slow"}, ground_stations=5)
    assert "reliability limit" in flight["errors"]["slow"]
    assert flight["requirements"]["R5"]["components"]["slow"]["status"] == "cannot assess"
    assert flight["requirements"]["R6"]["status"] == "cannot assess"
    assert flight["requirements"]["R4"]["status"] == "cannot assess"


def test_support_uses_main_contacts_even_when_rotation_pivot_is_offset():
    gear = replace(GEAR, ground_pitch_deg=0., pivot_xyz_m=(.2, 0, -.14))
    result = gear.longitudinal_support((.15, 0., 0.), liftoff_pitch_deg=8., minimum_angle_deg=8.)
    assert result["status"] == "fails" and result["margin"] == pytest.approx(-.02)


@pytest.mark.parametrize(("cg_x", "expected"), [(.129, "fails"), (.09, "cannot assess")])
def test_missing_liftoff_pitch_preserves_known_minimum_gear_clearance(cg_x, expected):
    result = replace(GEAR, ground_pitch_deg=0.).longitudinal_support(
        (cg_x, 0., 0.), liftoff_pitch_deg=None, minimum_angle_deg=8.)
    assert result["status"] == expected


@pytest.mark.parametrize("limited", [False, True])
def test_static_margin_rejects_out_of_range_held_trim_sample(power, limited):
    if limited:
        power = replace(power, pack_current_a=1.)
    flight = run_flight(airplane(), 1.35, (.10, 0., .015), power, MOTORS, GEAR,
                        approach_to_stall=1.25, cruise_speed_ms=12., fast_speed_ms=14.,
                        pitch_travel_deg=25., checks={"R5"})
    slow = flight["trims"]["slow"]
    assert slow["aircraft_cl"] < slow["ll_reliable_cl"]
    row = flight["requirements"]["R5"]["components"]["slow"]
    if limited:
        assert slow["power_limit_confirmed"]
        assert row["status"] == "fails" and "pack_cell_rating_a" in row["reason"]
    else:
        assert row["status"] == "cannot assess" and "CL" in row["reason"]
