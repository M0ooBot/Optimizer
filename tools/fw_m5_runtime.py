"""Managed M5 execution sharing the frozen M4 benchmark evidence format."""
from collections import Counter
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
import json
import os
import shutil
import signal
from time import perf_counter

from planeopt.fw_m5_pool import RequestPool, memory_capacity_mib
from planeopt.fw_m5_schedule import MEMORY_MIB, case_memory, run_ready_queue
from planeopt.fw_successor_direct_avl import ATTEMPT_TRACE
from planeopt.fw_successor_flow import run_flow5
from tools.fw_m3_benchmark import WORK, read_json, run_batch, run_sweep
from tools.fw_m3_benchmark_evidence import atomic, encoded


class Events:
    """A durable per-worker stream, with no IPC feeder to block teardown."""

    def __init__(self, path):
        self.path = path
        path.mkdir()
        self.offsets = {}

    def put(self, event):
        with (self.path / str(os.getpid())).open("ab") as stream:
            stream.write(encoded(event) + b"\n")

    def drain(self):
        available = []
        for file in self.path.iterdir():
            with file.open("rb") as stream:
                stream.seek(self.offsets.get(file, 0))
                while line := stream.readline():
                    if not line.endswith(b"\n"):
                        break
                    available.append(json.loads(line))
                    self.offsets[file] = stream.tell()
        return sorted(available, key=lambda event: event["at"])


def _init(args, mission, events, deadline):
    from tools.fw_m4_benchmark import init_m4_worker

    init_m4_worker(args, mission, events)
    evaluator = WORK["evaluator"]
    evaluator.cutoff = evaluator.session.cutoff = deadline
    if args.scheduler.get("available_power_cache") is not None:
        from planeopt.fw_m5_power_cache import AvailablePowerCache

        def trace(event, **value):
            events.put(dict(event=event, at=perf_counter(), worker_pid=os.getpid(),
                            work=WORK.get("current_scope"), **value))

        evaluator.available_power_cache = AvailablePowerCache(args.output / "available-power-cache", deadline, trace)
    ATTEMPT_TRACE.set(lambda value: events.put(dict(value, at=perf_counter(),
                                                   work=WORK.get("current_scope"))))


def _case(scope, prior, reduction=None):
    from tools.fw_m4_benchmark import reduced_batch

    WORK["current_scope"] = scope
    return reduced_batch(scope, prior, reduction) if reduction is not None else run_batch(scope, prior)


def _flow(phases, prior, evidence):
    from tools.fw_m4_benchmark import dense_case, read_loose

    args = WORK["args"]
    read = partial(dense_case, prior["records"], {key: value["case"] for key, value in evidence.items()},
                   partial(read_loose, args.output / "blobs"))
    return run_flow5(prior, prepared=WORK["evaluator"].prepared, worker=args.flow5_worker,
                     output=args.output / "flow5", enabled=args.flow5, read_case=read, mission=WORK["mission"],
                     phases=phases)


def verify_attempts(events, evidence, counts):
    calls = [event for event in events if event["event"] == "avl_start"]
    starts = {(event["pid"], event["start_ticks"]) for event in calls}
    ends = [(event["pid"], event["start_ticks"]) for event in events if event["event"] == "avl_reaped"]
    if (len(starts) != len(calls) or len(calls) != counts.get("process_starts", 0)
            or Counter(ends) != Counter(starts)):
        raise ValueError("Stock AVL fresh-process and cleanup accounting differs from the case inventory")
    decks = Counter((event["lattice_sha256"], event["command_sha256"]) for event in calls)
    archived = Counter((entry["native"]["airplane.avl"], entry["native"]["commands.txt"])
                       for case in evidence.values() for entry in case["attempts"].values())
    if decks != archived:
        raise ValueError("Stock AVL process trace differs from archived physical inputs")


def verify_power_calls(events, counts):
    calls = [event for event in events if event["event"] == "power_call"]
    if len(calls) != counts.get("electrical_solves", 0):
        raise ValueError("Electrical call trace disagrees with committed case counts")
    started, settled = set(), {}
    for event in sorted(events, key=lambda item: item["at"]):
        kind = event["event"]
        key = event.get("key")
        if kind == "power_call" and event["mode"] == "available":
            if key in started:
                raise ValueError("Multiple owners computed the same available-power key")
            started.add(key)
        elif kind == "power_cache_result":
            if key not in started or key in settled:
                raise ValueError("Available-power cache result has no distinct counted owner")
            settled[key] = event["outcome"], event["outcome_sha256"]
        elif kind == "power_cache_hit":
            if settled.get(key) != (event["outcome"], event["outcome_sha256"]):
                raise ValueError("An available-power cache hit differs from its counted result")
        elif kind != "power_call" or event["mode"] != "required":
            raise ValueError("Invalid electrical call trace event")
    if started != settled.keys():
        raise ValueError("Available-power owner finished without a recorded result")


def _binding(args):
    provenance = read_json(args.output / "provenance.json")
    live = {path: sha256((args.inputs / path).read_bytes()).hexdigest()
            for path in provenance["inputs_sha256"]}
    if live != provenance["inputs_sha256"]:
        raise ValueError("Request input bindings changed")
    solver_inputs = {"mission_sha256": args.mission, "avl_sha256": args.avl,
                     "flow5_sha256": args.flow5_worker}
    stamps = {key: sha256(path.read_bytes()).hexdigest() if path is not None else None
              for key, path in solver_inputs.items()}
    if any(provenance.get(key) != value for key, value in stamps.items()):
        raise ValueError("Mission or solver differs from request provenance")
    return stamps


@contextmanager
def _interruptible():
    def stop(*_):
        raise InterruptedError("Routine request cancelled")

    previous = signal.signal(signal.SIGTERM, stop)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


class Runtime:
    def __init__(self, args):
        self.args = args
        self.config = args.scheduler
        for setting in ("immediate_alias", "prioritize_cg"):
            if setting in self.config and type(self.config[setting]) is not bool:
                raise ValueError(f"{setting} must be a boolean")
        if "available_power_cache" in self.config:
            from planeopt.fw_m5_power_cache import POLICY

            if self.config["available_power_cache"] != POLICY:
                raise ValueError("Unsupported available-power cache policy")
        self.binding = _binding(args)
        self.attempts = []
        self.power_events = []
        limit = self.config.get("time_limit_s")
        if limit is not None and limit <= 0:
            raise ValueError("M5 time limit must be positive")
        self.deadline = None if limit is None else perf_counter() + limit

    def check_commit(self):
        if _binding(self.args) != self.binding:
            raise ValueError("Solver or mission bindings changed before publication")
        if self.deadline is not None and perf_counter() >= self.deadline:
            raise TimeoutError("Routine request deadline expired")

    def publish(self, path, payload):
        staging = path.with_suffix(".pending")
        try:
            atomic(staging, payload)
            self.check_commit()
            staging.replace(path)
        finally:
            staging.unlink(missing_ok=True)

    def freeze_allowances(self, rows):
        from tools.fw_m4_benchmark import reserve_wave

        # Reserve the complete direct roll roster up front. Eligibility can
        # release work later, but cannot increase the original request bound.
        by_case = reserve_wave("ready", rows, rows, None, None, self.args.switches)
        host_total, host_available = memory_capacity_mib()
        budget = min(self.config["memory_mib"], host_total)
        cannot_fit = {row["id"]: case_memory(row) for row in rows if case_memory(row) > budget}
        if MEMORY_MIB["vsm"] > budget:
            cannot_fit["vsm"] = MEMORY_MIB["vsm"]
        if self.args.flow5 and MEMORY_MIB["flow5"] > budget:
            cannot_fit["flow5"] = MEMORY_MIB["flow5"]
        if cannot_fit:
            raise ValueError(f"Required work cannot fit alone in {budget} MiB: {cannot_fit}")
        atomic(self.args.output / "request-allowances.json", encoded(dict(
            avl_points_by_case=by_case, avl_points=sum(by_case.values()), avl_automatic_retries=0,
            vsm_states=13, vsm_native_calls=104, flow5_cases=2 if self.args.flow5 else 0,
            flow5_invocations=4 if self.args.flow5 else 0, memory_mib=budget,
            cpu_slots=self.config["cpu_slots"], math_threads=1,
            host_total_mib=host_total, initial_host_available_mib=host_available,
        )))

    @contextmanager
    def pool(self, mission, rows):
        args, config = self.args, self.config
        self.freeze_allowances(rows)
        self.rows = {row["id"]: row for row in rows}
        self.events = Events(args.output / "worker-events")
        power_cache = args.output / "available-power-cache"
        if config.get("available_power_cache"):
            power_cache.mkdir()
        try:
            pool = RequestPool(dict(case=_case, sweep=run_sweep, flow=_flow), _init,
                               (args, mission, self.events, self.deadline), workers=args.workers,
                               cpu_slots=config["cpu_slots"], memory_mib=config["memory_mib"],
                               retained=config["retained"], cutoff=self.deadline, work_dir=args.output)
            try:
                with pool:
                    self.executor = pool
                    yield self
            finally:
                self.drain()
                trace = dict(events=pool.events, peak_sampled_pool_rss_bytes=pool.peak_rss_bytes,
                             peak_sampled_idle_rss_bytes=pool.peak_idle_rss_bytes, settings=config,
                             avl_attempts=self.attempts)
                if config.get("available_power_cache"):
                    trace["power_events"] = self.power_events
                atomic(args.output / "worker-trace.json", encoded(trace))
        finally:
            if config.get("available_power_cache"):
                shutil.rmtree(power_cache)

    def drain(self):
        from tools.fw_m3_benchmark import emit

        events = self.events.drain()
        for event in events:
            if event["event"] in ("avl_start", "avl_reaped"):
                self.attempts.append(event)
            elif event["event"] in ("power_call", "power_cache_result", "power_cache_hit"):
                self.power_events.append(event)
                continue
            emit(**event)
        return events

    def case(self, scope, prior, reduction=None, *, memory_mib=None):
        cost = memory_mib if memory_mib is not None else max(1, *(case_memory(self.rows[key]) for key in scope))
        return self.executor.submit(tuple(scope), "case", scope, prior, reduction, memory_mib=cost)

    def sweep(self):
        return self.executor.submit("vsm", "sweep", memory_mib=MEMORY_MIB["vsm"])

    def flow(self, phase, prior, evidence):
        return self.executor.submit(("flow5", phase), "flow", (phase,) if phase else None, prior, evidence,
                                    memory_mib=MEMORY_MIB["flow5"])

    def queue(self, mission, fetch, drain):
        from planeopt.fw_successor_reduction import build_reduction
        from tools.fw_m4_benchmark import dense_case
        from tools.fw_m3_benchmark import emit

        def submit_case(scope, prior, evidence, *, memory_mib=None):
            reduction = None
            if self.args.switches:
                read = (partial(dense_case, prior["records"],
                                {key: item["case"] for key, item in evidence.items()}, fetch) if prior else None)
                reduction = build_reduction(self.args.switches, mission, prior=prior, read_case=read)
            return self.case(scope, prior, reduction, memory_mib=memory_mib)

        return run_ready_queue(mission, submit_case=submit_case, submit_sweep=self.sweep, submit_flow=self.flow,
                               workers=self.args.workers, memory_mib=self.executor.memory_mib,
                               switches=self.args.switches, emit=emit, drain=drain, flow_enabled=self.args.flow5,
                               verify_alias=partial(verify_exact_alias, fetch=fetch),
                               immediate_alias=self.config.get("immediate_alias", True),
                               prioritize_cg=self.config.get("prioritize_cg", False),
                               earlier_cruise_parents=self.config.get("earlier_cruise_parents", False))


def verify_exact_alias(source, paths, *, fetch):
    from planeopt.fw_successor_mission import fingerprint
    from tools.fw_m3_benchmark import sparse

    if (not paths["case"] or paths["missing_native"]
            or len(paths["attempts"]) != source["counts"].get("operating_points", 0)):
        raise ValueError(f"Exact alias source has incomplete evidence: {source['id']}")
    dense = json.loads(fetch(paths["case"]))
    if (encoded(sparse(dense)) != encoded(source)
            or fingerprint(dense["state"]) != source["observation_hashes"]["full"]):
        raise ValueError(f"Exact alias source evidence differs: {source['id']}")

def evaluate(args):
    from tools.fw_m4_benchmark import evaluate as evaluate_m4

    with _interruptible():
        evaluate_m4(args, runtime=Runtime(args))
