"""Run the disposable guard cancellation control and retain its original service wait."""

import argparse
import json
from pathlib import Path
import re
import signal
import subprocess
import sys
from time import monotonic, sleep
from uuid import uuid4


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import guard


def await_binding(root, log, unit, launcher):
    observe = root / "operation" / "observations.jsonl"
    deadline = monotonic() + 12
    while launcher.poll() is None and monotonic() < deadline:
        text = log.read_text(encoding="utf-8")
        announced = re.search(rf"Running as unit: {re.escape(unit)}; invocation ID: ([0-9a-f]{{32}})", text)
        ready = [json.loads(line) for line in text.splitlines() if line.startswith('{"state": "ready"')]
        if announced and ready and observe.is_file():
            rows = [json.loads(line) for line in observe.read_text(encoding="utf-8").splitlines()]
            entry = next((row for row in rows if row["event"] == "entry"), None)
            released = next((row for row in rows if row["event"] == "go"), None)
            if entry is not None and released is not None:
                main, row = next(iter(entry["processes"].items()))
                child = ready[0]
                group = child["cgroup"].removeprefix("0::")
                guard.require(len(entry["processes"]) == 1 and child["pid"] == released["pid"]
                              and child["start_ticks"] == released["start_ticks"] and group.endswith("/" + unit),
                              "Original child and launch ledger disagree")
                return announced[1], int(main), row["start_ticks"], group
        sleep(.1)
    raise ValueError("Original smoke child did not reach verified readiness")


def cancel(root, log, unit, launcher, holder):
    invocation, pid, ticks, group = await_binding(root, log, unit, launcher)
    current = subprocess.check_output(("/usr/bin/systemctl", "--user", "show", "--no-pager",
                                       "-p", "MainPID", "-p", "InvocationID", "-p", "ControlGroup", unit),
                                      text=True, timeout=3)
    properties = dict(line.split("=", 1) for line in current.splitlines())
    guard.require(properties == dict(MainPID=str(pid), InvocationID=invocation, ControlGroup=group),
                  "Ready guard differs from the original systemd invocation")
    target = guard.Process(pid, ticks)
    try:
        holder.check()
        guard.require(not target.exited() and target.matches()
                      and Path(f"/proc/{pid}/cgroup").read_text().strip() == f"0::{group}" and target.matches(),
                      "Original guard no longer occupies the armed cgroup")
        signal.pidfd_send_signal(target.fd, signal.SIGINT)
        guard.record(root / "outer-signal.json", dict(unit=unit, invocation=invocation, guard_pid=pid,
                     guard_start_ticks=ticks, cgroup=group, signal="SIGINT"))
    finally:
        target.close()


def run(args):
    holder = guard.Holder(args.common, args.owner, args.holder_pid, args.holder_start_ticks)
    root = args.output.resolve()
    root.mkdir(mode=0o700)
    scratch = root / "scratch"
    scratch.mkdir()
    output = root / "operation"
    unit = f"fw-b06-{uuid4().hex}.service"
    scope_command = (
        "/usr/bin/systemd-run", "--user", "--wait", "--pipe", "--collect", "--expand-environment=no",
        f"--unit={unit}", "--service-type=exec", "--property=Delegate=no", "--property=Restart=no",
        "--property=KillMode=process", "--property=CPUQuota=800%", "--property=MemoryMax=12884901888",
        "--property=MemorySwapMax=0", f"--setenv=TMPDIR={scratch}",
        *(f"--setenv={name}=1" for name in guard.THREAD_LIMITS),
        "/usr/bin/taskset", "-c", "0-7", "/usr/bin/python3", "-I", "-B", "-S", str(HERE / "guard.py"), "run",
        "--unit", unit, "--common", str(args.common), "--owner", args.owner, "--holder-pid", str(args.holder_pid),
        "--holder-start-ticks", str(args.holder_start_ticks), "--claim-mib", "128", "--window-s", "75",
        "--work", str(root), "--backing", str(args.backing), "--output", str(output), "--",
        "/usr/bin/python3", "-I", "-B", "-S", str(HERE / "smoke_child.py"), "cancel",
    )
    guard.record(root / "launch-command.json", {"argv": scope_command})
    guard.validate_capacity(guard.capacity(root, args.backing, 128 * guard.MIB, 0))
    holder.check()
    log = root / "service.log"
    with log.open("xb") as stream:
        launcher = subprocess.Popen(scope_command, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
        try:
            cancel(root, log, unit, launcher, holder)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            guard.record(root / "outer-hold.json", {"reason": str(error), "unit": unit})
        finally:
            unit_wait = launcher.wait()
            guard.record(root / "original-unit-wait.json", {"returncode": unit_wait, "launcher_pid": launcher.pid})

    guard.verify_closure(argparse.Namespace(output=output, common=args.common, owner=args.owner, unit_wait=unit_wait))
    terminal = json.loads((output / "terminal.json").read_bytes())
    rows = [json.loads(line) for line in (output / "observations.jsonl").read_text().splitlines()]
    guard.require(not (root / "outer-hold.json").exists() and unit_wait == 1 and terminal["returncode"] == 130
                  and terminal["hold"] == "Operator requested cancellation"
                  and any(row["event"] == "cooperative_cancel" and row["sent"] for row in rows)
                  and '"state": "cancelled"' in log.read_text(encoding="utf-8"),
                  "Disposable operation did not prove cooperative cancellation")
    print(f"Verified original wait, cooperative cancellation and outside closure at {root}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("common", "output", "backing"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    for name in ("holder-pid", "holder-start-ticks"):
        parser.add_argument(f"--{name}", required=True, type=int)
    parser.add_argument("--owner", required=True)
    try:
        run(parser.parse_args())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Disposable cancellation held. {error}\n")


if __name__ == "__main__":
    main()
