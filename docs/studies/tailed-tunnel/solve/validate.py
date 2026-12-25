"""Checks of both solver chains against limits that must hold, on simple shapes. Writes validation.csv.

usage, from the worktree root: PYTHONPATH=src:. .venv/bin/python docs/studies/tailed-tunnel/solve/validate.py RUN_DIR
"""
import json
import re
import sys
from dataclasses import replace
from pathlib import Path

import aerosandbox as asb
import numpy as np
import pandas as pd

import avl_run
import flow5_deck as f5
from simple import CHORD, HALF, STATE, TAIL_CHORD, TAIL_HALF, aircraft, rectangle, tail, wing

ALPHAS = (0., 4., 8.)
MESH = f5.Mesh(span={"wing": 24, "tail": 12, "fin": 12, "port half": 12, "starboard half": 12}, chord=16)
AREA = 2 * CHORD * HALF
rows = []


def record(code, check, want, got, tolerance):
    want, got = np.broadcast_arrays(np.atleast_1d(np.asarray(want, dtype=float)), np.asarray(got, dtype=float))
    k = np.abs(got - want).argmax()
    rows.append(dict(code=code, check=check, expected=want[k], solved=got[k], difference=got[k] - want[k],
                     tolerance=tolerance, ok=bool(abs(got[k] - want[k]) <= tolerance)))


def solver(code, out):
    def flow5(name, plane, state=STATE, alphas=ALPHAS):
        return f5.loads(f5.solve(out / "flow5" / name, plane, state, alphas, MESH))

    def avl(name, plane, state=STATE, alphas=ALPHAS):
        spans = {w.name: MESH.span[w.name] for w in plane.wings}
        return avl_run.polar(out / "avl" / name, plane, state, alphas, claf="one", span=spans)
    return flow5 if code == "flow5" else avl


def main(out):
    base, far = aircraft(wing(), tail()), aircraft(wing(), tail(z=40.))
    fin = rectangle("fin", TAIL_CHORD, TAIL_HALF, (.8, 0., .05), 3., direction=(0, 0, 1), symmetric=False)
    flat = rectangle("fin", TAIL_CHORD, TAIL_HALF, (.8, 0., .05), 3., symmetric=False)
    for code in ("flow5", "AVL"):
        run = solver(code, out)
        both, alone, only = run("base", base), run("wing", aircraft(wing())), run("tail", aircraft(tail()))
        apart = run("far", far)
        record(code, "tail 40 m above the wing: tail lift as alone", only["CL tail"], apart["CL tail"], 2e-4)
        record(code, "tail 40 m above the wing: wing lift as alone", alone["CL wing"], apart["CL wing"], 2e-4)
        record(code, "tail in place feels downwash: tail lift slope over that of the tail alone, below 1", .6,
               np.ptp(both["CL tail"]) / np.ptp(only["CL tail"]), .25)
        total = "CL_pressure" if code == "flow5" else "CL"
        record(code, "surface lifts add up to the total", both[total], both["CL wing"] + both["CL tail"], 2e-4)
        record(code, "surface moments add up to the total", both["Cm"], both["Cm wing"] + both["Cm tail"], 2e-4)

        shift = np.array([.03, 0, .02])
        state = replace(STATE, moment_point_m=tuple(np.add(STATE.moment_point_m, shift)))
        moved = run("moved", aircraft(wing(), tail(), state=state), state)
        a = np.radians(both.alpha_deg)
        if code == "flow5":
            points = json.loads((out / "flow5/base/result.json").read_text())["points"]
            force = np.array([p["pressure_m2"] for p in points]) / AREA
        else:  # AVL prints total body-axis forces, x forward and z down
            texts = [(out / f"avl/base/a{k:g}/totals.txt").read_text() for k in ALPHAS]
            force = np.array([[-float(re.search(r"CXtot\s*=\s*(\S+)", t)[1]), 0, -float(re.search(r"CZtot\s*=\s*(\S+)", t)[1])] for t in texts])
        record(code, "moment point moved by (0.03, 0, 0.02) m: Cm change",
               (shift[0] * force[:, 2] - shift[2] * force[:, 0]) / CHORD, moved.Cm - both.Cm, 2e-4)
        record(code, "moment point moved: CL unchanged", both.CL, moved.CL, 1e-5)
        for key in ("CY", "Cl", "Cn"):
            record(code, f"mirrored aircraft has no {key}", 0., both[key], 5e-5)

        # One panel in two attitudes: standing with its upper side to port, and lying to starboard.
        # Turning (y, z) from (0, 1) to (1, 0) takes the flat panel's lift to a side force to port.
        up, down = run("fin", aircraft(fin), alphas=(0.,)), run("flat", aircraft(flat), alphas=(0.,))
        record(code, "standing fin: side force is minus the lift of the same panel lying flat", -down.CL, up.CY, 2e-4)
        record(code, "standing fin: no lift", 0., up.CL, 2e-4)

        level = run("vee0", aircraft(rectangle("tail", TAIL_CHORD, TAIL_HALF, (.8, 0., .05), 2.)))
        tilt = np.radians(1.)
        slight = run("vee1", aircraft(rectangle("tail", TAIL_CHORD, TAIL_HALF, (.8, 0., .05), 2., direction=(0, np.cos(tilt), np.sin(tilt)))))
        record(code, "V-tail at 1 deg dihedral: lift as the flat tail", level.CL, slight.CL, 3e-4)
        tilt = np.radians(45.)
        vee = run("vee45", aircraft(rectangle("tail", TAIL_CHORD, TAIL_HALF, (.8, 0., .05), 0., direction=(0, np.cos(tilt), np.sin(tilt)))))
        zero = run("vee45-flat", aircraft(rectangle("tail", TAIL_CHORD, TAIL_HALF, (.8, 0., .05), 0.)))
        # cos^2 is the strip rule. The panels' effect on each other raises it, so this is a sanity band, not a limit.
        record(code, "V-tail at 45 deg: lift over the flat tail, strip rule 0.5", .5, np.ptp(vee.CL) / np.ptp(zero.CL), .1)
        twin = run("twin", aircraft(rectangle("fin", TAIL_CHORD, TAIL_HALF, (.8, .3, .05), 3., direction=(0, 0, 1))), alphas=(0.,))
        record(code, "V-tail at 90 deg, two panels 0.6 m apart: no lift", 0., twin.CL, 2e-4)
        record(code, "V-tail at 90 deg, two panels 0.6 m apart: no side force", 0., twin.CY, 2e-4)

        flap = tail(twist=0.)
        flap.xsecs[0].control_surfaces = [asb.ControlSurface(name="elevator", hinge_point=.7, deflection=5.)]
        record(code, "elevator 5 deg down on a wing and tail: Cm change against AVL", np.nan if code == "flow5" else 0.,
               run("elevator", aircraft(wing(), flap)).Cm - run("neutral", aircraft(wing(), tail(twist=0.))).Cm, np.nan)

    # Surfaces off the centre become one-sided flow5 wings, whose triangles all lean the same way.
    halves = {side: rectangle(f"{side} half", CHORD, HALF, (0., .3 * s, 0.), direction=(0, s, 0), symmetric=False)
              for side, s in (("starboard", 1), ("port", -1))}
    halves["port"].xsecs = halves["port"].xsecs[::-1]  # AeroSandbox panels that run to port are upside down
    pair = solver("flow5", out)("halves", aircraft(*halves.values()))
    record("flow5", "two halves 0.6 m apart: lift the same on both", pair["CL_far starboard half"], pair["CL_far port half"], 5e-4)
    record("flow5", "two halves 0.6 m apart: no roll", 0., pair.Cl, 5e-5)
    table = pd.DataFrame(rows)
    change = table[table.check.str.startswith("elevator")]
    want = change[change.code == "AVL"].solved.iloc[0]
    k = change[change.code == "flow5"].index[0]
    table.loc[k, ["expected", "difference", "tolerance"]] = want, table.solved[k] - want, .15 * abs(want)
    table.loc[k, "ok"] = abs(table.difference[k]) <= table.tolerance[k]
    table = table.drop(change[change.code == "AVL"].index)
    table.to_csv(Path(__file__).with_name("validation.csv"), index=False, float_format="%.6g", lineterminator="\n")
    print(table.round(5).to_string())


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
