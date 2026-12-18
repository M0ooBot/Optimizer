"""Authenticate independent focused checkpoints before comparing registered public roles."""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
from math import hypot
from pathlib import Path
import re
import subprocess

import audit_signed as signed
from checkpoint_receipts import MEMORY_MIB, RESOURCE_POLICY, verify_pool_readback, verify_storage, verify_worker_pool
from native_check import ARMS, M9_REVISION, MANIFESTS, REPO, TIMING, read_seals
from projection import safe_json
from verify_seed_evidence import (
    DIGEST, STOCK_AVL, Objects, _native_totals, audit_configuration, body_axes, configuration_pins, contained,
    cross, fingerprint, json_bytes, minus, number, numeric, require, scale, selected_power, vector,
)


BASELINE = {
    "b06": "f04d0933a4c50f3be9670b53f9b4318ae5fd6c140d1f0630a4634d462b506a31",
    "b19": "582a09e0705d1cfa3f94dff008d53f5551f2dea597e900a38b22fae9973e5e83",
}
BASELINE_REVISION = "03e07f067ea4bbf5ce729cec59adb50289986c9c"
ATTEMPT_ID = re.compile(r"[a-f0-9]{32}\Z")
ATTEMPT_POINT = re.compile(r"[1-9][0-9]*\Z")
REJECT_CODE = re.compile(r"[a-z][a-z0-9_]{0,79}\Z")
METHOD_PAIRS = [(ARMS[0], ARMS[1]), *((ARMS[1], arm) for arm in ARMS[2:])]
HARNESS_SOURCES = frozenset(("native_check.py", "projection.py", "signed_admission.py",
                             "calibrate_signed_storage.py", "audit_signed.py"))
SIGNED_MARGIN_BASES = {
    ("analytical_stop", "empty_interval"),
    ("native_probe", "balanced"),
    ("native_probe", "native_balance_failure"),
}
INPUT_ERRORS = (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError, ArithmeticError,
                subprocess.SubprocessError)


def load(root, name):
    return json_bytes(contained(root, name).read_bytes())


def blob(git, revision, name, expected):
    data = subprocess.check_output([git, "show", f"{revision}:{name}"], cwd=REPO, stderr=subprocess.DEVNULL)
    require(sha256(data).hexdigest() == expected, "immutable_public_reference_digest")
    return data


def cold_baseline(git, wing):
    path = f"docs/studies/fw-integration/m7/recovery/replay-{wing}.json"
    baseline = json_bytes(blob(git, BASELINE_REVISION, path, BASELINE[wing]))
    cold, = [pair for pair in baseline["pairs"] if pair["round"] == "cold"]
    return dict(baseline, pairs=[cold])


def reduced_preview(git, wing):
    prefix = f"{TIMING}/{wing}/handoff"
    manifest = json_bytes(blob(git, M9_REVISION, prefix + "/manifest.json", MANIFESTS[wing]))
    name = "r/preview.json.gz"
    entry = manifest["files"][name]
    compressed = blob(git, M9_REVISION, f"{prefix}/{name}", entry["gzip_sha256"])
    decoded = gzip.decompress(compressed)
    require(len(compressed) == entry["gzip_bytes"] and len(decoded) == entry["bytes"]
            and sha256(decoded).hexdigest() == entry["sha256"], "historical_powered_preview_digest")
    return json_bytes(decoded)


def physical_cases(preview):
    return {row["case_id"]: row for row in preview["cases"]
            if row["category"] in ("static", "launch", "grid", "cruise", "fast", "roll")}


def sign_scope(wing, baseline, direct, reduced):
    require(baseline["workload"] == wing and len(baseline["pairs"]) == 1
            and baseline["pairs"][0]["round"] == "cold", "sealed_sign_pair")
    pairs = baseline["pairs"][0]["pitch_residual_crossings"]
    requested = {row["arms"]["d"]["case_id"] for row in pairs}
    require(len(requested) == len(pairs) == {"b06": 17, "b19": 16}[wing]
            and all(row["arms"]["d"]["case_id"] == row["arms"]["r"]["case_id"] for row in pairs),
            "sealed_sign_roles")
    by_direct, by_powered = physical_cases(direct), physical_cases(reduced)
    require(direct["configuration"]["id"] == ARMS[0] and reduced["configuration"]["id"] == "stock-reduced-v1"
            and by_direct.keys() == by_powered.keys(), "sealed_powered_reference_roster")
    pending, closure = sorted(requested), set(requested)
    for key in pending:
        require(key in by_direct and by_direct[key]["category"] in ("launch", "cruise", "fast", "grid"),
                "unbound_longitudinal_sign_role")
        first, second = by_direct[key], by_powered[key]
        require(all(first[field] == second[field] for field in ("category", "mode", "condition", "gap")),
                "historical_sign_role_condition")
        needed = set()
        for role in (first, second):
            needed.update(role["depends_on"])
            needed.update(item for item in (role["alias_of"], role["comparison_seed"]) if item is not None)
        pending.extend(sorted(needed - closure))
        closure.update(needed)
    ceilings = {
        arm: {key: (by_powered if arm in (ARMS[2], ARMS[4]) else by_direct)[key]["max_native_invocations"]
              for key in closure}
        for arm in ARMS
    }
    return requested, closure, ceilings, set()


def checkpoint_plan(root, metadata, known, group_sha, model_sha):
    request, preview, baseline, plan = known
    require(metadata["schema"] == "fw-m7-focused-checkpoint-plan-v1" and metadata["arm"] in ARMS
            and ATTEMPT_ID.fullmatch(metadata["attempt_id"])
            and metadata["worker_mission_run_id"] == f'focused-{metadata["attempt_id"]}', "checkpoint_identity")
    group = metadata["group"]
    require(metadata["group_sha256"] == group_sha and fingerprint(group) == group_sha, "checkpoint_group_pin")
    expectation = root / "group-expectation.json"
    if expectation.exists() or expectation.is_symlink():
        require(load(root, "group-expectation.json") == dict(expected_sha256=group_sha, actual_sha256=group_sha,
                                                              matches=True), "checkpoint_group_expectation")
    require(group["wing"] == metadata["wing"] == preview["revision"]
            and group["stage"] == metadata["stage"] == ("sign" if baseline else "signed"), "checkpoint_public_scope")
    timeout = metadata["timeout_s"]
    require(type(timeout) is int and 0 < timeout <= 5400 and group["timeout_s"] == timeout, "checkpoint_timeout")
    binding, mission, scope = (load(root, name) for name in ("binding.json", "bound_mission.json", "scope.json"))
    requested, closure, ceilings, _ = plan
    require(scope["requested"] == sorted(requested) and scope["cases"] == sorted(closure)
            and scope["ceilings"] == ceilings, "checkpoint_scope_or_case_limits")
    require(binding["request"] == request and binding["mission_sha256"] == group["mission_sha256"]
            == preview["plan_fingerprint_input"]["mission_sha256"] == fingerprint(mission), "checkpoint_mission_pin")
    require(binding["model"] == group["model_sha256"] == model_sha, "checkpoint_model_pin")
    require(binding["input_hashes"] == group["input_hashes"], "checkpoint_input_pin")
    for key, value in (
        ("request_sha256", request), ("scope_sha256", scope), ("snapshot_sha256", binding["snapshot"]),
        ("model_bindings_sha256", binding["models"]),
    ):
        require(group[key] == fingerprint(value), "checkpoint_binding_digest")
    require(metadata["holder_sha256"] == fingerprint(binding["reservation"]), "checkpoint_holder_receipt")
    harness = group["harness_sha256"]
    sources = HARNESS_SOURCES | ({"replay_baseline.py"} if baseline else set())
    require(harness.keys() == sources and all(DIGEST.fullmatch(value) for value in harness.values())
            and DIGEST.fullmatch(group["calibration_sha256"]), "checkpoint_procedure_pins")
    require(group["resource_policy"] == binding["resource_policy"] == RESOURCE_POLICY
            and binding["affinity"] == RESOURCE_POLICY["affinity"]
            and binding["memory_mib"] == MEMORY_MIB, "checkpoint_resource_policy")
    if baseline is None:
        require(group["baseline_sha256"] is None, "unexpected_sign_baseline")
    else:
        require(load(root, "baseline-sign-controls.json") == baseline
                and group["baseline_sha256"] == fingerprint(baseline), "checkpoint_sign_baseline")
    configurations, policies = configuration_pins(binding, preview)
    require(group["configurations"] == configurations
            and metadata["configuration"] == configurations[metadata["arm"]], "checkpoint_configuration_pins")
    signed.verify_input_snapshot(root, binding, request, mission)
    return binding, mission, scope, configurations, policies


def verify_objects(path, queue, records, native):
    objects = Objects(path)
    checked = set()
    summaries = {}
    for role, record in records.items():
        evidence = queue["evidence"]
        signed.bind_observation(role, records, evidence, objects.read, checked)
        index = evidence[role]
        starts = native.get(role, {})
        attempts = index["attempts"]
        require(not index["missing_native"] and set(attempts) == {str(point) for point in starts}
                and len(starts) == record["counts"].get("process_starts", 0)
                == record["counts"].get("operating_points", 0), "checkpoint_case_attempt_ledger")
        raw_only = []
        for point, attempt in attempts.items():
            require(ATTEMPT_POINT.fullmatch(point), "checkpoint_attempt_point")
            start = starts[int(point)]
            descriptors = attempt["native"]
            require(descriptors["commands.txt"]["sha256"] == start["command_sha256"]
                    and descriptors["airplane.avl"]["sha256"] == start["lattice_sha256"], "checkpoint_native_deck_pin")
            for descriptor in descriptors.values():
                objects.read(descriptor)
            states = attempt.get("states", ())
            if not states:
                raw_only.append(int(point))
            for descriptor in states:
                sample = json_bytes(objects.read(descriptor))
                avl = sample["avl"]
                require(sample["state_id"] == int(point) and
                        all(descriptors[name]["sha256"] == expected for name, expected in
                            (avl["source_sha256"] | avl["mesh"]["lattice_sha256"]).items()),
                        "checkpoint_native_state_pin")
            require(not states or start["point_returned"], "checkpoint_state_from_unreturned_native")
        summaries[role] = dict(raw_only=sorted(raw_only),
                               native_failed=sorted(point for point, start in starts.items() if not start["point_returned"]))
    remaining = {path.name for path in objects.root.iterdir()} - objects.checked
    require(not remaining, "checkpoint_unindexed_evidence")
    return objects, summaries


def sign_of(value):
    return (value > 0) - (value < 0)


def longitudinal(role, arm, record, index, native, objects, motor):
    if record["state"].get("state_id") is None:
        return dict(pitch_nm=None, basis="no_selected_state")
    require(record["execution"] == "dispatched" and index["case"] is not None, "sign_selected_dense_case")
    state = json_bytes(objects.read(index["case"]))["state"]
    point = state["state_id"]
    require(type(point) is int and point in native and native[point]["point_returned"], "sign_selected_native_point")
    captured = index["attempts"][str(point)]
    matches = [attempt for attempt in state["attempts"] if attempt.get("state_id") == point]
    require(len(matches) == 1 and bool(captured.get("states")), "sign_selected_attempt")
    snapshot = json_bytes(objects.read(captured["states"][-1]))
    for field in ("alpha_deg", "elevator_deg", "gamma_deg", "pitch_residual_nm", "thrust_n"):
        require(numeric(state[field]) and snapshot[field] == matches[0][field] == state[field], "sign_selected_value")
    condition = record["condition"]
    applied = selected_power(state, state["installed_propulsion"], condition, arm, matches[0])
    raw = {name: objects.read(captured["native"][name]) for name in ("totals.txt", "stability.txt")}
    native_point = _native_totals(raw["totals.txt"])
    require(_native_totals(raw["stability.txt"]) == native_point, "sign_native_totals_agreement")
    number(native_point["Alpha"], state["alpha_deg"], "sign_native_angle", tolerance=0.)
    number(native_point["pitch"], state["elevator_deg"], "sign_native_pitch", tolerance=0.)
    avl = state["avl"]
    require(avl == snapshot["avl"] and avl["axes"]["body"] == ["forward", "right", "down"]
            and avl["axes"]["geometry"] == ["aft", "right", "up"], "sign_native_axes_and_state")
    ref, cg = avl["reference"]["point_geometry_m"], condition["cg_xyz_m"]
    vector(avl["reference"]["actual_cg_geometry_m"], cg, "sign_actual_cg")
    vector([native_point[name] for name in ("Xref", "Yref", "Zref")], ref, "sign_raw_reference", tolerance=5e-5)
    dimensions = condition["reference"]
    for name, field in (("Sref", "area_m2"), ("Bref", "span_m"), ("Cref", "chord_m")):
        number(avl["reference"]["dimensions"][field], dimensions[field], "sign_saved_dimensions", tolerance=0.)
        number(native_point[name], dimensions[field], "sign_raw_dimensions", tolerance=5e-5)
    q_area = .5 * condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"]**2 * dimensions["area_m2"]
    force = scale(q_area, [native_point[field] for field in ("CXtot", "CYtot", "CZtot")])
    moment_at_cg = q_area * (dimensions["chord_m"] * native_point["Cmtot"]) + cross(body_axes(minus(ref, cg)), force)[1]
    number(moment_at_cg, avl["moment"]["body_about_cg_nm"][1], "sign_native_pitch_at_cg")
    axis, station = motor["thrust_axis_xyz"], motor["thrust_point_xyz_m"]
    installed = state["installed_propulsion"]
    vector(installed["thrust_axis_geometry"], axis, "sign_motor_axis")
    vector(installed["thrust_point_geometry_m"], station, "sign_motor_point")
    thrust = scale(applied["delivered_n"] / hypot(*axis), axis)
    torque = body_axes(cross(minus(station, cg), thrust))
    vector(body_axes(thrust), state["thrust_body_n"], "sign_applied_thrust")
    vector(torque, state["thrust_moment_body_nm"], "sign_applied_moment")
    pitch = state["pitch_residual_nm"]
    require(pitch == state["moment_body_nm"][1], "sign_duplicated_body_y")
    reconstructed = moment_at_cg + torque[1]
    number(reconstructed, pitch, "sign_reconstructed_pitch")
    require(sign_of(reconstructed) == sign_of(pitch), "sign_disagrees_with_reconstruction")
    return dict(pitch_nm=pitch, basis="selected_native")


def verify_worker_attempt(metadata, compact, indexed):
    identity = indexed["identity_data"]
    expected = f'focused-{metadata["attempt_id"]}'
    require(expected == metadata["worker_mission_run_id"] == compact["worker_mission_run_id"] == identity["run_id"]
            and fingerprint(identity) == indexed["identity"] == compact["worker_mission_identity"],
            "checkpoint_worker_attempt_binding")


def inspect_arm(root, metadata, known, group_sha, model_sha, calibration_raw=None):
    _, preview, baseline, plan = known
    requested, closure, ceilings, common = plan
    arm = metadata["arm"]
    arm_root = contained(root, arm, directory=True)
    binding, mission, scope, configurations, policies = checkpoint_plan(root, metadata, known, group_sha, model_sha)
    failure = root / "failure.txt"
    require(not failure.exists() and not failure.is_symlink(), "checkpoint_failed_attempt")
    compact = load(root, "compact.json")
    indexed, queue, measured, projection, receipt = (
        load(arm_root, name) for name in ("mission.json", "queue.json", "measurement.json", "projection.json", "pool-exit.json")
    )
    require(compact["schema"] == "fw-m7-focused-checkpoint-v1" and "comparisons" not in compact
            and compact["scope"] == "focused_bound_avl_cases"
            and all(compact[key] == metadata[key] for key in ("wing", "stage", "arm", "attempt_id", "group_sha256"))
            and compact["mission_sha256"] == binding["mission_sha256"] and compact["requested"] == sorted(requested)
            and set(compact["arms"]) == {arm}, "checkpoint_completion_receipt")
    verify_worker_attempt(metadata, compact, indexed)
    identity, records = indexed["identity_data"], indexed["records"]
    signed.verify_worker_binding(identity, binding, preview, model_sha, STOCK_AVL)
    require(identity["mission"] == binding["mission_sha256"]
            and indexed["report"]["installation"] == preview["installation"], "checkpoint_worker_mission")
    audit_configuration(arm, identity["solver"], measured, compact["arms"][arm], projection, configurations, policies)
    planned = physical_cases(preview)
    require(records.keys() == queue["evidence"].keys() == closure, "checkpoint_incomplete_case_roster")
    for role, row in records.items():
        declared = planned[role]
        require(row["id"] == role and row["phase"] == declared["category"] and row["mode"] == declared["mode"]
                and row["condition"] == declared["condition"] and row["dispatch_gap"] == declared["gap"],
                "checkpoint_frozen_case_role")
    allowance = queue["allowances"]
    caps = ceilings[arm]
    require(allowance["avl_points_by_case"] == caps and allowance["avl_automatic_retries"] == 0
            and allowance["avl_points"] == sum(caps.values()) == measured["starts_bound"], "checkpoint_native_cap")
    workers = signed.worker_native_records(contained(arm_root, "worker-events", directory=True))
    with contained(arm_root, "events.jsonl").open("rb") as stream:
        events = [json_bytes(line) for line in stream]
    native = signed.native_ledger(events, caps, workers)
    starts = sum(map(len, native.values()))
    require(all(measured["counts"]["avl"][key] == starts for key in ("native_attempts_started", "native_attempts_reaped")),
            "checkpoint_measured_attempts")
    signed.verify_cleanup_receipt(receipt, binding, queue, starts)
    resource, submit_times = verify_worker_pool(queue["pool"], native, caps, binding["resource_policy"],
                                                queue["peak_rss_bytes"], queue["coordinator_rss_bytes"], receipt)
    verify_pool_readback(arm_root, resource)
    storage = verify_storage(root, arm_root, metadata, preview, ceilings, events, submit_times, calibration_raw)
    objects, attempt_gaps = verify_objects(arm_root, queue, records, native)
    selected_gaps = {role: entry for role, entry in attempt_gaps.items() if entry["raw_only"] or entry["native_failed"]}
    summary = dict(binding=measured["binding"], starts=starts, attempt_gaps=selected_gaps,
                   resources=resource, storage=storage)
    if baseline is None:
        matrix = signed.verify_arm(root, arm, planned, scope, binding, mission, common, configurations, policies,
                                   model_sha256=model_sha, stock_sha256=STOCK_AVL, preview=preview)
        roles = matrix["roles"]
        unavailable = {role: row.get("unprobed_reason") or row["outcome"] for role, row in roles.items()
                       if not numeric(row["margin_deg"])}
        limitations = {role: authority_reason(row) for role, row in roles.items()
                       if row["assessment"] not in signed.QUALIFIED}
        return dict(summary, groups=matrix["groups"], roles=roles, unavailable_roles=unavailable,
                    authority_limitations=limitations)
    readings = {}
    for role in sorted(requested):
        try:
            readings[role] = longitudinal(role, arm, records[role], queue["evidence"][role],
                                           native.get(role, {}), objects, preview["installation"]["motor"])
        except INPUT_ERRORS as error:
            readings[role] = dict(pitch_nm=None, basis="rejected", reason=error_code(error))
    unavailable = {role: row["basis"] for role, row in readings.items() if row["pitch_nm"] is None}
    discrepancies = {role: row["reason"] for role, row in readings.items() if row["basis"] == "rejected"}
    return dict(summary, roles=readings, unavailable_roles=unavailable, discrepancies=discrepancies)


def error_code(error):
    message = str(error)
    return message if isinstance(error, ValueError) and REJECT_CODE.fullmatch(message) else "missing_or_malformed_evidence"


def authority_reason(row):
    return "no_parent_authority" if row["parent_supported"] is not True else "unresolved_requirement_assessment"


def signed_coverage(arms, roles):
    paired, unavailable, authority = [], {}, {}
    for role in sorted(roles):
        basis, absent, limitations = {}, {}, {}
        for arm in ARMS:
            row = arms[arm]["roles"].get(role)
            if row is None:
                absent[arm] = "absent"
                continue
            basis[arm] = (row["basis"], row["outcome"])
            if not numeric(row["margin_deg"]) or basis[arm] not in SIGNED_MARGIN_BASES:
                absent[arm] = row.get("unprobed_reason") or row["outcome"]
            if row["assessment"] not in signed.QUALIFIED:
                limitations[arm] = authority_reason(row)
        if limitations:
            authority[role] = limitations
        if absent:
            unavailable[role] = dict(missing_or_unmeasured=absent)
        elif len(set(basis.values())) != 1:
            unavailable[role] = dict(incompatible_margin_bases={
                arm: dict(basis=kind, outcome=outcome) for arm, (kind, outcome) in basis.items()
            })
        else:
            paired.append(role)
    return paired, unavailable, authority


def compare_signed(left, right, roles):
    compared = signed.compare_arms(left, right)
    deltas = []
    for role in roles:
        a, b = (arm["roles"][role] for arm in (left, right))
        if a["margin_deg"] != b["margin_deg"]:
            deltas.append(dict(role=role, basis=a["basis"], outcome=a["outcome"],
                               left_margin_deg=a["margin_deg"], right_margin_deg=b["margin_deg"]))
    return dict(compared, paired_margin_changes=deltas)


def compare_sign(arms, roles):
    output = []
    for left, right in METHOD_PAIRS:
        changes, missing, matched = [], {}, 0
        for role in sorted(roles):
            observations = {arm: arms[arm]["roles"].get(role) for arm in ARMS}
            unavailable = {arm: value["basis"] if value else "absent"
                           for arm, value in observations.items() if value is None or value["pitch_nm"] is None}
            if unavailable:
                missing[role] = unavailable
                continue
            a, b = (observations[arm]["pitch_nm"] for arm in (left, right))
            matched += 1
            if sign_of(a) != sign_of(b):
                changes.append(dict(role=role, left_pitch_nm=a, right_pitch_nm=b,
                                    kind="nonzero_crossing" if a and b else "transition_at_zero"))
        output.append(dict(left=left, right=right, matched_roles=matched, unavailable_roles=missing, changes=changes))
    return output


def gather(roots, known, group_sha, model_sha, stage, wing, calibration_raw=None):
    attempts, checkpoints, arms = [], [], {}
    seen, attempt_ids = Counter(), Counter()
    for ordinal, root in enumerate(roots, 1):
        result = dict(input_ordinal=ordinal, status="rejected")
        attempts.append(result)
        try:
            require(root.is_absolute() and root.resolve(strict=True) == root and root.is_dir(), "checkpoint_root_path")
            item = load(root, "checkpoint.json")
            arm = item["arm"]
            require(arm in ARMS, "unknown_checkpoint_arm")
            result["arm"] = arm
            seen[arm] += 1
            attempt_id = item["attempt_id"]
            require(ATTEMPT_ID.fullmatch(attempt_id), "invalid_checkpoint_attempt")
            attempt_ids[attempt_id] += 1
            checkpoints.append((root, item, result))
        except INPUT_ERRORS as error:
            result["reason"] = error_code(error)

    for root, item, result in checkpoints:
        arm = item["arm"]
        try:
            require(seen[arm] == 1, "duplicate_checkpoint_arm")
            require(attempt_ids[item["attempt_id"]] == 1, "duplicate_checkpoint_attempt")
            arms[arm] = inspect_arm(root, item, known, group_sha, model_sha, calibration_raw)
            result["status"] = "authenticated"
        except INPUT_ERRORS as error:
            result["reason"] = error_code(error)
            if result["reason"] == "checkpoint_failed_attempt":
                result["status"] = "failed"
    for row in attempts:
        if row.get("arm") and seen[row["arm"]] > 1:
            row["reason"] = "duplicate_checkpoint_arm"

    complete = set(arms) == set(ARMS) and all(row["status"] == "authenticated" for row in attempts)
    requested = known[3][0]
    accounted = sorted(requested) if complete else []
    comparisons, paired, unavailable, authority = [], [], {}, {}
    if complete and stage == "signed":
        paired, unavailable, authority = signed_coverage(arms, accounted)
        comparisons = [compare_signed(arms[left], arms[right], paired) for left, right in METHOD_PAIRS]
    elif complete:
        comparisons = compare_sign(arms, requested)
        unavailable = comparisons[0]["unavailable_roles"]
        paired = sorted(requested - unavailable.keys())
    return dict(schema="fw-m7-checkpoint-audit-v1", wing=wing, stage=stage, group_sha256=group_sha,
                complete_group=complete, attempts=attempts, arms=arms,
                absent_arms=[arm for arm in ARMS if arm not in seen],
                rejected_arms=[arm for arm in ARMS if arm in seen and arm not in arms],
                requested=sorted(requested), accounted_roles=accounted, paired_roles=paired,
                unavailable_roles=unavailable, authority_limitations=authority, comparisons=comparisons)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wing", choices=tuple(BASELINE))
    parser.add_argument("stage", choices=("sign", "signed"))
    parser.add_argument("checkpoints", nargs="+", type=Path)
    parser.add_argument("--git", default="git.exe")
    parser.add_argument("--group-sha256", required=True)
    parser.add_argument("--model-sha256", required=True)
    parser.add_argument("--calibration", type=Path, help="Exact approved calibration bytes if noncanonical")
    args = parser.parse_args()
    try:
        require(DIGEST.fullmatch(args.group_sha256) and DIGEST.fullmatch(args.model_sha256), "reviewed_checkpoint_pins")
        request, preview = read_seals(args.git, args.wing)
        baseline = cold_baseline(args.git, args.wing) if args.stage == "sign" else None
        plan = (sign_scope(args.wing, baseline, preview, reduced_preview(args.git, args.wing)) if baseline
                else signed.derive_scope(preview))
        calibration = args.calibration
        raw = None
        if calibration is not None:
            require(calibration.is_absolute() and calibration.resolve(strict=True) == calibration and calibration.is_file()
                    and 0 < calibration.stat().st_size <= 65536, "checkpoint_calibration_path")
            raw = calibration.read_bytes()
        report = gather(args.checkpoints, (request, preview, baseline, plan), args.group_sha256, args.model_sha256,
                        args.stage, args.wing, raw)
        print(safe_json(report))
        return 0 if report["complete_group"] else 2
    except INPUT_ERRORS as error:
        parser.exit(2, f"Checkpoint verification failed ({error_code(error)}).\n")


if __name__ == "__main__":
    raise SystemExit(main())
