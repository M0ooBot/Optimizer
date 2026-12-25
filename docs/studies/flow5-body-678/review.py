"""Added after review: the same comparison under other choices. Writes review.csv. Solves nothing and changes no frozen result.

usage: review.py
"""
import csv
from pathlib import Path

import numpy as np

from compare import ALONE, MID, OFF, OLD, ON0, ON4, old
from strip_body import moment

HERE = Path(__file__).resolve().parent
CASES = (MID, OFF, ON0, ON4)
rows = []


def add(check, quantity, name, method, value, reference):
    rows.append(dict(check=check, quantity=quantity, configuration=name, method=method, value=round(float(value), 5),
                     measured=round(float(reference), 5), error=round(float(value - reference), 5)))


def polars():
    """(method, wake) -> configuration -> incidence, CL, Cm and, for the real body, CL from pressures."""
    out = {}
    for r in csv.DictReader((HERE / "predictions.csv").open()):
        if r["mesh"] == "extrapolated":
            out.setdefault(("flow5, real body", r["wake"]), {}).setdefault(r["configuration"], []).append(
                [float(r[k]) for k in ("report_alpha_deg", "CL", "Cm", "CL_pressure")])
    out = {k: {n: np.array(sorted(t)).T for n, t in v.items()} for k, v in out.items()}
    earlier = old.predicted()
    for wake in ("settled", "body axis"):
        out["flow5, Munk term", wake] = {n: earlier.get((n, "flow5", "", False, wake, "extrapolated"),
                                                        earlier[n, "flow5", "", False, "body axis", "extrapolated"]) for n in CASES}
    out["AVL CLAF 1, Munk term", "body axis"] = {n: earlier[n, "AVL", "one", False, "body axis", "12x60 aligned"] for n in CASES}
    return out


def main():
    seen, table, term = old.measured(), polars(), old.munk("geometry.json")
    upwash = {(r["configuration"], r["code"]): (float(r["dCL_per_deg"]), float(r["dCm_per_deg"]))
              for r in csv.DictReader((OLD / "solve/upwash.csv").open()) if r["body"] == "False" and r["claf"] in ("", "one")}

    def loads(method, wake, name, at, lift=1):
        """CL and Cm at the tunnel points. Up to 4 degrees as in compare.py, else from a parabola through -4 to 8 degrees."""
        t = table[method, wake][name]
        p = np.array([seen[name][a] for a in at])
        curve = (lambda y: old.line(p[:, 0], t[0], y)) if max(at) <= 8 else (lambda y: np.polyval(np.polyfit(t[0][:7], y[:7], 2), p[:, 0]))
        cl, cm = curve(t[lift]), curve(t[2])
        if name in (ON0, ON4):
            both = table[method, wake]
            tail = [np.mean(both[ON0][k] - both[ON4][k]) / 4 for k in (1, 2)] if "real" in method else upwash[name, method.replace(",", " ").split()[0]]
            cl, cm = cl + tail[0] * old.UPWASH[1] * p[:, 1], cm + tail[1] * old.UPWASH[1] * p[:, 1]
        return p, cl, cm + (term * p[:, 0] if "Munk" in method else 0)

    for label, at in (("0 and 4 degrees", (0, 4)), ("0, 4 and 12 degrees", (0, 4, 12))):
        for method, wake in table:
            for name in CASES:
                p, cl, cm = loads(method, wake, name, at)
                add(label, "dCm/dCL", name, f"{method}, {wake} wake", old.slope(cl, cm), old.slope(p[:, 1], p[:, 2]))
    for name in CASES:
        p, cl, cm = loads("flow5, real body", "settled", name, (0, 4), lift=3)
        add("lift from pressures", "dCm/dCL", name, "flow5, real body, settled wake", old.slope(cl, cm), old.slope(p[:, 1], p[:, 2]))
        t = table["flow5, real body", "settled"][name]
        add("lift from pressures", "largest pressure lift less wake lift", name, "flow5, real body, settled wake", max(t[3] - t[1], key=abs), 0)

    wing = np.array([seen["wing_alone"][a] for a in (0, 4)])
    base = old.slope(wing[:, 1], wing[:, 2])
    earlier, alone = old.predicted(), {}
    for method, key in (("flow5", ("flow5", "", False, "body axis", "extrapolated")), ("AVL CLAF 1", ("AVL", "one", False, "body axis", "12x60 aligned"))):
        a, cl, cm = earlier["wing_alone", *key]
        alone[method] = old.slope(np.interp(wing[:, 0], a, cl), np.interp(wing[:, 0], a, cm))
        add("wing alone", "dCm/dCL", "wing_alone", method, alone[method], base)
    for name in (MID, OFF):
        for method in ("flow5, real body", "flow5, Munk term"):
            p, cl, cm = loads(method, "settled", name, (0, 4))
            add("body's shift", "dCm/dCL less wing alone", name, method, old.slope(cl, cm) - alone["flow5"], old.slope(p[:, 1], p[:, 2]) - base)
        slope = old.slope(p[:, 0], cl)      # flow5's lift slope without a body
        for rule, text in (("line", "strips, downwash of a lifting line"), ("tail", "strips, Multhopp's rule behind the wing")):
            add("body's shift", "dCm/dCL less wing alone", name, text, moment(np.degrees(slope), rule) / slope,
                old.slope(p[:, 1], p[:, 2]) - base)

    t = [[float(r[k]) for k in ("report_alpha_deg", "Cm")] for r in csv.DictReader((HERE / "predictions.csv").open()) if r["configuration"] == ALONE]
    for top in (4, 8):
        p = np.array([seen[ALONE][a] for a in range(0, top + 1, 4)])
        add(f"body alone, 0 to {top} degrees", "dCm per degree", ALONE, "flow5, real body", old.slope(p[:, 0], np.interp(p[:, 0], *np.array(sorted(t)).T)),
            old.slope(p[:, 0], p[:, 2]))
        add(f"body alone, 0 to {top} degrees", "dCm per degree", ALONE, "Munk term", term, old.slope(p[:, 0], p[:, 2]))

    # Without a tail, strips and chordwise panels halved together. The frozen numbers above come from halving strips only.
    joint = {r["configuration"]: {k: float(r[k]) for k in ("dCm_dCL", "CL_per_degree", "dCm_per_degree", "measured")}
             for r in csv.DictReader((HERE / "refinement.csv").open()) if (r["strips"], r["chord_panels"]) == ("2", "32")}
    bare = joint["wing_alone"]
    add("refined together", "dCm/dCL", "wing_alone", "flow5", bare["dCm_dCL"], bare["measured"])
    for name in (MID, OFF):
        r = joint[name]
        add("refined together", "dCm/dCL", name, "flow5, real body, body axis wake", r["dCm_dCL"], r["measured"])
        add("refined together", "dCm/dCL", name, "flow5, Munk term", (bare["dCm_per_degree"] + term) / bare["CL_per_degree"], r["measured"])
        add("refined together", "dCm/dCL less wing alone", name, "flow5, real body, body axis wake", r["dCm_dCL"] - bare["dCm_dCL"], r["measured"] - base)

    with (HERE / "review.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    last = None
    for r in rows:
        key = r["check"], r["quantity"], r["method"]
        print(("" if key == last else "\n" + " | ".join(key) + ": ") + f"[{r['configuration'][:22]}] {r['value']:+.4f} vs {r['measured']:+.4f} err {r['error']:+.4f}; ", end="")
        last = key
    print()


if __name__ == "__main__":
    main()
