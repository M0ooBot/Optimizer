"""Allowlisted, path-free projections and exact-role comparisons."""

from hashlib import sha256
import json
import math
import re


SCALARS = (
    "alpha_deg", "elevator_deg", "gamma_deg", "normal_residual_n", "pitch_residual_nm", "axial_excess_n",
    "lift_n", "modeled_drag_n", "climb_rate_m_s", "pitch_deg", "helix", "travel_margin_deg",
    "required_roll_deg", "roll_residual", "diagnostic_common_roll_deg",
)
BAD_OUTPUT = re.compile(r"[\\/]|-----BEGIN |encrypted|fw_routine-|gh[pousr]_[A-Za-z0-9]", re.IGNORECASE)


def choose(row, fields):
    return {name: row[name] for name in fields if name in row}


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def triple(value):
    return isinstance(value, (list, tuple)) and len(value) == 3 and all(map(numeric, value))


def safe_json(value):
    rendered = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if BAD_OUTPUT.search(rendered):
        raise ValueError("Projection contains private identity or path characters")
    return rendered


def propulsion(state, condition, motor):
    installed = state.get("installed_propulsion") or {}
    result = choose(installed, ("status", "thrust_n", "requested_thrust_n", "electrical_equilibrium_supported",
                                "thrust_body_n", "thrust_moment_body_nm", "electrical_power_w", "duty_fraction",
                                "thrust_axis_geometry", "thrust_point_geometry_m", "forward_n", "up_n"))
    requested = result.get("requested_thrust_n")
    result["requested_setpoint_state"] = (
        "absent" if "requested_thrust_n" not in result else "full_power" if requested is None else "explicit"
    )
    power = installed.get("power") or {}
    result.update(choose(power, ("chemical_power_w", "pack_voltage_v", "pack_current_a", "auxiliary_power_w",
                                 "open_circuit_v", "pack_loss_w", "motor_thrusts_n")))
    delivered = power.get("thrust_n")
    if delivered is None and result.get("status") == "observed" and result.get("thrust_n") == 0.:
        delivered = 0.
    result["catalog_delivered_n"] = delivered

    channels = power.get("motor_thrusts_n")
    if channels is None and delivered == 0.:
        channels = [0.]
    axis = motor.get("thrust_axis_xyz")
    point = motor.get("thrust_point_xyz_m")
    cg = condition.get("cg_xyz_m")
    if (isinstance(channels, (list, tuple)) and len(channels) == 1 and numeric(channels[0])
            and all(map(triple, (axis, point, cg))) and math.hypot(*axis) > 0.):
        norm = math.hypot(*axis)
        force = [component / norm * channels[0] for component in axis]
        x, y, z = (p - c for p, c in zip(point, cg, strict=True))
        fx, fy, fz = force
        geometry_moment = (y*fz - z*fy, z*fx - x*fz, x*fy - y*fx)
        projected = [-fx, fy, -fz]
        moment = [-geometry_moment[0], geometry_moment[1], -geometry_moment[2]]
        result.update(reconstructed_force_n=projected, reconstructed_moment_nm=moment, cg_geometry_m=cg)
        alpha = state.get("alpha_deg")
        if numeric(alpha):
            theta = math.radians(alpha)
            result["reconstructed_forward_n"] = -fx * math.cos(theta) - fz * math.sin(theta)
            result["reconstructed_up_n"] = -fx * math.sin(theta) + fz * math.cos(theta)
        loads = state.get("loads") or {}
        avl = state.get("avl") or {}
        aero_force = loads.get("totals", {}).get("force_body_n")
        aero_moment = avl.get("moment", {}).get("body_about_cg_nm")
        if triple(aero_force):
            result["reconstructed_total_force_body_n"] = [a + b for a, b in zip(aero_force, projected, strict=True)]
        if triple(aero_moment):
            result["reconstructed_total_moment_body_nm"] = [a + b for a, b in zip(aero_moment, moment, strict=True)]
        for field, expected, name in (
            ("thrust_body_n", projected, "force_error_n"),
            ("thrust_moment_body_nm", moment, "moment_error_nm"),
        ):
            if triple(result.get(field)):
                result[name] = max(abs(actual - target) for actual, target in zip(result[field], expected, strict=True))

    voltage, current = power.get("pack_voltage_v"), power.get("pack_current_a")
    if numeric(voltage) and numeric(current):
        result["reconstructed_electrical_w"] = voltage * current
    op = power.get("motor_operating_points") or []
    watts = [row.get("electrical_power_w") for row in op]
    auxiliary = power.get("auxiliary_power_w")
    if watts and all(map(numeric, watts)) and numeric(auxiliary):
        result["reconstructed_channel_electrical_w"] = math.fsum([auxiliary, *watts])
    return result


def roll_basis(state, native_starts):
    interval = state.get("available_roll_range_deg")
    if interval and interval[0] > interval[1]:
        if native_starts:
            raise ValueError("Analytical stop unexpectedly started AVL")
        return "analytical_stop"
    if native_starts:
        if state.get("endpoint_residuals") is not None and state.get("assessment") == "fail":
            return "native_balance_failure"
        return "native_probe"
    return "missing_parent_authority"


def case_projection(case, record, evidence, installation, targeted, *, classify_signed=None):
    state = record["state"]
    w3 = record["checks"].get("W3", {})
    starts = record["counts"].get("process_starts", 0)
    counts = choose(record["counts"], ("process_starts", "operating_points", "direct_evaluations"))
    row = dict(role=record["id"], targeted=targeted, support=case["support"], state=state["status"],
               execution=record["execution"], source=record["shared_from"] or record["id"],
               mode=record["mode"], phase=record["phase"], aero=state.get("aero_status"),
               condition=choose(record["condition"], ("day", "mass_case", "speed_m_s", "placement", "power_mode",
                                                      "pitch_setting", "pitch_offset_deg", "signed_helix_target")),
               w3=choose(w3, ("assessment", "conditional", "evidence_resolved", "worst_margin")),
               counts=counts, native_starts=starts, metrics=choose(state, SCALARS),
               observation_sha256=record["observation_hashes"]["full"],
               object_sha256=(evidence.get("case") or {}).get("sha256"))
    reason = case.get("reason") or state.get("gap")
    if reason:
        row["reason_sha256"] = sha256(reason.encode()).hexdigest()
    pitch = row["metrics"].get("pitch_residual_nm")
    if numeric(pitch):
        moment = state.get("moment_body_nm")
        if not triple(moment) or pitch != moment[1]:
            raise ValueError("Pitch residual disagrees with total body Y")
    if record["phase"] == "roll":
        row["roll"] = choose(state, ("assessment", "parent_supported", "available_roll_range_deg",
                                     "endpoint_residuals", "authority_basis", "parent_state_sha256"))
        row["roll"]["parent"] = record["parent"]
        if classify_signed is None:
            row["roll"]["basis"] = roll_basis(state, starts)
        else:
            basis, outcome, reason = classify_signed(record, starts)
            row["roll"].update(basis=basis, outcome=outcome, unprobed_reason=reason)
    elif record["phase"] != "static":
        row["propulsion"] = propulsion(state, record["condition"], installation["motor"])
    prediction = state.get("powered_prediction")
    if prediction:
        row["prediction"] = choose(prediction, ("outcome", "power_lookups", "local_iterations"))
        row["prediction"]["seedless_recovery"] = prediction.get("initialization") == "bounded direct recovery"
    return row


def project(plan, result, requested, binding, *, classify_signed=None):
    from planeopt.fw_successor_routine_report import routine_cases

    planned = [row for row in plan.preview["cases"] if row["case_id"] in result.evidence]
    public = routine_cases(planned, dict(mission=result.mission), partial=False)
    installation = plan.mission["installation"]
    records = result.mission["records"]
    rows = {case["case_id"]: case_projection(case, records[case["case_id"]],
                                           result.evidence[case["case_id"]], installation,
                                           case["case_id"] in requested, classify_signed=classify_signed)
            for case in public}
    requirements = result.mission["report"]["requirements"]
    return dict(binding=binding, outcomes="focused_partial_mission",
                avl_start_ceiling=result.allowance["avl_points"], work=result.work,
                peak_worker_rss_bytes=result.peak_rss_bytes, coordinator_peak_rss_bytes=result.coordinator_rss_bytes,
                case_window_wall_s=result.wall_s,
                installation=dict(motor=choose(installation["motor"], ("station_xyz_m", "thrust_point_xyz_m",
                                                                      "thrust_axis_xyz")),
                                  disc=choose(installation["propeller_disc"], ("station_xyz_m", "diameter_mm")),
                                  root_chord_interference=choose(installation["interference"], ("motor", "disc")),
                                  required_disc_clearance_mm=installation["cutout"]["required_disc_clearance_mm"],
                                  model=installation["model"], w9=installation["W9"]),
                roll_authority=choose(requirements["W4"], ("assessment", "diagnostic_roll_deg", "governing_case",
                                                           "governing_edge", "governing_surface", "scope")),
                w3=choose(requirements["W3"], ("assessment", "governing_case")),
                w5=choose(requirements["W5"], ("assessment", "primary_matrix_assessment", "requested_settings",
                                               "tested_settings", "governing_direct_setting")),
                roll_governors=requirements["W5"]["signed_governors"], cases=rows)


def sign(value):
    return None if not numeric(value) else (value > 0) - (value < 0)


def compare(left, right):
    lcases, rcases = left["cases"], right["cases"]
    if lcases.keys() != rcases.keys():
        raise ValueError("Comparison requires exactly matched physical roles")
    maximum = {}
    maximum_vectors = {}
    crossings, zero_changes, availability, classifications = [], [], [], []
    for role, a in sorted(lcases.items()):
        b = rcases[role]
        if (a["phase"], a["mode"], a["condition"]) != (b["phase"], b["mode"], b["condition"]):
            raise ValueError("Comparison physical inputs differ")
        af, bf = (row["metrics"] | {name: row.get("propulsion", {}).get(name) for name in
                                   ("thrust_n", "requested_thrust_n", "catalog_delivered_n", "electrical_power_w")}
                  for row in (a, b))
        for field in sorted(af.keys() | bf.keys()):
            x, y = af.get(field), bf.get(field)
            if numeric(x) != numeric(y):
                availability.append(dict(role=role, field=field, left=x, right=y))
            if numeric(x) and numeric(y):
                difference = abs(x - y)
                if field not in maximum or difference > maximum[field]["absolute_delta"]:
                    maximum[field] = dict(role=role, absolute_delta=difference, left=x, right=y)
        for field in ("thrust_body_n", "thrust_moment_body_nm", "thrust_axis_geometry", "thrust_point_geometry_m"):
            x, y = (row.get("propulsion", {}).get(field) for row in (a, b))
            if triple(x) != triple(y):
                availability.append(dict(role=role, field=field, left=x, right=y))
            if triple(x) and triple(y):
                absolute = max(abs(u - v) for u, v in zip(x, y, strict=True))
                if field not in maximum_vectors or absolute > maximum_vectors[field]["maximum_component_delta"]:
                    maximum_vectors[field] = dict(role=role, maximum_component_delta=absolute, left=x, right=y)
        x, y = (row.get("pitch_residual_nm") for row in (af, bf))
        if numeric(x) and numeric(y) and sign(x) != sign(y):
            change = dict(role=role, left=x, right=y)
            (crossings if x and y else zero_changes).append(change)
        fields = ("support", "state", "aero", "execution")
        disposition = lambda row: choose(row, fields) | {
            "W3": choose(row["w3"], ("assessment", "conditional", "evidence_resolved")),
            "roll": choose(row.get("roll") or {}, ("assessment", "basis", "outcome", "unprobed_reason")),
            "requested_setpoint": row.get("propulsion", {}).get("requested_setpoint_state"),
        }
        if disposition(a) != disposition(b):
            classifications.append(dict(role=role, left=disposition(a), right=disposition(b)))
    return dict(left=left["binding"]["id"], right=right["binding"]["id"],
                maximum_scalar_deltas=maximum, maximum_vector_deltas=maximum_vectors,
                pitch_crossings=crossings, exact_zero_transitions=zero_changes,
                pitch_body_y_counted_once=True, availability=availability, classifications=classifications,
                w3=[left["w3"], right["w3"]], w5=[left["w5"], right["w5"]],
                roll_authority=[left["roll_authority"], right["roll_authority"]],
                roll_governors=[left["roll_governors"], right["roll_governors"]])
