"""Select and seal exact native inputs from the fixed nominal public stock-D captures."""

import argparse
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
import shutil
import sys


RECOVERY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RECOVERY))
from operate import DISK_FLOOR, MIB, mount, repository_common, verify_holder  # noqa: E402


SCHEMA = "fw-m9-stock-direct-native-decks-v1"
STOCK = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
PRIVATE = "8ed4e54477d2a28cbcbb85b7a07ba660e1f950bdbcff127550a7df54bd7accab"
BINDINGS = {
    "b19": ("8b4cbc9ea4457b1246309798399874ccd530bca0809fe4d50996049368f9e9cc",
            "818abd129b2f722f3c689927461515525282b43086a0f738d6131e0e176a935b", 275),
    "b06": ("6f30b5f0aec55c872fed66fe8e239822a3d267f351ab442fe760fc78402a24cf",
            "cecd86b142bd14ff7ca0897b72cf71185e1cba5ebc0ab15adac2603235ebe9b2", 236),
}
REQUIRED_INPUTS = {"airplane.avl", "commands.txt"}
NUMERICAL = {"totals.txt", "body.txt", "stability.txt", "strips.txt", "cpoml.dat"}
REQUIRED_OUTPUTS = NUMERICAL | {"stdout.txt"}
HASH = re.compile(r"[0-9a-f]{64}")
CASE = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)+")
FOIL = re.compile(r"airplane\.avl\.af[0-9]+")
ROLES = {"roll-plus": ".roll.plus.", "roll-minus": ".roll.minus.", "launch": ".launch.", "cruise": ".cruise."}
OWNERS = {"screen": "C NATIVE SCREEN 01", "full": "C NATIVE FULL 01"}


def require(test, message):
    if not test:
        raise ValueError(message)


def raw_hash(raw):
    return sha256(raw).hexdigest()


def bound_bytes(root, path, expected):
    full = root / path
    require(full.resolve(strict=True) == full and full.is_relative_to(root) and full.is_file(),
            "Evidence file is missing, escapes the root or uses a symlink")
    raw = full.read_bytes()
    require(raw_hash(raw) == expected, "Evidence file failed its original SHA-256 binding")
    return raw


def write_new(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def match_ledger(index, scheduler, expected):
    """Bind each ordinal and raw deck to its unique original fresh start and reap."""
    events = [event for event in scheduler["events"]["native_and_observations"] if event.get("method") == "avl"]
    starts, finished, ordered = {}, set(), []
    work = index["work"]["method_counts"]["avl"]
    require(work["native_attempts_started"] == work["native_attempts_reaped"] == expected,
            "Original AVL counts differ from the sealed stock-D roster")
    for event in events:
        attempt_id = event["attempt_id"]
        if event["event"] == "native_started":
            require(attempt_id not in starts and event.get("operating_points", 1) == 1,
                    "Duplicate process identity or compound native attempt")
            starts[attempt_id] = event
            continue
        require(event["event"] == "native_finished" and attempt_id in starts and attempt_id not in finished,
                "Native cleanup is missing, out of order or repeated")
        start = starts[attempt_id]
        require(all(event[key] == start[key] for key in ("case_id", "operating_point", "pid", "start_ticks")),
                "Native reap differs from its bound fresh start")
        finished.add(attempt_id)
    require(len(starts) == expected and set(starts) == finished, "Original AVL ledger is incomplete")
    finishes = {event["attempt_id"]: event for event in events if event["event"] == "native_finished"}
    ids = set()
    for attempt_id, start in starts.items():
        case, ordinal = start["case_id"], str(start["operating_point"])
        require(CASE.fullmatch(case) and ordinal.isascii() and ordinal.isdigit() and (case, ordinal) not in ids,
                "Invalid or duplicate captured case ordinal")
        ids.add((case, ordinal))
        entry = index["evidence_index"][case]["attempts"][ordinal]
        files = entry["native"]
        require(REQUIRED_INPUTS <= files.keys() and start["command_sha256"] == files["commands.txt"]
                and start["lattice_sha256"] == files["airplane.avl"], "Native attempt deck differs from the original trace")
        finish = finishes[attempt_id]
        duration = finish["at"] - start["at"]
        require(isfinite(duration) and duration >= 0, "Original AVL time bounds are invalid")
        ordered.append(dict(case=case, ordinal=ordinal, files=files, returned=finish.get("point_returned") is True,
                            exit=finish["returncode"], status=finish["status"],
                            retry=bool(start.get("retry_of")), historical_process_s=duration))
    require(ids == {(case, ordinal) for case, entry in index["evidence_index"].items() for ordinal in entry["attempts"]},
            "Indexed native attempts differ from the original AVL ledger")
    return ordered


def select_screen(attempts):
    """Choose only from role IDs and the presence of a native start."""
    cases = sorted({row["case"] for row in attempts})
    selected = {}
    for role, token in ROLES.items():
        matches = [case for case in cases if token in case and (role.startswith("roll-") or ".roll." not in case)]
        require(matches, "A registered signed, launch or cruise role is unavailable")
        selected[role] = matches[0]
    require(len(set(selected.values())) == len(ROLES), "Native screen roles must select distinct cases")
    return selected, [row for row in attempts if row["case"] in selected.values()]


def input_files(files):
    return {name for name in files if name in REQUIRED_INPUTS or FOIL.fullmatch(name)}


def check_inputs(lattice, commands, names):
    """Pin the historical fresh direct session entry/exit and reject missing companions."""
    lines = [line.split("!", 1)[0].strip() for line in lattice.decode("utf-8").splitlines()]
    references = set()
    for index, line in enumerate(lines):
        token = line.split(maxsplit=1)[0].upper() if line else ""
        if token in {"AFIL", "AFILE"}:
            require(index + 1 < len(lines) and FOIL.fullmatch(lines[index + 1]), "Unknown AVL airfoil reference")
            references.add(lines[index + 1])
        require(token not in {"INCLUDE", "BFILE", "BODY", "CFILE"}, "Unregistered AVL external input")
    require(references == (names - REQUIRED_INPUTS), "AVL airfoil references differ from the captured companion files")
    require(len(commands) <= 4096 and commands.endswith(b"\n") and b"\r" not in commands,
            "Unexpected captured keystroke format")
    rows = commands.decode("ascii").splitlines()
    require(commands.startswith(b"plop\ng\n\noper\no\nr\n\n") and commands.endswith(b"\ns\ndone.run\n\n"),
            "Captured deck does not use the pinned done.run handshake")
    require(rows.count("x") == 1 and {"ft totals.txt", "fsb body.txt", "st stability.txt", "fs strips.txt", "cpom"} <= set(rows)
            and not any(row.split()[:1] in (["load"], ["mass"], ["case"], ["quit"]) for row in rows),
            "Unexpected captured input or output commands")


def select_capture(root, wing, mode):
    saved_sha, scheduler_sha, expected = BINDINGS[wing]
    saved = json.loads(bound_bytes(root, "result.json", saved_sha))
    scheduler = json.loads(bound_bytes(root, "scheduler.json", scheduler_sha))
    require(saved["revision"] == wing and saved["run_id"] == root.name and saved["status"] == "completed"
            and saved["configuration"]["id"] == "stock-direct-v1" and saved["bindings"]["solver"]["executable_sha256"] == STOCK
            and saved["scheduler_evidence"] == {"file": "scheduler.json", "sha256": scheduler_sha},
            "Saved capture is not the sealed standalone stock-D run")
    attempts = match_ledger(saved, scheduler, expected)
    roles, selected = select_screen(attempts)
    if mode == "full":
        selected = attempts
    for row in selected:
        files = row["files"]
        require(all(HASH.fullmatch(sha) and saved["blob_index"][sha] == f"objects/{sha}" for sha in files.values()),
                "Native files do not belong to the sealed content index")
    return roles, selected


def prepare(sources, target, mode, check):
    check()
    target.mkdir(mode=0o700)
    manifest = dict(schema=SCHEMA, mode=mode, wings={}, cases=[])
    for wing, root in sources.items():
        roles, attempts = select_capture(root, wing, mode)
        manifest["wings"][wing] = dict(result_sha256=BINDINGS[wing][0], scheduler_sha256=BINDINGS[wing][1],
                                       native_count=BINDINGS[wing][2], screen_roles=roles)
        for row in attempts:
            check()
            tag = f"{wing}-{row['case']}-{row['ordinal']}"
            names = input_files(row["files"])
            require(row["returned"] and row["exit"] == 0 and row["status"] == "returned"
                    and set(row["files"]) == names | REQUIRED_OUTPUTS,
                    "Selected native attempt lacks complete captured outputs or exit evidence")
            payload = {name: bound_bytes(root, f"objects/{sha}", sha) for name, sha in row["files"].items()}
            require(all(payload[name].strip() for name in REQUIRED_OUTPUTS), "Historical native output is empty")
            check_inputs(payload["airplane.avl"], payload["commands.txt"], names)
            folder = target / tag
            folder.mkdir()
            for name, data in payload.items():
                write_new(folder / name, data)
            manifest["cases"].append(dict(wing=wing, tag=tag, **row))
    check()
    raw = encode(manifest)
    write_new(target / "manifest.json", raw)
    return raw_hash(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("b19", "b06", "output", "common", "holder", "backing-root"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--mode", required=True, choices=("screen", "full"))
    args = parser.parse_args()
    bound = json.loads(args.holder.read_bytes())
    common = args.common.resolve(strict=True)
    require(common == repository_common() and bound.get("owner") == OWNERS[args.mode],
            "Native evidence preparation requires this repository's shared lock and registered owner")

    def check():
        verify_holder(common, bound)

    check()
    backing, parent = args.backing_root.resolve(strict=True), args.output.parent.resolve(strict=True)
    require(mount(parent)[1] == "ext4" and mount(backing) == ["C:\\", "9p"],
            "Deck preparation requires WSL ext4 and the verified C: backing volume")
    require(all(shutil.disk_usage(volume).free >= DISK_FLOOR + 2048 * MIB for volume in (parent, backing)),
            "Deck preparation requires a separate capacity allowance and reserve")
    sources = {wing: getattr(args, wing).resolve(strict=True) for wing in BINDINGS}
    target = args.output.resolve()
    require(target == args.output and not target.is_relative_to(RECOVERY.parents[4])
            and not any(target.is_relative_to(root.parent.parent) for root in sources.values()),
            "Native reference staging must be outside the checkout and original designs")
    print(prepare(sources, target, args.mode, check))


if __name__ == "__main__":
    main()
