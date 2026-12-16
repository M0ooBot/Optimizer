"""Independent M8 decision scoring over input-bound, unit-bearing evidence."""

from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from math import isfinite, log, radians, sin
from typing import Literal, Mapping, Sequence

Verdict = Literal["pass", "marginal", "fail", "unresolved"]
Support = Literal["direct", "estimate", "unresolved", "omitted"]
Preference = Literal["parent", "variant", "abstain"]


@dataclass(frozen=True)
class Band:
    """Nominal value and independently supported lower and upper bounds."""

    low: float
    nominal: float
    high: float

    def __post_init__(self):
        if not all(isfinite(value) for value in (self.low, self.nominal, self.high)):
            raise ValueError("band must be finite")
        if not self.low <= self.nominal <= self.high:
            raise ValueError("band must contain its nominal value")

    @classmethod
    def point(cls, value: float) -> "Band":
        return cls(value, value, value)

    @classmethod
    def around(cls, value: float, half_width: float) -> "Band":
        return cls(_difference(value, half_width), value, _difference(value, -half_width))


def _difference(left: float, right: float) -> float:
    # Thresholds and band endpoints declared in decimal units have exact equality.
    return float(Decimal(str(left)) - Decimal(str(right)))


@dataclass(frozen=True)
class Rule:
    """One comparable decision quantity in its declared units."""

    unit: str
    threshold: float
    sense: Literal["min", "max"] = "min"
    inclusive: bool = True
    require_nominal_pass: bool = False
    tie_band: float = 0.0
    boundary_band: float = 0.0
    exact_governor: bool = False
    relative_inspection_band: float = 0.0

    def __post_init__(self):
        if self.sense not in {"min", "max"} or not isfinite(self.threshold):
            raise ValueError("invalid decision threshold")
        for width in (self.tie_band, self.boundary_band, self.relative_inspection_band):
            if not isfinite(width) or width < 0:
                raise ValueError("bands must be finite and nonnegative")

    def margins(self, value: Band) -> Band:
        if self.sense == "min":
            return Band(*(_difference(x, self.threshold) for x in (value.low, value.nominal, value.high)))
        return Band(*(_difference(self.threshold, x) for x in (value.high, value.nominal, value.low)))

    def passes(self, margin: float) -> bool:
        return margin >= 0 if self.inclusive else margin > 0

    def investigation_width(self, endpoint: float, reference: float) -> float:
        return float(Decimal(str(self.relative_inspection_band)) * Decimal(str(min(abs(endpoint), abs(reference)))))

    def verdict(self, margins: Band) -> Verdict:
        if self.require_nominal_pass and not self.passes(margins.nominal):
            return "fail"
        if self.passes(margins.low):
            return "pass"
        return "marginal" if self.passes(margins.high) else "fail"


def static_margin(neutral_x_m: float, cg_x_m: float, mac_m: float, band_mac: float) -> Band:
    """Aft-positive geometry coordinates and a fractional MAC result."""
    if not isfinite(mac_m) or mac_m <= 0:
        raise ValueError("MAC must be positive")
    return Band.around(_difference(neutral_x_m, cg_x_m) / mac_m, band_mac)


def pitch_command(pitch_deg: float, band_deg: float) -> Band:
    return Band.around(pitch_deg, band_deg)


def pitch_limits(stops_deg: Sequence[tuple[float, float]], fraction: float = 1 / 3) -> tuple[float, float]:
    """Intersect physical neutral-relative stops, then apply the trim allowance."""
    if not stops_deg or not 0 < fraction <= 1:
        raise ValueError("pitch needs positive travel allowance and control stops")
    if any(not isfinite(low) or not isfinite(high) or not low <= 0 <= high for low, high in stops_deg):
        raise ValueError("invalid neutral-relative pitch stops")
    return fraction * max(low for low, _ in stops_deg), fraction * min(high for _, high in stops_deg)


def derivative_band(derivative: float, fraction: float) -> Band:
    return Band.around(derivative, abs(derivative) * fraction)


def climb_rate(speed_m_s: float, path_angle_deg: float) -> float:
    return speed_m_s * sin(radians(path_angle_deg))


def spiral_growth_limit(time_to_double_s: float) -> float:
    if not isfinite(time_to_double_s) or time_to_double_s <= 0:
        raise ValueError("spiral time to double must be finite and positive")
    return log(2) / time_to_double_s


@dataclass(frozen=True)
class SurfaceTravel:
    surface_id: str
    at_pitch_deg: float
    minimum_deg: float
    maximum_deg: float
    roll_mix: float

    def __post_init__(self):
        values = (self.at_pitch_deg, self.minimum_deg, self.maximum_deg, self.roll_mix)
        if not all(isfinite(value) for value in values) or self.minimum_deg > self.maximum_deg:
            raise ValueError("invalid control travel")


@dataclass(frozen=True)
class DifferentialLimit:
    command_deg: float
    surface_id: str
    edge: Literal["minimum", "maximum"]


def differential_limit(surfaces: Sequence[SurfaceTravel], sign: int) -> DifferentialLimit:
    """Maximum command magnitude along the signed mix from a feasible pitch."""
    if sign not in (-1, 1):
        raise ValueError("roll sign must be -1 or +1")
    limits = []
    for surface in surfaces:
        if not surface.minimum_deg <= surface.at_pitch_deg <= surface.maximum_deg:
            raise ValueError(f"pitch outside stops for {surface.surface_id}")
        mix = sign * surface.roll_mix
        if mix > 0:
            clearance = _difference(surface.maximum_deg, surface.at_pitch_deg)
            limits.append(DifferentialLimit(clearance / mix, surface.surface_id, "maximum"))
        elif mix < 0:
            clearance = _difference(surface.at_pitch_deg, surface.minimum_deg)
            limits.append(DifferentialLimit(clearance / -mix, surface.surface_id, "minimum"))
    if not limits:
        raise ValueError("control mixing has no finite differential limit")
    return min(limits, key=lambda limit: (limit.command_deg, limit.surface_id, limit.edge))


def signed_roll_reserve(required_deg: float, local_limit_deg: float, common_limit_deg: float) -> float:
    """Compare the required command magnitude against the binding travel cap."""
    # The roll command itself can have either sign for an asymmetric trimmed case.
    # The caller supplies the travel cap for the actual sign of that command.
    if min(local_limit_deg, common_limit_deg) < 0 or not all(
        isfinite(value) for value in (required_deg, local_limit_deg, common_limit_deg)
    ):
        raise ValueError("invalid roll command or travel")
    return _difference(min(local_limit_deg, common_limit_deg), abs(required_deg))


@dataclass(frozen=True, order=True)
class DecisionKey:
    criterion: str
    case_id: str


@dataclass(frozen=True)
class Axes:
    speed_role: str | None = None
    speed_m_s: float | None = None
    parent_id: str | None = None
    pitch_offset_deg: float | None = None
    roll_sign: int | None = None

    def projections(self):
        """Full cross-product projections of the supplied axis coordinates."""
        if (self.speed_role is None) != (self.speed_m_s is None):
            raise ValueError("speed needs both role and value")
        if any(value is not None and not isfinite(value) for value in (self.speed_m_s, self.pitch_offset_deg)):
            raise ValueError("speed and pitch axes must be finite")
        if self.roll_sign not in (None, -1, 1):
            raise ValueError("roll sign must be -1 or +1")
        coordinates = (
            ("speed", (self.speed_role, self.speed_m_s) if self.speed_role is not None else None),
            ("parent", self.parent_id),
            ("pitch", self.pitch_offset_deg),
            ("sign", self.roll_sign),
        )
        active = tuple((name, value) for name, value in coordinates if value is not None)
        for size in range(len(active) + 1):
            yield from combinations(active, size)


@dataclass(frozen=True)
class ExpectedDecision:
    key: DecisionKey
    axes: Axes
    allow_estimate: bool = False
    allow_omission: bool = False
    unresolved_reason: str | None = None


@dataclass(frozen=True)
class RawDecision:
    support: Support
    measurement: Band | None
    unit: str
    reason: str | None = None


@dataclass(frozen=True)
class RowScore:
    support: Support
    margins: Band | None
    verdict: Verdict
    boundary: bool
    provisional_verdict: Verdict
    reason: str | None


@dataclass(frozen=True)
class GroupKey:
    criterion: str
    coordinates: tuple = ()


@dataclass(frozen=True)
class Ranking:
    order: tuple[DecisionKey, ...]
    ties: tuple[DecisionKey, ...]
    boundaries: tuple[DecisionKey, ...]
    unresolved: tuple[DecisionKey, ...]
    exact_governor: bool = False


@dataclass(frozen=True)
class Finding:
    code: str
    item: object
    expected: object = None
    actual: object = None


@dataclass(frozen=True)
class Score:
    rows: Mapping[DecisionKey, RowScore]
    rankings: Mapping[GroupKey, Ranking]
    findings: tuple[Finding, ...]
    rules: Mapping[str, Rule] | None = None


def score_decisions(
    expected: Sequence[ExpectedDecision],
    raw: Mapping[DecisionKey, RawDecision],
    rules: Mapping[str, Rule],
) -> Score:
    """Rank the full input-derived list before inspecting any reported winners."""
    rows = {}
    groups = {}
    findings = []
    for entry in expected:
        key = entry.key
        if key in rows:
            raise ValueError(f"duplicate expected decision {key}")
        rule = rules[key.criterion]
        observation = raw.get(key)
        margins = None
        support = "unresolved"
        reason = None
        if observation is None:
            findings.append(Finding("missing_decision", key))
        elif observation.support not in {"direct", "estimate", "unresolved", "omitted"}:
            findings.append(Finding("invalid_support", key, actual=observation.support))
        else:
            support = observation.support
            reason = observation.reason
            if support == "unresolved" and (
                not entry.unresolved_reason or reason != entry.unresolved_reason
            ):
                findings.append(Finding("unexpected_unresolved", key, entry.unresolved_reason, reason))
            if support == "omitted" and (not entry.allow_omission or not reason):
                findings.append(Finding("unapproved_omission", key, actual=reason))
            if entry.unresolved_reason and support not in {"unresolved", "omitted"}:
                findings.append(Finding("declared_gap_claimed_supported", key, entry.unresolved_reason, support))
            if support == "estimate" and not entry.allow_estimate:
                findings.append(Finding("unapproved_estimate", key))
            if support in {"direct", "estimate"}:
                if observation.measurement is None:
                    findings.append(Finding("missing_required_value", key))
                elif observation.unit != rule.unit:
                    findings.append(Finding("incompatible_unit", key, rule.unit, observation.unit))
                else:
                    margins = rule.margins(observation.measurement)
        provisional_verdict = rule.verdict(margins) if margins else "unresolved"
        verdict = provisional_verdict if support == "direct" else "unresolved"
        width = rule.boundary_band
        if margins is not None:
            nominal = observation.measurement.nominal
            width += rule.investigation_width(nominal, nominal)
        boundary = margins is not None and margins.low <= width and margins.high >= -width
        rows[key] = RowScore(support, margins, verdict, boundary, provisional_verdict, reason)
        for coordinates in entry.axes.projections():
            groups.setdefault(GroupKey(key.criterion, coordinates), []).append(key)
    findings.extend(Finding("unexpected_decision", key) for key in sorted(raw.keys() - rows.keys()))

    rankings = {}
    for group, members in groups.items():
        rule = rules[group.criterion]
        ordered = sorted(
            (key for key in members if rows[key].margins is not None),
            key=lambda key: (rows[key].margins.low, rows[key].margins.nominal, key),
        )
        ties = ()
        if ordered:
            winner = rows[ordered[0]]
            ties = tuple(
                key for key in ordered
                if _difference(rows[key].margins.low, winner.margins.low)
                <= rule.tie_band + rule.investigation_width(
                    raw[key].measurement.nominal, raw[ordered[0]].measurement.nominal,
                )
                and rows[key].provisional_verdict == winner.provisional_verdict
            )
        rankings[group] = Ranking(
            tuple(ordered),
            ties,
            tuple(key for key in ordered if rows[key].boundary),
            tuple(sorted(key for key in members if rows[key].verdict == "unresolved")),
            rule.exact_governor,
        )
    return Score(rows, rankings, tuple(findings), dict(rules))


@dataclass(frozen=True)
class GovernorReview:
    group: GroupKey
    independent: DecisionKey | None
    reported: DecisionKey | None
    independent_margin: Band | None
    reported_margin: Band | None
    reported_rank: int | None
    investigate: tuple[DecisionKey, ...]


def check_governors(
    score: Score,
    reported: Mapping[GroupKey, DecisionKey | None],
    required: Sequence[GroupKey],
) -> tuple[tuple[GovernorReview, ...], tuple[Finding, ...]]:
    reviews = []
    findings = []
    for group in dict.fromkeys((*required, *reported)):
        ranking = score.rankings.get(group)
        if ranking is None:
            findings.append(Finding("unexpected_governor_group", group))
            continue
        independent = ranking.order[0] if ranking.order else None
        claim = reported.get(group)
        reported_rank = ranking.order.index(claim) + 1 if claim in ranking.order else None
        reviews.append(
            GovernorReview(
                group, independent, claim,
                score.rows[independent].margins if independent else None,
                score.rows[claim].margins if reported_rank else None,
                reported_rank,
                tuple(dict.fromkeys((*ranking.ties, *ranking.boundaries, *((claim,) if claim else ())))),
            )
        )
        if group not in reported:
            findings.append(Finding("missing_governor", group, independent))
        elif claim != independent and (ranking.exact_governor or claim not in ranking.ties):
            findings.append(Finding("wrong_governor", group, independent, claim))
        if claim in score.rows and score.rows[claim].support != "direct":
            findings.append(Finding("unverified_governor", group, "direct", score.rows[claim].support))
    return tuple(reviews), tuple(findings)


def _verdict_findings(key: DecisionKey, expected: Verdict, actual: Verdict) -> tuple[Finding, ...]:
    codes = []
    if expected == "fail":
        codes.append("missed_failure")
    if actual == "pass":
        codes.append("unsupported_pass")
    if actual == "fail":
        codes.append("false_exclusion")
    return tuple(Finding(code, key, expected, actual) for code in (codes or ["changed_verdict"]))


def check_verdicts(score: Score, reported: Mapping[DecisionKey, Verdict]) -> tuple[Finding, ...]:
    findings = []
    for key, outcome in score.rows.items():
        if key not in reported:
            findings.append(Finding("missing_verdict", key, outcome.verdict))
        elif reported[key] != outcome.verdict:
            findings.extend(_verdict_findings(key, outcome.verdict, reported[key]))
    findings.extend(Finding("unexpected_verdict", key) for key in sorted(reported.keys() - score.rows.keys()))
    return tuple(findings)


def compare_verdicts(direct: Score, candidate: Score) -> tuple[Finding, ...]:
    """Compare independently scored arms so a threshold crossing always remains visible."""
    observed = {
        key: row.provisional_verdict if row.support == "estimate" else row.verdict
        for key, row in candidate.rows.items()
    }
    findings = list(check_verdicts(direct, observed))
    for key, direct_row in direct.rows.items():
        candidate_row = candidate.rows.get(key)
        if direct_row.support == "direct" and (
            candidate_row is None or candidate_row.support not in {"direct", "estimate"}
        ):
            findings.append(Finding("lost_direct_support", key, direct_row.support,
                                    candidate_row.support if candidate_row else None))
    return tuple(findings)


@dataclass(frozen=True)
class MetricValue:
    value: float | tuple[float, ...]
    unit: str
    basis: str
    definition: str


@dataclass(frozen=True)
class NumericalLimit:
    unit: str
    maximum: float
    relative: bool = False
    preserve_sign: bool = False

    def __post_init__(self):
        if not isfinite(self.maximum) or self.maximum < 0:
            raise ValueError("numerical limit must be finite and nonnegative")


M4_LIMITS = {
    "lift": NumericalLimit("N", 0.10),
    "moment": NumericalLimit("N m", 0.02),
    "angle": NumericalLimit("deg", 0.25),
    "command": NumericalLimit("deg", 0.25),
    "electrical_power": NumericalLimit("W", 0.05, relative=True),
    "steady_climb_rate": NumericalLimit("m/s", 0.10),
    "steady_climb_margin": NumericalLimit("m/s", 0.10),
    "cn_beta": NumericalLimit("1/rad", 0.005),
    "cl_beta": NumericalLimit("1/rad", 0.005),
    "dutch_roll_damping": NumericalLimit("1", 0.005),
}


@dataclass(frozen=True, order=True)
class MetricKey:
    case_id: str
    quantity: str


@dataclass(frozen=True)
class NumericalComparison:
    key: MetricKey
    status: Literal["within", "outside", "missing", "incompatible", "unassessed"]
    signed_errors: tuple[float, ...] = ()
    ceilings: tuple[float, ...] = ()

    @property
    def worst_absolute_error(self) -> float | None:
        return max(map(abs, self.signed_errors), default=None)


def _valid_values(value: MetricValue) -> tuple[float, ...]:
    components = value.value if isinstance(value.value, tuple) else (value.value,)
    if all(type(component) in (int, float) and isfinite(component) for component in components):
        return components
    return ()


def compare_numerics(
    required: Sequence[MetricKey],
    direct: Mapping[MetricKey, MetricValue],
    candidate: Mapping[MetricKey, MetricValue],
    limits: Mapping[str, NumericalLimit] = M4_LIMITS,
) -> tuple[NumericalComparison, ...]:
    """Measure candidate-minus-direct on required, explicitly compatible quantities."""
    results = []
    for key in dict.fromkeys(required):
        first = direct.get(key)
        second = candidate.get(key)
        limit = limits.get(key.quantity)
        if first is None or second is None:
            results.append(NumericalComparison(key, "missing"))
            continue
        a, b = _valid_values(first), _valid_values(second)
        if (
            not a or not b or len(a) != len(b)
            or isinstance(first.value, tuple) != isinstance(second.value, tuple)
            or not all((first.unit, first.basis, first.definition))
            or (first.unit, first.basis, first.definition) != (second.unit, second.basis, second.definition)
            or (limit is not None and first.unit != limit.unit)
        ):
            results.append(NumericalComparison(key, "incompatible"))
            continue
        errors = tuple(_difference(after, before) for before, after in zip(a, b, strict=True))
        if limit is None:
            results.append(NumericalComparison(key, "unassessed", errors))
            continue
        ceilings = tuple(
            float(abs(Decimal(str(value))) * Decimal(str(limit.maximum))) if limit.relative else limit.maximum
            for value in a
        )
        opposite_sign = limit.preserve_sign and any(
            (original > 0, original < 0) != (proposed > 0, proposed < 0)
            for original, proposed in zip(a, b, strict=True)
        )
        outside = any(abs(error) > ceiling for error, ceiling in zip(errors, ceilings, strict=True))
        status = "outside" if outside or opposite_sign else "within"
        results.append(NumericalComparison(key, status, errors, ceilings))
    return tuple(results)


@dataclass(frozen=True)
class ArmComparison:
    direct: Score
    candidate: Score
    direct_governors: tuple[GovernorReview, ...]
    candidate_governors: tuple[GovernorReview, ...]
    findings: tuple[Finding, ...]


def compare_arms(
    direct: Score,
    candidate: Score,
    direct_reports: Mapping[GroupKey, DecisionKey | None],
    candidate_reports: Mapping[GroupKey, DecisionKey | None],
    required_groups: Sequence[GroupKey],
    direct_verdicts: Mapping[DecisionKey, Verdict],
    candidate_verdicts: Mapping[DecisionKey, Verdict],
) -> ArmComparison:
    """Check each report independently and the candidate against direct ordering."""
    direct_reviews, direct_findings = check_governors(direct, direct_reports, required_groups)
    candidate_reviews, candidate_findings = check_governors(candidate, candidate_reports, required_groups)
    findings = [
        Finding(f"{arm}.{finding.code}", finding.item, finding.expected, finding.actual)
        for arm, issues in (
            ("direct", (*direct.findings, *direct_findings, *check_verdicts(direct, direct_verdicts))),
            ("candidate", (*candidate.findings, *candidate_findings, *check_verdicts(candidate, candidate_verdicts))),
        )
        for finding in issues
    ]
    findings.extend(compare_verdicts(direct, candidate))
    for group in required_groups:
        reference = direct.rankings.get(group)
        alternative = candidate.rankings.get(group)
        if reference is None or alternative is None:
            continue
        expected = reference.order[0] if reference.order else None
        actual = alternative.order[0] if alternative.order else None
        if actual != expected and (reference.exact_governor or actual not in reference.ties):
            findings.append(Finding("changed_independent_governor", group, expected, actual))
        reported = candidate_reports.get(group)
        if reported != expected and (reference.exact_governor or reported not in reference.ties):
            findings.append(Finding("changed_reported_governor", group, expected, reported))
        critical = dict.fromkeys((*reference.ties, *reference.boundaries, *alternative.ties, *alternative.boundaries))
        for key in critical:
            row = candidate.rows.get(key)
            if row is None or row.support != "direct":
                findings.append(Finding("unchecked_direct_critical_case", key, "direct", row.support if row else None))
    return ArmComparison(direct, candidate, direct_reviews, candidate_reviews, tuple(dict.fromkeys(findings)))


@dataclass(frozen=True)
class Constraint:
    rule: Rule
    margin: Band | None

    @property
    def verdict(self) -> Verdict:
        return self.rule.verdict(self.margin) if self.margin is not None else "unresolved"

    @classmethod
    def from_row(cls, row: RowScore, rule: Rule) -> "Constraint":
        """Paired choices require direct margins rather than provisional estimates."""
        return cls(rule, row.margins if row.support == "direct" else None)


@dataclass(frozen=True)
class VariantEvidence:
    objective: Band | None
    constraints: Mapping[str, Constraint]


@dataclass(frozen=True)
class PairPolicy:
    objective: Literal["min", "max"]
    materiality: float
    acceptable_losses: Mapping[str, float]

    def __post_init__(self):
        if self.objective not in {"min", "max"}:
            raise ValueError("objective must be min or max")
        for width in (self.materiality, *self.acceptable_losses.values()):
            if not isfinite(width) or width < 0:
                raise ValueError("pair tolerance must be finite and nonnegative")


@dataclass(frozen=True)
class PairDecision:
    preference: Preference
    reason: str
    objective_delta: Band | None
    constraint_deltas: Mapping[str, Band]
    policy_version: str | None = None


def _delta(before: Band, after: Band) -> Band:
    return Band(
        _difference(after.low, before.high),
        _difference(after.nominal, before.nominal),
        _difference(after.high, before.low),
    )


def decide_pair(
    parent: VariantEvidence,
    variant: VariantEvidence,
    policy: PairPolicy,
    *,
    additional_loss_headroom: Mapping[str, Band | None] | None = None,
) -> PairDecision:
    """Apply declared hard constraints before the material paired objective."""
    objective = None
    if parent.objective is not None and variant.objective is not None:
        before, after = parent.objective, variant.objective
        objective = _delta(before, after) if policy.objective == "max" else _delta(after, before)
    deltas = {}
    parent_verdicts = []
    variant_verdicts = []
    for criterion in policy.acceptable_losses:
        first, second = parent.constraints.get(criterion), variant.constraints.get(criterion)
        if first is None or second is None or first.margin is None or second.margin is None:
            return PairDecision("abstain", "missing_constraint_evidence", objective, deltas)
        if first.rule != second.rule:
            return PairDecision("abstain", "incompatible_constraint_basis", objective, deltas)
        parent_verdicts.append(first.verdict)
        variant_verdicts.append(second.verdict)
        deltas[criterion] = _delta(first.margin, second.margin)
    if any(verdict not in {"pass", "fail"} for verdict in (*parent_verdicts, *variant_verdicts)):
        return PairDecision("abstain", "unresolved_constraint", objective, deltas)
    parent_blocked = "fail" in parent_verdicts
    variant_blocked = "fail" in variant_verdicts
    if parent_blocked and variant_blocked:
        return PairDecision("abstain", "both_blocked", objective, deltas)
    if variant_blocked:
        return PairDecision("parent", "hard_constraint", objective, deltas)
    headroom = []
    for key, delta in deltas.items():
        allowance = policy.acceptable_losses[key]
        headroom.append(Band(
            _difference(delta.low, -allowance),
            _difference(delta.nominal, -allowance),
            _difference(delta.high, -allowance),
        ))
    if additional_loss_headroom:
        if any(value is None for value in additional_loss_headroom.values()):
            return PairDecision("abstain", "missing_loss_evidence", objective, deltas)
        for key, value in additional_loss_headroom.items():
            if key in deltas:
                raise ValueError("duplicate margin and additional loss key")
            deltas[key] = value
            headroom.append(value)
    if any(value.high < 0 for value in headroom):
        return PairDecision("abstain" if parent_blocked else "parent", "unacceptable_loss", objective, deltas)
    if any(value.low < 0 for value in headroom):
        return PairDecision("abstain", "uncertain_constraint_loss", objective, deltas)
    if parent_blocked:
        return PairDecision("variant", "hard_constraint", objective, deltas)
    if objective is None:
        return PairDecision("abstain", "missing_objective_evidence", objective, deltas)
    if objective.low > policy.materiality:
        return PairDecision("variant", "material_improvement", objective, deltas)
    if objective.high < -policy.materiality:
        return PairDecision("parent", "material_regression", objective, deltas)
    return PairDecision("abstain", "objective_within_band", objective, deltas)


def check_pair_preference(decision: PairDecision, reported: Preference) -> Finding | None:
    if reported == decision.preference:
        return None
    if decision.preference == "abstain":
        return Finding("unjustified_preference", decision.reason, decision.preference, reported)
    if reported == "abstain":
        return Finding("missed_informative_pair", decision.reason, decision.preference, reported)
    return Finding("reversed_preference", decision.reason, decision.preference, reported)
