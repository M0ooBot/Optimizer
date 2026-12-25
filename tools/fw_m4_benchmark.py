"""Run paired native M4 mission measurements and replay evidence without a solver."""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import ExitStack, contextmanager, suppress
import csv
import gzip
from functools import partial
from hashlib import sha256
from importlib import metadata
from io import BytesIO
import json
import multiprocessing as mp
import os
from pathlib import Path
import platform
from queue import Empty
import shutil
import signal
from statistics import median
import subprocess
import sys
from tarfile import TarInfo, open as tar_open
from time import perf_counter

from tools.fw_m3_benchmark import (
    DEFAULT_MISSION, PHASES, ROOT, STUDY, THREAD_LIMITS, WORK, benchmark_inventory, emit,
    init_worker, provenance as m3_provenance, read_json, run_batch, run_sweep, sparse, verify_evidence,
)
from tools.fw_m3_benchmark_evidence import atomic, encoded, pack, read_blob, scoped_wave
from tools.fw_successor_benchmark import SOURCE_AVL_SHA256, SampleTree, system_load

SWITCHES = ("variations", "roll", "grid", "powered")
LEDGER = STUDY / "m3/expanded/expanded-cold-cases.csv"
FROZEN_PROVENANCE = STUDY / "m3/expanded/requests/expanded-cold/provenance.json"
CAMPAIGN_PROTOCOL = STUDY / "m4/campaign-protocol.md"
FLOW5_WORKER_SHA256 = "81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75"


def frozen_roster(mission):
    from planeopt.fw_successor_mission import build_roster

    roster = build_roster(mission)
    with LEDGER.open(newline="", encoding="utf8") as file:
        rows = list(csv.DictReader(file))
    ids = {row["id"] for row in rows}
    gaps = {row["id"] for row in rows if row["execution"] == "declared-gap"}
    if len(roster) != 147 or len(rows) != len(ids) or ids != {row["id"] for row in roster} or len(gaps) != 16:
        raise ValueError("Mission differs from the frozen 147-case ledger or its 16 declared gaps")
    return roster


def read_loose(directory, key):
    data = gzip.decompress((directory / key).read_bytes())
    if sha256(data).hexdigest() != key:
        raise ValueError(f"Unpacked evidence hash differs: {key}")
    return data


def dense_case(records, keys, fetch, key):
    if key not in keys:
        return None
    row = records[key]
    original = key
    seen = set()
    while keys[key] is None:
        if key in seen:
            raise ValueError(f"Cyclic case reuse from {original}")
        seen.add(key)
        key = records[key]["shared_from"]
    dense = json.loads(fetch(keys[key]))
    return dense if original == key else dict(row, state=dense["state"])


def flow_check(args, mission, merged, evidence, fetch):
    from planeopt.fw_successor_flow import run_flow5
    from planeopt.fw_successor_native import prepare_native
    from planeopt.mvp_controls import AVL_CLAF_THICKNESS

    read_case = partial(dense_case, merged["records"],
                        {key: row["case"] for key, row in evidence.items()}, fetch)
    prepared = None
    if args.flow5:
        prepared = prepare_native(args.inputs / "designs/flying-wing-1", mission["revision"],
                                  catalog_dir=args.inputs / "catalog", avl_command=str(args.avl),
                                  claf=AVL_CLAF_THICKNESS)
    return run_flow5(merged, prepared=prepared, worker=args.flow5_worker,
                     output=args.output / "flow5", enabled=args.flow5, read_case=read_case, mission=mission)


def reduced_batch(scope, prior, reduction):
    from planeopt.fw_successor_mission import run_mission

    worker, evaluator = WORK["worker"], WORK["evaluator"]
    blobs, captures = WORK["blobs"], WORK["captures"]
    begin = perf_counter()
    evidence = {}
    last_number = evaluator.session.operating_points

    def observe(row):
        nonlocal last_number
        completed = perf_counter()
        number = evaluator.session.operating_points
        artifacts = {key: captures[key] for key in range(last_number + 1, number + 1) if key in captures}
        missing = [key for key in range(last_number + 1, number + 1) if key not in captures]
        native_writes = sum(WORK["write_times"][key] for key in artifacts)
        last_number = number
        write = perf_counter()
        key = blobs.put(encoded(row)) if row["execution"] != "reused" else None
        evidence[row["id"]] = dict(worker=worker, case=key, attempts=artifacts, missing_native=missing)
        state = row["state"]
        WORK["events"].put(dict(
            event="case", case_id=row["id"], phase=row["phase"], worker=worker, status=state.get("status"),
            execution=row["execution"], counts=row["counts"], at=completed,
            started=completed-row["elapsed_s"], writes_s=perf_counter()-write+native_writes,
            method="stock AVL 3.52" if row["phase"] != "static" else "installed propulsion",
            values={key: state[key] for key in ("lift_n", "elevator_deg", "thrust_n",
                                               "electrical_power_w", "climb_rate_m_s") if key in state},
        ))

    batch = run_mission(WORK["mission"], evaluator, scope=scope, prior=prior,
                        run_id=WORK["args"].label, observe=observe, reduction=reduction)
    # Trim payloads before IPC. The untouched case and per-state evidence are durable.
    return sparse(batch), evidence, dict(worker=worker, started=begin, finished=perf_counter(),
                                        scope=scope, reduction_s=batch["reduction_s"])


def init_m4_worker(args, mission, events):
    init_worker(args, mission, events)
    geometry = WORK["evaluator"].prepared.geometry
    events.put(dict(event="bound_geometry", at=perf_counter(), worker=WORK["worker"],
                    dimensions=geometry["reference_dimensions"], mass=geometry["mass"],
                    installation=geometry["installation"]))


def evaluate(args, *, runtime=None):
    from planeopt.fw_successor_mission import merge_mission_batches

    started = perf_counter()
    cpu_started = cpu_seconds()
    mission = read_json(args.mission)
    rows = frozen_roster(mission)
    selected = {row["id"] for row in rows}
    emit("geometry", at=perf_counter(), installation=mission["installation"], primary=mission["primary"])
    for name in ("blobs", "sessions"):
        (args.output / name).mkdir()
    loose = args.output / "blobs"
    fetch = partial(read_loose, loose)
    context = mp.get_context("fork")
    queue = context.Queue() if runtime is None else None
    evidence, batches, intervals, jobs, case_events = {}, [], {}, [], []
    reservations = {}
    executor = (ProcessPoolExecutor(args.workers, mp_context=context, initializer=init_m4_worker,
                                    initargs=(args, mission, queue))
                if runtime is None else runtime.pool(mission, rows))
    with executor as pool:
        def drain():
            if runtime is not None:
                case_events.extend(event for event in runtime.drain() if event["event"] == "case")
                return
            while True:
                try:
                    event = queue.get_nowait()
                except Empty:
                    return
                if event["event"] == "case":
                    case_events.append(event)
                emit(**event)


        def collect(futures):
            remaining = set(futures)
            while remaining:
                ready, remaining = wait(remaining, timeout=.2, return_when=FIRST_COMPLETED)
                drain()
                for future in ready:
                    yield future.result()

        def wave(name, matching):
            if not matching:
                return
            start = perf_counter()
            prior = None
            if batches:
                prior = dict(identity=batches[0]["identity"], identity_data=batches[0]["identity_data"],
                             records={key: row for batch in batches for key, row in batch["records"].items()})
            groups = ([list(row["id"] for row in matching)]
                      if name == "grid" and "grid" in args.switches else scoped_wave(matching))
            planned = reserve_wave(name, rows, matching, mission, prior, args.switches)
            reservations[name] = planned
            atomic(args.output / "work-reservations.json", encoded(reservations))
            if args.switches:
                from planeopt.fw_successor_reduction import build_reduction
                read_case = (partial(dense_case, prior["records"],
                                     {key: item["case"] for key, item in evidence.items()}, fetch)
                             if prior is not None else None)
                reduction = build_reduction(args.switches, mission, prior=prior, read_case=read_case)
                futures = ([pool.submit(reduced_batch, group, prior, reduction) for group in groups]
                           if runtime is None else [pool.case(group, prior, reduction) for group in groups])
            else:
                futures = ([pool.submit(run_batch, group, prior) for group in groups]
                           if runtime is None else [pool.case(group, prior) for group in groups])
            for batch, paths, job in collect(futures):
                batches.append(batch)
                evidence.update(paths)
                jobs.append(dict(job, wave=name, submitted=start, received=perf_counter()))
            intervals[name] = dict(started_s=start-started, finished_s=perf_counter()-started)

        outcome = None
        if runtime is not None and runtime.config["mode"] == "queue":
            outcome = runtime.queue(mission, fetch, drain)
            case_events.extend(outcome["local_case_events"])
            batches, evidence, jobs, vsm, flow5 = (outcome[key] for key in
                                                   ("batches", "evidence", "jobs", "vsm", "flow5"))
            final_prior = dict(identity_data=batches[0]["identity_data"],
                               records={key: row for batch in batches for key, row in batch["records"].items()})
            reservations["ready"] = reserve_wave("ready", rows, rows, mission, final_prior, args.switches)
            if "roll" in args.switches:
                roll = [row for row in rows if row["phase"] == "roll"]
                reservations["ready"].update(reserve_wave("roll", rows, roll, mission, final_prior, args.switches))
            atomic(args.output / "work-reservations.json", encoded(reservations))
            flow5_s = sum(job["completed_at"]-job["submitted_at"] for job in outcome["trace"].values()
                          if job["kind"] == "flow" and "submitted_at" in job)
        else:
            sweep = pool.submit(run_sweep) if runtime is None else pool.sweep()
            wave("warm_expected", [row for row in rows if row["primary"] and row["phase"] in PHASES])
            wave("variations", [row for row in rows if not row["primary"] and row["phase"] in PHASES])
            wave("grid", [row for row in rows if row["phase"] == "grid"])
            observed = {key: row for batch in batches for key, row in batch["records"].items()}
            emit("preliminary_cg_stability", at=perf_counter(),
                 grid={key: dict(status=row["state"]["status"], execution=row["execution"],
                                 W2=row["checks"].get("W2"))
                       for key, row in observed.items() if row["phase"] == "grid"},
                 cruise={key: {check: row["checks"].get(check, {}).get("assessment", "unresolved")
                               for check in ("W6", "W12")}
                         for key, row in observed.items() if row["phase"] == "cruise"})
            wave("roll", [row for row in rows if row["phase"] == "roll"])
            vsm, = collect([sweep])
            if runtime is not None:
                prior = merge_mission_batches(mission, batches, require_complete=True)
                flow5_start = perf_counter()
                flow5, = collect([pool.flow(None, prior, evidence)])
                flow5_s = perf_counter()-flow5_start
        drain()
        cleanup_start = perf_counter()
    if queue is not None:
        queue.close()
        queue.join_thread()
    else:
        shutil.rmtree(runtime.events.path)
    shutil.rmtree(args.output / "sessions")
    cleanup = perf_counter()-cleanup_start
    if not batches:
        raise ValueError("No direct cases selected")
    merged = merge_mission_batches(mission, batches, require_complete=True)
    all_counts = benchmark_inventory(mission, selected, merged, evidence)
    verify_limits(merged, vsm, reservations)
    if runtime is None:
        flow5_start = perf_counter()
        flow5 = flow_check(args, mission, merged, evidence, fetch)
        flow5_s = perf_counter()-flow5_start
    emit("flow5", at=perf_counter(), counts=flow5["counts"], enabled=flow5["enabled"])
    verification_start = perf_counter()
    verify_flow5(flow5, args.output, sync=True)
    verify_evidence(merged["records"], evidence, vsm, fetch,
                    {path.name for path in loose.iterdir()})
    if runtime is not None:
        from tools.fw_m5_runtime import verify_attempts, verify_power_calls

        verify_attempts(runtime.attempts, evidence, all_counts)
        if runtime.config.get("available_power_cache"):
            verify_power_calls(runtime.power_events, all_counts)
    verification = perf_counter()-verification_start
    partition_start = perf_counter()
    index = pack(loose, args.output)
    partition = perf_counter()-partition_start
    prune_start = perf_counter()
    shutil.rmtree(loose)
    prune = perf_counter()-prune_start
    result = dict(schema="fw-m4-expanded-benchmark-v1", scope=sorted(selected), mission=mission,
                  mission_result=merged, evidence=evidence, blob_index=index, counts=dict(all_counts),
                  flow5=flow5, flow5_s=flow5_s, scope_intervals=intervals, switches=sorted(args.switches),
                  vsm=vsm, jobs=jobs, reservations=reservations,
                  critical_path=critical_path(jobs, vsm, started, intervals),
                  cleanup_s=cleanup+prune, partition_s=partition,
                  verification_s=verification,
                  phase_intervals={phase: dict(
                      first_started_s=min(e["started"] for e in events)-started,
                      last_finished_s=max(e["at"] for e in events)-started,
                      artifact_write_worker_s=sum(e["writes_s"] for e in events),
                  ) for phase in (*PHASES, "grid", "roll")
                      if (events := [e for e in case_events if e["phase"] == phase])},
                  server_started=started, full_routine_measured=args.flow5)
    if runtime is not None:
        result.update(scheduler=runtime.config, dependency_trace=outcome["trace"] if outcome else {},
                      observations=outcome["observations"] if outcome else {},
                      worker_trace_sha256=sha256((args.output / "worker-trace.json").read_bytes()).hexdigest(),
                      request_allowances_sha256=sha256((args.output / "request-allowances.json").read_bytes()).hexdigest(),
                      avl_attempts=runtime.attempts)
    write = perf_counter()
    ready = gzip.compress(encoded(result), compresslevel=1, mtime=0)
    if runtime is None:
        atomic(args.output / "result.json.gz", ready)
    else:
        runtime.publish(args.output / "result.json.gz", ready)
    directory = os.open(args.output, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    published = perf_counter()
    emit("result", at=published, sha256=sha256(ready).hexdigest(), publication_s=published-write,
         server_tree_cpu_s=cpu_seconds()-cpu_started, worker_occupied_s=worker_occupancy(jobs, vsm))


def cpu_seconds():
    import resource

    usage = [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    return sum(item.ru_utime+item.ru_stime for item in usage)


def worker_occupancy(jobs, vsm):
    result = Counter()
    for job in [*jobs, vsm]:
        result[job["worker"]] += job["finished"]-job["started"]
    return dict(result)


def reserve_wave(name, rows, matching, mission, prior, switches):
    limit = {"static": 0, "roll": 9}
    plan = {row["id"]: 0 if row["dispatch_gap"] else limit.get(row["phase"], 12) for row in matching}
    if "powered" in switches:
        for row in matching:
            if row["mode"] in ("level", "full", "steady"):
                plan[row["id"]] = min(plan[row["id"]], 3)
    if name == "roll" and "roll" in switches:
        from planeopt.fw_successor_mission import _common, _travel, full_day_guard
        from planeopt.fw_successor_reduction import roll_schedule

        quantities = prior["identity_data"]["quantities"]
        contexts = [mission["primary"], *mission.get("variations", ())]
        guards = full_day_guard(contexts, prior["identity_data"]["day_stall"], prior["identity_data"]["run_id"])
        travel = _travel(mission)
        common = _common(rows, prior["records"], quantities, travel, guards)
        band = quantities.get("pitch_trim_throw", {}).get("pitch_trim_band")
        target = quantities.get("helix_angle", {}).get("wingtip_helix_min")
        _, selected = roll_schedule(rows, prior["records"], travel, band, target, common["diagnostic_roll_deg"])
        if len(selected) != 12 or not selected.keys() <= plan.keys():
            raise ValueError("Selective roll schedule differs from the frozen two-speed, 12-command allowance")
        plan = {key: allowance if key in selected else 0 for key, allowance in plan.items()}
    return plan


def critical_path(jobs, vsm, started, intervals):
    records = []
    for name, interval in intervals.items():
        wave = [job for job in jobs if job["wave"] == name]
        gate = max(wave, key=lambda job: job["received"])
        records.append(dict(wave=name, case_ids=gate["scope"], worker=gate["worker"],
                            start_s=interval["started_s"], end_s=interval["finished_s"],
                            queue_and_preparation_s=gate["started"]-gate["submitted"],
                            worker_s=gate["finished"]-gate["started"],
                            result_transfer_s=gate["received"]-gate["finished"]))
    direct_end = max(job["received"] for job in jobs)
    return dict(serial_wave_gates=records, vsm_tail_s=max(0, vsm["finished"]-direct_end),
                direct_tail_s=direct_end-started)


def verify_limits(report, vsm, reservations=None):
    with LEDGER.open(newline="", encoding="utf8") as file:
        expected_gaps = {row["id"] for row in csv.DictReader(file) if row["execution"] == "declared-gap"}
    actual_gaps = {key for key, row in report["records"].items() if row["execution"] == "declared-gap"}
    if actual_gaps != expected_gaps:
        raise ValueError("Declared mission gaps differ from the frozen ledger")
    planned = {key: cap for wave in (reservations or {}).values() for key, cap in wave.items()}
    if planned and planned.keys() != report["records"].keys():
        raise ValueError("Reservations differ from the published case roster")
    for key, row in report["records"].items():
        cap = {"static": 0, "roll": 9}.get(row["phase"], 12)
        cap = min(cap, planned.get(key, cap))
        counts = row["counts"]
        operating = counts.get("operating_points", 0)
        if operating > cap or counts.get("process_starts", 0) != operating:
            raise ValueError(f"AVL allowance or fresh-process policy differs for {key}")
    vsm_counts = vsm["counts"]
    if (vsm_counts["requested_states"] > 13 or vsm_counts["native_calls"] > 104
            or vsm_counts["refinements"] > vsm_counts["refinement_allowance"]):
        raise ValueError("VSM exceeded the frozen allowance")


def verify_flow5(flow5, output, *, sync=False, reconstruct=False):
    if flow5["counts"]["cases"] > 2 or flow5["counts"]["native_invocations"] > 4:
        raise ValueError("Flow5 exceeded the frozen dispatch allowance")
    selected = {phase: item["selected"]["case_id"] for phase, item in flow5["selection"].items()
                if flow5["enabled"] and item["selected"] is not None}
    if selected != {phase: item["case_id"] for phase, item in flow5["comparisons"].items()}:
        raise ValueError("Flow5 published comparisons differ from its policy selections")
    for phase, item in flow5["comparisons"].items():
        folder = output / "flow5" / phase
        actual = {}
        for path in folder.rglob("*"):
            if path.is_file():
                with path.open("rb") as stream:
                    actual[path.relative_to(folder).as_posix()] = sha256(stream.read()).hexdigest()
                    if sync:
                        os.fsync(stream.fileno())
        if actual != item["artifacts"]:
            raise ValueError(f"Archived flow5 input or output differs for {phase}")
        if reconstruct:
            replay_flow5_observation(folder, observation=item, worker_sha256=flow5.get("worker_sha256"))
        if sync:
            for directory in [*(child for child in folder.rglob("*") if child.is_dir()), folder, folder.parent]:
                with descriptor(directory) as fd:
                    os.fsync(fd)


def replay_flow5_observation(folder, *, observation, worker_sha256):
    from planeopt.fw_successor_flow import (
        WORKER_SHA256, ComparisonGap, bracket_range, compare, matched_incidence, read_attempt, verify_angles,
    )

    binding = observation.get("binding")
    if binding is None:
        if observation["status"] != "unresolved" or observation["counts"]["native_invocations"]:
            raise ValueError("Flow5 result lacks a binding for its native observations")
        return "pre-dispatch gap"
    if worker_sha256 != WORKER_SHA256:
        raise ValueError("Saved flow5 executable differs from the qualified worker")
    try:
        bracket = [point for point, _ in read_attempt(folder / "bracket", binding, 5)]
        verify_angles(bracket, bracket_range(binding["alpha_deg"]))
        if bracket != observation.get("bracket"):
            raise ValueError("Replayed flow5 bracket differs")
        angle = matched_incidence(bracket, binding["lift_n"])
        if angle != observation.get("requested_alpha_deg"):
            raise ValueError("Replayed flow5 incidence differs")
        (point, strips), = read_attempt(folder / "direct", binding, 1)
        verify_angles([point], (angle, angle, 1))
        if point != observation.get("direct"):
            raise ValueError("Replayed flow5 matched operating point differs")
        comparison = compare(folder / "direct", binding, point, strips)
    except ComparisonGap as error:
        comparison = dict(status="unresolved", reason=str(error))
    if any(observation.get(name) != value for name, value in comparison.items()):
        raise ValueError("Replayed flow5 result differs")
    return comparison["status"]


@contextmanager
def descriptor(directory):
    fd = os.open(directory, os.O_DIRECTORY)
    try:
        yield fd
    finally:
        os.close(fd)


def server(args):
    # Each request gets new worker processes, scratch and Python numerical state.
    emit("ready")
    for line in sys.stdin:
        request = json.loads(line)
        if request is None:
            return
        options = vars(args) | request
        options["output"] = Path(options["output"])
        evaluate(argparse.Namespace(**options))


@contextmanager
def service(args):
    command = [sys.executable, "-m", "tools.fw_m4_benchmark", "_server",
               "--inputs", str(args.inputs), "--avl", str(args.avl), "--mission", str(args.mission),
               "--output", str(args.output), "--workers", str(args.workers)]
    if args.flow5_worker:
        command += ["--flow5-worker", str(args.flow5_worker)]
    started = perf_counter()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, start_new_session=True) as child:
        try:
            if json.loads(child.stdout.readline())["event"] != "ready":
                raise RuntimeError("Unexpected M4 service startup reply")
            yield child, perf_counter()-started
            print("null", file=child.stdin, flush=True)
            if child.wait() != 0:
                raise RuntimeError("M4 service did not shut down cleanly")
        except BaseException:
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            raise


def configure(args):
    cpus = {int(value) for value in args.cpus.split(",")}
    if not 1 <= args.workers <= min(5, len(cpus)):
        raise ValueError("Use at most five workers and one per allowed logical CPU")
    os.sched_setaffinity(0, cpus)
    for name in THREAD_LIMITS:
        os.environ[name] = "1"
    if sha256(args.avl.read_bytes()).hexdigest() != SOURCE_AVL_SHA256:
        raise ValueError("The benchmark requires the frozen stock AVL 3.52 executable")
    if args.flow5 and not args.flow5_worker:
        raise ValueError("Supply --flow5-worker for native timing or --no-flow5 for a control")
    if args.flow5_worker:
        actual = sha256(args.flow5_worker.read_bytes()).hexdigest()
        if actual != (args.flow5_sha256 or FLOW5_WORKER_SHA256):
            raise ValueError("Headless flow5 worker hash differs from the declared pin")
    frozen_roster(read_json(args.mission))
    expected = read_json(FROZEN_PROVENANCE)
    if sha256(args.mission.read_bytes()).hexdigest() != expected["mission_sha256"]:
        raise ValueError("Mission declaration differs from the frozen B19 request")
    inputs = {path.relative_to(args.inputs).as_posix(): sha256(path.read_bytes()).hexdigest()
              for path in args.inputs.rglob("*") if path.is_file()}
    if inputs != expected["inputs_sha256"]:
        raise ValueError("Native input hashes differ from the frozen B19 fixture")


def publish_provenance(args):
    stamp = m3_provenance(args)
    files = [*sorted((ROOT / "tools").glob("fw_m4_bench*.py")), LEDGER,
             FROZEN_PROVENANCE, STUDY / "m4/reduction-protocol.md", CAMPAIGN_PROTOCOL, args.mission]
    if getattr(args, "scheduler", None) is not None:
        files.extend(sorted((ROOT / "tools").glob("fw_m5_*.py")))
        files.extend((STUDY / "m5/campaign-protocol.md", ROOT / "docs/FW_ROUTINE_EXECUTION.md",
                      ROOT / "docs/FW_SOLVER_IMPLEMENTATION.md", ROOT / "tools/fw_m4_results_review.py"))
        if args.scheduler.get("available_power_cache") == "request-single-flight-v1":
            files.append(STUDY / "m5/cg-follow-up-v2-protocol.md")
        elif "immediate_alias" in args.scheduler:
            files.append(STUDY / "m5/cg-follow-up-protocol.md")
        if getattr(args, "m5_follow_up", False):
            files.extend((STUDY / "m5-follow-up/campaign-protocol.md",
                          ROOT / "tools/fw_m4_public.py"))
        stamp["scheduler"] = args.scheduler
    with gzip.open(args.output / "m4-source.tar.gz", "wb", compresslevel=1) as stream:
        with tar_open(fileobj=stream, mode="w|") as archive:
            for path in files:
                data = path.read_bytes()
                name = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.name
                entry = TarInfo(name)
                entry.size = len(data)
                archive.addfile(entry, BytesIO(data))
                stamp["source_sha256"][name] = sha256(data).hexdigest()
    stamp.update(schema="fw-m4-expanded-provenance-v1", switches=sorted(args.switches),
                 flow5_runtime_sha256=linked_runtime(args.flow5_worker),
                 flow5_enabled=args.flow5, flow5_sha256=(
                     sha256(args.flow5_worker.read_bytes()).hexdigest() if args.flow5_worker else None),
                 flow5_path=str(args.flow5_worker) if args.flow5_worker else None,
                 timing_host_conformant=(os.sched_getaffinity(0) == set(range(8)) and args.workers == 5))
    atomic(args.output / "provenance.json", encoded(stamp))


def request(args, child, startup):
    import fcntl

    args.output.mkdir(parents=True)
    lock_started = perf_counter()
    with (args.output / "request.lock").open("xb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock_wait = perf_counter()-lock_started
        packaging_started = perf_counter()
        publish_provenance(args)
        provenance_s = perf_counter()-packaging_started
        events = []
        pressure = system_load()
        with RequestSampler(child.pid) as sample:
            submitted = perf_counter()
            request_options = dict(output=str(args.output), label=args.label,
                                   flow5=args.flow5, switches=sorted(args.switches),
                                   chords=12, polar="primary")
            if getattr(args, "scheduler", None) is not None:
                request_options["scheduler"] = args.scheduler
            print(json.dumps(request_options), file=child.stdin, flush=True)
            with (args.output / "client-events.jsonl").open("x", encoding="utf8") as log:
                for line in child.stdout:
                    received = perf_counter()-submitted
                    event = dict(json.loads(line), received_s=received)
                    events.append(event)
                    print(json.dumps(event, allow_nan=False), file=log, flush=True)
                    print(event["event"], event.get("case_id", ""), f"{received:.3f}s", flush=True)
                    if event["event"] == "result":
                        break
                log.flush()
                os.fsync(log.fileno())
            if not events or events[-1]["event"] != "result":
                raise RuntimeError("Benchmark service exited before a committed reply")
        resource = sample.report()
        committed = events[-1]["at"]
        receipt = events[-1]["received_s"]
        if not 0 <= committed-submitted <= receipt:
            raise ValueError("Client received a result outside the server commit interval")
        resource["server_tree_cpu_s"] = events[-1]["server_tree_cpu_s"]
        resource["tree_cpu_s"] += resource["server_tree_cpu_s"]
        resource["mean_busy_logical_cpus"] = resource["tree_cpu_s"] / receipt
        resource["worker_occupied_s"] = events[-1]["worker_occupied_s"]
        resource["mean_occupied_workers"] = sum(resource["worker_occupied_s"].values()) / receipt
        first = {}
        delays = []
        for event in events:
            event_type = event["event"]
            value = event["received_s"]
            if event_type == "case":
                first.setdefault(event["phase"], value)
                if event["phase"] == "launch" and all(event["values"].get(key) is not None
                                                    for key in ("lift_n", "elevator_deg")):
                    first.setdefault("launch_loading_control", value)
                if event["values"].get("lift_n") is not None:
                    first.setdefault("aerodynamic", value)
                    if event["status"] == "supported":
                        first.setdefault("supported_aerodynamic", value)
                delays.append(value - (event["at"]-submitted))
            first.setdefault(event_type, value)
        if "vsm" in first and "launch_loading_control" in first:
            first["preliminary_low_speed"] = max(first["vsm"], first["launch_loading_control"])
        targets = observation_targets(first, receipt, args.flow5)
        client = dict(label=args.label, lock_wait_s=lock_wait, startup_s=startup,
                      committed_s=committed-submitted, committed_reply_delivery_s=receipt-(committed-submitted),
                      targets=targets,
                      receipt_s=receipt, submitted_monotonic=submitted, provenance_s=provenance_s,
                      resources=resource, before_load=pressure, after_load=system_load(),
                      result_sha256=events[-1]["sha256"], first_s=first,
                      max_case_delivery_s=max(delays) if delays else None,
                      publication_s=events[-1]["publication_s"])
        atomic(args.output / "client.json", encoded(client))
        return client


def observation_targets(first, receipt, routine):
    values = {
        "bound_geometry": (10, first.get("bound_geometry")),
        "first_aerodynamic": (60, first.get("aerodynamic")),
        "preliminary_cg_stability": (90, first.get("preliminary_cg_stability")),
        "preliminary_low_speed": (150, first.get("preliminary_low_speed")),
        "complete_routine": (300, receipt if routine else None),
    }
    return {key: dict(target_s=limit, observed_s=value,
                      status="unmeasured" if value is None else "met" if value <= limit else "missed")
            for key, (limit, value) in values.items()}


def run(args):
    configure(args)
    with service(args) as (child, startup):
        request(args, child, startup)


def replay(output):
    from planeopt.fw_successor_mission import merge_mission_batches

    client = read_json(output / "client.json")
    result = read_result(output, client)
    mission, reports, evidence = result["mission"], result["mission_result"], result["evidence"]
    index = result["blob_index"]
    frozen_roster(mission)
    if benchmark_inventory(mission, result["scope"], reports, evidence) != result["counts"] or reports["omitted"]:
        raise ValueError("Replayed M4 roster or native count totals differ")
    recalculated = merge_mission_batches(mission, [reports])
    for key in ("report", "phases", "omitted", "identity"):
        if encoded(recalculated[key]) != encoded(reports[key]):
            raise ValueError(f"Replayed mission {key} differs")
    verify_evidence(reports["records"], evidence, result["vsm"],
                    lambda key: read_blob(output, index, key), set(index))
    from planeopt.fw_successor_flow import select_flow5

    flow5 = result["flow5"]
    if select_flow5(recalculated, mission=mission) != flow5["selection"]:
        raise ValueError("Replayed flow5 selection differs")
    verify_limits(reports, result["vsm"], result["reservations"])
    verify_flow5(flow5, output, reconstruct=True)
    emit("replayed", cases=len(evidence), blobs=len(index), counts=result["counts"],
         flow5_counts=flow5["counts"], receipt_s=client["receipt_s"])


def read_result(output, client=None):
    if client is None:
        client = read_json(output / "client.json")
    archive = (output / "result.json.gz").read_bytes()
    if sha256(archive).hexdigest() != client["result_sha256"]:
        raise ValueError("Published M4 result hash differs")
    return json.loads(gzip.decompress(archive))


def write_audit(direct, candidate, output):
    from tools.fw_m4_benchmark_comparison import audit

    reports = [read_result(folder) for folder in (direct, candidate)]
    native_vsm = [json.loads(read_blob(folder, report["blob_index"], report["vsm"]["blob"]))
                  for folder, report in zip((direct, candidate), reports)]
    result = audit(*reports, native_vsm=native_vsm)
    result["timing_targets"] = [read_json(folder / "client.json").get("targets")
                                for folder in (direct, candidate)]
    result.update(direct_path=str(direct), candidate_path=str(candidate))
    atomic(output, encoded(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "_server", "compare"):
        command = commands.add_parser(name)
        for field in ("inputs", "avl", "output"):
            command.add_argument(f"--{field}", type=Path, required=True)
        command.add_argument("--mission", type=Path, default=DEFAULT_MISSION)
        command.add_argument("--git-root", type=Path, default=ROOT)
        command.add_argument("--flow5-worker", type=Path)
        command.add_argument("--flow5-sha256")
        command.add_argument("--no-flow5", action="store_false", dest="flow5")
        command.add_argument("--cpus", default="0,1,2,3,4,5,6,7")
        command.add_argument("--workers", type=int, default=5)
        command.add_argument("--label", default="cold")
        if name == "compare":
            command.add_argument("--arm", action="append",
                                 help="Candidate switch set, comma separated, repeatable")
            command.add_argument("--flow5-control", action="store_true",
                                 help="Compare enabled flow5 against a disabled diagnostic timing control")
            command.add_argument("--resume", action="store_true")
        for switch in SWITCHES:
            command.add_argument(f"--{switch}", action="store_true")
    commands.add_parser("replay").add_argument("output", type=Path)
    audit_command = commands.add_parser("audit")
    for name in ("direct", "candidate", "output"):
        audit_command.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.command == "replay":
        replay(args.output)
        return
    if args.command == "audit":
        write_audit(args.direct, args.candidate, args.output)
        return
    for field in ("inputs", "avl", "output", "mission", "git_root", "flow5_worker"):
        value = getattr(args, field)
        if value is not None:
            setattr(args, field, value.resolve())
    args.switches = frozenset(switch for switch in SWITCHES if getattr(args, switch))
    {"run": run, "_server": server, "compare": compare}[args.command](args)


class RequestSampler(SampleTree):
    """Sample only the selected service when other paired services are idle."""

    def __init__(self, server_pid):
        import psutil

        super().__init__()
        self.client = self.root
        self.root = psutil.Process(server_pid)
        self.start_cpu = self.root.cpu_times()

    def report(self):
        report = super().report()
        # Live server and its reaped descendants are accounted by the server itself.
        report["tree_cpu_s"] = 0
        report["peak_sampled_service_tree_rss_bytes"] = report.pop("peak_sampled_tree_rss_bytes")
        report["client_rss_at_reply_bytes"] = self.client.memory_info().rss
        return report


def candidate_arms(args):
    if args.flow5_control:
        if args.arm or args.switches or not args.flow5:
            raise ValueError("The flow5 timing control requires direct arms and an enabled native worker")
        return {"disabled": (frozenset(), False), "flow5": (frozenset(), True)}
    candidates = [frozenset(value.split(",")) for value in args.arm] if args.arm else [args.switches]
    if any(not arm or arm-set(SWITCHES) for arm in candidates) or len(set(candidates)) != len(candidates):
        raise ValueError("Supply unique candidate switch sets with --arm or the experiment flags")
    return {"disabled": (frozenset(), args.flow5),
            **{"+".join(sorted(arm)): (arm, args.flow5) for arm in candidates}}


def schedule(arms):
    candidates = tuple(key for key in arms if key != "disabled")
    yield "cold", tuple(arms)
    for index in range(1, 4):
        order = ("disabled", *candidates) if index % 2 else (*candidates, "disabled")
        yield f"warm-{index}", order


def statistics(values):
    return dict(median_s=median(values), min_s=min(values), max_s=max(values))


def checkout_revision(root):
    marker = root / ".git"
    command = ["git", "-C", str(root)]
    if marker.is_file() and ":/" in marker.read_text():
        windows = subprocess.check_output(["wslpath", "-w", str(root)], text=True).strip()
        command = ["git.exe", "-C", windows]
    return subprocess.check_output([*command, "rev-parse", "HEAD"], text=True).strip()


def linked_runtime(worker):
    if worker is None:
        return {}
    output = subprocess.check_output(["ldd", str(worker)], text=True)
    if "not found" in output:
        raise ValueError("Flow5 worker has unresolved runtime libraries")
    paths = [Path(token) for line in output.splitlines() for token in line.split()
             if token.startswith("/") and Path(token).is_file()]
    return {str(path): sha256(path.read_bytes()).hexdigest() for path in sorted(set(paths))}


def campaign_binding(args):
    paths = [
        *sorted((ROOT / "src/planeopt").rglob("*.py")),
        *sorted((ROOT / "tools").glob("fw_m4_bench*.py")),
        ROOT / "tools/fw_m3_benchmark.py", ROOT / "tools/fw_m3_benchmark_evidence.py",
        ROOT / "tools/fw_successor_benchmark.py", ROOT / "uv.lock", ROOT / "pyproject.toml",
        CAMPAIGN_PROTOCOL, STUDY / "m4/reduction-protocol.md",
        STUDY / "m3/mission-protocol.md", LEDGER, FROZEN_PROVENANCE,
    ]
    dependencies = sorted((dist.metadata["Name"], dist.version, sha256(
        (dist.read_text("RECORD") or "").encode()).hexdigest()) for dist in metadata.distributions())
    # Use JSON-native values so a committed manifest compares identically on resume.
    return dict(source_revision=checkout_revision(args.git_root),
                flow5_runtime_sha256=linked_runtime(args.flow5_worker),
                environment={name: os.environ.get(name) for name in ("LD_LIBRARY_PATH", "WSL_DISTRO_NAME")},
                host=platform.node(), memory_total_bytes=system_load()["total_bytes"],
                source_protocol_sha256={path.relative_to(ROOT).as_posix(): sha256(path.read_bytes()).hexdigest()
                                       for path in paths},
                dependency_records=[list(item) for item in dependencies],
                fixture_sha256=read_json(FROZEN_PROVENANCE)["inputs_sha256"],
                executable_sha256=sha256(Path(sys.executable).read_bytes()).hexdigest(),
                python=sys.version, kernel=platform.release(), dependency_paths=list(sys.path),
                threads={name: os.environ[name] for name in THREAD_LIMITS})


def compare(args):
    import fcntl

    configure(args)
    arms = candidate_arms(args)
    output = args.output
    output.mkdir(parents=True, exist_ok=args.resume)
    with (output / "comparison.lock").open("ab") as lock, ExitStack() as stack:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = dict(schema="fw-m4-native-comparison-v2", binding=campaign_binding(args), arms={
            key: dict(switches=sorted(switches), flow5=flow5) for key, (switches, flow5) in arms.items()},
            schedule=[[key, list(order)] for key, order in schedule(arms)],
            workers=args.workers, cpus=args.cpus, mission_sha256=sha256(args.mission.read_bytes()).hexdigest(),
            avl_sha256=sha256(args.avl.read_bytes()).hexdigest(),
            flow5_sha256=sha256(args.flow5_worker.read_bytes()).hexdigest() if args.flow5_worker else None)
        manifest_path = output / "comparison.json"
        if manifest_path.exists():
            if read_json(manifest_path) != manifest:
                raise ValueError("Resume options, source, fixture, protocol or dependencies differ from the frozen comparison")
        else:
            atomic(manifest_path, encoded(manifest))
        services = {}
        samples = {}
        for round_name, order in schedule(arms):
            for name in order:
                switches, flow5 = arms[name]
                label = f"{round_name}-{name}"
                folder = output / label
                sample_args = argparse.Namespace(**(vars(args) | dict(
                    output=folder, label=label, switches=switches, flow5=flow5)))
                if (folder / "client.json").is_file():
                    client = read_json(folder / "client.json")
                    if sha256((folder / "result.json.gz").read_bytes()).hexdigest() != client["result_sha256"]:
                        raise ValueError(f"Committed sample hash differs for {label}")
                else:
                    if campaign_binding(args) != manifest["binding"]:
                        raise ValueError("Campaign inputs changed since the comparison was frozen")
                    if folder.exists():
                        abandoned = output / f"interrupted-{label}-{len(list(output.glob(f'interrupted-{label}-*')))}"
                        folder.rename(abandoned)
                    if name not in services:
                        services[name] = stack.enter_context(service(args))
                        if round_name != "cold":
                            # Reestablish a warmed service after an interruption. This
                            # recovery request is separate from all comparison samples.
                            warm_root = output / f"recovery-{label}-{len(list(output.glob(f'recovery-{label}-*')))}"
                            warm_args = argparse.Namespace(**(vars(sample_args) | dict(
                                output=warm_root, label=warm_root.name)))
                            request(warm_args, *services[name])
                    client = request(sample_args, *services[name])
                samples[label] = client
                atomic(output / "samples.json", encoded(samples))
        if campaign_binding(args) != manifest["binding"]:
            raise ValueError("Campaign inputs changed since the comparison was frozen")
        timing = {name: dict(cold_s=samples[f"cold-{name}"]["receipt_s"],
                            warm=statistics([samples[f"warm-{n}-{name}"]["receipt_s"] for n in range(1, 4)]))
                  for name in arms}
        baseline = timing["disabled"]["warm"]["median_s"]
        for name, arm in timing.items():
            arm["change_from_disabled_pct"] = 100*(arm["warm"]["median_s"]/baseline-1)
            arm["misses_300_s"] = arm["warm"]["median_s"] > 300
        atomic(output / "comparison-timing.json", encoded(timing))
        for round_name, order in schedule(arms):
            for name in order:
                if name != "disabled":
                    write_audit(output / f"{round_name}-disabled", output / f"{round_name}-{name}",
                                output / f"audit-{round_name}-{name}.json")


if __name__ == "__main__":
    main()
