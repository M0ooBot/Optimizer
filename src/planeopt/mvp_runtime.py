"""Per-evaluation CPU budget and nested performance measurements."""

from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import ctypes
from dataclasses import dataclass, field
from functools import partial
from heapq import heapify, heappop, heappush
from itertools import count
import math
from multiprocessing import get_context, parent_process, resource_tracker
import os
import pickle
import platform
from pathlib import Path
from shutil import rmtree, which
import signal
import subprocess
import sys
import tempfile
from threading import Condition, Event, Lock, Thread
from time import perf_counter, sleep
from traceback import format_exception
from uuid import uuid4

import psutil
from threadpoolctl import threadpool_info, threadpool_limits

from .mvp_worker_scope import isolate_worker_tree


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


class WorkDeadlineExceeded(BaseException):
    """The caller's numerical work budget ended during a task."""


@dataclass(frozen=True)
class WorkDeadline:
    started_at: float
    deadline: float
    cleanup_allowance_s: float

    @classmethod
    def from_time_limit(cls, time_limit_s, *, started_at=None):
        if time_limit_s is None:
            return None
        if (type(time_limit_s) not in (int, float) or time_limit_s <= 0
                or time_limit_s > sys.float_info.max or not math.isfinite(time_limit_s)):
            raise ValueError("time_limit_s must be a finite positive number of seconds")
        started_at = perf_counter() if started_at is None else started_at
        deadline = started_at + time_limit_s
        if not math.isfinite(deadline):
            raise ValueError("time_limit_s is too large to form a monotonic deadline")
        # Save time for stopping workers and publishing the completed evidence.
        # Short requests reserve a proportional share of their total budget.
        return cls(started_at, deadline, min(2., time_limit_s * .2))

    @property
    def cutoff(self):
        return self.deadline - self.cleanup_allowance_s

    def remaining_work(self):
        return max(0., self.cutoff - perf_counter())

    def expired(self):
        return self.remaining_work() == 0.


@dataclass(frozen=True)
class TaskResult:
    status: str
    value: object = None
    error: Exception | None = None
    reason: str | None = None


def _memory_unavailable(required, budget):
    reason = (f"The case needs about {required / 1024**2:.0f} MiB of worker memory and "
              f"{budget / 1024**2:.0f} MiB is available after the system reserve")
    return TaskResult("unstarted", error=ValueError(reason), reason=reason)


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


def check_work_deadline(deadline=None):
    """Check cancellation and the inherited work cutoff at a numerical entry point."""
    runtime = active_runtime()
    if runtime is not None:
        runtime.check()
        if deadline is None:
            deadline = runtime.deadline
    if deadline is not None and deadline.expired():
        raise WorkDeadlineExceeded


def solver_timeout(normal_timeout):
    """Return the solver's wall-time limit and whether the caller's cutoff wins."""
    check_work_deadline()
    runtime = active_runtime()
    if runtime is not None and runtime.deadline is not None:
        remaining = runtime.deadline.remaining_work()
        if not remaining:
            raise WorkDeadlineExceeded
        if remaining < normal_timeout:
            return remaining, True
    return normal_timeout, False


def record_solver_call(name):
    """Count actual calls, including a call whose worker is interrupted before returning."""
    check_work_deadline()
    runtime = active_runtime()
    if runtime is not None and runtime.screening:
        if runtime._solver_call_path is None:
            runtime.solver_calls[name] += 1
        else:
            try:
                with runtime._solver_call_path.open("ab", buffering=0) as ledger:
                    ledger.write(f"{name}\n".encode("ascii"))
            except OSError as error:
                raise infrastructure_failure(f"Could not record a solver invocation: {error}") from error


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
    def __init__(self, settings, *, deadline=None, screening=False):
        self.settings = settings
        self.deadline = deadline
        self.screening = screening or deadline is not None
        try:
            cpus = len(psutil.Process().cpu_affinity())
        except (AttributeError, NotImplementedError, psutil.Error):
            cpus = os.process_cpu_count() if hasattr(os, "process_cpu_count") else os.cpu_count()
        self.cpu_limit = min(cpus or 1, settings.cpu_limit or cpus or 1)
        self.lock = Lock()
        self.counts = defaultdict(lambda: [0, 0., 0.])
        self.cache_hits = defaultdict(int)
        self.solver_calls = Counter()
        self._solver_call_path = None
        self.peak_workers = 1
        # The spawned-worker memory budget and the case task reservations it admitted.
        self.worker_memory_budget = None
        self.task_reservations = None
        self.peak_reserved_memory = 0
        self.native_pools = []
        self.wall_start = perf_counter()
        self._scheduler = None
        self._tasks = {}
        self._task_results = {}
        self._in_place_tasks = []
        self._task_sequence = count()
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
        if isinstance(scheduler, _ScreenScheduler):
            scheduler.interrupt()
            return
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

    def submit_tasks(self, fn, tasks, *, worker_memory_bytes, shared=_UNSHARED, priority=FOREGROUND):
        """Schedule dependency-ready screen tasks identified by stable, unique IDs.

        Each task is `(id, value)` and runs `fn(value)` or `fn(shared, value)`.
        A task's ID is unique within the request. Consumers decide dependencies
        and deliberate skips, and use `wait_tasks` to read completed results.
        """
        self.check()
        if not self.screening:
            raise RuntimeError("Independent tasks require a screening runtime")
        if type(worker_memory_bytes) is not int or worker_memory_bytes < 1:
            raise ValueError("A task's worker memory reservation must be a positive integer")
        tasks = list(tasks)
        ids = tuple(task_id for task_id, _ in tasks)
        if len(set(ids)) != len(ids) or any(task_id in self._tasks for task_id in ids):
            raise ValueError("Screen task IDs must be unique within the request")
        if not ids:
            return ids
        if self.deadline is not None and self.deadline.expired():
            for task_id in ids:
                self._tasks[task_id] = Future()
                self._tasks[task_id].cancel()
            return ids
        if self._closed:
            raise RuntimeError(_SHUT_DOWN)
        if self.cpu_limit == 1 and self.deadline is None:
            if self.worker_memory_budget is None:
                self.worker_memory_budget = self.available_worker_memory()
            call = fn if shared is _UNSHARED else partial(fn, shared)
            for task_id, value in tasks:
                future = self._tasks[task_id] = Future()
                if worker_memory_bytes > self.worker_memory_budget:
                    future.set_result(_memory_unavailable(worker_memory_bytes, self.worker_memory_budget))
                else:
                    heappush(self._in_place_tasks, (priority, next(self._task_sequence), future, call,
                                                   value, worker_memory_bytes))
            return ids

        scheduler = self._process_scheduler()
        parent = _FRAME.get()
        labels = {**(parent.labels if parent else {}), "worker_backend": "spawned_processes"}
        state = (None if shared is _UNSHARED else
                 _SharedState(uuid4().hex, pickle.dumps(shared, pickle.HIGHEST_PROTOCOL)))
        payloads = [pickle.dumps((fn, value, labels), pickle.HIGHEST_PROTOCOL) for _, value in tasks]
        for rank, (task_id, payload) in enumerate(zip(ids, payloads)):
            self._tasks[task_id] = scheduler.submit((_process_case, payload, state),
                                                   memory=worker_memory_bytes, priority=priority, rank=rank)
        return ids

    def wait_tasks(self, task_ids):
        """Return settled requested IDs, including later completions when an earlier task is pending.

        Pass the outstanding IDs on each call. At the cutoff the scheduler
        stops and reaps children, then returns the frozen completed set and the
        requested interrupted or unstarted entries. Work can expire during
        worker startup before the task begins. Ordinary worker exceptions
        are completed outcomes. Infrastructure failures and cancellation raise.
        """
        self.check()
        pending = {task_id: self._tasks[task_id] for task_id in task_ids}
        if not pending:
            return {}
        if self._in_place_tasks and not any(future.done() for future in pending.values()):
            self._run_in_place_tasks(set(pending.values()))
        if self.deadline is not None and self.deadline.expired():
            self._interrupt_screen_tasks()
        while not any(future.done() for future in pending.values()):
            self.check()
            timeout = None if self.deadline is None else min(60., self.deadline.remaining_work())
            if timeout == 0.:
                self._interrupt_screen_tasks()
                break
            wait(pending.values(), timeout=timeout, return_when=FIRST_COMPLETED)
        self.check()
        for task_id, future in pending.items():
            if future.done() and task_id not in self._task_results:
                self._task_results[task_id] = self._task_result(future)
        return {task_id: self._task_results[task_id] for task_id in pending if task_id in self._task_results}

    def skip_tasks(self, task_ids, *, reason):
        """Mark still queued tasks as deliberately unnecessary, leaving admitted work alone."""
        self.check()
        skipped = []
        for task_id in task_ids:
            future = self._tasks[task_id]
            if not future.done() and future.cancel():
                self._task_results[task_id] = TaskResult("skipped", reason=reason)
                skipped.append(task_id)
        return tuple(skipped)

    def _run_in_place_tasks(self, requested):
        while self._in_place_tasks:
            self.check()
            _, _, future, call, value, memory = heappop(self._in_place_tasks)
            if not future.set_running_or_notify_cancel():
                continue
            self._record_reservation(memory, memory, 1)
            try:
                result = TaskResult("completed", call(value))
            except Exception as error:
                if isinstance(error, InfrastructureFailure):
                    self.fail(str(error))
                result = TaskResult("completed", error=error)
            future.set_result(result)
            if future in requested:
                return

    def _interrupt_screen_tasks(self):
        if self._scheduler is not None:
            self._scheduler.close(cutoff=True)

    def _task_result(self, future):
        if future.cancelled():
            return TaskResult("unstarted")
        try:
            result = future.result()
        except WorkDeadlineExceeded:
            return TaskResult("interrupted")
        if isinstance(result, TaskResult):
            return result
        value, failed, stages, hits, _ = result
        if failed and isinstance(value.exception, WorkDeadlineExceeded):
            self._merge_process_case(stages, hits, "interrupted")
            return TaskResult("interrupted")
        self._merge_process_case(stages, hits, "failed" if failed else None)
        outcome = TaskResult("completed", error=value.error()) if failed else TaskResult("completed", value)
        return outcome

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
        if self.screening:
            raise RuntimeError("Screening runtimes require submit_tasks for case work")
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

    def _process_scheduler(self):
        self.check()
        with self.lock:
            if self._closed:
                raise RuntimeError(_SHUT_DOWN)
            if self._scheduler is None:
                self._scheduler = _ScreenScheduler(self) if self.screening else _ProcessScheduler(self)
            return self._scheduler

    def _shutdown(self):
        """Stop queued case tasks and wait for running ones. Later batches cannot start."""
        with self.lock:
            self._closed = True
            scheduler, self._scheduler = self._scheduler, None
        for _, _, future, _, _, _ in self._in_place_tasks:
            future.cancel()
        self._in_place_tasks.clear()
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

    def _record_reservation(self, memory, reserved, workers):
        self.peak_workers = max(self.peak_workers, workers)
        self.peak_reserved_memory = max(self.peak_reserved_memory, reserved)
        low, high = self.task_reservations or (memory, memory)
        self.task_reservations = min(low, memory), max(high, memory)

    def _worker_memory_report(self):
        """Describe the memory limit on concurrent case tasks, or None when no task was spawned."""
        if self.worker_memory_budget is None:
            return None
        return dict(
            basis=("A case task starts beside running ones only while its reservation, theirs and "
                   "idle_worker_bytes for each idle worker fit within the budget. The budget is the "
                   "host's available memory less max(1 GiB, 15% of its total) when the runtime "
                   "first admitted case tasks."),
            budget_bytes=self.worker_memory_budget, idle_worker_bytes=_IDLE_WORKER_BYTES,
            task_reservation_bytes=(dict(zip(("min", "max"), self.task_reservations))
                                    if self.task_reservations else None),
            peak_reserved_bytes=self.peak_reserved_memory,
        )

    def report(self):
        accelerator_models = [] if self.screening else _nvidia_accelerator_models()
        return dict(
            setting={"mode": self.settings.mode, "cpu_limit": self.settings.cpu_limit,
                     "use_accelerators": self.settings.use_accelerators},
            effective_cpu_limit=self.cpu_limit, peak_concurrent_workers=self.peak_workers,
            worker_memory=self._worker_memory_report(),
            native_pools=self.native_pools, child_solver_threads=1,
            accelerator_model=accelerator_models[0] if accelerator_models else None,
            detected_accelerator_models=accelerator_models, accelerated_stages=[],
            accelerator_reason=("Development screening uses CPU only" if self.screening else
                                "Disabled by compute setting" if not self.settings.use_accelerators else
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
            **({"solver_calls": dict(self.solver_calls)} if self.screening else {}),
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
        check_work_deadline()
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
        self.directory = tempfile.TemporaryDirectory(prefix="planeopt-", ignore_cleanup_errors=not runtime.screening)
        self.pool = self._new_pool()
        self.dispatcher = Thread(target=self._dispatch, name="case-dispatch", daemon=True)
        self.dispatcher.start()

    def _new_pool(self):
        return ProcessPoolExecutor(max_workers=self.slots, mp_context=get_context("spawn"),
                                   initializer=_initialize_process_runtime, initargs=(self.directory.name,))

    def submit(self, call, *, memory, priority, rank):
        job = _Job((priority, rank, next(self.sequence)), memory, call)
        with self.condition:
            if self.closed:
                raise RuntimeError(_SHUT_DOWN)
            heappush(self.pending, job)
            self.condition.notify_all()
        return job.future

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
                    if not self.closed:
                        self.condition.wait()
                if self.closed:
                    return
                if not job.future.set_running_or_notify_cancel():
                    continue
                self.running += 1
                self.started = max(self.started, self.running)
                self.reserved += job.memory
                self.reservations[job.memory] += 1
                self.runtime._record_reservation(job.memory, self.reserved, self.running)
            self._submit_job(job)

    def _submit_job(self, job):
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


class _ScreenScheduler(_ProcessScheduler):
    """Stop and verify worker cleanup before making a cutoff's partial evidence available."""

    def __init__(self, runtime):
        self.deadline = runtime.deadline
        self._stop_cutoff_watch = Event()
        self._cutoff_watch = None
        self._interrupt_lock = Lock()
        self._close_lock = Lock()
        self._interrupting = False
        self._interrupted_at_cutoff = False
        self._stop_requested = set()
        self._reaped = False
        self._descendants = []
        super().__init__(runtime)
        if self.deadline is not None:
            self._cutoff_watch = Thread(target=self._watch_cutoff, name="case-cutoff", daemon=True)
            self._cutoff_watch.start()

    def _new_pool(self):
        return ProcessPoolExecutor(max_workers=self.slots, mp_context=get_context("spawn"),
                                   initializer=_initialize_screen_process,
                                   initargs=(self.directory.name, self.deadline))

    def _expired(self):
        return self.deadline is not None and self.deadline.expired()

    def submit(self, call, *, memory, priority, rank):
        with self.condition:
            if self._expired():
                future = Future()
                future.cancel()
                return future
            if memory > self.budget:
                future = Future()
                future.set_result(_memory_unavailable(memory, self.budget))
                return future
            return super().submit(call, memory=memory, priority=priority, rank=rank)

    def _fits(self, job):
        idle = max(self.started, self.running + 1) - self.running - 1
        return (self.running < self.slots
                and self.reserved + job.memory + idle * _IDLE_WORKER_BYTES <= self.budget)

    def _next_job(self):
        if self._expired():
            return None
        while self.pending and self.pending[0].future.cancelled():
            heappop(self.pending).future.set_running_or_notify_cancel()
        if self.pending and not self.running and not self._fits(self.pending[0]):
            # A large case can fit once idle interpreters release their memory.
            # No worker has a live task while the pool is replaced.
            try:
                self._close_pool()
                self.pool = self._new_pool()
            except Exception as error:
                self.runtime.fail(f"Could not replace idle case workers: {error}")
                self.stop()
                return None
            self.started = 0
        return super()._next_job()

    def _submit_job(self, job):
        if self._expired():
            self._finish(job, result=TaskResult("unstarted"))
        else:
            if self.deadline is not None:
                job.call = (*job.call, self._work_marker(job))
            super()._submit_job(job)

    def _work_marker(self, job):
        return Path(self.directory.name, f"case-start-{job.key[2]}")

    def _deadline_outcome(self, job):
        return TaskResult("interrupted" if self._work_marker(job).is_file() else "unstarted")

    def _finish(self, job, *, result=None, error=None):
        finished = perf_counter()
        if isinstance(result, tuple):
            value, failed, stages, hits, _ = result
            if failed and isinstance(value.exception, InfrastructureFailure):
                self.runtime.fail(str(value.exception))
            if (self.deadline is not None and (finished >= self.deadline.cutoff
                    or failed and isinstance(value.exception, WorkDeadlineExceeded))):
                result = self._deadline_outcome(job)
                self.runtime._merge_process_case(stages, hits, result.status)
        elif isinstance(error, WorkDeadlineExceeded):
            result, error = self._deadline_outcome(job), None
        super()._finish(job, result=result, error=error)

    def _worker_failure(self, error):
        if self._stop_requested and isinstance(error, BrokenProcessPool):
            if self._interrupted_at_cutoff:
                return WorkDeadlineExceeded()
            return RuntimeError(_SHUT_DOWN)
        return super()._worker_failure(error)

    def _watch_cutoff(self):
        while not self._stop_cutoff_watch.is_set():
            remaining = self.deadline.remaining_work()
            if not remaining:
                self.interrupt(cutoff=True)
                return
            self._stop_cutoff_watch.wait(min(60., remaining))

    def interrupt(self, *, cutoff=False):
        with self._interrupt_lock:
            if self._interrupting or self._reaped:
                return
            self.stop()
            self.dispatcher.join()
            # The executor owns and reaps the worker handles. Python 3.12 and
            # 3.13 have no public API to enumerate or terminate those workers.
            workers = list((self.pool._processes or {}).values())
            if self.pool._broken or any(worker.exitcode not in (None, 0) for worker in workers):
                self.runtime.fail(_WORKER_DIED)
            self._interrupted_at_cutoff = cutoff
            self._interrupting = True
            for worker in workers:
                self._remember_worker_descendants(worker.pid)
                self._stop_live_worker(worker)
            for worker in workers:
                self._stop_worker_group(worker.pid)

    def _stop_live_worker(self, worker):
        # Recheck immediately before sending our signal. A worker might have
        # died while its subprocesses were being enumerated. The pool's
        # management thread can be reaping it while the exit code is unset.
        try:
            alive = psutil.Process(worker.pid).status() not in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD)
        except psutil.NoSuchProcess:
            alive = False
        except psutil.Error as error:
            self.runtime.fail(f"Could not inspect case worker {worker.pid} before stopping it: {error}")
            alive = True
        if not alive or worker.exitcode is not None:
            if not self._stop_requested or worker.exitcode not in (None, -signal.SIGTERM):
                self.runtime.fail(_WORKER_DIED)
            return
        self._stop_requested.add(worker.pid)
        try:
            if os.name == "posix":
                os.kill(worker.pid, signal.SIGKILL)
            else:
                worker.kill()
        except ProcessLookupError:
            self._stop_requested.discard(worker.pid)
            if not self._stop_requested or worker.exitcode != -signal.SIGTERM:
                self.runtime.fail(_WORKER_DIED)
        except OSError as error:
            self._stop_requested.discard(worker.pid)
            self.runtime.fail(f"Could not stop case worker {worker.pid}: {error}")

    def _remember_worker_descendants(self, pid):
        try:
            self._descendants.extend(psutil.Process(pid).children(recursive=True))
        except psutil.NoSuchProcess:
            pass
        except psutil.Error as error:
            self.runtime.fail(f"Could not inspect solvers of case worker {pid}: {error}")

    def _stop_worker_group(self, pid):
        if os.name != "posix":
            return False
        # The worker starts its own process group before it can run a solver.
        # That group can still exist after its leader crashes and is reaped.
        try:
            os.killpg(pid, signal.SIGKILL)
            return True
        except ProcessLookupError:
            return False
        except OSError as error:
            self.runtime.fail(f"Could not stop solvers of case worker {pid}: {error}")
            return True

    def _remember_orphaned_solvers(self, workers):
        groups = {worker.pid for worker in workers if self._stop_worker_group(worker.pid)}
        if not groups:
            return
        # Once a worker crashes, its solvers are reparented. Verify shutdown
        # using process group membership, which survives that reparenting.
        for process in psutil.process_iter():
            try:
                if os.getpgid(process.pid) in groups:
                    self._descendants.append(process)
            except ProcessLookupError:
                pass

    def _close_pool(self):
        workers = list((self.pool._processes or {}).values())
        for worker in workers:
            self._remember_worker_descendants(worker.pid)
        try:
            self.pool.shutdown(wait=True, cancel_futures=True)
        finally:
            self._remember_orphaned_solvers(workers)
            self._confirm_descendants_stopped()
        if any(worker.is_alive() for worker in workers):
            raise InfrastructureFailure("Could not confirm that all case workers exited")
        if not self._interrupting:
            if self.pool._broken or any(worker.exitcode != 0 for worker in workers):
                raise InfrastructureFailure(_WORKER_DIED)
            return
        # The executor sends SIGTERM to its remaining workers after the first
        # dies. Accept those exits only after confirming a worker we stopped
        # exited with the expected code.
        stop_code = -signal.SIGKILL if os.name == "posix" else -signal.SIGTERM
        stopped = {worker.pid for worker in workers
                   if worker.pid in self._stop_requested and worker.exitcode == stop_code}
        if workers and (not stopped or any(worker.pid not in stopped and worker.exitcode != -signal.SIGTERM
                                           for worker in workers)):
            raise InfrastructureFailure(_WORKER_DIED)

    def _confirm_descendants_stopped(self):
        until = perf_counter() + _KILLED_EXIT_SECONDS
        remaining = set(self._descendants)
        while remaining:
            for child in tuple(remaining):
                try:
                    if child.is_running() and child.status() != psutil.STATUS_ZOMBIE:
                        continue
                except psutil.NoSuchProcess:
                    pass
                remaining.remove(child)
            if remaining and perf_counter() >= until:
                raise InfrastructureFailure("Could not confirm that all case solvers exited")
            if remaining:
                sleep(.01)
        self._descendants.clear()

    def close(self, *, cutoff=False):
        with self._close_lock:
            if self._reaped:
                return
            self._stop_cutoff_watch.set()
            if self._cutoff_watch is not None:
                self._cutoff_watch.join()
            if cutoff or self.running:
                self.interrupt(cutoff=cutoff or self._expired())
            else:
                self.stop()
                self.dispatcher.join()
            with self._interrupt_lock:
                try:
                    try:
                        self._close_pool()
                        for ledger in Path(self.directory.name).glob("case-calls-*"):
                            self.runtime.solver_calls.update(ledger.read_text(encoding="ascii").splitlines())
                    finally:
                        self.directory.cleanup()
                except (OSError, psutil.Error, InfrastructureFailure) as error:
                    self.runtime.fail(f"Case worker cleanup failed: {error}")
                    self.runtime.check()
                finally:
                    self._reaped = True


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


def _initialize_screen_process(directory, deadline):
    isolate_worker_tree()
    _initialize_process_runtime(directory)
    _PROCESS_RUNTIME.screening = True
    _PROCESS_RUNTIME.deadline = deadline
    _PROCESS_RUNTIME._solver_call_path = Path(directory, f"case-calls-{os.getpid()}")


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


def _process_case(payload, state=None, entered=None):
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
            check_work_deadline()
            arguments = (value,) if state is None else (_shared(state), value)
            if entered is not None:
                check_work_deadline()
                try:
                    entered.touch()
                except OSError as error:
                    raise infrastructure_failure(f"Could not record case worker startup: {error}") from error
            result = fn(*arguments)
            check_work_deadline()
        failed = False
    except (Exception, WorkDeadlineExceeded) as error:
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
