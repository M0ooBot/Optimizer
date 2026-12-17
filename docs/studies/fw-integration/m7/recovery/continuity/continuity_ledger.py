"""Join sealed historical pitch roles to authenticated public sign summaries."""

import argparse
import hashlib
import json
import math
import os
import re
import stat
import subprocess
from pathlib import Path


REPO = Path(__file__).resolve().parents[6]
RECOVERY = "docs/studies/fw-integration/m7/recovery"
REPLAY_REVISION = "03e07f067ea4bbf5ce729cec59adb50289986c9c"
READER_REVISION = "3629f6b02afb5846f3f753af6d540ef725d36c4c"
RUNNER_REVISION = "5e0af916fde934487e6bd1e3f723a858cf7ef325"
M9_REVISION = "13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53"
BASELINES = {
    "b06": (17, "f04d0933a4c50f3be9670b53f9b4318ae5fd6c140d1f0630a4634d462b506a31"),
    "b19": (16, "582a09e0705d1cfa3f94dff008d53f5551f2dea597e900a38b22fae9973e5e83"),
}
REGISTERED_GROUPS = {
    "b06": "2e8f91a13339308ab8240496336d3780393e1509b4ca8aacd4761410313f121a",
}
ARMS = ("stock-direct-v1", "stock-direct-v2", "stock-powered-v2", "stock-roll-v2", "stock-reduced-v2")
CONTRASTS = ((ARMS[0], ARMS[1]), *((ARMS[1], arm) for arm in ARMS[2:]))
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
SHA256 = re.compile(r"[0-9a-f]{64}")
REASON = re.compile(r"[a-z][a-z0-9_]{0,79}")
MAX_REPORT_BYTES = 256 * 1024


def require(condition, code):
    if not condition:
        raise ValueError(code)


def digest(value):
    require(isinstance(value, str) and SHA256.fullmatch(value), "invalid_digest")
    return value


def read_pinned(raw, expected):
    require(hashlib.sha256(raw).hexdigest() == digest(expected), "source_digest_mismatch")

    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate_json_key")
            result[key] = value
        return result

    def invalid_number(_):
        raise ValueError("invalid_json_number")

    return json.loads(raw, object_pairs_hook=unique_keys, parse_constant=invalid_number)


def number(value):
    require(type(value) in (float, int) and math.isfinite(value), "invalid_pitch_number")
    return value


def sign(value):
    return (value > 0) - (value < 0)


def change_kind(left, right):
    if sign(left) == sign(right):
        return "same_sign"
    return "nonzero_crossing" if left and right else "transition_at_zero"


def pitch(value):
    value = number(value)
    return dict(pitch_nm=value, sign=sign(value))


def pitch_delta(left, right):
    delta = number(right - left)
    return dict(left_pitch_nm=left, right_pitch_nm=right, delta_nm=delta,
                absolute_delta_nm=abs(delta), sign_change=change_kind(left, right))


def physical_case_id(role):
    day, mass = role["day"], role["mass_case"]
    phase, label, placement = role["phase"], role["role"], role["placement"]
    mode, speed = role["power_mode"], number(role["speed_m_s"])
    require(set(role) == {"day", "mass_case", "phase", "role", "placement", "power_mode", "speed_m_s"}
            and day in ("warm", "design") and mass in ("low", "expected", "high")
            and mode in ("level", "steady", "full"), "historical_physical_role")
    prefix = f"{day}-{mass}.{phase}"
    if phase == "launch":
        require(placement == "pack_forward" and {"initial": 8, "established": 10}.get(label) == speed,
                "historical_launch_condition")
        return f"{prefix}.{label}.{mode}"
    if phase == "cruise":
        require(label == "cruise" and placement in ("pack_forward", "pack_aft") and speed == 12,
                "historical_cruise_condition")
        return f"{prefix}.{placement}.{mode}"
    require(phase == label == "fast" and placement == "pack_aft" and speed == 16, "historical_fast_condition")
    return f"{prefix}.{mode}"


def historical_rows(wing, baseline, expected_count):
    require(baseline["schema"] == "fw-m7-recovery-public-baseline-v1" and baseline["workload"] == wing
            and baseline["m9_revision"] == M9_REVISION
            and baseline["methods"] == {"d": ARMS[0], "r": "stock-reduced-v1"}, "historical_identity")
    require(tuple(pair["round"] for pair in baseline["pairs"]) == ROUNDS, "historical_rounds")
    rows, provenance = {}, {}
    for pair in baseline["pairs"]:
        round_name = pair["round"]
        require(pair["body_y_counted_with_pitch"] is True and set(pair["arms"]) == {"d", "r"},
                "historical_moment_identity")
        provenance[round_name] = {arm: digest(pair["arms"][key]["saved_result_sha256"])
                                  for arm, key in ((ARMS[0], "d"), ("stock-reduced-v1", "r"))}
        seen = set()
        for item in pair["pitch_residual_crossings"]:
            condition = item["role"]
            case = physical_case_id(condition)
            require(case not in seen and set(item["arms"]) == {"d", "r"}, "historical_duplicate_or_swapped_case")
            seen.add(case)
            observations = {}
            for arm, key in ((ARMS[0], "d"), ("stock-reduced-v1", "r")):
                evidence = item["arms"][key]
                require(evidence["case_id"] == case, "historical_case_rebound")
                observations[arm] = pitch(evidence["pitch_residual_nm"]) | {
                    "dense_case_sha256": digest(evidence["dense_case_sha256"]),
                    "observation_sha256": digest(evidence["observation_sha256"]),
                }
            delta = pitch_delta(observations[ARMS[0]]["pitch_nm"], observations["stock-reduced-v1"]["pitch_nm"])
            require(delta["sign_change"] == "nonzero_crossing", "historical_crossing_missing")
            if round_name == "cold":
                rows[case] = dict(physical_role=condition, historical={})
            require(case in rows and rows[case]["physical_role"] == condition, "historical_role_rebound")
            rows[case]["historical"][round_name] = dict(observations=observations, comparison=delta)
        require(len(seen) == expected_count and seen == rows.keys(), "historical_role_roster")
    return rows, provenance


def safe_count(value):
    require(type(value) is int and value >= 0, "invalid_attempt_count")
    return value


def focus_observations(arm, summary, roles):
    binding = summary["binding"]
    require(binding["id"] == arm, "focused_arm_rebound")
    require(set(summary["roles"]) == roles, "focused_arm_role_roster")
    unavailable, discrepancies, observations = {}, {}, {}
    for role, entry in summary["roles"].items():
        value, basis = entry["pitch_nm"], entry["basis"]
        if basis == "selected_native":
            require(set(entry) == {"pitch_nm", "basis"}, "focused_selected_pitch_shape")
            observations[role] = pitch(value) | {"basis": basis}
            continue
        require(value is None and basis in ("no_selected_state", "rejected"), "focused_unavailable_pitch")
        observations[role] = dict(pitch_nm=None, sign=None, basis=basis)
        unavailable[role] = basis
        if basis == "rejected":
            reason = entry["reason"]
            require(set(entry) == {"pitch_nm", "basis", "reason"} and isinstance(reason, str)
                    and REASON.fullmatch(reason), "focused_rejection_reason")
            discrepancies[role] = reason
            observations[role]["reason"] = reason
        else:
            require(set(entry) == {"pitch_nm", "basis"}, "focused_missing_pitch_shape")
    require(summary["unavailable_roles"] == unavailable and summary["discrepancies"] == discrepancies,
            "focused_disposition_mismatch")
    for role in set(summary["attempt_gaps"]) & roles:
        gap = summary["attempt_gaps"][role]
        require(set(gap) == {"raw_only", "native_failed"}, "focused_attempt_gap_shape")
        result = {}
        for name, points in gap.items():
            require(isinstance(points, list) and all(safe_count(point) > 0 for point in points)
                    and sorted(set(points)) == points, "focused_attempt_gap_points")
            result[name] = points
        observations[role]["attempt_gaps"] = result
    return observations, dict(fingerprint=digest(binding["fingerprint"]), starts=safe_count(summary["starts"]))


def authenticated_focus(wing, report, group_sha256, roles):
    require(report["complete_group"] is True, "focused_group_incomplete")
    require(report["schema"] == "fw-m7-checkpoint-audit-v1" and report["stage"] == "sign" and report["wing"] == wing
            and report["group_sha256"] == digest(group_sha256) == REGISTERED_GROUPS.get(wing, group_sha256),
            "focused_group_identity")
    require(report["absent_arms"] == report["rejected_arms"] == [] and report["authority_limitations"] == {}
            and set(report["arms"]) == set(ARMS), "focused_arm_roster")
    attempts = report["attempts"]
    require(len(attempts) == len(ARMS) and all(row["status"] == "authenticated" for row in attempts)
            and {row["arm"] for row in attempts} == set(ARMS)
            and [safe_count(row["input_ordinal"]) for row in attempts] == list(range(1, len(ARMS) + 1)),
            "focused_attempt_roster")
    require(report["requested"] == report["accounted_roles"] == sorted(roles), "focused_group_role_roster")
    observations, bindings = {}, {}
    for arm in ARMS:
        observations[arm], bindings[arm] = focus_observations(arm, report["arms"][arm], roles)
    require(len({row["fingerprint"] for row in bindings.values()}) == len(ARMS), "focused_duplicate_arm_binding")
    unavailable = {}
    for role in sorted(roles):
        gaps = {arm: observations[arm][role]["basis"] for arm in ARMS if observations[arm][role]["pitch_nm"] is None}
        if gaps:
            unavailable[role] = gaps
    common = sorted(roles - unavailable.keys())
    require(report["unavailable_roles"] == unavailable and report["paired_roles"] == common,
            "focused_common_mask")
    expected = []
    for left, right in CONTRASTS:
        changes = []
        for role in common:
            a, b = (observations[arm][role]["pitch_nm"] for arm in (left, right))
            kind = change_kind(a, b)
            if kind != "same_sign":
                changes.append(dict(role=role, left_pitch_nm=a, right_pitch_nm=b, kind=kind))
        expected.append(dict(left=left, right=right, matched_roles=len(common), unavailable_roles=unavailable,
                             changes=changes))
    require(report["comparisons"] == expected, "focused_published_comparisons_mismatch")
    return observations, bindings, common, unavailable


def maxima(deltas):
    if not deltas:
        return None
    largest = max(row["absolute_delta_nm"] for row in deltas.values())
    return dict(absolute_delta_nm=largest,
                ties={role: row for role, row in deltas.items() if row["absolute_delta_nm"] == largest})


def focus_ledger(rows, common):
    contrasts = []
    for left, right in CONTRASTS:
        deltas, gaps = {}, {}
        for role, row in rows.items():
            reads = row["focused_stock"]["observations"]
            missing = {arm: reads[arm]["basis"] for arm in (left, right) if reads[arm]["pitch_nm"] is None}
            if missing:
                gaps[role] = missing
                continue
            deltas[role] = pitch_delta(reads[left]["pitch_nm"], reads[right]["pitch_nm"])
        contrasts.append(dict(left=left, right=right, common_five_arm_roles=common, comparable_roles=sorted(deltas),
                              outside_common_mask=sorted(deltas.keys() - set(common)), unavailable_roles=gaps,
                              paired_deltas=deltas, maximum=maxima(deltas)))
    return contrasts


def wing_ledger(wing, baseline_raw, focused):
    count, replay_sha = BASELINES[wing]
    baseline = read_pinned(baseline_raw, replay_sha)
    rows, saved = historical_rows(wing, baseline, count)
    rows = dict(sorted(rows.items()))
    for row in rows.values():
        row["installed_stock"] = dict(status="pending_full_screens")
        row["installed_d_ad"] = dict(status="pending_corrected_installed_comparison")
        row["focused_stock"] = dict(status="pending_authenticated_group")
    result = dict(
        historical_replay_sha256=replay_sha, historical_saved_results=saved,
        historical_maximum_by_round={
            round_name: maxima({role: row["historical"][round_name]["comparison"] for role, row in rows.items()})
            for round_name in ROUNDS
        },
        focused_stock=dict(status="pending_authenticated_group"), roles=rows,
    )
    if focused is not None:
        raw, group_sha, report_sha = focused
        report = read_pinned(raw, report_sha)
        observed, bindings, common, unavailable = authenticated_focus(wing, report, group_sha, set(rows))
        control, control_gaps = {}, {}
        for role, row in rows.items():
            readings = {arm: observed[arm][role] for arm in ARMS}
            row["focused_stock"] = dict(status="authenticated_group", observations=readings)
            fresh = readings[ARMS[0]]["pitch_nm"]
            if fresh is not None:
                original = row["historical"]["cold"]["observations"][ARMS[0]]["pitch_nm"]
                control[role] = pitch_delta(original, fresh)
            else:
                control_gaps[role] = readings[ARMS[0]]["basis"]
        result["focused_stock"] = dict(
            status="authenticated_group", report_sha256=report_sha, group_sha256=group_sha,
            arm_bindings=bindings, common_five_arm_roles=common, common_unavailable_roles=unavailable,
            contrasts=focus_ledger(rows, common),
            historical_cold_direct_v1_to_focused_direct_v1=dict(
                paired_deltas=control, unavailable_roles=control_gaps, maximum=maxima(control),
            ),
        )
    return result


def baseline_bytes(git, wing):
    path = f"{RECOVERY}/replay-{wing}.json"
    return subprocess.check_output([git, "show", f"{REPLAY_REVISION}:{path}"], cwd=REPO, stderr=subprocess.DEVNULL)


def report_bytes(path):
    source = Path(path)
    observed = source.lstat()
    require(stat.S_ISREG(observed.st_mode), "focused_report_regular_file")
    # A replacement FIFO must not block before the descriptor can be checked.
    guard_flags = getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    with open(source, "rb", opener=lambda name, flags: os.open(name, flags | guard_flags)) as stream:
        opened = os.fstat(stream.fileno())
        require(stat.S_ISREG(opened.st_mode) and os.path.samestat(observed, opened), "focused_report_regular_file")
        raw = stream.read(MAX_REPORT_BYTES + 1)
    require(0 < len(raw) <= MAX_REPORT_BYTES, "focused_report_size")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git", default="git")
    for wing in BASELINES:
        parser.add_argument(f"--{wing}", nargs=3, metavar=("REPORT", "GROUP_SHA256", "REPORT_SHA256"))
    args = parser.parse_args()
    try:
        wings = {}
        for wing in BASELINES:
            supplied = getattr(args, wing)
            focused = (report_bytes(supplied[0]), supplied[1], supplied[2]) if supplied is not None else None
            wings[wing] = wing_ledger(wing, baseline_bytes(args.git, wing), focused)
        groups = [entry["focused_stock"]["group_sha256"] for entry in wings.values()
                  if entry["focused_stock"]["status"] == "authenticated_group"]
        require(len(groups) == len(set(groups)), "focused_group_reused_across_wings")
        output = dict(schema="fw-m7-pitch-continuity-v1", historical_replay_revision=REPLAY_REVISION,
                      historical_m9_revision=M9_REVISION, focused_runner_revision=RUNNER_REVISION,
                      focused_reader_revision=READER_REVISION, physical_component="pitch_residual_body_y_nm",
                      body_y_alias_counted_once=True, wings=wings)
        print(json.dumps(output, sort_keys=True, allow_nan=False, separators=(",", ":")))
    except (ValueError, OSError, KeyError, TypeError, AttributeError, ArithmeticError, subprocess.SubprocessError) as error:
        reason = str(error)
        safe_reason = reason if isinstance(error, ValueError) and REASON.fullmatch(reason) else "malformed_or_unreadable_input"
        parser.exit(2, f"Continuity verification failed ({safe_reason}).\n")


if __name__ == "__main__":
    main()
