from dataclasses import replace

import pytest

from tools.fw_m8.scoring import (
    Axes, Band, Constraint, DecisionKey, ExpectedDecision, GroupKey, MetricKey,
    MetricValue, PairPolicy, RawDecision, Rule, SurfaceTravel, VariantEvidence,
    check_pair_preference, compare_arms, compare_numerics, decide_pair,
    derivative_band, differential_limit, score_decisions, signed_roll_reserve,
    static_margin,
)


def roll_control():
    # Independently chosen negative and positive governors on asymmetric controls.
    data = [
        ("a", -2.0, -1, 0.10),
        ("b", 2.0, -1, 0.80),
        ("a", 2.0, 1, 0.70),
        ("b", -2.0, 1, 0.20),
    ]
    expected = []
    raw = {}
    for role in ("initial", "alternate"):
        for parent, pitch, sign, reserve in data:
            key = DecisionKey("W5.travel", f"{role}.{parent}.{pitch}.{sign}")
            axes = Axes(role, 8.0, parent, pitch, sign)
            expected.append(ExpectedDecision(key, axes))
            raw[key] = RawDecision("direct", Band.point(reserve), "deg")
    return expected, raw


def reports(score):
    return {group: (rank.order[0] if rank.order else None) for group, rank in score.rankings.items()}


def verdicts(score):
    return {key: row.verdict for key, row in score.rows.items()}


def test_asymmetric_signed_governors_with_duplicate_physical_speeds():
    expected, raw = roll_control()
    score = score_decisions(expected, raw, {"W5.travel": Rule("deg", 0)})
    for role in ("initial", "alternate"):
        for sign, parent in ((-1, "a"), (1, "b")):
            group = GroupKey("W5.travel", (("speed", (role, 8.0)), ("sign", sign)))
            assert score.rankings[group].order[0].case_id.split(".")[1] == parent
        # Every full speed/parent/pitch/sign address remains independently visible.
        assert GroupKey(
            "W5.travel", (("speed", (role, 8.0)), ("parent", "b"), ("pitch", -2.0), ("sign", 1))
        ) in score.rankings
    result = compare_arms(score, score, reports(score), reports(score), list(score.rankings), verdicts(score), verdicts(score))
    assert result.findings == ()
    surfaces = [
        SurfaceTravel("left", 4, -19, 12, 1),
        SurfaceTravel("right", 2, -11, 18, -0.8),
    ]
    positive = differential_limit(surfaces, 1)
    negative = differential_limit(surfaces, -1)
    assert (positive.surface_id, positive.command_deg) == ("left", 8)
    assert negative.surface_id == "right"
    assert negative.command_deg == 20
    assert signed_roll_reserve(8.5, positive.command_deg, 9) == -0.5
    assert signed_roll_reserve(-8.5, negative.command_deg, 9) == 0.5


def test_same_wrong_governor_in_both_reports_fails_even_with_identical_raw_arms():
    expected, raw = roll_control()
    score = score_decisions(expected, raw, {"W5.travel": Rule("deg", 0)})
    group = GroupKey("W5.travel", (("speed", ("initial", 8.0)), ("sign", -1)))
    report = reports(score)
    report[group] = score.rankings[group].order[1]
    result = compare_arms(score, score, report, report, [group], verdicts(score), verdicts(score))
    assert {issue.code for issue in result.findings} == {"direct.wrong_governor", "candidate.wrong_governor", "changed_reported_governor"}
    review = next(review for review in result.candidate_governors if review.group == group)
    assert review.independent_margin.nominal == 0.1
    assert review.reported_margin.nominal == 0.8
    assert review.reported_rank == 2
    assert review.investigate == (score.rankings[group].order[0], report[group])


def test_ties_keep_all_margins_and_do_not_waive_threshold_crossings():
    rule = Rule("deg", 0, tie_band=0.1, boundary_band=0.02)
    keys = tuple(DecisionKey("roll", label) for label in ("below", "nearly", "above"))
    expected = [ExpectedDecision(key, Axes()) for key in keys]
    raw = {key: RawDecision("direct", Band.point(value), "deg") for key, value in zip(keys, (-0.02, -0.01, 0))}
    score = score_decisions(expected, raw, {"roll": rule})
    group = GroupKey("roll")
    assert score.rankings[group].ties == keys[:2]
    assert score.rankings[group].boundaries == keys
    acceptable = {group: keys[1]}
    result = compare_arms(score, score, acceptable, acceptable, [group], verdicts(score), verdicts(score))
    assert result.findings == ()
    assert result.direct_governors[0].investigate == keys
    changed = score_decisions(expected, {**raw, keys[0]: replace(raw[keys[0]], measurement=Band.point(0))}, {"roll": rule})
    comparison = compare_arms(score, changed, reports(score), reports(changed), [group], verdicts(score), verdicts(changed))
    assert "unsupported_pass" in {issue.code for issue in comparison.findings}


def test_raw_bands_use_inclusive_and_strict_endpoints():
    w2 = Rule("MAC", 0.04)
    assert w2.verdict(w2.margins(static_margin(0.07, 0, 1, 0.03))) == "pass"
    assert w2.verdict(w2.margins(static_margin(0.01, 0, 1, 0.03))) == "marginal"
    w6_roll = Rule("1/rad", 0, sense="max", inclusive=False)
    assert w6_roll.verdict(w6_roll.margins(derivative_band(0, 0.25))) == "fail"
    assert w6_roll.verdict(w6_roll.margins(derivative_band(-0.01, 0.25))) == "pass"
    w12 = Rule("1", 0.08, require_nominal_pass=True)
    assert w12.verdict(w12.margins(Band(0.06, 0.07, 0.09))) == "fail"
    assert w12.verdict(w12.margins(Band(0.06, 0.08, 0.09))) == "marginal"


def test_shared_missing_and_estimated_governor_are_visible():
    expected, raw = roll_control()
    first = expected[0]
    raw[first.key] = replace(raw[first.key], support="estimate")
    expected[0] = replace(first, allow_estimate=True)
    missing = expected[-1].key
    raw[missing] = replace(raw[missing], measurement=None)
    score = score_decisions(expected, raw, {"W5.travel": Rule("deg", 0)})
    report = reports(score)
    result = compare_arms(score, score, report, report, list(score.rankings), verdicts(score), verdicts(score))
    codes = {issue.code for issue in result.findings}
    assert {
        "direct.missing_required_value", "candidate.missing_required_value",
        "direct.unverified_governor", "candidate.unverified_governor",
        "unchecked_direct_critical_case",
    } <= codes
    with pytest.raises(ValueError, match="duplicate expected decision"):
        score_decisions([first, first], raw, {"W5.travel": Rule("deg", 0)})


def test_m4_numbers_fail_shared_omissions_units_basis_and_shape():
    lift, moment, power, extra = [MetricKey("cruise", name) for name in ("lift", "moment", "electrical_power", "other")]
    base = {
        lift: MetricValue(7.0, "N", "wind", "lift at matched trim"),
        moment: MetricValue((0.01, 0.01, 0.01), "N m", "body about CG", "installed moment"),
        power: MetricValue(0.0, "W", "battery", "chemical power"),
        extra: MetricValue(1.0, "1", "misc", "supplemental coefficient"),
    }
    candidate = {
        **base,
        lift: replace(base[lift], value=7.10),
        moment: replace(base[moment], value=(0.01, 0.01)),
        power: replace(base[power], value=1e-8),
    }
    result = compare_numerics([lift, moment, power, extra], base, candidate)
    assert [row.status for row in result] == ["within", "incompatible", "outside", "unassessed"]
    assert result[0].signed_errors == (0.1,)
    assert result[2].ceilings == (0.0,)
    assert compare_numerics([lift], {}, {})[0].status == "missing"
    for change in (
        {"unit": "lb"}, {"basis": "body"}, {"definition": "total force"}, {"value": (7.0,)}, {"value": float("nan")}
    ):
        altered = replace(base[lift], **change)
        assert compare_numerics([lift], base, {lift: altered})[0].status == "incompatible"


def test_variant_regression_precedence_materiality_and_abstention():
    policy = PairPolicy("min", 0.1, {"W6.yaw": 0.005})
    yaw_rule = Rule("1/rad", 0.04)
    parent = VariantEvidence(Band.around(8, 0.02), {"W6.yaw": Constraint(yaw_rule, Band.point(0.02))})
    improved = replace(parent, objective=Band.around(7.7, 0.04))
    assert decide_pair(parent, improved, policy).preference == "variant"
    regressed = replace(parent, objective=Band.around(8.3, 0.02))
    decision = decide_pair(parent, regressed, policy)
    assert decision.preference == "parent"
    assert check_pair_preference(decision, "variant").code == "reversed_preference"
    assert check_pair_preference(decision, "abstain").code == "missed_informative_pair"
    blocked = replace(improved, constraints={"W6.yaw": Constraint(yaw_rule, Band.point(-0.001))})
    assert decide_pair(parent, blocked, policy).reason == "hard_constraint"
    indecisive = replace(parent, objective=Band.around(7.9, 0.05))
    decision = decide_pair(parent, indecisive, policy)
    assert decision.preference == "abstain"
    assert check_pair_preference(decision, "variant").code == "unjustified_preference"
    assert check_pair_preference(decision, "abstain") is None
    unacceptable = replace(improved, constraints={"W6.yaw": Constraint(yaw_rule, Band.point(0.01))})
    assert decide_pair(parent, unacceptable, policy).reason == "unacceptable_loss"
    unknown = replace(improved, constraints={})
    assert decide_pair(parent, unknown, policy).reason == "missing_constraint_evidence"


def test_approved_estimate_in_noncritical_case_keeps_provisional_comparison():
    expected, raw = roll_control()
    estimate = expected[1]
    expected[1] = replace(estimate, allow_estimate=True)
    rules = {"W5.travel": Rule("deg", 0, boundary_band=0.05)}
    direct = score_decisions(expected, raw, rules)
    candidate = score_decisions(expected, {**raw, estimate.key: replace(raw[estimate.key], support="estimate")}, rules)
    required = [GroupKey("W5.travel", (("speed", ("initial", 8.0)), ("sign", -1)))]
    found = compare_arms(
        direct, candidate, {key: reports(direct)[key] for key in required},
        {key: reports(candidate)[key] for key in required}, required, verdicts(direct), verdicts(candidate),
    )
    assert found.findings == ()
    assert candidate.rows[estimate.key].verdict == "unresolved"
    assert candidate.rows[estimate.key].provisional_verdict == "pass"


def test_shared_unresolved_needs_independently_expected_gap():
    key = DecisionKey("W5", "required.case")
    group = GroupKey("W5")
    raw = {key: RawDecision("unresolved", None, "deg", "missing-inertia")}
    rules = {"W5": Rule("deg", 0)}
    expected = ExpectedDecision(key, Axes())
    for declaration in (expected, replace(expected, unresolved_reason="different-reason")):
        score = score_decisions([declaration], raw, rules)
        result = compare_arms(score, score, {group: None}, {group: None}, [group], verdicts(score), verdicts(score))
        assert {finding.code for finding in result.findings} == {
            "direct.unexpected_unresolved", "candidate.unexpected_unresolved",
        }
    score = score_decisions([replace(expected, unresolved_reason="missing-inertia")], raw, rules)
    assert score.findings == ()
    assert score.rows[key].reason == "missing-inertia"
    assert score.rankings[group].unresolved == (key,)


def test_pair_uses_margin_polarity_and_compatible_criteria():
    reference = Rule("deg", 0)
    parent = VariantEvidence(Band.point(8), {"travel": Constraint(reference, Band.point(0.2))})
    variant = VariantEvidence(Band.point(7), {"travel": Constraint(reference, Band.point(-0.1))})
    policy = PairPolicy("min", 0.1, {"travel": 1})
    assert decide_pair(parent, variant, policy).preference == "parent"
    changed = replace(variant, constraints={"travel": Constraint(Rule("deg", 0.1), Band.point(0.1))})
    assert decide_pair(parent, changed, policy).reason == "incompatible_constraint_basis"
