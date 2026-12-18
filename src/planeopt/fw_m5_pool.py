"""Request-scoped Linux workers with bounded admission and process tree cleanup."""

from concurrent.futures import Future
from contextlib import suppress
import ctypes
from dataclasses import dataclass
import multiprocessing as mp
import os
from pathlib import Path
import pickle
import select
import signal
from tempfile import TemporaryDirectory
from threading import Condition, Lock, Thread
from time import perf_counter, sleep
from traceback import format_exc

import psutil


def memory_capacity_mib():
    """Bound host availability by the current Linux cgroup when it has a cap."""
    memory = psutil.virtual_memory()
    total, available = memory.total, memory.available
    group = Path("/sys/fs/cgroup")
    with suppress(OSError, ValueError, StopIteration):
        relative = next(line[3:] for line in Path("/proc/self/cgroup").read_bytes().split(b"\n")
                        if line.startswith(b"0::"))
        group = group / os.fsdecode(relative.lstrip(b"/"))
        limit_text = (group / "memory.max").read_text(encoding="ascii").strip()
        if limit_text != "max":
            limit = int(limit_text)
            used = int((group / "memory.current").read_text(encoding="ascii"))
            total = min(total, limit)
            available = min(available, max(0, limit-used))
    return total // 2**20, available // 2**20


class WorkerFailure(RuntimeError):
    """An infrastructure failure that invalidates publication."""


class ReservationError(ValueError):
    """A job cannot fit in an otherwise empty pool."""


@dataclass
class _Job:
    key: object
    operation: str
    args: tuple
    memory_mib: int
    cpus: int
    priority: int
    submitted: float
    future: Future


def _subreaper(flag):
    if ctypes.CDLL(None, use_errno=True).prctl(36, int(flag), 0, 0, 0):
        raise OSError(ctypes.get_errno(), "Cannot configure Linux child reaping")


def _get_subreaper():
    value = ctypes.c_int()
    if ctypes.CDLL(None, use_errno=True).prctl(37, ctypes.byref(value), 0, 0, 0):
        raise OSError(ctypes.get_errno(), "Cannot read Linux child reaping mode")
    return value.value


# Linux makes the child subreaper a property of the whole service process.
# Keep it enabled until the last overlapping pool has drained its groups.
_reaper_lock = Lock()
_reaper_users = 0
_previous_reaper = None


def _acquire_reaper():
    global _reaper_users, _previous_reaper
    with _reaper_lock:
        if not _reaper_users:
            _previous_reaper = _get_subreaper()
            _subreaper(True)
        _reaper_users += 1


def _release_reaper():
    global _reaper_users
    with _reaper_lock:
        _reaper_users -= 1
        if not _reaper_users:
            _subreaper(_previous_reaper)


def _invoke(path, operations, initializer, args, operation, values):
    try:
        if initializer is not None:
            initializer(*args)
        result = True, operations[operation](*values)
    except BaseException:
        result = False, format_exc()
    with path.open("wb") as output:
        pickle.dump((os.getpid(), *result), output, protocol=pickle.HIGHEST_PROTOCOL)


def _guard(service_pid):
    slot_pid = os.getpid()
    service = os.pidfd_open(service_pid)
    slot = os.pidfd_open(slot_pid)
    read_end, write_end = os.pipe()
    guardian = os.fork()
    if guardian:
        os.close(read_end)
        os.close(service)
        os.close(slot)
        return guardian, write_end
    os.close(write_end)
    try:
        monitor = select.poll()
        for descriptor in (read_end, service, slot):
            monitor.register(descriptor, select.POLLIN)
        triggered = {descriptor for descriptor, _ in monitor.poll()}
        if triggered != {read_end} or os.read(read_end, 1) != b"x":
            os.killpg(slot_pid, signal.SIGKILL)
    finally:
        os._exit(0)


def _context(connection, operations, initializer, args):
    initializer(*args)
    while (request := connection.recv()) is not None:
        path, operation, values = request
        _invoke(path, operations, None, (), operation, values)
        connection.send(True)


def _slot(connection, operations, initializer, args, retained, service_pid):
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    os.setsid()
    guardian, release = _guard(service_pid)
    connection.send(os.getpid())
    context = mp.get_context("fork")
    worker = None
    worker_pipe = None

    def retire():
        nonlocal worker, worker_pipe
        if worker is None:
            return
        worker_pipe.send(None)
        worker.join()
        code = worker.exitcode
        worker.close()
        worker_pipe.close()
        worker = worker_pipe = None
        if code:
            raise WorkerFailure(f"Retained worker exited with code {code}")

    while (request := connection.recv()) is not None:
        if request == "reset":
            retire()
            connection.send(("reset", None))
            continue
        path = request
        data = path.with_suffix(".request")
        with data.open("rb") as source:
            operation, values = pickle.load(source)
        data.unlink()
        if retained:
            if worker is None:
                worker_pipe, child = context.Pipe()
                worker = context.Process(target=_context, args=(child, operations, initializer, args))
                worker.start()
                child.close()
            connection.send(("worker", worker.pid))
            worker_pipe.send((path, operation, values))
            while not worker_pipe.poll(.05):
                if not worker.is_alive():
                    raise WorkerFailure(f"Retained worker exited with code {worker.exitcode}")
            worker_pipe.recv()
        else:
            worker = context.Process(target=_invoke, args=(path, operations, initializer, args, operation, values))
            worker.start()
            connection.send(("worker", worker.pid))
            worker.join()
            code = worker.exitcode
            worker.close()
            worker = None
            if code:
                raise WorkerFailure(f"Fresh worker exited with code {code}")
        connection.send(("finish", None))
    retire()
    os.write(release, b"x")
    os.close(release)
    os.waitpid(guardian, 0)


class RequestPool:
    """Each slot owns a Linux process group. Jobs never survive request failure."""

    def __init__(self, operations, initializer, args, *, workers, cpu_slots, memory_mib,
                 retained=True, cutoff=None, work_dir=None):
        if not (1 <= workers <= cpu_slots <= len(os.sched_getaffinity(0)) and memory_mib > 0):
            raise ValueError("Invalid request worker, CPU or memory capacity")
        self.cpu_slots = cpu_slots
        self.host_total_mib, self.initial_available_mib = memory_capacity_mib()
        self.memory_mib = min(memory_mib, self.host_total_mib)
        self._physical_waiting = set()
        self.cutoff = cutoff
        self.events = []
        self.peak_rss_bytes = 0
        self.peak_idle_rss_bytes = 0
        self._condition = Condition()
        self._jobs = {}
        self._waiting = []
        self._running = {}
        self._resident = {}
        self._resetting = set()
        self._retained = retained
        self._slots = []
        self._serial = 0
        self._stop = False
        self._failure = None
        self._directory = TemporaryDirectory(prefix="fw-m5-pool-", dir=work_dir)
        _acquire_reaper()
        try:
            context = mp.get_context("fork")
            for _ in range(workers):
                parent, child = context.Pipe()
                process = context.Process(target=_slot, args=(child, operations, initializer, args, retained, os.getpid()))
                process.start()
                child.close()
                self._slots.append((process, parent))
                if not parent.poll(5) or parent.recv() != process.pid:
                    raise WorkerFailure("No worker process-group handshake")
            self._dispatcher = Thread(target=self._drive, name="fw-m5-dispatch")
            self._dispatcher.start()
        except BaseException:
            self._close(cancel=True)
            raise

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        self.shutdown(cancel=kind is not None)

    def _event(self, event, **details):
        self.events.append(dict(event=event, at=perf_counter(), **details))

    def submit(self, key, operation, *args, memory_mib, cpus=1, priority=0):
        if not (0 < memory_mib <= self.memory_mib and 0 < cpus <= self.cpu_slots):
            raise ReservationError(f"{key} cannot fit alone ({memory_mib} MiB, {cpus} CPUs)")
        with self._condition:
            if self._stop or self._failure:
                raise self._failure or WorkerFailure("Pool is closing")
            if key in self._jobs:
                self._event("pool_attach", job=str(key))
                return self._jobs[key].future
            job = _Job(key, operation, args, memory_mib, cpus, priority, perf_counter(), Future())
            self._jobs[key] = job
            self._waiting.append(job)
            self._event("pool_submit", job=str(key), memory_mib=memory_mib, cpus=cpus)
            self._condition.notify()
            return job.future

    def _admit(self, usage):
        memory = sum(max(job.memory_mib, usage.get(index, 0)) for index, (job, _) in self._running.items())
        cpus = sum(job.cpus for job, _ in self._running.values())
        idle = {index for index in range(len(self._slots)) if index not in self._running}
        if not self._waiting:
            return
        _, available = memory_capacity_mib()
        outstanding = sum(max(0, job.memory_mib-usage.get(index, 0))
                          for index, (job, _) in self._running.items())
        while idle - self._resetting and self._waiting:
            job = min(self._waiting, key=lambda item: (item.priority, item.submitted))
            if memory + job.memory_mib > self.memory_mib or cpus + job.cpus > self.cpu_slots:
                break
            # Prefer the most expensive resident context. Its memory now belongs
            # to the active reservation rather than the idle headroom.
            index = max(idle - self._resetting, key=lambda item: (usage.get(item, 0), -item))
            claimed = max(job.memory_mib, usage.get(index, 0))
            headroom = sum(usage.get(other, 0) for other in idle - {index})
            if memory + claimed + headroom > self.memory_mib:
                candidates = [other for other in idle - self._resetting
                              if usage.get(other, 0) and (other != index or claimed > job.memory_mib)]
                if candidates:
                    reset = max(candidates, key=usage.get)
                    self._slots[reset][1].send("reset")
                    self._resetting.add(reset)
                    self._event("pool_reset_requested", slot_pid=self._slots[reset][0].pid,
                                resident_memory_mib=usage[reset], waiting_job=str(job.key))
                break
            new_claim = max(0, job.memory_mib-usage.get(index, 0))
            if outstanding + new_claim > available:
                if job.key not in self._physical_waiting:
                    self._physical_waiting.add(job.key)
                    self._event("pool_wait_host_memory", job=str(job.key), available_memory_mib=available,
                                outstanding_memory_mib=outstanding, additional_memory_mib=new_claim)
                break
            self._physical_waiting.discard(job.key)
            self._waiting.remove(job)
            if not job.future.set_running_or_notify_cancel():
                del self._jobs[job.key]
                continue
            idle.remove(index)
            memory += claimed
            outstanding += new_claim
            cpus += job.cpus
            self._serial += 1
            path = Path(self._directory.name) / str(self._serial)
            self._running[index] = job, path
            process, pipe = self._slots[index]
            self._event("pool_start", job=str(job.key), slot_pid=process.pid,
                        queue_wait_s=perf_counter()-job.submitted, idle_memory_mib=headroom,
                        reserved_memory_mib=memory, reserved_cpus=cpus, total_accounted_memory_mib=memory+headroom,
                        available_host_memory_mib=available, outstanding_host_memory_mib=outstanding)
            with path.with_suffix(".request").open("wb") as output:
                pickle.dump((job.operation, job.args), output, protocol=pickle.HIGHEST_PROTOCOL)
            pipe.send(path)

    def _tick(self):
        total_rss = 0
        for index, (process, pipe) in enumerate(self._slots):
            if not process.is_alive():
                raise WorkerFailure(f"Worker slot {process.pid} exited with code {process.exitcode}")
            root = psutil.Process(process.pid)
            for child in [root, *root.children(recursive=True)]:
                with suppress(psutil.NoSuchProcess):
                    total_rss += child.memory_info().rss
            while pipe.poll():
                event, pid = pipe.recv()
                if event == "worker":
                    self._resident[index] = pid
                    continue
                if event == "reset":
                    self._resetting.remove(index)
                    self._resident.pop(index, None)
                    self._event("pool_reset", slot_pid=process.pid, reason="idle memory pressure")
                    continue
                job, path = self._running[index]
                with path.open("rb") as source:
                    pid, passed, result = pickle.load(source)
                path.unlink()
                if not passed:
                    raise WorkerFailure(result)
                del self._running[index]
                del self._jobs[job.key]
                if not self._retained:
                    self._resident.pop(index, None)
                self._event("pool_finish", job=str(job.key), slot_pid=process.pid, worker_pid=pid)
                job.future.set_result(result)
        usage = {}
        for index, pid in self._resident.items():
            with suppress(psutil.NoSuchProcess):
                worker = psutil.Process(pid)
                rss = 0
                for process in [worker, *worker.children(recursive=True)]:
                    with suppress(psutil.NoSuchProcess):
                        rss += process.memory_info().rss
                usage[index] = (rss + 2**20-1)//2**20
        idle_rss = sum(mib for index, mib in usage.items() if index not in self._running) * 2**20
        self.peak_rss_bytes = max(self.peak_rss_bytes, total_rss)
        self.peak_idle_rss_bytes = max(self.peak_idle_rss_bytes, idle_rss)
        if self.cutoff is not None and perf_counter() >= self.cutoff:
            raise TimeoutError("Request worker deadline expired")
        self._admit(usage)

    def _drive(self):
        with self._condition:
            try:
                while not self._stop:
                    self._tick()
                    self._condition.wait(.02)
            except BaseException as error:
                self._failure = error
                for job in self._jobs.values():
                    if not job.future.done():
                        job.future.set_exception(error)
                self._condition.notify_all()

    def _cleanup(self, *, cancel):
        if not cancel:
            for process, pipe in self._slots:
                if process.is_alive():
                    pipe.send(None)
        until = perf_counter() + (0 if cancel else 2)
        failure = False
        for process, pipe in self._slots:
            pid = process.pid
            process.join(max(0., until-perf_counter()))
            try:
                os.killpg(pid, 0)
            except ProcessLookupError:
                pass
            else:
                failure = True
                with suppress(ProcessLookupError):
                    os.killpg(pid, signal.SIGKILL)
            if process.is_alive():
                process.kill()
            process.join(2)
            if process.is_alive():
                raise WorkerFailure(f"Failed to stop slot {pid}")
            failure |= process.exitcode != 0
            pipe.close()
            process.close()
            # Reap descendants orphaned by killing the slot and its entire group.
            reap_until = perf_counter() + 2
            while True:
                with suppress(ChildProcessError):
                    os.waitpid(-pid, os.WNOHANG)
                try:
                    os.killpg(pid, 0)
                except ProcessLookupError:
                    break
                if perf_counter() >= reap_until:
                    raise WorkerFailure(f"Process group {pid} survived cleanup")
                sleep(.01)
        self._event("pool_cleanup", interrupted=cancel, forced=failure)
        if failure and not cancel:
            raise WorkerFailure("Worker slot required forced cleanup")

    def _close(self, *, cancel):
        try:
            self._cleanup(cancel=cancel)
        finally:
            try:
                self._directory.cleanup()
            finally:
                _release_reaper()

    def shutdown(self, *, cancel=False):
        with self._condition:
            if self._stop:
                return
            unfinished = bool(self._jobs)
            self._stop = True
            self._condition.notify()
        self._dispatcher.join()
        try:
            self._close(cancel=cancel or unfinished or self._failure is not None)
        finally:
            for job in self._jobs.values():
                if not job.future.done():
                    job.future.set_exception(WorkerFailure("Request cancelled"))
        if not cancel and self._failure:
            raise self._failure
        if not cancel and unfinished:
            raise WorkerFailure("Request closed with unfinished work")
