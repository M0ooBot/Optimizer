"""Supervise one ordinary M7 stock campaign and its resource observer."""

from argparse import ArgumentParser
from math import isfinite
from pathlib import Path
import os
import signal
import socket
from subprocess import Popen
import sys
from time import monotonic, sleep


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import launch_pilot as guard  # noqa: E402
from candidate_mcp import approved_inputs, filesystem_kind  # noqa: E402


def initial_sample(rows, controller_pid, observer_cpu, affinity):
    if not rows:
        return False
    header, *samples = rows
    root, = header["roots"]
    guard.require(header["schema"] == guard.SCHEMA and header["record"] == "header"
                  and header["budget_mib"] == 12288 and header["interval_ns"] == 500_000_000
                  and header["observer_affinity_cpus"] == [observer_cpu] and root["pid"] == controller_pid
                  and type(root["start_ticks"]) is int and root["start_ticks"] > 0,
                  "Resource observer did not bind the approved controller, CPU or budget")
    previous = header["monotonic_origin_ns"]
    for sample in samples:
        started, finished = sample["started_monotonic_ns"], sample["finished_monotonic_ns"]
        guard.require(sample["record"] == "sample" and type(started) is int and type(finished) is int
                      and previous <= started <= finished and sample["observer_in_sampled_tree"] is False
                      and sample["roots"] == [root | {"state": "present"}],
                      "Resource sample ended before release or did not bind the controller clock and identity")
        previous = finished
        available = sample["host"]["available_mib"]
        if (sample["complete_sample"] is True and sample["scan_complete"] is True
                and type(available) in (int, float) and isfinite(available) and available > 0):
            for row in sample["processes"]:
                if (row["relation"] == "root" and row["identity_verified"] is True
                        and all(row[key] == value for key, value in root.items())
                        and row["affinity_cpu_ranges"] == [[affinity[0], affinity[-1]]]):
                    return True
    return False


def await_sample(controller, observer, samples, observer_cpu, affinity):
    deadline = monotonic() + 15
    while monotonic() < deadline:
        guard.require(controller.poll() is None and observer.poll() is None,
                      "Controller or resource observer exited before release")
        if initial_sample(guard.capture_rows(samples), controller.pid, observer_cpu, affinity):
            guard.require(controller.poll() is None and observer.poll() is None,
                          "Controller or resource observer exited before release")
            return
        sleep(.05)
    raise ValueError("No valid initial resource sample before the startup deadline")


def launch(args):
    validate_plan, _ = approved_inputs()
    _, plan, _, _ = validate_plan(args.plan, args.expected_plan_sha256)
    affinity = plan["cpu_affinity"]
    guard.require(sys.platform == "linux" and hasattr(os, "pidfd_open"), "Use a reviewed Linux deployment")
    guard.require(args.observer_cpu not in affinity and args.observer_cpu in os.sched_getaffinity(0)
                  and set(affinity) <= os.sched_getaffinity(0), "Supervisor needs the reviewed controller and observer CPUs")
    guard.require(args.disk_tmp.is_absolute() and args.disk_tmp.is_dir()
                  and all(not path.exists() and not path.is_symlink() for path in (args.output, args.samples)),
                  "Use a private temporary directory and fresh capture paths")
    paths = (args.disk_tmp, args.samples.parent, args.output.parent)
    guard.require(all(filesystem_kind(path.resolve(strict=True)) in {"ext4", "xfs", "btrfs"} for path in paths),
                  "Private temporary files, resource samples, and capture output require WSL disk storage")
    env = os.environ | guard.THREADS | {"TMPDIR": str(args.disk_tmp)}
    controller = observer = None
    clean = False

    def interrupt(*_):
        raise KeyboardInterrupt

    original_term = signal.signal(signal.SIGTERM, interrupt)
    try:
        parent, child = socket.socketpair()
        with parent, child:
            fd = child.fileno()
            python = sys.executable
            controller = Popen(["taskset", "-c", ",".join(map(str, affinity)), python, "-I", "-B",
                                str(HERE / "candidate_mcp.py"), str(args.plan), str(args.output),
                                "--expected-plan-sha256", args.expected_plan_sha256, "--candidate-gate-fd", str(fd)],
                               env=env, pass_fds=(fd,), start_new_session=True)
            child.close()
            observer = Popen(["taskset", "-c", str(args.observer_cpu), python, "-I", "-B",
                              str(HERE.parent / "resources" / "sample.py"), "capture", "--root", str(controller.pid),
                              "--output", str(args.samples), "--interval", "0.5", "--budget-mib", "12288"],
                             env=env, start_new_session=True)
            pidfd = os.pidfd_open(observer.pid)
            try:
                await_sample(controller, observer, args.samples, args.observer_cpu, affinity)
                socket.send_fds(parent, [b"G"], [pidfd])
            finally:
                os.close(pidfd)
        while controller.poll() is None:
            guard.require(observer.poll() is None or controller.poll() is not None,
                          "Resource observer exited during the campaign")
            sleep(.1)
        guard.require(observer.wait(timeout=30) == 0, "Resource observer process failed")
        guard.observed_cleanup(args.samples)
        clean = True
        guard.require(controller.returncode == 0, f"Campaign controller exited with status {controller.returncode}")
    finally:
        try:
            guard.stop(controller, grace_s=75)
        finally:
            try:
                if not clean and controller is not None:
                    guard.stop_tracked(args.samples, controller.pid)
            finally:
                try:
                    guard.stop(observer)
                finally:
                    signal.signal(signal.SIGTERM, original_term)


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
