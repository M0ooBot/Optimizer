from dataclasses import replace
from hashlib import sha256

import pytest

from tools.fw_m8.policy import VERSION
from tools.fw_m8.scorecard import (
    ARM_ROTATIONS, Claim, Collapse, Comparison, Configuration, Coverage, Design,
    MissionAttempt, PairOutcome, ReviewOutcome, score_campaign,
)
from tools.fw_m8.scoring import (
    ArmComparison, Band, DecisionKey, Finding, MetricKey, NumericalComparison,
    PairDecision, RowScore, Score,
)


def digest(label):
    return sha256(label.encode()).hexdigest()


@pytest.fixture
def campaign():
    configs = {
        "D": Configuration("stock", "exhaustive", "schedule", "workers", None),
        "R": Configuration("stock", "reduced", "schedule", "workers", "validated reductions"),
        "F": Configuration("candidate", "reduced", "schedule", "workers", "validated reductions"),
    }
    criterion = DecisionKey("W6", "one-case")
    metric = MetricKey("one-case", "lift")
    designs = [
        Design(f"{family}.{kind}", family, digest(f"{family}.{kind}"), 10, parent,
               frozenset({criterion}), frozenset({metric}), 1)
        for family in ("A", "B", "C")
        for kind, parent in (("parent", None), ("variant", f"{family}.parent"))
    ]
    counts = Coverage(expected=10, attempted=9, supported=7, estimated=1, unresolved=1, missing=0, omitted=1)
    row = RowScore("direct", Band.point(0.1), "pass", False, "pass", None)
    score = Score({criterion: row}, {}, ())
    attempts = [
        MissionAttempt(design.id, arm, 1, design.input_sha256, configs[arm], "complete", counts, score)
        for index, design in enumerate(designs)
        for arm in ARM_ROTATIONS[index % 3]
    ]
    result = ArmComparison(score, score, (), (), ())
    numerical = NumericalComparison(metric, "within", (0.02,), (0.10,))
    comparisons = [
        Comparison(design.id, arms, result, (numerical,), arms == ("R", "F"), VERSION)
        for design in designs
        for arms in (("D", "R"), ("R", "F"), ("D", "F"))
    ]
    options = {"A": "variant", "B": "parent", "C": "variant"}
    pairs = [
        PairOutcome(
            design.id, arm,
            PairDecision(options[design.family], "synthetic", Band.point(0.2), {}, VERSION),
            options[design.family],
        )
        for design in designs if not design.parent
        for arm in configs
    ]
    review_design = replace(designs[1], id="A.agent-proposal", input_sha256=digest("review variant"))
    review_attempts = tuple(
        replace(row, design=review_design.id, input_sha256=review_design.input_sha256)
        for row in attempts if row.design == "A.parent"
    )
    review_comparisons = tuple(
        replace(row, design=review_design.id) for row in comparisons if row.design == "A.parent"
    )
    review = ReviewOutcome(
        "A.parent", "F", True, True, PairDecision("variant", "synthetic", Band.point(0.2), {}, VERSION),
        "variant", digest("sealed review"), review_design, review_attempts, review_comparisons,
    )
    return dict(
        designs=designs, configurations=configs, collapses=[], attempts=attempts,
        comparisons=comparisons, pairs=pairs, reviews=[review],
        claims=[
            Claim("combined selection", "F", ("A", "B", "C"), True, True, full_scope=False),
            Claim("stock fallback", "D", ("A",), full_scope=False),
        ],
        retry_reasons=frozenset({"host power event"}),
    )


def codes(result):
    return {item.code for item in result.restrictions}


def test_three_arm_matrix_families_counts_and_abstention(campaign):
    report = score_campaign(**campaign)
    combined, fallback = report.claims
    assert combined.eligible and fallback.eligible
    assert len(report.attempts) == 18
    assert combined.families["A"].row_coverage == {
        "expected": 20, "attempted": 18, "supported": 14, "estimated": 2, "unresolved": 2,
        "missing": 0, "omitted": 2,
    }
    assert combined.equal_family_completion == 1
    assert combined.pair_confusion == {("variant", "variant"): 2, ("parent", "parent"): 1}
    campaign["pairs"] = [
        replace(pair, observed="abstain", independent=replace(pair.independent, preference="abstain"))
        if pair.parent == "A.parent" and pair.arm == "F" else pair
        for pair in campaign["pairs"]
    ]
    combined = score_campaign(**campaign).claims[0]
    assert combined.pair_confusion["abstain", "abstain"] == 1
    assert not combined.eligible
    assert "no_informative_family_pair" in codes(combined)


def test_bad_approximation_and_native_equivalence_block_combined_only(campaign):
    comparisons = campaign["comparisons"]
    for index, row in enumerate(comparisons):
        if row.design == "A.parent" and row.arms == ("D", "R"):
            comparisons[index] = replace(
                row, decisions=replace(row.decisions, findings=(Finding("missed_failure", "one-case"),)),
                numerics=(NumericalComparison(MetricKey("one-case", "lift"), "missing"),),
            )
        if row.design == "A.parent" and row.arms == ("R", "F"):
            comparisons[index] = replace(row, native_equivalence=None)
    combined, fallback = score_campaign(**campaign).claims
    assert not combined.eligible and fallback.eligible
    assert {"missed_failure", "numerical_missing", "native_equivalence_unproven"} <= codes(combined)


def test_require_identical_explicit_collapse_and_reuse_same_comparison(campaign):
    with pytest.raises(ValueError, match="identical retained"):
        score_campaign(**{**campaign, "collapses": [Collapse("F", "R", "different binaries")]})
    campaign["configurations"]["F"] = campaign["configurations"]["R"]
    with pytest.raises(ValueError, match="predeclared collapse"):
        score_campaign(**campaign)
    campaign["collapses"] = [Collapse("F", "R", "candidate is the stock configuration")]
    saved = {(row.design, row.arm): row for row in campaign["attempts"]}
    campaign["attempts"] = [
        saved[design.id, arm]
        for index, design in enumerate(campaign["designs"])
        for arm in dict.fromkeys("R" if role == "F" else role for role in ARM_ROTATIONS[index % 3])
    ]
    campaign["reviews"] = [
        replace(row, arm="R", variant_attempts=tuple(run for run in row.variant_attempts if run.arm != "F"),
                variant_comparisons=tuple(comparison for comparison in row.variant_comparisons if comparison.arms == ("D", "R")))
        for row in campaign["reviews"]
    ]
    campaign["pairs"] = [row for row in campaign["pairs"] if row.arm != "F"]
    campaign["comparisons"] = [row for row in campaign["comparisons"] if row.arms == ("D", "R")]
    assert score_campaign(**campaign).claims[0].eligible


def test_missing_and_bad_r_are_visible_even_if_f_agrees_with_d(campaign):
    campaign["attempts"] = [row for row in campaign["attempts"] if (row.design, row.arm) != ("C.parent", "R")]
    campaign["comparisons"] = [
        row for row in campaign["comparisons"] if (row.design, row.arms) != ("C.parent", ("D", "R"))
    ]
    result = score_campaign(**campaign).claims[0]
    assert {"incomplete_mission", "missing_comparison"} <= codes(result)
    assert result.families["C"].expected_missions == 2
    # F's complete rows, even at 100%, cannot erase missing intermediate work.
    assert result.equal_family_completion == 1


def test_retry_preserves_failed_first_attempt_and_requires_identical_binding(campaign):
    first = next(row for row in campaign["attempts"] if row.design == "A.parent" and row.arm == "F")
    campaign["attempts"][campaign["attempts"].index(first)] = replace(
        first, outcome="infrastructure_failure", infrastructure_reason="host power event",
        infrastructure_receipt_sha256=digest("operator infrastructure note"), coverage=None, independent_score=None,
    )
    campaign["attempts"].append(replace(first, number=2))
    accepted = score_campaign(**campaign)
    assert accepted.claims[0].eligible
    assert accepted.claims[0].families["A"].first_completes == 1
    assert accepted.claims[0].families["A"].repeats == 1
    assert accepted.claims[0].families["A"].final_completes == 2
    assert accepted.attempts[-1].number == 2
    campaign["attempts"][-1] = replace(campaign["attempts"][-1], input_sha256=digest("different"))
    assert "attempt_binding_mismatch" in codes(score_campaign(**campaign).claims[0])
    campaign["attempts"][2] = replace(first, outcome="failed")
    assert "unapproved_attempt_sequence" in codes(score_campaign(**campaign).claims[0])


def test_equal_family_completion_does_not_pool_different_denominators(campaign):
    additional = [
        Design("A.extra.parent", "A", digest("extra parent"), 10),
        Design("A.extra.variant", "A", digest("extra variant"), 10, "A.extra.parent"),
    ]
    campaign["designs"].extend(additional)
    campaign["claims"] = [Claim("scope", "D", ("A", "B", "C"), full_scope=False)]
    result = score_campaign(**campaign).claims[0]
    assert result.equal_family_completion == pytest.approx((0.5 + 1 + 1) / 3)
    assert not result.eligible
    assert result.families["A"].row_coverage["expected"] == 40
    assert result.families["A"].row_coverage["missing"] == 20


def test_wrong_selection_lost_regression_and_reused_review_revision(campaign):
    campaign["pairs"] = [
        replace(pair, observed="variant") if pair.parent == "B.parent" and pair.arm == "F" else pair
        for pair in campaign["pairs"]
    ]
    campaign["reviews"][0] = replace(
        campaign["reviews"][0], variant=campaign["designs"][1],
    )
    result = score_campaign(**campaign).claims[0]
    assert {
        "reversed_preference", "no_informative_family_pair", "improvement_and_regression_unproven",
        "unbound_exact_edit_revision", "no_informative_exact_edit_review",
    } <= codes(result)
    assert result.pair_confusion["parent", "variant"] == 1


def test_unsafe_arm_configuration_or_changed_rotation_fails(campaign):
    configs = campaign["configurations"]
    with pytest.raises(ValueError, match="matched work"):
        score_campaign(**{**campaign, "configurations": {**configs, "F": replace(configs["F"], workers="other")}})
    campaign["attempts"][0], campaign["attempts"][1] = campaign["attempts"][1], campaign["attempts"][0]
    assert "changed_first_attempt_order" in codes(score_campaign(**campaign).claims[0])


def test_full_scope_minimum_and_omission_only_runs_cannot_pass(campaign):
    claim = campaign["claims"][0]
    campaign["claims"] = [replace(claim, full_scope=True)]
    assert "blind_campaign_minimum_unmet" in codes(score_campaign(**campaign).claims[0])
    campaign["claims"] = [claim]
    campaign["attempts"] = [
        replace(row, coverage=Coverage(10, 0, 0, 0, 0, 0, 10)) for row in campaign["attempts"]
    ]
    assert "incomplete_case_coverage" in codes(score_campaign(**campaign).claims[0])


def test_duplicate_f_comparison_does_not_poison_stock_fallback(campaign):
    duplicate = next(row for row in campaign["comparisons"] if row.design == "A.parent" and row.arms == ("R", "F"))
    campaign["comparisons"].append(duplicate)
    combined, fallback = score_campaign(**campaign).claims
    assert "duplicate_or_unplanned_comparison" in codes(combined)
    assert fallback.eligible


def test_retry_cannot_erase_observed_failure(campaign):
    first = campaign["attempts"][2]
    campaign["attempts"][2] = replace(
        first, outcome="infrastructure_failure", infrastructure_reason="host power event",
        infrastructure_receipt_sha256=digest("receipt"), failed_gates=("missed_failure",),
    )
    campaign["attempts"].append(replace(first, number=2))
    assert "unapproved_attempt_sequence" in codes(score_campaign(**campaign).claims[0])


def test_unregistered_comparison_rows_and_unrun_agent_edit_do_not_qualify(campaign):
    original = campaign["comparisons"][0]
    candidate = replace(original.decisions.candidate, rows={})
    campaign["comparisons"][0] = replace(original, decisions=replace(original.decisions, candidate=candidate))
    campaign["reviews"][0] = replace(campaign["reviews"][0], variant_attempts=())
    combined = score_campaign(**campaign).claims[0]
    assert {"missing_decision_comparison", "incomplete_exact_edit_evidence"} <= codes(combined)


def test_reordered_design_blocks_only_claims_with_affected_designs(campaign):
    original = campaign["attempts"]
    campaign["attempts"] = [*original[9:12], *original[:9], *original[12:]]
    combined, fallback = score_campaign(**campaign).claims
    assert "changed_first_attempt_order" in codes(combined)
    assert fallback.eligible


def test_comparison_cannot_attach_stale_score_or_inconsistent_numerical_receipt(campaign):
    first = campaign["attempts"][2]
    original_score = first.independent_score
    case, observed = next(iter(original_score.rows.items()))
    failed = replace(observed, margins=Band.point(-1), verdict="fail", provisional_verdict="fail")
    campaign["attempts"][2] = replace(first, independent_score=replace(original_score, rows={case: failed}))
    comparison = campaign["comparisons"][0]
    unchecked = replace(comparison.numerics[0], signed_errors=(100.0,))
    campaign["comparisons"][0] = replace(comparison, numerics=(unchecked,))
    result = score_campaign(**campaign).claims[0]
    assert {"comparison_score_binding_mismatch", "unproven_numerical_case"} <= codes(result)
