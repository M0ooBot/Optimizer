"""Time the current and study-only B19 development requests over MCP stdio."""

import argparse
import asyncio
from datetime import datetime, timezone, timedelta
from hashlib import file_digest
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from threading import Event, Thread
from time import perf_counter

import psutil


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def record(stream, **data):
    print(json.dumps(data, allow_nan=False), file=stream, flush=True)


def device_sample():
    command = ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"]
    try:
        readings = subprocess.run(command, capture_output=True, text=True, check=True, timeout=1)
        return [tuple(map(int, row.split(","))) for row in readings.stdout.splitlines()]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def monitor(path, stop, interval=1.0):
    process = psutil.Process()
    with path.open("x", encoding="utf-8") as stream:
        while not stop.is_set():
            rss = []
            for child in [process, *process.children(recursive=True)]:
                try:
                    if child.name() != "nvidia-smi":
                        rss.append(child.memory_info().rss)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            record(stream, utc=utc_now(), monotonic_s=perf_counter(), summed_rss_bytes=sum(rss),
                   process_count=len(rss), gpu_mib_and_percent=device_sample(), load_average=os.getloadavg(),
                   available_ram_bytes=psutil.virtual_memory().available)
            stop.wait(interval)


def package_versions():
    names = ("aerosandbox", "neuralfoil", "numpy", "scipy", "mcp", "cadquery", "psutil", "threadpoolctl")
    return {name: importlib.metadata.version(name) for name in names}


def common_control(run_id):
    return dict(design_folder="flying-wing-1", run_id=run_id, requests=[
        dict(id="stall", cases=["warm/expected"]),
        dict(id="trim", cases=["warm/cruise/pack_forward/off", "warm/cruise/pack_forward/on"]),
        dict(id="cg_grid", cases=["all"]),
    ])


async def run(args):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    command = "tools.fw_study_2.runtime.progressive_server" if args.progressive else "planeopt.mvp_server"
    tool = "investigate" if args.direct_parent else "screen_design"
    resolved = shutil.which("avl")
    if resolved is None:
        raise ValueError("Stock AVL must be available on the subprocess PATH")
    avl = Path(resolved).resolve(strict=True)
    request = common_control(args.direct_parent) if args.direct_parent else dict(
        design_folder="flying-wing-1", candidate_revision="b19"
    )
    request["compute"] = dict(mode="custom", cpu_limit=args.cpu_limit, use_accelerators=False)
    parameters = StdioServerParameters(command=sys.executable, args=[
        "-m", command, "--designs-root", str(args.inputs / "designs"), "--catalog", str(args.inputs / "catalog"),
    ], env=dict(os.environ))
    args.output.mkdir()
    with (args.output / "events.jsonl").open("x", encoding="utf-8") as stream:
        record(stream, event="suite", utc=utc_now(), platform=platform.platform(),
               cpu_affinity=psutil.Process().cpu_affinity(), request=request, avl=str(avl), avl_sha256=digest(avl),
               module=command, tool=tool, versions=package_versions(), python=sys.version)
        stop = Event()
        sampler = Thread(target=monitor, args=(args.output / "memory.jsonl", stop), daemon=True)
        sampler.start()
        try:
            start = perf_counter()
            async with stdio_client(parameters) as (reader, writer):
                async with ClientSession(reader, writer, read_timeout_seconds=timedelta(hours=2)) as session:
                    await session.initialize()
                    record(stream, event="server_ready", utc=utc_now(), monotonic_s=perf_counter(),
                           startup_s=perf_counter() - start)
                    for offset in range(args.repeats):
                        trial = args.start_trial + offset

                        async def progress(progress, total, message, trial=trial):
                            record(stream, event="client_progress", trial=trial, utc=utc_now(),
                                   monotonic_s=perf_counter(), message=message)

                        started = perf_counter()
                        record(stream, event="client_submit", trial=trial, utc=utc_now(), monotonic_s=started)
                        result = await session.call_tool(tool, request, progress_callback=progress)
                        finished = perf_counter()
                        if result.isError or result.structuredContent is None:
                            record(stream, event="client_error", trial=trial, utc=utc_now(),
                                   monotonic_s=finished, content=[item.model_dump() for item in result.content])
                            raise ValueError(result.content)
                        reply = result.structuredContent
                        run_id = reply["run_id"]
                        saved = args.inputs / "designs" / "flying-wing-1" / "runs" / run_id / "result.json"
                        record(stream, event="client_final", trial=trial, utc=utc_now(), monotonic_s=finished,
                               wall_s=finished - started, process_state="cold" if offset == 0 else "warm", reply=reply)
                        shutil.copyfile(saved, args.output / f"trial-{trial}.json")
                        if json.loads(saved.read_bytes())["run_id"] != run_id:
                            raise ValueError("Run ID differs from saved evidence")
                        print(f"{command} trial {trial}: {finished - started:.3f} s", flush=True)
            record(stream, event="server_closed", utc=utc_now(), monotonic_s=perf_counter())
        finally:
            stop.set()
            sampler.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=lambda value: Path(value).resolve(strict=True))
    parser.add_argument("output", type=lambda value: Path(value).resolve())
    parser.add_argument("--cpu-limit", type=int, default=8)
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--start-trial", type=int, default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--progressive", action="store_true")
    mode.add_argument("--direct-parent", help="Time the scoped common direct control with this saved B19 parent")
    asyncio.run(run(parser.parse_args()))
