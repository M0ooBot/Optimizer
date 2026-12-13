"""Time complete candidate evaluations over the study server's stdio MCP connection."""

import argparse
import asyncio
from collections import Counter
from datetime import timedelta
import json
from math import isclose, isfinite
import os
from pathlib import Path
import re
import sys
from time import perf_counter


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def flight_workload(record):
    mass_cases = record.get("mass_cases") or {}
    selected = record.get("comparison_conditions", {}).get("mass_cases", [])
    stations = {
        name: next((part["station_xyz_m"][0] for part in mass.get("components", [])
                    if part.get("component_id") == "battery" and part.get("station_xyz_m")), None)
        for name, mass in mass_cases.items()
    }
    if stations and all(station is not None for station in stations.values()):
        ordered = sorted(stations, key=stations.get)
    elif set(selected) == {"pack_forward", "pack_aft"}:
        # Earlier JSONL retained the selected names, but omitted component stations.
        ordered = ["pack_forward", "pack_aft"]
    else:
        ordered = []
    expected = ({f"{ordered[0]} launch", f"{ordered[-1]} fast", *(f"{name} cruise" for name in ordered)}
                if ordered else set())
    gaps, solved = [], 0
    if len(ordered) < 2:
        gaps.append("The expected forward/aft case roster is unresolved")
    diagnostics = Counter()
    unresolved = {}
    # Only the record's own setting explains a skipped cross-check. Otherwise the meshes are missing.
    cross_check = record.get("pitch_cross_check")
    skipped = bool(cross_check) and cross_check["effective"] == "off"
    flight = record.get("flight_evidence") or {}
    full_required = "throttle_trim_change" in record.get("requirements", {}).get("W3", {}).get("checks", {})
    full_recorded = full_solved = 0
    for day in ("warm", "cold"):
        cases = flight.get(day, {}).get("cases", {})
        if set(cases) != expected:
            gaps.append(f"{day} expected {sorted(expected)} flight cases, received {sorted(cases)}")
        for case in sorted(expected & cases.keys()):
            full = cases[case].get("full") or {}
            if finite(full.get("deflection_deg")):
                full_solved += 1
                full_recorded += 1
            elif full.get("reason"):
                full_recorded += 1
            elif full_required:
                gaps.append(f"{day} {case} power full: missing trim or unresolved reason")
            for mode in ("off", "on"):
                tag = f"{day} {case} power {mode}"
                sample = cases[case].get(mode, {})
                power = sample.get("power") or {}
                if not finite(sample.get("deflection_deg")) or (mode == "on" and not all(
                    finite(power.get(key)) and power[key] > 0 for key in ("thrust_n", "chemical_power_w")
                )):
                    gaps.append(f"{tag}: {sample.get('reason', 'trim or power missing')}")
                    continue
                solved += 1
                for name, geometry, strips in (("ll_full", True, [8, 16]), ("ll_main", False, [8])):
                    report = sample.get(name, {})
                    if skipped and report.get("status") == "not run" and report.get("reason"):
                        diagnostics["not run"] += len(strips)
                        continue
                    meshes = report.get("meshes", [])
                    if (report.get("same_geometry") is not geometry
                            or [mesh.get("strips_per_interval") for mesh in meshes] != strips):
                        gaps.append(f"{tag}: missing or incorrect {name} mesh roster")
                        continue
                    for mesh in meshes:
                        label = f"{tag} {name}-{mesh['strips_per_interval']}"
                        if mesh.get("valid") is True and all(
                            finite(mesh.get(key))
                            for key in ("alpha_deg", "deflection_deg", "static_margin",
                                        "normal_coefficient_residual", "pitch_coefficient_residual")
                        ):
                            diagnostics["valid"] += 1
                        elif mesh.get("valid") is False and mesh.get("reason"):
                            unresolved[label] = mesh["reason"]
                            diagnostics["unresolved"] += 1
                        else:
                            gaps.append(f"{label}: no valid result or unresolved reason")
    stall = Counter()
    cg_stations = set()
    for row in (record.get("runtime") or {}).get("stages", []):
        labels = row.get("labels", {})
        if row["stage"] == "first_section_stall":
            stall[labels.get("day"), labels.get("variation")] += row["calls"]
        if (row["stage"] in {"cg_station", "cg_station_pair"}
                and finite(labels.get("cg_mm")) and row["calls"] > 0):
            cg_stations.add(labels["cg_mm"])
    expected_stall = {(day, level): 1 for day in ("warm", "cold") for level in ("low", "expected", "high")}
    if stall != expected_stall:
        gaps.append("W7 requires one low, expected and high first-section stall solve on each day")
    launches = [flight.get(day, {}).get("speeds_ms", {}).get("launch") for day in ("warm", "cold")]
    if not all(finite(speed) and speed > 0 for speed in launches):
        gaps.append("A first-section stall result did not supply the launch speed on both days")
    cg = record.get("recommended_cg") or {}
    governors = {end: {key: (cg.get(f"{end}_governor") or {}).get(key) for key in ("kind", "limit", "case")}
                 for end in ("min", "max")}
    return dict(expected_trim_cases=4 * len(expected), solved_trim_cases=solved,
                expected_full_throttle_cases=2 * len(expected) if full_required else 0,
                recorded_full_throttle_cases=full_recorded, solved_full_throttle_cases=full_solved,
                pitch_cross_check=cross_check, mesh_results=dict(diagnostics), unresolved_meshes=unresolved,
                w7_calls={f"{day} {level}": count for (day, level), count in stall.items()},
                required_trim_gaps=gaps, cg_status=cg.get("status"),
                cg_stations_verified=cg.get("verified_station_count", 0),
                cg_stations_evaluated=len(cg_stations), cg_governors=governors)


NO_BOUNDED_CG = "No bounded CG scan"


def cg_gate_failure(coverage, *, bounded=False, aerodynamic_ends=False):
    """Name why a run misses the requested CG gate, or return None."""
    if (bounded or aerodynamic_ends) and (coverage["cg_status"] != "bounded" or not coverage["cg_stations_verified"]):
        return NO_BOUNDED_CG
    if aerodynamic_ends and any(governor["kind"] != "aerodynamic" for governor in coverage["cg_governors"].values()):
        return "A CG range end is not set by an aerodynamic must"
    return None


def read_records(path):
    payload = path.read_text(encoding="utf-8")
    try:
        records = [json.loads(payload)]
    except json.JSONDecodeError:
        records = [json.loads(line) for line in payload.splitlines() if line.strip()]
    if not records or not all(isinstance(record, dict) for record in records):
        raise ValueError(f"{path}: expected MCP result objects")
    return records


def _avl_build(record):
    digest = record.get("provenance", {}).get("avl_executable_sha256")
    comparison = record.get("comparison_conditions", {}).get("avl_executable_sha256")
    if isinstance(digest, str) and digest == comparison and re.fullmatch(r"[a-f0-9]{64}", digest):
        return digest
    return None


def without_cross_check(value):
    """Copy evidence without the lifting-line pitch cross-check: its reports on each trim and its description."""
    if isinstance(value, dict):
        return {key: without_cross_check(item) for key, item in value.items()
                if key not in ("ll_full", "ll_main", "lifting_line")}
    if isinstance(value, list):
        return [without_cross_check(item) for item in value]
    return value


# Evidence that this tool's trials have saved only since 2026-12-12.
LATER_EVIDENCE = ("library_checks", "primary_measure")


def not_recorded(first, second):
    """Name the evidence that an older trial did not save, so that it cannot be compared."""
    return [key for key in LATER_EVIDENCE if any(key not in record and "trial" in record for record in (first, second))]


def compare_evidence(first, second, *, atol=2e-5, allow_avl_build_difference=False,
                     allow_cross_check_difference=False, allow_model_change=False):
    """Compare frozen inputs exactly and numerical evidence within coefficient tolerance."""
    differences = []
    if allow_cross_check_difference:
        first, second = without_cross_check(first), without_cross_check(second)

    def compare(left, right, key, *, tolerance):
        if isinstance(left, dict) and isinstance(right, dict):
            if left.keys() != right.keys():
                differences.append(f"{key}: field roster differs")
            for name in sorted(left.keys() & right.keys()):
                compare(left[name], right[name], f"{key}.{name}", tolerance=tolerance)
        elif isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
            for index, (a, b) in enumerate(zip(left, right, strict=True)):
                compare(a, b, f"{key}[{index}]", tolerance=tolerance)
        elif type(left) in (int, float) and type(right) in (int, float) and tolerance:
            if not isclose(left, right, rel_tol=1e-8, abs_tol=atol):
                differences.append(f"{key}: {left} vs {right}")
        elif type(left) is not type(right) or left != right:
            differences.append(f"{key}: {left!r} vs {right!r}")

    compare(first["input_hashes"], second["input_hashes"], "input_hashes", tolerance=False)
    conditions = [record["comparison_conditions"] for record in (first, second)]
    if allow_model_change:
        conditions = [{key: value for key, value in condition.items() if key != "model_digest"}
                      for condition in conditions]
    if allow_avl_build_difference and all(_avl_build(record) for record in (first, second)):
        conditions = [{key: value for key, value in condition.items() if key != "avl_executable_sha256"}
                      for condition in conditions]
    else:
        if allow_avl_build_difference:
            differences.append("AVL build comparison requires two identified executable SHA-256 digests")
        compare(first["provenance"].get("avl_executable_sha256"), second["provenance"].get("avl_executable_sha256"),
                "provenance.avl_executable_sha256", tolerance=False)
    compare(*conditions, "comparison_conditions", tolerance=False)
    provenance_keys = ("solver_versions",) if allow_model_change else ("model_sha256", "solver_versions")
    for key in provenance_keys:
        compare(first["provenance"][key], second["provenance"][key], key, tolerance=False)
    if first.get("kind") == second.get("kind") == "evaluation":
        metadata = {"run_id", "created_at", "input_hashes", "provenance", "comparison_conditions",
                    "solver_settings", "trial", "wall_seconds", "runtime", "coverage", "cache_state"}
        if allow_cross_check_difference:
            metadata.add("pitch_cross_check")
        compare(*({key: value for key, value in record.items() if key not in metadata}
                  for record in (first, second)), "evaluation", tolerance=True)
        compare(first.get("solver_settings"), second.get("solver_settings"), "solver_settings", tolerance=False)
        # The build and source identify which implementation produced the
        # records. Compare all other provenance, including model settings.
        provenance_metadata = {"source_git", "avl_execution", "avl_executable_sha256", *provenance_keys}
        if allow_model_change:
            provenance_metadata.add("model_sha256")
        compare(*({key: value for key, value in record["provenance"].items() if key not in provenance_metadata}
                  for record in (first, second)), "provenance", tolerance=False)
        return differences
    missing = not_recorded(first, second)
    for key in ("requirements", *LATER_EVIDENCE, "flight_evidence", "recommended_cg", "tracked", "not_checked"):
        if key not in missing:
            compare(first.get(key), second.get(key), key, tolerance=True)
    return differences


def audit(argv):
    parser = argparse.ArgumentParser(description="Audit recorded FW flight coverage and compare frozen runs.")
    parser.add_argument("results", type=Path, nargs="+")
    parser.add_argument("--compare-to", type=Path)
    parser.add_argument("--allow-avl-build-difference", action="store_true",
                        help="Compare evidence across two explicitly identified AVL executable digests")
    parser.add_argument("--allow-cross-check-difference", action="store_true",
                        help="Compare runs with and without the lifting-line pitch cross-check on everything else")
    parser.add_argument("--allow-model-change", action="store_true",
                        help="Allow source code digests to differ while comparing inputs, settings and evidence")
    parser.add_argument("--numeric-atol", type=float, default=2e-5)
    parser.add_argument("--require-bounded-cg", action="store_true")
    parser.add_argument("--require-aerodynamic-cg-ends", action="store_true")
    args = parser.parse_args(argv)
    if not isfinite(args.numeric_atol) or args.numeric_atol <= 0:
        parser.error("Numeric tolerance must be finite and positive")
    if args.allow_avl_build_difference and args.compare_to is None:
        parser.error("--allow-avl-build-difference requires --compare-to")
    if args.allow_cross_check_difference and args.compare_to is None:
        parser.error("--allow-cross-check-difference requires --compare-to")
    if args.allow_model_change and args.compare_to is None:
        parser.error("--allow-model-change requires --compare-to")
    reference = read_records(args.compare_to)[0] if args.compare_to else None
    failed = False
    for path in args.results:
        for record in read_records(path):
            coverage = flight_workload(record)
            differences = compare_evidence(
                reference, record, atol=args.numeric_atol, allow_avl_build_difference=args.allow_avl_build_difference,
                allow_cross_check_difference=args.allow_cross_check_difference,
                allow_model_change=args.allow_model_change) if reference else []
            cg_failed = cg_gate_failure(coverage, bounded=args.require_bounded_cg,
                                        aerodynamic_ends=args.require_aerodynamic_cg_ends)
            failed |= bool(differences or coverage["required_trim_gaps"] or cg_failed)
            print(json.dumps(dict(file=str(path), run_id=record.get("run_id"), coverage=coverage,
                                  avl_executable_sha256=_avl_build(record),
                                  reference_avl_executable_sha256=_avl_build(reference) if reference else None,
                                  model_sha256=record.get("provenance", {}).get("model_sha256"),
                                  reference_model_sha256=reference["provenance"]["model_sha256"] if reference else None,
                                  parity_differences=differences,
                                  parity_not_recorded=not_recorded(reference, record) if reference else [],
                                  bounded_cg_missing=cg_failed == NO_BOUNDED_CG,
                                  cg_gate_failure=cg_failed), allow_nan=False))
    return int(failed)


async def benchmark(args):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server_args = (["-m", "planeopt.mvp_server"] if args.server_script is None
                   else [str(args.server_script)])
    parameters = StdioServerParameters(
        command=sys.executable,
        args=[*server_args, "--designs-root", str(args.designs_root), "--catalog", str(args.catalog)],
        env=dict(os.environ),
    )
    arguments = {
        "design_folder": args.design, "candidate_revision": args.revision,
        "include_detail": True, "pitch_cross_check": args.pitch_cross_check,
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
                coverage = flight_workload(record)
                evidence = {**record, "trial": trial, "wall_seconds": elapsed, "coverage": coverage,
                            "cache_state": "fresh per-evaluation model; frozen input and OS caches retained"}
                with args.output.open("a", encoding="utf-8") as output:
                    output.write(json.dumps(evidence, allow_nan=False) + "\n")
                print(f"Trial {trial}: {elapsed:.2f} s ({record['run_id']})", flush=True)
                if ((args.require_flight_workload or args.require_bounded_cg or args.require_aerodynamic_cg_ends)
                        and coverage["required_trim_gaps"]):
                    raise RuntimeError(f"Incomplete flight workload: {coverage['required_trim_gaps']}")
                if failure := cg_gate_failure(coverage, bounded=args.require_bounded_cg,
                                              aerodynamic_ends=args.require_aerodynamic_cg_ends):
                    raise RuntimeError(f"{failure}: {record.get('recommended_cg')}")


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
    parser.add_argument("--pitch-cross-check", choices=("auto", "on", "off"), default="auto")
    parser.add_argument("--require-flight-workload", action="store_true")
    parser.add_argument("--require-bounded-cg", action="store_true")
    parser.add_argument("--require-aerodynamic-cg-ends", action="store_true",
                        help="Also require both ends of the bounded CG range to be set by W2, W3 or W5")
    args = parser.parse_args()
    if args.repeats < 1 or args.timeout_minutes < 1 or args.cpu_limit is not None and args.cpu_limit < 1:
        parser.error("Repeat count, timeout and CPU limit must be positive")
    asyncio.run(benchmark(args))


if __name__ == "__main__":
    if sys.argv[1:2] == ["audit"]:
        sys.exit(audit(sys.argv[2:]))
    main()
