"""Controlled section peak and VSM signed angle passage on the same strip."""

from dataclasses import dataclass
from itertools import pairwise

import numpy as np

ALPHA_FINE = np.arange(-440, 641) / 20.
COARSE_STEP = 5
CONFIDENCE = .50
TIE = 1e-7
NEAR_TIE = .03


@dataclass(frozen=True)
class Peak:
    reason: str
    alpha: float | None = None
    cl: float | None = None
    confidence: float | None = None
    lower_cl: float | None = None
    upper_cl: float | None = None

    @property
    def supported(self):
        return self.reason == "supported"


def supported_peak(cl, confidence, operating_alpha, operating_confidence, grid=ALPHA_FINE):
    """Require a unique positive interior peak on the raw sampled curve."""
    cl, confidence, grid = map(np.asarray, (cl, confidence, grid))
    coarse = cl[::COARSE_STEP]
    if not np.isfinite(coarse).all():
        return Peak("missing_coarse_sample")
    i = int(np.argmax(coarse))
    if coarse[i] <= 0:
        return Peak("nonpositive_peak")
    if i in (0, len(coarse) - 1):
        return Peak("lookup_endpoint")
    if np.count_nonzero(np.isclose(coarse, coarse[i], rtol=0, atol=TIE)) != 1:
        return Peak("ambiguous_coarse_peak")
    index = i * COARSE_STEP
    left, right = index - COARSE_STEP, index + COARSE_STEP
    window = cl[left:right + 1]
    if not np.isfinite(window).all():
        return Peak("missing_fine_flank")
    fine = int(np.argmax(window))
    final = left + fine
    if fine in (0, len(window) - 1):
        return Peak("peak_moved_out_of_bracket")
    if np.count_nonzero(np.isclose(window, cl[final], rtol=0, atol=TIE)) != 1:
        return Peak("ambiguous_fine_peak")
    if not cl[final - 1] < cl[final] > cl[final + 1]:
        return Peak("unresolved_flank")
    values = dict(alpha=float(grid[final]), cl=float(cl[final]), confidence=float(confidence[final]),
                  lower_cl=float(cl[final - 1]), upper_cl=float(cl[final + 1]))
    if not np.isfinite(confidence[final - 1:final + 2]).all() or min(confidence[final - 1:final + 2]) < CONFIDENCE:
        if not np.isfinite(confidence[final]):
            values["confidence"] = None
        return Peak("low_peak_or_flank_confidence", **values)
    if operating_alpha is None or not grid[0] <= operating_alpha <= grid[-1]:
        return Peak("operating_alpha_outside", **values)
    if operating_confidence is None or not np.isfinite(operating_confidence) or operating_confidence < CONFIDENCE:
        return Peak("low_operating_confidence", **values)
    # Verify support on the connecting segment. The query itself already
    # uses an interpolated confidence with the tabulated endpoints.
    lo, hi = sorted((operating_alpha, grid[final]))
    between = (grid >= lo) & (grid <= hi)
    if not np.isfinite(confidence[between]).all() or np.any(confidence[between] < CONFIDENCE):
        return Peak("confidence_gap_to_peak", **values)
    return Peak("supported", **values)


def strip_passages(before, after):
    """Compare individual strips, allowing the highest-utilization strip to move."""
    if len(before) != len(after):
        return []
    found = []
    for low, high in zip(before, after, strict=True):
        if low["strip_id"] != high["strip_id"]:
            raise ValueError("Event path changed the strip identity")
        a, b = low["angle_margin_deg"], high["angle_margin_deg"]
        if a is not None and b is not None and a > 0. >= b:
            found.append(dict(strip_id=low["strip_id"], abs_y_m=abs(low["y_m"]),
                              fractional_position=a / (a - b), margins_deg=[a, b]))
    return sorted(found, key=lambda item: (item["fractional_position"], item["abs_y_m"], item["strip_id"]))


def is_continuous(before, after):
    """Conservative numerical guard, distinct from physical attachment."""
    a, b = before["case"], after["case"]
    if not a["numerical_state_valid"] or not b["numerical_state_valid"]:
        return False
    if len(before["strips"]) != len(after["strips"]):
        return False
    interval = abs(b["alpha_deg"] - a["alpha_deg"])
    if not interval > 0 or a.get("speed_ms") != b.get("speed_ms"):
        return False
    if abs(b["cl"] - a["cl"]) > max(.025, .25 * interval):
        return False
    return all(abs(x["alpha_section_deg"] - y["alpha_section_deg"]) <= max(1.5, 10. * interval)
               for x, y in zip(before["strips"], after["strips"], strict=True))


def first_passage(path, continuous=is_continuous):
    if not path:
        return None
    eligible = {s["strip_id"] for s in path[0]["strips"]
                if s["angle_margin_deg"] is not None and s["angle_margin_deg"] > 0.}
    for a, b in pairwise(path):
        if not continuous(a, b):
            break
        candidates = [item for item in strip_passages(a["strips"], b["strips"])
                      if item["strip_id"] in eligible]
        if candidates:
            return a, b, candidates
        eligible.intersection_update(s["strip_id"] for s in b["strips"]
                                     if s["angle_margin_deg"] is not None and s["angle_margin_deg"] > 0.)
    return None


def earlier_rival_coverage(path, upper):
    """A local passage alone cannot establish which strip passed first globally."""
    for i, record in enumerate(path):
        if not record["case"]["event_eligible"] or not record["strips"]:
            return False
        if i == 0 and any(s["angle_margin_deg"] is None or s["angle_margin_deg"] <= 0
                          for s in record["strips"]):
            return False
        if record is upper:
            return True
    return False
