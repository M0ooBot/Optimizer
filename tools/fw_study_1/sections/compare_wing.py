"""Swap section tables inside the frozen native VSM setup and audit every final stencil."""

from time import perf_counter

STARTED = perf_counter()

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

from .run_polars import (
    GRID, HALF_PANELS, PEAK_WINDOWS, SPEED, WING_INCIDENCES, PeakMemory,
    b19_geometry, np, write_csv, write_json, VsmProbe,
)
from common import json_ready
from polars import A_GRID
from review_metrics import CONFIDENCE_SCREEN

SOURCES = ("NeuralFoil", "XFOIL")
COLUMNS = ("cl", "cd", "cm", "confidence")
ARCHIVE_RE_FLOOR = 35000


def bracket(grid, value):
    """Return the enclosing indices and fraction, preserving exact-node support."""
    right = int(np.searchsorted(grid, value))
    for candidate in (right, right - 1):
        if 0 <= candidate < len(grid) and abs(grid[candidate] - value) <= 1e-9:
            return candidate, candidate, 0.
    if right == 0 or right == len(grid):
        return None
    left = right - 1
    return left, right, float((value - grid[left]) / (grid[right] - grid[left]))


def valid_coefficient(values):
    return np.isfinite(values[:3]).all() and values[1] > 0.


def fill_for_trials(raw):
    """Complete rows for iterative arithmetic, leaving the source array untouched."""
    filled = raw.copy()
    for station in filled:
        populated = []
        for i, row in enumerate(station):
            valid = np.isfinite(row[:, :3]).all(axis=1) & (row[:, 1] > 0.)
            if np.any(valid):
                populated.append(i)
                for j in range(3):
                    row[:, j] = np.interp(GRID, GRID[valid], row[valid, j])
        if not populated:
            raise ValueError("An entire station lacks finite source coefficients")
        for row in set(range(len(station))) - set(populated):
            nearest = min(populated, key=lambda valid: abs(row - valid))
            station[row, :, :3] = station[nearest, :, :3]
    return filled


class PanelTables:
    """The unchanged VSM Reynolds loop queries these experiment-only tables."""

    def __init__(self, conditions, raw):
        self.y = np.array([item["station_m"] for item in conditions])
        self.re_grid = np.array([item["reynolds"] for item in conditions])
        self.log_re = np.log(self.re_grid)
        self.raw = raw
        self.filled = fill_for_trials(raw)
        self.query_clips = 0
        self.used_re = None
        self.rows_with_fills = 0
        self.angle_for_solver = np.rad2deg(A_GRID)

    def index(self, y):
        nearest = np.argmin(np.abs(self.y - abs(y)))
        if abs(abs(y) - self.y[nearest]) > 1e-7:
            raise ValueError(f"Unexpected VSM panel station {y}")
        return nearest

    def per_panel(self, y, re, flapped):
        if self.query_clips == 0 and self.used_re is None:
            self.rows_with_fills = 0
        self.used_re = re.copy()
        table = np.empty((len(y), len(A_GRID), 3))
        for i, (station, reynolds) in enumerate(zip(y, re, strict=True)):
            panel = self.index(station)
            bounds = self.log_re[panel]
            clipped = float(np.clip(np.log(reynolds), bounds[0], bounds[-1]))
            self.query_clips += int(clipped != np.log(reynolds)) * len(A_GRID)
            lo, hi, frac = bracket(bounds, clipped)
            interpolated = (1-frac)*self.filled[panel, lo, :, :3] + frac*self.filled[panel, hi, :, :3]
            self.rows_with_fills += int(not np.isfinite(self.raw[panel, [lo, hi], :, :3]).all())
            for col in range(3):
                table[i, :, col] = np.interp(self.angle_for_solver, GRID, interpolated[:, col])
        return table

    def samples_at_re(self, y, re):
        panel = self.index(y)
        key = bracket(self.log_re[panel], np.log(re)) if re > 0. and np.isfinite(re) else None
        if key is None:
            return None
        lo, hi, frac = key
        return (1-frac)*self.raw[panel, lo] + frac*self.raw[panel, hi]

    def sample(self, y, re, alpha):
        row = self.samples_at_re(y, re)
        angles = bracket(GRID, alpha) if np.isfinite(alpha) else None
        if row is None:
            return {}, "re_outside"
        if angles is None:
            return {}, "alpha_outside"
        lo, hi, frac = angles
        values = (1-frac)*row[lo] + frac*row[hi]
        if not valid_coefficient(values):
            return {}, "missing_section_sample"
        return {key: float(value) for key, value in zip(COLUMNS, values, strict=True)
                if np.isfinite(value)}, "ok"

    def peaks(self, y, re):
        row = self.samples_at_re(y, re)
        return {name: sampled_peak(row, window) for name, window in PEAK_WINDOWS.items()}


def sampled_peak(values, window):
    indices = np.flatnonzero((GRID >= window[0]) & (GRID <= window[1]))
    attempted = len(indices)
    if values is None:
        return dict(peak_valid_count=0, peak_attempted_count=attempted, peak_bracketed=False)
    section = values[indices, 0]
    usable = (np.isfinite(values[indices, :3]).all(axis=1) & (values[indices, 1] > 0.))
    if not np.any(usable):
        return dict(peak_valid_count=0, peak_attempted_count=attempted, peak_bracketed=False)
    i = int(np.argmax(np.where(usable, section, -np.inf)))
    unique = np.count_nonzero(usable & np.isclose(section, section[i], atol=1e-12, rtol=0.)) == 1
    bounded = (unique and 0 < i < len(indices)-1 and usable[i-1:i+2].all()
               and section[i] > max(section[i-1], section[i+1]))
    return dict(peak_cl=float(section[i]), peak_alpha_deg=float(GRID[indices[i]]),
                peak_valid_count=int(usable.sum()), peak_attempted_count=attempted, peak_bracketed=bool(bounded),
                peak_left_deg=float(GRID[indices[i-1]]) if bounded else None,
                peak_right_deg=float(GRID[indices[i+1]]) if bounded else None)


def load_tables(directory):
    run = json.loads((directory / "polar-run.json").read_text(encoding="utf-8"))
    conditions = [row for row in run["cases"] if row["foil"] != "mh45-as-built"]
    shape = (len(conditions), len(conditions[0]["reynolds"]), len(GRID), len(COLUMNS))
    cubes = {source: np.full(shape, np.nan) for source in SOURCES}
    indices = {row["foil"]: i for i, row in enumerate(conditions)}
    with (directory / "polar-points.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["group"] != "b19" or not row["cl"]:
                continue
            angle = float(row["alpha_deg"])
            if angle == 0. and row["branch"] == "negative":
                continue
            i = indices[row["foil"]]
            j = conditions[i]["reynolds"].index(int(row["reynolds"]))
            k = int(np.searchsorted(GRID, angle))
            cubes[row["solver"]][i, j, k] = [float(row[key]) if row.get(key) else np.nan for key in COLUMNS]
    tables = {}
    gaps = {}
    for source, cube in cubes.items():
        try:
            tables[source] = PanelTables(conditions, cube)
        except ValueError as error:
            gaps[source] = str(error)
    return run, tables, gaps


def record_strip(alpha, flow_source, polar_source, flown, tested, strips, force_angle, i):
    y, reynolds, effective, qc_angle = (float(strips[key][i]) for key in
                                      ("y", "re", "alpha_section_deg", "alpha_quarter_chord_deg"))
    used_re = float(flown.used_re[i])
    point, state = tested.sample(y, reynolds, effective)
    table_point, table_state = tested.sample(y, used_re, effective)
    force_point, force_state = tested.sample(y, used_re, force_angle[i])
    _, qc_state = tested.sample(y, used_re, qc_angle)
    neural_conf = None
    if polar_source == "NeuralFoil":
        neural_conf = point.get("confidence")
    base = dict(incidence_deg=float(alpha), flow_source=flow_source, polar_source=polar_source,
                y_m=y, edge_low_m=float(strips["edge_lo"][i]), edge_high_m=float(strips["edge_hi"][i]),
                effective_alpha_deg=effective, quarter_chord_alpha_deg=qc_angle, reynolds=reynolds,
                force_kernel_effective_alpha_deg=float(force_angle[i]),
                solver_table_re=used_re, below_original_re_floor=bool(reynolds < ARCHIVE_RE_FLOOR),
                flow_cl=float(strips["cl_section"][i]), flow_lift_n=float(strips["lift_n"][i]),
                flow_drag_n=float(strips["drag_n"][i]), gamma=float(strips["gamma"][i]),
                chord_eff_m=float(strips["chord_eff_m"][i]), speed_eff_ms=float(strips["speed_eff_ms"][i]),
                final_effective_coverage=state, solver_effective_coverage=table_state,
                force_kernel_effective_coverage=force_state, force_kernel_table_cd=force_point.get("cd"),
                solver_quarter_chord_angle_coverage=qc_state,
                original_confidence_floor_passes=(neural_conf >= CONFIDENCE_SCREEN if neural_conf is not None else None),
                re_corrected_cl=point.get("cl"), re_corrected_cd=point.get("cd"), re_corrected_cm=point.get("cm"),
                confidence=neural_conf, solver_table_cl=table_point.get("cl"))
    for name, peak in tested.peaks(y, reynolds).items():
        maximum = peak.get("peak_cl")
        utilization = point["cl"]/maximum if point and maximum and maximum > 0. else None
        # A separate diagnostic uses the available flown numerator and sampled peak.
        flown_util = base["flow_cl"]/maximum if maximum and maximum > 0. and flow_source == polar_source else None
        base.update({f"{name}_{key}": value for key, value in peak.items()})
        base[f"{name}_utilization"] = utilization
        base[f"{name}_flow_cl_utilization"] = flown_util
    return base


def state_summary(rows):
    nearest = [row for row in rows if row["y_m"] > 0.]
    field = "diagnostic_utilization"
    valid = [row for row in nearest if row[field] is not None]
    usable = [row for row in valid if row["diagnostic_peak_bracketed"]]
    maximum = max(valid, key=lambda row: row[field], default=None)
    bounded_max = max(usable, key=lambda row: row[field], default=None)
    return dict(
        strips=len(rows),
        supported_effective_strips=sum(row["final_effective_coverage"] == "ok" for row in rows),
        within_used_table_strips=sum(row["solver_effective_coverage"] == "ok" for row in rows),
        within_actual_force_kernel_table_strips=sum(row["force_kernel_effective_coverage"] == "ok" for row in rows),
        max_force_alpha_delta_deg=max(abs(row["force_kernel_effective_alpha_deg"]-row["effective_alpha_deg"])
                                      for row in rows),
        within_quarter_angle_table_strips=sum(row["solver_quarter_chord_angle_coverage"] == "ok" for row in rows),
        strips_below_original_re_floor=sum(row["below_original_re_floor"] for row in rows),
        original_confidence_pass_strips=sum(row["original_confidence_floor_passes"] is True for row in rows),
        original_confidence_below_floor_strips=sum(row["original_confidence_floor_passes"] is False for row in rows),
        bracketed_diagnostic_peaks=sum(row["diagnostic_peak_bracketed"] for row in rows),
        complete_diagnostic_windows=sum(row["diagnostic_peak_valid_count"] == row["diagnostic_peak_attempted_count"]
                                        for row in rows),
        bracketed_wide_peaks=sum(row["wide_peak_bracketed"] for row in rows),
        complete_wide_windows=sum(row["wide_peak_valid_count"] == row["wide_peak_attempted_count"] for row in rows),
        sampled_max_utilization=maximum[field] if maximum else None,
        sampled_max_station_mm=1000*maximum["y_m"] if maximum else None,
        sampled_max_station_peak_bracketed=maximum["diagnostic_peak_bracketed"] if maximum else None,
        bracketed_peak_max_utilization=bounded_max[field] if bounded_max else None,
        bracketed_peak_max_station_mm=1000*bounded_max["y_m"] if bounded_max else None,
    )


def paired_summary(neural_rows, xfoil_rows):
    deltas = defaultdict(list)
    for neural, xfoil in zip(neural_rows, xfoil_rows, strict=True):
        for field in ("re_corrected_cl", "re_corrected_cd", "re_corrected_cm", "diagnostic_utilization"):
            if neural[field] is not None and xfoil[field] is not None:
                deltas[field].append(xfoil[field] - neural[field])
    return {field: dict(paired_strips=len(values), xfoil_minus_neuralfoil_bias=float(np.mean(values)),
                        mae=float(np.mean(np.abs(values))), max_abs=float(np.max(np.abs(values))))
            for field, values in deltas.items()}


def crossings(states, source):
    """Keep sampled and bracketed-at-the-winning-strip crossings separate."""
    results = {}
    for name in ("sampled_max_utilization", "bracketed_peak_max_utilization"):
        for before, after in zip(states[:-1], states[1:], strict=True):
            low, high = (state["polar_checks"][source][name] for state in (before, after))
            if low is None or high is None or not low < 1. <= high:
                continue
            if not all(state["status"] == "ok" for state in (before, after)):
                continue
            station = "sampled_max_station_mm" if name.startswith("sampled") else "bracketed_peak_max_station_mm"
            qualified = all(state["final_polar_state_supported"] and
                            state["polar_checks"][source]["supported_effective_strips"] == 2*HALF_PANELS and
                            state["polar_checks"][source]["within_used_table_strips"] == 2*HALF_PANELS and
                            state["polar_checks"][source]["within_actual_force_kernel_table_strips"] == 2*HALF_PANELS and
                            state["polar_checks"][source]["bracketed_diagnostic_peaks"] == 2*HALF_PANELS and
                            state["polar_checks"][source]["complete_diagnostic_windows"] == 2*HALF_PANELS and
                            (source != "NeuralFoil" or
                             state["polar_checks"][source]["original_confidence_pass_strips"] == 2*HALF_PANELS)
                            for state in (before, after))
            results[name] = dict(incidence_bracket_deg=[before["incidence_deg"], after["incidence_deg"]],
                                 stations_mm=[before["polar_checks"][source][station],
                                              after["polar_checks"][source][station]],
                                 lift_endpoints_n=[before["lift_n"], after["lift_n"]],
                                 whole_wing_support=qualified, w7_eligible=False)
            break
    return results


def run(directory, output):
    setup, tables, refused = load_tables(directory)
    geometry = b19_geometry(directory / setup["frozen_bundle"])
    prepared = perf_counter()
    output.mkdir(parents=True, exist_ok=False)
    wing, all_strips, wall = {}, [], {}
    with PeakMemory() as memory:
        for source, table in tables.items():
            start = perf_counter()
            probe = VsmProbe(geometry, table, HALF_PANELS, (0, 0, 0))
            force_inputs = {}
            gamma_loop = probe.solver.gamma_loop

            def capture_force_inputs(*args, **kwargs):
                outcome = gamma_loop(*args, **kwargs)
                force_inputs["effective_deg"] = np.rad2deg(np.ravel(outcome[2]))
                return outcome

            probe.solver.gamma_loop = capture_force_inputs
            wing[source] = []
            for alpha in WING_INCIDENCES:
                table.used_re = None
                solved, strips = probe.solve(float(alpha), SPEED)
                checks, rows = {}, {}
                for model, lookup in tables.items():
                    rows[model] = [record_strip(alpha, source, model, table, lookup, strips, force_inputs["effective_deg"], i)
                                   for i in range(2*HALF_PANELS)]
                    checks[model] = state_summary(rows[model])
                    all_strips.extend(rows[model])
                own = checks[source]
                native_supported = (own["supported_effective_strips"] == own["within_used_table_strips"] ==
                                    own["within_actual_force_kernel_table_strips"] == 2*HALF_PANELS)
                wing[source].append(dict(
                    incidence_deg=float(alpha), **solved, polar_checks=checks,
                    paired_section_difference=paired_summary(rows["NeuralFoil"], rows["XFOIL"])
                    if len(rows) == len(SOURCES) else None,
                    final_polar_state_supported=solved["status"] == "ok" and native_supported,
                    final_neuralfoil_confidence_screen_passes=(
                        own["original_confidence_pass_strips"] == 2*HALF_PANELS if source == "NeuralFoil" else None),
                    final_force_direction_angle_within_table=own["within_quarter_angle_table_strips"] == 2*HALF_PANELS,
                    iteration_panel_re_rows_containing_fills=table.rows_with_fills,
                    physical_validation=False, w7_eligible=False,
                ))
                print(source, alpha, solved["status"], own["supported_effective_strips"], flush=True)
            wall[source] = perf_counter()-start
        write_csv(output / "wing-strips.csv", all_strips)
        crossings_by_flow = {flow: {source: crossings(states, source) for source in tables}
                             for flow, states in wing.items()}
        payload = dict(arms=wing, crossings=crossings_by_flow, refused=refused, speed_ms=SPEED,
                       half_panels=HALF_PANELS, prep_including_imports_s=prepared-STARTED,
                       arm_wall_s=wall, total_s=perf_counter()-STARTED,
                       wing_workers=1, sampled_peak_rss_bytes=memory.peak)
        write_json(output / "wing-results.json", json.loads(json.dumps(payload, default=json_ready)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("polars", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.polars, args.out)


if __name__ == "__main__":
    main()
