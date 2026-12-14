"""Connected attached-demand brackets and same-strip event candidates."""

import numpy as np

FORCE_TOLERANCE_N = .01
EVENT_WIDTH_DEG = .02
MAX_STATES = 24


def load_bracket(states, target_n):
    """Find the first outward force crossing without bridging a missing state."""
    for before, after in zip(states[:-1], states[1:], strict=True):
        if not all(state["case"]["numerical_state_valid"] for state in (before, after)):
            continue
        low, high = before["case"]["lift_n"], after["case"]["lift_n"]
        if low < target_n <= high:
            return before, after
    return None


def branch_refusal(states, through_alpha):
    """Return the earliest refusal on the sampled outward load path."""
    previous = None
    for state in states:
        row = state["case"]
        if row["alpha_deg"] > through_alpha:
            break
        if not row["numerical_state_valid"]:
            return row["alpha_deg"], row.get("failure_reason") or "unavailable numerical state"
        if previous is not None and row["lift_n"] <= previous:
            return row["alpha_deg"], "nonincreasing direct lift"
        if not row["attached_domain_supported"]:
            return row["alpha_deg"], row.get("attached_reason") or "independent attachment unresolved"
        previous = row["lift_n"]
    return None, None


def linear_incidence(before, after, field, target):
    lo, hi = before["case"], after["case"]
    fraction = (target-lo[field])/(hi[field]-lo[field])
    return lo["alpha_deg"]+fraction*(hi["alpha_deg"]-lo["alpha_deg"])


def strip_passages(before, after):
    """Approach a strip limit from its supported rising side, preserving other contenders."""
    if not (before["case"]["numerical_state_valid"] and after["case"]["numerical_state_valid"]):
        return []
    first, second = before["strips"], after["strips"]
    if len(first) != len(second):
        raise ValueError("Adjacent states use different strip counts")
    candidates = []
    for i, (low, high) in enumerate(zip(first, second, strict=True)):
        if abs(low["y_m"]-high["y_m"]) > 1e-8:
            raise ValueError("A bracket combines different strip stations")
        if not (low["operating_polar_supported"] and high["peak_supported"]):
            continue
        margin0, margin1 = low["cl_margin"], high["cl_margin"]
        if None in (margin0, margin1) or not margin0 > 0. >= margin1:
            continue
        fraction = margin0/(margin0-margin1)
        alpha0 = before["case"]["alpha_deg"]
        alpha1 = after["case"]["alpha_deg"]
        candidates.append(dict(strip=i, station_m=low["y_m"], incidence_lo_deg=alpha0, incidence_hi_deg=alpha1,
                               interpolated_incidence_deg=alpha0+fraction*(alpha1-alpha0),
                               margin_lo=margin0, margin_hi=margin1,
                               before_record_id=before["case"]["record_id"], after_record_id=after["case"]["record_id"]))
    return candidates


def first_event_brackets(states):
    for before, after in zip(states[:-1], states[1:], strict=True):
        bracket = strip_passages(before, after)
        if bracket:
            return sorted(bracket, key=lambda row: (row["interpolated_incidence_deg"], abs(row["station_m"])))
    return []


def choose_event_states(states, solve, maximum=8):
    """Refine the earliest same-strip signed-margin bracket and refresh contenders."""
    for _ in range(maximum):
        ordered = sorted(states.values(), key=lambda row: row["case"]["alpha_deg"])
        candidates = first_event_brackets(ordered)
        if not candidates or len(states) >= MAX_STATES:
            return candidates
        leader = candidates[0]
        lo, hi = leader["incidence_lo_deg"], leader["incidence_hi_deg"]
        if hi-lo < EVENT_WIDTH_DEG:
            return candidates
        proposed = np.clip(leader["interpolated_incidence_deg"], lo+.15*(hi-lo), hi-.15*(hi-lo))
        if round(float(proposed), 8) in states:
            return candidates
        tested = solve(float(proposed), "event-refine")
        if not tested["case"]["numerical_state_valid"]:
            return candidates
    return first_event_brackets(sorted(states.values(), key=lambda row: row["case"]["alpha_deg"]))


def speed_brackets(events, required_n):
    """Keep every adjacent crossing and identify whether a connected supported anchor exists."""
    ordered = sorted(events, key=lambda row: row["speed_ms"], reverse=True)
    output = []
    connected = bool(ordered and ordered[0].get("whole_wing_supported"))
    for high, low in zip(ordered[:-1], ordered[1:], strict=True):
        h, l = high.get("event_lift_n"), low.get("event_lift_n")
        supported = bool(high.get("whole_wing_supported") and low.get("whole_wing_supported"))
        connected = supported and connected
        if None not in (h, l) and (h-required_n)*(l-required_n) <= 0.:
            output.append(dict(speed_lo_ms=low["speed_ms"], speed_hi_ms=high["speed_ms"],
                               event_lift_lo_n=l, event_lift_hi_n=h, supported=supported,
                               connected_from_highest_speed=connected))
    return output
