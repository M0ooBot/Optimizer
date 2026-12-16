"""Resolve the routine mission from authenticated export, intent and workbook inputs."""

from bisect import bisect_right
from copy import deepcopy
from dataclasses import replace
from itertools import product
from math import ceil, isclose
import re

from .atmosphere import Atmosphere
from .fw_successor_native import _installation
from .fw_successor_roster import _finite
from .mvp_evaluate import _avionics_power, _mass_setup, number
from .mvp_fw_cg import station_grid
from .mvp_fw_study import _physical_travel


DECLARATION_SCHEMA = "fw-routine-declaration-v1"
MASS_LEVELS = ("expected", "low", "high")
MAX_GRID_STATIONS = 129
MAX_LAUNCH_POINTS = 16
_ID = re.compile(r"[a-zA-Z0-9_-]+\Z")
_POINT_KEYS = {"speed_m_s", "source", "rationale"}
_DECLARATION_KEYS = {"schema", "revision", "launch", "low_speed", "cruise", "fast", "static"}
_CRUISE_CHECKS = {
    "static_margin_window", "pitch_trim_throw", "control_mixing_travel",
    "lateral_directional", "lateral_modes", "cruise_endurance",
}


def _point(value, *, role, launch=False):
    fields = _POINT_KEYS | ({"id"} if launch else set())
    if not isinstance(value, dict) or value.keys() - fields:
        raise ValueError(f"Invalid routine {role} point")
    point = {key: value.get(key) for key in sorted(fields)}
    speed = point["speed_m_s"]
    if speed is not None and not _finite(speed, positive=True):
        raise ValueError(f"Routine {role} speed must be finite and positive")
    for key in ("source", "rationale"):
        text = point[key]
        if text is not None and (not isinstance(text, str) or not text.strip()):
            raise ValueError(f"Routine {role} {key} must be a nonempty string")
    if launch and (not isinstance(point["id"], str) or not _ID.fullmatch(point["id"])):
        raise ValueError("Routine launch point requires a unique alphanumeric, underscore or hyphen ID")
    return point


def _resolve_point(declaration, study, role, *, required=False):
    key = f"{role}_speed_ms"
    bound_speed = study.get(key)
    if bound_speed is not None and not _finite(bound_speed, positive=True):
        raise ValueError(f"Export study.{key} must be finite and positive")
    if declaration.get(role) is not None:
        point = _point(declaration[role], role=role)
        if bound_speed is not None:
            if point["speed_m_s"] is not None and point["speed_m_s"] != bound_speed:
                raise ValueError(f"Routine {role} speed conflicts with the bound export")
            point["speed_m_s"] = bound_speed
            point["source"] = f"candidate.json study.{key}"
        return point
    if bound_speed is not None and role in declaration:
        raise ValueError(f"Routine {role} omission conflicts with the bound export")
    if bound_speed is not None or required:
        return dict(speed_m_s=bound_speed, source=f"candidate.json study.{key}" if bound_speed else None,
                    rationale=f"{role.replace('_', ' ')} assessment")
    return None


def _conditions(declaration, study, checks, revision):
    if declaration is None:
        declaration = dict(schema=DECLARATION_SCHEMA, revision=revision)
    if (not isinstance(declaration, dict) or declaration.keys() - _DECLARATION_KEYS
            or declaration.get("schema") != DECLARATION_SCHEMA or declaration.get("revision") != revision):
        raise ValueError("Expected a fw-routine-declaration-v1 object for the bound revision")
    launch = declaration.get("launch", [])
    if not isinstance(launch, list) or len(launch) > MAX_LAUNCH_POINTS:
        raise ValueError(f"Routine launch must be a list of up to {MAX_LAUNCH_POINTS} points")
    points = [_point(value, role="launch", launch=True) for value in launch]
    if len({point["id"] for point in points}) != len(points):
        raise ValueError("Duplicate routine launch condition ID")
    static = declaration.get("static", "hand_launch_screen" in checks)
    if type(static) is not bool:
        raise ValueError("Routine static applicability must be a boolean")
    return dict(static=static, launch=points,
                cruise=_resolve_point(declaration, study, "cruise", required=bool(checks & _CRUISE_CHECKS)),
                fast=_resolve_point(declaration, study, "fast", required=bool(
                    checks & {"pitch_trim_throw", "control_mixing_travel"})),
                low_speed=_resolve_point(declaration, study, "low_speed"))


def _atmospheres(flight_cases):
    elevation = number(flight_cases, "field_elevation", "m")
    pressure = Atmosphere.from_density_altitude(elevation).pressure_pa
    days = [
        dict(day=label[:-4], **Atmosphere.from_pressure_temperature(
            pressure, number(data, "temperature", "degC") + 273.15,
        ).provenance())
        for label, data in flight_cases.items()
        if label.endswith("_day") and isinstance(data, dict) and "temperature" in data
    ]
    if not days or any(not _ID.fullmatch(day["day"]) for day in days):
        raise ValueError("Intent must declare at least one atmosphere with a valid day ID and temperature")
    return sorted(days, key=lambda day: (-day["temperature_k"], day["day"]))


def _placement(case, battery, mass):
    return dict(id=case, battery_x_m=battery[0], battery_xyz_m=list(battery),
                mass_kg=mass.mass_kg, cg_xyz_m=mass.cg_xyz_m, inertia_kg_m2=mass.inertia_kg_m2,
                mass_input_gaps=list(mass.missing))


def _grid_stations(bound, batteries, tracks):
    cases = list(batteries)
    if len(cases) < 2:
        return {}, "At least two distinct workbook battery stations are needed for an installed CG grid"
    if any(any(not _finite(row["mass_kg"], positive=True) or row["cg_xyz_m"] is None
               or row["mass_kg"] != track[0]["mass_kg"] for row in track)
           or any(left["cg_xyz_m"][0] >= right["cg_xyz_m"][0] for left, right in zip(track, track[1:]))
           for track in tracks.values()):
        return {}, "Installed mass or ordered CG travel is unresolved"
    wing, = bound.candidate.bare_airplane.wings
    root_le = float(wing.xsecs[0].xyz_le[0])
    root_te = float(wing._compute_xyz_te_of_WingXSec(0)[0])
    low = max(root_le, *(track[0]["cg_xyz_m"][0] for track in tracks.values()))
    high = min(root_te, *(track[-1]["cg_xyz_m"][0] for track in tracks.values()))
    if low >= high:
        return {}, "The installed mass tracks and root chord have no common positive-width CG range"
    # Use the legacy station grid without allocating arbitrary-size inputs.
    if 2 * ceil((high - low) / .001) + 1 > MAX_GRID_STATIONS:
        raise ValueError(f"Installed CG grid exceeds the {MAX_GRID_STATIONS}-station routine policy")
    expected = tracks["expected"]
    track_x = [row["cg_xyz_m"][0] for row in expected]
    grid = {}
    for index, x in enumerate(station_grid(low, high)):
        station = f"grid-{index}"
        if station in batteries:
            raise ValueError(f"Workbook placement {station!r} collides with a derived grid ID")
        preceding = max(0, min(len(cases) - 2, bisect_right(track_x, x) - 1))
        a, b = cases[preceding:preceding + 2]
        fraction = (x - track_x[preceding]) / (track_x[preceding + 1] - track_x[preceding])
        if fraction == 0 or fraction == 1:
            coordinate = batteries[a if fraction == 0 else b]
        else:
            if any(value != bound.inputs.cases[b].placements.get(part)
                   for part, value in bound.inputs.cases[a].placements.items() if part != "battery"):
                return {}, "The workbook changes non-battery installations between CG stations"
            coordinate = tuple(p + fraction * (q - p)
                               for p, q in zip(batteries[a], batteries[b], strict=True))
        workbook = bound.inputs.cases[b if fraction == 1 else a]
        grid[station] = (coordinate, replace(workbook, placements={**workbook.placements, "battery": coordinate}))
    return grid, None


def _installed_mass(bound):
    mass_at, _ = _mass_setup(bound.candidate, bound.inputs, bound.catalog, bound.hashes, hand_launch=True)
    battery_rows = [(key, case.placements.get("battery")) for key, case in bound.inputs.cases.items()]
    if not battery_rows or any(station is None for _, station in battery_rows):
        raise ValueError("Routine flying-wing work requires declared workbook battery placements")
    if len({station[0] for _, station in battery_rows}) != len(battery_rows):
        raise ValueError("Workbook battery placements have ambiguous forward/aft ordering")
    batteries = dict(sorted(battery_rows, key=lambda row: row[1][0]))
    tracks = {
        level: [_placement(case, battery, mass_at(case, 0., level=level))
                for case, battery in batteries.items()]
        for level in MASS_LEVELS
    }
    grid, gap = _grid_stations(bound, batteries, tracks)
    if grid:
        grid_inputs = replace(bound.inputs, cases={key: case for key, (_, case) in grid.items()})
        mass_at_grid, _ = _mass_setup(bound.candidate, grid_inputs, bound.catalog, bound.hashes, hand_launch=True)
        for level, rows in tracks.items():
            rows.extend(_placement(key, battery, mass_at_grid(key, 0., level=level))
                        for key, (battery, _) in grid.items())
    return list(batteries), list(grid), tracks, gap


def mission_from_revision(bound, revision, declaration):
    """Bind condition names, thresholds and actual installation before constructing any case rows."""
    candidate = bound.candidate
    if (not bound.hand_launch or candidate is None or candidate.revision != revision
            or candidate.export_mode != "light" or candidate.fw_geometry is None
            or not candidate.fw_geometry.fin_rows):
        raise ValueError("Routine work requires the exact finned hand-launch flying-wing light export")
    if len(bound.inputs.power_channels) != 1:
        raise ValueError("Routine flying-wing work requires one installed propulsion channel")
    flight_cases = bound.intent["flight_cases"]
    checks = deepcopy(bound.quantities)
    conditions = _conditions(declaration, candidate.manifest.get("study", {}), checks.keys(), revision)
    climb_path = number(flight_cases, "climb_angle_max", "deg") if "climb_angle_max" in flight_cases else None
    if climb_path is not None and not 0 < climb_path < 90:
        raise ValueError("Climb path limit must be strictly between 0 and 90 degrees")
    launch_ratio = number(flight_cases, "launch_to_stall", "ratio") if "launch_to_stall" in flight_cases else None
    if launch_ratio is not None and launch_ratio < 1:
        raise ValueError("Launch-to-stall speed ratio must be at least one")
    climb_target = checks.get("hand_launch_screen", {}).get("climb_rate_min")
    if climb_target is not None and not _finite(climb_target, positive=True):
        raise ValueError("Climb rate target must be finite and positive")
    installed = _physical_travel(candidate, bound.inputs, checks.get("pitch_trim_throw", {}).get("elevon_throw"))
    if any(not travel["min"] < 0 < travel["max"] for travel in installed.values()):
        raise ValueError("Signed elevon travel must include both directions")
    placements, grid, tracks, grid_gap = _installed_mass(bound)
    atmospheres = _atmospheres(flight_cases)
    contexts = [
        dict(id=f"{air['day']}-{level}", atmosphere=air, mass_case=level, placements=tracks[level])
        for air, level in product(atmospheres, MASS_LEVELS)
    ]
    if conditions["cruise"] and conditions["fast"]:
        cruise_speed = conditions["cruise"]["speed_m_s"]
        fast_speed = conditions["fast"]["speed_m_s"]
        if cruise_speed is not None and fast_speed is not None and fast_speed < cruise_speed:
            raise ValueError("Fast speed must be at least the cruise speed")
    forward, aft = placements[0], placements[-1]
    installation = _installation(bound, forward)
    motor, disc = installation["motor"], installation["propeller_disc"]
    if (not motor["thrust_axis_xyz"] or motor["thrust_axis_xyz"][0] >= 0
            or not motor["thrust_point_xyz_m"] or not motor["station_xyz_m"]
            or not disc["station_xyz_m"] or not _finite(disc["diameter_mm"], positive=True)
            or any(not isclose(value[1], 0., abs_tol=1e-8) for value in
                   (motor["thrust_point_xyz_m"], motor["station_xyz_m"], disc["station_xyz_m"]))):
        raise ValueError("Routine flying-wing work requires a bound centreline pusher and propeller disc")
    for key in (motor["part_id"], disc["part_id"]):
        default = bound.inputs.parts[key].station_xyz_m
        if len({case.placements[key] or default for case in bound.inputs.cases.values()}) != 1:
            raise ValueError("Routine workbook cases must share the same propulsion installation")
    clearance = checks.get("envelope_fit", {}).get("propeller_disc_clearance_min")
    if clearance is not None and not _finite(clearance, positive=True):
        raise ValueError("Propeller disc CAD clearance must be finite and positive")
    installation["cutout"].update(
        required_disc_clearance_mm=clearance,
        disc_relief=("check full swept assembly against wing skin at the declared "
                     f"{clearance:g} mm post-cut clearance") if clearance is not None
        else "check full swept assembly against wing skin and record post-cut clearance",
    )
    return dict(
        schema="fw-mission-v1", routine_declaration=DECLARATION_SCHEMA, id=bound.intent["design_id"],
        revision=revision, source_hashes=dict(
            workbook=bound.hashes["workbook.xlsx"], candidate_manifest=bound.hashes["candidate.json"],
            intent=bound.hashes["intent.yaml"], catalog=bound.hashes["catalog"],
        ),
        primary=contexts[0], variations=contexts[1:], grid=grid, grid_gap=grid_gap,
        forward=forward, aft=aft, cruise_placements=placements, installation=installation,
        signed_control_stops_deg={side: [installed[f"elevon_{side}"]["min"], installed[f"elevon_{side}"]["max"]]
                                  for side in ("left", "right")},
        climb_path_limit_deg=climb_path, climb_target_m_s=climb_target, launch_to_stall=launch_ratio,
        auxiliary_power_w=_avionics_power(flight_cases).expected,
        reference=dict(area_m2=float(candidate.airplane.s_ref), span_m=float(candidate.airplane.b_ref),
                       chord_m=float(candidate.airplane.c_ref), coordinates="geometry: x aft, y right, z up",
                       moment_reference="actual installed CG in geometry axes"),
        requirement_ids={check: key for key, group in bound.declared.items() for check in group},
        requirements=deepcopy(bound.declared), quantities=checks, **conditions,
    )
