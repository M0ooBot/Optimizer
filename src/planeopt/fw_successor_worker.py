"""Linux process supervisor and private worker protocol for the successor cruise case."""

from contextlib import suppress
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from time import perf_counter, sleep
import traceback


def write_message(directory, name, payload):
    pending = directory / (name + ".tmp")
    pending.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
    pending.replace(directory / name)


def read_message(directory, name):
    path = directory / name
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def publish_loads(directory, payload):
    """Publish payload first, then attest the first sampled time it was available."""
    write_message(directory, "loads.json", payload)
    write_message(directory, "completion.json", {"available_at": perf_counter()})


def _solve(directory):
    from .fw_successor_native import prepare_native, run_native

    request = read_message(directory, "request.json")
    if "routine" in request:
        from .fw_successor_routine_worker import compute

        return compute(directory, request["routine"])
    m2 = request.get("m2")
    options = {"speed_ms": m2["mission"]["cruise"]["speed_ms"]} if m2 else {}
    prepared = prepare_native(request["design"], request["revision"], catalog_dir=request["catalog"],
                              avl_command=request["avl_command"], fins=request["fins"], **options)
    bindings, geometry = prepared.bindings, prepared.geometry
    if m2:
        from .fw_successor_m2 import AVL_REFERENCE_SOURCES, PROFILE_REFERENCE_SOURCES, reference_identities

        identities = reference_identities(m2["mission"], m2["vsm_enabled"])
        bindings = dict(bindings, m2_methods=identities)
        bare, = prepared.vsm_airplane.wings
        geometry = dict(geometry, bare_tip_y_m=float(bare.xsecs[-1].xyz_le[1]))
    write_message(directory, "geometry.json", dict(geometry=geometry, bindings=bindings,
                                                  finished_at=perf_counter()))
    dispatch = None
    while dispatch is None:
        dispatch = read_message(directory, "dispatch.json")
        if dispatch is None:
            sleep(.005)
    if not dispatch["run"]:
        return

    def invoked():
        write_message(directory, "invocation.json", dict(at=perf_counter()))

    def cruise():
        result = run_native(prepared, directory, cutoff=request["cutoff"], on_invocation=invoked)
        if request["capture"]:
            artifacts = directory / "artifacts"
            artifacts.mkdir()
            for name, data in result.artifacts.items():
                if name != Path(name).name:
                    raise ValueError(f"Invalid native artifact name {name!r}")
                (artifacts / name).write_bytes(data)
        payload = dict(loads=result.loads, counts=result.counts)
        if m2:
            payload["source_sha256"] = {name: sha256(result.artifacts[name]).hexdigest()
                                        for name in set(AVL_REFERENCE_SOURCES) | set(PROFILE_REFERENCE_SOURCES)}
        publish_loads(directory, payload)
        return result

    if m2:
        from .fw_successor_m2 import run_references

        def publish(method, evidence):
            write_message(directory, f"reference-{method}.json", evidence)
            write_message(directory, f"reference-{method}-completion.json", {"available_at": perf_counter()})

        def fail(method, error):
            write_message(directory, "branch-error.json",
                          dict(method=method, type=type(error).__name__, message=str(error), at=perf_counter()))

        def vsm_progress(dispatch):
            write_message(directory, "vsm-dispatch.json", dispatch)

        run_references(prepared, m2["mission"], m2["vsm_enabled"], request["cutoff"], cruise, publish,
                       vsm_identity=identities["vsm"], fail=fail, on_vsm_progress=vsm_progress)
    else:
        cruise()


def _drain(process):
    """Reap children adopted by the subreaper, including orphaned solver descendants."""
    import psutil

    found_descendants = False
    limit = perf_counter() + .8
    while perf_counter() < limit:
        process.poll()
        children = psutil.Process().children(recursive=True)
        if not children:
            return found_descendants
        found_descendants |= any(child.pid != process.pid for child in children)
        for child in reversed(children):
            with suppress(psutil.NoSuchProcess):
                child.kill()
        # Popen owns its child's wait status. Reap adopted descendants only once it has reaped the worker.
        if process.poll() is not None:
            while True:
                try:
                    pid, _ = os.waitpid(-1, os.WNOHANG)
                except ChildProcessError:
                    break
                if pid == 0:
                    break
        sleep(.005)
    raise RuntimeError("Successor supervisor failed to reap all worker and solver processes")


def _become_subreaper():
    # PR_SET_CHILD_SUBREAPER redirects orphan adoption to the nearest surviving supervisor.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "Cannot establish successor worker process supervision")


def _guardian(directory, parent_pid):
    """Retain and reap detached descendants even if the request supervisor crashes."""
    _become_subreaper()
    if os.getppid() != parent_pid:
        return 1
    process = subprocess.Popen([sys.executable, "-m", __spec__.name, "supervise", str(directory), str(os.getpid())])
    while process.poll() is None and os.getppid() == parent_pid:
        sleep(.005)
    status = process.poll()
    descendants = _drain(process)
    if status != 0 or descendants:
        return 1
    return 0


def _supervise(directory, parent_pid):
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGTERM, stop)
    _become_subreaper()
    if os.getppid() != parent_pid or (directory / "stop").is_file():
        return 0
    process = subprocess.Popen([sys.executable, "-m", __spec__.name, "compute", str(directory)])
    write_message(directory, "worker.json", dict(pid=process.pid))
    while process.poll() is None and not stopped:
        if os.getppid() != parent_pid or (directory / "stop").is_file():
            break
        sleep(.005)
    status = process.poll()
    if status is None and (directory / "stop").is_file():
        # Give the worker a brief chance to report a successful spawn, declared
        # cutoff, or already-returning failure before forcing interruption.
        with suppress(subprocess.TimeoutExpired):
            status = process.wait(timeout=.03)
    descendants = _drain(process)
    if process.returncode != 0 and not (status is None and process.returncode == -signal.SIGKILL):
        return 1
    if descendants and process.returncode == 0:
        report = read_message(directory, "error.json")
        if not report or report["type"] != "NativeCutoff":
            raise RuntimeError("Successor worker exited with unreaped solver descendants")
    return 0


if __name__ == "__main__":
    mode, folder, *args = sys.argv[1:]
    directory = Path(folder)
    if mode == "compute":
        from .fw_successor_native import NativeCutoff

        try:
            _solve(directory)
        except (Exception, KeyboardInterrupt) as error:
            write_message(directory, "error.json", dict(
                type=type(error).__name__, message=str(error),
                at=perf_counter(),
            ))
            if isinstance(error, NativeCutoff):
                sys.exit(0)
            traceback.print_exc()
            sys.exit(1)
    elif mode == "supervise":
        sys.exit(_supervise(directory, int(args[0])))
    else:
        sys.exit(_guardian(directory, int(args[0])))
