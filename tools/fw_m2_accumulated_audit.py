"""Audit provenance and derive the paired M2 timing tables from both measured blocks."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
from statistics import median
import tarfile
from tempfile import TemporaryDirectory

import fw_m2_accumulated_replay as replay


INITIAL = replay.SOURCE
REPEAT = "e7e2b061bba323207ed048b5e377830ce7226530"
INITIAL_HASH = "0a96a47aae9901a934463737ef54c8df3f01c50ba2c349350b57714b52a0a58c"
REPEAT_FILES = {
    name.replace("accumulated-protocol.md", "accumulated-repeat-protocol.md"): field
    for name, field in replay.FILES.items()
}
VSM_SOURCE = "4f5203a6d8474d185fffd950db5a25fcb2e95caf696318142b2b8e937e6b441a"
VSM_COMMIT = "a2a91cb02c05cef4c0201dfe2a666eba8e941f0f"
SOURCE_TREE = "src/planeopt/"
SOURCE_ARCHIVES = {
    INITIAL: "7cbabb7e537dd2b9422204d6ad2e4af44e4d626ed7779b24f5f76c464c536dd0",
    REPEAT: "faf922dbdbdd005da1a9622be05404344e335c96e664f16aac2daae2c3b7e7fa",
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def source_identity(source_tar, manifest, root):
    source_digest = digest(source_tar)
    require(source_digest == SOURCE_ARCHIVES.get(manifest["source_revision"]), "Unexpected frozen Git source archive")
    with tarfile.open(source_tar) as archive:
        require(archive.pax_headers.get("comment") == manifest["source_revision"],
                "Git archive commit differs from the measurement source")
        hashes = {member.name: sha256(archive.extractfile(member).read()).hexdigest()
                  for member in archive if member.isfile()}
    source_hashes = {name.removeprefix(SOURCE_TREE): value for name, value in hashes.items()
                     if name.startswith(SOURCE_TREE)}
    require(source_hashes == manifest["package_source_hashes"]
            and hashes["uv.lock"] == manifest["uv_lock_sha256"], "Source or lock bytes differ from measurement")
    for name in ("tools/fw_successor_benchmark.py", "tools/fw_m2_accumulated_benchmark.py",
                 "docs/studies/fw-integration/m0/plan-b19.json"):
        if name in hashes:
            require(hashes[name] == digest(root / name), f"Git archive differs from bundled {name}")
    return dict(git_archive_sha256=source_digest, source_files=len(source_hashes),
                uv_lock_sha256=hashes["uv.lock"])


def verify_row(root, data, manifest):
    result = data["result"]
    phases = result["timing"]
    receipt = data["receipt_s"]
    enabled = data["arm"] == "on"
    run_id = result["run_id"]
    directory = root / "flying-wing-1" / "runs" / run_id
    saved = json.loads((directory / "result.json").read_bytes())

    def check(condition, field):
        require(condition, f"{data['label']} {data['arm']} failed {field} validation")

    check(result["evidence_capture"] is True and saved["evidence_capture"] is True
          and saved["runtime"] == result["runtime"], "saved evidence and runtime")
    check(saved["timing"]["basis"] == "before_evidence_staging" and saved["timing"]["elapsed_s"] is None
          and phases["basis"] == "committed_reply"
          and all(phases[key] == value for key, value in saved["timing"].items()
                  if key not in {"basis", "elapsed_s"}), "saved timing agreement")

    expected_order = ["geometry", *(["vsm"] if enabled else []), "loads", "avl", "profile"]
    events = data["events"]
    check([row["event"] for row in events] == expected_order
          and list(receipt) == [*expected_order, "result"], "client event order")
    check(all(isfinite(stamp) and stamp > 0 for stamp in receipt.values())
          and list(receipt.values()) == sorted(receipt.values()), "receipt chronology")
    for row in events:
        name = row["event"]
        check(row["provisional"] is True and row["run_id"] == run_id and row["revision"] == "b19"
              and row["received_s"] == receipt[name] and 0 < row["elapsed_s"] <= row["received_s"]
              and isclose(row["elapsed_s"], phases[f"{name}_ready_s"], abs_tol=0.001)
              and row["bindings"] == result["bindings"], f"{name} provisional receipt")
        if name in result["references"]:
            reference = result["references"][name]
            check(all(row[key] == reference[key] for key in ("status", "counts", "timing_s")),
                  f"{name} provisional payload")
    check(events[0]["geometry"] == result["geometry"], "provisional geometry payload")
    loads = next(event for event in events if event["event"] == "loads")
    saved_loads = saved["cases"][0]["loads"]
    check({key: value for key, value in loads["loads"].items() if key != "strips"} == saved_loads
          and len(loads["loads"]["strips"]) == 380
          and loads["solver_counts"] == result["solver_counts"], "provisional AVL loads")
    native_descriptor = next(curve for curve in saved["cases"][0]["curves"] if curve["curve_id"] == "native-strips")
    check(loads["loads"]["strips"] == replay.curve_rows(root / "flying-wing-1", run_id,
                                                       saved["cases"][0], native_descriptor),
          "provisional and committed native rows")

    wall_s = (datetime.fromisoformat(data["replied_utc"]) -
              datetime.fromisoformat(data["submitted_utc"])).total_seconds()
    check(isclose(wall_s, receipt["result"], abs_tol=0.02), "UTC span against monotonic reply")
    check(phases["profile_ready_s"] <= phases["precommit_elapsed_s"]
          and 0 <= phases["evidence_staging_s"] <= phases["publication_s"]
          and isclose(phases["precommit_elapsed_s"] + phases["publication_s"], phases["elapsed_s"], abs_tol=0.001)
          and phases["elapsed_s"] <= receipt["result"], "publication chronology")

    refs = result["references"]
    profile = refs["profile"]["timing_s"]
    vsm = refs["vsm"].get("timing_s")
    native_s = result["solver_counts"]["native_s"]
    check(0 < native_s < phases["loads_ready_s"] and 0 < profile["total"] < phases["work_s"]
          and isclose(sum(profile[key] for key in ("preparation", "neuralfoil_match", "assembly")),
                      profile["total"], abs_tol=0.001), "native and profile work intervals")
    if enabled:
        solver = refs["vsm"]["solver"]
        packages = {name.lower(): version for name, version in manifest["environment_packages"]}
        check(solver["source_sha256"] == VSM_SOURCE and solver["upstream_commit"] == VSM_COMMIT
              and solver["packages"]["VSM"] == "2.3.0"
              and all(packages[name.lower()] == version for name, version in solver["packages"].items()),
              "VSM source and package versions")
        check(0 < vsm["polar_preparation"] <= vsm["preparation"] < vsm["total"] <= phases["vsm_ready_s"]
              and isclose(vsm["preparation"] + vsm["sweep"], vsm["total"], abs_tol=1e-8), "VSM work intervals")
    else:
        check(vsm is None, "VSM control excluded work")
    runtime = result["runtime"]
    sample = data["resources"]
    cpu = sample["tree_cpu_s"]
    rss = sample["peak_sampled_tree_rss_bytes"]
    check(runtime["allowed_cpus"] == manifest["affinity"] and runtime["math_threads_per_worker"] == 1
          and runtime["numerical_workers"] == (2 if enabled else 1)
          and runtime["resource_sample_interval_s"] == sample["sampling_interval_s"] == 0.1
          and 0 < runtime["sampled_cpu_s"] <= cpu
          and 0 < runtime["peak_sampled_process_tree_rss_bytes"] <= rss, "runtime samples")
    check(isclose(cpu / receipt["result"], sample["mean_single_cpu_fraction"], abs_tol=1e-12)
          and 0 < sample["sampler_cpu_s"] < cpu and 0 < sample["sampled_children_cpu_s"] <= cpu
          and sample["max_live_avl_processes"] == 1
          and 0 < sample["sample_count"] <= (receipt["result"] / 0.1) + 2, "independent process-tree samples")
    for state in (data["system_before"], data["system_after"]):
        check(rss < state["total_bytes"] and 0 < state["available_bytes"] <= state["total_bytes"]
              and state["swap_used_bytes"] >= 0 and all(value >= 0 for value in state["loadavg"]), "host samples")

    identities = manifest["input_hashes"]
    expected = {f"designs/flying-wing-1/{name}": value for name, value in identities["design"].items()}
    expected.update({f"catalog/{name}": value for name, value in identities["catalog"].items()})
    expected["fw-mission.json"] = manifest["mission_sha256"]
    check(expected == saved["bindings"]["snapshot_hashes"], "snapshot matches benchmark fixture manifest")
    return dict(label=data["label"], arm=data["arm"], run_id=run_id, geometry_s=receipt["geometry"],
                vsm_status_s=receipt.get("vsm"), first_loads_s=receipt["loads"], reply_s=receipt["result"],
                avl_s=native_s, profile_s=profile["total"], vsm_s=vsm["total"] if vsm else None,
                vsm_preparation_s=vsm["preparation"] if vsm else None,
                vsm_sweep_s=vsm["sweep"] if vsm else None, avl_fraction=native_s / receipt["result"],
                outside_avl_s=receipt["result"] - native_s, tree_cpu_s=cpu, peak_rss_gib=rss / 2**30,
                saved_bytes=sum(path.stat().st_size for path in directory.rglob("*") if path.is_file()),
                validation_s=phases["validation_s"], queue_s=phases["queue_s"], snapshot_s=phases["snapshot_s"],
                bindings_s=phases["bindings_s"], cleanup_s=phases["cleanup_s"],
                staging_s=phases["evidence_staging_s"], publication_s=phases["publication_s"],
                avl_reference_s=refs["avl"]["timing_s"]["total"],
                receipt_lag_s=receipt["loads"] - phases["loads_ready_s"],
                post_profile_s=receipt["result"] - receipt["profile"],
                mean_cpus=sample["mean_single_cpu_fraction"], samples=sample["sample_count"],
                sampler_cpu_s=sample["sampler_cpu_s"],
                worker_peak_gib=runtime["peak_sampled_process_tree_rss_bytes"] / 2**30)


def aggregate(rows):
    metrics = tuple(key for key in rows[0] if key not in {"label", "arm", "run_id"})
    warm = {arm: {row["label"]: row for row in rows if row["arm"] == arm and row["label"] != "cold"}
            for arm in ("on", "off")}
    summary = {}
    for arm, block in warm.items():
        fields = {}
        for metric in metrics:
            values = [row[metric] for row in block.values() if row[metric] is not None]
            if values:
                fields[metric] = dict(median=median(values), min=min(values), max=max(values))
        summary[arm] = fields
    pairs = []
    for label, on in warm["on"].items():
        off = warm["off"][label]
        pairs.append({"label": label, **{key: on[key] - off[key] for key in metrics
                                         if on[key] is not None and off[key] is not None}})
    return summary, pairs


def audit_block(root, source, files, source_tar, baseline):
    records, samples = replay.load_samples(root / "measurements.jsonl")
    manifest = records[0]
    provenance = source_identity(source_tar, manifest, root)
    if source == REPEAT:
        printed = [f"{sample['label']} {sample['arm']} {sample['receipt_s']} {sample['result']['status']}"
                   for sample in samples]
        require((root / "benchmark.stdout").read_text().splitlines() == printed,
                "Repeat stdout does not match the committed sample trace")
        require((root / "benchmark.stderr").is_file(), "Missing benchmark diagnostics stream")
    physics = replay.verify(root, baseline, source=source, files=files)
    rows = [verify_row(root, sample, manifest) for sample in samples]
    for row, checked in zip(rows, physics["attempts"], strict=True):
        require(row["saved_bytes"] == checked["evidence_bytes"], "Inconsistent saved evidence sizes")
    startup = {row["arm"]: row["elapsed_s"] for row in records if row.get("event") == "startup"}
    require(all(isfinite(seconds) and seconds > 0 for seconds in startup.values()), "Invalid startup timing")
    last = datetime.fromisoformat(manifest["started_utc"])
    for sample in samples:
        started = datetime.fromisoformat(sample["submitted_utc"])
        finished = datetime.fromisoformat(sample["replied_utc"])
        require(last <= started < finished, "Benchmark attempts overlap or precede the manifest")
        last = finished
    warm, pairs = aggregate(rows)
    bindings = {key: manifest[key] for key in ("affinity", "math_threads", "input_hashes", "mission_sha256",
                                               "avl_sha256", "environment_packages")}
    hosts = [sample[key] for sample in samples for key in ("system_before", "system_after")]
    host_bounds = {key: dict(min=min(values), max=max(values)) for key, values in (
        ("loadavg_1m", [host["loadavg"][0] for host in hosts]),
        ("available_gib", [host["available_bytes"] / 2**30 for host in hosts]),
        ("swap_gib", [host["swap_used_bytes"] / 2**30 for host in hosts]),
    )}
    return dict(source_revision=source, provenance=provenance, bindings=bindings, startup_s=startup, rows=rows,
                warm=warm, paired_on_minus_off=pairs, host_bounds=host_bounds, physics=physics)


def audit(initial, repeat, repeat_hash, baseline):
    require(digest(initial) == INITIAL_HASH and digest(repeat) == repeat_hash, "Evidence checksum mismatch")
    frozen = json.loads(baseline.read_bytes())[0]
    with TemporaryDirectory() as directory:
        roots = {key: Path(directory) / key for key in ("initial", "repeat")}
        for key, archive in (("initial", initial), ("repeat", repeat)):
            with tarfile.open(archive) as bundle:
                bundle.extractall(roots[key], filter="data")
        block_one = audit_block(roots["initial"], INITIAL, replay.FILES,
                                roots["repeat"] / "source-initial.tar", frozen)
        block_two = audit_block(roots["repeat"], REPEAT, REPEAT_FILES,
                                roots["repeat"] / "source-repeat.tar", frozen)
    for field in ("affinity", "math_threads", "input_hashes", "mission_sha256", "avl_sha256", "environment_packages"):
        require(block_one["bindings"][field] == block_two["bindings"][field], f"Matched-block mismatch: {field}")
    for field in ("vsm_curve", "cruise_profile"):
        require(block_one["physics"][field] == block_two["physics"][field], f"Physical drift between blocks: {field}")
    return dict(schema_version=1, solver_calls=0, initial=block_one, repeat=block_two)


def render(report):
    table = ("geometry_s", "vsm_status_s", "first_loads_s", "reply_s", "avl_s", "profile_s",
             "vsm_s", "tree_cpu_s", "peak_rss_gib")
    pairs = ("reply_s", "avl_s", "outside_avl_s", "tree_cpu_s", "peak_rss_gib", "saved_bytes")
    for label in ("initial", "repeat"):
        block = report[label]
        print(f"## {label.title()} timing rows\n")
        print("| Request | VSM | Geometry, s | VSM status, s | Loads, s | Reply, s | AVL, s | Profile, s | VSM, s | CPU, s | RSS, GiB |")
        print("| --- | --- |" + " ---: |" * len(table))
        for row in block["rows"]:
            cells = ["—" if row[key] is None else f"{row[key]:.3f}" for key in table]
            print("| " + " | ".join([row["label"], row["arm"], *cells]) + " |")
        for arm, stats in block["warm"].items():
            cells = [f"{stats[key]['median']:.3f} ({stats[key]['min']:.3f}–{stats[key]['max']:.3f})"
                     if key in stats else "—" for key in table]
            print("| " + " | ".join(["Warm median (range)", arm, *cells]) + " |")
        print("\n| Warm pair | Reply Δ, s | AVL Δ, s | Outside AVL Δ, s | CPU Δ, s | RSS Δ, GiB | Saved bytes Δ |")
        print("| --- |" + " ---: |" * len(pairs))
        for row in block["paired_on_minus_off"]:
            cells = [f"{row[key]:+.3f}" for key in pairs[:-1]] + [f"{row['saved_bytes']:+,}"]
            print("| " + " | ".join([row["label"], *cells]) + " |")
        print()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    package = actions.add_parser("export")
    for name in ("source", "measurements", "archive", "initial_source", "repeat_source", "stdout", "stderr"):
        package.add_argument(name, type=Path)
    verify = actions.add_parser("verify")
    verify.add_argument("initial", type=Path)
    verify.add_argument("repeat", type=Path)
    verify.add_argument("repeat_sha256")
    verify.add_argument("baseline", type=Path)
    verify.add_argument("--markdown", action="store_true")
    args = parser.parse_args()
    if args.action == "export":
        replay.export(args.source, args.measurements, args.archive, files=REPEAT_FILES,
                      extra_members={"source-initial.tar": args.initial_source, "source-repeat.tar": args.repeat_source,
                                     "benchmark.stdout": args.stdout, "benchmark.stderr": args.stderr})
        print(digest(args.archive))
        return
    report = audit(args.initial, args.repeat, args.repeat_sha256, args.baseline)
    if args.markdown:
        render(report)
    else:
        print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
