"""Cruise stability summaries and replay comparisons from saved checks."""

from collections import Counter
from math import isfinite, log


REQUIREMENTS = ("W6", "W12")
ASSESSMENTS = ("pass", "marginal", "fail", "unresolved")
_SEVERITY = {"fail": 0, "marginal": 1, "pass": 2, "unresolved": 3}
_LATERAL_TERMS = ("CYb", "CYp", "CYr", "Clb", "Clp", "Clr", "Cnb", "Cnp", "Cnr")


def _finite(value):
    return type(value) in (float, int) and isfinite(value)


def _metric(quantity, units, value, limit, comparison, band, scale):
    sign = 1 if comparison == "minimum" else -1
    band = [point for point in band if _finite(point)]
    margin = sign * (value - limit)
    worst = min(sign * (point - limit) for point in band)
    return dict(quantity=quantity, units=units, value=value, limit=limit, comparison=comparison,
                margin=margin, uncertainty_band=[min(band), max(band)], worst_margin=worst,
                assessment=("fail" if margin < 0 or (margin == 0 and comparison == "strict maximum")
                            else "marginal" if worst < 0 or (worst == 0 and comparison == "strict maximum")
                            else "pass"),
                normalized_worst_margin=worst / scale) if band else None


def _direction_metrics(evidence):
    cnb, clb, limit = (evidence.get(key) for key in
                       ("Cn_beta_per_rad", "Cl_beta_per_rad", "Cn_beta_min_per_rad"))
    if not all(map(_finite, (cnb, clb, limit))):
        return []
    scale = abs(limit) or 1
    return [
        _metric("Cn_beta", "1/rad", cnb, limit, "minimum",
                [cnb, *evidence.get("Cn_beta_band_per_rad", ())], scale),
        _metric("Cl_beta", "1/rad", clb, 0, "strict maximum",
                [clb, *evidence.get("Cl_beta_band_per_rad", ())], scale),
    ]


def _dynamics_metrics(evidence):
    expected = evidence.get("expected", {})
    derivatives = evidence.get("derivatives", {})
    damping_min = evidence.get("dutch_roll_damping_min")
    spiral_min = evidence.get("spiral_time_to_double_min_s")
    if (not expected or not evidence.get("inertia_kg_m2")
            or not all(_finite(derivatives.get(name)) for name in _LATERAL_TERMS)
            or not _finite(damping_min) or not _finite(spiral_min) or spiral_min <= 0):
        return []
    sensitivity = evidence.get("sensitivity", ())
    samples = [expected, *sensitivity]
    spiral_max = log(2) / spiral_min
    specs = (
        ("Dutch roll damping", "ratio", "dutch_roll_damping_ratio", damping_min, "minimum", abs(damping_min) or 1),
        ("Roll eigenvalue", "1/s", "roll_eigenvalue_per_s", 0, "strict maximum", 1),
        ("Spiral eigenvalue", "1/s", "spiral_eigenvalue_per_s", spiral_max, "maximum", spiral_max),
    )
    metrics = [_metric(quantity, units, expected[key], limit, comparison,
                       [row.get(key) for row in samples], scale)
               for quantity, units, key, limit, comparison, scale in specs if _finite(expected.get(key))]
    missing_modes = "distinct Dutch roll, roll and spiral modes"
    if any(missing_modes in row.get("failures", ()) for row in samples):
        status = "fail" if missing_modes in expected.get("failures", ()) else "marginal"
        metrics.append(dict(quantity=missing_modes, assessment=status, units=None, value=None,
                            limit=None, comparison=None, margin=None, uncertainty_band=None,
                            worst_margin=None, normalized_worst_margin=None))
    return metrics


def _rank(item):
    margin = item["normalized_worst_margin"]
    return _SEVERITY[item["assessment"]], margin if margin is not None else float("-inf")


def _case(requirement, row):
    condition = row["condition"]
    case_id = row["id"]
    pointer = case_id.replace("~", "~0").replace("/", "~1")
    evidence_link = f"/records/{pointer}/checks/{requirement}/evidence"
    links = {"case": f"/records/{pointer}", "derivatives": f"/records/{pointer}/state/avl/stability"}
    if requirement == "W12":
        links.update(inertia=f"{evidence_link}/inertia_kg_m2", modes=f"{evidence_link}/expected",
                     sensitivity=f"{evidence_link}/sensitivity")
    else:
        links["directional"] = evidence_link
    check = row.get("checks", {}).get(requirement, {})
    if "profile_derivatives_sha256" in check:
        source = f"/records/{pointer}/profile_derivatives"
        links.update(derivatives=f"{source}/combined", raw_ST=f"{source}/raw",
                     profile_increments=f"{source}/increment", signed_observations=source)
    evidence = check.get("evidence", {})
    metrics = _direction_metrics(evidence) if requirement == "W6" else _dynamics_metrics(evidence)
    observed = check.get("assessment", "unresolved")
    limiting = min(metrics, key=_rank, default=None)
    if observed not in ASSESSMENTS or (observed != "unresolved" and limiting is None):
        observed = "unresolved"
    conditional = bool(check.get("conditional")) and observed != "unresolved"
    return dict(case_id=case_id, day=condition["day"], mass_case=condition["mass_case"],
                mass_kg=condition.get("mass_kg"), placement=condition["placement"],
                power_state=row["mode"], assessment="unresolved" if conditional else observed,
                observed_assessment=observed, conditional=conditional, supported=observed != "unresolved",
                reason=(check.get("reason") if observed != "unresolved" or not metrics
                        else "Supported cruise stability evidence unavailable") or
                       "Supported cruise stability evidence unavailable",
                metrics=metrics, limiting=limiting, evidence_links=links,
                **({"method": check["method"]} if "method" in check else {}))


def _summary(cases):
    tally = Counter(row["assessment"] for row in cases)
    counts = {name: tally[name] for name in ASSESSMENTS}
    counts.update(applicable=len(cases), conditional=sum(row["conditional"] for row in cases))
    assessment = next((status for status in ("fail", "unresolved", "marginal", "pass") if tally[status]),
                      "inapplicable")
    supported = [row for row in cases if row["supported"] and not row["conditional"]]
    governing = min(supported, key=lambda row: (*_rank(row["limiting"]), row["case_id"]), default=None)
    if governing:
        fields = ("case_id", "day", "mass_case", "mass_kg", "placement", "power_state", "evidence_links")
        governing = {key: governing[key] for key in (*fields, "method") if key in governing} | governing["limiting"]
    return dict(assessment=assessment, counts=counts, governing=governing)


def summarize_cruise_stability(rows):
    """Summarize all declared cruise rows, including rows whose checks are missing."""
    cruise = sorted((row for row in rows if row["phase"] == "cruise"), key=lambda row: row["id"])
    result = {}
    for requirement in REQUIREMENTS:
        cases = [_case(requirement, row) for row in cruise]
        days = sorted({row["day"] for row in cases})
        result[requirement] = _summary(cases) | {
            "evidence_level": "cruise stability model result",
            "by_day": {day: _summary([row for row in cases if row["day"] == day]) for day in days},
            "cases": {row["case_id"]: row for row in cases},
        }
    return result


def _metric_comparison(reference, trial):
    direct = {metric["quantity"]: metric for metric in reference["metrics"]} if reference else {}
    candidate = {metric["quantity"]: metric for metric in trial["metrics"]} if trial else {}
    changes = {}
    for quantity in sorted(direct.keys() | candidate.keys()):
        baseline, evaluated = direct.get(quantity), candidate.get(quantity)
        same_limit = all(baseline.get(key) == evaluated.get(key) for key in ("limit", "units", "comparison")) \
            if baseline and evaluated else False
        delta = {field: evaluated[field] - baseline[field]
                 for field in ("margin", "worst_margin")
                 if same_limit and _finite(baseline[field]) and _finite(evaluated[field])}
        changes[quantity] = dict(direct=baseline, candidate=evaluated, matching_limit=same_limit, delta=delta)
    return changes


def compare_cruise_stability(direct, candidate):
    """Compare saved summaries without inferring support or passing numerical tolerances."""
    result = {}
    for requirement in REQUIREMENTS:
        reference, trial = direct[requirement], candidate[requirement]
        baseline, evaluated = reference["cases"], trial["cases"]
        comparisons = {}
        disqualifiers = []
        for case_id in sorted(baseline.keys() | evaluated.keys()):
            expected = baseline.get(case_id)
            actual = evaluated.get(case_id)
            direct_status = expected["assessment"] if expected else "missing"
            candidate_status = actual["assessment"] if actual else "missing"
            if direct_status == "fail" and candidate_status != "fail":
                disqualifiers.append(dict(case_id=case_id, reason="missed direct failure"))
            if (direct_status in ("pass", "marginal") and expected["supported"]
                    and (candidate_status in ("unresolved", "missing") or not actual["supported"])):
                disqualifiers.append(dict(case_id=case_id, reason="lost direct support"))
            if candidate_status == "pass" and (not actual["supported"] or actual["conditional"]
                                               or direct_status in ("unresolved", "missing")):
                disqualifiers.append(dict(case_id=case_id, reason="pass without direct support"))
            comparisons[case_id] = dict(
                direct_assessment=direct_status, candidate_assessment=candidate_status,
                direct_supported=expected["supported"] if expected else False,
                candidate_supported=actual["supported"] if actual else False,
                direct_conditional=expected["conditional"] if expected else False,
                candidate_conditional=actual["conditional"] if actual else False,
                metrics=_metric_comparison(expected, actual),
            )
        days = reference["by_day"].keys() | trial["by_day"].keys()
        result[requirement] = dict(
            disqualifiers=disqualifiers, cases=comparisons,
            governing=dict(direct=reference["governing"], candidate=trial["governing"]),
            by_day={day: dict(direct=reference["by_day"].get(day), candidate=trial["by_day"].get(day))
                    for day in sorted(days)},
        )
    return result
