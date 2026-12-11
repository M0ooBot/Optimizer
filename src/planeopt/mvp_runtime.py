"""Per-evaluation CPU budget and nested performance measurements."""

from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, ThreadPoolExecutor, wait
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar, copy_context
from dataclasses import dataclass
from functools import partial
from heapq import heappop, heappush
from itertools import chain, count, islice
from multiprocessing import get_context
import os
import pickle
import platform
from pathlib import Path
from shutil import which
import subprocess
from threading import Condition, Lock, Thread
from time import perf_counter
from traceback import format_exception
from uuid import uuid4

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
# An idle spawned worker keeps its interpreter, imported solvers and caches.
# The compact fixture's case workers peaked at 198 MiB.
_IDLE_WORKER_BYTES = 256 * 1024**2
# Process batch priorities. Lower values start first. Background work, such
# as diagnostics no check depends on, takes CPU slots that critical work leaves.
FOREGROUND = 0
BACKGROUND = 1
# Marks a process batch whose tasks take no shared worker state.
_UNSHARED = object()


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
        self.live_workers = 0
        self.peak_workers = 1
        self.native_pools = []
        self.wall_start = perf_counter()
        self._scheduler = None
        self._threads = []

    @contextmanager
    def scope(self, *, limit_native=True):
        token = _RUN.set(self)
        try:
            # The limits are process-wide. Concurrent candidate requests queue
            # here instead of changing another candidate's native thread pools.
            with self._limits() if limit_native else nullcontext():
                try:
                    yield self
                finally:
                    self._shutdown()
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
            with self.lock:
                # Stage threads can close children of one parent at the same time.
                if parent is not None:
                    parent.child_seconds += elapsed
                key = (name, tuple(sorted(frame.labels.items())))
                counter = self.counts[key]
                counter[0] += 1
                counter[1] += elapsed
                counter[2] += max(0., elapsed - frame.child_seconds)

    def hit(self, name):
        with self.lock:
            self.cache_hits[name] += 1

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
                # OpenMP thread counts belong to the calling thread. The scope
                # capped the evaluation thread, so cap each worker thread too.
                with threadpool_limits(limits=1, user_api="openmp"):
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

    def map_processes(self, fn, values, *, worker_memory_bytes, shared=_UNSHARED, order=None,
                      priority=FOREGROUND):
        """Run independent tasks in the evaluation's spawned workers, preserving input order.

        With `shared`, each task runs as `fn(shared, value)` and each worker
        unpickles `shared` once per batch. `order` lists the input indices in
        start order, and `priority` places the batch among concurrent batches.
        Results return in input order. A task that raises cancels every task
        after it in input order that has not started, while the tasks before it
        still run. The raised failure is therefore the earliest in input order,
        as when the tasks run one at a time.
        """
        call = fn if shared is _UNSHARED else partial(fn, shared)
        values = list(values)
        order = list(range(len(values))) if order is None else list(order)
        if sorted(order) != list(range(len(values))):
            raise ValueError("The submission order must list every task index once")
        if self.cpu_limit == 1 or self.live_workers or _CASE_ALLOCATION.get():
            return list(map(call, values))
        if not values:
            return []
        rank = {index: position for position, index in enumerate(order)}
        # Shared state travels with each task, pickled once here. Worker start
        # arguments would block this thread while each new worker imports.
        state = (None if shared is _UNSHARED else
                 _SharedState(uuid4().hex, pickle.dumps(shared, pickle.HIGHEST_PROTOCOL)))
        scheduler = self._process_scheduler()
        result, failures = {}, {}
        with self._case_batch("spawned_processes") as (spans, labels):
            futures = {scheduler.submit((_process_case, fn, value, labels, state), memory=worker_memory_bytes,
                                        priority=priority, rank=rank[index]): index
                       for index, value in enumerate(values)}
            outstanding = set(futures)
            while outstanding:
                done, outstanding = wait(outstanding, return_when=FIRST_COMPLETED)
                for future in done:
                    index = futures[future]
                    if future.cancelled():
                        continue
                    try:
                        value, failed, tasks, hits, span = future.result()
                    except Exception as error:
                        failures[index] = error
                        continue
                    self._merge_process_case(tasks, hits, failed)
                    spans.append(span)
                    if failed:
                        failures[index] = value.error()
                    else:
                        result[index] = value
                if failures:
                    # Later tasks in input order cannot change the raised failure.
                    for future in list(outstanding):
                        if futures[future] > min(failures) and future.cancel():
                            outstanding.discard(future)
        if failures:
            raise failures[min(failures)]
        if len(result) != len(values):
            raise RuntimeError("The evaluation's case workers shut down before the batch finished")
        return [result[index] for index in range(len(values))]

    def _process_scheduler(self):
        with self.lock:
            if self._scheduler is None:
                self._scheduler = _ProcessScheduler(self)
            return self._scheduler

    def start(self, fn, *args, **kwargs):
        """Run `fn` in a thread beside the caller and return its future."""
        future = Future()
        context = copy_context()

        def run():
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(context.run(fn, *args, **kwargs))
                except BaseException as error:
                    future.set_exception(error)

        thread = Thread(target=run, name="evaluation-stage", daemon=True)
        with self.lock:
            self._threads.append(thread)
        thread.start()
        return future

    def _shutdown(self):
        """Stop queued case tasks, wait for running ones and for stage threads."""
        with self.lock:
            scheduler, self._scheduler = self._scheduler, None
            threads, self._threads = self._threads, []
        if scheduler is not None:
            scheduler.close()
        for thread in threads:
            thread.join()

    def _merge_process_case(self, tasks, hits, failed):
        """Add a case worker's stage counters, labelling those of a failed case."""
        with self.lock:
            for (name, labels), counters in tasks.items():
                key = (name, tuple(sorted((*labels, ("case_outcome", "failed"))))) if failed else (name, labels)
                for counter_index, value in enumerate(counters):
                    self.counts[key][counter_index] += value
            for key, hit_count in hits.items():
                self.cache_hits[key] += hit_count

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


class _Job:
    """A queued case task and the future its batch waits on."""

    __slots__ = ("call", "future", "key", "memory")

    def __init__(self, key, memory, call):
        self.key, self.memory, self.call = key, memory, call
        self.future = Future()

    def __lt__(self, other):
        return self.key < other.key


class _ProcessScheduler:
    """Run one evaluation's case tasks in one pool of spawned workers.

    Tasks start in priority, batch rank and submission order while a CPU slot
    is free and their memory reservation fits beside the running tasks and the
    idle workers. The workers last for the evaluation, so later batches reuse
    their imports.
    """

    def __init__(self, runtime):
        self.runtime = runtime
        self.condition = Condition()
        self.pending = []
        self.running = 0
        self.started = 0
        self.reserved = 0
        self.closed = False
        self.sequence = count()
        self.budget = runtime.available_worker_memory()
        self.slots = min(runtime.cpu_limit, 61) if os.name == "nt" else runtime.cpu_limit
        # With spawn the pool starts a worker only when no started worker is
        # idle, so `started` counts the workers that hold memory.
        self.pool = ProcessPoolExecutor(max_workers=self.slots, mp_context=get_context("spawn"),
                                        initializer=_initialize_process_runtime)
        self.dispatcher = Thread(target=self._dispatch, name="case-dispatch", daemon=True)
        self.dispatcher.start()

    def submit(self, call, *, memory, priority, rank):
        job = _Job((priority, rank, next(self.sequence)), memory, call)
        with self.condition:
            if self.closed:
                raise RuntimeError("The evaluation's case workers have shut down")
            heappush(self.pending, job)
            self.condition.notify_all()
        return job.future

    def _fits(self, job):
        if not self.running:
            return True
        idle = max(self.started, self.running + 1) - self.running - 1
        return (self.running < self.slots
                and self.reserved + job.memory + idle * _IDLE_WORKER_BYTES <= self.budget)

    def _dispatch(self):
        while True:
            with self.condition:
                while not self.closed and not (self.pending and self._fits(self.pending[0])):
                    self.condition.wait()
                if self.closed:
                    return
                job = heappop(self.pending)
                if not job.future.set_running_or_notify_cancel():
                    continue
                self.running += 1
                self.started = max(self.started, self.running)
                self.reserved += job.memory
                self.runtime.peak_workers = max(self.runtime.peak_workers, self.running)
            try:
                submitted = self.pool.submit(*job.call)
            except Exception as error:
                self._finish(job, error=error)
            else:
                submitted.add_done_callback(partial(self._done, job))

    def _done(self, job, submitted):
        if submitted.cancelled():
            self._finish(job, error=RuntimeError("The evaluation's case workers have shut down"))
        elif (error := submitted.exception()) is not None:
            self._finish(job, error=error)
        else:
            self._finish(job, result=submitted.result())

    def _finish(self, job, *, result=None, error=None):
        with self.condition:
            self.running -= 1
            self.reserved -= job.memory
            self.condition.notify_all()
        if error is None:
            job.future.set_result(result)
        else:
            job.future.set_exception(error)

    def close(self):
        with self.condition:
            self.closed = True
            pending, self.pending = self.pending, []
            self.condition.notify_all()
        for job in pending:
            # A cancelled future wakes its waiters only once it is notified.
            if job.future.cancel():
                job.future.set_running_or_notify_cancel()
        self.dispatcher.join()
        self.pool.shutdown(wait=True, cancel_futures=True)


def stage(name, **labels):
    runtime = active_runtime()
    return runtime.stage(name, labels) if runtime else nullcontext()


def map_cases(fn, values, *, worker_memory_bytes=256 * 1024**2):
    runtime = active_runtime()
    return runtime.map(fn, values, worker_memory_bytes=worker_memory_bytes) if runtime else list(map(fn, values))


_PROCESS_RUNTIME = None
_PROCESS_SHARED = (None, None)


@dataclass(frozen=True)
class _SharedState:
    token: str
    payload: bytes


class _RemoteTraceback(Exception):
    def __str__(self):
        return self.args[0]


@dataclass(frozen=True)
class _CaseFailure:
    """A case worker's exception with its formatted traceback."""

    exception: BaseException
    traceback: str

    def error(self):
        self.exception.__cause__ = _RemoteTraceback(self.traceback)
        return self.exception


def _initialize_process_runtime():
    global _PROCESS_RUNTIME
    _PROCESS_RUNTIME = EvaluationRuntime(ComputeSettings("custom", 1, False))


def _process_case(fn, value, labels, state=None):
    global _PROCESS_SHARED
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
        if state is not None and _PROCESS_SHARED[0] != state.token:
            _PROCESS_SHARED = state.token, pickle.loads(state.payload)
        with runtime.scope(limit_native=False):
            result = fn(value) if state is None else fn(_PROCESS_SHARED[1], value)
        failed = False
    except Exception as error:
        # Return the failure with the case's timings, which the parent keeps.
        result, failed = _CaseFailure(error, "".join(format_exception(error))), True
    try:
        return result, failed, dict(runtime.counts), dict(runtime.cache_hits), (start, perf_counter())
    finally:
        _CASE_ALLOCATION.reset(allocation)
        _FRAME.reset(token)


def map_process_cases(fn, values, *, worker_memory_bytes, shared=_UNSHARED, order=None, priority=FOREGROUND):
    runtime = active_runtime()
    if runtime:
        return runtime.map_processes(fn, values, worker_memory_bytes=worker_memory_bytes, shared=shared,
                                     order=order, priority=priority)
    return list(map(fn if shared is _UNSHARED else partial(fn, shared), values))


def run_concurrently(fn, *args, **kwargs):
    """Start `fn` beside the calling thread and return its future.

    `fn` must reach the CPU through process batches, which share the
    evaluation's CPU and memory budget. Without a multi-CPU runtime, and inside
    a case worker, `fn` runs before this returns.
    """
    runtime = active_runtime()
    if runtime is None or runtime.cpu_limit == 1 or runtime.live_workers or _CASE_ALLOCATION.get():
        future = Future()
        future.set_running_or_notify_cancel()
        try:
            future.set_result(fn(*args, **kwargs))
        except Exception as error:
            future.set_exception(error)
        return future
    return runtime.start(fn, *args, **kwargs)
