"""One change at a time: the uncertain dimensions listed in the source geometry, and Mach number. Writes sensitivities.csv.

usage, from the worktree root: PYTHONPATH=src:. .venv/bin/python docs/studies/tailed-tunnel/solve/sensitivities.py RUN_DIR

Body incidences 0 and 4 degrees, wake along the body axis, flow5 at 24 x 16. Every variant is read back against its own JSON.
"""
import copy
import json
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

import avl_run
from aircraft import SOURCE, load
from predict import AVL_MESH, VTAIL, avl, flow5, gate, shares, variant

INCH = .0254
ALPHAS = np.array([0., 4.])
SET4 = ("mid_set4_tail_fin_0_no_fillet", "mid_set4_tail_off_no_fillet")
HIGH, VEE = ("high_tail_0", "high_tail_off"), ("vtail47_it-5", "tail_off")


def move(names, axis, metres, moment_point=False):
    def change(data):
        for s in data["surfaces"]:
            if s["name"].startswith(names):
                for point in [k["le_m"] for k in s["sections"]] + ([s["incidence_pivot_m"]] if s["incidence_pivot_m"] else []):
                    point[axis] += metres
        if moment_point:
            for c in data["configurations"]:
                c["moment_point_m"][axis] += metres
    return change


def dihedral(degrees):
    def change(data):
        for s in data["surfaces"]:
            if s["name"].startswith("wing"):
                for k in s["sections"]:
                    k["le_m"][2] += k["le_m"][1] * np.tan(np.radians(degrees))
    return change


def setting(degrees):
    def change(data):
        for c in data["configurations"]:
            for name in c["incidence_deg"]:
                if "tail" in name:
                    c["incidence_deg"][name] += degrees
    return change


def pivot(axis, inches):
    def change(data):
        for s in data["surfaces"]:
            if s["name"].startswith("vtail"):
                s["incidence_pivot_m"][axis] = inches * INCH
    return change


def straight_elements(data):
    wing = data["surfaces"][0]["sections"]
    ends = [(np.array(k["le_m"]), np.array(k["le_m"]) + k["chord_m"] * np.array([np.cos(np.radians(k["twist_deg"])), 0, -np.sin(np.radians(k["twist_deg"]))]))
            for k in (wing[0], wing[-1])]
    for k in wing[1:-1]:
        f = k["le_m"][1] / wing[-1]["le_m"][1]
        nose, tail = ((1 - f) * a + f * b for a, b in zip(*ends))
        k["le_m"], k["chord_m"] = nose.tolist(), float(np.linalg.norm(tail - nose))
        k["twist_deg"] = float(np.degrees(np.arctan2(nose[2] - tail[2], tail[0] - nose[0])))


def cusped(data):
    for s in data["surfaces"]:
        for k in s["sections"]:
            k["airfoil"] = k["airfoil"].replace("-flat80", "").replace("-flat85", "")


def body_size(inches):
    def change(data):
        for s in data["body"]["stations"]:
            for key in ("width_m", "height_m"):
                s[key] = max(s[key] + 2 * inches * INCH, 0.) if s[key] else 0.
    return change


CASES = [(SOURCE, SET4, "nominal", lambda d: None)]
for sign in (-1, 1):
    CASES += [(SOURCE, SET4, f"wing and moment point {sign * .05:+g} in aft", move("wing", 0, sign * .05 * INCH, True)),
              (SOURCE, SET4, f"wing dihedral {sign * .5:+g} deg", dihedral(sign * .5)),
              (SOURCE, SET4, f"tail {sign * .03:+g} in aft", move("htail", 0, sign * .03 * INCH)),
              (SOURCE, SET4, f"tail setting {sign * .1:+g} deg", setting(sign * .1))]
CASES += [(SOURCE, HIGH, "nominal", lambda d: None)]
CASES += [(SOURCE, HIGH, f"wing height k/c {.22 + dz:.3f}", move("wing_high", 2, dz * .127, True)) for dz in (-.005, .005)]
CASES += [(VTAIL, VEE, "nominal", lambda d: None), (VTAIL, VEE, "tail pivot x 77.5 in", pivot(0, 77.5)), (VTAIL, VEE, "tail pivot x 93 in", pivot(0, 93.)),
          (VTAIL, VEE, "tail pivot z 0 in", pivot(2, 0.)), (VTAIL, VEE, "wing twist by straight elements", straight_elements),
          (VTAIL, VEE, "65-series cusp instead of flat sides", cusped)]
for sign in (-1, 1):
    CASES += [(VTAIL, VEE, f"tail apex {sign * .25:+g} in up", move("vtail", 2, sign * .25 * INCH)),
              (VTAIL, VEE, f"wing {sign * .3:+g} in up", move("wing", 2, sign * .3 * INCH)),
              (VTAIL, VEE, f"tail setting {sign * .1:+g} deg", setting(sign * .1)),
              (VTAIL, VEE, f"body half width and height {sign * .45:+g} in", body_size(sign * .45))]


def numbers(on, off):
    lift = np.ptp(on.CL)
    return dict(CL_per_deg=lift / 4, Cm_at_4=on.Cm.iloc[1], dCm_dCL=(on.Cm.iloc[1] - on.Cm.iloc[0]) / lift,
                dCm_dCL_tail_off=(off.Cm.iloc[1] - off.Cm.iloc[0]) / np.ptp(off.CL), dCm_tail_at_4=on.Cm.iloc[1] - off.Cm.iloc[1],
                dCm_tail_per_deg=((on.Cm - off.Cm).iloc[1] - (on.Cm - off.Cm).iloc[0]) / 4)


def main(out):
    checks, rows = [], []

    def solve(case):
        source, (on, off), label, change = case
        data = copy.deepcopy(json.loads(source.read_text()))
        change(data)
        folder = out / f"{source.stem}-{on}" / label.replace(" ", "_").replace("/", "-")
        varied = variant(folder, source, data)
        setups = [next(c for c in data["configurations"] if c["name"] == n) for n in (on, off)]
        found = []
        for code, claf, body in (("AVL", "written", False), ("AVL", "one", False), ("AVL", "written", True), ("AVL", "one", True), ("flow5", "", False)):
            if code == "AVL":
                pair = [avl(varied, s, folder, checks, ALPHAS, body, claf) for s in setups]
            elif label.startswith("body"):
                continue
            else:
                pair = [flow5(varied, s, folder, checks, ALPHAS, wakes=("body",))["body"] for s in setups]
            found.append(dict(source=source.name, configuration=on, change=label, code=code, claf=claf, body=body, **numbers(*pair)))
        return found
    with ThreadPoolExecutor(3) as pool:
        for found in pool.map(solve, CASES):
            rows += found
    for source, (on, off), mach in ((SOURCE, SET4, .06), (VTAIL, VEE, .35)):
        for claf in ("written", "one"):
            pair = []
            for name in (on, off):
                plane, state = load(name, source)
                pair.append(shares(avl_run.polar(out / f"mach/{name}-{claf}", plane, state, ALPHAS, claf=claf, mach=mach, **AVL_MESH), plane))
            rows.append(dict(source=source.name, configuration=on, change=f"Mach {mach:g} by AVL's Prandtl-Glauert rule", code="AVL", claf=claf, body=True, **numbers(*pair)))
    unique = {json.dumps([str(c[0]), c[1], {k: str(v) for k, v in c[2].items()}]): c for c in checks}
    with ProcessPoolExecutor(8) as pool:
        failures = [e for _, e in pool.map(gate, unique.values(), chunksize=4) if e]
    if failures:
        raise SystemExit("READ-BACK FAILED\n" + "\n".join(failures[:5]))
    table = pd.DataFrame(rows)
    keys = [k for k in table if table[k].dtype == float]
    group = ["source", "configuration", "code", "claf", "body"]
    base = table[table.change == "nominal"].set_index(group)[keys]
    change = table[keys] - base.loc[pd.MultiIndex.from_frame(table[group])].to_numpy()
    table = table.join(change.add_prefix("change_"))
    table.to_csv(Path(__file__).with_name("sensitivities.csv"), index=False, float_format="%.6g", lineterminator="\n")
    print(f"read-back passed on {len(unique)} runs")
    print(table[["configuration", "change", "code", "claf", "body", *change.add_prefix("change_").columns]].round(5).to_string())


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
