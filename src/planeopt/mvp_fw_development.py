"""Initial flying-wing development evidence and explicitly selected investigations."""

from copy import copy
from functools import cache
from math import isfinite
from time import perf_counter

from .aero import MVP_SECTION_FACTOR
from . import mvp_fw_development_checks as checks
from .mvp_fw_checks import full_roll_travel, mixing_travel_check, open_row, roll_settings
from .mvp_fw_development_catalog import (
    CATEGORIES, DAYS, LIBRARY_CRITERIA, condition_case, investigation_catalog, summarize_category, validate_selections,
)
from .mvp_fw_development_plan import DevelopmentGraph, Job, skipped, unavailable
from .mvp_fw_flight import MESH_CHECK_STRIPS
from .mvp_fw_screen import (
    WARM_STALL_ID, finish_cg_screen, make_stall_guard, plan_cg_screen, submit_cg_stations, submit_warm_stall,
)
from .mvp_fw_study import _ERRORS, _LEVELS, _Study, _case_worker_memory, _stall_estimate
from .mvp_runtime import BACKGROUND, TaskResult, active_runtime, stage


_METHOD_STALL = "direct stock neutral-elevon bare-wing first-section stall"
_METHOD_TRIM = "direct full-geometry AVL trim"
_METHOD_ROLL = "direct full-geometry AVL signed-helix solve"
_METHOD_GEOMETRY = "bound light-export geometry and workbook"
_LOCAL_CASE = "all"


def _finite_xyz(xyz):
    return xyz is not None and len(xyz) == 3 and all(isfinite(value) for value in xyz)


def _details(result):
    return result.value if result.status == "completed" and result.error is None else None


def _limits(study, criterion):
    if criterion == "cruise_lift_margin":
        return {"fraction_max": checks._CRUISE_CL_MAX_FRACTION}
    if criterion in LIBRARY_CRITERIA:
        return {}
    return study.setup.quantities.get(criterion)


def _requirement(study, criterion):
    return dict(criterion=criterion, requirement_id=study.setup.requirement_ids.get(criterion),
                declaration=("library" if criterion in LIBRARY_CRITERIA else
                             "declared" if criterion in study.setup.quantities else "undeclared"),
                thresholds=_limits(study, criterion))


class _Development:
    def __init__(self, prepared, runtime, requests):
        self.prepared = prepared
        self.setup = copy(prepared.setup)
        self.setup.mass = cache(prepared.setup.mass)
        self.study = _Study(self.setup, avl_command=prepared.avl_command)
        self.study.defer_ll = True
        self.days = self.study.atmospheres()
        self.models = {day: self.study.trim_model(atmosphere) for day, atmosphere in self.days.items()}
        self.worker = self.study._station_worker(geometry=False), self.models
        self.avl_memory = _case_worker_memory(None, None, self.study.avl.airplane)
        self.trim_memory = self.study._trim_memory()
        self.stall_memory = _case_worker_memory(self.setup.candidate.bare_airplane, MESH_CHECK_STRIPS)
        self.runtime = runtime
        self.graph = DevelopmentGraph(runtime)
        self.catalog = investigation_catalog(prepared, self.study)
        self.requests = requests
        self.forward, = self.study.pitch_cases["launch"]
        self.explicit = [] if requests is None else [
            (request["id"], case_id) for request in requests for case_id in request["cases"]
        ]
        cases = {item["id"]: {case["id"]: case for case in item["cases"]} for item in self.catalog}
        self.selected = [(identifier, cases[identifier][case]) for identifier, case in self.explicit]
        self.full_days = self._full_stall_days()
        self.stall_keys = {}
        self.trim_keys = {}
        self.local_travel_keys = {}
        self.selection_tasks = {}
        self.grid = None
        self.grid_guard = None
        self.grid_aliases = {}
        self.grid_dispatched = set()
        self.grid_reason = None
        self.evidence = {key: [] for key in CATEGORIES}
        self.extra_gaps = {key: [] for key in CATEGORIES}
        self._installed = None

    def _full_stall_days(self):
        levels = {day: set() for day in DAYS}
        for identifier, case in self.selected:
            levels[case["day"]].add(case["mass_level"])
            if identifier == "roll":
                for day in DAYS:
                    levels[day].add("expected")
        return {day for day, requested in levels.items() if requested == set(_LEVELS)}

    def _value(self, key):
        return _details(self.graph.results[key])

    def _reason(self, key):
        return unavailable(self.graph.results[key])

    def _mass(self, case, level="expected"):
        return self.setup.mass(case, 0, level, None)

    def _case(self, day, phase, case, mode):
        return condition_case(day, phase, case, mode, self.setup.study)

    def _condition(self, case, *, sample=None, mass=None, speed=None, trim_basis=None, extras=None):
        result = {key: value for key, value in case.items() if key != "id"}
        if (day := case.get("day")) in self.days:
            result["atmosphere"] = self.days[day].provenance()
        if mass is None and case.get("workbook_case") is not None:
            mass = self._mass(case["workbook_case"], case["mass_level"])
        if mass is not None:
            result.update(mass_kg=mass.mass_kg, cg_xyz_m=mass.cg_xyz_m, inertia_kg_m2=mass.inertia_kg_m2)
        if sample is not None:
            result.update(speed_ms=sample.get("speed_ms", speed), mass_kg=sample.get("mass_kg", result.get("mass_kg")),
                          cg_xyz_m=sample.get("cg_xyz_m", result.get("cg_xyz_m")),
                          motor_forces_xyz_n=sample.get("motor_forces_xyz_n"))
        elif speed is not None:
            result["speed_ms"] = speed
        if trim_basis is not None:
            result["trim_basis"] = trim_basis
        if extras:
            result.update(extras)
        return result

    def _add_evidence(self, category, criterion, case_id, condition, method, row, sources=(), *,
                      coverage=None, state=None, detail=None, evidence_role="assessment", stall_guard_dependencies=None):
        specification = _requirement(self.study, criterion)
        sources = list(dict.fromkeys(sources))
        outcome = row["status"]
        if specification["declaration"] == "undeclared":
            row = {**row, "status": "open", "reason": f"Criterion {criterion} is undeclared. {row['reason']}"}
            outcome = "open"
        if coverage is None:
            coverage = "screened" if outcome != "open" or row.get("evidence_resolved") is True else "partial"
        if state is None:
            task_states = {self.graph.results[key].status for key in sources}
            if "interrupted" in task_states:
                state = "interrupted"
            elif "unstarted" in task_states:
                state = "unstarted"
            elif any(self.graph.results[key].error for key in sources):
                state = "unavailable" if not detail else "direct"
            else:
                state = "direct" if coverage == "screened" else "unavailable"
        direct = row.get("evidence_resolved", state == "direct")
        entry = dict(**specification, category=category, case_id=case_id, condition=condition, method=method,
                     state=state, coverage=coverage, outcome=outcome, evidence_resolved=direct,
                     evidence_role=evidence_role,
                     units=row.get("units"), margin=row.get("margin"), row=row, task_ids=sources)
        if detail is not None:
            entry["detail"] = detail
        if stall_guard_dependencies:
            entry["stall_guard_dependencies"] = stall_guard_dependencies
        self.evidence[category].append(entry)
        return entry

    def _stall_mass(self, level):
        values = [self._mass(name, level).mass_kg for name in self.setup.mass_cases]
        return max(values) if values and all(value is not None for value in values) else None

    def stall_task(self, day, level):
        pair = day, level
        if pair in self.stall_keys:
            return self.stall_keys[pair]
        if self.grid is not None and pair == ("warm", "expected"):
            if self.grid.stall_task is None:
                key = self.graph.add(WARM_STALL_ID, lambda: TaskResult(
                    "completed", error=ValueError(self.grid.stall_error or "Expected stall task is unavailable")))
            else:
                key = self.graph.add(WARM_STALL_ID,
                                     external=lambda: submit_warm_stall(self.study, self.grid, self.prepared))
        else:
            def prepare():
                try:
                    tasks = self.study._stall_tasks(day, self.days[day], {name: self._stall_mass(name) for name in _LEVELS})
                except _ERRORS as error:
                    return TaskResult("completed", error=error)
                task = next(item for item in tasks if item[1] == level)
                return Job(_stall_estimate, task, self.stall_memory)
            key = self.graph.add(f"stall/{day}/{level}", prepare)
        self.stall_keys[pair] = key
        return key

    def stall_value(self, key):
        value = self._value(key)
        if value is None:
            return None, self._reason(key)
        if key == WARM_STALL_ID:
            sample = value["sample"]
        else:
            _, sample = value
        if isinstance(sample, Exception):
            return None, str(sample)
        if not isinstance(sample, dict):
            return None, "First-section stall sample is malformed"
        speed = sample.get("v_stall_ms")
        if not checks.positive(speed):
            return None, "First-section stall speed is non-finite or nonpositive"
        return sample, None

    def guard_task(self, day):
        expected = self.stall_task(day, "expected")
        if day not in self.full_days:
            return expected
        masses = {level: self.stall_task(day, level) for level in _LEVELS}

        def prepare():
            samples = {}
            for level, key in masses.items():
                sample, reason = self.stall_value(key)
                if reason:
                    result = self.graph.results[key]
                    state = result.status if result.status in {"unstarted", "interrupted"} else "completed"
                    return TaskResult(state, error=ValueError(f"{day} {level} W7: {reason}"))
                samples[level] = sample
            return samples

        return self.graph.add(f"stall/{day}/full-day", prepare,
                              {key: "Complete required W7 roster before releasing this day's dependent work"
                               for key in masses.values()})

    def guarded_stall(self, day, key):
        if day not in self.full_days:
            return self.stall_value(key)
        results = self._value(key)
        return (results["expected"], None) if results is not None else (None, self._reason(key))

    def speed(self, day, phase, guard):
        stall, reason = self.guarded_stall(day, guard)
        stall_speed = stall["v_stall_ms"] if stall else None
        if phase == "launch":
            speed = self.setup.launch_to_stall * stall_speed if stall_speed is not None else None
        else:
            speed = self.setup.study.get(f"{phase}_speed_ms")
        return speed, reason or checks.compare_speed(speed, stall_speed, phase, self.setup.study.get("cruise_speed_ms"))

    def trim_task(self, day, phase, case, mode):
        identity = day, phase, case, mode
        if identity in self.trim_keys:
            return self.trim_keys[identity]
        label = self._case(*identity)["id"]
        guard = self.guard_task(day)
        dependencies = {guard: f"Matching W7 controls {phase} speed validity"}
        off = None
        if mode != "off":
            off = self.trim_task(day, phase, case, "off")
            dependencies[off] = ("Matching OFF seed for level powered equilibrium" if mode == "on" else
                                 "Matching OFF trim for the full-throttle change")

        def prepare():
            speed, reason = self.speed(day, phase, guard)
            mass = self._mass(case)
            if reason:
                return skipped(reason)
            if not checks.positive(mass.mass_kg) or not _finite_xyz(mass.cg_xyz_m):
                return skipped("Workbook mass and CG are incomplete")
            seed = None
            if off is not None:
                off_result = self._value(off)
                if off_result is None:
                    return skipped(f"Matching OFF trim is unavailable. {self._reason(off)}")
                seed, _ = off_result
            if mode in {"on", "full"} and self.study.power is None:
                return skipped(self.study.power_gap or "Installed power model is unavailable")
            task = day, phase, case, mode, mass, speed, seed
            signature = "trim", day, mode, speed, mass.mass_kg, tuple(mass.cg_xyz_m)
            return Job(checks.trim, task, self.trim_memory if mode == "on" else self.avl_memory,
                       self.worker, signature=signature)

        key = self.graph.add(f"trim/{label}", prepare, dependencies)
        self.trim_keys[identity] = key
        return key

    def cruise_task(self, case):
        day, name = case["day"], case["workbook_case"]
        off = self.trim_task(day, "cruise", name, "off")
        on = self.trim_task(day, "cruise", name, "on")
        dependencies = {off: "Matching OFF trim and lateral fallback", on: "Preferred level powered cruise basis"}

        def prepare():
            off_value, on_value = self._value(off), self._value(on)
            return Job(checks.cruise_checks,
                       (day, name, self._mass(name), off_value[0] if off_value else {},
                        on_value[0] if on_value else {}, self._reason(off) if not off_value else None,
                        self._reason(on) if not on_value else None),
                       self.avl_memory, self.worker)

        return self.graph.add(f"cruise/{case['id']}", prepare, dependencies)

    def launch_tasks(self, case, *, climb):
        day, name = case["day"], case["workbook_case"]
        guard = self.guard_task(day)

        def prepare_static():
            return Job(checks.launch_static, (day, self._mass(name)), self.avl_memory, self.worker)

        static = self.graph.add(f"launch/{day}/static", prepare_static)

        def prepare_speed():
            speed, reason = self.speed(day, "launch", guard)
            limits = self.study.thresholds("hand_launch_screen")
            if not limits:
                return open_row("Launch speed criterion is undeclared", value=speed, units="m/s")
            return checks.launch_speed_row(limits, speed, reason)

        speed = self.graph.add(f"launch/{day}/speed", prepare_speed, {guard: "Matching W7 provides launch speed"})
        if not climb:
            return static, speed

        def prepare_climb():
            launch_speed, reason = self.speed(day, "launch", guard)
            if reason:
                return skipped(reason)
            if "hand_launch_screen" not in self.setup.quantities:
                return skipped("The hand-launch climb criterion is undeclared")
            static_row = self._value(static)
            point = static_row.get("static_power") if static_row else None
            static_error = self._reason(static) if static_row is None else static_row.get("reason")
            mass = self._mass(name)
            if not checks.positive(mass.mass_kg) or not _finite_xyz(mass.cg_xyz_m):
                return skipped("Installed mass and CG are required for climb trim")
            return Job(checks.launch_climb, (day, mass, launch_speed, point, static_error if point is None else None),
                       self.trim_memory, self.worker)

        work = self.graph.add(f"launch/{day}/climb", prepare_climb,
                              {guard: "Matching W7 provides climb speed",
                               static: "Reuse the static power point in the production launch screen"})
        return static, speed, work

    def local_roll_tasks(self):
        case = self._case("warm", "launch", self.forward, "off")
        trim_key = self.trim_task("warm", "launch", self.forward, "off")
        target = self.study.thresholds("helix_angle").get("wingtip_helix_min")
        if target is None or not 0 < target < .10:
            return trim_key, ()

        def make_job(helix):
            def prepare():
                value = self._value(trim_key)
                if value is None:
                    return skipped(self._reason(trim_key))
                return Job(checks.zero_roll, ("warm", value[0], helix), self.avl_memory, self.worker)
            return prepare

        probes = tuple(self.graph.add(f"roll-probe/{case['id']}/{sign}", make_job(sign * target),
                                      {trim_key: "Nominal warm forward launch lift and pitch"})
                       for sign in (-1, 1))
        return trim_key, probes

    def local_travel_task(self, identity):
        trim = self.trim_task(*identity)
        case = self._case(*identity)
        band = self.study.thresholds("pitch_trim_throw").get("pitch_trim_band")

        def prepare():
            value = self._value(trim)
            if value is None:
                return skipped(self._reason(trim))
            try:
                return full_roll_travel(value[0], self.study.travel, band)
            except _ERRORS as error:
                return skipped(self.study.travel_gap or str(error))

        key = self.graph.add(f"w4-local/{case['id']}", prepare,
                             {trim: "The signed trim supplies the two local pitch-band edges"})
        self.local_travel_keys[identity] = key
        return key

    def full_roll_task(self):
        roster = [(identity, self.trim_task(*identity)) for identity in self.study.required_trim_cases()]

        def prepare():
            rows = []
            for identity, key in roster:
                value = self._value(key)
                if value is None:
                    rows.append((identity, key, None, self._reason(key)))
                else:
                    try:
                        travel = full_roll_travel(value[0], self.study.travel,
                                                  self.study.thresholds("pitch_trim_throw").get("pitch_trim_band"))
                    except _ERRORS as error:
                        rows.append((identity, key, None, self.study.travel_gap or str(error)))
                    else:
                        rows.append((identity, key, travel, None))
            gap = any(row[2] is None for row in rows)
            source = min(rows, key=lambda row: row[2]) if rows and not gap else None
            return rows, source

        return self.graph.add("roll/w4-roster", prepare, {key: "Nominal OFF/ON pitch required by the W4 roster"
                                                         for _, key in roster})

    def roll_tasks(self, case):
        day, name, mode = case["day"], case["workbook_case"], case["power_mode"]
        trim_key = self.trim_task(day, "launch", name, mode)
        roster = self.full_roll_task()
        band = self.study.thresholds("pitch_trim_throw").get("pitch_trim_band")
        target = self.study.thresholds("helix_angle").get("wingtip_helix_min")
        if target is None or not 0 < target < .10:
            return roster, trim_key

        def make_job(index):
            def prepare():
                _, source = self._value(roster)
                if source is None:
                    return skipped("The required W4 nominal trim roster is incomplete")
                sample, _ = self._value(trim_key)
                settings = roll_settings(sample, self.study.thresholds("helix_angle"), self.study.travel, band,
                                         full_roll=max(0., source[2]))
                setting = settings[index]
                signature = ("roll", day, sample["speed_ms"], tuple(sample["cg_xyz_m"]), sample["aircraft_cl"],
                             *setting)
                return Job(checks.direct_roll, (day, sample, setting), self.avl_memory, self.worker,
                           signature=signature)
            return prepare

        settings = tuple(self.graph.add(f"roll/{case['id']}/{index}", make_job(index),
                                        {roster: "The common W4 command caps every signed launch setting",
                                         trim_key: "The chosen launch trim supplies matched lift and nominal pitch"})
                         for index in range(6))
        return roster, trim_key, *settings

    def _build_grid(self):
        if self.requests is None or any(identifier == "cg_grid" for identifier, _ in self.selected):
            self.grid = plan_cg_screen(self.study)

    def _launch_case(self, day):
        return {**self._case(day, "launch", self.forward, "full"), "id": day}

    def _build_initial(self):
        stall = self.stall_task("warm", "expected")
        self.graph.require(stall, "Initial W7 and P1")
        self.graph.require(self.graph.add("geometry/installed", self._installation_report), "Initial geometry and mass")
        source = (self.setup.candidate, self.setup.inputs, self.prepared.catalog, self.setup.quantities,
                  self.prepared.input_hashes)
        self.graph.require(self.graph.add("geometry/packaging", lambda: Job(
            checks.geometry_checks, None, self.avl_memory, source,
        )), "Initial print, spar and clearance evidence")
        for day, atmosphere in self.days.items():
            def reynolds(day=day, atmosphere=atmosphere):
                self.study.library_rows["tip_reynolds"] = []
                self.study.tip_reynolds(day, atmosphere, self.setup.study.get("cruise_speed_ms"))
                return self.study.library_rows["tip_reynolds"]

            self.graph.require(self.graph.add(f"geometry/reynolds/{day}", reynolds), "Initial W1 Reynolds checks")
        for key in self.launch_tasks(self._launch_case("warm"), climb=False):
            self.graph.require(key, "Initial W10")
        cruise = self._case("warm", "cruise", self.forward, "on")
        self.graph.require(self.cruise_task(cruise), "Initial W2/W3, W6, W11 lift and W12")
        trim_key, probes = self.local_roll_tasks()
        self.graph.require(trim_key, "Initial W5 launch anchor")
        for phase, mode in (("cruise", "off"), ("cruise", "on"), ("launch", "off")):
            self.graph.require(self.local_travel_task(("warm", phase, self.forward, mode)), "Initial W4 local travel")
        for key in probes:
            self.graph.require(key, "Initial W5 local direct roll response")
        self.grid_reason = "Initial guarded CG grid"
        self.graph.require(self.guard_task("warm"), self.grid_reason)

    def _build_investigation(self):
        for identifier, case in self.selected:
            day = case["day"]
            if identifier == "stall":
                keys = (self.stall_task(day, case["mass_level"]),)
                if day in self.full_days:
                    keys = (*keys, self.guard_task(day))
            elif identifier == "trim":
                keys = (self.trim_task(day, case["phase"], case["workbook_case"], case["power_mode"]),)
            elif identifier == "roll":
                keys = self.roll_tasks(case)
            elif identifier == "cruise":
                keys = (self.cruise_task(case),)
            elif identifier == "launch":
                keys = self.launch_tasks(case, climb=True)
            elif identifier == "cg_grid":
                self.grid_reason = f"cg_grid {case['id']}"
                keys = (self.guard_task("warm"),)
            else:
                raise RuntimeError(f"Unexpected investigation {identifier!r}")
            self.selection_tasks[identifier, case["id"]] = keys
            for key in keys:
                self.graph.require(key, f"{identifier} {case['id']}")

    def _grid_alias_candidates(self):
        aliases = {}
        for (day, phase, case, mode), key in self.trim_keys.items():
            if (day, phase, mode) != ("warm", "cruise", "off"):
                continue
            mass = self._mass(case)
            if mass.cg_xyz_m is None:
                continue
            for station in self.grid.stations:
                if station.mass_kg == mass.mass_kg and station.cg_xyz_m == tuple(mass.cg_xyz_m):
                    aliases.setdefault(station.id, key)
        return aliases

    def _submit_grid_batch(self, dependencies, exclude):
        ids = tuple(station.id for station in self.grid.stations if station.id not in exclude)
        if ids:
            self.graph.add_external_batch(ids, dependencies, lambda: submit_cg_stations(
                self.study, self.grid, exclude=exclude, priority=BACKGROUND,
            ), self.grid_reason)
            self.grid_dispatched.update(ids)

    def _queue_grid(self):
        if self.grid is None or self.grid_guard is not None:
            return
        prerequisite = self.guard_task("warm")
        dependencies = {prerequisite: "Same-request warm W7 determines whether direct station rows are admissible"}
        aliases = self._grid_alias_candidates()
        if prerequisite not in self.graph.results:
            if self.runtime.cpu_limit > 1 and "warm" not in self.full_days and not self.grid_dispatched:
                self._submit_grid_batch(dependencies, aliases)
            return
        result = self.graph.results[prerequisite]
        if prerequisite != WARM_STALL_ID and result.status == "completed" and result.error is None:
            result = self.graph.results[WARM_STALL_ID]
        self.grid_guard = make_stall_guard(self.grid, self.prepared, result)
        if self.grid_guard["state"] == "invalid":
            self.runtime.skip_tasks(self.grid_dispatched & self.graph.pending, reason=self.grid_guard["reason_code"])
            for station in self.grid.stations:
                if station.id not in self.grid_dispatched:
                    self.graph.add(station.id, lambda: skipped(self.grid_guard["reason"]), dependencies)
                    self.graph.require(station.id, self.grid_reason)
            return
        if self.grid_guard["state"] == "valid":
            self.grid_aliases = aliases
        for station_id, source in self.grid_aliases.items():
            def reused(source=source):
                result = self.graph.results[source]
                if result.status != "completed":
                    return result
                self.runtime.hit("development_identical_cg_trim")
                if result.error is not None:
                    return TaskResult("completed", {"sample": None, "rows": {}, "error": str(result.error)})
                sample, rows = result.value
                return TaskResult("completed", {"sample": sample, "rows": rows, "error": None})
            self.graph.add(station_id, reused, {**dependencies, source: "Reuse identical direct nominal OFF trim"})
            self.graph.require(station_id, self.grid_reason)
        self._submit_grid_batch(dependencies, self.grid_dispatched | self.grid_aliases.keys())

    def _installation_report(self):
        rows = []
        cases = self.study.pitch_cases["cruise"]
        for case in cases:
            workbook = self.setup.inputs.cases[case]
            parts = []
            for identifier, position in workbook.placements.items():
                part = self.setup.inputs.parts[identifier]
                catalog = self.prepared.catalog.get(part.catalog_id, {})
                parts.append(dict(part_id=identifier, catalog_id=part.catalog_id, kind=catalog.get("kind"),
                                  position_xyz_m=position))
            for level in _LEVELS:
                mass = self._mass(case, level)
                rows.append(dict(workbook_case=case, mass_level=level, mass_kg=mass.mass_kg, cg_xyz_m=mass.cg_xyz_m,
                                 inertia_kg_m2=mass.inertia_kg_m2, missing=list(mass.missing), parts=parts))
        return dict(projected_span_m=self.setup.candidate.fw_geometry.projected_span_m,
                    cg_track_order=list(cases), masses=rows)

    def _report_geometry(self):
        installed_key, packaging_key = "geometry/installed", "geometry/packaging"
        installed = self._value(installed_key)
        self._installed = installed
        gaps = []
        if installed is not None:
            gaps = [f"{row['workbook_case']} {row['mass_level']}: {', '.join(row['missing']) or 'mass or CG unavailable'}"
                    for row in installed["masses"] if row["mass_kg"] is None or row["cg_xyz_m"] is None]
            row = open_row("Bound span and installed mass/CG tracks from the light export and workbook", units="m",
                           value=installed["projected_span_m"])
        else:
            row = open_row(self._reason(installed_key))
        self._add_evidence("geometry_mass", "installed_geometry_mass", _LOCAL_CASE, {}, _METHOD_GEOMETRY, row,
                           (installed_key,), coverage=("unassessed" if installed is None else
                                                       "partial" if gaps else "screened"),
                           state="direct" if installed is not None else None,
                           detail=installed)
        self.extra_gaps["geometry_mass"].extend(gaps)
        packaging = self._value(packaging_key) or {}
        for category, criterion in (("geometry_mass", "print_fit"), ("spar", "spar"), ("envelope", "envelope_fit")):
            row = packaging.get(criterion)
            if row is None:
                reason = ("Criterion is undeclared" if criterion not in self.setup.quantities else
                          self._reason(packaging_key))
                row = open_row(reason)
                coverage = "unassessed"
            else:
                coverage = "screened"
                if row["status"] == "open":
                    self.extra_gaps[category].append(row["reason"])
            detail = installed if category == "envelope" else None
            self._add_evidence(category, criterion, _LOCAL_CASE, {}, _METHOD_GEOMETRY, row, (packaging_key,),
                               coverage=coverage, detail=detail)
            if "span_screen" in row:
                span = row["span_screen"]
                self._add_evidence(category, criterion, "projected-span", {}, "light-export projected span",
                                   {**span, "reason": "Projected span against the declared range"}, (packaging_key,))
        for day in DAYS:
            task = f"geometry/reynolds/{day}"
            rows = self._value(task) or ()
            for index, row in enumerate(rows):
                condition = self._condition(dict(day=day, phase="cruise", power_mode="off",
                                                 speed_basis="declared cruise speed"),
                                            speed=self.setup.study.get("cruise_speed_ms"),
                                            extras={"site": ("wing_tip", "tip_fin")[index]})
                if "reynolds" in row:
                    row = {**row, "value": row["reynolds"], "limit": row["reynolds"] - row["margin"]}
                self._add_evidence("geometry_mass", "tip_reynolds", f"{day}/reynolds/{condition['site']}", condition,
                                   "production cruise Reynolds check", row, (task,))

    def _report_stall(self, day, level):
        task = self.stall_keys[day, level]
        sample, reason = self.stall_value(task)
        case = next(case for case in self.catalog[0]["cases"] if (case["day"], case["mass_level"]) == (day, level))
        factors = {"low": 1.1, "expected": 1., "high": .9}
        factor = factors[level] * MVP_SECTION_FACTOR
        condition = self._condition(case, extras=dict(mass_kg=self._stall_mass(level), section_factor=factor,
                                                     neutral_elevon_deg=0.))
        scope = "single day and mass case"
        rows = checks.stall_sample_rows(self.study, day, sample) if sample else {
            criterion: open_row(reason) for criterion in CATEGORIES["stall"]
        }
        for criterion, row in rows.items():
            self._add_evidence("stall", criterion, case["id"], condition, _METHOD_STALL,
                               {**row, "scope": scope}, (task,), coverage="screened" if sample else "unassessed",
                               detail=sample if criterion == "stall_speed" else None,
                               evidence_role="observation" if criterion == "stall_speed_measure" else "assessment")

    def _report_stall_day(self, day):
        task = self.guard_task(day)
        levels = self._value(task)
        if levels:
            rows = checks.stall_day_rows(self.study, day, self.days[day], levels)
        else:
            rows = {criterion: open_row(self._reason(task)) for criterion in ("stall_speed", "stall_location")}
        condition = self._condition(dict(day=day, mass_level="all", phase="first_section_stall", power_mode="off",
                                         speed_basis="stock full-wing section search"),
                                    extras={"mass_kg_by_level": {level: self._stall_mass(level) for level in _LEVELS}})
        for criterion, row in rows.items():
            self._add_evidence("stall", criterion, f"{day}/all", condition, _METHOD_STALL,
                               {**row, "scope": "complete required day roster"}, (task,),
                               coverage="screened" if levels else "unassessed", evidence_role="aggregate")

    def _report_trim(self, identity):
        case = self._case(*identity)
        key = self.trim_keys[identity]
        value = self._value(key)
        sample, rows = value if value else (None, {})
        day, phase, _, mode = identity
        guard = self.guard_task(day)
        speed, _ = self.speed(day, phase, guard)
        condition = self._condition(case, sample=sample, speed=speed, extras={"controls": self.study.travel})
        wanted = (("pitch_trim", "throttle_trim_change"),) if mode == "full" else (
            ("static_margin", "static_margin_window"), ("pitch_trim", "pitch_trim_throw"),
        )
        for category, criterion in wanted:
            row = rows.get(criterion)
            if row is None:
                reason = self._reason(key) if not value else "Criterion is undeclared"
                row = open_row(reason)
            else:
                row = {**row, "sample_resolved": True}
            coverage = "screened" if row.get("evidence_resolved") or mode == "full" and sample else "unassessed"
            self._add_evidence(category, criterion, case["id"], condition, _METHOD_TRIM, row, (key, guard),
                               coverage=coverage, state="direct" if sample else None,
                               detail={key: item for key, item in sample.items() if key != "avl"} if sample else None)

    def _report_local_travel(self):
        band = self.study.thresholds("pitch_trim_throw").get("pitch_trim_band")
        reports = []
        for identity, key in self.local_travel_keys.items():
            trim = self.trim_keys[identity]
            value = self._value(trim)
            case = self._case(*identity)
            sample = value[0] if value else None
            available = self._value(key)
            condition = self._condition(case, sample=sample, extras={"controls": self.study.travel})
            report = dict(pitch_deg=sample["deflection_deg"] if sample else None, model_band_deg=band,
                          travel_deg=self.study.travel, signed_available_deg=available, local_only=True, units="deg")
            reason = self._reason(key) if available is None else "Local differential travel across both pitch-band edges"
            row = open_row(reason, **report)
            if available is not None:
                row.update(value=available, margin=available)
            evidence = self._add_evidence("control_mixing", "control_mixing_travel", case["id"], condition,
                                          "local direct pitch and both installed surface stops", row, (trim, key),
                                          coverage="screened" if available is not None else "unassessed",
                                          state="direct" if available is not None else None)
            if available is not None:
                reports.append((available, evidence))
        if reports:
            min(reports, key=lambda item: item[0])[1]["row"]["limiting_local_sample"] = True
        self.extra_gaps["control_mixing"].append("The complete nominal W4 roster is required for a common command")

    def _report_local_roll(self):
        case = self._case("warm", "launch", self.forward, "off")
        key = self.trim_keys["warm", "launch", self.forward, "off"]
        sample = self._value(key)
        target = self.study.thresholds("helix_angle").get("wingtip_helix_min")
        probe_keys = [f"roll-probe/{case['id']}/{sign}" for sign in (-1, 1)]
        for sign, probe in zip((-1, 1), probe_keys, strict=True):
            resolved = self._value(probe) if probe in self.graph.results else None
            if resolved:
                row = {**open_row("Local zero-command roll response at matched launch lift", **resolved),
                       "evidence_resolved": True, "units": "1/deg"}
            else:
                reason = (self._reason(probe) if probe in self.graph.results else
                          "A declared helix target within the supported range is required")
                row = open_row(reason)
            condition = self._condition(case, sample=sample[0] if sample else None,
                                        extras={"helix": sign * target if target is not None else None,
                                                "differential_command_deg": 0.,
                                                "pitch_deg": resolved.get("pitch_deg") if resolved else None,
                                                "matched_lift_coefficient": resolved.get("matched_lift_coefficient")
                                                if resolved else None})
            sources = [key, probe] if probe in self.graph.results else [key]
            self._add_evidence("roll_authority", "helix_angle", f"{case['id']}/probe/{sign}", condition,
                               "direct zero-differential AVL roll response", row, sources,
                               coverage="screened" if resolved else "unassessed",
                               state="direct" if resolved else None, evidence_role="observation")
        self.extra_gaps["roll_authority"].append("Full authority requires the common W4 command and all six direct settings")

    def _roll_guard_dependencies(self):
        dependencies = {}
        for day in DAYS:
            sample, _ = self.guarded_stall(day, self.guard_task(day))
            if sample is not None:
                dependencies[day] = {"stall_speed_ms": sample["v_stall_ms"], "purpose": "common W4 command"}
        return dependencies

    def _report_full_roll(self, roster):
        value = self._value(roster)
        if value is None:
            rows = [(identity, self.trim_keys[identity], None, self._reason(roster))
                    for identity in self.study.required_trim_cases()]
            source = None
        else:
            rows, source = value
        command = max(0., source[2]) if source else None
        guard_dependencies = self._roll_guard_dependencies() if source is not None else None
        band = self.study.thresholds("pitch_trim_throw").get("pitch_trim_band")
        source_case = self._case(*source[0])["id"] if source else None
        for identity, key, travel, reason in rows:
            case = self._case(*identity)
            result = self._value(key)
            sample = result[0] if result else None
            condition = self._condition(case, sample=sample, extras={"controls": self.study.travel})
            if command is None:
                row = open_row(reason or "The complete W4 roster is required for a common command",
                               units="deg", signed_available_deg=travel)
            else:
                row = mixing_travel_check(sample, self.study.travel, band, command, avl_authoritative=True)
                row = {**row, "signed_available_deg": travel, "command_source_case_id": source_case}
            self._add_evidence("control_mixing", "control_mixing_travel", case["id"], condition,
                               "production nominal W4 roster and signed control mixing", row, (key, roster),
                               coverage="screened" if command is not None else "partial" if travel is not None else
                               "unassessed", state="direct" if travel is not None else None,
                               stall_guard_dependencies=guard_dependencies)
        if command is None:
            self.extra_gaps["control_mixing"].extend(
                f"{self._case(*identity)['id']} {reason}" for identity, _, _, reason in rows if reason)
        return command, source

    def _report_roll(self, case, tasks, command, source):
        roster, trim_key, *jobs = tasks
        value = self._value(trim_key)
        sample = value[0] if value else None
        band = self.study.thresholds("pitch_trim_throw").get("pitch_trim_band")
        target = self.study.thresholds("helix_angle").get("wingtip_helix_min")
        pitch = sample["deflection_deg"] if sample else None
        lift = sample.get("aircraft_cl") if sample else None
        guard_dependencies = self._roll_guard_dependencies() if source is not None else None
        condition = self._condition(case, sample=sample, extras={"controls": self.study.travel,
                                                                 "common_w4_command_deg": command,
                                                                 "nominal_pitch_deg": pitch, "pitch_band_deg": band,
                                                                 "target_helix_magnitude": target,
                                                                 "matched_lift_coefficient": lift})
        setting_rows = []
        ordered_outcomes = []
        if jobs:
            settings = [(offset, sign * target) for offset in (-band if band is not None else None, 0., band)
                        for sign in (-1, 1)]
            for index, ((offset, helix), job) in enumerate(zip(settings, jobs, strict=True)):
                outcome = self._value(job)
                margin = outcome[1].get("travel_margin_deg") if outcome and outcome[0] else None
                resolved = margin is not None and isfinite(margin)
                signed_range = outcome[1].get("available_roll_range_deg") if resolved else None
                travel_only = signed_range is not None and signed_range[0] > signed_range[1]
                if outcome is None:
                    row = open_row(self._reason(job))
                elif not outcome[0]:
                    row = dict(outcome[1])
                elif resolved:
                    reason = ("No signed differential travel is available at this pitch" if travel_only else
                              "Direct matched-lift roll moment check")
                    row = dict(**outcome[1], reason=reason, units="deg",
                               status="pass" if margin >= 0 else "fail", margin=margin, evidence_resolved=True)
                else:
                    row = open_row("The direct roll setting did not return a finite travel margin")
                row.update(helix=helix, band_offset_deg=offset)
                if pitch is not None and offset is not None:
                    row.setdefault("pitch_deg", pitch + offset)
                setting_condition = {**condition, "helix": helix, "pitch_band_offset_deg": offset,
                                     "pitch_deg": row.get("pitch_deg")}
                method = "installed signed differential travel check" if travel_only else _METHOD_ROLL
                state = "calculated" if travel_only else "direct" if resolved else None
                evidence = self._add_evidence("roll_authority", "helix_angle", f"{case['id']}/setting/{index}",
                                              setting_condition, method, row, (job,),
                                              coverage="screened" if resolved else "unassessed",
                                              state=state, evidence_role="observation",
                                              stall_guard_dependencies=guard_dependencies)
                setting_rows.append(evidence)
                ordered_outcomes.append(outcome if resolved else (False, row))
        if command is None:
            row = open_row("W4 command is unresolved because the complete nominal pitch roster is unavailable")
        elif not jobs:
            row = open_row("A declared helix target within the supported range is required")
        else:
            study = copy(self.study)
            identity, source_key, _, _ = source
            study.full_roll_source = " ".join(identity), self._value(source_key)[0]["deflection_deg"]
            row = study.roll_row(self.models[case["day"]], sample, band, full_roll=command, solved=ordered_outcomes)
        direct_settings = sum(setting["state"] == "direct" for setting in setting_rows)
        travel_only_settings = sum(setting["state"] == "calculated" for setting in setting_rows)
        covered_settings = direct_settings + travel_only_settings
        coverage = "screened" if row.get("evidence_resolved") else "partial" if covered_settings else "unassessed"
        method = "signed differential travel and direct AVL where available" if travel_only_settings else _METHOD_ROLL
        state = "calculated" if row.get("evidence_resolved") and not direct_settings else None
        evidence = self._add_evidence(
            "roll_authority", "helix_angle", case["id"], condition, method, row, (roster, trim_key, *jobs),
            coverage=coverage, state=state, evidence_role="aggregate", stall_guard_dependencies=guard_dependencies,
            detail={"direct_settings": direct_settings, "travel_only_settings": travel_only_settings,
                    "required_settings": 6},
        )
        return [evidence, *setting_rows]

    def _report_cruise(self, case, task):
        day, name = case["day"], case["workbook_case"]
        off = self.trim_keys[day, "cruise", name, "off"]
        on = self.trim_keys[day, "cruise", name, "on"]
        value = self._value(task)
        rows, basis, sample = value if value else ({}, None, None)
        powered = self._value(on)
        powered = powered[0] if powered else {}
        resolved_mode = "on" if sample and "power" in sample else "off" if basis is not None else None
        condition = self._condition(case, sample=sample, speed=self.setup.study.get("cruise_speed_ms"), trim_basis=basis,
                                    extras={"power_mode": resolved_mode})
        evidence = []
        for category, criterion in (("lateral_directional", "lateral_directional"), ("endurance", "cruise_endurance"),
                                    ("lateral_modes", "lateral_modes")):
            row = rows.get(criterion) or open_row(self._reason(task) if value is None else "Criterion is undeclared")
            actual_condition = condition
            if criterion == "cruise_endurance":
                actual_condition = self._condition(case, sample=powered or None, speed=self.setup.study["cruise_speed_ms"],
                                                   trim_basis="level throttled cruise")
            observation = ("Cn_beta_per_rad" in row or "expected" in row or "duration_s" in row)
            if observation:
                row = {**row, "evidence_resolved": True}
            evidence.append(self._add_evidence(category, criterion, case["id"], actual_condition, _METHOD_TRIM, row,
                                               (task, on) if criterion == "cruise_endurance" else (task, on, off),
                                               coverage="screened" if observation else "unassessed",
                                               state="direct" if observation else None))
        guard = self.guard_task(day)
        expected, _ = self.guarded_stall(day, guard)
        samples = {}
        if expected is not None:
            samples["expected"] = expected
            for level in ("low", "high"):
                key = self.stall_keys.get((day, level))
                if key is not None:
                    alternate, _ = self.stall_value(key)
                    if alternate and checks.positive(alternate.get("cl_at_first_section_stall")):
                        samples[level] = alternate
        missing = [level for level in _LEVELS if level not in samples]
        row = checks.cruise_lift(self.study, day, name, powered, samples, missing)
        lift_condition = self._condition(case, sample=powered or None, speed=self.setup.study["cruise_speed_ms"],
                                         trim_basis="level throttled cruise", extras={"stall_mass_levels": list(samples)})
        lift_sources = [on, guard] + [self.stall_keys[day, level] for level in samples if level != "expected"]
        evidence.append(self._add_evidence("cruise_lift_margin", "cruise_lift_margin", case["id"], lift_condition,
                                           "powered cruise matched to same-day bare-wing W7", row, lift_sources,
                                           coverage=("screened" if not missing and "fractions" in row else
                                                     "partial" if "expected_fraction" in row else "unassessed"),
                                           state="direct" if "fractions" in row else None))
        return evidence

    def _report_launch(self, case, keys):
        day, name = case["day"], case["workbook_case"]
        guard = self.guard_task(day)
        speed, _ = self.speed(day, "launch", guard)
        evidence = []
        methods = ("installed static power point", "launch multiplier and same-day W7", "production hand-launch climb")
        for index, (metric, method) in enumerate(zip(("thrust_to_weight", "launch_speed", "climb_rate"), methods,
                                                     strict=True)):
            key = keys[index] if index < len(keys) else None
            row = self._value(key) if key else None
            condition = self._condition(case, speed=0. if index == 0 else speed, extras={
                "screen": metric, **({"controls": self.study.travel} if index == 2 else {}),
            })
            if row is None:
                row = open_row(self._reason(key) if key else "Climb is available as a follow-up investigation")
            sources = [key] if key else []
            if key is not None and index:
                sources.append(guard)
            coverage = "screened" if row["status"] != "open" else "unassessed"
            evidence.append(self._add_evidence("hand_launch", "hand_launch_screen", f"{day}/{metric}", condition,
                                               method, row, sources, coverage=coverage,
                                               state="unrequested" if key is None else None))
        self.extra_gaps["hand_launch"].append("Overall hand launch requires designer approval")
        return evidence

    def _report_grid(self):
        if self.grid is None:
            return None
        grid = finish_cg_screen(self.grid, self.grid_guard, self.graph.results)
        state = grid["status"]
        outcome = "pass" if state == "candidate" else "fail" if state in {"grid_blocked", "no_common_domain"} else "open"
        row = dict(status=outcome, reason=grid["reason"], margin=None, units="mm",
                   value=grid["proposed_station_mm"], reason_code=grid["reason_code"], grid_status=state)
        sources = [self.guard_task("warm"), *(station.id for station in self.grid.stations)]
        has_rows = grid["grid_counts"]["completed"] > 0
        guarded = grid["stall_guard"]["state"] == "valid"
        resolved_grid = guarded and has_rows and all(
            station["work"] == "completed" and
            all(row["evidence_resolved"] and row["reason_code"] is None for row in station["checks"].values())
            for station in grid["grid"]
        )
        covered = state != "inconclusive" or resolved_grid
        entry = self._add_evidence(
            "cg", "cg_grid", "all", grid["tested_scope"], "direct installed CG grid", row, sources,
            coverage="screened" if covered else "partial" if has_rows else "unassessed",
            state="direct" if covered else "conditional" if has_rows and not guarded else None,
        )
        return entry, grid

    def _report_initial(self):
        self._report_geometry()
        self._report_stall("warm", "expected")
        off, on = (("warm", "cruise", self.forward, mode) for mode in ("off", "on"))
        for identity in (off, on):
            self._report_trim(identity)
        self._report_local_travel()
        self._report_local_roll()
        cruise = self._case(*on)
        self._report_cruise(cruise, f"cruise/{cruise['id']}")
        self._report_launch(self._launch_case("warm"), ("launch/warm/static", "launch/warm/speed"))
        missing_pitch = ["launch", "aft installation", "fast flight", "cold atmosphere"]
        self.extra_gaps["static_margin"].extend(f"Missing {item} pitch evidence" for item in missing_pitch)
        self.extra_gaps["pitch_trim"].extend(
            f"Missing {item} pitch evidence" for item in (*missing_pitch, "full-throttle change"))
        self.extra_gaps["stall"].extend(("Low and high mass cases are required for the uncertainty band",
                                         "Cold-day W7 is unrequested", "P1 eligibility and ranking are unassessed"))

    def _report_selected(self, grid_entry):
        for day in DAYS:
            for level in _LEVELS:
                if (day, level) in self.stall_keys:
                    self._report_stall(day, level)
            if day in self.full_days:
                self._report_stall_day(day)
        rolls = {}
        emitted_trim = set()
        selected_evidence = {}
        for identifier, case in self.selected:
            day, case_id = case["day"], case["id"]
            tasks = self.selection_tasks[identifier, case_id]
            if identifier == "stall":
                rows = [entry for entry in self.evidence["stall"] if entry["case_id"] in {case_id, f"{day}/all"}]
            elif identifier == "trim":
                mode = case["power_mode"]
                prefix = day, case["phase"], case["workbook_case"]
                required = ("off", mode) if mode != "off" else ("off",)
                for requested_mode in required:
                    identity = *prefix, requested_mode
                    if identity not in emitted_trim:
                        emitted_trim.add(identity)
                        self._report_trim(identity)
                ids = {self._case(*prefix, requested_mode)["id"] for requested_mode in required}
                rows = [entry for category in ("static_margin", "pitch_trim") for entry in self.evidence[category]
                        if entry["case_id"] in ids]
            elif identifier == "roll":
                roster, *_ = tasks
                if roster not in rolls:
                    rolls[roster] = self._report_full_roll(roster)
                rows = self._report_roll(case, tasks, *rolls[roster])
            elif identifier == "cruise":
                rows = self._report_cruise(case, tasks[0])
            elif identifier == "launch":
                rows = self._report_launch(case, tasks)
            else:
                rows = [grid_entry]
            selected_evidence[identifier, case_id] = rows
        return selected_evidence

    def _interrupted_dependency(self, task_id):
        result = self.graph.results[task_id]
        if result.status in {"interrupted", "unstarted"}:
            return True
        return any(self._interrupted_dependency(key) for key in self.graph.tasks[task_id].dependencies)

    def _summarize_selection(self, selected):
        reply, remaining = [], []
        for request in self.requests or ():
            identifier = request["id"]
            cases = []
            for case in request["cases"]:
                entries = selected[identifier, case]
                tasks = self.selection_tasks[identifier, case]
                if identifier == "cg_grid":
                    tasks = (*tasks, *(station.id for station in self.grid.stations))
                if any(self._interrupted_dependency(task) for task in tasks):
                    state = "interrupted"
                    remaining.append(dict(id=identifier, case_id=case))
                elif identifier == "trim":
                    requested_trim = self._value(tasks[0])
                    state = "completed" if requested_trim and checks.usable_trim(requested_trim[0]) else "unavailable"
                elif identifier == "roll":
                    aggregate = next(row for row in entries if row["evidence_role"] == "aggregate")
                    state = {"screened": "completed", "partial": "partial", "unassessed": "unavailable"}[
                        aggregate["coverage"]
                    ]
                elif any(entry["state"] == "direct" for entry in entries):
                    state = "completed"
                else:
                    state = "unavailable"
                evidence = [{key: entry[key] for key in ("category", "criterion", "case_id")} for entry in entries]
                cases.append(dict(case_id=case, state=state, evidence=evidence, task_ids=list(tasks)))
            reply.append(dict(id=identifier, cases=cases))
        return reply, remaining

    def _categories(self):
        rows = []
        for category, criteria in CATEGORIES.items():
            entries = self.evidence[category]
            relevant = [row for row in entries if row["state"] != "unrequested"]
            measured = [row for row in entries if row["state"] in {"direct", "conditional", "calculated"}]
            missing = list(dict.fromkeys((
                *self.extra_gaps[category],
                *(row["row"]["reason"] for row in relevant if row["coverage"] != "screened"),
            )))
            first_evidence = min((max(self.graph.finished[key] - self.graph.start for key in row["task_ids"])
                                  for row in measured if row["task_ids"]), default=None)
            rows.append(dict(id=category, criteria=[_requirement(self.study, check) for check in criteria],
                             evidence=entries, missing_prerequisites=missing, **summarize_category(category, entries),
                             first_evidence_elapsed_s=first_evidence))
        return rows

    def run(self):
        with stage("development_plan"):
            self._build_grid()
            if self.requests is None:
                self._build_initial()
            else:
                self._build_investigation()
        with stage("development_tasks"):
            self.graph.run(self._queue_grid)
        with stage("development_assembly"):
            grid = self._report_grid()
            if self.requests is None:
                self._report_initial()
                selected = {}
            else:
                selected = self._report_selected(grid[0] if grid else None)
            selection, remaining = self._summarize_selection(selected)
            tasks = self.graph.report()
            incomplete = [task["id"] for task in tasks if task["state"] in {"interrupted", "unstarted"}]
            stall_days = {}
            for day in DAYS:
                if day in self.full_days:
                    task = self.guard_task(day)
                    stall_days[day] = dict(state="complete" if self._value(task) else "unavailable", full_day=True,
                                           reason=None if self._value(task) else self._reason(task), task_id=task)
                else:
                    levels = [level for level in _LEVELS if (day, level) in self.stall_keys]
                    if levels:
                        states = {level: self.stall_value(self.stall_keys[day, level])[1] for level in levels}
                        stall_days[day] = dict(state="scoped" if any(reason is None for reason in states.values())
                                               else "unavailable", full_day=False, mass_levels=levels,
                                               unavailable={level: reason for level, reason in states.items() if reason})
            return dict(status="inconclusive" if incomplete else "completed", categories=self._categories(),
                        investigations=self.catalog, tasks=tasks, selections=self.requests or [],
                        selected_outcomes=selection, remaining_selections=remaining, remaining_checks=incomplete,
                        coverage_complete=not incomplete, stall_day_outcomes=stall_days,
                        numerical_elapsed_s=perf_counter() - self.graph.start,
                        cg_screen=grid[1] if grid else None,
                        unsupported_criteria=sorted(set(self.setup.quantities) - {
                            criterion for criteria in CATEGORIES.values() for criterion in criteria
                        }))


def run_development(prepared, *, requests=None):
    """Run an initial plan or a validated selection union inside a screening runtime."""
    if requests is not None:
        requests = validate_selections(investigation_catalog(prepared), requests)
    runtime = active_runtime()
    if runtime is None or not runtime.screening:
        raise RuntimeError("Flying-wing development work requires a screening runtime")
    return _Development(prepared, runtime, requests).run()
