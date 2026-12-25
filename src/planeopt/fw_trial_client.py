"""Run the opt-in installed flying-wing routine over MCP stdio."""

import argparse
import asyncio
from hashlib import file_digest, sha256
import json
from math import isfinite
import os
from pathlib import Path
import signal
import sys
from time import monotonic_ns, time_ns


ENGINE = "fw-successor-routine-v1"
CONFIGURATIONS = ("stock-direct-v1", "stock-direct-v2")
THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
           "NUMEXPR_NUM_THREADS", "NUMBA_NUM_THREADS", "BLIS_NUM_THREADS")
CLEANUP_S = 180
PROTOCOL_VERSION = "2025-11-25"
# Match the stock readers' ceiling for a complete wire frame. FastMCP can
# include both structured JSON and an escaped, pretty-printed legacy text copy.
MAX_MCP_FRAME_BYTES = 128 * 1024**2


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def write_synced(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(path, raw):
    pending = path.with_suffix(".tmp")
    write_synced(pending, raw)
    os.replace(pending, path)
    sync_directory(path.parent)


def make_request(args):
    common = {"design_folder": args.design_folder}
    if args.action == "investigations":
        return {"name": "list_investigations", "arguments": {**common, "run_id": args.run_id}}
    common.update(engine=ENGINE, configuration=args.configuration, time_limit_s=args.work_timeout_s,
                  compute={"mode": "custom", "cpu_limit": args.cpu_limit, "use_accelerators": False})
    if args.action == "recheck":
        return {"name": "investigate", "arguments": {
            **common, "run_id": args.run_id, "requests": [{"id": args.investigation, "cases": args.case}],
        }}
    mission = json.loads(args.mission.read_bytes())
    if mission.get("schema") != "fw-routine-declaration-v1" or mission.get("revision") != args.revision:
        raise ValueError("The mission declaration must identify the submitted revision")
    return {"name": "screen_design", "arguments": {
        **common, "candidate_revision": args.revision, "mission_declaration": mission,
        "preview": args.action == "preview",
    }}


def require_preview(path, request, command):
    if path is None:
        raise ValueError("Run requires --preview-receipt from a successful preview")
    old_request = (path / "request.json").read_bytes()
    raw = (path / "response.json").read_bytes()
    receipt_raw = (path / "receipt.json").read_bytes()
    receipt = json.loads(receipt_raw)
    if (receipt["status"] != "preview_ready" or receipt["server_command"] != command
            or receipt["response_sha256"] != sha256(raw).hexdigest()
            or receipt["request_sha256"] != sha256(old_request).hexdigest()):
        raise ValueError("The retained preview receipt does not authenticate its request and response")
    finished = json.loads((path / "delivery.json").read_bytes())
    if finished["receipt_deadline_missed"] or finished["receipt_sha256"] != sha256(receipt_raw).hexdigest():
        raise ValueError("The retained preview delivery does not authenticate its committed receipt")
    expected = {**request, "arguments": {**request["arguments"], "preview": True}}
    if json.loads(old_request) != expected:
        raise ValueError("Run inputs and limits differ from the retained preview")
    return json.loads(raw)


def server_command(args):
    command = [sys.executable, "-I", "-B", "-m", "planeopt.mvp_server",
               "--designs-root", str(args.designs_root.resolve(strict=True)),
               "--catalog", str(args.catalog.resolve(strict=True)),
               "--compute-mode", "custom", "--cpu-limit", str(args.cpu_limit), "--no-accelerators",
               "--routine-avl", str(args.avl.resolve(strict=True))]
    if args.configuration == "stock-direct-v2":
        command.extend(("--routine-experiment", args.configuration))
    if args.flow5 is not None:
        command.extend(("--routine-flow5", str(args.flow5.absolute())))
        for path in args.flow5_lib:
            command.extend(("--routine-flow5-lib", str(path.absolute())))
    return command


def server_environment():
    env = {name: os.environ[name] for name in ("HOME", "TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME", "LANG",
                                               "PLANEOPT_AVL_CLAF")
           if name in os.environ}
    return {**env, **dict.fromkeys(THREADS, "1"), "PATH": os.defpath, "QT_QPA_PLATFORM": "offscreen"}


async def send(process, method, params, *, request_id=None):
    frame = {"jsonrpc": "2.0", "method": method, "params": params}
    if request_id is not None:
        frame["id"] = request_id
    process.stdin.write(json_bytes(frame))
    await process.stdin.drain()


async def receive(process, request_id, progress):
    while True:
        try:
            raw = await process.stdout.readuntil(b"\n")
        except asyncio.LimitOverrunError as error:
            raise ValueError(f"MCP stdio frame exceeds the {MAX_MCP_FRAME_BYTES}-byte limit") from error
        except asyncio.IncompleteReadError as error:
            reason = ("MCP server closed stdout during a partial frame" if error.partial
                      else "MCP server closed stdout before replying")
            raise EOFError(reason) from error
        frame = json.loads(raw)
        if frame.get("jsonrpc") != "2.0":
            raise ValueError("Expected an MCP JSON-RPC 2.0 frame")
        if frame.get("method") == "notifications/progress":
            params = frame["params"]
            if params.get("progressToken") != request_id:
                raise ValueError("The server reported progress for a different request")
            progress(json.loads(params["message"]))
        elif frame.get("id") == request_id:
            if "error" in frame:
                raise ValueError(f"MCP request failed: {frame['error']}")
            return frame["result"]


def server_identity(pid):
    from select import poll, POLLIN

    pidfd = os.pidfd_open(pid)
    try:
        exit_poll = poll()
        exit_poll.register(pidfd, POLLIN)
        path = Path("/proc") / str(pid)
        def generation():
            stat = (path / "stat").read_bytes().rsplit(b") ", 1)[1].split()
            return (*map(int, stat[1:4]), int(stat[19]))

        initial = generation()
        group = (path / "cgroup").read_bytes().removesuffix(b"\n")
        checked = generation()
        checked_group = (path / "cgroup").read_bytes().removesuffix(b"\n")
        client_group = Path("/proc/self/cgroup").read_bytes().removesuffix(b"\n")
        if (initial != checked or checked != generation() or exit_poll.poll(0)
                or initial[:3] != (os.getpid(), pid, pid)
                or not group.startswith(b"0::") or b"\n" in group or group != checked_group or group != client_group):
            raise ValueError("Original server process identity or cgroup could not be verified")
        return pidfd, exit_poll, {"pid": pid, "start_ticks": initial[3], "process_group": pid,
                                  "cgroup": os.fsdecode(group.removeprefix(b"0::"))}
    except BaseException:
        os.close(pidfd)
        raise


async def finish_server(process, outcome, call, capture_reply, pidfd):
    process.stdin.close()

    async def drain_and_wait():
        if call is not None:
            try:
                reply = await call
                if capture_reply and "reply" not in outcome:
                    outcome["reply"] = reply
                    outcome["reply_received_ns"] = monotonic_ns()
                    outcome["late_reply"] = True
            except Exception as error:
                outcome["stdio_tail"] = {"type": type(error).__name__, "message": str(error)}
        # Drain before waiting so a final write cannot block process exit.
        while await process.stdout.read(65536):
            pass
        return await process.wait()

    waiter = asyncio.create_task(drain_and_wait())
    for escalation, timeout in ((None, CLEANUP_S), ("terminate", 5), ("kill", 5)):
        if escalation is not None and process.returncode is None:
            outcome["stdio_escalation"] = escalation
            try:
                if pidfd is not None:
                    sig = signal.SIGTERM if escalation == "terminate" else signal.SIGKILL
                    signal.pidfd_send_signal(pidfd, sig)
                elif sys.platform != "linux":
                    getattr(process, escalation)()
                else:
                    outcome["stdio_escalation"] = "missing_pidfd"
            except ProcessLookupError:
                pass
        try:
            return await asyncio.wait_for(asyncio.shield(waiter), timeout)
        except TimeoutError:
            continue
    waiter.cancel()
    await asyncio.gather(waiter, return_exceptions=True)
    raise TimeoutError("MCP server wait or stdout closure could not be verified")


async def exchange(command, request, args, output, outcome, expected):
    loop = asyncio.get_running_loop()
    interrupted = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, interrupted.set)
    interrupt = asyncio.create_task(interrupted.wait())
    process = call = request_id = exit_poll = pidfd = None
    capture_reply = False
    try:
        with (output / "server.log").open("xb") as log, (output / "events.jsonl").open("xb") as events:
            try:
                async with asyncio.timeout(args.startup_timeout_s):
                    process = await asyncio.create_subprocess_exec(
                        *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=log,
                        cwd=output, env=server_environment(), limit=MAX_MCP_FRAME_BYTES - 1,
                        start_new_session=sys.platform == "linux",
                    )
                    outcome["server_pid"] = process.pid
                    if sys.platform == "linux":
                        pidfd, exit_poll, outcome["server_identity"] = server_identity(process.pid)
                    await send(process, "initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                                      "clientInfo": {"name": "planeopt-fw", "version": "1"}},
                               request_id=0)
                    call = asyncio.create_task(receive(process, 0, lambda row: None))
                    await asyncio.wait((call, interrupt), return_when=asyncio.FIRST_COMPLETED)
                    if interrupted.is_set():
                        outcome["status"] = "cancelled"
                        return
                    initialized = call.result()
                    call = None
                    if initialized["protocolVersion"] != PROTOCOL_VERSION:
                        raise ValueError(f"Unsupported MCP protocol {initialized['protocolVersion']!r}")
                    await send(process, "notifications/initialized", {})

                def progress(row):
                    elapsed = (monotonic_ns() - outcome["submitted_ns"]) / 1e9
                    events.write(json_bytes({"received_s": elapsed, "request_id": request_id, "event": row}))
                    events.flush()
                    if row["event"] in {"case_accounted", "plan_ready", "committed", "retraction"} or row.get("milestone"):
                        label = row.get("case_id") or row.get("milestone") or ""
                        if row["event"] == "case_accounted":
                            count = row["counters"]["logical_cases_accounted"]
                            label = f"{count} accounted  {label}  {row['support']}"
                        print(f"{elapsed:8.2f} s  {row['event']}  {label}", flush=True)
                    if capture_reply and row["event"] == "committed":
                        outcome["commit_notice"] = row
                        outcome["commit_notice_received_s"] = elapsed

                async def invoke(tool_request, identifier, *, ordinary):
                    nonlocal request_id, call, capture_reply
                    if interrupted.is_set():
                        outcome["status"] = "cancelled"
                        return None
                    capture_reply = ordinary
                    request_id = identifier
                    await send(process, "tools/call", {**tool_request, "_meta": {"progressToken": request_id}},
                               request_id=request_id)
                    call = asyncio.create_task(receive(process, request_id, progress))
                    await asyncio.wait((call, interrupt), return_when=asyncio.FIRST_COMPLETED)
                    if interrupted.is_set():
                        if not call.done():
                            outcome["status"] = "cancelled"
                            return None
                        outcome["interruption_raced_with_reply"] = True
                    result = call.result()
                    if ordinary:
                        outcome["reply_received_ns"] = monotonic_ns()
                    call = request_id = None
                    return result

                outcome["submitted_ns"] = monotonic_ns()
                outcome["submitted_utc_ns"] = time_ns()
                deadline = loop.time() + args.receipt_timeout_s
                async with asyncio.timeout_at(deadline):
                    if expected is not None:
                        preview = {**request, "arguments": {**request["arguments"], "preview": True}}
                        check = await invoke(preview, 1, ordinary=False)
                        if check is None:
                            return
                        raw = json_bytes(check)
                        publish(output / "pre_submit_preview.json", raw)
                        outcome["pre_submit_preview_sha256"] = sha256(raw).hexdigest()
                        if check.get("isError") or check.get("structuredContent") != expected:
                            outcome["status"] = "preview_mismatch"
                            return
                    await asyncio.sleep(0)
                    if loop.time() >= deadline:
                        raise TimeoutError("Client deadline elapsed before ordinary submission")
                    outcome["ordinary_request_started_ns"] = monotonic_ns()
                    reply = await invoke(request, 2 if expected is not None else 1, ordinary=True)
                    if reply is not None:
                        outcome["reply"] = reply
            except TimeoutError:
                outcome["status"] = "timed_out"
            except Exception as error:
                outcome["failure"] = {"type": type(error).__name__, "message": str(error)}
            finally:
                if process is not None:
                    if request_id is not None and outcome["status"] in {"cancelled", "timed_out"}:
                        try:
                            async with asyncio.timeout(2):
                                await send(process, "notifications/cancelled",
                                           {"requestId": request_id, "reason": outcome["status"]})
                            outcome["cancellation_sent"] = True
                            outcome["cancelled_request_id"] = request_id
                        except (TimeoutError, OSError):
                            outcome["cancellation_sent"] = False
                    outcome["server_returncode"] = await finish_server(process, outcome, call, capture_reply, pidfd)
                    if exit_poll is not None:
                        outcome["server_pidfd_exit_observed"] = bool(exit_poll.poll(0))
                for stream in (events, log):
                    stream.flush()
                    os.fsync(stream.fileno())
    finally:
        outcome["interruption_observed"] = interrupted.is_set()
        if pidfd is not None:
            os.close(pidfd)
        interrupt.cancel()
        await asyncio.gather(interrupt, return_exceptions=True)
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(sig)


def classify(args, outcome, reply, expected):
    response = reply.get("structuredContent")
    if outcome["status"] != "failed" or outcome.get("failure"):
        return outcome["status"]
    if not outcome["server_cleanup_ok"]:
        return "cleanup_unverified"
    if reply.get("isError") or not isinstance(response, dict):
        return "server_error"
    if args.action == "investigations":
        if response.get("run_id") != args.run_id or response.get("engine") != ENGINE:
            return "binding_mismatch"
        return "read"
    configuration = response.get("configuration")
    if isinstance(configuration, dict):
        configuration = configuration.get("id")
    if response.get("engine") != ENGINE or configuration != args.configuration:
        return "binding_mismatch"
    if args.action == "preview":
        if (response.get("schema") == "fw-routine-preview-v1" and response.get("revision") == args.revision
                and response.get("plan_fingerprint") and response.get("native_host") == "linux"
                and not response.get("native_availability")):
            return "preview_ready"
        return "preview_unavailable"
    if response.get("status") == "not_started":
        return "not_started"
    commit = outcome.get("commit_notice", {})
    if (response.get("status") not in {"completed", "partial"} or not response.get("run_id")
            or any(commit.get(key) != response.get(key) for key in ("run_id", "status", "result"))
            or not response.get("result")):
        return "commit_unverified"
    if args.action == "run" and (response.get("revision") != args.revision or response.get("plan_fingerprint") != expected["plan_fingerprint"]):
        return "binding_mismatch"
    if args.action == "recheck" and response.get("parent_run_id") != args.run_id:
        return "binding_mismatch"
    run_id = response["run_id"]
    if not isinstance(run_id, str) or Path(run_id).name != run_id or run_id in {"", ".", ".."}:
        return "binding_mismatch"
    saved = args.designs_root.resolve() / args.design_folder / "runs" / run_id / "result.json"
    if saved != Path(response["result"]) or saved.resolve() != saved or not saved.is_file():
        return "commit_unverified"
    saved_raw = saved.read_bytes()
    record = json.loads(saved_raw)
    keys = ("run_id", "revision", "engine", "configuration", "parent_run_id", "plan_fingerprint", "status")
    if any(record.get(key) != response.get(key) for key in keys):
        return "binding_mismatch"
    outcome["saved_result_sha256"] = sha256(saved_raw).hexdigest()
    return "committed"


def run(args):
    command = server_command(args)
    request = make_request(args)
    expected = require_preview(args.preview_receipt, request, command) if args.action == "run" else None
    output = args.output.resolve()
    output.mkdir(mode=0o700)
    sync_directory(output.parent)
    raw = json_bytes(request)
    write_synced(output / "request.json", raw)
    outcome = {"status": "failed", "client_pid": os.getpid()}
    started_ns = monotonic_ns()
    try:
        asyncio.run(exchange(command, request, args, output, outcome, expected))
    except Exception as error:
        outcome["failure"] = {"type": type(error).__name__, "message": str(error)}
    events = output / "events.jsonl"
    if events.is_file():
        with events.open("rb") as stream:
            outcome["events_sha256"] = file_digest(stream, "sha256").hexdigest()
    reply = outcome.pop("reply", {})
    response = reply.get("structuredContent")
    # Preserve the raw MCP envelope, including errors without structured content.
    reply_raw = json_bytes(reply)
    publish(output / "reply.json", reply_raw)
    response_raw = json_bytes(response)
    publish(output / "response.json", response_raw)
    outcome["server_cleanup_ok"] = (
        outcome.get("server_returncode") == 0 and "stdio_escalation" not in outcome
        and (sys.platform != "linux" or outcome.get("server_pidfd_exit_observed") is True)
    )
    try:
        if outcome.get("late_reply") and outcome["status"] in {"cancelled", "timed_out"}:
            terminal = {**outcome, "status": "failed"}
            outcome["late_result_status"] = classify(args, terminal, reply, expected)
            if digest := terminal.get("saved_result_sha256"):
                outcome["saved_result_sha256"] = digest
        status = classify(args, outcome, reply, expected)
    except (OSError, ValueError, TypeError, KeyError) as error:
        status = "commit_unverified" if outcome["status"] == "failed" else outcome["status"]
        outcome["failure"] = {"type": type(error).__name__, "message": str(error)}
    submitted_ns = outcome.get("submitted_ns")
    reply_ns = outcome.get("reply_received_ns")
    ordinary_ns = outcome.get("ordinary_request_started_ns")
    prepared_ns = monotonic_ns()
    receipt = json_bytes({
        **outcome, "schema": "planeopt-fw-receipt-v1", "status": status,
        "tool": request["name"], "server_command": command,
        "request_sha256": sha256(raw).hexdigest(), "response_sha256": sha256(response_raw).hexdigest(),
        "reply_sha256": sha256(reply_raw).hexdigest(),
        "startup_s": (submitted_ns - started_ns) / 1e9 if submitted_ns else None,
        "submission_through_ordinary_reply_s": (reply_ns - submitted_ns) / 1e9 if reply_ns else None,
        "ordinary_request_roundtrip_s": (reply_ns - ordinary_ns) / 1e9 if reply_ns else None,
        "elapsed_before_receipt_commit_s": (prepared_ns - submitted_ns) / 1e9 if submitted_ns else None,
    })
    publish(output / "receipt.json", receipt)
    committed_ns = monotonic_ns()
    elapsed = (committed_ns - submitted_ns) / 1e9 if submitted_ns else None
    overrun = elapsed is not None and elapsed > args.receipt_timeout_s
    publish(output / "delivery.json", json_bytes({
        "receipt_sha256": sha256(receipt).hexdigest(), "receipt_committed_ns": committed_ns,
        "submission_through_committed_receipt_s": elapsed, "receipt_deadline_missed": overrun,
    }))
    label = response.get("run_id") if isinstance(response, dict) else None
    print(f"{status}  {label or ''}  {output / 'receipt.json'}", flush=True)
    return 0 if status in {"preview_ready", "committed", "read"} and not overrun else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preview", "run", "investigations", "recheck"))
    for name in ("designs-root", "catalog", "avl", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--design-folder", required=True)
    parser.add_argument("--configuration", choices=CONFIGURATIONS, required=True)
    parser.add_argument("--revision")
    parser.add_argument("--mission", type=Path)
    parser.add_argument("--preview-receipt", type=Path)
    parser.add_argument("--run-id")
    parser.add_argument("--investigation")
    parser.add_argument("--case", action="append")
    parser.add_argument("--flow5", type=Path)
    parser.add_argument("--flow5-lib", type=Path, action="append", default=[])
    parser.add_argument("--cpu-limit", type=int, choices=range(1, 9), default=8)
    parser.add_argument("--startup-timeout-s", type=float, default=60)
    parser.add_argument("--work-timeout-s", type=float, default=5100)
    parser.add_argument("--receipt-timeout-s", type=float, default=5400)
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Use the Linux installation, including inside WSL")
    if not (isfinite(args.startup_timeout_s) and args.startup_timeout_s > 0
            and 0 < args.work_timeout_s < args.receipt_timeout_s <= 5400):
        parser.error("Use positive finite timeouts with work timeout < receipt timeout <= 5400 s")
    if args.flow5 is None and args.flow5_lib or args.flow5 is not None and len(args.flow5_lib) != 3:
        parser.error("Provide --flow5 and all of its --flow5-lib paths together")
    if args.action in {"preview", "run"} and (not args.revision or args.mission is None):
        parser.error("Preview and run require --revision and --mission")
    if args.action in {"investigations", "recheck"} and not args.run_id:
        parser.error("Investigations and recheck require the saved --run-id")
    if args.action == "recheck" and (not args.investigation or not args.case):
        parser.error("Recheck requires --investigation and at least one --case from investigations")
    try:
        return run(args)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"planeopt-fw: {error}\n")
