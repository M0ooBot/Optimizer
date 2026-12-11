"""Per-evaluation CPU budget and nested performance measurements."""

from collections import OrderedDict, defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar, copy_context
from dataclasses import dataclass
from itertools import chain, islice
from multiprocessing import get_context
import os
import platform
from pathlib import Path
from shutil import which
import subprocess
from threading import Lock
from time import perf_counter

import psutil
from threadpoolctl import threadpool_info, threadpool_limits


_RUN = ContextVar("evaluation_runtime", default=None)
_FRAME = ContextVar("evaluation_stage", default=None)
_CASE_ALLOCATION = ContextVar("evaluation_case_has_memory_allocation", default=False)
_NATIVE_BUDGET = Lock()
_NATIVE_ENV = (
    "OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
    "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS",
)
_WORKER_MEMORY_RESERVE = 1024**3


@dataclass(frozen=True)
class ComputeSettings:
    mode: str = "all"
    cpu_limit: int | None = None
    use_accelerators: bool = True

    def __post_init__(self):
        if self.mode not in {"all", "custom"}:
            raise ValueError("Compute mode must be all or custom")
        if (self.cpu_limit is not None
                and (type(self.cpu_limit) is not int or self.cpu_limit < 1)):
            raise ValueError("Compute CPU limit must be a positive integer")
        if self.mode == "all" and (self.cpu_limit is not None or not self.use_accelerators):
            raise ValueError("Use custom compute mode to set a CPU limit or disable accelerators")


def _nvidia_accelerator_models():
    command = which("nvidia-smi")
    # WSL can expose the device utility in this directory without adding it to PATH.
    wsl_command = Path("/usr/lib/wsl/lib/nvidia-smi")
    if command is None and platform.system() == "Linux" and wsl_command.is_file():
        command = str(wsl_command)
    if command is None:
        return []
    try:
        result = subprocess.run(
            [command, "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, encoding="utf-8", errors="replace", timeout=2, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [name.strip() for name in result.stdout.splitlines() if name.strip()]


def active_runtime():
    return _RUN.get()


def reserved_case_worker():
    return _CASE_ALLOCATION.get()


@dataclass
class _Span:
    labels: dict
    child_seconds: float = 0.


class EvaluationRuntime:
    def __init__(self, settings):
        self.settings = settings
        try:
            cpus = len(psutil.Process().cpu_affinity())
        except (AttributeError, NotImplementedError, psutil.Error):
            cpus = os.process_cpu_count() if hasattr(os, "process_cpu_count") else os.cpu_count()
        self.cpu_limit = min(cpus or 1, settings.cpu_limit or cpus or 1)
        self.lock = Lock()
        self.counts = defaultdict(lambda: [0, 0., 0.])
        self.cache_hits = defaultdict(int)
        self.reused = {}
        self.array_cache = OrderedDict()
        self.array_cache_bytes = 0
        self.array_cache_lock = Lock()
        self.live_workers = 0
        self.peak_workers = 1
        self.native_pools = []
        self.wall_start = perf_counter()

    @contextmanager
    def scope(self, *, limit_native=True):
        token = _RUN.set(self)
        try:
            # The limits are process-wide. Concurrent candidate requests queue
            # here instead of changing another candidate's native thread pools.
            with self._limits() if limit_native else nullcontext():
                yield self
        finally:
            _RUN.reset(token)

    @contextmanager
    def _limits(self):
        with _NATIVE_BUDGET:
            previous = {name: os.environ.get(name) for name in _NATIVE_ENV}
            try:
                os.environ.update(dict.fromkeys(_NATIVE_ENV, "1"))
                with threadpool_limits(limits=1):
                    self.native_pools = [
                        {key: entry[key] for key in ("internal_api", "num_threads", "version")}
                        for entry in threadpool_info()
                    ]
                    yield
            finally:
                for name, value in previous.items():
                    if value is None:
                        os.environ.pop(name, None)
                    else:
                        os.environ[name] = value

    @contextmanager
    def stage(self, name, labels):
        parent = _FRAME.get()
        frame = _Span({**(parent.labels if parent else {}), **labels})
        token = _FRAME.set(frame)
        start = perf_counter()
        try:
            yield
        finally:
            elapsed = perf_counter() - start
            _FRAME.reset(token)
            if parent is not None:
                parent.child_seconds += elapsed
            with self.lock:
                key = (name, tuple(sorted(frame.labels.items())))
                counter = self.counts[key]
                counter[0] += 1
                counter[1] += elapsed
                counter[2] += max(0., elapsed - frame.child_seconds)

    def hit(self, name):
        with self.lock:
            self.cache_hits[name] += 1

    def reuse(self, name, key, build):
        lookup = (name, key)
        with self.lock:
            if lookup in self.reused:
                self.cache_hits[name] += 1
                return self.reused[lookup]
        value = build()
        with self.lock:
            return self.reused.setdefault(lookup, value)

    def reuse_arrays(self, name, key, build, *, size, capacity):
        lookup = name, key
        with self.array_cache_lock:
            if lookup in self.array_cache:
                arrays, _ = self.array_cache[lookup]
                self.array_cache.move_to_end(lookup)
                self.hit(name)
                return arrays
            while self.array_cache and self.array_cache_bytes + size > capacity:
                _, (_, evicted) = self.array_cache.popitem(last=False)
                self.array_cache_bytes -= evicted
            arrays = build()
            if size <= capacity:
                self.array_cache[lookup] = arrays, size
                self.array_cache_bytes += size
            return arrays

    @staticmethod
    def available_worker_memory():
        memory = psutil.virtual_memory()
        reserve = max(_WORKER_MEMORY_RESERVE, 15 * memory.total // 100)
        return max(0, memory.available - reserve)

    def _workers(self, worker_memory_bytes):
        return min(self.cpu_limit, max(1, self.available_worker_memory() // worker_memory_bytes))

    @contextmanager
    def _case_batch(self, backend):
        spans = []
        with self.stage("case_batch", {"worker_backend": backend}):
            frame = _FRAME.get()
            try:
                yield spans, frame.labels
            finally:
                active = 0
                previous = None
                boundaries = sorted((when, delta) for began, ended in spans
                                    for when, delta in ((began, 1), (ended, -1)))
                for when, delta in boundaries:
                    if active and previous is not None:
                        frame.child_seconds += when - previous
                    active += delta
                    self.peak_workers = max(self.peak_workers, active)
                    previous = when

    def map(self, fn, values, *, worker_memory_bytes=256 * 1024**2):
        """Run independent CPU tasks, preserving input order and limiting live work."""
        workers = self._workers(worker_memory_bytes)
        if workers == 1 or self.live_workers:
            return list(map(fn, values))
        result, values = [], iter(values)
        first = list(islice(values, workers))
        if len(first) <= 1:
            return list(map(fn, first))

        def run(value):
            token = _FRAME.set(_Span(labels))
            allocation = _CASE_ALLOCATION.set(True)
            start = perf_counter()
            with self.lock:
                self.live_workers += 1
            try:
                return fn(value)
            finally:
                with self.lock:
                    spans.append((start, perf_counter()))
                    self.live_workers -= 1
                _CASE_ALLOCATION.reset(allocation)
                _FRAME.reset(token)

        with self._case_batch("threads") as (spans, labels):
            with ThreadPoolExecutor(max_workers=len(first)) as executor:
                for batch in chain((first,), iter(lambda: list(islice(values, workers)), [])):
                    futures = [executor.submit(copy_context().run, run, value) for value in batch]
                    result.extend(future.result() for future in futures)
        return result

    def map_processes(self, fn, values, *, worker_memory_bytes):
        workers = self._workers(worker_memory_bytes)
        if os.name == "nt":
            workers = min(workers, 61)
        if workers == 1 or self.live_workers:
            return list(map(fn, values))
        result, values = {}, iter(values)
        first = list(islice(values, workers))
        if len(first) <= 1:
            return list(map(fn, first))

        with self._case_batch("spawned_processes") as (spans, labels):
            with ProcessPoolExecutor(max_workers=len(first), mp_context=get_context("spawn"),
                                     initializer=_initialize_process_runtime) as pool:
                futures = {pool.submit(_process_case, fn, value, labels): index
                           for index, value in enumerate(first)}
                remaining = enumerate(values, start=len(first))
                while futures:
                    done, _ = wait(futures, return_when=FIRST_COMPLETED)
                    for future in done:
                        index = futures.pop(future)
                        value, tasks, hits, span = future.result()
                        spans.append(span)
                        for key, counters in tasks.items():
                            for counter_index, count in enumerate(counters):
                                self.counts[key][counter_index] += count
                        for key, count in hits.items():
                            self.cache_hits[key] += count
                        result[index] = value
                        for next_index, next_value in islice(remaining, 1):
                            futures[pool.submit(_process_case, fn, next_value, labels)] = next_index
        return [result[index] for index in range(len(result))]

    def report(self):
        accelerator_models = _nvidia_accelerator_models()
        return dict(
            setting={"mode": self.settings.mode, "cpu_limit": self.settings.cpu_limit,
                     "use_accelerators": self.settings.use_accelerators},
            effective_cpu_limit=self.cpu_limit, peak_concurrent_workers=self.peak_workers,
            native_pools=self.native_pools, child_solver_threads=1,
            accelerator_model=accelerator_models[0] if accelerator_models else None,
            detected_accelerator_models=accelerator_models, accelerated_stages=[],
            accelerator_reason=("Disabled by compute setting" if not self.settings.use_accelerators else
                                "Current evaluation backends use the CPU"),
            machine={"platform": platform.platform(), "node": platform.node()},
            wall_seconds=perf_counter() - self.wall_start,
            timing_basis=("Per-stage inclusive and exclusive task time in seconds. "
                          "Parallel task times can overlap. The recorded wall time ends before the "
                          "final result write. Use the MCP round trip for end-to-end wall time."),
            stages=[
                {"stage": name, "labels": dict(labels), "calls": calls,
                 "inclusive_seconds": inclusive, "exclusive_seconds": exclusive, "backend": "CPU"}
                for (name, labels), (calls, inclusive, exclusive) in self.counts.items()
            ],
            cache_hits=dict(self.cache_hits),
        )


def stage(name, **labels):
    runtime = active_runtime()
    return runtime.stage(name, labels) if runtime else nullcontext()


def map_cases(fn, values, *, worker_memory_bytes=256 * 1024**2):
    runtime = active_runtime()
    return runtime.map(fn, values, worker_memory_bytes=worker_memory_bytes) if runtime else list(map(fn, values))


_PROCESS_RUNTIME = None


def _initialize_process_runtime():
    global _PROCESS_RUNTIME
    _PROCESS_RUNTIME = EvaluationRuntime(ComputeSettings("custom", 1, False))


def _process_case(fn, value, labels):
    runtime = _PROCESS_RUNTIME
    # A pool lives for one stage of one evaluation. Reuse immutable solver
    # preparation across tasks in this process and return only each task's timings.
    runtime.counts.clear()
    runtime.cache_hits.clear()
    # The server capped the native pools in the inherited environment before
    # spawn. The local scope collects timings and keeps reuse inside this case.
    token = _FRAME.set(_Span(labels))
    allocation = _CASE_ALLOCATION.set(True)
    start = perf_counter()
    try:
        with runtime.scope(limit_native=False):
            result = fn(value)
        return result, dict(runtime.counts), dict(runtime.cache_hits), (start, perf_counter())
    finally:
        _CASE_ALLOCATION.reset(allocation)
        _FRAME.reset(token)


def map_process_cases(fn, values, *, worker_memory_bytes):
    runtime = active_runtime()
    return (runtime.map_processes(fn, values, worker_memory_bytes=worker_memory_bytes)
            if runtime else list(map(fn, values)))
