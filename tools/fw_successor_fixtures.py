"""Verify and stage the M0 fixture set without invoking a numerical solver."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "docs/studies/fw-integration/m0/fixture-manifest.json"
STUDY = Path("docs/studies/fw-study-2")
BASELINE = Path("docs/studies/fw3-issue-28/baseline")
FIXTURE_IDS = {
    "rectangle", "b06", "b19", "known-feasible", "known-infeasible",
    "numerical-challenge", "unequal-meshes", "asymmetric-controls",
    "near-limit-cg", "disconnected-cg", "changed-speed", "no-airborne-launch",
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def lf_bytes(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def sha256(path, *, normalize_lf=False):
    if normalize_lf:
        return hashlib.sha256(lf_bytes(path)).hexdigest()
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def extract(archive, destination):
    with tarfile.open(archive) as stream:
        stream.extractall(destination, filter="data")


def archive_revision(pin, output):
    destination = output / pin["id"]
    destination.mkdir()
    archive = output / (pin["id"] + ".tar")
    subprocess.run(
        ["git", "-c", "core.autocrlf=false", "archive", "-o", str(archive),
         pin["revision"], *pin["paths"]],
        cwd=ROOT, check=True,
    )
    extract(archive, destination)
    archive.unlink()
    return destination


def verify_pin(pin, checkout):
    expected = pin["sha256"]
    for name, record in expected.items():
        file = checkout / name
        check(file.is_file() and sha256(file, normalize_lf=record["lf"]) == record["sha256"],
              f"Missing or changed {pin['id']} input {name}")


def audit_drag(replays, study):
    folder = replays / "docs/studies/fw-drag-b"
    saved = read_json(folder / "results.json")
    document = read_json(study / STUDY / "drag/b19-installed.json")["provenance"]
    check(saved["inventory_sha256"] == sha256(study / STUDY / "evidence.sha256")
          and saved["script_sha256"] == sha256(folder / "replay.py", normalize_lf=True)
          and saved["packages"] == document["packages"], "Drag provenance differs")
    check(set(saved["results"]) == {"mh45", "mh45_common_frame", "b19", "b19_common_frame"},
          "Drag variant roster differs")
    for name, variant in saved["results"].items():
        rows = variant["points"]
        check(variant["xfoil_paths"] == 0 and all(row["selection"] == "neuralfoil" for row in rows),
              f"Unexpected method for {name}")
        if name.startswith("b19"):
            check(len(rows) == variant["supported"] == 190 and all(
                row["section_cd"] is not None for row in rows), f"Missing strip support for {name}")
        else:
            cruise = [row for row in rows if row["primary_cruise"]]
            check(len(rows) == variant["supported"] == 40 and len(cruise) == 10
                  and sum(row["within_15_percent"] is True for row in cruise) == 6,
                  f"Changed MH45 coverage or error count for {name}")


def audit_launch(folder, run):
    output = run(folder / "verify.py", capture=True)
    primary = read_json(folder / "combined.json")
    sensitivity = read_json(folder / "window-results.json")
    full = next(row for row in primary["cases"] if row["speed_ms"] == 8 and row["mode"] == "full")
    state = full["state"]
    changed = next(row for row in sensitivity["recovered"] if row["id"] == state["id"])
    check(full["status"] == "unresolved" and state["profile"]["covered"] == 189
          and state.get("axial_error_n") is None and changed["axial_error_n"] > 0,
          "Launch primary axial gap or +9 degree sensitivity differs")
    for line in output.splitlines():
        if line.startswith("8 m/s, excess N"):
            print(f"+9 deg lookup sensitivity only | {line}")
        else:
            print(line)
    print("8 m/s primary full-thrust axial excess unresolved | profile coverage 189/190")
    return {
        "primary_8_ms_full_thrust": {"axial_excess_n": None, "profile_covered": 189,
                                     "profile_total": 190, "status": "unresolved"},
        "lookup_sensitivity_plus_9_deg_8_ms_full_thrust": {"axial_excess_n": changed["axial_error_n"]},
    }


def verify_b06_catalog(b06, frozen):
    actual = {file.name: sha256(file, normalize_lf=True)
              for file in (b06 / "data/catalog").glob("*.json")}
    expected = {file.name: sha256(file, normalize_lf=True)
                for file in (frozen / "inputs/catalog").glob("*.json")}
    check(actual == expected and len(actual) == 23, "B06 archived evaluation catalog differs")


def verify_fixture_roster(manifest):
    fixtures = {row["id"]: row for row in manifest["fixtures"]}
    check(manifest["schema"] == 1 and len(manifest["fixtures"]) == len(FIXTURE_IDS)
          and fixtures.keys() == FIXTURE_IDS, "Incomplete or duplicate fixture roster")
    for row in fixtures.values():
        check(all(row.get(field) for field in ("kind", "requirement", "expected")),
              f"Incomplete fixture definition for {row['id']}")
    asymmetric = fixtures["asymmetric-controls"]
    command = asymmetric["inputs"]
    exceedances = []
    for pitch in command["pitch_offsets_deg"]:
        for sign in command["roll_signs"]:
            roll = sign * command["roll_command_magnitude_deg"]
            left = abs(pitch + roll) > command["left_abs_limit_deg"]
            right = abs(pitch - roll) > command["right_abs_limit_deg"]
            check(not (left and right), "Asymmetric control exceeds both sides")
            if left != right:
                exceedances.append({"pitch_deg": pitch, "roll_sign": sign})
    check(exceedances == asymmetric["expected_single_side_exceedance"],
          "Asymmetric control sign check differs")
    return fixtures


def verify(output):
    manifest = read_json(MANIFEST)
    fixtures = verify_fixture_roster(manifest)
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    roots = {}
    for pin in manifest["sources"]:
        checkout = archive_revision(pin, output)
        verify_pin(pin, checkout)
        roots[pin["id"]] = checkout
    study, replays, b06 = (roots[name] for name in ("study2", "replays", "b06"))
    env = {
        **os.environ, "PYTHONPATH": os.pathsep.join(("src", ".", "tools/aero29/adapters")),
        "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
        "QT_QPA_PLATFORM": "offscreen",
    }

    def run(*args, capture=False):
        return subprocess.run([sys.executable, "-B", *map(str, args)], cwd=study, env=env, check=True,
                              stdout=subprocess.PIPE if capture else None, text=capture).stdout

    run("-m", "tools.fw_study_2.verify")
    frozen = output / "frozen-b19"
    run("-m", "tools.aero29.baseline.freeze", "unpack", frozen)
    baseline = read_json(study / BASELINE / "manifest.json")
    actual_files = {file.relative_to(frozen).as_posix()
                    for file in frozen.rglob("*") if file.is_file()}
    check(actual_files == set(baseline["input_sha256"]), "Frozen B19 input roster differs")
    rows = read_json(frozen / "result.json")["cg_screen"]["grid"]
    check([row["grid_index"] for row in rows] == list(range(9))
          and all(row["raw_outcome"] == "unresolved" for row in rows), "B19 CG labels differ")
    verify_b06_catalog(b06, frozen)
    interval_cases = {row["name"]: row for row in
                      read_json(study / STUDY / "trim/interval-challenges.json")}
    narrow = interval_cases["narrow"]
    check(narrow["original_grid_feasible"] == 0 and narrow["missed_regions"] == 1,
          "Archived narrow interval outcome differs")
    check(interval_cases["disconnected"]["truth"] ==
          fixtures["disconnected-cg"]["truth_intervals_normalized"],
          "Disconnected truth regions differ")
    controls = study / STUDY / "controls"
    raw = output / "compact-control-records"
    raw.mkdir()
    extract(controls / "compact-historical-catalog.tar.gz", raw)
    for name in ("compact", "aero"):
        extract(controls / f"{name}-raw.tar.gz", raw)
        result = raw / f"{name}-replayed-parity.json"
        run("tools/benchmark_fw_screen.py", "parity", raw / f"{name}-screen.json",
            raw / f"{name}-verification.jsonl", raw / f"{name}-stations.json", result)
        check(lf_bytes(result) == lf_bytes(controls / f"{name}-parity.json"),
              f"Archived {name} parity result differs")
    audit_drag(replays, study)
    launch = audit_launch(replays / "docs/studies/fw-launch-b", run)
    flow = output / "flow"
    flow.mkdir()
    flow_replay = replays / "docs/studies/fw-flow-b"
    extract(flow_replay / "native.tar.gz", flow)
    run(flow_replay / "verify.py", flow)
    for artifact in ("results.json", "loading.csv"):
        check(lf_bytes(flow / artifact) == lf_bytes(flow_replay / artifact),
              f"Flow reconstruction differs for {artifact}")
    return {
        "schema": 1,
        "sources": {pin["id"]: pin["revision"] for pin in manifest["sources"]},
        "fixture_ids": list(fixtures),
        "b19_verified_files": len(actual_files),
        "b19_grid_outcomes": [row["raw_outcome"] for row in rows],
        "b06_catalog_json_files": 23,
        "checks": ["fixture_roster", "input_hashes", "study2_and_parent_manifests", "pinned_b19_unpack",
                   "b06_catalog_identity", "compact_and_aero_parity", "drag_saved_records",
                   "launch_offline_audit", "flow_native_reconstruction", "cg_interval_labels"],
        "launch": launch,
        "solver_calls": 0,
        "lifting_line_calls": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Fresh directory for verification and extracted inputs")
    args = parser.parse_args()
    report = verify(args.output)
    (args.output / "fixture-verification.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
