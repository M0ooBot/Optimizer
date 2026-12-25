"""Run and replay the native expanded M3 benchmark on WSL."""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import suppress
import gzip
from hashlib import sha256
from importlib import metadata
import json
import multiprocessing as mp
from multiprocessing.util import Finalize
import os
from pathlib import Path
import platform
from queue import Empty
import shutil
import signal
import subprocess
import sys
from tarfile import TarInfo, open as tar_open
from io import BytesIO
from time import perf_counter

from tools.fw_m3_benchmark_evidence import BlobWriter, atomic, encoded, pack, read_blob, scoped_wave
from tools.fw_successor_benchmark import SOURCE_AVL_SHA256, THREADS, SampleTree, system_load, utc


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/studies/fw-integration"
DEFAULT_MISSION = STUDY / "m0/plan-b19.json"
PHASES = ("static", "launch", "cruise", "fast")
THREAD_LIMITS = (*THREADS, "NUMBA_NUM_THREADS")
WORK = {}


def read_json(path):
    return json.loads(path.read_bytes())


def emit(event, **details):
    print(json.dumps({"event": event, **details}, allow_nan=False), flush=True)


def sparse(value):
    """Keep the scalars and checks needed for joins and reduction."""
    from planeopt.fw_successor_mission import observation_summary

    return observation_summary(value)


def init_worker(args, mission, events):
    from planeopt.fw_successor_direct import DirectEvaluator
    from planeopt.fw_successor_profile import PRIMARY_WINDOW, SENSITIVITY_WINDOW
    from planeopt.mvp_controls import AVL_CLAF_THICKNESS

    begin = perf_counter()
    worker = mp.current_process().name
    work_dir = args.output / "sessions" / worker
    work_dir.mkdir()
    blobs = BlobWriter(args.output / "blobs")
    captures = {}
    write_times = {}
    def save_native(number, artifacts):
        start = perf_counter()
        captures[number] = {"native": {name: blobs.put(data) for name, data in artifacts.items()}}
        write_times[number] = perf_counter()-start

    class BenchmarkEvaluator(DirectEvaluator):
        def _forces(self, *positional, **named):
            result = super()._forces(*positional, **named)
            start = perf_counter()
            number = result["state_id"]
            capture = captures[number]
            if "state" in capture:
                capture.setdefault("intermediate_states", []).append(capture["state"])
            capture["state"] = blobs.put(encoded(result))
            write_times[number] += perf_counter()-start
            return result

    evaluator = BenchmarkEvaluator.from_revision(
        args.inputs / "designs/flying-wing-1", mission["revision"],
        catalog_dir=args.inputs / "catalog", avl_command=str(args.avl), chords=args.chords,
        claf=AVL_CLAF_THICKNESS,
        profile_window=PRIMARY_WINDOW if args.polar == "primary" else SENSITIVITY_WINDOW,
        work_dir=work_dir, artifact_sink=save_native,
    )
    WORK.update(args=args, mission=mission, evaluator=evaluator, worker=worker, captures=captures,
                events=events, blobs=blobs, write_times=write_times)
    Finalize(evaluator, evaluator.close, exitpriority=10)
    events.put(dict(event="worker-prepared", worker=worker, elapsed_s=perf_counter()-begin,
                    at=perf_counter(), affinity=sorted(os.sched_getaffinity(0))))


def run_batch(scope, prior):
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
                        run_id=WORK["args"].label, observe=observe)
    # Trim payloads before IPC. The untouched case and per-state evidence are durable.
    return sparse(batch), evidence, dict(worker=worker, started=begin, finished=perf_counter(),
                                        scope=scope, reduction_s=batch["reduction_s"])


def run_sweep():
    from planeopt.fw_successor_vsm import run_vsm

    begin = perf_counter()
    run = run_vsm(WORK["evaluator"].prepared, WORK["mission"]["low_speed"]["speed_m_s"])
    finish = perf_counter()
    key = WORK["blobs"].put(encoded(run))
    WORK["events"].put(dict(event="vsm", worker=WORK["worker"], at=finish, status=run["status"],
                            counts=run["counts"], observations=run["events"], method="bare neutral VSM"))
    return dict(blob=key, worker=WORK["worker"], started=begin, finished=finish,
                status=run["status"], counts=run["counts"], timing_s=run["timing_s"],
                writes_s=perf_counter()-finish)


def selection(args, roster):
    ids = {row["id"] for row in roster}
    if args.launch8_sensitivity:
        parent, = [row["id"] for row in roster if row["primary"] and row["phase"] == "launch"
                   and row["mode"] == "level" and row["condition"]["speed_m_s"] == 8]
        return {parent, *(row["id"] for row in roster if row.get("parent") == parent)}
    selected = set(args.case or ids)
    if unknown := selected - ids:
        raise ValueError(f"Unknown case IDs: {sorted(unknown)}")
    for row in roster:
        if row["phase"] == "roll" and row["id"] in selected and row["parent"] not in selected:
            raise ValueError(f"Select roll parent explicitly: {row['parent']}")
    return selected


def flow5_candidates(records):
    """Record governing eligible M4 inputs using the predeclared mission selectors."""
    records = list(records.values())
    result = {}
    for phase, case_phase, mode, metric, sign in (
        ("cruise", "cruise", "level", "electrical_power_w", -1),
        ("climb", "launch", "steady", "climb_rate_m_s", 1),
    ):
        rows = [row for row in records if row["primary"] and row["phase"] == case_phase and row["mode"] == mode]
        eligible = []
        for row in rows:
            state = row["state"]
            if state.get("status") == "supported" and state.get(metric) is not None:
                value = state[metric]
                if phase == "climb":
                    value -= row["condition"]["climb_target_m_s"]
                eligible.append(dict(case_id=row["id"], value=value, state_id=state.get("state_id")))
        result[phase] = dict(metric="climb_margin_m_s" if phase == "climb" else metric, eligible=eligible,
                             selected=min(eligible, key=lambda row: sign*row["value"]) if eligible else None,
                             considered_cases=[row["id"] for row in rows], execution="reserved for M4")
    return result


def server(args):
    from planeopt.fw_successor_mission import build_roster, merge_mission_batches

    emit("ready")
    if sys.stdin.readline().strip() != "run":
        raise RuntimeError("Expected a benchmark request")
    started = perf_counter()
    mission = read_json(args.mission)
    roster = build_roster(mission)
    selected = selection(args, roster)
    rows = [row for row in roster if row["id"] in selected]
    emit("geometry", at=perf_counter(), installation=mission["installation"], primary=mission["primary"])
    for name in ("blobs", "sessions"):
        (args.output / name).mkdir()
    context = mp.get_context("fork")
    queue = context.Queue()
    evidence, batches, intervals, jobs, case_events = {}, [], {}, [], []
    with ProcessPoolExecutor(args.workers, mp_context=context, initializer=init_worker,
                             initargs=(args, mission, queue)) as pool:
        def drain():
            while True:
                try:
                    event = queue.get_nowait()
                except Empty:
                    return
                if event["event"] == "case":
                    case_events.append(event)
                emit(**event)

        sweep = (pool.submit(run_sweep) if mission.get("low_speed") is not None
                 and (args.with_vsm or len(selected) == len(roster)) else None)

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
            groups = scoped_wave(matching)
            futures = [pool.submit(run_batch, group, prior) for group in groups]
            for batch, paths, job in collect(futures):
                batches.append(batch)
                evidence.update(paths)
                jobs.append(job)
            intervals[name] = dict(started_s=start-started, finished_s=perf_counter()-started)

        wave("warm_expected", [row for row in rows if row["primary"] and row["phase"] in PHASES])
        wave("variations", [row for row in rows if not row["primary"] and row["phase"] in PHASES])
        wave("grid", [row for row in rows if row["phase"] == "grid"])
        wave("roll", [row for row in rows if row["phase"] == "roll"])
        vsm = next(collect([sweep])) if sweep is not None else None
        drain()
        cleanup_start = perf_counter()
    cleanup = perf_counter()-cleanup_start
    queue.close()
    queue.join_thread()
    shutil.rmtree(args.output / "sessions")
    if not batches:
        raise ValueError("No direct cases selected")
    merged = merge_mission_batches(mission, batches, require_complete=len(selected) == len(roster))
    verification_start = perf_counter()
    loose = args.output / "blobs"
    all_counts = benchmark_inventory(mission, selected, merged, evidence)
    def read_loose(key):
        data = gzip.decompress((loose / key).read_bytes())
        if sha256(data).hexdigest() != key:
            raise ValueError(f"Unpacked evidence hash differs: {key}")
        return data

    verify_evidence(merged["records"], evidence, vsm, read_loose,
                    {path.name for path in loose.iterdir()})
    verification = perf_counter()-verification_start
    partition_start = perf_counter()
    index = pack(loose, args.output)
    partition = perf_counter()-partition_start
    prune_start = perf_counter()
    shutil.rmtree(loose)
    prune = perf_counter()-prune_start
    result = dict(schema="fw-m3-expanded-benchmark-v1", scope=sorted(selected), mission=mission,
                  mission_result=merged, evidence=evidence, blob_index=index, counts=dict(all_counts),
                  flow5_candidates=flow5_candidates(merged["records"]), scope_intervals=intervals,
                  vsm=vsm, jobs=jobs, cleanup_s=cleanup+prune, partition_s=partition,
                  verification_s=verification,
                  phase_intervals={phase: dict(
                      first_started_s=min(e["started"] for e in events)-started,
                      last_finished_s=max(e["at"] for e in events)-started,
                      artifact_write_worker_s=sum(e["writes_s"] for e in events),
                  ) for phase in (*PHASES, "grid", "roll")
                      if (events := [e for e in case_events if e["phase"] == phase])},
                  server_started=started, full_routine_measured=False)
    write = perf_counter()
    ready = gzip.compress(encoded(result), compresslevel=1, mtime=0)
    atomic(args.output / "result.json.gz", ready)
    directory = os.open(args.output, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    emit("result", sha256=sha256(ready).hexdigest(), publication_s=perf_counter()-write)


def provenance(args):
    git_root = args.git_root
    marker = git_root / ".git"
    git_command = ["git", "-C", str(git_root)]
    if marker.is_file() and ":/" in marker.read_text():
        windows_root = subprocess.check_output(["wslpath", "-w", str(git_root)], text=True).strip()
        git_command = ["git.exe", "-C", windows_root]

    def git(*parts):
        return subprocess.check_output([*git_command, *parts])

    files = [*sorted((ROOT / "src/planeopt").rglob("*.py")),
             *sorted((ROOT / "tools").glob("fw_m3_benchmark*.py")),
             *sorted((STUDY / "m3").glob("*protocol*")),
             ROOT / "tools/fw_successor_benchmark.py", ROOT / "uv.lock"]
    patch = git("diff", "--binary", "HEAD")
    atomic(args.output / "tracked.patch.gz", gzip.compress(patch, compresslevel=1, mtime=0))
    source = BytesIO()
    source_hashes = {}
    with tar_open(fileobj=source, mode="w") as archive:
        for path in files:
            data = path.read_bytes()
            entry = TarInfo(path.relative_to(ROOT).as_posix())
            entry.size = len(data)
            archive.addfile(entry, BytesIO(data))
            source_hashes[entry.name] = sha256(data).hexdigest()
    atomic(args.output / "source.tar.gz", gzip.compress(source.getvalue(), compresslevel=1, mtime=0))
    return dict(schema="fw-m3-expanded-provenance-v1", command=sys.argv, utc=utc(),
                source_revision=git("rev-parse", "HEAD").decode().strip(),
                tracked_patch_sha256=sha256(patch).hexdigest(),
                source_status=git("status", "--porcelain").decode().splitlines(),
                source_sha256=source_hashes,
                inputs_sha256={str(path.relative_to(args.inputs)): sha256(path.read_bytes()).hexdigest()
                               for path in sorted(args.inputs.rglob("*")) if path.is_file()},
                mission_sha256=sha256(args.mission.read_bytes()).hexdigest(),
                avl_sha256=sha256(args.avl.read_bytes()).hexdigest(),
                affinity=sorted(os.sched_getaffinity(0)), workers=args.workers,
                threads={var: os.environ[var] for var in THREAD_LIMITS},
                dependencies=sorted((d.metadata["Name"], d.version) for d in metadata.distributions()),
                kernel=platform.release(), python=sys.version, before_load=system_load())


def run(args):
    import fcntl

    cpus = {int(cpu) for cpu in args.cpus.split(",")}
    if not 1 <= args.workers <= min(5, len(cpus)):
        raise ValueError("Use at most five workers and one per allowed logical CPU")
    os.sched_setaffinity(0, cpus)
    for var in THREAD_LIMITS:
        os.environ[var] = "1"
    if sha256(args.avl.read_bytes()).hexdigest() != SOURCE_AVL_SHA256:
        raise ValueError("The benchmark requires the frozen stock AVL 3.52 executable")
    args.output.mkdir(parents=True)
    lock_start = perf_counter()
    with (args.output / "request.lock").open("xb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock_s = perf_counter()-lock_start
        stamp = provenance(args)
        atomic(args.output / "provenance.json", encoded(stamp))
        events = []
        with SampleTree() as sample:
            start = perf_counter()
            command = [sys.executable, "-m", "tools.fw_m3_benchmark", "_server", *sys.argv[2:]]
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, start_new_session=True) as child:
                try:
                    if json.loads(child.stdout.readline())["event"] != "ready":
                        raise RuntimeError("Unexpected server startup reply")
                    startup = perf_counter()-start
                    submitted = perf_counter()
                    print("run", file=child.stdin, flush=True)
                    with (args.output / "client-events.jsonl").open("x", encoding="utf8") as log:
                        for line in child.stdout:
                            receipt = perf_counter()-submitted
                            event = dict(json.loads(line), received_s=receipt)
                            events.append(event)
                            print(json.dumps(event, allow_nan=False), file=log, flush=True)
                            print(event["event"], event.get("case_id", ""), f"{receipt:.3f}s", flush=True)
                    if child.wait() != 0 or not events or events[-1]["event"] != "result":
                        raise RuntimeError("Benchmark server failed before a complete reply")
                except BaseException:
                    with suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    raise
        resource = sample.report()
        receipt = events[-1]["received_s"]
        resource["mean_busy_logical_cpus"] = resource["tree_cpu_s"] / receipt
        atomic(args.output / "client.json", encoded(dict(
            lock_wait_s=lock_s, startup_s=startup, receipt_s=receipt, submitted_monotonic=submitted,
            resources=resource, after_load=system_load(), result_sha256=events[-1]["sha256"],
            first_case_s=next(event["received_s"] for event in events if event["event"] == "case"),
            first_aerodynamic_s=next((event["received_s"] for event in events
                                      if event["event"] == "case" and event["values"].get("lift_n") is not None),
                                     None),
        )))


def benchmark_inventory(mission, scope, report, evidence):
    from planeopt.fw_successor_mission import build_roster

    roster = [row["id"] for row in build_roster(mission)]
    selected = set(scope)
    rows = report["records"]
    omitted = [key for key in roster if key not in selected]
    if (len(selected) != len(scope) or selected - set(roster)
            or selected != set(rows) or selected != set(evidence) or report["omitted"] != omitted):
        raise ValueError("Case inventory differs from the selected mission roster")
    counts = Counter()
    for row in rows.values():
        if row["execution"] == "missing-dependency":
            raise ValueError(f"Required dependency missing for {row['id']}")
        counts.update(row["counts"])
    return counts


def verify_evidence(records, evidence, vsm, fetch, inventory):
    from planeopt.fw_successor_mission import fingerprint

    seen = set()
    for case_id, case in evidence.items():
        row = records[case_id]
        if case["case"]:
            full = json.loads(fetch(case["case"]))
            if encoded(sparse(full)) != encoded(row):
                raise ValueError(f"Archived case differs: {case_id}")
            if fingerprint(full["state"]) != row["observation_hashes"]["full"]:
                raise ValueError(f"Archived full state hash differs: {case_id}")
            seen.add(case["case"])
        elif (row["execution"] != "reused" or row.get("shared_from") not in records
                or row["observation_hashes"] != records[row["shared_from"]]["observation_hashes"]):
            raise ValueError(f"Missing full case evidence: {case_id}")
        if case["missing_native"]:
            raise ValueError(f"Missing native evidence: {case_id}")
        if len(case["attempts"]) != row["counts"].get("operating_points", 0):
            raise ValueError(f"Native attempt count differs: {case_id}")
        for state_id, capture in case["attempts"].items():
            keys = set(capture["native"].values()) | set(capture.get("intermediate_states", ()))
            state_keys = [*capture.get("intermediate_states", ())]
            if capture.get("state"):
                state_keys.append(capture["state"])
            for key in state_keys:
                state = json.loads(fetch(key))
                if (state["state_id"] != int(state_id)
                        or any(capture["native"].get(name) != digest
                               for name, digest in state["avl"]["source_sha256"].items())):
                    raise ValueError(f"Native state identity differs: {case_id}/{state_id}")
            seen.update(state_keys)
            for key in keys - seen:
                fetch(key)
            seen.update(keys)
    if vsm:
        native = json.loads(fetch(vsm["blob"]))
        if native["counts"] != vsm["counts"] or native["status"] != vsm["status"]:
            raise ValueError("VSM evidence differs")
        seen.add(vsm["blob"])
    if inventory != seen:
        raise ValueError(f"Blob inventory differs: extra={sorted(inventory-seen)}, "
                         f"unindexed={sorted(seen-inventory)}")


def replay(output):
    from planeopt.fw_successor_mission import merge_mission_batches

    compressed = (output / "result.json.gz").read_bytes()
    client = read_json(output / "client.json")
    if sha256(compressed).hexdigest() != client["result_sha256"]:
        raise ValueError("Published benchmark result hash differs")
    result = json.loads(gzip.decompress(compressed))
    index = result["blob_index"]
    reports = result["mission_result"]
    counts = benchmark_inventory(result["mission"], result["scope"], reports, result["evidence"])
    if counts != result["counts"]:
        raise ValueError("Replayed native count totals differ")
    recalculated = merge_mission_batches(result["mission"], [reports], require_complete=not reports["omitted"])
    for key in ("report", "phases", "omitted", "identity"):
        if encoded(recalculated[key]) != encoded(reports[key]):
            raise ValueError(f"Replayed mission {key} differs")
    verify_evidence(reports["records"], result["evidence"], result["vsm"],
                    lambda key: read_blob(output, index, key), set(index))
    if flow5_candidates(recalculated["records"]) != result["flow5_candidates"]:
        raise ValueError("Replayed flow5 candidate selection differs")
    emit("replayed", cases=len(reports["records"]), omitted=len(reports["omitted"]),
         blobs=len(index), counts=result["counts"], receipt_s=client["receipt_s"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "_server"):
        command = commands.add_parser(name)
        for arg in ("inputs", "avl", "output"):
            command.add_argument(f"--{arg}", required=True, type=lambda path: Path(path).resolve())
        command.add_argument("--mission", type=Path, default=DEFAULT_MISSION)
        command.add_argument("--git-root", type=Path, default=ROOT,
                             help="Original Git checkout for a frozen copy without .git metadata")
        command.add_argument("--chords", type=int, default=12)
        command.add_argument("--polar", choices=("primary", "plus9"), default="primary")
        command.add_argument("--case", action="append", help="Exact mission case ID, repeatable")
        command.add_argument("--launch8-sensitivity", action="store_true")
        command.add_argument("--with-vsm", action="store_true", help="Include VSM in a scoped control")
        command.add_argument("--cpus", default="0,1,2,3,4,5,6,7")
        command.add_argument("--workers", type=int, default=5)
        command.add_argument("--label", default="cold")
    command = commands.add_parser("replay")
    command.add_argument("output", type=Path)
    command = commands.add_parser("roster")
    command.add_argument("--mission", type=Path, default=DEFAULT_MISSION)
    args = parser.parse_args()
    if args.command in ("run", "_server"):
        if args.launch8_sensitivity and (args.case or args.polar != "plus9"):
            parser.error("--launch8-sensitivity requires --polar plus9 and no --case")
        (run if args.command == "run" else server)(args)
    elif args.command == "replay":
        replay(args.output)
    else:
        from planeopt.fw_successor_mission import build_roster

        for row in build_roster(read_json(args.mission)):
            print(row["id"])


if __name__ == "__main__":
    main()
