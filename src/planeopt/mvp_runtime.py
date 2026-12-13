"""Per-evaluation CPU budget and nested performance measurements."""

from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import ctypes
from dataclasses import dataclass, field
from functools import partial
from heapq import heapify, heappop, heappush
from itertools import count
from multiprocessing import get_context, parent_process, resource_tracker
import os
import pickle
import platform
from pathlib import Path
from shutil import rmtree, which
import subprocess
import sys
import tempfile
from threading import Condition, Event, Lock, Thread
from time import perf_counter
from traceback import format_exception
from uuid import uuid4

import psutil
from threadpoolctl import threadpool_info, threadpool_limits


class EvaluationCancelled(BaseException):
    """The evaluation was cancelled.

    This is not an Exception, so no handler can record it as a solver failure.
    """


class InfrastructureFailure(Exception):
    """A process the evaluation needs died, hung or did not start.

    It says nothing about the candidate. It is none of the types that solver
    handlers record as evidence, such as RuntimeError or OSError. Raise it
    through `infrastructure_failure`, so that the evaluation also refuses to
    save a result if some handler does swallow it.
    """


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
# It returns its solver arrays after each task, see `_return_freed_memory`.
_IDLE_WORKER_BYTES = 256 * 1024**2
# Process batch priorities. Lower values start first. Background work, such
# as diagnostics no check depends on, takes CPU slots that critical work leaves.
FOREGROUND = 0
BACKGROUND = 1
# Marks a process batch whose tasks take no shared worker state.
_UNSHARED = object()
# A killed process normally exits at once. The wait ends as soon as it has.
_KILLED_EXIT_SECONDS = 5
_SHUT_DOWN = "The evaluation's case workers have shut down"
MEMORY_ADVICE = ("The likely cause is that the machine ran out of memory. "
                 "Evaluate again with a lower cpu_limit in custom compute mode.")
_WORKER_DIED = f"A case worker process ended abruptly. {MEMORY_ADVICE}"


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
            # Never inherit the MCP server's protocol stdin; see mvp_evaluate._source_git.
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", timeout=2, check=True,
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
    # The start and end of each finished direct child. Children can overlap.
    children: list = field(default_factory=list)


def _covered(intervals, start, end):
    """Return the time within [start, end] that at least one interval covers."""
    total, reach = 0., start
    for began, ended in sorted(intervals):
        began, ended = max(began, reach), min(ended, end)
        if ended > began:
            total += ended - began
            reach = ended
    return total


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
        self.peak_workers = 1
        # The spawned-worker memory budget and the case task reservations it admitted.
        self.worker_memory_budget = None
        self.task_reservations = None
        self.peak_reserved_memory = 0
        self.native_pools = []
        self.wall_start = perf_counter()
        self._scheduler = None
        self._closed = False
        self._cancelled = False
        self._failure = None
        self._other_processes = _child_processes()
        self._killed = {}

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

    def cancel(self):
        """Stop the evaluation from another thread. Call again until the evaluation has ended.

        This stops queued tasks and kills the case workers and every other process
        started since this runtime was created. The evaluation's own thread raises
        `EvaluationCancelled` at its next stage, task result or publication.
        Another thread may start one more process before it gets there, so a single
        call is not enough.
        """
        with self.lock:
            self._cancelled = True
            scheduler = self._scheduler
        if scheduler is not None:
            scheduler.stop()
        self._killed.update((child.pid, child) for child in _kill_children(keep=self._other_processes))

    def check_cancelled(self):
        if self._cancelled:
            raise EvaluationCancelled

    def fail(self, reason):
        """Record why the evaluation's infrastructure failed. The first reason is kept.

        Cancelling kills the same processes, so a cancelled evaluation has no failure.
        """
        with self.lock:
            if not self._cancelled and self._failure is None:
                self._failure = reason

    def check(self):
        """Raise when the evaluation was cancelled or its infrastructure failed, so it cannot be saved."""
        self.check_cancelled()
        if self._failure is not None:
            raise InfrastructureFailure(self._failure)

    @contextmanager
    def stage(self, name, labels):
        self.check()
        parent = _FRAME.get()
        frame = _Span({**(parent.labels if parent else {}), **labels})
        token = _FRAME.set(frame)
        start = perf_counter()
        try:
            yield
        finally:
            _FRAME.reset(token)
            self._record(name, frame, parent, start, perf_counter())

    def _record(self, name, frame, parent, start, end):
        """Count a finished stage. Its exclusive time is the time no child covered."""
        with self.lock:
            if parent is not None:
                parent.children.append((start, end))
            key = (name, tuple(sorted(frame.labels.items())))
            counter = self.counts[key]
            counter[0] += 1
            counter[1] += end - start
            counter[2] += max(0., end - start - _covered(frame.children, start, end))

    def hit(self, name):
        with self.lock:
            self.cache_hits[name] += 1

    @staticmethod
    def available_memory():
        return psutil.virtual_memory().available

    @staticmethod
    def available_worker_memory():
        memory = psutil.virtual_memory()
        reserve = max(_WORKER_MEMORY_RESERVE, 15 * memory.total // 100)
        return max(0, memory.available - reserve)

    def submit(self, fn, values, *, worker_memory_bytes, shared=_UNSHARED, order=None, priority=FOREGROUND,
               name=None, speculative=False):
        """Start independent tasks in the evaluation's spawned workers and return their batch.

        With `shared`, each task runs as `fn(shared, value)`. The shared state and every
        task are pickled before this returns, so a batch sees the objects as they
        were here, whatever the caller changes later. `order` lists the input indices
        in start order and `priority` places the batch among concurrent batches. With
        `name` the batch records a stage of that name from submission to its last
        task. A speculative batch's results are read one at a time with
        `take`, and the tasks nobody read are counted apart when it closes.
        """
        call = fn if shared is _UNSHARED else partial(fn, shared)
        values = list(values)
        order = list(range(len(values))) if order is None else list(order)
        if sorted(order) != list(range(len(values))):
            raise ValueError("The submission order must list every task index once")
        if self.cpu_limit == 1 or _CASE_ALLOCATION.get() or not values:
            return _InPlaceBatch(call, values, name, lazy=speculative)
        return _ProcessBatch(self, fn, values, shared, order, worker_memory_bytes=worker_memory_bytes,
                             priority=priority, name=name, speculative=speculative)

    def map_processes(self, fn, values, *, worker_memory_bytes, shared=_UNSHARED, order=None,
                      priority=FOREGROUND):
        """Run independent tasks in the evaluation's spawned workers, preserving input order.

        A task that raises cancels every task after it in input order that has
        not started, while the tasks before it still run. The raised failure is
        therefore the earliest in input order, as when the tasks run one at a time.
        """
        return self.submit(fn, values, worker_memory_bytes=worker_memory_bytes, shared=shared, order=order,
                           priority=priority).values()

    def case_worker_capacity(self, worker_memory_bytes):
        """Estimate peak concurrency for tasks with one reservation size."""
        if self.cpu_limit == 1 or reserved_case_worker():
            return 1
        return self._process_scheduler().capacity(worker_memory_bytes)

    def _process_scheduler(self):
        self.check()
        with self.lock:
            if self._closed:
                raise RuntimeError(_SHUT_DOWN)
            if self._scheduler is None:
                self._scheduler = _ProcessScheduler(self)
            return self._scheduler

    def _shutdown(self):
        """Stop queued case tasks and wait for running ones. Later batches cannot start."""
        with self.lock:
            self._closed = True
            scheduler, self._scheduler = self._scheduler, None
        if scheduler is not None:
            scheduler.close()

    def _merge_process_case(self, tasks, hits, outcome=None):
        """Add a case worker's stage counters, labelling those of a failed or unused case."""
        with self.lock:
            for (name, labels), counters in tasks.items():
                key = (name, tuple(sorted((*labels, ("case_outcome", outcome))))) if outcome else (name, labels)
                for counter_index, value in enumerate(counters):
                    self.counts[key][counter_index] += value
            for key, hit_count in hits.items():
                self.cache_hits[key] += hit_count

    def _worker_memory_report(self):
        """Describe the memory limit on concurrent case tasks, or None when no task was spawned."""
        if self.worker_memory_budget is None:
            return None
        return dict(
            basis=("A case task starts beside running ones only while its reservation, theirs and "
                   "idle_worker_bytes for each idle worker fit within the budget. The budget is the "
                   "host's available memory less max(1 GiB, 15% of its total) when the evaluation "
                   "first spawned case tasks."),
            budget_bytes=self.worker_memory_budget, idle_worker_bytes=_IDLE_WORKER_BYTES,
            task_reservation_bytes=(dict(zip(("min", "max"), self.task_reservations))
                                    if self.task_reservations else None),
            peak_reserved_bytes=self.peak_reserved_memory,
        )

    def report(self):
        accelerator_models = _nvidia_accelerator_models()
        return dict(
            setting={"mode": self.settings.mode, "cpu_limit": self.settings.cpu_limit,
                     "use_accelerators": self.settings.use_accelerators},
            effective_cpu_limit=self.cpu_limit, peak_concurrent_workers=self.peak_workers,
            worker_memory=self._worker_memory_report(),
            native_pools=self.native_pools, child_solver_threads=1,
            accelerator_model=accelerator_models[0] if accelerator_models else None,
            detected_accelerator_models=accelerator_models, accelerated_stages=[],
            accelerator_reason=("Disabled by compute setting" if not self.settings.use_accelerators else
                                "Current evaluation backends use the CPU"),
            machine={"platform": platform.platform()},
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


class _InPlaceBatch:
    """A batch run in the calling process, with one CPU or inside a case worker.

    Tasks run in input order when the batch is submitted, stopping at the
    first failure, as a plain loop would. A lazy batch runs each task only when
    it is read, so tasks nobody reads never run.
    """

    def __init__(self, call, values, name, *, lazy):
        self.call, self.values_in, self.name = call, values, name
        self.outcomes = {}
        self.failure = None
        if not lazy:
            with self._stage():
                for index in range(len(values)):
                    if not self._run(index):
                        break

    def _stage(self):
        return stage(self.name) if self.name else nullcontext()

    def _run(self, index):
        try:
            self.outcomes[index] = self.call(self.values_in[index]), None
        except Exception as error:
            self.outcomes[index] = None, error
            if self.failure is None or index < self.failure:
                self.failure = index
            return False
        return True

    def take(self, index):
        if index not in self.outcomes:
            if self.failure is not None and index > self.failure:
                raise self.outcomes[self.failure][1]
            with self._stage():
                self._run(index)
        value, error = self.outcomes[index]
        if error is not None:
            raise error
        return value

    def prefix(self):
        """Return the values before the first failure in input order, and that failure or None."""
        result = []
        for index in range(len(self.values_in)):
            try:
                result.append(self.take(index))
            except Exception as error:
                return result, error
        return result, None

    def values(self):
        result, failure = self.prefix()
        if failure is not None:
            raise failure
        return result

    def close(self):
        pass


class _ProcessBatch:
    """Tasks submitted to the evaluation's spawned workers.

    Results are read in input order whatever the start order. A task that
    raises cancels every later task in input order that has not started.
    """

    def __init__(self, runtime, fn, values, shared, order, *, worker_memory_bytes, priority, name, speculative):
        self.runtime, self.name, self.speculative = runtime, name, speculative
        self.parent = _FRAME.get()
        parent_labels = self.parent.labels if self.parent else {}
        self.labels = {**parent_labels, "worker_backend": "spawned_processes"}
        self.start = self.end = perf_counter()
        # Shared state and tasks are pickled here, in the caller's thread, so no
        # other thread can change them while they are encoded.
        state = (None if shared is _UNSHARED else
                 _SharedState(uuid4().hex, pickle.dumps(shared, pickle.HIGHEST_PROTOCOL)))
        payloads = [pickle.dumps((fn, value, self.labels), pickle.HIGHEST_PROTOCOL) for value in values]
        self.lock = Lock()
        self.settled_once = Condition(self.lock)
        self.settled = set()
        self.done = Event()
        self.remaining = len(values)
        self.results, self.errors, self.counters, self.spans = {}, {}, {}, {}
        self.failure = None
        self.read = set()
        self.closed = False
        scheduler = runtime._process_scheduler()
        self.futures = [None] * len(values)
        for rank, index in enumerate(order):
            future = scheduler.submit((_process_case, payloads[index], state), memory=worker_memory_bytes,
                                      priority=priority, rank=rank)
            self.futures[index] = future
        for index, future in enumerate(self.futures):
            future.add_done_callback(partial(self._finished, index))

    def _finished(self, index, future):
        cancel = []
        with self.lock:
            if not future.cancelled():
                try:
                    value, failed, tasks, hits, span = future.result()
                except Exception as error:
                    self.errors[index] = error
                else:
                    self.counters[index] = tasks, hits, failed
                    self.spans[index] = span
                    if failed:
                        self.errors[index] = value.error()
                        if isinstance(value.exception, InfrastructureFailure):
                            self.runtime.fail(str(value.exception))
                    else:
                        self.results[index] = value
                if index in self.errors and (self.failure is None or index < self.failure):
                    self.failure = index
                    # Later tasks in input order cannot change the earliest failure.
                    cancel = self.futures[index + 1:]
            self.end = max(self.end, perf_counter())
            self.settled.add(index)
            self.settled_once.notify_all()
            self.remaining -= 1
            if not self.remaining:
                self.done.set()
        for later in cancel:
            later.cancel()

    def _outcome(self, index):
        with self.lock:
            # A future cancelled in the queue is notified only when it is dequeued,
            # so wait for this batch's own record of the task.
            self.settled_once.wait_for(lambda: index in self.settled)
            # Killed or dead workers are not evidence.
            self.runtime.check()
            if index in self.errors:
                error = self.errors[index]
            elif index in self.results:
                error = None
            elif self.failure is not None and index > self.failure:
                error = self.errors[self.failure]
            else:
                error = RuntimeError(_SHUT_DOWN)
            fresh = index not in self.read
            self.read.add(index)
            counters = self.counters.get(index) if fresh else None
        if counters is not None:
            tasks, hits, failed = counters
            self.runtime._merge_process_case(tasks, hits, "failed" if failed else None)
        return self.results.get(index), error

    def take(self, index):
        """Return one task's value, or raise its failure, and count its work."""
        value, error = self._outcome(index)
        if error is not None:
            raise error
        return value

    def prefix(self):
        """Return the values before the first failure in input order, and that failure or None."""
        self.done.wait()
        result = []
        failure = None
        for index in range(len(self.futures)):
            value, error = self._outcome(index)
            if error is not None:
                failure = error
                break
            result.append(value)
        self.close()
        return result, failure

    def values(self):
        result, failure = self.prefix()
        if failure is not None:
            raise failure
        return result

    def close(self):
        """Wait for the batch, stopping unread speculative tasks that have not started.

        The work of tasks nobody read is counted with an unused outcome label.
        """
        with self.lock:
            if self.closed:
                return
            self.closed = True
            unread = [future for index, future in enumerate(self.futures) if index not in self.read]
        if self.speculative:
            for future in unread:
                future.cancel()
        self.done.wait()
        with self.lock:
            leftovers = [self.counters[index] for index in range(len(self.futures))
                         if index not in self.read and index in self.counters]
            self.read.update(range(len(self.futures)))
        for tasks, hits, failed in leftovers:
            self.runtime._merge_process_case(tasks, hits, "failed" if failed else "unused")
        runtime = self.runtime
        labels = {**self.labels, "batch": self.name} if self.name else self.labels
        batch = _Span(labels, list(self.spans.values()))
        if self.name:
            named = _Span(self.parent.labels if self.parent else {})
            runtime._record("case_batch", batch, named, self.start, self.end)
            runtime._record(self.name, named, self.parent, self.start, self.end)
        else:
            runtime._record("case_batch", batch, self.parent, self.start, self.end)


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
        self.reservations = Counter()
        self.closed = False
        self.sequence = count()
        self.budget = runtime.available_worker_memory()
        runtime.worker_memory_budget = self.budget
        self.slots = min(runtime.cpu_limit, 61) if os.name == "nt" else runtime.cpu_limit
        # With spawn the pool starts a worker only when no started worker is
        # idle, so `started` counts the workers that hold memory.
        # The workers keep their temporary files here, so that none outlive a killed worker.
        self.directory = tempfile.TemporaryDirectory(prefix="planeopt-", ignore_cleanup_errors=True)
        self.pool = ProcessPoolExecutor(max_workers=self.slots, mp_context=get_context("spawn"),
                                        initializer=_initialize_process_runtime, initargs=(self.directory.name,))
        self.dispatcher = Thread(target=self._dispatch, name="case-dispatch", daemon=True)
        self.dispatcher.start()

    def submit(self, call, *, memory, priority, rank):
        job = _Job((priority, rank, next(self.sequence)), memory, call)
        with self.condition:
            if self.closed:
                raise RuntimeError(_SHUT_DOWN)
            heappush(self.pending, job)
            self.condition.notify_all()
        return job.future

    def capacity(self, memory):
        """Count the slots this reservation could occupy once other tasks finish."""
        with self.condition:
            for slots in range(self.slots, 1, -1):
                idle = max(0, self.started - slots)
                if slots * memory + idle * _IDLE_WORKER_BYTES <= self.budget:
                    return slots
        # The scheduler can always admit a single task into an empty pool.
        return 1

    def _fits(self, job):
        if not self.running:
            return True
        idle = max(self.started, self.running + 1) - self.running - 1
        return (self.running < self.slots
                and self.reserved + job.memory + idle * _IDLE_WORKER_BYTES <= self.budget)

    def _next_job(self):
        while self.pending and self.pending[0].future.cancelled():
            heappop(self.pending).future.set_running_or_notify_cancel()
        if not self.pending or self.running == self.slots:
            return None
        head = self.pending[0]
        if self._fits(head):
            return heappop(self.pending)
        # A smaller task can use the idle slot while the head waits for
        # memory. Leave enough for the head after any already running task
        # finishes, so using that slot cannot keep the head waiting longer.
        idle = max(self.started, self.running + 1) - self.running - 1
        free = self.budget - self.reserved - idle * _IDLE_WORKER_BYTES
        room = min(free, free + min(self.reservations) - head.memory)
        job = min((job for job in self.pending
                   if job.memory <= room and not job.future.cancelled()), default=None)
        if job is not None:
            self.pending.remove(job)
            heapify(self.pending)
        return job

    def _dispatch(self):
        while True:
            with self.condition:
                while not self.closed and (job := self._next_job()) is None:
                    self.condition.wait()
                if self.closed:
                    return
                if not job.future.set_running_or_notify_cancel():
                    continue
                self.running += 1
                self.started = max(self.started, self.running)
                self.reserved += job.memory
                self.reservations[job.memory] += 1
                runtime = self.runtime
                runtime.peak_workers = max(runtime.peak_workers, self.running)
                runtime.peak_reserved_memory = max(runtime.peak_reserved_memory, self.reserved)
                low, high = runtime.task_reservations or (job.memory, job.memory)
                runtime.task_reservations = min(low, job.memory), max(high, job.memory)
            try:
                submitted = self.pool.submit(*job.call)
            except Exception as error:
                self._finish(job, error=self._worker_failure(error))
            else:
                submitted.add_done_callback(partial(self._done, job))

    def _worker_failure(self, error):
        """Fail the evaluation for an error outside the task, which returns its own errors as results."""
        reason = (_WORKER_DIED if isinstance(error, BrokenProcessPool) else
                  f"A case worker process could not run its task: {type(error).__name__}: {error}")
        self.runtime.fail(reason)
        failure = InfrastructureFailure(reason)
        failure.__cause__ = error
        return failure

    def _done(self, job, submitted):
        if submitted.cancelled():
            self._finish(job, error=RuntimeError(_SHUT_DOWN))
        elif (error := submitted.exception()) is not None:
            self._finish(job, error=self._worker_failure(error))
        else:
            self._finish(job, result=submitted.result())

    def _finish(self, job, *, result=None, error=None):
        with self.condition:
            self.running -= 1
            self.reserved -= job.memory
            self.reservations[job.memory] -= 1
            if not self.reservations[job.memory]:
                del self.reservations[job.memory]
            self.condition.notify_all()
        if error is None:
            job.future.set_result(result)
        else:
            job.future.set_exception(error)

    def stop(self):
        """Start no further task and cancel the queued ones."""
        with self.condition:
            self.closed = True
            pending, self.pending = self.pending, []
            self.condition.notify_all()
        for job in pending:
            # A cancelled future wakes its waiters only once it is notified.
            if job.future.cancel():
                job.future.set_running_or_notify_cancel()

    def close(self):
        self.stop()
        self.dispatcher.join()
        self.pool.shutdown(wait=True, cancel_futures=True)
        # Windows cannot remove a folder that a killed AVL process still works in.
        psutil.wait_procs(list(self.runtime._killed.values()), timeout=_KILLED_EXIT_SECONDS)
        self.directory.cleanup()


def stage(name, **labels):
    runtime = active_runtime()
    return runtime.stage(name, labels) if runtime else nullcontext()


def infrastructure_failure(reason):
    """Return the exception to raise for a failure that is not evidence, and fail the active evaluation."""
    if runtime := active_runtime():
        runtime.check_cancelled()
        runtime.fail(reason)
    return InfrastructureFailure(reason)


_PROCESS_RUNTIME = None
# The shared state of the latest batches this worker served, by batch token.
# Concurrent batches interleave their tasks on the same workers.
_PROCESS_SHARED = OrderedDict()
_SHARED_STATES_KEPT = 4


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


def _initialize_process_runtime(directory):
    global _PROCESS_RUNTIME
    tempfile.tempdir = directory
    watch_parent(directory)
    _PROCESS_RUNTIME = EvaluationRuntime(ComputeSettings("custom", 1, False))


def watch_parent(directory=None):
    """Make this pool worker end once the process that started it is gone, and remove its directory."""
    Thread(target=_exit_with_parent, args=(directory,), name="parent-watch", daemon=True).start()


def _exit_with_parent(directory):
    """End this worker, its AVL and its temporary files once the evaluating process is gone.

    A worker that waits for tasks would otherwise wait forever. The operating
    system wakes this thread when the parent ends, however it ends. The thread
    then needs the interpreter lock, so a native call that holds the lock delays
    the exit until it returns.
    """
    parent_process().join()
    try:
        psutil.wait_procs(_kill_children(), timeout=_KILLED_EXIT_SECONDS)
        if directory is not None:
            rmtree(directory, ignore_errors=True)
    finally:
        os._exit(1)


def _child_processes():
    """Return every process this one started, apart from multiprocessing's own helper."""
    try:
        children = psutil.Process().children(recursive=True)
    except psutil.Error:
        return []
    tracker = getattr(getattr(resource_tracker, "_resource_tracker", None), "_pid", None)
    return [child for child in children if child.pid != tracker]


def _kill_children(keep=()):
    children = [child for child in _child_processes() if child not in keep]
    for child in children:
        try:
            child.kill()
        except psutil.Error:
            pass
    return children


def _shared(state):
    """Unpickle a batch's shared state on this worker's first task of the batch."""
    if state.token in _PROCESS_SHARED:
        _PROCESS_SHARED.move_to_end(state.token)
    else:
        _PROCESS_SHARED[state.token] = pickle.loads(state.payload)
        while len(_PROCESS_SHARED) > _SHARED_STATES_KEPT:
            _PROCESS_SHARED.popitem(last=False)
    return _PROCESS_SHARED[state.token]


def _load_malloc_trim():
    """Return glibc's `malloc_trim`, or None where the C library has none, as on Windows and macOS."""
    if sys.platform != "linux":
        return None
    try:
        return ctypes.CDLL(None).malloc_trim
    except (OSError, AttributeError):
        return None


_MALLOC_TRIM = _load_malloc_trim()


def _return_freed_memory():
    """Give the memory a finished task freed back to the system.

    glibc keeps freed solver arrays for later use, so an idle worker would
    hold far more than the scheduler counts for it.
    """
    if _MALLOC_TRIM is not None:
        _MALLOC_TRIM(0)


def _process_case(payload, state=None):
    runtime = _PROCESS_RUNTIME
    # The worker serves every batch of one evaluation. Solver preparation in the
    # shared state is reused across a batch's tasks here. Each task returns only
    # its own timings.
    runtime.counts.clear()
    runtime.cache_hits.clear()
    runtime._failure = None
    fn, value, labels = pickle.loads(payload)
    # The server capped the native pools in the inherited environment before
    # spawn. The local scope collects timings and keeps reuse inside this case.
    token = _FRAME.set(_Span(labels))
    allocation = _CASE_ALLOCATION.set(True)
    start = perf_counter()
    try:
        with runtime.scope(limit_native=False):
            result = fn(value) if state is None else fn(_shared(state), value)
        failed = False
    except Exception as error:
        # Return the failure with the case's timings, which the parent keeps.
        result, failed = _CaseFailure(error, "".join(format_exception(error))), True
    if runtime._failure is not None and not (failed and isinstance(result.exception, InfrastructureFailure)):
        # A handler in the task recorded the failure as evidence.
        result, failed = _CaseFailure(InfrastructureFailure(runtime._failure), runtime._failure), True
    _return_freed_memory()
    try:
        return result, failed, dict(runtime.counts), dict(runtime.cache_hits), (start, perf_counter())
    finally:
        _CASE_ALLOCATION.reset(allocation)
        _FRAME.reset(token)


def submit_cases(fn, values, *, worker_memory_bytes, shared=_UNSHARED, order=None, priority=FOREGROUND,
                 name=None, speculative=False):
    """Start a batch of independent tasks. Without a multi-CPU runtime it runs in place."""
    runtime = active_runtime()
    if runtime:
        return runtime.submit(fn, values, worker_memory_bytes=worker_memory_bytes, shared=shared, order=order,
                              priority=priority, name=name, speculative=speculative)
    return _InPlaceBatch(fn if shared is _UNSHARED else partial(fn, shared), list(values), None,
                         lazy=speculative)


def map_process_cases(fn, values, *, worker_memory_bytes, shared=_UNSHARED, order=None, priority=FOREGROUND):
    return submit_cases(fn, values, worker_memory_bytes=worker_memory_bytes, shared=shared, order=order,
                        priority=priority).values()
