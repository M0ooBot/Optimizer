"""Stage, revise and screen authenticated public flying-wing inputs for M7."""

from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
from subprocess import PIPE, run
from tempfile import TemporaryDirectory
import sys
import tarfile
from time import perf_counter


B19_COMMIT = "a78b47fbd62a3b83396267892227eb41eb526409"
B19_DIRECTORY = "docs/studies/fw3-issue-28/baseline"
B19_ARCHIVE = "170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8"
B19_MANIFEST = "f72f7528f79ed9d74cb8191b169170450d70f8268ae8df625877ba6116f1ff21"
B06_COMMIT = "0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae"
B06_DIRECTORY = "designs/fw1-b"
DESIGN = "flying-wing-1"
BUILDER_COMMIT = "06946dcab3d137175d2a87506b2701c41cf45dd1"
CONVERTER_COMMIT = "d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105"
PROPOSAL_COMMIT = "eb60101e60a0ce74956dbdd58384872d18658292"
PROPOSAL = "docs/studies/fw-integration/m7/workflow/B06-PROPOSAL.md"
CLIENT = Path(__file__).with_name("fw_m7_client.py")
REVISION = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
FRAME_TOL_MM = 1e-7
FRAME_TOL = 1e-9
ANGLE_TOL_DEG = 1e-7

EXPORT = """\
from pathlib import Path
import json
import sys
import time
root, converter, parameters, source, delivery, workbook, catalog = map(Path, sys.argv[1:])
sys.path.insert(0, str(root / 'src'))
from planeopt.fw_bundle import create_revision, export_revision
begin = time.perf_counter()
create_revision(source, json.loads(parameters.read_bytes()), converter)
defined = time.perf_counter()
export_revision(source, delivery, converter, workbook, catalog, mode='light')
print(json.dumps(dict(source_s=defined-begin, export_s=time.perf_counter()-defined)))
"""


def digest(data):
    return sha256(data).hexdigest()


def record(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


def git_bytes(git, *args, directory=None):
    return run([git, *args], cwd=directory, stdout=PIPE, check=True).stdout


def checked(data, expected, source):
    if digest(data) != expected:
        raise ValueError(f"SHA-256 mismatch: {source}")
    return data


def archive_files(data):
    with tarfile.open(fileobj=BytesIO(data), mode="r:*") as archive:
        seen = set()
        for member in archive:
            if member.isdir():
                continue
            path = PurePosixPath(member.name)
            if (not member.isfile() or path.is_absolute() or ".." in path.parts or "\\" in member.name
                    or path in seen):
                raise ValueError(f"Unexpected public archive entry {member.name!r}")
            seen.add(path)
            with archive.extractfile(member) as stream:
                yield path, stream.read()


def write_input(root, relative, data):
    target = root.joinpath(*relative.parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(data)


def stage_b19(git, root):
    manifest = git_bytes(git, "show", f"{B19_COMMIT}:{B19_DIRECTORY}/manifest.json")
    manifest = json.loads(checked(manifest, B19_MANIFEST, "B19 frozen manifest"))
    archive = git_bytes(git, "show", f"{B19_COMMIT}:{B19_DIRECTORY}/{manifest['archive']}")
    checked(archive, B19_ARCHIVE, "B19 frozen input archive")
    expected = manifest["input_sha256"]
    seen = set()
    for path, data in archive_files(archive):
        seen.add(path.as_posix())
        checked(data, expected.get(path.as_posix()), path)
        if path.parts[0] == "inputs":
            write_input(root, path.relative_to("inputs"), data)
    if seen != set(expected):
        raise ValueError("B19 frozen archive roster differs from its manifest")
    record(root / "intake.json", dict(revision="b19", source_commit=B19_COMMIT,
                                      source_archive_sha256=B19_ARCHIVE, file_sha256=expected))


def b06_files(git):
    base = f"{B06_DIRECTORY}/{DESIGN}"
    source = [f"{base}/{name}" for name in ("intent.yaml", "workbook.xlsx", "geometry/b06")]
    source.append(f"{B06_DIRECTORY}/b06.parameters.json")
    source.extend(name for name in git_bytes(git, "ls-tree", "-r", "--name-only", B06_COMMIT, "data/catalog")
                  .decode().splitlines() if re.fullmatch(r"data/catalog/[^/]+\.json", name))
    archive = git_bytes(git, "archive", B06_COMMIT, *source)
    for path, data in archive_files(archive):
        if path.is_relative_to(base):
            relative = PurePosixPath("designs", DESIGN, path.relative_to(base))
        elif path.is_relative_to("data/catalog"):
            relative = PurePosixPath("catalog", path.name)
        else:
            relative = PurePosixPath(path.name)
        yield relative, data


def stage_b06(git, root):
    files = {}
    for path, data in b06_files(git):
        files[path.as_posix()] = digest(data)
        write_input(root, path, data)
    record(root / "intake.json", dict(revision="b06", source_commit=B06_COMMIT, file_sha256=files))


def verify_staged_b06(git, root):
    """Verify each baseline byte and input path from Git, including the editable parameters."""
    expected_files = set()
    for relative, original in b06_files(git):
        target = root.joinpath(*relative.parts)
        if target.resolve(strict=True) != target:
            raise ValueError(f"Symlinked staged B06 source: {relative}")
        checked(target.read_bytes(), digest(original), relative)
        expected_files.add(target)
    design = root / "designs" / DESIGN
    for folder in (design / "geometry/b06", root / "catalog"):
        if any(path.is_symlink() or path not in expected_files for path in folder.iterdir()):
            raise ValueError(f"Unexpected staged B06 input in {folder.name}")


def stage(args):
    args.output.mkdir(parents=True)
    for label, loader in (("b19", stage_b19), ("b06", stage_b06)):
        loader(args.git, args.output / label)
    print(args.output.resolve())


def edit_parameters(original, key, expected, value):
    if not all(type(number) in (int, float) and math.isfinite(number) for number in (expected, value)):
        raise ValueError("The edit must use finite numeric values")
    if expected == value:
        raise ValueError("The edit must change the parameter")
    edited = deepcopy(original)
    parent = edited
    *fields, parameter = key.split(".")
    for field in fields:
        parent = parent[field]
    if type(parent[parameter]) not in (int, float) or parent[parameter] != expected:
        raise ValueError(f"The exact parent declaration of {key} has changed")
    parent[parameter] = value
    return edited


def maximum_difference(before, after):
    if isinstance(before, (list, tuple)) or isinstance(after, (list, tuple)):
        if not isinstance(before, (list, tuple)) or not isinstance(after, (list, tuple)):
            raise ValueError("Section frame arrays have different shapes")
        return max((maximum_difference(a, b) for a, b in zip(before, after, strict=True)), default=0.)
    a, b = float(before), float(after)
    if not math.isfinite(a) or not math.isfinite(b):
        raise ValueError("Nonfinite section frame value")
    return abs(a - b)


def compare_parent_sections(archived, replay):
    if archived.keys() != replay.keys():
        raise ValueError("Parent replay changed the exported surfaces")
    maximum = {"millimetres": 0., "unitless": 0.}
    for key, archived_rows in archived.items():
        for (a, frame_a), (b, frame_b) in zip(archived_rows, replay[key], strict=True):
            if frame_a.keys() != frame_b.keys():
                raise ValueError(f"Parent replay changed the {key} frame fields")
            maximum["millimetres"] = max(maximum["millimetres"], abs(a - b))
            for label in frame_a:
                units = "millimetres" if label.endswith("_mm") else "unitless"
                maximum[units] = max(maximum[units], maximum_difference(frame_a[label], frame_b[label]))
    if maximum["millimetres"] > FRAME_TOL_MM or maximum["unitless"] > FRAME_TOL:
        raise ValueError(f"Parent replay exceeds the archived section tolerances: {maximum}")
    return maximum


def incidence(frame):
    _, y, z = frame["chord_axis"]
    return -math.degrees(math.atan2(y, -z))


def shape_audit(archived, parent_source, parent_delivery, variant_source, variant_delivery, delta):
    historical = json.loads((archived / "sections.json").read_bytes())
    parent_export = json.loads((parent_delivery / "sections.json").read_bytes())
    variant_export = json.loads((variant_delivery / "sections.json").read_bytes())
    difference = compare_parent_sections(historical, parent_export)
    parent_outer = json.loads((parent_source / "sections.json").read_bytes())["outer_panel"]
    variant_outer = json.loads((variant_source / "sections.json").read_bytes())["outer_panel"]
    span_a, root_a, tip_a = parent_outer[-1][0], parent_outer[0][1], parent_outer[-1][1]
    span_b, root_b, tip_b = variant_outer[-1][0], variant_outer[0][1], variant_outer[-1][1]
    root_delta = incidence(root_b) - incidence(root_a)
    tip_delta = incidence(tip_b) - incidence(tip_a)
    if (abs(root_delta) > ANGLE_TOL_DEG or abs(tip_delta + delta) > ANGLE_TOL_DEG
            or maximum_difference([span_a, root_a["le_mm"]], [span_b, root_b["le_mm"]]) > FRAME_TOL_MM
            or maximum_difference([root_a["chord_mm"], tip_a["chord_mm"]],
                                  [root_b["chord_mm"], tip_b["chord_mm"]]) > FRAME_TOL_MM):
        raise ValueError("The edited nominal root and tip do not reproduce the requested twist-only change")
    manifests = [json.loads((folder / "candidate.json").read_bytes()) for folder in
                 (archived, parent_delivery, variant_delivery)]
    for key in ("workbook_sha256", "catalog_sha256", "wingbuilder_commit", "study", "tail_type", "export_mode"):
        if not all(manifest[key] == manifests[0][key] for manifest in manifests):
            raise ValueError(f"Shape revision changed the frozen {key} binding")
    for direction in ("left", "right"):
        key = f"elevon_{direction}"
        if not all(manifest["elevons"][key]["travel_deg"] == manifests[0]["elevons"][key]["travel_deg"]
                   for manifest in manifests):
            raise ValueError(f"Shape revision changed {key} travel")
    if manifests[1]["sections_sha256"] == manifests[2]["sections_sha256"]:
        raise ValueError("The approved shape revision did not change the exported geometry")
    section_digests = dict(zip(("historical", "replay", "variant"),
                               (manifest["sections_sha256"] for manifest in manifests), strict=True))
    return dict(
        historical_parent_frame_max_delta=difference, section_sha256=section_digests,
        root_and_nominal_tip=dict(parent_incidence_deg=[incidence(root_a), incidence(tip_a)],
                                  variant_incidence_deg=[incidence(root_b), incidence(tip_b)],
                                  mirrored_incidence_change_deg={"left": [root_delta, tip_delta],
                                                                 "right": [root_delta, tip_delta]},
                                  panel_span_mm=span_a),
        coupled_fin=dict(parent_joint=manifests[1]["tip_fin"], variant_joint=manifests[2]["tip_fin"],
                         parent_fin_sections=len(parent_export["fin_right"]),
                         variant_fin_sections=len(variant_export["fin_right"])),
    )


def export(root, label, parameters, args, design, catalog):
    run_root = root / label
    run_root.mkdir()
    parameter_path = run_root / "parameters.json"
    record(parameter_path, parameters)
    source = run_root / "source" / label
    delivery = run_root / "delivery" / label
    source.parent.mkdir()
    delivery.parent.mkdir()
    env = {**os.environ, **dict.fromkeys(("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"), "1")}
    with (run_root / "wingbuilder.log").open("xb") as stream:
        begin = perf_counter()
        result = run(
            [args.wingbuilder_python, "-I", "-B", "-c", EXPORT, args.wingbuilder, args.converter,
             parameter_path, source, delivery, design / "workbook.xlsx", catalog],
            cwd=args.wingbuilder, env=env, timeout=args.timeout_s, stdout=stream, stderr=stream, check=False,
        )
    if result.returncode:
        raise ValueError(f"Wing Builder export failed. Read {run_root / 'wingbuilder.log'}")
    return dict(source=source, deliverable=delivery, elapsed_s=perf_counter() - begin)


def verify_export_source(folder, expected, protected):
    actual = git_bytes("git", "rev-parse", "HEAD", directory=folder).decode().strip()
    if actual != expected:
        raise ValueError(f"Export input {folder.name} is not at its pinned commit")
    if git_bytes("git", "status", "--porcelain", "--untracked-files=all", "--", *protected, directory=folder):
        raise ValueError(f"Export input {folder.name} contains changed source or assets")


def verify_proposal(args):
    if args.parameter != "wing.washout_deg":
        raise ValueError("This shape audit supports a washout change only")
    if args.revision == "b06m7" and (
            args.parameter, args.expected, args.value, args.proposal_commit, args.proposal
    ) != ("wing.washout_deg", 2.5, 3.5, PROPOSAL_COMMIT, PROPOSAL):
        raise ValueError("The b06m7 label is reserved for the exact committed B06 proposal")
    return git_bytes(args.git, "show", f"{args.proposal_commit}:{args.proposal}")


def variant(args):
    if not REVISION.fullmatch(args.revision) or args.revision == "b06":
        raise ValueError("Supply a new Wing Builder revision label")
    root = args.staged.resolve(strict=True) / "b06"
    design = root / "designs" / DESIGN
    target = design / "geometry" / args.revision
    if target.exists():
        raise ValueError("The edited revision already exists")
    proposal = verify_proposal(args)
    verify_staged_b06(args.git, root)
    verify_export_source(args.wingbuilder, BUILDER_COMMIT,
                         ("src", "tools", "pyproject.toml", "uv.lock", "runs/winglet-b/tip/stress-combined/st_dat"))
    verify_export_source(args.converter, CONVERTER_COMMIT, ("src", "pyproject.toml", "uv.lock"))
    original = json.loads((root / "b06.parameters.json").read_bytes())
    edited = edit_parameters(original, args.parameter, args.expected, args.value)
    work = root / f"reconstruction-{args.revision}"
    work.mkdir()
    try:
        parent = export(work, "b06", original, args, design, root / "catalog")
        edited_run = export(work, args.revision, edited, args, design, root / "catalog")
        audit = shape_audit(design / "geometry/b06", parent["source"], parent["deliverable"],
                            edited_run["source"], edited_run["deliverable"], args.value - args.expected)
        verify_staged_b06(args.git, root)
    except Exception as error:
        record(work / "audit-failure.json", dict(type=type(error).__name__, reason=str(error)))
        raise
    record(work / "audit.json", dict(
        proposal_commit=args.proposal_commit, proposal_path=args.proposal, proposal_sha256=digest(proposal),
        parameter=args.parameter, parent_value=args.expected, revised_value=args.value,
        wingbuilder_commit=BUILDER_COMMIT, converter_commit=CONVERTER_COMMIT,
        parent_export_s=parent["elapsed_s"], variant_export_s=edited_run["elapsed_s"], **audit,
    ))
    with TemporaryDirectory(prefix=".b06-shape-stage-", dir=target.parent) as directory:
        draft = Path(directory) / "export"
        shutil.copytree(edited_run["deliverable"], draft)
        draft.rename(target)
    print(target)


def screen_request(revision, preview, workers, compare_to=None, time_limit_s=None):
    source = "FW1 B public M7 assessment declaration"
    declaration = dict(
        schema="fw-routine-declaration-v1", revision=revision,
        launch=[dict(id="initial", speed_m_s=8, source=source, rationale="initial climb"),
                dict(id="established", speed_m_s=10, source=source, rationale="established climb")],
        low_speed=dict(speed_m_s=8, source=source, rationale="bare neutral VSM diagnostic"),
    )
    return dict(name="screen_design", arguments=dict(
        design_folder=DESIGN, candidate_revision=revision, engine="fw-successor-routine-v1",
        configuration="stock-direct-v1", preview=preview, mission_declaration=declaration,
        compute=dict(mode="custom", cpu_limit=workers, use_accelerators=False),
        **({"compare_to": compare_to} if compare_to else {}),
        **({"time_limit_s": time_limit_s} if time_limit_s is not None else {}),
    ))


def screen(args):
    root = args.staged.resolve(strict=True) / ("b19" if args.revision == "b19" else "b06")
    if not REVISION.fullmatch(args.revision) or not (root / "designs" / DESIGN / "geometry" /
                                                      args.revision / "candidate.json").is_file():
        raise ValueError("The requested public revision is not staged")
    request = screen_request(args.revision, args.preview, args.cpu_limit, args.compare_to, args.time_limit_s)
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    request_file = output.with_name(output.name + "-request.json")
    record(request_file, request)
    command = [
        sys.executable, CLIENT, "--designs-root", root / "designs", "--catalog", root / "catalog",
        "--request", request_file, "--output", output, "--server-python", args.server_python,
    ]
    if args.avl:
        if not args.avl_sha256:
            raise ValueError("A stock AVL override requires its qualified SHA-256")
        command.extend(("--avl", args.avl, "--avl-sha256", args.avl_sha256))
    if args.flow5:
        command.extend(("--flow5", args.flow5))
        for library in args.flow5_lib:
            command.extend(("--flow5-lib", library))
    run(command, check=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--git", default="git", help="Use git.exe from a Windows-linked worktree under WSL")
    commands = parser.add_subparsers(dest="action", required=True)
    intake = commands.add_parser("stage")
    intake.add_argument("output", type=Path)
    intake.set_defaults(action=stage)
    shape = commands.add_parser("variant")
    shape.add_argument("staged", type=Path)
    shape.add_argument("--revision", default="b06m7")
    shape.add_argument("--parameter", default="wing.washout_deg")
    shape.add_argument("--expected", type=float, default=2.5)
    shape.add_argument("--value", type=float, default=3.5)
    shape.add_argument("--proposal-commit", default=PROPOSAL_COMMIT)
    shape.add_argument("--proposal", default=PROPOSAL)
    shape.add_argument("--wingbuilder", type=lambda value: Path(value).resolve(), required=True)
    shape.add_argument("--wingbuilder-python", type=lambda value: Path(value).absolute(), required=True)
    shape.add_argument("--converter", type=lambda value: Path(value).resolve(), required=True)
    shape.add_argument("--timeout-s", type=float, default=180.)
    shape.set_defaults(action=variant)
    submit = commands.add_parser("screen")
    submit.add_argument("staged", type=Path)
    submit.add_argument("revision")
    submit.add_argument("output", type=Path)
    submit.add_argument("--server-python", type=Path, required=True)
    submit.add_argument("--avl", type=Path)
    submit.add_argument("--avl-sha256")
    submit.add_argument("--flow5", type=Path)
    submit.add_argument("--flow5-lib", action="append", type=Path, default=[])
    submit.add_argument("--preview", action="store_true")
    submit.add_argument("--cpu-limit", type=int, default=8)
    submit.add_argument("--time-limit-s", type=float)
    submit.add_argument("--compare-to")
    submit.set_defaults(action=screen)
    args = parser.parse_args()
    args.action(args)


if __name__ == "__main__":
    main()
