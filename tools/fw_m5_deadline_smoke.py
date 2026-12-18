"""Reproduce a deadline-aborted B19 worker smoke without starting a campaign."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

from planeopt.fw_successor_native import NativeCutoff
from tools.fw_m3_benchmark_evidence import atomic, encoded
from tools.fw_m4_benchmark import DEFAULT_MISSION
from tools.fw_m5_runtime import evaluate


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--avl", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mission", type=Path, default=DEFAULT_MISSION)
    parser.add_argument("--phase", action="store_true")
    parser.add_argument("--fresh-workers", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--memory-mib", type=int, default=4096)
    parser.add_argument("--deadline", type=float, default=38.)
    ns = parser.parse_args()
    ns.output.mkdir()
    atomic(ns.output / "provenance.json", encoded(dict(
        inputs_sha256={str(path.relative_to(ns.inputs)): digest(path) for path in ns.inputs.rglob("*") if path.is_file()},
        mission_sha256=digest(ns.mission), avl_sha256=digest(ns.avl), flow5_sha256=None,
    )))
    args = argparse.Namespace(inputs=ns.inputs, avl=ns.avl, mission=ns.mission, output=ns.output,
                              label="runtime-smoke", workers=ns.workers, chords=12, polar="primary",
                              flow5=False, flow5_worker=None, switches=[],
                              scheduler=dict(mode="phase" if ns.phase else "queue",
                                             cpu_slots=ns.workers, memory_mib=ns.memory_mib,
                                             retained=not ns.fresh_workers, time_limit_s=ns.deadline))
    try:
        evaluate(args)
    except (TimeoutError, NativeCutoff):
        pass
    else:
        raise ValueError("Deadline smoke unexpectedly reached final publication")
    trace = json.loads((ns.output / "worker-trace.json").read_bytes())
    if (ns.output / "result.json.gz").exists() or not any(event["event"] == "pool_cleanup"
                                                        for event in trace["events"]):
        raise ValueError("Deadline smoke violated the publication or cleanup contract")
    for event in trace["avl_attempts"]:
        pid = event["pid"]
        if (stat := Path(f"/proc/{pid}/stat")).exists():
            ticks = int(stat.read_text().rsplit(")", 1)[1].split()[19])
            if ticks == event["start_ticks"]:
                raise ValueError(f"AVL process survived deadline cleanup ({pid})")
    print(json.dumps(dict(event="deadline_verified", avl_attempts=len(trace["avl_attempts"]),
                          result_published=False, allowed_cpus=sorted(os.sched_getaffinity(0)))))


if __name__ == "__main__":
    main()
