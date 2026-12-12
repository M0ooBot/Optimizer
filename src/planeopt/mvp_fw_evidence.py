"""Evaluate WingBuilder's original candidate-specific physical checks."""

import math
import re
from collections import Counter
from itertools import combinations

import numpy as np
from scipy.spatial.transform import Rotation

from .mvp_candidate import FW_STEP_ROLES, PENDING_FULL_CAD_EXPORT
from .mvp_fw_geometry import POINT_TOLERANCE_MM, finite_number, finite_vector

_SPAR_CHECKS = ("straight", "through_all_joints", "tip_engagement", "wall_clearance")
_ENVELOPES = ("pack", "esc", "receiver", "servo_left", "servo_right",
              "tube_socket_left", "tube_socket_right")
_DISC_CLEARANCE_MM = 15
# The servo horn leaves the skin by design and the sockets are printed structure,
# so those parts keep the skin clearance WingBuilder requires (designer, 2026-12-12).
_SKIN_MINIMUM_PARTS = ("pack", "esc", "receiver")
_SPARS = frozenset({"spar_left", "spar_right"})
_PART_PAIRS = frozenset(combinations(sorted((*_ENVELOPES, "motor", *_SPARS)), 2))
# Each tube sits inside the socket on its own side.
_EXEMPT_PAIRS = frozenset({("spar_left", "tube_socket_left"), ("spar_right", "tube_socket_right")})
_ESTIMATED_AXIS = "estimated_axis"
_PACK_TRAVEL_CASES = ("pack_forward", "pack_aft")
_BOX_PARTS = {
    "pack": ("battery", "battery"), "receiver": ("receiver", "receiver"),
    "servo_left": ("servo_elevon_left", "servo"), "servo_right": ("servo_elevon_right", "servo"),
}
# Designer ruling (2026-12-10): the spar sticks into the centre section by at
# least five times its size (the diameter of a round tube). WingBuilder reports
# the floor it applied; the reader holds it to this rule.
CENTRE_SOCKET_ENGAGEMENT_DIAMETERS = 5
# WingBuilder's round SPAR_STOCK entries, in millimetres.
_ROUND_STOCK_DIAMETERS = {"carbon-tube-6mm": 6., "carbon-tube-10mm": 10.}
SECTION_SPAR_SCREEN_SUMMARIES = {
    "concern": "Sampled sections found a concern for the trial spar axis",
    "inconclusive": "Sampled sections provide incomplete coverage of the trial spar axis",
    "no_issue_found": "Sampled sections found no issue for the trial spar axis",
}
_LIGHT_SCREEN_TOLERANCE_MM = 1e-6
_LIGHT_COVERAGE_TOLERANCE_MM = 1.


def _valid_spar_axis(half, side):
    return (finite_vector(half.get("axis_root_mm"))
            and finite_vector(half.get("axis_direction"))
            and math.isclose(math.hypot(*half["axis_direction"]), 1, abs_tol=1e-5)
            and half["axis_direction"][0] * (-1 if side == "right" else 1) > 0)


def _valid_stock_geometry(spar, mass, halves):
    stock = spar.get("stock")
    length = spar.get("installed_length_m")
    stock_diameter = spar.get("stock_diameter_mm")
    channel_diameter = spar.get("channel_diameter_mm")
    return (isinstance(stock, str) and stock in _ROUND_STOCK_DIAMETERS
            and stock == mass["spar_stock_ids"]["wing_spar"]
            and finite_number(length) and length > 0 and length == mass["spar_lengths_m"]["wing_spar"]
            and math.isclose(length, sum(half["installed_length_m"] for half in halves.values()), abs_tol=1e-9)
            and finite_number(stock_diameter) and finite_number(channel_diameter)
            and stock_diameter == _ROUND_STOCK_DIAMETERS[stock] and 0 < stock_diameter <= channel_diameter)


def _light_print_screen_valid(screen):
    if not isinstance(screen, dict) or screen.get("method") != "sampled_sections_and_cap_preview":
        return False
    pieces = screen.get("pieces")
    if (not isinstance(pieces, dict) or pieces.keys() != {"centre_section", "tip_fin_left", "tip_fin_right"}
            or pieces["tip_fin_left"] != pieces["tip_fin_right"]):
        return False
    centre = pieces["centre_section"]
    if not isinstance(centre, dict):
        return False
    for piece in pieces.values():
        if not isinstance(piece, dict):
            return False
        volume, extents, distance = (piece.get(key) for key in (
            "build_volume_mm", "oriented_extents_mm", "sample_pair_distance_mm",
        ))
        if (not finite_vector(volume) or min(volume) <= 0 or max(volume) != min(volume)
                or volume != centre.get("build_volume_mm")
                or not finite_vector(extents) or min(extents) <= 0 or not finite_number(distance)
                or not 0 < distance <= math.hypot(*extents) + _LIGHT_SCREEN_TOLERANCE_MM):
            return False
        expected = "fit_not_found"
        if max(extents) <= volume[0]:
            expected = "sampled_fit"
        elif distance > math.hypot(*volume):
            expected = "exceeds_sampled_space_diagonal"
        if piece.get("verdict") != expected:
            return False
    return True


def _light_half_status(half, side, manifest, geometry, spar, requirements):
    fields = ("installed_length_m", "centre_socket_engagement_mm", "required_centre_socket_engagement_mm",
              "required_full_diameter_engagement_mm")
    if (not isinstance(half, dict) or not _valid_spar_axis(half, side)
            or not all(finite_number(half.get(field)) for field in fields)):
        raise ValueError(f"Invalid light spar axis or engagement measurements for {side}")
    length, engagement, required_socket, required_tip = (half[field] for field in fields)
    socket_floor = CENTRE_SOCKET_ENGAGEMENT_DIAMETERS * spar["stock_diameter_mm"]
    declared_socket = requirements.get("centre_socket_engagement_mm")
    if (length <= 0 or not 0 <= engagement < 1000 * length
            or required_socket < socket_floor or required_tip <= 0
            or required_socket != (socket_floor if declared_socket is None else declared_socket)
            or required_tip != requirements.get("tip_engagement_mm", 20.)):
        raise ValueError(f"Invalid light spar length or engagement requirements for {side}")

    # WingBuilder's main and open-fin rows describe the right side. Express
    # this half in the same frame before checking its root, joint and coverage.
    mirror = np.array([1 if side == "right" else -1, 1, 1])
    root = np.asarray(half["axis_root_mm"]) * mirror
    direction = np.asarray(half["axis_direction"]) * mirror
    section = geometry.main_rows[geometry.centre_index][1]
    root_x = section.le_mm[0]
    if not math.isclose(root[0], root_x, abs_tol=POINT_TOLERANCE_MM):
        raise ValueError(f"Light spar axis does not start at the {side} centre-section joint")
    local_root = np.asarray([section.chord_axis, section.up_axis]) @ (root - section.le_mm)
    outline = np.asarray(section.profile) * section.chord_mm
    low, high = outline.min(axis=0), outline.max(axis=0)
    # The trial line can sit outside the profile if the screen finds a
    # concern. A margin of one local profile thickness keeps those trials
    # while bounding the axes used in the mass model to the joint vicinity.
    thickness = high[1] - low[1] + POINT_TOLERANCE_MM
    if np.any(local_root < low - thickness) or np.any(local_root > high + thickness):
        raise ValueError(f"Light spar axis starts too far from the sampled {side} joint profile")
    screening = half.get("screening")
    if not isinstance(screening, dict):
        raise ValueError(f"Missing light spar screen for {side}")
    margin = screening.get("sampled_wall_margin_mm")
    sampled_start = screening.get("sampled_start_cad_x_mm")
    sampled_end = screening.get("sampled_end_cad_x_mm")
    if not all(map(finite_number, (margin, sampled_start, sampled_end))):
        raise ValueError(f"Invalid light spar screen measurements for {side}")
    sampled_start *= mirror[0]
    sampled_end *= mirror[0]
    span_x = -geometry.projected_span_m * 500
    max_inboard_station = min(0., root_x + required_socket)
    if (not span_x - POINT_TOLERANCE_MM <= sampled_end < root_x
            or not sampled_end < sampled_start <= max_inboard_station + POINT_TOLERANCE_MM):
        raise ValueError(f"Invalid light spar sampling coverage for {side}")
    issues = []
    joint = manifest["tip_fin"]["joint_plane_right"]
    normal = np.asarray(joint["unit_normal"])
    joint_point = np.asarray(joint["point_mm"])
    cos_joint = float(normal @ direction)
    distance = float((joint_point - root) @ normal / cos_joint) if cos_joint > _LIGHT_SCREEN_TOLERANCE_MM else -1.
    radius = spar["channel_diameter_mm"] / 2
    if distance <= 0:
        issues.append("line_does_not_cross_fin_joint_outboard")
        expected_end = (root_x - joint_point[0]) / abs(direction[0]) + required_tip
    else:
        expected_end = distance + radius * math.sqrt(max(0., 1 - cos_joint**2)) / cos_joint + required_tip
    if not math.isclose(1000 * length, engagement + expected_end, abs_tol=_LIGHT_SCREEN_TOLERANCE_MM):
        raise ValueError(f"Light spar installed length disagrees with the {side} axis and engagement")
    if engagement + _LIGHT_SCREEN_TOLERANCE_MM < required_socket:
        issues.append("estimated_socket_engagement_below_requirement")
    if margin < -_LIGHT_SCREEN_TOLERANCE_MM:
        issues.append("sampled_corridor_below_wall_requirement")
    radial_span = radius * math.sqrt(max(0., 1 - direction[0]**2))
    tip_x = root[0] + expected_end * direction[0] - radial_span
    socket_x = root[0] - engagement * direction[0] + radial_span
    if tip_x < span_x - _LIGHT_SCREEN_TOLERANCE_MM:
        issues.append("estimated_tip_engagement_exceeds_sampled_span")
    reported_issues = screening.get("issues")
    # The span's millimetre-to-metre conversion can round at the exact boundary.
    if abs(tip_x - span_x) <= _LIGHT_SCREEN_TOLERANCE_MM and isinstance(reported_issues, list):
        if "estimated_tip_engagement_exceeds_sampled_span" in reported_issues:
            issues.append("estimated_tip_engagement_exceeds_sampled_span")
    incomplete = max(sampled_end - tip_x, socket_x - sampled_start) > _LIGHT_COVERAGE_TOLERANCE_MM
    status = "concern" if issues else "inconclusive" if incomplete else "no_issue_found"
    if reported_issues != issues or screening.get("status") != status:
        raise ValueError(f"Light spar screening disagrees with the {side} estimates")
    return status


def validate_light_analysis(analysis, manifest, geometry, definition):
    """Validate light measurements before using them as mass or screening inputs."""
    if not _light_print_screen_valid(analysis.get("print_fit")):
        raise ValueError("Invalid light section-based print screen")
    spar = analysis.get("spar")
    if not isinstance(spar, dict) or not isinstance(spar.get("halves"), dict) or set(spar["halves"]) != {"left", "right"}:
        raise ValueError("Light analysis needs spar estimates for both halves")
    halves = spar["halves"]
    stock = spar.get("stock")
    diameter = spar.get("stock_diameter_mm")
    channel = spar.get("channel_diameter_mm")
    requirements = definition.get("spar", {})
    if (not isinstance(stock, str) or stock not in _ROUND_STOCK_DIAMETERS
            or not finite_number(diameter) or diameter != _ROUND_STOCK_DIAMETERS[stock]
            or not finite_number(channel) or channel < diameter or not isinstance(requirements, dict)):
        raise ValueError("Invalid light spar stock requirements")
    declared_diameter = requirements.get("stock_diameter_mm")
    declared_channel = requirements.get("channel_diameter_mm")
    if (stock != requirements.get("stock", "carbon-tube-6mm")
            or (declared_diameter is not None and (not finite_number(declared_diameter) or diameter != declared_diameter))
            or channel != (diameter + .4 if declared_channel is None else declared_channel)):
        raise ValueError("Light spar stock differs from the exported definition")
    statuses = {_light_half_status(half, side, manifest, geometry, spar, requirements)
                for side, half in halves.items()}
    if not _valid_stock_geometry(spar, manifest["mass_geometry"], halves):
        raise ValueError("Light spar stock or installed length disagrees with candidate mass geometry")
    screening = spar.get("screening")
    aggregate = next(status for status in SECTION_SPAR_SCREEN_SUMMARIES if status in statuses)
    if screening != {"method": "sampled_sections", "status": aggregate}:
        raise ValueError("Light spar aggregate screen disagrees with the half estimates")


def _source_mismatch(candidate, source, workbook_sha256):
    if not isinstance(source, dict) or source.get("producer") != "WingBuilder":
        return "Source artifact does not identify the WingBuilder checker"
    for key in ("sections_sha256", "source_revision", "datum_offset_xyz_m"):
        if source.get(key) != candidate.manifest.get(key):
            return f"WingBuilder evidence is stale for the candidate {key}"
    if not workbook_sha256 or source.get("workbook_sha256") != workbook_sha256:
        return "WingBuilder evidence is stale without a matching evaluation workbook"
    return None


def _cad_matches(candidate, actual, roles):
    return isinstance(actual, dict) and set(actual) == set(roles) and all(
        digest and candidate.hashes.get(f"{manifest_role}.step") == digest
        for role, manifest_role in roles.items() for digest in (actual[role],)
    )


def _check_flags(value):
    return (isinstance(value, dict) and set(value) == set(_SPAR_CHECKS)
            and all(type(flag) is bool for flag in value.values()))


def _valid_spar_half(half, side):
    measurements = (
        "installed_length_m", "centre_socket_engagement_mm", "full_diameter_stock_engagement_mm",
        "required_full_diameter_engagement_mm", "required_wall_mm",
    )
    if (not all(finite_number(half.get(key)) for key in measurements)
            or not _valid_spar_axis(half, side)):
        return False
    length = half["installed_length_m"]
    socket = half["centre_socket_engagement_mm"]
    tip = half["full_diameter_stock_engagement_mm"]
    required_tip = half["required_full_diameter_engagement_mm"]
    required_wall = half["required_wall_mm"]
    required_socket = half.get("required_centre_socket_engagement_mm")
    wall = half.get("min_wall_mm")
    flags = half.get("checks")
    if (not _check_flags(flags) or "min_wall_mm" not in half
            or length <= 0
            or not 0 <= socket <= 1000 * length or tip > 1000 * length
            or min(required_tip, required_wall) < 0
            or (required_socket is not None and (not finite_number(required_socket) or required_socket < 0))
            or (wall is not None and not finite_number(wall))
            or ("worst_skin_point_mm" in half and not finite_vector(half["worst_skin_point_mm"]))):
        return False
    if not all(flags.values()) and not (
            isinstance(half.get("failure_reason"), str) and half["failure_reason"].strip()):
        return False
    return (
        (not flags["through_all_joints"] or required_socket is None or socket >= required_socket)
        and (not flags["tip_engagement"] or tip >= required_tip)
        and (not flags["wall_clearance"] or (wall is not None and wall >= required_wall))
    )


def flying_wing_spar_verdict(candidate, workbook_sha256):
    source = candidate.spar
    mismatch = _source_mismatch(candidate, source, workbook_sha256)
    if mismatch:
        return None, mismatch, {}
    spar_map = source.get("spars")
    if not isinstance(spar_map, dict) or set(spar_map) != {"wing_spar"}:
        return None, "WingBuilder spar results must describe wing_spar only", {}
    spar = spar_map["wing_spar"]
    if not isinstance(spar, dict) or not _check_flags(source.get("checks")):
        return None, "WingBuilder spar checks are incomplete", {}
    halves = spar.get("halves")
    if not isinstance(halves, dict) or set(halves) != {"left", "right"}:
        return None, "WingBuilder spar evidence must cover both halves", {}
    for side, half in halves.items():
        if not isinstance(half, dict) or not _cad_matches(candidate, half.get("step_sha256"), {
            "outer_panel": f"outer_panel_{side}", "centre_section": "centre_section",
            "tip_fin": f"tip_fin_{side}",
        }):
            return None, f"WingBuilder spar evidence is stale for {side} CAD", {}
        if not _valid_spar_half(half, side):
            return None, f"WingBuilder spar evidence is incomplete or inconsistent for {side}", {}
    for key in _SPAR_CHECKS:
        if source["checks"][key] != all(half["checks"][key] for half in halves.values()):
            return None, f"WingBuilder spar aggregate disagrees with the half results: {key}", {}
    mass = candidate.manifest["mass_geometry"]
    if not _valid_stock_geometry(spar, mass, halves):
        return None, "WingBuilder spar stock, channel or installed length evidence is inconsistent", {}
    detail = dict(wing_spar=spar, checks=source["checks"])
    stock_diameter = spar["stock_diameter_mm"]
    floor = CENTRE_SOCKET_ENGAGEMENT_DIAMETERS * stock_diameter
    for side, half in halves.items():
        if half.get("required_centre_socket_engagement_mm") is None:
            return None, (f"WingBuilder {side} spar evidence has no required centre-socket engagement: it is stale "
                          f"or predates the {CENTRE_SOCKET_ENGAGEMENT_DIAMETERS}x-diameter socket rule; "
                          "re-run WingBuilder's spar check"), detail
    for side, half in halves.items():
        required = half["required_centre_socket_engagement_mm"]
        if required < floor * (1 - 1e-9):
            return False, (f"WingBuilder {side} spar evidence requires {required:g} mm of centre-socket engagement, "
                           f"under {floor:g} mm ({CENTRE_SOCKET_ENGAGEMENT_DIAMETERS} x the {stock_diameter:g} mm "
                           "stock, designer 2026-12-10)"), detail
    for side, half in halves.items():
        for key in _SPAR_CHECKS:
            if not half["checks"][key]:
                return False, f"WingBuilder {side} spar check failed ({key}): {half['failure_reason']}", detail
    return True, "WingBuilder straight-spar checks passed for both installed halves", detail


def _judge_clearance(result, intent_minimum):
    """Return the valid fields of a clearance with the minimum it must meet, and whether the row is complete.

    The fields are None without a finite clearance.
    """
    if not isinstance(result, dict) or not finite_number(result.get("min_clearance_mm")):
        return None, False
    clearance, required = result["min_clearance_mm"], result.get("required_clearance_mm")
    ends = result.get("sweep_endpoints_xyz_m")
    valid = {
        "required_clearance_mm": finite_number(required) and required >= 0,
        "limiting_point_xyz_m": finite_vector(result.get("limiting_point_xyz_m")),
        "pass": type(result.get("pass")) is bool,
        "diameter_mm": finite_number(result.get("diameter_mm")),
        "coverage": isinstance(result.get("coverage"), str),
        "sweep_endpoints_xyz_m": isinstance(ends, list) and all(map(finite_vector, ends)),
    }
    row = {"min_clearance_mm": clearance, **{key: result[key] for key, known in valid.items() if known}}
    has_required = valid["required_clearance_mm"]
    agrees = has_required and valid["pass"] and result["pass"] == (clearance >= required)
    # Without an intent minimum, WingBuilder's requirement governs even if its pass flag is wrong.
    counts = agrees or (has_required and intent_minimum is None)
    row["minimum_mm"] = max(intent_minimum or 0, required if counts else 0)
    return row, agrees and valid["limiting_point_xyz_m"]


def _shortfall(label, measured, minimum):
    """Name a short clearance, in full when rounding would make it look equal to its minimum."""
    if f"{measured:g}" != f"{minimum:g}":
        measured, minimum = f"{measured:g}", f"{minimum:g}"
    return f"{label} {measured} mm (minimum {minimum} mm)"


def _valid_catalog_axis(value):
    return (isinstance(value, dict) and finite_vector(value.get("direction"))
            and finite_vector(value.get("base"))
            and math.isclose(math.hypot(*value["direction"]), 1., abs_tol=1e-6))


def _valid_catalog_envelope(value):
    return (isinstance(value, dict) and finite_vector(value.get("min")) and finite_vector(value.get("max"))
            and all(low < high for low, high in zip(value["min"], value["max"], strict=True)))


def _valid_propeller_sweep(disc, geometry, part):
    hub = geometry.get("hub_axis")
    limits = geometry.get("swept_axial_limits_mm")
    centres = disc.get("sweep_endpoints_xyz_m")
    if (disc.get("coverage") != "swept_cylinder_lower_bound" or not _valid_catalog_axis(hub)
            or not isinstance(limits, list) or len(limits) != 2
            or not all(map(finite_number, limits)) or limits[0] >= limits[1]
            or not isinstance(centres, list) or len(centres) != 2 or not all(map(finite_vector, centres))
            or part.station_xyz_m is None):
        return False
    axis = np.asarray(hub["direction"])
    base = np.asarray(hub["base"])
    perpendicular = base - (base @ axis) * axis
    rotation = Rotation.from_euler("xyz", part.rotation_xyz_deg or (0., 0., 0.), degrees=True)
    expected = rotation.apply((perpendicular + np.outer(limits, axis)) / 1000) + part.station_xyz_m
    return np.allclose(centres, expected, atol=1e-9, rtol=0)


def _installation_geometry_gaps(measured, disc, inputs, catalog):
    if not isinstance(measured, dict) or not measured:
        return ["WingBuilder did not record the catalog geometry used"]
    if inputs is None or catalog is None or len(inputs.power_channels) != 1:
        return ["The installed parts for the single-pusher clearance evidence are unresolved"]
    motor, propeller, esc = inputs.power_channels[0]
    roles = _BOX_PARTS | {"esc": (esc, "esc"), "motor": (motor, "motor"),
                         "propeller": (propeller, "propeller")}
    gaps = []
    for role, (component, kind) in roles.items():
        part = inputs.parts.get(component)
        catalog_id = part.catalog_id if part else None
        part_evidence = measured.get(role)
        entry = catalog.get(catalog_id, {})
        if not catalog_id or not isinstance(part_evidence, dict) or part_evidence.get("catalog_id") != catalog_id:
            gaps.append(f"{role} does not identify the installed catalog part")
            continue
        geometry = entry.get("geometry_mm") or {}
        source = entry.get("geometry_source") or {}
        if not isinstance(geometry, dict) or not isinstance(source, dict):
            gaps.append(f"{role} lacks approved, matching STEP-derived catalog geometry")
            continue
        digest = source.get("sha256")
        if (entry.get("approval") != "approved" or entry.get("kind") != kind
                or geometry.get("units") != "mm" or not geometry.get("frame")
                or not entry.get("maker") or not entry.get("part_number")
                or source.get("maker") != entry["maker"] or source.get("part_number") != entry["part_number"]
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                or digest != part_evidence.get("step_sha256") or part_evidence.get("approved_geometry") is not True
                or not all(source.get(field) for field in ("file", "derivation", "identity_basis"))
                or not (source.get("url") or source.get("supplied"))):
            gaps.append(f"{role} lacks approved, matching STEP-derived catalog geometry")
            continue
        basis = part_evidence.get("basis")
        if role == "motor":
            if basis != "catalog_shaft_axis" or not _valid_catalog_axis(geometry.get("output_shaft")):
                gaps.append("motor thrust axis is unverified against the installed shaft geometry")
            if not _valid_catalog_envelope(geometry.get("envelope")):
                gaps.append("motor has no valid catalog envelope for its part gaps")
        elif role == "propeller":
            diameter = geometry.get("swept_diameter_mm")
            if (basis != "catalog_hub_and_swept_cylinder" or not finite_number(diameter) or diameter <= 0
                    or (source.get("deployed_assembly") is not True)
                    or disc.get("diameter_mm") != diameter
                    or not _valid_propeller_sweep(disc, geometry, part)):
                gaps.append("propeller clearance does not verify the installed swept diameter and axial bounds")
        elif basis != "catalog_envelope" or not _valid_catalog_envelope(geometry.get("envelope")):
            gaps.append(f"{role} clearance was measured using a provisional envelope")
    return gaps


def _part_pair(entry):
    """Return the entry's two part names in sorted order, or None if it names no known pair."""
    if not isinstance(entry, list) or not all(isinstance(name, str) for name in entry):
        return None
    pair = tuple(sorted(entry))
    return pair if pair in _PART_PAIRS else None


def _pair_names(pairs):
    return ", ".join(" to ".join(pair) for pair in sorted(pairs))


def _on_pack_travel(station, inputs):
    """Whether a pack station lies on the straight travel between the workbook's pack stations."""
    if inputs is None or not finite_vector(station) or not inputs.cases.keys() >= set(_PACK_TRAVEL_CASES):
        return False
    start, end = (np.asarray(inputs.cases[case].placements["battery"]) for case in _PACK_TRAVEL_CASES)
    point = np.asarray(station, dtype=float)
    travel = end - start
    along = np.clip((point - start) @ travel / (travel @ travel), 0, 1)
    return bool(np.linalg.norm(start + along * travel - point) <= POINT_TOLERANCE_MM / 1000)


def _judge_part_gap(pair, entry, part_gap_min, inputs, *, light):
    """Return the validated fields of one measured pair, or None without a finite gap, and its problems."""
    gap, required, basis, station = (entry.get(key) for key in ("gap_mm", "required_mm", "basis", "pack_station_xyz_m"))
    if not finite_number(gap):
        return None, ["no finite gap_mm"]
    spar = not _SPARS.isdisjoint(pair)
    consistent = (finite_number(required) and required >= 0 and type(entry.get("pass")) is bool
                  and entry["pass"] == (gap >= required))
    row = dict(parts=list(pair), gap_mm=gap, minimum_mm=max(part_gap_min or 0, required if consistent else 0))
    problems = [] if consistent else ["an inconsistent required_mm or pass"]
    # A light export always estimates the spar axis. A full export measures it.
    if spar and (light or basis == _ESTIMATED_AXIS):
        row["basis"] = _ESTIMATED_AXIS
    if basis != (_ESTIMATED_AXIS if light and spar else None):
        problems.append(f"the wrong basis {basis!r}")
    if "pack" in pair:
        if _on_pack_travel(station, inputs):
            row["pack_station_xyz_m"] = station
        else:
            problems.append("no pack_station_xyz_m on the workbook's pack travel")
    return row, problems


def _part_gap_findings(block, part_gap_min, inputs, *, light):
    """Judge the part gaps against the intent.

    Return the failures, the reasons to keep W9 open and the validated rows.
    """
    if not isinstance(block, dict) or not isinstance(block.get("pairs"), list):
        return [], ["The part gaps were not judged: part_clearances is missing or malformed"], []
    reasons = [] if part_gap_min is not None else ["The intent declares no part_gap_min"]
    lists = {key: block[key] if isinstance(block.get(key), list) else [] for key in ("exempt", "pairs", "open")}
    reasons.extend(f"part_clearances has no valid {key} list" for key in lists if not isinstance(block.get(key), list))
    exempt = {_part_pair(entry) for entry in lists["exempt"]} & _EXEMPT_PAIRS
    reasons.extend(f"The exemption {entry} is not allowed" for entry in lists["exempt"]
                   if _part_pair(entry) not in _EXEMPT_PAIRS)
    if not finite_number(block.get("required_mm")) or block["required_mm"] < 0:
        reasons.append("part_clearances has no valid required_mm")
    failures, concerns, rows, listed, open_pairs = [], [], [], Counter(), {}
    for group in ("pairs", "open"):
        for entry in lists[group]:
            pair = _part_pair(entry.get("parts")) if isinstance(entry, dict) else None
            if pair is None:
                reasons.append(f"{entry} does not name a known pair of parts")
                continue
            listed[pair] += 1
            if group == "open":
                open_pairs.setdefault(str(entry.get("reason") or "No reason given"), []).append(pair)
                continue
            if pair in _EXEMPT_PAIRS:
                continue
            row, problems = _judge_part_gap(pair, entry, part_gap_min, inputs, light=light)
            if problems:
                reasons.append(f"{_pair_names([pair])} has {' and '.join(problems)}")
            if row is None:
                continue
            rows.append(row)
            if row["gap_mm"] < row["minimum_mm"]:
                (concerns if "basis" in row else failures).append(
                    _shortfall(_pair_names([pair]), row["gap_mm"], row["minimum_mm"]))
    if concerns:
        reasons.insert(0, f"Concern on the estimated spar axis: {', '.join(concerns)}")
    reasons.extend(f"{reason} ({_pair_names(pairs)})" for reason, pairs in open_pairs.items())
    for label, pairs in (
        ("listed more than once", [pair for pair, count in listed.items() if count > 1]),
        ("exempt but listed", _EXEMPT_PAIRS & listed.keys()),
        ("not reported", _PART_PAIRS - exempt - listed.keys()),
    ):
        if pairs:
            reasons.append(f"Pairs {label}: {_pair_names(pairs)}")
    return failures, reasons, rows


def _light_envelope_verdict(candidate, workbook_sha256, catalog_sha256, part_gap_min, inputs):
    """Fail a light export on its measured part gaps. Nothing in it can confirm W9."""
    if not candidate.light_inputs_match(workbook_sha256, catalog_sha256):
        return None, (f"{PENDING_FULL_CAD_EXPORT}. The part gaps were not judged: the light export used "
                      "a different workbook or catalog"), {}
    failures, reasons, rows = _part_gap_findings(
        candidate.light_analysis.get("part_clearances"), part_gap_min, inputs, light=True)
    detail = dict(part_gaps=rows, part_gap_min_mm=part_gap_min, part_clearance_gaps=reasons)
    if failures:
        return False, f"WingBuilder clearance checks failed for {', '.join(failures)}", detail
    return None, ". ".join([PENDING_FULL_CAD_EXPORT, *reasons]), detail


def _installation_findings(source, propeller_disc_clearance_min, equipment_skin_clearance_min, inputs, catalog):
    """Judge the skin and propeller clearances. Return the failures, the reasons to keep W9 open and the detail."""
    envelopes = source.get("envelopes")
    envelopes = envelopes if isinstance(envelopes, dict) else {}
    judged = {name: _judge_clearance(
        envelopes.get(name), equipment_skin_clearance_min if name in _SKIN_MINIMUM_PARTS else None)
        for name in _ENVELOPES}
    judged["propeller_disc"] = _judge_clearance(source.get("propeller_disc"), propeller_disc_clearance_min)
    rows = {name: row for name, (row, _) in judged.items() if row}
    disc = rows.pop("propeller_disc", None)
    not_checked = source.get("not_checked", [])
    named = [item for item in (not_checked if isinstance(not_checked, list) else [])
             if isinstance(item, str) and item.strip()]
    detail = dict(
        envelopes=rows, propeller_disc=disc,
        propeller_disc_clearance_mm=disc and disc["min_clearance_mm"],
        propeller_disc_clearance_min_mm=propeller_disc_clearance_min,
        equipment_skin_clearance_min_mm=equipment_skin_clearance_min,
    )
    # For example a catalog servo's horn, which leaves the skin by design.
    if named:
        detail["not_checked"] = named
    invalid = [*(name for name, (_, complete) in judged.items() if not complete),
               *sorted(envelopes.keys() - set(_ENVELOPES)), *(["not_checked"] if named != not_checked else [])]
    measured = source.get("catalog_geometry")
    gaps = _installation_geometry_gaps(measured, disc or {}, inputs, catalog)
    if isinstance(measured, dict):
        detail["catalog_geometry"] = {
            role: {key: value for key, value in part.items() if value is None or isinstance(value, (str, bool))}
            for role, part in measured.items() if isinstance(part, dict)
        }
    if invalid:
        gaps.append(f"WingBuilder installation clearances are incomplete or inconsistent ({', '.join(invalid)})")
    if equipment_skin_clearance_min is None:
        gaps.append("The intent declares no equipment_skin_clearance_min")
    failures = [_shortfall(f"{name} to skin", row["min_clearance_mm"], row["minimum_mm"])
                for name, row in rows.items() if row["min_clearance_mm"] < row["minimum_mm"]]
    if disc and disc["min_clearance_mm"] < disc["minimum_mm"]:
        if disc.get("coverage") == "swept_cylinder_lower_bound":
            gaps.append("The swept cylinder lower bound does not prove the required propeller clearance")
        else:
            failures.append("propeller_disc")
    if gaps:
        detail["catalog_geometry_gaps"] = gaps
    return failures, gaps, detail


def flying_wing_envelope_verdict(candidate, workbook_sha256, catalog_sha256,
                                *, propeller_disc_clearance_min=_DISC_CLEARANCE_MM, part_gap_min=None,
                                equipment_skin_clearance_min=None, inputs=None, catalog=None):
    if candidate is not None and candidate.export_mode == "light":
        return _light_envelope_verdict(candidate, workbook_sha256, catalog_sha256, part_gap_min, inputs)
    if candidate is None or candidate.envelope is None:
        return None, "WingBuilder envelope evidence is missing for this revision", {}
    source = candidate.envelope
    mismatch = _source_mismatch(candidate, source, workbook_sha256)
    if mismatch:
        return None, mismatch, {}
    if not catalog_sha256 or source.get("catalog_sha256") != catalog_sha256:
        return None, "WingBuilder envelope evidence is stale for the installation catalog", {}
    if not _cad_matches(candidate, source.get("step_sha256"), {role: role for role in FW_STEP_ROLES}):
        return None, "WingBuilder envelope evidence is stale for assembled or delivered STEP CAD", {}
    failures, gaps, detail = _installation_findings(
        source, propeller_disc_clearance_min, equipment_skin_clearance_min, inputs, catalog)
    part_failures, reasons, rows = _part_gap_findings(source.get("part_clearances"), part_gap_min, inputs, light=False)
    detail.update(part_gaps=rows, part_gap_min_mm=part_gap_min, part_clearance_gaps=reasons)
    if failures + part_failures:
        return False, f"WingBuilder clearance checks failed for {', '.join(failures + part_failures)}", detail
    if gaps + reasons:
        return None, "WingBuilder clearances are provisional. " + ". ".join(gaps + reasons), detail
    return True, "WingBuilder installation, part-gap and propeller-disc clearances passed", detail
