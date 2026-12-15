"""Run and replay the frozen three-arm M5 B19 scheduling comparison."""

import argparse
from contextlib import ExitStack, contextmanager, suppress
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from time import perf_counter

from tools import fw_m4_benchmark as m4
from tools.fw_m3_benchmark_evidence import atomic, encoded


PROTOCOL = m4.STUDY / "m5/campaign-protocol.md"
COMBINED = frozenset({"powered", "roll"})
ARMS = {
    "queue-direct": ("queue", frozenset()),
    "queue-powered-roll": ("queue", COMBINED),
    "phase-powered-roll": ("phase", COMBINED),
}
PAIRS = {
    "reductions": ("queue-direct", "queue-powered-roll"),
    "scheduling": ("phase-powered-roll", "queue-powered-roll"),
}


THREE_ARM_FOLLOWUP = "cg-follow-up"
FOLLOWUP = "cg-follow-up-v2"
FOLLOWUP_PROTOCOL = m4.STUDY / "m5/cg-follow-up-v2-protocol.md"
REQUEST_POWER_CACHE = "request-single-flight-v1"
FOLLOWUP_SETTINGS = {
    "worker-alias": {"immediate_alias": False, "prioritize_cg": False},
    "immediate-alias": {"immediate_alias": True, "prioritize_cg": False},
    "immediate-alias-promoted-cg": {"immediate_alias": True, "prioritize_cg": True},
}
FOLLOWUP_PAIRS = {
    "alias-delivery": ("worker-alias", "immediate-alias"),
    "cg-priority": ("immediate-alias", "immediate-alias-promoted-cg"),
    "combined-follow-up": ("worker-alias", "immediate-alias-promoted-cg"),
}


def arm_declarations(followup=False):
    if followup:
        arms = {"phase-powered-roll": dict(mode="phase", switches=sorted(COMBINED),
                                         scheduler_options={"available_power_cache": REQUEST_POWER_CACHE})}
        arms.update({name: dict(mode="queue", switches=sorted(COMBINED),
                               scheduler_options=options | {"available_power_cache": REQUEST_POWER_CACHE})
                     for name, options in FOLLOWUP_SETTINGS.items()})
        return arms
    return {name: dict(mode=mode, switches=sorted(switches)) for name, (mode, switches) in ARMS.items()}


def comparison_pairs(manifest=None):
    experiment = manifest.get("experiment") if manifest else None
    if experiment == FOLLOWUP:
        return {"scheduler-recheck": ("phase-powered-roll", "worker-alias"), **FOLLOWUP_PAIRS}
    return FOLLOWUP_PAIRS if experiment == THREE_ARM_FOLLOWUP else PAIRS


def comparison_order(manifest=None):
    experiment = manifest.get("experiment") if manifest else None
    if experiment == FOLLOWUP:
        return schedule(arm_declarations(True))
    return schedule(FOLLOWUP_SETTINGS if experiment == THREE_ARM_FOLLOWUP else ARMS)


def scheduler_settings(arm, *, cpu_slots, memory_mib, retained):
    return dict(mode=arm["mode"], cpu_slots=cpu_slots, memory_mib=memory_mib,
                retained=retained, **arm.get("scheduler_options", {}))


def schedule(arms=ARMS):
    names = tuple(arms)
    for index, round_name in enumerate(("cold", "warm-1", "warm-2", "warm-3")):
        yield round_name, names if index % 2 == 0 else names[::-1]


def server(args):
    from tools.fw_m5_runtime import evaluate

    m4.emit("ready")
    for line in sys.stdin:
        payload = json.loads(line)
        if payload is None:
            return
        options = vars(args) | payload
        options["output"] = Path(options["output"])
        evaluate(argparse.Namespace(**options))


@contextmanager
def service(args):
    command = [sys.executable, "-m", "tools.fw_m5_benchmark", "_server",
               "--inputs", str(args.inputs), "--avl", str(args.avl), "--mission", str(args.mission),
               "--output", str(args.output), "--workers", str(args.workers),
               "--flow5-worker", str(args.flow5_worker)]
    started = perf_counter()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, start_new_session=True) as child:
        try:
            line = child.stdout.readline()
            if not line or json.loads(line)["event"] != "ready":
                raise RuntimeError("M5 service exited or returned an invalid startup reply")
            yield child, perf_counter() - started
            print("null", file=child.stdin, flush=True)
            if child.wait() != 0:
                raise RuntimeError("M5 service failed to shut down")
        except BaseException:
            if child.poll() is None:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    with suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
            raise


def binding(args):
    frozen = m4.campaign_binding(args)
    files = [*(m4.ROOT / "tools" / name for name in (
                 "fw_m5_benchmark.py", "fw_m5_runtime.py", "fw_m5_gates.py", "fw_m5_archive.py",
                 "fw_m4_results_review.py")), PROTOCOL,
             m4.ROOT / "docs/FW_ROUTINE_EXECUTION.md",
             m4.ROOT / "docs/FW_SOLVER_IMPLEMENTATION.md"]
    followup = getattr(args, "cg_follow_up", False)
    if followup:
        files.append(FOLLOWUP_PROTOCOL)
    actual_inputs = {file.relative_to(args.inputs).as_posix(): sha256(file.read_bytes()).hexdigest()
                     for file in args.inputs.rglob("*") if file.is_file()}
    if actual_inputs != frozen["fixture_sha256"]:
        raise ValueError("B19 fixture bytes changed while the campaign was running")
    frozen["source_protocol_sha256"].update({
        file.relative_to(m4.ROOT).as_posix(): sha256(file.read_bytes()).hexdigest() for file in files
    })
    manifest = dict(schema="fw-m5-comparison-v1", source=frozen,
                fixture=str(args.inputs), mission_sha256=sha256(args.mission.read_bytes()).hexdigest(),
                avl_sha256=sha256(args.avl.read_bytes()).hexdigest(),
                flow5_sha256=sha256(args.flow5_worker.read_bytes()).hexdigest(),
                cpus=sorted(os.sched_getaffinity(0)), workers=args.workers,
                memory_mib=args.memory_mib, retained=args.retained,
                arms=arm_declarations(followup))
    if followup:
        manifest["experiment"] = FOLLOWUP
    manifest["schedule"] = [[round_name, list(order)] for round_name, order in comparison_order(manifest)]
    return manifest


def sample_options(args, folder, name):
    arm = arm_declarations(getattr(args, "cg_follow_up", False))[name]
    scheduler = scheduler_settings(arm, cpu_slots=len(os.sched_getaffinity(0)),
                                   memory_mib=args.memory_mib, retained=args.retained)
    if getattr(args, "prioritize_cg", False):
        if arm["mode"] != "queue":
            raise ValueError("CG priority applies only to ready queue arms")
        scheduler["prioritize_cg"] = True
    return argparse.Namespace(**(vars(args) | dict(output=folder, label=folder.name,
                                                    switches=arm["switches"], scheduler=scheduler)))


def unused_folder(output, prefix):
    index = 0
    while (path := output / f"{prefix}-{index}").exists():
        index += 1
    return path


def sample(args, folder, name, round_name, services, stack):
    options = sample_options(args, folder, name)
    if (folder / "client.json").exists():
        return validate_sample(folder, expected=options)
    if folder.exists():
        folder.rename(unused_folder(args.output, f"interrupted-{folder.name}"))
    if name not in services:
        services[name] = stack.enter_context(service(args))
        if round_name != "cold":
            recovery = unused_folder(args.output, f"recovery-{folder.name}")
            warm = sample_options(args, recovery, name)
            m4.request(warm, *services[name])
            validate_sample(recovery, expected=warm)
    m4.request(options, *services[name])
    return validate_sample(folder, expected=options)


def compare(args):
    import fcntl

    m4.configure(args)
    if args.dry_run:
        print(encoded(binding(args)).decode())
        return
    output = args.output
    output.mkdir(parents=True, exist_ok=args.resume)
    with (output / "comparison.lock").open("ab") as lock, ExitStack() as stack:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = binding(args)
        path = output / "comparison.json"
        if path.exists():
            if m4.read_json(path) != manifest:
                raise ValueError("Frozen campaign binding differs. Use a new comparison directory.")
        else:
            atomic(path, encoded(manifest))
        services, samples = {}, {}
        for round_name, order in comparison_order(manifest):
            for name in order:
                if binding(args) != manifest:
                    raise ValueError("Campaign inputs changed while the comparison was running")
                label = f"{round_name}-{name}"
                samples[label] = sample(args, output / label, name, round_name, services, stack)
                raw = {sample_label: m4.read_json(output / sample_label / "client.json") for sample_label in samples}
                atomic(output / "samples.json", encoded(raw))
        analyze(output)


def analyze(output):
    manifest = m4.read_json(output / "comparison.json")
    samples = {}
    for round_name, order in comparison_order(manifest):
        for name in order:
            label = f"{round_name}-{name}"
            arm = manifest["arms"][name]
            expected = argparse.Namespace(label=label, switches=arm["switches"],
                                          scheduler=scheduler_settings(
                                              arm, cpu_slots=len(manifest["cpus"]),
                                              memory_mib=manifest["memory_mib"], retained=manifest["retained"]))
            samples[label] = validate_sample(output / label, expected=expected)
        for kind, (direct, candidate) in comparison_pairs(manifest).items():
            write_audit(output, round_name, kind, direct, candidate, experiment=manifest.get("experiment"))
    atomic(output / "comparison-timing.json", encoded(timing(samples, manifest)))


def write_audit(output, round_name, kind, direct, candidate, *, experiment=None):
    from tools.fw_m4_benchmark_comparison import audit
    from tools.fw_m5_gates import review, review_followup

    folders = [output / f"{round_name}-{name}" for name in (direct, candidate)]
    reports = [m4.read_result(folder) for folder in folders]
    vsm = [json.loads(m4.read_blob(folder, report["blob_index"], report["vsm"]["blob"]))
           for folder, report in zip(folders, reports, strict=True)]
    paired = audit(*reports, native_vsm=vsm)
    if experiment in (FOLLOWUP, THREE_ARM_FOLLOWUP):
        paired["review"] = review_followup(paired, reports, vsm, strict_flow=experiment == FOLLOWUP)
    else:
        paired["review"] = review(paired, reports, vsm, scheduling=kind == "scheduling")
    paired["timing_targets"] = [validate_sample(folder)["targets"] for folder in folders]
    atomic(output / f"audit-{round_name}-{kind}.json", encoded(paired))


def timing(samples, manifest=None):
    result = {}
    fields = ("receipt", "bound_geometry", "aerodynamic", "provisional_cg_stability",
              "preliminary_cg_stability", "preliminary_low_speed")
    for name in (manifest["arms"] if manifest else ARMS):
        arm = {}
        for key in fields:
            def observed(label):
                client = samples[f"{label}-{name}"]
                return client["receipt_s"] if key == "receipt" else client["first_s"].get(key)
            warm = [observed(f"warm-{index}") for index in range(1, 4)]
            arm[key] = dict(cold_s=observed("cold"), warm_s=warm,
                            warm=m4.statistics(warm) if None not in warm else None)
        result[name] = arm
    result["sample_stages"] = {key: client["stages"] for key, client in samples.items()}
    result["paired_receipt"] = {}
    for kind, (control, candidate) in comparison_pairs(manifest).items():
        baseline = result[control]["receipt"]["warm"]["median_s"]
        comparison = result[candidate]["receipt"]["warm"]["median_s"]
        result["paired_receipt"][kind] = dict(
            control=control, candidate=candidate, warm_change_pct=100 * (comparison / baseline - 1),
            round_change_s={name: samples[f"{name}-{candidate}"]["receipt_s"] -
                            samples[f"{name}-{control}"]["receipt_s"] for name, _ in comparison_order(manifest)})
    return result


def validate_sample(folder, *, expected=None):
    client = m4.read_json(folder / "client.json")
    result = m4.read_result(folder, client)
    if not result["full_routine_measured"] or any((folder / name).exists() for name in ("sessions", "blobs")):
        raise ValueError(f"Incomplete routine publication or scratch cleanup: {folder}")
    if expected is not None and (client["label"] != expected.label
                                 or result.get("scheduler") != expected.scheduler
                                 or result["switches"] != sorted(expected.switches)):
        raise ValueError(f"Sample does not match the frozen comparison arm: {folder}")
    if result.get("scheduler") is not None:
        trace_path = folder / "worker-trace.json"
        if sha256(trace_path.read_bytes()).hexdigest() != result["worker_trace_sha256"]:
            raise ValueError(f"Worker trace differs from committed result: {folder}")
        allowances = (folder / "request-allowances.json").read_bytes()
        if sha256(allowances).hexdigest() != result["request_allowances_sha256"]:
            raise ValueError(f"Request allowance differs from committed result: {folder}")
        trace = m4.read_json(trace_path)
        cleanup = [event for event in trace["events"] if event["event"] == "pool_cleanup"]
        if (trace["settings"] != result["scheduler"] or len(cleanup) != 1
                or cleanup[0]["interrupted"] or cleanup[0]["forced"]):
            raise ValueError(f"Worker pool did not cleanly close before publication: {folder}")
    with (folder / "client-events.jsonl").open(encoding="utf8") as stream:
        events = [json.loads(line) for line in stream]
    if not events or events[-1]["event"] != "result" or events[-1]["sha256"] != client["result_sha256"]:
        raise ValueError(f"Committed receipt is absent or mismatched: {folder}")
    return qualified_receipt(result, client, events)


def qualified_receipt(result, client, events):
    first = client["first_s"] | cg_timings(events, result["mission_result"]["records"])
    stages = {key: client[key] for key in ("startup_s", "provenance_s", "committed_s",
                                           "publication_s", "committed_reply_delivery_s")}
    stages.update({key: result[key] for key in ("cleanup_s", "partition_s", "verification_s", "flow5_s")})
    stages["summed_avl_native_s"] = result["counts"].get("native_s", 0)
    stages["vsm_worker_s"] = result["vsm"]["timing_s"]
    stages["avl_process_starts"] = result["counts"].get("process_starts", 0)
    return dict(client, first_s=first, stages=stages,
                targets=m4.observation_targets(first, client["receipt_s"], True))


def cg_timings(events, records):
    grid = {key for key, row in records.items() if row["phase"] == "grid"}
    cruise = {key for key, row in records.items() if row["phase"] == "cruise"}
    endpoints = {key for key in grid if ".grid-0." in key or ".grid-8." in key}
    observed = {}
    for event in events:
        kind = event["event"]
        if kind == "preliminary_cg_stability":
            grid_rows, cruise_rows = event["grid"], event["cruise"]
            if (set(grid_rows) == grid and set(cruise_rows) == cruise
                    and all(row.get("status") not in (None, "pending") for row in grid_rows.values())
                    and all(all(row.get(check) not in (None, "pending") for check in ("W6", "W12"))
                            for row in cruise_rows.values())):
                observed.setdefault(kind, event["received_s"])
        elif kind == "provisional_cg_stability":
            grid_rows = event["grid"]
            if (len(endpoints) == 2 and endpoints <= grid_rows.keys()
                    and any(row.get("W6") or row.get("W12") for row in event["cruise"].values())
                    and all(grid_rows[key].get("W2") and grid_rows[key].get("status") != "pending"
                            for key in endpoints)):
                observed.setdefault(kind, event["received_s"])
    return {key: observed.get(key) for key in ("provisional_cg_stability", "preliminary_cg_stability")}


def replay(output):
    validate_sample(output)
    result = m4.read_result(output)
    if result.get("scheduler") is not None:
        from tools.fw_m5_runtime import verify_attempts

        trace = m4.read_json(output / "worker-trace.json")
        if trace["avl_attempts"] != result["avl_attempts"]:
            raise ValueError("Worker trace and result AVL attempt records differ")
        verify_attempts(trace["avl_attempts"], result["evidence"], result["counts"])
        if result["scheduler"].get("available_power_cache"):
            from tools.fw_m5_runtime import verify_power_calls

            verify_power_calls(trace["power_events"], result["counts"])
    m4.replay(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("compare", "run", "_server"):
        subparser = commands.add_parser(name)
        for field in ("inputs", "avl", "output", "flow5-worker"):
            subparser.add_argument(f"--{field}", type=lambda value: Path(value).resolve(), required=True)
        subparser.add_argument("--mission", type=Path, default=m4.DEFAULT_MISSION)
        subparser.add_argument("--git-root", type=Path, default=m4.ROOT)
        subparser.add_argument("--cpus", default="0,1,2,3,4,5,6,7")
        subparser.add_argument("--workers", type=int, default=5)
        subparser.add_argument("--memory-mib", type=int, default=4096)
        subparser.add_argument("--fresh-workers", action="store_false", dest="retained")
        subparser.add_argument("--flow5-sha256")
        if name == "compare":
            subparser.add_argument("--resume", action="store_true")
            subparser.add_argument("--dry-run", action="store_true")
            subparser.add_argument("--cg-follow-up", action="store_true",
                                   help="Repeat phase versus queue and compare both CG improvements on powered plus roll")
        elif name == "run":
            subparser.add_argument("--arm", choices=ARMS, default="queue-direct")
            subparser.add_argument("--prioritize-cg", action="store_true")
    for name in ("analyze", "replay", "seal", "verify-archive"):
        commands.add_parser(name).add_argument("output", type=Path)
    args = parser.parse_args()
    args.flow5 = True
    if args.command == "_server":
        server(args)
    elif args.command == "compare":
        if args.cpus != "0,1,2,3,4,5,6,7" or args.workers != 5 or not args.retained:
            parser.error("Frozen comparison requires CPUs 0–7, five workers and retained request workers")
        if args.cg_follow_up and (args.memory_mib != 12288
                                 or args.flow5_sha256 not in (None, m4.FLOW5_WORKER_SHA256)):
            parser.error("CG follow-up requires the 12288 MiB request cap and the pinned flow5 worker")
        compare(args)
    elif args.command == "run":
        m4.configure(args)
        with service(args) as child:
            m4.request(sample_options(args, args.output, args.arm), *child)
        validate_sample(args.output)
    elif args.command == "analyze":
        analyze(args.output)
    elif args.command in ("seal", "verify-archive"):
        from tools.fw_m5_archive import seal

        seal(args.output, verify=args.command == "verify-archive")
    else:
        replay(args.output)


if __name__ == "__main__":
    main()
