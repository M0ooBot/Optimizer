"""Study-only transport for serial paired ordinary MCP requests."""

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import timedelta
from hashlib import file_digest, sha256
import json
from math import isfinite
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from time import monotonic_ns, time_ns
from uuid import uuid4
from zipfile import ZipFile


PLAN_SCHEMA = "fw-m9-transport-plan-v1"
CAPTURE_SCHEMA = "fw-m9-client-capture-v1"
ENGINE = "fw-successor-routine-v1"
CONFIGURATION = "stock-direct-v1"
STOCK_METHOD = "avl-stock-3.52-v1"
STOCK_SHA = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
DEFAULT_TRANSPORT_TIMEOUT_S = 14_400
DIRECT_HANDOFF = "27ca95cee0d2f8f5aef95abc481d0092e4b7850f"
CORRECTED_SERVICE = "8d70dcd1dae579ee0488bf99043e5a02e33ca01b"
CORRECTED_WHEEL = "e93ba564c65a25afef4b1ae459d1ecdf57ec39ae9a13a7e541031150d2512a50"
PILOT_PURPOSE = "stock-b19-pilot"
PILOT_REQUEST_SHA = "20cfdb2b44587ea941bbc96a1d801450c409de4253bb1470eca4c8de6dabe8b0"
ARMS = ("baseline", "candidate")
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
THREADS = dict.fromkeys(("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
                         "NUMEXPR_NUM_THREADS", "NUMBA_NUM_THREADS", "BLIS_NUM_THREADS"), "1")
REQUEST_FIELDS = {"design_folder", "candidate_revision", "engine", "configuration", "compute", "mission_declaration"}
VENV_PROBE = (
    "import importlib.util, json, sys, sysconfig; spec=importlib.util.find_spec('planeopt'); "
    "print(json.dumps({'prefix': sys.prefix, 'purelib': sysconfig.get_path('purelib'), "
    "'origin': spec.origin if spec else None, 'paths': sys.path}))"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def pinned_file(root, binding):
    path = Path(os.path.abspath(root / binding["path"]))
    real = path.resolve(strict=True)
    require(real.is_file() and digest(real) == binding["sha256"], "Artifact differs from its plan digest")
    # An interpreter symlink inside an approved venv must be invoked there.
    return path


def resolved_dir(root, name):
    path = (root / name).resolve(strict=True)
    require(path.is_dir(), "Expected a staged directory in the operator plan")
    return path


def verify_wheel_payload(wheel, package):
    """Check the installed application files independently of its reported model digest."""
    with ZipFile(wheel) as archive:
        names = [PurePosixPath(name) for name in archive.namelist()
                 if name.startswith("planeopt/") and not name.endswith("/")]
        require(PurePosixPath("planeopt/__init__.py") in names and len(set(names)) == len(names)
                and all(".." not in name.parts for name in names), "Wheel lacks a unique planeopt payload")
        expected = {Path(*name.parts[1:]): name.as_posix() for name in names}
        observed = {file.relative_to(package) for file in package.rglob("*")
                    if file.is_file() and "__pycache__" not in file.relative_to(package).parts}
        require(observed == expected.keys(), "Installed planeopt package file inventory differs from the approved wheel")
        for relative, member in expected.items():
            file = package / relative
            require(file.resolve(strict=True) == file and file.read_bytes() == archive.read(member),
                    f"Installed planeopt bytes differ from the approved wheel: {relative.as_posix()}")


def dependency_entries(path):
    entries = path.read_text(encoding="utf-8").splitlines()
    require(path.suffix == ".pth" and len(entries) == 2 and len(set(entries)) == 2
            and all(Path(entry).is_absolute() and Path(entry).is_dir() for entry in entries),
            "Expected exactly two literal absolute paths in the reviewed dependency file")
    return entries


def verify_installed_package(python, wheel, dependency_file=None):
    """Use a solver-free process with the same isolated interpreter as the server."""
    entries = dependency_entries(dependency_file) if dependency_file is not None else None
    if entries is not None:
        require(dependency_file.resolve().is_relative_to(python.parent.parent.resolve())
                and set(dependency_file.parent.glob("*.pth")) == {dependency_file},
                "The pilot venv has an unapproved dependency configuration")
    observed = json.loads(subprocess.check_output([str(python), "-I", "-c", VENV_PROBE], timeout=30))
    prefix = Path(observed["prefix"]).resolve(strict=True)
    purelib = Path(observed["purelib"]).resolve(strict=True)
    package = purelib / "planeopt"
    require(prefix == python.parent.parent.resolve() and (prefix / "pyvenv.cfg").is_file()
            and purelib.is_relative_to(prefix) and observed["origin"] is not None
            and Path(observed["origin"]).resolve(strict=True) == package / "__init__.py",
            "The reviewed venv does not load planeopt from its installed site-packages")
    if entries is not None:
        require(dependency_file.resolve().parent == purelib
                and [entry for entry in observed["paths"] if entry in entries] == entries,
                "The approved path-only dependency file differs from the venv's active dependency roots")
    verify_wheel_payload(wheel, package)


def load_request(root, slot):
    request_raw = pinned_file(root, slot["request"]).read_bytes()
    preview_raw = pinned_file(root, slot["preview"]).read_bytes()
    require(sha256(request_raw).hexdigest() == slot["request"]["sha256"]
            and sha256(preview_raw).hexdigest() == slot["preview"]["sha256"],
            "A request or preview changed while it was captured")
    request, preview = json.loads(request_raw), json.loads(preview_raw)
    args = request["arguments"]
    require(set(request) == {"name", "arguments"} and request["name"] == "screen_design"
            and args.keys() <= REQUEST_FIELDS and args["engine"] == ENGINE and args["configuration"] == CONFIGURATION,
            "Expected an ordinary stock-direct request without overrides or a deadline")
    require(preview["schema"] == "fw-routine-preview-v1" and preview["engine"] == ENGINE
            and preview["configuration"]["id"] == CONFIGURATION and preview["revision"] == args["candidate_revision"],
            "Frozen preview differs from the submitted routine request")
    require(re.fullmatch(r"[0-9a-f]{64}", preview["configuration"]["fingerprint"]),
            "Frozen preview lacks a bound configuration fingerprint")
    resources, compute = preview["resources"], args["compute"]
    workers, slots, memory = (resources[key] for key in ("workers", "cpu_slots", "memory_mib"))
    require(all(type(value) is int for value in (workers, slots, memory))
            and 1 <= workers <= min(5, slots) and 1 <= slots <= 8 and 0 < memory <= 12288
            and resources["math_threads_per_worker"] == 1
            and compute == {"mode": "custom", "cpu_limit": slots, "use_accelerators": False},
            "Frozen preview exceeds the admitted stock worker, CPU or memory limits")
    preimage = preview["plan_fingerprint_input"]
    encoded = json.dumps(preimage, sort_keys=True, allow_nan=False).encode()
    require(sha256(encoded).hexdigest() == preview["plan_fingerprint"]
            and all(preimage[key] == preview[key] for key in ("configuration", "cases", "work_bounds"))
            and all(resources[key] == limit for key, limit in preimage["resource_policy"].items()),
            "Frozen preview preimage or resource policy differs")
    return request_raw, preview_raw, request, preview


def load_plan(path, expected_sha256, *, pilot_only=False):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected_sha256, "Operator plan differs from the independently reviewed digest")
    plan = json.loads(raw)
    root = path.resolve().parent
    require(plan["schema"] == PLAN_SCHEMA and plan["handoff"]["name"] == "DIRECT"
            and re.fullmatch(r"[0-9a-f]{40}", plan["handoff"]["commit"]),
            "Only a reviewed stock DIRECT handoff may use this wrapper")
    arm_names = ("baseline",) if pilot_only else ARMS
    require(set(plan["arms"]) == set(arm_names), "Operator plan arms differ from the selected mode")
    require((plan.get("purpose") == PILOT_PURPOSE) == pilot_only, "The one-cold pilot requires an explicit pilot plan and flag")
    if pilot_only:
        require(plan["handoff"]["commit"] == DIRECT_HANDOFF
                and plan["handoff"].get("service_revision") == CORRECTED_SERVICE
                and plan["arms"]["baseline"]["wheel"]["sha256"] == CORRECTED_WHEEL
                and "dependency_paths" in plan["arms"]["baseline"]
                and len(plan["workloads"]) == 1,
                "The pilot requires the exact corrected DIRECT deployment and one public workload")
    for arm in plan["arms"].values():
        require(arm["method"] == STOCK_METHOD and arm["stock_executable"]["sha256"] == STOCK_SHA,
                "DIRECT accepts only the installed stock method and digest")
        require(re.fullmatch(r"[0-9a-f]{64}", arm["package_model_sha256"]), "Missing installed model digest")
        for key in ("server_python", "wheel", "stock_executable"):
            pinned_file(root, arm[key])
        if "dependency_paths" in arm:
            dependency_entries(pinned_file(root, arm["dependency_paths"]))
        flow5 = arm.get("flow5")
        if flow5 is not None:
            require(len(flow5["libraries"]) == 3, "Flow5 needs its three reviewed libraries")
            for binding in (flow5["worker"], *flow5["libraries"]):
                pinned_file(root, binding)
    if not pilot_only:
        baseline, candidate = (plan["arms"][name] for name in ARMS)
        require(baseline["wheel"]["sha256"] == candidate["wheel"]["sha256"]
                and baseline["package_model_sha256"] == candidate["package_model_sha256"]
                and baseline.get("flow5") == candidate.get("flow5"),
                "Stock arms use different service or Flow5 deployments")
    workload_ids, design_roots = set(), []
    previous = None
    require(plan["workloads"], "Expected at least one declared public workload")
    for workload in plan["workloads"]:
        label, starting = workload["id"], workload["starting_arm"]
        require(re.fullmatch(r"[a-z0-9][a-z0-9-]*", label) and label not in workload_ids
                and starting in arm_names and starting != previous and set(workload["arms"]) == set(arm_names),
                "Workload names, arms and alternating starting order must be predeclared")
        require(isinstance(workload["input_hashes"], dict) and workload["input_hashes"], "Missing reviewed input hashes")
        workload_ids.add(label)
        previous = starting
        common = None
        for slot in workload["arms"].values():
            _, _, request, preview = load_request(root, slot)
            if pilot_only:
                methods = preview["methods"]["methods_used"]
                require(slot["request"]["sha256"] == PILOT_REQUEST_SHA
                        and request["arguments"]["candidate_revision"] == "b19"
                        and preview["resources"]["workers"] == 5 and preview["resources"]["cpu_slots"] == 8
                        and preview["resources"]["memory_mib"] == 12288
                        and {"bare neutral VSM", "flow5 thick panel comparison"} <= set(methods)
                        and plan["arms"]["baseline"].get("flow5"),
                        "The B19 pilot requires five workers, eight CPUs, the full memory ceiling and both diagnostics")
            binding = (request["arguments"], preview["cases"], preview["work_bounds"], preview["resources"])
            require(common is None or common == binding, "The two stock arms declare different physical work")
            common = binding
            designs = resolved_dir(root, slot["designs_root"])
            resolved_dir(root, slot["catalog"])
            require(all(not designs.is_relative_to(other) and not other.is_relative_to(designs)
                        for other in design_roots), "Stock arms or workloads share writable design roots")
            design_roots.append(designs)
    timeout = plan.get("transport_timeout_s", DEFAULT_TRANSPORT_TIMEOUT_S)
    require(type(timeout) in (int, float) and isfinite(timeout) and timeout > 300,
            "Transport timeout must leave valid work beyond the five-minute target")
    timedelta(seconds=timeout)
    return raw, plan, root, design_roots


def append(stream, **value):
    stream.write(canonical(value) + b"\n")
    stream.flush()


def save(path, data):
    with path.open("xb") as stream:
        stream.write(data)
    return {"path": path.name, "sha256": sha256(data).hexdigest()}


def write_boundary(stream, kind, *, observed_ns=None, observed_utc_ns=None, **fields):
    append(stream, event=kind, at_ns=monotonic_ns() if observed_ns is None else observed_ns,
           utc_ns=time_ns() if observed_utc_ns is None else observed_utc_ns, **fields)


def validate_response(result, preview, arm, workload):
    if result.get("status") == "not_started":
        require(result.get("engine") == preview["engine"] and result.get("revision") == preview["revision"]
                and result.get("configuration") == preview["configuration"]["id"] and result.get("reason_code")
                and result.get("run_id") is None and result.get("result") is None,
                "Not-started reply differs from the planned request")
        return
    require(result.get("status") in {"completed", "partial"}, "Unrecognized routine reply status")
    require(all(result[key] == preview[key] for key in
                ("engine", "configuration", "revision", "plan_fingerprint", "plan_fingerprint_input")),
            "Live result differs from the frozen preview")
    bindings = result["bindings"]
    require(bindings["solver"]["executable_sha256"] == STOCK_SHA
            and bindings["model_sha256"] == arm["package_model_sha256"]
            and bindings["input_hashes"] == workload["input_hashes"],
            "Live runtime, stock binary or bound inputs differ from the operator plan")


async def capture(session, output, request_raw, preview_raw, request, preview, arm, workload, clock_id, timeout,
                  boundaries, label, before_dispatch=None):
    output.mkdir()
    artifacts = {"request": save(output / "request.json", request_raw),
                 "preview": save(output / "preview.json", preview_raw)}
    wire_errors, plan_events = [], []
    closed = False
    with (output / "capture.jsonl").open("xb") as trace, (output / "wire.jsonl").open("xb") as wire:
        def envelope(record, at_ns, **payload):
            append(trace, record=record, at_ns=at_ns, **payload)

        async def progress(_amount, _total, message):
            at_ns = monotonic_ns()
            if closed:
                write_boundary(boundaries, "late_progress", **label, raw_message=message)
                return
            append(wire, at_ns=at_ns, raw_message=message)
            try:
                event = json.loads(message)
                require(isinstance(event, dict), "Unexpected progress payload")
                envelope("event", at_ns, event=event, raw_message=message)
                if event.get("event") == "plan_ready":
                    plan_events.append(event)
                    require(len(plan_events) == 1 and event["plan_fingerprint"] == preview["plan_fingerprint"]
                            and event["work_bounds"] == preview["work_bounds"],
                            "Live plan_ready differs from frozen preview")
            except (KeyError, TypeError, ValueError) as error:
                wire_errors.append(f"{type(error).__name__}: {error}")

        started_utc = None
        status, failure = "transport_failed", None
        try:
            if before_dispatch is not None:
                before_dispatch()
            require(session is not None, "MCP server did not initialize")
            started_utc, started_ns = time_ns(), monotonic_ns()
            envelope("submission", started_ns, schema=CAPTURE_SCHEMA, clock="monotonic_ns",
                     clock_id=clock_id, kind="normal", delivery="ordinary",
                     request_sha256=sha256(canonical(request)).hexdigest(), preview_sha256=sha256(canonical(preview)).hexdigest())
            write_boundary(boundaries, "submission", observed_ns=started_ns, observed_utc_ns=started_utc, **label)
            reply = await session.call_tool(request["name"], arguments=request["arguments"],
                                            progress_callback=progress, read_timeout_seconds=timedelta(seconds=timeout))
            received_ns = monotonic_ns()
            received_utc = time_ns()
            closed = True
            structured = reply.structuredContent
            result = structured if structured is not None else {"content": [
                item.model_dump(mode="json") for item in reply.content]}
            result_raw = canonical(result)
            artifacts["result"] = save(output / "result.json", result_raw)
            require(not reply.isError and not wire_errors and isinstance(structured, dict),
                    "MCP error, invalid progress or absent structured reply")
            if result.get("status") in {"completed", "partial"}:
                require(len(plan_events) == 1, "Completed or partial reply has no matching plan_ready event")
            validate_response(result, preview, arm, workload)
            envelope("response", received_ns, result_sha256=sha256(result_raw).hexdigest())
            status = result.get("status", "unknown")
        except Exception as error:
            closed = True
            failure = f"{type(error).__name__}: {error}"
            received_ns, received_utc = monotonic_ns(), time_ns()
            envelope("dispatch_blocked" if started_utc is None else "transport_failed", received_ns, reason=failure)
        boundary = "dispatch_blocked" if started_utc is None else "response" if failure is None else "transport_failure"
        write_boundary(boundaries, boundary, observed_ns=received_ns,
                       observed_utc_ns=received_utc, **label, status=status)
    trace_path, wire_path = (output / f"{name}.jsonl" for name in ("capture", "wire"))
    artifacts["capture"] = {"path": trace_path.name, "sha256": digest(trace_path)}
    return {"started_utc_ns": started_utc, "status": status, "failure": failure, "wire_errors": wire_errors,
            "artifacts": artifacts, "wire_capture": {"path": wire_path.name, "sha256": digest(wire_path)}}


@asynccontextmanager
async def installed_server(arm, slot, root, directory, cpu_slots):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    python = pinned_file(root, arm["server_python"])
    dependencies = pinned_file(root, arm["dependency_paths"]) if "dependency_paths" in arm else None
    verify_installed_package(python, pinned_file(root, arm["wheel"]), dependencies)
    avl = pinned_file(root, arm["stock_executable"])
    designs = resolved_dir(root, slot["designs_root"])
    catalog = resolved_dir(root, slot["catalog"])
    temporary = directory / "tmp"
    temporary.mkdir()
    args = ["-I", "-m", "planeopt.mvp_server", "--designs-root", str(designs), "--catalog", str(catalog),
            "--compute-mode", "custom", "--cpu-limit", str(cpu_slots), "--no-accelerators",
            "--routine-avl", str(avl), "--routine-avl-sha256", STOCK_SHA]
    if flow5 := arm.get("flow5"):
        args.extend(("--routine-flow5", str(pinned_file(root, flow5["worker"]))))
        for binding in flow5["libraries"]:
            args.extend(("--routine-flow5-lib", str(pinned_file(root, binding))))
    env = THREADS | dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(temporary)) | {"QT_QPA_PLATFORM": "offscreen"}
    settings = StdioServerParameters(command=str(python), args=args, env=env, cwd=str(directory))
    with (directory / "server.log").open("x", encoding="utf-8") as log:
        async with stdio_client(settings, errlog=log) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


async def run_campaign(plan_path, expected_sha256, output, *, pilot_only=False, server_factory=installed_server,
                       before_dispatch=None):
    raw, plan, root, designs = load_plan(plan_path, expected_sha256, pilot_only=pilot_only)
    if pilot_only and server_factory is installed_server:
        require(before_dispatch is not None and Path(sys.executable) == pinned_file(root, plan["arms"]["baseline"]["server_python"]),
                "The live pilot needs the reviewed venv entrypoint and a validated resource observer")
        before_dispatch()
    out = output.resolve()
    require(not any(out.is_relative_to(folder) for folder in designs), "Capture output must be outside staged design roots")
    out.mkdir()
    save(out / "operator-plan.json", raw)
    attempts, skipped, clock_id = [], [], uuid4().hex
    halted = None
    cleanup_failed = False
    with (out / "boundaries.jsonl").open("xb") as boundaries:
        write_boundary(boundaries, "campaign_start", client_pid=os.getpid(), clock_id=clock_id)
        for workload in plan["workloads"]:
            base = out / workload["id"]
            base.mkdir()
            sessions, stacks, deployments = {}, {}, {}
            first = workload["starting_arm"]
            order = (first,) if pilot_only else (first, next(arm for arm in ARMS if arm != first))
            rounds = ("cold",) if pilot_only else ROUNDS
            try:
                for index, round_name in enumerate(rounds):
                    for arm_name in order if index % 2 == 0 else order[::-1]:
                        slot, arm = workload["arms"][arm_name], plan["arms"][arm_name]
                        identity = {"workload": workload["id"], "arm": arm_name}
                        label = dict(**identity, round=round_name, id=f"{workload['id']}-{round_name}-{arm_name}")
                        if halted is not None:
                            skipped.append(label | {"reason": halted})
                            write_boundary(boundaries, "not_run", **skipped[-1])
                            continue
                        request_raw, preview_raw, request, preview = load_request(root, slot)
                        if arm_name not in stacks:
                            directory = base / f"server-{arm_name}"
                            directory.mkdir()
                            stacks[arm_name] = AsyncExitStack()
                            deployments[arm_name] = identity
                            write_boundary(boundaries, "server_start", **identity)
                            try:
                                sessions[arm_name] = await stacks[arm_name].enter_async_context(
                                    server_factory(arm, slot, root, directory, preview["resources"]["cpu_slots"]))
                            except Exception as error:
                                sessions[arm_name] = None
                                write_boundary(boundaries, "startup_failed", **identity, reason=str(error))
                            else:
                                write_boundary(boundaries, "server_ready", **identity)
                        path = base / f"{round_name}-{arm_name}"
                        row = await capture(sessions[arm_name], path, request_raw, preview_raw, request, preview,
                                            arm, workload, clock_id,
                                            plan.get("transport_timeout_s", DEFAULT_TRANSPORT_TIMEOUT_S), boundaries, label,
                                            before_dispatch=before_dispatch)
                        for record in (*row["artifacts"].values(), row["wire_capture"]):
                            record["path"] = (path / record["path"]).relative_to(out).as_posix()
                        attempts.append(label | row)
                        save(path / "attempt.json", canonical(attempts[-1]) + b"\n")
                        if row["failure"] is not None:
                            halted = "prior transport failure requires server cleanup"
            finally:
                for arm_name in reversed(stacks):
                    identity = deployments[arm_name]
                    write_boundary(boundaries, "cleanup_start", **identity)
                    try:
                        await stacks[arm_name].aclose()
                    except Exception as error:
                        write_boundary(boundaries, "cleanup_failed", **identity, reason=str(error))
                        halted = "prior server cleanup failed"
                        cleanup_failed = True
                    else:
                        write_boundary(boundaries, "cleanup_end", **identity)
        write_boundary(boundaries, "campaign_end", client_pid=os.getpid(), clock_id=clock_id)
    summary = {"schema": "fw-m9-transport-capture-v1", "plan_sha256": expected_sha256,
               "clock_id": clock_id, "attempts": attempts, "not_run": skipped,
               "purpose": PILOT_PURPOSE if pilot_only else "stock-pair-preparation", "eligible_timing_claim": False,
               "cleanup_failed": cleanup_failed}
    save(out / "capture-index.json", canonical(summary) + b"\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--expected-plan-sha256", required=True)
    parser.add_argument("--pilot", action="store_true", help="One cold corrected stock DIRECT B19 request")
    parser.add_argument("--pilot-gate-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.pilot != (args.pilot_gate_fd is not None):
        parser.error("Use launch_pilot.py to start the pilot with a validated observer")
    if args.pilot:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from launch_pilot import launch_gate

        with launch_gate(args.pilot_gate_fd) as observer_alive:
            summary = asyncio.run(run_campaign(args.plan, args.expected_plan_sha256, args.output, pilot_only=True,
                                               before_dispatch=observer_alive))
        if summary["cleanup_failed"] or len(summary["attempts"]) != 1 or summary["attempts"][0]["status"] != "completed":
            raise SystemExit("The pilot did not complete. Retained capture files remain available.")
    else:
        asyncio.run(run_campaign(args.plan, args.expected_plan_sha256, args.output))


if __name__ == "__main__":
    main()
