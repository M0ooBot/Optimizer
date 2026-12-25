"""Added after review. A cheap body moment that knows about the wing: Multhopp's strips. An estimate, not a validated method.

Each slice of a slender body of width w turns the local crossflow into a moment of (pi/2) w^2 dx per radian and dynamic
pressure. Without a wing that adds up to twice the volume, which is the Munk term. With one, a slice ahead of the wing
sees its upwash, a slice behind it the downwash, and a slice beside it follows the wing and adds nothing.
The wing is a straight elliptically loaded line at its quarter chord.
"""
import json
from pathlib import Path

import numpy as np

SOURCE = Path(__file__).resolve().parents[1] / "tailed-tunnel" / "source" / "geometry.json"


def downwash(x, span, area, lift_slope, count=2000):
    """d(downwash)/d(alpha) on the centre line, x behind the line. Negative ahead of it."""
    y = span / 2 * np.cos(np.linspace(np.pi, 0, count + 1))
    middle = (y[1:] + y[:-1]) / 2
    peak = 2 * lift_slope * area / (np.pi * span)       # circulation at the centre for unit speed
    bound = peak * np.sqrt(1 - (2 * middle / span) ** 2)
    shed = np.diff(np.r_[0, bound, 0])                  # change of circulation at every edge, port to starboard
    x = np.atleast_1d(np.asarray(x, dtype=float))[:, None]
    away = np.hypot(x, y)
    keep = np.abs(y) > 1e-12                            # the edge on the centre line sheds nothing
    trailing = (shed[keep] / y[keep] * (1 + x / away[:, keep])).sum(1)
    line = (bound * (y[1:] / away[:, 1:] - y[:-1] / away[:, :-1])).sum(1) / x[:, 0]
    return (line - trailing) / (4 * np.pi)


def moment(lift_slope, rule="line", source=SOURCE):
    """dCm per degree of the body beside the mid wing of Report 678. lift_slope per radian."""
    g = json.loads(Path(source).read_text())
    ref, root = g["reference"], next(s for s in g["surfaces"] if s["name"] == "wing_mid")["sections"][0]
    x0, w0 = np.array([[s["x_m"], s["width_m"]] for s in g["body"]["stations"]]).T
    nose, end = root["le_m"][0], root["le_m"][0] + root["chord_m"]
    line = nose + root["chord_m"] / 4
    total = 0.
    for a, b in ((x0[0], nose), (nose, end), (end, x0[-1])):
        x = np.linspace(a, b, 4001)
        if rule == "none":
            local = np.ones_like(x)
        elif a == nose:
            local = np.zeros_like(x)
        elif rule == "line" or b == nose:
            local = 1 - downwash(x - line, ref["span_m"], ref["area_m2"], lift_slope)
        else:       # Multhopp's own rule: from nothing at the trailing edge, straight to the tail's value
            tail = .449
            local = (x - end) / (tail - end) * (1 - downwash(tail - line, ref["span_m"], ref["area_m2"], lift_slope))
        total += np.pi / 2 * np.trapezoid(np.interp(x, x0, w0) ** 2 * local, x)
    return np.radians(total / ref["area_m2"] / ref["chord_m"])


if __name__ == "__main__":
    A = .762 ** 2 / .096774
    print("far downwash over 2 a / (pi A), must be 1:", downwash(1e3, .762, .096774, 4.6)[0] / (2 * 4.6 / np.pi / A))
    print("upwash far ahead, must be 0:", downwash(-1e3, .762, .096774, 4.6)[0])
    for per_degree in (.076, .081, .083):
        a = np.degrees(per_degree)
        print(per_degree, {r: (round(moment(a, r), 6), round(moment(a, r) / per_degree, 4)) for r in ("none", "line", "tail")})
