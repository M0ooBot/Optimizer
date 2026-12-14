"""Reduce native flow5 aircraft and strip outputs, preserving gaps and parity deltas."""

from __future__ import annotations

import argparse
import gzip
from itertools import pairwise
import json
import math
from pathlib import Path
import re
import statistics
from time import perf_counter
import xml.etree.ElementTree as ET

from replay import IMPORT_ISOLATION, ISOLATION, PRIMARY, input_identity, write_json


VALUES = {
    "cl": 4, "cd": 5, "cd_profile": 6, "cd_induced": 7, "cy": 8,
    "cm": 9, "cm_profile": 10, "cm_pressure": 11, "roll": 12, "yaw": 13,
    "lift_n": 19, "drag_n": 20, "ff_x_n": 21, "ff_y_n": 22, "ff_z_n": 23,
    "pressure_x_n": 24, "pressure_y_n": 25, "pressure_z_n": 26,
    "roll_nm": 34, "pitch_nm": 35, "yaw_nm": 36,
}
STRIP_VALUES = {
    "re": 1, "cd_induced": 3, "cd_profile": 4, "cl": 5, "cm_induced": 9,
    "cm_viscous": 10, "fx_n": 15, "fy_n": 16, "fz_n": 17,
}
ANGLE = re.compile(r"^\s*α\s*=\s*([-+\d.eE]+)", re.M)
WARNING = re.compile(r"Viscous interpolation failures|outside (?:the )?(?:polar |flight )?envelope", re.I)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def table(lines: list[str], marker: str, *, optional=False) -> list[list[float]]:
    header = next((i for i, line in enumerate(lines) if line.lstrip().startswith(marker)), None)
    if header is None and optional:
        return []
    require(header is not None, f"native header missing: {marker}")
    rows = []
    for raw in lines[header + 1:]:
        line = raw.strip()
        if not line and not rows:
            continue
        if not line:
            break
        cells = line.removesuffix(",").split(",") if "," in line else line.split()
        rows.append([float(cell) for cell in cells])
    return rows


def expected_arc(plane: ET.Element) -> list[float]:
    sections = plane.findall("./Plane/wing/Sections/Section")
    positions = [float(section.findtext("y_position")) for section in sections]
    result = []
    for section, (start, end) in zip(sections[:-1], pairwise(positions), strict=True):
        count = int(section.findtext("y_number_of_panels"))
        result.extend(start + (end - start) * (i + 0.5) / count for i in range(count))
    return [-value for value in result[::-1]] + result


def registered_strips(native: Path, name: str, variant: str, expected: list[float], angles: list[float]) -> dict:
    strips = {}
    for path in (native / name / variant).glob("*.csv"):
        lines = load_text(path).splitlines()
        require(lines[:2] == [name, variant], "operating-point plane/polar label mismatch")
        axes = next((i for i, line in enumerate(lines) if line.lstrip().startswith("α")), None)
        require(axes is not None, "operating-point label missing")
        alpha = float(re.split(r"[,\s]+", lines[axes + 1].strip())[0])
        require(alpha in angles, f"unexpected operating point {alpha}°")
        require(alpha not in strips, f"duplicate strip export at {alpha}°")
        data = table(lines, "y(m)")
        require(len(data) == len(expected), f"{alpha}° has {len(data)} strips, expected {len(expected)}")
        for row, arc in zip(data, expected, strict=True):
            require(len(row) == 19 and abs(arc - row[0]) <= 1e-5
                    and all(math.isfinite(row[index]) for index in STRIP_VALUES.values()),
                    f"strip identity or finite-data failure at {alpha}° and arc {arc}")
        strips[alpha] = data
    return strips


def aircraft_rows(native: Path, name: str, variant: str, angles: list[float]) -> dict:
    path = native / name / (variant + ".csv")
    if not path.is_file():
        return {}
    lines = load_text(path).splitlines()
    raw = table(lines, "Ctrl", optional=True)
    points = {}
    if raw:
        require((name, variant) in pairwise(lines), "plane polar table lacks paired identity")
    for row in raw:
        require(len(row) > max(VALUES.values()) and row[1] in angles and row[1] not in points,
                "plane polar has duplicate, unexpected or malformed row")
        points[row[1]] = {key: row[index] for key, index in VALUES.items()}
        require(all(math.isfinite(value) for value in points[row[1]].values()), "non-finite aircraft output")
    return points


def parse_request(directory: Path, native: Path, log: str = "") -> dict:
    probe = ET.parse(directory / "probe.xml")
    plane = ET.parse(directory / "plane.xml").getroot()
    polar_file = probe.findtext("./Plane_analysis/Plane_Analysis_Files/Analysis_File_Name")
    polar = ET.parse(directory / polar_file).find("Polar")
    name, variant = polar.findtext("Plane_Name"), polar.findtext("Polar_Name")
    require(plane.findtext("./Plane/Name") == name, "request plane/polar identity mismatch")
    first, last, step = map(float, probe.findtext("./Plane_analysis/Plane_Analysis_Data/T12_Range").split(","))
    angles = [first + step * i for i in range(round((last - first) / step) + 1)]
    expected = expected_arc(plane)
    raw = aircraft_rows(native, name, variant, angles)
    strips = registered_strips(native, name, variant, expected, angles)
    viscous = polar.findtext("./Viscous_Analysis/Is_Viscous_Analysis") == "true"
    warnings = {}
    active_alpha = None
    for line in log.splitlines():
        match = ANGLE.match(line)
        if match:
            active_alpha = float(match[1])
        if WARNING.search(line):
            warnings.setdefault(active_alpha, []).append(line.strip())

    states = {}
    for angle in angles:
        row = raw.get(angle)
        data = strips.get(angle, [])
        state = {"status": "missing_plane_point" if row is None else "missing_strips",
                 "native": row, "strips": data}
        if row is not None and data:
            theta = math.radians(angle)
            lift = sum(-strip[15] * math.sin(theta) + strip[17] * math.cos(theta) for strip in data)
            drag_projected = sum(strip[15] * math.cos(theta) + strip[17] * math.sin(theta) for strip in data)
            residual = lift - row["lift_n"]
            profile_count = sum(strip[4] > 0 for strip in data)
            messages = warnings.get(None, []) + warnings.get(angle, [])
            state.update(strip_lift_n=lift, strip_projected_streamwise_n=drag_projected, closure_n=residual,
                         positive_profile_strips=profile_count, warnings=messages)
            if viscous and (profile_count != len(expected) or messages):
                state["status"] = "profile_incomplete"
            elif abs(residual) > max(0.02, 0.01 * abs(row["lift_n"])):
                state["status"] = "strip_closure_limit"
            else:
                state["status"] = "covered"
        states[angle] = state

    foil_settings = probe.find("foil_analysis")
    requested_sections = set()
    if foil_settings is not None:
        batch = foil_settings.find("Batch_Analysis_Data/Batch_Range")
        reynolds = map(float, batch.findtext("Reynolds").split(","))
        ncrit = map(float, batch.findtext("NCrit").split(","))
        grid = list(zip(reynolds, ncrit, strict=True))
        for file in foil_settings.findall("Foil_Files/Foil_File_Name"):
            foil = Path(file.text).stem
            requested_sections.update(f"{foil}/T1-Re{re / 1e6:.3f}-N{n:.1f}.csv" for re, n in grid)

    sections = {}
    for path in sorted((native / "Foil_polars").glob("*/*.csv")):
        rows = table(load_text(path).splitlines(), "alpha,", optional=True)
        polar_key = path.relative_to(native / "Foil_polars").as_posix()
        require(all(all(math.isfinite(value) for value in row) for row in rows),
                f"non-finite section output in {polar_key}")
        alphas = [row[0] for row in rows]
        require(len(set(alphas)) == len(alphas) and all(-8 <= angle <= 15 and angle*2 == round(angle*2)
                                                     for angle in alphas),
                f"unexpected or duplicate section angle in {polar_key}")
        sections[polar_key] = alphas

    return {"plane": name, "polar": variant, "angle_order_submitted": angles,
            "angle_order_exported": list(raw), "strip_count": len(expected), "states": states,
            "section_polar_angles": sections, "section_polar_roster_matches": set(sections) == requested_sections,
            "section_polars_missing": sorted(requested_sections - set(sections)),
            "section_polars_unexpected": sorted(set(sections) - requested_sections),
            "section_points_requested": 47 * len(requested_sections)}


def differs(a: float, b: float, absolute: float, relative=1e-4) -> bool:
    return abs(a - b) > max(absolute, relative * max(abs(a), abs(b)))


def compare(a: dict, b: dict, *, compare_submitted=True) -> dict:
    identity_fields = ["plane", "polar", "strip_count", "section_polar_angles", "section_polar_roster_matches"]
    if compare_submitted:
        identity_fields.append("angle_order_submitted")
    problems = [field for field in identity_fields if a.get(field) != b.get(field)]
    errors = {}
    for angle in set(a.get("states", {})) | set(b.get("states", {})):
        left, right = a["states"].get(angle, {}), b["states"].get(angle, {})
        if left.get("status") != right.get("status"):
            problems.append(f"{angle}° coverage {left.get('status')} / {right.get('status')}")
        if left.get("native") is None or right.get("native") is None:
            continue
        metrics = left["native"] | {field: left[field] for field in ("strip_lift_n", "closure_n") if field in left}
        for field, av in metrics.items():
            bv = (right["native"] | right).get(field)
            if bv is None:
                continue
            tolerance = 2e-4 if field.endswith("_n") else 2e-5
            errors[field] = max(errors.get(field, 0), abs(av - bv))
            if differs(av, bv, tolerance):
                problems.append(f"{angle}° {field}")
        for field, index in STRIP_VALUES.items():
            pairs = [(row[index], other[index]) for row, other in zip(left["strips"], right["strips"])]
            if pairs:
                metric = "strip_" + field
                errors[metric] = max(errors.get(metric, 0), *(abs(av - bv) for av, bv in pairs))
                if any(differs(av, bv, 2 if field == "re" else 2e-5, relative=0 if field == "re" else 1e-4)
                       for av, bv in pairs):
                    problems.append(f"{angle}° {metric}")
    return {"parity": not problems, "violations": sorted(problems), "max_abs_difference": errors}


def reduce(directory: Path, shared_process: Path | None = None) -> dict:
    start = perf_counter()
    process_dir = shared_process or directory
    process = json.loads(load_text(process_dir / "process.json"))
    worker_file = directory / "worker.json"
    worker = json.loads(load_text(worker_file)) if worker_file.exists() else None
    native_dirs = list(directory.glob("script_*")) if process["backend"] == "reference" else [directory / "native"]
    native = native_dirs[0] if len(native_dirs) == 1 else directory / "unknown-output"
    log = load_text(process_dir / "process.log")
    if shared_process and worker:
        groups = re.split(r"^FW2_REQUEST \d+\s*$", log, flags=re.M)
        if worker["request_index"] < len(groups):
            log = groups[worker["request_index"]]
    log_path = next(native.glob("script_*.log"), None)
    if not ANGLE.search(log) and log_path:
        log += "\n" + load_text(log_path)
    response = {
        "process": process, "worker": worker, "identity_sha256": input_identity(directory),
        "log_tail": [line for line in log.splitlines() if line.strip()][-15:],
        "triangle_reports": re.findall(r"Counted [\d,]+ elements", log),
        "matrix_builds_observed": len(re.findall(r"Making the influence matrix", log, flags=re.I)),
        "angle_order_solved": [float(angle) for angle in ANGLE.findall(log)],
    }
    try:
        require(len(native_dirs) <= 1, "ambiguous native export directory")
        response["outputs"] = parse_request(directory, native, log)
        if process["returncode"] != 0 and worker is None:
            for state in response["outputs"]["states"].values():
                state["status"] = "process_failed"
        if (directory / "original").exists():
            baseline = parse_request(directory, directory / "original")
            response["vs_original"] = compare(response["outputs"], baseline)
    except (ValueError, OSError) as error:
        response["invalid_output"] = str(error)
    response["reduction_seconds"] = perf_counter() - start
    return response


def timing(records: dict, mode: str, case: str) -> dict:
    trials = [records[key] for key in sorted(records) if key.endswith(f"-{mode}-{case}")]
    if not trials:
        return {}
    times = [trial["process"]["wall_seconds"] for trial in trials]
    warm = times[1:]
    complete = [
        trial["process"]["returncode"] == 0 and "invalid_output" not in trial
        and trial["outputs"]["section_polar_roster_matches"]
        and all(state["status"] == "covered" for state in trial["outputs"]["states"].values())
        for trial in trials
    ]
    return {"cold_seconds": times[0], "warm_seconds": warm,
            "warm_median_seconds": statistics.median(warm) if warm else None,
            "warm_range_seconds": [min(warm), max(warm)] if warm else [],
            "max_rss_kib": max((trial["process"].get("max_rss_kib") or 0) for trial in trials) or None,
            "complete_trials": sum(complete), "requested_trials": len(trials)}


def read_run(run: Path) -> dict:
    raw = {}
    for directory in sorted(run.iterdir()):
        if not (directory / "process.json").exists():
            continue
        if directory.name in ("reused-worker", "reused-import-worker"):
            sequence = ISOLATION if directory.name == "reused-worker" else IMPORT_ISOLATION
            for case in sequence:
                raw[f"{directory.name}-{case}"] = reduce(directory / case, directory)
        else:
            raw[directory.name] = reduce(directory)
    return raw


def assemble(raw: dict) -> dict:
    pairs = {}
    for key, case in raw.items():
        candidate = key.replace("-worker-", "-reference-")
        if key.startswith(("reused-worker-", "reused-import-worker-")):
            candidate = f"fresh-worker-{key.split('worker-', 1)[1]}"
        if candidate != key and candidate in raw and "outputs" in case and "outputs" in raw[candidate]:
            pairs[key] = compare(case["outputs"], raw[candidate]["outputs"])
            pairs[key]["same_inputs"] = case["identity_sha256"] == raw[candidate]["identity_sha256"]
            pairs[key]["parity"] &= pairs[key]["same_inputs"]
            if case["angle_order_solved"] != raw[candidate]["angle_order_solved"]:
                pairs[key]["native_solve_order_matches"] = False
                if not key.endswith("b19-descending"):
                    pairs[key]["violations"].append("native_solve_order")
                    pairs[key]["parity"] = False
            else:
                pairs[key]["native_solve_order_matches"] = True
    report = {"comparisons": pairs, "records": {}, "timings": {}}
    for key, value in raw.items():
        record = report["records"][key] = {field: data for field, data in value.items() if field != "outputs"}
        if "outputs" in value:
            details = value["outputs"]
            record["states"] = {
                angle: {field: data for field, data in state.items() if field != "strips"}
                for angle, state in details["states"].items()
            }
            record["section_polars"] = len(details["section_polar_angles"])
            record["section_points"] = sum(map(len, details["section_polar_angles"].values()))
            for field in ("section_polar_roster_matches", "section_polars_missing",
                          "section_polars_unexpected", "section_points_requested"):
                record[field] = details[field]
            record["angle_order_submitted"] = details["angle_order_submitted"]
            record["angle_order_exported"] = details["angle_order_exported"]
    for case in PRIMARY:
        report["timings"][case] = {mode: timing(raw, mode, case) for mode in ("reference", "worker")}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--raw", type=Path)
    args = parser.parse_args()
    data = read_run(args.run)
    write_json(args.output, assemble(data))
    if args.raw:
        with gzip.open(args.raw, "wt", encoding="utf-8") as stream:
            json.dump(data, stream, allow_nan=False, separators=(",", ":"))
