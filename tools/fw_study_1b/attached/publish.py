"""Copy raw standalone groups and reduce the reviewable attached-demand tables."""

from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from time import time

from tools.aero29.baseline.freeze import write_json
from tools.aero29.sections.benchmark import write_csv
from planeopt.mvp_fw_checks import GRAVITY

from .events import branch_refusal, speed_brackets
from .run import PIN, name_speed

ATTEMPT_FIELDS = (
    "record_id", "method", "variant", "resolution", "speed_ms", "alpha_deg", "work_stage",
    "panels_per_half", "lift_n", "drag_n", "pitch_nm", "aircraft_cl", "converged",
    "numerical_state_valid", "attached_domain_supported", "attached_reason", "failure_reason",
    "all_strip_peaks_supported", "operating_polar_supported", "missing_table_strips",
    "whole_utilization", "whole_utilization_y_m", "whole_peak_coverage", "outer_40_utilization",
    "outer_40_peak_coverage", "elevon_utilization", "elevon_peak_coverage", "elevon_midpoint_reserve",
)
DEMAND_FIELDS = ATTEMPT_FIELDS + (
    "demand_target", "target_lift_n", "demand_residual_n", "algebraic_demand_matched",
    "demand_supported", "demand_outcome", "branch_refusal_alpha_deg", "branch_refusal_reason",
)


def row_values(row, fields):
    return {key: row.get(key) for key in fields}


def retain(source, destination):
    if source.stat().st_size >= 45_000_000:
        raise ValueError(f"A standalone artifact must be smaller than 45 MB: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file():
        if sha256(source.read_bytes()).digest() != sha256(destination.read_bytes()).digest():
            raise ValueError(f"Refusing to replace a different raw result: {destination}")
    else:
        copyfile(source, destination)


def publish(runs, output):
    groups = {}
    for run in runs:
        for batch in sorted(run.glob("*/*/v-*/batch.json")):
            raw = batch.parent/"states.jsonl.gz"
            if not raw.is_file() or time()-raw.stat().st_mtime < 15:
                continue
            try:
                with gzip.open(raw, "rb") as stream:
                    while stream.read(1_048_576):
                        pass
            except (EOFError, gzip.BadGzipFile):
                continue
            room = json.loads(batch.read_text(encoding="utf-8"))
            event = room["events"]
            key = tuple(event[field] for field in ("method", "variant", "resolution", "speed_ms"))
            method, variant, resolution, speed = key
            if key in groups:
                raise ValueError(f"Overlapping results for {key}")
            if room["states"] and method == "B" and resolution == "secondary":
                if any(state.get("panels_per_half") not in (None, 206) for state in room["states"]):
                    raise ValueError("Only capped AVL secondary groups belong in common evidence")
                if not any(state.get("panels_per_half") == 206 for state in room["states"]):
                    raise ValueError("An AVL secondary group must prove its actual size or be published separately")
            target = output/"states"/method/variant/resolution/name_speed(speed)
            for name in ("batch.json", "states.jsonl.gz", "loading-fit.csv", "avl-native.tar.gz"):
                path = batch.parent/name
                if path.is_file():
                    retain(path, target/name)
            groups[key] = room
    if not groups:
        raise ValueError("No complete attached-demand groups found")
    for method in ("A", "B"):
        events, demands, attempts = [], [], []
        all_brackets = {}
        for (name, variant, resolution, speed), room in sorted(groups.items()):
            if name != method:
                continue
            event = dict(room["events"])
            event.update(scope="common", series_scope=event.get("series_scope", event.get("scope")),
                         configuration=f"{method}-{resolution}", branch="independent",
                         state_file=f"states/{method}/{variant}/{resolution}/{name_speed(speed)}/states.jsonl.gz")
            ordered = [{"case": row} for row in sorted(room["states"], key=lambda row: row["alpha_deg"])]
            if event["candidates"]:
                leading = event["candidates"][0]
                event.update(event_alpha_lo_deg=leading["incidence_lo_deg"],
                             event_alpha_hi_deg=leading["incidence_hi_deg"])
                alpha, reason = branch_refusal(ordered, leading["incidence_lo_deg"])
                event.update(branch_refusal_alpha_deg=alpha, branch_refusal_reason=reason)
                if reason and event["whole_wing_supported"]:
                    event.update(whole_wing_supported=False, event_status="mathematical_bracket_only")
            else:
                alpha, reason = branch_refusal(ordered, float("inf"))
                event.update(branch_refusal_alpha_deg=alpha, branch_refusal_reason=reason)
            events.append(event)
            for demand in room["demands"]:
                row = row_values(demand, DEMAND_FIELDS)
                alpha, reason = branch_refusal(ordered, demand["alpha_deg"])
                row.update(branch_refusal_alpha_deg=alpha, branch_refusal_reason=reason)
                if reason and row["demand_supported"]:
                    row.update(demand_supported=False, demand_outcome="matched_but_attached_support_unresolved")
                demands.append(row)
            attempts.extend(row_values(state, ATTEMPT_FIELDS) for state in room["states"])
        if events:
            write_csv(output/f"{method}-events.csv", events)
            write_csv(output/f"{method}-attempts.csv", attempts)
            write_csv(output/f"{method}-demands.csv", demands)
            weight_n = GRAVITY*PIN["issue_baseline"]["mass_kg"]
            for variant, resolution in {(row["variant"], row["resolution"]) for row in events}:
                selected = [row for row in events if row["variant"] == variant and row["resolution"] == resolution]
                all_brackets[f"{variant}-{resolution}"] = speed_brackets(selected, weight_n)
            write_json(output/f"{method}-speed-brackets.json", all_brackets)


def retain_batch(source, target):
    for name in ("batch.json", "states.jsonl.gz", "loading-fit.csv", "avl-native.tar.gz"):
        path = source/name
        if path.is_file():
            retain(path, target/name)


def publish_retrospectives(rpi, histories, output):
    events, geometry = [], []
    for run in rpi:
        manifest = run/"retrospective.json"
        study = json.loads(manifest.read_text(encoding="utf-8"))
        method = study["method"]
        target = output/"rpi"/method
        retain(manifest, target/"retrospective.json")
        for row in study["results"]:
            specimen, variant = (row[key] for key in ("specimen_id", "geometry_variant"))
            retain_batch(run/specimen/variant, target/specimen/variant)
            events.append(dict(**row, event_eta=row.get("eta_at_first")))
        for specimen in sorted({row["specimen_id"] for row in study["results"]}):
            geometry.extend(rpi_geometry_difference(run, method, specimen))
    if events:
        write_csv(output/"rpi"/"events.csv", events)
        write_csv(output/"rpi"/"geometry-differences.csv", geometry)
        summary = []
        for method in sorted({row["method"] for row in geometry}):
            tested = [row for row in geometry if row["method"] == method]
            paired = [row for row in tested if row["delta_aircraft_cl"] is not None]
            difference = max(paired, key=lambda row: abs(row["delta_aircraft_cl"]), default=dict())
            summary.append(dict(method=method, attempted=len(tested), paired_numerical=len(paired),
                                both_pointwise_attached=sum(row["both_pointwise_attached"] for row in paired),
                                max_abs_cl_delta=abs(difference["delta_aircraft_cl"]) if difference else None,
                                max_shift_specimen=difference.get("specimen_id"),
                                max_shift_alpha_deg=difference.get("alpha_deg")))
        write_csv(output/"rpi"/"geometry-summary.csv", summary)
    for run in histories:
        manifest = run/"retrospective.json"
        study = json.loads(manifest.read_text(encoding="utf-8"))
        target = output/"historical"/study["method"]
        retain(manifest, target/"retrospective.json")
        for row in study["results"]:
            speed = name_speed(row["historical_root_speed_ms"])
            retain_batch(run/speed, target/speed)


def rpi_geometry_difference(run, method, specimen):
    def states(geometry):
        file = run/specimen/geometry/"batch.json"
        rows = json.loads(file.read_text(encoding="utf-8"))["states"]
        return {row["alpha_deg"]: row for row in rows if row["work_stage"] == "fixed-incidence"}

    nominal = states("nominal")
    drawing = states("te_sweep_rounding")
    for angle in range(0, 23, 2):
        before = nominal[angle]
        after = drawing[angle]
        paired = before["numerical_state_valid"] and after["numerical_state_valid"]
        yield dict(method=method, specimen_id=specimen, alpha_deg=angle, speed_ms=before["speed_ms"],
                   nominal_record_id=before["record_id"], rounding_record_id=after["record_id"],
                   nominal_aircraft_cl=before["aircraft_cl"], rounding_aircraft_cl=after["aircraft_cl"],
                   delta_aircraft_cl=after["aircraft_cl"]-before["aircraft_cl"] if paired else None,
                   both_pointwise_attached=(before["attached_domain_supported"] and after["attached_domain_supported"]),
                   physical_event_validation=False)


def publish_timings(benchmarks, output):
    for path in benchmarks:
        timed = json.loads((path/"timing.json").read_text(encoding="utf-8"))
        method = None
        for trial in timed["trials"]:
            raw = json.loads((path/f"sample-{trial['trial']}"/"batch.json").read_text(encoding="utf-8"))
            method = raw["events"]["method"]
            trial.update(
                fixed_incidence_attempts=sum(row["work_stage"] == "fixed-incidence" for row in raw["states"]),
                direct_load_refinements=sum(row["work_stage"] == "load-refine" for row in raw["states"]),
                event_refinements=sum(row["work_stage"] == "event-refine" for row in raw["states"]),
                native_solver_wall_s=sum(call["wall_s"] for call in raw["calls"]),
                retained_calls=raw["calls"],
            )
        if method is None:
            raise ValueError(f"No finished timing samples in {path}")
        timed.update(method=method, cache_scope="First trial creates geometry and common polar table. "
                     "Warm trials reuse these within one worker. Native solvers rerun for every trial.",
                     timing_scope="Candidate workflow only, with concurrent research processes on the same host.")
        write_json(output/f"{method}-timing.json", timed)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, nargs="+", default=[])
    parser.add_argument("--rpi", type=Path, nargs="+", default=[])
    parser.add_argument("--histories", type=Path, nargs="+", default=[])
    parser.add_argument("--benchmarks", type=Path, nargs="+", default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.runs:
        publish(args.runs, args.out)
    publish_retrospectives(args.rpi, args.histories, args.out)
    publish_timings(args.benchmarks, args.out)


if __name__ == "__main__":
    main()
