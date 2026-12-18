"""Capture one preflight-bound installed stock developmental screen."""

import argparse
from contextlib import ExitStack, asynccontextmanager, contextmanager
from datetime import timedelta
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path, PurePosixPath
import os
import re
import select
import signal
import socket
import stat
import struct
import subprocess
import sys
from threading import Event
from time import monotonic_ns, time_ns
from types import ModuleType


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[5]
M9_REVISION = "13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53"
M9_PATH = "docs/studies/fw-integration/m9/transport/persistent_mcp.py"
M9_SHA256 = "9e7281225c61819363fa162bd0686c09b5e93bf5b599696a5c62424998a2d151"
HOLDER_REVISION = "9e1d988a13f615187c75c8c95f19e3a7945024f8"
HOLDER_PATH = "tools/fw_m7_faults.py"
HOLDER_SHA256 = "04c50cab8d8d61fcacf3c755dc9ddb7a79a44318e0f22803b80ce688ea576c0c"
ADMISSION = "fw-m7-stock-admission-v1"
CAPTURE = "fw-m7-stock-controller-capture-v1"
CONSUMED = "fw-m7-stock-registration-consumed-v1"
TREE_EXPECTED = "fw-m7-stock-tree-expected-v1"
RUN = re.compile(r"fw_routine-[0-9a-f]{32}\Z")
MEMORY = 12288 * 1024**2
HOST_LIMIT_S = 5400
MAX_INDEX = 128 * 1024**2


class ControllerError(ValueError):
    """A submission or its final receipt failed a review gate."""


def must(test, reason):
    if not test:
        raise ControllerError(reason)


def module_at(name, path):
    spec = spec_from_file_location(name, path)
    value = module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


preflight = module_at("m7_stock_preflight", HERE / "preflight.py")


def load_reviewed_helper(git, revision, name, expected, module_name):
    raw = subprocess.check_output((git, "show", f"{revision}:{name}"), cwd=REPO, timeout=30)
    must(preflight.digest(raw) == expected, f"Reviewed {module_name} helper digest differs")
    module = ModuleType(module_name)
    module.__file__ = str(REPO / name)
    exec(compile(raw, module.__file__, "exec"), module.__dict__)
    return module


def load_transport(git):
    return load_reviewed_helper(git, M9_REVISION, M9_PATH, M9_SHA256, "stock_m9_transport")


def load_holder(git):
    return load_reviewed_helper(git, HOLDER_REVISION, HOLDER_PATH, HOLDER_SHA256, "stock_reservation")


def process_identity(pid):
    raw = Path(f"/proc/{pid}/stat").read_text()
    row = raw.rsplit(")", 1)[1].split()
    return {"pid": pid, "ppid": int(row[1]), "start_ticks": int(row[19])}


def process_group(pid):
    rows = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
    no_controller = [row.removeprefix("0::") for row in rows if row.startswith("0::")]
    must(len(no_controller) == 1, "Require unified cgroup v2 process membership")
    return no_controller[0]


def review_admission(entry, registration_sha):
    preflight.require_keys(entry, ("schema", "registration_sha256", "holder", "supervisor", "cgroup",
                                  "hard_receipt_timeout_s", "cleanup_timeout_s"), "Unexpected admission fields")
    must(entry["schema"] == ADMISSION and entry["registration_sha256"] == registration_sha
         and preflight.seal(registration_sha), "Admission does not bind the reviewed registration")
    holder, supervisor, group = (entry[key] for key in ("holder", "supervisor", "cgroup"))
    preflight.require_keys(holder, ("path", "owner", "host", "pid", "start_ticks", "start_utc"),
                           "Unexpected reservation holder fields")
    preflight.require_keys(supervisor, ("pid", "start_ticks"), "Unexpected supervisor fields")
    preflight.require_keys(group, ("path", "memory_max_bytes", "swap_max_bytes", "cpu_affinity"),
                           "Unexpected cgroup fields")
    for person in (holder, supervisor):
        must(type(person["pid"]) is int and person["pid"] > 1 and type(person["start_ticks"]) is int
             and person["start_ticks"] > 0, "Invalid reviewed process identity")
    must(holder["pid"] != supervisor["pid"] and Path(holder["path"]).is_absolute()
         and isinstance(holder["owner"], str) and bool(holder["owner"])
         and holder["host"] == socket.gethostname(), "Wrong holder host, identity or shared lock")
    group_path = PurePosixPath(group["path"])
    must(group_path.is_absolute() and group_path != PurePosixPath("/") and ".." not in group_path.parts
         and group_path.as_posix() == group["path"] and type(group["memory_max_bytes"]) is int
         and group["memory_max_bytes"] == MEMORY and type(group["swap_max_bytes"]) is int
         and group["swap_max_bytes"] == 0 and group["cpu_affinity"] == preflight.CPUS
         and all(type(cpu) is int for cpu in group["cpu_affinity"]),
         "Unapproved resource scope, limits or affinity")
    for key in ("hard_receipt_timeout_s", "cleanup_timeout_s"):
        value = entry[key]
        must(type(value) in (int, float) and 0 < value <= HOST_LIMIT_S, "Invalid registered receipt or cleanup bound")


class Guard:
    """Track the reviewed holder and outer supervisor without owning their lifecycle."""

    def __init__(self, entry, fd, stopped):
        self.entry = entry
        self.fd = fd
        self.stopped = stopped
        self.holder = entry["holder"]
        self.supervisor = entry["supervisor"]
        self.group = entry["cgroup"]
        self.root = Path("/sys/fs/cgroup") / self.group["path"].lstrip("/")
        self.lock = Path(self.holder["path"])
        self.marker = self.lock / "owner.json"
        self.poll = select.poll()
        self.go = False

    @contextmanager
    def open(self, git):
        with ExitStack() as stack:
            self.control = stack.enter_context(socket.socket(fileno=self.fd))
            os.set_inheritable(self.fd, False)
            self.control.setblocking(False)
            must(self.control.family == socket.AF_UNIX
                 and self.control.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) == socket.SOCK_SEQPACKET,
                 "Expected the inherited UNIX seqpacket supervisor channel")
            peer = self.control.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            peer_pid, peer_uid, _ = struct.unpack("3i", peer)
            must(peer_pid == self.supervisor["pid"] and peer_uid == os.getuid(),
                 "Inherited channel peer is not the reviewed supervisor")
            for record in (self.holder, self.supervisor):
                pidfd = os.pidfd_open(record["pid"])
                stack.callback(os.close, pidfd)
                self.poll.register(pidfd, select.POLLIN)
            helper = load_holder(git)
            dev, inode, raw, pid, ticks = helper.require_reservation(self.lock, self.holder["owner"], git)
            marker = json.loads(raw)
            must((pid, ticks) == (self.holder["pid"], self.holder["start_ticks"])
                 and marker["start_utc"] == self.holder["start_utc"] and marker["host"] == self.holder["host"],
                 "Shared holder differs from the reviewed identity")
            info = self.marker.lstat()
            must(stat.S_ISREG(info.st_mode), "Shared holder marker is not a regular file")
            self.lease = dev, inode, info.st_ino, raw
            self.check()
            yield self

    def packet(self):
        try:
            return self.control.recv(64)
        except BlockingIOError:
            return None

    def check(self):
        must(not self.stopped.is_set(), "operator_signal")
        must(not self.poll.poll(0), "holder_or_supervisor_exited")
        for record in (self.holder, self.supervisor):
            must(process_identity(record["pid"])["start_ticks"] == record["start_ticks"],
                 "holder_or_supervisor_replaced")
        must(self.lock.resolve(strict=True) == self.lock and self.marker.resolve(strict=True) == self.marker,
             "shared_reservation_replaced")
        lease = self.lock.stat()
        must((lease.st_dev, lease.st_ino, self.marker.lstat().st_ino, self.marker.read_bytes()) == self.lease,
             "shared_reservation_changed")
        must(self.root.resolve(strict=True) == self.root and process_group(os.getpid()) == self.group["path"]
             and process_group(self.supervisor["pid"]) == self.group["path"]
             and (self.root / "memory.max").read_text().strip() == str(MEMORY)
             and (self.root / "memory.swap.max").read_text().strip() == "0"
             and sorted(os.sched_getaffinity(0)) == self.group["cpu_affinity"],
             "cgroup_or_affinity_changed")
        packet = self.packet()
        if not self.go and packet == b"GO\n":
            self.go = True
        elif packet is not None:
            reason = {b"STOP\n": "supervisor_stop", b"": "supervisor_channel_closed"}
            raise ControllerError(reason.get(packet, "unknown_supervisor_frame"))

    def members(self):
        must(not any(item.is_dir() for item in self.root.iterdir()), "Unexpected nested resource scopes")
        return sorted({int(member) for member in (self.root / "cgroup.procs").read_text().split()})

    def others(self):
        return sorted(set(self.members()) - {os.getpid(), self.supervisor["pid"]})


def frame_json(stream, value):
    stream.write(preflight.canonical(value))
    stream.flush()


def clocks():
    return {"at_ns": monotonic_ns(), "utc_ns": time_ns()}


def same_file(root, name, sha):
    path = root / name
    must(path.resolve(strict=True) == path and path.is_file() and preflight.checksum(path) == sha,
         "Frozen controller artifact changed before dispatch")
    return path


def pre_dispatch(root, registration_sha, loaded, guard):
    guard.check()
    must(guard.go, "Supervisor has not admitted the controller")
    record, prepared = loaded["registration"], loaded["prepared"]
    same_file(root, "registration.json", registration_sha)
    same_file(root, "prepared.json", record["prepared_sha256"])
    same_file(root, "preview-receipt.json", record["preview_receipt_sha256"])
    same_file(root, "screen-request.json", record["screen_request_sha256"])
    same_file(root, "preview-response.json",
              preflight.read_json(root / "preview-receipt.json", record["preview_receipt_sha256"])["files"]["preview-response.json"])
    must(preflight.digest(preflight.canonical(loaded["request"])) == record["screen_request_sha256"]
         and loaded["request"]["name"] == "screen_design" and loaded["request"]["arguments"]["preview"] is False
         and preflight.checksum(Path(__file__)) == record["controller_sha256"]
         and preflight.checksum(Path(preflight.__file__)) == prepared["preflight_sha256"]
         and loaded["server"] == preflight.server_spec(root, prepared["deployment"], prepared["configuration"]),
         "Reviewed request, controller, preflight or server startup changed")
    preflight.check_server_cwd(root, loaded["server"], prepared["server_cwd"])
    must(preflight.folder_inventory(root / "inputs") == prepared["input_tree"],
         "Frozen staged public inputs changed before dispatch")
    cfg = prepared["deployment"]
    preflight.check_bytecode_roots(root, cfg, created=True, expected=prepared["bytecode_prefixes"])
    preflight.verify_python_context(cfg, preflight.bytecode_roots(root, cfg)["client"])
    guard.check()


def start_record(root, output, registration_sha, admission_sha, guard):
    record = dict(schema=CONSUMED, registration_sha256=registration_sha, admission_sha256=admission_sha,
                  controller_sha256=preflight.checksum(Path(__file__)), capture_path=str(output),
                  controller=process_identity(os.getpid()), holder_marker_sha256=preflight.digest(guard.lease[-1]),
                  holder_helper_sha256=HOLDER_SHA256, transport_helper_sha256=M9_SHA256, **clocks())
    preflight.write_json(root / "registration-consumed.json", record)
    preflight.write_json(output / "started.json", record)
    return record


def capture_artifacts(output):
    artifacts = {}
    for item in sorted(output.iterdir()):
        info = item.lstat()
        must(stat.S_ISREG(info.st_mode), "Unexpected non-regular file in private controller capture")
        artifacts[item.name] = {"sha256": preflight.checksum(item), "bytes": info.st_size}
    return artifacts


def clean_support(loaded, response, native):
    preview = loaded["preview"]
    prepared = loaded["prepared"]
    bindings = response["bindings"]
    must(bindings["configuration"] == preview["configuration"]
         and bindings["engine"] == preview["engine"] and bindings["revision"] == preview["revision"]
         and bindings["model_sha256"] == prepared["model_sha256"]
         and bindings["input_hashes"] == response["input_hashes"] == loaded["input_hashes"]
         and bindings["snapshot_hashes"] == loaded["snapshot_hashes"]
         and bindings["mission_sha256"] == preview["plan_fingerprint_input"]["mission_sha256"]
         and bindings["mission_sha256"] == preflight.identity(response["mission"])
         and bindings["mission_declaration_sha256"] == preflight.identity(response["mission_declaration"])
         and response["mission_declaration"] == loaded["request"]["arguments"]["mission_declaration"]
         and bindings["solver"]["executable_sha256"] == preflight.AVL
         and bindings["methods"] == native["model_bindings"]
         and response["parent_run_id"] is None and response["investigation"] is None,
         "Returned stock, mission, model or frozen-input binding differs")
    if preview["configuration"]["id"] == preflight.D1:
        must("experiment" not in bindings, "Reference unexpectedly includes a v2 experiment")
    else:
        must(bindings["experiment"] == preview["policy"], "V2 experiment differs from the sealed preview")


def validate_events(events, preview, response, state):
    must(events and events[0]["event"]["event"] == "submitted", "Missing original submitted progress")
    configuration = preview["configuration"]["id"]
    previous_time = -1
    previous_receipt = state["submission"]["at_ns"]
    previous_counts = dict.fromkeys(preflight.COUNTERS, 0)
    plan = None
    committed = None
    pending, started = {}, set()
    for i, frame in enumerate(events, 1):
        event = frame["event"]
        name = event["event"]
        seen = event["counters"]
        elapsed = event["elapsed_s"]
        must(event["schema"] == "fw-routine-event-v1" and type(event["sequence"]) is int and event["sequence"] == i
             and frame["progress"] == i and type(elapsed) in (float, int)
             and previous_time <= elapsed < float("inf") and elapsed >= 0 and previous_receipt <= frame["at_ns"]
             and set(seen) == set(previous_counts)
             and all(type(count) is int and count >= previous_counts[key] for key, count in seen.items()),
             "Progress order, timestamps or counters do not reconcile")
        must((configuration == preflight.D1 and (name == "submitted" or "configuration" not in event))
             or event.get("configuration") == configuration, "Progress arm binding differs")
        must(committed is None, "Unexpected progress after committed")
        if name == "submitted":
            must(i == 1 and event["engine"] == preview["engine"] and event["configuration"] == configuration
                 and all(count == 0 for count in seen.values()), "Wrong submitted request event")
        elif name == "plan_ready":
            must(plan is None and event["plan_fingerprint"] == preview["plan_fingerprint"]
                 and event["work_bounds"] == preview["work_bounds"], "Plan-ready event differs from preview")
            plan = frame
        elif name == "native_started":
            token = event["attempt_id"]
            must(plan is not None and token not in started, "Unexpected or repeated native start")
            started.add(token)
            pending[token] = tuple(event[key] for key in ("case_id", "work_id", "method", "pid"))
        elif name == "native_finished":
            token = event["attempt_id"]
            must(token in pending and pending.pop(token) == tuple(event[key] for key in ("case_id", "work_id", "method", "pid")),
                 "Native reap lacks its original bound start")
        elif name == "committed":
            committed = frame
        must(seen["logical_cases_planned"] <= preview["work_bounds"]["logical_cases"]
             and seen["logical_cases_accounted"] <= seen["logical_cases_planned"]
             and seen["logical_cases_dispatched"] <= preview["work_bounds"]["task_dispatches"]
             and seen["native_processes_started"] == len(started)
             and seen["native_processes_reaped"] == len(started) - len(pending)
             and seen["native_processes_started"] <= preview["work_bounds"]["native_processes_started"]
             and seen["native_operating_points_attempted"] <= preview["work_bounds"]["max_native_operating_points"]
             and seen["native_retries_started"] <= preview["work_bounds"]["native_retries_started"],
             "Progress crossed the sealed work ceiling or failed start/reap accounting")
        previous_time, previous_receipt, previous_counts = elapsed, frame["at_ns"], seen
    if response["status"] == "not_started":
        must(not pending and not started and committed is None and all(
            previous_counts[key] == 0 for key in ("logical_cases_dispatched", "logical_cases_accounted")),
            "Not-started reply carried native work or a committed result")
        return None
    must(plan is not None and committed is not None and not pending and previous_counts == response["work"]["actual"]
         and response["work"]["bounds"] == preview["work_bounds"]
         and previous_counts["logical_cases_accounted"] == preview["work_bounds"]["logical_cases"]
         and committed["at_ns"] <= state["reply"]["at_ns"] and all(
            committed["event"][key] == response[key] for key in ("run_id", "status", "result")),
         "Missing, out-of-order or mismatched committed progress and structured reply")
    return {key: committed[key] for key in ("at_ns", "utc_ns")}


def file_identity(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def saved_expected(root, loaded, response, installed):
    """Bind the original canonical index after both ordinary receipts and teardown."""
    run_id = response["run_id"]
    design = loaded["request"]["arguments"]["design_folder"]
    must(design == "flying-wing-1" and isinstance(run_id, str) and RUN.fullmatch(run_id), "Invalid returned run owner")
    runs = root / "inputs/designs" / design / "runs"
    run = runs / run_id
    result = run / "result.json"
    must(response["result"] == response["result_path"] == str(result)
         and run.resolve(strict=True) == run and result.resolve(strict=True) == result
         and {path.name for path in runs.iterdir()} == {run_id}, "Claimed saved run is not the unique canonical destination")
    with os.fdopen(os.open(result, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC), "rb") as stream:
        first = os.fstat(stream.fileno())
        must(stat.S_ISREG(first.st_mode) and 0 < first.st_size <= MAX_INDEX, "Saved result index is missing or over limit")
        raw = stream.read(MAX_INDEX + 1)
        second = os.fstat(stream.fileno())
    after = result.stat()
    must(file_identity(first) == file_identity(second) == file_identity(after) and len(raw) == first.st_size,
         "Saved result bytes or ownership changed during read")
    saved = json.loads(raw)
    must(saved["schema"] == "fw-routine-result-v1" and saved["kind"] == "mission" and saved["design_folder"] == design
         and saved["solver_deployment"] == installed["native"] and saved["omissions"] == response["omissions"]
         and all(saved[key] == response[key] for key in (
             "status", "parent_run_id", "investigation", "revision", "configuration", "plan_fingerprint",
             "plan_fingerprint_input", "work", "bindings", "input_hashes", "mission", "mission_declaration",
             "scheduler_evidence", "run_id", "result",
         )), "Canonical saved index differs from its bound ordinary response")
    scheduler = run / "scheduler.json"
    must(saved["scheduler_evidence"]["file"] == "scheduler.json" and scheduler.resolve(strict=True) == scheduler
         and scheduler.is_file() and scheduler.stat().st_size <= MAX_INDEX
         and preflight.checksum(scheduler) == saved["scheduler_evidence"]["sha256"],
         "Saved scheduler index differs from its receipt")
    identity = dict(schema=TREE_EXPECTED, run_id=run_id, design_folder=design, revision=saved["revision"],
                    configuration=saved["configuration"]["id"], configuration_fingerprint=saved["configuration"]["fingerprint"],
                    plan_fingerprint=saved["plan_fingerprint"], model_sha256=loaded["prepared"]["model_sha256"],
                    avl_sha256=preflight.AVL, result_sha256=preflight.digest(raw),
                    input_hashes=loaded["input_hashes"], snapshot_hashes=loaded["snapshot_hashes"])
    return run, identity


@asynccontextmanager
async def mcp_session(server, output):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    settings = StdioServerParameters(command=server["argv"][0], args=server["argv"][1:], cwd=server["cwd"],
                                     env=server["environment"])
    with (output / "server.log").open("x", encoding="utf-8") as log:
        async with stdio_client(settings, errlog=log) as (read, write):
            async with ClientSession(read, write) as session:
                yield session


async def cancel_mcp_request(session, request_id, reason):
    from mcp.types import ClientNotification, CancelledNotification, CancelledNotificationParams

    await session.send_notification(ClientNotification(CancelledNotification(
        params=CancelledNotificationParams(requestId=request_id, reason=reason),
    )))


async def watch(guard, limits, state, boundary, cancellation):
    import anyio

    while True:
        try:
            guard.check()
        except (OSError, ValueError) as error:
            reason = str(error) if isinstance(error, ControllerError) else "resource_supervision_lost"
        else:
            reason = state.get("progress_fault")
            if reason is None and state.get("deadline_ns") and monotonic_ns() >= state["deadline_ns"]:
                reason = "ordinary_receipt_timeout" if state.get("submission") else "server_startup_timeout"
        if reason and state.get("stop") is None:
            state["stop"] = reason
            state["stop_at_ns"] = (state["deadline_ns"] if reason in {"ordinary_receipt_timeout", "server_startup_timeout"}
                                   else monotonic_ns())
            boundary("stop_requested", reason=reason)
            scope = state.get("scope")
            if scope is not None and state.get("request_id") is not None and state.get("reply") is None:
                try:
                    with anyio.move_on_after(limits["cleanup_timeout_s"] / 2) as send_scope:
                        await cancellation(state["session"], state["request_id"], reason)
                    boundary("cancel_notice_timeout" if send_scope.cancel_called else "cancel_notice_sent",
                             request_id=state["request_id"])
                except Exception as error:
                    boundary("cancel_notice_failed", type=type(error).__name__)
                with anyio.move_on_after(limits["cleanup_timeout_s"] / 2):
                    while state.get("scope") is scope and state.get("reply") is None:
                        await anyio.sleep(.1)
            if scope is not None and state.get("scope") is scope:
                scope.cancel()
        await anyio.sleep(.1)


def verify_server_process(pid, server):
    process = process_identity(pid)
    args = Path(f"/proc/{pid}/cmdline").read_bytes().rstrip(b"\0").split(b"\0")
    must(process["ppid"] == os.getpid() and args == [os.fsencode(arg) for arg in server["argv"]]
         and Path(f"/proc/{pid}/exe").resolve(strict=True) == Path(server["argv"][0]).resolve(strict=True),
         "Live stdio process differs from the registered installed server")
    return process


def allow_startup_or_submission(state, guard):
    if reason := state.get("stop") or state.get("progress_fault"):
        raise ControllerError(reason)
    try:
        guard.check()
    except ControllerError as error:
        state["stop"], state["stop_at_ns"] = str(error), monotonic_ns()
        raise
    if monotonic_ns() >= state["deadline_ns"]:
        state["stop"], state["stop_at_ns"] = "server_startup_timeout", state["deadline_ns"]
        raise ControllerError(state["stop"])


@asynccontextmanager
async def supervised_stdio(state, guard, session_factory, server, output):
    import anyio

    try:
        # The scope must be visible before stdio's async enter can yield to the watchdog.
        with anyio.CancelScope() as startup:
            state["scope"] = startup
            allow_startup_or_submission(state, guard)
            async with session_factory(server, output) as session:
                allow_startup_or_submission(state, guard)
                yield session
        must(not startup.cancelled_caught, state.get("stop") or "server_startup_cancelled")
    finally:
        state["scope"] = None


async def clean_processes(guard, deadline_ns, boundary):
    import anyio

    while True:
        left = guard.others()
        observed = monotonic_ns()
        if not left or observed >= deadline_ns:
            break
        await anyio.sleep(min(.1, (deadline_ns - observed) / 1e9))
    clean = not left and observed <= deadline_ns
    boundary("cleanup_checked", cleanup_deadline_ns=deadline_ns, observed_ns=observed, deadline_met=clean,
             remaining=[process_identity(pid) for pid in left if Path(f"/proc/{pid}/stat").exists()])
    return clean


async def run_one(root, output, registration_sha, loaded, transport, guard, limits, *,
                  session_factory=mcp_session, cancellation=cancel_mcp_request):
    import anyio

    prepared, server = loaded["prepared"], loaded["server"]
    installed = preflight.owned_json(root, "installed.json", prepared["installed"])
    old_receipt = preflight.owned_json(root, "preview-receipt.json", loaded["registration"]["preview_receipt_sha256"])
    events, state = [], {}
    result = None
    error = None
    with ((output / "boundaries.jsonl").open("xb") as boundaries, (output / "progress.jsonl").open("xb") as progress):
        def boundary(name, **fields):
            transport.write_boundary(boundaries, name, **fields)

        async def receive(amount, total, message):
            frame = {**clocks(), "progress": amount, "total": total, "message": message}
            frame_json(progress, frame)
            try:
                event = json.loads(message)
                must(isinstance(event, dict), "Invalid progress object")
                events.append({**frame, "event": event})
                if event["event"] == "plan_ready":
                    must(sum(row["event"]["event"] == "plan_ready" for row in events) == 1
                         and event["plan_fingerprint"] == loaded["preview"]["plan_fingerprint"]
                         and event["work_bounds"] == loaded["preview"]["work_bounds"], "Live plan-ready differs from preview")
                if event["event"] == "committed":
                    state["commit_received"] = {key: frame[key] for key in ("at_ns", "utc_ns")}
                    boundary("commit_event_received", observed_ns=frame["at_ns"], observed_utc_ns=frame["utc_ns"],
                             run_id=event["run_id"], status=event["status"])
            except (TypeError, ValueError, KeyError) as failure:
                if state.get("progress_fault") is None:
                    state["progress_fault"] = "malformed_or_mismatched_progress"
                boundary("progress_rejected", type=type(failure).__name__)

        boundary("before_stdio", resource_members=guard.members())
        must(not guard.others(), "Unrelated processes already occupy the dedicated controller scope")
        must(not any((root / "tmp").iterdir()), "The arm's private temporary directory contains stale state")
        async with anyio.create_task_group() as monitoring:
            monitoring.start_soon(watch, guard, limits, state, boundary, cancellation)
            try:
                state["deadline_ns"] = monotonic_ns() + int(limits["hard_receipt_timeout_s"] * 1e9)
                async with supervised_stdio(state, guard, session_factory, server, output) as session:
                    state["session"] = session
                    pids = guard.others()
                    must(len(pids) == 1, "Expected one fresh installed MCP subprocess")
                    boundary("stdio_started", server=verify_server_process(pids[0], server))
                    with anyio.CancelScope() as active:
                        state["scope"] = active
                        allow_startup_or_submission(state, guard)
                        with anyio.fail_after(limits["hard_receipt_timeout_s"]):
                            initialization = await session.initialize()
                            tools = await session.list_tools()
                        raw_startup = initialization.model_dump(mode="json", by_alias=True)
                        tool_list = tools.model_dump(mode="json", by_alias=True)
                        preflight.write_json(output / "initialize.json", raw_startup)
                        preflight.write_json(output / "server-tools.json", tool_list)
                        offered = [tool for tool in tool_list["tools"] if tool["name"] == "screen_design"]
                        must(initialization.protocolVersion == old_receipt["protocol_version"]
                             and len(offered) == 1 and offered[0] == preflight.owned_json(
                                 root, "tool-schema.json", old_receipt["files"]["tool-schema.json"]),
                             "Installed MCP startup protocol or screen tool differs from its preview")
                        boundary("stdio_initialized", protocol=initialization.protocolVersion)
                        pre_dispatch(root, registration_sha, loaded, guard)
                        must(guard.others() == pids, "Unexpected work, or the stdio process was replaced before dispatch")
                        verify_server_process(pids[0], server)
                        allow_startup_or_submission(state, guard)
                        state["request_id"] = session._request_id  # Match the covered installed stdio client's next call.
                        must(type(state["request_id"]) is int and state["request_id"] >= 0, "Unavailable exact MCP cancellation ID")
                        state["submission"] = clocks()
                        state["deadline_ns"] = state["submission"]["at_ns"] + int(limits["hard_receipt_timeout_s"] * 1e9)
                        boundary("submission", observed_ns=state["submission"]["at_ns"],
                                 observed_utc_ns=state["submission"]["utc_ns"], request_id=state["request_id"],
                                 request_sha256=loaded["registration"]["screen_request_sha256"])
                        reply = await session.call_tool("screen_design", arguments=loaded["request"]["arguments"],
                                                        progress_callback=receive,
                                                        read_timeout_seconds=timedelta(seconds=prepared["client_timeout_s"]))
                        state["reply"] = clocks()
                        boundary("ordinary_reply_received", observed_ns=state["reply"]["at_ns"],
                                 observed_utc_ns=state["reply"]["utc_ns"], is_error=bool(reply.isError))
                        preflight.write_json(output / "reply-envelope.json", reply.model_dump(mode="json", by_alias=True))
                        if isinstance(reply.structuredContent, dict):
                            result = reply.structuredContent
                            preflight.write_json(output / "response.json", result)
                        must(not reply.isError and result is not None, "Ordinary MCP response is an error or unstructured")
                        must(state["reply"]["at_ns"] <= state["deadline_ns"], "Ordinary MCP response missed its hard receipt ceiling")
                    state["scope"] = None
                    state["deadline_ns"] = None
            except Exception as failure:
                error = str(failure) if isinstance(failure, ControllerError) else type(failure).__name__
                boundary("startup_or_request_failed", reason=error)
                detail = {"type": type(failure).__name__, "message": str(failure)}
                protocol = getattr(failure, "error", None)
                if protocol is not None and hasattr(protocol, "model_dump"):
                    detail["mcp_error"] = protocol.model_dump(mode="json", by_alias=True)
                preflight.write_json(output / "transport-failure.json", detail)
            finally:
                state["scope"] = None
                state["deadline_ns"] = None
            boundary("stdio_closed")
            try:
                began = state.get("stop_at_ns") or (state.get("reply") or {}).get("at_ns") or monotonic_ns()
                deadline = began + int(limits["cleanup_timeout_s"] * 1e9)
                clean = await clean_processes(guard, deadline, boundary)
            except (OSError, ValueError) as failure:
                error = error or (str(failure) if isinstance(failure, ControllerError) else type(failure).__name__)
                clean = False
            state["cleanup_verified"] = clean
            try:
                guard.check()
            except (OSError, ValueError) as failure:
                error = error or (str(failure) if isinstance(failure, ControllerError) else type(failure).__name__)
                boundary("post_cleanup_admission_lost", reason=error)
            monitoring.cancel_scope.cancel()
    if not clean:
        return {**summarize(state, result, error), "status": "cleanup_unverified"}
    if error or state.get("stop") or state.get("progress_fault"):
        return {**summarize(state, result, error), "status": "incomplete"}
    try:
        must(result is not None and "submission" in state and "reply" in state, "No complete ordinary receipt")
        transport.validate_response(result, loaded["preview"], {"package_model_sha256": prepared["model_sha256"]},
                                    {"input_hashes": loaded["input_hashes"]})
        commit = validate_events(events, loaded["preview"], result, state)
        if result["status"] == "not_started":
            return {**summarize(state, result, None), "status": "not_started"}
        clean_support(loaded, result, installed)
        run, expected = saved_expected(root, loaded, result, installed)
        summary = {**summarize(state, result, None), "status": result["status"], "ordinary_commit": commit,
                   "saved_run": str(run), "saved_result_sha256": expected["result_sha256"]}
        if result["status"] == "completed":
            must(not result["omissions"], "Completed screen reports omitted work")
            summary["verify_tree_expected"] = expected
        return summary
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as failure:
        reason = str(failure) if isinstance(failure, ControllerError) else type(failure).__name__
        return {**summarize(state, result, reason), "status": "receipt_rejected"}


def summarize(state, result, error):
    return dict(submission=state.get("submission"), ordinary_reply=state.get("reply"),
                ordinary_commit_observed=state.get("commit_received"),
                cleanup_verified=state.get("cleanup_verified"), service_status=result.get("status") if result is not None else None,
                stop_reason=state.get("stop"), failure=error)


def unverified_candidates(root):
    runs = root / "inputs/designs/flying-wing-1/runs"
    if runs.is_symlink() or not runs.is_dir() or runs.resolve() != runs:
        return []
    return [{"name": item.name, "type": "directory" if item.is_dir() and not item.is_symlink() else "other"}
            for item in sorted(runs.iterdir())]


async def admitted(args, entry, stopped):
    import anyio

    root, output = args.root, args.output
    registration_sha = args.expected_registration_sha256
    record = preflight.owned_json(root, "registration.json", registration_sha)
    prepared = preflight.owned_json(root, "prepared.json", record["prepared_sha256"])
    guard = Guard(entry, args.control_fd, stopped)
    with guard.open(prepared["git"]):
        with anyio.fail_after(entry["hard_receipt_timeout_s"]):
            while not guard.go:
                guard.check()
                if not guard.go:
                    await anyio.sleep(.1)
        marker = root / "registration-consumed.json"
        must(not marker.exists() and not marker.is_symlink(), "The registered arm was already consumed")
        loaded = preflight.load_registration(root, registration_sha)
        transport = load_transport(prepared["git"])
        verified_controller = prepared["deployment"]["controller"]
        must(Path(verified_controller["path"]).resolve(strict=True) == Path(__file__).resolve()
             and verified_controller["sha256"] == record["controller_sha256"] == preflight.checksum(Path(__file__)),
             "Executable controller differs from the reviewed deployment")
        must(prepared["time_limit_s"] < entry["hard_receipt_timeout_s"] < prepared["client_timeout_s"],
             "Require a service work cutoff before hard receipt and longer MCP transport timeout")
        guard.check()
        start_record(root, output, registration_sha, args.expected_admission_sha256, guard)
        preflight.write_json(output / "admission.json", entry)
        for name, sha in (("screen-request.json", record["screen_request_sha256"]),
                          ("registration.json", registration_sha)):
            raw = same_file(root, name, sha).read_bytes()
            must(preflight.digest(raw) == sha, "Private source artifact changed while retaining it")
            transport.save(output / name, raw)
        preview_raw = preflight.canonical(loaded["preview"])
        transport.save(output / "preview-response.json", preview_raw)
        result = await run_one(root, output, registration_sha, loaded, transport, guard, entry)
        return result["status"], seal_capture(args, result, guard=guard)


@contextmanager
def signal_stops(stopped):
    def notify(_signum, _frame):
        stopped.set()
    prior = {sig: signal.signal(sig, notify) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    finally:
        for sig, handler in prior.items():
            signal.signal(sig, handler)


def seal_capture(args, result, *, guard=None):
    output = args.output
    if result["status"] == "completed":
        must(guard is not None, "No live supervisor at the completed capture seal")
        guard.check()
        expected = result.pop("verify_tree_expected")
        result["verify_tree_expected_sha256"] = preflight.write_json(output / "verify-tree-expected.json", expected)
    artifacts = capture_artifacts(output)
    if result["status"] == "completed":
        guard.check()
    index = dict(schema=CAPTURE, registration_sha256=args.expected_registration_sha256,
                 admission_sha256=args.expected_admission_sha256, capture=result, finished=clocks(),
                 unverified_candidates=unverified_candidates(args.root) if result["status"] != "completed" else [],
                 artifacts=artifacts)
    return preflight.write_json(output / "capture-index.json", index)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--expected-registration-sha256", required=True)
    parser.add_argument("--admission", type=Path, required=True)
    parser.add_argument("--expected-admission-sha256", required=True)
    parser.add_argument("--control-fd", required=True, type=int)
    args = parser.parse_args()
    os.umask(0o077)
    root, output = args.root, args.output
    try:
        preflight.private_path(root)
        preflight.private_path(output, fresh=True)
        must(not root.is_relative_to(output) and not output.is_relative_to(root)
             and root.stat().st_dev == output.parent.stat().st_dev and args.control_fd > 2,
             "Capture must be fresh, disjoint, on registered ext4 and use the inherited control descriptor")
        entry = preflight.read_json(args.admission, args.expected_admission_sha256, exact=True)
        review_admission(entry, args.expected_registration_sha256)
        output.mkdir(mode=0o700)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Stock controller admission setup failed ({type(error).__name__}).\n")
    stopped = Event()
    try:
        import anyio

        with signal_stops(stopped):
            status, sealed = anyio.run(admitted, args, entry, stopped)
    except Exception as error:
        reason = str(error) if isinstance(error, (ControllerError, preflight.PreflightError)) else type(error).__name__
        status = "incomplete" if (output / "started.json").exists() else "blocked"
        sealed = seal_capture(args, dict(status=status, failure=reason))
    print(sealed)
    return 0 if status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
