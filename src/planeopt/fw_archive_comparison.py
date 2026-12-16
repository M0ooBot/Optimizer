"""Compare saved spanwise wind-axis loading without starting a solver."""

from collections.abc import Mapping
from math import fsum, isfinite
from numbers import Real


SPAN_TOL_M = 1e-8
CLOSURE_TOL_N = 1e-4
MIN_SHARE_ABS_CL = .01
SUPPORTED = ("available", "supported")
CASE_STATUSES = ("ok", *SUPPORTED)
REFERENCE_DIMENSIONS = ("area_m2", "chord_m", "span_m")
ARCHIVE_DIMENSIONS = ("s_ref_m2", "c_ref_m", "b_ref_m")


def _finite(value):
    if not isinstance(value, Real) or isinstance(value, bool):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _positive(value):
    return _finite(value) and value > 0


def _text(value):
    return (isinstance(value, str) and bool(value.strip())
            and value.strip().lower() not in ("unknown", "unavailable", "unspecified", "n/a"))


def _dimensions(value):
    names = REFERENCE_DIMENSIONS
    if not isinstance(value, Mapping):
        return None
    if set(value) == set(ARCHIVE_DIMENSIONS):
        names = ARCHIVE_DIMENSIONS
    if set(value) == set(names) and all(_positive(value[name]) for name in names):
        return tuple(value[name] for name in names)
    return None


def _surface_ids(value):
    if value == "bare wing; no blends or fins":
        return ("wing",)
    if (isinstance(value, (list, tuple)) and all(_text(surface) for surface in value)
            and "wing" in value and len(set(value)) == len(value)):
        return tuple(sorted(value))
    return None


def _valid_atmosphere(value):
    return (isinstance(value, Mapping)
            and all(_positive(value.get(key)) for key in ("pressure_pa", "temperature_k", "density_kg_m3"))
            and all(key not in value or _positive(value[key])
                    for key in ("dynamic_viscosity_pa_s", "kinematic_viscosity_m2_s")))


def _valid_controls(value):
    return (isinstance(value, Mapping) and bool(value)
            and all(_text(control) and _finite(angle) for control, angle in value.items()))


def _vector3(value):
    return isinstance(value, (list, tuple)) and len(value) == 3 and all(_finite(item) for item in value)


def _valid_power(value):
    if value == "off":
        return True
    if not isinstance(value, Mapping) or not _text(value.get("mode")):
        return False
    if "thrust_body_n" in value:
        thrust = value["thrust_body_n"]
        return _vector3(thrust) and (value["mode"] != "off" or all(item == 0 for item in thrust))
    thrust = value.get("thrust_n")
    return _finite(thrust) and (value["mode"] != "off" or thrust == 0)


def _conditions(case):
    saved = case.get("comparison_conditions")
    saved = saved if isinstance(saved, Mapping) else {}
    result = {name: saved[name] for name in ("geometry_hash", "trim_basis", "initialization")
              if _text(saved.get(name))}
    result.update({name: saved[name] for name in ("sideslip_deg", "alpha_deg", "lift_n")
                   if _finite(saved.get(name))})
    result.update({name: saved[name] for name in ("speed_ms", "projected_semispan_m")
                   if _positive(saved.get(name))})
    for name, expected in (("reference_frame", "wind axes"), ("normalization", "absolute lift in N")):
        if saved.get(name) == expected:
            result[name] = expected
    for name, verify in (("atmosphere", _valid_atmosphere), ("controls_deg", _valid_controls),
                         ("power", _valid_power)):
        if verify(saved.get(name)):
            result[name] = saved[name]
    axes = saved.get("axes_reference")
    if _vector3(axes):
        result["axes_reference"] = tuple(axes)
    for name, normalize in (("reference_dimensions", _dimensions), ("surface_inclusion", _surface_ids)):
        if normalized := normalize(saved.get(name)):
            result[name] = normalized
    result["symmetric_state"] = saved.get("symmetric_state")
    return result


def _compatibility(a, b, basis):
    matched_fields = (
        "geometry_hash", "surface_inclusion", "reference_frame", "normalization",
        "reference_dimensions", "axes_reference", "speed_ms", "atmosphere",
        "sideslip_deg", "power", "controls_deg", "trim_basis", "initialization", "projected_semispan_m",
    )
    if basis == "matched_lift":
        matched_fields += ("lift_n",)
    problems = []
    for field in (*matched_fields, "alpha_deg"):
        x, y = a.get(field), b.get(field)
        if x is None or y is None:
            problems.append({"field": field, "reason": "missing_condition"})
        elif x != y and (field != "alpha_deg" or basis == "fixed_angle"):
            problems.append({"field": field, "reason": "mismatched_condition", "a": x, "b": y})
    return problems


def _operating_supported(record):
    return record.get("operating_supported", True) is True


def _series_gaps(case, series):
    evidence_id = series["evidence_id"]
    if series.get("case_id") != case["case_id"]:
        yield {"evidence_id": evidence_id, "reason": "mismatched_series_case"}
    if (series.get("support") not in SUPPORTED or any(
            key in series and series[key] not in SUPPORTED for key in ("case_support", "support_status")
    ) or not _operating_supported(series)):
        yield {"evidence_id": evidence_id, "reason": "unsupported_series"}
    units = series.get("units")
    required = {"lift_n": "N", "y_left_m": "m", "y_right_m": "m"}
    if (series.get("quantity") != "wind_axis_lift" or series.get("quantity_units") != "N"
            or not isinstance(units, Mapping) or any(units.get(name) != unit for name, unit in required.items())):
        yield {"evidence_id": evidence_id, "reason": "incompatible_force_quantity"}
    if not _positive(series.get("closure_tolerance_n", CLOSURE_TOL_N)):
        yield {"evidence_id": evidence_id, "reason": "invalid_force_closure_tolerance"}


def _overlap(a, b, c, d):
    return max(0.0, min(b, d) - max(a, c))


def _strip_inventory(rows, surfaces, lo, hi):
    strips, fin_loads, seen = [], {}, set()
    invalid = 0
    for row in rows:
        if (not isinstance(row, Mapping) or row.get("support") not in SUPPORTED
                or not _operating_supported(row) or not _finite(row.get("lift_n"))
                or not _text(row.get("surface")) or row["surface"] not in surfaces):
            invalid += 1
            continue
        surface, load = row["surface"], row["lift_n"]
        if surface != "wing":
            fin_loads.setdefault(surface, []).append(load)
            seen.add(surface)
            continue
        left, right = row.get("y_left_m"), row.get("y_right_m")
        if not (_finite(left) and _finite(right) and lo - SPAN_TOL_M <= left < right <= hi + SPAN_TOL_M):
            invalid += 1
            continue
        seen.add(surface)
        strips.append((left, right, load))
    strips.sort()
    overlap = any(b[0] < a[1] - SPAN_TOL_M for a, b in zip(strips, strips[1:]))
    fin_totals = {surface: fsum(loads) for surface, loads in fin_loads.items()}
    return strips, fin_totals, overlap, invalid, sorted(surfaces - seen)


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


def _describe(case, series, surfaces, edges, center, domain):
    rows = series.get("rows")
    strips, fin_loads, overlap, invalid, missing = _strip_inventory(
        rows if isinstance(rows, (list, tuple)) else (), surfaces, *domain)
    tolerance = series.get("closure_tolerance_n", CLOSURE_TOL_N)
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
    full_coverage = (bool(strips) and abs(strips[0][0] - domain[0]) <= SPAN_TOL_M
                     and abs(strips[-1][1] - domain[1]) <= SPAN_TOL_M
                     and all(abs(b[0] - a[1]) <= SPAN_TOL_M for a, b in zip(strips, strips[1:]))
                     and all(b["support"] == "available" for b in bins))
    cl = case.get("aircraft_cl")
    total_supported = (full_coverage and native_total is not None and abs(native_total) > 1e-8
                       and _finite(cl) and abs(cl) >= MIN_SHARE_ABS_CL)
    share = 100 * regional_force / native_total if (
        total_supported and abs(regional_width - 2 * center) <= SPAN_TOL_M
    ) else None
    return {
        "case_id": case["case_id"], "evidence_id": series["evidence_id"], "bins": bins,
        "solver_total_n": solver_total, "native_wing_total_n": native_total,
        "binned_wing_total_n": binned_total, "fin_loads_n": fin_loads,
        "uncovered_force_n": None if native_total is None else native_total - binned_total,
        "closure_residual_n": closure, "closure_tolerance_n": tolerance,
        "center_share_pct": share, "center_lift_n": regional_force if share is not None else None,
        "overlapping_strips": overlap, "coverage_complete": full_coverage,
        "invalid_strip_count": invalid, "missing_surfaces": missing,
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


def _distribution_gaps(side):
    case_id = side["case_id"]
    if side["invalid_strip_count"]:
        yield {"case_id": case_id, "reason": "unsupported_strip_rows", "count": side["invalid_strip_count"]}
    if side["missing_surfaces"]:
        yield {"case_id": case_id, "reason": "missing_strip_surfaces", "surfaces": side["missing_surfaces"]}
    if not side["coverage_complete"]:
        yield {"case_id": case_id, "reason": "strip_coverage_gap"}
        return
    residual, tolerance = side["closure_residual_n"], side["closure_tolerance_n"]
    if residual is None:
        yield {"case_id": case_id, "reason": "missing_solver_lift_total"}
    elif abs(residual) > tolerance:
        yield {"case_id": case_id, "reason": "force_closure_failure", "value_n": residual, "threshold_n": tolerance}
    uncovered = side["uncovered_force_n"]
    if uncovered is not None and abs(uncovered) > tolerance:
        yield {"case_id": case_id, "reason": "bin_force_conservation_failure",
               "value_n": uncovered, "threshold_n": tolerance}


def compare_distributions(case_a, series_a, case_b, series_b, *, basis="fixed_angle",
                          center_half_width_m=.15, bin_edges_m=None,
                          test_disagreement_threshold_pp=None):
    """Integrate matched strips over common physical bins with explicit coverage and closure."""
    if basis not in ("fixed_angle", "matched_lift"):
        raise ValueError("Comparison basis must be fixed_angle or matched_lift.")
    ca, cb = (_conditions(case) for case in (case_a, case_b))
    gaps = _compatibility(ca, cb, basis)
    for case, conditions, series in ((case_a, ca, series_a), (case_b, cb, series_b)):
        if (case.get("status") not in CASE_STATUSES or case.get("support", "available") not in SUPPORTED
                or not _operating_supported(case)):
            gaps.append({"case_id": case["case_id"], "reason": "unsupported_operating_point"})
        lift = conditions.get("lift_n")
        if basis == "matched_lift" and lift is not None and case.get("lift_n") != lift:
            gaps.append({"case_id": case["case_id"], "reason": "lift_basis_disagrees_with_solver_total"})
        gaps.extend(_series_gaps(case, series))
    result = dict(basis=basis, overlay_allowed=False, center_share_delta_pp=None,
                  gaps=gaps, warnings=[], case_ids=[case_a["case_id"], case_b["case_id"]],
                  evidence_ids=[series_a["evidence_id"], series_b["evidence_id"]],
                  symmetry_check="unchecked",
                  distribution_assumption="Uniform wind-axis force density within each saved strip or bin.")
    if gaps:
        return result
    half, center = ca["projected_semispan_m"], center_half_width_m
    if not _finite(center) or not 0 < center < half:
        raise ValueError("Centre region must lie within the wing span.")
    edges = _bounds(half, center, bin_edges_m)
    surfaces = set(ca["surface_inclusion"])
    a, b = (_describe(case, series, surfaces, edges, center, (-half, half))
            for case, series in ((case_a, series_a), (case_b, series_b)))
    result.update(a=a, b=b, center_region_m=[-center, center], common_edges_m=edges)
    for side in (a, b):
        gaps.extend(_distribution_gaps(side))
    result["symmetry_check"] = ("unchecked_threshold_uncalibrated"
                                if ca.get("symmetric_state") is cb.get("symmetric_state") is True
                                else "inapplicable_or_unestablished")
    if gaps:
        for side in (a, b):
            side.update(center_share_pct=None, center_lift_n=None)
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
