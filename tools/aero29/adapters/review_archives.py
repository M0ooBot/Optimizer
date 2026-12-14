"""Recover polar quality and actual continuation settings from saved solver output."""

from collections import defaultdict

from polars import RE_GRID
from review_metrics import (CONFIDENCE_SCREEN, section_coverage, w7_crossing_assessment,
                            with_model_assessment)


def audit_python_cases(cases, strips):
    seen = defaultdict(list)
    for case in cases:
        if case["solver"] not in ("vsm", "machupx"):
            continue
        key = tuple(str(case[k]) for k in ("solver", "configuration", "geometry", "half_panels",
                                          "deflection_deg", "speed_ms", "direction", "reference"))
        predecessors = seen[key]
        if "initialization" not in case:
            if case["solver"] == "vsm":
                reuse = predecessors and predecessors[-1].get("gamma_converged")
                case["initialization"] = "previous_gamma" if reuse else "zero_gamma"
            elif case["configuration"] == "linear":
                case["initialization"] = "linear_solution"
            else:
                previous_attempt = case["direction"] == "down" and predecessors
                case["initialization"] = "previous_attempt_gamma" if previous_attempt else "linear_guess"
        if (case["solver"] == "vsm" and case["deflection_deg"] == 1 and case["alpha_deg"] == 4
                and case["initialization"] == "zero_gamma"):
            case["control_sign_comparison"] = "legacy seed differs from neutral 4 deg"
        predecessors.append(case)
        rows = strips.get(case["id"])
        if rows:
            inputs = [[float(r[key]) for r in rows]
                      for key in ("re", "alpha_section_deg", "polar_confidence")]
            coverage, _ = section_coverage(*inputs)
            case.update(coverage)
        if "polar_queries_clipped" in case:
            case["solver_lookup_rows_clamped"] = case["polar_queries_clipped"]
        with_model_assessment(case)


def audit_w7_archive(rows):
    for series in rows:
        series["supported_speed_ms"] = None
        series["w7_eligible"] = False
        series["weight_limits"] = {}
        for curve in series["curves"]:
            for sample in curve["samples"]:
                if "final_table_coverage" not in sample:
                    sample["final_table_coverage"] = (
                        "outside" if sample["local_re_min"] < RE_GRID[0]
                        or sample["local_re_max"] > RE_GRID[-1]
                        else "alpha_bounds_unrecorded"
                    )
                    sample["final_confidence_screen"] = (
                        "passes" if sample["section_confidence_min"] >= CONFIDENCE_SCREEN
                        else "below_floor"
                    )
                with_model_assessment(sample)
                sample["w7_eligible"] = False
            samples = {r["alpha_deg"]: r for r in curve["samples"]}
            for crossing in curve["crossings"].values():
                first, last = crossing["alpha_bracket"]
                crossing.update(w7_crossing_assessment(samples[first], samples[last]))
    return rows
