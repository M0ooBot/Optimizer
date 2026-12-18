"""Independently check retained physics for one eligible public installed D1/D2 arm."""

from argparse import ArgumentParser
from collections import Counter
from math import cos, fsum, hypot, radians, sin
from pathlib import Path
import subprocess
import sys


STOCK = Path(__file__).resolve().parents[1]
RECOVERY = STOCK.parent
sys.path[:0] = [str(STOCK), str(RECOVERY / "focused")]

import compare_stock as stock
import verify_seed_evidence as seed
from fw_m7_evidence_audit import _command, _native_totals, _roll_probe, audit_signed, body_axes, cross, minus, plus, scale, wind_axes


CONFIGURATION = {"d1": "stock-direct-v1", "d2": "stock-direct-v2"}
MODES = {"level", "full", "steady", "off"}
AXIAL_TOL_N = .01
GRAVITY = 9.80665
STATE_FIELDS = ("state_id", "alpha_deg", "elevator_deg", "aileron_deg", "gamma_deg", "thrust_n",
                "normal_residual_n", "pitch_residual_nm", "axial_excess_n")
RAW_PHYSICS = ("airplane.avl", "commands.txt", "totals.txt", "stability.txt")
PROFILE_SOURCES = ("strips.txt", "totals.txt", "airplane.avl")
PROFILE_BASIS = ("profile", "modeled_drag_n", "modeled_force_body_n")


class Rejected(ValueError):
    """An inconsistent evidence binding."""


def check(value, code):
    if not value:
        raise Rejected(code)


def exact(left, right):
    return stock.encode(left) == stock.encode(right)


def label(value):
    return value if isinstance(value, str) and stock.TAG.fullmatch(value) else None


class SealedRun:
    def __init__(self, tree, fd, inventory):
        self.tree, self.fd, self.inventory = tree, fd, inventory

    def read(self, name, expected, *, limit):
        entry = self.inventory[name]
        digest, length, raw = self.tree.read_payload(self.fd, name, entry["stat"], collect=True, limit=limit)
        check(digest == entry["sha256"] == expected and length == entry["bytes"], "reopened_payload_mismatch")
        return raw

    def object(self, digest):
        return self.read(f"objects/{self.tree.pin(digest)}", digest, limit=self.tree.MAX_OBJECT)

    def decoded(self, digest):
        return self.tree.mapping(self.tree.document(self.object(digest)))


def propulsion_vector(motor, cg, delivered):
    axis, point = motor["thrust_axis_xyz"], motor["thrust_point_xyz_m"]
    seed.vector(axis, axis, "motor_axis")
    seed.vector(point, point, "motor_application_point")
    seed.vector(cg, cg, "actual_cg")
    check(hypot(*axis) > 0 and seed.numeric(delivered) and delivered >= 0., "invalid_installed_thrust")
    geometry = scale(delivered / hypot(*axis), axis)
    return body_axes(geometry), body_axes(cross(minus(point, cg), geometry))


def force_balance(state, condition, reference, motor, raw, delivered):
    avl, loads = state["avl"], state["loads"]
    native_reference = avl["reference"]
    for axes in (avl["axes"], loads["axes"]):
        check(axes["body"] == seed.BODY_AXES and axes["geometry"] == seed.GEOMETRY_AXES, "unexpected_force_axes")
    total = _native_totals(raw["totals.txt"])
    check(total == _native_totals(raw["stability.txt"]), "native_totals_disagree")
    for field, load_field, native in zip(STATE_FIELDS[1:4], ("alpha_deg", "pitch_deg", "roll_deg"),
                                         ("Alpha", "pitch", "roll"), strict=True):
        check(seed.numeric(state[field]) and state[field] == total[native] == loads["state"][load_field]
              == avl["state"][load_field], "native_command_state_mismatch")
    cg = condition["cg_xyz_m"]
    given_reference = condition.get("native_reference_xyz_m", cg)
    seed.vector(given_reference, native_reference["point_geometry_m"], "native_reference_condition")
    seed.vector(cg, loads["state"]["cg_xyz_m"], "loaded_cg")
    seed.vector(cg, native_reference["actual_cg_geometry_m"], "actual_cg")
    seed.vector(given_reference, [total[key] for key in ("Xref", "Yref", "Zref")],
                "native_rounded_reference", tolerance=5e-5)
    deck = raw["airplane.avl"].decode("ascii").splitlines()
    refs = [row + 1 for row, line in enumerate(deck) if line.split() == ["#Xref", "Yref", "Zref"]]
    check(len(refs) == 1 and "re" not in raw["commands.txt"].decode("ascii").splitlines(),
          "unsupported_lattice_reference")
    seed.vector(given_reference, tuple(map(float, deck[refs[0]].split())), "native_deck_reference")
    dimensions = native_reference["dimensions"]
    for field, native in (("area_m2", "Sref"), ("span_m", "Bref"), ("chord_m", "Cref")):
        seed.number(dimensions[field], reference[field], "bound_mission_reference", tolerance=0.)
        seed.number(dimensions[field], total[native], "native_rounded_dimensions", tolerance=5e-5)
    conditions = state["aerodynamic_input"]
    check(exact(conditions, loads["condition"]) and not {"power_mode", "thrust_n"}.intersection(conditions),
          "native_input_includes_installed_thrust")
    for name in ("pressure_pa", "temperature_k", "density_kg_m3"):
        seed.number(conditions[name], condition["atmosphere"][name], "bound_native_atmosphere")
    speed = condition["speed_m_s"]
    seed.number(conditions["speed_ms"], speed, "bound_native_speed")
    q = .5 * condition["atmosphere"]["density_kg_m3"] * speed**2
    weight = condition["mass_kg"] * GRAVITY
    check(q > 0 and weight > 0, "invalid_native_condition")
    seed.number(loads["state"]["q_pa"], q, "dynamic_pressure")
    seed.number(loads["state"]["weight_n"], weight, "installed_weight")
    qs, span, chord = q * dimensions["area_m2"], dimensions["span_m"], dimensions["chord_m"]
    force_tol = qs * 5e-5
    moment_tol = force_tol * max(span, chord)
    force = scale(qs, [total[key] for key in ("CXtot", "CYtot", "CZtot")])
    moment = scale(qs, [span * total["Cltot"], chord * total["Cmtot"], span * total["Cntot"]])
    moment_at_cg = plus(moment, cross(body_axes(minus(given_reference, cg)), force))
    seed.vector(loads["totals"]["force_body_n"], force, "raw_native_body_force", tolerance=force_tol)
    for field, expected in (("body_about_reference_nm", moment), ("body_about_cg_nm", moment_at_cg)):
        seed.vector(avl["moment"][field], expected, "raw_native_moment", tolerance=moment_tol)
    seed.number(total["Beta"], 0., "zero_sideslip_scope", tolerance=.0001)
    alpha, gamma = radians(total["Alpha"]), radians(state["gamma_deg"])
    aero_wind = scale(qs, (-total["CDtot"], total["CYtot"], -total["CLtot"]))
    seed.vector(loads["totals"]["force_wind_n"], aero_wind, "raw_native_wind_force", tolerance=force_tol)
    seed.vector(wind_axes(force, alpha), aero_wind, "wind_transform", tolerance=force_tol)
    installed = state["installed_propulsion"]
    seed.vector(installed["thrust_axis_geometry"], motor["thrust_axis_xyz"], "installed_thrust_axis")
    seed.vector(installed["thrust_point_geometry_m"], motor["thrust_point_xyz_m"], "installed_thrust_point")
    thrust, torque = propulsion_vector(motor, cg, delivered)
    for observed in (state, installed):
        seed.vector(observed["thrust_body_n"], thrust, "applied_thrust_vector")
        seed.vector(observed["thrust_moment_body_nm"], torque, "applied_thrust_moment")
    seed.vector(state["force_body_n"], plus(loads["totals"]["force_body_n"], thrust), "summed_installed_force")
    seed.vector(state["moment_body_nm"], plus(avl["moment"]["body_about_cg_nm"], torque), "summed_installed_moment")
    check(exact(state["pitch_residual_nm"], state["moment_body_nm"][1]), "pitch_body_y_alias")
    thrust_wind = wind_axes(thrust, alpha)
    seed.number(installed["forward_n"], thrust_wind[0], "forward_thrust")
    seed.number(installed["up_n"], -thrust_wind[2], "upward_thrust")
    lift = -aero_wind[2]
    seed.number(state["lift_n"], lift, "raw_native_lift", tolerance=force_tol)
    normal, pitch = lift - thrust_wind[2] - weight * cos(gamma), moment_at_cg[1] + torque[1]
    seed.number(state["normal_residual_n"], normal, "normal_balance", tolerance=force_tol)
    seed.number(state["pitch_residual_nm"], pitch, "pitch_balance", tolerance=moment_tol)
    axial = None
    if state.get("modeled_drag_n") is not None:
        drag = state["profile"]["drag_budget"]
        induced = qs * total["CDff"]
        profile = fsum(row["profile_drag_n"] for row in state["profile"]["strips"])
        seed.number(drag["trefftz_induced_drag_n"], induced, "raw_induced_drag", tolerance=force_tol)
        seed.number(drag["profile_drag_n"], profile, "summed_profile_drag", tolerance=force_tol)
        seed.number(drag["total_drag_n"], state["modeled_drag_n"], "stored_profile_total_drag")
        seed.number(state["modeled_drag_n"], induced + profile, "summed_modeled_drag", tolerance=force_tol)
        axial = thrust_wind[0] - induced - profile - weight * sin(gamma)
        seed.number(state["axial_excess_n"], axial, "axial_balance", tolerance=force_tol)
    else:
        check(state.get("axial_excess_n") is None, "axial_without_modeled_drag")
    return dict(actual_cg_m=cg, native_reference_m=given_reference, thrust_axis_geometry=motor["thrust_axis_xyz"],
                thrust_application_point_m=motor["thrust_point_xyz_m"], native_force_body_n=force,
                native_moment_at_reference_nm=moment, native_moment_at_cg_nm=moment_at_cg,
                installed_thrust_body_n=thrust, installed_thrust_moment_at_cg_nm=torque,
                normal_residual_n=normal, pitch_residual_nm=pitch, axial_excess_n=axial,
                saved_normal_residual_n=state["normal_residual_n"], saved_pitch_residual_nm=state["pitch_residual_nm"],
                saved_axial_excess_n=state["axial_excess_n"], alpha_deg=total["Alpha"],
                elevator_deg=total["pitch"], differential_deg=total["roll"], sideslip_deg=total["Beta"],
                nondimensional_roll_rate=total["pb/2V"], path_deg=state["gamma_deg"])


def w3(state, reported, mission, balance, stall=None):
    if state.get("aero_status", state.get("status")) != "supported":
        check(reported.get("assessment") == "unresolved" and reported.get("evidence_resolved") is False
              and reported.get("worst_margin") is None, "w3_requires_aerodynamic_support")
        return {"status": "held", "reason": "aerodynamic_balance_unavailable"}
    check(balance is not None, "w3_has_no_selected_native_point")
    for name, limit in (("normal_residual_n", seed.NORMAL_TOL_N), ("pitch_residual_nm", seed.PITCH_TOL_NM)):
        check(abs(balance[name]) <= limit and abs(balance[f"saved_{name}"]) <= limit, "w3_equilibrium_outside_limit")
    limits = mission["quantities"]["pitch_trim_throw"]
    stops = [mission["signed_control_stops_deg"][side] for side in ("left", "right")]
    fraction, band = limits["trim_throw_max"], limits["pitch_trim_band"]
    low, high = max(stop[0] for stop in stops) * fraction, min(stop[1] for stop in stops) * fraction
    check(low <= high and band >= 0., "invalid_bound_pitch_limits")
    pitch = balance["elevator_deg"]
    nominal = min(pitch - low, high - pitch)
    values = [nominal, nominal - band, min((high - low) / 2, nominal + band)]
    nominal, worst, best = (0. if abs(value) <= 1e-12 else value for value in values)
    for field, expected in (("deflection_deg", pitch), ("model_band_deg", band), ("expected_margin", nominal),
                            ("worst_margin", worst), ("best_margin", best)):
        seed.number(reported[field], expected, "w3_reconstructed_margin")
    conditional = state["status"] != "supported" or (stall or {}).get("status") == "below_or_at_stall"
    verdict = "fail" if best < 0 else "marginal" if worst < 0 else "pass"
    check(reported["evidence_resolved"] is True and reported["conditional"] is conditional
          and reported["required_range_deg"] == [low, high] and reported["assessment"] == verdict,
          "w3_reconstructed_disposition")
    return dict(status="reconstructed", assessment=verdict, conditional=conditional,
                nominal_margin_deg=nominal, worst_margin_deg=worst, best_margin_deg=best, limits_deg=[low, high])


def power_snapshot(state, condition, config):
    installed = state["installed_propulsion"]
    power = state.get("power")
    check(installed["mode"] == condition["power_mode"] and exact(installed["power"], power)
          and exact(installed["thrust_n"], state["thrust_n"]), "snapshot_propulsion_binding")
    result = {"applied_scalar_n": state["thrust_n"], "delivered_n": 0.}
    if power is None:
        check(state["thrust_n"] == 0. and all(seed.REQUEST_FIELD not in row for row in (state, installed)),
              "snapshot_thrust_without_electrical_point")
        return result | {"representation": "off_or_zero"}
    check(condition["power_mode"] in MODES - {"off"}, "power_in_off_snapshot")
    result.update(seed.audit_power(power, condition))
    if config == CONFIGURATION["d1"]:
        check(all(seed.REQUEST_FIELD not in row for row in (state, installed, power)), "v1_request_relabelled")
        seed.number(state["thrust_n"], result["delivered_n"], "v1_scalar_delivery_difference", tolerance=seed.REQUEST_TOL_N)
        return result | {"representation": "legacy_scalar"}
    check(state["thrust_n"] == result["delivered_n"], "v2_delivered_load_mismatch")
    requested = seed.requested_setpoint(condition["power_mode"], (state, installed, power), "snapshot_request_mismatch")
    if requested is not None:
        seed.number(requested, result["delivered_n"], "v2_lookup_tolerance", tolerance=seed.REQUEST_TOL_N)
    return result | {"requested_n": requested, "representation": "full_power" if requested is None else "explicit_setpoint"}


def electrical_trace(power, condition):
    result = seed.audit_power(power, condition)
    auxiliary = condition.get("auxiliary_power_w")
    if auxiliary is not None:
        seed.number(power["auxiliary_power_w"], auxiliary, "bound_auxiliary_load")
    channel = power["motor_operating_points"][0] if "motor_operating_points" in power else power
    prefix = "motor_1." if channel is not power else ""
    limits, margins = channel.get("current_limits") or {}, power.get("margins") or {}
    limit_checks = {}
    for field in ("motor_current_a", "esc_current_a"):
        margin_key = prefix + field
        if field in limits and margin_key in margins:
            limit = limits[field]
            check(seed.numeric(limit) and limit > 0., "invalid_stored_current_limit")
            headroom = limit - result["channel_current_a"]
            seed.number(margins[margin_key], headroom, "stored_current_limit_margin")
            limit_checks[field] = dict(status="reconstructed", limit_a=limit, headroom_a=headroom)
        else:
            limit_checks[field] = {"status": "unassessed", "reason": "limit_or_margin_unavailable"}
    if "duty_fraction" in margins:
        headroom = 1. - power["duty_fraction"]
        seed.number(margins["duty_fraction"], headroom, "stored_duty_limit_margin")
        limit_checks["duty_fraction"] = dict(status="reconstructed", headroom=headroom)
    else:
        limit_checks["duty_fraction"] = {"status": "unassessed", "reason": "margin_unavailable"}
    check(all(seed.numeric(value) and value >= -1e-7 for value in margins.values()), "negative_electrical_limit_margin")
    return result | {"limit_checks": limit_checks, "other_limits": "unassessed"} | {key: power[key] for key in (
        "auxiliary_power_w", "electrical_power_w", "chemical_power_w", "pack_loss_w", "pack_voltage_v", "pack_current_a",
        "open_circuit_v", "duty_fraction",
    )}


def selected_trim(dense, snapshot, condition, mission, raw, configuration):
    state = dense["state"]
    ordinal = state["state_id"]
    chosen = [row for row in state["attempts"] if row.get("state_id") == ordinal]
    check(len(chosen) == 1, "ambiguous_selected_trim_attempt")
    for field in (*STATE_FIELDS[:3], *STATE_FIELDS[4:]):
        check(exact(state[field], snapshot[field]) and exact(state[field], chosen[0][field]), "selected_attempt_state_mismatch")
    for field in ("aileron_deg", "aerodynamic_input", "avl", "loads", "thrust_body_n", "thrust_moment_body_nm"):
        check(exact(state[field], snapshot[field]), "selected_snapshot_evidence_mismatch")
    check(exact(stock.pick(state, PROFILE_BASIS), stock.pick(snapshot, PROFILE_BASIS)), "selected_profile_basis_mismatch")
    installed = state["installed_propulsion"]
    power = seed.selected_power(state, installed, condition, configuration, chosen[0])
    captured_power = snapshot["power"]
    if power["source"] == "available_power" and seed.REQUEST_FIELD not in installed["power"]:
        captured_power = {key: value for key, value in captured_power.items() if key != seed.REQUEST_FIELD}
    check(exact(captured_power, installed["power"]), "selected_electrical_point_differs")
    traces = {}
    for field in seed.SOURCES:
        if state.get(field) is not None:
            traces[field] = electrical_trace(state[field], condition)
    balance = force_balance(state, condition, mission["reference"], mission["installation"]["motor"],
                            raw, power["delivered_n"])
    mode = dense["mode"]
    path = balance["path_deg"]
    cap = condition.get("climb_path_limit_deg")
    check(0. <= path < 90. and (path == 0. if mode in {"off", "level"} else cap is None or path <= cap)
          and (mode != "full" or cap is None or path == cap), "unbound_trim_path")
    if state["status"] == "supported":
        for name, limit in (("normal_residual_n", seed.NORMAL_TOL_N), ("pitch_residual_nm", seed.PITCH_TOL_NM)):
            check(abs(balance[name]) <= limit and abs(balance[f"saved_{name}"]) <= limit,
                  "claimed_equilibrium_outside_limit")
        if mode in {"level", "steady"}:
            check(installed["electrical_equilibrium_supported"] is True
                  and balance["axial_excess_n"] is not None
                  and max(abs(balance["axial_excess_n"]), abs(balance["saved_axial_excess_n"])) <= AXIAL_TOL_N,
                  "released_powered_equilibrium_without_axial_closure")
    basis = "full_held_path" if mode == "full" else "off" if mode == "off" else "powered_trim"
    request_form = ("legacy_scalar" if configuration == CONFIGURATION["d1"] and traces else
                    "full_power" if mode == "full" and seed.REQUEST_FIELD in state else
                    "explicit_setpoint" if seed.REQUEST_FIELD in state else "off_or_zero")
    return dict(balance=balance, power=power, electrical_traces=traces, axial_basis=basis,
                request_form=request_form, electrical_equilibrium_released=installed["electrical_equilibrium_supported"],
                w3=w3(state, dense["checks"]["W3"], mission, balance, dense.get("stall_eligibility")))


def audit_static(dense, mission):
    state = dense["state"]
    if state.get("power") is None:
        return {"status": "held", "reason": "static_power_unavailable"}
    condition = dense["condition"]
    power = electrical_trace(state["power"], condition)
    check(condition["speed_m_s"] == 0., "static_airspeed")
    force, moment = propulsion_vector(mission["installation"]["motor"], condition["cg_xyz_m"], power["delivered_n"])
    for field, expected in (("thrust_n", power["delivered_n"]), ("forward_thrust_n", force[0]),
                            ("thrust_to_weight", force[0] / (condition["mass_kg"] * GRAVITY)),
                            ("electrical_power_w", power["electrical_power_w"])):
        seed.number(state[field], expected, "static_installed_power")
    seed.vector(state["thrust_body_n"], force, "static_installed_force")
    seed.vector(state["thrust_moment_body_nm"], moment, "static_installed_moment")
    return dict(status="model_only", force_body_n=force, moment_at_cg_nm=moment, electrical=power)


def snapshot_rows(reader, tree, descriptor, raw, ordinal, returned, condition, mission, configuration):
    outputs = []
    chosen = None
    references = ([("final", descriptor["state"])] if "state" in descriptor else [])
    references.extend(("intermediate", key) for key in tree.list_of(descriptor.get("intermediate_states", [])))
    for index, (kind, key) in enumerate(references):
        check(returned, "unreturned_attempt_claims_state")
        state = reader.decoded(key)
        check(type(state["state_id"]) is int and state["state_id"] == ordinal, "snapshot_native_ordinal_mismatch")
        for sources in (state["avl"]["mesh"]["lattice_sha256"], state["avl"]["source_sha256"]):
            check(all(descriptor["native"].get(name) == value for name, value in sources.items()),
                  "snapshot_native_source_mismatch")
        check(state["avl"]["mesh"]["lattice_sha256"]["airplane.avl"] == descriptor["native"]["airplane.avl"]
              and state["avl"]["source_sha256"]["commands.txt"] == descriptor["native"]["commands.txt"],
              "snapshot_command_or_deck_missing")
        if (profile := state.get("profile")) is not None:
            expected = {name: descriptor["native"][name] for name in PROFILE_SOURCES}
            check(exact(profile.get("source_sha256"), expected), "snapshot_profile_native_source_mismatch")
        power = power_snapshot(state, condition, configuration)
        balance = force_balance(state, condition, mission["reference"], mission["installation"]["motor"],
                                raw, power["delivered_n"])
        if state["power"] is not None:
            power["electrical"] = electrical_trace(state["power"], condition)
        projection = dict(state_sha256=key, observation=index, snapshot_kind=kind, power=power, balance=balance)
        outputs.append(projection)
        if kind == "final":
            chosen = (state, projection)
    return outputs, chosen


def audit_owner(tree, reader, saved, role, native, finished):
    logical = saved["mission_result"]["records"][role]
    evidence = saved["evidence_index"][role]
    dense = reader.decoded(evidence["case"])
    check(exact(tree.summary(dense), logical)
          and tree.identity(dense["state"]) == logical["observation_hashes"]["full"], "dense_role_binding_mismatch")
    check(len(evidence["attempts"]) == logical["counts"].get("operating_points", 0), "native_count_mismatch")
    configuration = saved["configuration"]["id"]
    mission = saved["mission"]
    condition = dense["condition"]
    attempts, matching = [], {}
    for number, descriptor in sorted(evidence["attempts"].items(), key=lambda item: int(item[0])):
        ordinal = int(number)
        command, lattice, returned = native[(role, ordinal)]
        event = finished[(role, ordinal)]
        files = descriptor["native"]
        check((command, lattice) == (files["commands.txt"], files["airplane.avl"]), "native_owner_mismatch")
        raw = {}
        for name, digest in files.items():
            payload = reader.object(digest)
            if name in RAW_PHYSICS:
                raw[name] = payload
        snapshots, final = snapshot_rows(reader, tree, descriptor, raw, ordinal, returned,
                                         condition, mission, configuration)
        attempt = dict(operating_point=ordinal, scheduler_identity_sha256=tree.identity(event["attempt_id"]),
                       return_code=event["returncode"], returned=returned, command_sha256=command,
                       lattice_sha256=lattice, artifact_sha256=files, states=snapshots,
                       outcome="state_snapshots" if snapshots else "returned_raw_only" if returned else "native_unreturned")
        if final is not None:
            snapshot, projection = final
            matching[ordinal] = (snapshot, raw, projection)
        attempts.append(attempt)
    result = dict(owner_role=role, dense_case_sha256=evidence["case"],
                  observation_sha256=logical["observation_hashes"]["full"], attempts=attempts, selected=None)
    if dense["phase"] == "static":
        check(not attempts, "static_role_with_native_attempts")
        return result | audit_static(dense, mission)
    state = dense["state"]
    selected = state.get("state_id")
    if dense["phase"] == "roll":
        command = state.get("required_roll_deg")
        if not seed.numeric(command):
            return result | {"status": "held", "reason": "no_unique_signed_balance_point"}
        probe = _roll_probe(state, command_for=lambda row: _command(matching[row["state_id"]][1]["commands.txt"].decode("ascii"),
                                                                   "d2 d2 "))
        selected = probe["state_id"]
        snapshot, raw, final = matching[selected]
        for field in ("alpha_deg", "elevator_deg", "aileron_deg", "avl", "loads"):
            check(exact(probe[field], snapshot[field]), "signed_attempt_snapshot_mismatch")
        check(exact(stock.pick(probe, PROFILE_BASIS), stock.pick(snapshot, PROFILE_BASIS)), "selected_profile_basis_mismatch")
        parent = saved["mission_result"]["records"][dense["parent"]]
        parent_role = parent.get("shared_from") or dense["parent"]
        parent = reader.decoded(saved["evidence_index"][parent_role]["case"])
        audit_signed(state, parent, condition, raw, probe=snapshot)
        observed = final["balance"]
        seed.number(snapshot["lift_n"], state["parent_lift_n"], "signed_native_matched_lift", tolerance=.002)
        moments = observed["native_moment_at_cg_nm"]
        dimensions = mission["reference"]
        q = .5 * condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"]**2
        residual = moments[0] / (q * dimensions["area_m2"] * dimensions["span_m"])
        seed.number(state["roll_residual"], residual, "signed_native_roll_residual", tolerance=2e-5)
        check(abs(residual) <= 2e-5, "signed_probe_outside_roll_balance")
        selection = {"operating_point": selected, "state_sha256": final["state_sha256"], "basis": "matched_signed_probe",
                     "roll_residual": residual}
        return result | {"status": "held", "reason": "signed_authority_and_bracket_pending", "selected": selection}
    if selected is None:
        check(state.get("status") != "supported", "supported_trim_has_no_native_point")
        report = dense["checks"].get("W3")
        return result | {"status": "held", "reason": "no_selected_native_point",
                         "w3": w3(state, report, mission, None) if report is not None else None}
    check(type(selected) is int and str(selected) in evidence["attempts"], "selected_ordinal_outside_owner")
    if selected not in matching:
        check(state.get("status") != "supported", "supported_trim_has_no_selected_snapshot")
        return result | {"status": "held", "reason": "selected_snapshot_unavailable", "indexed_selected_point": selected,
                         "w3": w3(state, dense["checks"]["W3"], mission, None)}
    snapshot, raw, final = matching[selected]
    observations = selected_trim(dense, snapshot, condition, mission, raw, configuration)
    selection = dict(operating_point=selected, state_sha256=final["state_sha256"], **observations)
    reason = ("retained_unsupported_trim" if state["status"] != "supported" else
              "retained_stall_authority_limit" if (dense.get("stall_eligibility") or {}).get("status") == "below_or_at_stall" else
              None)
    return result | {"status": "held" if reason else "reconstructed", "reason": reason, "selected": selection}


def audit_roles(tree, reader, saved, native, events):
    records = saved["mission_result"]["records"]
    finished = {(event["case_id"], event["operating_point"]): event for event in events
                if event["event"] == "native_finished" and event["method"] == "avl"}
    check(finished.keys() == native.keys(), "native_finished_roster_mismatch")
    flow = {}
    for event in events:
        if event["event"] != "native_finished" or event["method"] != "flow5":
            continue
        owner, work, source, _, points = tree.flow_attempt(event, saved, tree.roster(saved["cases"]))
        flow.setdefault(owner, []).append(dict(
            work_role=work, selected_source_role=source, scheduler_identity_sha256=tree.identity(event["attempt_id"]),
            return_code=event["returncode"], points=points, points_returned=event["operating_points_completed"],
        ))
    audited = {}
    result = []
    for case in saved["cases"]:
        role = case["case_id"]
        condition = case.get("condition") or {}
        physical = {field: condition[field] for field in ("speed_m_s", "mass_kg", "pitch_offset_deg", "signed_helix_target")
                    if seed.numeric(condition.get(field))}
        for field in ("day", "mass_case", "placement", "pitch_setting", "power_mode"):
            if (value := label(condition.get(field))) is not None:
                physical[field] = value
        row = dict(role=role, phase=label(case["category"]), mode=label(case.get("mode")),
                   condition_sha256=tree.identity(condition), physical=physical,
                   indexed_support=label(case["support"]), indexed_reason=label(case.get("reason_code")))
        if role not in records:
            diagnostic = {"status": "held", "reason": "diagnostic_outside_this_audit"}
            if case["category"] in ("flow5", "vsm"):
                diagnostic["coverage"] = "sealed_metadata_only"
            if role in flow:
                comparison = saved["flow5"]["comparisons"][role.removeprefix("flow5.")]
                diagnostic.update(native_attempts=flow[role], artifact_sha256=sorted(comparison["artifacts"].values()))
            elif role == "low-speed.vsm":
                diagnostic["diagnostic_sha256"] = (saved.get("vsm") or {}).get("blob")
            result.append(row | diagnostic)
            continue
        record = records[role]
        owner = record.get("shared_from") or role
        if owner not in audited:
            audited[owner] = audit_owner(tree, reader, saved, owner, native, finished)
        source = audited[owner]
        if owner != role:
            check(tree.same_off(record, records[owner]) and record["execution"] == "reused",
                  "physical_alias_mismatch")
            alias = dict(status=source["status"], reason=source.get("reason"), owner_role=owner,
                         observation_sha256=source["observation_sha256"], dense_case_sha256=source["dense_case_sha256"],
                         selected_operating_point=(source.get("selected") or {}).get("operating_point"))
            if (reported_w3 := record["checks"].get("W3")) is not None:
                alias["w3"] = w3(record["state"], reported_w3, saved["mission"],
                                 (source.get("selected") or {}).get("balance"), record.get("stall_eligibility"))
            result.append(row | alias)
        else:
            result.append(row | source)
    check({(owner, row["operating_point"]) for owner, detail in audited.items() for row in detail["attempts"]} == native.keys(),
          "unaccounted_native_attempt")
    return result


def eligible_arm(manifest_path, manifest_sha256, arm, git):
    stock.reviewed_replay_sources(git)
    tree = stock.helper(git, stock.TREE)
    ui = stock.helper(git, stock.UI)
    manifest = tree.bound(stock.absolute(manifest_path), manifest_sha256)
    check(set(manifest) == {"schema", "wing", "d1", "d2", "registration_cohort_sha256",
                            "observer_census_schema", *stock.UI_APPROVAL_FIELDS}
          and manifest["schema"] == stock.COMPARE_INPUT and manifest["wing"] in stock.WINGS
          and manifest["registration_cohort_sha256"] == stock.REGISTRATIONS[2]
          and manifest["observer_census_schema"] == stock.CENSUS_SCHEMA
          and all(stock.sha_pin(manifest[key]) for key in stock.UI_APPROVAL_FIELDS), "ineligible_stock_manifest")
    wing, spec = manifest["wing"], manifest[arm]
    registrations = stock.reviewed_registration_cohort(git, ui.decode)
    saved, native, _, proof = stock.pinned_arm(tree, ui, spec, wing, CONFIGURATION[arm],
                                              stock.pick(manifest, stock.UI_APPROVAL_FIELDS), registrations[f"{wing}-{arm}"])
    check(len(saved["cases"]) == stock.WINGS[wing][0], "unexpected_public_role_denominator")
    recheck_terminal = stock.absolute(spec["supervision"]["tree-recheck"]["path"])
    recheck = tree.bound(recheck_terminal.parent / stock.READER_OUTPUT["tree-recheck"], proof["recheck_sha256"])
    run = stock.absolute(spec["run"])
    with tree.open_absolute_directory(run) as fd:
        before = recheck["directories"][""]
        tree.same(fd, before)
        reader = SealedRun(tree, fd, recheck["inventory"])
        saved_raw = reader.read("result.json", proof["result_sha256"], limit=tree.MAX_JSON)
        check(exact(tree.document(saved_raw), saved), "reopened_result_mismatch")
        trace = tree.document(reader.read("scheduler.json", proof["scheduler_sha256"], limit=tree.MAX_JSON))
        events = trace["events"]["native_and_observations"]
        check(tree.native_sources(events, saved) == native, "reopened_native_source_map_mismatch")
        roles = audit_roles(tree, reader, saved, native, events)
        tree.same(fd, before)
        with tree.open_absolute_directory(run) as current:
            tree.same(current, before)
    return dict(schema="fw-m7-installed-arm-science-v1", wing=wing, arm=arm, configuration=saved["configuration"],
                accepted_input_sha256=manifest_sha256, sources=stock.pick(proof, (
                    "registration_sha256", "capture_sha256", "tree_sha256", "recheck_sha256", "result_sha256",
                    "scheduler_sha256", "plan_fingerprint", "mcp_sha256", "ui_sha256",
                )), disposition="held_pending_full_scientific_review", status_counts=dict(Counter(row["status"] for row in roles)),
                roles=roles)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--arm", choices=tuple(CONFIGURATION), required=True)
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    try:
        report = eligible_arm(args.manifest, args.manifest_sha256, args.arm, args.git)
        output = stock.public_bytes(report)
    except (KeyError, AttributeError, TypeError, ValueError, OSError, OverflowError, IndexError, subprocess.SubprocessError) as error:
        # Raw parser and filesystem exceptions can carry unapproved native content.
        code = str(error) if isinstance(error, (Rejected, seed.EvidenceError)) else type(error).__name__
        parser.exit(1, f"Installed science audit held ({code}).\n")
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
