"""Run and replay the frozen three-arm M5 B19 scheduling comparison."""

import argparse
from contextlib import ExitStack, contextmanager, suppress
from hashlib import sha256
import json
import os
import re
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
M5_FOLLOWUP = "m5-follow-up"
M5_FOLLOWUP_PROTOCOL = m4.STUDY / "m5-follow-up/campaign-protocol.md"
PROMOTED_STOCK = "promoted-stock"
NATIVE_AVL = "native-avl"
NATIVE_ATTEMPTS = 106
AVL_OUTPUTS = frozenset({"body.txt", "cpoml.dat", "stability.txt", "strips.txt", "totals.txt"})
AVL_DIAGNOSTICS = re.compile(rb"CDCL:|warning|error|converg|singular", re.IGNORECASE)
M5_FOLLOWUP_PAIRS = {
    "earlier-cruise": (PROMOTED_STOCK, "earlier-cruise"),
    "worker-lifetime": (PROMOTED_STOCK, "fresh-workers"),
}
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


def followup_arms(native_sha256=None):
    reference = arm_declarations(True)["immediate-alias-promoted-cg"]
    arms = {
        PROMOTED_STOCK: reference,
        "earlier-cruise": reference | {"scheduler_options": reference["scheduler_options"] | {
            "earlier_cruise_parents": True}},
        "fresh-workers": reference | {"retained": False},
    }
    if native_sha256 is not None:
        arms[NATIVE_AVL] = reference | {"avl_sha256": native_sha256}
    return arms


def declared_arms(args):
    if getattr(args, "m5_follow_up", False):
        return followup_arms(args.native_avl_sha256)
    return arm_declarations(getattr(args, "cg_follow_up", False))


def comparison_pairs(manifest=None):
    experiment = manifest.get("experiment") if manifest else None
    if experiment == M5_FOLLOWUP:
        native = {"native-avl": (PROMOTED_STOCK, NATIVE_AVL)} if NATIVE_AVL in manifest["arms"] else {}
        return M5_FOLLOWUP_PAIRS | native
    if experiment == FOLLOWUP:
        return {"scheduler-recheck": ("phase-powered-roll", "worker-alias"), **FOLLOWUP_PAIRS}
    return FOLLOWUP_PAIRS if experiment == THREE_ARM_FOLLOWUP else PAIRS


def comparison_order(manifest=None):
    experiment = manifest.get("experiment") if manifest else None
    if experiment == M5_FOLLOWUP:
        # JSON serialization sorts mapping keys. Arm order is part of the protocol.
        return schedule((PROMOTED_STOCK, "earlier-cruise", "fresh-workers",
                         *((NATIVE_AVL,) if NATIVE_AVL in manifest["arms"] else ())))
    if experiment == FOLLOWUP:
        return schedule(arm_declarations(True))
    return schedule(FOLLOWUP_SETTINGS if experiment == THREE_ARM_FOLLOWUP else ARMS)


def scheduler_settings(arm, *, cpu_slots, memory_mib, retained):
    return dict(mode=arm["mode"], cpu_slots=cpu_slots, memory_mib=memory_mib,
                retained=arm.get("retained", retained), **arm.get("scheduler_options", {}))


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
    new_followup = getattr(args, "m5_follow_up", False)
    if new_followup:
        files.extend((M5_FOLLOWUP_PROTOCOL, m4.ROOT / "tools/fw_m5_report.py",
                      m4.ROOT / "tools/fw_m5_priority_replay.py", m4.ROOT / "tools/fw_m5_pivot_pair.py",
                      m4.ROOT / "tools/fw_m4_public.py"))
        if args.native_avl and (sha256(args.native_avl.read_bytes()).hexdigest() != args.native_avl_sha256
                                or args.native_avl_sha256 == m4.SOURCE_AVL_SHA256):
            raise ValueError("Candidate AVL must match its declared non-stock binary pin")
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
                arms=declared_arms(args))
    if followup:
        manifest["experiment"] = FOLLOWUP
    if new_followup:
        manifest["experiment"] = M5_FOLLOWUP
        if args.native_avl:
            manifest["native_approval"] = args.native_avl_approval
    manifest["schedule"] = [[round_name, list(order)] for round_name, order in comparison_order(manifest)]
    return manifest


def sample_options(args, folder, name):
    arm = declared_arms(args)[name]
    scheduler = scheduler_settings(arm, cpu_slots=len(os.sched_getaffinity(0)),
                                   memory_mib=args.memory_mib, retained=args.retained)
    if getattr(args, "prioritize_cg", False):
        if arm["mode"] != "queue":
            raise ValueError("CG priority applies only to ready queue arms")
        scheduler["prioritize_cg"] = True
    avl = args.native_avl if name == NATIVE_AVL else args.avl
    native_pin = arm.get("avl_sha256", m4.SOURCE_AVL_SHA256) if getattr(args, "m5_follow_up", False) else None
    return argparse.Namespace(**(vars(args) | dict(output=folder, label=folder.name, avl=avl,
                                                    avl_sha256=native_pin, switches=arm["switches"],
                                                    scheduler=scheduler)))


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
        services[name] = stack.enter_context(service(options))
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
            expected = expected_sample(label, arm, manifest)
            samples[label] = validate_sample(output / label, expected=expected)
        for kind, (direct, candidate) in comparison_pairs(manifest).items():
            write_audit(output, round_name, kind, direct, candidate, experiment=manifest.get("experiment"))
    atomic(output / "comparison-timing.json", encoded(timing(samples, manifest)))


def audit_results(reports, vsm, *, experiment=None, scheduling=False):
    from tools.fw_m4_benchmark_comparison import audit
    from tools.fw_m5_gates import review, review_followup

    inputs = reports
    if experiment == M5_FOLLOWUP:
        from copy import deepcopy
        from tools.fw_m5_pivot_pair import normalized

        bindings = [report["mission_result"]["identity_data"]["solver"] for report in reports]
        if any(binding["native_session_policy"] != "fresh per state" for binding in bindings):
            raise ValueError("M5 follow-up requires a fresh AVL process at every state")
        if bindings[0] != bindings[1]:
            if normalized(bindings[0]) != normalized(bindings[1]):
                raise ValueError("Only the AVL executable may vary between native and stock arms")
            inputs = deepcopy(reports)
            inputs[1]["mission_result"]["identity_data"]["solver"] = bindings[0]
    paired = audit(*inputs, native_vsm=vsm)
    if experiment in (FOLLOWUP, THREE_ARM_FOLLOWUP, M5_FOLLOWUP):
        paired["review"] = review_followup(paired, reports, vsm,
                                          strict_flow=experiment in (FOLLOWUP, M5_FOLLOWUP))
    else:
        paired["review"] = review(paired, reports, vsm, scheduling=scheduling)
    return paired


def exact_native_pair(paired, reports, vsm, fetch_blob):
    """Check native attempts and numerical payloads before using candidate timings."""
    from tools.fw_m5_pivot_pair import attempt_artifacts, flow_artifacts, normalized

    rows = [report["mission_result"]["records"] for report in reports]
    counts = [{key: value for key, value in report["counts"].items() if key != "native_s"}
              for report in reports]
    discrepancies = {}
    attempts = [0, 0]
    for key in rows[0]:
        evidence = [report["evidence"][key] for report in reports]
        files = [attempt_artifacts(item) for item in evidence]
        errors = []
        for index, files_by_attempt in enumerate(files):
            attempts[index] += len(files_by_attempt)
        if files[0] != files[1]:
            errors.append("Native attempt inputs or numerical files")
        if any(AVL_OUTPUTS - attempt.keys() for run in files for attempt in run):
            errors.append("Required AVL numerical section missing")
        warnings = []
        for index, item in enumerate(evidence):
            run = []
            for _, attempt in sorted(item["attempts"].items(), key=lambda pair: int(pair[0])):
                digest = attempt["native"].get("stdout.txt")
                lines = ([line.strip() for line in fetch_blob(index, digest).splitlines()
                          if AVL_DIAGNOSTICS.search(line)] if digest else None)
                run.append(lines)
            warnings.append(run)
        if warnings[0] != warnings[1] or any(lines is None for run in warnings for lines in run):
            errors.append("Native warning and convergence evidence")
        if normalized(rows[0][key]) != normalized(rows[1][key]):
            errors.append("Physical case summary")
        dense = [json.loads(fetch_blob(index, item["case"])) if item["case"] else None
                 for index, item in enumerate(evidence)]
        if normalized(dense[0]) != normalized(dense[1]):
            errors.append("Dense case evidence")
        if errors:
            discrepancies[key] = errors

    checks = dict(attempt_inventory=attempts == [NATIVE_ATTEMPTS] * 2
                  == [report["counts"]["process_starts"] for report in reports],
                  case_evidence=not discrepancies,
                  exact_counts=counts[0] == counts[1],
                  exact_vsm=normalized(vsm[0]) == normalized(vsm[1]),
                  exact_flow5=(normalized(reports[0]["flow5"], {"artifacts"})
                               == normalized(reports[1]["flow5"], {"artifacts"})
                               and flow_artifacts(reports[0]) == flow_artifacts(reports[1])),
                  exact_report=(normalized(reports[0]["mission_result"]["report"])
                                == normalized(reports[1]["mission_result"]["report"])))
    review = paired["review"]
    review["exact_native_pair"] = dict(checks=checks, native_attempts=attempts, case_differences=discrepancies)
    review["disqualifiers"].extend({"reason": label} for label, passed in checks.items() if not passed)
    review["qualifies"] &= all(checks.values())


def write_audit(output, round_name, kind, direct, candidate, *, experiment=None):
    folders = [output / f"{round_name}-{name}" for name in (direct, candidate)]
    reports = [m4.read_result(folder) for folder in folders]

    def fetch(index, digest):
        return m4.read_blob(folders[index], reports[index]["blob_index"], digest)

    vsm = [json.loads(fetch(index, report["vsm"]["blob"])) for index, report in enumerate(reports)]
    paired = audit_results(reports, vsm, experiment=experiment, scheduling=kind == "scheduling")
    if experiment == M5_FOLLOWUP and kind == NATIVE_AVL:
        exact_native_pair(paired, reports, vsm, fetch)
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


def expected_sample(label, arm, manifest):
    binary = arm.get("avl_sha256", manifest["avl_sha256"]) if manifest.get("experiment") == M5_FOLLOWUP else None
    return argparse.Namespace(label=label, switches=arm["switches"], avl_sha256=binary,
                              scheduler=scheduler_settings(
                                  arm, cpu_slots=len(manifest["cpus"]),
                                  memory_mib=manifest["memory_mib"], retained=manifest["retained"]))


def validate_sample(folder, *, expected=None):
    client = m4.read_json(folder / "client.json")
    result = m4.read_result(folder, client)
    if not result["full_routine_measured"] or any((folder / name).exists() for name in ("sessions", "blobs")):
        raise ValueError(f"Incomplete routine publication or scratch cleanup: {folder}")
    if expected is not None and (client["label"] != expected.label
                                 or result.get("scheduler") != expected.scheduler
                                 or result["switches"] != sorted(expected.switches)):
        raise ValueError(f"Sample does not match the frozen comparison arm: {folder}")
    expected_binary = getattr(expected, "avl_sha256", None)
    if expected_binary:
        stamp = m4.read_json(folder / "provenance.json")
        binding = result["mission_result"]["identity_data"]["solver"]
        if (stamp.get("avl_sha256") != expected_binary
                or binding["solver"]["executable_sha256"] != expected_binary
                or binding["native_session_policy"] != "fresh per state"):
            raise ValueError(f"Sample AVL identity does not match the frozen comparison arm: {folder}")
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
            followups = subparser.add_mutually_exclusive_group()
            followups.add_argument("--m5-follow-up", action="store_true",
                                   help="Pair promoted stock with earlier cruise dispatch and fresh request workers")
            subparser.add_argument("--native-avl", type=lambda value: Path(value).resolve())
            subparser.add_argument("--native-avl-sha256")
            subparser.add_argument("--native-avl-approval", help="Recorded approval identifying isolated evidence")
            followups.add_argument("--cg-follow-up", action="store_true",
                                   help="Repeat phase versus queue and compare both CG improvements on powered plus roll")
        elif name == "run":
            subparser.add_argument("--arm", choices=(*ARMS, PROMOTED_STOCK), default="queue-direct")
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
        candidate = (args.native_avl, args.native_avl_sha256, args.native_avl_approval)
        if any(candidate) and (not all(candidate) or not args.m5_follow_up):
            parser.error("A native arm requires M5 follow-up, candidate binary, SHA-256 and recorded approval")
        if (args.cg_follow_up or args.m5_follow_up) and (args.memory_mib != 12288
                                 or args.flow5_sha256 not in (None, m4.FLOW5_WORKER_SHA256)):
            parser.error("CG follow-up requires the 12288 MiB request cap and the pinned flow5 worker")
        compare(args)
    elif args.command == "run":
        if args.arm == PROMOTED_STOCK:
            args.m5_follow_up = True
            args.native_avl_sha256 = None
        m4.configure(args)
        options = sample_options(args, args.output, args.arm)
        with service(args) as child:
            m4.request(options, *child)
        validate_sample(args.output, expected=options if args.arm == PROMOTED_STOCK else None)
    elif args.command == "analyze":
        analyze(args.output)
    elif args.command in ("seal", "verify-archive"):
        from tools.fw_m5_archive import seal

        seal(args.output, verify=args.command == "verify-archive")
    else:
        replay(args.output)


if __name__ == "__main__":
    main()
