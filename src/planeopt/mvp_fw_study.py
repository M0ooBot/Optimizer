"""Hand-launch flying-wing study using check-based evaluator dispatch."""

from bisect import bisect_right
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from functools import cache
from math import isfinite, radians, sin

import numpy as np

from . import aero
from .mvp_flight import GRAVITY, ThrustInstallation, _forward_up
from .mvp_fw_avl import FlyingWingAVL, avl_process_memory, avl_session_scope, default_avl_command
from .mvp_runtime import (
    BACKGROUND, active_runtime, map_process_cases, reserved_case_worker, stage, submit_cases,
)
from .mvp_fw_cg import CG_MUSTS, cg_interval, station_grid
from .mvp_fw_checks import (
    finish_wing_stall, full_roll_travel, mixing_travel_check, open_row, pitch_trim_check, prepare_wing_stall,
    roll_authority_check,
    roll_command_limits, roll_setting, roll_settings, span_loading, static_margin_check, wing_stall,
    wing_stall_polar_memory,
)
from .mvp_fw_flight import AVLTrimModel, MESH_CHECK_STRIPS, WING_LL_STRIPS, ll_comparison, ll_elevon_roll

CHECKS = (
    "static_margin_window", "pitch_trim_throw", "throttle_trim_change", "control_mixing_travel",
    "helix_angle", "lateral_directional", "stall_speed", "stall_location", "hand_launch_screen",
    "cruise_endurance", "lateral_modes",
)
_ERRORS = (ValueError, TypeError, RuntimeError, OSError, KeyError, np.linalg.LinAlgError)
_LEVELS = ("low", "expected", "high")
# Each W10 screen and the intent number it is judged against.
_LAUNCH_SCREENS = {"launch_speed": "launch_speed_max", "thrust_to_weight": "thrust_to_weight_min",
                   "climb_rate": "climb_rate_min"}
_CRUISE_CL_MAX_FRACTION = .70
_CLIMB_THRUST_TOL = 1e-3  # Unbalanced thrust left in a throttled climb, as a share of weight.
_WING_TIP_RE_MIN = 90_000
_FIN_MEAN_RE_MIN = 60_000
_CG_STATION_CAPTURE = ContextVar("cg_station_capture", default=None)
# How `evaluate_candidate` can set the lifting-line pitch cross-check.
PITCH_CROSS_CHECK_SETTINGS = ("auto", "on", "off")
_NOT_CHECKED = [
    "Propeller slipstream, disc normal force, transient hand-launch dynamics, and pack cold derating",
    "Fin, centre installation and hinge-gap drag in the stripped-main-wing viscous drag model",
    "W7 predicts first-section stall from main-wing lifting line with the tip-fin blend and fins omitted",
    "W7, P1 and the launch speed use the stall with neutral elevons; the lift change from launch trim is not included",
]


@dataclass
class HandLaunchSetup:
    candidate: object
    inputs: object
    mass: object
    mass_cases: tuple
    power: object
    power_ranges: dict
    power_gap: str | None
    motors: tuple
    quantities: dict
    design_atmosphere: object
    warm_atmosphere: object
    study: dict
    launch_to_stall: float
    avionics_power_w: object
    requirement_ids: dict = field(default_factory=dict)
    # The `pitch_cross_check` decision. Without one a direct study runs the cross-check.
    pitch_cross_check: dict | None = None


@dataclass
class HandLaunchResult:
    checks: dict = field(default_factory=dict)
    library_checks: dict = field(default_factory=dict)
    flights: dict = field(default_factory=dict)
    not_checked: list = field(default_factory=list)
    stall_measure: dict = field(default_factory=dict)
    recommended_cg: dict = field(default_factory=dict)
    tracked: dict = field(default_factory=dict)
    section_lift: dict = field(default_factory=dict)


@dataclass(frozen=True)
class InstalledCG:
    root_le: float
    root_te: float
    pack_low: float
    pack_high: float
    cases: tuple
    tracks: dict
    domain: dict

    def grid(self):
        low, high = max(self.pack_low, self.root_le), min(self.pack_high, self.root_te)
        return station_grid(low, high) if low < high else ()


def installed_cg_at(cg_x, track):
    split = bisect_right([mass.cg_xyz_m[0] for mass in track], cg_x)
    index = max(1, min(split, len(track) - 1))
    forward, aft = track[index - 1:index + 1]
    cg_forward, cg_aft = forward.cg_xyz_m, aft.cg_xyz_m
    fraction = (cg_x - cg_forward[0]) / (cg_aft[0] - cg_forward[0])
    cg = (cg_x, *(a + fraction * (b - a) for a, b in zip(cg_forward[1:], cg_aft[1:], strict=True)))
    return forward.mass_kg, cg


@dataclass
class _StationCapture:
    records: list = field(default_factory=list)
    indices: dict = field(default_factory=dict)
    complete_grid: bool = False


@contextmanager
def capture_cg_station_states(*, complete_grid=False):
    """Collect production station returns before aggregation in an opt-in diagnostic."""
    capture = _StationCapture(complete_grid=complete_grid)
    token = _CG_STATION_CAPTURE.set(capture)
    try:
        yield capture.records
    finally:
        _CG_STATION_CAPTURE.reset(token)


def _capture_batch(assemble, samples):
    if capture_returns := getattr(assemble, "capture_returns", None):
        capture_returns(samples, finished=True)


def has_avl_pitch_authority(candidate):
    """Tip fins leave pitch to full-geometry AVL. Without them W2 and W3 also need the lifting line."""
    return bool(candidate.fw_geometry.fin_rows)


def pitch_cross_check(requested, candidate):
    """Decide whether the lifting line repeats the reported pitch trims, as the run record states it.

    With AVL pitch authority the repeat is a comparison that no check reads, so
    it is optional. Without it the checks need the lifting line and the setting
    cannot turn it off.
    """
    if requested not in PITCH_CROSS_CHECK_SETTINGS:
        raise ValueError(f"pitch_cross_check must be one of {', '.join(map(repr, PITCH_CROSS_CHECK_SETTINGS))}, "
                         f"not {requested!r}")
    if candidate is None:
        effective, reason = "off", "No candidate geometry to trim"
    elif not has_avl_pitch_authority(candidate):
        effective, reason = "on", "Always runs for a wing without tip fins, whose pitch checks need the lifting line"
    elif requested != "auto":
        effective, reason = requested, f"Turned {requested} for this evaluation"
    elif candidate.export_mode == "light":
        effective, reason = "off", "Automatic setting skips it for a light export"
    else:
        effective, reason = "on", "Automatic setting runs it for a full export"
    return dict(requested=requested, effective=effective, reason=reason)


def pitch_cross_check_outcome(flights, effective="on"):
    """Count the resolved pitch trims the lifting line was tried on, and those with a valid comparison.

    A comparison is valid only when every full-wing mesh resolved, as the checks
    that need one require. A valid comparison can still disagree with AVL.
    """
    reports = [sample.get("ll_full") or {} for day in flights.values() for pair in day.get("cases", {}).values()
               for sample in (pair.get("off"), pair.get("on")) if sample and "deflection_deg" in sample]
    attempted = sum("meshes" in report for report in reports)
    valid = sum(report.get("valid") is True for report in reports)
    trims = f"{attempted} pitch trim{'s' * (attempted != 1)}"
    if not attempted:
        status = "not run"
        result = "Not run" if reports or effective == "off" else "Not run: no pitch trim was resolved"
    elif not valid:
        status, result = "unresolved", f"Ran on {trims} without a single valid comparison"
    elif valid < attempted:
        status, result = "partly resolved", f"Ran on {trims}, {valid} with a valid comparison"
    else:
        status, result = "resolved", f"Ran on {trims}, all with a valid comparison"
    return dict(status=status, result=result, resolved_trims=len(reports), attempted_trims=attempted,
                valid_trims=valid)


def _aggregate(rows, missing):
    if not rows:
        return open_row(missing)
    rank = {"fail": 0, "open": 1, "pass": 2}
    limiting = min(rows, key=lambda row: (rank[row["status"]],
                                         float("inf") if row["margin"] is None else row["margin"]))
    return {**limiting, "cases": rows}


def _checked(value, limit, *, floor, units, name, **detail):
    margin = (value - limit) if floor else (limit - value)
    return dict(status="pass" if margin >= 0 else "fail", margin=margin, units=units,
                reason=f"{name} {value:.3g} {units}; {'minimum' if floor else 'maximum'} {limit:g} {units}",
                **detail)


def _held_points(value, path=()):
    """Yield the evidence paths of operating points read outside the propeller table's measured runs.

    Their coefficients are held at the table's top Reynolds number or follow its fit past the runs.
    """
    if isinstance(value, dict):
        table = value.get("propeller_table")
        if isinstance(table, dict) and table.get("status") in ("held", "extrapolated"):
            yield path, table
        for key, item in value.items():
            if key != "propeller_table":
                yield from _held_points(item, (*path, key))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from _held_points(item, (*path, index))


def _held_entry(case, evidence, table):
    return dict(case=case, evidence=evidence, **{key: table[key] for key in (
        "status", "data", "rpm", "re_75", "rpm_beyond_data", "re_beyond_data", "j_beyond_data",
        "table_key")})


def _held_report(rows, powered):
    """List a check's operating points past the propeller data, its own and those behind its powered trims.

    powered maps a row's case to the flight-evidence trim it was judged from.
    """
    report = []
    for row in rows:
        case = row.get("case")
        points = [_held_entry(case, ".".join(map(str, path)), table) for path, table in _held_points(row)]
        if not points and case in powered:
            points.append(_held_entry(case, *powered[case]))
        report.extend(points)
    return report


def _label(row, tag):
    return {**row, "reason": f"{tag}: {row['reason']}", "case": tag}


def _as_verdict(verdict):
    passed, reason, detail = verdict
    return dict(status="open" if passed is None else "pass" if passed else "fail",
                reason=reason, margin=detail.get("margin"), **{k: v for k, v in detail.items() if k != "margin"})


def _physical_travel(candidate, inputs, locked_throw=None):
    geometry = candidate.manifest["elevons"]
    workbook = inputs.control_travel
    travel = {}
    for side in ("elevon_right", "elevon_left"):
        control = workbook.get(side)
        if control is None or control.positive_direction != "trailing_edge_down":
            raise ValueError(f"Workbook signed trailing-edge-down travel is required for {side}")
        cad = geometry[side]["travel_deg"]
        if not np.allclose([control.min_deflection_deg, control.max_deflection_deg],
                           [cad["min"], cad["max"]], rtol=0, atol=1e-8):
            raise ValueError(f"Workbook and candidate travel disagree for {side}")
        if locked_throw is not None and not np.allclose(
                [cad["min"], cad["max"]], [-locked_throw, locked_throw], rtol=0, atol=1e-8):
            raise ValueError(f"Installed travel for {side} disagrees with the locked ±{locked_throw:g}° throw")
        travel[side] = dict(min=control.min_deflection_deg, max=control.max_deflection_deg)
    return travel


def _cruise_power(model, power, sample_off, auxiliary_power_w):
    speed, cg, mass = (sample_off[key] for key in ("speed_ms", "cg_xyz_m", "mass_kg"))
    q_s = .5 * model.atmosphere.rho * speed**2 * float(model.airplane.s_ref)
    unit_force = model.installation.loads(1., cg)[0].sum(axis=0)
    sample = sample_off
    for _ in range(8):
        alpha, pitch = sample["alpha_deg"], sample["deflection_deg"]
        drag = model.drag(speed, cg, alpha, pitch, q_s)
        forward = _forward_up(unit_force, alpha)[0]
        if forward <= 0:
            raise ValueError("Installed thrust does not act forward at the cruise trim")
        thrust = drag / forward
        point = power.operating_point(speed, model.atmosphere, required_thrust_n=thrust,
                                      auxiliary_power_w=auxiliary_power_w)
        if point["violations"]:
            raise ValueError("Cruise power limit: " + ", ".join(point["violations"]))
        forces, _ = model.installation.loads(point["motor_thrusts_n"], cg)
        unit_force = forces.sum(axis=0) / point["thrust_n"]
        if abs(drag - sample["thrust_forward_n"]) <= 1e-4:
            break
        with stage("avl_trim"):
            sample = model.trim(speed, mass, cg, point["motor_thrusts_n"], guess=(alpha, pitch))
    else:
        raise ValueError("Cruise did not balance axial, normal and pitch loads")
    return {**sample, "drag_n": drag, "axial_force_residual_n": sample["thrust_forward_n"] - drag,
            "power": point}


def _throttled_climb(model, mass, speed, motor_thrusts_n, full, path_angle_deg):
    """Trim a held climb angle at the share of full thrust that leaves no excess thrust there."""
    share, climb = 1., full
    weight = mass.mass_kg * GRAVITY
    for _ in range(8):
        share *= 1 - climb["excess_thrust_n"] / climb["thrust_forward_n"]
        climb = model.trim(speed, mass.mass_kg, mass.cg_xyz_m, [share * thrust for thrust in motor_thrusts_n],
                           path_angle_deg=path_angle_deg, guess=(climb["alpha_deg"], climb["deflection_deg"]))
        if abs(climb["excess_thrust_n"]) <= _CLIMB_THRUST_TOL * weight:
            return {**climb, "thrust_share": share}
    raise ValueError("the reduced thrust did not balance drag and weight")


def _duration(power, point):
    watts = point["chemical_power_w"]
    energy = power.reserve_energy_wh
    if not isfinite(watts) or watts <= 0 or not isfinite(energy) or energy <= 0:
        raise ValueError("Finite usable pack energy and positive cruise power are required")
    return 3600 * energy / watts


def _pitch_cases(mass_cases):
    ordered = tuple(sorted(mass_cases, key=lambda name: mass_cases[name].placements["battery"][0]))
    return {"launch": ordered[:1], "cruise": ordered, "fast": ordered[-1:]}


def _stall_estimate(task):
    day, level, bare, mass_kg, atmosphere, interval, section_factor = task
    if mass_kg is None or mass_kg <= 0:
        raise ValueError(f"{level} mass is unavailable for stall")
    with stage("first_section_stall", day=day, variation=level):
        sample = wing_stall(bare, mass_kg, atmosphere, interval, section_factor=section_factor)
    return level, sample


def _stall_result(task):
    try:
        return _stall_estimate(task)
    except _ERRORS as error:
        return task[1], error


def _stall_loading(task):
    day, level, bare, mass_kg, atmosphere, interval, section_factor = task
    try:
        if mass_kg is None or mass_kg <= 0:
            raise ValueError(f"{level} mass is unavailable for stall")
        with stage("first_section_stall_loading", day=day, variation=level):
            return prepare_wing_stall(bare, mass_kg, atmosphere, interval, section_factor=section_factor)
    except _ERRORS as error:
        return error


def _stall_polars(task):
    day, level, prepared = task
    try:
        with stage("first_section_stall", day=day, variation=level):
            return level, finish_wing_stall(prepared)
    except _ERRORS as error:
        return level, error


def _split_stall_batch(tasks, load_memory, polar_memory):
    """Release the dense lifting-line reservation before finishing each job's section polars."""
    loading = submit_cases(_stall_loading, tasks, worker_memory_bytes=load_memory,
                           priority=BACKGROUND, name="stall_loading")
    batches = {}
    failed = {}
    try:
        for index, (day, level, *_) in enumerate(tasks):
            prepared = loading.take(index)
            if isinstance(prepared, Exception):
                failed[index] = level, prepared
            else:
                batches[index] = submit_cases(_stall_polars, [(day, level, prepared)],
                                              worker_memory_bytes=polar_memory, name="stall_polars")
        return [failed[index] if index in failed else batches[index].take(0) for index in range(len(tasks))]
    finally:
        loading.close()
        for batch in batches.values():
            batch.close()


def _ll_strips(same_geometry):
    return (WING_LL_STRIPS, MESH_CHECK_STRIPS) if same_geometry else (WING_LL_STRIPS,)


def _ll_mesh(airplane, atmosphere, installation, sample, *, same_geometry, travel, ruled, strips):
    """Return one mesh's comparison evidence, or the exception the comparison raised."""
    try:
        return ll_comparison(airplane, atmosphere, installation, sample, same_geometry=same_geometry,
                             travel=travel, ruled=ruled, meshes=(strips,))["meshes"][0]
    except Exception as error:
        return error


def _ll_report(airplane, atmosphere, installation, sample, *, same_geometry, travel, avl_authority):
    ruled = same_geometry and avl_authority
    meshes = (_ll_mesh(airplane, atmosphere, installation, sample, same_geometry=same_geometry, travel=travel,
                       ruled=ruled, strips=strips) for strips in _ll_strips(same_geometry))
    return _assemble_ll_report(meshes, sample, same_geometry=same_geometry, avl_authority=avl_authority)


def _assemble_ll_report(meshes, sample, *, same_geometry, avl_authority):
    """Assemble a comparison report from each mesh's `_ll_mesh` result in strip order.

    The first exception in strip order decides the report, as when the meshes
    are solved in order and the comparison raises.
    """
    ruled = same_geometry and avl_authority
    evidence = []
    for mesh in meshes:
        if isinstance(mesh, Exception):
            if not avl_authority or not isinstance(mesh, (*_ERRORS, ArithmeticError)):
                raise mesh
            geometry = "full continuous wing and fins" if same_geometry else "bare main wing only"
            return dict(geometry=geometry, same_geometry=same_geometry, valid=False,
                        meshes=[dict(strips_per_interval=strip, valid=False, reason=str(mesh))
                                for strip in _ll_strips(same_geometry)])
        evidence.append(mesh)
    geometry = "bare main wing only"
    if same_geometry:
        geometry = "full continuous wing and fins" if ruled else "full wing"
    comparison = {"geometry": geometry, "same_geometry": same_geometry, "meshes": evidence,
                  "valid": same_geometry and all(mesh["valid"] for mesh in evidence)}
    if same_geometry:
        for mesh in comparison["meshes"]:
            for key, delta in (("deflection_deg", "deflection_delta_vs_avl_deg"),
                               ("static_margin", "static_margin_delta_vs_avl")):
                ll, avl = mesh.get(key), sample.get(key)
                if ll is not None and avl is not None and isfinite(ll) and isfinite(avl):
                    mesh.setdefault(delta, ll - avl)
    return comparison


def _case_worker_memory(airplane, strips, avl_airplane=None):
    """A case task's reservation: its largest lifting-line mesh, and the AVL session beside it if it uses one."""
    if not active_runtime():
        return 256 * 1024**2
    # Full-throttle trims and roll settings use no lifting-line arrays. Keep
    # the same base allowance for the worker interpreter and solver imports.
    memory = 512 * 1024**2 if strips is None else aero.lifting_line_worker_memory(airplane, strips)
    return memory if avl_airplane is None else memory + avl_process_memory(avl_airplane)


_WORKER_STATE = (
    "avl_pitch_authority", "defer_ll", "full_roll_deg", "full_roll_source", "installation", "power", "power_gap",
    "travel", "travel_gap",
)
_TRACKED_CRUISE = ("I24", "ll_elevon_roll", "pitch_damping")


@dataclass(frozen=True)
class _WorkerCandidate:
    """The candidate geometry a case worker reads."""

    bare_airplane: object


@dataclass(frozen=True)
class _WorkerSetup:
    """The setup fields a trim, screen or diagnostic reads in a spawned case worker."""

    quantities: dict
    avionics_power_w: object
    study: dict
    candidate: _WorkerCandidate | None


def _study_task(worker, task):
    """Run one study method on a case worker's copy of the study.

    The method gets its day's trim model. Rows and tracked evidence it records
    return with its value, and the evaluation adds them in case order.
    """
    study, models = worker
    method, day, args = task
    study.rows = {key: [] for key in CHECKS}
    study.out = HandLaunchResult(tracked={name: {} for name in _TRACKED_CRUISE})
    with avl_session_scope():
        value = getattr(study, method)(day, models[day], *args)
    rows = {key: rows for key, rows in study.rows.items() if rows}
    tracked = {name: entries for name, entries in study.out.tracked.items() if entries}
    return value, rows, tracked


def _station_pair_task(worker, task):
    study, models = worker
    cg_mm, physics, requests = task
    requests = {mode: (models[model], case, level) for mode, (model, case, level) in requests.items()}
    with stage("cg_station_pair", cg_mm=cg_mm) if cg_mm is not None else nullcontext(), avl_session_scope():
        return study._station_pair(physics, requests)


class _Study:
    avl_pitch_authority = False
    # The trim case that sets the W4 full-roll command, as its tag and nominal elevon trim.
    full_roll_source = None

    def __init__(self, setup, *, avl_command=None):
        self.setup = setup
        self.avl_pitch_authority = has_avl_pitch_authority(setup.candidate)
        self.cross_check = setup.pitch_cross_check or pitch_cross_check("on", setup.candidate)
        # Only a comparison that no check reads can be skipped.
        self.skip_ll = self.avl_pitch_authority and self.cross_check["effective"] == "off"
        self.full_roll_deg = None
        self.pitch_cases = _pitch_cases(setup.inputs.cases)
        self.cg_musts = {key: setup.requirement_ids.get(key, identifier) for key, identifier in CG_MUSTS.items()}
        self.rows = {key: [] for key in CHECKS}
        self.library_rows = {"cruise_lift_margin": [], "tip_reynolds": []}
        self.out = HandLaunchResult(not_checked=list(_NOT_CHECKED))
        if self.avl_pitch_authority:
            self.out.tracked["pitch_authority"] = dict(
                solver="full-geometry AVL", applies_to=["W2", "W3", "W4 pitch", "W5", "recommended CG"],
            )
        else:
            self.out.not_checked.append(
                "W2 and W3 independent comparison requires converged, uncalibrated full-wing lifting-line evidence",
            )
        self.out.tracked["I24"] = {}
        self.out.tracked["ll_elevon_roll"] = {}
        self.out.tracked["pitch_damping"] = {}
        self.stalls = {}
        self.stall_levels = {}
        self.precomputed_stalls = {}
        # Whether the trims leave their lifting-line reports to `run`.
        self.defer_ll = self.skip_ll
        self.trim_contexts = {}
        self.launch_speeds = {}
        self.travel = None
        self.travel_gap = None
        self.power = None
        self.power_gap = setup.power_gap
        self.installation = None
        command = default_avl_command() if avl_command is None else avl_command
        self.avl = FlyingWingAVL(setup.candidate, command)
        try:
            self.travel = _physical_travel(
                setup.candidate, setup.inputs, self.thresholds("pitch_trim_throw").get("elevon_throw"),
            )
        except _ERRORS as error:
            self.travel_gap = str(error)
        try:
            if setup.motors:
                self.installation = ThrustInstallation.from_motors(setup.motors)
            if setup.power:
                self.power = setup.power({})
                if self.installation is None:
                    raise ValueError("A motor axis and thrust application point are required")
        except _ERRORS as error:
            self.power_gap = str(error)
            self.power = None

    def add(self, check, tag, row):
        if check in self.setup.quantities:
            self.rows[check].append(_label(row, tag))

    def thresholds(self, check):
        return self.setup.quantities.get(check, {})

    def atmospheres(self):
        ordered = sorted((self.setup.design_atmosphere, self.setup.warm_atmosphere),
                         key=lambda atmosphere: -atmosphere.temperature_k)
        return dict(zip(("warm", "cold"), ordered, strict=True))

    def trim_model(self, atmosphere):
        return AVLTrimModel(self.avl, self.avl.airplane, atmosphere, self.installation,
                            drag_airplane=self.setup.candidate.bare_airplane)

    def _stall_tasks(self, day, atmosphere, masses):
        bare = self.setup.candidate.bare_airplane
        geometry = self.setup.candidate.fw_geometry
        interval = tuple(float(section.xyz_le[1]) for section, fraction in
                         zip(bare.wings[0].xsecs, geometry.hinge_fractions, strict=True) if fraction is not None)
        if not interval:
            raise ValueError("Main wing has no elevon endpoints")
        interval = min(interval), max(interval)
        self.hinge_interval = interval
        return [(day, level, bare, masses[level], atmosphere, interval, factor * aero.MVP_SECTION_FACTOR)
                for level, factor in zip(_LEVELS, (1.1, 1., .9), strict=True)]

    def _stall_masses(self):
        masses = {}
        for level in _LEVELS:
            values = [self.setup.mass(name, 0, level, None).mass_kg for name in self.setup.mass_cases]
            masses[level] = max(values) if values and all(value is not None for value in values) else None
        return masses

    def expected_stall_task(self, day, atmosphere):
        return self._stall_tasks(day, atmosphere, self._stall_masses())[1]

    def _precompute_stall(self, days):
        masses = self._stall_masses()
        tasks = []
        for name, atmosphere in days:
            try:
                tasks.extend(self._stall_tasks(name, atmosphere, masses))
            except _ERRORS as error:
                self.precomputed_stalls[name] = error
        bare = self.setup.candidate.bare_airplane
        memory = _case_worker_memory(bare, MESH_CHECK_STRIPS)
        with stage("stall_batch"):
            if active_runtime().cpu_limit > 1 and not reserved_case_worker():
                results = _split_stall_batch(tasks, memory, wing_stall_polar_memory(bare))
            else:
                results = map_process_cases(_stall_result, tasks, worker_memory_bytes=memory)
        for (day, *_), (level, result) in zip(tasks, results, strict=True):
            if isinstance(self.precomputed_stalls.get(day), Exception):
                continue
            if isinstance(result, Exception):
                self.precomputed_stalls[day] = result
            else:
                self.precomputed_stalls.setdefault(day, {})[level] = result

    def stall(self, day, atmosphere, masses):
        levels = self.precomputed_stalls.get(day)
        if isinstance(levels, Exception):
            raise levels
        if levels is None:
            levels = dict(map(_stall_estimate, self._stall_tasks(day, atmosphere, masses)))
        self.stall_levels[day] = levels
        self.launch_speeds[day] = {name: self.setup.launch_to_stall * sample["v_stall_ms"]
                                   for name, sample in levels.items()}
        result = levels["expected"]
        self.stalls[day] = result
        self.out.section_lift[day] = levels
        speed_limit = self.thresholds("stall_speed").get("stall_speed_max")
        if speed_limit is not None and day == self.warm_day:
            expected, worst, best = [speed_limit - levels[level]["v_stall_ms"]
                                     for level in ("expected", "high", "low")]
            row = _checked(result["v_stall_ms"], speed_limit, floor=False, units="m/s",
                           name="First-section stall speed", **result)
            row.update(status="fail" if best < 0 else "open" if worst < 0 else "pass",
                       margin=worst, expected_margin=expected, worst_margin=worst, best_margin=best)
            self.add("stall_speed", day, row)
        limits = self.thresholds("stall_location")
        if limits:
            station_limit = limits["stall_semispan_max"]
            elevon_limit = limits["elevon_section_lift_fraction_max"]
            margins = [min(station_limit - sample["critical_semispan_fraction"],
                           elevon_limit - sample["elevon_section_lift_fraction"]) for sample in levels.values()]
            station = result["critical_semispan_fraction"]
            fraction = result["elevon_section_lift_fraction"]
            name = result["critical_station"]["airfoil"]
            margin = min(margins)
            self.add("stall_location", day, dict(
                status="fail" if max(margins) < 0 else "open" if margin < 0 else "pass", margin=margin,
                units="ratio", reason=f"First stall at {abs(result['critical_y'])*1000:.1f} mm "
                f"({station:.1%} semispan, {name}); elevon midspan lift fraction {fraction:.1%}",
                required_station_max=station_limit, required_elevon_lift_fraction_max=elevon_limit, **result,
            ))

    def roll_row(self, model, sample, band, *, full_roll=None, solved=None):
        quantities = self.thresholds("helix_angle")
        try:
            row = roll_authority_check(
                model, sample, quantities, self.travel, band,
                full_roll=full_roll, avl_authoritative=self.avl_pitch_authority, solved=solved,
            )
        except _ERRORS as error:
            row = open_row(str(error))
        if self.full_roll_source is None or not roll_command_limits(
                row, sample, quantities, self.travel, band, full_roll):
            return row
        case, trim = self.full_roll_source
        command = f"caps the full-roll command at {full_roll:.2f}°" if full_roll > 0 else "leaves no full-roll command"
        return {**row, "reason": f"{row['reason']}. W4 {command} because of {case}, which trims at {trim:+.2f}° "
                                 f"with a ±{band:g}° band", "full_roll_limited_by": case}

    def trim_rows(self, model, sample, phase, *, station=False):
        band = self.thresholds("pitch_trim_throw").get("pitch_trim_band")
        rows = {}
        authority = {"avl_authoritative": self.avl_pitch_authority}
        if self.thresholds("static_margin_window"):
            rows["static_margin_window"] = static_margin_check(
                sample, self.thresholds("static_margin_window"), **authority,
            )
        if self.travel is not None and band is not None:
            rows["pitch_trim_throw"] = pitch_trim_check(
                sample, self.thresholds("pitch_trim_throw"), self.travel, **authority,
            )
        else:
            rows["pitch_trim_throw"] = open_row(self.travel_gap or "Pitch model band is unavailable")
        if self.avl_pitch_authority:
            if station and phase == "launch" and self.thresholds("helix_angle"):
                if self.full_roll_deg is None:
                    rows["helix_angle"] = open_row("W4 command is unresolved")
                else:
                    with stage("cg_launch_roll", cg_roll=True):
                        rows["helix_angle"] = self.roll_row(model, sample, band, full_roll=self.full_roll_deg)
        elif self.travel is not None and band is not None:
            rows["control_mixing_travel"] = mixing_travel_check(
                sample, self.travel, band, self.setup.study.get("full_roll_deg"),
            )
            if phase == "launch" and self.thresholds("helix_angle"):
                with stage("cg_launch_roll", cg_roll=True) if station else nullcontext():
                    rows["helix_angle"] = self.roll_row(model, sample, band)
        else:
            for name in ("control_mixing_travel", "helix_angle"):
                if name != "helix_angle" or phase == "launch":
                    rows[name] = open_row(self.travel_gap or "Pitch model band is unavailable")
        return rows

    def required_trim_cases(self):
        return ((day, phase, case, mode) for day in ("warm", "cold")
                for phase, cases in self.pitch_cases.items()
                for case in cases for mode in ("off", "on"))

    def start_finned_roll_checks(self, worker, memory):
        """Fix the W4 command once and start the launch roll settings, before the installed CG range.

        Return the call that adds the W4 and W5 rows in case order, and the settings
        batch, or None once the rows are added. Submitting the settings first lets
        them take free CPU slots before later background work.
        """
        band = self.thresholds("pitch_trim_throw").get("pitch_trim_band")
        samples = []
        for day, phase, case, mode in self.required_trim_cases():
            tag = f"{day} {case} {phase} power {mode}"
            try:
                sample = self.out.flights[day]["cases"][f"{case} {phase}"][mode]
                available = full_roll_travel(sample, self.travel, band)
                model = self.trim_contexts[day, phase, case, mode][0]
            except KeyError:
                gap = open_row("Required trim case evidence is missing")
            except _ERRORS as error:
                gap = open_row(sample.get("reason") or self.travel_gap or str(error))
            else:
                samples.append((day, phase, tag, model, sample, available))
                continue
            self.add("control_mixing_travel", tag, gap)
            self.add("helix_angle", tag, open_row(f"W4 command is unresolved. {gap['reason']}"))
            return None
        if not samples:
            return None
        _, _, case, _, sample, available = min(samples, key=lambda entry: entry[-1])
        self.full_roll_deg = max(0., available)
        self.full_roll_source = case, sample["deflection_deg"]
        launches = [(day, sample) for day, phase, *_, sample, _ in samples
                    if phase == "launch" and self.thresholds("helix_angle")]
        plans, settings = self._submit_roll_settings(launches, band, worker, memory)

        def finish():
            try:
                for day, phase, tag, model, sample, _ in samples:
                    self.add("control_mixing_travel", tag, mixing_travel_check(
                        sample, self.travel, band, self.full_roll_deg, avl_authoritative=True,
                    ))
                    if phase == "launch" and self.thresholds("helix_angle"):
                        # The check reads the settings in order and stops where the in-order
                        # solve stops. Settings it never reads are not counted as its work.
                        solved = (outcome for index in next(plans) for outcome in settings.take(index)[0])
                        self.add("helix_angle", tag, self.roll_row(
                            model, sample, band, full_roll=self.full_roll_deg, solved=solved,
                        ))
            finally:
                settings.close()

        return finish, settings

    def _submit_roll_settings(self, launches, band, worker, memory):
        """Batch the direct roll settings, sharing a lattice between opposite helix settings."""
        plans, tasks = [], []
        for day, sample in launches:
            try:
                settings = roll_settings(sample, self.thresholds("helix_angle"), self.travel, band,
                                         full_roll=self.full_roll_deg)
            except _ERRORS:
                # The check raises the same error again where it builds its settings.
                settings = []
            pairs = [settings[index:index + 2] for index in range(0, len(settings), 2)]
            plans.append(range(len(tasks), len(tasks) + len(pairs)))
            tasks.extend(("_roll_settings_pair", day, (sample, pair)) for pair in pairs)
        batch = submit_cases(_study_task, tasks, worker_memory_bytes=memory, shared=worker,
                             name="roll_authority", speculative=True)
        return iter(plans), batch

    def _roll_settings_pair(self, day, model, sample, pair):
        outcomes = []
        for setting in pair:
            with stage("launch_roll_setting", day=day, helix=setting[2]):
                outcome = self._roll_setting(day, model, sample, setting)
            outcomes.append(outcome)
            if isinstance(outcome, Exception) or not outcome[0]:
                break
        return outcomes

    def _roll_setting(self, day, model, sample, setting):
        try:
            return roll_setting(model, sample, setting)
        except Exception as error:
            # The check raises it at this setting's place in the in-order solve.
            return error

    def trim_at(self, model, phase, speed, mass_kg, cg, mode, *, seed=None, station=False):
        sample = seed
        if seed is None:
            with stage("avl_trim"):
                sample = model.trim(speed, mass_kg, cg, 0.)
        elif runtime := active_runtime():
            runtime.hit("trim_power_off_seed")
        if mode == "on":
            if self.power is None:
                raise ValueError(self.power_gap or "Installed power model is unavailable")
            with stage("powered_trim"):
                sample = _cruise_power(model, self.power, sample, self.setup.avionics_power_w.expected)
        if not self.defer_ll:
            if not station or not self.avl_pitch_authority:
                sample["ll_full"] = self.compare_ll(model.airplane, model.atmosphere, sample, same_geometry=True)
            if not station:
                sample["ll_main"] = self.compare_ll(
                    self.setup.candidate.bare_airplane, model.atmosphere, sample, same_geometry=False,
                )
        return sample, self.trim_rows(model, sample, phase, station=station)

    def compare_ll(self, airplane, atmosphere, sample, *, same_geometry):
        return _ll_report(airplane, atmosphere, self.installation, sample, same_geometry=same_geometry,
                          travel=self.travel, avl_authority=self.avl_pitch_authority)

    def _finned_ll_tasks(self):
        """List the nominal LL diagnostics by mesh, with the order that starts the longest first."""
        cases, tasks = [], []
        for key in self.required_trim_cases():
            if key not in self.trim_contexts:
                continue
            day, phase, case, mode = key
            sample = self.out.flights[day]["cases"][f"{case} {phase}"][mode]
            labels = dict(day=day, phase=phase, case=case, power=mode,
                          speed_ms=sample["speed_ms"], variation="expected")
            cases.append(sample)
            tasks.extend(("_ll_diagnostic_mesh", day, (labels, same_geometry, strips, sample))
                         for same_geometry in (True, False) for strips in _ll_strips(same_geometry))
        # Launch cases make the most LL calls and the finer mesh costs most.
        order = sorted(range(len(tasks)), key=lambda index: (tasks[index][2][0]["phase"] != "launch",
                                                              -tasks[index][2][2]))
        return cases, tasks, order

    def _mark_ll_not_run(self):
        """State on each resolved nominal trim that its lifting-line comparison was skipped."""
        for day, phase, case, mode in self.trim_contexts:
            sample = self.out.flights[day]["cases"][f"{case} {phase}"][mode]
            for report in ("ll_full", "ll_main"):
                sample[report] = dict(status="not run", reason=self.cross_check["reason"])

    def _ll_diagnostic_mesh(self, day, model, labels, same_geometry, strips, sample):
        airplane = model.airplane if same_geometry else self.setup.candidate.bare_airplane
        mesh = f"{'full' if same_geometry else 'bare'} {strips}"
        with stage("ll_diagnostic_case", **labels, mesh=mesh):
            return _ll_mesh(airplane, model.atmosphere, self.installation, sample, same_geometry=same_geometry,
                            travel=self.travel, ruled=same_geometry, strips=strips)

    def _attach_finned_ll(self, cases, meshes):
        """Add each nominal case's full-geometry and bare-wing LL reports."""
        meshes = iter(meshes)
        for sample in cases:
            sample["ll_full"], sample["ll_main"] = (
                _assemble_ll_report([next(meshes)[0] for _ in _ll_strips(same_geometry)], sample,
                                    same_geometry=same_geometry, avl_authority=True)
                for same_geometry in (True, False)
            )

    def _station_plan(self, cg_x, mass_tracks):
        """Return a station's independent OFF→ON pairs and its ordered assembly.

        Each pair is its physics and the model, case and mass level of every
        requested power mode.
        """
        checks = {key: [] for key in CG_MUSTS}
        cruise = {}
        requests = {}
        ordered_rows = []
        capture = _CG_STATION_CAPTURE.get()
        aliases = {} if capture is not None else None
        stations = {level: installed_cg_at(cg_x, track) for level, track in mass_tracks.items()}
        for (day, phase, case, mode), (model, _, speed, _, _, _) in self.trim_contexts.items():
            applicable = tuple(key for key in checks if key != "helix_angle" or phase == "launch")
            for level, (mass, cg) in stations.items():
                actual_speed = self.launch_speeds[day][level] if phase == "launch" else speed
                key = day, phase, actual_speed, mass, cg, mode
                tag = f"{day} {case} {phase} power {mode} [{level} mass]"
                requests.setdefault(key, (model, case, level))
                ordered_rows.append((key, applicable, level, tag))
                if aliases is not None:
                    aliases.setdefault(key, []).append((case, level))
        pairs = {}
        for key, request in requests.items():
            pairs.setdefault(key[:-1], {})[key[-1]] = request

        capture_returns = None
        if capture is not None:
            observed = {}

            def record_returns(samples, *, finished=False):
                for key, aliases_for_key in aliases.items():
                    if key in observed or (key not in samples and not finished):
                        continue
                    value = samples.get(key)
                    error, sample, rows = None, None, None
                    if isinstance(value, Exception):
                        error = str(value)
                    elif value is not None:
                        sample, rows = deepcopy(value)
                    observed[key] = dict(
                        key=key, aliases=aliases_for_key, sample=sample, rows=rows, error=error,
                        omission="station_pair_prerequisite_unavailable" if key not in samples else None,
                    )
                if capture_returns.record is None:
                    capture_returns.record = dict(grid_index=capture.indices.get(cg_x), cg_x_m=cg_x, states=[])
                    capture.records.append(capture_returns.record)
                capture_returns.record["states"] = [observed[key] for key in requests if key in observed]

            capture_returns = record_returns
            capture_returns.record = None

        def assemble(samples):
            for key, applicable, level, tag in ordered_rows:
                _, phase, _, _, _, mode = key
                try:
                    if key not in samples:
                        seed = samples[(*key[:-1], "off")][0] if mode == "on" else None
                        samples[key] = self._station_case(key, *requests[key], seed)
                        if capture_returns:
                            capture_returns({key: samples[key]})
                    value = samples[key]
                    if isinstance(value, Exception):
                        raise value
                    sample, rows = value
                except _ERRORS as error:
                    if capture_returns:
                        capture_returns({key: error})
                    raise ValueError(f"{tag}: {error}") from error
                for check in applicable:
                    row = _label(rows.get(check, open_row("Case evidence is missing")), tag)
                    if not row.get("evidence_resolved"):
                        raise ValueError(f"{self.cg_musts[check]} {row['reason']}")
                    checks[check].append(row)
                if phase == "cruise":
                    cruise[tag] = sample["deflection_deg"]
                    model = requests[key][0]
                    if mode == "on" and level == "expected" and model.atmosphere is self.setup.design_atmosphere:
                        cruise["design_day_power_on_expected"] = sample["deflection_deg"]
            return {key: _aggregate(rows, "Required case evidence is missing") for key, rows in checks.items()}, cruise

        if capture_returns:
            assemble.capture_returns = capture_returns
        return tuple(pairs.items()), assemble

    def _station_case(self, key, model, case, level, seed):
        day, phase, speed, _, _, _ = key
        if phase != "launch" and speed <= self.stall_levels[day][level]["v_stall_ms"]:
            raise ValueError(f"{phase.capitalize()} speed is below estimated first-section stall")
        return self._trim_station_state(key, model, case, level, seed)

    def _trim_station_state(self, key, model, case, level, seed=None):
        day, phase, speed, mass, cg, mode = key
        with stage("trim_case", day=day, phase=phase, case=case, power=mode,
                   variation=level, speed_ms=speed):
            return self.trim_at(model, phase, speed, mass, cg, mode, seed=seed, station=True)

    def _station_pair(self, physics, requests):
        """Solve one OFF→ON pair, keeping an unresolved case as its result."""
        pair = {}
        for mode in ("off", "on"):
            if mode in requests:
                key = (*physics, mode)
                try:
                    seed = pair[(*physics, "off")][0] if mode == "on" else None
                    pair[key] = self._station_case(key, *requests[mode], seed)
                except _ERRORS as error:
                    pair[key] = error
                    break
        return pair

    def _station_worker(self, *, geometry=True):
        """Copy the state a trim, screen or diagnostic reads, for a spawned case worker.

        Without `geometry` the copy omits the bare wing, which only cruise
        evidence and nominal LL diagnostics read.
        """
        worker = type(self).__new__(type(self))
        worker.__dict__.update({name: value for name, value in self.__dict__.items() if name in _WORKER_STATE})
        candidate = _WorkerCandidate(self.setup.candidate.bare_airplane) if geometry else None
        worker.setup = _WorkerSetup(self.setup.quantities, self.setup.avionics_power_w, self.setup.study, candidate)
        # A station trim reads only the stall speed from the first-section stall evidence.
        worker.stall_levels = {day: {level: {"v_stall_ms": sample["v_stall_ms"]} for level, sample in levels.items()}
                               for day, levels in self.stall_levels.items()}
        return worker

    def _solve_station_pairs(self, jobs, memory):
        """Solve independent OFF→ON pairs in spawned case workers and return them in job order.

        Each job is an optional CG label, the pair physics and its requests.
        The drag lifting line inside powered trim is interpreter-bound, so
        separate processes let the pairs run concurrently.
        """
        models = {}
        tasks = []
        for cg_mm, physics, requests in jobs:
            for model, _, _ in requests.values():
                models.setdefault(id(model), model)
            tasks.append((cg_mm, physics, {mode: (id(model), case, level)
                                           for mode, (model, case, level) in requests.items()}))
        # Launch pairs take longest. Starting them first keeps short pairs for the end of the batch.
        # A failure is still reported in job order.
        order = sorted(range(len(tasks)), key=lambda index: tasks[index][1][1] != "launch")
        return map_process_cases(_station_pair_task, tasks, worker_memory_bytes=memory,
                                 shared=(self._station_worker(geometry=False), models), order=order)

    def _trim_memory(self):
        """The reservation of a task that trims with AVL and reads drag from the bare-wing lifting line.

        Without AVL authority a trim also carries its full-wing lifting line at both meshes.
        """
        strips = WING_LL_STRIPS if self.avl_pitch_authority else MESH_CHECK_STRIPS
        return _case_worker_memory(self.setup.candidate.bare_airplane, strips, self.avl.airplane)

    def station_checks(self, cg_x, mass_tracks):
        """Re-trim every prescribed day, phase, power mode and mass level at an installed CG."""
        pairs, assemble = self._station_plan(cg_x, mass_tracks)
        runtime = active_runtime()
        samples = {}
        if runtime and runtime.cpu_limit > 1 and not reserved_case_worker():
            for pair in self._solve_station_pairs([(None, *pair) for pair in pairs], self._trim_memory()):
                samples.update(pair)
            _capture_batch(assemble, samples)
        with avl_session_scope():
            return assemble(samples)

    def _coarse_station_checks(self, stations, mass_tracks, root_le, memory):
        """Solve several stations' pairs in one batch and yield their checks in station order.

        Every pair of every station is solved before assembly begins, so a layer
        with an unresolved station does more solver work than the per-station
        batch. Assembly stops at the first unresolved station with the same
        reason, so the resulting checks are unchanged.
        """
        plans = {}
        planning_errors = {}
        for index, station in enumerate(stations):
            try:
                plans[index] = self._station_plan(station, mass_tracks)
            except ValueError as error:
                planning_errors[index] = error
        owners = [index for index, (pairs, _) in plans.items() for _ in pairs]
        jobs = [(1000 * (stations[index] - root_le), *pair) for index, (pairs, _) in plans.items() for pair in pairs]
        samples = {index: {} for index in plans}
        for index, pair in zip(owners, self._solve_station_pairs(jobs, memory), strict=True):
            samples[index].update(pair)
        for index, (_, assemble) in plans.items():
            _capture_batch(assemble, samples[index])
        for index in range(len(stations)):
            if index in planning_errors:
                raise planning_errors[index]
            _, assemble = plans[index]
            yield assemble(samples[index])

    def recommend_cg(self):
        requirements = ", ".join(self.cg_musts.values())
        reason = f"A recommended CG requires closed {requirements} evidence for all installed pack cases"
        unavailable = dict(status="open", min_mm=None, max_mm=None, width_mm=None,
                           station_mm=None, cruise_trim_deg=None, reason=reason)
        if len(self.setup.inputs.cases) < 2 or set(self.setup.mass_cases) != self.setup.inputs.cases.keys():
            return unavailable
        expected_tags = set(self.required_trim_cases())
        if self.trim_contexts.keys() != expected_tags or set(self.stall_levels) != {"warm", "cold"}:
            return unavailable
        for check, must in self.cg_musts.items():
            rows = self.rows[check]
            if not rows:
                return unavailable
            for row in rows:
                if not row.get("evidence_resolved"):
                    return {**unavailable, "reason": f"{must} {row['reason']}"}

        try:
            installed = self.installed_cg()
        except ValueError as error:
            return {**unavailable, "reason": str(error)}
        memory = self._trim_memory()
        # Coarse and reported stations share pair batches, which run in the evaluation's
        # case workers with every other batch, within one CPU budget.
        capture = _CG_STATION_CAPTURE.get()
        if capture is not None:
            capture.indices = {x: index for index, x in enumerate(installed.grid())}
        result = cg_interval(lambda x: self.station_checks(x, installed.tracks),
                             installed.pack_low, installed.pack_high, installed.root_le, installed.root_te,
                             domain=installed.domain, must_ids=self.cg_musts,
                             coarse_checks=lambda stations: self._coarse_station_checks(
                                 stations, installed.tracks, installed.root_le, memory))
        if capture is not None and capture.complete_grid:
            self._capture_remaining_grid(capture, installed, memory)
        return result

    def _capture_remaining_grid(self, capture, installed, memory):
        """Directly read unobserved planned pairs without running station assembly."""
        observed = {}
        for record in capture.records:
            observed.setdefault(record["cg_x_m"], set()).update(state["key"] for state in record["states"])
        plans = {}
        owners, jobs = [], []
        for station in capture.indices:
            pairs, assemble = self._station_plan(station, installed.tracks)
            seen = observed.get(station, set())
            for physics, requests in pairs:
                if any((*physics, mode) not in seen for mode in requests):
                    jobs.append((1000 * (station - installed.root_le), physics, requests))
                    owners.append(station)
                    plans.setdefault(station, (assemble, {}))
        if jobs:
            for station, pair in zip(owners, self._solve_station_pairs(jobs, memory), strict=True):
                plans[station][1].update(pair)
            for assemble, samples in plans.values():
                assemble.capture_returns(samples, finished=True)

    def installed_cg(self):
        wing = self.setup.candidate.bare_airplane.wings[0]
        root_le = float(wing.xsecs[0].xyz_le[0])
        root_te = float(wing._compute_xyz_te_of_WingXSec(0)[0])
        if not (isfinite(root_le) and isfinite(root_te) and root_te > root_le):
            raise ValueError("The installed pack travel or root chord is unresolved")
        mass_tracks = {}
        domain = {}
        cases = self.pitch_cases["cruise"]
        if len(cases) < 2:
            raise ValueError("At least two workbook battery placements are required for installed CG travel")
        for level in _LEVELS:
            track = tuple(self.setup.mass(case, 0, level, None) for case in cases)
            if any(mass is None or mass.cg_xyz_m is None or len(mass.cg_xyz_m) != 3
                   or not all(map(isfinite, mass.cg_xyz_m)) or mass.mass_kg is None
                   or not isfinite(mass.mass_kg) or mass.mass_kg <= 0 or mass.mass_kg != track[0].mass_kg
                   for mass in track):
                raise ValueError(f"Installed CG travel is unresolved for {level} mass")
            xs = [mass.cg_xyz_m[0] for mass in track]
            if any(a >= b for a, b in zip(xs, xs[1:])):
                raise ValueError(f"Installed CG travel is unordered for {level} mass")
            mass_tracks[level] = track
            stations = {name: 1000 * (x - root_le) for name, x in zip(cases, xs, strict=True)}
            domain[level] = dict(forward_mm=stations[cases[0]], aft_mm=stations[cases[-1]],
                                 pack_case_cg_mm=stations)
        low = max(track[0].cg_xyz_m[0] for track in mass_tracks.values())
        high = min(track[-1].cg_xyz_m[0] for track in mass_tracks.values())
        return InstalledCG(root_le, root_te, low, high, cases, mass_tracks, domain)

    def power_point(self, speed, atmosphere, *, power=None, avionics=None):
        unit = self.power if power is None else power
        if unit is None:
            raise ValueError(self.power_gap or "Installed power model is unavailable")
        point = unit.operating_point(speed, atmosphere, auxiliary_power_w=(
            self.setup.avionics_power_w.expected if avionics is None else avionics
        ))
        if point["violations"]:
            raise ValueError("Full-throttle power limit: " + ", ".join(point["violations"]))
        return point

    def hand_launch(self, day, model, mass, speed):
        limits = self.thresholds("hand_launch_screen")
        if not limits:
            return
        screens = {}
        if speed is None:
            screens["launch_speed"] = open_row("First-section stall speed is unavailable")
        else:
            screens["launch_speed"] = {"value": speed, **_checked(
                speed, limits["launch_speed_max"], floor=False, units="m/s", name="Launch speed", speed_ms=speed)}
        try:
            static = self.power_point(0., model.atmosphere)
            thrust = sum(static["motor_thrusts_n"])
            ratio = thrust / (mass.mass_kg * GRAVITY)
            screens["thrust_to_weight"] = {"value": ratio, **_checked(
                ratio, limits["thrust_to_weight_min"], floor=True, units="ratio", name="Static thrust-to-weight",
                static_power=static)}
        except _ERRORS as error:
            screens["thrust_to_weight"] = open_row(str(error))
        launch = {}
        try:
            point = self.power_point(speed, model.atmosphere)
            if "propeller_table" in point:
                # Keep a labelled launch point visible when its climb cannot be trimmed.
                launch["full_power"] = point
            if mass.cg_xyz_m is None or mass.mass_kg is None:
                raise ValueError("Mass and installed CG are needed for climb trim")
            angle_limit = self.setup.study.get("climb_angle_max_deg")
            minimum_rate = limits["climb_rate_min"]

            @cache
            def at_angle_limit():
                with stage("launch_climb_angle_limit", day=day):
                    return self.climb_bound(model, mass, speed, point, minimum_rate)

            # A trimmed excess of thrust at the limit and a verified steady
            # climb there at reduced throttle settle the lower bound. In that
            # case the result does not need an equilibrium beyond model scope.
            bound = None
            if (self.travel is not None and angle_limit is not None and 0 < angle_limit < 90
                    and speed is not None and isfinite(speed) and speed > 0
                    and speed * sin(radians(angle_limit)) >= minimum_rate):
                proof = at_angle_limit()
                if (proof is not None and proof["status"] == "pass"
                        and proof["climb"]["excess_thrust_n"] > _CLIMB_THRUST_TOL * mass.mass_kg * GRAVITY
                        and 0 < proof["steady_climb"]["thrust_share"] < 1):
                    bound = proof
            climb = None
            if bound is None:
                try:
                    with stage("launch_full_throttle_climb", day=day):
                        climb = model.trim(speed, mass.mass_kg, mass.cg_xyz_m, point["motor_thrusts_n"], climb=True)
                except _ERRORS:
                    # Thrust above drag plus weight can leave no steady climb at this speed.
                    bound = at_angle_limit()
                    if bound is None:
                        raise
                else:
                    if angle_limit is not None and climb["climb_angle_deg"] > angle_limit:
                        bound = at_angle_limit()
            if bound is not None:
                screens["climb_rate"] = bound
            elif self.travel is None:
                screens["climb_rate"] = open_row(self.travel_gap or "Installed elevon travel is unavailable",
                                                 climb=climb, full_power=point)
            elif angle_limit is None or abs(climb["climb_angle_deg"]) > angle_limit:
                screens["climb_rate"] = open_row("Climb equilibrium is outside the configured shallow-climb model",
                                                 climb=climb, full_power=point)
            else:
                pitch = climb["deflection_deg"]
                minimum = max(limits["min"] for limits in self.travel.values())
                maximum = min(limits["max"] for limits in self.travel.values())
                if not minimum <= pitch <= maximum:
                    screens["climb_rate"] = dict(
                        status="fail", reason=f"Full-throttle climb requires {pitch:+.2f}° elevon travel",
                        units="deg", margin=min(pitch - minimum, maximum - pitch), value=pitch,
                        limit=[minimum, maximum], travel_range_deg=[minimum, maximum], climb=climb, full_power=point,
                    )
                else:
                    screens["climb_rate"] = {"value": climb["climb_rate_ms"], **_checked(
                        climb["climb_rate_ms"], limits["climb_rate_min"], floor=True, units="m/s",
                        name="Full-throttle climb rate", climb=climb, full_power=point)}
        except _ERRORS as error:
            screens["climb_rate"] = open_row(str(error), **launch)
        for name, limit in _LAUNCH_SCREENS.items():
            screens[name].setdefault("limit", limits[limit])
        self.add("hand_launch_screen", day, open_row("Hand-launch screening requires designer approval",
                                                     screens=screens))

    def climb_bound(self, model, mass, speed, point, climb_rate_min):
        """Bound a full-throttle climb steeper than the shallow-climb model from below, or return None.

        Trim lift and pitch at the model's climb-angle limit with full thrust. When the
        thrust left after drag and weight is positive there, the aircraft climbs at least
        that steeply at this speed: the steady climb, if one exists, is steeper, and less
        throttle holds the limit angle itself. Both the full-thrust trim and that throttled
        steady climb must lie within the installed elevon travel. Without the excess thrust
        or a full-thrust trim, the limit proves nothing and the caller keeps its own result.
        """
        angle = self.setup.study.get("climb_angle_max_deg")
        if angle is None or self.travel is None:
            return None
        try:
            climb = model.trim(speed, mass.mass_kg, mass.cg_xyz_m, point["motor_thrusts_n"], path_angle_deg=angle)
            excess = climb["excess_thrust_n"]
        except _ERRORS:
            return None
        if not isfinite(excess) or excess <= 0:
            return None

        def within_travel(pitch):
            return all(limit["min"] <= pitch <= limit["max"] for limit in self.travel.values())

        pitch = climb["deflection_deg"]
        if not within_travel(pitch):
            return open_row(f"Full throttle climbs steeper than the model's {angle:g}° limit, where it needs "
                            f"{pitch:+.2f}° elevon, beyond the installed travel", climb=climb, full_power=point)
        try:
            steady = _throttled_climb(model, mass, speed, point["motor_thrusts_n"], climb, angle)
        except _ERRORS as error:
            return open_row(f"The steady climb at the model's {angle:g}° limit is unresolved: {error}",
                            climb=climb, full_power=point)
        pitch = steady["deflection_deg"]
        if not within_travel(pitch):
            return open_row(f"The steady climb at the model's {angle:g}° limit, at {steady['thrust_share']:.0%} of full "
                            f"thrust, needs {pitch:+.2f}° elevon, beyond the installed travel",
                            climb=climb, steady_climb=steady, full_power=point)
        rate = climb["climb_rate_ms"]
        reason = (f"Full-throttle climb rate at least {rate:.3g} m/s, limited by the model's {angle:g}° climb angle; "
                  f"minimum {climb_rate_min:g} m/s")
        detail = dict(value=rate, climb_rate_lower_bound_ms=rate, climb_angle_limit_deg=angle, climb=climb,
                      steady_climb=steady, full_power=point)
        if rate >= climb_rate_min:
            return dict(status="pass", margin=rate - climb_rate_min, units="m/s", reason=reason, **detail)
        return open_row(f"{reason}. The bound does not settle the criterion", units="m/s", **detail)

    def cruise_lift_margin(self, day, case, sample):
        tag = f"{day} {case} cruise"
        stall = self.stall_levels.get(day)
        if not stall or "power" not in sample:
            row = open_row("Steady powered cruise and first-section stall estimates are required")
        else:
            fractions = {level: sample["aircraft_cl"] / value["cl_at_first_section_stall"]
                         for level, value in stall.items()}
            expected = fractions["expected"]
            worst = _CRUISE_CL_MAX_FRACTION - max(fractions.values())
            best = _CRUISE_CL_MAX_FRACTION - min(fractions.values())
            row = _checked(expected, _CRUISE_CL_MAX_FRACTION, floor=False, units="ratio",
                           name="Cruise lift as a share of first-section maximum",
                           cruise_cl=sample["aircraft_cl"], fractions=fractions)
            row.update(status="fail" if best < 0 else "open" if worst < 0 else "pass",
                       expected_margin=row["margin"], margin=worst, worst_margin=worst, best_margin=best)
        self.library_rows["cruise_lift_margin"].append(_label(row, tag))

    def tip_reynolds(self, day, atmosphere, speed):
        if speed is None or not isfinite(speed) or speed <= 0:
            self.library_rows["tip_reynolds"].append(_label(open_row("Cruise speed is unavailable"), day))
            return
        candidate = self.setup.candidate
        wing_tip = float(candidate.bare_airplane.wings[0].xsecs[-1].chord)
        dimensions = [("wing tip", wing_tip, _WING_TIP_RE_MIN)]
        fin_rows = candidate.fw_geometry.fin_rows
        if fin_rows:
            stations, sections = zip(*fin_rows, strict=True)
            lengths = np.diff(stations)
            chords = np.asarray([section.chord_mm / 1000 for section in sections])
            mean_chord = float(np.average((chords[1:] + chords[:-1]) / 2, weights=lengths))
            dimensions.append(("tip fin mean chord", mean_chord, _FIN_MEAN_RE_MIN))
        for site, chord, floor in dimensions:
            reynolds = float(atmosphere.reynolds(speed, chord))
            row = _checked(reynolds, floor, floor=True, units="ratio", name=f"{site} Reynolds number",
                           reynolds=reynolds, chord_m=chord, speed_ms=speed)
            self.library_rows["tip_reynolds"].append(_label(row, f"{day} cruise"))

    def cruise(self, day, case, model, mass, off, on):
        from .mvp_fw_lateral import elevon_yaw, lateral_directional, lateral_modes

        tag = f"{day} {case} cruise"
        # Use axial/normal/pitch equilibrium for level, throttled cruise when
        # available. W3's OFF and full-power cases are separate fixed modes.
        cruise = on if "power" in on else None
        try:
            if cruise is None:
                raise ValueError(on["reason"])
            seconds = _duration(self.power, cruise["power"])
            limit = self.thresholds("cruise_endurance").get("cruise_duration_min")
            if limit is not None:
                self.add("cruise_endurance", tag, _checked(
                    seconds, limit, floor=True, units="s", name="Estimated cruise endurance",
                    duration_s=seconds, reserve_energy_wh=self.power.reserve_energy_wh, trim=cruise,
                ))
        except _ERRORS as error:
            self.add("cruise_endurance", tag, open_row(str(error)))
        sample = cruise or off
        basis = "level throttled cruise" if cruise is not None else "power-off matched-normal-force and pitch cruise"
        coeff = sample["avl"]
        self.out.tracked["pitch_damping"][tag] = dict(
            Cm_q=coeff.get("Cmq"), pitch_rate_basis="qc/(2V)", trim_basis=basis,
        )
        lateral = self.thresholds("lateral_directional")
        if lateral:
            result = lateral_directional(coeff, cnb_min=lateral["cn_beta_min"], band=lateral["avl_band"])
            self.add("lateral_directional", tag, {**_as_verdict(result), "trim_basis": basis})
        modes = self.thresholds("lateral_modes")
        if modes:
            result = lateral_modes(
                coeff, speed=sample["speed_ms"], density=model.atmosphere.rho, mass=mass.mass_kg,
                inertia=mass.inertia_kg_m2, area=model.airplane.s_ref, chord=model.airplane.c_ref,
                span=model.airplane.b_ref, dutch_damping_min=modes["dutch_roll_damping_min"],
                spiral_time_to_double_min=modes["spiral_time_to_double_min"], band=modes["avl_band"],
                frequency_reference=modes.get("dutch_roll_frequency_reference", .4),
                damping_rate_reference=modes.get("dutch_roll_damped_frequency_reference", .15),
                roll_time_reference=modes.get("roll_time_constant_reference", 1.4),
            )
            self.add("lateral_modes", tag, {**_as_verdict(result), "trim_basis": basis})
        metrics = {"elevon_yaw": elevon_yaw(coeff), "trim_basis": basis,
                   "alpha_deg": sample["alpha_deg"], "pitch_deg": sample["deflection_deg"]}
        try:
            metrics["span_loading"] = span_loading(self.setup.candidate.bare_airplane, model.atmosphere, sample)
        except _ERRORS as error:
            metrics["span_loading"] = {"reason": str(error)}
        self.out.tracked["I24"][tag] = metrics
        try:
            roll = ll_elevon_roll(
                self.setup.candidate.bare_airplane, model.atmosphere, sample, self.travel,
            )
        except _ERRORS as error:
            roll = open_row(str(error))
        self.out.tracked["ll_elevon_roll"][tag] = {**roll, "trim_basis": basis}

    def _day_start(self, day, atmosphere):
        """Record a day's stall evidence and speeds. Return its trim model, nominal masses, speeds and stall speed."""
        setup = self.setup
        model = self.trim_model(atmosphere)
        nominal = {name: setup.mass(name, 0, "expected", None) for name in setup.mass_cases}
        try:
            self.stall(day, atmosphere, {} if day in self.precomputed_stalls else self._stall_masses())
        except _ERRORS as error:
            for key in ("stall_speed", "stall_location"):
                self.add(key, day, open_row(str(error)))
        launch = self.stalls.get(day)
        launch_speed = setup.launch_to_stall * launch["v_stall_ms"] if launch is not None else None
        speeds = {"launch": launch_speed, "cruise": setup.study.get("cruise_speed_ms"),
                  "fast": setup.study.get("fast_speed_ms")}
        self.tip_reynolds(day, atmosphere, speeds["cruise"])
        self.out.flights[day] = {"density_kg_m3": atmosphere.rho, "speeds_ms": speeds,
                                 "speed_basis": setup.study.get("speed_basis"), "cases": {}}
        return model, nominal, speeds, None if launch is None else launch["v_stall_ms"]

    def _background(self, name, worker, memory, tasks, order=None):
        """Start a batch whose results only add evidence, on CPU slots that critical work leaves free."""
        return submit_cases(_study_task, tasks, worker_memory_bytes=memory, shared=worker, order=order,
                            priority=BACKGROUND, name=name)

    def _add_journal(self, rows, tracked):
        for check, added in rows.items():
            self.rows[check].extend(added)
        for name, entries in tracked.items():
            self.out.tracked[name].update(entries)

    def _trim_pair(self, day, model, phase, case, mass, speeds, stall_speed):
        """Trim one nominal case power off, then powered. Return the pair, its evidence and the solved modes."""
        speed = speeds[phase]
        pair, evidence, solved = {}, [], []
        for mode in ("off", "on"):
            tag = f"{day} {case} {phase} power {mode}"
            try:
                if mass is None or mass.cg_xyz_m is None or mass.mass_kg is None:
                    raise ValueError("Workbook mass and CG are incomplete")
                if speed is None or not isfinite(speed) or speed <= 0:
                    raise ValueError(f"{phase.capitalize()} speed is unavailable")
                if phase != "launch" and stall_speed is not None and speed <= stall_speed:
                    raise ValueError(f"{phase.capitalize()} speed is below estimated first-section stall")
                if phase == "fast" and speeds["cruise"] is not None and speed < speeds["cruise"]:
                    raise ValueError("Fastest study speed is below cruise")
                off = pair.get("off", {})
                with stage("trim_case", day=day, phase=phase, case=case, power=mode,
                           speed_ms=speed, variation="expected"):
                    sample, rows = self.trim_at(model, phase, speed, mass.mass_kg, mass.cg_xyz_m, mode,
                                                seed=off if "deflection_deg" in off else None)
                solved.append(mode)
                pair[mode] = sample
            except _ERRORS as error:
                checks = ["static_margin_window", "pitch_trim_throw"]
                if not self.avl_pitch_authority:
                    checks.append("control_mixing_travel")
                    if phase == "launch":
                        checks.append("helix_angle")
                rows = {check: open_row(str(error)) for check in checks}
                pair[mode] = {"reason": str(error)}
            for check, row in rows.items():
                evidence.append((check, tag, row))
        return pair, evidence, solved

    def _full_trim(self, day, model, phase, case, mass, speed):
        """Trim one nominal case at full throttle. Return the sample, or the exception that stopped it.

        It runs beside the power-off trim. Its result is read only once that
        trim succeeds, as when it followed the power-off trim.
        """
        try:
            full = self.power_point(speed, model.atmosphere)
            with (stage("trim_case", day=day, phase=phase, case=case, power="full",
                        speed_ms=speed, variation="expected"), stage("avl_trim")):
                sample = model.trim(speed, mass.mass_kg, mass.cg_xyz_m, full["motor_thrusts_n"])
            return {**sample, "power": full}
        except Exception as error:
            return error

    def _add_full_trim(self, day, phase, case, pair, read):
        tag = f"{day} {case} {phase}"
        try:
            if "deflection_deg" not in pair["off"]:
                raise ValueError(pair["off"]["reason"])
            value = read()
            if isinstance(value, Exception):
                raise value
            pair["full"] = value
            change = value["deflection_deg"] - pair["off"]["deflection_deg"]
            self.add("throttle_trim_change", tag, dict(
                status="pass", reason=f"OFF to full throttle changes AVL trim by {change:+.2f}°",
                margin=None, change_deg=change, basis="fixed speed and altitude, axial force free",
            ))
        except _ERRORS as error:
            pair["full"] = {"reason": str(error)}
            self.add("throttle_trim_change", tag, open_row(str(error)))

    def _cruise_evidence(self, day, model, case, mass, off, on):
        self.cruise(day, case, model, mass, off, on)

    def run(self):
        # The shared setup exposes two atmosphere slots. Label and select the
        # warmer by physical temperature even when the design day is cold.
        days = list(self.atmospheres().items())
        self.warm_day = "warm"
        if active_runtime():
            self.defer_ll = self.avl_pitch_authority
            self._precompute_stall(days)
        plans = {name: self._day_start(name, atmosphere) for name, atmosphere in days}
        worker = self._station_worker(), {day: plan[0] for day, plan in plans.items()}
        # Each batch reserves for its own meshes. Only the cross-check solves the finned ones.
        memory = self._trim_memory()
        avl_memory = _case_worker_memory(None, None, self.avl.airplane)
        cases = [(day, phase, case) for day in plans for phase, names in self.pitch_cases.items() for case in names]
        batches = []
        # An unexpected error is reported in the order of the in-order study: each
        # day's trims and full-throttle trims by case, then its cases' evidence
        # including cruise, then its hand-launch screen; then W4 and W5, the LL
        # diagnostics and the CG scan. Work beside a failed stage still finishes
        # so that an earlier error in that order is the one raised.
        position = {}
        for day_index, day in enumerate(plans):
            for case_index, key in enumerate(key for key in cases if key[0] == day):
                position[key] = day_index, case_index
        failures = []
        try:
            # Critical work is submitted before the background work beside it, so
            # it takes the free CPU slots first.
            trims = submit_cases(_study_task, [
                ("_trim_pair", day, (phase, case, plans[day][1].get(case), plans[day][2], plans[day][3]))
                for day, phase, case in cases
            ], worker_memory_bytes=memory, shared=worker, name="nominal_trims")
            batches.append(trims)
            # The W10 screens can run as soon as their stall speed is known.
            # Give nominal trims first claim on slots so W4 and W5 can start
            # while any remaining climb work runs.
            forward_case, = self.pitch_cases["launch"]
            screen_days = [day for day, (_, nominal, _, _) in plans.items() if forward_case in nominal]
            screens = submit_cases(_study_task, [
                ("hand_launch", day, (plans[day][1][forward_case], plans[day][2]["launch"])) for day in screen_days
            ], worker_memory_bytes=memory, shared=worker, priority=BACKGROUND,
                                    name="hand_launch_screens", speculative=True)
            batches.append(screens)
            # Full-throttle trims need no nominal trim, and only the throttle row reads
            # them, once the power-off trim has succeeded.
            full = None
            if "throttle_trim_change" in self.setup.quantities:
                full = submit_cases(_study_task, [
                    ("_full_trim", day, (phase, case, plans[day][1].get(case), plans[day][2][phase]))
                    for day, phase, case in cases
                ], worker_memory_bytes=avl_memory, shared=worker, priority=BACKGROUND, name="full_throttle_trims",
                    speculative=True)
                batches.append(full)
            solved, failure = trims.prefix()
            if failure is not None:
                day_index, case_index = position[cases[len(solved)]]
                failures.append(((day_index, 0, case_index, 0), failure))
            cruise_cases = []
            for key, ((pair, evidence, modes), *_) in zip(cases, solved):
                day, phase, case = key
                try:
                    model, nominal, speeds, _ = plans[day]
                    mass = nominal.get(case)
                    for mode in modes:
                        self.trim_contexts[day, phase, case, mode] = (
                            model, phase, speeds[phase], mass.mass_kg, mass.cg_xyz_m, mode,
                        )
                    for check, tag, row in evidence:
                        self.add(check, tag, row)
                    self.out.flights[day]["cases"][f"{case} {phase}"] = pair
                    if phase == "cruise":
                        self.cruise_lift_margin(day, case, pair["on"])
                        cruise_cases.append((key, mass, pair))
                except Exception as error:
                    failures.append(((position[key][0], 1, position[key][1], 0), error))
                    break
            critical = not failures
            finish_roll = None
            if critical and self.avl_pitch_authority:
                try:
                    started = self.start_finned_roll_checks(worker, avl_memory)
                except Exception as error:
                    failures.append(((2,), error))
                else:
                    if started is not None:
                        finish_roll, settings = started
                        batches.append(settings)
            cruise_tasks = [(key, ("_cruise_evidence", key[0], (key[2], mass, pair["off"], pair["on"])))
                            for key, mass, pair in cruise_cases if "deflection_deg" in pair["off"]]
            # The span loading solves the bare wing's finer mesh. Cruise evidence reads the trims' AVL states.
            cruise = self._background("cruise_evidence", worker, _case_worker_memory(
                self.setup.candidate.bare_airplane, MESH_CHECK_STRIPS), [task for _, task in cruise_tasks])
            batches.append(cruise)
            diagnostics = None
            if critical and self.defer_ll and not self.skip_ll:
                ll_cases, ll_tasks, ll_order = self._finned_ll_tasks()
                diagnostics = self._background("nominal_ll_diagnostics", worker, _case_worker_memory(
                    self.avl.airplane, MESH_CHECK_STRIPS), ll_tasks, ll_order)
                batches.append(diagnostics)
            if not failures:
                try:
                    if finish_roll is not None:
                        finish_roll()
                except Exception as error:
                    failures.append(((2,), error))
            if not failures:
                stall = self.stall_levels.get("warm", {})
                self.out.stall_measure = {level: stall.get(level, {}).get("v_stall_ms") for level in _LEVELS}
                self.out.stall_measure.update(
                    unit="m/s", station=stall.get("expected", {}).get("critical_station"),
                    status="bounded" if stall else "open",
                )
                try:
                    with stage("cg_scan"):
                        self.out.recommended_cg = self.recommend_cg()
                except Exception as error:
                    failures.append(((4,), error))
            # Add the evidence that ran beside the CG scan, in case order.
            if full is not None:
                for index, (key, ((pair, *_), *_)) in enumerate(zip(cases, solved)):
                    day, phase, case = key
                    try:
                        self._add_full_trim(day, phase, case, pair, lambda index=index: full.take(index)[0])
                    except Exception as error:
                        failures.append(((position[key][0], 0, position[key][1], 1), error))
                full.close()
            values, failure = cruise.prefix()
            if failure is not None:
                key = cruise_tasks[len(values)][0]
                failures.append(((position[key][0], 1, position[key][1], 1), failure))
            evidence = iter(values)
            for key, _, pair in cruise_cases:
                day, _, case = key
                tag = f"{day} {case} cruise"
                if "deflection_deg" in pair["off"]:
                    try:
                        _, rows, tracked = next(evidence)
                    except StopIteration:
                        break
                    # The endurance row holds the powered cruise sample itself, which
                    # also receives that case's LL diagnostics. A case worker returned a copy.
                    for row in rows.get("cruise_endurance", ()):
                        if "trim" in row:
                            row["trim"] = pair["on"]
                    self._add_journal(rows, tracked)
                    continue
                self.out.tracked["ll_elevon_roll"][tag] = open_row(pair["off"]["reason"])
                for check in ("lateral_directional", "lateral_modes", "cruise_endurance"):
                    self.add(check, tag, open_row(pair["off"]["reason"]))
            values, failure = screens.prefix()
            if failure is not None:
                failures.append(((list(plans).index(screen_days[len(values)]), 2), failure))
            for _, rows, tracked in values:
                self._add_journal(rows, tracked)
            if self.skip_ll:
                self._mark_ll_not_run()
            if diagnostics is not None:
                try:
                    self._attach_finned_ll(ll_cases, diagnostics.values())
                except Exception as error:
                    failures.append(((3,), error))
        finally:
            for batch in batches:
                batch.close()
        if failures:
            raise min(failures, key=lambda failure: failure[0])[1]
        if self.avl_pitch_authority:
            self.out.tracked["pitch_authority"]["lifting_line"] = (
                f"not run: {self.cross_check['reason']}" if self.skip_ll else
                pitch_cross_check_outcome(self.out.flights)["result"])
        self.out.checks = {key: _aggregate(rows, "Required flight evidence is missing")
                           for key, rows in self.rows.items() if key in self.setup.quantities}
        self.out.library_checks = {key: _aggregate(rows, "Cruise evidence is unavailable")
                                   for key, rows in self.library_rows.items()}
        self._report_held_coefficients()
        return self.out

    def _report_held_coefficients(self):
        """Name the checks whose operating points read propeller coefficients past the measured runs."""
        on, full = {}, {}
        for day, flight in self.out.flights.items():
            for key, pair in flight.get("cases", {}).items():
                for mode, sources in (("on", on), ("full", full)):
                    for path, table in _held_points(pair.get(mode)):
                        evidence = ".".join(("flight_evidence", day, "cases", key, mode, *map(str, path))), table
                        # Cruise evidence is tagged without its power mode.
                        tags = ([f"{day} {key} power on"] + [f"{day} {key}"] * key.endswith(" cruise")
                                if mode == "on" else [f"{day} {key}"])
                        sources.update(dict.fromkeys(tags, evidence))
        held = {}
        for results in (self.out.checks, self.out.library_checks):
            for key, verdict in results.items():
                powered = full if key == "throttle_trim_change" else on
                if points := _held_report(verdict.get("cases", ()), powered):
                    verdict["propeller_table_held"] = points
                    held[key] = points
        if on:
            # The scan's powered stations trim the same speeds at other CGs.
            held["recommended_cg"] = [_held_entry(case, *source) for case, source in on.items()
                                      if case.endswith(" power on")]
        if held:
            ids = self.setup.requirement_ids
            self.out.tracked["propeller_table_hold"] = dict(
                policy=self.power.table_above_range if self.power else None, checks=held)
            self.out.not_checked.append(
                "Propeller performance outside the table's measured runs (static at J = 0, wind-tunnel in forward "
                "flight): Ct and Cp follow the table's fit past them and are held above its overall RPM or "
                "Reynolds range in "
                + ", ".join("the recommended CG" if key == "recommended_cg" else f"{ids.get(key, '')} {key}".strip()
                            for key in held))


def run_hand_launch(setup, *, avl_command=None):
    return _Study(setup, avl_command=avl_command).run()
