"""Review host overlaps and repeat both arms of an authorized affected pair."""

from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
import re
import shutil

from verify import ARCHIVED, ARMS, check_case, check_references, digest, get, inventory, invoke, put, screen_report, setup_paths


def process_rows(sample):
    for line in sample["processes"][1:]:
        pid, parent, cpu, percent, rss, name = line.split(maxsplit=5)
        yield pid, parent, int(cpu), float(percent), int(rss), name


def host_overlap(attempt, isolated_cpu):
    run = get(attempt / "native.json")
    rows = [json.loads(line) for line in (attempt / "host.jsonl").read_text(encoding="utf-8").splitlines()]
    interval = [sample for sample in rows if run["start"] <= sample["utc"] <= run["end"]]
    python_by_parent = defaultdict(list)
    on_target = defaultdict(list)
    foam = []
    for number, sample in enumerate(interval):
        for pid, parent, cpu, percent, rss, name in process_rows(sample):
            process = dict(utc=sample["utc"], pid=pid, parent=parent, last_cpu=cpu, percent=percent, rss_kib=rss,
                           name=name, snapshot=number)
            if re.fullmatch(r"python(?:3(?:\.\d+)?)?", name, re.I):
                python_by_parent[parent].append(process)
            if cpu == isolated_cpu and percent > 10 and name not in ("avl", "time", "taskset", "ps"):
                on_target[pid].append(process)
            if re.search(r"foam|mpirun|mpiexec", name, re.I):
                foam.append(process)
    corroborated_python, isolated_python = [], []
    for processes in python_by_parent.values():
        for row in (process for process in processes if process["percent"] > 100):
            adjacent = [other for other in processes if abs(row["snapshot"] - other["snapshot"]) == 1]
            if any(row["pid"] == other["pid"] and other["percent"] > 0 for other in adjacent):
                corroborated_python.append(dict(**row, corroboration="same PID active in adjacent snapshot"))
            elif any(other["percent"] > 100 for other in adjacent):
                corroborated_python.append(dict(**row, corroboration="related high-CPU child in adjacent snapshot"))
            else:
                isolated_python.append(row)
    contested = [row for observed in on_target.values() for row in observed if any(
        abs(row["snapshot"] - other["snapshot"]) == 1 for other in observed
    )]
    pressure = {}
    for resource in ("cpu", "memory", "io"):
        collected = [sample["proc"].get(f"/proc/pressure/{resource}", "") for sample in interval]
        averages = [float(hit) for item in collected for hit in re.findall(r"^some avg10=([0-9.]+)", item, re.M)]
        pressure[resource] = max(averages, default=None)
    return dict(competing_multicore_python=corroborated_python, isolated_python_spikes=isolated_python,
                possible_cpu_contention=contested, foam_visible=foam, max_pressure_some_avg10_percent=pressure,
                potentially_contaminated=bool(corroborated_python or contested or foam))


def overlaps(root, cpu, pairs):
    report = []
    for pair, case in pairs:
        attempts = {}
        for arm in ARMS:
            folder = root / f"{case}-{pair}-{arm}"
            if (folder / "native.json").is_file():
                attempts[arm] = host_overlap(folder, cpu)
        report.append(dict(round=pair, case=case, attempts=attempts,
                           potentially_contaminated=any(x["potentially_contaminated"] for x in attempts.values())))
    return report


def repeat(args, original):
    paths, ids, _, _ = setup_paths(args)
    require_binding(original, args.cpu, ids)
    original_screen = args.raw / "screen"
    original_report_path = original_screen / "report.json"
    if screen_report(original_screen, args.cpu, ids) != get(original_report_path):
        raise ValueError("Full original screen must replay before targeted repeats")
    if args.output.is_relative_to(args.raw):
        raise ValueError("Repeat evidence must use a separate directory")
    ordered = []
    for pair, case in args.pair:
        pair = int(pair)
        if pair not in range(4) or case not in ARCHIVED:
            raise ValueError(f"Unknown historical pair {pair} {case}")
        ordered.append((pair, case))
    if len(set(ordered)) != len(ordered):
        raise ValueError("A historical pair may be repeated only once per repeat campaign")
    original_overlaps = overlaps(original_screen, args.cpu, ordered)
    if not all(row["potentially_contaminated"] for row in original_overlaps):
        raise ValueError("Repeat queue contains an original pair without a host overlap flag")
    args.output.mkdir()
    shutil.copytree(original_screen / "reference", args.output / "reference")
    check_references(args.output / "reference")
    original_attempts = {}
    for pair, case in ordered:
        for arm in ARMS:
            name = f"{case}-{pair}-{arm}"
            original_attempts[name] = inventory(original_screen / name)
    put(args.output / "run.json", dict(original=original, original_host_overlap=original_overlaps, ordered=ordered,
                                       original_screen_report_sha256=digest(original_report_path),
                                       original_attempts_sha256=original_attempts,
                                       repeat_source_sha256=digest(Path(__file__)),
                                       invoke_source_sha256=digest(Path(__file__).with_name("verify.py"))))
    for pair, case in ordered:
        ref = args.output / "reference" / case
        for arm in ARMS if (pair + ARCHIVED.index(case)) % 2 == 0 else ARMS[::-1]:
            folder = args.output / f"{case}-{pair}-{arm}"
            invoke(folder, ref, paths[arm], ids[arm], args.cpu)
            check_case(folder, ref, ids[arm], args.cpu, case)
    put(args.output / "report.json", repeat_report(args.output))


def repeat_report(output):
    run = get(output / "run.json")
    cpu, ids = run["original"]["cpu"], run["original"]["executable_sha256"]
    ordered = run["ordered"]
    check_references(output / "reference")
    previous = None
    results = []
    for pair, case in ordered:
        ref = output / "reference" / case
        measured = {}
        for arm in ARMS if (pair + ARCHIVED.index(case)) % 2 == 0 else ARMS[::-1]:
            folder = output / f"{case}-{pair}-{arm}"
            attempt = check_case(folder, ref, ids[arm], cpu, case)
            if previous is not None and attempt["start"] < previous:
                raise ValueError("Replacement attempts overlap or appear out of order")
            previous = attempt["end"]
            measured[arm] = attempt
        stock, private = (measured[arm] for arm in ARMS)
        results.append(dict(round=pair, case=case, initial_after_conditioning=pair == 0,
                            reduction=1 - private["seconds"] / stock["seconds"],
                            rss_ratio=private["rss_kib"] / stock["rss_kib"], **measured))
    return dict(attempts=results, host_overlap=overlaps(output, cpu, ordered))


def require_binding(original, cpu, identities):
    if original["cpu"] != cpu or original["executable_sha256"] != identities:
        raise ValueError("Repeat configuration differs from the original screen")


def main():
    parser = ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="mode", required=True)
    inspect = subparsers.add_parser("inspect")
    inspect.add_argument("raw", type=Path)
    replay = subparsers.add_parser("replay")
    replay.add_argument("raw", type=Path)
    again = subparsers.add_parser("repeat")
    again.add_argument("raw", type=Path)
    again.add_argument("output", type=Path)
    again.add_argument("--cpu", type=int, required=True)
    again.add_argument("--build", type=Path, required=True)
    again.add_argument("--stock-sha", required=True)
    again.add_argument("--private-sha", required=True)
    again.add_argument("--pair", action="append", nargs=2, metavar=("ROUND", "CASE"), required=True)
    args = parser.parse_args()
    args.raw = args.raw.resolve()
    if args.mode == "replay":
        if repeat_report(args.raw) != get(args.raw / "report.json"):
            raise ValueError("Replacement report differs from captured evidence")
        manifest = args.raw / "manifest.json"
        if manifest.is_file() and inventory(args.raw) != get(manifest):
            raise ValueError("Replacement package differs from its manifest")
        print("Replayed replacement pairs with zero native invocations.")
    elif args.mode == "inspect":
        original = get(args.raw / "run.json")
        pairs = [(pair, case) for pair in range(4) for case in ARCHIVED]
        print(json.dumps(overlaps(args.raw / "screen", original["cpu"], pairs), indent=2))
    else:
        args.output = args.output.resolve()
        args.build = args.build.resolve()
        repeat(args, get(args.raw / "run.json"))


if __name__ == "__main__":
    main()
