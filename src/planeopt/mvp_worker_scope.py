"""Keep a screen worker's subprocesses inside its termination boundary."""

from multiprocessing import get_context
import os
import signal
import sys
from time import monotonic, sleep

import psutil


# A killed process normally exits at once. The wait ends as soon as it has.
WORKER_EXIT_SECONDS = 5


def screen_process_context():
    if os.name != "posix":
        return get_context("spawn")
    if not hasattr(os, "waitid") and sys.platform != "darwin":
        raise RuntimeError("POSIX screen workers require waitid with WNOWAIT")
    return _ScreenSpawnContext()


def _worker_exited(pid):
    if hasattr(os, "waitid"):
        return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    return _darwin_worker_exited(pid)


if sys.platform == "darwin" and not hasattr(os, "waitid"):
    # Python 3.12 does not expose Darwin's waitid. Use the same non-reaping
    # wait through libc. Match the leading fields of Darwin's siginfo_t and
    # reserve aligned space for its unused fields on 64-bit macOS.
    import ctypes
    import errno

    class _DarwinSiginfo(ctypes.Structure):
        _fields_ = [("signo", ctypes.c_int), ("error", ctypes.c_int), ("code", ctypes.c_int),
                    ("pid", ctypes.c_int), ("rest", ctypes.c_long * 14)]

    _darwin_waitid = ctypes.CDLL(None, use_errno=True).waitid
    _darwin_waitid.argtypes = (ctypes.c_int, ctypes.c_uint, ctypes.POINTER(_DarwinSiginfo), ctypes.c_int)
    _darwin_waitid.restype = ctypes.c_int
    _DARWIN_P_PID = 1
    _DARWIN_WEXITED = 0x04
    _DARWIN_WNOWAIT = 0x20

    def _darwin_worker_exited(pid):
        info = _DarwinSiginfo()
        while _darwin_waitid(_DARWIN_P_PID, pid, ctypes.byref(info), _DARWIN_WEXITED | os.WNOHANG | _DARWIN_WNOWAIT):
            error = ctypes.get_errno()
            if error != errno.EINTR:
                raise OSError(error, os.strerror(error))
        return info.pid == pid


def _group_has_live_solvers(group):
    for pid in psutil.pids():
        if pid == group:
            continue
        try:
            if (os.getpgid(pid) == group and
                    psutil.Process(pid).status() not in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD)):
                return True
        except (ProcessLookupError, psutil.NoSuchProcess):
            pass
    return False


if os.name == "posix":
    from multiprocessing.connection import wait
    from multiprocessing.context import SpawnContext, SpawnProcess
    from multiprocessing.popen_spawn_posix import Popen
    from threading import Lock

    class _ScreenWorkerHandle(Popen):
        def __init__(self, process_obj, cleanup_deadline):
            self._reap_lock = Lock()
            self._cleanup_deadline = cleanup_deadline
            self.cleanup_error = None
            super().__init__(process_obj)

        def _has_exited(self):
            try:
                return _worker_exited(self.pid)
            except ChildProcessError as error:
                # If another waiter has consumed the exit, the numeric ID
                # no longer identifies any process or group we can signal.
                self.cleanup_error = error
                self.returncode = 1
                return True

        def poll(self, flag=os.WNOHANG):
            with self._reap_lock:
                if self.returncode is None and self._has_exited():
                    if self.returncode is None:
                        try:
                            self._stop_solvers()
                        except (OSError, psutil.Error) as error:
                            self.cleanup_error = error
                        return super().poll()
                return self.returncode

        def wait(self, timeout=None):
            # The executor can still stop a live worker while waiting for it.
            # EOF can precede the kernel making the child waitable.
            until = None if timeout is None else monotonic() + timeout
            while (code := self.poll()) is None:
                remaining = None if until is None else max(0., until - monotonic())
                if remaining == 0. or not wait([self.sentinel], remaining):
                    return None
                sleep(.001)
            return code

        def _send_signal(self, sig, requested=None):
            # CPython's executor can call terminate() while the scheduler
            # interrupts or polls. This lock covers every waitpid and signal
            # on this child, so its PID cannot be reused under the syscall.
            with self._reap_lock:
                if self.returncode is not None or self._has_exited():
                    return False
                if requested is not None:
                    # A process can already be a zombie before waitid marks
                    # it waitable. Avoid recording that death as our stop.
                    try:
                        if psutil.Process(self.pid).status() in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD):
                            return False
                    except psutil.NoSuchProcess:
                        return False
                    requested.add(self.pid)
                try:
                    os.kill(self.pid, sig)
                except OSError:
                    if requested is not None:
                        requested.discard(self.pid)
                    raise
                return True

        def _stop_solvers(self):
            # setsid() gives the worker a private group with its own PID.
            # While the terminated worker is still our unreaped child, no
            # new group can acquire that ID. Its solvers may be reparented.
            # Signal before enumerating. A launcher can fork and exit
            # between the process listing and its status check.
            while True:
                try:
                    os.killpg(self.pid, signal.SIGKILL)
                except ProcessLookupError:
                    return
                if not _group_has_live_solvers(self.pid):
                    return
                if monotonic() >= self._cleanup_deadline():
                    raise TimeoutError(f"Could not confirm that the solvers of case worker {self.pid} exited")
                sleep(.01)

    class _ScreenWorkerProcess(SpawnProcess):
        @staticmethod
        def _Popen(process_obj):
            # Only the parent's handle needs the pool-wide cleanup deadline.
            deadline = process_obj._cleanup_deadline
            del process_obj._cleanup_deadline
            return _ScreenWorkerHandle(process_obj, deadline)

        def stop_if_running(self, requested):
            return self._popen._send_signal(signal.SIGKILL, requested)

        @property
        def cleanup_error(self):
            return self._popen.cleanup_error

    class _ScreenSpawnContext(SpawnContext):
        def __init__(self):
            self._cleanup_lock = Lock()
            self._cleanup_until = None

        def Process(self, *args, **kwargs):
            worker = _ScreenWorkerProcess(*args, **kwargs)
            worker._cleanup_deadline = self._cleanup_deadline
            return worker

        def _cleanup_deadline(self):
            with self._cleanup_lock:
                if self._cleanup_until is None:
                    self._cleanup_until = monotonic() + WORKER_EXIT_SECONDS
                return self._cleanup_until


def isolate_worker_tree():
    if os.name == "posix":
        os.setsid()
    elif os.name == "nt":
        _assign_windows_job()


def _assign_windows_job():
    # The worker holds the sole, noninheritable job handle. Its normal or
    # forced exit closes the handle and terminates every process in the job.
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
            ("limit_flags", wintypes.DWORD), ("minimum_working_set", ctypes.c_size_t),
            ("maximum_working_set", ctypes.c_size_t), ("active_process_limit", wintypes.DWORD),
            ("affinity", ctypes.c_size_t), ("priority_class", wintypes.DWORD),
            ("scheduling_class", wintypes.DWORD),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("basic", BasicLimits), ("io_counters", ctypes.c_ulonglong * 6),
            ("process_memory_limit", ctypes.c_size_t), ("job_memory_limit", ctypes.c_size_t),
            ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.GetCurrentProcess.argtypes = ()
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL

    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = ExtendedLimits()
    limits.basic.limit_flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    extended_limit_information = 9
    if (not kernel.SetInformationJobObject(job, extended_limit_information, ctypes.byref(limits), ctypes.sizeof(limits))
            or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        error = ctypes.WinError(ctypes.get_last_error())
        kernel.CloseHandle(job)
        raise error
