from dataclasses import replace

import pytest

from tools.fw_m8.policy import (
    VERSION, ElectricalDemand, PairEvidence, PairRegistration, compare_registered_numerics,
    decide_registered_edit, registered_rule,
)
from tools.fw_m8.scoring import (
    Axes, Band, DecisionKey, ExpectedDecision, GroupKey, MetricKey, MetricValue,
    RawDecision, Rule, check_governors, score_decisions,
)


YAW_A = DecisionKey("W6.yaw", "cruise.a")
YAW_B = DecisionKey("W6.yaw", "cruise.b")
ROLL = DecisionKey("W6.roll", "cruise.a")
POWER = MetricKey("cruise.a", "electrical_power")
GAPS = {
    name: "synthetic fixture has no associated case"
    for name in (
        "W3.lower_stop", "W3.upper_stop", "W4.travel", "W5.travel", "W12.damping",
        "W12.spiral", "W12.roll", "power_availability", "steady_climb",
    )
}


def evidence(a, b, roll=Band.point(0.02), demand=Band.point(100), *, justify=True):
    rules = {criterion: registered_rule(criterion, Rule("1/rad", 0)) for criterion in ("W6.yaw", "W6.roll")}
    raw = {
        key: RawDecision("direct", value, "1/rad")
        for key, value in ((YAW_A, a), (YAW_B, b), (ROLL, roll))
    }
    score = score_decisions([ExpectedDecision(key, Axes()) for key in raw], raw, rules)
    justification = dict.fromkeys((*raw, POWER), "independently justified matched point") if justify else {}
    return PairEvidence(score, {POWER: ElectricalDemand(demand, "cell terminals", "electrical draw")}, justification)


def registered_pair():
    return PairRegistration("fixed-fin-rise", (YAW_A, YAW_B, ROLL), (POWER,), GAPS)


def test_registered_v1_has_strict_governor_and_full_tie_investigation():
    rule = registered_rule("W6.yaw", Rule("1/rad", 0.04))
    assert rule.threshold == 0.04
    raw = {
        YAW_A: RawDecision("direct", Band.point(0.050), "1/rad"),
        YAW_B: RawDecision("direct", Band.point(0.052), "1/rad"),
    }
    score = score_decisions([ExpectedDecision(key, Axes()) for key in raw], raw, {"W6.yaw": rule})
    group = GroupKey("W6.yaw")
    review, findings = check_governors(score, {group: YAW_B}, [group])
    assert [item.code for item in findings] == ["wrong_governor"]
    assert review[0].investigate == (YAW_A, YAW_B)
    assert score.rankings[group].ties == (YAW_A, YAW_B)


def test_relative_power_tie_uses_smaller_direct_demand_and_zero_exactness():
    power_rule = registered_rule("electrical_power", Rule("W", 200, sense="max"))
    keys = [DecisionKey("electrical_power", label) for label in ("a", "b", "c")]
    raw = {
        key: RawDecision("direct", Band.point(value), "W")
        for key, value in zip(keys, (100, 105, 99.99), strict=True)
    }
    ranked = score_decisions(
        [ExpectedDecision(key, Axes()) for key in keys], raw, {"electrical_power": power_rule},
    ).rankings[GroupKey("electrical_power")]
    assert ranked.order == (keys[1], keys[0], keys[2])
    assert ranked.ties == (keys[1], keys[0])
    zero = MetricValue(0, "W", "cell terminals", "delivered power")
    assert compare_registered_numerics([POWER], {POWER: zero}, {POWER: zero})[0].status == "within"
    assert compare_registered_numerics(
        [POWER], {POWER: zero}, {POWER: replace(zero, value=0.00001)},
    )[0].status == "outside"


def test_signed_metric_reversal_is_a_failure_inside_ceiling():
    key = MetricKey("cruise.a", "cl_beta")
    first = MetricValue(-0.001, "1/rad", "AVL body", "roll slope")
    second = replace(first, value=0.001)
    [comparison] = compare_registered_numerics([key], {key: first}, {key: second})
    assert comparison.signed_errors == (0.002,)
    assert comparison.ceilings == (0.005,)
    assert comparison.status == "outside"


def test_objective_minimum_uses_separate_endpoints_and_allowances_use_matched_rows():
    parent = evidence(Band(0.01, 0.04, 0.09), Band(0.04, 0.045, 0.05))
    variant = evidence(Band(0.06, 0.065, 0.07), Band(0.061, 0.063, 0.08))
    tracked = decide_registered_edit(parent, variant, registered_pair())
    assert tracked.policy_version == VERSION
    assert tracked.objective_delta == Band(0.01, 0.023, 0.06)
    assert tracked.reason == "uncertain_constraint_loss"

    parent = evidence(Band.point(0.02), Band.point(0.03))
    improved = evidence(Band.point(0.026), Band.point(0.04))
    assert decide_registered_edit(parent, improved, registered_pair()).preference == "variant"
    same_minimum = evidence(Band.point(0.025), Band.point(0.04))
    assert decide_registered_edit(parent, same_minimum, registered_pair()).preference == "abstain"
    loss = evidence(Band.point(0.026), Band.point(0.04), roll=Band.point(0.014))
    assert decide_registered_edit(parent, loss, registered_pair()).reason == "unacceptable_loss"


def test_matched_power_tradeoff_checks_worst_endpoints_and_unknown_bounds():
    parent = evidence(Band.point(0.02), Band.point(0.03), demand=Band(99, 100, 101))
    uncertain = evidence(Band.point(0.03), Band.point(0.04), demand=Band(104, 104.1, 104.2))
    paired = decide_registered_edit(parent, uncertain, registered_pair())
    assert paired.reason == "uncertain_constraint_loss"
    assert paired.constraint_deltas["power 'cruise.a'"] == Band(-0.25, 0.9, 2.05)
    acceptable = evidence(Band.point(0.03), Band.point(0.04), demand=Band(103, 103.5, 103.95))
    assert decide_registered_edit(parent, acceptable, registered_pair()).preference == "variant"
    unknown = replace(acceptable, power={})
    assert decide_registered_edit(parent, unknown, registered_pair()).reason == "missing_loss_evidence"
    changed_basis = replace(acceptable.power[POWER], basis="battery chemical store")
    assert decide_registered_edit(
        parent, replace(acceptable, power={POWER: changed_basis}), registered_pair(),
    ).reason == "missing_loss_evidence"
    unsupported = evidence(Band.point(0.03), Band.point(0.04), justify=False)
    assert decide_registered_edit(parent, unsupported, registered_pair()).reason == "missing_constraint_evidence"


def test_registration_requires_objective_applicability_and_registered_rules():
    with pytest.raises(ValueError, match="objective component"):
        PairRegistration("washout", (YAW_A, YAW_B, ROLL), (POWER,), GAPS)
    with pytest.raises(ValueError, match="applicability guard"):
        PairRegistration("fixed-fin-area", (YAW_A, YAW_B, ROLL), (POWER,), {})
    parent = evidence(Band.point(0.02), Band.point(0.03))
    variant = evidence(Band.point(0.03), Band.point(0.04))
    altered = replace(variant.score, rules={**variant.score.rules, "W6.yaw": Rule("1/rad", 0)})
    assert decide_registered_edit(parent, replace(variant, score=altered), registered_pair()).reason == "incompatible_constraint_basis"


def test_registration_cannot_omit_an_observed_hard_failure():
    parent = evidence(Band.point(0.02), Band.point(0.03))
    variant = evidence(Band.point(0.04), Band.point(-0.001))
    assert decide_registered_edit(parent, variant, registered_pair()).preference == "parent"
    censored = replace(registered_pair(), required_margins=(YAW_A, ROLL))
    assert decide_registered_edit(parent, variant, censored).reason == "incompatible_registered_margin_inventory"
    hidden = replace(registered_pair(), required_margins=(YAW_A, YAW_B), inapplicable={**GAPS, "W6.roll": "false gap"})
    assert decide_registered_edit(parent, variant, hidden).reason == "incompatible_registered_margin_inventory"
