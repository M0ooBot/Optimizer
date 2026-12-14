"""Separate numerical convergence from section-model coverage and diagnostic use."""

import numpy as np

from common import ALPHA_POLAR
from polars import RE_GRID

# This study screens out clearly low-confidence results. Passing this floor
# does not validate NeuralFoil against physical measurements.
CONFIDENCE_SCREEN = 0.50
DIAGNOSTIC_PEAK_WINDOW = (-2.0, 24.0)


def section_coverage(re, alpha_deg, confidence, re_grid=RE_GRID):
    re, alpha_deg, confidence = map(np.asarray, (re, alpha_deg, confidence))
    re_low = ~np.isfinite(re) | (re < re_grid[0])
    re_high = re > re_grid[-1]
    alpha_low = ~np.isfinite(alpha_deg) | (alpha_deg < ALPHA_POLAR[0])
    alpha_high = alpha_deg > ALPHA_POLAR[-1]
    low_confidence = ~np.isfinite(confidence) | (confidence < CONFIDENCE_SCREEN)
    final_outside = re_low | re_high | alpha_low | alpha_high
    flags = dict(final_re_below_table=re_low, final_re_above_table=re_high,
                 final_alpha_below_table=alpha_low, final_alpha_above_table=alpha_high,
                 final_low_confidence=low_confidence)
    result = dict(final_re_min=float(np.min(re)), final_re_max=float(np.max(re)),
                  final_alpha_min_deg=float(np.min(alpha_deg)), final_alpha_max_deg=float(np.max(alpha_deg)),
                  final_panels_outside_table=int(np.count_nonzero(final_outside)),
                  final_panels_low_confidence=int(np.count_nonzero(low_confidence)),
                  final_table_coverage="outside" if np.any(final_outside) else "within",
                  final_confidence_screen="below_floor" if np.any(low_confidence) else "passes",
                  section_confidence_min=float(np.min(confidence)))
    for key, flag in flags.items():
        result[f"{key}_panels"] = int(np.count_nonzero(flag))
    return result, flags


def with_model_assessment(case):
    """Keep measured numbers for numerical solutions that fail model screening."""
    case["solver_status"] = case.get("solver_status", case["status"])
    converged = case["solver_status"] == "ok"
    case["solver_converged"] = converged
    supported = (converged and case.get("final_table_coverage") == "within"
                 and case.get("final_confidence_screen") == "passes")
    case["final_polar_screen_passes"] = supported
    case["status"] = "diagnostic_only" if converged and not supported else case["solver_status"]
    return case


def w7_crossing_assessment(before, after):
    """A diagnostic alpha-window maximum cannot certify a W7 speed."""
    coverage_ok = all(row.get("final_table_coverage") == "within" for row in (before, after))
    confidence_ok = all(row.get("final_confidence_screen") == "passes" for row in (before, after))
    if coverage_ok and confidence_ok:
        status = "passes_final_polar_screen"
    elif any(row.get("final_table_coverage") == "outside"
             or row.get("final_confidence_screen") == "below_floor" for row in (before, after)):
        status = "fails_final_polar_screen"
    else:
        status = "coverage_unverified"
    return dict(w7_eligible=False, crossing_final_polar_screen=status,
                crossing_final_table_coverage_verified=coverage_ok,
                crossing_final_confidence_screen_verified=confidence_ok,
                limit_definition="maximum modeled CL over -2 to 24 deg; diagnostic only")
