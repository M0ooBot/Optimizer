"""Cross-check the public K7 body-axis moment Y and scalar pitch residual."""

from collections import Counter
from hashlib import sha256
import json
from math import copysign
import re
import subprocess
from sys import float_info

from installed_cases import ARMS, ROOT, check


PREFLIGHT = "docs/studies/fw-integration/m7/recovery/b06-trial/preflight"
MOMENT = "b06-pitch-moment-duplicate"
SIGNED = "b06-signed-forces"
MOMENT_REV = "340db14587f8b051eaa501f1ff41b8a22d50040c"
SIGNED_REV = "7e28de1d134776ea96213fa7c0c933019bfc6cb9"
PROBE_COUNTS = {"parent-v1": 46, "parent-v2": 46, "edit-v2": 44}
CASE_ARMS = {"parent-v1": "v1", "parent-v2": "v2", "edit-v2": "edit"}
IDENTITY_FIELDS = (
    "revision", "configuration", "run_id", "result_sha256",
    "configuration_fingerprint", "plan_fingerprint", "model_sha256",
)
CASE_FIELDS = {
    "category": "category",
    "mode": "mode",
    "logical_support": "plan_support",
    "record_execution": "execution",
    "role_reason": "role_reason",
}
PITCH = "pitch_residual_nm"


def load_public():
    inputs = []
    for revision, name in ((MOMENT_REV, MOMENT), (SIGNED_REV, SIGNED)):
        manifest, rows = (
            subprocess.check_output(["git", "show", f"{revision}:{PREFLIGHT}/{name}.{ext}"], cwd=ROOT)
            for ext in ("json", "jsonl")
        )
        inputs.extend((json.loads(manifest), rows))
    return tuple(inputs)


def read_rows(manifest, raw, name, count):
    # The JSON integer spelling -0 can also carry a zero sign.
    def parse_integer(token):
        return -0.0 if token == "-0" else int(token)

    check(manifest["rows"] == dict(file=f"{name}.jsonl", count=count, sha256=sha256(raw).hexdigest()),
          f"{name} row binding")
    rows = [json.loads(line, parse_int=parse_integer) for line in raw.splitlines()]
    check(len(rows) == count, f"{name} row count")
    return rows


def check_manifests(moment, signed):
    check(moment["schema"] == "fw-k7-b06-pitch-moment-duplicate-public-v1"
          and signed["schema"] == "fw-k7-b06-signed-forces-public-v1", "extract schemas")
    check(moment["units"] == signed["units"][PITCH] == "N m"
          and moment["pitch_field"] == PITCH
          and moment["moment_field"] == "moment_body_nm[1]"
          and moment["moment_definition"] ==
          "Y component of aerodynamic plus thrust body-axis moment about the installed CG",
          "moment fields, frame or units")
    check(set(moment["runs"]) == set(CASE_ARMS)
          and set(signed["runs"]) == set(CASE_ARMS) | {"targeted-child"}, "run roster")
    for arm, tag in CASE_ARMS.items():
        identity = {field: signed["runs"][arm][field] for field in IDENTITY_FIELDS}
        revision, configuration, run, index, _ = ARMS[tag]
        check(moment["runs"][arm]["identity"] == identity
              and (identity["revision"], identity["configuration"], identity["run_id"], identity["result_sha256"])
              == (revision, configuration, f"fw_routine-{run}", index), f"{arm} saved identity")


def index_signed(rows):
    indexed = {}
    counts = Counter()
    for case in rows:
        arm, case_id = case["arm"], case["case_id"]
        if arm == "targeted-child":
            continue
        final = (arm, case_id, "final", None)
        check(arm in CASE_ARMS and final not in indexed, f"{final} signed row owner")
        record = case["record_pointer"]
        check(record is None or record == f"/mission_result/records/{case_id}",
              f"{final} signed record pointer")
        indexed[final] = (case, case, record)
        counts[arm, "final"] += 1
        for ordinal, attempt in enumerate(case.get("roll_attempts", [])):
            probe = (arm, case_id, "roll_probe", ordinal)
            pointer = f"/attempts/{ordinal}"
            check(case["category"] == "roll" and record is not None and attempt["state_pointer"] == pointer,
                  f"{probe} signed attempt pointer")
            indexed[probe] = (case, attempt, record + "/state" + pointer)
            counts[arm, "roll_probe"] += 1
    for arm, probes in PROBE_COUNTS.items():
        check(counts[arm, "final"] == 159 and counts[arm, "roll_probe"] == probes,
              f"{arm} signed inventory")
    return indexed


def sign(value):
    return "zero" if value == 0 else ("positive" if value > 0 else "negative")


def is_number(value):
    return type(value) in (int, float) and abs(value) <= float_info.max


def exact(left, right):
    return left == right and copysign(1, left) == copysign(1, right)


def check_values(row, source, key):
    pitch, moment = row[PITCH], row["moment_body_y_nm"]
    if PITCH not in source["fields"]:
        check(pitch is None and moment is None, f"{key} absent pair")
        flags = dict(coverage="neither", difference_nm=None, exact_match=None,
                     sign_match=None, signed_zero_match=None)
    else:
        scalar = source["fields"][PITCH]
        check(isinstance(scalar, dict) and scalar.get("field") == f"/{PITCH}"
              and all(is_number(value) for value in (scalar.get("value"), pitch, moment)),
              f"{key} malformed moment or scalar")
        check(exact(pitch, scalar["value"]), f"{key} signed scalar mismatch")
        check(exact(moment, pitch), f"{key} duplicate mismatch")
        flags = dict(coverage="both", difference_nm=0.0, exact_match=True,
                     sign_match=True, signed_zero_match=True if pitch == 0 else None)
    for field, value in flags.items():
        check(type(row[field]) is type(value) and row[field] == value, f"{key} {field}")


def check_row(row, case, source, pointer, key):
    check(all(row[field] == case[case_field] for field, case_field in CASE_FIELDS.items()),
          f"{key} case metadata")
    if row["kind"] == "final":
        pointer = pointer + "/state" if pointer is not None else None
        status = source["saved_status"]
    else:
        status = source["status"]
    check(row["source_pointer"] == pointer
          and row["support_state"] == status and row["gap"] == source["gap"], f"{key} state metadata")
    digest = row["observation_summary_sha256"]
    if pointer is None:
        check(digest is None and case["observation_summary_verified"] is None, f"{key} absent summary")
    else:
        check(case["observation_summary_verified"] is True and isinstance(digest, str)
              and re.fullmatch(r"[a-f0-9]{64}", digest), f"{key} summary binding")
    check_values(row, source, key)


def check_coverage(checked, manifest):
    for arm, probe_count in PROBE_COUNTS.items():
        coverage, signs, support = {}, {}, {}
        for kind, both, neither in (("final", 83, 76), ("roll_probe", probe_count, 0)):
            rows = [row for (owner, _, row_kind, _), row in checked.items() if owner == arm and row_kind == kind]
            coverage[kind] = dict(Counter(row["coverage"] for row in rows))
            check(coverage[kind] == ({"both": both, "neither": neither} if neither else {"both": both}),
                  f"{arm} {kind} moment inventory")
            paired = [row for row in rows if row["moment_body_y_nm"] is not None]
            signs[kind] = dict(Counter(sign(row["moment_body_y_nm"]) for row in paired))
            support[kind] = dict(Counter(row["support_state"] for row in paired))
        summary = manifest["runs"][arm]
        check(summary["coverage"] == coverage and summary["paired_moment_y_sign_counts"] == signs
              and summary["paired_support_status"] == support and summary["discrepancies"] == []
              and summary["maximum_duplicate_difference_nm"] == {"final": 0.0, "roll_probe": 0.0},
              f"{arm} moment summary")


def parent_bridge(checked, signed):
    result = {}
    zero_changes = {}
    for kind in ("final", "roll_probe"):
        parents = []
        for arm in ("parent-v1", "parent-v2"):
            parents.append({
                (case, ordinal): row["moment_body_y_nm"]
                for (owner, case, row_kind, ordinal), row in checked.items()
                if owner == arm and row_kind == kind and row["moment_body_y_nm"] is not None
            })
        left, right = parents
        pairs = left.keys() & right.keys()
        for case, ordinal in pairs:
            check(signed["parent-v1", case, kind, ordinal][0]["condition"]
                  == signed["parent-v2", case, kind, ordinal][0]["condition"],
                  f"{case} {kind} parent condition")
        values = [(left[key], right[key]) for key in pairs]
        result[kind] = dict(
            paired=len(pairs), left_only=len(left.keys() - right.keys()), right_only=len(right.keys() - left.keys()),
            maximum_absolute_difference_nm=max(abs(a - b) for a, b in values),
            sign_transitions=dict(Counter(f"{sign(a)} to {sign(b)}" for a, b in values)),
        )
        zero_changes[kind] = sum(a == b == 0 and not exact(a, b) for a, b in values)
    return result, zero_changes


def audit(moment_manifest, moment_raw, signed_manifest, signed_raw):
    check_manifests(moment_manifest, signed_manifest)
    signed = index_signed(read_rows(signed_manifest, signed_raw, SIGNED, 636))
    checked = {}
    for row in read_rows(moment_manifest, moment_raw, MOMENT, 613):
        ordinal = row["roll_probe_ordinal"]
        check(ordinal is None or type(ordinal) is int, "moment attempt ordinal type")
        key = (row["arm"], row["case_id"], row["kind"], ordinal)
        check(key in signed and key not in checked, f"{key} duplicate or unmatched moment row")
        check_row(row, *signed[key], key)
        checked[key] = row
    check(checked.keys() == signed.keys(), "moment row coverage")
    for (arm, case, kind, _), row in checked.items():
        if kind == "roll_probe":
            check(row["observation_summary_sha256"] == checked[arm, case, "final", None]["observation_summary_sha256"],
                  f"{arm} {case} probe summary digest")
    check_coverage(checked, moment_manifest)
    bridge, zero_changes = parent_bridge(checked, signed)
    check(bridge == moment_manifest["parent_v1_to_v2_moment_y"], "parent moment bridge summary")
    return dict(rows=len(checked), coverage={arm: moment_manifest["runs"][arm]["coverage"] for arm in CASE_ARMS},
                parent_v1_to_v2_moment_y=bridge, parent_signed_zero_changes=zero_changes)


if __name__ == "__main__":
    print(json.dumps(audit(*load_public()), indent=2, sort_keys=True))
