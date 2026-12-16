"""Offline M8 workload expectations from public, pre-dispatch input declarations."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
from math import isfinite
import re
from zipfile import BadZipFile, ZipFile


_HASH = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"[A-Za-z0-9_-]+")
_BENCHMARK_PHASES = ("cruise", "fast", "low_speed")
_MASS_CASES = ("low", "expected", "high")


class MissionDeclarationError(ValueError):
    """An ambiguous or contradictory declaration cannot produce dispatch work."""


def _number(value):
    return type(value) is int or (type(value) is float and isfinite(value))


def _positive(value):
    return _number(value) and value > 0


def _vector(value, length=3):
    return isinstance(value, (list, tuple)) and len(value) == length and all(map(_number, value))


def _object(value, label):
    if not isinstance(value, Mapping):
        raise MissionDeclarationError(f"{label} must be an object")
    return value


def _list(value, label):
    if not isinstance(value, list):
        raise MissionDeclarationError(f"{label} must be a list")
    return value


def _id(value, label):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise MissionDeclarationError(f"{label} is not a valid ID")
    return value


def _unique(values, label):
    for value, count in Counter(values).items():
        if count > 1:
            raise MissionDeclarationError(f"duplicate {label}: {value}")


def _ids(values, label):
    IDs = [_id(value, label) for value in _list(values, label)]
    _unique(IDs, label)
    return IDs


def _named(values, label):
    rows = [_object(value, label) for value in _list(values, label)]
    _unique((_id(row.get("id"), label) for row in rows), label)
    return rows


def _sha(value):
    return isinstance(value, str) and _HASH.fullmatch(value) is not None


def _digest(value):
    def canonical(item):
        if isinstance(item, Mapping):
            return {key: canonical(value) for key, value in item.items()}
        if isinstance(item, (list, tuple)):
            return [canonical(value) for value in item]
        if type(item) is float and item.is_integer():
            return int(item)
        return item

    return sha256(json.dumps(canonical(value), sort_keys=True, allow_nan=False,
                             separators=(",", ":")).encode()).hexdigest()


def _speed_problem(point):
    return not _positive(point.get("speed_m_s")) or not (
        isinstance(point.get("source"), str) and point["source"].strip()
    )


def _atmosphere_problem(atmosphere):
    return not all(_positive(atmosphere.get(key)) for key in (
        "density_kg_m3", "temperature_k", "pressure_pa", "dynamic_viscosity_pa_s",
    ))


def _installed_problem(place):
    return not (
        _positive(place.get("mass_kg")) and _vector(place.get("cg_xyz_m"))
        and _number(place.get("battery_x_m"))
    )


def validate_mission(mission, protocol):
    """Validate public M0 declarations; unavailable usable inputs remain explicit gaps."""
    mission = _object(mission, "mission")
    protocol = _object(protocol, "protocol")
    if mission.get("schema") != "fw-mission-v1" or protocol.get("schema") != "fw-plan-protocol-v1":
        raise MissionDeclarationError("unsupported public mission or protocol schema")
    if type(mission.get("static")) is not bool:
        raise MissionDeclarationError("static applicability must be a Boolean")
    if not isinstance(mission.get("revision"), str) or not mission["revision"].strip():
        raise MissionDeclarationError("revision must be declared")
    primary = _object(mission.get("primary"), "primary context")
    contexts = _named([primary, *_list(mission.get("variations", []), "variations")], "context ID")
    if primary.get("mass_case") != "expected":
        raise MissionDeclarationError("primary context must declare expected mass")
    day_mass = []
    days = {}
    primary_temperature = _object(primary.get("atmosphere"), "primary atmosphere").get("temperature_k")
    for context in contexts:
        mass_case = context.get("mass_case")
        if mass_case not in _MASS_CASES:
            raise MissionDeclarationError(f"invalid mass case: {mass_case}")
        atmosphere = _object(context.get("atmosphere"), "atmosphere")
        day = _id(atmosphere.get("day"), "day")
        if day in days and days[day] != atmosphere:
            raise MissionDeclarationError(f"contradictory atmospheres for day {day}")
        days[day] = atmosphere
        day_mass.append((day, mass_case))
        observed_temperature = atmosphere.get("temperature_k")
        if _positive(primary_temperature) and _positive(observed_temperature) and observed_temperature > primary_temperature:
            raise MissionDeclarationError("primary context must be on a warmest declared day")
        _named(context.get("placements"), f'{context["id"]} placement ID')
    _unique(day_mass, "day/mass pair")

    forward = _id(mission.get("forward"), "forward placement")
    aft = _id(mission.get("aft"), "aft placement")
    if forward == aft:
        raise MissionDeclarationError("forward and aft placement IDs must be distinct")
    cruise_places = _ids(mission.get("cruise_placements", []), "cruise placement ID")
    if mission.get("cruise") is not None and not cruise_places:
        raise MissionDeclarationError("declared cruise requires at least one placement")
    grid = _ids(mission.get("grid", []), "grid placement ID")
    limits = _object(protocol.get("limits"), "limits")
    max_grid = limits.get("max_cg_stations")
    if type(max_grid) is not int or max_grid < 0 or len(grid) > max_grid:
        raise MissionDeclarationError("grid exceeds or lacks the declared station limit")
    stops = _object(mission.get("signed_control_stops_deg"), "signed stops")
    for side in ("left", "right"):
        if not _vector(stops.get(side), 2) or not stops[side][0] < 0 < stops[side][1]:
            raise MissionDeclarationError(f"{side} signed stops must straddle zero")
    launches = _named(mission.get("launch"), "launch role")
    for phase in _BENCHMARK_PHASES:
        if mission.get(phase) is not None:
            _object(mission[phase], phase)
    if launches:
        path = mission.get("climb_path_limit_deg")
        if path is not None and (not _positive(path) or path >= 90):
            raise MissionDeclarationError("climb path limit must satisfy 0 < angle < 90 degrees")
        target = mission.get("climb_target_m_s")
        if target is not None and not _positive(target):
            raise MissionDeclarationError("climb target must be positive")
    settings = protocol.get("pitch_settings_deg")
    if not _vector(settings) or not settings[0] < settings[1] == 0 < settings[2] or settings[0] != -settings[2]:
        raise MissionDeclarationError("pitch settings must be the two symmetric band edges and zero")
    if not _positive(protocol.get("helix_target")):
        raise MissionDeclarationError("positive helix magnitude required")
    if mission.get("low_speed") is not None:
        angles = _list(protocol.get("vsm_angles_deg"), "VSM angles")
        if not angles or not all(map(_number, angles)) or any(a >= b for a, b in zip(angles, angles[1:])):
            raise MissionDeclarationError("VSM angles must be finite and strictly increasing")
        refinements = limits.get("vsm_refinements")
        if type(refinements) is not int or refinements < 0:
            raise MissionDeclarationError("VSM refinement limit must be a nonnegative integer")


@dataclass(frozen=True)
class ExportEligibility:
    gaps: tuple[str, ...]
    input_sha256: str

    @property
    def eligible(self):
        return not self.gaps


def inspect_public_export(candidate_json, definition_json, sections_json, workbook):
    """Check structural public offline input support and verify declared file hashes."""
    hashes = [sha256(data).hexdigest() for data in (candidate_json, definition_json, sections_json, workbook)]
    digest = _digest(hashes)
    try:
        candidate, definition, sections = map(json.loads, (candidate_json, definition_json, sections_json))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ExportEligibility(("export documents must be valid JSON",), digest)
    gaps = []
    if not all(isinstance(item, Mapping) for item in (candidate, definition, sections)):
        return ExportEligibility(("export documents must be JSON objects",), digest)
    if candidate.get("schema_version") != 1 or candidate.get("tail_type") != "none":
        gaps.append("requires a version 1 tailless export")
    for label, raw in (("definition", definition_json), ("sections", sections_json)):
        actual = {sha256(raw).hexdigest(), sha256(raw.replace(b"\r\n", b"\n")).hexdigest()}
        if candidate.get(f"{label}_sha256") not in actual:
            gaps.append(f"{label} hash does not match export")
    try:
        with ZipFile(BytesIO(workbook)) as archive:
            workbook_xml = {"[Content_Types].xml", "xl/workbook.xml"} <= set(archive.namelist())
    except BadZipFile:
        workbook_xml = False
    if not workbook_xml:
        gaps.append("workbook is missing or is not an XLSX container")
    if not _vector(candidate.get("datum_offset_xyz_m")):
        gaps.append("datum offset must be a finite XYZ vector")
    fin = candidate.get("tip_fin")
    wing = candidate.get("wing_key")
    fin_key = fin.get("sections_key") if isinstance(fin, Mapping) else None
    for label, key in (("wing", wing), ("fin", fin_key)):
        stations = sections.get(key) if isinstance(key, str) else None
        if not isinstance(stations, list) or len(stations) < 2:
            gaps.append(f"requires at least two {label} sections")
            continue
        previous = None
        for row in stations:
            if not isinstance(row, list) or len(row) != 2 or not _number(row[0]) or (
                previous is not None and row[0] <= previous
            ) or not isinstance(row[1], Mapping):
                gaps.append(f"{label} sections must have unique increasing stations")
                break
            previous = row[0]
            station = row[1]
            if not _positive(station.get("chord_mm")) or not all(
                _vector(station.get(key)) for key in ("le_mm", "chord_axis", "up_axis")
            ) or not isinstance(station.get("profile"), list) or len(station["profile"]) < 3 or not all(
                _vector(point, 2) for point in station["profile"]
            ):
                gaps.append(f"{label} section requires valid chord, axes and profile")
                break
    elevons = candidate.get("elevons")
    for side in ("left", "right"):
        surface = elevons.get(f"elevon_{side}") if isinstance(elevons, Mapping) else None
        if not isinstance(surface, Mapping) or not all(
            _vector(surface.get(key)) for key in ("hinge_start_mm", "hinge_end_mm")
        ) or surface["hinge_start_mm"] == surface["hinge_end_mm"]:
            gaps.append(f"requires a nondegenerate {side} elevon hinge")
    return ExportEligibility(tuple(gaps), digest)


@dataclass(frozen=True)
class ExpectedRow:
    case_id: str
    phase: str
    mode: str
    context_id: str | None = None
    role_id: str | None = None
    placement_id: str | None = None
    speed_m_s: float | None = None
    speed_source: str | None = None
    climb_target_m_s: float | None = None
    parent_id: str | None = None
    pitch_offset_deg: float | None = None
    sign: int | None = None
    helix_target: float | None = None
    requires: tuple[str, ...] = ()
    candidate_parents: tuple[str, ...] = ()
    seed_id: str | None = None
    conditional: bool = False
    gap: str | None = None
    input_sha256: str = ""
    physical_sha256: str = ""

    def binding_fields(self):
        """Cross-stage semantic identity, normalized to JSON-compatible values."""
        return json.loads(json.dumps(asdict(self), allow_nan=False))


def enumerate_roster(mission, protocol, *, geometry_sha256=None, flow5_supported=None):
    """Enumerate routine direct cases, signed commands and visible prerequisites.

    Use a verified export hash for geometry-bound comparisons. Supply flow5 support
    only from an independently established translation qualification for that geometry.
    """
    validate_mission(mission, protocol)
    if geometry_sha256 is not None and not _sha(geometry_sha256):
        raise ValueError("geometry_sha256 requires a lowercase SHA-256")
    if flow5_supported is not None and type(flow5_supported) is not bool:
        raise ValueError("flow5_supported must be a Boolean or None")
    if flow5_supported and geometry_sha256 is None:
        raise ValueError("flow5 translation qualification must be bound to geometry")
    contexts = [mission["primary"], *mission.get("variations", [])]
    primary = contexts[0]
    forward, aft = mission["forward"], mission["aft"]
    path, target = mission.get("climb_path_limit_deg"), mission.get("climb_target_m_s")
    has_stops = mission["signed_control_stops_deg"]
    source_hashes = _object(mission.get("source_hashes", {}), "source hashes")
    if not all(_sha(value) for value in source_hashes.values()):
        raise MissionDeclarationError("source hashes must be lowercase SHA-256 values")
    installation = _object(mission.get("installation", {}), "installation")
    shared = dict(geometry_sha256=geometry_sha256, revision=mission["revision"],
                  source_hashes=source_hashes, installation=installation)
    powered_input = all(_vector(installation.get(key)) for key in ("thrust_point_xyz_m", "thrust_axis"))
    powered_input = powered_input and any(installation["thrust_axis"]) and all(
        isinstance(installation.get(key), str) and installation[key].strip()
        for key in ("motor_catalog_id", "propeller_catalog_id")
    )

    rows = {}
    w4_cases = []
    flow_candidates = {"cruise": [], "climb": []}
    roll_parents = []
    w7_by_day = {}
    installation_ids = ("inputs.geometry", "inputs.mass", "inputs.propulsion", "inputs.control-stops")
    geometry_id, mass_id, propulsion_id, stops_id = installation_ids

    def put(case_id, phase, mode, *, physical=None, **fields):
        physical_sha256 = _digest(dict(shared, physical=physical))
        input_sha256 = _digest(dict(case_id=case_id, phase=phase, mode=mode,
                                    physical_sha256=physical_sha256, fields=fields))
        row = ExpectedRow(case_id, phase, mode, physical_sha256=physical_sha256,
                          input_sha256=input_sha256, **fields)
        if case_id in rows:
            raise MissionDeclarationError(f"duplicate case ID: {case_id}")
        rows[case_id] = row
        return row

    put(geometry_id, "prerequisite", "geometry", gap=None if geometry_sha256 else "geometry-unbound")
    put(mass_id, "prerequisite", "installed-mass", requires=(geometry_id,))
    put(propulsion_id, "prerequisite", "propulsion", requires=(geometry_id,),
        gap=None if powered_input else "missing-installed-propulsion")
    put(stops_id, "prerequisite", "signed-controls", requires=(geometry_id,), physical=has_stops)

    for context in contexts:
        context_id = context["id"]
        atmosphere = context["atmosphere"]
        places = {place["id"]: place for place in context["placements"]}
        expected_mass = context["mass_case"] == "expected"
        w7_by_day.setdefault(atmosphere["day"], {})[context["mass_case"]] = context
        atmosphere_id = f"{context_id}.inputs.atmosphere"
        put(atmosphere_id, "prerequisite", "atmosphere", context_id=context_id, physical=atmosphere,
            gap="missing-atmosphere" if _atmosphere_problem(atmosphere) else None)

        def add(phase, mode, placement, point, *, role=None, seed=None, w4=False, gap=None):
            suffix = () if phase == "static" else (role, mode) if role else (mode,)
            case_id = ".".join((context_id, phase, *suffix))
            place = places.get(placement, {})
            speed = point.get("speed_m_s")
            requirements = (mass_id, atmosphere_id) if mode == "static" else (
                geometry_id, mass_id, atmosphere_id, stops_id
            )
            if mode != "off":
                requirements += (propulsion_id,)
            if not gap:
                if phase != "static" and _speed_problem(point):
                    gap = "missing-declared-speed"
                elif _installed_problem(place):
                    gap = "missing-installed-mass-or-cg"
                elif _atmosphere_problem(atmosphere):
                    gap = "missing-atmosphere"
                elif mode != "off" and not powered_input:
                    gap = "missing-installed-propulsion"
                elif mode in ("full", "steady") and path is None:
                    gap = "missing-climb-path-limit"
            requested_speed = speed if _number(speed) else None
            source = point.get("source")
            physical = dict(
                atmosphere=atmosphere, speed_m_s=requested_speed, power_mode=mode,
                cg_xyz_m=place.get("cg_xyz_m"), mass_kg=place.get("mass_kg"),
                battery_x_m=place.get("battery_x_m"), path=path if mode in ("full", "steady") else None,
                signed_stops_deg=has_stops if mode != "static" else None,
            )
            row = put(case_id, phase, mode, context_id=context_id, role_id=role, placement_id=placement,
                      speed_m_s=requested_speed, speed_source=source if isinstance(source, str) else None,
                      climb_target_m_s=target if mode == "steady" else None,
                      seed_id=seed, requires=requirements, gap=gap,
                      physical=physical)
            if w4:
                w4_cases.append(case_id)
            return row

        if mission["static"]:
            add("static", "static", forward, {"speed_m_s": 0})
        if mission.get("cruise") is not None:
            for placement in sorted(mission.get("cruise_placements", [])):
                off = add("cruise", "off", placement, mission["cruise"], role=placement, w4=expected_mass)
                powered = add("cruise", "level", placement, mission["cruise"], role=placement,
                              seed=off.case_id, w4=expected_mass)
                if context is primary:
                    flow_candidates["cruise"].append(powered.case_id)
        for launch in sorted(mission["launch"], key=lambda item: item["id"]):
            role = launch["id"]
            off = add("launch", "off", forward, launch, role=role, w4=expected_mass)
            level = add("launch", "level", forward, launch, role=role, seed=off.case_id, w4=expected_mass)
            gap = None if expected_mass else "coverage-mass-variation"
            full = add("launch", "full", forward, launch, role=role, seed=off.case_id, gap=gap)
            steady = add("launch", "steady", forward, launch, role=role, seed=full.case_id, gap=gap)
            if context is primary:
                roll_parents.extend((off, level, full, steady))
                flow_candidates["climb"].append(steady.case_id)
            if expected_mass:
                put(f"{steady.case_id}.path-cap", "followup", "throttled-path-limit",
                    context_id=context_id, role_id=role, placement_id=forward, speed_m_s=full.speed_m_s,
                    climb_target_m_s=target,
                    requires=(full.case_id,), conditional=True, gap=full.gap,
                    physical=dict(full=full.physical_sha256, path=path, target=target))
        if mission.get("fast") is not None:
            off = add("fast", "off", aft, mission["fast"], w4=expected_mass)
            add("fast", "level", aft, mission["fast"], seed=off.case_id, w4=expected_mass)
        if context is primary:
            for placement in sorted(mission.get("grid", [])):
                add("grid", "off", placement, mission.get("cruise") or {}, role=placement)

    w7_gates = []
    for day, mass_contexts in sorted(w7_by_day.items()):
        gate = f"criteria.W7.{day}"
        w7_gates.append(gate)
        all_cases = set(_MASS_CASES) <= mass_contexts.keys()
        atmosphere_ids = tuple(f'{context["id"]}.inputs.atmosphere'
                               for _, context in sorted(mass_contexts.items()))
        put(gate, "prerequisite", "day-level-stall", requires=(mass_id, *atmosphere_ids),
            gap="stall-evidence-unqualified" if all_cases else "missing-day-mass-context")
    if w4_cases:
        put("criteria.W4", "prerequisite", "common-travel", requires=tuple(sorted([*w4_cases, *w7_gates])),
            physical=has_stops)
    elif roll_parents:
        raise MissionDeclarationError("roll requires nominal pitch cases")

    for parent, (edge, pitch), (direction, sign) in product(
        roll_parents, zip(("low", "nominal", "high"), protocol["pitch_settings_deg"]),
        (("minus", -1), ("plus", 1)),
    ):
        put(f"{parent.case_id}.roll.{direction}.{edge}", "roll", "roll", context_id=parent.context_id,
            role_id=parent.role_id, placement_id=parent.placement_id, speed_m_s=parent.speed_m_s,
            speed_source=parent.speed_source, parent_id=parent.case_id, pitch_offset_deg=pitch, sign=sign,
            helix_target=sign * protocol["helix_target"], requires=(parent.case_id, "criteria.W4"),
            gap=parent.gap, physical=dict(parent=parent.physical_sha256, pitch=pitch, sign=sign,
                                          helix=protocol["helix_target"]))
    for cruise in [row for row in rows.values() if row.phase == "cruise"]:
        inertia = f"{cruise.context_id}.inputs.inertia.{cruise.placement_id}"
        if inertia not in rows:
            put(inertia, "prerequisite", "installed-inertia", context_id=cruise.context_id,
                placement_id=cruise.placement_id, requires=(mass_id,), physical=cruise.physical_sha256)
        for criterion, requires in (("W6", (cruise.case_id,)), ("W12", (cruise.case_id, inertia))):
            put(f"{cruise.case_id}.{criterion}", "assessment", criterion, context_id=cruise.context_id,
                role_id=cruise.role_id, placement_id=cruise.placement_id, speed_m_s=cruise.speed_m_s,
                parent_id=cruise.case_id, requires=requires, gap=cruise.gap)

    low_speed = mission.get("low_speed")
    if low_speed is not None:
        speed = low_speed.get("speed_m_s")
        speed = speed if _number(speed) else None
        source = low_speed.get("source")
        low_gap = "missing-declared-speed" if _speed_problem(low_speed) else None
        if not low_gap and _atmosphere_problem(primary["atmosphere"]):
            low_gap = "missing-atmosphere"
        for index, angle in enumerate(protocol["vsm_angles_deg"]):
            put(f"diagnostic.vsm.angle-{index}", "diagnostic", "vsm-neutral-angle",
                context_id=primary["id"], speed_m_s=speed, speed_source=source if isinstance(source, str) else None,
                requires=(geometry_id, f'{primary["id"]}.inputs.atmosphere'), gap=low_gap,
                physical=dict(angle=angle, atmosphere=primary["atmosphere"], speed=speed))
        for index in range(protocol["limits"]["vsm_refinements"]):
            put(f"diagnostic.vsm.refinement-{index + 1}", "diagnostic", "vsm-refinement", conditional=True,
                candidate_parents=tuple(row.case_id for row in rows.values() if row.mode == "vsm-neutral-angle"),
                gap=low_gap, physical=dict(atmosphere=primary["atmosphere"], speed=speed))
    for phase, candidates in flow_candidates.items():
        if candidates:
            put(f"diagnostic.flow5.{phase}", "diagnostic", "flow5-matched-lift", role_id=phase,
                requires=(geometry_id,), candidate_parents=tuple(sorted(candidates)), conditional=True,
                gap=None if flow5_supported else "flow5-geometry-unqualified")
    return tuple(sorted(rows.values(), key=lambda row: row.case_id))


@dataclass(frozen=True)
class CoverageIssue:
    stage: str
    case_id: str
    kind: str
    fields: tuple[str, ...] = ()


def compare_evidence(expected: Iterable[ExpectedRow], observed: Iterable[Mapping], *, stage: str):
    """Compare a projection of one output surface using independently decoded rows.

    The adapter must produce one record for each logical case in that surface's
    declared scope, including shared work and explicit gaps. It must read bindings
    from observed evidence and leave absent fields absent. Repeated IDs must survive
    decoding. The caller selects the required scope of each output surface.
    """
    issues = []

    def matches(actual, wanted):
        try:
            return _digest(actual) == _digest(wanted)
        except (TypeError, ValueError):
            return False

    by_id = {}
    for row in expected:
        if row.case_id in by_id:
            raise ValueError(f"duplicate expected ID: {row.case_id}")
        by_id[row.case_id] = row
    seen = Counter()
    records = {}
    aliases = {}
    for row in observed:
        case_id = row.get("case_id")
        if not isinstance(case_id, str):
            issues.append(CoverageIssue(stage, "", "missing-id"))
            continue
        seen[case_id] += 1
        records.setdefault(case_id, row)
        if seen[case_id] == 2:
            issues.append(CoverageIssue(stage, case_id, "duplicate"))
        if case_id not in by_id:
            issues.append(CoverageIssue(stage, case_id, "unexpected"))
            continue
        reference = by_id[case_id]
        want = reference.binding_fields()
        # Gap reasons are reported separately so an unresolved runtime limit can
        # remain visible in a case that had no pre-dispatch gap.
        want.pop("gap")
        absent = sorted(set(want) - row.keys())
        changed = sorted(key for key in want.keys() & row.keys() if not matches(row[key], want[key]))
        if absent:
            issues.append(CoverageIssue(stage, case_id, "missing-binding", tuple(absent)))
        if changed:
            issues.append(CoverageIssue(stage, case_id, "mismatched-binding", tuple(changed)))
        status = row.get("status")
        gap = row.get("gap")
        if reference.gap and (status != "gap" or gap != reference.gap or row.get("native_attempted")):
            issues.append(CoverageIssue(stage, case_id, "missing-declared-gap"))
        elif status == "gap":
            if not isinstance(gap, str) or not gap.strip():
                issues.append(CoverageIssue(stage, case_id, "unexplained-gap"))
        elif status == "inapplicable":
            if not reference.conditional or not isinstance(gap, str) or not gap.strip() or row.get("native_attempted"):
                issues.append(CoverageIssue(stage, case_id, "unexplained-omission"))
        elif status not in {"declared", "attempted", "supported", "estimated", "shared"}:
            issues.append(CoverageIssue(stage, case_id, "missing-or-invalid-status"))
        if stage in {"raw", "summary", "plot"} and status in {"declared", "attempted"}:
            issues.append(CoverageIssue(stage, case_id, "unfinished"))
        if status == "shared":
            producer_id = row.get("shared_from")
            producer = by_id.get(producer_id) if isinstance(producer_id, str) else None
            if (producer is None or producer.case_id == case_id
                    or producer.physical_sha256 != reference.physical_sha256 or producer.gap):
                issues.append(CoverageIssue(stage, case_id, "incompatible-shared-work"))
            else:
                aliases[case_id] = producer.case_id
        if reference.mode == "flow5-matched-lift" and status in ("attempted", "supported", "estimated"):
            if row.get("selected_parent") is None:
                issues.append(CoverageIssue(stage, case_id, "missing-selected-parent"))
        if row.get("selected_parent") is not None and row["selected_parent"] not in reference.candidate_parents:
            issues.append(CoverageIssue(stage, case_id, "unexpected-parent"))
    for case_id, producer in aliases.items():
        visited = {case_id}
        while producer in aliases and producer not in visited:
            visited.add(producer)
            producer = aliases[producer]
        if producer in visited:
            issues.append(CoverageIssue(stage, case_id, "cyclic-shared-work"))
        elif producer not in records or records[producer].get("status") in ("shared", "inapplicable"):
            issues.append(CoverageIssue(stage, case_id, "missing-shared-producer"))
    issues.extend(CoverageIssue(stage, case_id, "missing") for case_id in by_id.keys() - seen.keys())
    return tuple(sorted(issues, key=lambda issue: (issue.case_id, issue.kind, issue.fields)))
