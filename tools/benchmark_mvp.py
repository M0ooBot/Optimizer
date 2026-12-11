"""Time complete candidate evaluations over the study server's stdio MCP connection."""

import argparse
import asyncio
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def benchmark(args):
    server_args = (["-m", "planeopt.mvp_server"] if args.server_script is None
                   else [str(args.server_script)])
    parameters = StdioServerParameters(
        command=sys.executable,
        args=[*server_args, "--designs-root", str(args.designs_root), "--catalog", str(args.catalog)],
        env=dict(os.environ),
    )
    arguments = {
        "design_folder": args.design, "candidate_revision": args.revision,
        "include_detail": True,
    }
    if args.cpu_limit is not None:
        arguments["compute"] = dict(mode="custom", cpu_limit=args.cpu_limit, use_accelerators=False)
    async with stdio_client(parameters) as (reader, writer):
        timeout = timedelta(minutes=args.timeout_minutes)
        async with ClientSession(reader, writer, read_timeout_seconds=timeout) as client:
            await client.initialize()
            for trial in range(1, args.repeats + 1):
                start = perf_counter()
                result = await client.call_tool("evaluate_candidate", arguments)
                elapsed = perf_counter() - start
                if result.isError or result.structuredContent is None:
                    raise RuntimeError(result.content)
                record = result.structuredContent
                evidence = dict(
                    trial=trial, wall_seconds=elapsed, run_id=record["run_id"],
                    input_hashes=record["input_hashes"], provenance=record["provenance"],
                    comparison_conditions=record["comparison_conditions"],
                    requirements=record["requirements"], recommended_cg=record.get("recommended_cg"),
                    not_checked=record["not_checked"], runtime=record.get("runtime"),
                    cache_state="fresh per-evaluation model; frozen input and OS caches retained",
                )
                with args.output.open("a", encoding="utf-8") as output:
                    output.write(json.dumps(evidence, allow_nan=False) + "\n")
                print(f"Trial {trial}: {elapsed:.2f} s ({record['run_id']})", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("designs_root", type=Path)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("design")
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--timeout-minutes", type=int, default=90)
    parser.add_argument("--cpu-limit", type=int)
    parser.add_argument("--server-script", type=Path)
    args = parser.parse_args()
    if args.repeats < 1 or args.timeout_minutes < 1 or args.cpu_limit is not None and args.cpu_limit < 1:
        parser.error("Repeat count, timeout and CPU limit must be positive")
    asyncio.run(benchmark(args))


if __name__ == "__main__":
    main()
