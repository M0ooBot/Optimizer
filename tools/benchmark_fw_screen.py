"""Repeat public flying-wing screens and compare raw stations with fresh verification."""

import argparse
import asyncio
from datetime import datetime, timedelta
from hashlib import sha256
import json
from math import isclose, isfinite
import os
from pathlib import Path
import re
import sys
from time import perf_counter
from types import SimpleNamespace

if __package__:
    from .benchmark_mvp import flight_workload, read_records
else:
    from benchmark_mvp import flight_workload, read_records


CHECKS = ("static_margin_window", "pitch_trim_throw")
LEVELS = ("low", "expected", "high")


def dump(path, record, *, append=False):
    payload = json.dumps(record, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a" if append else "x", encoding="utf-8") as output:
        output.write(payload)


def compare(left, right, label, differences, *, numerical=False):
    """Compare complete rosters and preserve exact labels, booleans and nulls."""
    if isinstance(left, dict) and isinstance(right, dict):
        if left.keys() != right.keys():
            differences.append(f"{label}: fields differ ({sorted(left.keys() ^ right.keys())})")
        for key in sorted(left.keys() & right.keys()):
            compare(left[key], right[key], f"{label}.{key}", differences, numerical=numerical)
    elif isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)) and len(left) == len(right):
        for index, (a, b) in enumerate(zip(left, right, strict=True)):
            compare(a, b, f"{label}[{index}]", differences, numerical=numerical)
    elif numerical and type(left) in (int, float) and type(right) in (int, float):
        if not (isfinite(left) and isfinite(right) and isclose(left, right, rel_tol=1e-8, abs_tol=1e-12)):
            differences.append(f"{label}: {left!r} vs {right!r}")
    elif type(left) is not type(right) or left != right:
        differences.append(f"{label}: {left!r} vs {right!r}")


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def xyz(value):
    return isinstance(value, (list, tuple)) and len(value) == 3 and all(map(finite, value))


def original_grid(screen, differences, evaluation=None):
    """Rebuild the original grid and all three interpolated tracks from the saved input evidence."""
    from planeopt.mvp_fw_cg import station_grid
    from planeopt.mvp_fw_study import installed_cg_at

    domain = screen.get("installed_domain") or {}
    origin, chord = domain.get("root_le_x_m"), domain.get("root_chord_mm")
    tracks = domain.get("mass_tracks") or {}
    if not finite(origin) or not finite(chord) or chord <= 0 or set(tracks) != set(LEVELS):
        differences.append("Original grid is missing its root chord or the three installed mass tracks")
        return [], ()
    cases = tuple(row["case"] for row in tracks["expected"])
    if len(cases) < 2 or len(set(cases)) != len(cases) or any(
        tuple(row["case"] for row in tracks[level]) != cases for level in LEVELS
    ):
        differences.append("Installed mass tracks have inconsistent ordered workbook cases")
        return [], ()
    safe_tracks = {}
    for level in LEVELS:
        track = tracks[level]
        masses = [point.get("mass_kg") for point in track]
        positions = [point.get("cg_xyz_m") for point in track]
        if (not all(finite(mass) and mass > 0 and mass == masses[0] for mass in masses)
                or not all(map(xyz, positions))
                or any(a[0] >= b[0] for a, b in zip(positions, positions[1:]))):
            differences.append(f"Invalid installed {level} mass track")
            return [], ()
        safe_tracks[level] = tuple(SimpleNamespace(mass_kg=mass, cg_xyz_m=cg)
                                   for mass, cg in zip(masses, positions, strict=True))
    low = max(track[0].cg_xyz_m[0] for track in safe_tracks.values())
    high = min(track[-1].cg_xyz_m[0] for track in safe_tracks.values())
    common_mm = [1000 * (x - origin) for x in (low, high)]
    low, high = max(low, origin), min(high, origin + chord / 1000)
    if low >= high:
        differences.append("Original grid has no positive-width installed overlap")
        return [], ()
    overlap_mm = [1000 * (x - origin) for x in (low, high)]
    compare(common_mm, domain.get("common_pack_mm"), "common installed pack range", differences, numerical=True)
    compare(overlap_mm, domain.get("installed_overlap_mm"), "installed overlap", differences, numerical=True)
    if evaluation is not None:
        report = evaluation.get("recommended_cg") or {}
        compare(common_mm, report.get("common_pack_domain_mm"), "verification pack range", differences, numerical=True)
        compare([0., chord], report.get("root_chord_domain_mm"), "verification root chord", differences, numerical=True)
        pack = report.get("pack_cg_domain") or {}
        for level, track in safe_tracks.items():
            by_case = {case: 1000 * (point.cg_xyz_m[0] - origin) for case, point in zip(cases, track, strict=True)}
            compare(by_case, pack.get(level, {}).get("pack_case_cg_mm"), f"verification {level} CG track",
                    differences, numerical=True)
        for case, point in zip(cases, safe_tracks["expected"], strict=True):
            mass_case = evaluation.get("mass_cases", {}).get(case, {})
            compare((point.mass_kg, point.cg_xyz_m), (mass_case.get("mass_kg"), mass_case.get("cg_xyz_m")),
                    f"verification {case} expected mass and CG", differences, numerical=True)
    grid = [dict(station_mm=1000 * (x - origin), cg_x_m=x,
                 tracks={level: installed_cg_at(x, track) for level, track in safe_tracks.items()})
            for x in station_grid(low, high)]
    rows = screen.get("grid") or []
    counts = screen.get("grid_counts") or {}
    compare(len(grid), counts.get("planned"), "planned count", differences)
    compare(len(grid), counts.get("completed"), "completed count", differences)
    compare(list(range(len(grid))), [row.get("grid_index") for row in rows], "original grid roster", differences)
    for index, (point, row) in enumerate(zip(grid, rows)):
        mass, cg = point["tracks"]["expected"]
        compare((point["station_mm"], cg, mass, cases),
                (row.get("station_mm"), row.get("cg_xyz_m"), row.get("mass_kg"), row.get("workbook_aliases")),
                f"screen grid[{index}] physical state", differences)
    return grid, cases


def resolved_sample(sample, speed, mass, cg):
    return (isinstance(sample, dict) and sample.get("valid", True) is True
            and all(finite(sample.get(key)) for key in ("deflection_deg", "static_margin"))
            and sample.get("speed_ms") == speed and sample.get("mass_kg") == mass
            and xyz(sample.get("cg_xyz_m")) and tuple(sample["cg_xyz_m"]) == tuple(cg))


def station_reference(capture, grid):
    """Index original stations and retain and check any repeated substantive returns."""
    stations, differences = {}, []
    for station in capture:
        index = station["grid_index"]
        if index is None:
            continue  # Refinement or rounded reporting station.
        if type(index) is not int or not 0 <= index < len(grid):
            differences.append(f"Unexpected captured original grid index {index!r}")
            continue
        compare(grid[index]["cg_x_m"], station.get("cg_x_m"), f"reference[{index}] station x", differences)
        states = stations.setdefault(index, {})
        for observation in station["states"]:
            day, phase, speed, mass, cg, power = observation["key"]
            key = (day, phase, speed, mass, tuple(cg), power)
            previous = states.get(key)
            if previous is None or previous["omission"] is not None:
                states[key] = observation
            elif observation["omission"] is None:
                compare(previous, observation, f"reference[{index}] duplicate {key}", differences, numerical=True)
    return stations, differences


def full_station_outcome(reference, aliases, tracks, days):
    """Classify the full W2/W3/W5 matrix from direct returns, including outside rounded ends."""
    docket = set()
    blocked = unresolved = False
    for (day, phase, speed, mass, cg, power), state in reference.items():
        labels = {(day, phase, power, case, level) for case, level in state["aliases"]}
        if (state["error"] is not None or state["omission"] is not None or not isinstance(state["rows"], dict)
                or not finite(speed) or speed <= 0 or not resolved_sample(state["sample"], speed, mass, cg)
                or not labels or len(labels) != len(state["aliases"]) or labels & docket
                or any(level not in tracks or (mass, cg) != tracks[level] for _, level in state["aliases"])):
            unresolved = True
            continue
        roster = (*CHECKS, "helix_angle") if phase == "launch" else CHECKS
        for name in roster:
            row = state["rows"].get(name, {})
            margin = row.get("margin")
            if row.get("evidence_resolved") is not True or not finite(margin):
                unresolved = True
            elif row.get("status") in {"fail", "open"} and margin < 0:
                # Every row must pass its robust band in the full CG scan.
                blocked = True
            elif row.get("status") != "pass" or margin < 0:
                unresolved = True
        docket.update(labels)
    prescribed = {(day, phase, power, case, level) for day in days for power in ("off", "on")
                  for phase, cases in (("launch", aliases[:1]), ("cruise", aliases), ("fast", aliases[-1:]))
                  for case in cases for level in LEVELS}
    if unresolved or not prescribed or docket != prescribed:
        return "unresolved"
    return "blocked" if blocked else "pass"


def station_parity(screen, evaluation, capture):
    """Require authenticated identities, then compare only the shared power-off stations."""
    differences = []
    geometry_differences = []
    grid, track_cases = original_grid(screen, geometry_differences, evaluation)
    reference, repeated_state_differences = station_reference(capture, grid)
    compare(list(range(len(grid))), sorted(reference), "captured original grid roster", geometry_differences)
    compare(screen.get("input_hashes"), evaluation.get("input_hashes"), "input_hashes", differences)
    if not screen.get("input_hashes") or not evaluation.get("input_hashes"):
        differences.append("input_hashes: binding missing")
    for name in ("model_sha256", "solver_versions", "model_settings", "avl_executable_sha256", "avl_execution"):
        a, b = (record.get("provenance", {}).get(name) for record in (screen, evaluation))
        if not a or not b:
            differences.append(f"provenance.{name}: binding missing")
        compare(a, b, f"provenance.{name}", differences)
    avl = evaluation.get("provenance", {}).get("avl_executable_sha256", "")
    if not isinstance(avl, str) or re.fullmatch(r"[0-9a-f]{64}", avl) is None:
        differences.append("provenance.avl_executable_sha256: unidentified binary")
    guard = screen["stall_guard"]
    days = ("warm", "cold")
    atmospheres = evaluation.get("comparison_conditions", {}).get("atmospheres", {})
    if atmospheres:
        warm = max(atmospheres.values(), key=lambda atmosphere: atmosphere["temperature_k"])
        compare(guard["atmosphere"], warm, "warm atmosphere", differences)
    else:
        differences.append("warm atmosphere: verification binding missing")
    guard_valid = guard["state"] == "valid"
    if guard_valid:
        verified_speed = (evaluation.get("primary_measure") or {}).get("expected")
        # Guarded parity requires the actual evaluated warm expected W7 estimate.
        compare(guard["stall_speed_ms"], verified_speed, "warm expected W7", differences, numerical=True)
        if (not finite(guard.get("cruise_speed_ms")) or not finite(guard.get("stall_speed_ms"))
                or not 0 < guard["stall_speed_ms"] < guard["cruise_speed_ms"]):
            differences.append("Guarded parity requires a finite positive stall speed below the tested cruise speed")
    bindings_match = not differences
    rows, false_discards, extras = [], [], []
    for index, row in enumerate(screen["grid"]):
        current = row["grid_index"]
        detail = dict(grid_index=current, station_mm=row["station_mm"], screen_outcome=row["raw_outcome"],
                      full_outcome="unresolved", parity="unverified", differences=[])
        rows.append(detail)
        compare(index, current, "grid index", detail["differences"])
        if not bindings_match:
            detail["reason"] = "Different or missing input and solver bindings"
            continue
        states = reference.get(current, {})
        aliases = tuple(row["workbook_aliases"])
        if 0 <= index < len(grid):
            detail["full_outcome"] = full_station_outcome(states, track_cases, grid[index]["tracks"], days)
        key = (row["day"], row["phase"], row["speed_ms"], row["mass_kg"], tuple(row["cg_xyz_m"]), row["power"])
        observed = states.get(key)
        if observed is None or observed["omission"] is not None or row["work"] != "completed":
            detail["reason"] = "Shared state absent, omitted or unfinished"
            detail["reference_omission"] = observed["omission"] if observed else None
            detail["screen_omission"] = row["omission"]
        else:
            right = {name: value for name, value in (observed["rows"] or {}).items() if name in CHECKS}
            compare([(case, row["mass_level"]) for case in aliases], observed["aliases"], "aliases",
                    detail["differences"])
            compare(row["error"], observed["error"], "error", detail["differences"])
            compare(row["omission"], observed["omission"], "omission", detail["differences"])
            compare(row["sample"], observed["sample"], "sample", detail["differences"], numerical=True)
            compare(row["raw_checks"], right, "checks", detail["differences"], numerical=True)
            if detail["differences"]:
                detail["parity"] = "mismatch"
            elif row["admissible"] and guard_valid:
                detail["parity"] = "guarded"
            else:
                detail["parity"] = "diagnostic"
        if guard_valid and row["admissible"]:
            if row["raw_outcome"] == "blocked" and detail["full_outcome"] == "pass":
                false_discards.append(current)
            if row["raw_outcome"] == "survivor" and detail["full_outcome"] == "blocked":
                extras.append(current)
    proposed = screen.get("proposed_station")
    top = None
    if proposed:
        selected = proposed.get("grid_index")
        if type(selected) is int and 0 <= selected < len(rows) and rows[selected]["screen_outcome"] == "survivor":
            station = screen["grid"][selected]
            for name in ("grid_index", "station_mm", "cg_xyz_m", "mass_kg"):
                compare(station.get(name), proposed.get(name), f"proposed station {name}", geometry_differences)
            top = rows[selected]["full_outcome"]
        else:
            geometry_differences.append("Proposed station lacks a matching original screen survivor")
    return dict(
        bindings_match=bindings_match, parity_differences=differences + geometry_differences + repeated_state_differences,
        stations=rows,
        guarded_matches=sum(row["parity"] == "guarded" for row in rows),
        reference_unresolved=[row["grid_index"] for row in rows if row["full_outcome"] == "unresolved"],
        screen_unresolved=[row["grid_index"] for row in rows if row["screen_outcome"] == "unresolved"],
        full_pass=[row["grid_index"] for row in rows if row["full_outcome"] == "pass"],
        false_discards=false_discards, extra_verification_candidates=extras, top_choice_full_outcome=top,
        stall_guard_state=guard["state"],
    )


def input_snapshot_run(args, prefix):
    from planeopt import fingerprint
    from planeopt.mvp_evaluate import _prepare_flying_wing_screen, evaluate
    from planeopt.mvp_fw_screen import run_cg_screen
    from planeopt.mvp_fw_study import capture_cg_station_states
    from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime
    from planeopt.mvp_server import child, input_snapshot, save_run, snapshot_inputs

    settings = (ComputeSettings("custom", args.cpu_limit, False) if args.cpu_limit is not None
                else ComputeSettings())
    design = child(args.designs_root, args.design)
    screen = read_screen(args.public_screen) if args.public_screen else None
    runtime = EvaluationRuntime(settings)
    started = perf_counter()
    fingerprint.require_unchanged_package()
    with runtime.scope(), input_snapshot() as snapshot:
        local, catalog = snapshot_inputs(design, args.revision, args.catalog, snapshot)
        with capture_cg_station_states(complete_grid=True) as raw_stations:
            evaluation = evaluate(local, args.revision, None, None, catalog, pitch_cross_check="auto")
        fingerprint.require_unchanged_package()
        evaluation = save_run(design, evaluation, "evaluation", inputs=snapshot)
    elapsed = perf_counter() - started
    evaluation.update(trial=1, wall_seconds=elapsed, coverage=flight_workload(evaluation),
                      cache_state="Fresh full evaluation with complete raw CG station capture")
    dump(prefix("verification.jsonl"), evaluation)
    dump(prefix("stations.json"), raw_stations)
    print(f"Verification {args.design}: {elapsed:.2f} s ({evaluation['run_id']})", flush=True)

    if screen is None:
        runtime = EvaluationRuntime(settings, screening=True)
        started = perf_counter()
        with runtime.scope(), input_snapshot() as snapshot:
            local, catalog = snapshot_inputs(design, args.revision, args.catalog, snapshot)
            prepared = _prepare_flying_wing_screen(local, args.revision, catalog, allow_full_fixture=True)
            screen = run_cg_screen(prepared, check_stall=True)
        fingerprint.require_unchanged_package()
        screen.update(input_hashes=prepared.input_hashes, provenance=prepared.provenance, runtime=runtime.report(),
                      wall_seconds=perf_counter() - started, benchmark_path="shared numerical core")
    return screen, evaluation, raw_stations


def read_screen(path):
    record = read_records(path)[-1]
    screen = record.get("record", record)
    if not screen or "grid" not in screen or "stall_guard" not in screen:
        raise ValueError(f"{path}: expected a saved CG screen")
    return screen


def report_parity(screen, evaluation, raw_stations, output, expected):
    report = station_parity(screen, evaluation, raw_stations)
    dump(output, report)
    print(json.dumps({key: value for key, value in report.items() if key != "stations"}), flush=True)
    return int((expected == "candidate" and
                (not report["full_pass"] or report["top_choice_full_outcome"] not in {"pass", "blocked"}))
               or not screen["grid"] or bool(report["reference_unresolved"] or report["false_discards"]
                                             or report["parity_differences"])
               or report["guarded_matches"] != len(screen["grid"]) or screen["status"] != expected)


def control(args):
    def prefix(suffix):
        return args.output.with_name(f"{args.output.name}-{suffix}")

    paths = [prefix(name) for name in ("verification.jsonl", "stations.json", "screen.json", "parity.json")]
    if any(path.exists() for path in paths):
        raise ValueError("Use a fresh output prefix to preserve earlier trials")
    screen, evaluation, raw_stations = input_snapshot_run(args, prefix)
    dump(prefix("screen.json"), screen)
    return report_parity(screen, evaluation, raw_stations, prefix("parity.json"), args.expect)


def direct_failure(row, check):
    """Confirm a resolved W2 or W3 failure is consistent with its direct sample and band."""
    evidence = row["raw_checks"].get(check, {})
    if (evidence.get("status") != "fail" or evidence.get("provisional_status") != "fail"
            or evidence.get("evidence_resolved") is not True):
        return False
    margins = tuple(evidence.get(key) for key in ("expected_margin", "worst_margin", "best_margin"))
    if not all(finite(margin) and margin < 0 for margin in (*margins, evidence.get("margin"))):
        return False
    nominal_key, range_key, band_key = (("static_margin", "required_range", "model_band") if check == CHECKS[0]
                                        else ("deflection_deg", "required_range_deg", "model_band_deg"))
    nominal, interval, band = (evidence.get(key) for key in (nominal_key, range_key, band_key))
    if (not finite(nominal) or nominal != row["sample"].get(nominal_key) or not finite(band) or band < 0
            or not isinstance(interval, (list, tuple)) or len(interval) != 2 or not all(map(finite, interval))
            or interval[0] > interval[1]):
        return False
    expected = min(nominal - interval[0], interval[1] - nominal)
    calculated = (expected, expected - band, expected + band, expected - band)
    return all(isclose(a, b, abs_tol=1e-12, rel_tol=1e-8)
               for a, b in zip((*margins, evidence["margin"]), calculated, strict=True))


def b06_guard_failures(record, checked, errors):
    guard, scope, provenance = (record.get(key) or {} for key in ("stall_guard", "tested_scope", "provenance"))
    compare(("warm", "expected", "cruise", "off"),
            tuple(scope.get(key) for key in ("day", "mass_level", "phase", "power")), "B06 tested scope", errors)
    compare(("warm", "expected", "cg.stall.warm.expected"),
            tuple(guard.get(key) for key in ("day", "mass_level", "source_task")), "B06 stall guard scope", errors)
    compare(scope.get("atmosphere"), guard.get("atmosphere"), "B06 stall guard atmosphere", errors)
    if not guard.get("atmosphere"):
        errors.append("Missing B06 stall atmosphere")
    for key in ("model_sha256", "avl_executable_sha256", "solver_versions"):
        if not guard.get(key):
            errors.append(f"Missing stall guard solver binding {key}")
        compare(provenance.get(key), guard.get(key), f"stall guard {key}", errors)
    compare(provenance.get("model_settings", {}).get("stall"), guard.get("model_settings"), "stall model settings", errors)
    compare(record.get("input_hashes"), guard.get("input_hashes"), "stall guard input hashes", errors)
    if not guard.get("input_hashes") or not guard.get("model_settings"):
        errors.append("Missing stall guard inputs or model settings")
    compare(scope.get("speed_ms"), guard.get("cruise_speed_ms"), "stall guard cruise speed", errors)
    cruise, stall = (guard.get(key) for key in ("cruise_speed_ms", "stall_speed_ms"))
    if not finite(cruise) or cruise <= 0:
        errors.append("Missing finite positive B06 cruise speed")
    if checked:
        if (guard.get("state") != "valid" or guard.get("reason_code") != "cruise_above_stall"
                or not finite(stall) or not finite(cruise) or not 0 < stall < cruise):
            errors.append("B06 guarded screen requires a finite positive stall speed below cruise")
    elif guard.get("state") != "unchecked" or guard.get("reason_code") != "stall_not_requested" or stall is not None:
        errors.append("B06 cold screen must keep the stall guard unchecked and without a stall speed")


def b06_failures(record, checked, expected_avl=None):
    """Check the pinned case's verdict and solver roster while recording any retries."""
    errors = []
    counts, grid, runtime = (record[key] for key in ("grid_counts", "grid", "runtime"))
    stages = runtime["stages"]
    original, _ = original_grid(record, errors)
    if len(original) != 17 or len(grid) != 17 or any(counts.get(key) != 0 for key in ("skipped", "interrupted", "unstarted")):
        errors.append("Expected 17 directly solved original stations")
    guard, scope = record["stall_guard"], record["tested_scope"]
    if any(row["work"] != "completed" or row["error"] is not None or row["omission"] is not None
           or row["raw_outcome"] != "blocked" or row["admissible"] is not checked
           or row.get("guard_reason_code") != guard.get("reason_code")
           or row["mass_kg"] != guard.get("mass_kg")
           or any(row[key] != scope.get(key) for key in ("day", "phase", "power", "speed_ms", "mass_level"))
           or not resolved_sample(row.get("sample"), row["speed_ms"], row["mass_kg"], row["cg_xyz_m"])
           or not all(direct_failure(row, check) for check in CHECKS) for row in grid):
        errors.append("Every B06 station must have two resolved direct failures")
    b06_guard_failures(record, checked, errors)
    if (record["status"] != ("grid_blocked" if checked else "inconclusive")
            or record.get("proposed_station_mm") is not None or record.get("proposed_station") is not None):
        errors.append("Unexpected status or proposal")
    conditional = record.get("conditional") or {}
    if checked:
        if len(record["blockers"]) != 34 or counts["blocked"] != 17 or conditional:
            errors.append("Expected 17 actionable blocked stations and their 34 direct checks")
    elif (conditional.get("blocked") != list(range(17)) or conditional.get("conditional_station_mm") is not None
          or conditional.get("ranking") or record["blockers"] or counts["blocked"]):
        errors.append("Expected exactly 17 conditional blocked stations")
    failures = record["blockers"] if checked else conditional.get("failures", [])
    compare([(row["grid_index"], check) for row in grid for check in CHECKS],
            [(item.get("grid_index"), item.get("check")) for item in failures], "reported B06 failure roster", errors)
    for row, check, failure in zip((row for row in grid for _ in CHECKS), CHECKS * len(grid), failures):
        raw = row["raw_checks"].get(check, {})
        compare(raw, {key: failure.get(key) for key in raw}, f"reported B06 failure[{row['grid_index']}] {check}", errors)
    if sum(row["calls"] for row in stages if row["stage"] == "avl_trim") != 17:
        errors.append("Expected one native trim task per grid station")
    if any(row["calls"] for row in stages if row["stage"] in {"powered_trim", "launch_roll_setting", "launch_roll_probe"}):
        errors.append("Standalone screen unexpectedly ran powered trim or roll")
    stall = [(row["labels"].get("day"), row["labels"].get("variation"))
             for row in stages if row["stage"] == "first_section_stall" for _ in range(row["calls"])]
    if stall != ([("warm", "expected")] if checked else []):
        errors.append("Expected exactly one fresh warm expected stall task in guarded mode only")
    provenance = record["provenance"]
    if provenance["solver_versions"].get("avl") != "3.52":
        errors.append("B06 acceptance requires stock AVL 3.52")
    avl = provenance["avl_executable_sha256"]
    if re.fullmatch(r"[0-9a-f]{64}", avl) is None or expected_avl is not None and avl != expected_avl:
        errors.append(f"Unexpected AVL executable SHA-256 {avl}")
    return errors


def b06_repeated_evidence(record):
    provenance = {key: record["provenance"][key] for key in (
        "model_sha256", "solver_versions", "model_settings", "avl_executable_sha256", "avl_execution",
    )}
    keys = ("grid_index", "station_mm", "cg_xyz_m", "mass_kg", "mass_level", "day", "phase", "speed_ms", "power",
            "workbook_aliases")
    binding = dict(input_hashes=record["input_hashes"], snapshot_hashes=record["snapshot_hashes"],
                   provenance=provenance, grid=[{key: row[key] for key in keys} for row in record["grid"]])
    evidence = [(row["sample"], row["raw_checks"]) for row in record["grid"]]
    return binding, evidence


def b06_audit(trials, expected_avl, repeats=3):
    """Recheck the raw records and publishing order independently of the live driver's labels."""
    expected = [(checked, trial) for checked in (False, True) for trial in range(1, repeats + 1)]
    actual = [(trial.get("request", {}).get("check_stall"), trial.get("trial")) for trial in trials]
    errors, audited, seen_ids, seen_guards = [], [], set(), set()
    compare(expected, actual, "ordered cold and guarded trial roster", errors)
    previous_binding = previous_evidence = previous_publication = previous_guarded_speed = None
    for trial in trials:
        issues = []
        request, reply, record = (trial.get(key) or {} for key in ("request", "reply", "record"))
        checked = request.get("check_stall")
        elapsed = trial.get("wall_seconds")
        if trial.get("tool") != "screen_candidate_cg" or not record:
            errors.append("Expected a public CG screen trial with a saved record")
            continue
        run_id = record.get("run_id")
        if (not isinstance(run_id, str) or re.fullmatch(r"cg_screen-[0-9a-f]{32}", run_id) is None
                or run_id in seen_ids or run_id != reply.get("run_id")):
            issues.append("Missing, duplicate or inconsistent publication ID")
        seen_ids.add(run_id)
        guard = record["stall_guard"]
        binding_id = guard.get("request_binding")
        if not binding_id or binding_id in seen_guards or guard.get("source_run_id") != run_id:
            issues.append("Missing or reused request-local stall binding")
        seen_guards.add(binding_id)
        publication = datetime.fromisoformat(record["created_at"])
        if previous_publication is not None and publication <= previous_publication:
            issues.append("Publication timestamps are not increasing")
        previous_publication = publication
        for reported in (reply, record):
            compare(("cg_screen", "flying-wing-1", "b06"),
                    tuple(reported.get(key) for key in ("kind", "design_folder", "revision")), "B06 identity", issues)
        compare(("flying-wing-1", "b06"),
                tuple(request.get(key) for key in ("design_folder", "candidate_revision")), "B06 request", issues)
        compare(checked, record.get("requested", {}).get("check_stall"), "stall request", issues)
        compare(record["status"], reply.get("status"), "reply status", issues)
        reply_guard = reply.get("stall_guard") or {}
        for key in ("state", "reason_code", "source_run_id", "stall_speed_ms", "cruise_speed_ms"):
            compare(guard.get(key), reply_guard.get(key), f"reply stall guard {key}", issues)
        if checked:
            speed = guard.get("stall_speed_ms")
            if previous_guarded_speed is not None:
                compare(previous_guarded_speed, speed, "repeat guarded stall speed", issues, numerical=True)
            previous_guarded_speed = speed
        if request.get("time_limit_s") is not None or type(elapsed) not in (int, float) or not isfinite(elapsed) or elapsed <= 0:
            issues.append("Incomplete B06 timing evidence")
        issues.extend(b06_failures(record, checked, expected_avl))
        binding, evidence = b06_repeated_evidence(record)
        if not binding["input_hashes"] or not binding["snapshot_hashes"]:
            issues.append("Missing authenticated B06 inputs")
        if previous_binding is not None:
            compare(previous_binding, binding, "repeat bindings", issues)
            compare(previous_evidence, evidence, "repeat direct evidence", issues, numerical=True)
        previous_binding, previous_evidence = binding, evidence
        calls = record["runtime"]["solver_calls"]
        attempts = calls.get("avl_fresh", 0) + calls.get("avl_session", 0)
        if attempts < 17:
            issues.append("Fewer AVL attempts recorded than completed native trims")
        timing = benchmark_completion("screen_candidate_cg", record, elapsed) if type(elapsed) in (int, float) else {}
        audited.append(dict(run_id=run_id, trial=trial["trial"], check_stall=checked,
                            wall_seconds=elapsed, timing=timing, avl_attempts=attempts,
                            extra_avl_calls=attempts - 17, differences=issues))
    return dict(trials=audited, differences=errors, passed=not errors and all(not row["differences"] for row in audited))


def benchmark_completion(tool, record, elapsed):
    """Use the round trip for a timing pass, and coverage for work completion."""
    if tool not in {"screen_candidate_cg", "screen_design", "investigate"}:
        return {}
    from planeopt.mvp_screen_service import work_complete

    complete = record is not None and work_complete(record)
    return dict(work_complete=complete, round_trip_over_60_seconds=elapsed > 60,
                target_missed=not complete or elapsed > 60)


async def run_public(args):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parameters = StdioServerParameters(command=sys.executable, args=[
        "-m", "planeopt.mvp_server", "--designs-root", str(args.designs_root.resolve()),
        "--catalog", str(args.catalog.resolve()),
    ], env=dict(os.environ))
    arguments = dict(design_folder=args.design, candidate_revision=args.revision)
    if args.cpu_limit is not None:
        arguments["compute"] = dict(mode="custom", cpu_limit=args.cpu_limit, use_accelerators=False)
    if args.time_limit_s is not None:
        arguments["time_limit_s"] = args.time_limit_s
    selections = json.loads(args.investigate.read_bytes()) if args.investigate else None
    seen_ids, previous, previous_guarded_speed = set(), None, None
    failed = False
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(minutes=args.timeout_minutes)) as session:
            await session.initialize()

            async def call(tool, request, trial):
                nonlocal failed, previous, previous_guarded_speed
                started = perf_counter()
                result = await session.call_tool(tool, request)
                elapsed = perf_counter() - started
                if result.isError or result.structuredContent is None:
                    raise RuntimeError(result.content)
                reply = result.structuredContent
                run_id, record = reply.get("run_id"), None
                if tool in {"screen_candidate_cg", "screen_design", "investigate"} and run_id:
                    folder = (args.designs_root / args.design / "runs").resolve()
                    expected = (folder / run_id / "result.json").resolve()
                    path = Path(reply.get("result") or expected).resolve()
                    if path != expected or path.parent.parent != folder or run_id in seen_ids:
                        raise ValueError(f"Unexpected or repeated record returned by {tool}: {path}")
                    record = json.loads(path.read_bytes())
                    if run_id != record.get("run_id"):
                        raise ValueError(f"Run ID disagrees with saved record: {path}")
                    seen_ids.add(run_id)
                issues = []
                if args.suite in {"b06", "positive"} and record is None:
                    issues.append("Expected a saved screen record")
                if args.suite == "b06" and record:
                    issues.extend(b06_failures(record, request["check_stall"], args.expected_avl_sha256))
                    binding, evidence = b06_repeated_evidence(record)
                    if previous is not None:
                        compare(previous[0], binding, "repeat bindings", issues)
                        compare(previous[1], evidence, "repeat direct evidence", issues, numerical=True)
                    previous = binding, evidence
                    if request["check_stall"]:
                        speed = record["stall_guard"].get("stall_speed_ms")
                        if previous_guarded_speed is not None:
                            compare(previous_guarded_speed, speed, "repeat guarded stall speed", issues, numerical=True)
                        previous_guarded_speed = speed
                if args.suite == "positive" and record and (record["status"] != "candidate"
                        or record["stall_guard"]["state"] != "valid" or record["proposed_station"] is None):
                    issues.append("Known passing light control must return a guarded proposal")
                calls = (record or {}).get("runtime", {}).get("solver_calls", {})
                avl_count = calls.get("avl_fresh", 0) + calls.get("avl_session", 0)
                extra_avl_calls = avl_count - 17 if args.suite == "b06" and record else None
                if extra_avl_calls is not None and extra_avl_calls < 0:
                    issues.append("Fewer AVL attempts recorded than completed native trims")
                timing = benchmark_completion(tool, record, elapsed)
                dump(args.output, dict(tool=tool, trial=trial, request=request, wall_seconds=elapsed,
                                       acceptance_errors=issues, reply=reply, record=record,
                                       avl_attempts=avl_count if record else None, extra_avl_calls=extra_avl_calls,
                                       **timing), append=True)
                label = f"{'guarded' if request['check_stall'] else 'cold'} " if "check_stall" in request else ""
                print(f"{tool} {label}trial {trial}: {elapsed:.2f} s ({run_id})", flush=True)
                for issue in issues:
                    print(issue, file=sys.stderr, flush=True)
                failed |= bool(issues)
                return reply

            if args.suite == "development":
                for trial in range(1, args.repeats + 1):
                    parent = await call("screen_design", arguments, trial)
                    if parent.get("run_id"):
                        identity = dict(design_folder=args.design, run_id=parent["run_id"])
                        await call("list_investigations", identity, trial)
                        await call("get_evaluation", identity, trial)
                        if selections:
                            options = {key: arguments[key] for key in ("compute", "time_limit_s") if key in arguments}
                            child = await call("investigate", dict(identity, requests=selections, **options), trial)
                            if child.get("run_id"):
                                await call("get_evaluation", dict(identity, run_id=child["run_id"]), trial)
            else:
                modes = {"b06": (False, True), "cold": (False,), "guarded": (True,), "positive": (True,)}
                for checked in modes[args.suite]:
                    request = dict(arguments, check_stall=checked)
                    for trial in range(1, args.repeats + 1):
                        await call("screen_candidate_cg", request, trial)
    return int(failed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    public = commands.add_parser("mcp", help="Time complete calls over stdio and copy their saved evidence")
    public.add_argument("--suite", choices=("b06", "cold", "guarded", "positive", "development"), required=True)
    public.add_argument("--repeats", type=int, default=3)
    public.add_argument("--timeout-minutes", type=int, default=90)
    public.add_argument("--time-limit-s", type=float)
    public.add_argument("--investigate", type=Path, help="JSON array of advertised development selections")
    public.add_argument("--expected-avl-sha256", help="Require the specified stock AVL build for B06")
    numerical = commands.add_parser("control", help="Evaluate and capture full stations for a positive control")
    numerical.add_argument("--public-screen", type=Path, help="Use an existing public screen on the same bound inputs")
    offline = commands.add_parser("parity", help="Recompute the comparison from saved records")
    offline.add_argument("screen", type=Path)
    offline.add_argument("evaluation", type=Path)
    offline.add_argument("stations", type=Path)
    offline.add_argument("output", type=Path)
    b06_offline = commands.add_parser("audit-b06", help="Recheck saved B06 trials without calling the solver")
    b06_offline.add_argument("trials", type=Path)
    b06_offline.add_argument("output", type=Path)
    b06_offline.add_argument("--expected-avl-sha256", required=True)
    b06_offline.add_argument("--repeats", type=int, default=3)
    for command in (numerical, offline):
        command.add_argument("--expect", choices=("candidate", "grid_blocked"), default="candidate")
    for command in (public, numerical):
        command.add_argument("designs_root", type=Path)
        command.add_argument("catalog", type=Path)
        command.add_argument("design")
        command.add_argument("revision")
        command.add_argument("output", type=Path, help="Fresh JSONL path for MCP or fresh file prefix for control")
        command.add_argument("--cpu-limit", type=int)
    args = parser.parse_args(argv)
    if args.command == "parity":
        return report_parity(read_screen(args.screen), read_records(args.evaluation)[0],
                             json.loads(args.stations.read_bytes()), args.output, args.expect)
    if args.command == "audit-b06":
        if re.fullmatch(r"[0-9a-f]{64}", args.expected_avl_sha256) is None or args.repeats < 1:
            parser.error("B06 audit requires a lowercase SHA-256 and a positive repeat count")
        report = b06_audit(read_records(args.trials), args.expected_avl_sha256, args.repeats)
        report["trials_sha256"] = sha256(args.trials.read_bytes()).hexdigest()
        dump(args.output, report)
        print(json.dumps(report), flush=True)
        return int(not report["passed"])
    if args.cpu_limit is not None and args.cpu_limit < 1:
        parser.error("CPU limit must be positive")
    if args.command == "control":
        return control(args)
    if args.repeats < 1 or args.timeout_minutes < 1:
        parser.error("Repeat count and timeout must be positive")
    if args.time_limit_s is not None and (not isfinite(args.time_limit_s) or args.time_limit_s <= 0):
        parser.error("Time limit must be finite and positive")
    if args.time_limit_s is not None and args.suite in {"b06", "positive"}:
        parser.error("Acceptance suites run to completion without an explicit time limit")
    if args.investigate is not None and args.suite != "development":
        parser.error("Investigation selections require the development suite")
    if args.expected_avl_sha256 is not None and (args.suite != "b06"
            or re.fullmatch(r"[0-9a-f]{64}", args.expected_avl_sha256) is None):
        parser.error("An expected AVL digest must be a lowercase SHA-256 for the B06 suite")
    if args.output.exists():
        parser.error("Use a fresh output path to preserve earlier trials")
    return asyncio.run(run_public(args))


if __name__ == "__main__":
    sys.exit(main())
