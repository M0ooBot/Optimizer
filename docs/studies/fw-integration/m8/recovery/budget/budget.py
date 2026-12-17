"""M8 public-only budget arithmetic. No solver, custody probe or dispatch."""
import argparse
import hashlib
import json
import math
import re
import statistics
import subprocess
from pathlib import Path

MISSION_S = 90 * 60
HOST_S = 24 * 3600
MINIMUM_DESIGNS = 12
REVIEW_EDITS = 1
ROLES = ("D", "R", "F")
M9_REVISION = "c75f42c2c4dd945723effd5b9b3b6c64c5b7a6e5"
M9_REPORTS = {
    "b19": "159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce",
    "b06": "dea6e2890ef700e6163491c408e384260eaa50d0963111cf93181224f4dedfbd",
    "constrained": "a84a33529efb3e160d13a7ed74302ca37f69c3c291bd9e869cb7403daac0968c",
}
INDEX_BYTES = {
    "b19": {"D": 13_679_916, "R": 12_379_559},
    "b06": {"D": 5_960_509, "R": 5_549_064},
}


def report_bytes(campaign):
    path = f"docs/studies/fw-integration/m9/timing/{campaign}/report.json"
    return subprocess.check_output(
        ["git", "cat-file", "blob", f"{M9_REVISION}:{path}"],
        cwd=Path(__file__).resolve().parent,
    )


def historical():
    result = {}
    for campaign, expected_sha in M9_REPORTS.items():
        raw = report_bytes(campaign)
        if hashlib.sha256(raw).hexdigest() != expected_sha:
            raise ValueError(f"{campaign} report digest mismatch")
        report = json.loads(raw)
        cold = {}
        warm = {arm: [] for arm in ("D", "R")}
        for attempt in report["attempts"]:
            arm = attempt["arm"].upper()
            seconds = attempt["client"]["response_s"]
            if attempt["round"] == "cold":
                cold[arm] = seconds
            else:
                warm[arm].append(seconds)
        highest = {arm: max([cold[arm], *warm[arm]]) for arm in cold}
        row = {
            "report_sha256": expected_sha,
            "cold_response_s": cold,
            "longest_observed_response_s": highest,
            "observed_mission_limit_ok": all(s <= MISSION_S for s in highest.values()),
            "qualifying_warm_pairs": report["usable_warm_pairs"],
            "budget_evidence": False,
        }
        if campaign in INDEX_BYTES:
            median = {arm: statistics.median(samples) for arm, samples in warm.items()}
            row["warm_median_response_s"] = median
            row["scenarios"] = {
                label: {
                    "requests": 2 * count,
                    "response_host_hours": round(
                        (sum(cold.values()) + (count - 1) * sum(median.values())) / 3600, 2
                    ),
                }
                for label, count in (
                    ("designs_only", MINIMUM_DESIGNS),
                    ("with_exact_review_edit", MINIMUM_DESIGNS + REVIEW_EDITS),
                    ("with_additional_parent_if_required", MINIMUM_DESIGNS + REVIEW_EDITS + 1),
                )
            }
            row["saved_index_gzip_bytes_four_per_arm"] = INDEX_BYTES[campaign]
        result[campaign] = row
    return result


def measure(values, key, *, integer=False, minimum=1):
    value = values.get(key)
    types = (int,) if integer else (int, float)
    if type(value) not in types or (type(value) is float and not math.isfinite(value)) or value < minimum:
        raise ValueError(f"{key} must be a number of at least {minimum}")
    return value


def digest(values, key):
    value = values.get(key)
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError(f"{key} requires a public SHA-256")
    return value


def require_object(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def unique_json_object(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"duplicate JSON key: {key}")
        values[key] = value
    return values


def finite_json_float(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(f"nonfinite JSON number: {token}")
    return value


def read_public_plan(raw):
    return json.loads(
        raw,
        object_pairs_hook=unique_json_object,
        parse_constant=finite_json_float,
        parse_float=finite_json_float,
    )


def corrected(plan):
    """Compute budget checks for independently reviewed public TIMED 2 inputs."""
    require_object(plan, "public plan")
    if plan.get("evidence") != "public-timed-2":
        raise ValueError("corrected budgeting requires public TIMED 2 evidence")
    evidence_bindings = {
        field: digest(plan, field)
        for field in (
            "candidate_binding_sha256",
            "timed_2_sha256",
            "independent_budget_review_sha256",
        )
    }
    bindings = require_object(plan.get("role_bindings"), "role_bindings")
    if set(bindings) != set(ROLES):
        raise ValueError("provide bindings for all D/R/F roles")
    retained = {}
    role_map = {}
    for role in ROLES:
        binding = digest(bindings, role)
        role_map[role] = retained.setdefault(binding, role)
    if len(retained) < len(ROLES):
        digest(plan, "collapse_evidence_sha256")
    arms = require_object(plan.get("arms"), "arms")
    if set(arms) != set(retained.values()):
        raise ValueError("provide measurements for every distinct execution")
    designs = measure(plan, "registered_designs", integer=True, minimum=MINIMUM_DESIGNS)
    extra_parents = measure(plan, "extra_review_parents", integer=True, minimum=0)
    attempts = designs + REVIEW_EDITS + extra_parents

    per_arm = {}
    for role, arm in arms.items():
        require_object(arm, f"{role} measurements")
        digest(arm, "measurement_sha256")
        if arm.get("receipt_clock") != "submission_to_final_structured_response":
            raise ValueError(f"{role} requires the final client receipt clock")
        if arm.get("archive_scope") != "complete":
            raise ValueError(f"{role} requires compressed complete evidence")
        cold = measure(arm, "cold_receipt_s", minimum=0.001)
        warm = measure(arm, "longest_warm_receipt_s", minimum=0.001)
        cold_count = measure(arm, "cold_requests", integer=True)
        if cold_count > attempts:
            raise ValueError(f"{role} cold count exceeds first attempts")
        repeat_count = measure(arm, "contingency_repeat_slots", integer=True, minimum=0)
        if repeat_count > attempts:
            raise ValueError(f"{role} repeat slots exceed first attempts")
        archive_bytes = measure(arm, "largest_compressed_archive_bytes", integer=True)
        per_arm[role] = {
            "first_attempts": attempts,
            "contingency_repeat_slots": repeat_count,
            "mission_limit_ok": max(cold, warm) <= MISSION_S,
            "receipt_host_s": cold_count * cold + (attempts - cold_count) * warm,
            "repeat_host_s": repeat_count * MISSION_S,
            "compressed_evidence_bytes": (attempts + repeat_count) * archive_bytes,
        }

    overhead = {
        field: measure(plan, field)
        for field in ("setup_s", "independent_checks_s", "verification_s", "contingency_s")
    }
    total_s = sum(arm["receipt_host_s"] + arm["repeat_host_s"] for arm in per_arm.values())
    total_s += sum(overhead.values())
    compressed_bytes = sum(arm["compressed_evidence_bytes"] for arm in per_arm.values())
    compressed_bytes += measure(plan, "other_compressed_evidence_bytes", integer=True)
    scratch = measure(plan, "peak_live_scratch_bytes", integer=True)
    reserve = measure(plan, "host_reserve_bytes", integer=True)
    required_bytes = 2 * compressed_bytes + scratch + reserve

    storage = require_object(plan.get("storage"), "storage")
    if storage.get("path_kind") != "isolated_encrypted":
        raise ValueError("budget credit requires an isolated encrypted path")
    custody_field = "public_dummy_custody_recovery_sha256"
    evidence_bindings[custody_field] = digest(storage, custody_field)
    if storage.get("verification") != "independent_public_dummy_pass":
        raise ValueError("budget credit requires independent public dummy verification")
    available = min(
        measure(storage, "protected_free_bytes", integer=True),
        measure(storage, "physical_backing_free_bytes", integer=True),
    )
    return {
        "result_scope": "arithmetic_on_supplied_inputs",
        "evidence_authenticated": False,
        "readiness_assessed": False,
        "supplied_evidence_bindings": evidence_bindings,
        "role_to_execution": role_map,
        "registered_designs": designs,
        "exact_review_edits": REVIEW_EDITS,
        "extra_review_parents": extra_parents,
        "per_arm": per_arm,
        "total_first_attempts": attempts * len(per_arm),
        "overhead_s": overhead,
        "mission_limits_ok": all(arm["mission_limit_ok"] for arm in per_arm.values()),
        "total_host_s": total_s,
        "host_time_limit_ok": total_s <= HOST_S,
        "compressed_evidence_bytes": compressed_bytes,
        "peak_live_scratch_bytes": scratch,
        "host_reserve_bytes": reserve,
        "required_storage_bytes": required_bytes,
        "available_storage_bytes": available,
        "storage_capacity_scope": "supplied_protected_and_physical_backing_capacity_pair",
        "storage_capacity_ok": available >= required_bytes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_plan", nargs="?", type=Path, help="omit for pinned historical scenarios")
    args = parser.parse_args()
    try:
        if args.public_plan:
            raw = args.public_plan.read_bytes()
            output = corrected(read_public_plan(raw.decode("utf-8")))
            output["input_sha256"] = hashlib.sha256(raw).hexdigest()
        else:
            output = historical()
        serialized = json.dumps(output, indent=2, allow_nan=False)
    except (KeyError, TypeError, ValueError, OverflowError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(serialized)


if __name__ == "__main__":
    main()
