"""Pitch budget between AVL and flow5 for the full wing, neutral elevons, 12 m/s.

    .venv/bin/python docs/studies/fw-flow5-pitch/avl/budget.py

Interpolates points.csv, adjusted.csv and flow5/points.csv at equal lift. Writes budget.csv.
"""
import csv
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ARCHIVE = dict(CL=.306333, alpha=5.209, Cm=-.000784)   # neutral-12.json, 48 x 8 thick


def read(path, **match):
    with path.open() as file:
        return [r for r in csv.DictReader(file) if all(r[k] == v for k, v in match.items())]


def curve(rows):
    a, cl, cm = (np.array([float(r[k]) for r in rows]) for k in ("alpha_deg", "CL", "Cm"))
    cm = cm + [float(r.get("Cm_strip_correction") or 0) for r in rows]
    fit = np.polyfit(cl, cm, 2)
    angle = np.polyfit(cl, a, 2)
    return lambda at: (np.polyval(fit, at), np.polyval(angle, at), np.polyval(np.polyder(fit), at))


adjusted, flow = HERE / "adjusted.csv", HERE.parent / "flow5/points.csv"
cases = {"AVL as archived": curve(read(HERE / "points.csv", variant="full"))}
for label, name in (("AVL, CLAF 1", "claf1"), ("AVL, source surface replaced by flow5's", "as-built"),
                    ("AVL + inviscid thick sections", "thick"), ("AVL + 8 per side uniform panels", "mesh8"),
                    ("AVL + 24 per side uniform panels", "mesh24")):
    cases[label] = curve(read(adjusted, variant=name))
if flow.exists():
    for n in ("8", "24", "32"):
        rows = read(flow, variant="full", mode="thick", span="48", chord=n, wake="30", nx="5")
        if rows:
            cases[f"flow5 thick 48 x {n}"] = curve(rows)
out = []
for label, at in cases.items():
    zero, lift = at(0.), at(ARCHIVE["CL"])
    out.append(dict(case=label, zero_lift_alpha_deg=zero[1], Cm_zero_lift=zero[0], alpha_deg=lift[1], Cm=lift[0], dCm_dCL=lift[2]))
base = out[0]
print(f"{'case':42s} a(CL=0)    Cm0   | at CL {ARCHIVE['CL']:.3f}: alpha     Cm      dCm/dCL   change in Cm")
for r in out:
    r["Cm_change"] = r["Cm"] - base["Cm"]
    print(f"{r['case']:42s} {r['zero_lift_alpha_deg']:.3f}  {r['Cm_zero_lift']:+.4f} |            {r['alpha_deg']:.3f}  {r['Cm']:+.4f}  {r['dCm_dCL']:+.4f}  {r['Cm_change']:+.4f}")
print(f"archived flow5 neutral-12: alpha {ARCHIVE['alpha']}, Cm {ARCHIVE['Cm']:+.4f}, change {ARCHIVE['Cm'] - base['Cm']:+.4f}")
with (HERE / "budget.csv").open("w", newline="") as file:
    writer = csv.DictWriter(file, list(out[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: f"{v:.5g}" if isinstance(v, float) else v for k, v in r.items()} for r in out)
