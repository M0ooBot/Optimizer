"""Development measurements from the production flying-wing solvers and checks."""

from copy import copy
from math import isfinite

from .mvp_candidate import envelope_verdict, print_fit, spar_verdict
from .mvp_flight import GRAVITY
from .mvp_fw_avl import avl_session_scope
from .mvp_fw_checks import open_row
from .mvp_fw_lateral import _number, lateral_directional, lateral_modes
from .mvp_fw_study import (
    CHECKS, HandLaunchResult, _CRUISE_CL_MAX_FRACTION, _ERRORS, _as_verdict, _checked, _duration,
)
from .mvp_runtime import stage


def positive(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value > 0


def usable_trim(sample):
    pitch = (sample or {}).get("deflection_deg")
    return pitch is not None and isfinite(pitch)


def compare_speed(speed, stall_speed, phase, cruise_speed):
    if not positive(speed):
        return f"{phase.capitalize()} speed is unavailable"
    if not positive(stall_speed):
        return "Matching first-section stall estimate is unavailable"
    if phase != "launch" and speed <= stall_speed:
        return f"{phase.capitalize()} speed is at or below estimated first-section stall"
    if phase == "fast" and cruise_speed is not None and speed < cruise_speed:
        return "Fastest study speed is below cruise"
    return None


def geometry_checks(shared, _):
    candidate, inputs, catalog, quantities, hashes = shared
    results = {}
    if "print_fit" in quantities:
        limits = quantities["print_fit"]
        passed, reason, fields = print_fit(candidate, **limits)
        span = fields.get("projected_span_m")
        if span is not None:
            lower, upper = limits["projected_span_min"], limits["projected_span_max"]
            margin = min(span - lower, upper - span)
            fields["span_screen"] = dict(status="pass" if margin >= 0 else "fail", value=span,
                                         required_range=[lower, upper], margin=margin, units="m")
        results["print_fit"] = _as_verdict((passed, reason, fields))
    if "spar" in quantities:
        results["spar"] = _as_verdict(spar_verdict(candidate, hashes["workbook.xlsx"],
                                                  catalog_sha256=hashes["catalog"], include_detail=True))
    if "envelope_fit" in quantities:
        results["envelope_fit"] = _as_verdict(envelope_verdict(
            candidate, hashes["workbook.xlsx"], hashes["catalog"], inputs=inputs, catalog=catalog,
            **quantities["envelope_fit"],
        ))
    return results


def trim(shared, task):
    worker, models = shared
    day, phase, case, mode, mass, speed, seed = task
    study, model = copy(worker), models[day]
    with avl_session_scope():
        if mode == "full":
            sample = study._full_trim(day, model, phase, case, mass, speed)
            if isinstance(sample, Exception):
                raise sample
            change = sample["deflection_deg"] - seed["deflection_deg"]
            row = open_row(f"OFF to full throttle changes AVL trim by {change:+.2f}°",
                           change_deg=change, units="deg", basis="fixed speed and altitude, axial force free")
            return sample, {"throttle_trim_change": row}
        with stage("trim_case", day=day, phase=phase, case=case, power=mode, speed_ms=speed, variation="expected"):
            return study.trim_at(model, phase, speed, mass.mass_kg, mass.cg_xyz_m, mode, seed=seed)


def zero_roll(shared, task):
    _, models = shared
    day, sample, helix = task
    model = models[day]
    speed, xyz, pitch, lift = (sample[key] for key in (
        "speed_ms", "cg_xyz_m", "deflection_deg", "aircraft_cl",
    ))
    with avl_session_scope(), stage("launch_roll_probe", day=day, helix=helix):
        result = model.coefficients(speed, xyz, 0., pitch, roll=0., helix=helix, cl=lift)
    moment_coefficient = result["Cl"]
    derivative = result.get("Cl_roll")
    if not all(value is not None and isfinite(value) for value in (moment_coefficient, derivative)):
        raise ValueError("AVL roll moment and differential derivative are required")
    reference_moment = .5 * model.atmosphere.rho * speed**2 * model.airplane.s_ref * model.airplane.b_ref
    return dict(helix=helix, pitch_deg=pitch, differential_command_deg=0., matched_lift_coefficient=lift,
                rolling_moment_coefficient=moment_coefficient, rolling_moment_nm=reference_moment * moment_coefficient,
                roll_derivative_per_deg=derivative, alpha_deg=result.get("alpha"))


def direct_roll(shared, task):
    worker, models = shared
    day, sample, setting = task
    with avl_session_scope(), stage("launch_roll_setting", day=day, helix=setting[2]):
        result = worker._roll_setting(day, models[day], sample, setting)
    if isinstance(result, Exception):
        raise result
    return result


def launch_speed_row(limits, speed, reason):
    if reason or not positive(speed):
        return open_row(reason or "First-section stall speed is unavailable")
    maximum = limits["launch_speed_max"]
    return dict(_checked(speed, maximum, floor=False, units="m/s", name="Launch speed", speed_ms=speed),
                value=speed, limit=maximum)


def launch_static(shared, task):
    worker, models = shared
    day, mass = task
    if not positive(mass.mass_kg):
        raise ValueError("Installed mass is required for static thrust-to-weight")
    point = worker.power_point(0., models[day].atmosphere)
    ratio = sum(point["motor_thrusts_n"]) / (mass.mass_kg * GRAVITY)
    minimum = worker.thresholds("hand_launch_screen").get("thrust_to_weight_min")
    if minimum is None:
        return open_row("Static thrust-to-weight criterion is undeclared", units="ratio", value=ratio, static_power=point)
    return dict(_checked(ratio, minimum, floor=True, units="ratio", name="Static thrust-to-weight", static_power=point),
                value=ratio, limit=minimum)


def launch_climb(shared, task):
    worker, models = shared
    day, mass, speed, static_point, static_error = task
    study = copy(worker)
    study.rows = {key: [] for key in CHECKS}
    power_point = study.power_point

    def reused_power_point(speed_ms, atmosphere):
        if speed_ms == 0.:
            if static_error:
                raise ValueError(static_error)
            return static_point
        return power_point(speed_ms, atmosphere)

    study.power_point = reused_power_point
    with avl_session_scope():
        study.hand_launch(day, models[day], mass, speed)
    return study.rows["hand_launch_screen"][0]["screens"]["climb_rate"]


def stall_sample_rows(study, day, sample):
    limits = study.thresholds("stall_speed")
    speed, primary = sample["v_stall_ms"], sample["critical_station"]
    local = dict(value=speed, units="m/s", station=primary)
    if limits and day == "warm":
        limit = limits["stall_speed_max"]
        speed_row = dict(_checked(speed, limit, floor=False, units="m/s", name="First-section stall speed"),
                         value=speed, limit=limit)
    else:
        speed_row = open_row("No declared speed limit applies to this sample", **local)
    measure = open_row("First-section speed for the selected atmosphere and mass", **local)
    bounds = study.thresholds("stall_location")
    station, fraction = sample["critical_semispan_fraction"], sample["elevon_section_lift_fraction"]
    location = dict(units="ratio", critical_semispan_fraction=station, elevon_section_lift_fraction=fraction)
    if bounds:
        station_margin = bounds["stall_semispan_max"] - station
        elevon_margin = bounds["elevon_section_lift_fraction_max"] - fraction
        margin = min(station_margin, elevon_margin)
        location_row = dict(status="fail" if margin < 0 else "pass", margin=margin,
                            reason="First stall location and elevon section loading for the selected mass",
                            semispan_margin=station_margin, elevon_lift_fraction_margin=elevon_margin, **location)
    else:
        location_row = open_row("Stall location limits are undeclared", **location)
    return {"stall_speed": speed_row, "stall_location": location_row, "stall_speed_measure": measure}


def stall_day_rows(study, day, atmosphere, samples):
    # Use the same production band's mass ordering and comparisons.
    rollup = copy(study)
    rollup.warm_day = "warm"
    rollup.rows = {key: [] for key in CHECKS}
    rollup.out = HandLaunchResult()
    rollup.precomputed_stalls = {day: samples}
    rollup.stall_levels, rollup.launch_speeds, rollup.stalls = {}, {}, {}
    rollup.stall(day, atmosphere, {})
    return {key: rows[0] for key in ("stall_speed", "stall_location") if (rows := rollup.rows[key])}


def _margin_band(expected, sensitivity, key, threshold, *, maximum=False):
    values = [row[key] for row in (expected, *sensitivity) if row.get(key) is not None]
    margins = [threshold - value if maximum else value - threshold for value in values]
    return dict(expected_margin=margins[0] if expected.get(key) is not None else None,
                worst_margin=min(margins, default=None), best_margin=max(margins, default=None))


def _mode_margins(row, limits):
    if "expected" not in row:
        return {}
    expected, sensitivity = row["expected"], row["sensitivity"]
    metrics = {
        "dutch_roll_damping_ratio": ("ratio", limits["dutch_roll_damping_min"], False),
        "roll_eigenvalue_per_s": ("1/s", 0., True),
        "spiral_time_to_double_s": ("s", limits["spiral_time_to_double_min"], False),
    }
    return {key: dict(units=unit, limit=limit, **_margin_band(expected, sensitivity, key, limit, maximum=maximum))
            for key, (unit, limit, maximum) in metrics.items()}


def _has_directional_derivatives(sample):
    return usable_trim(sample) and all(
        _number(sample.get("avl", {}), key) is not None for key in ("Cnb", "Clb")
    )


def cruise_checks(shared, task):
    study, models = shared
    day, case, mass, off, on, off_reason, on_reason = task
    model = models[day]
    rows = {}
    cruise = on if "power" in on else None
    endurance = study.thresholds("cruise_endurance")
    if endurance:
        if cruise is None:
            rows["cruise_endurance"] = open_row(on_reason or "Steady powered cruise is required")
        else:
            try:
                seconds = _duration(study.power, cruise["power"])
                limit = endurance["cruise_duration_min"]
                rows["cruise_endurance"] = dict(_checked(
                    seconds, limit, floor=True, units="s", name="Estimated cruise endurance",
                    duration_s=seconds, reserve_energy_wh=study.power.reserve_energy_wh, power=cruise["power"],
                ), value=seconds, limit=limit)
            except _ERRORS as error:
                rows["cruise_endurance"] = open_row(str(error))
    # W6 and W12 use one lateral trim basis. A powered equilibrium still
    # supplies endurance and lift when its lateral derivatives are missing.
    if cruise is not None and (_has_directional_derivatives(cruise) or not _has_directional_derivatives(off)):
        sample, basis = cruise, "level throttled cruise"
    elif usable_trim(off):
        sample, basis = off, "power-off matched-normal-force and pitch cruise"
    else:
        sample, basis = None, None
    for criterion, fn in (("lateral_directional", lateral_directional), ("lateral_modes", lateral_modes)):
        limits = study.thresholds(criterion)
        if not limits:
            continue
        if basis is None:
            rows[criterion] = open_row(on_reason or off_reason or "Valid cruise trim is required")
            continue
        try:
            coeff = sample["avl"]
            if criterion == "lateral_directional":
                row = _as_verdict(fn(coeff, cnb_min=limits["cn_beta_min"], band=limits["avl_band"]))
                if "Cn_beta_per_rad" in row:
                    floor = limits["cn_beta_min"]
                    cnb_lower, cnb_upper = row["Cn_beta_band_per_rad"]
                    clb_lower, clb_upper = row["Cl_beta_band_per_rad"]
                    worst = min(cnb_lower - floor, -clb_upper)
                    row.update(units="1/rad", margin=worst, worst_margin=worst,
                               expected_margin=min(row["Cn_beta_per_rad"] - floor, -row["Cl_beta_per_rad"]),
                               best_margin=min(cnb_upper - floor, -clb_lower))
            else:
                row = _as_verdict(fn(
                    coeff, speed=sample["speed_ms"], density=model.atmosphere.rho, mass=mass.mass_kg,
                    inertia=mass.inertia_kg_m2, area=model.airplane.s_ref, chord=model.airplane.c_ref,
                    span=model.airplane.b_ref, dutch_damping_min=limits["dutch_roll_damping_min"],
                    spiral_time_to_double_min=limits["spiral_time_to_double_min"], band=limits["avl_band"],
                    frequency_reference=limits["dutch_roll_frequency_reference"],
                    damping_rate_reference=limits["dutch_roll_damped_frequency_reference"],
                    roll_time_reference=limits["roll_time_constant_reference"],
                ))
                row["limiting_margins"] = _mode_margins(row, limits)
            rows[criterion] = {**row, "trim_basis": basis}
        except _ERRORS as error:
            rows[criterion] = open_row(str(error), trim_basis=basis)
    return rows, basis, sample


def cruise_lift(study, day, case, powered, samples, missing):
    if "power" not in powered or "expected" not in samples:
        return open_row("Steady powered cruise and matching expected W7 are required", missing_mass_levels=missing)
    denominator = samples["expected"].get("cl_at_first_section_stall")
    if not positive(denominator):
        return open_row("Expected first-section stall lift coefficient is unavailable", missing_mass_levels=missing)
    fraction = powered["aircraft_cl"] / denominator
    limit = _CRUISE_CL_MAX_FRACTION
    if missing:
        return open_row("The low and high W7 mass roster is required for the cruise lift band",
                        units="ratio", value=fraction, expected_fraction=fraction, expected_margin=limit - fraction,
                        limit=limit, cruise_cl=powered["aircraft_cl"], fractions={"expected": fraction},
                        missing_mass_levels=missing)
    rollup = copy(study)
    rollup.stall_levels = {day: samples}
    rollup.library_rows = {"cruise_lift_margin": []}
    rollup.cruise_lift_margin(day, case, powered)
    row, = rollup.library_rows["cruise_lift_margin"]
    return {**row, "value": fraction, "expected_fraction": fraction, "limit": limit, "missing_mass_levels": []}
