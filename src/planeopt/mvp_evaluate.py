"""Evaluate declared design checks and keep missing evidence visible."""

from __future__ import annotations

import contextlib
import inspect
import io
import json
import math
import os
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import aerosandbox as asb
import psutil
import yaml

from . import aero, fingerprint
from .atmosphere import Atmosphere
from .mvp_candidate import (
    content_hash, envelope_verdict, local_bytes, print_fit, read_candidate, spar_verdict,
)
from .mvp_controls import (
    AVL_CHORDWISE_PANELS, AVL_TAIL_TARGET_STRIPS, AVL_WING_TARGET_STRIPS,
    CG_REUSE_MAC, CL_TOLERANCE, MOMENT_TOLERANCE, avl_claf,
)
from .mvp_flight import NOT_CHECKED, evaluate_flight_case
from .mvp_inputs import Range, catalog_mass_centres, evaluate_mass, read_workbook
from .mvp_power import (
    PROPELLER_TABLE_POLICIES, InstalledPower, catalog_parts, catalog_power_ranges, motor_rating_notes,
)
from .mvp_runtime import stage
from .mvp_server import child
from .mvp_study import StudyConfig
from .reference import NEURALFOIL_MODEL_SIZE

LB_KG = 0.45359237
# Compatibility adapter for the original SAE intent and longitudinal solver.
SAE_CHECKS = {
    "R1": "takeoff_mass",
    "R2": "installation",
    "R3": "ground_roll",
    "R4": "mission_energy",
    "R5": "static_margin_window",
    "R6": "pitch_trim_throw",
    "R7": "helix_angle",
    "R8": "spar",
    "R9": "vertical_tail_volume",
    "R10": "control_mixing_travel",
    "R11": "stall_speed",
    "P1": "payload_capacity",
}

BANDS = {"drag_fraction": .15, "maximum_lift_fraction": .10, "static_margin_mac": .03,
         "pitch_trim_deg": 2., "power_fraction": .10, "avl_authority_fraction": .25}


_GIT_TIMEOUT_SECONDS = 3


def _kill_tree(process):
    """Kill a helper and every descendant, so none of them keeps its pipes open."""
    # Once the helper is reaped its PID may belong to an unrelated process.
    if process.poll() is not None:
        return
    descendants = []
    try:
        wrapper = psutil.Process(process.pid)
    except psutil.Error:
        wrapper = None
    if wrapper is not None:
        # A stopped wrapper cannot start another child after the listing. A child
        # that git itself starts in that window is still missed.
        with contextlib.suppress(psutil.Error):
            wrapper.suspend()
        with contextlib.suppress(psutil.Error):
            descendants = wrapper.children(recursive=True)
    process.kill()
    for descendant in descendants:
        try:
            descendant.kill()
        except psutil.Error:
            pass


def _bounded_output(command, *, timeout, **options):
    """Return a helper's stdout, killing its whole process tree if the call fails or times out.

    On Windows, Git's wrapper hands its pipes to the real git.exe. subprocess.run
    kills only the wrapper and then reads the pipes without a timeout, so a
    hung git.exe would hold the call forever. Killing every descendant closes
    the pipes, and the final read is bounded as well.
    """
    # The MCP server reads its requests from stdin. A child that inherits that pipe
    # can steal protocol bytes, and on Windows its start-up blocks behind the
    # server's pending read.
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, **options)
    try:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except BaseException:
            # A failed kill must not replace the original failure or skip the drain.
            try:
                _kill_tree(process)
            except Exception:
                # The kill may have stopped the wrapper first; it must not outlive the call.
                with contextlib.suppress(Exception):
                    process.kill()
                with contextlib.suppress(Exception):
                    if process.poll() is None:
                        psutil.Process(process.pid).resume()
            try:
                process.communicate(timeout=1)
            except subprocess.TimeoutExpired:
                pass
            raise
    finally:
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        # On Windows, communicate's reader threads own the pipes and close them when
        # their reads end. Closing them here would block behind a read that a
        # surviving descendant holds open.
        if sys.platform != "win32":
            process.stdout.close()
            process.stderr.close()
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command, stdout, stderr)
    return stdout


def _source_git(package_dir):
    """Describe the checkout that tracks the running package, when available."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}

    def git(*args):
        return _bounded_output(["git", *args], cwd=package_dir, env=env, timeout=_GIT_TIMEOUT_SECONDS).strip()

    try:
        git("ls-files", "--error-unmatch", "--", "mvp_evaluate.py")
        commit = git("rev-parse", "--verify", "HEAD").decode("ascii")
        dirty = bool(git("status", "--porcelain", "--untracked-files=all", "--", "."))
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    return {"commit": commit, "package_dirty": dirty}


def _reference_dimensions(candidate):
    plane = candidate.airplane if candidate else None
    tailless = candidate is not None and candidate.manifest["tail_type"] == "none"
    return {
        "area_convention": "main wing AeroSandbox planform area (true surface area, counted once)",
        "area_m2": float(plane.s_ref) if plane is not None else None,
        "chord_convention": "main wing mean aerodynamic chord",
        "chord_m": float(plane.c_ref) if plane is not None else None,
        "span_convention": ("horizontally projected assembly span including fins and caps" if tailless
                            else "main wing horizontally projected span"),
        "span_m": float(plane.b_ref) if plane is not None else None,
        "coordinate_axes": {"x": "aft", "y": "right", "z": "up"},
        "moment_reference_convention": (
            "Use the full [x, y, z] CG in metres relative to the aircraft datum for each "
            "available flight state. Reused AVL results record their original solved CG. "
            "CG-independent ground-roll solves can use the aircraft datum."
        ),
    }


def _model_settings():
    return {
        "lifting_line": {
            "vortex_core_radius": aero.LL_VORTEX_CORE_RADIUS,
            "spanwise_resolution": inspect.signature(asb.LiftingLine).parameters["spanwise_resolution"].default,
            "neuralfoil_model_size": NEURALFOIL_MODEL_SIZE,
        },
        "stall": {"method": "lifting_line_critical_section", "nominal_section_factor": aero.MVP_SECTION_FACTOR,
                  "ll_reliable_cl": aero.MVP_LL_RELIABLE_CL, "neuralfoil_model_size": NEURALFOIL_MODEL_SIZE},
        "avl": {
            "chordwise_panels": AVL_CHORDWISE_PANELS,
            "claf": avl_claf(),
            "wing_target_strips_per_half": AVL_WING_TARGET_STRIPS,
            "tail_target_strips_per_half": AVL_TAIL_TARGET_STRIPS,
            "matched_lift_tolerance": CL_TOLERANCE,
            "moment_residual_tolerance": MOMENT_TOLERANCE,
            "cg_reuse_mac": CG_REUSE_MAC,
        },
        "ground_roll": {"speed_stations": inspect.signature(evaluate_flight_case).parameters["ground_stations"].default},
        "mass_search": {
            "payload_coarse_intervals": StudyConfig.coarse_intervals,
            "mass_tolerance_kg": StudyConfig.mass_tolerance_kg,
        },
    }


def number(mapping, key, unit):
    item = mapping.get(key)
    if not isinstance(item, dict):
        raise ValueError(f"{key} must declare a value in {unit}")
    value = item.get("value")
    if item.get("unit") != unit or type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{key} must be a finite value in {unit}")
    return value


def row(status, reason, **fields):
    return {"status": status, "reason": reason, **fields}


def ranges(data):
    return {k: Range(*(v[level] for level in ("low", "expected", "high"))) for k, v in data.items()}


CHECK_NUMBERS = {
    "takeoff_mass": {"takeoff_mass_max": "kg", "competition_mass_max": "lb"},
    "installation": {
        "span_exclusive_max": "in", "rules_motor_max": "count", "rules_propeller_max": "count",
        "installed_motors": "count", "installed_propellers": "count", "series_cells": "count",
        "flight_packs": "count", "capacity_max": "mAh", "thrust_line_max_absolute": "deg",
    },
    "ground_roll": {"ground_roll_max": "m", "designer_distance": "ft"},
    "mission_energy": {"mission_duration": "s", "usable_energy_multiplier": "ratio"},
    "static_margin_window": {"static_margin_min": "MAC", "static_margin_max": "MAC"},
    "pitch_trim_throw": {"trim_throw_max": "ratio"},
    "helix_angle": {"wingtip_helix_min": "pb/(2V)"},
    "spar": {},
    "vertical_tail_volume": {"effective_vertical_tail_volume_min": "ratio"},
    "control_mixing_travel": {"absolute_sideslip": "deg"},
    "stall_speed": {"stall_speed_max": "m/s", "approach_speed_max": "m/s"},
    "payload_capacity": {"takeoff_mass_cap": "lb"},
}



HAND_LAUNCH_NUMBERS = {
    "print_fit": {"projected_span_min": "m", "projected_span_max": "m", "build_volume_mm": "mm"},
    "spar": {},
    "envelope_fit": {"propeller_disc_clearance_min": "mm"},
    "static_margin_window": {**CHECK_NUMBERS["static_margin_window"], "static_margin_band": "MAC"},
    "pitch_trim_throw": {**CHECK_NUMBERS["pitch_trim_throw"], "pitch_trim_band": "deg", "elevon_throw": "deg"},
    "throttle_trim_change": {},
    "control_mixing_travel": {},
    "helix_angle": CHECK_NUMBERS["helix_angle"],
    "lateral_directional": {"cn_beta_min": "per rad", "avl_band": "ratio"},
    "stall_speed": {"stall_speed_max": "m/s"},
    "stall_location": {"stall_semispan_max": "ratio", "elevon_section_lift_fraction_max": "ratio"},
    "hand_launch_screen": {"thrust_to_weight_min": "ratio", "launch_speed_max": "m/s", "climb_rate_min": "m/s"},
    "cruise_endurance": {"cruise_duration_min": "s", "usable_energy_multiplier": "ratio"},
    "lateral_modes": {
        "dutch_roll_damping_min": "ratio", "spiral_time_to_double_min": "s", "avl_band": "ratio",
        "dutch_roll_frequency_reference": "rad/s", "dutch_roll_damped_frequency_reference": "rad/s",
        "roll_time_constant_reference": "s",
    },
    "stall_speed_measure": {},
}
PRIMARY_CHECKS = {"payload_capacity", "stall_speed_measure"}
CONFIRMED = {"passes", "passes across the range"}
# Eligibility counts only musts, so a misspelt type would silently drop a requirement.
REQUIREMENT_TYPES = ("must", "target", "primary", "primary measure")


def _hand_launch(intent):
    return intent.get("configuration", {}).get("departure") == "hand_launch"


def _require_kind(catalog, catalog_id, kind, component):
    other = catalog.get(catalog_id, {}).get("kind", kind)
    if other != kind:
        raise ValueError(f"Catalog lacks {kind} {catalog_id!r} for {component}; the catalog lists it as a {other}")


def check_power_set_intent(intent, inputs, catalog):
    """Refuse a power set that breaks the intent's folding-only or allowed-motor rule.

    A part missing from the catalog is left to the power-set checks, which
    name it and keep the dependent requirements open. A rule-bound slot that
    names a catalog part of another kind is refused before the rule.
    """
    configuration = intent.get("configuration", {})
    folding_only = configuration.get("folding_propellers_only", False)
    if type(folding_only) is not bool:
        raise ValueError("configuration.folding_propellers_only must be true or false")
    allowed = configuration.get("allowed_motors")
    if allowed is not None:
        if (not isinstance(allowed, list) or not allowed
                or any(not isinstance(key, str) or not key.strip() for key in allowed)):
            raise ValueError("configuration.allowed_motors must be a nonempty list of catalog motor IDs")
    for motor, propeller, _ in inputs.power_channels:
        motor_id = inputs.parts[motor].catalog_id
        if allowed is not None:
            _require_kind(catalog, motor_id, "motor", motor)
        if allowed is not None and catalog.get(motor_id, {}).get("kind") == "motor" and motor_id not in allowed:
            raise ValueError(
                f"The design intent allows only the motors {allowed}, and {motor} uses {motor_id!r}")
        catalog_id = inputs.parts[propeller].catalog_id
        if folding_only:
            _require_kind(catalog, catalog_id, "propeller", propeller)
        if folding_only and catalog_id in catalog and catalog[catalog_id].get("folding") is not True:
            raise ValueError(
                f"The design intent allows only folding propellers, and {propeller} uses "
                f"{catalog_id!r}, which the catalog does not mark as folding")


def propeller_table_policy(intent):
    """Read how the intent treats operating points above a propeller table's overall RPM or Reynolds range."""
    policy = intent.get("configuration", {}).get("propeller_table_above_range", "refuse")
    if policy not in PROPELLER_TABLE_POLICIES:
        raise ValueError(f"configuration.propeller_table_above_range must be one of {list(PROPELLER_TABLE_POLICIES)}")
    return policy


def parse_requirements(intent):
    """Resolve criteria and validate limits independently of reporting identifiers."""
    if not isinstance(intent, dict) or intent.get("schema_version") != 1:
        raise ValueError("Expected a version-1 design intent")
    specs = intent.get("requirements")
    if not isinstance(specs, list) or not specs or any(not isinstance(spec, dict) for spec in specs):
        raise ValueError("Intent requires a nonempty requirements list")
    legacy = (all("check" not in spec for spec in specs)
              and [spec.get("id") for spec in specs].count("P1") == 1
              and {str(spec.get("id")) for spec in specs} == SAE_CHECKS.keys())
    check_library = HAND_LAUNCH_NUMBERS if _hand_launch(intent) else CHECK_NUMBERS
    requirements = {}
    quantities = {}
    for spec in specs:
        identifier = spec.get("id")
        if not isinstance(identifier, str) or not identifier.strip() or identifier in requirements:
            raise ValueError("Requirement IDs must be unique nonempty strings")
        if spec.get("type") not in REQUIREMENT_TYPES:
            raise ValueError(f"Requirement {identifier!r} has unknown type {spec.get('type')!r}; "
                             f"use one of {', '.join(map(repr, REQUIREMENT_TYPES))}")
        checks = SAE_CHECKS[identifier] if legacy else spec.get("check")
        if isinstance(checks, str):
            checks = [checks]
        if not isinstance(checks, list) or not checks:
            raise ValueError(f"Requirement {identifier!r} must declare a check")
        numbers = spec.get("numbers", {})
        if not isinstance(numbers, dict):
            raise ValueError(f"Requirement {identifier!r} numbers must be a mapping")
        for check in checks:
            if not isinstance(check, str) or check not in check_library:
                raise ValueError(f"Unknown check {check!r} on requirement {identifier!r}")
            if check in quantities:
                raise ValueError(f"Check {check!r} is declared more than once")
            quantities[check] = {
                key: number(numbers, key, unit) for key, unit in check_library[check].items()
            }
        requirements[identifier] = tuple(checks)
    for identifier, checks in requirements.items():
        if len(checks) > 1 and PRIMARY_CHECKS.intersection(checks):
            raise ValueError(f"Primary measure {identifier!r} must declare a single check")
    return requirements, quantities


def requirement_report(requirements, results):
    """Publish library results using the identifiers supplied by the designer."""
    reports = {}
    confidence = {
        "fails": 0, "passes at expected, fails at an extreme": 1, "did not converge": 2,
        "cannot assess": 3, "open": 3, "passes": 4, "passes across the range": 4,
    }
    for identifier, checks in requirements.items():
        checks = [check for check in checks if check not in PRIMARY_CHECKS]
        if not checks:
            continue
        evidence = {check: results.get(check, row("cannot assess", "Required evidence unavailable"))
                    for check in checks}
        governing = min(evidence.values(), key=lambda verdict: confidence[verdict["status"]])
        reports[identifier] = governing if len(evidence) == 1 else {**governing, "checks": evidence}
    return reports


def _report_study_evidence(value, labels):
    """Translate internal SAE solver labels in evidence and search reasons."""
    if isinstance(value, list):
        return [_report_study_evidence(item, labels) for item in value]
    if isinstance(value, tuple):
        return tuple(_report_study_evidence(item, labels) for item in value)
    if isinstance(value, dict):
        report = {}
        for key, item in value.items():
            if key == "requirements" and isinstance(item, dict) and item.keys() <= SAE_CHECKS.keys():
                checks_by_id = {}
                results = {}
                for solver_id, evidence in item.items():
                    check = SAE_CHECKS[solver_id]
                    checks_by_id.setdefault(labels[solver_id], []).append(check)
                    results[check] = _report_study_evidence(evidence, labels)
                report[key] = requirement_report(checks_by_id, results)
            else:
                report[labels.get(key, key)] = _report_study_evidence(item, labels)
        return report
    if isinstance(value, str):
        label, sep, reason = value.partition(" ")
        if label in labels:
            return labels[label] + sep + reason
    return value


def flight_policy(days, quantities):
    reserve = quantities.get("mission_energy", {}).get("usable_energy_multiplier", 1.)
    liftoff = number(days, "liftoff_to_stall", "ratio")
    approach = number(days, "approach_to_stall", "ratio")
    approach_max = quantities.get("stall_speed", {}).get("approach_speed_max", 1.)
    climb_angle = number(days, "climb_angle_max", "deg")
    if not (0 < reserve <= 1 and liftoff >= 1 and approach >= 1 and approach_max > 0
            and 0 < climb_angle < 90):
        raise ValueError("Invalid flight speed ratio, approach limit, usable energy or climb angle")
    curve = days.get("takeoff_density_altitude_curve", {})
    low, high = (number({key: {"value": curve.get(key), "unit": curve.get("unit")}}, key, "ft")
                 for key in ("low", "high"))
    if low > high:
        raise ValueError("Density altitude curve bounds must be ordered")
    altitudes = (low,) if low == high else tuple(low + (high-low)*i/8 for i in range(8)) + (high,)
    watts = _avionics_power(days)
    min_angle = number(days, "gear_stability_min", "deg")
    if not 0 < min_angle < 90:
        raise ValueError("Minimum gear stability angle must be between 0 and 90 degrees")
    opts = dict(liftoff_to_stall=liftoff, approach_to_stall=approach, approach_speed_max_ms=approach_max,
                climb_angle_max_deg=climb_angle, avionics_power_w=watts.expected)
    runway = quantities.get("ground_roll")
    window = quantities.get("static_margin_window")
    opts.update(
        ground_roll_max_m=min(runway["ground_roll_max"], runway["designer_distance"] * .3048) if runway else 1.,
        stall_max_ms=quantities.get("stall_speed", {}).get("stall_speed_max", 1.),
        mission_duration_s=quantities.get("mission_energy", {}).get("mission_duration", 1.),
        climb_height_m=number(days, "climb_height", "ft") * .3048,
        static_margin_window=tuple(window["static_margin_" + end] for end in ("min", "max")) if window else (0., 1.),
        trim_throw_fraction=quantities.get("pitch_trim_throw", {}).get("trim_throw_max", 1.),
    )
    return reserve, altitudes, watts, opts, min_angle



def _avionics_power(days):
    aux = days.get("avionics_power", {})
    watts = Range(*(number({key: {"value": aux.get(key), "unit": aux.get("unit")}}, key, "W")
                    for key in ("low", "expected", "high")))
    if not 0 <= watts.low <= watts.expected <= watts.high:
        raise ValueError("Avionics power bounds must be nonnegative and ordered")
    return watts


def hand_launch_policy(days):
    elevation = number(days, "field_elevation", "m")
    pressure = Atmosphere.from_density_altitude(elevation).pressure_pa
    design, warm = (Atmosphere.from_pressure_temperature(
        pressure, number(days[day], "temperature", "degC") + 273.15,
    ) for day in ("design_day", "warm_day"))
    launch_ratio = number(days, "launch_to_stall", "ratio")
    climb_angle = number(days, "climb_angle_max", "deg")
    if launch_ratio < 1 or not 0 < climb_angle < 90:
        raise ValueError("Invalid hand-launch speed ratio or climb angle")
    return design, warm, launch_ratio, climb_angle, _avionics_power(days)


def _power_installation(inputs, catalog, reserve, table_policy="refuse"):
    channels = tuple(tuple(inputs.parts[key].catalog_id for key in channel)
                     for channel in inputs.power_channels)
    battery_id = inputs.parts["battery"].catalog_id

    def power(variations):
        return InstalledPower.from_catalog(catalog, channels, battery_id, variations=variations,
                                           usable_energy_multiplier=reserve, table_above_range=table_policy)

    gap = ""
    try:
        power({})
    except ValueError as error:
        gap = str(error)
    parameters = {
        (key, field): Range(*(spec[level] for level in ("low", "expected", "high")))
        for channel in channels
        for (key, field), spec in catalog_power_ranges(catalog, *channel, battery_id).items()
    }
    motors = tuple(inputs.parts[key] for key in inputs.motor_ids)
    return (None if gap else power), parameters, gap, motors


def _motor_ratings(inputs, catalog):
    return motor_rating_notes(catalog, [inputs.parts[motor].catalog_id for motor, _, _ in inputs.power_channels])


def _check_row(passed, reason, detail=None, *, unresolved="open"):
    return row(unresolved if passed is None else "passes" if passed else "fails", reason, **(detail or {}))

def empty_mass_check(mass, inputs, cap):
    base = mass("empty", 0., "expected", None)
    if base.mass_kg is None:
        return row("cannot assess", ", ".join(base.missing))
    worst_mass = base.mass_kg
    governing = None
    missing = set()
    for component in inputs.cases["empty"].placements:
        for level in ("low", "high"):
            end = mass("empty", 0., level, component)
            if end.mass_kg is None:
                missing.update(end.missing)
            elif end.mass_kg > worst_mass:
                worst_mass = end.mass_kg
                varied_mass = next(p.mass_kg for p in end.components if p.component_id == component)
                governing = dict(input=f"{component} mass", level=level, value=varied_mass, units="kg")
    evidence = dict(case="empty", units="kg", margin=cap-worst_mass,
                    expected_margin=cap-base.mass_kg, mass_kg=worst_mass)
    if governing:
        evidence["variation"] = governing
    if base.mass_kg > cap:
        return row("fails", f"Expected empty mass {base.mass_kg:.4f} kg exceeds {cap:.4f} kg",
                   extreme_margin=cap-worst_mass, **evidence)
    if worst_mass > cap:
        return row("passes at expected, fails at an extreme",
                   f"{governing['input']} at {governing['value']:.4f} kg gives empty mass {worst_mass:.4f} kg",
                   extreme_margin=cap-worst_mass, **evidence)
    if missing:
        return row("cannot assess", ", ".join(sorted(missing)), **evidence)
    return row("passes", "Empty mass checked at expected and component extremes. "
               "The loaded P1 mass cap is enforced by construction.", **evidence)



def installation_check(candidate, inputs, catalog, req):
    gaps, failures = [], []
    if candidate is None:
        gaps.append("projected span awaits geometry")
    else:
        span = float(candidate.airplane.b_ref) / .0254
        if span >= req["span_exclusive_max"]:
            failures.append(f"{span:.3f} in projected span reaches the exclusive limit")
    for case, entry in inputs.cases.items():
        installed = [inputs.parts[k] for k in entry.placements]
        counts = {}
        for kind in ("motor", "propeller", "battery"):
            counts[kind] = sum(catalog.get(p.catalog_id, {}).get("kind") == kind for p in installed)
        unknown = [p.name for p in installed if p.mass_model == "catalog" and p.catalog_id not in catalog]
        if unknown:
            gaps.append(f"{case} catalog identity missing for {', '.join(unknown)}")
        if not unknown and (
            counts["motor"] != req["installed_motors"] or
            counts["motor"] > req["rules_motor_max"] or
            counts["propeller"] != req["installed_propellers"] or
            counts["propeller"] > req["rules_propeller_max"] or
            counts["battery"] != req["flight_packs"]
        ):
            failures.append(f"{case} installed part counts {counts}")
    pack = catalog.get(inputs.parts["battery"].catalog_id)
    if pack is None:
        gaps.append("flight pack identity is unknown")
    elif (pack.get("kind") != "battery" or pack.get("chemistry") != "LiPo" or
          pack.get("cells") != req["series_cells"] or
          (pack.get("capacity_mah") is not None and pack["capacity_mah"] > req["capacity_max"]) or
          pack.get("status") == "discontinued"):
        failures.append("flight pack fails the commercial 4S LiPo requirement")
    elif pack.get("capacity_mah") is None:
        gaps.append(f"Catalog battery {pack['id']!r} lacks capacity_mah")
    pitch = inputs.gear.ground_pitch_deg
    endpoint = candidate.manifest.get("study", {}).get("liftoff_pitch_deg") if candidate else None
    if pitch is None or endpoint is None:
        gaps.append("ground or liftoff attitude unavailable for thrust-line envelope")
    for part_id in inputs.motor_ids:
        axis = inputs.parts[part_id].thrust_axis_xyz
        if axis is None:
            gaps.append(f"{part_id} thrust axis missing")
            continue
        angles = [a for a in (pitch, endpoint) if a is not None]
        if any(not math.isfinite(a) or abs(a) >= 90 for a in angles):
            raise ValueError("Ground and liftoff pitch must be finite and within ±90°")
        if len(angles) == 2:
            # Vertical thrust is sinusoidal; a maximum can lie between endpoints.
            peak = math.degrees(math.atan2(-axis[0], axis[2]))
            angles.extend(a for a in (peak-180, peak, peak+180) if min(pitch, endpoint) < a < max(pitch, endpoint))
        for angle in angles:
            theta = math.radians(angle)
            vertical = -axis[0]*math.sin(theta) + axis[2]*math.cos(theta)
            axis_angle = math.degrees(math.asin(max(-1., min(1., vertical))))
            if abs(axis_angle) > req["thrust_line_max_absolute"]:
                failures.append(f"{part_id} thrust line {axis_angle:.2f}° at pitch {angle}°")
    if failures:
        return row("fails", "; ".join(failures), not_checked=gaps)
    if gaps:
        return row("cannot assess", "; ".join(gaps))
    return row("passes", "Span, installed component counts, pack and thrust-line envelope through the declared liftoff attitude checked")


def evaluate(design: Path, revision: str, cases, predicted_payload_lb, catalog_dir: Path, light_revision=None,
             pitch_cross_check="auto"):
    with stage("evaluation"):
        return _evaluate(design, revision, cases, predicted_payload_lb, catalog_dir, light_revision, pitch_cross_check)


@dataclass(frozen=True)
class _BoundInputs:
    intent: dict
    declared: dict
    quantities: dict
    table_policy: str
    hand_launch: bool
    inputs: object
    selected: list
    geometry: Path
    candidate: object
    cross_check: dict | None
    catalog: dict
    hashes: dict


def _read_bound_inputs(design, revision, cases, predicted_payload_lb, catalog_dir, cross_check_setting):
    if predicted_payload_lb is not None and (
        not math.isfinite(predicted_payload_lb) or predicted_payload_lb < 0
    ):
        raise ValueError("Predicted payload must be a finite, nonnegative weight in pounds")
    with stage("intent_workbook_read"):
        intent_bytes = local_bytes(design, "intent.yaml")
        workbook_bytes = local_bytes(design, "workbook.xlsx")
        intent = yaml.safe_load(intent_bytes)
        declared, quantities = parse_requirements(intent)
        table_policy = propeller_table_policy(intent)
    hand_launch = _hand_launch(intent)
    if hand_launch and intent["configuration"].get("tail") != "none":
        raise ValueError("The hand-launch study requires a tailless configuration")
    if hand_launch and predicted_payload_lb is not None:
        raise ValueError("Payload prediction is unavailable for a hand-launch study")
    if not hand_launch and cross_check_setting != "auto":
        raise ValueError("pitch_cross_check applies only to a flying-wing study")
    with stage("workbook_parse"):
        inputs = read_workbook(io.BytesIO(workbook_bytes), intent)
    selected = sorted(inputs.cases if cases is None else cases)
    if not selected or set(selected) - inputs.cases.keys() or len(set(selected)) != len(selected):
        raise ValueError(f"Select distinct mass cases from {', '.join(inputs.cases)}")
    geometry = design / "geometry"
    if geometry.resolve().parent != design.resolve():
        raise ValueError("Geometry directory leaves the design")
    with stage("geometry_read"):
        candidate = read_candidate(child(geometry, revision))
    if candidate and (candidate.manifest["tail_type"] == "none") != hand_launch:
        raise ValueError("Candidate tail type and the intent's departure configuration disagree")
    cross_check = None
    if hand_launch:
        from .mvp_fw_study import pitch_cross_check

        cross_check = pitch_cross_check(cross_check_setting, candidate)
    with stage("catalog_and_input_hashes"):
        catalog = catalog_parts(catalog_dir)
        check_power_set_intent(intent, inputs, catalog)
        hashes = {"intent.yaml": content_hash(intent_bytes), "workbook.xlsx": content_hash(workbook_bytes),
                  "catalog": content_hash(json.dumps(catalog, sort_keys=True).encode())}
        if candidate:
            hashes.update(candidate.hashes)
            if candidate.export_mode == "light":
                for key, name in (("workbook_sha256", "workbook.xlsx"), ("catalog_sha256", "catalog")):
                    if candidate.manifest[key] != hashes[name]:
                        raise ValueError(f"Light candidate {name} binding is stale. Export the candidate again")
    return _BoundInputs(intent, declared, quantities, table_policy, hand_launch, inputs, selected,
                        geometry, candidate, cross_check, catalog, hashes)


def _bound_avl():
    from .mvp_fw_avl import default_avl_command

    command = default_avl_command() or ""
    digest = None
    if command:
        try:
            digest = content_hash(Path(command).read_bytes())
        except OSError:
            command = ""
    return command, digest


def _mass_setup(candidate, inputs, catalog, hashes, *, hand_launch):
    geo_inputs = {}
    if candidate:
        props = candidate.manifest.get("mass_geometry", {})
        geo_inputs = dict(
            surface_areas_m2={w.name: float(w.area()) for w in candidate.airplane.wings},
            geometry_stations_xyz_m=props.get("stations_xyz_m", {}),
            spar_lengths_m=props.get("spar_lengths_m", {}),
            spar_stock_linear_mass_kg_m=ranges(props.get("spar_linear_mass_kg_m", {})),
        )
        if hand_launch:
            from .mvp_inputs import flying_wing_mass_elements
            surfaces, spars = flying_wing_mass_elements(
                candidate, workbook_sha256=hashes["workbook.xlsx"], catalog_sha256=hashes["catalog"],
            )
            geo_inputs.update(surface_mass_elements=surfaces, spar_mass_elements=spars)
            if candidate.export_mode == "light":
                geo_inputs["spar_stock_source"] = "WingBuilder section estimate of spar length with candidate spar stock"
    cat_masses = ranges({key: entry["mass_kg"] for key, entry in catalog.items() if "mass_kg" in entry})
    mass_centres = catalog_mass_centres(catalog)
    mass_differences = {
        key: dict(catalog_id=part.catalog_id, workbook_kg=asdict(part.mass_kg),
                  catalog_kg=asdict(cat_masses[part.catalog_id]),
                  installation_allowance_kg=asdict(part.installation_allowance_kg) if part.installation_allowance_kg else None,
                  applied="measured" if part.measured_mass_kg is not None else "catalog")
        for key, part in inputs.parts.items()
        if part.mass_model == "catalog" and part.mass_kg and part.catalog_id in cat_masses
        and part.mass_kg != cat_masses[part.catalog_id]
    }

    def mass(case, payload, level="expected", part=None):
        return evaluate_mass(inputs, case, payload_kg=0. if case == "empty" else payload,
                             mass_level=level, varied_component=part,
                             catalog_masses_kg=cat_masses, catalog_mass_centres_m=mass_centres, **geo_inputs)

    return mass, mass_differences


def _hand_launch_setup(candidate, inputs, catalog, mass, selected, declared, quantities, study, policy,
                       *, cross_check, table_policy, reserve):
    from .mvp_fw_study import HandLaunchSetup

    design, warm, launch_ratio, climb_angle, watts = policy
    power, parameters, gap, motors = _power_installation(inputs, catalog, reserve, table_policy)
    return HandLaunchSetup(
        candidate=candidate, inputs=inputs, mass=mass, mass_cases=tuple(selected), power=power,
        power_ranges=parameters, power_gap=gap, motors=motors, quantities=quantities,
        design_atmosphere=design, warm_atmosphere=warm,
        study={**study, "climb_angle_max_deg": climb_angle}, launch_to_stall=launch_ratio,
        avionics_power_w=watts,
        requirement_ids={check: identifier for identifier, checks in declared.items() for check in checks},
        pitch_cross_check=cross_check,
    )


@dataclass(frozen=True)
class FlyingWingScreenInputs:
    setup: object
    avl_command: str
    input_hashes: dict
    provenance: dict
    catalog: dict
    intent: dict


def prepare_flying_wing_screen(design: Path, revision: str, catalog_dir: Path):
    """Authenticate the same inputs as evaluation and prepare the supported light study."""
    return _prepare_flying_wing_screen(design, revision, catalog_dir)


def _prepare_flying_wing_screen(design, revision, catalog_dir, *, allow_full_fixture=False):
    """Share setup with numerical fixtures while keeping full exports out of the public screen."""
    from .mvp_fw_avl import avl_execution
    from .mvp_fw_study import has_avl_pitch_authority

    bound = _read_bound_inputs(design, revision, None, None, catalog_dir, "auto")
    candidate = bound.candidate
    if (not bound.hand_launch or candidate is None or (candidate.export_mode != "light" and not allow_full_fixture)
            or not has_avl_pitch_authority(candidate)):
        raise ValueError("Flying-wing screens require a complete finned hand-launch light export with "
                         "full-geometry AVL pitch authority. Use evaluate_candidate for this configuration")
    policy = hand_launch_policy(bound.intent["flight_cases"])
    reserve = bound.quantities.get("cruise_endurance", {}).get("usable_energy_multiplier", 1.)
    if not 0 < reserve <= 1:
        raise ValueError("Usable energy multiplier must be in (0, 1]")
    study = candidate.manifest.get("study", {})
    speed = study.get("cruise_speed_ms")
    if type(speed) not in (int, float) or not math.isfinite(speed) or speed <= 0:
        raise ValueError("Flying-wing screens require a finite positive declared cruise speed. Use evaluate_candidate")
    command, digest = _bound_avl()
    if not command:
        raise ValueError("Flying-wing screens require a readable AVL executable. Use evaluate_candidate to review available evidence")
    mass, _ = _mass_setup(candidate, bound.inputs, bound.catalog, bound.hashes, hand_launch=True)
    setup = _hand_launch_setup(
        candidate, bound.inputs, bound.catalog, mass, bound.selected, bound.declared, bound.quantities,
        study, policy, cross_check=bound.cross_check, table_policy=bound.table_policy, reserve=reserve,
    )
    provenance = dict(
        model_sha256=fingerprint._package_digest().hex(), source_git=_source_git(Path(__file__).resolve().parent),
        solver_versions=fingerprint.solver_versions(command), reference_dimensions=_reference_dimensions(candidate),
        model_settings=_model_settings(), avl_executable_sha256=digest, avl_execution=avl_execution(),
    )
    return FlyingWingScreenInputs(setup, command, bound.hashes, provenance, bound.catalog, bound.intent)


def _evaluate(design, revision, cases, predicted_payload_lb, catalog_dir, light_revision, cross_check_setting):
    bound = _read_bound_inputs(design, revision, cases, predicted_payload_lb, catalog_dir, cross_check_setting)
    intent, declared, quantities = bound.intent, bound.declared, bound.quantities
    candidate, inputs, selected, catalog, hashes = (bound.candidate, bound.inputs, bound.selected,
                                                    bound.catalog, bound.hashes)
    hand_launch = bound.hand_launch
    finalist = None
    if hand_launch and candidate and candidate.export_mode == "full":
        from .mvp_fw_finalist import NO_LIGHT_REVISION, finalist_match

        if light_revision not in (None, NO_LIGHT_REVISION):
            child(bound.geometry, light_revision)
        with stage("finalist_match"):
            finalist = finalist_match(bound.geometry, candidate, light_revision,
                                      workbook_sha256=hashes["workbook.xlsx"], catalog_sha256=hashes["catalog"])
    elif light_revision is not None:
        raise ValueError("light_revision applies only to a full flying-wing export")
    if hand_launch:
        from .mvp_fw_avl import avl_execution

        avl_command, avl_sha256 = _bound_avl()
        versions = fingerprint.solver_versions(avl_command)
    else:
        versions = fingerprint.solver_versions()
    model_hash = fingerprint._package_digest().hex()
    legal = quantities.get("takeoff_mass")
    payload_cap = quantities.get("payload_capacity")
    target = min(
        legal["takeoff_mass_max"] if legal else math.inf,
        legal["competition_mass_max"] * LB_KG if legal else math.inf,
        payload_cap["takeoff_mass_cap"] * LB_KG if payload_cap else math.inf,
    )
    mass, mass_differences = _mass_setup(candidate, inputs, catalog, hashes, hand_launch=hand_launch)
    unknown = "Awaiting WingBuilder candidate geometry" if candidate is None else "Flight case unavailable"
    requirements = {check: row("cannot assess", unknown) for check in quantities}
    if "takeoff_mass" in quantities:
        requirements["takeoff_mass"] = empty_mass_check(mass, inputs, target)
    if "installation" in quantities:
        requirements["installation"] = installation_check(candidate, inputs, catalog, quantities["installation"])
    if hand_launch:
        for check, evaluator in {
            "print_fit": lambda: print_fit(candidate, **quantities["print_fit"]),
            "spar": lambda: spar_verdict(candidate, hashes["workbook.xlsx"], catalog_sha256=hashes["catalog"],
                                         include_detail=True),
            "envelope_fit": lambda: envelope_verdict(
                candidate, hashes["workbook.xlsx"], hashes["catalog"], inputs=inputs, catalog=catalog,
                **quantities["envelope_fit"],
            ),
        }.items():
            if check in quantities:
                with stage(check):
                    requirements[check] = _check_row(*evaluator())
        if "hand_launch_screen" in quantities:
            requirements["hand_launch_screen"] = row("open", "Hand launch requires designer approval")
    elif "spar" in quantities:
        requirements["spar"] = _check_row(*spar_verdict(candidate), unresolved="cannot assess")
    flight_cases = intent["flight_cases"]
    policy = hand_launch_policy(flight_cases) if hand_launch else flight_policy(flight_cases, quantities)
    study_opts = candidate.manifest.get("study", {}) if candidate else {}
    comparison = dict(intent_sha256=hashes["intent.yaml"], flight_cases=flight_cases,
                      mass_cases=selected, model_digest=model_hash, solver_versions=versions, catalog_sha256=hashes["catalog"],
                      runway_friction=asdict(inputs.gear.rolling_friction) if inputs.gear and inputs.gear.rolling_friction else None,
                      model_bands=BANDS, neuralfoil=NEURALFOIL_MODEL_SIZE, avl_claf=avl_claf(),
                      study_speeds={k: study_opts.get(k) for k in (
                          "cruise_speed_ms", "fast_speed_ms", "climb_speed_ms", "approach_s",
                          "avl_command", "full_roll_deg")})
    provenance = dict(
        model_sha256=model_hash, source_git=_source_git(Path(__file__).resolve().parent),
        solver_versions=versions, reference_dimensions=_reference_dimensions(candidate),
        model_settings=_model_settings(),
    )
    if hand_launch:
        comparison["avl_executable_sha256"] = avl_sha256
        provenance["avl_executable_sha256"] = avl_sha256
        provenance["avl_execution"] = avl_execution()
    record = dict(kind="evaluation", revision=revision, input_hashes=hashes,
                  provenance=provenance, catalog_mass_differences=mass_differences,
                  comparison_conditions=comparison, requirements=requirements,
                  payload=dict(expected_lb=None, low_lb=None, high_lb=None, reason=unknown,
                               status="cannot assess"), prediction_lb=predicted_payload_lb,
                  prediction_disagrees_by_factor_of_two=None,
                  mass_cases={k:asdict(mass(k, 0., "expected", None)) for k in selected},
                  geometry_fidelity=candidate.fidelity if candidate else {},
                  mass_case_payload_kg=0., plots={"planform":candidate.planform() if candidate else []},
                  not_checked=[unknown, *NOT_CHECKED] if candidate is None else [])
    if hand_launch:
        if candidate:
            record["export_mode"] = candidate.export_mode
        if finalist:
            record["finalist_match"] = finalist
        return _evaluate_hand_launch(
            record, intent, declared, quantities, candidate, inputs, catalog, mass, selected, study_opts, policy,
            avl_command=avl_command, cross_check=bound.cross_check, table_policy=bound.table_policy,
        )
    if candidate:
        _run_candidate(record, candidate, inputs, catalog, quantities, flight_cases, target, mass,
                       selected, study_opts, policy, table_policy=bound.table_policy)
    record["requirements"] = requirement_report(declared, record["requirements"])
    check_ids = {check: identifier for identifier, checks in declared.items() for check in checks}
    labels = {key: check_ids.get(check, check) for key, check in SAE_CHECKS.items()}
    for field in ("flight_evidence", "payload"):
        if field in record:
            record[field] = _report_study_evidence(record[field], labels)
    if "density_altitude" in record["plots"]:
        record["plots"]["density_altitude"] = _report_study_evidence(record["plots"]["density_altitude"], labels)
    estimate = record["payload"].get("expected_lb")
    if predicted_payload_lb is not None and estimate is not None:
        record["prediction_disagrees_by_factor_of_two"] = (
            max(estimate, predicted_payload_lb) > 2 * min(estimate, predicted_payload_lb))
    return record



def _evaluate_hand_launch(record, intent, declared, quantities, candidate, inputs, catalog,
                          mass, selected, study, policy, *, avl_command, cross_check, table_policy="refuse"):
    design, warm, launch_ratio, climb_angle, watts = policy
    reserve = quantities.get("cruise_endurance", {}).get("usable_energy_multiplier", 1.)
    if not 0 < reserve <= 1:
        raise ValueError("Usable energy multiplier must be in (0, 1]")
    record.pop("payload")
    record.pop("prediction_lb")
    record.pop("prediction_disagrees_by_factor_of_two")
    record.pop("mass_case_payload_kg")
    complete_cases = set(selected) == inputs.cases.keys()
    record["departure"] = "hand_launch"
    record["comparison_conditions"]["atmospheres"] = {
        "design_day": design.provenance(), "warm_day": warm.provenance(),
    }
    record["solver_settings"] = dict(study, launch_to_stall=launch_ratio, climb_angle_max_deg=climb_angle,
                                     usable_energy_multiplier=reserve, avionics_power_w_range=asdict(watts))
    if table_policy != "refuse":
        record["solver_settings"]["propeller_table_above_range"] = table_policy
    measure = dict(expected=None, low=None, high=None, station=None, unit="m/s", status="open",
                   reason="Warm-day stall estimate unavailable")
    cg = dict(status="open", min_mm=None, max_mm=None, width_mm=None, cruise_trim_deg=None,
              reason="A recommended CG requires closed static margin, trim and roll evidence")
    record["not_checked"] = ["Awaiting WingBuilder candidate geometry"] if candidate is None else []
    light = record.get("export_mode") == "light"
    if light:
        record["not_checked"].append(
            "Flight estimates use section-derived spar mass and mass moments and the design-law cap span. "
            "CAD spar fit, installation clearances, skin fidelity and capped-fin print fit await full CAD export."
        )
    finalist = record.get("finalist_match")
    if finalist and finalist["status"] == "not verified":
        record["not_checked"].append(finalist["reason"])
    record["not_checked"].extend(record["requirements"].get("envelope_fit", {}).get("not_checked", []))
    from .mvp_fw_study import pitch_cross_check_outcome, run_hand_launch

    record["pitch_cross_check"] = cross_check
    if candidate and not any(check not in {"print_fit", "spar", "envelope_fit"} for check in quantities):
        record["pitch_cross_check"] = {**cross_check, "effective": "off", "reason": "The intent has no flight checks"}
    elif candidate:
        setup = _hand_launch_setup(
            candidate, inputs, catalog, mass, selected, declared, quantities, study, policy,
            cross_check=cross_check, table_policy=table_policy, reserve=reserve,
        )
        with stage("hand_launch_study"):
            result = run_hand_launch(setup, avl_command=avl_command)
        def confirmed_cases(verdict):
            status = {"pass": "passes", "fail": "fails"}.get(verdict["status"], verdict["status"])
            report = {**verdict, "status": status}
            if not complete_cases and status in CONFIRMED:
                report.update(status="open", reason="Only a subset of required mass cases was evaluated",
                              conditional_evidence=verdict)
            return report

        record["requirements"].update({check: confirmed_cases(verdict) for check, verdict in result.checks.items()})
        record["library_checks"] = {check: confirmed_cases(verdict)
                                    for check, verdict in result.library_checks.items()}
        if "hand_launch_screen" in record["requirements"]:
            record["requirements"]["hand_launch_screen"]["status"] = "open"
        record["flight_evidence"] = result.flights
        record["not_checked"].extend(result.not_checked)
        record["not_checked"].extend([setup.power_gap] if setup.power_gap else _motor_ratings(inputs, catalog))
        measure.update(result.stall_measure)
        if measure["expected"] is not None and "reason" not in result.stall_measure:
            measure["reason"] = "Warm-day bare main-wing first-section stall estimate"
        cg.update(result.recommended_cg)
        record["tracked"] = result.tracked
        stall = result.section_lift.get("warm", {}).get("expected", {})
        record["plots"]["section_lift"] = [
            dict(y_m=y, cl=cl, cl_max=maximum)
            for y, cl, maximum in sorted(zip(stall.get("stations_y", []), stall.get("stations_cl_at_stall", []),
                                              stall.get("stations_cl_max", []), strict=True))
        ]
        if measure["station"] and "critical_semispan_fraction" in stall:
            measure["station"] = dict(measure["station"], span_fraction=stall["critical_semispan_fraction"])
        if record["plots"]["section_lift"]:
            record["plots"]["section_lift_basis"] = "Bare main-wing lifting-line prediction at first section stall"

    record["pitch_cross_check"] = {**record["pitch_cross_check"], **pitch_cross_check_outcome(
        record.get("flight_evidence") or {}, record["pitch_cross_check"]["effective"])}
    if finalist:
        # As a library check, an unverified match blocks eligibility and is listed with the blockers.
        unverified = finalist["status"] == "not verified"
        record.setdefault("library_checks", {})["finalist_match"] = row("open" if unverified else "passes",
                                                                         finalist["reason"])
    checks = record["requirements"]
    report = requirement_report(declared, checks)
    specs = {spec["id"]: spec for spec in intent["requirements"]}
    eligibility = _eligibility(report, specs, selected, inputs.cases, record.get("library_checks"))
    if light and eligibility["eligibility"] == "eligible":
        eligibility.update(eligibility="open", eligibility_reason="Pending full CAD export")
    cg["flight_release_status"] = {
        "eligible": "requirements_pass", "ineligible": "blocked", "open": "pending",
    }[eligibility["eligibility"]]
    cg["flight_release_blockers"] = eligibility["blockers"]
    cg["flight_release_reason"] = eligibility["eligibility_reason"]
    record["recommended_cg"] = cg
    record["requirements"] = {key: {**verdict, "type": specs[key].get("type"),
                                    "criteria": list(declared[key])}
                              for key, verdict in report.items()}
    for identifier, criteria in declared.items():
        if criteria == ("stall_speed_measure",):
            record["primary_measure"] = dict(measure, id=identifier, direction="minimize",
                                             **eligibility)
    return record


def _eligibility(report, specs, selected, all_cases, library_checks=None):
    musts = {key: verdict for key, verdict in report.items() if specs[key].get("type") == "must"}
    musts.update(library_checks or {})
    failures = [key for key, verdict in musts.items() if verdict["status"] == "fails"]
    unresolved = [key for key, verdict in musts.items() if verdict["status"] not in CONFIRMED]
    if failures:
        return dict(eligibility="ineligible", blockers=failures, eligibility_reason="A must requirement failed")
    if set(selected) != all_cases.keys():
        return dict(eligibility="open", blockers=unresolved, eligibility_reason="Some required mass cases are unselected")
    if unresolved or not musts:
        return dict(eligibility="open", blockers=unresolved, eligibility_reason="All must requirements need confirmed evidence")
    return dict(eligibility="eligible", blockers=[], eligibility_reason="Every must requirement passed")

def _run_candidate(record, candidate, inputs, catalog, quantities, days, target, mass, cases, study, policy,
                   *, table_policy="refuse"):
    from .mvp_controls import ControlEvaluator
    from .mvp_study import run_study

    reserve, altitudes, watts, flight_opts, min_angle = policy
    power, parameters, gap, motors = _power_installation(inputs, catalog, reserve, table_policy)
    opts = {k: study[k] for k in ("cruise_speed_ms", "fast_speed_ms", "climb_speed_ms",
                                  "approach_s") if k in study}
    pitch = [inputs.control_travel.get(k) for k in ("ruddervator_left", "ruddervator_right")]
    if candidate.manifest["tail_type"] == "conventional":
        opts["control_name"] = "elevator"
    elif all(pitch):
        opts["pitch_travel_deg"] = (max(p.min_deflection_deg for p in pitch),
                                    min(p.max_deflection_deg for p in pitch))
    opts.update(flight_opts)
    body = inputs.pod.body_terms() if inputs.pod else None

    def controls(atmosphere):
        return ControlEvaluator(
            candidate.airplane, inputs.control_travel, atmosphere=atmosphere,
            tail_type=candidate.manifest["tail_type"],
            helix_min=quantities.get("helix_angle", {}).get("wingtip_helix_min", 0.),
            sideslip_deg=quantities.get("control_mixing_travel", {}).get("absolute_sideslip", 10.),
            Vv_min=quantities.get("vertical_tail_volume", {}).get("effective_vertical_tail_volume_min", 0.),
        )

    settings = StudyConfig(
        airplane=candidate.airplane, inputs=inputs, mass=mass, power=power,
        power_ranges=parameters, power_gap=gap, motors=motors, controls=controls,
        fixed_requirements={key: record["requirements"][SAE_CHECKS[key]] for key in ("R1", "R2", "R8")
                            if SAE_CHECKS[key] in record["requirements"]},
        bodies=(body,) if body else (), flight_options=opts, mass_cases=tuple(cases),
        curve_da_ft=altitudes, avionics_power_w_range=watts,
        liftoff_pitch_deg=study.get("liftoff_pitch_deg"), gear_stability_min_deg=min_angle,
        max_mass_kg=target, design_da_ft=number(days["design_day"], "density_altitude","ft"),
        cold_da_ft=number(days["cold_day"], "density_altitude","ft"),
        design_temperature_c=number(days["design_day"], "temperature","degC"),
        cold_temperature_c=number(days["cold_day"], "temperature","degC"),
        active_requirements=frozenset(key for key, check in SAE_CHECKS.items() if check in quantities),
        payload_search_enabled="payload_capacity" in quantities,
    )
    result = run_study(settings)
    record["requirements"].update({SAE_CHECKS[key]: value for key, value in result.requirements.items()})
    record["payload"] = result.payload
    record["not_checked"] = list(result.not_checked)
    if not gap:
        record["not_checked"].extend(_motor_ratings(inputs, catalog))
    if candidate.manifest["tail_type"] != "v_tail":
        record["not_checked"].append("Locked SAE V-tail installation: conventional-tail diagnostic fixture")
    record["flight_evidence"] = result.flights
    record["plots"]["density_altitude"] = result.density_altitude
    stall = result.flights.get("loaded", {}).get("stall") or {}
    record["plots"]["section_lift"] = [
        dict(y_m=y, cl=cl, cl_max=maximum)
        for y, cl, maximum in sorted(zip(stall.get("stations_y", []),
            stall.get("stations_cl_at_stall", []), stall.get("stations_cl_max", []), strict=True))
    ]
    if stall.get("method") == "lifting_line_critical_section":
        record["plots"]["section_lift_basis"] = "Critical-section lifting-line load at first section onset"
    elif stall and stall.get("first_section_validated") is False:
        record["plots"]["section_lift_basis"] = "Schrenk diagnostic estimate; lifting-line first-section onset unresolved"
        record["not_checked"].append("Flight checks requiring stall or approach speed use a diagnostic Schrenk estimate")
    record["solver_settings"] = dict(opts, usable_energy_multiplier=reserve, avionics_power_w_range=asdict(watts))
    if table_policy != "refuse":
        record["solver_settings"]["propeller_table_above_range"] = table_policy
