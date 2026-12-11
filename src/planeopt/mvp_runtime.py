"""Per-evaluation CPU budget and nested performance measurements."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar, copy_context
from dataclasses import dataclass
from itertools import islice
import os
import platform
from threading import Lock
from time import perf_counter

import psutil
from threadpoolctl import threadpool_info, threadpool_limits


_RUN = ContextVar("evaluation_runtime", default=None)
_FRAME = ContextVar("evaluation_stage", default=None)
_NATIVE_BUDGET = Lock()
_NATIVE_ENV = (
    "OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
    "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS",
)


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


def active_runtime():
    return _RUN.get()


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

    def map(self, fn, values, *, worker_memory_bytes=256 * 1024**2):
        """Run independent CPU tasks, preserving input order and limiting live work."""
        memory = max(0, psutil.virtual_memory().available - 512 * 1024**2)
        workers = min(self.cpu_limit, max(1, memory // worker_memory_bytes))
        if workers == 1 or self.live_workers:
            return list(map(fn, values))
        parent = _FRAME.get()

        def run(value):
            # Tasks inherit case labels, while each branch has its own timing
            # stack. The caller's scope records overall elapsed wall time.
            token = _FRAME.set(_Span(dict(parent.labels)) if parent else None)
            with self.lock:
                self.live_workers += 1
                self.peak_workers = max(self.peak_workers, self.live_workers)
            try:
                return fn(value)
            finally:
                with self.lock:
                    self.live_workers -= 1
                _FRAME.reset(token)

        result = []
        values = iter(values)
        start = perf_counter()
        try:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                while batch := list(islice(values, workers)):
                    futures = [executor.submit(copy_context().run, run, value) for value in batch]
                    result.extend(future.result() for future in futures)
        finally:
            if parent is not None:
                parent.child_seconds += perf_counter() - start
        return result

    def report(self):
        return dict(
            setting={"mode": self.settings.mode, "cpu_limit": self.settings.cpu_limit,
                     "use_accelerators": self.settings.use_accelerators},
            effective_cpu_limit=self.cpu_limit, peak_concurrent_workers=self.peak_workers,
            native_pools=self.native_pools, child_solver_threads=1,
            accelerator_model=None, accelerated_stages=[],
            accelerator_reason=("Disabled by compute setting" if not self.settings.use_accelerators else
                                "Current evaluation backends use the CPU"),
            machine={"platform": platform.platform(), "node": platform.node()},
            wall_seconds=perf_counter() - self.wall_start,
            timing_basis=("Per-stage inclusive and exclusive task time in seconds. "
                          "Parallel task times can overlap. Use the MCP round trip for total wall time."),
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


def map_cases(fn, values):
    runtime = active_runtime()
    return runtime.map(fn, values) if runtime else list(map(fn, values))
