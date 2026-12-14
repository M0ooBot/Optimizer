"""Run the bounded Study 1B direct attached-demand matrix."""

from time import perf_counter

STARTED = perf_counter()

import argparse
import gzip
import json
import os
from pathlib import Path
import platform
from statistics import median

THREADS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS",
           "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
for name in THREADS:
    os.environ[name] = "1"

from importlib.metadata import version
import numpy as np
import psutil
from threading import Event, Thread

from tools.aero29.baseline.freeze import MANIFEST, _archive, write_json
from tools.aero29.sections.benchmark import write_csv
from tools.fw_study_1b.geometry.fixtures import asb_plane, load_fixture
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_fw_checks import GRAVITY

from .events import (
    EVENT_WIDTH_DEG, FORCE_TOLERANCE_N, MAX_STATES, branch_refusal, choose_event_states,
    linear_incidence, load_bracket, speed_brackets,
)
from .polars import SectionGrid, assess, prepare_fits
from .solvers import EXPECTED, RESOLUTIONS, Loader, StripRun, check_scale

PIN = json.loads(MANIFEST.read_text(encoding="utf-8"))
ATMOSPHERE = Atmosphere.from_provenance(PIN["issue_baseline"]["atmosphere"])
DATUM = tuple(PIN["cruise_reference"]["forward_grid_power_off"]["cg_xyz_m"])
SPEEDS = (8., 11.5, 10.5, PIN["issue_baseline"]["speed_m_s"], 9., 7.)
CASES = ("base", "sweep_fwd", "sweep_aft", "twist_less", "twist_more", "taper_less", "taper_more",
         "foil_mh45", "foil_s8036")
PRIMARY_ANGLES = (0., 1., 2., 3., 4., 5., 6., 8., 10., 14., 18., 22., 24.)
BENCHMARK_ANGLES = (0., 1., 2., 3., 4., 5., 6.)
LOWER_SWEEP = (0., 4., 6.)
MARGIN_TIE = .03


class PeakMemory:
    """Sample RSS of the Python worker and the active native AVL child."""

    def __enter__(self):
        self.process = psutil.Process()
        self.done = Event()
        self.peak = 0
        self.thread = Thread(target=self.sample, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.done.set()
        self.thread.join()

    def sample(self):
        while not self.done.is_set():
            rss = 0
            for process in (self.process, *self.process.children(recursive=True)):
                try:
                    rss += process.memory_info().rss
                except psutil.NoSuchProcess:
                    pass
            self.peak = max(self.peak, rss)
            self.done.wait(.025)


class Attached:
    def __init__(self, fixture, method, resolution, avl, directory, *, dataset="B19",
                 atmosphere=ATMOSPHERE, reference=DATUM, allow_scaling=False, native_candidate=None,
                 lattice_parameter=None):
        self.fixture = fixture
        self.method = method
        self.resolution = resolution
        self.avl = avl
        self.directory = directory
        self.dataset = dataset
        self.atmosphere = atmosphere
        self.reference = reference
        self.allow_scaling = allow_scaling
        self.native_candidate = native_candidate
        self.lattice_parameter = lattice_parameter or RESOLUTIONS[method][resolution]
        start = perf_counter()
        self.plane = native_candidate.bare_airplane if native_candidate is not None else asb_plane(fixture)
        self.geometry_setup_s = perf_counter()-start
        self.polar_setup_s = 0.
        self.polar_evaluation_s = 0.
        self.fits = None
        self.grids = {}
        self.summary = []
        self.loader = None
        self.avl_between_speeds = {}
        self.full_native_strips = dataset == "B19-historical"

    def solver(self, directory):
        self.loader = Loader(self.method, self.plane, self.atmosphere, self.reference,
                             directory, self.resolution, self.avl, candidate=self.native_candidate,
                             allow_scaling=self.allow_scaling)
        self.loader.parameter = self.lattice_parameter
        if self.allow_scaling:
            self.loader.original_avl = self.avl_between_speeds
        return self.loader

    def get_grids(self, speed, strips):
        before = perf_counter()
        if self.fits is None:
            self.fits = prepare_fits(self.plane.wings[0], strips["y_m"])
        right = strips["y_m"] > 0.
        indexed = np.argsort(strips["y_m"][right])
        if self.method == "A":
            if "interpolated" not in self.grids:
                if self.alpha != 0.:
                    raise ValueError("Use a direct zero-incidence state to center the control table")
                reference_speed = speed if self.dataset == "RPI" else 8.
                reference = strips["re"][right][indexed]*(reference_speed/speed)
                self.grids["interpolated"] = SectionGrid(self.fits, reference, interpolate_re=True)
            grid = self.grids["interpolated"]
        else:
            if speed not in self.grids:
                self.grids[speed] = SectionGrid(self.fits, strips["re_streamwise"][right][indexed],
                                                interpolate_re=False)
            grid = self.grids[speed]
        self.polar_setup_s += perf_counter()-before
        return grid

    def attach(self, run, speed, angle, label, scope):
        fixture = self.fixture
        record_id = f"{self.dataset}-{fixture['case']}-{self.method}-{self.resolution}-{speed:.8f}-{angle:.8f}-{scope}"
        base = dict(record_id=record_id, dataset=self.dataset, method=self.method, variant=fixture["case"],
                    configuration=f"{self.method}-{self.resolution}", geometry_sha256=fixture["geometry_sha256"],
                    resolution=self.resolution, target_resolution_parameter=self.lattice_parameter,
                    branch="independent", initialization="independent", scope="common", series_scope=scope,
                    speed_ms=speed, alpha_deg=angle, work_stage=label,
                    rho_kg_m3=self.atmosphere.rho, s_ref_m2=self.plane.s_ref, b_ref_m=self.plane.b_ref,
                    physical_validation=False, w7_eligible=False)
        if self.dataset == "RPI":
            base.update(specimen_id=fixture["specimen_id"], geometry_variant=fixture["geometry_variant"])
        if self.dataset == "B19-historical":
            base["scope"] = "historical_diagnostic"
        if not isinstance(run, StripRun):
            return dict(case=dict(**base, numerical_state_valid=False, converged=False,
                                  final_domain_supported=False, attached_domain_supported=False,
                                  operating_polar_supported=False, failure_reason=run,
                                  lift_n=None, drag_n=None, pitch_nm=None, aircraft_cl=None), strips=[])
        strips = run.strips
        self.alpha = angle
        grid = self.get_grids(speed, strips)
        start = perf_counter()
        if self.method == "A":
            section_angle = strips["incidence_deg"] + strips["induced_deg"]
            geometric = strips["incidence_deg"]
            reynolds = strips["re"]
            demand = strips["section_cl"]
            angle_basis = "LL geometric plus induced angle"
            convention = "LL projected-speed/chord section demand"
            wake = np.full_like(demand, np.nan)
        else:
            twist_at_rib = np.array([xsec.twist for xsec in self.plane.wings[0].xsecs])
            ribs_y = np.array([xsec.xyz_le[1] for xsec in self.plane.wings[0].xsecs])
            twist = np.interp(abs(strips["y_m"]), ribs_y, twist_at_rib)
            wake = strips["downwash_rad"]
            geometric = angle + twist
            # AVL FS ai is DWWAKE at the Trefftz plane. The more adverse
            # geometric/half-wake angle is a numerical sensitivity only.
            section_angle = geometric + np.rad2deg(np.arctan(abs(wake)*.5))
            reynolds = strips["re_streamwise"]
            demand = strips["cl"]
            angle_basis = "geometric incidence plus absolute half-Trefftz proxy; local angle unavailable"
            convention = "AVL native streamwise cl"
        audited = assess(grid, strips["y_m"], reynolds, section_angle)
        self.polar_evaluation_s += perf_counter()-start
        section_rows = []
        for i, polar in enumerate(audited):
            cl = demand[i]
            peak = polar["cl_peak"]
            margin = cl - peak if peak is not None else None
            use = float(cl/peak) if peak else None
            section = dict(y_lo_m=float(min(strips["left_m"][i], strips["right_m"][i])),
                           y_hi_m=float(max(strips["left_m"][i], strips["right_m"][i])),
                           y_m=float(strips["y_m"][i]), lift_n=float(strips["lift_N"][i]), cl_local=float(cl),
                           cl_convention=convention, reynolds=float(reynolds[i]),
                           cl_margin=float(-margin) if margin is not None else None,
                           demand_margin_cl=float(-margin) if margin is not None else None,
                           utilization=use if polar["operating_polar_supported"] else None,
                           diagnostic_utilization=use, alpha_section_deg=float(section_angle[i]),
                           geometric_incidence_deg=float(geometric[i]),
                           trefftz_wake_projection=float(wake[i]) if np.isfinite(wake[i]) else None,
                           local_chord_m=float(strips["chord_m"][i]), area_m2=float(strips["area_m2"][i]),
                           angle_basis=angle_basis, **polar)
            if self.method == "B":
                section.update(cl_norm_convention_only=float(strips["cl_norm"][i]),
                               re_perp_convention_only=float(strips["re_perp"][i]))
            if self.full_native_strips:
                section["native_strip"] = {name: values[i] for name, values in strips.items()}
            section_rows.append(section)
        all_peaks = all(row["peak_supported"] for row in section_rows)
        all_operating = all(row["operating_polar_supported"] for row in section_rows)
        all_under = all((row["cl_margin"] if row["cl_margin"] is not None else 0.) > 0. for row in section_rows)
        resolved = all_peaks and all_operating and all_under and self.method == "A"
        native = run.summary
        reason = ("AVL nearfield independent section angle unavailable" if self.method == "B" else
                  "peak unresolved at one or more strips" if not all_peaks else
                  "operating angle or confidence fails section check" if not all_operating else
                  "section demand at or above a supported peak" if not all_under else None)
        base.update(
            numerical_state_valid=True, converged=True, final_domain_supported=resolved,
            attached_domain_supported=resolved, operating_polar_supported=all_operating,
            all_strip_peaks_supported=all_peaks, below_all_peak_demands=all_under, failure_reason=None,
            attached_reason=reason, lift_n=native["lift_N"], drag_n=native["drag_N"], pitch_nm=native["pitch_Nm"],
            aircraft_cl=native["CL"], aircraft_cd=native["CD"], aircraft_cm=native["Cm"],
            coefficient_ref_chord_m=self.plane.c_ref, panels_per_half=len(section_rows)//2,
            strip_lift_closure_n=native["closure_N"], max_mirror_lift_difference_n=native["max_mirror_lift_difference_N"],
            normalized_speed_reuse=native.get("normalized_speed_reuse", False),
            numerical_solver_speed_ms=native.get("numerical_solver_speed_ms", speed),
            missing_table_strips=sum(not row["reynolds_table_covered"] for row in section_rows),
        )
        base.update(regions(section_rows, fixture))
        return dict(case=base, strips=section_rows)


def regions(rows, fixture):
    span = fixture["semispan_m"]
    control = fixture.get("control_y_m")
    right = [row for row in rows if row["y_m"] > 0.]
    result = dict()
    for name, group in (("whole", right), ("outer_40", [row for row in right if row["y_m"] >= .6*span]),
                        ("elevon", [row for row in right if control and control[0] <= row["y_m"] <= control[1]])):
        eligible = [row for row in group if row["utilization"] is not None]
        peak = max(eligible, key=lambda row: row["utilization"], default=None)
        result[f"{name}_utilization"] = peak["utilization"] if peak else None
        result[f"{name}_utilization_y_m"] = peak["y_m"] if peak else None
        result[f"{name}_peak_coverage"] = len(eligible)/len(group) if group else None
        if name == "whole":
            result["near_tied_y_m"] = [row["y_m"] for row in eligible
                                       if peak["utilization"]-row["utilization"] <= MARGIN_TIE]
    if control:
        mid = sum(control)/2
        at = int(np.searchsorted([row["y_m"] for row in right], mid))
        if 0 < at < len(right):
            before, after = right[at-1:at+1]
            values = [before["utilization"], after["utilization"]]
            result["elevon_midpoint_reserve"] = (1.-float(np.interp(mid, [before["y_m"], after["y_m"]], values))
                                                 if None not in values else None)
    return result


def demand_state(states, solve, target_n):
    for _ in range(4):
        ordered = sorted(states.values(), key=lambda row: row["case"]["alpha_deg"])
        good = [row for row in ordered if row["case"]["numerical_state_valid"]]
        exact = next((row for row in good if abs(row["case"]["lift_n"]-target_n) <= FORCE_TOLERANCE_N), None)
        if exact:
            return exact, ordered
        bracket = load_bracket(ordered, target_n)
        if not bracket or len(states) >= MAX_STATES:
            break
        next_a = linear_incidence(*bracket, "lift_n", target_n)
        if round(float(next_a), 8) in states:
            break
        solve(next_a, "load-refine")
    ordered = sorted(states.values(), key=lambda row: row["case"]["alpha_deg"])
    good = [row for row in ordered if row["case"]["numerical_state_valid"]]
    nearest = min(good, key=lambda row: abs(row["case"]["lift_n"]-target_n), default=None)
    return nearest, ordered


def run_group(context, speed, angles, directory, *, scope="research", benchmark=False, extend_while_attached=False):
    directory.mkdir(parents=True, exist_ok=False)
    solver = context.solver(directory)
    states = {}

    def add(raw, angle, task):
        key = round(float(angle), 8)
        if key not in states:
            try:
                states[key] = context.attach(raw, speed, key, task, scope)
            except EXPECTED as error:
                status = f"section assessment failed: {type(error).__name__}: {error}"
                state = context.attach(status, speed, key, task, scope)
                if isinstance(raw, StripRun):
                    state["case"]["integrated_solver_result_before_section_error"] = raw.summary
                states[key] = state
        return states[key]

    def solve(angle, task):
        key = round(float(angle), 8)
        if key not in states:
            raw = solver.solve_many(speed, [key])[key]
            return add(raw, key, task)
        return states[key]

    started = perf_counter()
    if context.method == "A":
        for angle in angles:
            row = solve(angle, "fixed-incidence")["case"]
            if angle in (0., 4., 8., 14., 24.):
                print(context.method, context.fixture["case"], context.resolution, speed, angle,
                      row["aircraft_cl"], row["failure_reason"], flush=True)
    else:
        raw = solver.solve_many(speed, list(angles))
        for angle in angles:
            add(raw[angle], angle, "fixed-incidence")
    demand_rows, demand_probes = [], []
    has_weight = context.dataset in ("B19", "B19-historical")
    weight = context.fixture["mass_kg"]*GRAVITY if has_weight else None
    if not has_weight and extend_while_attached:
        raise ValueError("Weight-conditioned extension requires a B19 fixture")
    if extend_while_attached:
        for angle in PRIMARY_ANGLES:
            if angle <= max(angles):
                continue
            examined = list(states.values())
            if any(not row["case"]["attached_domain_supported"] for row in examined):
                break
            if max(row["case"]["lift_n"] for row in examined) >= weight:
                break
            solve(angle, "fixed-incidence-supported-extension")
    qarea = .5*context.atmosphere.rho*speed**2*context.plane.s_ref
    targets = {"weight": weight} if has_weight else {}
    if speed == 8. and context.dataset == "B19":
        targets = {"cl_0.05": .05*qarea, "cl_0.10": .10*qarea, **targets}
    for label, target in targets.items():
        trial, ordered = demand_state(states, solve, target)
        template = trial if trial else ordered[0]
        case = dict(template["case"])
        case.update(record_id=case["record_id"]+"-"+label, demand_target=label, target_lift_n=target)
        residual = case["lift_n"]-target if trial else None
        matched = residual is not None and abs(residual) <= FORCE_TOLERANCE_N
        # Support is connected from the first examined state and must persist.
        failure_alpha, attached_error = branch_refusal(ordered, case["alpha_deg"])
        attached = bool(matched and attached_error is None)
        case.update(demand_residual_n=residual, algebraic_demand_matched=matched, demand_supported=attached,
                    branch_refusal_alpha_deg=failure_alpha, branch_refusal_reason=attached_error,
                    demand_outcome="supported_attached_state" if attached else
                    "matched_but_attached_support_unresolved" if matched else "target_not_directly_matched")
        demand_rows.append(case)
        demand_probes.append(dict(case=case, strips=template["strips"] if matched else []))
    candidates = [] if benchmark else choose_event_states(states, solve)
    ordered = sorted(states.values(), key=lambda row: row["case"]["alpha_deg"])
    event = dict(method=context.method, variant=context.fixture["case"], resolution=context.resolution,
                 configuration=f"{context.method}-{context.resolution}", branch="independent",
                 dataset=context.dataset, speed_ms=speed, incidence_attempted=len(states), whole_wing_supported=False,
                 event_lift_n=None, event_alpha_deg=None, station_m=None, candidates=candidates,
                 event_status="unresolved_peak_or_operating_branch", scope="common", series_scope=scope)
    if candidates:
        first = candidates[0]
        upper = first["incidence_hi_deg"]
        lower = first["incidence_lo_deg"]
        alpha = first["interpolated_incidence_deg"]
        low, high = states[lower]["case"], states[upper]["case"]
        refusal_alpha, refusal_reason = branch_refusal(ordered, lower)
        connected = refusal_reason is None
        crossing_indices = {row["strip"] for row in candidates}
        fulfilled = (connected and hi_supported(states[upper], crossing_indices)
                     and high["lift_n"] > low["lift_n"] and upper-lower <= EVENT_WIDTH_DEG and
                     context.method == "A")
        event.update(event_alpha_deg=alpha, station_m=first["station_m"],
                     event_lift_n=float(np.interp(alpha, [lower, upper], [low["lift_n"], high["lift_n"]])),
                     event_alpha_lo_deg=lower, event_alpha_hi_deg=upper,
                     branch_refusal_alpha_deg=refusal_alpha, branch_refusal_reason=refusal_reason,
                     whole_wing_supported=fulfilled,
                     event_status="supported_attached_demand_bracket" if fulfilled else "mathematical_bracket_only")
    elif all(row["case"]["attached_domain_supported"] for row in ordered):
        event["event_status"] = "no_encounter_within_supported_angles"
    if len(states) >= MAX_STATES:
        event["state_budget_exhausted"] = True
    calls = dict(calls=solver.calls, retries=solver.retries, prepared_states=len(ordered),
                 direct_numerical_states=sum(row["case"]["numerical_state_valid"] for row in ordered),
                 wall_s=perf_counter()-started)
    fits = []
    if 0. in states and 4. in states:
        a, b = states[0.], states[4.]
        if all(row["case"]["numerical_state_valid"] for row in (a, b)):
            cl0, cl4 = [row["case"]["aircraft_cl"] for row in (a, b)]
            if cl4 > cl0:
                for x, y in zip(a["strips"], b["strips"], strict=True):
                    slope = (y["cl_local"]-x["cl_local"])/(cl4-cl0)
                    fits.append(dict(station_m=x["y_m"], aircraft_cl_0=cl0, aircraft_cl_4=cl4,
                                     basic=x["cl_local"]-slope*cl0, additional=slope))
    ro = dict(events=event, demands=demand_rows, states=[row["case"] for row in ordered], **calls)
    write_json(directory / "batch.json", clean(ro))
    if fits:
        write_csv(directory / "loading-fit.csv", fits)
    with gzip.open(directory / "states.jsonl.gz", "wt", encoding="utf-8", compresslevel=4) as stream:
        for row in (*ordered, *demand_probes):
            stream.write(json.dumps(clean(row), separators=(",", ":"))+"\n")
    # Archive whole native decks and outputs together while keeping MATLAB and
    # full-precision FS files separately reproducible inside each batch.
    native = [path.relative_to(directory) for path in directory.glob("native-avl-*/*") if path.is_file()]
    if native:
        _archive(directory, native, directory/"avl-native.tar.gz")
    return ro


def hi_supported(state, crossing_indices):
    case = state["case"]
    return bool(case.get("numerical_state_valid") and case.get("all_strip_peaks_supported")
                and all(strip["operating_polar_supported"] or i in crossing_indices
                        for i, strip in enumerate(state["strips"])))


def check_avl_reuse(context, directory):
    directory.mkdir(parents=True, exist_ok=False)
    loader = context.solver(directory)
    speed1, speed2 = 8., 11.5
    incidence = [0., 4., 14.]
    a, b = loader.solve_many(speed1, incidence), loader.solve_many(speed2, incidence)
    matched = [dict(incidence_deg=angle, **check_scale(a[angle], b[angle]))
               for angle in incidence if all(isinstance(r[angle], StripRun) for r in (a, b))]
    valid = len(matched) == len(incidence) and all(row["verified"] for row in matched)
    write_json(directory/"similarity.json", clean(dict(angles=matched, verified=valid, calls=loader.calls)))
    return valid


def clean(value):
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(item) for item in value]
    if isinstance(value, np.generic):
        return clean(value.item())
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def name_speed(speed):
    return f"v-{speed:.8f}".rstrip("0").rstrip(".")


def benchmark(args):
    fixture = load_fixture(args.fixtures, "base")
    results = []
    with PeakMemory() as memory:
        context = Attached(fixture, args.method, "primary", args.avl, args.out)
        for i in range(args.benchmark_repeats):
            start = perf_counter()
            prep0, polar0 = context.polar_setup_s, context.polar_evaluation_s
            trial = run_group(context, 8., BENCHMARK_ANGLES, args.out / f"sample-{i+1}", scope=f"timed-{i+1}",
                              benchmark=True)
            results.append(dict(trial=i+1, core_wall_s=trial["wall_s"], wall_including_written_records_s=perf_counter()-start,
                                geometry_preparation_s=context.geometry_setup_s if i == 0 else 0.,
                                polar_table_s=context.polar_setup_s-prep0, polar_query_s=context.polar_evaluation_s-polar0,
                                calls=len(trial["calls"]), attempted=trial["prepared_states"],
                                direct_numerical_states=trial["direct_numerical_states"], retries=trial["retries"]))
    warm = [row["core_wall_s"] for row in results[1:]]
    write_json(args.out/"timing.json", clean(dict(trials=results, cold_process_start_and_import_s=args.startup_s,
               warm_median_s=median(warm) if warm else None, warm_range_s=[min(warm), max(warm)] if warm else None,
               sampled_peak_rss_bytes=memory.peak, worker_count=1, threads={key: os.environ[key] for key in THREADS},
               versions=environment())))


def environment():
    return dict(python=platform.python_version(), platform=platform.platform(), packages={
        key: version(key) for key in ("aerosandbox", "neuralfoil", "numpy", "scipy", "psutil")
    })


def matrix(args):
    groups = []
    with PeakMemory() as memory:
        for variant in args.variants:
            fixture = load_fixture(args.fixtures, variant)
            for resolution in args.resolution:
                directory = args.out / variant / resolution
                override = args.avl_secondary_target if args.method == "B" and resolution == "secondary" else None
                context = Attached(fixture, args.method, resolution, args.avl, directory, lattice_parameter=override)
                if args.method == "B" and len(args.speeds) > 1:
                    context.allow_scaling = check_avl_reuse(context, directory/"speed-scale")
                for speed in args.speeds:
                    angles = args.fixed_angles or (PRIMARY_ANGLES if variant == "base" and speed == 8. else LOWER_SWEEP)
                    try:
                        group = run_group(context, speed, angles, directory / name_speed(speed),
                                          extend_while_attached=(not args.fixed_angles and variant == "base" and speed != 8.))
                        groups.append(group)
                        print(args.method, variant, resolution, speed, group["prepared_states"],
                              group["events"]["event_status"], flush=True)
                    except EXPECTED as error:
                        groups.append(dict(events=dict(method=args.method, variant=variant, resolution=resolution,
                                                      speed_ms=speed, event_status=f"failed: {error}"), demands=[], states=[]))
    events = [group["events"] for group in groups]
    attempts = [row for group in groups for row in group["states"]]
    demands = [row for group in groups for row in group["demands"]]
    write_csv(args.out/"events.csv", clean(events))
    write_csv(args.out/"attempts.csv", clean(attempts))
    write_csv(args.out/"demands.csv", clean(demands))
    by_speed = {(case, res): [row for row in events if row["variant"] == case and row["resolution"] == res]
                for case in args.variants for res in args.resolution}
    write_json(args.out/"study.json", clean(dict(
        method=args.method, versions=environment(), sampled_peak_rss_bytes=memory.peak, workers=1,
        startup_and_total_s=perf_counter()-STARTED, threads={key: os.environ[key] for key in THREADS},
        brackets={f"{case}-{res}": speed_brackets(rows, PIN["issue_baseline"]["mass_kg"]*GRAVITY)
                  for (case, res), rows in by_speed.items()}, groups=[{k:v for k,v in row.items() if k not in ("states","demands")}
                                                                     for row in groups])))


def main():
    startup = perf_counter()-STARTED
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--avl", type=Path, default=Path("/home/m0obot/.local/bin/avl"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--method", choices=("A", "B"), required=True)
    parser.add_argument("--variants", choices=CASES, nargs="+", default=CASES)
    parser.add_argument("--resolution", choices=("primary", "secondary"), nargs="+", default=("primary", "secondary"))
    parser.add_argument("--speeds", type=float, nargs="+", default=SPEEDS)
    parser.add_argument("--fixed-angles", type=float, nargs="+", help="Replay a retained fixed-incidence schedule")
    parser.add_argument("--avl-secondary-target", type=int, choices=(123, 192),
                        help="Reproduce the capped or original frozen AVL secondary target")
    parser.add_argument("--benchmark-repeats", type=int, default=0)
    args = parser.parse_args()
    if args.fixed_angles:
        angles = args.fixed_angles
        if (angles[0] != 0. or len(angles) > MAX_STATES or not np.isfinite(angles).all()
                or any(a >= b for a, b in zip(angles[:-1], angles[1:], strict=True))):
            parser.error("Fixed angles must start at zero and increase strictly within the unique-state limit")
    if args.avl_secondary_target is not None and (args.method != "B" or "secondary" not in args.resolution):
        parser.error("The explicit AVL target requires method B and a secondary run")
    args.startup_s = startup
    args.out.mkdir(parents=True, exist_ok=False)
    if args.benchmark_repeats:
        benchmark(args)
    else:
        matrix(args)


if __name__ == "__main__":
    main()
