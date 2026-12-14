"""Compare the guarded native sweep with frozen M2 evidence and replay M3 offline."""

import argparse
import gzip
from hashlib import sha256
import json
from math import isclose
import os
from pathlib import Path
import platform
from statistics import median
import subprocess

from planeopt.fw_successor_plan import build_plan
from planeopt.fw_successor_vsm_events import qualify_events
from planeopt.fw_successor_vsm_work import ACTIVE_VSM_WORK

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/studies/fw-integration"
M3 = STUDY / "m3"


def reference(spec):
    path = M3 / spec["path"]
    data = path.read_bytes()
    if path.suffix == ".json":
        # The frozen comparison pinned the CRLF bytes present in its Windows checkout.
        data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    if sha256(data).hexdigest() != spec["sha256"]:
        raise ValueError(f"Reference hash differs for {path.name}")
    return json.loads(gzip.decompress(data) if path.suffix == ".gz" else data)


def compare(expected, actual, comparison, path="case"):
    if isinstance(expected, dict):
        for key, value in expected.items():
            if key not in {"wall_seconds", "timing_s"}:
                compare(value, actual[key], comparison, f"{path}.{key}")
        return
    if isinstance(expected, list):
        if len(expected) != len(actual):
            raise ValueError(f"Length differs at {path}")
        for index, (a, b) in enumerate(zip(expected, actual, strict=True)):
            compare(a, b, comparison, f"{path}[{index}]")
        return
    if isinstance(expected, float):
        if isclose(expected, actual, rel_tol=comparison["relative_tolerance"],
                   abs_tol=comparison["absolute_tolerance"]):
            return
    elif type(expected) is type(actual) and expected == actual:
        return
    raise ValueError(f"Difference at {path}: {expected!r} versus {actual!r}")


def reconcile(protocol, archive, runs):
    work = ACTIVE_VSM_WORK
    assert work.angles_deg == tuple(protocol["angles_deg"])
    assert work.refinements == protocol["refinement_ceiling"]
    assert work.native_per_angle == protocol["native"]["reynolds_refreshes_per_angle"]
    fixture = json.loads((STUDY / "m0/plan-b19.json").read_bytes())
    plan_protocol = json.loads((STUDY / "m0/plan-protocol.json").read_bytes())
    m0, m3 = build_plan(fixture, plan_protocol, vsm_work=None), build_plan(fixture, plan_protocol)

    def ledger(plan):
        row = next(r for r in plan["rows"] if r["operation"] == "vsm")
        return dict(case_nominal=row["nominal"], case_maximum=row["maximum_without_recoveries"],
                    request_nominal=plan["nominal_work"], request_maximum=plan["request_maximum"],
                    vsm_limits=plan.get("request_vsm_limits"))

    assert ([row for row in m0["rows"] if row["operation"] != "vsm"]
            == [row for row in m3["rows"] if row["operation"] != "vsm"])
    original = archive["runs"][0]
    assert (original["counts"]["requested_states"], original["counts"]["refinements"],
            original["counts"]["native_calls"]) == (9, 0, 17)
    assert (work.angle_limit, work.native_limit) == (13, 104)
    assert qualify_events(original["samples"]) == original["events"]
    comparison = json.loads((M3 / "vsm-protocol.json").read_bytes())["comparison"]
    for run in runs:
        compare({k: original[k] for k in ("condition", "polar", "counts", "status", "samples")},
                run, comparison)
        assert run["events"] == original["events"] == qualify_events(run["samples"])
        assert run["dispatch"] == dict(limits=work.limits(), requested_angle_dispatches=9,
                                       refinement_dispatches=0, native_invocations=17, retries=0)
        assert run["counts"]["reynolds_updates"] == 8
    return dict(m0=ledger(m0), m3=ledger(m3), same_non_vsm_plan=True,
                support=[dict(alpha_deg=row["alpha_deg"], supported=row["operating_supported"],
                              native=row["native_work"]["native_calls"], reason=row["failure_reason"])
                         for row in original["samples"]],
                events=original["events"], replayed_native_runs=len(runs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--avl", type=Path)
    parser.add_argument("--archive", type=Path, default=M3 / "vsm-native.json.gz")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    spec = json.loads((M3 / "vsm-protocol.json").read_bytes())
    protocol = reference(spec["reference_protocol"])
    archive = reference(spec["reference_sweep"])
    assert ACTIVE_VSM_WORK.retries_per_angle == spec["work"]["retries_per_angle"]
    if args.inputs:
        import resource

        from planeopt.fw_successor_native import prepare_native
        from planeopt.fw_successor_vsm import run_vsm

        if args.avl is None:
            parser.error("--inputs requires --avl")
        inputs = args.inputs
        binding = prepare_native(inputs / "designs/flying-wing-1", "b19",
                                 catalog_dir=inputs / "catalog", avl_command=str(args.avl))
        runs = [run_vsm(binding, protocol["primary"]["speed_ms"]) for _ in range(4)]
        source_paths = [
            "src/planeopt/fw_successor_plan.py", "src/planeopt/fw_successor_vsm.py",
            "src/planeopt/fw_successor_vsm_work.py", "src/planeopt/fw_successor_m2.py",
            "src/planeopt/fw_successor_service.py", "tools/fw_m3_vsm_compare.py",
        ]
        match = reconcile(protocol, archive, runs)
        measured = dict(
            schema="fw-m3-vsm-native-v1", bindings=binding.bindings,
            revision=subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
            source_sha256={p: sha256((ROOT / p).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                           for p in source_paths},
            python=platform.python_version(), platform=platform.platform(),
            affinity=sorted(os.sched_getaffinity(0)), threads={k: os.environ.get(k) for k in (
                "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS")},
            peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            runs=runs,
        )
        args.archive.write_bytes(gzip.compress(json.dumps(measured, allow_nan=False).encode(), mtime=0))
    else:
        measured = json.loads(gzip.decompress(args.archive.read_bytes()))
        match = reconcile(protocol, archive, measured["runs"])
    timings = [run["timing_s"]["total"] for run in measured["runs"]]
    summary = dict(schema="fw-m3-vsm-reconciliation-v1", **match,
                   counts=measured["runs"][0]["counts"], total_seconds=timings,
                   warm_median_seconds=median(timings[1:]), warm_range_seconds=[min(timings[1:]), max(timings[1:])],
                   old_total_seconds=[run["timing_s"]["total"] for run in archive["runs"]],
                   archive_sha256=sha256(args.archive.read_bytes()).hexdigest())
    text = json.dumps(summary, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
