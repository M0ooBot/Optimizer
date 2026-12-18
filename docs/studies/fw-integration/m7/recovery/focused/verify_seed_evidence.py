"""Independently reopen a completed B06 seed block on private Linux storage."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from math import cos, hypot, isclose, isfinite, radians, sin
from pathlib import Path
import re
import subprocess
import sys

from native_check import ARMS, OFFS, REPO, SEEDS, read_seals
from projection import safe_json

sys.path.append(str(REPO / "tools"))
from fw_m7_evidence_audit import _native_totals, _summary, body_axes, cross, fingerprint, minus, plus, scale


ROLES = frozenset((*SEEDS, *OFFS))
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
ATTEMPT_NUMBER = re.compile(r"[1-9][0-9]*\Z")
SOURCES = ("power", "attempted_power", "available_power")
BODY_AXES = ["forward", "right", "down"]
GEOMETRY_AXES = ["aft", "right", "up"]
STOCK_AVL = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
REQUEST_TOL_N = .015
REQUEST_FIELD = "requested_thrust_n"
NORMAL_TOL_N = .003
PITCH_TOL_NM = .0003

# Configuration preimages reviewed against 8a795b22. The sealed v1 fingerprint
# independently anchors the shared recorded profile and diagnostic deployment.
STOCK_POLICY = dict(configuration=ARMS[0], scheduler="opening-breadth-v1",
                    attempt_policy="fresh-stock-avl-per-point", avl_chordwise_panels=12,
                    lifting_line=False, reductions=[], math_threads_per_worker=1,
                    default_workers=5, ceiling_mib=12288)
FLOW5 = {
    "worker_sha256": "81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75",
    "libraries": {
        "libflow5-io-lib.so.1": "662e3509f0fd28200a15bf4c09b2316e2b045d63270c9cca72d4d8c23bca3b58",
        "libflow5-lib.so.1": "3d65efa4be4b4830cb6bd8df85d22e4d69a73ef2b7bf1e8d6bba64b5e0e8c5e0",
        "libXFoil.so.1": "42904e5b307dfffc5c5f7f3204bf3f5825a91f9995d47ce144eabb08fb5660dc",
    },
}
POWERED_POLICY = dict(method="bounded-local-powered-with-direct-recovery-v2", direct_points=3,
                      electrical_lookups=4, local_iterations_per_solve=8, total_local_iterations=72)
ROLL_POLICY = dict(method="signed-parent-recovery-v2", command_band_deg=.25,
                   direct_points_per_setting=9, selection_scope=["speed", "sign", "pitch setting"])


class EvidenceError(ValueError):
    """A failed evidence check with a path-free code."""


def require(ok, code):
    if not ok:
        raise EvidenceError(code)


def configuration_pins(run_binding, preview):
    native = run_binding["native"]["flow5"]
    flow = dict(worker_sha256=native["worker"]["sha256"],
                libraries={name: row["sha256"] for name, row in native["libraries"].items()})
    require(flow == FLOW5, "configuration_diagnostic_deployment")
    common = dict(stock_avl_sha256=STOCK_AVL, profile=run_binding["models"]["profile"], flow5=flow)
    policies = {ARMS[0]: None}
    for arm, switches in zip(ARMS[1:], ([], ["powered"], ["roll"], ["powered", "roll"]), strict=True):
        policies[arm] = dict(configuration=arm, reductions=switches,
                             powered=POWERED_POLICY if "powered" in switches else None,
                             roll=ROLL_POLICY if "roll" in switches else None,
                             direct_powered_method="stock-avl-direct-delivered-thrust-v2")
    configurations = {}
    for arm, optional in policies.items():
        policy = dict(STOCK_POLICY, **optional, native_method="avl-stock-3.52-v1") if optional else STOCK_POLICY
        configurations[arm] = dict(id=arm, fingerprint=fingerprint(dict(common, policy=policy)))
    require(configurations[ARMS[0]] == preview["configuration"], "sealed_v1_configuration_anchor")
    return configurations, policies


def audit_configuration(arm, solver, measured, compact, projection, configurations, policies):
    require(solver["routine_policy"] == arm, "worker_routine_policy")
    expected = policies[arm]
    require((solver.get("optional_policy") == expected if expected is not None else "optional_policy" not in solver),
            "worker_optional_policy")
    require(measured["binding"] == compact["binding"] == projection["binding"] == configurations[arm],
            "arm_configuration_binding")
    require(compact == projection, "compact_projection_disagreement")
    fields = (
        ("work", "counts"), ("avl_start_ceiling", "starts_bound"), ("peak_worker_rss_bytes", "peak_rss_bytes"),
        ("coordinator_peak_rss_bytes", "coordinator_rss_bytes"), ("case_window_wall_s", "wall_s"),
    )
    require(all(compact[first] == measured[second] for first, second in fields), "compact_measurement_disagreement")
    return configurations[arm]


def numeric(value):
    return type(value) in (int, float) and isfinite(value)


def requested_setpoint(mode, records, code):
    require(all(REQUEST_FIELD in row for row in records), code)
    values = [row[REQUEST_FIELD] for row in records]
    if mode == "full":
        require(all(value is None for value in values), code)
    else:
        require(mode in ("level", "steady") and all(numeric(value) and value > 0 for value in values)
                and all(value == values[0] for value in values), code)
    return values[0]


def number(observed, expected, code, *, tolerance=1e-8):
    require(numeric(observed) and numeric(expected)
            and isclose(observed, expected, abs_tol=tolerance, rel_tol=0), code)


def vector(observed, expected, code, *, tolerance=1e-8):
    require(isinstance(observed, (list, tuple)) and isinstance(expected, (list, tuple))
            and len(observed) == len(expected) == 3, code)
    for left, right in zip(observed, expected, strict=True):
        number(left, right, code, tolerance=tolerance)


def json_bytes(raw):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate_json_field")
        return result

    def reject_constant(_value):
        raise EvidenceError("nonfinite_json")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)


def contained(root, *parts, directory=False):
    path = root
    for part in parts:
        require(isinstance(part, str) and part not in ("", ".", "..")
                and "/" not in part and "\\" not in part and ":" not in part, "unsafe_relative_path")
        path /= part
        require(not path.is_symlink() and path.resolve(strict=True) == path, "linked_evidence_path")
    require(path.is_dir() if directory else path.is_file(), "unexpected_evidence_type")
    return path


class Objects:
    def __init__(self, arm):
        self.root = contained(arm, "objects", directory=True)
        self.checked = set()

    def _read(self, digest):
        require(isinstance(digest, str) and DIGEST.fullmatch(digest), "invalid_object_digest")
        data = contained(self.root, digest).read_bytes()
        require(sha256(data).hexdigest() == digest, "object_digest_mismatch")
        self.checked.add(digest)
        return data

    def read(self, descriptor):
        digest = descriptor["sha256"]
        require(isinstance(digest, str) and DIGEST.fullmatch(digest)
                and descriptor["file"] == f"objects/{digest}"
                and type(descriptor["length"]) is int and descriptor["length"] >= 0, "invalid_object_descriptor")
        data = self._read(digest)
        require(len(data) == descriptor["length"], "object_length_mismatch")
        return data

    def unindexed(self):
        extra = {entry.name for entry in self.root.iterdir()} - self.checked
        for digest in sorted(extra):
            self._read(digest)
        return len(extra)


def paired_native(events):
    starts, finishes = {}, {}
    for row in events:
        if row["event"] not in ("native_started", "native_finished"):
            continue
        label = row["attempt_id"]
        events_by_type = starts if row["event"] == "native_started" else finishes
        require(row["method"] == "avl" and row["case_id"] in ROLES and label not in events_by_type,
                "unexpected_or_duplicate_native_event")
        require(all(type(row[field]) is int and row[field] > 0 for field in ("pid", "start_ticks", "operating_point"))
                and label == f'avl:{row["pid"]}:{row["start_ticks"]}', "native_process_identity")
        events_by_type[label] = row
    require(starts.keys() == finishes.keys(), "native_start_reap_mismatch")
    result = {}
    for label, start in starts.items():
        stop = finishes[label]
        fields = ("method", "case_id", "pid", "start_ticks", "operating_point", "command_sha256", "lattice_sha256")
        require(all(start[field] == stop[field] for field in fields) and stop["at"] >= start["at"],
                "native_reap_identity")
        key = start["case_id"], start["operating_point"]
        require(key not in result, "duplicate_native_operating_point")
        result[key] = start, stop
    return result


def read_attempts(objects, role, entry, native):
    require(not entry["missing_native"], "recorded_missing_native")
    attempts = {}
    for label, attempt in entry["attempts"].items():
        require(ATTEMPT_NUMBER.fullmatch(label), "invalid_attempt_number")
        index = int(label)
        require((role, index) in native, "untraced_native_object")
        start, stop = native[(role, index)]
        raw = {name: objects.read(descriptor) for name, descriptor in attempt["native"].items()}
        require({"commands.txt", "airplane.avl"} <= raw.keys(), "missing_command_or_lattice")
        require(sha256(raw["commands.txt"]).hexdigest() == start["command_sha256"]
                and sha256(raw["airplane.avl"]).hexdigest() == start["lattice_sha256"], "deck_process_digest_mismatch")
        states = [(row["sha256"], json_bytes(objects.read(row))) for row in attempt.get("states", ())]
        for _, state in states:
            require(state["state_id"] == index, "captured_state_attempt_mismatch")
            avl = state["avl"]
            for name, digest in (avl["source_sha256"] | avl["mesh"]["lattice_sha256"]).items():
                require(name in raw and sha256(raw[name]).hexdigest() == digest, "native_state_file_mismatch")
        if stop.get("point_returned"):
            require({"totals.txt", "stability.txt", "body.txt", "strips.txt", "cpoml.dat", "stdout.txt"} <= raw.keys(),
                    "missing_returned_native_files")
        attempts[index] = (raw, states)
    require(set(attempts) == {index for case, index in native if case == role}, "native_attempt_inventory_mismatch")
    return attempts


def audit_power(power, condition):
    values = power["motor_thrusts_n"]
    require(isinstance(values, list) and len(values) == 1 and numeric(values[0]) and values[0] > 0
            and numeric(power["thrust_n"]) and power["thrust_n"] == values[0], "delivered_channel_scalar_mismatch")
    duty = power["duty_fraction"]
    require(power["violations"] == [] and numeric(duty) and 0 < duty <= 1 + 1e-7, "invalid_electrical_point")
    number(power["speed_ms"], condition["speed_m_s"], "power_point_speed")

    watts, voltage, current = (power[field] for field in ("electrical_power_w", "pack_voltage_v", "pack_current_a"))
    auxiliary = power["auxiliary_power_w"]
    require(all(numeric(value) and value > 0 for value in (watts, voltage, current))
            and numeric(auxiliary) and auxiliary >= 0, "invalid_pack_power_values")
    number(watts, voltage * current, "pack_terminal_power")
    number(power["chemical_power_w"], power["open_circuit_v"] * current, "battery_chemical_power")
    number(power["chemical_power_w"], watts + power["pack_loss_w"], "battery_internal_loss")

    if "motor_operating_points" in power:
        channels = power["motor_operating_points"]
        require(isinstance(channels, list) and len(channels) == 1, "single_motor_channel_evidence")
        channel, = channels
        require(numeric(channel["thrust_n"]) and channel["thrust_n"] == values[0],
                "delivered_channel_scalar_mismatch")
        channel_current = channel["motor_current_a"]
        reported_channel_w = channel["electrical_power_w"]
        number(watts, auxiliary + reported_channel_w, "channel_total_power")
        shape = "nested_motor_operating_point"
    else:
        # The production uniform single-motor record saves channel current and
        # thrust at the top level. It has no separately published channel watts.
        require(all(numeric(power.get(field)) for field in ("motor_current_a", "rpm", "j", "re_75")),
                "missing_flat_motor_evidence")
        channel_current = power["motor_current_a"]
        reported_channel_w = None
        shape = "flat_single_motor"

    require(numeric(channel_current) and channel_current > 0, "invalid_motor_current")
    reconstructed_channel_w = voltage * duty * channel_current
    if reported_channel_w is not None:
        number(reported_channel_w, reconstructed_channel_w, "channel_terminal_power")
    number(watts, auxiliary + reconstructed_channel_w, "channel_total_power")
    return dict(delivered_n=values[0], channel_current_a=channel_current, channel_power_record=shape,
                reconstructed_channel_electrical_w=reconstructed_channel_w,
                reported_channel_electrical_w=reported_channel_w)


def selected_power(state, installed, condition, arm, attempt):
    mode = condition["power_mode"]
    require(installed["mode"] == mode, "installed_mode_mismatch")
    require(numeric(state["thrust_n"]) and state["thrust_n"] == installed["thrust_n"], "installed_scalar_mismatch")
    sources = {name: audit_power(state[name], condition) for name in SOURCES if state.get(name) is not None}
    source = next((name for name in SOURCES[:2] if name in sources), None)
    if source is None and state.get("insufficient_thrust"):
        require("available_power" in sources, "missing_insufficient_thrust_maximum")
        source = "available_power"
    power = state[source] if source else None
    corrected = arm.endswith("-v2")
    require(installed["power"] == power, "applied_power_precedence")
    if power is None:
        require(state["thrust_n"] == 0. and installed["electrical_power_w"] is None
                and all(REQUEST_FIELD not in row for row in (state, installed, attempt)), "unsupported_applied_power")
        return dict(source="off" if mode == "off" else "zero", delivered_n=0.,
                    saved_scalar_n=state["thrust_n"], electrical_w=None)
    require(mode in ("level", "full", "steady"), "powered_off_point")
    applied = sources[source]
    delivered = applied["delivered_n"]
    number(installed["electrical_power_w"], power["electrical_power_w"], "published_electrical_power")
    number(installed["duty_fraction"], power["duty_fraction"], "published_duty_fraction")
    require(installed["electrical_equilibrium_supported"] == (state["status"] == "supported" and source == "power"),
            "electrical_support_mismatch")
    maximum = sources.get("available_power", {}).get("delivered_n")
    attempted = sources.get("attempted_power", {}).get("delivered_n")
    result = dict(source=source, saved_scalar_n=state["thrust_n"], electrical_w=power["electrical_power_w"],
                  max_saved_n=maximum, attempted_saved_n=attempted, **applied)
    if corrected:
        require(state["thrust_n"] == delivered, "corrected_delivered_scalar_mismatch")
        request = requested_setpoint(mode, (state, installed, attempt), "selected_request_mismatch")
        if source == "available_power" and REQUEST_FIELD not in power:
            require(mode != "full" and request == delivered, "invalid_maximum_power_fallback")
        else:
            requested_setpoint(mode, (state, power), "power_point_request_mismatch")
        if mode != "full":
            number(request, delivered, "lookup_request_tolerance", tolerance=REQUEST_TOL_N)
            require(maximum is None or request <= maximum, "request_exceeds_maximum")
        return dict(result, requested_n=request)
    require(all(REQUEST_FIELD not in row for row in (state, installed, attempt, power)),
            "historical_request_relabelled")
    number(state["thrust_n"], delivered, "historical_request_tolerance", tolerance=REQUEST_TOL_N)
    return result


def audit_force(state, condition, motor, raw, delivered):
    avl = state["avl"]
    reference = avl["reference"]
    loads = state["loads"]
    for axes in (avl["axes"], loads["axes"]):
        require(axes["geometry"] == GEOMETRY_AXES and axes["body"] == BODY_AXES, "unexpected_force_axes")
    cg, native_ref = condition["cg_xyz_m"], reference["point_geometry_m"]
    vector(reference["actual_cg_geometry_m"], cg, "actual_cg_disagrees")
    vector(loads["state"]["cg_xyz_m"], cg, "loaded_cg_disagrees")
    total = _native_totals(raw["totals.txt"])
    require(_native_totals(raw["stability.txt"]) == total, "raw_native_totals_disagree")
    for field, local, native in (("alpha_deg", "alpha_deg", "Alpha"), ("elevator_deg", "pitch_deg", "pitch")):
        require(numeric(total[native])
                and total[native] == state[field] == loads["state"][local] == avl["state"][local],
                "native_trim_angle_mismatch")
    vector([total[key] for key in ("Xref", "Yref", "Zref")], native_ref, "raw_native_reference", tolerance=5e-5)
    lattice = raw["airplane.avl"].decode("utf-8").splitlines()
    headers = [index for index, row in enumerate(lattice) if row.split() == ["#Xref", "Yref", "Zref"]]
    require(len(headers) == 1 and headers[0] + 1 < len(lattice), "missing_native_lattice_reference")
    lattice_reference = lattice[headers[0] + 1].split()
    vector(tuple(map(float, lattice_reference)), native_ref, "raw_lattice_reference")
    require("re" not in raw["commands.txt"].decode("ascii").splitlines(), "unexpected_fresh_deck_reference_override")
    dimensions = reference["dimensions"]
    for key, native in (("area_m2", "Sref"), ("span_m", "Bref"), ("chord_m", "Cref")):
        number(dimensions[key], condition["reference"][key], "frozen_case_reference_dimensions", tolerance=0.)
        number(dimensions[key], total[native], "raw_native_dimensions", tolerance=5e-5)
    atmosphere = state["aerodynamic_input"]
    require(atmosphere == loads["condition"] and not {"thrust_n", "power_mode"} & atmosphere.keys(),
            "non_native_aerodynamic_condition")
    for field in ("pressure_pa", "temperature_k", "density_kg_m3"):
        number(atmosphere[field], condition["atmosphere"][field], "raw_native_atmosphere")
    number(atmosphere["speed_ms"], condition["speed_m_s"], "raw_native_speed")
    q_area = .5 * condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"]**2 * dimensions["area_m2"]
    force = scale(q_area, [total[key] for key in ("CXtot", "CYtot", "CZtot")])
    span, chord = dimensions["span_m"], dimensions["chord_m"]
    moment = scale(q_area, (span * total["Cltot"], chord * total["Cmtot"], span * total["Cntot"]))
    force_tol = q_area * 5e-5
    moment_tol = force_tol * max(span, chord)
    vector(loads["totals"]["force_body_n"], force, "aero_force_raw_total", tolerance=force_tol)
    vector(avl["moment"]["body_about_reference_nm"], moment, "aero_native_moment_raw_total", tolerance=moment_tol)
    aero_cg_moment = plus(moment, cross(body_axes(minus(native_ref, cg)), force))
    vector(avl["moment"]["body_about_cg_nm"], aero_cg_moment, "aero_moment_transfer_to_actual_cg", tolerance=moment_tol)
    lift_from_raw = q_area * total["CLtot"]
    number(state["lift_n"], lift_from_raw, "lift_from_native_totals")
    number(loads["totals"]["lift_n"], lift_from_raw, "loaded_lift_from_native_totals")

    installed = state["installed_propulsion"]
    axis, point = motor["thrust_axis_xyz"], motor["thrust_point_xyz_m"]
    vector(installed["thrust_axis_geometry"], axis, "installed_thrust_axis")
    vector(installed["thrust_point_geometry_m"], point, "installed_thrust_application_point")
    geometry_force = scale(delivered / hypot(*axis), axis)
    thrust = body_axes(geometry_force)
    torque = body_axes(cross(minus(point, cg), geometry_force))
    for row in (state, installed):
        vector(row["thrust_body_n"], thrust, "applied_thrust_body_vector")
        vector(row["thrust_moment_body_nm"], torque, "applied_thrust_moment_about_cg")
    # Check integration from the exact saved AVL values after checking them against the rounded raw cards.
    vector(state["force_body_n"], plus(loads["totals"]["force_body_n"], thrust), "integrated_body_force")
    vector(state["moment_body_nm"], plus(avl["moment"]["body_about_cg_nm"], torque), "integrated_body_moment")
    require(state["pitch_residual_nm"] == state["moment_body_nm"][1], "pitch_body_y_duplicate")
    require(condition["power_mode"] in ("off", "level") and state["gamma_deg"] == 0., "seed_level_flight_path")
    angle = radians(total["Alpha"])
    forward = thrust[0] * cos(angle) + thrust[2] * sin(angle)
    up = thrust[0] * sin(angle) - thrust[2] * cos(angle)
    number(installed["forward_n"], forward, "forward_thrust")
    number(installed["up_n"], up, "upward_thrust")
    weight = condition["mass_kg"] * 9.80665
    normal_from_raw = lift_from_raw + up - weight
    pitch_from_raw = aero_cg_moment[1] + torque[1]
    number(state["normal_residual_n"], normal_from_raw, "normal_balance")
    number(state["pitch_residual_nm"], pitch_from_raw, "pitch_balance_from_native_totals")
    if state["modeled_drag_n"] is not None:
        number(state["axial_excess_n"], forward - state["modeled_drag_n"], "axial_balance")
    else:
        require(state["axial_excess_n"] is None, "axial_balance_without_drag")
    return dict(cg_m=cg, native_reference_m=native_ref, thrust_axis_geometry=axis, thrust_point_geometry_m=point,
                raw_pitch_moment_nm=moment[1], applied_force_body_n=thrust, applied_moment_about_cg_nm=torque,
                alpha_deg=total["Alpha"], elevator_deg=total["pitch"],
                reconstructed_normal_residual_n=normal_from_raw, reconstructed_pitch_residual_nm=pitch_from_raw,
                pitch_residual_nm=state["pitch_residual_nm"])


def audit_w3(row, thresholds, recovered=None):
    state = row["state"]
    w3 = row["checks"]["W3"]
    if state.get("aero_status", state["status"]) != "supported":
        require(w3["assessment"] == "unresolved" and not w3["evidence_resolved"]
                and w3.get("worst_margin") is None, "w3_without_aerodynamic_support")
        return dict(assessment="unresolved", conditional=None, worst_margin_deg=None)
    require(recovered is not None, "w3_without_selected_native_state")
    require(abs(recovered["reconstructed_normal_residual_n"]) <= NORMAL_TOL_N
            and abs(recovered["reconstructed_pitch_residual_nm"]) <= PITCH_TOL_NM
            and abs(state["normal_residual_n"]) <= NORMAL_TOL_N
            and abs(state["pitch_residual_nm"]) <= PITCH_TOL_NM, "w3_aerodynamic_balance_not_supported")
    pitch = recovered["elevator_deg"]
    cap = thresholds["elevon_throw"] * thresholds["trim_throw_max"]
    band = thresholds["pitch_trim_band"]
    require(w3["evidence_resolved"] is True and w3["conditional"] is (state["status"] != "supported"),
            "w3_conditional_authority")
    require(w3["required_range_deg"] == [-cap, cap] and w3["model_band_deg"] == band, "w3_declared_pitch_limits")
    number(w3["deflection_deg"], pitch, "w3_bound_pitch")
    headroom = min(pitch + cap, cap - pitch)
    worst, best = headroom - band, min(cap, headroom + band)
    worst = 0. if abs(worst) <= 1e-12 else worst
    best = 0. if abs(best) <= 1e-12 else best
    number(w3["worst_margin"], worst, "w3_worst_margin")
    number(w3["best_margin"], best, "w3_best_margin")
    assessment = "fail" if best < 0 else "marginal" if worst < 0 else "pass"
    require(w3["assessment"] == assessment, "w3_recomputed_verdict")
    return dict(assessment=assessment, conditional=w3["conditional"], worst_margin_deg=worst)


def audit_attempt_snapshots(arm, attempts, condition, motor):
    result = []
    for number_id, (raw, snapshots) in sorted(attempts.items()):
        rows = []
        for digest, state in snapshots:
            power = state["power"]
            thrust = state["thrust_n"]
            installed = state["installed_propulsion"]
            require(numeric(thrust), "invalid_native_snapshot_thrust")
            corrected_powered = power is not None and arm.endswith("-v2")
            if not corrected_powered:
                require(all(REQUEST_FIELD not in row for row in (state, installed, power or {})),
                        "unexpected_native_snapshot_request")
            motor_power = {}
            if power is None:
                require(thrust == 0., "native_snapshot_thrust_without_power")
                delivered = 0.
            else:
                mode = condition["power_mode"]
                require(mode in ("level", "full", "steady"), "powered_off_snapshot")
                motor_power = audit_power(power, condition)
                delivered = motor_power["delivered_n"]
                if corrected_powered:
                    require(thrust == delivered, "native_snapshot_corrected_thrust")
                    request = requested_setpoint(mode, (state, installed, power), "invalid_native_snapshot_request")
                    if request is not None:
                        number(request, delivered, "native_snapshot_lookup_tolerance", tolerance=REQUEST_TOL_N)
                else:
                    number(thrust, delivered, "native_snapshot_historical_thrust", tolerance=REQUEST_TOL_N)
            audit_force(state, condition, motor, raw, delivered)
            row = dict(state_sha256=digest, applied_scalar_n=thrust, delivered_n=delivered) | motor_power
            if corrected_powered:
                row["requested_n"] = request
            rows.append(row)
        result.append(dict(operating_point=number_id, command_sha256=sha256(raw["commands.txt"]).hexdigest(),
                           state_objects=rows))
    return result


def audit_case(arm, role, compact, entry, planned, objects, matched_native, motor, thresholds):
    key = entry["case"]
    dense = json_bytes(objects.read(key))
    require(dense["id"] == role and dense["phase"] == "launch" and dense["condition"] == planned["condition"]
            and dense["mode"] == planned["mode"] and dense["shared_from"] is None, "dense_role_or_condition_mismatch")
    state = dense["state"]
    require(_summary(dense) == compact, "dense_compact_observation_mismatch")
    require(dense["observation_hashes"] == {"full": fingerprint(state), "summary": fingerprint(_summary(state))},
            "dense_state_observation_hash_mismatch")
    attempts = read_attempts(objects, role, entry, matched_native)
    require(len(attempts) == dense["counts"].get("process_starts", 0) == dense["counts"].get("operating_points", 0),
            "case_native_count_mismatch")
    result = dict(role=role, dense_sha256=key["sha256"], native_attempts=len(attempts),
                  attempt_objects=audit_attempt_snapshots(arm, attempts, dense["condition"], motor),
                  selected=None)
    if "state_id" not in state:
        return dict(result, conditional_w3=audit_w3(dense, thresholds))
    index = state["state_id"]
    require(type(index) is int and index in attempts, "selected_state_missing_native_attempt")
    raw, captured = attempts[index]
    matches = [attempt for attempt in state["attempts"] if attempt.get("state_id") == index]
    require(len(matches) == 1 and bool(captured), "selected_state_attempt_ambiguous")
    selected, (state_hash, snapshot) = matches[0], captured[-1]
    for field in ("state_id", "alpha_deg", "elevator_deg", "gamma_deg", "thrust_n", "pitch_residual_nm",
                  "normal_residual_n", "axial_excess_n"):
        require(state[field] == selected[field] == snapshot[field], "selected_state_attempt_value_mismatch")
    power = selected_power(state, state["installed_propulsion"], dense["condition"], arm, selected)
    observed_power = snapshot["power"]
    final_power = state["installed_propulsion"]["power"]
    if power["source"] == "available_power" and "requested_thrust_n" not in final_power:
        unannotated = {key: value for key, value in (observed_power or {}).items() if key != "requested_thrust_n"}
        require(unannotated == final_power, "selected_fallback_not_bound_to_capture")
    else:
        require(observed_power == final_power, "selected_power_not_bound_to_capture")
    for field in ("thrust_body_n", "thrust_moment_body_nm", "avl", "loads"):
        require(state[field] == snapshot[field], "selected_dense_native_state_mismatch")
    raw_check = audit_force(state, dense["condition"], motor, raw, power["delivered_n"])
    result["conditional_w3"] = audit_w3(dense, thresholds, raw_check)
    result["selected"] = dict(operating_point=index, state_sha256=state_hash,
                              command_sha256=sha256(raw["commands.txt"]).hexdigest(), **power, **raw_check)
    return result


def audit_arm(root, arm, planned, scope, preview, run_binding, compact, configurations, policies):
    arm_root = contained(root, arm, directory=True)
    objects = Objects(arm_root)
    load = lambda file: json_bytes(contained(arm_root, file).read_bytes())
    queue, mission, measurement, projection = (
        load(name) for name in ("queue.json", "mission.json", "measurement.json", "projection.json")
    )
    require(set(queue["evidence"]) == set(mission["records"]) == ROLES, "settled_case_inventory")
    identity = mission["identity_data"]
    require(identity["mission"] == run_binding["mission_sha256"] and fingerprint(identity) == mission["identity"]
            and identity["solver"]["model_sha256"] == run_binding["model"]
            and identity["solver"]["input_hashes"] == run_binding["input_hashes"]
            and identity["solver"]["solver"]["executable_sha256"] == STOCK_AVL, "arm_mission_binding")
    require(identity["quantities"] == preview["thresholds"]
            and mission["report"]["installation"] == preview["installation"], "arm_frozen_physical_binding")
    arm_binding = audit_configuration(arm, identity["solver"], measurement, compact, projection,
                                       configurations, policies)
    caps = {role: (3 if role in SEEDS and arm in (ARMS[2], ARMS[4]) else 12) for role in ROLES}
    require(scope["ceilings"][arm] == queue["allowances"]["avl_points_by_case"] == caps
            and measurement["starts_bound"] == sum(caps.values()), "arm_work_bounds")
    with contained(arm_root, "events.jsonl").open("rb") as stream:
        native = paired_native(json_bytes(line) for line in stream if line.strip())
    counts = Counter(role for role, _ in native)
    require(all(count <= caps[role] for role, count in counts.items()), "native_starts_over_case_cap")
    totals = measurement["counts"]["avl"]
    require(totals["native_attempts_started"] == totals["native_attempts_reaped"] == len(native),
            "measurement_native_counts")
    rows = [audit_case(arm, role, mission["records"][role], queue["evidence"][role], planned[role], objects,
                       native, preview["installation"]["motor"], preview["thresholds"]["pitch_trim_throw"])
            for role in sorted(ROLES)]
    extra = objects.unindexed()
    return dict(configuration=arm, configuration_sha256=arm_binding["fingerprint"], native_starts=len(native),
                checked_objects=len(objects.checked), unindexed_objects=extra, rows=rows)


def audit(root, request, preview):
    require(root.is_absolute() and root.is_dir() and root.resolve(strict=True) == root, "invalid_private_run_root")
    load = lambda name: json_bytes(contained(root, name).read_bytes())
    binding, scope, compact = (load(name) for name in ("binding.json", "scope.json", "compact.json"))
    mission_sha = preview["plan_fingerprint_input"]["mission_sha256"]
    require(compact["schema"] == "fw-m7-focused-check-v1" and compact["wing"] == "b06" and compact["stage"] == "seed"
            and set(compact["arms"]) == set(ARMS), "incomplete_seed_run")
    require(binding["request"] == request and binding["mission_sha256"] == compact["mission_sha256"] == mission_sha
            and binding["native"]["avl"]["sha256"] == STOCK_AVL, "run_nominal_binding")
    require(set(scope["requested"]) == set(compact["requested"]) == set(SEEDS)
            and set(scope["cases"]) == ROLES and len(scope["cases"]) == len(ROLES), "registered_seed_role_set")
    planned = {row["case_id"]: row for row in preview["cases"] if row["case_id"] in ROLES}
    require(planned.keys() == ROLES, "registered_preview_role_set")
    configurations, policies = configuration_pins(binding, preview)
    return dict(schema="fw-m7-focused-b06-seed-evidence-verification-v1", mission_sha256=mission_sha,
                arms=[audit_arm(root, arm, planned, scope, preview, binding, compact["arms"][arm],
                                configurations, policies) for arm in ARMS])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("private_run", type=Path)
    parser.add_argument("--git", default="git.exe")
    args = parser.parse_args()
    try:
        request, preview = read_seals(args.git, "b06")
        result = audit(args.private_run, request, preview)
        print(safe_json(result))
    except EvidenceError as error:
        parser.exit(2, f"Focused evidence verification failed ({error}).\n")
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError,
            subprocess.SubprocessError) as error:
        parser.exit(2, f"Focused evidence verification failed ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
