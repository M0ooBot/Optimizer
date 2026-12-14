"""Bound continuous intervals only where an independent bound and coverage exist."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Interval:
    lo: float
    hi: float
    disposition: str
    evaluations: int


def subdivide(function, initial, *, slope=None, gaps=(), splits=16, min_width=.01, tighter_bound=False):
    """Classify every segment using a Lipschitz enclosure of both boundaries."""
    knots = sorted(set(initial) | {x for pair in gaps for x in pair})
    samples = {point: function(point) for point in knots}
    queue = [(lo, hi) for lo, hi in zip(knots[:-1], knots[1:])]
    classified = []
    work = 0
    def priority(cell):
        lo, hi = cell
        width = hi - lo
        a, b = samples[lo], samples[hi]
        if tighter_bound and a is not None and b is not None and slope is not None:
            return ((a + b + slope * width) / 2, width)
        return (-100. if tighter_bound else width, width)

    while queue:
        index = max(range(len(queue)), key=lambda i: priority(queue[i]))
        lo, hi = queue.pop(index)
        left, right, width = samples[lo], samples[hi], hi - lo
        midpoint = (hi + lo) / 2
        if any(low < midpoint < high for low, high in gaps):
            classification = "unsupported"
        elif left is None or right is None:
            classification = "unresolved"
        elif slope is None:
            classification = "uncertified"
        else:
            # Every x is within width/2 of at least one endpoint.
            if tighter_bound:
                lower = (left + right - slope * width) / 2
                upper = (left + right + slope * width) / 2
            else:
                lower = min(left, right) - slope * width / 2
                upper = max(left, right) + slope * width / 2
            if lower >= 0:
                classification = "feasible"
            elif upper < 0:
                classification = "excluded"
            elif width <= min_width or work >= splits:
                classification = "unresolved"
            else:
                work += 1
                samples[midpoint] = function(midpoint)
                queue.extend(((lo, midpoint), (midpoint, hi)))
                continue
        classified.append(Interval(lo, hi, classification, work))
    return dict(intervals=sorted(classified, key=lambda segment: segment.lo), samples=samples, splits=work)


def challenges(*, tighter_bound=False):
    def narrow(x):
        return .008 - abs(x - .563)

    def disconnected(x):
        return max(.030 - abs(x - .215), .034 - abs(x - .755))

    def missing(x):
        return None if .46 < x < .54 else .22 - abs(x - .5)

    cases = (
        ("narrow", narrow, (), ((.555, .571),)),
        ("disconnected", disconnected, (), ((.185, .245), (.721, .789))),
        ("missing", missing, ((.46, .54),), ((.28, .46), (.54, .72))),
    )
    results = []
    grid = np.linspace(0, 1, 1001)
    stash = [0., .25, .5, .75, 1.]
    for name, function, gaps, truth_regions in cases:
        run = subdivide(function, stash, slope=1., gaps=gaps, tighter_bound=tighter_bound)
        count = dict(false_exclusions=0, false_inclusions=0, unresolved_truth_grid_points=0)
        for x in grid:
            evidence = function(x)
            proposals = {segment.disposition for segment in run["intervals"] if segment.lo <= x <= segment.hi}
            if evidence is None:
                count["false_inclusions"] += int("feasible" in proposals)
                count["false_exclusions"] += int("excluded" in proposals)
            else:
                count["false_exclusions"] += int(evidence >= 0 and "excluded" in proposals)
                count["false_inclusions"] += int(evidence < 0 and "feasible" in proposals)
            count["unresolved_truth_grid_points"] += int(not ({"excluded", "feasible"} & proposals))
        misses = 0
        boundaries = []
        for left, right in truth_regions:
            confirmed = [s for s in run["intervals"] if s.disposition == "feasible" and s.hi > left and s.lo < right]
            if confirmed:
                boundaries.append(dict(truth=[left, right], certified=[confirmed[0].lo, confirmed[-1].hi],
                                       inward_error=[confirmed[0].lo - left, right - confirmed[-1].hi]))
            else:
                misses += 1
                boundaries.append(dict(truth=[left, right], certified=None))
        results.append(dict(name=name, truth=truth_regions, boundaries=boundaries, missed_regions=misses,
                            solver_points=len(run["samples"]), original_grid_points=len(stash),
                            original_grid_feasible=sum(function(x) is not None and function(x) >= 0 for x in stash),
                            truth_grid_points=len(grid), truth_grid_calls_avoided=len(grid) - len(run["samples"]),
                            unresolved_width=sum(s.hi - s.lo for s in run["intervals"]
                                                 if s.disposition in ("unresolved", "unsupported", "uncertified")),
                            **count, **run))
    return results



def main():
    import argparse
    from dataclasses import asdict
    from pathlib import Path

    from tools.aero29.baseline.freeze import write_json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tighter-bound", action="store_true")
    args = parser.parse_args()
    write_json(args.out, [dict(row, intervals=[asdict(interval) for interval in row["intervals"]])
                          for row in challenges(tighter_bound=args.tighter_bound)])


if __name__ == "__main__":
    main()
