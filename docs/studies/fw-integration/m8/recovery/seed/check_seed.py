"""Replay the focused B06 public projections without the solver or M7 evaluator."""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
import subprocess


M7 = "651d32fa8d91f7f4bc21b116b06a7e067e6eb864"
M9 = "13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53"
SEED = "docs/studies/fw-integration/m7/recovery/seed"
PREVIEW = "docs/studies/fw-integration/m9/timing/b06/handoff/d/preview.json.gz"
DIRECT_V1 = "stock-direct-v1"
DIRECT_V2 = "stock-direct-v2"
POWERED = ("stock-powered-v2", "stock-reduced-v2")
PAIRS = ((DIRECT_V1, DIRECT_V2), *((DIRECT_V2, arm) for arm in
                                  ("stock-powered-v2", "stock-roll-v2", "stock-reduced-v2")))
ARMS = {arm for pair in PAIRS for arm in pair}
DESIGN = "design-high.launch.initial.level"
WARM = "warm-high.launch.initial.level"
LEVEL = (DESIGN, WARM)
OFF = tuple(role.removesuffix("level") + "off" for role in LEVEL)
ROLES = set(LEVEL + OFF)
GRAVITY = 9.80665
AUXILIARY_POWER_W = 2.0  # Expected avionics load in the pinned B06 intent.
NORMAL_LIMIT_N = 0.003
PITCH_LIMIT_NM = 0.0003
REQUEST_LIMIT_N = 0.015
ROUND_TRIP = 1e-8


class EvidenceError(ValueError):
    """A public evidence row is missing or contradicts its binding."""


def check(condition, label):
    if not condition:
        raise EvidenceError(label)


def sha256_id(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def parse_pinned(blob, digest, label):
    check(hashlib.sha256(blob).hexdigest() == digest, f"{label} digest")
    return json.loads(blob)


def git_blob(revision, path):
    return subprocess.check_output(["git", "show", f"{revision}:{path}"])


def load():
    result = parse_pinned(git_blob(M7, f"{SEED}/results.json"),
                          "8d4647c130873d734ff4d32e35f18b7f39788f3b8a5833a660d2c87ca1232b2b",
                          "published summary")
    verified = parse_pinned(git_blob(M7, f"{SEED}/verified.json"),
                            "988e3262d9f4eade47dea6537c677380a3a76f477195a14533b3796418f2c212",
                            "public readback")
    preview = parse_pinned(gzip.decompress(git_blob(M9, PREVIEW)),
                            "5debbbdf6b412f6004a9895e55344dcc4dc82a7ade07629ea8d7e8d3c49d7a60",
                            "sealed direct preview")
    return result, verified, preview


def unique(rows, key, label):
    indexed = {row[key]: row for row in rows}
    check(len(indexed) == len(rows), f"{label} duplicate {key}")
    return indexed


def number(value, label):
    check(type(value) in (int, float) and math.isfinite(value), f"{label} missing or nonfinite")
    return value


def sign(value):
    return (value > 0) - (value < 0)


def round_trip(saved, computed, label):
    check(math.isclose(number(saved, label), computed, rel_tol=0, abs_tol=ROUND_TRIP), label)


def body(vector):
    x, y, z = vector
    return -x, y, -z


def moment_about_cg(point, cg, force):
    x, y, z = body([p - c for p, c in zip(point, cg, strict=True)])
    fx, fy, fz = force
    return y * fz - z * fy, z * fx - x * fz, x * fy - y * fx


def check_w3(published, readback, margins, label):
    if margins is None:
        check(published == {"assessment": "unresolved", "evidence_resolved": False}
              and readback == {"assessment": "unresolved", "conditional": None, "worst_margin_deg": None},
              f"{label} unresolved W3")
        return
    check(margins["best"] < 0, f"{label} no established failure across pitch band")
    check(published["assessment"] == readback["assessment"] == "fail"
          and published["conditional"] is readback["conditional"] is published["evidence_resolved"] is True,
          f"{label} lost conditional W3 failure")
    round_trip(published["worst_margin"], margins["worst"], f"{label} summary W3 margin")
    round_trip(readback["worst_margin_deg"], margins["worst"], f"{label} readback W3 margin")


def audit_attempts(row, counts, v2, label):
    attempts = unique(row["attempt_objects"], "operating_point", f"{label} attempt")
    check(len(attempts) == row["native_attempts"] == counts["process_starts"] == counts["operating_points"],
          f"{label} native attempt count")
    snapshots = {}
    for point, attempt in attempts.items():
        check(type(point) is int and point > 0 and sha256_id(attempt["command_sha256"]),
              f"{label} attempt identity")
        for snapshot in attempt["state_objects"]:
            digest = snapshot["state_sha256"]
            check(sha256_id(digest) and digest not in snapshots, f"{label} snapshot identity")
            delivered = number(snapshot["delivered_n"], f"{label} attempted delivery")
            if v2:
                requested = number(snapshot["requested_n"], f"{label} attempted request")
                check(snapshot["applied_scalar_n"] == delivered, f"{label} v2 snapshot delivered scalar")
            else:
                check("requested_n" not in snapshot, f"{label} v1 snapshot request field")
                requested = number(snapshot["applied_scalar_n"], f"{label} v1 snapshot requested scalar")
            check(abs(requested - delivered) <= REQUEST_LIMIT_N, f"{label} snapshot request tolerance")
            check(snapshot["channel_power_record"] == "flat_single_motor"
                  and snapshot["reported_channel_electrical_w"] is None,
                  f"{label} snapshot channel evidence")
            check(number(snapshot["channel_current_a"], label) > 0
                  and number(snapshot["reconstructed_channel_electrical_w"], label) > 0,
                  f"{label} snapshot channel values")
            snapshots[digest] = (point, attempt["command_sha256"], snapshot)
    return attempts, snapshots


def audit_level(case, selected, snapshots, condition, pitch, axis, point, v2, label):
    metrics = case["metrics"]
    propulsion = case["propulsion"]
    check(selected["source"] == "attempted_power" and selected["max_saved_n"] is None,
          f"{label} attempted versus released or maximum power")
    check(selected["state_sha256"] in snapshots, f"{label} missing selected attempt snapshot")
    snapshot_point, snapshot_command, snapshot = snapshots[selected["state_sha256"]]
    check((selected["operating_point"], selected["command_sha256"]) == (snapshot_point, snapshot_command),
          f"{label} selected attempt join")
    for key in ("delivered_n", "channel_current_a", "channel_power_record",
                "reconstructed_channel_electrical_w", "reported_channel_electrical_w"):
        check(selected[key] == snapshot[key], f"{label} selected snapshot {key}")
    delivered = selected["delivered_n"]
    check(delivered == selected["attempted_saved_n"] == propulsion["catalog_delivered_n"],
          f"{label} attempted delivered thrust")
    check(selected["saved_scalar_n"] == propulsion["thrust_n"] == snapshot["applied_scalar_n"],
          f"{label} applied scalar copies")
    if v2:
        request = number(propulsion["requested_thrust_n"], f"{label} explicit request")
        check(request == snapshot["requested_n"] == selected["requested_n"]
              and propulsion["requested_setpoint_state"] == "explicit",
              f"{label} requested setpoint join")
        check(propulsion["thrust_n"] == delivered, f"{label} v2 delivered scalar")
    else:
        check("requested_thrust_n" not in propulsion and "requested_n" not in selected
              and propulsion["requested_setpoint_state"] == "absent", f"{label} v1 request field")
        request = selected["saved_scalar_n"]
    for _, _, retained in snapshots.values():
        check(retained.get("requested_n", retained["applied_scalar_n"]) == request,
              f"{label} focused attempt setpoint changed")

    cg = condition["cg_xyz_m"]
    check(selected["cg_m"] == selected["native_reference_m"] == cg, f"{label} native reference and CG")
    check(selected["thrust_axis_geometry"] == axis and selected["thrust_point_geometry_m"] == point,
          f"{label} selected installation")
    force = tuple(delivered * component for component in body(axis))
    moment = moment_about_cg(point, cg, force)
    check(tuple(selected["applied_force_body_n"]) == tuple(propulsion["thrust_body_n"]) == force,
          f"{label} installed body thrust vector")
    for vector in (propulsion["thrust_moment_body_nm"], selected["applied_moment_about_cg_nm"]):
        for saved, computed in zip(vector, moment, strict=True):
            round_trip(saved, computed, f"{label} installed thrust moment vector")
            check(sign(saved) == sign(computed), f"{label} installed thrust moment sign")
    round_trip(selected["electrical_w"], selected["reconstructed_channel_electrical_w"] + AUXILIARY_POWER_W,
               f"{label} attempted pack power including 2 W auxiliary load")

    alpha = number(metrics["alpha_deg"], label)
    elevator = number(metrics["elevator_deg"], label)
    check(alpha == selected["alpha_deg"] and elevator == selected["elevator_deg"]
          and number(metrics["gamma_deg"], label) == 0, f"{label} selected trim input")
    radians = math.radians(alpha)
    normal_residual = (number(metrics["lift_n"], label) + force[0] * math.sin(radians)
                       - force[2] * math.cos(radians) - condition["mass_kg"] * GRAVITY)
    pitch_residual = number(selected["raw_pitch_moment_nm"], label) + moment[1]
    for saved in (metrics["normal_residual_n"], selected["reconstructed_normal_residual_n"]):
        round_trip(saved, normal_residual, f"{label} reconstructed normal residual")
    for saved in (metrics["pitch_residual_nm"], selected["pitch_residual_nm"],
                  selected["reconstructed_pitch_residual_nm"]):
        round_trip(saved, pitch_residual, f"{label} reconstructed pitch residual")
        check(sign(saved) == sign(pitch_residual), f"{label} exact pitch residual sign")

    check(all(metrics[key] is None for key in ("modeled_drag_n", "axial_excess_n", "climb_rate_m_s")),
          f"{label} unsupported axial equilibrium")
    normal_closed = abs(normal_residual) <= NORMAL_LIMIT_N
    pitch_closed = abs(pitch_residual) <= PITCH_LIMIT_NM
    margins = None
    if normal_closed and pitch_closed:
        check(case["aero"] == "supported" and case["reason"] == "Incomplete matched strip profile drag",
              f"{label} supported aerodynamic trial with drag gap")
        allowance = pitch["elevon_throw"] * pitch["trim_throw_max"]
        band = pitch["pitch_trim_band"]
        margins = {"nominal": allowance - abs(elevator),
                   "worst": allowance - (abs(elevator) + band),
                   "best": allowance - max(0, abs(elevator) - band)}
    else:
        check(case["aero"] == "unresolved"
              and case["reason"] == "State outside attached-flow angle or combined command bounds",
              f"{label} unsupported aerodynamic trial")
    return {"normal_residual_n": normal_residual, "pitch_residual_nm": pitch_residual,
            "normal_closed": normal_closed, "pitch_closed": pitch_closed,
            "w3_margins_deg": margins, "attempted_delivered_n": delivered, "powered_state": "unresolved",
            "attempted_electrical_w": selected["electrical_w"], "channel_current_a": selected["channel_current_a"],
            "lookup_setpoint_n": request}


def audit_row(role, case, row, planned, pitch, motor, arm):
    label = f"{arm} {role}"
    check(sha256_id(row["dense_sha256"]), f"{label} dense object identity")
    check(case["execution"] == "dispatched" and case["state"] == case["support"] == "unresolved",
          f"{label} focused case state")
    propulsion = case["propulsion"]
    axis = motor["thrust_axis_xyz"]
    point = motor["thrust_point_xyz_m"]
    check(propulsion["electrical_equilibrium_supported"] is False and
          propulsion["thrust_axis_geometry"] == axis and propulsion["thrust_point_geometry_m"] == point,
          f"{label} installation or electrical release")
    v2 = arm != DIRECT_V1
    attempts, snapshots = audit_attempts(row, case["counts"], v2, label)
    if role in OFF:
        check(row["selected"] is None and not snapshots and case["metrics"] == {} and case["aero"] is None
              and case["reason"] == "Native solution outside attached-flow angle or combined command bounds",
              f"{label} OFF attempt has no comparable pitch state")
        check("requested_thrust_n" not in propulsion and propulsion["requested_setpoint_state"] == "absent"
              and all(propulsion[key] is None for key in
                      ("thrust_n", "catalog_delivered_n", "thrust_body_n", "thrust_moment_body_nm")),
              f"{label} OFF thrust unavailable")
        observation = None
    else:
        check(row["selected"] is not None, f"{label} missing selected LEVEL state")
        observation = audit_level(case, row["selected"], snapshots, planned["condition"],
                                  pitch, axis, point, v2, label)
        powered_path = arm in POWERED
        if powered_path:
            check(case["prediction"] == {"local_iterations": 0, "outcome": "direct-recovery",
                                         "power_lookups": 2, "seedless_recovery": True},
                  f"{label} reported bounded direct fallback")
            direct_evals = case["counts"]["direct_evaluations"]
            check(direct_evals == len(attempts) + (role == WARM),
                  f"{label} direct evaluations versus native starts")
        else:
            check("prediction" not in case, f"{label} unexpected powered path")
    check_w3(case["w3"], row["conditional_w3"],
             observation["w3_margins_deg"] if observation else None, label)
    commands = {point: attempt["command_sha256"] for point, attempt in attempts.items()}
    return observation, commands, len(snapshots)


def audit_pairs(result, observations):
    pairs = unique([{**row, "pair": (row["left"], row["right"])} for row in result["comparisons"]],
                   "pair", "summary comparison")
    check(set(pairs) == set(PAIRS), "comparison arm roster")
    reports = {}
    for left, right in PAIRS:
        published = pairs[left, right]
        crossings, zeros, gaps = [], [], []
        differences = {}
        for role in sorted(ROLES):
            first = observations[left][role]
            second = observations[right][role]
            if first is None or second is None:
                gaps.append(role)
                continue
            a, b = sign(first["pitch_residual_nm"]), sign(second["pitch_residual_nm"])
            if a != b:
                (crossings if a and b else zeros).append(role)
            for key in result["arms"][left]["cases"][role]["propulsion"]:
                if key == "requested_setpoint_state":
                    continue
                lhs = result["arms"][left]["cases"][role]["propulsion"][key]
                rhs = result["arms"][right]["cases"][role]["propulsion"][key]
                if lhs != rhs:
                    differences.setdefault(key, []).append((role, lhs, rhs))
        check(published["pitch_body_y_counted_once"] is True
              and published["pitch_crossings"] == crossings
              and published["exact_zero_transitions"] == zeros
              and not crossings and not zeros, f"{left} to {right} exact pitch signs")
        for role in LEVEL:
            check(observations[left][role]["lookup_setpoint_n"] == observations[right][role]["lookup_setpoint_n"],
                  f"{left} to {right} {role} unchanged lookup setpoint")
            check(observations[left][role] == observations[right][role],
                  f"{left} to {right} {role} reconstructed physical observation")
            check(result["arms"][left]["cases"][role]["metrics"] == result["arms"][right]["cases"][role]["metrics"],
                  f"{left} to {right} {role} saved metrics")
        expected_fields = {"thrust_n"} if left == DIRECT_V1 else set()
        check(set(differences) == expected_fields and published["nonzero_vector_deltas"] == {},
              f"{left} to {right} propulsion differences")
        classification_roles = list(LEVEL) if left == DIRECT_V1 else []
        availability = [{"field": "requested_thrust_n", "left": None,
                         "right": result["arms"][right]["cases"][role]["propulsion"]["requested_thrust_n"],
                         "role": role} for role in classification_roles]
        check(published["availability"] == availability
              and published["classification_change_roles"] == classification_roles,
              f"{left} to {right} request availability classification")
        deltas = {}
        for key, entries in differences.items():
            role, a, b = max(entries, key=lambda row: abs(row[1] - row[2]))
            deltas[key] = {"role": role, "left": a, "right": b, "absolute_delta": abs(a - b)}
        check(published["nonzero_scalar_deltas"] == deltas, f"{left} to {right} maximum scalar deltas")
        reports[f"{left} / {right}"] = {"pitch_sign_crossings": crossings, "pitch_zero_transitions": zeros,
                                        "pitch_unavailable_roles": gaps, "scalar_differences": deltas}
    return reports


def replay(result, verified, preview):
    check(result["schema"] == "fw-m7-a-seed-01-public-summary-v1"
          and verified["schema"] == "fw-m7-focused-b06-seed-evidence-verification-v1", "evidence schemas")
    check(result["mission_sha256"] == verified["mission_sha256"]
          == preview["plan_fingerprint_input"]["mission_sha256"], "sealed mission digest")
    check(result["preflight_projection_sha256"] ==
          "e94be9b8ce145d581aebfb09d6c75a097d895f06b7d0d90474bd3a45df3e3677"
          and result["source_projection_sha256"] ==
          "71369370a1f4f704de1e2b41ff27b5debd330039ec3c085c2f123eadc1fda832",
          "declared preflight and source projection pins")
    check(result["independent_readback"] == {
        "exception": "KeyError", "exit_code": 2, "missing_field": "motor_operating_points",
        "status": "incomplete", "verifier_revision": "4fcec0ec7a44170c6c752a601220ca94321fe849",
    }, "initial reader disposition")
    check(set(result["scope"]) == ROLES and len(result["scope"]) == len(ROLES)
          and result["requested"] == list(LEVEL), "focused role roster")
    check(result["scoped_w9"] == preview["installation"]["W9"] == "open"
          and preview["installation"]["model"] == "uncut", "W9 and uncut model")
    plans = unique([row for row in preview["cases"] if row["case_id"] in ROLES], "case_id", "preview")
    check(set(plans) == ROLES, "sealed role roster")
    for role in ROLES:
        plan = plans[role]
        day, mode = role.split("-")[0], role.rsplit(".", 1)[1]
        condition = plan["condition"]
        dependencies = [role.removesuffix("level") + "off"] if role in LEVEL else []
        check(plan["category"] == "launch" and condition["role"] == "initial"
              and condition["mass_case"] == "high" and condition["speed_m_s"] == 8
              and plan["mode"] == condition["power_mode"] == mode and condition["day"] == day
              and plan["depends_on"] == dependencies, f"sealed physical settings for {role}")

    readback_arms = unique(verified["arms"], "configuration", "readback")
    check(set(result["arms"]) == set(readback_arms) == ARMS, "focused arm roster")
    check(result["arms"][DIRECT_V1]["binding"] == preview["configuration"]["fingerprint"],
          "historical direct configuration pin")
    bindings = set()
    observations, command_history = {}, {}
    for name, arm in result["arms"].items():
        readback = readback_arms[name]
        binding = arm["binding"]
        check(sha256_id(binding) and binding not in bindings
              and binding == readback["configuration_sha256"], f"{name} configuration binding")
        bindings.add(binding)
        check(arm["w3"] == {"assessment": "unresolved", "governing_case": None}
              and arm["w5"] == {"assessment": "unresolved", "governing_direct_setting": None,
                               "primary_matrix_assessment": "unresolved",
                               "requested_settings": 48, "tested_settings": 0},
              f"{name} partial mission decisions")
        rows = unique(readback["rows"], "role", name)
        check(set(rows) == set(arm["cases"]) == ROLES, f"{name} joined role roster")
        observations[name], command_history[name] = {}, {}
        snapshot_count = 0
        for role, case in arm["cases"].items():
            observed, commands, count = audit_row(role, case, rows[role], plans[role],
                                                  preview["thresholds"]["pitch_trim_throw"],
                                                  preview["installation"]["motor"], name)
            observations[name][role] = observed
            command_history[name][role] = commands
            snapshot_count += count
        points = [p for commands in command_history[name].values() for p in commands]
        check(sorted(points) == list(range(1, 7)) and snapshot_count == 5, f"{name} scoped attempt inventory")
        check(arm["starts"] == arm["reaps"] == readback["native_starts"] == len(points)
              <= arm["bound"] == (30 if name in POWERED else 48), f"{name} native starts/reaps and cap")
        check(readback["checked_objects"] == 179 and readback["unindexed_objects"] == 0,
              f"{name} reported object inventory")
    check(all(history == command_history[DIRECT_V1] for history in command_history.values()),
          "matched command digests by physical role and attempt")
    return {"arms": observations, "paired": audit_pairs(result, observations),
            "native_attempts": sum(arm["starts"] for arm in result["arms"].values()),
            "objects_verified_by_m7": sum(arm["checked_objects"] for arm in readback_arms.values())}


if __name__ == "__main__":
    try:
        print(json.dumps(replay(*load()), indent=2, allow_nan=False, sort_keys=True))
    except (KeyError, TypeError, ValueError) as exc:
        raise SystemExit(f"Focused seed evidence rejected: {exc}") from exc
