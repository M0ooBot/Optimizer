"""Keep an installed readback client and its detached Linux server under one guard."""

from contextlib import contextmanager
import ctypes
import json
import os
from pathlib import Path
import signal
import subprocess
from time import monotonic, sleep


STOP = False


def children():
    pid = os.getpid()
    return {int(value) for value in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()}


@contextmanager
def subreaper():
    """Adopt any MCP server that started in a separate session and survived its client."""
    if children() or not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        raise ValueError("An isolated Linux descendant guard is required")
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    previous = ctypes.c_int()
    if prctl(37, ctypes.byref(previous), 0, 0, 0) != 0 or prctl(36, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "Cannot start descendant guard")
    try:
        yield
    finally:
        if prctl(36, previous.value, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "Cannot restore descendant guard")


def end_leader(process):
    if process.poll() is not None:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=3)
            return
        except subprocess.TimeoutExpired:
            continue
    raise ValueError("Readback client cleanup unconfirmed")


def end_adopted(journal):
    deadline = monotonic() + 6
    signalled = set()
    while pids := children():
        for pid in pids:
            try:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    journal("adopted_reaped", pid=pid)
                    continue
                fd = os.pidfd_open(pid)
                try:
                    sig = signal.SIGKILL if monotonic() >= deadline - 3 else signal.SIGTERM
                    if (pid, sig) not in signalled:
                        signal.pidfd_send_signal(fd, sig)
                        journal("adopted_signalled", pid=pid, signal=sig.name)
                        signalled.add((pid, sig))
                finally:
                    os.close(fd)
            except (ChildProcessError, ProcessLookupError):
                continue
        if monotonic() >= deadline and children():
            raise ValueError("Readback descendant cleanup unconfirmed")
        sleep(0.05)
    return bool(signalled)


def run_child(command, label, output, env, verify_holder, *, timeout=120):
    with subreaper(), (output / f"{label}.stdout").open("xb") as stdout, (
            output / f"{label}.stderr").open("xb") as stderr, (
            output / f"{label}-process.jsonl").open("x", encoding="utf-8") as trace:

        def journal(event, **details):
            trace.write(json.dumps({"event": event, **details}, sort_keys=True) + "\n")
            trace.flush()

        if STOP:
            raise InterruptedError("Readback cancelled before dispatch")
        verify_holder()
        deadline = monotonic() + timeout
        process = None
        try:
            if STOP:
                raise InterruptedError("Readback cancelled before dispatch")
            process = subprocess.Popen(command, cwd=output, env=env, stdin=subprocess.DEVNULL,
                                       stdout=stdout, stderr=stderr, start_new_session=True)
            fields = Path(f"/proc/{process.pid}/stat").read_text().rsplit(") ", 1)[1].split()
            journal("started", pid=process.pid, start_ticks=int(fields[19]))
            while process.poll() is None:
                if STOP:
                    raise InterruptedError("Readback cancelled")
                verify_holder()
                if monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, timeout)
                sleep(0.1)
        finally:
            mask = signal.pthread_sigmask(signal.SIG_BLOCK, (signal.SIGINT, signal.SIGTERM))
            try:
                cleanup_events = []
                try:
                    if process is not None:
                        end_leader(process)
                finally:
                    adopted = end_adopted(lambda event, **details: cleanup_events.append((event, details)))
                for event, details in cleanup_events:
                    journal(event, **details)
                journal("clean", returncode=None if process is None else process.returncode, adopted_signalled=adopted)
            except (OSError, ValueError):
                journal("cleanup_unconfirmed")
                raise
            finally:
                signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        verify_holder()
        if STOP:
            raise InterruptedError("Readback cancelled during cleanup")
        if process.returncode != 0 or adopted:
            raise ValueError("Readback child failed or left a live descendant")


def install_interrupt_handler():
    def interrupted(_sig, _frame):
        global STOP
        STOP = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, interrupted)
