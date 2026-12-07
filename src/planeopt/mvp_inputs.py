"""Read-only design workbook and mass/CG calculations for the MVP slice."""
from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, degrees, radians, sin, fsum, isclose, isfinite, pi, sqrt
from pathlib import Path
from typing import Literal, Mapping

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

XYZ = tuple[float, float, float]
Level = Literal["low", "expected", "high"]
LEVELS = ("low", "expected", "high")
CASE_IDS = ("empty", "loaded")
MOTOR_IDS = ("motor_left", "motor_right")
CONTROL_IDS = tuple(f"{kind}_{side}" for kind in ("aileron", "ruddervator") for side in ("left", "right"))
CONTROL_FIELDS = {
    "control_id": "text", "positive_direction": "text",
    "min_deflection": "deg", "max_deflection": "deg", "travel_source": "text",
}

PART_FIELDS = {
    "component_id": "text", "component": "text", "mass_model": "text",
    **dict.fromkeys((f"mass_{level}" for level in LEVELS), "kg"),
    "source": "text", "measured_mass": "kg", "measurement_source": "text",
    **dict.fromkeys((f"station_{axis}" for axis in "xyz"), "m"),
    **dict.fromkeys((f"rotation_{axis}" for axis in "xyz"), "deg"),
    **dict.fromkeys((f"envelope_{axis}" for axis in "xyz"), "m"),
    **dict.fromkeys((f"thrust_axis_{axis}" for axis in "xyz"), "1"),
    **dict.fromkeys((f"thrust_point_{axis}" for axis in "xyz"), "m"),
    "catalog_id": "text", "geometry_key": "text",
    **dict.fromkeys((f"rate_{level}" for level in LEVELS), "model"),
    "rate_unit": "text", "nose_shape_factor": "1", "tail_shape_factor": "1",
    **CONTROL_FIELDS,
}
ALLOWANCE_FIELDS = {f"allowance_{level}": "kg" for level in LEVELS}
GEAR_FIELDS = {
    "layout": "text",
    **{f"{station}_{axis}": "m" for station in ("main_left", "main_right", "steerable", "pivot") for axis in "xyz"},
    "ground_pitch": "deg",
    **dict.fromkeys((f"drag_area_{level}" for level in LEVELS), "m^2"),
    **dict.fromkeys((f"rolling_friction_{level}" for level in LEVELS), "1"),
    "source": "text",
}
CASE_FIELDS = {
    "case_id": "text", "component_id": "text", "included": "bool",
    **dict.fromkeys((f"station_{axis}" for axis in "xyz"), "m"),
    "source": "text",
}
RATE_UNITS = {"surface": "kg/m^2", "spar": "kg/m", "pod": "kg/m^2"}
PART_MODELS = {"fixed", "catalog", "payload", *RATE_UNITS}


class WorkbookError(ValueError):
    """Malformed workbook data, with the originating cell or sheet in the message."""


@dataclass(frozen=True)
class Range:
    low: float
    expected: float
    high: float

    def at(self, level: Level) -> float:
        return getattr(self, level)


@dataclass(frozen=True)
class ControlTravel:
    control_id: str
    positive_direction: str
    min_deflection_deg: float
    max_deflection_deg: float
    source: str


@dataclass(frozen=True)
class Part:
    name: str
    mass_model: str
    mass_kg: Range | None
    source: str
    measured_mass_kg: float | None
    measurement_source: str | None
    station_xyz_m: XYZ | None
    rotation_xyz_deg: XYZ | None
    envelope_xyz_m: XYZ | None
    thrust_axis_xyz: XYZ | None
    thrust_point_xyz_m: XYZ | None
    catalog_id: str | None
    geometry_key: str | None
    rate: Range | None
    control_travel: ControlTravel | None = None
    installation_allowance_kg: Range | None = None


@dataclass(frozen=True)
class Pod:
    envelope_xyz_m: XYZ | None
    nose_shape_factor: float | None
    tail_shape_factor: float | None

    def body_terms(self) -> dict[str, float] | None:
        """Equivalent elliptical sliding section for shell area and body drag.

        Nose/tail factors are each the mean perimeter fraction over an end
        third. The middle third uses the full cross-section. This thin shell
        proxy excludes internal mounts and bulkheads.
        """
        if self.envelope_xyz_m is None or self.nose_shape_factor is None or self.tail_shape_factor is None:
            return None
        length, width, height = self.envelope_xyz_m
        a, b = width / 2, height / 2
        perimeter = pi * (3 * (a + b) - sqrt((3 * a + b) * (a + 3 * b)))
        wetted_area = perimeter * length * (1 + self.nose_shape_factor + self.tail_shape_factor) / 3
        fineness = length / sqrt(width * height)
        return {
            "length_m": length,
            "wetted_area_m2": wetted_area,
            "form_factor": 1 + 60 / fineness**3 + fineness / 400,
        }


@dataclass(frozen=True)
class LandingGear:
    layout: str | None
    main_left_xyz_m: XYZ | None
    main_right_xyz_m: XYZ | None
    steerable_xyz_m: XYZ | None
    pivot_xyz_m: XYZ | None
    ground_pitch_deg: float | None
    drag_area_m2: Range | None
    rolling_friction: Range | None
    source: str

    def longitudinal_support(self, cg_xyz_m, *, liftoff_pitch_deg, minimum_angle_deg):
        """Signed distances to the axle limits with gravity vertical on the runway."""
        if cg_xyz_m is None or any(value is None for value in (
            self.main_left_xyz_m, self.main_right_xyz_m, self.steerable_xyz_m, self.ground_pitch_deg, self.layout
        )):
            return dict(status="cannot assess", reason="CG or ground contact geometry missing",
                        margin=None, units="m", tip_back_margin_deg=None)
        theta = radians(self.ground_pitch_deg)
        def runway(point):
            x, _, z = point
            return x * cos(theta) + z * sin(theta), -x * sin(theta) + z * cos(theta)
        main_contact = tuple((a + b) / 2 for a, b in zip(self.main_left_xyz_m, self.main_right_xyz_m, strict=True))
        main_x, main_z = runway(main_contact)
        single_x, single_z = runway(self.steerable_xyz_m)
        x, z = runway(cg_xyz_m)
        front, rear = ((single_x, single_z), (main_x, main_z)) if self.layout == "tricycle" else (
            (main_x, main_z), (single_x, single_z))
        if front[0] >= rear[0] or z <= max(front[1], rear[1]):
            return dict(status="cannot assess", reason="Invalid axle order or CG height for gear layout",
                        margin=None, units="m", tip_back_margin_deg=None)
        margin = min(x-front[0], rear[0]-x)
        tricycle = self.layout == "tricycle"
        mode = "tip-back" if tricycle else "nose-over"
        arm = main_x - x if tricycle else x - main_x
        angle = degrees(atan2(arm, z-main_z))
        result = dict(margin=margin, units="m", wheelbase_m=rear[0]-front[0],
                      stability_mode=mode, stability_angle_deg=angle,
                      tip_back_margin_deg=angle if tricycle else None)
        if margin <= 0:
            return {**result, "status": "fails", "reason": f"CG outside ground contacts ({margin:.4f} m)"}
        if minimum_angle_deg is not None and not 0 < minimum_angle_deg < 90:
            raise ValueError("Invalid minimum wheel stability angle")
        if liftoff_pitch_deg is not None and not abs(liftoff_pitch_deg) < 90:
            raise ValueError("Invalid liftoff pitch angle")
        bounds = [] if minimum_angle_deg is None else [minimum_angle_deg]
        if liftoff_pitch_deg is not None:
            bounds.extend((abs(liftoff_pitch_deg), abs(liftoff_pitch_deg - self.ground_pitch_deg)))
        required = max(bounds, default=0.)
        if angle >= required and (minimum_angle_deg is None or liftoff_pitch_deg is None):
            return {**result, "status": "cannot assess", "margin": None,
                    "reason": "Liftoff attitude and minimum wheel stability angle are required"}
        clearance = angle - required
        result.update(required_angle_deg=required, angle_margin_deg=clearance)
        reason = f"Ground support {margin:.4f} m; {mode} angle at mains {angle:.2f}° against {required:.2f}°"
        if clearance < 0:
            return {**result, "status": "fails", "margin": clearance, "units": "deg", "reason": reason,
                    "fractional_margin": clearance / required}
        return {**result, "status": "passes", "reason": reason}

    def drag_coefficient(self, reference_area_m2: float, level: Level = "expected") -> float | None:
        if self.drag_area_m2 is None:
            return None
        return self.drag_area_m2.at(level) / _provided_number(reference_area_m2, "reference area", positive=True)


@dataclass(frozen=True)
class MassCase:
    placements: dict[str, XYZ | None]


@dataclass(frozen=True)
class WorkbookInputs:
    parts: dict[str, Part]
    gear: LandingGear
    cases: dict[str, MassCase]
    pod: Pod

    @property
    def control_travel(self) -> dict[str, ControlTravel]:
        return {travel.control_id: travel for part in self.parts.values() if (travel := part.control_travel) is not None}


@dataclass(frozen=True)
class ComponentMass:
    component_id: str
    mass_kg: float
    station_xyz_m: XYZ | None
    source: str


@dataclass(frozen=True)
class MassResult:
    mass_kg: float | None
    cg_xyz_m: XYZ | None
    missing: tuple[str, ...]
    components: tuple[ComponentMass, ...]


@dataclass(frozen=True)
class _Row:
    sheet: str
    index: int
    values: dict
    columns: tuple[str, ...]

    def cell(self, key: str) -> str:
        return f"{self.sheet}!{get_column_letter(self.columns.index(key) + 1)}{self.index}"

    def text(self, key: str, *, required: bool = False) -> str | None:
        value = self.values[key]
        if value is None and not required:
            return None
        if not isinstance(value, str) or not value.strip():
            raise WorkbookError(f"{self.cell(key)} requires text")
        return value.strip()

    def number(self, key: str, *, minimum: float | None = None, maximum: float | None = None) -> float | None:
        value = self.values[key]
        if value is None:
            return None
        if (
            isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value)
            or (minimum is not None and value < minimum)
            or (maximum is not None and value > maximum)
        ):
            raise WorkbookError(f"{self.cell(key)} requires a finite number within its allowed bounds")
        return float(value)

    def boolean(self, key: str) -> bool:
        value = self.values[key]
        if not isinstance(value, bool):
            raise WorkbookError(f"{self.cell(key)} requires TRUE or FALSE")
        return value

    def triple(self, keys: tuple[str, str, str], *, positive: bool = False) -> XYZ | None:
        a, b, c = (self.number(key) for key in keys)
        if (a, b, c) == (None, None, None):
            return None
        if a is None or b is None or c is None:
            raise WorkbookError(f"{self.cell(keys[0])} requires all three values together")
        if positive and min(a, b, c) <= 0:
            raise WorkbookError(f"{self.cell(keys[0])} requires positive dimensions")
        return a, b, c

    def xyz(self, prefix: str, *, positive: bool = False) -> XYZ | None:
        return self.triple(tuple(f"{prefix}_{axis}" for axis in "xyz"), positive=positive)

    def interval(self, prefix: str) -> Range | None:
        low, expected, high = self.triple(tuple(f"{prefix}_{level}" for level in LEVELS)) or (None, None, None)
        if low is None:
            return None
        if not 0 <= low <= expected <= high:
            raise WorkbookError(f"{self.cell(prefix + '_low')} requires 0 <= low <= expected <= high")
        return Range(low, expected, high)


def _read_rows(sheet, fields: dict[str, str]) -> list[_Row]:
    rows = iter(sheet.iter_rows())
    header, units = next(rows, ()), next(rows, ())
    if not header or not units:
        raise WorkbookError(f"{sheet.title} requires a field header and a units row")
    raw_header = [cell.value for cell in header]
    while raw_header and raw_header[-1] is None:
        raw_header.pop()
    if len(raw_header) != len(fields) or set(raw_header) != fields.keys():
        raise WorkbookError(f"{sheet.title}!1 requires each column exactly once: {', '.join(fields)}")
    columns = tuple(raw_header)
    for cell, key in zip(units, columns):
        if cell.value != fields[key]:
            raise WorkbookError(f"{sheet.title}!{cell.coordinate} requires unit {fields[key]!r}")
    records = []
    for index, row in enumerate(rows, start=3):
        if all(cell.value is None for cell in row):
            continue
        for cell in row:
            if cell.data_type in ("f", "e"):
                raise WorkbookError(f"{sheet.title}!{cell.coordinate} requires a literal input")
            if cell.column > len(columns) and cell.value is not None:
                raise WorkbookError(f"{sheet.title}!{cell.coordinate} is outside the input table")
        records.append(_Row(sheet.title, index, dict(zip(columns, (cell.value for cell in row))), columns))
    return records


def _read_control(row: _Row, component_id: str) -> ControlTravel | None:
    expected = component_id.removeprefix("servo_") if component_id.startswith("servo_") else None
    if expected not in CONTROL_IDS:
        for field in CONTROL_FIELDS:
            if row.values[field] is not None:
                raise WorkbookError(f"{row.cell(field)} is reserved for an aileron or ruddervator servo row")
        return None
    control_id = row.text("control_id", required=True)
    if control_id != expected:
        raise WorkbookError(f"{row.cell('control_id')} requires {expected!r} for this servo")
    direction = row.text("positive_direction", required=True)
    if direction != "trailing_edge_down":
        raise WorkbookError(f"{row.cell('positive_direction')} requires 'trailing_edge_down'")
    minimum = row.number("min_deflection", minimum=-90)
    maximum = row.number("max_deflection", maximum=90)
    if minimum is None or maximum is None or not minimum < 0 < maximum:
        raise WorkbookError(f"{row.cell('min_deflection')} requires both travel limits with min < 0 < max")
    return ControlTravel(control_id, direction, minimum, maximum, row.text("travel_source", required=True))


def _read_parts(rows: list[_Row]) -> tuple[dict[str, Part], Pod]:
    parts = {}
    pod = None
    for row in rows:
        key = row.text("component_id", required=True)
        if key in parts:
            raise WorkbookError(f"{row.cell('component_id')} duplicates component {key!r}")
        kind = row.text("mass_model", required=True)
        if kind not in PART_MODELS:
            raise WorkbookError(f"{row.cell('mass_model')} has unknown model {kind!r}")
        if (key == "payload") != (kind == "payload") or (key == "pod") != (kind == "pod"):
            raise WorkbookError(f"{row.cell('mass_model')} reserves the payload and pod models for their component IDs")
        measured = row.number("measured_mass", minimum=0)
        measurement_source = row.text("measurement_source")
        if (measured is None) != (measurement_source is None):
            raise WorkbookError(f"{row.cell('measured_mass')} requires a mass and measurement source together")
        axis = row.xyz("thrust_axis")
        thrust_point = row.xyz("thrust_point")
        if axis is not None and (not isclose(fsum(value**2 for value in axis), 1, abs_tol=1e-4) or axis[0] >= 0):
            raise WorkbookError(f"{row.cell('thrust_axis_x')} requires a forward-pointing unit vector")
        if key not in MOTOR_IDS and (axis is not None or thrust_point is not None):
            raise WorkbookError(f"{row.cell('thrust_axis_x')} is reserved for an installed motor")
        if (axis is None) != (thrust_point is None):
            raise WorkbookError(f"{row.cell('thrust_axis_x')} requires axis and thrust point together")
        rate = row.interval("rate")
        rate_unit = row.text("rate_unit")
        if rate_unit != RATE_UNITS.get(kind):
            raise WorkbookError(f"{row.cell('rate_unit')} requires {RATE_UNITS.get(kind)!r} for model {kind!r}")
        if rate is not None and kind not in RATE_UNITS:
            raise WorkbookError(f"{row.cell('rate_low')} is unused by model {kind!r}")
        geometry_key = row.text("geometry_key")
        if (kind in {"surface", "spar"}) != (geometry_key is not None):
            raise WorkbookError(f"{row.cell('geometry_key')} is required only for surface and spar models")
        envelope = row.xyz("envelope", positive=True)
        nose = row.number("nose_shape_factor", minimum=0, maximum=1)
        tail = row.number("tail_shape_factor", minimum=0, maximum=1)
        if key == "pod":
            pod = Pod(envelope, nose, tail)
        elif nose is not None or tail is not None:
            raise WorkbookError(f"{row.cell('nose_shape_factor')} is reserved for the pod")
        allowance = row.interval("allowance") if "allowance_low" in row.values else None
        if allowance is not None and kind != "catalog":
            raise WorkbookError(f"{row.cell('allowance_low')} requires a catalog part")
        parts[key] = Part(
            name=row.text("component", required=True),
            mass_model=kind,
            mass_kg=row.interval("mass"),
            source=row.text("source", required=True),
            measured_mass_kg=measured,
            measurement_source=measurement_source,
            station_xyz_m=row.xyz("station"),
            rotation_xyz_deg=row.xyz("rotation"),
            envelope_xyz_m=envelope,
            thrust_axis_xyz=axis,
            thrust_point_xyz_m=thrust_point,
            catalog_id=row.text("catalog_id"),
            geometry_key=geometry_key,
            rate=rate,
            control_travel=_read_control(row, key), installation_allowance_kg=allowance,
        )
    required = {"payload", "pod", "landing_gear", "battery", *MOTOR_IDS, "prop_left", "prop_right", "esc_left", "esc_right"}
    required.update(f"servo_{control_id}" for control_id in CONTROL_IDS)
    if absent := required - parts.keys():
        raise WorkbookError(f"Parts is missing required components: {', '.join(sorted(absent))}")
    return parts, pod


def _read_gear(rows: list[_Row]) -> LandingGear:
    if len(rows) != 1:
        raise WorkbookError("Landing gear requires one installation row")
    row = rows[0]
    layout = row.text("layout")
    if layout not in (None, "tricycle", "taildragger"):
        raise WorkbookError(f"{row.cell('layout')} requires tricycle or taildragger")
    return LandingGear(
        layout, row.xyz("main_left"), row.xyz("main_right"), row.xyz("steerable"), row.xyz("pivot"),
        row.number("ground_pitch", minimum=-90, maximum=90), row.interval("drag_area"),
        row.interval("rolling_friction"), row.text("source", required=True),
    )


def _read_cases(rows: list[_Row], parts: Mapping[str, Part]) -> dict[str, MassCase]:
    cases = {key: {} for key in CASE_IDS}
    for row in rows:
        case = row.text("case_id", required=True)
        part = row.text("component_id", required=True)
        if case not in cases:
            raise WorkbookError(f"{row.cell('case_id')} requires one of {CASE_IDS}")
        if part not in parts or part in cases[case]:
            raise WorkbookError(f"{row.cell('component_id')} has unknown or duplicate component {part!r}")
        included = row.boolean("included")
        if included != (case == "loaded" or part != "payload"):
            raise WorkbookError(f"{row.cell('included')} must include everything except payload in the empty case")
        station = row.xyz("station")
        if station is not None and not included:
            raise WorkbookError(f"{row.cell('station_x')} overrides an excluded component")
        if station is not None:
            row.text("source", required=True)
        cases[case][part] = (included, station)
    for case, entries in cases.items():
        if absent := parts.keys() - entries.keys():
            raise WorkbookError(f"Mass cases ({case}) is missing components: {', '.join(sorted(absent))}")
    return {
        case: MassCase({part: station for part, (included, station) in entries.items() if included})
        for case, entries in cases.items()
    }


def read_workbook(path: str | Path) -> WorkbookInputs:
    """Validate literal inputs, SI units and component/case identities without writing."""
    book = load_workbook(path)
    try:
        required = {"Parts", "Landing gear", "Mass cases"}
        if set(book.sheetnames) != required:
            raise WorkbookError(f"Workbook requires exactly these sheets: {', '.join(sorted(required))}")
        sheet = book["Parts"]
        has_allowances = any(cell.value in ALLOWANCE_FIELDS for cell in sheet[1])
        fields = {**PART_FIELDS, **ALLOWANCE_FIELDS} if has_allowances else PART_FIELDS
        parts, pod = _read_parts(_read_rows(sheet, fields))
        gear = _read_gear(_read_rows(book["Landing gear"], GEAR_FIELDS))
        cases = _read_cases(_read_rows(book["Mass cases"], CASE_FIELDS), parts)
        return WorkbookInputs(parts, gear, cases, pod)
    finally:
        book.close()


def _provided_number(value: float, label: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isfinite(value) or value < 0 or (positive and value == 0):
        raise ValueError(f"{label} requires a {'positive' if positive else 'nonnegative'} finite number")
    return value


def evaluate_mass(
    inputs: WorkbookInputs,
    case_id: str,
    *,
    payload_kg: float | None = None,
    surface_areas_m2: Mapping[str, float] | None = None,
    spar_lengths_m: Mapping[str, float] | None = None,
    geometry_stations_xyz_m: Mapping[str, XYZ] | None = None,
    spar_stock_linear_mass_kg_m: Mapping[str, Range] | None = None,
    catalog_masses_kg: Mapping[str, Range] | None = None,
    mass_level: Level = "expected",
    varied_component: str | None = None,
) -> MassResult:
    """Evaluate one mass case, optionally varying only one component's estimate.

    Geometry maps use each part's geometry key. Spar lengths count installed
    stock, including overlap. Surface areas use true area counted once per
    printed panel, with winglets included when present. Catalogue masses are
    keyed by catalog ID and should come from selected, approved entries.
    """
    if mass_level not in LEVELS:
        raise ValueError(f"Unknown mass level {mass_level!r}")
    placements = inputs.cases[case_id].placements
    if varied_component is not None and varied_component not in placements:
        raise ValueError(f"Unknown component for case {case_id!r}: {varied_component!r}")
    if payload_kg is not None:
        _provided_number(payload_kg, "payload mass")
        if case_id == "empty" and payload_kg != 0:
            raise ValueError("The empty case excludes payload")
    missing = []
    components = []
    complete_mass = True
    for key, override in placements.items():
        part = inputs.parts[key]
        level = mass_level if varied_component in (None, key) else "expected"
        geometry_key = part.geometry_key
        geometry_station = (geometry_stations_xyz_m or {}).get(geometry_key)
        station = override if override is not None else geometry_station if geometry_station is not None else part.station_xyz_m
        if station is not None and (len(station) != 3 or not all(isfinite(value) for value in station)):
            raise ValueError(f"{key} station requires three finite values")
        mass_range = part.mass_kg
        source = part.source
        if part.mass_model == "catalog" and not part.catalog_id:
            missing.append(f"{key}: missing catalog identity")
            complete_mass = False
            continue
        if part.mass_model == "payload" and payload_kg is not None:
            mass = payload_kg
            source = "Payload mass supplied by evaluator"
        elif part.measured_mass_kg is not None:
            mass = part.measured_mass_kg
            source = part.measurement_source
        else:
            amount = None
            rate = part.rate
            if part.mass_model == "surface":
                amount = (surface_areas_m2 or {}).get(geometry_key)
            elif part.mass_model == "spar":
                amount = (spar_lengths_m or {}).get(geometry_key)
                stock_rate = (spar_stock_linear_mass_kg_m or {}).get(geometry_key)
                if stock_rate is not None:
                    rate = stock_rate
                    source = "Candidate spar stock"
            elif part.mass_model == "pod":
                body = inputs.pod.body_terms()
                if body is not None:
                    amount = body["wetted_area_m2"]
            elif part.mass_model == "catalog":
                catalog_range = (catalog_masses_kg or {}).get(part.catalog_id)
                if catalog_range is not None:
                    mass_range = catalog_range
                    source = f"Catalog {part.catalog_id}"
                    if part.installation_allowance_kg is not None:
                        mass_range = Range(*(catalog_range.at(k) + part.installation_allowance_kg.at(k)
                                             for k in LEVELS))
                        source += " plus workbook installation allowance"
                elif catalog_masses_kg is not None:
                    mass_range = None
            if amount is not None and rate is not None:
                mass = _provided_number(amount, f"{key} geometry", positive=True) * rate.at(level)
            else:
                mass = mass_range.at(level) if mass_range is not None else None
        if mass is None:
            missing.append(f"{key}: mass inputs")
            complete_mass = False
            continue
        _provided_number(mass, f"{key} mass")
        if mass > 0 and station is None:
            missing.append(f"{key}: CG station")
        components.append(ComponentMass(key, mass, station, source))
    total = fsum(component.mass_kg for component in components) if complete_mass else None
    cg = None
    if total is not None and total > 0 and not missing:
        cg = tuple(
            fsum(component.mass_kg * component.station_xyz_m[axis] for component in components if component.mass_kg > 0) / total
            for axis in range(3)
        )
    return MassResult(total, cg, tuple(missing), tuple(components))
