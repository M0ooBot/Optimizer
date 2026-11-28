"""Schedule fixed-candidate flight cases, one-at-a-time ranges and mass searches."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import isfinite
from typing import Any, Callable, Mapping, Protocol

from .aero import SECTION_FACTOR
from .atmosphere import Atmosphere
from .mvp_flight import NOT_CHECKED, evaluate_flight_case
from .mvp_inputs import Level, MassResult, Part, Range, WorkbookInputs
from .mvp_mission import payload_search
from .mvp_power import TwinPower

KG_PER_LB = .45359237
FT_TO_M = .3048
REQUIREMENTS = tuple(f"R{i}" for i in range(1, 12))
LONGITUDINAL = frozenset(("R3", "R4", "R5", "R6", "R11"))
DYNAMIC = LONGITUDINAL | {"R7", "R9", "R10"}
NOMINAL = "expected"
UNITS = {
    "R1": "kg", "R2": None, "R3": "m", "R4": "Wh", "R5": "MAC",
    "R6": "deg/Nm", "R7": "pb/(2V)", "R8": None, "R9": "ratio",
    "R10": "deg", "R11": "m/s",
}
STATUS_RANK = {"fails": 0, "did not converge": 1, "cannot assess": 2, "passes": 3}
MODEL_BANDS = (
    ("Whole-aircraft drag", "multiplier", .85, 1.15, "drag_factor", {"R3", "R4", "R5", "R6", "R10"}),
    ("Maximum section lift", "multiplier", .90, 1.10, "stall_section_factor", DYNAMIC - {"R9"}),
    ("Held-trim static margin", "MAC", -.03, .03, "static_margin_offset", {"R5"}),
    ("Pitch-control trim", "deg", -2., 2., "pitch_trim_offset_deg", {"R6", "R10"}),
    ("Propulsion electrical power", "multiplier", .90, 1.10, "electrical_power_factor", {"R4"}),
)
MassEvaluator = Callable[[str, float, Level, str | None], MassResult]
PowerEvaluator = Callable[[Mapping[tuple[str, str], Level]], TwinPower]


class Controls(Protocol):
    def evaluate(self, **kwargs: Any) -> Mapping[str, dict]: ...


@dataclass(frozen=True)
class StudyConfig:
    airplane: Any | None
    inputs: WorkbookInputs
    mass: MassEvaluator
    power: PowerEvaluator | None
    power_ranges: Mapping[tuple[str, str], Range]
    motors: tuple[Part, Part] | None
    fixed_requirements: Mapping[str, dict]
    bodies: tuple[dict, ...]
    flight_options: Mapping[str, Any]
    controls: Callable[[Atmosphere], Controls] | None
    power_gap: str | None = None
    mass_cases: tuple[str, ...] = ("empty", "loaded")
    max_mass_kg: float = 3.50 * KG_PER_LB
    design_da_ft: float = 1300.
    cold_da_ft: float = -500.
    design_temperature_c: float = 20.
    cold_temperature_c: float = 5.
    curve_da_ft: tuple[float, ...] = tuple(range(-1000, 3001, 500))
    coarse_intervals: int = 8
    mass_tolerance_kg: float = .001


@dataclass
class StudyResult:
    requirements: dict[str, dict]
    payload: dict
    density_altitude: list[dict]
    flights: dict[str, dict]
    not_checked: list[str]


@dataclass(frozen=True)
class Variation:
    input: str
    level: Level = "expected"
    value: float | None = None
    units: str | None = None
    component: str | None = None
    catalog: tuple[str, str] | None = None
    option: str | None = None
    checks: frozenset[str] = DYNAMIC
    model: bool = False

    def evidence(self):
        return {
            "input": self.input, "level": self.level, "value": self.value,
            "units": self.units, "kind": "assumed model band" if self.model else "estimated input",
        }


EXPECTED = Variation(NOMINAL)


def _missing(reason, requirement, status="cannot assess"):
    return dict(status=status, reason=reason, margin=None, units=UNITS[requirement])


def _status(row):
    raw = row.get("expected_status", row.get("status"))
    return {
        "pass": "passes", "fail": "fails",
        "cannot_assess": "cannot assess", "did_not_converge": "did not converge",
        "passes across the range": "passes",
        "passes at expected, fails at an extreme": "passes",
        "passes at expected and fails at an extreme": "passes",
    }.get(raw, raw)


def _adapt(requirement, row):
    row = dict(row)
    return {
        **row, "status": _status(row), "units": row.get("units", UNITS[requirement]),
        "margin": row.get("expected_margin", row.get("margin")),
        "reason": row.get("reason") or str(row.get("detail") or requirement),
    }


def _worst(samples):
    def key(row):
        margin = row.get("fractional_margin", row.get("margin"))
        # A matching units group uses comparable signed margins. Explicitly
        # normalized components such as slow/fast trim and rotation can mix.
        scale = row.get("fractional_margin")
        group = (row["units"] or "") if scale is None else ""
        return (STATUS_RANK[row["status"]], group, margin if margin is not None else 0.)

    return min(samples, key=key)


def _with_case(rows, case, mass, variation):
    return {
        key: {
            **row, "case": case, "mass_kg": mass.mass_kg, "cg_xyz_m": mass.cg_xyz_m,
            **({"variation": variation.evidence()} if variation != EXPECTED else {}),
        }
        for key, row in rows.items()
    }


def _aggregate(requirement, expected, extremes):
    nominal = _worst(expected) if expected else _missing("No applicable mass case was evaluated", requirement)
    edge = _worst(extremes) if extremes else None
    governing = nominal
    status = nominal["status"]
    if status == "passes":
        if edge is None or edge["status"] == "passes":
            status = "passes across the range"
            governing = _worst([nominal, edge]) if edge else nominal
        else:
            governing = edge
            status = "passes at expected, fails at an extreme" if edge["status"] == "fails" else edge["status"]
    elif edge is not None and STATUS_RANK[edge["status"]] < STATUS_RANK[status]:
        governing, status = edge, edge["status"]
    return {
        **governing, "status": status, "expected_status": nominal["status"],
        "expected_margin": nominal.get("margin"), "expected": nominal, "extremes": extremes,
    }


def _atmosphere(da_ft, temperature_c=None):
    ref = Atmosphere.from_density_altitude(da_ft * FT_TO_M)
    if temperature_c is None:
        return ref
    temperature_k = temperature_c + 273.15
    return Atmosphere.from_pressure_temperature(ref.pressure_pa * temperature_k / ref.temperature_k, temperature_k)


def _levels(value):
    return (level for level in ("low", "high") if value.at(level) != value.expected)


def _range_summary(expected, extremes):
    resolved = [row for row in [expected, *extremes] if row["payload_kg"] is not None]
    incomplete = any(row["status"] == "cannot assess" for row in [expected, *extremes])
    # A fully searched edge can have no legal payload, even at zero.
    no_legal = next((row for row in extremes if row["status"] == "no passing sample"), None)
    low = no_legal or (min(resolved, key=lambda row: row["payload_kg"]) if resolved else expected)
    high = max(resolved, key=lambda row: row["payload_kg"]) if resolved else expected
    status = expected["status"]
    if status == "bounded" and incomplete:
        status = "cannot assess"
    elif status == "bounded" and no_legal:
        status = "no passing sample at an extreme"
    return dict(
        status=status, units="lb", reason=expected["reason"],
        low_lb=low.get("payload_lb") if not incomplete else None,
        expected_lb=expected["payload_lb"],
        high_lb=high.get("payload_lb") if not incomplete else None,
        levels=dict(low=low, expected=expected, high=high), extremes=extremes,
        model_bands_applied=False,
        cg_scope="Each mass estimate affects only its applicable CG checks. Other CG checks use expected inputs.",
    )


class _Study:
    def __init__(self, config):
        self.config = config
        self.work = {}
        self.design = _atmosphere(config.design_da_ft, config.design_temperature_c)
        self.cold = _atmosphere(config.cold_da_ft, config.cold_temperature_c)
        self.controls = None
        self.mass = lru_cache(maxsize=4096)(self.mass)
        self.power = lru_cache(maxsize=64)(self.power)
        self.flight = lru_cache(maxsize=4096)(self.flight)
        self.static_power = lru_cache(maxsize=64)(self.static_power)
        self.control_result = lru_cache(maxsize=1024)(self.control_result)
        self.variations = self._variations()
        self.fixed = {
            key: _adapt(key, config.fixed_requirements.get(key, _missing("Fixed check unavailable", key)))
            for key in ("R1", "R2", "R8")
        }

    def mass(self, case, payload, variation=EXPECTED):
        component = variation.component
        if component not in self.config.inputs.cases[case].placements:
            variation = EXPECTED
        return self.config.mass(case, payload, variation.level, variation.component)

    def power(self, variation):
        if self.config.power is None:
            return None
        variants = {variation.catalog: variation.level} if variation.catalog else {}
        return self.config.power(variants)

    def _variations(self):
        cfg = self.config
        variations = []
        components = sorted({component for case in cfg.mass_cases
                             for component in cfg.inputs.cases[case].placements})
        for component in components:
            if cfg.inputs.parts[component].mass_model == "payload":
                continue
            for level in ("low", "high"):
                for case in cfg.mass_cases:
                    if component not in cfg.inputs.cases[case].placements:
                        continue
                    estimate = Variation(f"{component} mass", level, component=component)
                    base = self.mass(case, 0.)
                    altered = self.mass(case, 0., estimate)
                    mass_by_id = {part.component_id: part.mass_kg for part in base.components}
                    changed = next((part.mass_kg for part in altered.components
                                    if part.component_id == component and
                                    part.mass_kg != mass_by_id.get(component)), None)
                    if changed is not None:
                        variations.append(Variation(estimate.input, level, changed, "kg", component=component))
                        break
        for option, value, label, units, checks in (
            ("friction_level", cfg.inputs.gear.rolling_friction, "Rolling friction", "ratio", {"R3", "R4"}),
            ("gear_drag_level", cfg.inputs.gear.drag_area_m2, "Gear drag area", "m²",
             {"R3", "R4", "R5", "R6", "R10"}),
        ):
            if value is not None:
                for level in _levels(value):
                    variations.append(Variation(label, level, value.at(level), units,
                                                option=option, checks=frozenset(checks)))
        for (part, field_name), value in sorted(cfg.power_ranges.items()):
            if cfg.power is None:
                continue
            checks = {"R4"} if field_name == "usable_energy_wh" else {"R3", "R4", "R5", "R6", "R10"}
            units = {"usable_energy_wh": "Wh", "resistance_ohm": "ohm", "pack_resistance_ohm": "ohm",
                     "no_load_current_a": "A", "efficiency": "ratio"}.get(field_name)
            for level in _levels(value):
                variations.append(Variation(f"{part} {field_name}", level, value.at(level), units,
                                            catalog=(part, field_name), checks=frozenset(checks)))
        return tuple(variations)

    def flight(self, atmosphere, mass, cg, variation, checks, pitch_components=None):
        cfg = self.config
        options = dict(cfg.flight_options)
        if variation.option:
            value = variation.value if variation.model else variation.level
            if variation.option == "stall_section_factor":
                value *= options.get("stall_section_factor", SECTION_FACTOR)
            options[variation.option] = value
        power_variation = variation if variation.catalog else EXPECTED
        power = self.power(power_variation)
        power_key = power_variation.catalog, power_variation.level
        if power_variation.catalog and power_variation.catalog[1] == "usable_energy_wh":
            power_key = None, "expected"
        return evaluate_flight_case(
            cfg.airplane, mass, cg, power, cfg.motors, cfg.inputs.gear,
            bodies=cfg.bodies, atmosphere=atmosphere, checks=checks,
            work=self.work, power_key=power_key, r6_components=pitch_components, **options,
        )

    def case(self, atmosphere, case, payload, variation=EXPECTED, requested=DYNAMIC,
             *, forward=True, aft=True):
        cfg = self.config
        mass = self.mass(case, payload, variation)
        checks = requested if case == "loaded" else requested - {"R11"}
        if not aft:
            checks -= {"R5"}
        if not (forward or aft):
            checks -= {"R6", "R10"}
        pitch_components = self._pitch_components(case, forward, aft)
        rows = {}
        detail = {"case": case, "payload_kg": payload, "mass_kg": mass.mass_kg,
                  "cg_xyz_m": mass.cg_xyz_m, "missing": mass.missing}
        if cfg.airplane is None:
            rows = {key: _missing("Candidate geometry is missing", key) for key in sorted(checks)}
        else:
            ready = checks
            if mass.mass_kg is None or mass.mass_kg <= 0:
                ready = frozenset()
            elif mass.cg_xyz_m is None:
                # Ground forces and first-section stall are independent of CG.
                ready &= {"R3", "R11"}
            if ready != checks:
                reason = "Flight mass or CG is incomplete"
                if mass.missing:
                    reason += " (" + ", ".join(mass.missing) + ")"
                rows.update({key: _missing(reason, key) for key in sorted(checks - ready)})
            flight_checks = (ready & LONGITUDINAL) | ({"trims"} if "R10" in ready else set())
            if ready & {"R7", "R10"}:
                flight_checks |= {"R11"}
            if flight_checks:
                flight = self.flight(
                    atmosphere, mass.mass_kg, mass.cg_xyz_m or (0., 0., 0.), variation, frozenset(flight_checks),
                    pitch_components if "R6" in flight_checks else None,
                )
                detail.update(flight)
                detail["cg_xyz_m"] = mass.cg_xyz_m
                rows.update({name: _adapt(name, result) for name, result in flight["requirements"].items()
                             if name in ready})
                if cfg.power is None and cfg.power_gap:
                    for key in ready & {"R3", "R4", "R5", "R6"}:
                        if rows.get(key, {}).get("status") == "cannot assess":
                            rows[key] = _missing(cfg.power_gap, key)
        control_checks = (checks & {"R7", "R9", "R10"}) - rows.keys()
        if control_checks:
            rows.update(self._control_checks(atmosphere, detail, variation, control_checks))
        detail["requirements"] = _with_case(rows, case, mass, variation)
        return detail

    def _control_checks(self, atmosphere, flight, variation, checks):
        cfg = self.config
        cg = flight.get("cg_xyz_m")
        if cg is None:
            return {key: _missing("A complete mass and CG is required", key) for key in sorted(checks)}
        if cfg.controls is None:
            return {key: _missing("Installed control evaluation is unavailable", key) for key in sorted(checks)}
        if self.controls is None:
            self.controls = cfg.controls(self.design)
        stall = flight.get("stall")
        approach = flight.get("trims", {}).get("slow", {})
        pitch = approach.get("deflection_deg") if not approach.get("power_issue") else None
        if pitch is not None and variation.option == "pitch_trim_offset_deg":
            pitch += variation.value
        reference = None
        if stall and checks & {"R7", "R10"}:
            # Use one nondimensional approach condition across payload trials
            # at the same density and lift-model option. Actual approach
            # speed for this case still uses its own Reynolds-dependent stall.
            lift_option = variation if variation.option == "stall_section_factor" else EXPECTED
            reference = self.flight(
                atmosphere, cfg.max_mass_kg, (0., 0., 0.), lift_option, frozenset(("R11",)),
            )["stall"]
        usable_approach = stall is not None and reference is not None
        output = self.control_result(
            atmosphere, flight["case"], tuple(cg), pitch,
            stall["approach_speed_ms"] if stall else None,
            reference["cl_max_3d"] / 1.3**2 if reference else None,
            usable_approach and "R7" in checks, usable_approach and "R10" in checks,
        )
        rows = {}
        for requirement in sorted(checks):
            if requirement not in output:
                rows[requirement] = _missing("Approach stall speed or CG is unavailable", requirement)
                continue
            row = _adapt(requirement, output[requirement])
            expected = row["margin"]
            if expected is not None and variation.option == "joint_r10_band" and row.get("worst_margin") is not None:
                row["margin"] = row["worst_margin"]
                source = output[requirement]
                row["status"] = _status({"status": source.get("worst_status", source.get("status"))})
            elif expected is not None and requirement == "R10" and row.get("surfaces"):
                effectiveness = 1. + variation.value if variation.option == "avl_authority" else 1.
                row.update(self._yaw_residual(row, pitch, effectiveness))
            elif expected is not None:
                margin = expected
                if requirement == "R7" and variation.option == "avl_authority":
                    if row.get("directions"):
                        governing = min(row["directions"], key=lambda sample: sample["expected_helix"])
                        margin = governing["expected_helix"] * (1. + variation.value) - row["minimum_helix"]
                    elif variation.level == "low" and row.get("worst_margin") is not None:
                        margin = row["worst_margin"]
                row["margin"] = margin
                row["status"] = "passes" if margin >= 0 else "fails"
            rows[requirement] = row
        return rows

    def control_result(self, atmosphere, case, cg, pitch, speed, target_cl, roll, yaw):
        return self.controls.evaluate(
            speed_mps=speed, target_cl=target_cl, cg_xyz_m=cg, pitch_trim_deg=pitch,
            case=case, atmosphere=atmosphere, include_roll=roll, include_yaw=yaw,
        )

    def static_power(self, atmosphere, variation):
        power = self.power(variation if variation.catalog else EXPECTED)
        return power.operating_point(0., atmosphere, open_circuit_v=self.config.flight_options.get("open_circuit_v"))

    @staticmethod
    def _yaw_residual(row, pitch, effectiveness):
        checks = []
        for surface in row["surfaces"]:
            low = surface["travel"]["min_deflection_deg"]
            high = surface["travel"]["max_deflection_deg"]
            yaw = surface["yaw_deg"] / effectiveness
            mixed = pitch + yaw
            checks.append((min(yaw - low, high - yaw), True, surface))
            checks.append((min(mixed - low, high - mixed), False, surface))
        margin, strict, governing = min(checks, key=lambda check: (check[0], not check[1]))
        passes = margin > 0 if strict else margin >= 0
        case = row["case"]
        surface = governing["surface"]
        beta = governing["beta_deg"]
        mode = "yaw alone" if strict else "combined pitch and yaw"
        reason = f"{surface}, {case}, beta {beta:+g}°, {mode} has {margin:+.2f}° residual travel"
        return dict(margin=margin, status="passes" if passes else "fails", reason=reason,
                    governing_surface=surface, governing_beta_deg=beta, governing_mode=mode)

    def _fixed_block(self):
        cfg = self.config
        for key, row in self.fixed.items():
            if row["status"] == "fails":
                return "no passing sample", f"{key} {row['reason']}"
        if set(cfg.mass_cases) != {"empty", "loaded"}:
            return "cannot assess", "Legal P1 requires both empty and loaded mass cases"
        if cfg.airplane is None:
            return "cannot assess", "Candidate geometry is missing"
        if cfg.power is None:
            return "cannot assess", cfg.power_gap or "An approved installed power set is required"
        for key, row in self.fixed.items():
            if row["status"] != "passes":
                return "cannot assess", f"{key} {row['reason']}"
        if cfg.controls is None:
            return "cannot assess", "AVL control evaluation is unavailable"
        if self.controls is None:
            self.controls = cfg.controls(self.design)
        if getattr(self.controls, "executable", True) is None:
            return "cannot assess", "AVL executable is unavailable"
        return None

    @staticmethod
    def _pitch_components(case, forward, aft):
        return tuple(
            name for name, applies in (
                ("slow", forward), ("fast", aft), ("rotation", forward and case == "loaded"),
            ) if applies
        )

    def _payload_case(self, atmosphere, case, payload, variation):
        forward, aft = self._cg_scope(case, payload, variation)
        varied = self.case(
            atmosphere, case, payload, variation, forward=forward, aft=aft,
        )["requirements"]
        if forward and aft:
            return varied

        # Expand a selected estimate to a complete must assessment using the
        # expected condition for the checks the selected endpoint cannot affect.
        # Applying a second estimate here would no longer be one-at-a-time.
        reference_checks = {"R6"}
        if not aft:
            reference_checks.add("R5")
        if not (forward or aft):
            reference_checks.add("R10")
        reference = self.case(
            atmosphere, case, payload, EXPECTED, frozenset(reference_checks),
            forward=not forward, aft=not aft,
        )["requirements"]
        completed = {**reference, **varied}
        if "R6" in reference and "R6" in varied:
            governing = _worst([varied["R6"], reference["R6"]])
            completed["R6"] = {
                **governing,
                "components": {**reference["R6"].get("components", {}), **varied["R6"].get("components", {})},
            }
        return completed

    def _payload_level(self, atmosphere, variation):
        cfg = self.config
        result = {"payload_kg": None, "payload_lb": None}
        if variation != EXPECTED:
            result["variation"] = variation.evidence()
        block = self._fixed_block()
        if block:
            status, reason = block
            return {**result, "status": status, "reason": reason}
        empty = self.mass("empty", 0., variation)
        loaded_base = self.mass("loaded", 0., variation)
        result["empty_mass_kg"] = empty.mass_kg
        if (empty.mass_kg is None or empty.cg_xyz_m is None or
                loaded_base.mass_kg is None or loaded_base.cg_xyz_m is None):
            mass_gaps = ", ".join(sorted(set(empty.missing + loaded_base.missing)))
            return {**result, "status": "cannot assess", "reason": f"Missing mass or CG ({mass_gaps})"}
        if max(empty.mass_kg, loaded_base.mass_kg) > cfg.max_mass_kg:
            return {**result, "status": "no passing sample", "reason": "R1 empty aircraft exceeds legal takeoff mass"}
        cap = cfg.max_mass_kg - max(empty.mass_kg, loaded_base.mass_kg)
        try:
            static = self.static_power(atmosphere, variation if variation.catalog else EXPECTED)
        except ValueError as exc:
            return {**result, "status": "cannot assess", "reason": f"R3 static full-power point unavailable ({exc})"}
        if static["violations"]:
            return {**result, "status": "no passing sample",
                    "reason": "R3 static power limit: " + ", ".join(static["violations"])}
        empty_judgment = self._assess(self._payload_case(atmosphere, "empty", 0., variation))
        if empty_judgment[0] is not True:
            status = "no passing sample" if empty_judgment[0] is False else "cannot assess"
            return {**result, "status": status, "reason": empty_judgment[1]}

        def assess(payload):
            mass = self.mass("loaded", payload, variation)
            if mass.mass_kg is not None and mass.mass_kg > cfg.max_mass_kg + 1e-9:
                return False, "R1 loaded aircraft exceeds legal takeoff mass"
            # Stall and ground roll can disqualify a sample before trim or AVL.
            first = self.case(atmosphere, "loaded", payload, variation, frozenset(("R3", "R11")))
            known = self._assess(first["requirements"])
            if known[0] is False:
                return known
            return self._assess(self._payload_case(atmosphere, "loaded", payload, variation))

        search = payload_search(cap, assess, intervals=cfg.coarse_intervals, tolerance_kg=cfg.mass_tolerance_kg)
        payload = search["payload_kg"]
        return {
            **result, **search, "payload_lb": payload / KG_PER_LB if payload is not None else None,
            "weight_cap_payload_kg": cap, "loaded_r1": "Enforced by the legal P1 weight cap",
        }

    @staticmethod
    def _assess(rows):
        outcomes = [dict(row, requirement=key) for key, row in rows.items()]
        if not outcomes:
            return None, "No applicable requirements were evaluated"
        row = _worst(outcomes)
        if row["status"] == "passes":
            return True, None
        return (False if row["status"] == "fails" else None), f"{row['requirement']} {row['reason']}"

    def _takeoff_limit(self, atmosphere):
        cfg = self.config
        result = {"status": "cannot assess", "mass_kg": None, "mass_lb": None}
        if cfg.airplane is None or cfg.power is None or cfg.motors is None:
            return {**result, "reason": cfg.power_gap or "Geometry and approved propulsion are required for ground roll"}
        gear = cfg.inputs.gear
        if gear.ground_pitch_deg is None or gear.drag_area_m2 is None or gear.rolling_friction is None:
            return {**result, "reason": "Ground pitch, drag area and rolling friction are required"}
        try:
            static = self.static_power(atmosphere, EXPECTED)
        except ValueError as exc:
            return {**result, "reason": f"Static full-power point is unavailable ({exc})"}
        if static["violations"]:
            return {**result, "status": "no passing sample",
                    "reason": "R3 static power limit: " + ", ".join(static["violations"])}
        # Start at the legal takeoff mass, but use it only as a starting point
        # for finding a passing-to-failing bracket. Ground forces at the given
        # attitude have no dependence on CG. The R3-only solve uses datum xyz.
        assess = lambda mass: self.flight(atmosphere, mass, (0., 0., 0.), EXPECTED, frozenset(("R3",)))
        candidate = cfg.max_mass_kg
        trial = assess(candidate)
        row = trial["requirements"]["R3"]
        direction = 1 if row["status"] == "passes" else -1
        lo = hi = None
        for _ in range(12):
            status = row["status"]
            if status == "passes":
                lo, best = candidate, trial
            elif status == "fails":
                hi, failed = candidate, row
            if lo is not None and hi is not None:
                break
            if status not in {"passes", "fails"}:
                return {**result, "status": status, "reason": row["reason"],
                        "confirmed_lower_bound_kg": lo}
            candidate *= 1.25 if direction == 1 else .8
            trial = assess(candidate)
            row = trial["requirements"]["R3"]
        if lo is None or hi is None:
            return {**result, "reason": "Could not bracket a passing-to-failing R3 transition",
                    "confirmed_lower_bound_kg": lo}
        while hi - lo > cfg.mass_tolerance_kg:
            mid = (lo + hi) / 2
            trial = assess(mid)
            row = trial["requirements"]["R3"]
            if row["status"] == "passes":
                lo, best = mid, trial
            elif row["status"] == "fails":
                hi, failed = mid, row
            else:
                return {**result, "status": row["status"], "reason": row["reason"],
                        "confirmed_lower_bound_kg": lo}
        return {
            **result, "status": "bounded", "mass_kg": lo, "mass_lb": lo / KG_PER_LB,
            "reason": f"R3 {failed['reason']}", "ground": best["ground"], "upper_bracket_kg": hi,
            "resolution_kg": cfg.mass_tolerance_kg,
        }

    def curve(self, expected_payload):
        cfg = self.config
        conditions = {(float(da), None): [] for da in cfg.curve_da_ft}
        for da, temperature, label in (
            (cfg.design_da_ft, cfg.design_temperature_c, "design day"),
            (cfg.cold_da_ft, cfg.cold_temperature_c, "cold day"),
        ):
            conditions.pop((float(da), None), None)
            conditions.setdefault((float(da), temperature), []).append(label)
        rows = []
        for (da, temperature), labels in sorted(
            conditions.items(), key=lambda item: (item[0][0], item[0][1] or 0.),
        ):
            atmosphere = _atmosphere(da, temperature)
            payload = expected_payload if "design day" in labels else self._payload_level(atmosphere, EXPECTED)
            takeoff = self._takeoff_limit(atmosphere)
            rows.append(dict(
                da_ft=da, markers=labels, atmosphere=atmosphere.provenance(),
                payload_lb=payload["payload_lb"], takeoff_mass_lb=takeoff["mass_lb"],
                payload=payload, takeoff=takeoff,
            ))
        return rows

    def _cg_bounds(self, case, payload):
        masses = (self.mass(case, payload, variant) for variant in (EXPECTED, *self.variations)
                  if variant == EXPECTED or variant.component is not None)
        positions = [mass.cg_xyz_m[0] for mass in masses if mass.cg_xyz_m is not None]
        return (min(positions), max(positions)) if positions else (None, None)

    def _cg_scope(self, case, payload, variation, bounds=None):
        if variation.component is None:
            return True, True
        cg = self.mass(case, payload, variation).cg_xyz_m
        if cg is None:
            return True, True
        lower, upper = self._cg_bounds(case, payload) if bounds is None else bounds
        return abs(cg[0] - lower) <= 1e-9, abs(cg[0] - upper) <= 1e-9

    def run(self):
        cfg = self.config
        expected = self._payload_level(self.design, EXPECTED)
        payload_extremes = (
            [self._payload_level(self.design, variation) for variation in self.variations]
            if expected["status"] != "cannot assess" and self._fixed_block() is None else []
        )
        payload = _range_summary(expected, payload_extremes)
        loaded = self.mass("loaded", 0.) if "loaded" in cfg.mass_cases else None
        diagnostic = None
        report_payload = expected["payload_kg"]
        if report_payload is None:
            report_payload = 0. if loaded is None or loaded.mass_kg is None else max(0., cfg.max_mass_kg - loaded.mass_kg)
            diagnostic = "Diagnostic loaded case at the weight-cap payload" if report_payload else "Diagnostic loaded case at zero payload"
        flights = {case: self.case(self.design, case, 0. if case == "empty" else report_payload)
                   for case in cfg.mass_cases}
        if diagnostic and "loaded" in flights:
            flights["loaded"]["selection"] = diagnostic
        nominal_rows = {key: [flight["requirements"][key] for flight in flights.values()
                              if key in flight["requirements"]] for key in DYNAMIC}
        extremes = {key: [] for key in DYNAMIC}
        model_variations = [
            Variation(label, level, value, units, option=option, checks=frozenset(checks), model=True)
            for label, units, low, high, option, checks in MODEL_BANDS
            for level, value in (("low", low), ("high", high))
        ]
        model_variations.extend(
            Variation("AVL roll and yaw authority", level, value, "fraction", option="avl_authority",
                      checks=frozenset(("R7", "R10")), model=True)
            for level, value in (("low", -.25), ("high", .25))
        )
        model_variations.append(Variation(
            "Joint AVL authority ±25% and pitch trim ±2°", "low", option="joint_r10_band",
            checks=frozenset(("R10",)), model=True,
        ))
        eligible = {key for key, rows in nominal_rows.items() if rows and
                    all(row["status"] != "cannot assess" for row in rows)}
        cg_bounds = {case: self._cg_bounds(case, nominal["payload_kg"]) for case, nominal in flights.items()}
        if cfg.airplane is not None:
            for variation in [*self.variations, *model_variations]:
                for case, nominal_case in flights.items():
                    checks = frozenset(eligible & variation.checks)
                    if variation.component not in (None, *cfg.inputs.cases[case].placements):
                        continue
                    # Trim and AVL output for unchanged conditions is already
                    # available. Only use affected requirements at each edge.
                    if not checks:
                        continue
                    payload_kg = nominal_case["payload_kg"]
                    forward, aft = self._cg_scope(case, payload_kg, variation, cg_bounds[case])
                    varied_options = variation
                    if variation.option in {"avl_authority", "joint_r10_band"}:
                        # Reuse the nominal aerodynamic condition; the bands
                        # change the authority/command, not the flight trim.
                        varied_options = EXPECTED
                    varied_case = self.case(
                        self.design, case, payload_kg, varied_options, checks, forward=forward, aft=aft,
                    )
                    rows = varied_case["requirements"]
                    if variation.option in {"avl_authority", "joint_r10_band"}:
                        rows = self._control_checks(self.design, varied_case, variation, checks)
                        rows = _with_case(rows, case, self.mass(case, payload_kg), variation)
                    for key, row in rows.items():
                        extremes[key].append(row)
        requirements = {
            key: (_aggregate(key, nominal_rows[key], extremes[key]) if key in DYNAMIC else
                  self._fixed_report(key))
            for key in REQUIREMENTS
        }
        curve = self.curve(expected)
        cold = next(point["payload"] for point in curve if "cold day" in point["markers"])
        cold_payload = cold["payload_kg"]
        cold_flights = {
            case: self.case(self.cold, case, 0. if case == "empty" else
                            report_payload if cold_payload is None else cold_payload, requested=DYNAMIC - {"R11"})
            for case in cfg.mass_cases
        }
        if "loaded" in cold_flights and cold_payload is None:
            cold_flights["loaded"]["selection"] = "Diagnostic loaded case at the design-day study payload"
        flights["cold_day"] = cold_flights
        return StudyResult(requirements, payload, curve, flights, [
            *NOT_CHECKED,
            "Interaction between independent estimates or model bands, except the combined R10 envelope",
            "Nonlinear interaction between lifting-line pitch trim and AVL yaw command",
        ])

    def _fixed_report(self, key):
        raw = self.config.fixed_requirements.get(key, self.fixed[key])
        report = {**self.fixed[key], **raw}
        if raw.get("status") == "passes":
            report["status"] = "passes across the range"
        elif raw.get("status"):
            report["status"] = raw["status"]
        return report


def run_study(config: StudyConfig) -> StudyResult:
    """Evaluate a candidate, retaining missing evidence as an unresolved result."""
    if (not isfinite(config.max_mass_kg) or config.max_mass_kg <= 0 or
            config.coarse_intervals < 2 or not isfinite(config.mass_tolerance_kg) or
            config.mass_tolerance_kg <= 0):
        raise ValueError("Invalid fixed-candidate search configuration")
    if (not config.mass_cases or len(set(config.mass_cases)) != len(config.mass_cases) or
            any(case not in {"empty", "loaded"} or case not in config.inputs.cases for case in config.mass_cases)):
        raise ValueError("Select empty, loaded, or both workbook mass cases")
    return _Study(config).run()
