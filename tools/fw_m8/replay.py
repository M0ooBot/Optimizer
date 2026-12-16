"""Write a deterministic report for the public M8, solver-free controls."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from tools.fw_m8.physics import (
    M3, M3_SHA256, M4_SHA256, MISSION, MISSION_SHA256, audit_bare, audit_public_cruise,
    bare_capture, digest, read_public_mission,
)
from tools.fw_m8.roster import enumerate_roster
from tools.fw_m8.scoring import (
    Axes, Band, Constraint, DecisionKey, ExpectedDecision, GroupKey, PairPolicy,
    RawDecision, Rule, VariantEvidence, compare_arms, decide_pair, derivative_band,
    score_decisions,
)


PROTOCOL = MISSION.with_name("plan-protocol.json")
PROTOCOL_SHA256 = "49c60b032af259e7568862e5d1e2c7c21cdc01aa3145d8ae7a83a1977b7b73ef"
CORE_PHASES = {"static", "launch", "cruise", "fast", "grid", "roll"}
CORE_COUNTS = {"static": 6, "launch": 48, "cruise": 24, "fast": 12, "grid": 9, "roll": 48}
SHARED_WINNER_CODES = ["candidate.wrong_governor", "changed_reported_governor", "direct.wrong_governor"]
EXPECTED_WINNER = "warm-high.cruise.pack_aft.off"


def _roster(mission, protocol, geometry, records):
    expected = {row.case_id: row for row in enumerate_roster(mission, protocol, geometry_sha256=geometry)
                if row.phase in CORE_PHASES}
    discrepancies = []
    for case_id in sorted(expected.keys() & records.keys()):
        row, saved = expected[case_id], records[case_id]
        condition = saved["condition"]
        seed = records.get(row.parent_id, {}).get("seed") if row.phase == "roll" else row.seed_id
        observed = {
            "case_id": saved["id"], "phase": saved["phase"], "mode": saved["mode"],
            "context_id": saved["context"], "placement_id": condition["placement"],
            "speed_m_s": condition["speed_m_s"], "parent_id": saved.get("parent"),
            "sign": saved.get("sign"), "seed": saved["seed"],
            "declared_coverage_gap": saved["execution"] == "declared-gap",
        }
        declared = {name: getattr(row, name) for name in observed if hasattr(row, name)}
        declared |= {"seed": seed, "declared_coverage_gap": row.gap == "coverage-mass-variation"}
        fields = sorted(name for name, value in observed.items() if value != declared[name])
        offset = saved["state"].get("band_offset_deg")
        if row.phase == "roll" and offset is not None and offset != row.pitch_offset_deg:
            fields.append("pitch_offset_deg")
        if fields:
            discrepancies.append({"case_id": case_id, "fields": fields})
    return {
        "expected_by_phase": dict(Counter(row.phase for row in expected.values())),
        "observed_by_phase": dict(Counter(row["phase"] for row in records.values())),
        "missing": sorted(expected.keys() - records.keys()),
        "unexpected": sorted(records.keys() - expected.keys()),
        "binding_discrepancies": discrepancies,
    }


def _scoring(physics, records, requirements):
    # Use actual OFF raw derivatives so the powered metadata anomaly cannot
    # influence this numerical control. Insert the fault only in the two reports.
    expected, raw, verdicts = [], {}, {}
    criterion = "W6.yaw"
    rule = Rule("1/rad", requirements["cn_beta_min"], require_nominal_pass=True)
    for case_id, evidence in physics.items():
        source = records[case_id]
        if source["mode"] != "off":
            continue
        key = DecisionKey(criterion, case_id)
        axes = Axes(speed_role="cruise", speed_m_s=source["condition"]["speed_m_s"])
        expected.append(ExpectedDecision(key, axes))
        raw[key] = RawDecision("direct", derivative_band(evidence["cn_beta_per_rad"], requirements["avl_band"]), rule.unit)
        # In these archived rows, the roll requirement passed and yaw failed.
        verdicts[key] = source["checks"]["W6"]["assessment"]
    score = score_decisions(expected, raw, {criterion: rule})
    group = GroupKey(criterion)
    governor = score.rankings[group].order[0]
    correct = {group: DecisionKey(criterion, EXPECTED_WINNER)}
    injected = {group: score.rankings[group].order[-1]}
    baseline = compare_arms(score, score, correct, correct, [group], verdicts, verdicts)
    fault = compare_arms(score, score, injected, injected, [group], verdicts, verdicts)

    # Suppress the same expected observation in both arms without declaring a gap.
    shared_gap = dict(raw)
    shared_gap[governor] = RawDecision("unresolved", None, rule.unit)
    gap_score = score_decisions(expected, shared_gap, {criterion: rule})
    alternate = {group: gap_score.rankings[group].order[0]}
    gap_verdicts = verdicts | {governor: "unresolved"}
    gap = compare_arms(gap_score, gap_score, alternate, alternate, [group], gap_verdicts, gap_verdicts)

    # A disposable constraint example checks precedence without implying a
    # physical B19 edit. An improved objective cannot override a hard failure.
    feasible = VariantEvidence(Band.point(1), {criterion: Constraint(rule, Band.point(.005))})
    infeasible = VariantEvidence(Band.point(2), {criterion: Constraint(rule, Band.point(-.005))})
    preference = decide_pair(feasible, infeasible, PairPolicy("max", .1, {criterion: 0}))
    review = fault.candidate_governors[0]
    return {
        "expected_off_rows": 12,
        "observed_off_rows": len(score.rows),
        "expected_governor": EXPECTED_WINNER,
        "independent_governor": governor.case_id,
        "positive_control_findings": sorted({item.code for item in baseline.findings}),
        "shared_wrong_winner": {
            "case_id": review.reported.case_id, "rank": review.reported_rank,
            "expected_finding_codes": SHARED_WINNER_CODES,
            "observed_finding_codes": sorted({item.code for item in fault.findings}),
        },
        "shared_unexpected_gap_findings": sorted({item.code for item in gap.findings}),
        "disposable_hard_constraint_example": {"preference": preference.preference, "reason": preference.reason},
    }


def replay():
    mission = read_public_mission()
    protocol = json.loads(digest(PROTOCOL.read_bytes().replace(b"\r\n", b"\n"), PROTOCOL_SHA256, PROTOCOL.name))
    _, bare_record = bare_capture()
    geometry = bare_record["bindings"]["input_hashes"]["sections.json"]
    receipt = json.loads(gzip.decompress(digest((M3 / "result.json.gz").read_bytes(), M3_SHA256, "M3 result")))
    archived = receipt["mission_result"]
    records = archived["records"]
    roster = _roster(mission, protocol, geometry, records)
    bare = audit_bare()
    audit = audit_public_cruise(dynamics=True)
    cruise, anomalies = audit["cruise"], audit["installed_context_failures"]
    checked = {
        "bare_strip_count": bare["strip_count"], "finned_cruise_cases": len(cruise),
        "finned_strips_per_case": sorted({row["strip_count"] for row in cruise.values()}),
        "W6_failures": sum(row["W6"] == "fail" for row in cruise.values()),
        "W12_nominal_failures": sum(row["W12_nominal"] == "fail" for row in cruise.values()),
        "installed_context_conflicts": len(anomalies),
    }
    physical_expectations = {
        "bare_strip_count": 308, "finned_cruise_cases": 24, "finned_strips_per_case": [380],
        "W6_failures": 24, "W12_nominal_failures": 24, "installed_context_conflicts": 12,
    }
    score = _scoring(cruise, records, archived["identity_data"]["quantities"]["lateral_directional"])
    gates = {
        "legacy_core_roster": (
            roster["expected_by_phase"] == roster["observed_by_phase"] == CORE_COUNTS
            and not any(roster[field] for field in ("missing", "unexpected", "binding_discrepancies"))
        ),
        "public_native_arithmetic_and_modes": checked == physical_expectations,
        "legacy_installed_context_anomaly_detected": (
            set(anomalies) == {case for case in cruise if records[case]["mode"] == "level"}
            and len(anomalies) == 12
        ),
        "known_off_governor_and_verdicts": (
            score["observed_off_rows"] == score["expected_off_rows"]
            and score["independent_governor"] == score["expected_governor"]
            and not score["positive_control_findings"]
        ),
        "shared_wrong_winner_detected": score["shared_wrong_winner"]["observed_finding_codes"] == SHARED_WINNER_CODES,
        "shared_unexpected_gap_detected": score["shared_unexpected_gap_findings"] == [
            "candidate.unexpected_unresolved", "direct.unexpected_unresolved"],
        "hard_constraint_precedence": score["disposable_hard_constraint_example"] == {
            "preference": "parent", "reason": "hard_constraint"},
    }
    return {
        "schema": "fw-m8-public-replay-v1",
        "status": "controls_passed_with_archive_anomaly" if all(gates.values()) else "regression",
        "scope": "public B19 legacy replay and disposable fault controls",
        "solver_calls": 0,
        "sources_sha256": {
            "M0 plan-b19.json LF": MISSION_SHA256, "M0 plan-protocol.json LF": PROTOCOL_SHA256,
            "M3 expanded-cold result.json.gz": M3_SHA256, "M4 avl-bare4.tar.gz": M4_SHA256,
            "B19 original sections.json": geometry,
        },
        "gates": gates,
        "core_roster": roster,
        "physical": {
            "expected": physical_expectations, "observed": checked,
            "bare_lift_n": round(bare["lift_n"], 9), "bare_mass_kg": round(bare["mass_kg"], 9),
            "inertia_from_components": "unavailable",
            "legacy_installed_context_conflicts": anomalies,
        },
        "scoring": score,
    }


def render(report):
    return json.dumps(report, indent=2, allow_nan=False, sort_keys=True) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the report instead of printing it")
    opts = parser.parse_args()
    report = replay()
    if opts.output:
        opts.output.write_bytes(render(report).encode("utf-8"))
    else:
        print(render(report), end="")
    return int(report["status"] == "regression")


if __name__ == "__main__":
    raise SystemExit(main())
