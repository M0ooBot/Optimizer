"""Publish, verify, and retrieve M3 expanded benchmark evidence without a solver."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from tools.fw_m3_benchmark import DEFAULT_MISSION, SOURCE_AVL_SHA256
from tools.fw_m3_publish_archive import (
    Blobs, archive_request, read_json, read_result, replay_request, salvage, write_json,
)
from tools.fw_m3_publish_report import render


STUDY = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m3"
REQUEST_BINDINGS = {"expanded-cold": (12, 8), "mesh-six": (6, 8), "sensitivity-plus9": (12, 9)}


def request_arg(value):
    label, sep, path = value.partition("=")
    if not sep or not re.fullmatch(r"[a-z][a-z0-9-]*", label) or not path:
        raise argparse.ArgumentTypeError("Use LABEL=PATH with a lowercase request label")
    return label, Path(path)


def extract_request(root, case, output):
    result = read_result(root)
    records = result["mission_result"]["records"]
    if case != "vsm" and case not in records:
        raise ValueError(f"Unknown case ID: {case}")
    output.mkdir()
    with Blobs(root, result["blob_index"]) as archive:
        if case == "vsm":
            if not result["vsm"]:
                raise ValueError("This request omitted VSM")
            (output / "vsm.json").write_bytes(archive.fetch(result["vsm"]["blob"]))
            return
        row = records[case]
        write_json(output / "requested-case.json", row)
        source = row["shared_from"] or case
        entry = result["evidence"][source]
        write_json(output / "evidence-index.json", dict(source_case_id=source, **entry))
        (output / "source-case.json").write_bytes(archive.fetch(entry["case"]))
        for number, capture in entry["attempts"].items():
            if not number.isdecimal():
                raise ValueError("Invalid native attempt number")
            attempt = output / f"attempt-{int(number):04d}"
            attempt.mkdir()
            for name, key in capture["native"].items():
                if Path(name).name != name or "/" in name or "\\" in name or ":" in name:
                    raise ValueError(f"Unexpected native artifact filename: {name}")
                (attempt / name).write_bytes(archive.fetch(key))
            if capture.get("state"):
                (attempt / "state.json").write_bytes(archive.fetch(capture["state"]))
            for i, key in enumerate(capture.get("intermediate_states", []), start=1):
                (attempt / f"intermediate-{i}.json").write_bytes(archive.fetch(key))


def validate_request(label, result, provenance, mission):
    from planeopt.fw_successor_mission import build_roster

    panels, upper = REQUEST_BINDINGS[label]
    report = result["mission_result"]
    identity = report["identity_data"]
    solver = identity["solver"]
    polar = solver["profile"]
    if result["mission"] != mission or identity["run_id"] != label:
        raise ValueError(f"{label}: expected the frozen B19 mission and run label")
    if (provenance["avl_sha256"] != SOURCE_AVL_SHA256
            or solver["solver"]["executable_sha256"] != SOURCE_AVL_SHA256
            or solver["solver"]["method"] != "stock AVL direct trim"
            or solver["native_session_policy"] != "fresh per state"
            or solver["chordwise_panels"] != panels
            or solver["fins"] is not True):
        raise ValueError(f"{label}: stock AVL, session or mesh bindings differ")
    if (polar["engine"] != "NeuralFoil" or polar["local_alpha_window_deg"] != [-7, upper]
            or polar["hinge_mapping"] != "straight hinge in local strip chord"):
        raise ValueError(f"{label}: section lookup or hinge binding differs")
    roster = build_roster(mission)
    expected = {row["id"] for row in roster}
    full = label != "sensitivity-plus9"
    omitted = []
    if not full:
        parent, = (row["id"] for row in roster if row["phase"] == "launch" and row["primary"]
                   and row["mode"] == "level" and row["condition"]["speed_m_s"] == 8)
        expected = {parent, *(row["id"] for row in roster if row.get("parent") == parent)}
        omitted = [row["id"] for row in roster if row["id"] not in expected]
    if (set(result["scope"]) != expected or set(report["records"]) != expected
            or report["omitted"] != omitted or (result["vsm"] is not None) != full):
        raise ValueError(f"{label}: direct roster or VSM scope differs")


def validate_campaign(runs):
    mission = read_json(DEFAULT_MISSION)
    reference = read_json(runs["expanded-cold"] / "provenance.json")
    for label, path in runs.items():
        stamp = read_json(path / "provenance.json")
        validate_request(label, read_result(path), stamp, mission)
        for key in ("source_revision", "tracked_patch_sha256", "source_sha256", "inputs_sha256",
                    "mission_sha256", "dependencies"):
            if stamp[key] != reference[key]:
                raise ValueError(f"{label}: frozen campaign provenance differs in {key}")


def publish(request_args, output, history, python):
    runs = dict(request_args)
    if len(runs) != len(request_args) or "expanded-cold" not in runs:
        raise ValueError("Supply one expanded-cold reference and unique control labels")
    if runs.keys() - REQUEST_BINDINGS.keys():
        raise ValueError("Use expanded-cold, mesh-six or sensitivity-plus9 for the release labels")
    if output.exists():
        raise FileExistsError(output)
    validate_campaign(runs)
    with TemporaryDirectory(prefix="m3-release-", dir=output.parent) as scratch:
        root = Path(scratch) / "release"
        requests = root / "requests"
        requests.mkdir(parents=True)
        archived = {label: archive_request(source, requests / label, python=python)
                    for label, source in runs.items()}
        render(root, archived, read_json(history))
        root.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("publish")
    build.add_argument("--run", type=request_arg, action="append", required=True, metavar="LABEL=PATH")
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--history", type=Path, default=STUDY / "history-replay.json")
    build.add_argument("--python", default=sys.executable, help="Python with project replay dependencies")
    replay = commands.add_parser("replay")
    replay.add_argument("request", type=Path)
    replay.add_argument("--python", default=sys.executable, help="Python with project replay dependencies")
    extract = commands.add_parser("extract")
    extract.add_argument("request", type=Path)
    extract.add_argument("case", help="A case ID or vsm")
    extract.add_argument("output", type=Path)
    partial = commands.add_parser("salvage")
    partial.add_argument("request", type=Path)
    partial.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "publish":
            publish(args.run, args.output, args.history, args.python)
        elif args.command == "replay":
            print(json.dumps(replay_request(args.request, python=args.python)))
        elif args.command == "extract":
            extract_request(args.request, args.case, args.output)
        else:
            salvage(args.request, args.output)
    except subprocess.CalledProcessError as error:
        parser.exit(1, (error.stderr or str(error)) + "\n")


if __name__ == "__main__":
    main()
