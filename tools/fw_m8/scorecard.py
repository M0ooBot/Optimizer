"""Aggregate predeclared M8 campaign evidence without hiding failed gates."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from math import isfinite
from typing import Literal, Mapping, Sequence

from .policy import VERSION
from .scoring import (
    ArmComparison, DecisionKey, MetricKey, NumericalComparison, PairDecision, Preference, Score, check_pair_preference,
)

ARMS = ("D", "R", "F")
ARM_ROTATIONS = (ARMS, ("R", "F", "D"), ("F", "D", "R"))
Arm = Literal["D", "R", "F"]
Outcome = Literal["complete", "failed", "incomplete", "infrastructure_failure"]


@dataclass(frozen=True)
class Configuration:
    binary: str
    workload: str
    schedule: str
    workers: str
    reductions: str | None


@dataclass(frozen=True)
class Collapse:
    arm: Arm
    retained: Arm
    reason: str


@dataclass(frozen=True)
class Design:
    id: str
    family: str
    input_sha256: str
    expected_cases: int
    parent: str | None = None
    required_decisions: frozenset[DecisionKey] = frozenset()
    required_metrics: frozenset[MetricKey] = frozenset()
    approved_omissions: int = 0


@dataclass(frozen=True)
class Coverage:
    expected: int
    attempted: int
    supported: int
    estimated: int
    unresolved: int
    missing: int
    omitted: int = 0

    def __post_init__(self):
        values = (self.expected, self.attempted, self.supported, self.estimated,
                  self.unresolved, self.missing, self.omitted)
        if (
            any(type(value) is not int or value < 0 for value in values)
            or self.attempted > self.expected
            or self.expected != sum(values[2:])
        ):
            raise ValueError("inconsistent coverage denominator")


@dataclass(frozen=True)
class MissionAttempt:
    design: str
    arm: Arm
    number: int
    input_sha256: str
    configuration: Configuration
    outcome: Outcome
    coverage: Coverage | None = None
    independent_score: Score | None = None
    failed_gates: tuple[str, ...] = ()
    gaps: tuple[str, ...] = ()
    infrastructure_reason: str | None = None
    infrastructure_receipt_sha256: str | None = None
    diagnostic_gaps: tuple[str, ...] = ()


@dataclass(frozen=True)
class Comparison:
    design: str
    arms: tuple[Arm, Arm]
    decisions: ArmComparison | None = None
    numerics: tuple[NumericalComparison, ...] = ()
    native_equivalence: bool | None = None
    policy_version: str | None = None


@dataclass(frozen=True)
class PairOutcome:
    parent: str
    arm: Arm
    independent: PairDecision
    observed: Preference


@dataclass(frozen=True)
class ReviewOutcome:
    parent: str
    arm: Arm
    parent_only_access: bool
    sealed_before_disclosure: bool
    independent: PairDecision | None
    observed: Preference
    sealed_review_sha256: str
    variant: Design
    variant_attempts: tuple[MissionAttempt, ...]
    variant_comparisons: tuple[Comparison, ...]


@dataclass(frozen=True)
class Claim:
    name: str
    arm: Arm
    families: tuple[str, ...]
    select_variants: bool = False
    exact_review: bool = False
    full_scope: bool = True


@dataclass(frozen=True)
class Discrepancy:
    code: str
    design: str | None = None
    arm: Arm | None = None
    detail: str | None = None


@dataclass(frozen=True)
class FamilyCount:
    expected_missions: int
    first_attempts: int
    first_completes: int
    repeats: int
    final_completes: int
    row_coverage: Mapping[str, int]
    informative_pairs: int


@dataclass(frozen=True)
class ClaimResult:
    claim: Claim
    eligible: bool
    restrictions: tuple[Discrepancy, ...]
    families: Mapping[str, FamilyCount]
    equal_family_completion: float
    pair_confusion: Mapping[tuple[Preference | Literal["missing"], Preference | Literal["missing"]], int]


@dataclass(frozen=True)
class Scorecard:
    attempts: tuple[MissionAttempt, ...]
    comparisons: tuple[Comparison, ...]
    pairs: tuple[PairOutcome, ...]
    reviews: tuple[ReviewOutcome, ...]
    arm_families: Mapping[tuple[str, Arm], FamilyCount]
    findings: tuple[Discrepancy, ...]
    claims: tuple[ClaimResult, ...]


def _matrix(configurations: Mapping[Arm, Configuration], collapses: Sequence[Collapse]) -> dict[Arm, Arm]:
    if configurations.keys() != set(ARMS):
        raise ValueError("matrix requires D, R and F configurations")
    d, r, f = (configurations[arm] for arm in ARMS)
    if any(not all((config.binary, config.workload, config.schedule, config.workers)) for config in (d, r, f)):
        raise ValueError("matrix identities must be present")
    if d.reductions is not None or d.binary != r.binary:
        raise ValueError("D must be exhaustive and D/R must use the same stock binary")
    if (r.workload, r.schedule, r.workers, r.reductions) != (f.workload, f.schedule, f.workers, f.reductions):
        raise ValueError("R and F must use matched work, reductions and worker settings")
    retained = dict(zip(ARMS, ARMS, strict=True))
    for collapse in collapses:
        if (
            collapse.arm not in ARMS or collapse.retained not in ARMS
            or ARMS.index(collapse.retained) >= ARMS.index(collapse.arm)
            or retained[collapse.arm] != collapse.arm or retained[collapse.retained] != collapse.retained
            or not collapse.reason.strip()
            or configurations[collapse.arm] != configurations[collapse.retained]
        ):
            raise ValueError("collapse requires a recorded reason and identical retained configuration")
        retained[collapse.arm] = collapse.retained
    for index, first in enumerate(ARMS):
        for second in ARMS[index + 1:]:
            if configurations[first] == configurations[second] and retained[first] != retained[second]:
                raise ValueError("identical arms require a predeclared collapse")
    return retained


def _designs(designs: Sequence[Design]) -> dict[str, Design]:
    by_id = {}
    bindings = set()
    children = set()
    for design in designs:
        if (
            not all((design.id, design.family, design.input_sha256)) or design.id in by_id
            or design.input_sha256 in bindings or type(design.expected_cases) is not int
            or design.expected_cases <= 0 or type(design.approved_omissions) is not int
            or not 0 <= design.approved_omissions < design.expected_cases
        ):
            raise ValueError("duplicate or incomplete bound design")
        by_id[design.id] = design
        bindings.add(design.input_sha256)
    for design in designs:
        if design.parent is None:
            continue
        parent = by_id.get(design.parent)
        if parent is None or parent.family != design.family or parent.parent is not None or parent.id in children:
            raise ValueError("variant must bind one distinct parent in the same family")
        children.add(parent.id)
    if not by_id or any(row.parent is None and row.id not in children for row in by_id.values()):
        raise ValueError("each registered parent needs one registered variant")
    return by_id


def _attempts(designs, configurations, retained, attempts, retry_reasons):
    grouped = defaultdict(list)
    findings = []
    for attempt in attempts:
        design = designs.get(attempt.design)
        if design is None or attempt.arm not in ARMS or retained[attempt.arm] != attempt.arm:
            findings.append(Discrepancy("unplanned_attempt", attempt.design, attempt.arm))
            continue
        key = attempt.design, attempt.arm
        grouped[key].append(attempt)
        if type(attempt.number) is not int:
            findings.append(Discrepancy("invalid_attempt_number", *key))
        if attempt.configuration != configurations[attempt.arm] or attempt.input_sha256 != design.input_sha256:
            findings.append(Discrepancy("attempt_binding_mismatch", *key))
        if attempt.outcome not in {"complete", "failed", "incomplete", "infrastructure_failure"}:
            findings.append(Discrepancy("unknown_attempt_outcome", *key))
        if attempt.outcome == "infrastructure_failure" and not (
            attempt.infrastructure_reason in retry_reasons and attempt.infrastructure_receipt_sha256
            and not attempt.failed_gates and attempt.independent_score is None
        ):
            findings.append(Discrepancy("unsubstantiated_infrastructure_failure", *key))

    for (design, arm), run in grouped.items():
        if not (
            [attempt.number for attempt in run] == [1]
            or ([attempt.number for attempt in run] == [1, 2]
                and run[0].outcome == "infrastructure_failure"
                and run[0].infrastructure_reason in retry_reasons and run[0].infrastructure_receipt_sha256
                and not run[0].failed_gates and run[0].independent_score is None)
        ):
            findings.append(Discrepancy("unapproved_attempt_sequence", design, arm))
    return grouped, findings


def _check_order(designs, retained, attempts, scoped, required):
    observed = tuple((row.design, row.arm) for row in attempts
                     if row.number == 1 and row.design in scoped and row.arm in required)
    observed_set = set(observed)
    planned = tuple(
        (design, arm)
        for index, design in enumerate(designs) if design in scoped
        for arm in dict.fromkeys(retained[arm] for arm in ARM_ROTATIONS[index % len(ARM_ROTATIONS)])
        if (design, arm) in observed_set
    )
    return observed == planned


def _index(rows, key, valid, code, affected_arm):
    indexed = {}
    findings = []
    for row in rows:
        identity = key(row)
        if identity in indexed or not valid(identity):
            findings.append(Discrepancy(code, identity[0], affected_arm(identity)))
        else:
            indexed[identity] = row
    return indexed, findings


def _distinct_comparisons(retained, arm):
    pairs = {"D": (), "R": (("D", "R"),), "F": (("D", "R"), ("R", "F"), ("D", "F"))}
    distinct = {}
    for first, second in pairs[arm]:
        if retained[first] != retained[second]:
            identity = retained[first], retained[second], (first, second) == ("R", "F")
            distinct.setdefault(identity, (first, second))
    return tuple(distinct.values())


def _comparison_issues(design, pairs, comparisons, grouped, retained):
    findings = []
    for first, second in pairs:
        comparison = comparisons.get((design.id, (first, second)))
        if comparison is None:
            findings.append(Discrepancy("missing_comparison", design.id, second, first))
            continue
        if (first, second) == ("R", "F"):
            if comparison.native_equivalence is not True:
                findings.append(Discrepancy("native_equivalence_unproven", design.id, second, first))
        else:
            if comparison.policy_version != VERSION:
                findings.append(Discrepancy("unregistered_comparison_policy", design.id, second, first))
            if (
                comparison.decisions is None or not design.required_decisions
                or comparison.decisions.direct.rows.keys() != design.required_decisions
                or comparison.decisions.candidate.rows.keys() != design.required_decisions
            ):
                findings.append(Discrepancy("missing_decision_comparison", design.id, second, first))
            else:
                first_attempts = grouped.get((design.id, retained[first]), ())
                second_attempts = grouped.get((design.id, retained[second]), ())
                if (
                    not first_attempts or not second_attempts
                    or comparison.decisions.direct != first_attempts[-1].independent_score
                    or comparison.decisions.candidate != second_attempts[-1].independent_score
                ):
                    findings.append(Discrepancy("comparison_score_binding_mismatch", design.id, second, first))
            if comparison.decisions is not None and comparison.decisions.findings:
                findings.extend(
                    Discrepancy(finding.code, design.id, second, first) for finding in comparison.decisions.findings
                )
            if not design.required_metrics or {row.key for row in comparison.numerics} != design.required_metrics:
                findings.append(Discrepancy("missing_numerical_comparison", design.id, second, first))
            metric_keys = set()
            for row in comparison.numerics:
                detail = f"{first}/{row.key.case_id}/{row.key.quantity}"
                if row.key in metric_keys:
                    findings.append(Discrepancy("duplicate_numerical_case", design.id, second, detail))
                metric_keys.add(row.key)
                if row.status != "within":
                    findings.append(Discrepancy(f"numerical_{row.status}", design.id, second, detail))
                elif (
                    not row.signed_errors or len(row.signed_errors) != len(row.ceilings)
                    or any(not isfinite(error) or not isfinite(ceiling) or abs(error) > ceiling
                           for error, ceiling in zip(row.signed_errors, row.ceilings, strict=True))
                ):
                    findings.append(Discrepancy("unproven_numerical_case", design.id, second, detail))
    return findings


def _run_issues(design, required, grouped):
    findings = []
    for arm in required:
        run = grouped.get((design.id, arm))
        if not run or run[-1].outcome != "complete":
            findings.append(Discrepancy("incomplete_mission", design.id, arm))
            continue
        result = run[-1]
        if (
            result.independent_score is None or result.coverage is None or not design.required_decisions
            or result.independent_score.rows.keys() != design.required_decisions
        ):
            findings.append(Discrepancy("missing_independent_evidence", design.id, arm))
        elif (
            result.coverage.expected != design.expected_cases or result.coverage.missing
            or not result.coverage.supported or result.coverage.omitted > design.approved_omissions
        ):
            findings.append(Discrepancy("incomplete_case_coverage", design.id, arm))
        if result.independent_score is not None:
            findings.extend(
                Discrepancy(finding.code, design.id, arm) for finding in result.independent_score.findings
            )
        findings.extend(Discrepancy("failed_gate", design.id, arm, name) for name in result.failed_gates)
        findings.extend(Discrepancy("independent_evidence_gap", design.id, arm, gap) for gap in result.gaps)
    return findings


def _review_issue(review, bound, configurations, retained, required, required_pairs, retry_reasons):
    if not all((review.parent_only_access, review.sealed_before_disclosure,
                review.sealed_review_sha256, review.independent is not None)):
        return "incomplete_blind_review"
    variant = review.variant
    parent = bound[review.parent]
    if (
        variant.parent != parent.id or variant.family != parent.family or not variant.input_sha256
        or variant.id in bound or variant.input_sha256 in {row.input_sha256 for row in bound.values()}
    ):
        return "unbound_exact_edit_revision"
    grouped, attempt_findings = _attempts(
        {variant.id: variant}, configurations, retained, review.variant_attempts, retry_reasons,
    )
    comparing, comparison_findings = _index(
        review.variant_comparisons, lambda row: (row.design, row.arms),
        lambda key: key[0] == variant.id and key[1] in required_pairs,
        "duplicate_or_unplanned_review_comparison", lambda key: key[1][1],
    )
    if (
        attempt_findings or comparison_findings or _run_issues(variant, required, grouped)
        or _comparison_issues(variant, required_pairs, comparing, grouped, retained)
    ):
        return "incomplete_exact_edit_evidence"
    if review.independent.policy_version != VERSION:
        return "unregistered_review_policy"
    finding = check_pair_preference(review.independent, review.observed)
    return finding.code if finding else None


def _family_count(designs, arm, grouped, informative=0):
    first_attempts = first_completes = repeats = final_completes = 0
    coverage = Counter()
    for design in designs:
        records = grouped.get((design.id, arm), ())
        for record in records:
            if record.number == 1:
                first_attempts += 1
                first_completes += record.outcome == "complete"
            else:
                repeats += 1
        coverage["expected"] += design.expected_cases
        counts = records[-1].coverage if records else None
        final_completes += bool(records and records[-1].outcome == "complete")
        if counts:
            coverage.update({name: value for name, value in vars(counts).items() if name != "expected"})
        else:
            coverage["missing"] += design.expected_cases
    return FamilyCount(
        len(designs), first_attempts, first_completes, repeats, final_completes,
        {field: coverage[field] for field in Coverage.__dataclass_fields__}, informative,
    )


def score_campaign(
    *,
    designs: Sequence[Design],
    configurations: Mapping[Arm, Configuration],
    collapses: Sequence[Collapse],
    attempts: Sequence[MissionAttempt],
    comparisons: Sequence[Comparison],
    pairs: Sequence[PairOutcome],
    reviews: Sequence[ReviewOutcome],
    claims: Sequence[Claim],
    retry_reasons: frozenset[str] = frozenset(),
) -> Scorecard:
    """Preserve first attempts and calculate restrictions at each declared use."""
    bound = _designs(designs)
    retained = _matrix(configurations, collapses)
    grouped, findings = _attempts(bound, configurations, retained, attempts, retry_reasons)
    all_comparisons = _distinct_comparisons(retained, "F")
    comparing, comparison_findings = _index(
        comparisons, lambda row: (row.design, row.arms),
        lambda key: key[0] in bound and key[1] in all_comparisons, "duplicate_or_unplanned_comparison", lambda key: key[1][1],
    )
    parents = {row.id for row in designs if row.parent is None}
    retained_arms = set(retained.values())
    pairing, pair_findings = _index(
        pairs, lambda row: (row.parent, row.arm),
        lambda key: key[0] in parents and key[1] in retained_arms, "duplicate_or_unplanned_pair", lambda key: key[1],
    )
    review_index, review_findings = _index(
        reviews, lambda row: (row.parent, row.arm),
        lambda key: key[0] in parents and key[1] in retained_arms, "duplicate_or_unplanned_review", lambda key: key[1],
    )
    findings.extend((*comparison_findings, *pair_findings, *review_findings))
    by_family = defaultdict(list)
    for design in designs:
        by_family[design.family].append(design)
    arm_families = {
        (family, arm): _family_count(family_designs, arm, grouped)
        for family, family_designs in by_family.items()
        for arm in ARMS if arm in retained_arms
    }
    child_ids = {row.parent: row.id for row in designs if row.parent is not None}
    names = set()
    results = []
    for claim in claims:
        if (
            not claim.name or claim.name in names or claim.arm not in ARMS or not claim.families
            or len(claim.families) != len(set(claim.families)) or not set(claim.families) <= by_family.keys()
        ):
            raise ValueError("unbound or duplicate release claim")
        names.add(claim.name)
        arm = retained[claim.arm]
        required = tuple(dict.fromkeys(retained[item] for item in ARMS[:ARMS.index(claim.arm) + 1]))
        comparison_pairs = _distinct_comparisons(retained, claim.arm)
        scoped = {row.id for row in designs if row.family in claim.families}
        restrictions = [
            finding for finding in findings
            if (finding.design in scoped or finding.design not in bound)
            and (finding.arm is None or finding.arm in required)
        ]
        if not _check_order(bound, retained, attempts, scoped, required):
            restrictions.append(Discrepancy("changed_first_attempt_order", arm=arm))
        if claim.full_scope and (len(claim.families) < 3 or len(scoped & parents) < 6):
            restrictions.append(Discrepancy("blind_campaign_minimum_unmet", arm=arm))
        family_counts = {}
        confusion = Counter()
        directions = set()
        eligible_reviews = 0
        design_issues = {
            id_: (*_run_issues(bound[id_], required, grouped),
                  *_comparison_issues(bound[id_], comparison_pairs, comparing, grouped, retained))
            for id_ in sorted(scoped)
        }
        for issues in design_issues.values():
            restrictions.extend(issues)
        for family in claim.families:
            family_designs = by_family[family]
            informative = 0
            for design in family_designs:
                if design.parent is not None:
                    continue
                pair = pairing.get((design.id, arm))
                if claim.select_variants:
                    if pair is None:
                        restrictions.append(Discrepancy("missing_pair", design.id, arm))
                        confusion["missing", "missing"] += 1
                    else:
                        expected = pair.independent.preference
                        confusion[expected, pair.observed] += 1
                        finding = check_pair_preference(pair.independent, pair.observed)
                        if pair.independent.policy_version != VERSION:
                            restrictions.append(Discrepancy("unregistered_pair_policy", design.id, arm))
                        if finding:
                            restrictions.append(Discrepancy(finding.code, design.id, arm))
                        elif pair.independent.policy_version == VERSION and expected != "abstain" and not (
                            design_issues[design.id] or design_issues[child_ids[design.id]]
                        ):
                            informative += 1
                            directions.add(expected)
                review = review_index.get((design.id, arm))
                if claim.exact_review and review is not None:
                    issue = _review_issue(
                        review, bound, configurations, retained, required, comparison_pairs, retry_reasons,
                    )
                    if issue:
                        restrictions.append(Discrepancy(issue, design.id, arm))
                    elif review.independent.preference != "abstain" and not design_issues[design.id]:
                        eligible_reviews += 1
            if claim.select_variants and not informative:
                restrictions.append(Discrepancy("no_informative_family_pair", arm=arm, detail=family))
            family_counts[family] = replace(arm_families[family, arm], informative_pairs=informative)
        if claim.select_variants and directions != {"parent", "variant"}:
            restrictions.append(Discrepancy("improvement_and_regression_unproven", arm=arm))
        if claim.exact_review and not eligible_reviews:
            restrictions.append(Discrepancy("no_informative_exact_edit_review", arm=arm))
        completion = sum(row.final_completes / row.expected_missions for row in family_counts.values())
        results.append(ClaimResult(
            claim, not restrictions, tuple(restrictions), family_counts, completion / len(family_counts), dict(confusion),
        ))
    return Scorecard(
        tuple(attempts), tuple(comparisons), tuple(pairs), tuple(reviews), arm_families, tuple(findings), tuple(results),
    )
