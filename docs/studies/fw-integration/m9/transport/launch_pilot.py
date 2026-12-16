"""Start the isolated stock pilot only after a valid sibling resource sample."""

from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
from pathlib import Path
import signal
import socket
from subprocess import Popen, TimeoutExpired
import sys
from time import monotonic, sleep


HERE = Path(__file__).resolve().parent
SCHEMA = "fw-m9-resource-sample-v1"
THREADS = dict.fromkeys(("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "BLIS_NUM_THREADS",
                         "NUMEXPR_NUM_THREADS", "NUMBA_NUM_THREADS"), "1")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def capture_rows(path):
    if not path.exists():
        return []
    data = path.read_bytes()
    return [json.loads(line) for line in data.split(b"\n")[:-1]]


def initial_sample(rows, pilot_pid, observer_cpu):
    if not rows:
        return False
    header = rows[0]
    root, = header["roots"]
    require(header["schema"] == SCHEMA and header["record"] == "header" and header["budget_mib"] == 12288
            and header["observer_affinity_cpus"] == [observer_cpu] and root["pid"] == pilot_pid
            and type(root["start_ticks"]) is int and root["start_ticks"] > 0,
            "Resource observer initialized with the wrong schema, root, budget or affinity")
    previous = header["monotonic_origin_ns"]
    for sample in rows[1:]:
        if sample["record"] == "end":
            raise ValueError("Resource observer ended before pilot dispatch")
        start, finish = sample["started_monotonic_ns"], sample["finished_monotonic_ns"]
        require(sample["record"] == "sample" and type(start) is int and type(finish) is int
                and previous <= start <= finish and sample["observer_in_sampled_tree"] is False
                and sample["roots"] == [root | {"state": "present"}],
                "Invalid resource sample clock or pilot root")
        previous = finish
        if sample["complete_sample"] is not True or sample["scan_complete"] is not True:
            continue
        observed_roots = [row for row in sample["processes"] if row["relation"] == "root"]
        if len(observed_roots) != 1:
            continue
        observed, = observed_roots
        if (all(observed[key] == value for key, value in root.items()) and observed["identity_verified"] is True
                and observed["affinity_cpu_ranges"] == [[0, 7]] and sample["host"]["available_mib"] is not None):
            return True
    return False


def await_sample(pilot, observer, path, observer_cpu, *, timeout=15., clock=monotonic, pause=sleep):
    deadline = clock() + timeout
    while clock() < deadline:
        require(pilot.poll() is None and observer.poll() is None, "Pilot or resource observer exited before release")
        if initial_sample(capture_rows(path), pilot.pid, observer_cpu):
            require(observer.poll() is None, "Resource observer exited before release")
            return
        pause(.05)
    raise ValueError("No validated initial resource sample before the pilot startup deadline")


@contextmanager
def launch_gate(fd):
    """Receive the live observer's Linux process descriptor through the private launch socket."""
    from select import POLLIN, poll

    with socket.socket(fileno=fd) as gate:
        message, descriptors, flags, _ = socket.recv_fds(gate, 1, 1)
    try:
        require(message == b"G" and len(descriptors) == 1 and not flags & socket.MSG_CTRUNC,
                "Pilot release requires the running resource observer")
        pidfd, = descriptors
        os.set_inheritable(pidfd, False)
        listener = poll()
        listener.register(pidfd, POLLIN)

        def check():
            require(not listener.poll(0), "Resource observer ended before pilot dispatch")

        check()
        yield check
    finally:
        for handle in descriptors:
            os.close(handle)


def stop(process, *, grace_s=15):
    if process is None or process.poll() is not None:
        return
    process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=grace_s)
    except TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)


def observed_cleanup(path):
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 8192))
        data = stream.read()
    require(data.endswith(b"\n"), "Resource observer did not flush its terminal evidence")
    end = json.loads(data.splitlines()[-1])
    require(end["record"] == "end" and end["state"] == "tracked_processes_absent",
            "Resource observer did not confirm all tracked pilot processes exited")


def tracked_descendants(path, pilot_pid):
    if not path.exists():
        return set()
    with path.open("rb") as stream:
        first = stream.readline()
        if not first.endswith(b"\n"):
            return set()
        header = json.loads(first)
        root, = header["roots"]
        require(header["schema"] == SCHEMA and root["pid"] == pilot_pid,
                "Cannot identify pilot descendants from an unrelated resource stream")
        identities = set()
        for line in stream:
            if not line.endswith(b"\n"):
                break
            row = json.loads(line)
            if row["record"] == "sample" and not row["observer_in_sampled_tree"]:
                identities.update((item["pid"], item["start_ticks"]) for item in row["processes"]
                                  if item["pid"] != pilot_pid and item["relation"] in
                                  {"descendant", "previously_seen_descendant"} and item["identity_verified"])
        return identities


def start_ticks(pid):
    value = (Path("/proc") / str(pid) / "stat").read_text(errors="replace")
    return int(value.rsplit(")", 1)[1].split()[19])


def stop_tracked(path, pilot_pid):
    """On abnormal exit, signal only descendants with observer-verified kernel identities."""
    from select import POLLIN, poll

    listener = poll()
    handles = set()
    try:
        for pid, ticks in tracked_descendants(path, pilot_pid):
            try:
                if start_ticks(pid) != ticks:
                    continue
                handle = os.pidfd_open(pid)
                verified = False
                try:
                    verified = start_ticks(pid) == ticks
                finally:
                    if not verified:
                        os.close(handle)
                if not verified:
                    continue
                handles.add(handle)
                listener.register(handle, POLLIN)
                signal.pidfd_send_signal(handle, signal.SIGTERM)
            except (FileNotFoundError, ProcessLookupError):
                continue
        deadline = monotonic() + 2
        while handles and monotonic() < deadline:
            for handle, _ in listener.poll(100):
                listener.unregister(handle)
                handles.remove(handle)
                os.close(handle)
        for handle in handles:
            try:
                signal.pidfd_send_signal(handle, signal.SIGKILL)
            except ProcessLookupError:
                pass
    finally:
        for handle in handles:
            os.close(handle)


def supervise(args, script, controller_args, gate_flag, *, controller_grace_s=15):
    """Supervise one fixed controller and its sibling resource observer."""
    require(sys.platform == "linux" and hasattr(os, "pidfd_open"), "The guarded launcher requires Linux pidfd support")
    require(0 <= args.observer_cpu and args.observer_cpu not in range(8), "Reserve the observer CPU outside 0–7")
    require(args.disk_tmp.is_absolute() and args.disk_tmp.is_dir(), "Provide a private absolute disk-backed TMPDIR")
    require(not args.output.exists() and not args.samples.exists(), "Use fresh private capture and sample paths")
    env = os.environ | THREADS | {"TMPDIR": str(args.disk_tmp)}
    pilot = observer = None
    clean = False

    def interrupt(*_):
        raise KeyboardInterrupt

    original_term = signal.signal(signal.SIGTERM, interrupt)
    try:
        parent, child = socket.socketpair()
        with parent, child:
            fd = child.fileno()
            python = sys.executable
            pilot = Popen(["taskset", "-c", "0-7", python, "-I", "-B", str(script), *controller_args,
                           gate_flag, str(fd)], env=env, pass_fds=(fd,), start_new_session=True)
            child.close()
            observer = Popen(["taskset", "-c", str(args.observer_cpu), python, "-I", "-B",
                              str(HERE.parent / "resources" / "sample.py"), "capture", "--root", str(pilot.pid),
                              "--output", str(args.samples), "--interval", "0.5"], env=env, start_new_session=True)
            pidfd = os.pidfd_open(observer.pid)
            try:
                await_sample(pilot, observer, args.samples, args.observer_cpu)
                socket.send_fds(parent, [b"G"], [pidfd])
            finally:
                os.close(pidfd)
        while pilot.poll() is None:
            require(observer.poll() is None or pilot.poll() is not None, "Resource observer exited during the request")
            sleep(.1)
        require(observer.wait(timeout=30) == 0, "Resource observer process failed")
        observed_cleanup(args.samples)
        clean = True
        require(pilot.returncode == 0, f"Controller process exited with status {pilot.returncode}")
    finally:
        try:
            stop(pilot, grace_s=controller_grace_s)
        finally:
            try:
                if not clean and pilot is not None:
                    stop_tracked(args.samples, pilot.pid)
            finally:
                try:
                    stop(observer)
                finally:
                    signal.signal(signal.SIGTERM, original_term)


def launch(args):
    supervise(args, HERE / "persistent_mcp.py",
              ["--pilot", str(args.plan), str(args.output), "--expected-plan-sha256", args.expected_plan_sha256],
              "--pilot-gate-fd")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--expected-plan-sha256", required=True)
    parser.add_argument("--observer-cpu", type=int, required=True)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--disk-tmp", type=Path, required=True)
    launch(parser.parse_args())


if __name__ == "__main__":
    main()
