"""Submit one public M7 request through the installed service's MCP stdio transport."""

import argparse
from datetime import timedelta
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import sys
from time import perf_counter


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


async def submit(args):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    payload = args.request.read_bytes()
    request = json.loads(payload)
    if set(request) != {"name", "arguments"} or not isinstance(request["arguments"], dict):
        raise ValueError("Expected a versioned request with name and arguments")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / "request.json").write_bytes(payload)
    command = [
        "-m", "planeopt.mvp_server", "--designs-root", str(args.designs_root.resolve(strict=True)),
        "--catalog", str(args.catalog.resolve(strict=True)),
    ]
    if args.avl:
        command.extend(("--routine-avl", str(args.avl.resolve(strict=True))))
    if args.avl_sha256:
        command.extend(("--routine-avl-sha256", args.avl_sha256))
    if args.flow5:
        command.extend(("--routine-flow5", str(args.flow5.absolute())))
    for library in args.flow5_lib:
        command.extend(("--routine-flow5-lib", str(library.absolute())))

    for configuration in args.routine_experiment:
        command.extend(("--routine-experiment", configuration))

    env = {name: os.environ[name] for name in ("TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME") if name in os.environ}
    env.update(dict(QT_QPA_PLATFORM="offscreen", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                    MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1", NUMBA_NUM_THREADS="1",
                    PYTHONPATH=os.pathsep.join(
                        str(path.resolve(strict=True)) for path in [*args.source, *args.dependency_root]
                    )))
    server = StdioServerParameters(command=str(args.server_python.absolute()), args=command, env=env, cwd=output)
    timings = {}
    launch_started = perf_counter()
    started = None
    startup_s = None
    stage = "startup"
    try:
        with ((output / "events.jsonl").open("w", encoding="utf-8") as stream,
              (output / "server.log").open("w", encoding="utf-8") as log):
            async with stdio_client(server, errlog=log) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    startup_s = perf_counter() - launch_started

                    async def progress(_progress, _total, message):
                        if message is None:
                            return
                        received = perf_counter() - started
                        event = json.loads(message)
                        name = event.get("milestone", event["event"])
                        timings.setdefault(name + "_s", received)
                        stream.write(json.dumps({**event, "received_s": received}, separators=(",", ":"),
                                                allow_nan=False) + "\n")
                        stream.flush()

                    stage = "request"
                    started = perf_counter()
                    result = await session.call_tool(
                        request["name"], arguments=request["arguments"], progress_callback=progress,
                        read_timeout_seconds=timedelta(seconds=args.client_timeout_s),
                    )
                    elapsed = perf_counter() - started
                    stage = "cleanup"
    except Exception as error:
        failed_at = perf_counter()
        reason = {"type": type(error).__name__, "message": str(error), "stage": stage}
        write_json(output / "response.json", {"status": "transport_error", "reason": reason})
        write_json(output / "receipt.json", {
            "schema": "fw-routine-client-receipt-v1", "tool": request["name"],
            "request_sha256": sha256(payload).hexdigest(), "startup_s": startup_s,
            "received_s": None, "failed_after_s": failed_at - (started if started is not None else launch_started),
            "progress_received_s": timings, "is_error": True, "failure": reason,
            **({"routine_experiments": args.routine_experiment} if args.routine_experiment else {}),
        })
        print(output / "response.json")
        return 1

    response = result.structuredContent
    if response is None:
        response = {"content": [item.model_dump(mode="json") for item in result.content]}
    write_json(output / "response.json", response)
    write_json(output / "receipt.json", {
        "schema": "fw-routine-client-receipt-v1", "tool": request["name"],
        "request_sha256": sha256(payload).hexdigest(),
        "response_sha256": sha256((output / "response.json").read_bytes()).hexdigest(),
        "received_s": elapsed, "startup_s": startup_s, "progress_received_s": timings, "is_error": bool(result.isError),
        "server_python": str(args.server_python.absolute()), "source_roots": [str(path) for path in args.source],
        "dependency_roots": [str(path) for path in args.dependency_root],
        **({"routine_experiments": args.routine_experiment} if args.routine_experiment else {}),
    })
    print(output / "response.json")
    return 1 if result.isError else 0


def main():
    import anyio

    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("designs-root", "catalog", "request", "output"):
        parser.add_argument(f"--{flag}", type=Path, required=True)
    parser.add_argument("--server-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--source", type=Path, action="append", default=[],
                        help="Explicit source location for development. Omit to use the installed package.")
    parser.add_argument("--dependency-root", type=Path, action="append", default=[],
                        help="Pinned dependency source on the server Python path")
    parser.add_argument("--client-timeout-s", type=float, default=1800.)
    parser.add_argument("--avl", type=Path)
    parser.add_argument("--avl-sha256")
    parser.add_argument("--flow5", type=Path)
    parser.add_argument("--flow5-lib", type=Path, action="append", default=[])
    parser.add_argument("--routine-experiment", action="append", default=[], metavar="ID",
                        help="Pass an approved named experimental configuration to the server (repeatable)")
    args = parser.parse_args()
    if not isfinite(args.client_timeout_s) or args.client_timeout_s <= 0:
        parser.error("--client-timeout-s must be finite and positive")
    try:
        timedelta(seconds=args.client_timeout_s)
    except OverflowError:
        parser.error("--client-timeout-s is too large")
    return anyio.run(submit, args)


if __name__ == "__main__":
    raise SystemExit(main())
