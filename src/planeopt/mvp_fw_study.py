"""Hand-launch flying-wing study using check-based evaluator dispatch."""

from bisect import bisect_right
from contextlib import nullcontext
from dataclasses import dataclass, field
from math import isfinite

import numpy as np

from . import aero
from .mvp_flight import GRAVITY, ThrustInstallation, _forward_up
from .mvp_fw_avl import FlyingWingAVL, default_avl_command
from .mvp_runtime import active_runtime, map_cases, map_process_cases, reserved_case_worker, stage
from .mvp_fw_cg import CG_MUSTS, cg_interval
from .mvp_fw_checks import (
    full_roll_travel, mixing_travel_check, open_row, pitch_trim_check, roll_authority_check, span_loading,
    static_margin_check, wing_stall,
)
from .mvp_fw_flight import AVLTrimModel, MESH_CHECK_STRIPS, WING_LL_STRIPS, ll_comparison, ll_elevon_roll

CHECKS = (
    "static_margin_window", "pitch_trim_throw", "throttle_trim_change", "control_mixing_travel",
    "helix_angle", "lateral_directional", "stall_speed", "stall_location", "hand_launch_screen",
    "cruise_endurance", "lateral_modes",
)
_ERRORS = (ValueError, TypeError, RuntimeError, OSError, KeyError, np.linalg.LinAlgError)
_LEVELS = ("low", "expected", "high")
_CRUISE_CL_MAX_FRACTION = .70
_WING_TIP_RE_MIN = 90_000
_FIN_MEAN_RE_MIN = 60_000
_NOT_CHECKED = [
    "Propeller slipstream, disc normal force, transient hand-launch dynamics, and pack cold derating",
    "Fin, centre installation and hinge-gap drag in the stripped-main-wing viscous drag model",
    "W7 predicts first-section stall from main-wing lifting line with the tip-fin blend and fins omitted",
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


def _ll_report(airplane, atmosphere, installation, sample, *, same_geometry, travel, avl_authority):
    try:
        comparison = ll_comparison(airplane, atmosphere, installation, sample,
                                   same_geometry=same_geometry, travel=travel,
                                   ruled=same_geometry and avl_authority)
    except (*_ERRORS, ArithmeticError) as error:
        if not avl_authority:
            raise
        geometry = "full continuous wing and fins" if same_geometry else "bare main wing only"
        strips = (WING_LL_STRIPS, MESH_CHECK_STRIPS) if same_geometry else (WING_LL_STRIPS,)
        return dict(geometry=geometry, same_geometry=same_geometry, valid=False,
                    meshes=[dict(strips_per_interval=strip, valid=False, reason=str(error)) for strip in strips])
    if same_geometry:
        for mesh in comparison["meshes"]:
            for key, delta in (("deflection_deg", "deflection_delta_vs_avl_deg"),
                               ("static_margin", "static_margin_delta_vs_avl")):
                ll, avl = mesh.get(key), sample.get(key)
                if ll is not None and avl is not None and isfinite(ll) and isfinite(avl):
                    mesh.setdefault(delta, ll - avl)
    return comparison

def _finned_ll_diagnostics(task):
    labels, full, bare, atmosphere, installation, sample, travel = task
    with stage("ll_diagnostic_case", **labels):
        full_report = _ll_report(full, atmosphere, installation, sample, same_geometry=True,
                                 travel=travel, avl_authority=True)
        main_report = _ll_report(bare, atmosphere, installation, sample, same_geometry=False,
                                 travel=travel, avl_authority=True)
    return full_report, main_report


def _case_worker_memory(airplane, strips):
    return aero.lifting_line_worker_memory(airplane, strips) if active_runtime() else 256 * 1024**2


_STATION_STATE = (
    "avl_pitch_authority", "defer_ll", "full_roll_deg", "installation", "power", "power_gap",
    "travel", "travel_gap",
)


@dataclass(frozen=True)
class _StationSetup:
    """The setup fields a station trim reads in a spawned case worker."""

    quantities: dict
    avionics_power_w: object
    study: dict


def _station_pair_task(worker, task):
    study, models = worker
    cg_mm, physics, requests = task
    requests = {mode: (models[model], case, level) for mode, (model, case, level) in requests.items()}
    with stage("cg_station_pair", cg_mm=cg_mm) if cg_mm is not None else nullcontext():
        return study._station_pair(physics, requests)


class _Study:
    avl_pitch_authority = False

    def __init__(self, setup, *, avl_command=None):
        self.setup = setup
        self.avl_pitch_authority = bool(setup.candidate.fw_geometry.fin_rows)
        self.full_roll_deg = None
        self.pitch_cases = _pitch_cases(setup.inputs.cases)
        self.cg_musts = {key: setup.requirement_ids.get(key, identifier) for key, identifier in CG_MUSTS.items()}
        self.rows = {key: [] for key in CHECKS}
        self.library_rows = {"cruise_lift_margin": [], "tip_reynolds": []}
        self.out = HandLaunchResult(not_checked=list(_NOT_CHECKED))
        if self.avl_pitch_authority:
            self.out.tracked["pitch_authority"] = dict(
                solver="full-geometry AVL", applies_to=["W2", "W3", "W4 pitch", "W5", "recommended CG"],
                lifting_line="diagnostic comparison on reported flight cases",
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
        self.defer_ll = False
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

    def _precompute_stall(self, days):
        masses = self._stall_masses()
        tasks = []
        for name, atmosphere in days:
            try:
                tasks.extend(self._stall_tasks(name, atmosphere, masses))
            except _ERRORS as error:
                self.precomputed_stalls[name] = error
        memory = _case_worker_memory(self.setup.candidate.bare_airplane, MESH_CHECK_STRIPS)
        with stage("stall_batch"):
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

    def roll_row(self, model, sample, band, *, full_roll=None):
        try:
            return roll_authority_check(
                model, sample, self.thresholds("helix_angle"), self.travel, band,
                full_roll=full_roll, avl_authoritative=self.avl_pitch_authority,
            )
        except _ERRORS as error:
            return open_row(str(error))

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
                rows["helix_angle"] = (open_row("W4 command is unresolved") if self.full_roll_deg is None else
                                       self.roll_row(model, sample, band, full_roll=self.full_roll_deg))
        elif self.travel is not None and band is not None:
            rows["control_mixing_travel"] = mixing_travel_check(
                sample, self.travel, band, self.setup.study.get("full_roll_deg"),
            )
            if phase == "launch" and self.thresholds("helix_angle"):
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

    def finish_finned_roll_checks(self):
        """Fix the W4 command once, before testing launch and the installed CG range."""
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
                samples.append((phase, tag, model, sample, available))
                continue
            self.add("control_mixing_travel", tag, gap)
            self.add("helix_angle", tag, open_row(f"W4 command is unresolved. {gap['reason']}"))
            return
        if not samples:
            return
        self.full_roll_deg = max(0., min(available for *_, available in samples))
        for phase, tag, model, sample, _ in samples:
            self.add("control_mixing_travel", tag, mixing_travel_check(
                sample, self.travel, band, self.full_roll_deg, avl_authoritative=True,
            ))
            if phase == "launch" and self.thresholds("helix_angle"):
                self.add("helix_angle", tag, self.roll_row(model, sample, band, full_roll=self.full_roll_deg))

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

    def _complete_finned_ll(self):
        bare = self.setup.candidate.bare_airplane
        pending, samples = [], []
        for key in self.required_trim_cases():
            if key not in self.trim_contexts:
                continue
            day, phase, case, mode = key
            model, *_ = self.trim_contexts[key]
            sample = self.out.flights[day]["cases"][f"{case} {phase}"][mode]
            labels = dict(day=day, phase=phase, case=case, power=mode,
                          speed_ms=sample["speed_ms"], variation="expected")
            pending.append((labels, model.airplane, bare, model.atmosphere, self.installation, sample, self.travel))
            samples.append(sample)
        memory = _case_worker_memory(self.avl.airplane, MESH_CHECK_STRIPS)
        with stage("nominal_ll_diagnostics"):
            comparisons = map_process_cases(_finned_ll_diagnostics, pending, worker_memory_bytes=memory)
        for sample, (full, main) in zip(samples, comparisons, strict=True):
            sample["ll_full"], sample["ll_main"] = full, main

    def _station_plan(self, cg_x, mass_tracks):
        """Return a station's independent OFF→ON pairs and its ordered assembly.

        Each pair is its physics and the model, case and mass level of every
        requested power mode.
        """
        checks = {key: [] for key in CG_MUSTS}
        cruise = {}
        requests = {}
        ordered_rows = []
        stations = {}
        for level, track in mass_tracks.items():
            split = bisect_right([mass.cg_xyz_m[0] for mass in track], cg_x)
            index = max(1, min(split, len(track) - 1))
            forward, aft = track[index - 1:index + 1]
            cg_forward, cg_aft = forward.cg_xyz_m, aft.cg_xyz_m
            fraction = (cg_x - cg_forward[0]) / (cg_aft[0] - cg_forward[0])
            cg = (cg_x, *(a + fraction * (b - a) for a, b in zip(cg_forward[1:], cg_aft[1:], strict=True)))
            stations[level] = forward.mass_kg, cg
        for (day, phase, case, mode), (model, _, speed, _, _, _) in self.trim_contexts.items():
            applicable = tuple(key for key in checks if key != "helix_angle" or phase == "launch")
            for level, (mass, cg) in stations.items():
                actual_speed = self.launch_speeds[day][level] if phase == "launch" else speed
                key = day, phase, actual_speed, mass, cg, mode
                tag = f"{day} {case} {phase} power {mode} [{level} mass]"
                requests.setdefault(key, (model, case, level))
                ordered_rows.append((key, applicable, level, tag))
        pairs = {}
        for key, request in requests.items():
            pairs.setdefault(key[:-1], {})[key[-1]] = request

        def assemble(samples):
            for key, applicable, level, tag in ordered_rows:
                _, phase, _, _, _, mode = key
                try:
                    if key not in samples:
                        seed = samples[(*key[:-1], "off")][0] if mode == "on" else None
                        samples[key] = self._station_case(key, *requests[key], seed)
                    value = samples[key]
                    if isinstance(value, Exception):
                        raise value
                    sample, rows = value
                except _ERRORS as error:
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

        return tuple(pairs.items()), assemble

    def _station_case(self, key, model, case, level, seed):
        day, phase, speed, mass, cg, mode = key
        if phase != "launch" and speed <= self.stall_levels[day][level]["v_stall_ms"]:
            raise ValueError(f"{phase.capitalize()} speed is below estimated first-section stall")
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

    def _station_worker(self):
        """Copy the state a station trim reads, for a spawned case worker."""
        worker = type(self).__new__(type(self))
        worker.__dict__.update({name: value for name, value in self.__dict__.items() if name in _STATION_STATE})
        worker.setup = _StationSetup(self.setup.quantities, self.setup.avionics_power_w, self.setup.study)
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
        order = sorted(range(len(tasks)), key=lambda index: tasks[index][1][1] != "launch")
        solved = map_process_cases(_station_pair_task, [tasks[index] for index in order],
                                   worker_memory_bytes=memory, shared=(self._station_worker(), models))
        results = [None] * len(tasks)
        for index, pair in zip(order, solved, strict=True):
            results[index] = pair
        return results

    def station_checks(self, cg_x, mass_tracks):
        """Re-trim every prescribed day, phase, power mode and mass level at an installed CG."""
        pairs, assemble = self._station_plan(cg_x, mass_tracks)
        runtime = active_runtime()
        samples = {}
        if self.avl_pitch_authority and runtime and runtime.cpu_limit > 1 and not reserved_case_worker():
            memory = _case_worker_memory(self.setup.candidate.bare_airplane, WING_LL_STRIPS)
            for pair in self._solve_station_pairs([(None, *pair) for pair in pairs], memory):
                samples.update(pair)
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

        wing = self.setup.candidate.bare_airplane.wings[0]
        root_le = float(wing.xsecs[0].xyz_le[0])
        root_te = float(wing._compute_xyz_te_of_WingXSec(0)[0])
        mass_tracks = {}
        domain = {}
        cases = self.pitch_cases["cruise"]
        for level in _LEVELS:
            track = tuple(self.setup.mass(case, 0, level, None) for case in cases)
            if any(mass.cg_xyz_m is None or not mass.mass_kg or mass.mass_kg != track[0].mass_kg
                   for mass in track):
                return {**unavailable, "reason": f"Installed CG travel is unresolved for {level} mass"}
            xs = [mass.cg_xyz_m[0] for mass in track]
            if any(a >= b for a, b in zip(xs, xs[1:])):
                return {**unavailable, "reason": f"Installed CG travel is unordered for {level} mass"}
            mass_tracks[level] = track
            stations = {name: 1000 * (x - root_le) for name, x in zip(cases, xs, strict=True)}
            domain[level] = dict(forward_mm=stations[cases[0]], aft_mm=stations[cases[-1]],
                                 pack_case_cg_mm=stations)
        low = max(track[0].cg_xyz_m[0] for track in mass_tracks.values())
        high = min(track[-1].cg_xyz_m[0] for track in mass_tracks.values())
        plane = self.setup.candidate.bare_airplane
        strips = WING_LL_STRIPS if self.avl_pitch_authority else MESH_CHECK_STRIPS
        memory = _case_worker_memory(plane, strips)
        # Coarse and reported stations share pair batches. Without AVL authority a station
        # carries its own LL diagnostics and keeps the per-station batch.
        coarse_checks = (
            (lambda stations: self._coarse_station_checks(stations, mass_tracks, root_le, memory))
            if self.avl_pitch_authority else None
        )
        return cg_interval(lambda x: self.station_checks(x, mass_tracks), low, high, root_le, root_te,
                           domain=domain, must_ids=self.cg_musts, worker_memory_bytes=memory,
                           coarse_checks=coarse_checks)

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
        if speed is not None:
            screens["launch_speed"] = _checked(speed, limits["launch_speed_max"], floor=False,
                                               units="m/s", name="Launch speed", speed_ms=speed)
        try:
            static = self.power_point(0., model.atmosphere)
            thrust = sum(static["motor_thrusts_n"])
            ratio = thrust / (mass.mass_kg * GRAVITY)
            screens["thrust_to_weight"] = _checked(ratio, limits["thrust_to_weight_min"], floor=True,
                                                    units="ratio", name="Static thrust-to-weight", static_power=static)
        except _ERRORS as error:
            screens["thrust_to_weight"] = open_row(str(error))
        try:
            point = self.power_point(speed, model.atmosphere)
            if mass.cg_xyz_m is None or mass.mass_kg is None:
                raise ValueError("Mass and installed CG are needed for climb trim")
            climb = model.trim(speed, mass.mass_kg, mass.cg_xyz_m, point["motor_thrusts_n"], climb=True)
            angle_limit = self.setup.study.get("climb_angle_max_deg")
            if self.travel is None:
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
                        units="deg", margin=min(pitch - minimum, maximum - pitch),
                        travel_range_deg=[minimum, maximum], climb=climb, full_power=point,
                    )
                else:
                    screens["climb_rate"] = _checked(climb["climb_rate_ms"], limits["climb_rate_min"], floor=True,
                                                      units="m/s", name="Full-throttle climb rate",
                                                      climb=climb, full_power=point)
        except _ERRORS as error:
            screens["climb_rate"] = open_row(str(error))
        self.add("hand_launch_screen", day, open_row("Hand-launch screening requires designer approval",
                                                     screens=screens))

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

    def day(self, day, atmosphere):
        setup = self.setup
        model = AVLTrimModel(self.avl, self.avl.airplane, atmosphere, self.installation,
                             drag_airplane=setup.candidate.bare_airplane, travel=self.travel)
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
        def solve(task):
            phase, case = task
            return self.flight_case(day, atmosphere, model, speeds, launch, phase, case, nominal.get(case))

        tasks = [(phase, case) for phase, cases in self.pitch_cases.items() for case in cases]
        memory = _case_worker_memory(self.avl.airplane, MESH_CHECK_STRIPS)
        for phase, case, pair, evidence, contexts in map_cases(solve, tasks, worker_memory_bytes=memory):
            mass = nominal.get(case)
            self.trim_contexts.update(contexts)
            for check, tag, row in evidence:
                self.add(check, tag, row)
            self.out.flights[day]["cases"][f"{case} {phase}"] = pair
            if phase == "cruise":
                self.cruise_lift_margin(day, case, pair["on"])
                if "deflection_deg" in pair["off"]:
                    self.cruise(day, case, model, mass, pair["off"], pair["on"])
                else:
                    self.out.tracked["ll_elevon_roll"][f"{day} {case} cruise"] = open_row(
                        pair["off"]["reason"],
                    )
                    for check in ("lateral_directional", "lateral_modes", "cruise_endurance"):
                        self.add(check, f"{day} {case} cruise", open_row(pair["off"]["reason"]))
        forward_case, = self.pitch_cases["launch"]
        if forward_case in nominal:
            self.hand_launch(day, model, nominal[forward_case], launch_speed)

    def flight_case(self, day, atmosphere, model, speeds, launch, phase, case, mass):
        speed = speeds[phase]
        pair, evidence, contexts = {}, [], {}
        for mode in ("off", "on"):
            tag = f"{day} {case} {phase} power {mode}"
            try:
                if mass is None or mass.cg_xyz_m is None or mass.mass_kg is None:
                    raise ValueError("Workbook mass and CG are incomplete")
                if speed is None or not isfinite(speed) or speed <= 0:
                    raise ValueError(f"{phase.capitalize()} speed is unavailable")
                if phase != "launch" and launch is not None and speed <= launch["v_stall_ms"]:
                    raise ValueError(f"{phase.capitalize()} speed is below estimated first-section stall")
                if phase == "fast" and speeds["cruise"] is not None and speed < speeds["cruise"]:
                    raise ValueError("Fastest study speed is below cruise")
                args = model, phase, speed, mass.mass_kg, mass.cg_xyz_m, mode
                off = pair.get("off", {})
                with stage("trim_case", day=day, phase=phase, case=case, power=mode,
                           speed_ms=speed, variation="expected"):
                    sample, rows = self.trim_at(*args, seed=off if "deflection_deg" in off else None)
                contexts[day, phase, case, mode] = args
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
        tag = f"{day} {case} {phase}"
        if "throttle_trim_change" in self.setup.quantities:
            try:
                if "deflection_deg" not in pair["off"]:
                    raise ValueError(pair["off"]["reason"])
                full = self.power_point(speed, atmosphere)
                with (stage("trim_case", day=day, phase=phase, case=case, power="full",
                            speed_ms=speed, variation="expected"), stage("avl_trim")):
                    sample = model.trim(speed, mass.mass_kg, mass.cg_xyz_m, full["motor_thrusts_n"])
                pair["full"] = {**sample, "power": full}
                change = sample["deflection_deg"] - pair["off"]["deflection_deg"]
                evidence.append(("throttle_trim_change", tag, dict(
                    status="pass", reason=f"OFF to full throttle changes AVL trim by {change:+.2f}°",
                    margin=None, change_deg=change, basis="fixed speed and altitude, axial force free",
                )))
            except _ERRORS as error:
                pair["full"] = {"reason": str(error)}
                evidence.append(("throttle_trim_change", tag, open_row(str(error))))
        return phase, case, pair, evidence, contexts

    def run(self):
        # The shared setup exposes two atmosphere slots. Label and select the
        # warmer by physical temperature even when the design day is cold.
        ordered = sorted((self.setup.design_atmosphere, self.setup.warm_atmosphere),
                         key=lambda atmosphere: -atmosphere.temperature_k)
        days = list(zip(("warm", "cold"), ordered, strict=True))
        self.warm_day = "warm"
        if active_runtime():
            self.defer_ll = self.avl_pitch_authority
            self._precompute_stall(days)
        for name, atmosphere in days:
            with stage("flight_day", day=name):
                self.day(name, atmosphere)
        if self.avl_pitch_authority:
            self.finish_finned_roll_checks()
            if self.defer_ll:
                self._complete_finned_ll()
        self.out.checks = {key: _aggregate(rows, "Required flight evidence is missing")
                           for key, rows in self.rows.items() if key in self.setup.quantities}
        stall = self.stall_levels.get("warm", {})
        self.out.stall_measure = {level: stall.get(level, {}).get("v_stall_ms") for level in _LEVELS}
        self.out.stall_measure.update(
            unit="m/s", station=stall.get("expected", {}).get("critical_station"),
            status="bounded" if stall else "open",
        )
        with stage("cg_scan"):
            self.out.recommended_cg = self.recommend_cg()
        self.out.library_checks = {key: _aggregate(rows, "Cruise evidence is unavailable")
                                   for key, rows in self.library_rows.items()}
        return self.out


def run_hand_launch(setup, *, avl_command=None):
    return _Study(setup, avl_command=avl_command).run()
