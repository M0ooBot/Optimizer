"""Reopen public focused signed-roll records and audit outcomes independently of W5 authority."""

import argparse
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from math import cos, isclose, isfinite, radians, sin
from pathlib import Path
import re

from native_check import ARMS, read_seals
from projection import safe_json


EDGES = ("low", "nominal", "high")
MODES = {"off", "level", "full", "steady"}
QUALIFIED = {"pass", "marginal", "fail"}
NORMAL_TOL_N = .003
PITCH_TOL_NM = .0003
LIFT_TOL_N = .002
ROLL_TOL = .00002
AVL_COMMAND_TOL = .0001
DIGEST = re.compile(r"[a-f0-9]{64}\Z")
RAW_COEFFICIENT = re.compile(r"(\S+)\s*=\s*([-+0-9.eEdD]+)(?=\s|$)")

GAPS = {
    "Parent trim did not demonstrate normal and pitch balance": "parent_equilibrium",
    "Parent matched lift, pitch, or AVL dimensions unavailable": "parent_matched_inputs",
    "Signed travel, model band, helix target or common command unavailable": "travel_inputs",
    "Required launch parent has yet to dispatch": "parent_missing",
    "Declared pitch model band unavailable": "pitch_band",
}


def require(condition, code):
    if not condition:
        raise ValueError(code)


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def match(left, right, code, tolerance=1e-8):
    require(finite(left) and finite(right) and isclose(left, right, abs_tol=tolerance, rel_tol=0.), code)


def interval(values):
    return isinstance(values, (list, tuple)) and len(values) == 2 and all(map(finite, values))


def json_fingerprint(value):
    sealed = json.dumps(value, sort_keys=True, allow_nan=False).encode()
    return sha256(sealed).hexdigest()


def classify_roll(row, native_starts):
    """Keep the work performed, physical result and requirement verdict independent."""
    state = row["state"]
    limits = state.get("available_roll_range_deg")
    endpoints = state.get("endpoint_residuals")
    assessment = state.get("assessment", "unresolved")
    gap = state.get("gap")
    require(assessment in QUALIFIED | {"unresolved"}, "roll_assessment")
    require(type(native_starts) is int and native_starts >= 0, "signed_native_start_count")
    if limits is not None:
        require(interval(limits), "roll_interval_shape")
    if limits is not None and limits[0] > limits[1]:
        require(not native_starts and not state.get("attempts") and endpoints is None and state["status"] == "supported",
                "empty_interval_used_native")
        match(state.get("travel_margin_deg"), limits[1] - limits[0], "analytical_stop_margin")
        return "analytical_stop", "empty_interval", None
    if not native_starts:
        require(endpoints is None and assessment == "unresolved" and state.get("travel_margin_deg") is None,
                "unprobed_roll_claims_outcome")
        why = "declared_gap" if row["execution"] == "declared-gap" else GAPS.get(gap, "other_unprobed")
        return "unprobed", "unresolved", why
    require(limits is not None and state.get("attempts"), "native_probe_without_interval_or_attempt")
    if endpoints is not None:
        require(interval(endpoints) and state["status"] == "supported"
                and abs(endpoints[0]) > ROLL_TOL and abs(endpoints[1]) > ROLL_TOL
                and endpoints[0] * endpoints[1] > 0
                and finite(state.get("travel_margin_deg")) and state["travel_margin_deg"] < 0,
                "invalid_native_balance_failure")
        return "native_probe", "native_balance_failure", None
    if state.get("required_roll_deg") is not None:
        require(state["status"] == "supported", "unsupported_balanced_roll")
        return "native_probe", "balanced", None
    require(assessment == "unresolved", "native_probe_without_verdict")
    return "native_probe", "unresolved", None


def check_probes(row, parent, native):
    """Reconstruct the saved signed rate, matched lift and endpoint or final balance."""
    state = row["state"]
    condition = row["condition"]
    parent_state = parent["state"]
    parent_avl = parent_state.get("avl", {})
    dimensions = parent_avl.get("reference", {}).get("dimensions") or parent_state.get("reference_dimensions")
    if not dimensions:
        dimensions = next((sample.get("avl", {}).get("reference", {}).get("dimensions")
                           for sample in state["attempts"] if sample.get("status") == "supported"), None)
    if state.get("available_roll_range_deg") is None:
        return
    require(abs(parent_state["normal_residual_n"]) <= NORMAL_TOL_N
            and abs(parent_state["pitch_residual_nm"]) <= PITCH_TOL_NM, "roll_parent_equilibrium")
    pitch = parent_state["elevator_deg"] + condition["pitch_offset_deg"]
    match(state.get("pitch_deg"), pitch, "pitch_offset_mismatch")
    match(state.get("band_offset_deg"), condition["pitch_offset_deg"], "roll_band_offset")
    helix = condition["signed_helix_target"]
    match(state.get("helix"), helix, "declared_helix")
    require(0. < abs(helix) < .1 and helix * row["sign"] > 0 and state.get("sign") == row["sign"],
            "roll_direction_mismatch")
    parent_totals = parent_state["loads"]["totals"]
    match(state.get("target_cl"), parent_totals["coefficients"]["CLtot"], "roll_target_cl_binding")
    match(state.get("parent_lift_n"), parent_totals["lift_n"], "roll_parent_lift_binding")

    probes = []
    for sample in state["attempts"]:
        if sample.get("status") != "supported":
            continue
        native_id = sample["state_id"]
        require(native_id in native and native[native_id]["point_returned"], "supported_roll_probe_not_returned")
        totals = sample["loads"]["totals"]
        coefficients = totals["coefficients"]
        match(coefficients["pb/2V"], helix, "native_signed_rate", AVL_COMMAND_TOL)
        require(coefficients["pb/2V"] * row["sign"] > 0, "native_roll_rate_sign")
        match(sample["elevator_deg"], pitch, "native_pitch_setting", AVL_COMMAND_TOL)
        match(coefficients["CLtot"], state["target_cl"], "native_target_cl", AVL_COMMAND_TOL)
        if state["status"] == "supported":
            match(totals["lift_n"], state["parent_lift_n"], "matched_lift", LIFT_TOL_N)
        require(dimensions and dimensions["area_m2"] > 0 and dimensions["span_m"] > 0, "roll_reference_dimensions")
        area, span = dimensions["area_m2"], dimensions["span_m"]
        speed = condition["speed_m_s"]
        moment_scale = .5 * condition["atmosphere"]["density_kg_m3"] * speed**2 * area * span
        moment = totals.get("moment_body_about_cg_nm")
        if moment is None:
            moment = sample["avl"]["moment"]["body_about_cg_nm"]
        probes.append((sample["aileron_deg"], moment[0] / moment_scale, sample))

    def measured_at(command):
        available = [sample for sample in probes if abs(sample[0] - command) <= AVL_COMMAND_TOL]
        require(bool(available), "signed_command_not_probed")
        return min(available, key=lambda sample: abs(sample[0] - command))

    low, high = state["available_roll_range_deg"]
    if residuals := state.get("endpoint_residuals"):
        for command, residual in zip((low, high), residuals, strict=True):
            match(measured_at(command)[1], residual, "native_bracket_residual")
        _, neutral, sample = measured_at(0.)
        require(neutral * helix < 0, "native_restoring_damping")
        slopes = sample["avl"]["stability"]["coefficients"]
        angle = radians(sample["alpha_deg"])
        control = cos(angle) * slopes.get("Cld02", 0.) - sin(angle) * slopes.get("Cnd02", 0.)
        require(abs(control) >= 1e-8, "native_control_effectiveness")
        match(state["travel_margin_deg"], -min(map(abs, residuals)) / abs(control), "native_bracket_margin")
    if (command := state.get("required_roll_deg")) is not None:
        require(low <= command <= high, "balanced_command_outside_interval")
        measured = measured_at(command)[1]
        require(abs(measured) <= ROLL_TOL, "native_balanced_residual")
        match(state["roll_residual"], measured, "reported_balanced_residual")
        match(state["travel_margin_deg"], min(command - low, high - command), "balanced_travel_margin")


def native_ledger(events, ceilings, worker_events=None):
    starts, finishes = {}, {}
    for event in events:
        code = event["event"]
        if code not in ("native_started", "native_finished"):
            continue
        target = starts if code == "native_started" else finishes
        identity = event["attempt_id"]
        require("cleanup" not in event and event.get("status") != "cancelled", "supervisor_only_native_cleanup")
        require(event["method"] == "avl" and event["case_id"] in ceilings and identity not in target,
                "native_event_scope_or_duplicate")
        require(identity == f'avl:{event["pid"]}:{event["start_ticks"]}', "native_process_identity")
        if worker_events is not None:
            raw_code = "avl_start" if code == "native_started" else "avl_reaped"
            raw_key = (raw_code, event["pid"], event["start_ticks"])
            require(raw_key in worker_events, "signed_observed_native_event_missing")
            original = worker_events.pop(raw_key)
            require(all(event.get(field) == value for field, value in original.items() if field != "event"),
                    "signed_worker_native_event_disagreement")
        target[identity] = event
    require(not worker_events, "signed_worker_event_missing_from_ledger")
    require(starts.keys() == finishes.keys(), "native_start_reap_mismatch")
    by_case = defaultdict(dict)
    for identity, start in starts.items():
        finish = finishes[identity]
        fields = ("case_id", "pid", "start_ticks", "worker_pid", "operating_point", "command_sha256", "lattice_sha256")
        require(all(start[field] == finish[field] for field in fields) and start["at"] <= finish["at"],
                "native_reap_identity")
        require(all(DIGEST.fullmatch(start[field]) for field in ("command_sha256", "lattice_sha256")),
                "native_input_digest")
        point = start["operating_point"]
        key = start["case_id"]
        require(type(point) is int and 1 <= point and point not in by_case[key], "native_case_allowance")
        by_case[key][point] = dict(start, point_returned=finish.get("point_returned", False))
        require(len(by_case[key]) <= ceilings[key], "native_case_allowance")
    return by_case


def governor(rows, *, qualified):
    candidates = [row for row in rows if row["margin_deg"] is not None
                  and (not qualified or row["assessment"] in QUALIFIED)]
    candidates.sort(key=lambda row: (row["margin_deg"], row["case_id"]))
    if not candidates:
        return None, []
    winner = candidates[0]
    return winner, [row for row in candidates if row["margin_deg"] == winner["margin_deg"]]


def governor_fields(row):
    if row is None:
        return None
    return {key: row[key] for key in ("case_id", "parent", "pitch_setting", "margin_deg", "assessment")}


def group_checks(rows, report):
    by_speed_direction = defaultdict(list)
    by_setting = defaultdict(list)
    for row in rows.values():
        group = row["speed_m_s"], row["sign"]
        by_speed_direction[group].append(row)
        by_setting[(*group, row["pitch_setting"])].append(row)
    reported = {(row["speed_m_s"], row["sign"]): row for row in report["signed_governors"]}
    require(len(reported) == len(report["signed_governors"]) and reported.keys() == by_speed_direction.keys(),
            "reported_signed_groups")
    for key, observed in by_speed_direction.items():
        winner, ties = governor(observed, qualified=True)
        unavailable = {row["case_id"] for row in observed if row["assessment"] not in QUALIFIED
                       or row["margin_deg"] is None}
        expected = reported[key]
        require(expected["governing"] == governor_fields(winner)
                and expected["ties"] == [governor_fields(row) for row in ties]
                and set(expected["unavailable_case_ids"]) == unavailable
                and len(expected["unavailable_case_ids"]) == len(unavailable)
                and expected["coverage"] == ("complete" if not unavailable else "partial" if winner else "unresolved"),
                "reported_signed_governor")
    _, global_ties = governor(rows.values(), qualified=False)
    require((report["governing_direct_setting"] is None if not global_ties else
             report["governing_direct_setting"] in [[row["case_id"], row["margin_deg"]] for row in global_ties]),
            "aggregate_diagnostic_governor")
    per_setting = []
    for (speed, direction, edge), candidates in sorted(by_setting.items()):
        diagnostic, diagnostic_ties = governor(candidates, qualified=False)
        qualified, qualified_ties = governor(candidates, qualified=True)
        per_setting.append(dict(speed_m_s=speed, sign=direction, pitch_setting=edge, diagnostic=diagnostic,
                                diagnostic_ties=[row["case_id"] for row in diagnostic_ties], qualified=qualified,
                                qualified_ties=[row["case_id"] for row in qualified_ties]))
    return per_setting

def derive_scope(preview):
    """Rebuild matched closure and per-arm caps from the sealed direct preview."""
    planned = {row["case_id"]: row for row in preview["cases"]
               if row["category"] in ("static", "launch", "grid", "cruise", "fast", "roll")}
    requested = {key for key, row in planned.items() if row["category"] == "roll"}
    require(len(requested) == 48, "sealed_signed_request")
    direct_aliases = {key: row["alias_of"] for key, row in planned.items() if row["alias_of"]}

    def aliases(wants_powered):
        opening = [planned[key]["comparison_seed"] if wants_powered and key in planned
                   and planned[key]["mode"] == "full" else key for key in preview["opening"]]
        sources, result = {}, {}
        for key in dict.fromkeys([*opening, *planned]):
            row = planned.get(key)
            if not row or row["mode"] != "off" or row["gap"]:
                continue
            condition = row["condition"]
            air = condition["atmosphere"]
            cg = condition["cg_xyz_m"]
            signature = (air["density_kg_m3"], air["pressure_pa"], air["temperature_k"],
                         condition["mass_kg"], condition["mass_case"], condition["speed_m_s"], tuple(cg),
                         tuple(condition.get("native_reference_xyz_m") or cg))
            source = sources.setdefault(signature, key)
            if source != key:
                result[key] = source
        return result

    require(aliases(False) == direct_aliases, "sealed_direct_aliases")
    power_aliases = aliases(True)
    power_methods = {ARMS[2], ARMS[4]}

    def prerequisites(key, alias_map):
        case = planned[key]
        dependencies = set(case["depends_on"]) - {case["alias_of"]}
        if case["comparison_seed"]:
            dependencies.add(case["comparison_seed"])
        if key in alias_map:
            dependencies.add(alias_map[key])
        return dependencies

    scope = set(requested)
    pending = sorted(scope)
    for key in pending:
        dependencies = prerequisites(key, direct_aliases) | prerequisites(key, power_aliases)
        require(dependencies <= planned.keys(), "signed_prerequisite_outside_sealed_plan")
        pending.extend(sorted(dependencies - scope))
        scope.update(dependencies)
    require(len(scope) == 72, "signed_scope_exact_size")
    ceilings = {}
    for arm in ARMS:
        cap = {}
        aliases_for_arm = power_aliases if arm in power_methods else direct_aliases
        for role in scope:
            case = planned[role]
            if case["gap"] or role in aliases_for_arm or case["category"] == "static":
                cap[role] = 0
            elif case["category"] == "roll":
                cap[role] = 9
            elif arm in power_methods and case["mode"] in ("level", "full", "steady"):
                cap[role] = 3
            else:
                cap[role] = 12
            if arm == ARMS[0]:
                require(cap[role] == case["max_native_invocations"], "sealed_direct_case_ceiling")
        ceilings[arm] = cap
    common_sources = set().union(*(set(planned[key]["depends_on"]) for key in requested))
    return requested, scope, ceilings, common_sources


def verify_physical_travel(rows, records, common_sources, w4, bound_mission):
    stops = bound_mission["signed_control_stops_deg"]
    band = bound_mission["quantities"]["pitch_trim_throw"]["pitch_trim_band"]
    left, right = stops["left"], stops["right"]
    require(interval(left) and left[0] <= left[1] and interval(right) and right[0] <= right[1]
            and finite(band) and band >= 0., "physical_signed_travel_inputs")
    measured = {}
    for key in common_sources:
        state = records[key]["state"]
        pitch = state.get("elevator_deg")
        if finite(pitch) and state.get("aero_status", state["status"]) == "supported":
            measured[key] = min(pitch - band - left[0], pitch - band - right[0],
                                left[1] - (pitch + band), right[1] - (pitch + band))
    require(w4["scope"] == "direct aerodynamic diagnostic"
            and w4["assessment"] == "unresolved" and w4["common_roll_deg"] is None
            and measured.keys() == w4["local_travel_deg"].keys(), "signed_common_travel_authority")
    for key, margin in measured.items():
        match(w4["local_travel_deg"][key], margin, "derived_parent_common_travel")
    minimum = min(measured.values(), default=None)
    common = max(0., minimum) if minimum is not None else None
    if common is not None:
        match(w4["diagnostic_roll_deg"], common, "derived_common_roll_travel")
        require(measured.get(w4["governing_case"]) == minimum, "derived_common_roll_governor")
    else:
        require(w4["diagnostic_roll_deg"] is None and w4["governing_case"] is None, "unavailable_common_travel")
    for key in rows:
        row = records[key]
        state = row["state"]
        offset = {"low": -band, "nominal": 0., "high": band}[row["edge"]]
        match(row["condition"]["pitch_offset_deg"], offset, "declared_physical_pitch_band")
        limits = state.get("available_roll_range_deg")
        if limits is None:
            continue
        require(common is not None, "interval_without_common_travel")
        pitch = records[row["parent"]]["state"]["elevator_deg"] + offset
        low = max(right[0] - pitch, pitch - left[1], -common)
        high = min(right[1] - pitch, pitch - left[0], common)
        if 0. < low - high <= 1e-12:
            low = high = min(max(low, -common), common)
        match(limits[0], low, "derived_physical_roll_lower_stop")
        match(limits[1], high, "derived_physical_roll_upper_stop")


def worker_native_records(path):
    require(path.is_dir() and path.resolve() == path, "signed_event_directory")
    seen = {}
    for file in path.iterdir():
        require(file.is_file() and file.resolve() == file and file.name.isascii() and file.name.isdecimal(),
                "signed_event_journal_file")
        with file.open("rb") as stream:
            for line in stream:
                require(line.endswith(b"\n"), "signed_incomplete_worker_event")
                row = json.loads(line)
                if row["event"] not in ("avl_start", "avl_reaped"):
                    continue
                require(row["worker_pid"] == int(file.name), "signed_worker_event_owner")
                key = row["event"], row["pid"], row["start_ticks"]
                require(key not in seen, "signed_worker_event_duplicate")
                seen[key] = row
    return seen


def registered_roles(records, requested):
    requested = set(requested)
    rows = {key: row for key, row in records.items() if row["phase"] == "roll"}
    require(rows.keys() == requested and len(rows) == 48, "signed_case_roster")
    groups = defaultdict(set)
    for key, row in rows.items():
        condition = row["condition"]
        parents = groups[(condition["speed_m_s"], row["sign"], row["edge"])]
        parent = records[row["parent"]]
        require(parent["phase"] == "launch" and parent["condition"]["speed_m_s"] == condition["speed_m_s"],
                "registered_signed_parent")
        direction = "plus" if row["sign"] > 0 else "minus"
        require(key == f'{row["parent"]}.roll.{direction}.{row["edge"]}'
                and condition["pitch_setting"] == row["edge"]
                and condition["signed_helix_target"] * row["sign"] > 0
                and parent["mode"] not in parents, "signed_role_exact_inputs")
        parents.add(parent["mode"])
    require(groups.keys() == {(speed, sign, edge) for speed in (8, 10) for sign in (-1, 1) for edge in EDGES}
            and all(modes == MODES for modes in groups.values()), "signed_matrix_definition")
    return rows


def audit_settings(records, requested, native, w4, w5):
    rows = {}
    for key, row in registered_roles(records, requested).items():
        parent = records[row["parent"]]
        state = row["state"]
        condition = row["condition"]
        attempts = native.get(key, {})
        starts = len(attempts)
        require(row["execution"] != "estimate-only" and row["counts"].get("process_starts", 0) == starts
                and starts <= 9 and len(state.get("attempts", [])) <= 9, "signed_case_work")
        if row["execution"] == "dispatched":
            require(state["parent_state_sha256"] == parent["observation_hashes"]["full"]
                    and state["diagnostic_common_roll_deg"] == w4["diagnostic_roll_deg"]
                    and state["authority_basis"] == w4["scope"]
                    and state["parent_supported"] == (parent["state"]["status"] == "supported"),
                    "signed_authority_binding")
            require(row["counts"].get("direct_evaluations", 0) == len(state.get("attempts", [])),
                    "signed_probe_count")
        else:
            require(row["execution"] == "declared-gap" and not starts, "signed_role_not_accounted")
        kind, outcome, unprobed = classify_roll(row, starts)
        assessment = state.get("assessment", "unresolved")
        expected = {"empty_interval": "fail", "native_balance_failure": "fail", "balanced": "pass"}.get(outcome)
        require(assessment == (expected if expected and state.get("parent_supported") else "unresolved"),
                "signed_authority_verdict")
        check_probes(row, parent, attempts)
        rows[key] = dict(
            case_id=key, parent=row["parent"], pitch_setting=row["edge"], speed_m_s=condition["speed_m_s"],
            sign=row["sign"], assessment=assessment, parent_supported=state.get("parent_supported"),
            basis=kind, outcome=outcome, unprobed_reason=unprobed, starts=starts,
            gap_sha256=sha256(state["gap"].encode()).hexdigest() if state.get("gap") else None,
            margin_deg=state.get("travel_margin_deg"), interval_deg=state.get("available_roll_range_deg"),
            parent_sha256=state.get("parent_state_sha256"), state_sha256=row["observation_hashes"]["full"],
        )
    require(w5["requested_settings"] == 48 and w5["tested_settings"] == sum(
        bool(row["state"].get("attempts")) for row in records.values() if row["phase"] == "roll"
    ), "w5_matrix_totals")
    return rows, group_checks(rows, w5)


def read_json(path):
    require(path.is_file() and path.resolve() == path, "signed_index_path")
    return json.loads(path.read_bytes())


def sparse_observation(value):
    if isinstance(value, dict):
        return {key: sparse_observation(item) for key, item in value.items()
                if key not in {"strips", "strip_profile", "strip_rows"}}
    if isinstance(value, list):
        return [sparse_observation(item) for item in value]
    return value


def same_power_off_input(first, second):
    for key in ("speed_m_s", "mass_kg", "mass_case", "cg_xyz_m"):
        require(first[key] == second[key], "signed_parent_alias_physical_input")
    for key in ("density_kg_m3", "temperature_k", "pressure_pa"):
        require(first["atmosphere"][key] == second["atmosphere"][key], "signed_parent_alias_physical_input")
    require((first.get("native_reference_xyz_m") or first["cg_xyz_m"]) ==
            (second.get("native_reference_xyz_m") or second["cg_xyz_m"]), "signed_parent_alias_reference")


def bind_observation(key, records, evidence, read_object, checked):
    if key in checked:
        return
    row = records[key]
    hashes = row["observation_hashes"]
    require(json_fingerprint(row["state"]) == hashes["summary"], "signed_sparse_state_hash")
    if row["execution"] == "reused":
        source_id = row["shared_from"]
        source = records[source_id]
        require(source["execution"] == "dispatched" and row["mode"] == source["mode"] == "off"
                and source["observation_hashes"] == hashes and row["state"] == source["state"],
                "signed_parent_alias_binding")
        same_power_off_input(row["condition"], source["condition"])
        bind_observation(source_id, records, evidence, read_object, checked)
    elif (case := evidence[key].get("case")) is not None:
        dense = json.loads(read_object(case))
        bound_fields = ("id", "phase", "mode", "condition", "execution", "shared_from", "counts", "observation_hashes")
        require(all(dense[field] == row[field] for field in bound_fields), "signed_dense_case_binding")
        require(json_fingerprint(dense["state"]) == hashes["full"], "signed_dense_state_hash")
        require(sparse_observation(dense["state"]) == row["state"], "signed_dense_sparse_agreement")
    else:
        require(row["execution"] == "declared-gap" and hashes["summary"] == hashes["full"],
                "missing_signed_dense_case")
    checked.add(key)


def raw_values(text):
    return {name: float(value.upper().replace("D", "E")) for name, value in RAW_COEFFICIENT.findall(text)}


def check_raw_probe(raw_totals, raw_stability, sample, condition):
    """Use body-axis Cl at the verified actual CG and raw stability derivatives."""
    totals_text = raw_totals.decode("ascii")
    stability_totals, heading, stability_terms = raw_stability.decode("ascii").partition("Stability-axis derivatives")
    require("Standard axis orientation" in totals_text and "Standard axis orientation" in stability_totals
            and bool(heading), "signed_native_axes")
    totals = raw_values(totals_text)
    repeated = raw_values(stability_totals)
    stored = sample["loads"]["totals"]
    for name in ("pb/2V", "Alpha", "pitch", "roll", "CLtot", "Cltot",
                 "Sref", "Bref", "Cref", "Xref", "Yref", "Zref"):
        match(totals[name], repeated[name], "signed_stability_reference_agreement")
        match(totals[name], stored["coefficients"][name], "raw_signed_coefficient")

    reference = condition["reference"]
    area, span, chord = (reference[key] for key in ("area_m2", "span_m", "chord_m"))
    require(min(area, span, chord) > 0, "raw_signed_dimensions")
    cg = condition["cg_xyz_m"]
    for name, value in zip(("Sref", "Bref", "Cref", "Xref", "Yref", "Zref"),
                           (area, span, chord, *cg), strict=True):
        match(totals[name], value, "raw_signed_actual_cg_reference", .00005 * max(1., abs(value)))
    avl = sample["avl"]
    match(sample["alpha_deg"], totals["Alpha"], "raw_signed_alpha")
    match(sample["elevator_deg"], totals["pitch"], "raw_signed_probe_pitch")
    match(sample["aileron_deg"], totals["roll"], "raw_signed_probe_roll")
    for location in (avl["reference"]["point_geometry_m"], avl["reference"]["actual_cg_geometry_m"]):
        require(len(location) == 3, "raw_signed_cg_shape")
        for observed, expected in zip(location, cg, strict=True):
            match(observed, expected, "saved_signed_actual_cg_reference")

    speed = condition["speed_m_s"]
    q_area = .5 * condition["atmosphere"]["density_kg_m3"] * speed**2 * area
    # A rotary solve is referenced to the actual CG, validated above.
    body_x_at_cg = q_area * span * totals["Cltot"]
    match(avl["moment"]["body_about_cg_nm"][0], body_x_at_cg, "raw_signed_body_x_moment")
    if (stored_moment := stored.get("moment_body_about_cg_nm")) is not None:
        match(stored_moment[0], body_x_at_cg, "raw_signed_body_x_moment")
    match(stored["lift_n"], totals["CLtot"] * q_area, "raw_signed_lift")

    derivatives = raw_values(stability_terms)
    for name in ("Cld02", "Cnd02"):
        match(avl["stability"]["coefficients"][name], derivatives[name], "raw_signed_control_derivative")


def verify_case_objects(arm_root, evidence, records, signed_roles, native, common_sources=()):
    def digest_descriptor(descriptor, expected=None):
        digest = descriptor["sha256"]
        require(DIGEST.fullmatch(digest) and descriptor["file"] == f"objects/{digest}"
                and (expected is None or expected == digest), "signed_artifact_descriptor")
        raw = arm_root / "objects" / digest
        require(raw.is_file() and raw.resolve() == raw and raw.stat().st_size == descriptor["length"],
                "signed_artifact_size_or_path")
        data = raw.read_bytes()
        require(sha256(data).hexdigest() == digest, "signed_artifact_digest")
        return data

    checked = set()
    for key in common_sources:
        bind_observation(key, records, evidence, digest_descriptor, checked)
    for key in signed_roles:
        row = records[key]
        bind_observation(key, records, evidence, digest_descriptor, checked)
        bind_observation(row["parent"], records, evidence, digest_descriptor, checked)
        component = evidence[key]
        by_point = native.get(key, {})
        supported = {sample["state_id"]: sample for sample in row["state"].get("attempts", [])
                     if sample.get("status") == "supported"}
        for point, start in by_point.items():
            if not start["point_returned"]:
                continue
            native_files = component["attempts"][str(point)]["native"]
            digest_descriptor(native_files["commands.txt"], start["command_sha256"])
            digest_descriptor(native_files["airplane.avl"], start["lattice_sha256"])
            if sample := supported.get(point):
                digests = sample["avl"]["source_sha256"]
                totals = digest_descriptor(native_files["totals.txt"], digests["totals.txt"])
                stability = digest_descriptor(native_files["stability.txt"], digests["stability.txt"])
                check_raw_probe(totals, stability, sample, row["condition"])


def verify_input_snapshot(root, binding, request, sealed_mission):
    """Bind the worker manifest to the sealed mission and rehash the staged originals."""
    snapshot = binding["snapshot"]
    hashes = binding["input_hashes"]
    sealed_names = {"intent.yaml": "intent", "workbook.xlsx": "workbook",
                    "candidate.json": "candidate_manifest", "catalog": "catalog"}
    sealed = sealed_mission["source_hashes"]
    require(all(name in sealed and DIGEST.fullmatch(sealed[name]) and hashes.get(file) == sealed[name]
                for file, name in sealed_names.items()), "signed_sealed_source_hashes")
    arguments = request["arguments"]
    design = f'designs/{arguments["design_folder"]}'
    geometry = f'{design}/geometry/{arguments["candidate_revision"]}'
    expected = {f"{design}/{name}": hashes[name] for name in ("intent.yaml", "workbook.xlsx")}
    expected.update({f"{geometry}/{name}": digest for name, digest in hashes.items()
                     if name not in ("intent.yaml", "workbook.xlsx", "catalog")})
    require(all(snapshot.get(path) == digest for path, digest in expected.items()),
            "signed_input_snapshot_binding")
    catalog = {}
    for relative, expected_digest in snapshot.items():
        parts = relative.split("/")
        require(all(part and part not in (".", "..") and ":" not in part and chr(92) not in part for part in parts)
                and (relative.startswith("catalog/") or relative in expected), "signed_frozen_input_path")
        file = root.joinpath("inputs", *parts)
        require(file.is_file() and file.resolve() == file, "signed_frozen_input_file")
        with file.open("rb") as stream:
            require(file_digest(stream, "sha256").hexdigest() == expected_digest, "signed_frozen_input_digest")
        if parts[0] == "catalog":
            require(len(parts) == 2 and file.suffix == ".json", "signed_frozen_catalog_file")
            part = read_json(file)
            require(part["id"] == file.stem and part["id"] not in catalog, "signed_frozen_catalog_identity")
            catalog[part["id"]] = part
    require(catalog and json_fingerprint(catalog) == hashes["catalog"], "signed_frozen_catalog_digest")


def verify_worker_binding(identity, binding, preview, model_sha256, stock_sha256):
    solver = identity["solver"]
    require(DIGEST.fullmatch(model_sha256) and model_sha256 == binding["model"] == solver["model_sha256"],
            "signed_worker_model_digest")
    require(binding["native"]["avl"]["sha256"] == solver["solver"]["executable_sha256"] == stock_sha256,
            "signed_worker_avl_digest")
    require(solver["input_hashes"] == binding["input_hashes"] and identity["quantities"] == preview["thresholds"],
            "signed_worker_frozen_inputs")


def verify_cleanup_receipt(receipt, binding, queue, total):
    require(receipt["reservation"] == binding["reservation"]
            and receipt["controller_pid"] == binding["coordinator_pid"]
            and receipt["pool_created"] is True and receipt["cleanup_confirmed"] is True
            and receipt["failure"] is None and receipt["drain_failure"] is None,
            "signed_arm_pool_cleanup_receipt")
    require(receipt["pool_events"] == queue["pool"] and receipt["peak_rss_bytes"] == queue["peak_rss_bytes"]
            and any(event["event"] == "pool_cleanup" for event in receipt["pool_events"]),
            "signed_arm_pool_cleanup_binding")
    require(all(receipt["native_events"].get(event, 0) == total for event in ("native_started", "native_finished")),
            "signed_arm_cleanup_native_counts")


def verify_arm(root, arm, planned, scope, run_binding, bound_mission, common_sources, configurations, policies,
               *, model_sha256, stock_sha256, preview):
    arm_root = root / arm
    mission = read_json(arm_root / "mission.json")
    queue = read_json(arm_root / "queue.json")
    measurement = read_json(arm_root / "measurement.json")
    records = mission["records"]
    identity = mission["identity_data"]
    solver = identity["solver"]
    verify_worker_binding(identity, run_binding, preview, model_sha256, stock_sha256)
    require(mission["report"]["installation"] == preview["installation"], "signed_worker_frozen_installation")
    projected = read_json(arm_root / "projection.json")
    safe_json(projected)
    require(solver.get("optional_policy") == policies[arm] and measurement["binding"] == configurations[arm]
            and projected["binding"] == configurations[arm], "signed_installed_policy_binding")
    expected_roster = set(scope["cases"])
    require(len(expected_roster) == 72 and records.keys() == expected_roster
            and queue["evidence"].keys() == expected_roster, "signed_scope_closure")
    require(identity["mission"] == run_binding["mission_sha256"]
            and json_fingerprint(identity) == mission["identity"]
            and identity["solver"]["routine_policy"] == arm and measurement["binding"]["id"] == arm
            and DIGEST.fullmatch(measurement["binding"]["fingerprint"]), "signed_arm_binding")
    for role, row in records.items():
        case = planned[role]
        require(row["phase"] == case["category"] and row["mode"] == case["mode"]
                and row["condition"] == case["condition"] and row["dispatch_gap"] == case["gap"],
                "sealed_signed_physical_role")
    ceilings = scope["ceilings"][arm]
    allowance = queue["allowances"]
    require(ceilings.keys() == expected_roster and ceilings == allowance["avl_points_by_case"]
            and sum(ceilings.values()) == allowance["avl_points"] == measurement["starts_bound"] <= 720
            and allowance["avl_automatic_retries"] == 0, "signed_frozen_work_ceiling")
    events_path = arm_root / "events.jsonl"
    require(events_path.is_file() and events_path.resolve() == events_path, "signed_event_ledger_path")
    with events_path.open("rb") as stream:
        native = native_ledger((json.loads(line) for line in stream), ceilings,
                               worker_native_records(arm_root / "worker-events"))
    total = sum(map(len, native.values()))
    counts = measurement["counts"]["avl"]
    require(total == counts["native_attempts_started"] == counts["native_attempts_reaped"]
            == sum(row["counts"].get("process_starts", 0) for row in records.values()),
            "signed_measurement_ledger")
    verify_cleanup_receipt(read_json(arm_root / "pool-exit.json"), run_binding, queue, total)
    requirements = mission["report"]["requirements"]
    verify_case_objects(arm_root, queue["evidence"], records, scope["requested"], native, common_sources)
    verify_physical_travel(scope["requested"], records, common_sources, requirements["W4"], bound_mission)
    roll_rows, per_setting = audit_settings(records, scope["requested"], native, requirements["W4"], requirements["W5"])
    return dict(
        binding=measurement["binding"], starts=total, ceiling=allowance["avl_points"],
        classifications=dict(Counter(row["outcome"] for row in roll_rows.values())),
        roles=roll_rows, groups=per_setting, final_report=requirements["W5"],
    )


def compare_arms(left, right):
    role_changes = []
    fields = ("basis", "outcome", "assessment", "parent_supported", "unprobed_reason")
    require(left["roles"].keys() == right["roles"].keys(), "matched_signed_roles")
    for key, first in left["roles"].items():
        second = right["roles"][key]
        if any(first[field] != second[field] for field in fields):
            role_changes.append(dict(case_id=key, left={field: first[field] for field in fields},
                                     right={field: second[field] for field in fields}))
    governor_changes = []
    for first, second in zip(left["groups"], right["groups"], strict=True):
        setting = ("speed_m_s", "sign", "pitch_setting")
        require(all(first[field] == second[field] for field in setting), "matched_signed_groups")
        for basis in ("diagnostic", "qualified"):
            a, b = first[basis + "_ties"], second[basis + "_ties"]
            if a != b:
                governor_changes.append(dict({field: first[field] for field in setting},
                                             basis=basis, left=a, right=b))
    return dict(left=left["binding"]["id"], right=right["binding"]["id"],
                changed_roles=role_changes, changed_governors=governor_changes)


def audit(root, wing, git, model_sha256):
    from verify_seed_evidence import STOCK_AVL, configuration_pins

    require(root.is_absolute() and root.resolve(strict=True) == root, "private_run_directory")
    request, preview = read_seals(git, wing)
    planned = {row["case_id"]: row for row in preview["cases"]}
    binding = read_json(root / "binding.json")
    scope = read_json(root / "scope.json")
    require(binding["request"] == request and binding["mission_sha256"] == preview["plan_fingerprint_input"]["mission_sha256"],
            "sealed_nominal_declaration")
    safe_json(read_json(root / "compact.json"))
    mission = read_json(root / "bound_mission.json")
    require(json_fingerprint(mission) == binding["mission_sha256"], "signed_bound_mission_preimage")
    verify_input_snapshot(root, binding, request, mission)
    requested, closure, ceilings, common_sources = derive_scope(preview)
    require(sorted(requested) == scope["requested"] and sorted(closure) == scope["cases"]
            and ceilings == scope["ceilings"], "sealed_signed_scope_and_work")
    configurations, policies = configuration_pins(binding, preview)
    arms = {
        arm: verify_arm(root, arm, planned, scope, binding, mission, common_sources, configurations, policies,
                        model_sha256=model_sha256, stock_sha256=STOCK_AVL, preview=preview)
        for arm in ARMS
    }
    require(arms[ARMS[0]]["binding"] == preview["configuration"], "sealed_stock_direct_binding")
    pairs = [(ARMS[0], ARMS[1]), *((ARMS[1], arm) for arm in ARMS[2:])]
    return dict(schema="fw-m7-signed-audit-v1", wing=wing, mission_sha256=binding["mission_sha256"], arms=arms,
                comparisons=[compare_arms(arms[left], arms[right]) for left, right in pairs])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("wing", choices=("b06", "b19"))
    parser.add_argument("--git", default="git.exe")
    parser.add_argument("--model-sha256", required=True, help="Reviewed installed model digest")
    args = parser.parse_args()
    try:
        print(safe_json(audit(args.root, args.wing, args.git, args.model_sha256)))
    except ValueError as error:
        message = str(error)
        code = message if re.fullmatch("[a-z0-9_]+", message) else "invalid_evidence"
        parser.exit(2, f"Signed audit failed ({code}). Inspect the local private evidence.\n")
    except (OSError, KeyError, TypeError, IndexError):
        parser.exit(2, "Signed audit failed (missing_or_malformed_evidence). Inspect the local private evidence.\n")


if __name__ == "__main__":
    main()
