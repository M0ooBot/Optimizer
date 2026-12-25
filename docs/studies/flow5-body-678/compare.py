"""Hold the joined-body predictions against Report 678, beside the earlier methods. Writes comparison.csv.

usage: compare.py       reads saved results only

The measured points, the interpolation, the fit interval and the wall upwash are those of ../tailed-tunnel/compare.py,
whose functions are used. The rows of the earlier methods are read from its comparison.csv.
"""
import csv
import hashlib
import importlib.util
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "tailed-tunnel"
spec = importlib.util.spec_from_file_location("tailed_tunnel_compare", OLD / "compare.py")
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)

ALONE, MID, OFF, ON0, ON4 = ("body_alone", "mid_tail_off_no_fillet", "mid_set4_tail_off_no_fillet", "mid_set4_tail_fin_0_no_fillet",
                             "mid_set4_tail_fin_-4_no_fillet")
SETTING = f"{ON0} less {ON4}"
EARLIER = {("flow5, settled wake", "False"): "flow5, no body", ("flow5, settled wake", "Munk"): "flow5, Munk term",
           ("AVL, CLAF 1", "False"): "AVL CLAF 1, no body", ("AVL, CLAF 1", "Munk"): "AVL CLAF 1, Munk term"}


def main():
    old.check_frozen()
    record = json.loads((HERE / "predictions.json").read_text())
    for name, digest in {**record["frozen"], **record["scripts"]}.items():
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest, f"{name} changed after the predictions"
    seen, table = old.measured(), defaultdict(list)
    for r in csv.DictReader((HERE / "predictions.csv").open()):
        table[r["configuration"], r["wake"], r["mesh"]].append([float(r[k]) for k in ("report_alpha_deg", "CL", "Cm", "CL_pressure")])
    table = {k: np.array(sorted(v)).T for k, v in table.items()}
    rows = []

    def points(name):
        return np.array([seen[name][a] for a in sorted(seen[name]) if old.FIT[0] <= a <= old.FIT[1]])

    def add(kind, name, method, value, reference):
        rows.append(dict(quantity=kind, configuration=name, method=method, value=round(float(value), 5), measured=round(float(reference), 5),
                         error=round(float(value - reference), 5), error_percent=round(100 * float(value / reference - 1), 1)))

    p = points(ALONE)
    a, _, cm, _ = table[ALONE, "body axis", "coarse"]
    add("dCm per degree", ALONE, "flow5, real body", old.slope(p[:, 0], np.interp(p[:, 0], a, cm)), old.slope(p[:, 0], p[:, 2]))
    add("dCm per degree", ALONE, "Munk term", old.munk("geometry.json"), old.slope(p[:, 0], p[:, 2]))

    for wake in ("settled", "body axis"):
        for mesh in ("extrapolated", "coarse"):
            method = "flow5, real body" + ("" if (wake, mesh) == ("settled", "extrapolated") else f" ({wake} wake, {mesh} mesh)")
            polar = {n: table[n, wake, mesh] for n in (MID, OFF, ON0, ON4)}
            # Per degree of extra upwash at the tail, from the two tail settings 4 degrees apart.
            upwash = [np.mean(polar[ON0][k] - polar[ON4][k]) / 4 for k in (1, 2)]

            def solved(name, extra=old.UPWASH[1]):
                p = points(name)
                out = np.array([old.line(p[:, 0], polar[name][0], polar[name][k]) for k in (1, 2)])
                return out + np.outer(upwash, extra * p[:, 1]) if name in (ON0, ON4) else out
            for name in (MID, OFF, ON0, ON4):
                p, q = points(name), solved(name)
                add("dCm/dCL", name, method, old.slope(*q), old.slope(p[:, 1], p[:, 2]))
                add("CL per degree", name, method, old.slope(p[:, 0], q[0]), old.slope(p[:, 0], p[:, 1]))
                add("dCm per degree", name, method, old.slope(p[:, 0], q[1]), old.slope(p[:, 0], p[:, 2]))
            z, w = points(OFF), solved(OFF)
            for name in (ON0, ON4):
                p, q = points(name), solved(name)
                add("tail share of dCm/dalpha", name, method, old.slope(p[:, 0], q[1]) - old.slope(z[:, 0], w[1]),
                    old.slope(p[:, 0], p[:, 2]) - old.slope(z[:, 0], z[:, 2]))
            p, z = points(ON0), points(ON4)
            middle = .5 * (p[:, 0].mean() + z[:, 0].mean())
            at = lambda x, y: np.polyval(np.polyfit(x, y, 1), middle)
            add("dCm per degree of tail setting", SETTING, method, (at(p[:, 0], solved(ON0)[1]) - at(z[:, 0], solved(ON4)[1])) / 4,
                (at(p[:, 0], p[:, 2]) - at(z[:, 0], z[:, 2])) / 4)

    wanted = {(r["quantity"], r["configuration"]): r["measured"] for r in rows}
    for r in csv.DictReader((OLD / "comparison.csv").open()):
        key, method = (r["quantity"], r["configuration"]), EARLIER.get((r["method"], r["body"]))
        if key in wanted and method:
            assert abs(float(r["measured"]) - wanted[key]) < 2e-5, key     # same measured points, same fit
            rows.append(dict(quantity=key[0], configuration=key[1], method=method, value=float(r["value"]), measured=float(r["measured"]),
                             error=float(r["error"]), error_percent=float(r["error_percent"])))
    with (HERE / "comparison.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for quantity, name in wanted:
        print(f"\n{quantity}, {name}: measured {wanted[quantity, name]:+.4f}")
        for r in rows:
            if (r["quantity"], r["configuration"]) == (quantity, name):
                print(f"  {r['method']:50}{r['value']:+.4f}  error {r['error']:+.4f} {r['error_percent']:+7.1f}%")


if __name__ == "__main__":
    main()
