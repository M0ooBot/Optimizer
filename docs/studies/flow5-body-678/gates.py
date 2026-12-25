"""Checks of the joined body mesh and its wake that need no wind tunnel. Writes gates.csv. Stops at the first gate that fails.

usage: gates.py RUN_DIR
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

import mesh as M
import readback
import run as R

HERE = Path(__file__).resolve().parent
OFF, ON = "mid_set4_tail_off_no_fillet", "mid_set4_tail_fin_-4_no_fillet"
rows = []


def record(gate, check, want, got, tolerance):
    rows.append(dict(gate=gate, check=check, expected=round(float(want), 6), found=round(float(got), 6), tolerance=tolerance,
                     ok=bool(abs(got - want) <= tolerance)))
    print(rows[-1], flush=True)


def solve(out, name, states, size=M.Size(), side="bottom", **options):
    """Loads per state, after the guard on the joining sheet and the read-back of the printed aircraft."""
    mesh = M.build(name, size, **options)
    if mesh.arcs:
        for w in {w for w, _ in states}:
            wrong, gap = M.check_sheet(mesh, w, side, .127), M.clearance(mesh, w, side)
            if wrong or gap["body_m"] < 0 or gap["body_near_m"] < 0 or gap.get("tail", 1) < .25:
                raise M.WakeHit(f"{name}: wake at {w:g} deg, {side}: {gap} {wrong[:2]}")
    folder = R.solve(out / f"{name}-{'x'.join(f'{v:g}' for v in vars(size).values())}-{side}{'-shape' if options else ''}", mesh, states, side)
    if not options:
        readback.check(folder, name, (.127, 0, 0), (.096774, .127))
    return R.loads(folder, mesh, (.127, 0, 0))


def apparent_mass(fineness):
    """k2 - k1 of a prolate spheroid."""
    e = np.sqrt(1 - fineness ** -2)
    log = np.log((1 + e) / (1 - e))
    a, b = 2 * (1 - e * e) / e ** 3 * (log / 2 - e), 1 / e ** 2 - (1 - e * e) / (2 * e ** 3) * log
    return b / (2 - b) - a / (2 - a)


def main(out):
    # Gate 0: the worker is flow5. The wing alone against the run through flow5's own task in tailed-tunnel.
    archived = next(r for r in csv.DictReader((HERE.parent / "tailed-tunnel/solve/predictions.csv").open()) if
                    (r["configuration"], r["code"], r["wake"], r["mesh"], r["report_alpha_deg"]) == ("wing_alone", "flow5", "body axis", "24x16", "8"))
    wing, = solve(out, "wing_alone", [(0, 8)])
    record(0, "wing alone at 8 deg: CL from the wake, against flow5's own task", float(archived["CL"]), wing["CL_wake"], 5e-4)
    record(0, "wing alone at 8 deg: Cm, against flow5's own task", float(archived["Cm"]), wing["Cm"], 5e-5)
    record(0, "wing alone at 8 deg: induced drag, against flow5's own task", float(archived["CDi"]), wing["CDi"], 5e-4)

    # Gate 1: bodies alone.
    fineness, half = 5.86, .256
    x = np.linspace(-1, 1, 401)
    spheroid = M.Body(half + half * x, half / fineness * np.sqrt(np.maximum(1 - x * x, 0)))
    exact = np.sin(np.radians(8)) * 4 / 3 * np.pi * half ** 3 / fineness ** 2 * apparent_mass(fineness) / .096774 / .127
    ball, = solve(out, "body_alone", [(0, 4)], shape=spheroid)
    record(1, "spheroid at 4 deg: Cm over the exact value", 1, ball["Cm"] / exact, .02)
    body, = solve(out, "body_alone", [(0, 4)])
    hull = M.Body.printed(json.loads(M.SOURCE.read_text()))
    s = np.linspace(*hull.ends, 20001)
    slender = np.sin(np.radians(8)) * np.trapezoid(np.pi * hull.radius(s) ** 2, s) / .096774 / .127
    slender *= apparent_mass((hull.ends[1] - hull.ends[0]) / 2 / hull.r.max())
    record(1, "Report 678 body at 4 deg: Cm over slender-body theory with the spheroid's apparent mass", 1, body["Cm"] / slender, .1)
    record(1, "Report 678 body at 4 deg: CL", 0, body["CL"], 5e-4)
    record(1, "Report 678 body at 4 deg: CD", 0, body["CD"], 5e-4)
    if not all(r["ok"] for r in rows):
        return False

    # Gates 2 and 3: joined meshes. The read-back in solve() has checked closure, normals and shape.
    states = [(0, -4), (0, 0), (0, 4)]
    slope = lambda t: np.polyfit([r["CL_wake"] for r in t], [r["Cm"] for r in t], 1)[0]
    lift = lambda t: np.polyfit([r["alpha_deg"] for r in t], [r["CL_wake"] for r in t], 1)[0]
    for gate, name in ((2, OFF), (3, ON)):
        base = solve(out, name, states)
        if gate == 2:
            top = solve(out, name, states, side="top")
            record(2, "joining sheet over the top or under the bottom: change of CL", 0, max(abs(a["CL_wake"] - b["CL_wake"]) for a, b in zip(base, top)), 1e-4)
            record(2, "joining sheet over the top or under the bottom: change of Cm", 0, max(abs(a["Cm"] - b["Cm"]) for a, b in zip(base, top)), 2e-4)
        record(gate, f"{name}: pressure lift less wake lift, largest", 0, max((r["CL"] - r["CL_wake"] for r in base), key=abs), .02)
        for label, size, tolerance in (("coarser body, 12 mm", M.Size(body_m=.012), .003), ("finer body, 6.5 mm", M.Size(body_m=.0065), .003),
                                       ("24 panels along the chord", M.Size(chord=24), .003), ("half the strip width", M.Size(refine=2), .01)):
            other = solve(out, name, states, size)
            record(gate, f"{name}: dCm/dCL, {label}", slope(base), slope(other), tolerance)
            record(gate, f"{name}: CL per degree, {label}", lift(base), lift(other), .002)
        if not all(r["ok"] for r in rows):
            return False
    return True


if __name__ == "__main__":
    passed = main(Path(sys.argv[1]).resolve())
    with (HERE / "gates.csv").open("w", newline="") as f:
        table = csv.DictWriter(f, rows[0], lineterminator="\n")
        table.writeheader()
        table.writerows(rows)
    if not passed:
        raise SystemExit("a gate failed")
