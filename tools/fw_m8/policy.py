"""Registered M8 v1 development comparison and prescribed-edit policy."""

from dataclasses import dataclass, replace
from decimal import Decimal
from types import MappingProxyType
from typing import Mapping, Sequence

from .scoring import (
    M4_LIMITS, Band, Constraint, DecisionKey, MetricKey, MetricValue, PairDecision, PairPolicy,
    Rule, Score, VariantEvidence, compare_numerics, decide_pair,
)


VERSION = "fw-m8-decision-v1"

# Distances below are study tolerances. Aircraft acceptance thresholds come from bound input.
REGISTERED_LIMITS = MappingProxyType({
    **{name: replace(limit, preserve_sign=True) for name, limit in M4_LIMITS.items()},
    "remaining_control_travel": replace(M4_LIMITS["command"], preserve_sign=True),
    "cn_beta_margin": replace(M4_LIMITS["cn_beta"], preserve_sign=True),
    "cl_beta_margin": replace(M4_LIMITS["cl_beta"], preserve_sign=True),
})
REGISTERED_BALANCE_LIMITS = MappingProxyType({
    "normal_force_n": 0.003,
    "pitch_moment_n_m": 0.0003,
    "axial_force_n": 0.01,
    "matched_roll_lift_n": 0.002,
    "matched_roll_moment_coefficient": 0.00002,
    "matched_nominal_root_per_s": 0.00001,
})
_QTY = {
    "W3.lower_stop": "remaining_control_travel",
    "W3.upper_stop": "remaining_control_travel",
    "W4.travel": "remaining_control_travel",
    "W5.travel": "remaining_control_travel",
    "W6.yaw": "cn_beta_margin",
    "W6.roll": "cl_beta_margin",
    "W12.damping": "dutch_roll_damping",
    "steady_climb": "steady_climb_margin",
    "electrical_power": "electrical_power",
}
_LOSS_ALLOWANCE = MappingProxyType({
    **{criterion: REGISTERED_LIMITS[_QTY[criterion]].maximum for criterion in (
        "W3.lower_stop", "W3.upper_stop", "W4.travel", "W5.travel", "W6.yaw", "W6.roll",
        "W12.damping", "steady_climb",
    )},
})
_OBJECTIVES = MappingProxyType({
    "fixed-fin-rise": (("W6.yaw",), 0.005),
    "fixed-fin-area": (("W6.yaw",), 0.005),
    "washout": (("W3.lower_stop", "W3.upper_stop"), 0.25),
    "hinge": (("W5.travel",), 0.25),
})
_REQUIRED_GUARDS = frozenset({
    "W3.lower_stop", "W3.upper_stop", "W4.travel", "W5.travel", "W6.yaw", "W6.roll",
    "W12.damping", "W12.spiral", "W12.roll", "power_availability", "steady_climb", "matched_electrical_power",
})


def registered_rule(criterion: str, aircraft: Rule) -> Rule:
    """Keep aircraft judgement and supply the registered inspection widths."""
    quantity = _QTY.get(criterion, criterion)
    limit = REGISTERED_LIMITS.get(quantity)
    if limit and aircraft.unit != limit.unit:
        raise ValueError("aircraft decision and registered comparison units disagree")
    absolute = limit.maximum if limit and not limit.relative else 0.0
    relative = limit.maximum if limit and limit.relative else 0.0
    return replace(
        aircraft, tie_band=absolute, boundary_band=absolute,
        exact_governor=True, relative_inspection_band=relative,
    )


def compare_registered_numerics(
    required: Sequence[MetricKey],
    direct: Mapping[MetricKey, MetricValue],
    candidate: Mapping[MetricKey, MetricValue],
):
    return compare_numerics(required, direct, candidate, REGISTERED_LIMITS)


@dataclass(frozen=True)
class PairRegistration:
    edit: str
    required_margins: tuple[DecisionKey, ...]
    matched_power: tuple[MetricKey, ...]
    inapplicable: Mapping[str, str]

    def __post_init__(self):
        if self.edit not in _OBJECTIVES:
            raise ValueError("edit has no registered objective")
        if len(set(self.required_margins)) != len(self.required_margins):
            raise ValueError("duplicate required margin")
        if len(set(self.matched_power)) != len(self.matched_power):
            raise ValueError("duplicate matched power measurement")
        if any(key.quantity != "electrical_power" for key in self.matched_power):
            raise ValueError("matched power needs the registered electrical metric")
        active = {key.criterion for key in self.required_margins}
        if self.matched_power:
            active.add("matched_electrical_power")
        objectives, _ = _OBJECTIVES[self.edit]
        if not set(objectives) <= active:
            raise ValueError("every objective component needs at least one required row")
        if set(self.inapplicable) & active or any(not reason.strip() for reason in self.inapplicable.values()):
            raise ValueError("inapplicable criteria need distinct declared reasons")
        declared = active | self.inapplicable.keys()
        if not _REQUIRED_GUARDS <= declared:
            raise ValueError("registered pair leaves an applicability guard undeclared")


@dataclass(frozen=True)
class ElectricalDemand:
    demand_w: Band
    basis: str
    definition: str


@dataclass(frozen=True)
class PairEvidence:
    score: Score
    power: Mapping[MetricKey, ElectricalDemand]
    point_justification: Mapping[DecisionKey | MetricKey, str]


def _point_checked(band, key, evidence):
    if band is None or (band.low == band.high and not evidence.point_justification.get(key, "").strip()):
        return None
    return band


def _variant(evidence: PairEvidence, registration: PairRegistration, rules: Mapping[str, Rule]) -> VariantEvidence:
    objectives, _ = _OBJECTIVES[registration.edit]
    objective_rows = []
    constraints = {}
    for key in registration.required_margins:
        row = evidence.score.rows.get(key)
        band = _point_checked(row.margins, key, evidence) if row and row.support == "direct" else None
        if key.criterion in objectives:
            objective_rows.append(band)
        constraints[_label(key)] = Constraint(rules[key.criterion], band)
    objective = None
    if all(band is not None for band in objective_rows):
        objective = Band(
            min(band.low for band in objective_rows),
            min(band.nominal for band in objective_rows),
            min(band.high for band in objective_rows),
        )
    return VariantEvidence(objective, constraints)


def _label(key: DecisionKey) -> str:
    return f"margin {key.criterion!r} {key.case_id!r}"


def _power_headroom(parent: Band, variant: Band) -> Band:
    def endpoint(reference, measured):
        return float(Decimal(str(reference)) * Decimal("1.05") - Decimal(str(measured)))

    return Band(
        endpoint(parent.low, variant.high),
        endpoint(parent.nominal, variant.nominal),
        endpoint(parent.high, variant.low),
    )


def decide_registered_edit(parent: PairEvidence, variant: PairEvidence, registration: PairRegistration) -> PairDecision:
    """Choose from independent compatible evidence under the registered v1 tradeoffs."""
    return replace(_decide_edit(parent, variant, registration), policy_version=VERSION)


def _decide_edit(parent, variant, registration):
    first_rules = parent.score.rules
    second_rules = variant.score.rules
    if parent.score.findings or variant.score.findings or first_rules is None or second_rules is None:
        return PairDecision("abstain", "unverified_independent_score", None, {})
    required = set(registration.required_margins)
    if parent.score.rows.keys() != required or variant.score.rows.keys() != required:
        return PairDecision("abstain", "incompatible_registered_margin_inventory", None, {})
    for key in registration.required_margins:
        first_rule = first_rules.get(key.criterion)
        if first_rule is None or first_rule != second_rules.get(key.criterion):
            return PairDecision("abstain", "incompatible_constraint_basis", None, {})
        if first_rule != registered_rule(key.criterion, first_rule):
            return PairDecision("abstain", "unregistered_decision_rule", None, {})
    _, materiality = _OBJECTIVES[registration.edit]
    allowances = {_label(key): _LOSS_ALLOWANCE.get(key.criterion, 0.0) for key in registration.required_margins}
    losses = {}
    for key in registration.matched_power:
        before = parent.power.get(key)
        after = variant.power.get(key)
        matched = (
            before is not None and after is not None and before.basis and before.definition
            and (before.basis, before.definition) == (after.basis, after.definition)
        )
        first = _point_checked(before.demand_w, key, parent) if matched else None
        second = _point_checked(after.demand_w, key, variant) if matched else None
        compatible = first is not None and second is not None and min(first.low, second.low) >= 0
        losses[f"power {key.case_id!r}"] = _power_headroom(first, second) if compatible else None
    return decide_pair(
        _variant(parent, registration, first_rules), _variant(variant, registration, second_rules),
        PairPolicy("max", materiality, allowances), additional_loss_headroom=losses,
    )
