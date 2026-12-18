"""Run an isolated fresh-stock/private-pivot B19 numerical pair on frozen M5."""

import argparse
from contextlib import ExitStack
from copy import deepcopy
from hashlib import file_digest
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import fw_m4_benchmark as m4, fw_m5_benchmark as m5
from tools.fw_m3_benchmark_evidence import atomic, encoded
from tools.fw_m4_benchmark_comparison import audit
from tools.fw_m5_gates import review_followup


SOURCE = "8205c98985991719ced151c1ec7f6c2b8fa8a5c4"
STOCK = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
PRIVATE = "6a37d0e459ca08fc12499de0960ff08f825468007889f3ee0da0153899adfbb4"
ARMS = {"stock": STOCK, "private": PRIVATE}
SCHEDULER = dict(mode="queue", immediate_alias=True, prioritize_cg=True, cpu_slots=8, memory_mib=12288,
                 retained=True, available_power_cache="request-single-flight-v1")
PORTABLE_SCHEMA = "fw-m5-private-pivot-archive-v1"
NONPHYSICAL = {
    "executable", "executable_sha256", "state_id", "native_s", "seconds", "timing_s",
    "started_s", "completed_s", "elapsed_s", "observation_hashes", "source_observation_sha256",
    "state_sha256", "avl_observation_sha256", "mission_identity", "run_id",
    "parent_state_sha256", "wall_seconds", "timings_s", "electrical_solves",
}


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def normalized(value, extra=()):
    if isinstance(value, dict):
        return {key: normalized(child, extra) for key, child in value.items()
                if key not in NONPHYSICAL and key not in extra}
    if isinstance(value, list):
        return [normalized(child, extra) for child in value]
    return value


def attempt_artifacts(paths):
    return [{key: value for key, value in attempt["native"].items() if key != "stdout.txt"}
            for _, attempt in sorted(paths["attempts"].items(), key=lambda pair: int(pair[0]))]


def flow_artifacts(result):
    return {phase: {name: digest for name, digest in row["artifacts"].items()
                    if Path(name).suffix in {".csv", ".xml", ".dat"}}
            for phase, row in result["flow5"]["comparisons"].items()}


def compare(root):
    reports, sweeps, provenance = [], [], []
    for arm, pin in ARMS.items():
        folder = root / arm
        m5.replay(folder)
        result = m4.read_result(folder)
        stamp = m4.read_json(folder / "provenance.json")
        from tools.fw_m4_public import check_receipts

        client = m4.read_json(folder / "client.json")
        events = [json.loads(line) for line in (folder / "client-events.jsonl").read_bytes().splitlines()]
        check_receipts(result, client, events, m4.read_json(folder / "work-reservations.json"))
        solver = result["mission_result"]["identity_data"]["solver"]
        if (stamp["source_revision"] != SOURCE or stamp["avl_sha256"] != pin
                or solver["solver"]["executable_sha256"] != pin
                or solver["native_session_policy"] != "fresh per state" or solver["chordwise_panels"] != 12
                or result["scheduler"] != SCHEDULER or result["switches"] != ["powered", "roll"]
                or stamp["flow5_sha256"] != m4.FLOW5_WORKER_SHA256):
            raise ValueError(f"Wrong diagnostic controls for {arm}")
        reports.append(result)
        provenance.append(stamp)
        sweeps.append(json.loads(m4.read_blob(folder, result["blob_index"], result["vsm"]["blob"])))
    a, b = reports
    left, right = (r["mission_result"] for r in reports)
    for field in ("inputs_sha256", "mission_sha256", "source_sha256", "dependencies", "threads", "affinity", "workers"):
        if provenance[0][field] != provenance[1][field]:
            raise ValueError(f"Paired provenance field differs: {field}")
    if normalized(left["identity_data"]) != normalized(right["identity_data"]):
        raise ValueError("Mission settings other than AVL executable differ")
    if left["records"].keys() != right["records"].keys():
        raise ValueError("Paired case inventory differs")
    problems = {}
    matched = 0
    for key, row in left["records"].items():
        first, second = (r["evidence"][key] for r in reports)
        files = attempt_artifacts(first)
        errors = []
        if files != attempt_artifacts(second):
            errors.append("native inputs or numerical files")
        else:
            matched += len(files)
        if normalized(row) != normalized(right["records"][key]):
            errors.append("physical case summary")
        if first["case"] and second["case"]:
            values = [json.loads(m4.read_blob(root / arm, result["blob_index"], evidence["case"]))
                      for arm, result, evidence in zip(ARMS, reports, (first, second), strict=True)]
            if normalized(values[0]) != normalized(values[1]):
                errors.append("dense case and strip-linked numerical state")
        if errors:
            problems[key] = errors

    canonical = [deepcopy(result) for result in reports]
    canonical[1]["mission_result"]["identity_data"]["solver"] = canonical[0]["mission_result"]["identity_data"]["solver"]
    paired = audit(*canonical, native_vsm=sweeps)
    gates = review_followup(paired, reports, sweeps)
    flow = [normalized(r["flow5"], {"artifacts"}) for r in reports]
    return dict(schema="fw-m5-private-pivot-pair-v1", source=SOURCE, solver_sha256=ARMS,
                cases=len(left["records"]), matched_native_attempts=matched,
                expected_native_attempts=a["counts"]["process_starts"], case_differences=problems,
                exact_vsm=normalized(sweeps[0]) == normalized(sweeps[1]),
                exact_flow5=flow[0] == flow[1] and flow_artifacts(a) == flow_artifacts(b),
                exact_report=normalized(left["report"]) == normalized(right["report"]),
                exact_total_counts={key: value for key, value in a["counts"].items() if key != "native_s"}
                == {key: value for key, value in b["counts"].items() if key != "native_s"},
                paired_disagreements=paired["disagreements"], diagnostic_changes=gates["diagnostic_changes"],
                diagnostic_numerical_changes=gates["diagnostic_numerical_changes"],
                numerical_gates_passed=gates["qualifies"],
                results={arm: digest(root/arm/"result.json.gz") for arm in ARMS})


def run(options):
    if m4.ROOT.resolve() != options.git_root.resolve() or Path.cwd().resolve() != options.git_root.resolve():
        raise ValueError("Run the external wrapper from the frozen source directory")
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=all"], cwd=options.git_root):
        raise ValueError("Diagnostic source checkout has local changes")
    if m4.checkout_revision(options.git_root) != SOURCE:
        raise ValueError("Diagnostic run requires frozen 8205c989 source")
    for path, pin in ((options.stock, STOCK), (options.private, PRIVATE)):
        if digest(path) != pin:
            raise ValueError(f"Wrong diagnostic executable digest: {path}")
    common = vars(options) | dict(avl=options.stock, workers=5, cpus="0,1,2,3,4,5,6,7",
                                  flow5=True, flow5_sha256=m4.FLOW5_WORKER_SHA256,
                                  scheduler=SCHEDULER, switches=["powered", "roll"])
    m4.configure(argparse.Namespace(**common))
    options.output.mkdir()
    for arm in ARMS:
        args = argparse.Namespace(**(common | dict(avl=getattr(options, arm), output=options.output / arm,
                                                    label=f"private-pivot-{arm}")))
        with m5.service(args) as (service, startup):
            m4.request(args, service, startup)
    return replay(options.output, save=True)


def replay(root, *, save=False):
    outcome = compare(root)
    if save:
        atomic(root / "pair.json", encoded(outcome))
    elif outcome != m4.read_json(root / "pair.json"):
        raise ValueError("Private pivot pair differs from its recorded numerical replay")
    print(json.dumps(outcome, indent=2), flush=True)
    return passes(outcome)


def passes(outcome):
    return (not outcome["case_differences"] and outcome["exact_vsm"] and outcome["exact_flow5"]
              and outcome["exact_report"] and outcome["exact_total_counts"] and outcome["numerical_gates_passed"]
              and outcome["matched_native_attempts"] == outcome["expected_native_attempts"] == 106)


def verify_portable_pair(store, manifest):
    from tools.fw_m4_public import materialize

    if set(manifest["samples"]) != ARMS.keys():
        raise ValueError("Private pivot archive arm inventory differs")
    with TemporaryDirectory() as scratch:
        root = Path(scratch)
        original = manifest["original_pair"]
        for arm, sample in manifest["samples"].items():
            if sample["original"]["result.json.gz"] != original["results"][arm]:
                raise ValueError(f"Original private pivot result digest differs: {arm}")
            materialize(store, sample, root / arm)
        portable = compare(root)
        for key in original.keys() - {"results"}:
            if portable[key] != original[key]:
                raise ValueError(f"Portable private pivot pair changes the original numerical evidence: {key}")
        return portable


def pack(root, output, driver_source=None):
    from tools.fw_m4_public import capture, verify_redactions
    from tools.fw_m4_public_store import Store

    output.mkdir()
    (output / "chunks").mkdir()
    original = m4.read_json(root / "pair.json")
    manifest = dict(schema=PORTABLE_SCHEMA, chunks={}, objects={}, reference=None, samples={},
                    original_pair=original)
    with ExitStack() as stack:
        stage = stack.enter_context(TemporaryDirectory(prefix=".pivot-release-", dir=output.parent))
        store = Store(output, None, manifest, stack, staging=Path(stage))
        if driver_source is not None:
            manifest["diagnostic_driver_sha256"] = store.put(driver_source.read_bytes())
        for arm in ARMS:
            sample, redaction = capture(root / arm, store, sys.executable)
            store.flush()
            verify_redactions(store, sample, redaction)
            manifest["samples"][arm] = sample
        manifest["portable_pair"] = verify_portable_pair(store, manifest)
        store.commit()


def verify_archive(root):
    from tools.fw_m4_public_store import Store

    manifest = m4.read_json(root / "release.json")
    if manifest["schema"] != PORTABLE_SCHEMA or manifest["reference"] is not None:
        raise ValueError("Invalid standalone private pivot archive")
    with ExitStack() as stack:
        store = Store(root, None, manifest, stack)
        store.verify()
        if "diagnostic_driver_sha256" in manifest:
            store.fetch(manifest["diagnostic_driver_sha256"])
        observed = verify_portable_pair(store, manifest)
    if observed != manifest["portable_pair"]:
        raise ValueError("Replayed portable private pivot pair changed")
    return passes(observed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run_cli = commands.add_parser("run")
    for key in ("stock", "private", "inputs", "flow5-worker", "output", "git-root"):
        run_cli.add_argument(f"--{key}", type=lambda value: Path(value).resolve(), required=True)
    run_cli.add_argument("--mission", type=Path, default=m4.DEFAULT_MISSION)
    for name in ("replay", "pack", "verify-archive"):
        sub = commands.add_parser(name)
        sub.add_argument("root", type=Path)
        if name == "pack":
            sub.add_argument("output", type=Path)
            sub.add_argument("--driver-source", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "run":
        if not run(args):
            parser.exit(1, "Private pivot parity gate failed\n")
    elif args.command == "pack":
        pack(args.root, args.output, args.driver_source)
    else:
        passed = replay(args.root) if args.command == "replay" else verify_archive(args.root)
        if not passed:
            parser.exit(1, "Private pivot parity gate failed\n")


if __name__ == "__main__":
    main()
