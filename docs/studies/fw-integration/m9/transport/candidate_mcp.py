"""Ordinary retained MCP transport for the exact M7 stock CANDIDATE."""

from argparse import ArgumentParser, SUPPRESS
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sys
from uuid import uuid4


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import persistent_mcp as transport  # noqa: E402
from launch_pilot import launch_gate  # noqa: E402


SCHEMA = "fw-m9-stock-candidate-capture-v1"
DIRECT, REDUCED = "stock-direct-v1", "stock-reduced-v1"
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
GIB = 1024**3
MIB = 1024**2
MIN_FREE = 2 * GIB
WINDOWS_C = Path("/mnt/c")
WINDOWS_D = Path("/mnt/d")


class CampaignInterrupted(RuntimeError):
    """The controller stopped before receiving the ordinary structured response."""


class CandidateCall:
    def __init__(self, session):
        self.session = session
        self.interrupted = False

    async def call_tool(self, *args, **kwargs):
        try:
            return await self.session.call_tool(*args, **kwargs)
        except asyncio.CancelledError as error:
            self.interrupted = True
            # Let the ordinary client capture record the local transport failure and seal its raw bytes.
            raise CampaignInterrupted("Controller interrupted an in-flight MCP request") from error


def approved_inputs():
    sys.path.insert(0, str(HERE.parent / "candidate"))
    from preflight import load_slot, validate_plan

    return validate_plan, load_slot


def attempt_order(workload, purpose):
    first = workload["starting_arm"]
    second, = {"d", "r"} - {first}
    base = (first, second)
    rounds = ROUNDS if purpose == "nominal" else ROUNDS[:1]
    return [(label, arm) for index, label in enumerate(rounds) for arm in (base if index % 2 == 0 else base[::-1])]


def linux_memory_admission():
    fields = {}
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        key, _, value = line.partition(":")
        if key in {"MemTotal", "MemAvailable"}:
            amount, unit = value.split()
            transport.require(unit == "kB", "Unexpected host memory unit")
            fields[key] = int(amount) * 1024
    available, total = fields["MemAvailable"], fields["MemTotal"]
    reserve = max(GIB, 15 * total // 100)
    admission_mib = min(12288, max(0, available - reserve) // MIB)
    return dict(host_available_mib=available // MIB, service_admission_mib=admission_mib)


def filesystem_kind(path):
    """Read the mount for a resolved path without querying or modifying files on it."""
    mounts = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        before, after = line.split(" - ", 1)
        mount = Path(re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), before.split()[4]))
        if path.is_relative_to(mount):
            mounts.append((len(mount.parts), after.split()[0]))
    return max(mounts)[1]


def check_placement(out, designs):
    transport.require("microsoft" in os.uname().release.lower() and WINDOWS_C.is_mount() and WINDOWS_D.is_mount(),
                      "The candidate campaign requires the registered Windows/WSL host and C:/D: mounts")
    transport.require(filesystem_kind(out.parent) in {"ext4", "xfs", "btrfs"},
                      "Private candidate output and solver scratch require disk-backed Linux storage")
    transport.require(all(folder.is_relative_to(WINDOWS_D) and filesystem_kind(folder) == "9p" for folder in designs),
                      "Public candidate design and publication require the reviewed D: 9p mount")


def capacity(out, public, planned=1):
    values = dict(scratch_free_bytes=shutil.disk_usage(out.parent).free,
                  windows_c_free_bytes=shutil.disk_usage(WINDOWS_C).free,
                  public_free_bytes=shutil.disk_usage(public).free,
                  per_attempt_minimum_bytes=MIN_FREE, public_reserve_bytes=planned * MIN_FREE)
    return values


def require_capacity(values):
    transport.require(values["scratch_free_bytes"] >= MIN_FREE and values["windows_c_free_bytes"] >= MIN_FREE,
                      "Linux scratch or Windows C: has less than 2 GiB available")
    transport.require(values["public_free_bytes"] >= values["public_reserve_bytes"],
                      "D: has less free space than the reviewed public publication reserve")


def server_cli(arm, slot, root, cpu_slots):
    python = transport.pinned_file(root, arm["server_python"])
    avl = transport.pinned_file(root, arm["stock_executable"])
    designs = transport.resolved_dir(root, slot["designs_root"])
    catalog = transport.resolved_dir(root, slot["catalog"])
    configuration = arm["configuration"]
    transport.require(configuration in {DIRECT, REDUCED}, "Expected a nominated stock routine")
    args = ["-I", "-B", "-m", "planeopt.mvp_server", "--designs-root", str(designs), "--catalog", str(catalog),
            "--compute-mode", "custom", "--cpu-limit", str(cpu_slots), "--no-accelerators",
            "--routine-avl", str(avl), "--routine-avl-sha256", transport.STOCK_SHA, "--routine-scheduler", "static-v1"]
    flow = arm["flow5"]
    args.extend(("--routine-flow5", str(transport.pinned_file(root, flow["worker"]))))
    for binding in flow["libraries"]:
        args.extend(("--routine-flow5-lib", str(transport.pinned_file(root, binding))))
    if configuration == REDUCED:
        args.extend(("--routine-experiment", REDUCED))
    return python, args


@asynccontextmanager
async def installed_server(arm, slot, root, directory, cpu_slots):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    python, args = server_cli(arm, slot, root, cpu_slots)
    temporary = directory / "tmp"
    temporary.mkdir(mode=0o700)
    env = transport.THREADS | dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(temporary)) | {"QT_QPA_PLATFORM": "offscreen"}
    settings = StdioServerParameters(command=str(python), args=args, env=env, cwd=str(directory))
    with (directory / "server.log").open("x", encoding="utf-8") as log:
        async with stdio_client(settings, errlog=log) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


def bind_publication(path, preview, design, seen_runs):
    result = json.loads((path / "result.json").read_bytes())
    run_id = result["run_id"]
    transport.require(re.fullmatch(r"fw_routine-[0-9a-f]{32}", run_id) and run_id not in seen_runs,
                      "Committed run identity is missing or repeated")
    schema = result["configuration"]["id"]
    if schema == REDUCED:
        transport.require(result["bindings"]["experiment"] == preview["policy"], "Reduced policy differs from the preview")
    else:
        transport.require("experiment" not in result["bindings"], "Direct result contains a reduction binding")
    rows = (json.loads(line) for line in (path / "capture.jsonl").read_bytes().splitlines())
    commits = [row for row in rows if row["record"] == "event" and row["event"]["event"] == "committed"]
    target = design / "runs" / run_id / "result.json"
    scheduler = target.with_name("scheduler.json")
    transport.require(len(commits) == 1 and all(commits[0]["event"][key] == result[key]
                      for key in ("run_id", "status", "result")) and result["result"] == result["result_path"] == str(target)
                      and target.resolve(strict=True) == target and scheduler.resolve(strict=True) == scheduler,
                      "Ordinary committed event or saved publication is missing or has changed ownership")
    scheduler_sha = transport.digest(scheduler)
    transport.require(result["scheduler_evidence"] == {"file": "scheduler.json", "sha256": scheduler_sha},
                      "Saved scheduler digest differs from receipt")
    seen_runs.add(run_id)
    return dict(run_id=run_id, commit_received_ns=commits[0]["at_ns"],
                saved_result_sha256=transport.digest(target), scheduler_sha256=scheduler_sha)


async def run_campaign(plan_path, expected_sha256, output, *, observer_alive, inputs=None,
                       server_factory=installed_server, admit=None, publication=bind_publication):
    if server_factory is installed_server:
        transport.require(inputs is None and admit is None and publication is bind_publication,
                          "The installed campaign requires the reviewed validation and evidence checks")
    load_plan, load_slot = inputs or approved_inputs()
    raw, plan, root, designs = load_plan(plan_path, expected_sha256)
    workload, = plan["workloads"]
    schedule = attempt_order(workload, plan["purpose"])
    out = output.resolve()
    transport.require(all(not out.is_relative_to(folder) and not folder.is_relative_to(out) for folder in designs),
                      "Use separate private output and public staged roots")
    observer_alive()
    if admit is None:
        transport.require(os.sched_getaffinity(0) == set(plan["cpu_affinity"]), "Controller affinity differs from approved plan")
        catalogs = [transport.resolved_dir(root, slot["catalog"]) for slot in workload["arms"].values()]
        check_placement(out, [*designs, *catalogs])
        python = transport.pinned_file(root, plan["arms"]["d"]["server_python"])
        transport.require(Path(sys.executable) == python, "Launch through the reviewed lexical venv entrypoint")
        for arm in plan["arms"].values():
            transport.require(transport.pinned_file(root, arm["server_python"]) == python, "Both arms need the reviewed venv")
            transport.verify_installed_package(python, transport.pinned_file(root, arm["wheel"]),
                                               transport.pinned_file(root, arm["dependency_paths"]))

        def admit(path, planned, preview=None):
            values = capacity(out, path, planned)
            if preview is not None:
                values.update(linux_memory_admission())
            return values

    initial = admit(designs[0], len(schedule))
    require_capacity(initial)
    out.mkdir(mode=0o700)
    transport.save(out / "operator-plan.json", raw)
    base = out / workload["id"]
    base.mkdir(mode=0o700)
    attempts, skipped, stacks, sessions, seen_runs = [], [], {}, {}, set()
    clock_id, halted, cleanup_failed = uuid4().hex, None, False
    with (out / "boundaries.jsonl").open("xb") as boundaries:
        emit = lambda event, **fields: transport.write_boundary(boundaries, event, **fields)
        emit("campaign_start", client_pid=os.getpid(), clock_id=clock_id, capacity=initial,
             cpu_affinity=plan["cpu_affinity"], publication_mount="d-9p-exfat")
        try:
            for round_name, arm_name in schedule:
                identity = dict(workload=workload["id"], arm=arm_name)
                label = identity | dict(round=round_name, id=f"{workload['id']}-{round_name}-{arm_name}")
                if halted is not None:
                    skipped.append(label | {"reason": halted})
                    emit("not_run", **skipped[-1])
                    continue
                arm, slot = plan["arms"][arm_name], workload["arms"][arm_name]
                request_raw, preview_raw, request, preview = load_slot(root, slot)
                public = transport.resolved_dir(root, slot["designs_root"])
                design = public / request["arguments"]["design_folder"]
                if arm_name not in stacks:
                    directory = base / f"server-{arm_name}"
                    directory.mkdir(mode=0o700)
                    stacks[arm_name] = AsyncExitStack()
                    emit("server_start", **identity)
                    try:
                        observer_alive()
                        async with asyncio.timeout(60):
                            sessions[arm_name] = await stacks[arm_name].enter_async_context(
                                server_factory(arm, slot, root, directory, preview["resources"]["cpu_slots"]))
                    except asyncio.CancelledError:
                        emit("startup_failed", **identity, reason="Controller interrupted server startup before submission")
                        raise
                    except Exception as error:
                        sessions[arm_name] = None
                        emit("startup_failed", **identity, reason=str(error))
                    else:
                        emit("server_ready", **identity)

                def predispatch():
                    observer_alive()
                    values = admit(public, 1, preview)
                    emit("predispatch_check", **label, capacity=values)
                    require_capacity(values)
                    transport.require(values["service_admission_mib"] == preview["resources"]["memory_mib"],
                                      "Observed host memory would change the reviewed effective preview")
                    observer_alive()

                path = base / f"{round_name}-{arm_name}"
                session = sessions[arm_name]
                call = CandidateCall(session) if session is not None else None
                row = await transport.capture(call, path, request_raw, preview_raw, request, preview,
                                              arm, workload, clock_id, plan["transport_timeout_s"], boundaries, label,
                                              before_dispatch=predispatch)
                if call is not None and call.interrupted:
                    row["interrupted"] = True
                    emit("campaign_aborted", **label, reason=row["failure"])
                if row["status"] in {"completed", "partial"}:
                    try:
                        row["publication"] = publication(path, preview, design, seen_runs)
                    except (OSError, ValueError, TypeError, KeyError) as error:
                        row["publication_failure"] = f"{type(error).__name__}: {error}"
                        emit("publication_check_failed", **label, reason=row["publication_failure"])
                for artifact in (*row["artifacts"].values(), row["wire_capture"]):
                    artifact["path"] = (path / artifact["path"]).relative_to(out).as_posix()
                attempts.append(label | row)
                transport.save(path / "attempt.json", transport.canonical(attempts[-1]) + b"\n")
                if row["status"] != "completed" or row["failure"] or "publication_failure" in row:
                    halted = "previous attempt failed or is incomplete"
        except (Exception, asyncio.CancelledError) as error:
            halted = "campaign aborted before all planned submissions"
            emit("campaign_aborted", reason=f"{type(error).__name__}: {error}")
            recorded = {(row["round"], row["arm"]) for row in (*attempts, *skipped)}
            for round_name, arm_name in schedule:
                if (round_name, arm_name) not in recorded:
                    row = dict(workload=workload["id"], arm=arm_name, round=round_name,
                               id=f"{workload['id']}-{round_name}-{arm_name}", reason=halted)
                    skipped.append(row)
                    emit("not_run", **row)
        finally:
            for arm_name, stack in reversed(stacks.items()):
                identity = dict(workload=workload["id"], arm=arm_name)
                emit("cleanup_start", **identity)
                try:
                    await stack.aclose()
                except (Exception, asyncio.CancelledError) as error:
                    cleanup_failed = True
                    emit("cleanup_failed", **identity, reason=str(error))
                else:
                    emit("cleanup_end", **identity)
        emit("campaign_end", client_pid=os.getpid(), clock_id=clock_id)
    report = dict(schema=SCHEMA, purpose=plan["purpose"], plan_sha256=expected_sha256, clock_id=clock_id,
                  attempts=attempts, not_run=skipped, cleanup_failed=cleanup_failed,
                  completed=halted is None and not cleanup_failed, eligible_timing_claim=False)
    transport.save(out / "capture-index.json", transport.canonical(report) + b"\n")
    return report


async def guarded_campaign(args, observer_alive):
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    try:
        return await run_campaign(args.plan, args.expected_plan_sha256, args.output, observer_alive=observer_alive)
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--expected-plan-sha256", required=True)
    parser.add_argument("--candidate-gate-fd", type=int, help=SUPPRESS)
    args = parser.parse_args()
    if args.candidate_gate_fd is None:
        parser.error("Use launch_candidate.py with the resource observer")
    with launch_gate(args.candidate_gate_fd) as observer_alive:
        report = asyncio.run(guarded_campaign(args, observer_alive))
    return 0 if report["completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
