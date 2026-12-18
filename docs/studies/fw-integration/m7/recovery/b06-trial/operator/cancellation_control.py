"""Exercise the installed routine's MCP cancellation at a disposable no-dispatch barrier."""

import json
import os
from pathlib import Path
import sys
from time import monotonic_ns


def verify_wheel(expected):
    from planeopt import fingerprint

    if fingerprint._package_digest().hex() != expected:
        raise ValueError("Disposable control requires the reviewed installed trial wheel")
    fingerprint.require_unchanged_package()


def marker(path, event):
    stat = Path("/proc/self/stat").read_text().rsplit(") ", 1)[1].split()
    value = {"event": event, "pid": os.getpid(), "parent_pid": os.getppid(), "start_ticks": int(stat[19]),
             "cgroup": Path("/proc/self/cgroup").read_text().strip(), "observed_ns": monotonic_ns()}
    pending = path.with_suffix(".tmp")
    with pending.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.link(pending, path)
    pending.unlink()


def serve(ready, accepted, command):
    # The service still validates, snapshots and plans. This disposable barrier
    # replaces only the handoff into routine execution.
    from planeopt import fw_successor_routine_service as routine, mvp_server
    from planeopt.mvp_runtime import EvaluationCancelled

    def no_external_work(event, args):
        if event == "subprocess.Popen" and Path(os.fsdecode(args[0])).name == "fc-list":
            raise FileNotFoundError("Font cache discovery is disabled in this control")
        if event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty"}:
            raise RuntimeError("The disposable service cannot start a child process")

    def hold_before_execution(directory, events, handoff, stopping, deadline, phases):
        marker(ready, "before_dispatch")
        if not handoff.cancelled.wait(45):
            raise TimeoutError("Cancellation did not reach the routine handoff within 45 seconds")
        if handoff.committed:
            raise ValueError("Disposable routine committed before cancellation")
        marker(accepted, "handoff_cancelled")
        raise EvaluationCancelled

    routine._execute = hold_before_execution
    sys.addaudithook(no_external_work)
    sys.argv = [sys.argv[0], *command]
    mvp_server.main()


def use_client(model, ready, accepted, command):
    from planeopt import fw_trial_client as client

    real_server = client.server_command

    def staged_server(args):
        argv = real_server(args)
        return [*argv[:3], str(Path(__file__).resolve()), "server", model, str(ready), str(accepted), *argv[5:]]

    if command[0] not in {"preview", "run"}:
        raise ValueError("The disposable control supports only its own preview and run")
    client.server_command = staged_server
    sys.argv = [sys.argv[0], *command]
    return client.main()


def main():
    if sys.platform != "linux" or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise ValueError("Run the temporary control with the pinned installed Linux Python using -I -B")
    mode, model, ready, accepted, *command = sys.argv[1:]
    ready, accepted = Path(ready), Path(accepted)
    if (not ready.is_absolute() or not accepted.is_absolute() or ready.parent != accepted.parent
            or ready == accepted or ready.exists() or accepted.exists()):
        raise ValueError("Supply two distinct unused marker paths under the same disposable parent")
    verify_wheel(model)
    if mode == "server":
        return serve(ready, accepted, command)
    if mode == "client":
        return use_client(model, ready, accepted, command)
    raise ValueError("Expected client or server role")


if __name__ == "__main__":
    raise SystemExit(main())
