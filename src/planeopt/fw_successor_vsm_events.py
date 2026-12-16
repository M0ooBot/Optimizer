"""Qualification of observed VSM section passages and wing lift peaks."""

from itertools import pairwise

CONFIDENCE = .5
PEAK_TIE_CL = 1e-7
WING_FLANK_CL = .0001


def section_peak(cl, confidence, grid, alpha):
    """Use a coarse maximum followed by actual fine samples on both flanks."""
    import numpy as np

    coarse = cl[::5]
    if not np.isfinite(coarse).all():
        return None, "missing_coarse_sample"
    index = int(np.argmax(coarse))
    if index in (0, len(coarse) - 1):
        return None, "lookup_endpoint"
    if coarse[index] <= 0 or (np.abs(coarse - coarse[index]) <= PEAK_TIE_CL).sum() != 1:
        return None, "nonpositive_or_ambiguous_coarse_peak"
    start = (index - 1) * 5
    window = cl[start:start + 11]
    if not np.isfinite(window).all():
        return None, "missing_fine_flank"
    fine = int(np.argmax(window))
    if (fine in (0, len(window) - 1) or (np.abs(window - window[fine]) <= PEAK_TIE_CL).sum() != 1
            or not window[fine - 1] < window[fine] > window[fine + 1]):
        return None, "unresolved_fine_flank"
    peak = start + fine
    region = (grid >= min(grid[peak - 1], alpha)) & (grid <= max(grid[peak + 1], alpha))
    if not np.isfinite(confidence[region]).all() or np.any(confidence[region] < CONFIDENCE):
        return None, "confidence_gap_to_peak"
    return dict(alpha_deg=float(grid[peak]), cl=float(cl[peak]),
                flank_alpha_deg=grid[peak - 1:peak + 2:2].tolist(),
                flank_cl=cl[peak - 1:peak + 2:2].tolist(),
                confidence=float(confidence[peak])), "supported"


def continuity(before, after):
    if not before["operating_supported"] or not after["operating_supported"]:
        return "unsupported_state"
    if after["continuation_parent"] != before["id"] or after["history"] != before["history"]:
        return "incompatible_continuation"
    a, b = before["strips"], after["strips"]
    if [s["strip_id"] for s in a] != [s["strip_id"] for s in b] or not a:
        return "mismatched_panel_identity"
    interval = after["alpha_deg"] - before["alpha_deg"]
    if interval <= 0 or before["speed_ms"] != after["speed_ms"]:
        return "nonascending_or_mismatched_condition"
    if abs(after["cl"] - before["cl"]) > max(.025, .25 * interval):
        return "wing_cl_discontinuity"
    if max(abs(x["alpha_section_deg"] - y["alpha_section_deg"]) for x, y in zip(a, b, strict=True)) > max(1.5, 10 * interval):
        return "section_angle_discontinuity"
    return None


def _bracket(samples):
    return dict(angle_bracket_deg=[samples[0]["alpha_deg"], samples[-1]["alpha_deg"]],
                sources=[{key: s[key] for key in ("id", "alpha_deg", "cl", "lift_n", "lift_to_weight")}
                         for s in samples])


def _local(samples, links):
    if not samples or not samples[0]["operating_supported"]:
        return dict(status="unresolved", reason="unsupported_lower_control")
    tracked = {r["strip_id"] for r in samples[0]["strips"]
               if r["angle_margin_deg"] is not None and r["angle_margin_deg"] > 0}
    rival_gap = len(tracked) != len(samples[0]["strips"])
    for before, after, gap in zip(samples[:-1], samples[1:], links, strict=True):
        if gap:
            return dict(status="unresolved", reason=gap, earlier_rival_gap=rival_gap)
        crossings = []
        for lo, hi in zip(before["strips"], after["strips"], strict=True):
            key = lo["strip_id"]
            a, b = lo["angle_margin_deg"], hi["angle_margin_deg"]
            if key not in tracked:
                continue
            if b is None:
                tracked.remove(key)
                rival_gap = True
            elif a > 0 >= b:
                crossings.append(dict(strip_id=key, y_m=hi["y_m"], margins_deg=[a, b],
                                      section_peak_deg=[lo["peak"]["alpha_deg"], hi["peak"]["alpha_deg"]],
                                      effective_angle_deg=[lo["alpha_section_deg"], hi["alpha_section_deg"]]))
        if crossings:
            return dict(status="local_crossing_only" if rival_gap else "bracketed",
                        earliest_whole_wing_supported=not rival_gap,
                        reason="earlier_rival_coverage_gap" if rival_gap else None,
                        crossings=crossings, **_bracket([before, after]))
    return dict(status="unresolved", reason="local_peak_coverage_gap" if rival_gap else "no_crossing")


def _wing(samples, links):
    usable = [s for s in samples if s.get("cl") is not None]
    if not usable:
        return dict(status="unresolved", reason="no_load_observations")
    peak = max(usable, key=lambda row: row["cl"])
    index = samples.index(peak)
    if index in (0, len(samples) - 1):
        return dict(status="unresolved", reason="sweep_endpoint", candidate=peak["id"])
    flank = samples[index - 1:index + 2]
    if any(links[index - 1:index + 1]):
        return dict(status="unresolved", reason="missing_or_incompatible_flank",
                    flank_reasons=links[index - 1:index + 1], candidate=peak["id"])
    if min(peak["cl"] - other["cl"] for other in flank[::2]) <= WING_FLANK_CL:
        return dict(status="unresolved", reason="rise_or_fall_unresolved", candidate=peak["id"])
    if any(peak["cl"] - other["cl"] <= WING_FLANK_CL for other in usable if other is not peak):
        return dict(status="unresolved", reason="ambiguous_sampled_peak", candidate=peak["id"])
    return dict(status="bracketed", peak_sample=peak["id"], **_bracket(flank))


def qualify_events(samples):
    """Qualify events on a single ascending track, preserving unsupported points."""
    links = [continuity(a, b) for a, b in pairwise(samples)]
    return dict(local=_local(samples, links), wing=_wing(samples, links), link_gap_reasons=links)
