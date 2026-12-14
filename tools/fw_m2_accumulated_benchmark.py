"""Measure accumulated B19 M2 through the experimental client."""
import asyncio
import json
import os
from pathlib import Path
import sys

from tools import fw_successor_benchmark as m1


async def serve(args):
    from planeopt.fw_successor_client import submit_successor

    evaluating = asyncio.Lock()
    m1.emit({"event": "ready"})
    for line in sys.stdin:
        label = json.loads(line)
        events = []

        def record(event):
            if event["event"] != "result":
                events.append(event)

        before = m1.system_load()
        with m1.SampleTree() as tree:
            started = m1.utc()
            reply = await submit_successor(
                args.design, "b19", args.catalog, evaluating, capture=True,
                mission=Path(os.environ["M2_MISSION"]), vsm_enabled=args.capture == "on",
                on_event=record, avl_command=args.avl,
            )
            finished = m1.utc()
        resources = tree.report()
        resources["mean_single_cpu_fraction"] = resources["tree_cpu_s"] / reply["receipt_s"]["result"]
        result = m1.public_result(reply["result"], args.avl)
        record = dict(label=label, arm=args.capture, submitted_utc=started, replied_utc=finished,
                      receipt_s=reply["receipt_s"], events=events, system_before=before,
                      system_after=m1.system_load(), resources=resources, result=result)
        payload = json.dumps(record, allow_nan=False)
        for path, replacement in ((args.avl.resolve(), "avl"), (args.avl, "avl"),
                                  (args.design.parent, "."), (Path.cwd(), ".")):
            payload = payload.replace(str(path), replacement)
        print(payload, flush=True)


def main():
    if sys.argv[1] == "_server":
        from argparse import Namespace
        asyncio.run(serve(Namespace(
            design=Path(sys.argv[2]), catalog=Path(sys.argv[3]), avl=Path(sys.argv[4]),
            capture=sys.argv[5],
        )))
        return

    from argparse import ArgumentParser
    from subprocess import PIPE, Popen
    from time import perf_counter

    parser = ArgumentParser(description=__doc__)
    for name in ("fixtures", "avl", "output", "protocol", "mission"):
        parser.add_argument(name, type=Path)
    parser.add_argument("source")
    args = parser.parse_args()
    threads = (*m1.THREADS, "NUMBA_NUM_THREADS")
    if os.sched_getaffinity(0) != set(range(8)) or any(os.environ.get(var) != "1" for var in threads):
        raise ValueError("Invalid affinity or math thread limits")
    if m1.digest(args.avl) != m1.SOURCE_AVL_SHA256:
        raise ValueError("Invalid AVL executable")
    args.output.mkdir()
    inputs = {arm: m1.prepare(args.output / arm, args.fixtures) for arm in ("on", "off")}
    servers = {}
    options = dict(os.environ, M2_MISSION=str(args.mission.resolve()))
    with (args.output / "measurements.jsonl").open("x") as output:
        def save(record):
            print(json.dumps(record, allow_nan=False), file=output, flush=True)

        from importlib import metadata
        import platform
        save(dict(event="manifest", schema_version=1, started_utc=m1.utc(),
                  source_revision=args.source, protocol_sha256=m1.digest(args.protocol),
                  benchmark_sha256=m1.digest(Path(__file__)), helper_sha256=m1.digest(Path(m1.__file__)),
                  mission_sha256=m1.digest(args.mission), order=m1.ORDER,
                  avl_sha256=m1.digest(args.avl), uv_lock_sha256=m1.digest(Path("uv.lock")),
                  package_source_hashes=m1.tree_hashes(Path("src/planeopt")),
                  input_hashes=dict(design=m1.tree_hashes(inputs["on"][0]),
                                    catalog=m1.tree_hashes(inputs["on"][1])),
                  python=platform.python_version(), kernel=platform.release(),
                  cpu_model=next(line.split(":", 1)[1].strip()
                                 for line in Path("/proc/cpuinfo").read_text().splitlines()
                                 if line.startswith("model name")),
                  affinity=sorted(os.sched_getaffinity(0)),
                  math_threads={var: os.environ[var] for var in threads},
                  environment_packages=sorted((d.metadata["Name"], d.version)
                                              for d in metadata.distributions())))
        try:
            for label, arm in m1.ORDER:
                if arm not in servers:
                    started = perf_counter()
                    design, catalog = inputs[arm]
                    server = Popen([sys.executable, __file__, "_server", str(design), str(catalog),
                                    str(args.avl), arm], env=options, stdin=PIPE, stdout=PIPE, text=True)
                    servers[arm] = server
                    if m1.read(server)["event"] != "ready":
                        raise RuntimeError(f"Unexpected {arm} startup response")
                    save(dict(event="startup", arm=arm, elapsed_s=perf_counter() - started))
                server = servers[arm]
                print(json.dumps(label), file=server.stdin, flush=True)
                record = m1.read(server)
                save(record)
                print(label, arm, record["receipt_s"], record["result"]["status"], flush=True)
        finally:
            for server in servers.values():
                server.stdin.close()
                server.wait()


if __name__ == "__main__":
    main()
