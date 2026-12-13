from pathlib import Path
from shutil import copy2
from types import SimpleNamespace

import numpy as np
import pytest
import yaml
from scipy.spatial.transform import Rotation
from typer.testing import CliRunner

from planeopt.atmosphere import STANDARD_ATMOSPHERE
from planeopt.cli import app
from planeopt.mvp_flight import ThrustInstallation, ground_departure, powered_trim
from planeopt.mvp_inputs import (
    SURFACE_MASS_PRESETS, Range, WorkbookError, apply_surface_mass_preset, catalog_mass_centres, evaluate_mass,
    read_workbook,
)
from planeopt.mvp_power import InstalledPower, catalog_parts


ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "designs/flying-wing-1"


def test_flying_wing_pack_cases_and_distributed_inertias():
    intent = yaml.safe_load((DESIGN / "intent.yaml").read_text(encoding="utf-8"))
    inputs = read_workbook(DESIGN / "workbook.xlsx", intent)
    assert inputs.gear is None and inputs.pod is None
    assert inputs.motor_ids == ("motor",)
    assert set(inputs.control_travel) == {"elevon_left", "elevon_right"}
    # Spec 1 (2026-12-11): regular-PLA outer panels, stamped by the preset tool.
    preset = "fw1-regular-pla-outer-panel-v1"
    rate, source = SURFACE_MASS_PRESETS[preset]
    assert rate == Range(1.5, 1.8, 2.15)
    assert inputs.parts["outer_panel"].rate == rate
    assert inputs.parts["outer_panel"].source == f"{preset} — {source}"
    assert {key: inputs.parts[key].rate for key in ("centre_section", "fin", "elevon")} == {
        "centre_section": Range(1.8, 2.5, 3.2), "fin": Range(0.95, 1.15, 1.4), "elevon": Range(0.95, 1.1, 1.35),
    }
    assert all(inputs.parts[key].source.startswith("Regular PLA, provisional (spec 1, 2026-12-11)")
               for key in ("centre_section", "fin", "elevon"))
    entries = catalog_parts(ROOT / "data/catalog")
    # Baseline power set (designer, 2026-12-12).
    motor, prop, esc = (inputs.parts[key].catalog_id for key in inputs.power_channels[0])
    assert (motor, prop, esc) == (
        "tmotor-mn2806-evo-650", "aero-naut-camcarbon-z-10x6-folding", "skywalker-20-mini")
    assert entries[esc]["continuous_current_a"] >= entries[motor]["continuous_current_a"]
    assert inputs.parts["esc"].envelope_xyz_m == pytest.approx([size / 1000 for size in entries[esc]["dimensions_mm"]])
    installed_catalog_ids = {part.catalog_id for part in inputs.parts.values() if part.mass_model == "catalog"}
    catalog_mass = {
        key: Range(*(part["mass_kg"][level] for level in ("low", "expected", "high")))
        for key, part in entries.items() if key in installed_catalog_ids and "mass_kg" in part
    }
    surfaces = {
        key: [(0.03, (0.17, -0.25, 0.0)), (0.03, (0.17, 0.25, 0.0))]
        for key in ("outer_panel", "centre_section", "fin", "elevon")
    }
    spars = {"wing_spar": [(0.45, (0.20, -0.25, 0.0)), (0.45, (0.20, 0.25, 0.0))]}
    forward, aft = [
        evaluate_mass(inputs, key, catalog_masses_kg=catalog_mass, catalog_mass_centres_m=catalog_mass_centres(entries),
                      surface_mass_elements=surfaces, spar_mass_elements=spars)
        for key in ("pack_forward", "pack_aft")
    ]
    assert not forward.missing and not aft.missing
    assert forward.mass_kg == aft.mass_kg
    assert (aft.cg_xyz_m[0] - forward.cg_xyz_m[0]) * forward.mass_kg == pytest.approx(
        catalog_mass["tattu-funfly-1300"].expected * .045
    )
    mass = {part.component_id: part.mass_kg for part in forward.components}
    # The receiver's station is its board corner, off the centreline. Its mass sits on it.
    cg_y = forward.cg_xyz_m[1]
    assert inputs.parts["receiver"].station_xyz_m[1] == -.0115 and abs(cg_y) < 1e-12
    y_squared = sum(mass[key] * (.25**2 + cg_y**2) for key in (*surfaces, *spars))
    y_squared += sum(part.mass_kg * ((part.mass_centre_xyz_m or (0, 0, 0))[1] - cg_y)**2
                     for part in forward.components if part.component_id not in (*surfaces, *spars))
    z_squared = sum(part.mass_kg * ((part.mass_centre_xyz_m or (0, 0, 0))[2] - forward.cg_xyz_m[2])**2
                    for part in forward.components)
    assert forward.inertia_kg_m2[0][0] == pytest.approx(y_squared + z_squared)
    assert np.min(np.linalg.eigvalsh(forward.inertia_kg_m2)) > 0
    assert aft.inertia_kg_m2[2][2] != forward.inertia_kg_m2[2][2]


def test_catalog_parts_act_at_their_envelope_centre_or_their_own_mass_centre():
    intent = yaml.safe_load((DESIGN / "intent.yaml").read_text(encoding="utf-8"))
    inputs = read_workbook(DESIGN / "workbook.xlsx", intent)
    entries = catalog_parts(ROOT / "data/catalog")
    masses = {key: Range(*(part["mass_kg"][level] for level in ("low", "expected", "high")))
              for key, part in entries.items() if "mass_kg" in part}

    def components(centres):
        result = evaluate_mass(inputs, "pack_forward", catalog_masses_kg=masses, catalog_mass_centres_m=centres)
        return {part.component_id: part for part in result.components}

    placed = components(catalog_mass_centres(entries))
    # The motor's frame origin lies inside its body, 13.7 mm aft of its mounting face at x 0.355 m.
    assert placed["motor"].station_xyz_m == (.3687, 0, .016)
    assert placed["motor"].mass_centre_xyz_m == pytest.approx((.3659, 0., .016))
    assert placed["receiver"].mass_centre_xyz_m == pytest.approx((.24, 0., -.000005))
    # The servo envelope reaches further out along the shaft than behind the case.
    for side, sign in (("left", -1), ("right", 1)):
        assert placed[f"servo_elevon_{side}"].mass_centre_xyz_m == pytest.approx((.213, sign * (.052 + .00361), 0.))
    # Parts without catalog geometry keep their mass at the station.
    for key in ("battery", "esc", "prop"):
        assert placed[key].mass_centre_xyz_m == placed[key].station_xyz_m

    entries["modalai-m0184"] = {**entries["modalai-m0184"], "centre_of_mass_mm": [10., 2., 0.]}
    assert components(catalog_mass_centres(entries))["receiver"].mass_centre_xyz_m == pytest.approx(
        (.2335, -.0095, -.0004))
    entries["modalai-m0184"]["centre_of_mass_mm"] = [10., float("nan"), 0.]
    with pytest.raises(ValueError, match="modalai-m0184 mass centre"):
        catalog_mass_centres(entries)


def test_motor_shaft_points_aft_along_the_workbook_thrust_line():
    intent = yaml.safe_load((DESIGN / "intent.yaml").read_text(encoding="utf-8"))
    motor = read_workbook(DESIGN / "workbook.xlsx", intent).parts["motor"]
    shaft = catalog_parts(ROOT / "data/catalog")[motor.catalog_id]["geometry_mm"]["output_shaft"]
    mounted = Rotation.from_euler("xyz", motor.rotation_xyz_deg, degrees=True)
    tip = mounted.apply(np.array(shaft["tip"]) / 1000) + motor.station_xyz_m
    assert mounted.apply(shaft["direction"]) == pytest.approx(-np.array(motor.thrust_axis_xyz))
    assert tip[1:] == pytest.approx(motor.thrust_point_xyz_m[1:])
    assert tip[0] < motor.thrust_point_xyz_m[0]


def test_surface_mass_preset_is_reusable_in_another_study(tmp_path):
    from openpyxl import load_workbook

    design = ROOT / "designs/sae-adv-2027"
    intent = yaml.safe_load((design / "intent.yaml").read_text(encoding="utf-8"))
    path = tmp_path / "workbook.xlsx"
    copy2(design / "workbook.xlsx", path)
    original = read_workbook(path, intent)
    preset = "utat-lwpla-outer-panel-v1"
    runner = CliRunner()
    command = ["apply-surface-mass-preset", str(path)]

    original_bytes = path.read_bytes()
    result = runner.invoke(app, [*command, "wing_spar", preset])
    assert result.exit_code != 0 and "requires a surface model" in result.output
    assert path.read_bytes() == original_bytes

    result = runner.invoke(app, [*command, "wing_print", preset])
    assert result.exit_code == 0, result.output
    updated = read_workbook(path, intent)
    assert updated.parts["tail_print"] == original.parts["tail_print"]
    wing = updated.parts["wing_print"]
    assert wing.rate == Range(0.72, 0.85, 1.02)
    assert preset in wing.source

    def wing_mass(inputs, level="expected"):
        result = evaluate_mass(inputs, "empty", mass_level=level, surface_areas_m2={wing.geometry_key: 0.20})
        return next(part for part in result.components if part.component_id == "wing_print")

    assert [wing_mass(updated, level).mass_kg for level in ("low", "expected", "high")] == pytest.approx(
        [0.144, 0.170, 0.204]
    )
    assert preset in wing_mass(updated).source

    with path.open("rb") as file:
        book = load_workbook(file)
    row = next(row for row in book["Parts"].iter_rows() if row[0].value == "wing_print")
    columns = {cell.value: cell.column - 1 for cell in book["Parts"][1]}
    row[columns["measured_mass"]].value = 0.181
    row[columns["measurement_source"]].value = "Scale reading"
    row[columns["rate_expected"]].value = 0.87
    book.save(path)
    book.close()
    result = runner.invoke(app, [*command, "wing_print", preset])
    assert result.exit_code == 0, result.output
    measured = wing_mass(read_workbook(path, intent))
    assert measured.mass_kg == pytest.approx(0.181)
    assert measured.source == "Scale reading"


def test_surface_mass_preset_keeps_intervening_workbook_edit(tmp_path, monkeypatch):
    from openpyxl import Workbook

    path = tmp_path / "workbook.xlsx"
    copy2(ROOT / "designs/sae-adv-2027/workbook.xlsx", path)
    save = Workbook.save
    edited = (DESIGN / "workbook.xlsx").read_bytes()

    def save_after_other_edit(book, target):
        save(book, target)
        path.write_bytes(edited)

    monkeypatch.setattr(Workbook, "save", save_after_other_edit)
    with pytest.raises(WorkbookError, match="changed while applying the preset"):
        apply_surface_mass_preset(path, "wing_print", "utat-lwpla-outer-panel-v1")
    assert path.read_bytes() == edited


def test_renamed_pack_cases_keep_workbook_station_rules(tmp_path):
    from openpyxl import load_workbook

    intent = yaml.safe_load((DESIGN / "intent.yaml").read_text(encoding="utf-8"))
    path = tmp_path / "workbook.xlsx"
    book = load_workbook(DESIGN / "workbook.xlsx")
    sheet = book["Mass cases"]
    # The case names deliberately sort in reverse physical order.
    names = {"pack_forward": "z-front", "pack_aft": "a-rear"}
    intent["mass_cases"] = list(reversed(tuple(names.values())))
    for cell in sheet["A"]:
        if cell.value in names:
            cell.value = names[cell.value]
    book.save(path)
    book.close()
    inputs = read_workbook(path, intent)
    assert inputs.cases["z-front"].placements["battery"][0] < inputs.cases["a-rear"].placements["battery"][0]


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


def test_every_folding_propeller_is_approved_with_the_fw1_power_set():
    entries = catalog_parts(ROOT / "data/catalog")
    motor, esc, pack = "tmotor-mn2806-evo-650", "skywalker-20-mini", "tattu-funfly-1300"
    folding = {key for key, entry in entries.items() if entry.get("folding") is True}
    assert folding == {f"aero-naut-camcarbon-{size}-folding"
                       for size in ("8x4", "z-9x5", "9x6", "z-10x6", "10x8", "11x6")}
    for propeller in folding:
        power = InstalledPower.from_catalog(entries, [(motor, propeller, esc)], pack, usable_energy_multiplier=.8)
        assert power.proposal_ids == ()
        # The delegation screens each one from a candidate's speeds and drag, without a workbook edit or export.
        screen = InstalledPower.from_catalog(entries, [(motor, propeller, esc)], pack, usable_energy_multiplier=.8,
                                             table_above_range="hold_top_re")
        cruise = screen.operating_point(12., STANDARD_ATMOSPHERE, required_thrust_n=.6, auxiliary_power_w=2.)
        assert cruise["thrust_n"] == pytest.approx(.6) and not cruise["violations"]
        for speed in (0., 9.2):
            fresh = screen.operating_point(speed, STANDARD_ATMOSPHERE, open_circuit_v=16.8, auxiliary_power_w=2.)
            assert 0 < fresh["duty_fraction"] <= 1 + 1e-7 and fresh["margins"]["motor_input_w"] >= -1e-6
    propeller = "aero-naut-camcarbon-z-10x6-folding"
    for channel, battery, proposed in (
        (("kde2315xf-965", propeller, esc), pack, "kde2315xf-965"),
        ((motor, "apc-9x6e", esc), pack, "apc-9x6e"),
        ((motor, propeller, "skywalker-30-mini"), pack, "skywalker-30-mini"),
        ((motor, propeller, esc), "cnhl-3000", "cnhl-3000"),
    ):
        with pytest.raises(ValueError, match=f"^Designer approval pending for {proposed}$"):
            InstalledPower.from_catalog(entries, [channel], battery, usable_energy_multiplier=.8)


def test_mixed_channels_share_pack_and_keep_ordered_asymmetric_motor_loads():
    entries = catalog_parts(ROOT / "data/catalog")
    channels = [
        ("cobra-2808-30", "apc-8x4e", "skywalker-20-mini"),
        ("cobra-2814-16", "apc-9x6e", "skywalker-40"),
    ]
    power = InstalledPower.from_catalog(entries, channels, "tattu-funfly-1300",
                                        usable_energy_multiplier=.8, allow_proposed=True,
                                        variations={("cobra-2814-16", "resistance_ohm"): "high"})
    speed = 7.
    available = power.operating_point(speed, STANDARD_ATMOSPHERE, auxiliary_power_w=2.)
    ideal_thrust = 0.8 * available["thrust_n"]
    state = power.operating_point(speed, STANDARD_ATMOSPHERE, required_thrust_n=ideal_thrust,
                                  auxiliary_power_w=2.)
    assert state["violations"] == []
    assert sum(state["motor_thrusts_n"]) == pytest.approx(ideal_thrust)
    assert abs(np.diff(state["motor_thrusts_n"])[0]) > 0.5
    bus_power = sum(motor["electrical_power_w"] for motor in state["motor_operating_points"]) + 2.
    assert bus_power == pytest.approx(state["pack_voltage_v"] * state["pack_current_a"])
    assert state["pack_voltage_v"] == pytest.approx(
        state["open_circuit_v"] - power.resistance_ohm * state["pack_current_a"]
    )
    installation = ThrustInstallation.from_motors([
        ((-1, 0, 0), (.4, -.2, .02)), ((-.8, 0, .6), (.4, .2, .01)),
    ])
    force, moment = installation.loads(state["motor_thrusts_n"], (.1, 0, 0))
    left, right = state["motor_thrusts_n"]
    assert force.sum(axis=0) == pytest.approx((-left - .8 * right, 0., .6 * right))
    assert moment.sum(axis=0)[1] == pytest.approx(-.02 * left - .188 * right)

    model = SimpleNamespace(
        airplane=SimpleNamespace(s_ref=.5, c_ref=.25),
        atmosphere=STANDARD_ATMOSPHERE, installation=installation,
        loads=lambda speed, alpha, deflection, cg, **_: {
            "lift_n": 5. + alpha, "drag_n": .65 * ideal_thrust, "pitch_nm": .1 * deflection,
        },
    )
    trim = powered_trim(model, power, speed, 1., (.1, 0, 0), auxiliary_power_w=2.)
    assert trim["power_issue"] is None
    assert trim["axial_force_residual_n"] == pytest.approx(0., abs=1e-7)
    assert trim["pitch_residual_nm"] == pytest.approx(0., abs=1e-7)
    assert trim["normal_force_residual_n"] == pytest.approx(0., abs=1e-7)
    thrusts = trim["power"]["motor_thrusts_n"]
    assert abs(thrusts[0] - thrusts[1]) > .5
    assert trim["motor_forces_xyz_n"][0] == pytest.approx((-thrusts[0], 0., 0.))
    roll = ground_departure(model, power, 1., speed, 0., .03, stations=3,
                            auxiliary_power_w=2., liftoff_to_stall=1.)
    assert roll["reached_liftoff"]
    assert roll["esc_rating"] in {"continuous", "peak"}


def test_w1_span_cap_is_read_from_the_intent():
    from planeopt.mvp_evaluate import parse_requirements

    intent = yaml.safe_load((DESIGN / "intent.yaml").read_text(encoding="utf-8"))
    w1, = (spec for spec in intent["requirements"] if spec["id"] == "W1")
    assert w1["numbers"]["projected_span_max"] == {
        "value": 1.3, "unit": "m",
        "source": "Designer 2026-12-13: back to 1.30 (spec 1, 2026-12-11) after spec 2 raised it to 1.50 on 2026-12-12; 1.20 before spec 1"}
    requirements, quantities = parse_requirements(intent)
    assert requirements["W1"] == ("print_fit",)
    assert quantities["print_fit"] == {"projected_span_min": 1.0, "projected_span_max": 1.3, "build_volume_mm": 256}
