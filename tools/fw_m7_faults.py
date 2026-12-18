"""Exercise M7 faults over MCP using an isolated public-wing copy."""

import argparse
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from hashlib import file_digest
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import signal
import socket
import subprocess
import sys
from threading import Event
from time import perf_counter


ROUTINE = "fw-successor-routine-v1"
STOCK = "stock-direct-v1"


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")


def _owned(path, root):
    path = path.absolute()
    if (path != root and root not in path.parents) or path.resolve(strict=True) != path:
        raise ValueError(f"Fault fixture leaves its declared root: {path}")
    return path


def _checked_copy(source, source_root, target, target_root):
    source = _owned(source, source_root)
    if source.is_dir():
        for item in source.rglob("*"):
            _owned(item, source_root)
        shutil.copytree(source, target, symlinks=True)
        for item in target.rglob("*"):
            _owned(item, target_root)
    else:
        shutil.copy2(source, target, follow_symlinks=False)
    _owned(target, target_root)


def copy_revision(args, request):
    if request["design_folder"] != "flying-wing-1" or request["candidate_revision"] != "b06":
        raise ValueError("This public probe is defined for flying-wing-1 revision b06")
    designs_root = args.designs_root.resolve(strict=True)
    original = _owned(designs_root / "flying-wing-1", designs_root)
    workspace = args.output.resolve() / "isolated"
    design = workspace / "designs" / original.name
    design.mkdir(parents=True, exist_ok=False)
    for name in ("intent.yaml", "workbook.xlsx"):
        _checked_copy(original / name, original, design / name, workspace)
    _checked_copy(original / "geometry/b06", original, design / "geometry/b06", workspace)
    catalog = args.catalog.resolve(strict=True)
    _checked_copy(catalog, catalog, workspace / "catalog", workspace)
    for run in dict.fromkeys((args.parent, args.legacy_run, args.m1_run)):
        if run:
            if not _RUN_ID.fullmatch(run) or run.endswith("."):
                raise ValueError("Expected an owned saved run ID")
            _checked_copy(original / "runs" / run, original, design / "runs" / run, workspace)
    return design


def run_hashes(design):
    runs = design / "runs"
    if not runs.exists():
        return {}
    _owned(runs, design)
    result = {}
    for route in sorted(runs.iterdir()):
        if route.name.startswith("."):
            continue
        _owned(route, runs)
        if not route.is_dir():
            continue
        digests = {}
        for path in sorted(route.rglob("*")):
            _owned(path, route)
            if path.is_file():
                with path.open("rb") as stream:
                    digests[path.relative_to(route).as_posix()] = file_digest(stream, "sha256").hexdigest()
        result[route.name] = digests
    return result


def owned_pid(path):
    data = json.loads(path.read_bytes())
    pid = data["pid"]
    ticks = data["start_ticks"]
    if type(pid) is not int or pid <= 1 or type(ticks) is not int or ticks <= 0 or _process_ticks(pid) != ticks:
        raise RuntimeError("Fault supervisor process no longer matches its startup identity")
    return pid


def _process_ticks(pid):
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19])
    except FileNotFoundError:
        return None


def _server(argv):
    """Set only the requested operator fault and run the package's normal MCP entry point."""
    from planeopt import fw_successor_routine_service as routine
    from planeopt.mvp_runtime import EvaluationRuntime
    from planeopt.mvp_server import main

    isolated = Path(os.environ["PLANEOPT_M7_FAULT_ISOLATED"]).resolve(strict=True)
    pid_path = Path(os.environ["PLANEOPT_M7_FAULT_PID"])
    if (isolated.name != "isolated" or pid_path.parent != isolated.parent
            or not re.fullmatch(r"[a-z0-9-]+-server-pid[.]json", pid_path.name)):
        raise ValueError("Fault supervisor identity must stay in its isolated evidence workspace")
    with pid_path.open("x", encoding="utf-8") as marker:
        json.dump({"pid": os.getpid(), "start_ticks": _process_ticks(os.getpid())}, marker)
    mode = os.environ.get("PLANEOPT_M7_FAULT_MODE")
    stopping = Event()
    if mode == "deliberate-stop":
        signal.signal(signal.SIGUSR1, lambda *_: stopping.set())
    if mode == "memory":
        available = EvaluationRuntime.available_worker_memory
        EvaluationRuntime.available_worker_memory = staticmethod(lambda: min(available(), 256 * 1024**2))
    run = routine.run_routine_request

    async def controlled(*args, **kwargs):
        if mode == "deliberate-stop":
            kwargs["stop_and_save"] = stopping
        if mode == "edit-after-plan" and not kwargs.get("preview"):
            original = kwargs.get("event")
            target = isolated / "designs/flying-wing-1"
            if Path(args[0]).resolve(strict=True) != target:
                raise RuntimeError("The mutation arm received a design outside its isolated workspace")
            source = _owned(target / "intent.yaml", isolated)

            def change_after_plan(event):
                if original:
                    original(event)
                if event["event"] == "plan_ready":
                    with source.open("ab") as stream:
                        stream.write(b"\n# deliberate operator fault during bound request\n")

            kwargs["event"] = change_after_plan
        return await run(*args, **kwargs)

    routine.run_routine_request = controlled
    sys.argv = [sys.argv[0], *argv]
    main()


class Check:
    def __init__(self, args, design):
        self.args = args
        self.design = design
        self.evidence = args.output.resolve()
        self.cases = {}

    @asynccontextmanager
    async def connection(self, name, mode=None):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        pid_path = self.evidence / f"{name}-server-pid.json"
        cli = ["-B", str(Path(__file__).resolve()), "_server", "--designs-root", str(self.design.parent),
               "--catalog", str(self.design.parent.parent / "catalog")]
        if self.args.avl:
            cli.extend(("--routine-avl", str(self.args.avl.resolve(strict=True))))
        if self.args.avl_sha256:
            cli.extend(("--routine-avl-sha256", self.args.avl_sha256))
        if self.args.flow5:
            cli.extend(("--routine-flow5", str(self.args.flow5.absolute())))
        for library in self.args.flow5_lib:
            cli.extend(("--routine-flow5-lib", str(library.absolute())))
        env = {key: os.environ[key] for key in ("TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME") if key in os.environ}
        env.update({"PLANEOPT_M7_FAULT_PID": str(pid_path), "PLANEOPT_M7_FAULT_MODE": mode or "",
                    "PLANEOPT_M7_FAULT_ISOLATED": str(self.design.parent.parent),
                    "PYTHONPATH": os.pathsep.join(str(path.resolve(strict=True)) for path in self.args.dependency_root),
                    "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                    "NUMBA_NUM_THREADS": "1", "QT_QPA_PLATFORM": "offscreen"})
        server = StdioServerParameters(command=str(self.args.server_python.absolute()), args=cli,
                                       env=env, cwd=self.evidence)
        with (self.evidence / f"{name}-server.log").open("w", encoding="utf-8") as log:
            async with stdio_client(server, errlog=log) as (read, write_stream):
                async with ClientSession(read, write_stream) as session:
                    await session.initialize()
                    yield session, pid_path

    async def call(self, session, label, tool, arguments, *, progress_hook=None, timeout=1800):
        from mcp import McpError

        request = {"name": tool, "arguments": arguments}
        evidence = self.evidence / label
        evidence.mkdir()
        write(evidence / "request.json", request)
        events = []
        started = perf_counter()

        with (evidence / "events.jsonl").open("w", encoding="utf-8") as stream:
            async def receive(_sequence, _total, message):
                if not message:
                    return
                event = dict(json.loads(message), received_s=perf_counter() - started)
                events.append(event)
                stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
                stream.flush()
                if progress_hook:
                    await progress_hook(event)

            try:
                response = await session.call_tool(tool, arguments=arguments, progress_callback=receive,
                                                   read_timeout_seconds=timedelta(seconds=timeout))
                body = response.structuredContent if response.structuredContent is not None else {
                    "content": [item.model_dump(mode="json") for item in response.content],
                }
                failure = bool(response.isError)
            except McpError as error:
                body, failure = {"protocol_error": {"code": error.error.code, "message": error.error.message}}, True
        write(evidence / "response.json", body)
        self.cases[label] = {"error": failure, "received_s": perf_counter() - started,
                             "native_starts": sum(row["event"] == "native_started" for row in events)}
        return body, failure, events


def must(value, condition):
    if not condition:
        raise RuntimeError(f"M7 public fault failed: {value}")


def require_reservation(path, owner, git):
    from psutil import Process

    if path is None or not path.is_absolute() or not owner:
        raise ValueError("The native arm requires an absolute shared reservation and its exact owner")
    repository = Path(__file__).resolve().parents[1]
    common = subprocess.check_output(
        [git, "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=repository, text=True,
    ).strip()
    if sys.platform == "linux" and PureWindowsPath(common).drive:
        common = subprocess.check_output(["wslpath", "-u", common], text=True).strip()
    common_dir = Path(common).resolve(strict=True)
    expected = common_dir / "fw-solver-native.lock"
    if path != expected or _owned(path, common_dir) != expected or not expected.is_dir():
        raise ValueError("Expected the exclusive reservation in this repository's absolute Git common directory")
    marker = _owned(expected / "owner.json", expected)
    marker_bytes = marker.read_bytes()
    record = json.loads(marker_bytes)
    pid = record.get("pid")
    ticks = _process_ticks(pid) if type(pid) is int and pid > 1 else None
    if (record.get("host") != socket.gethostname() or record.get("owner") != owner
            or type(ticks) is not int or ticks <= 0):
        raise ValueError("The reservation does not match the named live owner on this host")
    started = datetime.fromisoformat(record["start_utc"])
    now = datetime.now(timezone.utc)
    if started.utcoffset() != timedelta(0) or started > now or Process(pid).create_time() > started.timestamp() + 1.:
        raise ValueError("Reservation time is inconsistent with the actual owner process")
    info = expected.stat()
    return (info.st_dev, info.st_ino, marker_bytes, pid, ticks)


def no_new_native(events):
    return all(row["event"] != "native_started" for row in events)


def no_surviving_attempt(events):
    starts = [row for row in events if row["event"] == "native_started"]
    if not starts or any(type(row.get("pid")) is not int or row["pid"] <= 1
                         or type(row.get("start_ticks")) is not int or row["start_ticks"] <= 0 for row in starts):
        return False
    for row in starts:
        current = _process_ticks(row["pid"])
        if current == row["start_ticks"]:
            return False
    return True



def server_has_no_children(pid_path):
    from psutil import Process

    return not Process(owned_pid(pid_path)).children(recursive=True)


async def fail_closed(check, screen, baseline):
    from asyncio import gather

    preview = {**screen, "preview": True}
    async with check.connection("preflight") as (client, _):
        body, error, events = await check.call(client, "preview", "screen_design", preview)
        must("authenticated B06 preview", not error and body.get("schema") == "fw-routine-preview-v1"
             and "run_id" not in body and no_new_native(events))
        for label, options in (
            ("reserved-config", {**screen, "configuration": "stock-roll-v1"}),
            ("missing-config", {key: value for key, value in screen.items() if key != "configuration"}),
            ("legacy-routine-option", {**screen, "engine": "legacy"}),
        ):
            body, rejected, events = await check.call(client, label, "screen_design", options)
            must(label, rejected and no_new_native(events) and not body.get("run_id"))
        if check.args.parent:
            parent_options = {"design_folder": check.design.name, "run_id": check.args.parent}
            data, failure, _ = await check.call(client, "investigation-list", "list_investigations", parent_options)
            must("saved parent investigations", not failure and data.get("investigations"))
            item = data["investigations"][0]
            selected = {"id": item["id"], "cases": [item["cases"][0]["id"]]}
            mixed = [selected, {"id": item["id"], "cases": ["stale-unadvertised-case"]}]
            investigate = {**parent_options, "engine": ROUTINE, "configuration": STOCK}
            body, rejected, events = await check.call(
                client, "mixed-invalid", "investigate", {**investigate, "requests": mixed},
            )
            must("mixed invalid selection", rejected and no_new_native(events) and not body.get("run_id")
                 and "stale-unadvertised-case" in json.dumps(body))
            body, rejected, events = await check.call(
                client, "rollback-legacy-cannot-run-routine-child", "investigate",
                {**parent_options, "requests": [selected]},
            )
            must("legacy selector does not run a routine child", rejected and no_new_native(events))
            readers = await gather(
                check.call(client, "simultaneous-evaluation", "get_evaluation", parent_options),
                check.call(client, "simultaneous-inventory", "list_results", parent_options),
            )
            must("simultaneous readers on an immutable parent", all(not result[1] for result in readers)
                 and readers[0][0]["run_id"] == readers[1][0]["run"]["run_id"] == check.args.parent)
        else:
            selected = None
        if check.args.legacy_run:
            options = {"design_folder": check.design.name, "run_id": check.args.legacy_run}
            original, error, _ = await check.call(client, "rollback-legacy-read", "get_evaluation", options)
            must("read legacy run", not error and original["engine"] == "legacy")
            _, rejected, events = await check.call(
                client, "rollback-routine-cannot-run-legacy-child", "investigate",
                {**options, "engine": ROUTINE, "configuration": STOCK, "requests": [{"id": "trim", "cases": ["wrong"]}]},
            )
            must("routine selector does not run a legacy child", rejected and no_new_native(events))

        if check.args.m1_run:
            other = {"design_folder": check.design.name, "run_id": check.args.m1_run}
            evidence, error, _ = await check.call(client, "rollback-m1-read", "get_evaluation", other)
            must("read M1 run", not error and evidence["engine"] == "fw-successor-m1")
            options = {**other, "engine": ROUTINE, "configuration": STOCK,
                       "requests": [{"id": "direct_powered", "cases": ["wrong"]}]}
            _, rejected, events = await check.call(client, "rollback-routine-cannot-run-m1-child", "investigate", options)
            must("routine selector does not run an M1 child", rejected and no_new_native(events))
        if check.args.parent:
            options = {"design_folder": check.design.name, "run_id": check.args.parent, "engine": "fw-successor-m1",
                       "requests": [{"id": "direct_cruise", "cases": ["warm-forward-expected-cruise-off"]}]}
            _, rejected, events = await check.call(client, "rollback-m1-cannot-run-routine-child", "investigate", options)
            must("M1 selector does not run a routine child", rejected and no_new_native(events))

    async with check.connection("memory", "memory") as (client, _):
        body, error, events = await check.call(client, "resource-exhaustion", "screen_design", screen)
        must("server admission refuses exhausted memory", not error and body.get("status") == "not_started"
             and body.get("reason_code") == "resource_memory_exhausted" and no_new_native(events))

    source = check.design / "intent.yaml"
    original = source.read_bytes()
    try:
        async with check.connection("stale", "edit-after-plan") as (client, _):
            body, rejected, events = await check.call(client, "stale-after-plan", "screen_design", screen)
            must("post-submission edit rejected before dispatch", rejected and no_new_native(events)
                 and not body.get("run_id") and "changed after snapshot" in json.dumps(body))
    finally:
        source.write_bytes(original)
    must("all fail-closed probes leave published bytes unchanged", run_hashes(check.design) == baseline)
    return selected


async def native_faults(check, screen, selected, baseline, lease):
    from mcp.types import CancelledNotification, CancelledNotificationParams, ClientNotification

    def verify_lease():
        current = require_reservation(check.args.reservation, check.args.reservation_owner, check.args.git)
        must("native reservation is the original operator lease", current == lease)

    if selected:
        verify_lease()
        async with check.connection("child") as (client, pid_path):
            body, error, events = await check.call(client, "duplicate-valid", "investigate", {
                "design_folder": check.design.name, "run_id": check.args.parent,
                "engine": ROUTINE, "configuration": STOCK, "requests": [selected, selected],
            })
            must("duplicate selection produced one scoped child", not error and body.get("parent_run_id") == check.args.parent
                 and body["investigation"]["selected"] == selected["cases"] and body.get("run_id")
                 and no_surviving_attempt(events) and server_has_no_children(pid_path))
            dispatched = [row["case_id"] for row in events if row["event"] == "case_dispatched"]
            starts = [row["attempt_id"] for row in events if row["event"] == "native_started"]
            reaped = [row["attempt_id"] for row in events if row["event"] == "native_finished"]
            scoped = set(selected["cases"]) | set(body["investigation"]["dependencies"]) | {"geometry"}
            counts = body["work"]["actual"]
            must("deduplicated child dispatched only its scoped dependencies",
                 set(selected["cases"]) <= set(dispatched) <= scoped
                 and len(dispatched) == len(set(dispatched)) == counts["logical_cases_dispatched"]
                 and len(starts) == len(set(starts)) == counts["native_processes_started"]
                 and sorted(starts) == sorted(reaped) and counts["native_processes_reaped"] == len(reaped)
                 and counts["native_processes_started"] <= body["work"]["bounds"]["native_processes_started"])
    verify_lease()
    async with check.connection("deliberate-stop", "deliberate-stop") as (client, pid_path):
        signalled = False

        async def stop(event):
            nonlocal signalled
            if event["event"] == "native_started" and not signalled:
                pid = owned_pid(pid_path)
                os.kill(pid, signal.SIGUSR1)
                write(check.evidence / "stop-save-signal.json",
                      {"signal": "SIGUSR1", "pid": pid, "trigger_sequence": event["sequence"]})
                signalled = True

        body, error, events = await check.call(client, "stop-save", "screen_design", screen, progress_hook=stop)
        must("deliberate stop publishes reasoned partial evidence", signalled and not error
             and body.get("status") == "partial" and body.get("run_id") and no_surviving_attempt(events)
             and server_has_no_children(pid_path) and "Stopped on request" in json.dumps(body.get("omissions", {})))

    before_cancel = run_hashes(check.design)
    verify_lease()
    async with check.connection("cancellation") as (client, pid_path):
        request_id = client._request_id  # MCP attaches this ID to the next progress-bearing call.
        cancelled = False

        async def cancel(event):
            nonlocal cancelled
            if event["event"] == "native_started" and not cancelled:
                cancelled = True
                reason = "M7 public hard cancellation fault"
                await client.send_notification(ClientNotification(CancelledNotification(
                    params=CancelledNotificationParams(requestId=request_id, reason=reason),
                )))
                write(check.evidence / "hard-cancel-notification.json",
                      {"method": "notifications/cancelled", "request_id": request_id,
                       "reason": reason, "trigger_sequence": event["sequence"]})

        body, error, events = await check.call(
            client, "hard-cancel", "screen_design", screen, progress_hook=cancel, timeout=30,
        )
        must("hard cancellation follows a real native start and returns no receipt",
             cancelled and error and body.get("protocol_error") == {"code": 0, "message": "Request cancelled"}
             and not body.get("run_id"))
        preview, error, _ = await check.call(
            client, "queue-after-cancel", "screen_design", {**screen, "preview": True}, timeout=45,
        )
        must("cancellation released lock and reaped native attempts",
             not error and preview["schema"] == "fw-routine-preview-v1" and no_surviving_attempt(events)
             and server_has_no_children(pid_path))
    must("hard cancellation did not publish", run_hashes(check.design) == before_cancel)
    async with check.connection("restart") as (client, _):
        for run in before_cancel:
            body, error, _ = await check.call(
                client, f"restart-read-{run}", "get_evaluation", {"design_folder": check.design.name, "run_id": run},
            )
            must(f"restart could read {run}", not error and body["run_id"] == run)
    after = run_hashes(check.design)
    must("original parent/legacy files remain byte-identical", all(after[key] == value for key, value in baseline.items()))


async def run(args):
    args.output.mkdir(parents=True, exist_ok=False)
    skipped = {}
    if args.parent is None:
        for name in ("mixed-invalid", "simultaneous-readers", "rollback-legacy-to-routine", "duplicate-valid"):
            skipped[name] = "No completed routine parent was supplied"
    if args.legacy_run is None:
        skipped["rollback-routine-to-legacy"] = "No saved legacy development run was supplied"
    if args.m1_run is None:
        skipped["rollback-routine-to-m1"] = "No saved M1 run was supplied"
    if not args.execute_native:
        for name in ("duplicate-valid", "stop-save", "hard-cancel", "restart-read"):
            skipped.setdefault(name, "Native fault arm was not selected")
    design, check, baseline = None, None, None
    failure = None
    try:
        payload = json.loads(args.request.read_bytes())
        screen = payload["arguments"]
        must("explicit public routine request",
             payload["name"] == "screen_design" and screen.get("configuration") == STOCK and screen.get("engine") == ROUTINE
             and not screen.get("preview"))
        lease = (require_reservation(args.reservation, args.reservation_owner, args.git)
                 if args.execute_native else None)
        design = copy_revision(args, screen)
        check = Check(args, design)
        baseline = run_hashes(design)
        selected = await fail_closed(check, screen, baseline)
        if args.execute_native:
            await native_faults(check, screen, selected, baseline, lease)
    except BaseException as error:
        failure = f"{type(error).__name__}: {error}"
        if not isinstance(error, (RuntimeError, ValueError)):
            raise
    finally:
        latest, inspection_error = None, None
        if design is not None:
            try:
                latest = run_hashes(design)
            except BaseException as error:
                inspection_error = error
        verified = (all(latest.get(key) == value for key, value in baseline.items())
                    if latest is not None and baseline is not None else None)
        write(args.output / "summary.json", {
            "schema": "fw-m7-public-faults-v1", "calls": check.cases if check else {},
            "native_arm": args.execute_native, "skipped": skipped,
            "failure": failure or (f"{type(inspection_error).__name__}: {inspection_error}" if inspection_error else None),
            "run_integrity_error": str(inspection_error) if inspection_error else None,
            "published_runs": sorted(latest) if latest is not None else [],
            "original_runs_unchanged": verified,
        })
        if failure is None and inspection_error:
            raise inspection_error
    if failure:
        print(failure, file=sys.stderr)
    print(args.output / "summary.json")
    return int(bool(failure))


def main():
    import anyio

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("designs-root", "catalog", "request", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--server-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--dependency-root", type=Path, action="append", default=[])
    parser.add_argument("--avl", type=Path)
    parser.add_argument("--avl-sha256")
    parser.add_argument("--parent")
    parser.add_argument("--legacy-run")
    parser.add_argument("--m1-run")
    parser.add_argument("--flow5", type=Path)
    parser.add_argument("--flow5-lib", type=Path, action="append", default=[])
    parser.add_argument("--execute-native", action="store_true")
    parser.add_argument("--reservation", type=Path)
    parser.add_argument("--reservation-owner")
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    return anyio.run(run, args)


if __name__ == "__main__":
    if sys.argv[1:2] == ["_server"]:
        _server(sys.argv[2:])
    else:
        raise SystemExit(main())
