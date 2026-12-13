"""Build and screen flying-wing trial shapes with the production W7 model."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import sys
from contextlib import asynccontextmanager
from copy import copy
from hashlib import sha256
from pathlib import Path
from pickle import dumps, HIGHEST_PROTOCOL
from time import perf_counter

import numpy as np

from planeopt import aero
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import read_candidate
from planeopt.mvp_fw_checks import finish_wing_stall, prepare_wing_stall, wing_stall_polar_memory
from planeopt.mvp_fw_flight import MESH_CHECK_STRIPS
from planeopt.mvp_runtime import BACKGROUND, FOREGROUND, ComputeSettings, EvaluationRuntime


SOLVER_REFUSALS = (ValueError, TypeError, RuntimeError, OSError, KeyError, np.linalg.LinAlgError)


def _prepare(task):
    plane, mass, atmosphere, interval = task
    started = perf_counter()
    loading = prepare_wing_stall(
        plane, mass, atmosphere, interval, section_factor=aero.MVP_SECTION_FACTOR,
    )
    return loading, perf_counter() - started


def _finish(loading):
    started = perf_counter()
    result = finish_wing_stall(loading)
    return result, perf_counter() - started


def _run_stage(runtime, function, value, memory, priority, name):
    return runtime.submit(
        function, [value], worker_memory_bytes=memory, priority=priority, name=name,
    ).values()[0]


def _trials(manifest):
    rows = json.loads(manifest.read_text(encoding="utf8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("The manifest must be a nonempty list of trials")
    revisions = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each trial must be an object")
        revision = row.get("revision")
        if not isinstance(revision, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", revision):
            raise ValueError("Each trial needs a valid Wing-Builder revision")
        if revision in revisions:
            raise ValueError(f"Trial revision {revision!r} is repeated")
        revisions.add(revision)
        choices = {"parameters", "bundle"} & row.keys()
        if len(choices) != 1:
            raise ValueError(f"{revision} needs either parameters or a bundle")
        choice = choices.pop()
        if not isinstance(row[choice], str):
            raise ValueError(f"{revision} needs a path in {choice}")
        path = (manifest.parent / row[choice]).resolve(strict=True)
        mass = row.get("mass_kg")
        if type(mass) not in (int, float) or not math.isfinite(mass) or mass <= 0:
            raise ValueError(f"{revision} needs a finite positive mass_kg")
        yield {**row, choice: path}


@asynccontextmanager
async def _wing_builder(args, use_builder):
    if not use_builder:
        yield None
        return
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server_args = [
        "tools/phase0_mcp.py", "--study-dir", str(args.output / "study"),
        "--converter-source", str(args.converter), "--fw-export-dir", str(args.output / "light"),
        "--fw-workbook", str(args.workbook), "--fw-catalog-dir", str(args.catalog),
    ]
    if args.wing_builder_python:
        command = str(args.wing_builder_python)
    else:
        command = "uv"
        server_args[:0] = ["run", "--locked", "--all-extras", "python"]
    server = StdioServerParameters(
        command=command, cwd=str(args.wing_builder), args=server_args,
        env=dict.fromkeys(("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"), "1"),
    )
    with (args.output / "wing-builder.log").open("w", encoding="utf8") as log:
        async with stdio_client(server, errlog=log) as (receive, send):
            async with ClientSession(receive, send) as session:
                await session.initialize()
                yield session


async def _call(builder, name, **arguments):
    reply = await builder.call_tool(name, arguments)
    if reply.isError:
        raise ValueError(" ".join(item.text for item in reply.content if item.type == "text"))
    if reply.structuredContent is not None:
        return reply.structuredContent
    return json.loads(reply.content[0].text)


async def _build_trial(trial, builder, gate, record, export_timeout):
    if "bundle" in trial:
        return trial["bundle"]
    async with gate:
        source = json.loads(trial["parameters"].read_text(encoding="utf8"))
        revision = trial["revision"]
        started = perf_counter()
        try:
            await _call(builder, "fw_create_candidate", revision=revision, parameters=source)
        finally:
            record["source_seconds"] = perf_counter() - started
        started = perf_counter()
        try:
            job = await _call(builder, "fw_export_candidate", source_revision=revision, revision=revision,
                              mode="light", timeout_s=export_timeout)
            while job["state"] in ("queued", "running"):
                await asyncio.sleep(0.25)
                job = await _call(builder, "fw_export_status", job_id=job["job_id"])
            if job["state"] != "done":
                raise ValueError(job.get("error") or f"Wing-Builder export {job['state']}")
            return Path(job["bundle"])
        finally:
            record["light_export_seconds"] = perf_counter() - started


def _save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, allow_nan=False), encoding="utf8")
    temporary.replace(path)


def _stall_key(plane, mass, atmosphere, interval):
    # The light reader sets the airplane's name from the export label. It does
    # not enter the equations or the stall report, which keeps the wing name.
    geometry = copy(plane)
    geometry.name = ""
    return sha256(dumps((geometry, mass, atmosphere, interval, aero.MVP_SECTION_FACTOR,
                         MESH_CHECK_STRIPS), protocol=HIGHEST_PROTOCOL)).digest()


async def _solve_trial(runtime, serial_gate, plane, mass, atmosphere, interval):
    async with serial_gate:
        prepared, load_seconds = await asyncio.to_thread(
            _run_stage, runtime, _prepare, (plane, mass, atmosphere, interval),
            aero.lifting_line_worker_memory(plane, MESH_CHECK_STRIPS), BACKGROUND, "screen_stall_loading",
        )
        result, polar_seconds = await asyncio.to_thread(
            _run_stage, runtime, _finish, prepared, wing_stall_polar_memory(plane), FOREGROUND,
            "screen_stall_polars",
        )
    return result, load_seconds, polar_seconds


async def _screen_trial(trial, args, runtime, builder, build_gate, serial_gate, atmosphere, solves):
    start = perf_counter()
    revision, mass = trial["revision"], trial["mass_kg"]
    record = {"revision": revision, "mass_kg": mass}
    phase = "wing_builder"
    try:
        bundle = await _build_trial(trial, builder, build_gate, record, args.export_timeout)
        phase = "candidate_read"
        read_start = perf_counter()
        candidate = read_candidate(bundle)
        if candidate is None or candidate.fw_geometry is None or candidate.export_mode != "light":
            raise ValueError("Expected a flying-wing light bundle")
        plane = candidate.bare_airplane
        positions = [
            float(section.xyz_le[1])
            for section, fraction in zip(plane.wings[0].xsecs, candidate.fw_geometry.hinge_fractions, strict=True)
            if fraction is not None
        ]
        if not positions:
            raise ValueError("Main wing has no elevon endpoints")
        record.update(bundle=str(bundle), input_hashes=candidate.hashes, read_seconds=perf_counter() - read_start)
        interval = min(positions), max(positions)
        phase = "w7"
        started = perf_counter()
        key = _stall_key(plane, mass, atmosphere, interval)
        if key not in solves:
            solves[key] = revision, asyncio.create_task(
                _solve_trial(runtime, serial_gate, plane, mass, atmosphere, interval)
            )
        solved_revision, solve = solves[key]
        if revision != solved_revision:
            record["w7_reused_from"] = solved_revision
        try:
            result, load_seconds, polar_seconds = await solve
            if revision == solved_revision:
                record.update(load_task_seconds=load_seconds, polar_task_seconds=polar_seconds)
        finally:
            record["w7_seconds"] = perf_counter() - started
    except SOLVER_REFUSALS as error:
        record.update(state="refused", phase=phase, reason=str(error))
    else:
        evidence = args.output / f"{revision}.w7.json"
        _save(evidence, result)
        record.update(state="solved", evidence=str(evidence), stall_ms=result["v_stall_ms"],
                      critical_semispan_fraction=result["critical_semispan_fraction"],
                      elevon_section_lift_fraction=result["elevon_section_lift_fraction"])
    record["wall_seconds"] = perf_counter() - start
    _save(args.output / f"{revision}.json", record)
    print(json.dumps(record, allow_nan=False), flush=True)
    return record


async def _run(args, trials):
    args.output.mkdir(parents=True)
    use_builder = any("parameters" in trial for trial in trials)
    atmosphere = Atmosphere.from_pressure_temperature(args.pressure_pa, args.temperature_k)
    runtime = EvaluationRuntime(ComputeSettings("custom", args.cpu_limit, False))
    build_gate = asyncio.Semaphore(args.builder_jobs)
    # A one-CPU runtime executes its work in place, so serialize those calls.
    serial_gate = asyncio.Semaphore(1 if runtime.cpu_limit == 1 else len(trials))
    solves = {}
    start = perf_counter()
    with runtime.scope():
        async with _wing_builder(args, use_builder) as builder:
            records = await asyncio.gather(*(
                _screen_trial(trial, args, runtime, builder, build_gate, serial_gate, atmosphere, solves)
                for trial in trials
            ))
    _save(args.output / "screening.json", {
        "wall_seconds": perf_counter() - start,
        "runtime": runtime.report(),
        "pressure_pa": args.pressure_pa,
        "temperature_k": args.temperature_k,
        "trials": records,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wing-builder", type=Path)
    parser.add_argument("--wing-builder-python", type=Path)
    parser.add_argument("--converter", type=Path)
    parser.add_argument("--workbook", type=Path)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--builder-jobs", type=int, default=2)
    parser.add_argument("--export-timeout", type=float, default=300.)
    parser.add_argument("--cpu-limit", type=int, default=4)
    parser.add_argument("--pressure-pa", type=float, default=101325.)
    parser.add_argument("--temperature-k", type=float, default=293.15)
    args = parser.parse_args()
    try:
        trials = list(_trials(args.manifest.resolve(strict=True)))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if args.builder_jobs < 1 or args.cpu_limit < 1:
        parser.error("Use positive --builder-jobs and --cpu-limit")
    if any("parameters" in trial for trial in trials):
        for name in ("wing_builder", "converter", "workbook", "catalog"):
            value = getattr(args, name)
            if value is None or not value.exists():
                parser.error(f"Trial generation requires --{name.replace('_', '-')}")
            setattr(args, name, value.resolve())
    args.output = args.output.resolve()
    if args.wing_builder_python:
        # The venv launcher may be a symlink. Execute it at its original
        # location so Python discovers the adjacent pyvenv.cfg.
        args.wing_builder_python = args.wing_builder_python.absolute()
        if not args.wing_builder_python.is_file():
            parser.error("--wing-builder-python must identify an existing executable")
    try:
        asyncio.run(_run(args, trials))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
