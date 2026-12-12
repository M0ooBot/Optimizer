"""Physical geometry from a flying-wing candidate bundle."""

from dataclasses import dataclass
import math
import re

import aerosandbox as asb
import numpy as np

from .reference import wing_reference
from .wingbuilder import Section, build_wing, study_to_geometry

# The joint and hinge coordinates are sampled/exported in CAD millimetres.
POINT_TOLERANCE_MM = 0.01
AXIS_TOLERANCE = 1e-5
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def finite_number(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:  # an integer beyond the float range
        return False


def finite_vector(value):
    return isinstance(value, list) and len(value) == 3 and all(map(finite_number, value))


def _identifier(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def _vector(value, name):
    if not finite_vector(value):
        raise ValueError(f"Expected finite xyz coordinates for {name}")
    return np.asarray(value, dtype=float)


@dataclass(frozen=True)
class FlyingWingGeometry:
    main_rows: tuple[tuple[float, Section], ...]
    fin_rows: tuple[tuple[float, Section], ...]
    centre_index: int
    hinge_fractions: tuple[float | None, ...]
    hinge_direction_asb: tuple[float, float, float]
    projected_span_m: float


def _sampled_rows(raw_rows, read_sections):
    sections = read_sections(raw_rows)
    rows = tuple((raw[0], section) for raw, section in zip(raw_rows, sections, strict=True))
    if rows[0][0] != 0:
        raise ValueError("Flying-wing section guides must start at local station zero")
    for station, section in rows:
        if not finite_number(station) or not finite_number(section.chord_mm):
            raise ValueError("Guide stations and chords must be finite numbers")
        profile = np.asarray(section.profile)
        x, y = profile.T
        i_le = int(np.argmin(x))
        signed_area = x @ np.roll(y, -1) - y @ np.roll(x, -1)
        if (i_le in (0, len(x) - 1) or abs(x[i_le]) > AXIS_TOLERANCE
                or abs(y[i_le]) > AXIS_TOLERANCE
                or not np.allclose(x[[0, -1]], 1, atol=AXIS_TOLERANCE, rtol=0)
                or np.any(x < -AXIS_TOLERANCE) or np.any(x > 1 + AXIS_TOLERANCE)
                or signed_area <= 0):
            raise ValueError("Expected a normalized contour from upper TE through LE to lower TE")
    return rows


def _matching_joint(main, fin, joint):
    point = _vector(joint["point_mm"], "fin joint point")
    normal = _vector(joint["unit_normal"], "fin joint normal")
    if abs(np.linalg.norm(normal) - 1) > AXIS_TOLERANCE:
        raise ValueError("Fin joint plane needs a unit normal")
    if (abs((np.asarray(main.le_mm) - point) @ normal) > POINT_TOLERANCE_MM
            or abs(np.asarray(main.chord_axis) @ normal) > AXIS_TOLERANCE
            or abs(np.asarray(main.up_axis) @ normal) > AXIS_TOLERANCE):
        raise ValueError("Main-wing ending section must lie on the declared fin joint plane")
    for field, tolerance in (("le_mm", POINT_TOLERANCE_MM), ("chord_mm", POINT_TOLERANCE_MM),
                             ("chord_axis", AXIS_TOLERANCE), ("up_axis", AXIS_TOLERANCE),
                             ("profile", POINT_TOLERANCE_MM / main.chord_mm)):
        a, b = np.asarray(getattr(main, field)), np.asarray(getattr(fin, field))
        if a.shape != b.shape or not np.allclose(a, b, atol=tolerance, rtol=0):
            raise ValueError(f"Main-wing ending section and fin root disagree in {field}")
    return point, normal


def _hinges(main_rows, elevons, centre_station):
    if set(elevons) != {"elevon_left", "elevon_right"}:
        raise ValueError("Flying-wing geometry needs both stable elevon IDs")
    endpoints = {}
    intervals = {}
    for side, elevon in elevons.items():
        interval = elevon["guide_interval_mm"]
        if not isinstance(interval, list) or len(interval) != 2 or not all(map(finite_number, interval)):
            raise ValueError(f"{side} needs two finite hinge guide stations")
        intervals[side] = interval
        endpoints[side] = [_vector(elevon[f"hinge_{which}_mm"], f"{side} {which}")
                           for which in ("start", "end")]
        travel = elevon["travel_deg"]
        if (set(travel) != {"min", "max"} or not all(map(finite_number, travel.values()))
                or not travel["min"] < 0 < travel["max"]):
            raise ValueError(f"{side} travel needs signed limits around neutral")
    start, stop = intervals["elevon_right"]
    stations = {station for station, _ in main_rows}
    right_start, right_end = endpoints["elevon_right"]
    if (intervals["elevon_left"] != [start, stop] or not centre_station <= start < stop
            or start not in stations or stop not in stations
            or not np.allclose(endpoints["elevon_left"],
                               np.asarray(endpoints["elevon_right"]) * [-1, 1, 1],
                               atol=POINT_TOLERANCE_MM, rtol=0)):
        raise ValueError("Elevon interval endpoints must be matching, mirrored main-wing stations")
    direction = right_end - right_start
    if np.linalg.norm(direction) <= POINT_TOLERANCE_MM:
        raise ValueError("Elevon hinge endpoints must be distinct")
    fractions = []
    for station, section in main_rows:
        active = start <= station < stop
        supplied = section.hinge_fraction
        if active != (supplied is not None):
            raise ValueError(f"Unexpected hinge activation at main-wing station {station:g} mm")
        if not start <= station <= stop:
            fractions.append(None)
            continue
        origin = np.asarray(section.le_mm)
        chord = np.asarray(section.chord_axis)
        normal = np.cross(chord, section.up_axis)
        if abs(direction @ normal) <= AXIS_TOLERANCE * np.linalg.norm(direction):
            raise ValueError(f"Elevon hinge is parallel to the section at {station:g} mm")
        position = (origin - right_start) @ normal / (direction @ normal)
        if station in (start, stop):
            endpoint = right_start if station == start else right_end
            if abs((endpoint - origin) @ normal) > POINT_TOLERANCE_MM:
                raise ValueError(f"Elevon endpoint is off its section at {station:g} mm")
        elif not 0 < position < 1:
            raise ValueError(f"Elevon hinge misses its active section at {station:g} mm")
        fraction = float(((right_start + position * direction - origin) @ chord) / section.chord_mm)
        if not 0 < fraction < 1 or (active and (
                not finite_number(supplied) or not 0 < supplied < 1
                or abs(fraction - supplied) * section.chord_mm > POINT_TOLERANCE_MM)):
            raise ValueError(f"Elevon hinge fraction disagrees with its straight line at {station:g} mm")
        fractions.append(supplied if active else fraction)
    mapped_direction = study_to_geometry(direction)
    return tuple(fractions), tuple(mapped_direction / np.linalg.norm(mapped_direction))


def read_flying_wing_geometry(manifest, sections, read_sections):
    try:
        wing_key = manifest["wing_key"]
        tip_fin = manifest["tip_fin"]
        fin_key = tip_fin["sections_key"]
        cap = tip_fin["cap"]
        if not all(map(_identifier, (wing_key, fin_key, cap["id"]))) or wing_key == fin_key:
            raise ValueError("Expected distinct main-wing and fin section keys and a cap ID")
        main = _sampled_rows(sections[wing_key], read_sections)
        fin = _sampled_rows(sections[fin_key], read_sections)
        if abs(main[0][1].le_mm[0]) > 1e-9:
            raise ValueError("Flying-wing geometry must start on the centreline")
        if any(s.le_mm[0] > 0 for _, s in (*main, *fin)):
            raise ValueError("Expected samples in the starboard CAD half-frame")
        centre_station = manifest["centre_section"]["outer_station_mm"]
        centre_index = next((i for i, (s, _) in enumerate(main) if s == centre_station), 0)
        if not finite_number(centre_station) or not 0 < centre_index < len(main) - 1:
            raise ValueError("Centre-section outer joint must identify an interior main-wing station")
        point, normal = _matching_joint(main[-1][1], fin[0][1], tip_fin["joint_plane_right"])
        if ((np.asarray(main[-2][1].le_mm) - point) @ normal >= 0
                or (np.asarray(fin[1][1].le_mm) - point) @ normal <= 0):
            raise ValueError("Fin joint normal must point from the main wing into the fin")
        if any(section.hinge_fraction is not None for _, section in fin):
            raise ValueError("Fin sections cannot carry elevon intervals")
        fractions, direction = _hinges(main, manifest["elevons"], centre_station)
        sampled_semispan = max(float(np.max(np.abs(section.skin_mm(np.asarray(section.profile))[:, 0])))
                               for _, section in (*main, *fin))
        cap_semispan = cap["projected_semispan_mm"]
        if not finite_number(cap_semispan) or cap_semispan <= 0:
            raise ValueError("Fin cap needs a positive projected semispan")
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"Incomplete or invalid flying-wing geometry: {error}") from error
    return FlyingWingGeometry(
        main, fin, centre_index, fractions, direction, 2 * max(sampled_semispan, cap_semispan) / 1000,
    )


def flying_wing_models(revision, geometry, offset):
    """Use the same bare-main area and MAC for both solver configurations."""
    main = [s for _, s in geometry.main_rows]
    fin = [s for _, s in geometry.fin_rows[1:]]
    bare = build_wing("wing", main, control_name="elevon", symmetric_control=True)
    full = build_wing("wing", main + fin, control_name="elevon", symmetric_control=True)
    reference = wing_reference(bare)
    reference["b_ref"] = geometry.projected_span_m
    for wing in (bare, full):
        for section in wing.xsecs:
            section.xyz_le += offset
    return (asb.Airplane(name=revision, wings=[full], **reference),
            asb.Airplane(name=revision, wings=[bare], **reference))
