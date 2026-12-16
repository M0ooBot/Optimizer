"""One private, pinned B19 request through the installed M7 service API."""

import argparse
import asyncio
from collections import deque
from contextlib import suppress
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import sys
from time import monotonic_ns, perf_counter
from uuid import uuid4


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "transport"))
import persistent_mcp as transport

ORDINARY = "ordinary"
FULL = "publication-full"
SINK = "publication-sink"
MODES = (ORDINARY, FULL, SINK)
MODEL_SHA = "9d82a819adc1af30848341fd07c6064b1af289952fc1e4acfbf08598ff58062a"
WIRE_LIMIT = 64 * 1024 * 1024
CLEANUP_S = 60
SCHEMA = "fw-m9-study-api-capture-v1"


def publication_hook():
    sys.path.insert(0, str(HERE.parent / "publication"))
    import study_sink

    return study_sink


def approved_plan(path, digest, mode):
    raw, plan, root, designs = transport.load_plan(path, digest, pilot_only=True)
    arm = plan["arms"]["baseline"]
    transport.require(plan.get("study_mode") == mode and arm["package_model_sha256"] == MODEL_SHA,
                      "Study mode or corrected model differs from the approved plan")
    workload = plan["workloads"][0]
    slot = workload["arms"]["baseline"]
    request_raw, preview_raw, request, preview = transport.load_request(root, slot)
    design = (designs[0] / request["arguments"]["design_folder"]).resolve(strict=True)
    transport.require(design.parent == designs[0] and design.is_dir(), "Invalid private B19 staging")
    return raw, plan, root, workload, arm, slot, design, request_raw, preview_raw, request, preview


def checked_paths(output, design, catalog, mode, study_root):
    output = output.resolve()
    transport.require(all(not output.is_relative_to(staged) and not staged.is_relative_to(output)
                          for staged in (design.parent, catalog)),
                      "Use a separate, fresh private output directory")
    transport.require((study_root is None) == (mode == ORDINARY),
                      "Only publication controls take a marked private study root")
    if study_root is not None:
        hook = publication_hook()
        study_root = study_root.resolve(strict=True)
        transport.require(design.is_relative_to(study_root) and design != study_root
                          and (study_root / ".m9-publication-study").read_bytes() == hook.STUDY_MARKER,
                          "Publication control requires a marked root and private staged design")
    return output, study_root


def assert_affinity():
    transport.require(sys.platform == "linux" and os.sched_getaffinity(0) == set(range(8)),
                      "Run the reviewed B19 study on Linux CPUs 0–7")


async def exchange(mode, invoke, emit, *, hook=None):
    """Invoke once. The sink ends at its dedicated wire record."""
    pending = deque()
    finished = asyncio.Event()
    result = None

    async def call():
        nonlocal result
        result = await invoke(pending.append)
        return result

    async def progress():
        while pending or not finished.is_set():
            while pending:
                event = pending.popleft()
                transport.require(mode != SINK or event["event"] != "committed",
                                  "Publication sink attempted a committed event")
                emit(record="event", event=event)
            with suppress(TimeoutError):
                await asyncio.wait_for(finished.wait(), .02)

    failure = None
    outcome = None
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(progress())
        try:
            if mode == ORDINARY:
                await call()
            else:
                outcome = await hook(call)
        except Exception as error:
            failure = error
        finally:
            finished.set()
    if failure is not None:
        raise failure
    if mode == SINK:
        transport.require(result is None and outcome["published"] is False and outcome["committed_receipt"] is None,
                          "Publication sink returned or published a structured result")
    else:
        transport.require(isinstance(result, dict), "Service did not return a structured result")
        emit(record="response", result=result)
    if outcome is not None:
        emit(record="publication_control", outcome=outcome)


async def child(plan_path, plan_sha, mode, study_root, wire, reader):
    import anyio
    from planeopt import fingerprint
    from planeopt.fw_successor_routine_bindings import RoutineServerSettings
    from planeopt.mvp_runtime import ComputeSettings
    from planeopt.mvp_screen_service import screen_design_request
    from planeopt.mvp_server import remove_abandoned_snapshots
    from planeopt.propulsion import PROPS_DIR_ENV

    def emit(**row):
        transport.append(wire, **row)

    assert_affinity()
    transport.require(not os.environ.get(PROPS_DIR_ENV) and
                      all(os.environ.get(key) == value for key, value in transport.THREADS.items()),
                      "Unexpected propeller data override or math thread setting")
    _, _, root, _, arm, slot, design, _, _, request, _ = approved_plan(plan_path, plan_sha, mode)
    transport.require(Path(sys.executable) == transport.pinned_file(root, arm["server_python"]),
                      "Child did not start through the pinned installed venv")
    transport.require(fingerprint._package_digest().hex() == MODEL_SHA, "Installed model bytes differ")
    remove_abandoned_snapshots()
    flow = arm["flow5"]
    wheel = transport.pinned_file(root, arm["wheel"])
    settings = RoutineServerSettings(
        transport.pinned_file(root, arm["stock_executable"]), transport.STOCK_SHA,
        transport.pinned_file(root, flow["worker"]),
        tuple(transport.pinned_file(root, library) for library in flow["libraries"]),
    )
    args = request["arguments"]
    evaluating = anyio.Lock()
    server_compute = ComputeSettings("custom", 8, False)
    request_compute = ComputeSettings(**args["compute"])
    catalog = transport.resolved_dir(root, slot["catalog"])

    async def invoke(event):
        return await screen_design_request(
            design, args["candidate_revision"], catalog, evaluating, request_compute, engine=args["engine"],
            configuration=args["configuration"], mission_declaration=args.get("mission_declaration"),
            started=started, routine_settings=settings, server_compute=server_compute, event=event,
        )

    hook = None
    if mode != ORDINARY:
        publication = publication_hook()
        from planeopt import fw_successor_routine_service

        async def hook(call):
            return await publication.run_arm(
                fw_successor_routine_service, call, wheel=wheel,
                mode=publication.PUBLISH if mode == FULL else publication.SINK,
                design=design, study_root=study_root,
            )

    loop = asyncio.get_running_loop()
    with anyio.CancelScope() as scope:
        for signum in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(signum, scope.cancel)
        try:
            emit(record="ready", mode=mode, plan_sha256=plan_sha)
            submitted = reader.readline(WIRE_LIMIT)
            started = perf_counter()
            transport.require(submitted.endswith(b"\n")
                              and json.loads(submitted) == {"record": "submit", "request": request},
                              "Child received a different or incomplete reviewed request")
            await exchange(mode, invoke, emit, hook=hook)
        finally:
            for signum in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(signum)
    return 2 if scope.cancel_called else 0


async def capture(process, mode, plan_sha, request, preview, artifacts, wire, receipts, *, observer_alive,
                  clock=monotonic_ns):
    """Timestamp full JSONL arrivals before decoding or storing their payloads."""
    rows = []
    result = outcome = None

    def record(**row):
        rows.append(row)
        transport.append(receipts, **row)

    async def receive():
        line = await process.stdout.readline()
        at = clock()
        if not line:
            return None, at
        wire.write(line)
        wire.flush()
        transport.require(line.endswith(b"\n"), "Child produced an incomplete wire record")
        return json.loads(line), at

    ready, ready_ns = await receive()
    transport.require(ready == {"record": "ready", "mode": mode, "plan_sha256": plan_sha},
                      "Child did not bind its startup to the approved mode and plan")
    submission = transport.canonical({"record": "submit", "request": request}) + b"\n"
    header = dict(schema=SCHEMA, record="submission", child_ready_ns=ready_ns, clock="monotonic_ns",
                  clock_id=uuid4().hex, mode=mode, observer_checked_at_submission=True,
                  request_sha256=sha256(transport.canonical(request)).hexdigest(),
                  preview_sha256=sha256(transport.canonical(preview)).hexdigest())
    observer_alive()
    submitted_ns = clock()
    try:
        process.stdin.write(submission)
        record(at_ns=submitted_ns, **header)
        await process.stdin.drain()
    finally:
        process.stdin.close()

    while True:
        row, at = await receive()
        if row is None:
            break
        kind = row["record"]
        if kind == "event":
            transport.require(result is None and outcome is None
                              and (mode != SINK or row["event"]["event"] != "committed"),
                              "Event followed a terminal record or claimed a sink commitment")
            record(record=kind, at_ns=at, event=row["event"])
        elif kind == "response":
            transport.require(mode != SINK and result is None and outcome is None and isinstance(row["result"], dict),
                              "Unexpected structured receipt")
            result = row["result"]
            binding = transport.save(artifacts / "response.json", transport.canonical(result))
            record(record=kind, at_ns=at, result_sha256=binding["sha256"])
        elif kind == "publication_control":
            transport.require(outcome is None and ((mode == FULL and result is not None)
                                                  or (mode == SINK and result is None)),
                              "Unexpected publication control record")
            outcome = row["outcome"]
            binding = transport.save(artifacts / "publication-control.json", transport.canonical(outcome))
            record(record=kind, at_ns=at, outcome_sha256=binding["sha256"])
        else:
            raise ValueError("Unexpected child wire record")
    transport.require(await process.wait() == 0, "Child exited unsuccessfully")
    transport.require((result is None) == (mode == SINK) and (outcome is None) == (mode == ORDINARY),
                      "Child exited without its expected terminal record")
    return rows, result, outcome


def audit_capture(mode, rows, request, preview, result, outcome, arm, workload):
    summary = {"mode": mode, "eligible_service_timing": False, "comparison_status": "unpaired"}
    if mode != ORDINARY:
        expected = ("full-publish", "full_published") if mode == FULL else ("publication-sink", "study_sink_incomplete")
        transport.require((outcome["mode"], outcome["status"]) == expected
                          and outcome["published"] is (mode == FULL) and outcome["eligible_service_timing"] is False
                          and outcome["facts"]["plan_fingerprint"] == preview["plan_fingerprint"]
                          and outcome["facts"]["revision"] == preview["revision"]
                          and sha256(transport.canonical(outcome["facts"])).hexdigest() == outcome["facts_sha256"],
                          "Publication hook outcome disagrees with the experiment")
        summary.update(status=outcome["status"], publication_or_check_ns=outcome["publication_or_check_ns"],
                       facts_sha256=outcome["facts_sha256"])
    if mode == SINK:
        transport.require(result is None and outcome["committed_receipt"] is None, "Sink produced a committed receipt")
        return dict(summary, structured_receipt_s=None)
    transport.validate_response(result, preview, arm, workload)
    start = rows[0]["at_ns"]
    receipt = next(row["at_ns"] for row in rows if row["record"] == "response")
    commits = [row for row in rows if row["record"] == "event" and row["event"]["event"] == "committed"]
    if mode == FULL:
        transport.require(len(commits) == 1 and commits[0]["event"]["status"] == result["status"] == "completed"
                          and commits[0]["event"]["run_id"] == result["run_id"],
                          "Full control did not receive its matching committed event and result")
    committed = commits[0]["at_ns"] if commits else None
    summary.update(status=result["status"] if mode == ORDINARY else summary["status"],
                   service_status=result["status"], structured_receipt_s=(receipt - start) / 10**9,
                   ready_to_submission_s=(start - rows[0]["child_ready_ns"]) / 10**9,
                   committed_event_s=None if committed is None else (committed - start) / 10**9,
                   case_reason_code_invalid=sum(
                       "reason_code" in row and (not isinstance(row["reason_code"], str) or not row["reason_code"])
                       for row in result.get("cases", ())))
    if mode == ORDINARY:
        sys.path.insert(0, str(HERE.parent / "client"))
        from measure import SCHEMA as CLIENT_SCHEMA, attempt_report

        header = dict(rows[0], schema=CLIENT_SCHEMA, kind="normal", delivery="ordinary")
        try:
            reconstructed = attempt_report([header, *rows[1:]], request, preview, result)
        except ValueError:
            summary.update(event_reconciliation="strict_validation_failed", work=None, external_work_by_method=None)
        else:
            summary.update(event_reconciliation="passed", exclusions=reconstructed["exclusion_reasons"],
                           work=reconstructed["work"], external_work_by_method=reconstructed["external_work_by_method"],
                           milestones_s=reconstructed["observations_s"])
    return summary


async def reap_child(process, wire):
    async def drain():
        while data := await process.stdout.read(65536):
            wire.write(data)
        await process.wait()

    already_exited = process.returncode is not None
    if not already_exited:
        process.stdin.close()
        with suppress(ProcessLookupError):
            process.terminate()
    try:
        await asyncio.wait_for(drain(), CLEANUP_S)
    except TimeoutError:
        if process.returncode is not None:
            return "pipe_eof_unconfirmed"
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        try:
            await asyncio.wait_for(drain(), 5)
        except TimeoutError:
            return "reap_unconfirmed"
        return "forced_exit"
    return "exited" if already_exited else "terminated"


async def run(plan_path, plan_sha, mode, output, study_root, *, observer_alive):
    assert_affinity()
    raw, plan, root, workload, arm, slot, design, request_raw, preview_raw, request, preview = approved_plan(
        plan_path, plan_sha, mode)
    output, study_root = checked_paths(output, design, transport.resolved_dir(root, slot["catalog"]), mode, study_root)
    python = transport.pinned_file(root, arm["server_python"])
    transport.require(Path(sys.executable) == python, "Controller needs the reviewed installed interpreter")
    transport.verify_installed_package(python, transport.pinned_file(root, arm["wheel"]),
                                       transport.pinned_file(root, arm["dependency_paths"]))
    output.mkdir(mode=0o700)
    private = output / "private"
    private.mkdir(mode=0o700)
    tmp = private / "tmp"
    tmp.mkdir(mode=0o700)
    for name, data in (("operator-plan.json", raw), ("request.json", request_raw), ("preview.json", preview_raw)):
        transport.save(private / name, data)
    env = (os.environ | transport.THREADS | dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(tmp))
           | {"QT_QPA_PLATFORM": "offscreen"})
    args = [str(python), "-I", "-B", str(HERE / "api_driver.py"), "--child", "--plan", str(plan_path.resolve()),
            "--plan-sha256", plan_sha, "--mode", mode]
    if study_root is not None:
        args += ["--study-root", str(study_root)]
    report = {"mode": mode, "status": "failed", "eligible_service_timing": False, "plan_sha256": plan_sha}
    process = None
    with (private / "stderr.log").open("xb") as stderr, (private / "wire.jsonl").open("xb") as wire, (
            private / "capture.jsonl").open("xb") as receipts:
        launched_ns = monotonic_ns()
        try:
            process = await asyncio.create_subprocess_exec(
                *args, cwd=private, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=stderr, limit=WIRE_LIMIT, start_new_session=True)
            async with asyncio.timeout(plan.get("transport_timeout_s", transport.DEFAULT_TRANSPORT_TIMEOUT_S)):
                rows, result, outcome = await capture(process, mode, plan_sha, request, preview, private, wire, receipts,
                                                      observer_alive=observer_alive)
            report.update(audit_capture(mode, rows, request, preview, result, outcome, arm, workload))
            report["child_startup_s"] = (rows[0]["child_ready_ns"] - launched_ns) / 10**9
        except (Exception, asyncio.CancelledError) as error:
            reason = type(error).__name__
            transport.append(receipts, record="capture_failed", at_ns=monotonic_ns(), reason=reason)
            stderr.write(f"Controller {reason}: {error}\n".encode())
            report["failure"] = reason
        finally:
            report["child_cleanup"] = "not_started" if process is None else await reap_child(process, wire)
    report["private_artifact_sha256"] = {
        name: transport.digest(path) for name in ("operator-plan.json", "request.json", "preview.json", "wire.jsonl",
                                                 "capture.jsonl", "response.json", "publication-control.json",
                                                 "stderr.log") if (path := private / name).is_file()
    }
    transport.save(output / "audit.json", transport.canonical(report) + b"\n")
    return int("failure" in report or (mode == ORDINARY and
               (report["status"] != "completed" or report["event_reconciliation"] != "passed")))


async def run_with_signals(plan_path, plan_sha, mode, output, study_root, *, observer_alive):
    assert_affinity()
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    try:
        return await run(plan_path, plan_sha, mode, output, study_root, observer_alive=observer_alive)
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


def verified_control(path, mode, plan_sha, audit_sha):
    audit_raw = (path / "audit.json").read_bytes()
    transport.require(sha256(audit_raw).hexdigest() == audit_sha, "Audit differs from the reviewed capture digest")
    audit = json.loads(audit_raw)
    transport.require(audit["mode"] == mode and audit["plan_sha256"] == plan_sha and "failure" not in audit
                      and audit["child_cleanup"] == "exited" and audit["eligible_service_timing"] is False,
                      "Audit does not bind a completed reviewed publication control")

    def read(name, expected=None):
        data = (path / "private" / name).read_bytes()
        actual = sha256(data).hexdigest()
        transport.require(actual == audit["private_artifact_sha256"][name] and (expected is None or actual == expected),
                          "Private artifact differs from the captured digest")
        return data

    plan = json.loads(read("operator-plan.json", plan_sha))
    workload, = plan["workloads"]
    arm = plan["arms"]["baseline"]
    slot = workload["arms"]["baseline"]
    transport.require(plan["study_mode"] == mode and plan["purpose"] == transport.PILOT_PURPOSE
                      and plan["handoff"]["commit"] == transport.DIRECT_HANDOFF
                      and plan["handoff"]["service_revision"] == transport.CORRECTED_SERVICE
                      and arm["wheel"]["sha256"] == transport.CORRECTED_WHEEL
                      and arm["stock_executable"]["sha256"] == transport.STOCK_SHA
                      and arm["package_model_sha256"] == MODEL_SHA
                      and slot["request"]["sha256"] == transport.PILOT_REQUEST_SHA,
                      "Retained plan differs from the corrected B19 publication experiment")
    request = json.loads(read("request.json", transport.PILOT_REQUEST_SHA))
    preview = json.loads(read("preview.json", slot["preview"]["sha256"]))
    outcome = json.loads(read("publication-control.json"))
    ready, *wire = map(json.loads, read("wire.jsonl").splitlines())
    header, *records = map(json.loads, read("capture.jsonl").splitlines())
    transport.require(ready == {"record": "ready", "mode": mode, "plan_sha256": plan_sha}
                      and header["record"] == "submission" and header["schema"] == SCHEMA and header["mode"] == mode
                      and header["clock"] == "monotonic_ns" and header.get("observer_checked_at_submission") is True
                      and header["request_sha256"] == sha256(transport.canonical(request)).hexdigest()
                      and header["preview_sha256"] == sha256(transport.canonical(preview)).hexdigest()
                      and len(wire) == len(records),
                      "Captured publication control differs from its original protocol")
    records_times = [row["at_ns"] for row in (header, *records)]
    transport.require(records_times == sorted(records_times)
                      and all(type(value) is int and value >= 0 for value in records_times),
                      "Publication receipt timestamps are invalid")
    result = json.loads(read("response.json")) if mode == FULL else None
    if mode == SINK:
        transport.require("response.json" not in audit["private_artifact_sha256"]
                          and not (path / "private" / "response.json").exists(), "Sink has a structured receipt")
    tail = ([{"record": "response", "result": result}] if mode == FULL else [])
    tail.append({"record": "publication_control", "outcome": outcome})
    progress = wire[:-len(tail)]
    transport.require(wire[-len(tail):] == tail and all(row["record"] == "event" for row in progress),
                      "Publication attempt has missing or reordered terminal messages")
    commits = [row["event"] for row in progress if row["event"]["event"] == "committed"]
    if mode == FULL:
        transport.require(len(commits) == 1 and commits[0]["status"] == "completed"
                          and commits[0]["run_id"] == result["run_id"] and progress[-1]["event"] == commits[0],
                          "Full publication lacks its matching committed progress event")
    else:
        transport.require(not commits, "Sink has a committed progress event")
    expected = progress + ([{"record": "response", "result_sha256": audit["private_artifact_sha256"]["response.json"]}]
                           if mode == FULL else [])
    expected.append({"record": "publication_control", "outcome_sha256":
                     audit["private_artifact_sha256"]["publication-control.json"]})
    transport.require([{key: value for key, value in row.items() if key != "at_ns"} for row in records] == expected,
                      "Receipt records disagree with the original wire and artifact hashes")
    audit_capture(mode, [header, *records], request, preview, result, outcome, arm, workload)
    deployment = (workload["input_hashes"], preview["plan_fingerprint"], arm["dependency_paths"]["sha256"],
                  arm["flow5"]["worker"]["sha256"], [library["sha256"] for library in arm["flow5"]["libraries"]])
    return outcome, deployment


def compare_publication(full, sink, full_binding, sink_binding):
    published, published_deployment = verified_control(full, FULL, *full_binding)
    discarded, discarded_deployment = verified_control(sink, SINK, *sink_binding)
    transport.require(published_deployment == discarded_deployment, "Publication controls use different physical inputs")
    return publication_hook().compare(published, discarded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--mode", choices=MODES)
    parser.add_argument("--study-root", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--compare-publication", type=Path, nargs=2, metavar=("FULL_OUTPUT", "SINK_OUTPUT"))
    parser.add_argument("--full-binding", nargs=2, metavar=("PLAN_SHA", "AUDIT_SHA"))
    parser.add_argument("--sink-binding", nargs=2, metavar=("PLAN_SHA", "AUDIT_SHA"))
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--study-gate-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.compare_publication:
        if not args.full_binding or not args.sink_binding:
            parser.error("Review and bind both exact plans and capture audits")
        print(transport.canonical(compare_publication(*args.compare_publication, args.full_binding,
                                                      args.sink_binding)).decode())
        return 0
    if not all((args.plan, args.plan_sha256, args.mode)):
        parser.error("--plan, --plan-sha256 and --mode are required")
    if args.child:
        # Keep application and inherited native stdout out of the private protocol.
        with os.fdopen(os.dup(sys.stdout.fileno()), "wb") as wire:
            os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
            return asyncio.run(child(args.plan, args.plan_sha256, args.mode, args.study_root, wire, sys.stdin.buffer))
    if args.output is None:
        parser.error("--output is required")
    if args.study_gate_fd is None:
        parser.error("Use launch_study.py to start the study with a validated resource observer")
    from launch_pilot import launch_gate

    with launch_gate(args.study_gate_fd) as observer_alive:
        return asyncio.run(run_with_signals(args.plan, args.plan_sha256, args.mode, args.output, args.study_root,
                                            observer_alive=observer_alive))


if __name__ == "__main__":
    raise SystemExit(main())
