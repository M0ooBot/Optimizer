"""Emit a reproducible, solver-free flying-wing work plan as JSON."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter_ns, process_time_ns
import tracemalloc

from planeopt.fw_successor_plan import build_plan
from planeopt.fw_successor_vsm_work import ACTIVE_VSM_WORK


DEFAULTS = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m0"


def _variant(mission, variant):
    if variant == "changed-speed":
        mission["id"] += "-single-9"
        mission["launch"] = [{"id": "different", "speed_m_s": 9, "source": "M0 changed-speed control",
                              "rationale": "single changed launch condition"}]
        for phase, speed in (("cruise", 13), ("fast", 17), ("low_speed", 9)):
            mission[phase] = {"speed_m_s": speed, "source": "M0 changed-speed control",
                              "rationale": phase}
    elif variant == "no-launch":
        mission["id"] += "-no-airborne-launch"
        mission["launch"] = []
    elif variant == "missing-speed":
        mission["id"] += "-missing-launch-speed"
        mission["launch"][0]["speed_m_s"] = None
    return mission


def _request(raw_mission, raw_protocol, args, *, capture=False):
    start, cpu_start = perf_counter_ns(), process_time_ns()
    if capture:
        tracemalloc.start()
    mission = _variant(json.loads(raw_mission), args.variant)
    protocol = json.loads(raw_protocol)
    if capture:
        parsed = perf_counter_ns()
    vsm_work = None if args.legacy_vsm else ACTIVE_VSM_WORK
    plan = build_plan(mission, protocol, workers=args.workers, memory_mib=args.memory_mib, vsm_work=vsm_work)
    if capture:
        planned = perf_counter_ns()
    payload = json.dumps(plan, sort_keys=True, allow_nan=False).encode()
    data = {"ledger_sha256": hashlib.sha256(payload).hexdigest(), "required_cases": plan["required_cases"],
            "nominal_work": plan["nominal_work"], "request_maximum": plan["request_maximum"]}
    if capture:
        end = perf_counter_ns()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        data["allocations_peak_bytes"] = peak
        data["stages_ns"] = {"parse": parsed - start, "build": planned - parsed,
                             "serialize_and_hash": end - planned}
    data["server_wall_ns"] = perf_counter_ns() - start
    data["server_cpu_ns"] = process_time_ns() - cpu_start
    return plan, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mission", type=Path, default=DEFAULTS / "plan-b19.json")
    parser.add_argument("--protocol", type=Path, default=DEFAULTS / "plan-protocol.json")
    parser.add_argument("--variant", choices=["nominal", "changed-speed", "no-launch", "missing-speed"],
                        default="nominal")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--memory-mib", type=int, default=8192)
    parser.add_argument("--legacy-vsm", action="store_true", help="Replay the archived M0 angle-only VSM ledger")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--server", choices=["baseline", "instrumented"], help=argparse.SUPPRESS)
    args = parser.parse_args()
    mission, protocol = args.mission.read_bytes(), args.protocol.read_bytes()
    if args.server:
        print("READY", flush=True)
        for line in sys.stdin:
            if line.strip() != "plan":
                raise ValueError("unknown planner replay request")
            _, data = _request(mission, protocol, args, capture=args.server == "instrumented")
            print(json.dumps(data), flush=True)
        return
    plan, _ = _request(mission, protocol, args)
    payload = json.dumps(plan, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
