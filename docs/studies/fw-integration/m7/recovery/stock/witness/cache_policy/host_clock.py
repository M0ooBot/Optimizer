"""Pure checks for independently retained UTC/QPC acquisition and return brackets."""
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
import re

NS = 1_000_000_000
MAX_INTERVAL_NS = 60 * NS
PPM = 1_000_000
RATE_PPM = 200
UTC_DIFFERENCE_ALLOWANCE_NS = 100


class HostClockHold(ValueError):
    """Host clock or elapsed-time evidence does not support reliance."""


@dataclass(frozen=True)
class HostPoint:
    utc_ns: int
    qpc_before_ticks: int
    qpc_after_ticks: int


@dataclass(frozen=True)
class HostAnchor:
    """Verified sampled points on one independently pinned host counter epoch."""

    epoch: str
    frequency_hz: int
    reserved_utc_ns: int
    points: tuple[HostPoint, ...]


def _require(ok, message):
    if not ok:
        raise HostClockHold(message)


def _exact(row, keys):
    _require(type(row) is dict and set(row) == set(keys.split()), "wrong host clock record fields")


def _epoch(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _integer(value):
    return type(value) is int and 0 <= value < 2**63


def _policy(policy):
    _exact(policy, "epoch qpc_frequency_hz")
    epoch, frequency = policy["epoch"], policy["qpc_frequency_hz"]
    _require(_epoch(epoch) and _integer(frequency) and frequency > 0, "host counter epoch or frequency held")
    return epoch, frequency


def _point(row, epoch):
    _exact(row, "epoch utc_ns qpc_before_ticks qpc_after_ticks")
    _require(row["epoch"] == epoch, "host counter epoch changed")
    utc, before, after = (row[k] for k in ("utc_ns", "qpc_before_ticks", "qpc_after_ticks"))
    _require(all(_integer(x) for x in (utc, before, after)) and utc > 0 and before <= after,
             "invalid host UTC/QPC bracket")
    return HostPoint(utc, before, after)


def _progress(points, frequency):
    for before, after in zip(points, points[1:]):
        _require(before.utc_ns < after.utc_ns and before.qpc_after_ticks <= after.qpc_before_ticks,
                 "host UTC or QPC samples are stale, overlapping or reordered")
    lower = Fraction(PPM - RATE_PPM, PPM)
    upper = Fraction(PPM + RATE_PPM, PPM)
    # For a fixed slope, pairs with a common intercept must all agree. One 100 ns
    # allowance applies to each recorded UTC difference, not to each endpoint.
    for before, after in combinations(points, 2):
        utc_delta = after.utc_ns - before.utc_ns
        shortest = after.qpc_before_ticks - before.qpc_after_ticks
        longest = after.qpc_after_ticks - before.qpc_before_ticks
        _require(longest > 0, "host counter did not advance between observations")
        lower = max(lower, Fraction((utc_delta - UTC_DIFFERENCE_ALLOWANCE_NS) * frequency, longest * NS))
        if shortest:
            upper = min(upper, Fraction((utc_delta + UTC_DIFFERENCE_ALLOWANCE_NS) * frequency, shortest * NS))
        _require(lower <= upper, "host UTC/QPC elapsed times disagree")


def _deadline(anchor, point, absolute_cutoff, relative_limit):
    _require(_integer(absolute_cutoff) and absolute_cutoff > anchor.reserved_utc_ns
             and _integer(relative_limit) and 0 < relative_limit <= MAX_INTERVAL_NS, "invalid host cutoff")
    available = min(relative_limit, absolute_cutoff - anchor.reserved_utc_ns)
    _require(point.utc_ns < anchor.reserved_utc_ns + available, "host UTC reached the earlier cutoff")
    elapsed_ticks = point.qpc_after_ticks - anchor.points[0].qpc_before_ticks
    _require(elapsed_ticks * NS < available * anchor.frequency_hz, "host QPC reached the earlier cutoff")


def verify_acquisition(before, after, *, reserved_utc_ns, policy):
    """Verify host bounds for the original acquisition and observed reserved marker."""
    epoch, frequency = _policy(policy)
    points = (_point(before, epoch), _point(after, epoch))
    _require(_integer(reserved_utc_ns) and points[0].utc_ns <= reserved_utc_ns <= points[1].utc_ns,
             "original reserved marker UTC not enclosed by actual host acquisition samples")
    _progress(points, frequency)
    anchor = HostAnchor(epoch, frequency, reserved_utc_ns, points)
    _deadline(anchor, points[-1], reserved_utc_ns + MAX_INTERVAL_NS, MAX_INTERVAL_NS)
    return anchor


def verify_callback(anchor, callback, *, absolute_cutoff_utc_ns, relative_limit_ns=MAX_INTERVAL_NS):
    """Extend one verified host chronology and apply the earlier strict deadline."""
    _require(type(anchor) is HostAnchor, "missing verified host acquisition")
    point = _point(callback, anchor.epoch)
    points = (*anchor.points, point)
    _progress(points, anchor.frequency_hz)
    _deadline(anchor, point, absolute_cutoff_utc_ns, relative_limit_ns)
    return HostAnchor(anchor.epoch, anchor.frequency_hz, anchor.reserved_utc_ns, points)
