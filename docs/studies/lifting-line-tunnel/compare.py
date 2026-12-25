"""Compare the frozen lifting-line runs with the tunnel, beside the AVL and flow5 results of the earlier study.

usage, from the repository root: .venv/bin/python docs/studies/lifting-line-tunnel/compare.py

Reads saved results only. Incidence, wall upwash, Mach factor, moment point, fit interval and pairs are those of
tailed-tunnel/compare.py, which is imported. Before anything else the sums here are run on that study's AVL predictions
and must give the numbers in its comparison.csv. Writes comparison.csv and summary.csv.
"""
import csv
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("tailed_compare", HERE.parent / "tailed-tunnel/compare.py")
old = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(old)
METHODS = {"lifting line, evaluator's mesh": 4, "lifting line, 8 strips": 8}
BESIDE = ("AVL, CLAF as written", "AVL, CLAF 1", "AVL, CLAF 1, AeroSandbox strips", "flow5, settled wake")


def is_v(name):
    return name.startswith(("vtail", "tail_off"))


def turned(name):
    """A V-tail setting other than zero. Neither the evaluator's geometry nor AVL's lattice holds it exactly, see turned-tails.csv."""
    return any(p.strip().startswith("vtail") and not p.strip().endswith("it+0") for p in name.split(" less "))


def measured_points(seen, name, shared=None):
    return np.array([seen[name][a] for a in sorted(seen[name]) if old.FIT[0] <= a <= old.FIT[1] and (shared is None or a in shared)])


def at_points(solver, name, p, upwash, body=False):
    """CL and Cm at the measured incidences. solver(name) gives incidence, CL, Cm without body, the body's Cm and the
    change of CL and Cm per degree of upwash at the tail."""
    a, cl, cm, term, tail = solver(name)
    free, lift = p[:, 0], p[:, 1]
    assert a[0] - .3 <= free.min() and free.max() <= a[-1], name
    out = np.array([old.line(free, a, cl), old.line(free, a, cm)])
    if is_v(name):
        out *= old.MACH_FACTOR
    elif name in old.PAIRS:
        out += np.outer(tail, upwash * lift)
    if body:
        out[1] += old.line(free, a, term)
    return out


def lines(solver, seen):
    """Lift slope and dCm/dCL of each configuration."""
    rows, slope = [], old.slope
    for name in seen:
        p = measured_points(seen, name)
        if name == "body_alone" or len(p) < 2:
            continue
        for body in ("none", "Munk") if name != "wing_alone" else ("none",):
            q = at_points(solver, name, p, old.UPWASH[1], body == "Munk")
            if body == "none":
                rows.append(("CL per degree", name, body, slope(p[:, 0], q[0]), slope(p[:, 0], p[:, 1]), ""))
            rows.append(("dCm/dCL", name, body, slope(q[0], q[1]), slope(p[:, 1], p[:, 2]), ""))
    return rows


def quantities(solver, seen):
    """Rows of (quantity, configuration, body, value, measured, wall spread)."""
    rows, slope = lines(solver, seen), old.slope
    points = lambda name, shared: measured_points(seen, name, shared)
    solve = lambda name, p, upwash: at_points(solver, name, p, upwash)
    for on, off in old.PAIRS.items():
        shared = [a for a in seen[on] if a in seen[off] and old.FIT[0] <= a <= old.FIT[1]]
        if len(shared) < 2:
            continue
        p, z = points(on, shared), points(off, shared)
        got = [slope(p[:, 0], solve(on, p, u)[1]) - slope(z[:, 0], solve(off, z, u)[1]) for u in old.UPWASH]
        rows.append(("tail share of dCm/dalpha", on, "none", got[1], slope(p[:, 0], p[:, 2]) - slope(z[:, 0], z[:, 2]), abs(got[2] - got[0])))
    for low, high, step in old.SETTINGS:
        shared = [a for a in seen[low] if a in seen[high] and old.FIT[0] <= a <= old.FIT[1]]
        p, z = points(high, shared), points(low, shared)
        middle = .5 * (p[:, 0].mean() + z[:, 0].mean())
        change = lambda q, w: (np.polyval(np.polyfit(p[:, 0], q, 1), middle) - np.polyval(np.polyfit(z[:, 0], w, 1), middle)) / step
        rows.append(("dCm per degree of tail setting", high + " less " + low, "none", change(solve(high, p, old.UPWASH[1])[1], solve(low, z, old.UPWASH[1])[1]),
                     change(p[:, 2], z[:, 2]), ""))
    return rows


def avl(method):
    """The earlier study's predictions in the form quantities() takes."""
    code, claf, wake, mesh = old.METHODS[method]
    table = old.predicted()
    tail = {r["configuration"]: (float(r["dCL_per_deg"]), float(r["dCm_per_deg"])) for r in old.read("solve/upwash.csv")
            if (r["code"], r["claf"], r["body"]) == (code, claf, "False")}
    terms = {v: old.munk("geometry-vtail.json" if v else "geometry.json") for v in (False, True)}

    def solver(name):
        a, cl, cm = table[name, code, claf, False, wake, mesh]
        return a, cl, cm, terms[is_v(name)] * a, tail.get(name)
    return solver


def check_sums(seen):
    saved = {(r["quantity"], r["configuration"], r["method"], {"False": "none"}.get(r["body"], r["body"])): r for r in old.read("comparison.csv")}
    count = 0
    for method in ("AVL, CLAF as written", "AVL, CLAF 1"):
        for quantity, name, body, value, measured, _ in quantities(avl(method), seen):
            r = saved[quantity, name, method, body]
            assert abs(value - float(r["value"])) < 6e-6 and abs(measured - float(r["measured"])) < 6e-6, (quantity, name, method, body, value, r)
            count += 1
    print(f"{count} AVL numbers of the earlier study reproduced")


def main():
    old.check_frozen()
    seen = old.measured()
    check_sums(seen)
    frozen = json.loads((HERE / "predictions.json").read_text())
    for group in ("frozen", "scripts"):
        for name, digest in frozen[group].items():
            assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest, name
    table, up = pd.read_csv(HERE / "predictions.csv"), pd.read_csv(HERE / "upwash.csv")
    rows = []
    for method, strips in METHODS.items():
        t = {k: v.sort_values("report_alpha_deg") for k, v in table[table.strips == strips].groupby("configuration")}
        u = {r.configuration: (r.dCL_per_deg, r.dCm_per_deg) for r in up[up.strips == strips].itertuples()}
        solver = lambda name: (*t[name][["report_alpha_deg", "CL", "Cm_surfaces", "Cm_body"]].to_numpy().T, u.get(name))
        rows += [dict(quantity=q, configuration=n, method=method, body=b, value=v, measured=m, wall_spread=w) for q, n, b, v, m, w in quantities(solver, seen)]
    for r in old.read("comparison.csv"):
        if r["method"] in BESIDE and r["body"] in ("False", "Munk"):
            rows.append(dict(quantity=r["quantity"], configuration=r["configuration"], method=r["method"], body={"False": "none"}.get(r["body"], r["body"]),
                             value=float(r["value"]), measured=float(r["measured"]), wall_spread=r["wall_spread"]))
    out = pd.DataFrame(rows)
    out["error"] = out.value - out.measured
    out["error_percent"] = 100 * (out.value / out.measured - 1)
    out["geometry_exact"] = [m.startswith("flow5") or not turned(n) for m, n in zip(out.method, out.configuration)]
    order = ["quantity", "configuration", "method", "body", "value", "measured", "error", "error_percent", "wall_spread", "geometry_exact"]
    out[order].to_csv(HERE / "comparison.csv", index=False, float_format="%.5g", lineterminator="\n")
    # Which cases go together. A turned V-tail never enters the headline rows.
    def group(r):
        name = r.configuration
        if name == "wing_alone":
            return "678 wing alone"
        if r.quantity.startswith("tail share") or r.quantity.startswith("dCm per"):
            tail = True
        else:
            tail = name in old.PAIRS
        model = "1478" if is_v(name) else "678"
        return f"{model} {'tail on' if tail else 'tail off'}" + (", tail turned" if turned(name) else "")
    out["cases"] = [group(r) for r in out.itertuples()]
    summary = out.groupby(["cases", "quantity", "body", "method"], sort=False).agg(
        n=("error", "size"), mean_error=("error", "mean"), mean_abs_error=("error", lambda e: e.abs().mean()), mean_percent=("error_percent", "mean"),
        smallest=("error", "min"), largest=("error", "max")).reset_index()
    summary.sort_values(["cases", "quantity", "body"], kind="stable").to_csv(HERE / "summary.csv", index=False, float_format="%.4g", lineterminator="\n")
    print(summary.sort_values(["cases", "quantity", "body"], kind="stable").to_string(float_format=lambda v: f"{v:+.4f}"))


if __name__ == "__main__":
    main()
