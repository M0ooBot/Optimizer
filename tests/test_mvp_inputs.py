from dataclasses import replace
from pathlib import Path

import pytest
from openpyxl import load_workbook

from planeopt.mvp_inputs import Range, WorkbookError, evaluate_mass, read_workbook

WORKBOOK = Path(__file__).resolve().parents[1] / "designs" / "sae-adv-2027" / "workbook.xlsx"
GEOMETRY = {
    "surface_areas_m2": {"wing": 0.5, "tail": 0.10},
    "spar_lengths_m": {"wing_spar": 1.2, "tail_spar": 0.4},
    "spar_stock_linear_mass_kg_m": {"wing_spar": Range(0.02, 0.025, 0.03)},
}


def edit_workbook(tmp_path, sheet, changes):
    path = tmp_path / "workbook.xlsx"
    book = load_workbook(WORKBOOK)
    for cell, value in changes.items():
        book[sheet][cell] = value
    book.save(path)
    book.close()
    return path


def completed_inputs():
    inputs = read_workbook(WORKBOOK)
    # Invented positions here are test fixtures, in SI units.
    parts = {
        key: replace(part, station_xyz_m=(0.30, 0.02, 0.04)) if part.station_xyz_m is None else part
        for key, part in inputs.parts.items()
    }
    return replace(inputs, parts=parts)


def test_read_only_draft_has_gear_and_known_poses():
    original = WORKBOOK.read_bytes()
    inputs = read_workbook(WORKBOOK)
    assert set(inputs.cases) == {"empty", "loaded"}
    assert set(inputs.cases["empty"].placements) == set(inputs.parts) - {"payload"}
    assert set(inputs.cases["loaded"].placements) == set(inputs.parts)
    assert inputs.parts["motor_left"].catalog_id == "cobra-2808-30"
    assert inputs.parts["motor_left"].thrust_axis_xyz == (-1, 0, 0)
    assert inputs.gear.layout == "tricycle"
    assert inputs.gear.pivot_xyz_m == (0.32, 0, -0.12)
    assert inputs.gear.drag_coefficient(0.50) == pytest.approx(0.008)
    assert inputs.gear.rolling_friction.expected == 0.035
    result = evaluate_mass(inputs, "empty")
    assert result.mass_kg is None
    assert "wing_print: mass inputs" in result.missing
    with_geometry = evaluate_mass(inputs, "empty", **GEOMETRY)
    assert with_geometry.mass_kg is not None
    assert with_geometry.cg_xyz_m is None
    assert "tail_boom: CG station" in with_geometry.missing
    assert WORKBOOK.read_bytes() == original


@pytest.mark.parametrize(
    ("sheet", "changes", "message"),
    [
        ("Parts", {"D2": "lb"}, r"Parts!D2 requires unit 'kg'"),
        ("Parts", {"AI2": "rad"}, r"Parts!AI2 requires unit 'deg'"),
        ("Parts", {"AG15": "aileron_right"}, "requires 'aileron_left' for this servo"),
        ("Parts", {"AH15": "trailing_edge_up"}, "requires 'trailing_edge_down'"),
        ("Parts", {"AI15": None}, "requires both travel limits"),
        ("Parts", {"AJ15": -5}, "requires both travel limits"),
        ("Parts", {"AK15": None}, "requires text"),
        ("Parts", {"AG3": "aileron_left"}, "reserved for an aileron or ruddervator servo row"),
        ("Parts", {"A4": "wing_print"}, "duplicates component"),
        ("Parts", {"H3": 0.1}, "requires a mass and measurement source together"),
        ("Parts", {"D9": 1.0}, "requires 0 <= low <= expected <= high"),
        ("Parts", {"D9": "=E9"}, "requires a literal input"),
        ("Parts", {"S11": 0.5}, "requires a forward-pointing unit vector"),
        ("Parts", {"J7": None}, "requires all three values together"),
        ("Landing gear", {"A3": "bicycle"}, "requires tricycle or taildragger"),
        ("Mass cases", {"B4": "wing_print"}, "unknown or duplicate component"),
        ("Mass cases", {"C3": False}, "must include everything except payload"),
    ],
)
def test_workbook_rejects_malformed_inputs(tmp_path, sheet, changes, message):
    with pytest.raises(WorkbookError, match=message):
        read_workbook(edit_workbook(tmp_path, sheet, changes))


def test_workbook_preserves_estimates_with_measured_mass(tmp_path):
    path = edit_workbook(tmp_path, "Parts", {"H11": 0.082, "I11": "Test fixture scale"})
    inputs = read_workbook(path)
    motor = inputs.parts["motor_left"]
    assert motor.mass_kg.expected == 0.0805
    assert motor.measurement_source == "Test fixture scale"
    for level in ["low", "expected", "high"]:
        result = evaluate_mass(inputs, "empty", mass_level=level, **GEOMETRY)
        measured = next(part for part in result.components if part.component_id == "motor_left")
        assert measured.mass_kg == 0.082
        assert measured.source == "Test fixture scale"


def test_moving_payload_keeps_mass_and_moves_all_cg_components():
    inputs = completed_inputs()
    empty = evaluate_mass(inputs, "empty", **GEOMETRY)
    loaded = evaluate_mass(inputs, "loaded", payload_kg=0.25, **GEOMETRY)
    assert loaded.mass_kg - empty.mass_kg == pytest.approx(0.25)
    placements = {**inputs.cases["loaded"].placements, "payload": (0.38, -0.02, -0.01)}
    changed = replace(inputs, cases={**inputs.cases, "loaded": replace(inputs.cases["loaded"], placements=placements)})
    moved = evaluate_mass(changed, "loaded", payload_kg=0.25, **GEOMETRY)
    assert moved.mass_kg == loaded.mass_kg
    expected = tuple(0.25 * dx / loaded.mass_kg for dx in (0.13, -0.02, 0.016))
    assert tuple(b - a for a, b in zip(loaded.cg_xyz_m, moved.cg_xyz_m)) == pytest.approx(expected)


def test_geometry_stock_and_single_input_range_move_mass_and_cg_together():
    inputs = completed_inputs()
    expected = evaluate_mass(inputs, "empty", **GEOMETRY)
    mass = {part.component_id: part for part in expected.components}
    assert mass["wing_print"].mass_kg == pytest.approx(1.22 * 0.50)
    assert mass["tail_print"].mass_kg == pytest.approx(0.84 * 0.10)
    assert mass["wing_spar"].mass_kg == pytest.approx(1.2 * 0.025)
    assert mass["wing_spar"].source == "Candidate spar stock"
    area = inputs.pod.body_terms()["wetted_area_m2"]
    assert mass["pod"].mass_kg == pytest.approx(1.465 * area)
    # A circular cross-section has circumference pi*d and matches the declared end factors.
    circular = replace(inputs.pod, envelope_xyz_m=(0.46, 0.12, 0.12))
    assert circular.body_terms()["wetted_area_m2"] == pytest.approx(3.14159265 * 0.12 * 0.46 * 2.40 / 3)
    high = evaluate_mass(inputs, "empty", mass_level="high", varied_component="pod", **GEOMETRY)
    extra_pod_mass = (1.8 - 1.465) * area
    assert high.mass_kg == pytest.approx(expected.mass_kg + extra_pod_mass)
    assert high.cg_xyz_m[0] == pytest.approx((expected.mass_kg * expected.cg_xyz_m[0] + 0.23 * extra_pod_mass) / high.mass_kg)


def test_explicit_candidate_station_and_catalog_mass_are_used():
    inputs = completed_inputs()
    result = evaluate_mass(
        inputs, "empty", geometry_stations_xyz_m={"wing_spar": (0.51, 0, 0.02)},
        catalog_masses_kg={"cobra-2808-30": Range(0.075, 0.076, 0.078)}, **GEOMETRY,
    )
    mass = {part.component_id: part for part in result.components}
    assert mass["wing_spar"].station_xyz_m == (0.51, 0, 0.02)
    assert mass["motor_left"].mass_kg == mass["motor_right"].mass_kg == 0.076


@pytest.mark.parametrize("state", ["missing", "empty", "headers_only"])
def test_workbook_requires_parts(tmp_path, state):
    path = tmp_path / "workbook.xlsx"
    book = load_workbook(WORKBOOK)
    if state == "missing":
        del book["Parts"]
        message = "requires exactly these sheets"
    elif state == "empty":
        del book["Parts"]
        book.create_sheet("Parts")
        message = "Parts requires a field header and a units row"
    else:
        book["Parts"].delete_rows(3, book["Parts"].max_row)
        message = "Parts is missing required components"
    book.save(path)
    book.close()
    with pytest.raises(WorkbookError, match=message):
        read_workbook(path)


def test_workbook_reads_signed_travel_per_physical_surface(tmp_path):
    path = edit_workbook(tmp_path, "Parts", {"AJ21": 12, "AI22": -26})
    controls = read_workbook(path).control_travel
    assert set(controls) == {"aileron_left", "aileron_right", "ruddervator_left", "ruddervator_right"}
    assert {travel.positive_direction for travel in controls.values()} == {"trailing_edge_down"}
    assert controls["aileron_left"].max_deflection_deg == 10
    assert controls["aileron_right"].max_deflection_deg == 12
    assert controls["ruddervator_left"].min_deflection_deg == -28
    assert controls["ruddervator_right"].min_deflection_deg == -26
    assert "Provisional" in controls["ruddervator_right"].source


def test_catalog_esc_includes_its_installation_allowance_at_both_stations():
    inputs = completed_inputs()
    catalog = {"skywalker-20-mini": Range(.01425, .015, .01575)}
    for key in ("esc_left", "esc_right"):
        result = evaluate_mass(inputs, "empty", mass_level="high", varied_component=key,
                               catalog_masses_kg=catalog, **GEOMETRY)
        parts = {part.component_id: part for part in result.components}
        assert parts[key].mass_kg == pytest.approx(.018)
        assert "allowance" in parts[key].source


def test_catalog_mass_with_no_identity_is_reported():
    inputs = completed_inputs()
    inputs.parts["esc_left"] = replace(inputs.parts["esc_left"], catalog_id=None)
    result = evaluate_mass(inputs, "empty", **GEOMETRY)
    assert result.mass_kg is None
    assert "esc_left: missing catalog identity" in result.missing
