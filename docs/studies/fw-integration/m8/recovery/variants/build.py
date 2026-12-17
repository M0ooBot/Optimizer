"""Build the fixed public M8 challenge inputs from pinned light exports."""

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from itertools import combinations, product
import json
from math import cos, dist, hypot, radians, sin
from pathlib import Path
import posixpath
import re
import sys
import tarfile
from xml.etree import ElementTree as ET
from zipfile import ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[5]))
from tools.fw_m8.binding import B06_REV, B19_ARCHIVE, B19_SHA256, _git, public_declarations, public_inputs
from tools.fw_m8.mass import FILES, REL, SHEET, _workbook

B06_TREE = "3b928e8d57d06a04003e93242e72e6a19a5d3f82"
WASHOUT_ARCHIVE = "2ec5d6f5888b60f55eaadbdcb139613d09432fd6:docs/studies/fw-integration/m7/workflow/b06m7.tar.gz"
WASHOUT_SHA256 = "123eb8e5187c51352e7c38607005794eb867e476b49ee1f5fb1b425c55679eeb"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def canonical(item):
    return (json.dumps(item, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def digest(raw):
    return sha256(raw).hexdigest()


def inventory():
    return json.loads((HERE / "challenges.json").read_bytes())


def bundle(parent):
    prefix = f"{parent.design}/geometry/{parent.revision}/"
    return {path.removeprefix(prefix): raw for path, raw in parent.members.items() if path.startswith(prefix)}


def washout_bundle(git_dir):
    raw = _git("cat-file", "blob", WASHOUT_ARCHIVE, git_dir=git_dir)
    require(digest(raw) == WASHOUT_SHA256, "historical washout archive digest differs")
    with tarfile.open(fileobj=BytesIO(raw)) as arc:
        return {m.name.removeprefix("b06m7/"): arc.extractfile(m).read()
                for m in arc.getmembers() if m.isfile() and m.name.startswith("b06m7/")}


def edit_workbook(raw, tab, edits):
    """Change only specified numeric cell payloads and emit a fixed ZIP container."""
    if not edits:
        return raw
    with ZipFile(BytesIO(raw)) as original:
        book = ET.fromstring(original.read("xl/workbook.xml"))
        rels = ET.fromstring(original.read("xl/_rels/workbook.xml.rels"))
        sheet, = (x for x in book.findall(f"{SHEET}sheets/{SHEET}sheet") if x.attrib["name"] == tab)
        target, = (x.attrib["Target"] for x in rels if x.attrib["Id"] == sheet.attrib[f"{REL}id"])
        path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else f"xl/{target}")
        require(path.startswith("xl/worksheets/"), "invalid workbook sheet target")
        data = original.read(path)
        xml = ET.fromstring(data)
        rows = xml.findall(f"{SHEET}sheetData/{SHEET}row")
        shared = []
        if "xl/sharedStrings.xml" in original.namelist():
            shared = ["".join(c.itertext()) for c in ET.fromstring(original.read("xl/sharedStrings.xml"))]

        def value(cell):
            text = cell.findtext(f"{SHEET}v")
            if cell.get("t") == "s":
                return shared[int(text)]
            if cell.get("t") == "inlineStr":
                return "".join(x.text or "" for x in cell.iter(f"{SHEET}t"))
            return text

        labels = {value(cell): re.match(r"[A-Z]+", cell.attrib["r"])[0] for cell in rows[0]}
        by_row = {row.attrib["r"]: {cell.attrib["r"]: cell for cell in row} for row in rows[2:]}
        for selector, updates in edits:
            row_number, = (number for number, cells in by_row.items()
                           if all((cell := cells.get(labels[key] + number)) is not None and value(cell) == choice
                                  for key, choice in selector.items()))
            for field, updated in updates.items():
                address = labels[field] + row_number
                cell = by_row[row_number][address]
                require(cell.get("t", "n") == "n" and cell.find(f"{SHEET}f") is None
                        and value(cell) is not None, f"expected literal numeric cell at {tab} {address}")
                pattern = rb'(<c\b[^>]*\br="' + address.encode() + rb'"[^>]*>\s*<v>)[^<]+(</v>\s*</c>)'
                data, replaced = re.subn(pattern, lambda m: m[1] + str(updated).encode() + m[2], data)
                require(replaced == 1, f"could not change literal numeric cell at {tab} {address}")
        changed = BytesIO()
        with ZipFile(changed, "w") as result:
            for name in sorted(original.namelist()):
                entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                entry.compress_type = ZIP_STORED
                result.writestr(entry, data if name == path else original.read(name))
        return changed.getvalue()


def workbook_changes(parent, recipe):
    edit = recipe["edit"]
    if edit == "centre_rate":
        return "Parts", [({"component_id": "centre_section"}, dict(zip(
            ("rate_low", "rate_expected", "rate_high"), recipe["values"], strict=True)))]
    if edit == "battery":
        return "Mass cases", [({"component_id": "battery", "case_id": recipe["placement"]},
                               {"station_x": recipe["x_m"]})]
    if edit == "stops":
        return "Parts", [({"control_id": f"elevon_{side}"}, dict(zip(
            ("min_deflection", "max_deflection"), recipe[f"{side}_deg"], strict=True))) for side in ("left", "right")]
    if edit not in {"installation_shift", "thrust_pitch"}:
        return None, []
    _, rows = _workbook(parent.workbook)["Parts"]
    parts = {row["component_id"]: row for row in rows}
    motor, prop = parts["motor"], parts["prop"]
    if edit == "installation_shift":
        axis, delta = recipe["axis"], recipe["delta_m"]
        station, thrust = f"station_{axis}", f"thrust_point_{axis}"
        motor_edit = {station: motor[station] + delta, thrust: motor[thrust] + delta}
        prop_edit = {station: prop[station] + delta}
    else:
        angle = radians(recipe["pitch_deg"])
        arm = motor["thrust_point_x"] - motor["station_x"]
        x = motor["station_x"] + arm * cos(angle)
        z = motor["station_z"] - arm * sin(angle)
        motor_edit = dict(rotation_y=recipe["pitch_deg"], thrust_axis_x=-cos(angle),
                          thrust_axis_z=sin(angle), thrust_point_x=x, thrust_point_z=z)
        prop_edit = dict(station_x=x, station_z=z)
    return "Parts", [({"component_id": "motor"}, motor_edit), ({"component_id": "prop"}, prop_edit)]


def minus(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def cross(a, b):
    x, y, z = a
    p, q, r = b
    return y*r - z*q, z*p - x*r, x*q - y*p


def section_point(section, chord_fraction, height=0):
    return [le + section["chord_mm"] * (chord_fraction * x + height * y) for le, x, y in zip(
        section["le_mm"], section["chord_axis"], section["up_axis"], strict=True)]


def hinge_edit(candidate, definition, controls, wing, fractions):
    right = candidate["elevons"]["elevon_right"]
    start, end = right["guide_interval_mm"]
    rows = dict(wing)
    a, b = (section_point(rows[where], fraction) for where, fraction in zip((start, end), fractions, strict=True))
    direction = minus(b, a)
    unit = [v / hypot(*direction) for v in direction]
    for station, section in wing:
        if start <= station < end:
            origin = section["le_mm"]
            chord = section["chord_axis"]
            normal = cross(chord, section["up_axis"])
            phase = dot(minus(origin, a), normal) / dot(direction, normal)
            displacement = [x + phase * v - le for x, v, le in zip(a, direction, origin, strict=True)]
            section["hinge_fraction"] = dot(displacement, chord) / section["chord_mm"]
    definition["wing"]["hinge"].update(inboard_chord_fraction=fractions[0], outboard_chord_fraction=fractions[1])
    for side in ("left", "right"):
        name = f"elevon_{side}"
        points = (a, b) if side == "right" else ([-a[0], *a[1:]], [-b[0], *b[1:]])
        endpoints = dict(zip(("hinge_start_mm", "hinge_end_mm"), points, strict=True))
        candidate["elevons"][name].update(endpoints)
        controls[name].update(endpoints, inboard_chord_fraction=fractions[0], outboard_chord_fraction=fractions[1],
                              positive_rotation_axis=unit if side == "right" else [unit[0], -unit[1], -unit[2]])


def skin_points(rows):
    return [section_point(section, x, y) for _, section in rows for x, y in section["profile"]]


def print_sample(points, volume):
    extents = [max(axis) - min(axis) for axis in zip(*points, strict=True)]
    directions = set(product((-1, 0, 1), repeat=3)) - {(0, 0, 0)}
    extremes = [max(points, key=lambda point: dot(point, direction)) for direction in sorted(directions)]
    pair = max(dist(a, b) for a, b in combinations(extremes, 2))
    verdict = ("sampled_fit" if max(extents) <= volume[0] else
               "exceeds_sampled_space_diagonal" if pair > hypot(*volume) else "fit_not_found")
    return dict(build_volume_mm=volume, oriented_extents_mm=extents, sample_pair_distance_mm=pair, verdict=verdict)


def shape_edit(recipe, candidate, definition, controls, sections, analysis):
    edit = recipe["edit"]
    wing = sections[candidate["wing_key"]]
    fin = sections[candidate["tip_fin"]["sections_key"]]
    print_pieces = analysis["print_fit"]["pieces"]
    volume = print_pieces["centre_section"]["build_volume_mm"]
    spar = analysis["spar"]["halves"]["right"]["screening"]
    if edit == "centre_taper":
        end = recipe["end_mm"]
        require(end < -spar["sampled_start_cad_x_mm"], "centre edit touches the sampled spar corridor")
        for station, section in wing:
            if station < end:
                section["chord_mm"] += (1 - station / end) * recipe["delta_root_mm"]
        definition["centre"]["root_chord_mm"] += recipe["delta_root_mm"]
        centre = [row for row in wing if row[0] <= candidate["centre_section"]["outer_station_mm"]]
        half = skin_points(centre)
        print_pieces["centre_section"] = print_sample([*half, *[[-x, y, z] for x, y, z in half]], volume)
    elif edit == "fin_chord":
        start, end = recipe["start_fraction"] * fin[-1][0], fin[-1][0]
        changed = [row for row in fin if row[0] > start]
        # Preserve the last unchanged row as an interpolation boundary beyond the spar.
        boundary = next(row for row in reversed(fin) if row[0] <= start)
        require(max(p[0] for p in skin_points([boundary, *changed])) < spar["sampled_end_cad_x_mm"],
                "fin edit touches the sampled spar corridor")
        for station, section in changed:
            section["chord_mm"] *= 1 + (station - start) / (end - start) * (recipe["tip_chord_factor"] - 1)
        fin_points = skin_points(fin)
        cap = candidate["tip_fin"]["cap"]["projected_semispan_mm"]
        reach = cap + min(x for x, _, _ in fin_points)
        require(reach >= -0.01, "edited sampled fin exceeds the preserved cap station")
        # Axis-aligned sampled bounds. The cap envelope includes a translated terminal contour.
        cap_points = [[x - max(0, reach), y, z] for x, y, z in skin_points(fin[-1:])]
        for side in ("left", "right"):
            print_pieces[f"tip_fin_{side}"] = print_sample([*fin_points, *cap_points], volume)
    else:
        hinge_edit(candidate, definition, controls, wing, recipe["fractions"])


def generate(recipe, parent, historical=None):
    geometry = historical.copy() if recipe["edit"] == "archived_washout" else bundle(parent)
    manifest, definition, controls, analysis = (json.loads(geometry[name]) for name in
                                               ("candidate.json", "definition.json", "controls.json", "analysis.json"))
    tab, edits = workbook_changes(parent, recipe)
    workbook = edit_workbook(parent.workbook, tab, edits)
    edit = recipe["edit"]
    if edit in {"centre_taper", "fin_chord", "hinge"}:
        sections = json.loads(geometry["sections.json"])
        shape_edit(recipe, manifest, definition, controls, sections, analysis)
        geometry["sections.json"] = canonical(sections)
    if edit == "stops":
        for side in ("left", "right"):
            low, high = recipe[f"{side}_deg"]
            key = f"elevon_{side}"
            controls[key].update(min_deg=low, max_deg=high)
            manifest["elevons"][key]["travel_deg"] = dict(min=low, max=high)
    provenance = dict(recipe=recipe, original_sections_sha256=json.loads(parent.geometry["candidate.json"])["sections_sha256"],
                      original_workbook_sha256=json.loads(parent.geometry["candidate.json"])["workbook_sha256"],
                      parent_commit=B06_REV if parent.revision == "b06" else B19_ARCHIVE.split(":")[0])
    if edit == "archived_washout":
        provenance.update(geometry_archive=WASHOUT_ARCHIVE, geometry_archive_sha256=WASHOUT_SHA256)
        require(definition["wing"]["washout_deg"] == recipe["washout_deg"], "historical washout angle differs")
    derived_definition = edit in {"centre_taper", "fin_chord", "hinge", "stops"}
    if derived_definition:
        definition.update(source_definition_sha256=digest(canonical(recipe)), m8_public_derivation=provenance,
                          realized_controls=controls)
        geometry.update({"definition.json": canonical(definition), "controls.json": canonical(controls)})
    manifest.update(revision=recipe["id"], workbook_sha256=digest(workbook), m8_public_derivation=provenance)
    if derived_definition:
        manifest["source_revision"] = recipe["id"]
    for name in ("definition", "controls", "sections"):
        if name == "sections" and edit not in {"centre_taper", "fin_chord", "hinge"}:
            continue  # Keep the authenticated digest for the original, unchanged sections.
        manifest[f"{name}_sha256"] = digest(geometry[f"{name}.json"])
    for key in ("workbook_sha256", "definition_sha256", "sections_sha256", "source_revision"):
        analysis[key] = manifest[key]
    analysis["m8_public_derivation"] = provenance
    geometry["analysis.json"] = canonical(analysis)
    manifest["analysis_sha256"] = digest(geometry["analysis.json"])
    geometry["candidate.json"] = canonical(manifest)
    return geometry, workbook


def load_parents(git_dir):
    tree = _git("rev-parse", f"{B06_REV}:designs/fw1-b/flying-wing-1/geometry/b06", git_dir=git_dir)
    require(tree.decode().strip() == B06_TREE, "historical B06 geometry tree differs")
    return {rev: public_inputs(rev, git_dir=git_dir) for rev in ("b06", "b19")}


def make_request(revision):
    return dict(name="screen_design", arguments=dict(
        design_folder="flying-wing-1", candidate_revision=revision, preview=True,
        engine="fw-successor-routine-v1", configuration="stock-direct-v1",
        compute=dict(mode="custom", cpu_limit=1, use_accelerators=False),
        mission_declaration=public_declarations(revision)["original"]))


def geometry_hashes(candidate, expected):
    return {name: expected[name.replace(".json", "_sha256")] for name in FILES} | candidate["converter_files_sha256"]


def write_challenge(destination, recipe, parent, historical):
    geometry, workbook = generate(recipe, parent, historical)
    revision = recipe["id"]
    design = destination / revision / "designs" / "flying-wing-1"
    folder = design / "geometry" / revision
    folder.mkdir(parents=True)
    manifest = json.loads(geometry["candidate.json"])
    names = set(FILES) | manifest["converter_files_sha256"].keys()
    for name in sorted(names):
        require(Path(name).name == name, "nonlocal geometry member")
        (folder / name).write_bytes(geometry[name])
    (design / "intent.yaml").write_bytes(parent.members[f"{parent.design}/intent.yaml"])
    (design / "workbook.xlsx").write_bytes(workbook)
    catalog = destination / revision / "catalog"
    catalog.mkdir()
    for name, raw in parent.catalog.items():
        (catalog / name).write_bytes(raw)
    request = canonical(make_request(revision))
    (destination / revision / "preview-request.json").write_bytes(request)
    return input_bindings(geometry, parent, request)


def input_bindings(geometry, parent, request):
    manifest = json.loads(geometry["candidate.json"])
    return {name: manifest[name] for name in ("sections_sha256", "definition_sha256", "controls_sha256",
                                               "analysis_sha256", "workbook_sha256", "catalog_sha256")} | {
         "candidate_sha256": digest(geometry["candidate.json"]),
         "intent_sha256": digest(parent.members[f"{parent.design}/intent.yaml"]),
         "request_sha256": digest(request),
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new input directory or binding-draft file")
    parser.add_argument("--git-dir", type=Path)
    parser.add_argument("--bindings-only", action="store_true", help="derive bindings in memory and write only the pins")
    parser.add_argument("--challenge", action="append", help="repeat to build a subset of the fixed inventory")
    args = parser.parse_args()
    selected = inventory()
    ids = {row["id"] for row in selected["challenges"]}
    if unknown := (set(args.challenge or ()) - ids):
        parser.error(f"unknown challenge(s) {', '.join(sorted(unknown))}")
    recipes = [row for row in selected["challenges"] if not args.challenge or row["id"] in args.challenge]
    parents = load_parents(args.git_dir)
    historical = washout_bundle(args.git_dir) if any(row.get("historical") for row in recipes) else None
    records = {}
    if not args.bindings_only:
        args.destination.mkdir(parents=True, exist_ok=False)
    for recipe in recipes:
        revision = recipe["id"]
        parent = parents[recipe["parent"]]
        if args.bindings_only:
            geometry, _ = generate(recipe, parent, historical)
            records[revision] = input_bindings(geometry, parent, canonical(make_request(revision)))
        else:
            records[revision] = write_challenge(args.destination, recipe, parent, historical)
    output = args.destination if args.bindings_only else args.destination / "bindings.json"
    with output.open("xb") as stream:
        stream.write(canonical(dict(
            schema=selected["schema"], inventory_sha256=digest(canonical(selected)), bindings=records,
            b06_parent_geometry_tree=B06_TREE, b19_parent_archive_sha256=B19_SHA256,
            catalog_members={rev: {name: digest(data) for name, data in parent.catalog.items()}
                             for rev, parent in parents.items()})))



if __name__ == "__main__":
    main()
