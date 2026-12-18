"""Pair the installed and isolated experimental AVL builds through the M1 client."""

import argparse
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

from tools.fw_successor_benchmark import (
    SAMPLE_S, SOURCE_AVL_SHA256, THREADS, digest, prepare, read, tree_hashes, utc,
)


ORDER = (("cold", "stock"), ("cold", "candidate"), ("warm-1", "stock"), ("warm-1", "candidate"),
         ("warm-2", "candidate"), ("warm-2", "stock"), ("warm-3", "stock"), ("warm-3", "candidate"))


def validate(record):
    result = record["result"]
    if result["status"] != "completed" or [e["event"] for e in record["events"]] != ["geometry", "loads"]:
        raise ValueError("Missing full result or observations")
    counts = result["solver_counts"]
    required = dict(requested_cases=1, scheduled_tasks=1, native_invocations=1,
                    operating_points=1, retries=0, lifting_line_attempts=0)
    if any(counts.get(key) != value for key, value in required.items()) or record["events"][1]["strip_count"] != 380:
        raise ValueError("Unexpected numerical work or strip coverage")


def run(args):
    if os.sched_getaffinity(0) != set(range(8)) or any(os.environ.get(var) != "1" for var in THREADS):
        raise ValueError("The protocol requires CPUs 0–7 and math thread limits of one")
    identity = json.loads(args.build_manifest.read_text())
    solvers = dict(stock=args.stock, candidate=Path(identity["candidate"]["path"]))
    expected = dict(stock=SOURCE_AVL_SHA256, candidate=identity["candidate"]["sha256"])
    if any(digest(path) != expected[arm] for arm, path in solvers.items()):
        raise ValueError("Unexpected executable identity")
    root = Path.cwd()
    harness = root / "tools/fw_successor_benchmark.py"
    args.output.mkdir()
    inputs = {arm: prepare(args.output / arm, args.fixtures) for arm in solvers}
    servers = {}
    with (args.output / "measurements.jsonl").open("x") as output:
        def save(record):
            print(json.dumps(record, allow_nan=False), file=output, flush=True)

        save(dict(event="manifest", schema_version=1, started_utc=utc(), source_revision=args.source,
                  protocol_sha256=digest(args.protocol), benchmark_sha256=digest(Path(__file__)),
                  build_manifest_sha256=digest(args.build_manifest), harness_sha256=digest(harness),
                  python=platform.python_version(), kernel=platform.release(), platform=platform.platform(),
                  cpu_model=next(line.split(":", 1)[1].strip()
                                 for line in Path("/proc/cpuinfo").read_text().splitlines()
                                 if line.startswith("model name")),
                  affinity=sorted(os.sched_getaffinity(0)),
                  math_threads={var: os.environ[var] for var in THREADS},
                  environment_packages=sorted((d.metadata["Name"], d.version) for d in metadata.distributions()),
                  solvers_sha256=expected, uv_lock_sha256=digest(root / "uv.lock"),
                  package_source_hashes={name: checksum for name, checksum in
                                         tree_hashes(root / "src/planeopt").items() if not name.endswith(".pyc")},
                  input_hashes={arm: dict(design=tree_hashes(design), catalog=tree_hashes(catalog))
                                for arm, (design, catalog) in inputs.items()},
                  order=ORDER, independent_sample_interval_s=SAMPLE_S))
        try:
            for label, arm in ORDER:
                if arm not in servers:
                    start = perf_counter()
                    design, catalog = inputs[arm]
                    server = subprocess.Popen(
                        [sys.executable, str(harness), "_server", str(design), str(catalog), str(solvers[arm]), "on"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                    )
                    servers[arm] = server
                    if read(server)["event"] != "ready":
                        raise RuntimeError(f"Unexpected startup response for {arm}")
                    save(dict(event="startup", arm=arm, elapsed_s=perf_counter() - start))
                server = servers[arm]
                print(json.dumps(label), file=server.stdin, flush=True)
                record = dict(read(server), arm=arm)
                save(record)
                validate(record)
                print(f"{label} {arm} {record['receipt_s']}", flush=True)
        finally:
            for server in servers.values():
                server.stdin.close()
            for server in servers.values():
                server.stdout.read()
                server.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("fixtures", "stock", "build_manifest", "output", "protocol"):
        parser.add_argument(name, type=Path)
    parser.add_argument("source")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
