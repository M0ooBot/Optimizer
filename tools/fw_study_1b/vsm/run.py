"""Method C, using pinned circulation on the controlled geometry and peak table."""

from argparse import ArgumentParser
from dataclasses import asdict
import gzip
from itertools import pairwise
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

# The Study 1 runner exports the pinned environment and sets math thread counts
# before any numerical imports in this process.
from tools.fw_study_1.replay.run import IMPORT_SECONDS, environment, peak_rss_bytes
from tools.fw_study_1.replay.trials import TrialAngleProbe

import numpy as np

from common import wind_vectors
import polars
from review_metrics import section_coverage
import vsm_probe

from ..geometry.fixtures import CASE_IDS, adapter_geometry, load_fixture
from .peak import (
    ALPHA_FINE, NEAR_TIE, earlier_rival_coverage, first_passage, is_continuous,
    strip_passages, supported_peak,
)

SPEEDS = (11.5, 10.5, 9.6494354162, 9., 8., 7.)
N_PANELS = (32, 64)
A_FINE = np.deg2rad(ALPHA_FINE)
EVENT_TOL_DEG = .05
MATCH_TOL_N = .01
MAX_EVENT = 8
MAX_DEMAND = 4
MAX_PRIMARY_ATTEMPTS = 24
FORCE_CLOSURE_N = .001


class DensePolarTable(polars.PolarTable):
    """Use the archived station/Re grid with a finer sampled polar curve.

    The pinned VSM instance interpolates this same table for circulation.
    Sparse/coarse peak search uses every fifth actual NeuralFoil sample.
    """

    def __init__(self, geometry, *, model="large"):
        if model != "large":
            raise ValueError("The controlled comparison requires large NeuralFoil")
        with patch.object(polars, "ALPHA_POLAR", ALPHA_FINE), patch.object(polars, "A_GRID", A_FINE):
            super().__init__(geometry)

    def per_panel(self, y, re, flapped):
        return self.values(y[:, None], re[:, None], A_FINE[None, :], flapped[:, None])


def polar_counters(trace):
    return dict(
        trial_angle_queries=trace["angle_queries"], trial_angle_clips_below=trace["below_lookup"],
        trial_angle_clips_above=trace["above_lookup"], trial_angle_clipped_panels=trace["unique_panels_outside"],
        trial_alpha_min_deg=trace["minimum_alpha_deg"], trial_alpha_max_deg=trace["maximum_alpha_deg"],
        picard_iterations=trace["iterations"], picard_loop_calls=trace["re_loop_solves"],
    )


def region_metrics(strips, fixture):
    positive = sorted((s for s in strips if s["y_m"] > 0.), key=lambda s: s["y_m"])
    outer = fixture.get("outer40_boundary_m", .6 * fixture["semispan_m"])
    control = fixture["control_y_m"]

    def describe(rows):
        valid = [s for s in rows if s["utilization"] is not None]
        winner = max(valid, key=lambda s: s["utilization"], default=None)
        return dict(attempted=len(rows), covered=len(valid),
                    max_utilization=winner["utilization"] if winner else None,
                    y_m=winner["y_m"] if winner else None,
                    post_peak=any(s["angle_margin_deg"] <= 0 for s in valid))

    usable = [s for s in positive if s["utilization"] is not None]
    valid = describe(positive)
    cutoff = valid["max_utilization"]
    near = [s["y_m"] for s in usable if cutoff - s["utilization"] <= NEAR_TIE]
    metrics = dict(whole_span=valid, outer=describe([s for s in positive if s["edge_hi_m"] > outer]),
                   near_tie_stations_m=near)
    if control is not None:
        metrics["elevon"] = describe([s for s in positive if s["edge_hi_m"] > control[0]
                                      and s["edge_lo_m"] < control[1]])
        metrics["elevon_midpoint_reserve"] = None
        target = float(np.mean(control))
        for a, b in pairwise(positive):
            if a["y_m"] <= target <= b["y_m"]:
                if all(s["utilization"] is not None and s["angle_margin_deg"] > 0 for s in (a, b)):
                    metrics["elevon_midpoint_reserve"] = 1. - np.interp(
                        target, [a["y_m"], b["y_m"]], [a["utilization"], b["utilization"]],
                    )
                break
    return metrics


def strips_at_state(probe, table, strips):
    y, re, alpha = (strips[key] for key in ("y", "re", "alpha_section_deg"))
    clips = table.query_clips
    polar = table.values(y, re, np.deg2rad(alpha))
    grids = table.per_panel(y, re, probe.flapped)
    table.query_clips = clips
    coverage, flags = section_coverage(re, alpha, polar[:, 3], table.re_grid)
    rows = []
    for i, (y_m, local_re, effective, confidence) in enumerate(zip(y, re, alpha, polar[:, 3], strict=True)):
        final_lookup_ok = (table.re_grid[0] <= local_re <= table.re_grid[-1]
                           and ALPHA_FINE[0] <= effective <= ALPHA_FINE[-1])
        peak = supported_peak(grids[i, :, 0], grids[i, :, 3], effective, confidence) if final_lookup_ok else None
        supported = bool(peak and peak.supported)
        rows.append(dict(
            strip_id=i, y_m=y_m, edge_lo_m=strips["edge_lo"][i], edge_hi_m=strips["edge_hi"][i],
            y_lo_m=strips["edge_lo"][i], y_hi_m=strips["edge_hi"][i],
            lift_n=strips["lift_n"][i], drag_n=strips["drag_n"][i],
            alpha_section_deg=effective, alpha_quarter_chord_deg=strips["alpha_quarter_chord_deg"][i],
            reynolds=local_re, cl_local=strips["cl_section"][i], cl_at_final_re=polar[i, 0],
            cl_convention="crossflow_speed_and_span_perpendicular_chord",
            cl_peak=peak.cl if supported else None,
            alpha_peak_deg=peak.alpha if supported else None,
            angle_margin_deg=peak.alpha - effective if supported else None,
            operating_confidence=confidence if final_lookup_ok else None,
            peak_confidence=peak.confidence if peak else None,
            peak_supported=supported, peak_reason=peak.reason if peak else "final_lookup_outside",
            utilization=strips["cl_section"][i] / peak.cl if supported else None,
            diagnostic_peak=asdict(peak) if peak else None,
            chord_geo_m=strips["chord_geom_m"][i], chord_effective_m=strips["chord_eff_m"][i],
            speed_effective_ms=strips["speed_eff_ms"][i], x_qc_m=strips["x_qc"][i], z_qc_m=strips["z_qc"][i],
            force_body_n=strips["force_body"][i], gamma_m2_s=strips["gamma"][i],
            **{flag: value[i] for flag, value in flags.items()},
        ))
    return rows, coverage


class Track:
    def __init__(self, fixture, table, speed, panels, *, branch="up", configuration="primary",
                 resolution_label=None, primary_budget=MAX_PRIMARY_ATTEMPTS):
        self.fixture = fixture
        self.table = table
        self.speed = speed
        self.panels = panels
        self.branch = branch
        self.configuration = configuration
        self.resolution = resolution_label or ("primary" if panels == 32 else "secondary")
        self.limit = primary_budget
        self.rows = []
        with patch.multiple(vsm_probe, A_GRID=A_FINE, RHO=fixture["rho_kg_m3"], NU=fixture["nu_m2_s"]):
            self.probe = TrialAngleProbe(adapter_geometry(fixture), table, panels,
                                        tuple(fixture["moment_reference_xyz_m"]))

    def context(self, alpha):
        f = self.fixture
        variant = f.get("geometry_variant", f["case"])
        rpi = f.get("specimen_id")
        return dict(
            method="C", record_id=f"C-{f['case']}-{variant}-{self.configuration}-{self.branch}-"
                                  f"{self.panels}-{self.speed:.10g}-{len(self.rows):02d}",
            variant=variant, specimen_id=rpi, scope="common", configuration=self.configuration,
            geometry_sha256=f["geometry_sha256"], branch=self.branch,
            continuation_direction={"reverse_seed": "down", "fresh": "none"}.get(self.branch, "up"),
            speed_ms=self.speed, alpha_deg=alpha, half_panels=self.panels, panels_per_half=self.panels,
            resolution=self.resolution, s_ref_m2=f["s_ref_m2"], rho_kg_m3=f["rho_kg_m3"],
            validation_scope=f.get("validation_scope", "synthetic_B19_no_physical_validation"),
        )

    def evaluate(self, alpha, previous=None, stage="scheduled"):
        if sum(bool(row["case"]["attempted"]) for row in self.rows) >= self.limit:
            raise RuntimeError("Controlled angle budget exhausted")
        start = perf_counter()
        self.probe.gamma = (np.asarray([s["gamma_m2_s"] for s in previous["strips"]]).copy()
                            if previous is not None and previous["case"]["solver_converged"] else None)
        case = dict(self.context(float(alpha)), attempt_stage=stage, attempted=True,
                    initialization="zero_gamma" if self.probe.gamma is None else "previous_gamma",
                    continuation_parent=previous["case"]["record_id"] if previous is not None else None)
        try:
            with patch.multiple(vsm_probe, A_GRID=A_FINE, RHO=self.fixture["rho_kg_m3"],
                                NU=self.fixture["nu_m2_s"]):
                native, data = self.probe.solve(float(alpha), self.speed)
            strips, coverage = strips_at_state(self.probe, self.table, data)
            converged = native["status"] == "ok"
            numerically_valid = converged and abs(native["closure_n"]) <= FORCE_CLOSURE_N
            operating_supported = (numerically_valid and coverage["final_table_coverage"] == "within"
                                   and coverage["final_confidence_screen"] == "passes")
            supported_strips = sum(s["peak_supported"] for s in strips)
            peaks = supported_strips == len(strips)
            flows = [s["angle_margin_deg"] for s in strips if s["angle_margin_deg"] is not None]
            attached = all(margin > 0. for margin in flows) if operating_supported and peaks else None
            reason = (native["status"] if not converged else "force_closure" if not numerically_valid else
                      "final_lookup_outside" if coverage["final_table_coverage"] != "within" else
                      "final_confidence_below_floor" if coverage["final_confidence_screen"] != "passes" else None)
            case.update(
                lift_n=native["lift_n"], drag_n=native["drag_n"], pitch_nm=native["pitch_nm"], cl=native["cl"],
                force_closure_n=native["closure_n"], gamma_relative_error=native["gamma_relative_error"],
                solver_converged=converged, numerical_state_valid=numerically_valid,
                operating_polar_supported=operating_supported, supported_peak_panel_count=supported_strips,
                peak_screen="passes" if peaks else "unresolved", attached_domain=attached,
                event_eligible=operating_supported and peaks, failure_reason=reason,
                residual_to_weight_n=native["lift_n"] - self.fixture["mass_kg"] * self.fixture["gravity_ms2"]
                if self.fixture.get("mass_kg") is not None else None,
                regional=region_metrics(strips, self.fixture), re_refresh_iterations=native["re_iterations"],
                re_refresh_row_clips=native["polar_queries_clipped"], **coverage,
                **polar_counters(native["native_picard_angle_audit"]),
            )
        except (ArithmeticError, RuntimeError, ValueError) as error:
            strips = []
            case.update(solver_converged=False, numerical_state_valid=False,
                        operating_polar_supported=False, event_eligible=False,
                        failure_reason="solver_exception", detail=repr(error))
        case["wall_seconds"] = perf_counter() - start
        row = dict(case=case, strips=strips)
        self.rows.append(row)
        return row

    def scheduled(self, angles, *, stop_on_operating_break=True):
        path = []
        for alpha in angles:
            previous = path[-1] if path else None
            state = self.evaluate(alpha, previous)
            path.append(state)
            if stop_on_operating_break and not state["case"]["operating_polar_supported"]:
                break
        return path

    def refuse_demand(self, name, reason, target):
        row = dict(case=dict(self.context(None), attempted=False, attempt_stage="demand_status",
                             solver_converged=False, numerical_state_valid=False, demand_target=name,
                             demand_supported=False, demand_residual_n=None, required_lift_n=target,
                             failure_reason=reason), strips=[])
        self.rows.append(row)
        return row

    def demand(self, path, name, target):
        for before, after in pairwise(path):
            a, b = before["case"], after["case"]
            if not (is_continuous(before, after) and a["operating_polar_supported"]
                    and b["operating_polar_supported"]):
                break
            if b["lift_n"] <= a["lift_n"]:
                break
            if a["lift_n"] <= target <= b["lift_n"]:
                original = [a["record_id"], b["record_id"]]
                last = None
                for _ in range(MAX_DEMAND):
                    if sum(bool(r["case"]["attempted"]) for r in self.rows) >= self.limit:
                        return self.refuse_demand(name, "controlled_angle_budget", target)
                    alpha = np.interp(target, [a["lift_n"], b["lift_n"]], [a["alpha_deg"], b["alpha_deg"]])
                    # A target sampled exactly is already a direct state.
                    if abs(alpha - a["alpha_deg"]) < 1e-9 or abs(alpha - b["alpha_deg"]) < 1e-9:
                        existing = before if abs(alpha - a["alpha_deg"]) < 1e-9 else after
                        case = dict(existing["case"], record_id=self.context(float(alpha))["record_id"],
                                    attempt_stage="demand_status", attempted=False, demand_target=name,
                                    demand_supported=True, demand_residual_n=existing["case"]["lift_n"] - target,
                                    required_lift_n=target, demand_initial_bracket=original)
                        result = dict(case=case, strips=existing["strips"])
                        self.rows.append(result)
                        return result
                    last = self.evaluate(alpha, before, stage="demand_refinement")
                    c = last["case"]
                    c.update(demand_target=name, required_lift_n=target, demand_initial_bracket=original,
                             demand_residual_n=c["lift_n"] - target if "lift_n" in c else None,
                             demand_supported=False)
                    if not (c["operating_polar_supported"] and is_continuous(before, last)
                            and is_continuous(last, after) and a["lift_n"] <= c["lift_n"] <= b["lift_n"]):
                        c["failure_reason"] = c.get("failure_reason") or "direct_branch_disagreement"
                        return last
                    if abs(c["demand_residual_n"]) <= MATCH_TOL_N:
                        c["demand_supported"] = True
                        return last
                    if c["lift_n"] < target:
                        before, a = last, c
                    else:
                        after, b = last, c
                if last is not None:
                    last["case"]["failure_reason"] = "demand_refinement_budget"
                    return last
        return self.refuse_demand(name, "no_consecutive_supported_increasing_bracket", target)

    def event(self, path):
        found = first_passage(path)
        common = dict(track=self.context(None), rule="first_positive_to_nonpositive_alpha_peak_minus_alpha_effective")
        if found is None:
            return dict(common, event_supported=False, whole_wing_event_supported=False,
                        reason="no_contiguous_same_strip_passage", scheduled_states=len(path),
                        with_whole_peak_coverage=sum(s["case"]["event_eligible"] for s in path))
        lower, upper, candidates = found
        linked = earlier_rival_coverage(path, upper)
        clicked = [lower["case"]["record_id"], upper["case"]["record_id"]]
        attempt_count = 0
        while upper["case"]["alpha_deg"] - lower["case"]["alpha_deg"] > EVENT_TOL_DEG:
            if (attempt_count >= MAX_EVENT or sum(bool(s["case"]["attempted"]) for s in self.rows) >= self.limit):
                return dict(common, initial_record_ids=clicked, event_supported=False,
                            whole_wing_event_supported=False, reason="event_refinement_budget")
            alpha = (upper["case"]["alpha_deg"] + lower["case"]["alpha_deg"]) / 2.
            midpoint = self.evaluate(alpha, lower, stage="event_refinement")
            attempt_count += 1
            linked = linked and midpoint["case"]["event_eligible"]
            if not (is_continuous(lower, midpoint) and is_continuous(midpoint, upper)):
                return dict(common, initial_record_ids=clicked, event_supported=False,
                            whole_wing_event_supported=False, reason="invalid_or_discontinuous_refinement")
            early = strip_passages(lower["strips"], midpoint["strips"])
            late = strip_passages(midpoint["strips"], upper["strips"])
            if early:
                upper, candidates = midpoint, early
            elif late:
                lower, candidates = midpoint, late
            else:
                return dict(common, initial_record_ids=clicked, event_supported=False,
                            whole_wing_event_supported=False, reason="rival_or_peak_coverage_gap")
        a, b = lower["case"], upper["case"]
        first = candidates[0]
        fraction = first["fractional_position"]
        return dict(
            common, initial_record_ids=clicked, final_record_ids=[a["record_id"], b["record_id"]],
            event_supported=True, whole_wing_event_supported=linked and a["event_eligible"] and b["event_eligible"],
            attribution="whole_wing_model_event" if linked else "local_diagnostic_unresolved_earlier_rivals",
            event_alpha_deg=a["alpha_deg"] + fraction * (b["alpha_deg"] - a["alpha_deg"]),
            event_alpha_bracket_deg=[a["alpha_deg"], b["alpha_deg"]],
            event_eta=first["abs_y_m"] / self.fixture["semispan_m"],
            event_y_m=first["abs_y_m"], event_lift_n=a["lift_n"] + fraction * (b["lift_n"] - a["lift_n"]),
            rival_strips=candidates, refinements=attempt_count,
        )


def json_ready(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Cannot write {type(value).__name__}")


def emit(stream, rows):
    for row in rows:
        stream.write(json.dumps(row, default=json_ready, separators=(",", ":"), allow_nan=False) + "\n")


def write_json(path, payload):
    path.write_text(json.dumps(payload, default=json_ready, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def controlled(fixtures, output, selected):
    output.mkdir(parents=True, exist_ok=True)
    elapsed = perf_counter()
    timings, event_index = {}, []
    for name in selected:
        start = perf_counter()
        fixture = load_fixture(fixtures, name)
        table = DensePolarTable(adapter_geometry(fixture))
        prep = perf_counter() - start
        attempt_count = 0
        with gzip.open(output / f"controlled-{name}.jsonl.gz", "wt", encoding="utf-8", compresslevel=5) as stream:
            for n in N_PANELS:
                connected_to_high_speed = True
                for speed in SPEEDS:
                    track = Track(fixture, table, speed, n)
                    schedule = track.scheduled(range(13))
                    if speed == 8.:
                        q_s = .5 * fixture["rho_kg_m3"] * speed**2 * fixture["s_ref_m2"]
                        for cl in (.05, .10):
                            track.demand(schedule, f"cl_{cl:.2f}", cl * q_s)
                    weight = fixture["mass_kg"] * fixture["gravity_ms2"]
                    track.demand(schedule, "weight", weight)
                    result = track.event(schedule)
                    connected_to_high_speed = connected_to_high_speed and result["whole_wing_event_supported"]
                    result["connected_higher_speed_anchor_established"] = connected_to_high_speed
                    event_index.append(result)
                    # One separate fresh-start check at the first ambiguous
                    # sample. Both tracks retain their own case identifiers.
                    candidate = schedule[-1]["case"]
                    if candidate["failure_reason"] or (result["event_supported"]
                                                         and not result["whole_wing_event_supported"]):
                        fresh = Track(fixture, table, speed, n, branch="fresh", configuration="branch_check")
                        fresh.evaluate(candidate["alpha_deg"], stage="fresh_challenge")
                        emit(stream, fresh.rows)
                        attempt_count += 1
                    emit(stream, track.rows)
                    attempt_count += sum(bool(r["case"]["attempted"]) for r in track.rows)
                    print(f"{name} {n}/half {speed:.5g} m/s: {len(schedule)} scheduled states, "
                          f"{sum(s['case']['operating_polar_supported'] for s in schedule)} within final screen",
                          flush=True)
        timings[name] = dict(geometry_and_table_preparation_seconds=prep, elapsed_seconds=perf_counter() - start,
                             solver_calls=attempt_count)
        write_json(output / "controlled-events.json", dict(events=event_index))
        write_json(output / "controlled-timing.json", dict(cases=timings, environment=environment(),
                   elapsed_seconds=perf_counter() - elapsed, peak_rss_bytes=peak_rss_bytes()))


def benchmark(fixtures, output):
    output.mkdir(parents=True, exist_ok=True)
    trials = []
    for i in range(4):
        start = perf_counter()
        fixture = load_fixture(fixtures, "base")
        table = DensePolarTable(adapter_geometry(fixture))
        prep = perf_counter() - start
        track = Track(fixture, table, 8., 32, configuration="primary_timing")
        schedule = track.scheduled(range(7), stop_on_operating_break=False)
        q_s = .5 * fixture["rho_kg_m3"] * 8.**2 * fixture["s_ref_m2"]
        for cl in (.05, .10):
            track.demand(schedule, f"cl_{cl:.2f}", cl * q_s)
        track.demand(schedule, "weight", fixture["mass_kg"] * fixture["gravity_ms2"])
        attempted = [row for row in track.rows if row["case"]["attempted"]]
        trials.append(dict(trial="cold_process" if i == 0 else f"warm_{i}",
                           seconds=perf_counter() - start + (IMPORT_SECONDS if i == 0 else 0.),
                           preparation_seconds=prep, import_seconds=IMPORT_SECONDS if i == 0 else 0.,
                           solver_calls=len(attempted),
                           demand_refinement_calls=len(attempted) - len(schedule),
                           gamma_failures=sum(not row["case"]["solver_converged"] for row in attempted),
                           polar_screen_failures=sum(not row["case"]["operating_polar_supported"] for row in attempted),
                           picard_iterations=sum(row["case"].get("picard_iterations", 0) for row in attempted),
                           peak_rss_bytes=peak_rss_bytes()))
    warm = [trial["seconds"] for trial in trials[1:]]
    write_json(output / "timing.json", dict(
        trials=trials, warm_median_s=float(np.median(warm)), warm_range_s=[min(warm), max(warm)],
        environment=environment(), note="Fresh process then reuse imports/JIT, rebuild fixture, mesh and polar table. "
        "Includes all seven scheduled states, direct demand refinements and reductions, zeros solver seed on path entry. "
        "Output I/O excluded.",
    ))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("controlled", "timing"))
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--case", nargs="+", choices=CASE_IDS)
    args = parser.parse_args()
    if args.mode == "controlled":
        controlled(args.fixtures, args.output, args.case or CASE_IDS)
    else:
        benchmark(args.fixtures, args.output)
