"""Experimental priority overrides for a solver-free replay of admitted work."""

from itertools import chain
from math import isfinite


MODES = ("cruise-only", "fast-only", "joint")
WAIT_MULTIPLE = 2
MAX_PROMOTIONS_WITH_UNRELATED_READY = 2


def protected(job):
    """Use the historical opening envelope and the primary launch follow-ups."""
    return job.priority <= 4 or (job.phase == "launch" and job.is_primary and job.priority <= 6)


def targeted(job, mode, finished):
    eligible_phase = (
        (mode in ("cruise-only", "joint") and job.phase == "cruise" and job.is_cruise_parent)
        or (mode in ("fast-only", "joint") and job.phase == "fast" and job.is_fast_parent)
    )
    return eligible_phase and any(child not in finished for child in job.child_keys)


def choose(ready, *, baseline_key, baseline_relief_due, now_s, running, finished, promoted_streak, mode):
    """Select a fitting ready job without changing admission or either input view.

    The engine supplies baseline_key from the archived policy and ready in roster
    order. Duration estimates come from other traces grouped by structural class.
    An unavailable estimate leaves the job to the baseline. The engine counts
    actual targeted overrides and marks those jobs while they occupy a slot.
    """
    if mode not in MODES:
        raise ValueError(f"Unknown scheduler replay mode: {mode}")
    if not ready:
        return None
    if not any(job.key == baseline_key for job in ready):
        raise ValueError("Baseline selection is absent from the fitting ready jobs")
    if baseline_relief_due or any(protected(job) for job in chain(ready, running)):
        return baseline_key
    if any(job.is_promoted or targeted(job, mode, finished) for job in running):
        return baseline_key

    candidates = (
        job for job in ready if targeted(job, mode, finished)
        and job.duration_s is not None and isfinite(job.duration_s) and job.duration_s > 0
        and now_s - job.ready_s >= WAIT_MULTIPLE * job.duration_s
    )
    selected = min(candidates, key=lambda job: (job.ready_s, -job.duration_s), default=None)
    if selected is None or selected.key == baseline_key:
        return baseline_key

    if promoted_streak >= MAX_PROMOTIONS_WITH_UNRELATED_READY:
        relief = min((job for job in ready if job.is_unrelated_aero),
                     key=lambda job: job.ready_s, default=None)
        if relief is not None:
            return relief.key
    if not any(job.phase == "grid" for job in running):
        oldest_grid = min((job for job in ready if job.phase == "grid"),
                          key=lambda job: job.ready_s, default=None)
        if oldest_grid is not None:
            return oldest_grid.key
    return selected.key
