"""Read an allowlisted saved run and record the evidence returned to a reviewer."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from time import sleep


MAX_RESPONSE_BYTES = 8 * 1024 * 1024
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ACTIONS = {
    "list_results": {"case_id", "quantity", "support", "section", "limit", "cursor"},
    "get_design_geometry": set(),
    "get_operating_point": {"case_id", "other_run_id", "other_case_id"},
    "get_spanwise_data": {"case_id", "evidence_id", "fields", "limit", "cursor"},
    "get_solver_diagnostics": {"case_id", "limit", "cursor"},
    "get_plot": {"case_id", "plot_id"},
    "get_raw_solver_output": {"case_id", "artifact_id", "offset", "length"},
    "compare_distributions": {"case_id", "evidence_id", "other_run_id", "other_case_id",
                              "other_evidence_id", "center_half_width_m", "basis", "bin_edges_m"},
}
INTEGER_ARGS = {"limit", "offset", "length"}
FLOAT_ARGS = {"center_half_width_m"}
BLOCKED_EVENTS = {"subprocess.Popen", "os.fork", "os.forkpty", "os.posix_spawn",
                  "os.exec", "os.spawn", "os.startfile", "os.startfile/2", "os.system"}
PATH_EVENTS = {"os.mkdir", "os.rmdir", "os.remove", "os.truncate", "os.chmod", "os.utime"}
PAIR_PATH_EVENTS = {"os.rename", "os.link", "os.symlink"}
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC


def _within(path, root):
    return isinstance(path, (str, bytes, os.PathLike)) and Path(os.fsdecode(path)).resolve().is_relative_to(root)


def _audit_hook(root):
    def guard(event, args):
        if event in BLOCKED_EVENTS:
            raise PermissionError("Launching processes is unavailable during an evidence review.")
        if event == "open" and args[2] & WRITE_FLAGS and _within(args[0], root):
            raise PermissionError("Review fixtures are read-only.")
        if event in PATH_EVENTS and _within(args[0], root):
            raise PermissionError("Review fixtures are read-only.")
        if event in PAIR_PATH_EVENTS and any(_within(path, root) for path in args[:2]):
            raise PermissionError("Review fixtures are read-only.")
    return guard


def _typed_args(action, options):
    args = {}
    for entry in options:
        key, sep, value = entry.partition("=")
        if not sep or not value or key not in ACTIONS[action] or key in args:
            raise ValueError(f"Invalid review argument for {action}: {key!r}.")
        if key in INTEGER_ARGS:
            args[key] = int(value)
        elif key in FLOAT_ARGS:
            args[key] = float(value)
        elif key == "fields":
            args[key] = value.split(",")
        elif key == "bin_edges_m":
            args[key] = [float(edge) for edge in value.split(",")]
        else:
            args[key] = value
    return args


def _configured_paths(environ, design_name, run_id, args):
    root = Path(environ["FW_REVIEW_ROOT"]).resolve(strict=True)
    trace = Path(environ["FW_REVIEW_TRACE"]).resolve()
    allowed = json.loads(environ["FW_REVIEW_RUNS"])
    if not isinstance(allowed, dict) or not isinstance(allowed.get(design_name), list):
        raise ValueError("Review design is outside the allowlist.")
    selected_runs = (run_id, args["other_run_id"]) if "other_run_id" in args else (run_id,)
    for selected in selected_runs:
        if not ID.fullmatch(selected) or selected not in allowed[design_name]:
            raise ValueError("Review run is outside the allowlist.")
    if not ID.fullmatch(design_name):
        raise ValueError("Review design must be an exact folder name.")
    candidate = root / design_name
    design = candidate.resolve(strict=True)
    if design != candidate or not design.is_dir():
        raise ValueError("Review design must be an owned fixture directory.")
    if trace.is_relative_to(root):
        raise ValueError("Read trace must be outside the fixture parent.")
    return root, design, trace


def _trace_row(design, run_id, action, args, response, encoded):
    rows = response.get("rows", [])
    plot = response.get("plot_id")
    warnings = response.get("warnings", [])
    evidence = response.get("evidence_ids", [])
    if not evidence and response.get("evidence_id"):
        evidence = [response["evidence_id"]]
    if not evidence and response.get("series"):
        evidence = [row["evidence_id"] for row in response["series"]]
    cases = [row["case_id"] for row in response.get("cases", [])]
    if not cases and args.get("case_id"):
        cases = [args["case_id"]]
    return {
        "time_utc": datetime.now(timezone.utc).isoformat(), "design": design, "run_id": run_id,
        "action": action, "args": args, "response_sha256": hashlib.sha256(encoded).hexdigest(),
        "response_bytes": len(encoded), "response_keys": sorted(response),
        "first_row": response.get("first_row"), "rows_returned": len(rows),
        "total_rows": response.get("total_rows"), "rows_plotted": response.get("rows_plotted"),
        "evidence_ids": evidence, "plot_id": plot,
        "case_ids": cases,
        "warnings": [row.get("warning", row.get("reason")) for row in warnings],
    }


@contextmanager
def _trace_lock(trace):
    # Lock a stable sidecar so that opening and closing the append stream is
    # inside the same critical section on Windows and Unix.
    with trace.with_name(trace.name + ".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN):
                        raise
                    sleep(.01)
            try:
                yield
            finally:
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
            yield


def _append_trace(trace, entry):
    line = (json.dumps(entry, separators=(",", ":")) + "\n").encode("utf8")
    with _trace_lock(trace):
        with trace.open("ab") as log:
            if os.fstat(log.fileno()).st_nlink != 1:
                raise ValueError("Read trace must have one filesystem link.")
            log.write(line)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design")
    parser.add_argument("run_id")
    parser.add_argument("action", choices=sorted(ACTIONS))
    parser.add_argument("options", nargs="*", metavar="key=value")
    command = parser.parse_args(argv)
    try:
        args = _typed_args(command.action, command.options)
        root, design, trace = _configured_paths(os.environ, command.design, command.run_id, args)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(2, f"{error}\n")

    # Install the guard before importing the reader so all read-side work is covered.
    sys.addaudithook(_audit_hook(root))
    from planeopt.fw_results import inspect_saved

    try:
        response = inspect_saved(design, command.run_id, command.action, **args)
        encoded = json.dumps(response, allow_nan=False, separators=(",", ":")).encode("ascii")
        if len(encoded) > MAX_RESPONSE_BYTES:
            raise ValueError("Review response exceeds the output cap. Request a smaller evidence page.")
        entry = _trace_row(command.design, command.run_id, command.action, args, response, encoded)
        _append_trace(trace, entry)
    except (OSError, TypeError, ValueError, RuntimeError) as error:
        parser.exit(2, f"{error}\n")
    sys.stdout.buffer.write(encoded + b"\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
