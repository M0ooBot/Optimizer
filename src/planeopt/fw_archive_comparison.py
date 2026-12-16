"""Compare saved spanwise wind-axis loading without starting a solver."""

from math import fsum, isfinite
from numbers import Real


SPAN_TOL_M = 1e-8
CLOSURE_TOL_N = 1e-4
MIN_SHARE_ABS_CL = .01
MATCH_FIELDS = (
    "geometry_hash", "surface_inclusion", "reference_frame", "normalization",
    "reference_dimensions", "axes_reference", "speed_ms", "atmosphere",
    "sideslip_deg", "power", "controls_deg", "trim_basis", "initialization",
)


def _finite(value):
    return isinstance(value, Real) and not isinstance(value, bool) and isfinite(value)


def _overlap(a, b, c, d):
    return max(0.0, min(b, d) - max(a, c))


def _compatibility(a, b, basis):
    fields = (*MATCH_FIELDS, "alpha_deg" if basis == "fixed_angle" else "lift_n")
    problems = []
    for field in fields:
        x, y = a.get(field), b.get(field)
        if x is None or y is None:
            problems.append({"field": field, "reason": "missing_condition"})
        elif x != y:
            problems.append({"field": field, "reason": "mismatched_condition", "a": x, "b": y})
    return problems


def _strip_inventory(series, lo, hi):
    strips, fin_loads = [], {}
    for row in series.get("rows", []):
        if row.get("support") not in ("available", "supported"):
            continue
        load = row.get("lift_n")
        if not _finite(load):
            continue
        surface = row.get("surface")
        if surface is None:
            continue
        if surface != "wing":
            fin_loads.setdefault(surface, []).append(load)
            continue
        left, right = row.get("y_left_m"), row.get("y_right_m")
        if not (_finite(left) and _finite(right) and lo - SPAN_TOL_M <= left < right <= hi + SPAN_TOL_M):
            continue
        strips.append((left, right, load))
    strips.sort()
    overlap = any(b[0] < a[1] - SPAN_TOL_M for a, b in zip(strips, strips[1:]))
    return strips, {surface: fsum(loads) for surface, loads in fin_loads.items()}, overlap


def _integrate(strips, lo, hi, start=0):
    while start < len(strips) and strips[start][1] <= lo:
        start += 1
    widths, contributions = [], []
    for idx in range(start, len(strips)):
        left, right, force = strips[idx]
        if left >= hi:
            break
        width = _overlap(left, right, lo, hi)
        if width > 0:
            widths.append(width)
            contributions.append(force * width / (right - left))
    return fsum(widths), fsum(contributions), start


def _describe(case, series, edges, center, domain):
    strips, fin_loads, overlap = _strip_inventory(series, *domain)
    native_total = fsum(r[2] for r in strips) if strips else None
    solver_total = case.get("lift_n")
    solver_total = solver_total if _finite(solver_total) else None
    # The lifted wing and the fin contributions must close against the solver total.
    closure = (native_total + fsum(fin_loads.values()) - solver_total
               if solver_total is not None and native_total is not None else None)
    bins = []
    cursor = 0
    for lo, hi in zip(edges, edges[1:]):
        width, force, cursor = _integrate(strips, lo, hi, cursor)
        complete = not overlap and abs(width - (hi - lo)) <= SPAN_TOL_M
        bins.append({
            "y_left_m": lo, "y_right_m": hi, "y_m": (lo + hi) / 2,
            "support": "available" if complete else ("partial" if width > 0 else "unavailable"),
            "covered_width_m": width, "known_lift_n": force if width > 0 else None,
            "lift_n": force if complete else None,
            "lift_density_n_m": force / (hi - lo) if complete else None,
        })
    binned_total = fsum(b["known_lift_n"] for b in bins if b["known_lift_n"] is not None) if strips else None
    regional_width, regional_force, _ = _integrate(strips, -center, center)
    full_coverage = all(b["support"] == "available" for b in bins)
    cl = case.get("aircraft_cl")
    total_supported = (
        full_coverage and native_total is not None and abs(native_total) > 1e-8
        and _finite(cl) and abs(cl) >= MIN_SHARE_ABS_CL
        and closure is not None and abs(closure) <= CLOSURE_TOL_N
    )
    share = 100 * regional_force / native_total if (
        total_supported and abs(regional_width - 2 * center) <= SPAN_TOL_M
    ) else None
    return {
        "case_id": case["case_id"], "evidence_id": series["evidence_id"], "bins": bins,
        "solver_total_n": solver_total, "native_wing_total_n": native_total,
        "binned_wing_total_n": binned_total, "fin_loads_n": fin_loads,
        "uncovered_force_n": None if native_total is None else native_total - binned_total,
        "closure_residual_n": closure, "closure_tolerance_n": CLOSURE_TOL_N,
        "center_share_pct": share, "center_lift_n": regional_force if share is not None else None,
        "overlapping_strips": overlap, "coverage_complete": full_coverage,
    }


def _bounds(half, center, clip_edges):
    edges = sorted(set(clip_edges if clip_edges is not None else (
        -half, -center, 0, center, half,
        *(i * .025 for i in range(-int(half / .025), int(half / .025) + 1)
          if abs(i * .025) < half - SPAN_TOL_M and abs(abs(i * .025) - center) > SPAN_TOL_M),
    )))
    if len(edges) < 2 or not all(_finite(x) for x in edges) or edges[0] != -half or edges[-1] != half:
        raise ValueError("Common bin edges must cover the declared signed wing span.")
    return edges


def compare_distributions(case_a, series_a, case_b, series_b, *, basis="fixed_angle",
                          center_half_width_m=.15, bin_edges_m=None,
                          test_disagreement_threshold_pp=None):
    """Integrate matched strips over common physical bins with explicit coverage and closure."""
    if basis not in ("fixed_angle", "matched_lift"):
        raise ValueError("Comparison basis must be fixed_angle or matched_lift.")
    ca, cb = (case.get("comparison_conditions", {}) for case in (case_a, case_b))
    gaps = _compatibility(ca, cb, basis)
    half = ca.get("projected_semispan_m")
    if not _finite(half) or half != cb.get("projected_semispan_m"):
        gaps.append({"field": "projected_semispan_m", "reason": "missing_or_mismatched_span"})
    for case, series in ((case_a, series_a), (case_b, series_b)):
        if case.get("status") not in ("ok", "available", "supported"):
            gaps.append({"case_id": case["case_id"], "reason": "unsupported_operating_point"})
        if series.get("quantity") != "wind_axis_lift" or series.get("quantity_units", series.get("units")) != "N":
            gaps.append({"evidence_id": series["evidence_id"], "reason": "incompatible_force_quantity"})
    result = dict(basis=basis, overlay_allowed=False, center_share_delta_pp=None,
                  gaps=gaps, warnings=[], case_ids=[case_a["case_id"], case_b["case_id"]],
                  evidence_ids=[series_a["evidence_id"], series_b["evidence_id"]],
                  symmetry_check="unchecked",
                  distribution_assumption="Uniform wind-axis force density within each saved strip or bin.")
    if gaps:
        return result
    center = center_half_width_m
    if not _finite(center) or not 0 < center < half:
        raise ValueError("Centre region must lie within the wing span.")
    edges = _bounds(half, center, bin_edges_m)
    a, b = (_describe(case, series, edges, center, (-half, half))
            for case, series in ((case_a, series_a), (case_b, series_b)))
    result.update(a=a, b=b, center_region_m=[-center, center], common_edges_m=edges)
    for side in (a, b):
        if not side["coverage_complete"]:
            gaps.append({"case_id": side["case_id"], "reason": "strip_coverage_gap"})
        elif side["closure_residual_n"] is None:
            gaps.append({"case_id": side["case_id"], "reason": "missing_solver_lift_total"})
        elif abs(side["closure_residual_n"]) > CLOSURE_TOL_N:
            gaps.append({"case_id": side["case_id"], "reason": "force_closure_failure",
                         "value_n": side["closure_residual_n"], "threshold_n": CLOSURE_TOL_N})
    result["symmetry_check"] = ("unchecked_threshold_uncalibrated"
                                if ca.get("symmetric_state") is cb.get("symmetric_state") is True
                                else "inapplicable_or_unestablished")
    if gaps:
        return result
    result["overlay_allowed"] = True
    if a["center_share_pct"] is None or b["center_share_pct"] is None:
        result["warnings"].append({"warning": "regional_share_unavailable",
                                   "interpretation": "Regional share requires a meaningful supported total lift."})
        return result
    delta = b["center_share_pct"] - a["center_share_pct"]
    result["center_share_delta_pp"] = delta
    if test_disagreement_threshold_pp is not None:
        if not _finite(test_disagreement_threshold_pp) or test_disagreement_threshold_pp < 0:
            raise ValueError("The test disagreement threshold must be nonnegative.")
        if abs(delta) >= test_disagreement_threshold_pp:
            result["warnings"].append({
                "warning": "center_loading_disagreement", "version": "m6-test-1",
                "test_only": True, "value_pp": delta, "threshold_pp": test_disagreement_threshold_pp,
                "case_ids": result["case_ids"], "region_m": result["center_region_m"],
                "interpretation": "The models disagree under the matched conditions.",
            })
    return result

