"""Read the saved public B06 cutoff through the Optimizer and pinned Plane UI bridge."""

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from subprocess import check_output
import tarfile
from tempfile import TemporaryDirectory

import plane_ui
from plane_ui.optimizer_results import import_results
from planeopt.fw_results import EvidenceError, inspect_saved
from planeopt.fw_successor_routine_store import read_parent
from tools.fw_m7_ui_readback import agent_evidence, read_bridge


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


PLANE_UI_COMMIT = "ab64350cd9e9277579e2417f2d2068f5659f8c9e"


def verify_plane_ui(repo):
    raw = check_output(["git", "-C", str(repo), "archive", PLANE_UI_COMMIT, "plane_ui"])
    loaded = Path(plane_ui.__file__).resolve(strict=True).parents[1]
    count = 0
    with tarfile.open(fileobj=BytesIO(raw)) as pinned:
        for member in pinned:
            if member.isdir():
                continue
            if not member.isfile():
                raise ValueError("The pinned Plane UI tree has an unsupported entry")
            with pinned.extractfile(member) as stream:
                expected = stream.read()
            if (loaded / member.name).read_bytes() != expected:
                raise ValueError(f"Imported Plane UI source differs from its pin: {member.name}")
            count += 1
    return dict(commit=PLANE_UI_COMMIT, verified_package_files=count)


def all_gap_case_ids(design, run):
    ids = set()
    cursor = None
    while True:
        page = inspect_saved(design, run, "list_results", section="gaps", limit=256, cursor=cursor)
        ids.update(row["case_id"] for row in page["gaps"] if row.get("case_id"))
        cursor = page["next_cursor"]["gaps"]
        if not cursor:
            return ids


def diagnostic(design, run, gap_ids, record, key):
    declared = next(row for row in record["cases"] if row["case_id"] == key)
    error = None
    try:
        result = inspect_saved(design, run, "get_operating_point", case_id=key)
    except EvidenceError as failure:
        result = None
        error = str(failure)
    view = (result or {}).get("case", {})
    return dict(
        case_id=key, publication_support=declared["support"], reason_code=declared.get("reason_code"),
        reason=declared.get("reason"), indexed_gap=key in gap_ids,
        has_operating_point=result is not None, reader_error=error, reader_status=view.get("status"), reader_support=view.get("support"),
        reader_series=(result or {}).get("evidence_ids", []),
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    parser.add_argument("run")
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--plane-ui-repo", type=Path, required=True)
    args = parser.parse_args()
    ui = verify_plane_ui(args.plane_ui_repo)
    design = args.design.resolve(strict=True)
    record, route, before = read_parent(design, args.run)
    if record["revision"] != "b06" or record["status"] != "partial":
        raise ValueError("This witness expects the preserved public partial B06 cutoff")
    gap_ids = all_gap_case_ids(design, args.run)
    inventory = inspect_saved(design, args.run, "list_results", limit=1)
    cases = {}
    with TemporaryDirectory(prefix="m7-cutoff-bridge-", dir=args.scratch) as directory:
        local = Path(directory)
        if import_results(design, local, "m7", [args.run]) != 1:
            raise ValueError("The pinned Plane UI bridge did not import the partial run")
        for label, powered in (("power_off", False), ("positive_thrust", True)):
            evidence = agent_evidence(design, args.run, record, route, powered=powered)
            read_bridge(local, args.run, evidence)
            state = evidence["point"]["case"]["point"]["state"]
            page = evidence["spanwise"]
            cursor = page["next_cursor"]
            rows = list(page["rows"])
            while cursor:
                page = inspect_saved(design, args.run, "get_spanwise_data", case_id=evidence["case"],
                                     evidence_id=evidence["series"], limit=64, cursor=cursor)
                rows.extend(page["rows"])
                cursor = page["next_cursor"]
            if len(rows) != page["total_rows"]:
                raise ValueError("The saved native strip roster is incomplete")
            cases[label] = dict(
                case_id=evidence["case"], mode=evidence["installed"]["mode"],
                operating_point_sha256=digest(evidence["point"]), native_strip_series_id=evidence["series"],
                native_strip_units={name: page["columns"].get(name) for name in
                                    ("y_m", "lift_n", "force_wind_n", "force_body_n", "edge_start_xyz_m")},
                row_count=len(rows), exact_native_strip_rows_sha256=digest(rows),
                native_commands_sha256=evidence["raw_commands_sha256"],
                attempt_state_sha256=evidence["attempt_state_sha256"], attempt_id=evidence["attempt_id"],
                raw_applied_thrust_n=evidence["attempted"]["thrust_n"],
                installed_thrust_n=evidence["installed"]["thrust_n"],
                installed_thrust_body_n=evidence["installed"]["thrust_body_n"],
                aerodynamic_input=state["aerodynamic_input"],
                bridge_matches_point_geometry_and_first_strip_page=True,
            )
    geometry = inspect_saved(design, args.run, "get_design_geometry")
    warnings = inspect_saved(design, args.run, "list_results", section="warnings", limit=256)["warnings"]
    if read_parent(design, args.run)[2] != before:
        raise ValueError("Saved partial run bytes changed during reader verification")
    print(json.dumps(dict(
        schema="fw-m7-cutoff-reader-witness-v1", run_id=args.run, revision=record["revision"],
        result_sha256=before, result_unchanged=True, geometry_sha256=digest(geometry),
        plane_ui_commit=ui["commit"], plane_ui_verified_package_files=ui["verified_package_files"], browser_started=False,
        numerical_calls_during_read=0, work_actual=record["work"]["actual"],
        planned_cases=len(record["cases"]), saved_reader_case_count=inventory["counts"]["cases"],
        saved_reader_omission_count=len(record["omissions"]), reader_warning_ids=[w["warning"] for w in warnings],
        installation=geometry["geometry"]["installation"], direct_cases=cases,
        diagnostic_cases=[diagnostic(design, args.run, gap_ids, record, key) for key in
                          ("low-speed.vsm", "flow5.cruise", "flow5.climb", "warm-expected.cruise.pack_aft.level")],
    ), sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
