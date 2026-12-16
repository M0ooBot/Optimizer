"""Independent mass-property identities for bound flying-wing light exports."""

from bisect import bisect_right
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from math import ceil, cos, fsum, hypot, isfinite, radians, sin
import posixpath
import re
from types import MappingProxyType
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from tools.fw_m8.physics import close, recompute_mass, require, vector


LEVELS = ("low", "expected", "high")
FILES = ("candidate.json", "definition.json", "sections.json", "controls.json", "analysis.json")
ROLES = ("centre_section", "outer_panel", "fin", "elevon")
ZERO = (0.0, 0.0, 0.0)
COLS = "xyz"
SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _digest(raw):
    return sha256(raw).hexdigest()


def _xyz(value, label):
    require(isinstance(value, (list, tuple)) and len(value) == 3
            and all(type(x) in (float, int) and isfinite(x) for x in value), f"invalid {label}")
    return tuple(value)


def _v(a, b, fn):
    return tuple(fn(x, y) for x, y in zip(a, b, strict=True))


def _sum(a, b):
    return _v(a, b, lambda x, y: x + y)


def _sub(a, b):
    return _v(a, b, lambda x, y: x - y)


def _times(a, scalar):
    return tuple(x * scalar for x in a)


def _dot(a, b):
    return fsum(x * y for x, y in zip(a, b, strict=True))


def _cross(a, b):
    x, y, z = a
    p, q, r = b
    return y*r - z*q, z*p - x*r, x*q - y*p


def _geometry(cad):
    x, y, z = cad
    return (-z / 1000, -x / 1000, y / 1000)


def _number(value, label):
    require(type(value) in (int, float) and isfinite(value) and value >= 0, f"invalid {label}")
    return value


def _freeze(value):
    if type(value) is dict:
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if type(value) is list:
        return tuple(_freeze(item) for item in value)
    return value


def _workbook(raw):
    """Read literal mass fields in an OOXML workbook without evaluating formulas."""
    with ZipFile(BytesIO(raw)) as package:
        book = ET.fromstring(package.read("xl/workbook.xml"))
        rels = ET.fromstring(package.read("xl/_rels/workbook.xml.rels"))
        linked = {item.attrib["Id"]: item.attrib["Target"] for item in rels
                  if item.attrib.get("TargetMode") != "External"}
        shared = []
        if "xl/sharedStrings.xml" in package.namelist():
            shared = ["".join(cell.itertext()) for cell in ET.fromstring(package.read("xl/sharedStrings.xml"))]
        tables = {}
        for tab in book.findall(f"{SHEET}sheets/{SHEET}sheet"):
            title = tab.attrib["name"]
            if title not in {"Parts", "Mass cases"}:
                continue
            require(title not in tables, "duplicate mass worksheet")
            target = linked[tab.attrib[f"{REL}id"]]
            path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else f"xl/{target}")
            require(path.startswith("xl/worksheets/"), "invalid mass worksheet target")
            sheet = ET.fromstring(package.read(path))
            rows = {}
            for row in sheet.findall(f"{SHEET}sheetData/{SHEET}row"):
                index = int(row.attrib["r"])
                require(index not in rows, "duplicate mass worksheet row")
                cells = {}
                for cell in row.findall(f"{SHEET}c"):
                    col, number = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", cell.attrib["r"]).groups()
                    require(int(number) == index and col not in cells, "duplicate or misaddressed mass cell")
                    kind = cell.attrib.get("t", "n")
                    text = cell.findtext(f"{SHEET}v")
                    if cell.find(f"{SHEET}f") is not None:
                        value = _FORMULA
                    elif kind == "inlineStr":
                        value = "".join(item.text or "" for item in cell.iter(f"{SHEET}t"))
                    elif text is None:
                        value = None
                    elif kind == "s":
                        value = shared[int(text)]
                    elif kind == "b":
                        require(text in {"0", "1"}, "invalid workbook inclusion flag")
                        value = text == "1"
                    elif kind == "n":
                        value = float(text)
                    else:
                        value = _FORMULA
                    cells[col] = value
                rows[index] = cells
            headers = {col: field for col, field in rows.pop(1).items() if field is not None}
            require(len(set(headers.values())) == len(headers), "duplicate mass workbook field")
            units = rows.pop(2)
            records = [{field: cells.get(col) for col, field in headers.items()}
                       for cells in rows.values() if any(value is not None for value in cells.values())]
            tables[title] = ({field: units.get(col) for col, field in headers.items()}, records)
    require(set(tables) == {"Parts", "Mass cases"}, "missing literal mass worksheet")
    return tables


_FORMULA = object()


def _fields(data, use_cases):
    columns, records = data
    expected = {f"station_{axis}": "m" for axis in COLS} | {"component_id": "text"}
    if use_cases:
        expected |= {"case_id": "text", "included": "bool"}
    else:
        expected |= {f"rotation_{axis}": "deg" for axis in COLS}
        expected |= {f"{label}_{level}": unit for label, unit in (("mass", "kg"), ("rate", "model")) for level in LEVELS}
        expected |= {"mass_model": "text", "measured_mass": "kg", "measurement_source": "text",
                     "catalog_id": "text", "geometry_key": "text", "rate_unit": "text"}
        if any(f"allowance_{level}" in columns for level in LEVELS):
            expected |= {f"allowance_{level}": "kg" for level in LEVELS}
    require(all(columns.get(key) == unit for key, unit in expected.items()), "workbook mass fields or units changed")
    require(all(row[key] is not _FORMULA for row in records for key in expected), "mass field requires a literal value")
    return records


def _station(row, field):
    values = tuple(row[f"{field}_{axis}"] for axis in COLS)
    return None if values == (None, None, None) else _xyz(values, field)


def _turn(point, degrees):
    x, y, z = point
    roll, pitch, yaw = map(radians, degrees)
    y, z = cos(roll)*y - sin(roll)*z, sin(roll)*y + cos(roll)*z
    x, z = cos(pitch)*x + sin(pitch)*z, -sin(pitch)*x + cos(pitch)*z
    return cos(yaw)*x - sin(yaw)*y, sin(yaw)*x + cos(yaw)*y, z


@dataclass(frozen=True)
class Shape:
    quantity: float
    cg: tuple
    inertia_per_kg: tuple


def _triangle(points):
    a, b, c = points
    area = hypot(*_cross(_sub(b, a), _sub(c, a))) / 2
    sums = tuple(map(fsum, zip(a, b, c, strict=True)))
    centre = _times(sums, 1 / 3)
    # Uniform triangle barycentric second moments are 1/6 (square)
    # or 1/12 (cross). Compute central covariance analytically.
    deviations = [_sub(v, centre) for v in points]
    covariance = tuple(tuple(fsum(v[i]*v[j] for v in deviations) / 12 for j in range(3)) for i in range(3))
    return Shape(area, centre, _as_inertia(covariance))


def _as_inertia(covariance):
    trace = fsum(covariance[i][i] for i in range(3))
    return tuple(tuple((trace if i == j else 0) - covariance[i][j] for j in range(3)) for i in range(3))


def _combine(shapes):
    rows = [_component(str(i), shape.quantity, shape.cg, shape) for i, shape in enumerate(shapes)
            if shape.quantity > 0]
    if not rows:
        return None
    quantity, cg, inertia = recompute_mass(rows)
    return Shape(quantity, cg, tuple(tuple(entry / quantity for entry in axis) for axis in inertia))


def _component(key, mass, centre, shape=None, *, point=False):
    local = tuple(_times(row, mass) for row in shape.inertia_per_kg) if shape else ((ZERO,) * 3 if point else None)
    return {"component_id": key, "mass_kg": mass, "mass_centre_xyz_m": centre, "central_inertia_kg_m2": local}


def _panel(first, next_section, f0, f1, offset):
    def point(section, fraction):
        chord = _number(section["chord_mm"], "section chord")
        axis = _xyz(section["chord_axis"], "section chord axis")
        close(hypot(*axis), 1, "section chord unit norm", 1e-6)
        return _geometry(_sum(_xyz(section["le_mm"], "section leading edge"), _times(axis, fraction * chord)))

    a, b = (point(first, f) for f in f0)
    d, c = (point(next_section, f) for f in f1)
    for tri in ((a, b, c), (a, c, d)):
        yield _triangle(tuple(_sum(p, offset) for p in tri))
        yield _triangle(tuple(_sum((p[0], -p[1], p[2]), offset) for p in tri))


def _hinge_fractions(manifest, controls, definition, wing):
    right, left = (manifest["elevons"][f"elevon_{side}"] for side in ("right", "left"))
    low, high = right["guide_interval_mm"]
    require(right["guide_interval_mm"] == left["guide_interval_mm"] and low < high
            and {low, high} <= {row[0] for row in wing}, "unresolved shared elevon guide interval")
    for end in ("start", "end"):
        field = f"hinge_{end}_mm"
        point = _xyz(right[field], field)
        vector(left[field], (-point[0], point[1], point[2]), "mirrored hinge endpoint", 2e-5)
        for side in ("right", "left"):
            vector(controls[f"elevon_{side}"][field], manifest["elevons"][f"elevon_{side}"][field],
                   f"{side} controls and candidate hinge", 2e-5)
    start = right["hinge_start_mm"]
    direction = _sub(right["hinge_end_mm"], start)
    require(hypot(*direction) > 0, "coincident hinge endpoints")
    expected_axis = _times(direction, 1 / hypot(*direction))
    for side, actual in controls.items():
        expected = definition["realized_controls"][side]
        lo, hi = actual["min_deg"], actual["max_deg"]
        require(type(lo) in (int, float) and type(hi) in (int, float) and isfinite(lo) and isfinite(hi)
                and lo < 0 < hi and actual["positive_direction"] == "trailing_edge_down",
                f"{side} unsupported signed control travel")
        vector((lo, hi), (expected["min_deg"], expected["max_deg"]), f"{side} definition-matched control stops")
        candidate_travel = manifest["elevons"][side]["travel_deg"]
        vector((lo, hi), (candidate_travel["min"], candidate_travel["max"]), f"{side} candidate-matched control stops")
        axis = expected_axis if side == "elevon_right" else (expected_axis[0], -expected_axis[1], -expected_axis[2])
        vector(_xyz(actual["positive_rotation_axis"], "control axis"), axis, f"{side} positive hinge axis", 1e-6)
        vector(expected["positive_rotation_axis"], axis, f"{side} definition hinge axis", 1e-6)
    fractions = {}
    for station, section in wing:
        supplied = section.get("hinge_fraction")
        require((low <= station < high) == (supplied is not None), "section hinge activation mismatch")
        if not low <= station <= high:
            continue
        le = section["le_mm"]
        chord = section["chord_axis"]
        normal = _cross(chord, section["up_axis"])
        denominator = _dot(direction, normal)
        require(abs(denominator) > 1e-6, "hinge line parallel to section")
        phase = _dot(_sub(le, start), normal) / denominator
        fraction = _dot(_sub(_sum(start, _times(direction, phase)), le), chord) / section["chord_mm"]
        require(0 < fraction < 1 and -1e-6 <= phase <= 1 + 1e-6, "hinge misses section")
        if supplied is not None:
            close(supplied, fraction, "exported hinge at its section", 1e-6)
        fractions[station] = fraction if supplied is None else supplied
    return fractions


def _spar_inside_joint(section, root):
    chord = section["chord_axis"]
    up = section["up_axis"]
    displacement = _sub(root, section["le_mm"])
    normal_offset = _dot(displacement, _cross(chord, up))
    close(normal_offset, 0, "spar root misses main-wing joint plane", .05)
    fraction = _dot(displacement, chord) / section["chord_mm"]
    height = _dot(displacement, up) / section["chord_mm"]
    crossings = []
    profile = section["profile"]
    for (x0, z0), (x1, z1) in zip(profile, profile[1:]):
        if min(x0, x1) <= fraction <= max(x0, x1) and x0 != x1:
            crossings.append(z0 + (z1 - z0) * (fraction - x0) / (x1 - x0))
    require(len(crossings) >= 2 and min(crossings) - 1e-5 <= height <= max(crossings) + 1e-5,
            "spar root lies outside exported joint skin")


def _shapes(manifest, sections, controls, definition, analysis):
    offset = _xyz(manifest["datum_offset_xyz_m"], "geometry datum offset")
    wing = sections[manifest["wing_key"]]
    fin = sections[manifest["tip_fin"]["sections_key"]]
    centre = manifest["centre_section"]["outer_station_mm"]
    for surface in (wing, fin):
        stations = [row[0] for row in surface]
        require(len(stations) >= 2 and stations[0] == 0 and all(type(x) in (int, float) and isfinite(x) for x in stations)
                and all(a < b for a, b in zip(stations, stations[1:])), "invalid surface station sequence")
    require(centre in {x for x, _ in wing[1:-1]}, "missing centre section boundary")
    for _, section in (*wing, *fin):
        chord = _xyz(section["chord_axis"], "section chord axis")
        up = _xyz(section["up_axis"], "section up axis")
        close(hypot(*chord), 1, "section chord unit norm", 1e-6)
        close(hypot(*up), 1, "section up unit norm", 1e-6)
        close(_dot(chord, up), 0, "section axes orthogonality", 1e-6)
        require(_number(section["chord_mm"], "section chord") > 0, "zero section chord")
    require(set(controls) == set(definition["realized_controls"]) == {"elevon_left", "elevon_right"},
            "unsupported symmetric controls")
    close(definition["centre"]["half_span_mm"], centre, "definition centre-section outer station")
    close(definition["centre"]["root_chord_mm"], wing[0][1]["chord_mm"], "definition root chord", .05)
    vector(definition["centre"]["root_le_mm"], wing[0][1]["le_mm"], "definition root leading edge", .05)
    fractions = _hinge_fractions(manifest, controls, definition, wing)
    require(centre <= min(fractions), "elevon overlaps centre section")
    regions = {role: [] for role in ROLES}
    for (a, first), (b, second) in zip(wing, wing[1:]):
        target = "centre_section" if a < centre else "outer_panel"
        if a in fractions and b in fractions:
            left, right = fractions[a], fractions[b]
            regions[target].extend(_panel(first, second, (0, left), (0, right), offset))
            regions["elevon"].extend(_panel(first, second, (left, 1), (right, 1), offset))
        else:
            regions[target].extend(_panel(first, second, (0, 1), (0, 1), offset))
    for (_, first), (_, second) in zip(fin, fin[1:]):
        regions["fin"].extend(_panel(first, second, (0, 1), (0, 1), offset))
    shapes = {key: _combine(triangles) for key, triangles in regions.items()}

    spar = analysis.get("spar")
    if spar is not None and spar.get("halves"):
        require(set(spar["halves"]) == {"left", "right"}, "incomplete spar halves")
        segments = []
        joint = next(section for station, section in wing if station == centre)
        right = spar["halves"]["right"]
        left = spar["halves"]["left"]
        _spar_inside_joint(joint, _xyz(right["axis_root_mm"], "right spar root"))
        for field in ("axis_root_mm", "axis_direction"):
            x, y, z = _xyz(right[field], field)
            vector(left[field], (-x, y, z), f"mirrored spar {field}", .05 if field.endswith("_mm") else 1e-6)
        for side, half in spar["halves"].items():
            root = _sum(_geometry(_xyz(half["axis_root_mm"], "spar axis root")), offset)
            direction = _xyz(half["axis_direction"], "spar axis direction")
            close(hypot(*direction), 1, "spar axis unit norm", 1e-6)
            require((direction[0] < 0) == (side == "right") and abs(direction[0]) > .1, "spar axis misses outboard half")
            axis = _geometry(direction)
            axis = _times(axis, 1 / hypot(*axis))
            length = _number(half["installed_length_m"], "spar length")
            engagement = _number(half["centre_socket_engagement_mm"], "spar engagement") / 1000
            require(length > engagement, "invalid installed spar and engagement")
            centroid = _sum(root, _times(axis, length / 2 - engagement))
            covariance = tuple(tuple(length**2 * i * j / 12 for j in axis) for i in axis)
            segments.append(Shape(length, centroid, _as_inertia(covariance)))
        shape = _combine(segments)
        close(shape.quantity, spar["installed_length_m"], "spar total length")
        close(shape.quantity, manifest["mass_geometry"]["spar_lengths_m"]["wing_spar"], "candidate spar total length")
        shapes["wing_spar"] = shape
    return shapes


@dataclass(frozen=True)
class MassModel:
    revision: str
    bindings: dict
    manifest: dict
    parts: dict
    placements: dict
    shapes: dict
    catalog: dict
    root_chord: tuple

    def evaluate(self, case, level="expected", *, battery=None):
        require(level in LEVELS and case in self.placements, "unknown mass level or workbook placement")
        override = self.placements[case] | ({"battery": _xyz(battery, "battery override")} if battery is not None else {})
        gaps, rows = [], []
        for key, part in self.parts.items():
            kind, geometry = part["mass_model"], part["geometry_key"]
            shape = self.shapes.get(geometry)
            measured = part["measured_mass"]
            point = kind in {"catalog", "fixed"}
            station = override[key] or (shape.cg if shape else _station(part, "station"))
            part_entry = self.catalog.get(part["catalog_id"]) if kind == "catalog" else None
            if measured is not None:
                require(bool(part["measurement_source"]), f"{key} measured mass lacks provenance")
                mass = measured
            elif kind == "surface":
                require(part["rate_unit"] == "kg/m^2", f"{key} has unsupported areal rate units")
                rate = part[f"rate_{level}"]
                mass = shape.quantity * _number(rate, "skin mass rate") if shape and rate is not None else part[f"mass_{level}"]
            elif kind == "spar":
                require(part["rate_unit"] == "kg/m", f"{key} has unsupported spar rate units")
                props = self.manifest["mass_geometry"]
                length = shape.quantity if shape else props.get("spar_lengths_m", {}).get(geometry)
                rate = props.get("spar_linear_mass_kg_m", {}).get(geometry, {}).get(level, part[f"rate_{level}"])
                mass = (_number(length, "spar length") * _number(rate, "spar mass rate")
                        if length is not None and rate is not None else part[f"mass_{level}"])
            elif kind == "catalog":
                catalog_mass = (part_entry or {}).get("mass_kg", {}).get(level)
                allowance = part.get(f"allowance_{level}")
                mass = (catalog_mass + (0 if allowance is None else _number(allowance, "installation allowance"))
                        if catalog_mass is not None else None)
            else:
                require(kind == "fixed", "unsupported workbook mass model")
                mass = part[f"mass_{level}"]
            if mass is None or (kind == "catalog" and part_entry is None):
                gaps.append(f"{key}: mass inputs")
                continue
            mass = _number(mass, f"{key} mass")
            if mass == 0:
                continue
            if station is None:
                gaps.append(f"{key}: CG station")
                centre = None
            else:
                centre = station
                if part_entry:
                    local = part_entry.get("centre_of_mass_mm")
                    envelope = (part_entry.get("geometry_mm") or {}).get("envelope")
                    if local is None and envelope is not None:
                        local = _times(_sum(_xyz(envelope["min"], "catalog box minimum"),
                                            _xyz(envelope["max"], "catalog box maximum")), .5)
                    if local is not None:
                        position = _turn(_times(_xyz(local, "catalog centroid"), .001), _station(part, "rotation") or ZERO)
                        centre = _sum(station, position)
            rows.append(_component(key, mass, centre, shape, point=point))
        mass = fsum(row["mass_kg"] for row in rows) if all(not gap.endswith("mass inputs") for gap in gaps) else None
        cg = inertia = None
        if not gaps and mass:
            mass, cg, inertia = recompute_mass(rows)
            if inertia is None:
                gaps.extend(f"{row['component_id']}: distributed inertia" for row in rows
                            if row["central_inertia_kg_m2"] is None)
        return {"mass_kg": mass, "cg_xyz_m": cg, "inertia_kg_m2": inertia, "gaps": gaps, "components": rows}


def _model_grid(model):
    endpoints = sorted(model.placements, key=lambda key: model.placements[key]["battery"][0])
    tracks = {level: [model.evaluate(key, level) for key in endpoints] for level in LEVELS}
    for track in tracks.values():
        if any(row["mass_kg"] is None or row["cg_xyz_m"] is None for row in track):
            return {}
        if any(row["mass_kg"] != track[0]["mass_kg"] for row in track):
            return {}
        if any(a["cg_xyz_m"][0] >= b["cg_xyz_m"][0] for a, b in zip(track, track[1:])):
            return {}
    start = max(model.root_chord[0], *(track[0]["cg_xyz_m"][0] for track in tracks.values()))
    end = min(model.root_chord[1], *(track[-1]["cg_xyz_m"][0] for track in tracks.values()))
    if end <= start:
        return {}
    steps = 2 * ceil((end - start) / .001)
    require(steps < 129, "independent mass grid exceeds stock-direct bound")
    track = [row["cg_xyz_m"][0] for row in tracks["expected"]]
    grid = {}
    for point in range(steps + 1):
        cg_x = start + (end - start) * point / steps if point < steps else end
        preceding = max(0, min(len(track) - 2, bisect_right(track, cg_x) - 1))
        low, high = (model.placements[key]["battery"] for key in endpoints[preceding:preceding + 2])
        fraction = (cg_x - track[preceding]) / (track[preceding + 1] - track[preceding])
        grid[f"grid-{point}"] = _sum(low, _times(_sub(high, low), fraction))
    return grid


def reconstruct_model(export_files, workbook_bytes, catalog_files):
    """Verify original public light-export bytes before reading mass inputs."""
    raw = {name: export_files[name] for name in FILES}
    candidate, definition, sections, controls, analysis = (json.loads(raw[name]) for name in FILES)
    require(candidate["export_mode"] == "light", "only light flying-wing mass inputs are supported")
    require({"centre", "wing", "fin", "realized_controls"} <= definition.keys(),
            "missing original light-export geometry definition")
    catalog = {}
    for filename, content in catalog_files.items():
        entry = json.loads(content)
        identifier = entry["id"]
        require(filename == f"{identifier}.json" and identifier not in catalog, "catalog identity mismatch")
        catalog[identifier] = entry
    bindings = {
        "workbook": _digest(workbook_bytes),
        "catalog": _digest(json.dumps(catalog, sort_keys=True).encode()),
        "candidate_manifest": _digest(raw["candidate.json"]),
    }
    require(candidate["workbook_sha256"] == bindings["workbook"]
            and candidate["catalog_sha256"] == bindings["catalog"], "stale workbook or catalog binding")
    for filename in FILES[1:]:
        require(candidate[filename.removesuffix(".json") + "_sha256"] == _digest(raw[filename]),
                f"stale {filename} binding")
    for field in ("workbook_sha256", "catalog_sha256", "definition_sha256", "sections_sha256"):
        require(analysis[field] == candidate[field], f"light analysis has stale {field}")
    require(analysis["datum_offset_xyz_m"] == candidate["datum_offset_xyz_m"]
            and analysis["source_revision"] == candidate["source_revision"], "stale light mass analysis geometry")
    tables = _workbook(workbook_bytes)
    parts, cases = {}, {}
    for row in _fields(tables["Parts"], use_cases=False):
        key = row["component_id"]
        require(isinstance(key, str) and key and key not in parts, "missing or duplicate mass component")
        require(row["mass_model"] in {"surface", "spar", "fixed", "catalog"}, "unsupported workbook mass model")
        parts[key] = row
    for row in _fields(tables["Mass cases"], use_cases=True):
        case, component = row["case_id"], row["component_id"]
        require(isinstance(case, str) and case and component in parts, "invalid mass case component")
        require(row["included"] is True, "installed flying-wing cases must include every component")
        slots = cases.setdefault(case, {})
        require(component not in slots, "duplicate mass case component")
        station = _station(row, "station")
        require((station is None) == (component != "battery"), "only the battery can have a placed-case station")
        slots[component] = station
    require(len(cases) >= 2 and all(slots.keys() == parts.keys() for slots in cases.values()), "missing mass case entries")
    require(len({slots["battery"][0] for slots in cases.values()}) == len(cases), "duplicate longitudinal battery station")
    root = sections[candidate["wing_key"]][0][1]
    offset = candidate["datum_offset_xyz_m"][0]
    root_le = _geometry(root["le_mm"])[0] + offset
    root_te = root_le + _geometry(_times(root["chord_axis"], root["chord_mm"]))[0]
    require(root_te > root_le, "invalid exported root chord")
    shapes = _shapes(candidate, sections, controls, definition, analysis)
    return MassModel(candidate["revision"], _freeze(bindings), _freeze(candidate), _freeze(parts), _freeze(cases),
                     _freeze(shapes), _freeze(catalog), (root_le, root_te))


def compare_mission(model, mission, *, include_grid=True):
    """Compare each recorded M7 placement against its independently rebuilt property values."""
    require(mission["revision"] == model.revision, "mission revision differs from independent export")
    require(all(mission["source_hashes"].get(key) == value for key, value in model.bindings.items()),
            "mission mass inputs differ from the independently verified bytes")
    grid = _model_grid(model) if include_grid else {}
    require(list(grid) == mission["grid"], "mission CG grid differs from independent mass tracks")
    if include_grid and not grid:
        require(bool(mission.get("grid_gap")), "mission missing reason for unresolved CG grid")
    seen = set()
    for context in (mission["primary"], *mission["variations"]):
        level = context["mass_case"]
        observed = {}
        expected = set(model.placements) | set(mission["grid"])
        for row in context["placements"]:
            key = row["id"]
            require(key in expected and key not in observed, "missing, unknown or duplicate mission mass placement")
            observed[key] = row
        require(observed.keys() == expected, "mission omitted a mass placement")
        for key, row in observed.items():
            battery = _xyz(row["battery_xyz_m"], "mission battery station")
            close(row["battery_x_m"], battery[0], "mission longitudinal battery station")
            if key in model.placements:
                vector(battery, model.placements[key]["battery"], "declared workbook battery station")
                source = key
            else:
                vector(battery, grid[key], "mission grid battery station")
                source = next(iter(model.placements))
            rebuilt = model.evaluate(source, level, battery=battery)
            for name in ("mass_kg", "cg_xyz_m", "inertia_kg_m2"):
                calculated = rebuilt[name]
                reported = row.get(name)
                require((calculated is None) == (reported is None), f"{key} {name} support differs")
                if calculated is not None:
                    if name == "mass_kg":
                        close(reported, calculated, f"{key} mass")
                    elif name == "cg_xyz_m":
                        vector(reported, calculated, f"{key} CG")
                    else:
                        for i, (a, b) in enumerate(zip(reported, calculated, strict=True)):
                            vector(a, b, f"{key} inertia row {i}")
            seen.add((level, key))
    require({level for level, _ in seen} == set(LEVELS), "mission omitted a mass level")
    return {"unique_level_placements": len(seen), "levels": sorted({level for level, _ in seen})}
