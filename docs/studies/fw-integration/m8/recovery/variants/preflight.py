"""Preflight the public inputs with pinned M7 code, offline and without solver dispatch."""

from argparse import ArgumentParser
from copy import deepcopy
from io import BytesIO
import json
from os import environ
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from build import (B06_TREE, B19_SHA256, HERE, _git, canonical, digest, geometry_hashes, inventory,
                   make_request, require)
from tools.fw_m8.mass import FILES, compare_mission, reconstruct_model

REVISION = "2743cd0a0140d47bff9e032e54ac2a1eb6c6c818"
REFERENCE_SCHEMA = "fw-m8-public-challenge-preflight-v1"
REFERENCE = HERE / "preflight-reference.json"
SUBJECT = """
import json
from pathlib import Path
import sys

def offline(event, args):
    if event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "socket.connect"}:
        raise RuntimeError("process launch or network is unavailable in the public preflight")

sys.addaudithook(offline)
sys.path.insert(0, sys.argv[1])
from planeopt.fw_successor_routine_plan import plan_routine
from planeopt.mvp_evaluate import _read_bound_inputs

for root in map(Path, sys.argv[2:]):
    revision = root.name
    declaration = json.loads((root / "preview-request.json").read_bytes())["arguments"]["mission_declaration"]
    try:
        binding = _read_bound_inputs(root / "designs" / "flying-wing-1", revision,
                                     None, None, root / "catalog", "auto")
        plan = plan_routine(binding, revision, declaration=declaration, workers=1, memory_mib=8192,
                            flow5_available=False, vsm_available=True)
    except ValueError as exc:
        print(json.dumps([revision, {"rejected": str(exc)}]))
    else:
        print(json.dumps([revision, {"preview": plan.preview, "mission": plan.mission}], allow_nan=False))
"""


def check_report(root, recipe, result):
    if "reject" in recipe:
        if recipe["reject"] not in result.get("rejected", ""):
            raise ValueError(f"{root.name}: expected {recipe['reject']!r}, observed {result.get('rejected')!r}")
        return {"rejected": result["rejected"]}
    if "rejected" in result:
        raise ValueError(f"{root.name}: {result['rejected']}")
    mission, preview = result["mission"], result["preview"]
    cases = {row["case_id"]: row for row in preview["cases"]}
    if missing := set(recipe["states"]) - cases.keys():
        raise ValueError(f"{root.name}: selected states absent {sorted(missing)}")
    if gaps := {name: cases[name]["gap"] for name in recipe["states"] if cases[name]["gap"]}:
        raise ValueError(f"{root.name}: selected states have declaration gaps {gaps}")
    design = root / "designs" / "flying-wing-1"
    geometry = design / "geometry" / root.name
    model = reconstruct_model({name: (geometry / name).read_bytes() for name in FILES},
                              (design / "workbook.xlsx").read_bytes(),
                              {p.name: p.read_bytes() for p in (root / "catalog").glob("*.json")})
    # The preflight records recomputed installed surfaces and inertia from independent mass accounting.
    mass = compare_mission(model, mission)
    installation = mission["installation"]
    if (installation["model"], installation["W9"], installation["cutout"]["state"],
            installation["cutout"]["required_disc_clearance_mm"]) != ("uncut", "open", "unresolved", 15):
        raise ValueError(f"{root.name}: W9 or the uncut installation contract changed")
    return dict(plan_fingerprint=preview["plan_fingerprint"], independent_mass_check=mass,
                reference=mission["reference"], installation=installation, grid_stations=len(mission["grid"]),
                expected_endpoints=[row for row in mission["primary"]["placements"]
                                    if row["id"] in (mission["forward"], mission["aft"])],
                case_count=len(cases), selected_states={name: cases[name] for name in recipe["states"]})


def exact_members(folder, names):
    actual = {entry.name: entry for entry in folder.iterdir()}
    require(actual.keys() == set(names), f"{folder.name}: unexpected or missing input members")
    require(all(not path.is_symlink() for path in actual.values()), f"{folder.name}: linked input member")
    return actual


def read_checked(path, expected):
    require(path.is_file() and not path.is_symlink(), f"{path.name}: missing regular input file")
    raw = path.read_bytes()
    require(digest(raw) == expected, f"{path.name}: input digest differs")
    return raw


def verify_inputs(destination, registration, reference):
    registered_sha = digest(canonical(registration))
    require(reference["schema"] == REFERENCE_SCHEMA and reference["subject_commit"] == REVISION,
            "unexpected trusted preflight reference")
    expected_catalogs = reference["catalog_members"]
    require(reference["inventory_sha256"] == registered_sha, "trusted registration hash differs")
    metadata_path = destination / "bindings.json"
    require(metadata_path.is_file() and not metadata_path.is_symlink(), "missing regular binding manifest")
    metadata = json.loads(metadata_path.read_bytes())
    require(metadata["schema"] == registration["schema"] and metadata["inventory_sha256"] == registered_sha,
            "generated registration hash differs")
    require(metadata["b06_parent_geometry_tree"] == reference["b06_parent_geometry_tree"] == B06_TREE
            and metadata["b19_parent_archive_sha256"] == reference["b19_parent_archive_sha256"] == B19_SHA256,
            "public parent pins differ")
    require(metadata["catalog_members"] == expected_catalogs, "catalog member inventory differs")
    recipes = {row["id"]: row for row in registration["challenges"]}
    expected = reference["records"]
    require(expected.keys() == recipes.keys(), "trusted reference does not cover the registered inventory")
    records = metadata["bindings"]
    require(bool(records) and records.keys() <= expected.keys(), "generated challenge identities differ")
    input_dirs = exact_members(destination, {*records, "bindings.json"})
    for revision, binding in records.items():
        require(binding == expected[revision]["input_bindings"], f"{revision}: trusted input bindings differ")
        paths = exact_members(input_dirs[revision], {"designs", "catalog", "preview-request.json"})
        request = read_checked(paths["preview-request.json"], binding["request_sha256"])
        require(request == canonical(make_request(revision)), f"{revision}: exact registered request differs")
        design = exact_members(paths["designs"], {"flying-wing-1"})["flying-wing-1"]
        design_files = exact_members(design, {"intent.yaml", "workbook.xlsx", "geometry"})
        read_checked(design_files["intent.yaml"], binding["intent_sha256"])
        read_checked(design_files["workbook.xlsx"], binding["workbook_sha256"])
        folder = exact_members(design_files["geometry"], {revision})[revision]
        candidate = json.loads(read_checked(folder / "candidate.json", binding["candidate_sha256"]))
        hashes = geometry_hashes(candidate, binding)
        files = exact_members(folder, hashes)
        for name in hashes.keys() - {"candidate.json"}:
            read_checked(files[name], hashes[name])
        catalog = expected_catalogs[recipes[revision]["parent"]]
        for name, path in exact_members(paths["catalog"], catalog).items():
            read_checked(path, catalog[name])
    return [input_dirs[name] for name in records]


def preflight(destination, git_dir, temporary_parent, reference):
    registration = inventory()
    recipes = {row["id"]: row for row in registration["challenges"]}
    paths = verify_inputs(destination, registration, reference)
    env = {**environ, **dict.fromkeys(("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"), "1")}
    with TemporaryDirectory(dir=temporary_parent, prefix="fw-m8-preflight-") as tmp:
        archive = _git("archive", REVISION, "src", git_dir=git_dir)
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            tar.extractall(tmp, filter="data")
        raw = subprocess.check_output(
            [sys.executable, "-BI", "-c", SUBJECT, str(Path(tmp) / "src"), *map(str, paths)],
            env=env, timeout=120,
        )
    observed = dict(json.loads(line) for line in raw.splitlines())
    if observed.keys() != {path.name for path in paths}:
        raise ValueError("preflight omitted or substituted a challenge")
    output = {}
    failures = []
    for root in paths:
        try:
            output[root.name] = check_report(root, recipes[root.name], observed[root.name])
        except (ValueError, KeyError) as exc:
            failures.append(f"{root.name}: {exc}")
    if failures:
        raise ValueError("\n".join(failures))
    return dict(subject_commit=REVISION, solver_and_network_calls="blocked in subject", records=output)


def binding_draft(pins, prior):
    """Re-anchor only the explicitly reviewed workbook ZIP serialization change."""
    registration = inventory()
    recipes = {recipe["id"]: recipe for recipe in registration["challenges"]}
    require(pins["schema"] == registration["schema"], "unexpected draft bindings schema")
    require(pins["inventory_sha256"] == prior["inventory_sha256"] == digest(canonical(registration)),
            "draft changes the registered inventory")
    for key in ("b06_parent_geometry_tree", "b19_parent_archive_sha256"):
        require(pins[key] == prior[key], f"draft changes {key}")
    require(pins["bindings"].keys() == prior["records"].keys() == recipes.keys(), "draft changes challenge IDs")
    draft = deepcopy(prior)
    require(prior.get("catalog_members", pins["catalog_members"]) == pins["catalog_members"],
            "draft changes known catalog members")
    draft["catalog_members"] = pins["catalog_members"]
    workbook_edits = {"centre_rate", "battery", "thrust_pitch", "installation_shift", "stops"}
    for revision, observed in pins["bindings"].items():
        old = prior["records"][revision]["input_bindings"]
        expected_changes = {"request_sha256"}
        if recipes[revision]["edit"] in workbook_edits:
            expected_changes.update(("workbook_sha256", "candidate_sha256", "analysis_sha256"))
        changes = {key for key in observed.keys() | old.keys() if observed.get(key) != old.get(key)}
        require(changes == expected_changes, f"{revision}: unexpected changes to input pins {sorted(changes)}")
        require(observed["request_sha256"] == digest(canonical(make_request(revision))),
                f"{revision}: draft request digest differs")
        draft["records"][revision]["input_bindings"] = observed
    return draft


def summarize(reference, report):
    """Require the same counted cases, physical bindings and admission outcomes when refreshing."""
    refreshed = deepcopy(reference)
    require(report["records"].keys() == reference["records"].keys(), "reference requires the full challenge set")
    for revision, result in report["records"].items():
        pinned = reference["records"][revision]
        observed = {"input_bindings": pinned["input_bindings"]}
        if "rejected" in result:
            observed["rejected"] = result["rejected"]
        else:
            observed.update({key: result[key] for key in ("case_count", "grid_stations", "independent_mass_check",
                                                           "plan_fingerprint", "reference")})
            installation = result["installation"]
            observed.update(
                motor_xyz_m=installation["motor"]["station_xyz_m"],
                thrust_point_xyz_m=installation["motor"]["thrust_point_xyz_m"],
                thrust_axis_xyz=installation["motor"]["thrust_axis_xyz"],
                disc_xyz_m=installation["propeller_disc"]["station_xyz_m"],
                interference={key: installation["interference"][key] for key in ("motor", "disc")},
                W9=installation["W9"], clearance_required_mm=installation["cutout"]["required_disc_clearance_mm"],
                states=sorted(result["selected_states"]),
            )
        changes = {key for key in observed.keys() | pinned.keys() if observed.get(key) != pinned.get(key)}
        require(changes <= {"plan_fingerprint"}, f"{revision}: evidence changed at {sorted(changes)}")
        refreshed["records"][revision] = observed
    return refreshed


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=lambda value: Path(value).resolve(strict=True))
    parser.add_argument("--git-dir", type=Path)
    parser.add_argument("--temporary-parent", type=Path)
    parser.add_argument("--reference", type=Path, default=REFERENCE, help="reviewed, separately retained input pins")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--draft-input-pins", action="store_true", help="check a serialization-only refresh draft")
    modes.add_argument("--summary", action="store_true", help="emit the checked compact preflight reference")
    args = parser.parse_args()
    reference = json.loads(args.reference.read_bytes())
    if args.draft_input_pins:
        result = binding_draft(json.loads(args.destination.read_bytes()), reference)
    else:
        result = preflight(args.destination, args.git_dir, args.temporary_parent, reference)
        if args.summary:
            result = summarize(reference, result)
    sys.stdout.buffer.write((json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n").encode())


if __name__ == "__main__":
    main()
