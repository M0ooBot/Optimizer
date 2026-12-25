"""Compare neutral, finned B19 at 12 m/s with the archived issue #28 CFD.

    python docs/studies/fw-flow5-pitch/cfd/compare.py

Reads saved results only. The CFD comes from commit 7ee65fe, which must be present locally.
"""
import csv
import json
import subprocess
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
CFD = "7ee65fea58c91c74c5b9592afe211769bf32a6ea:docs/studies/fw3-issue-28/cfd/"
MATCHED_CL = 0.306342  # archived flow5 neutral point


def cfd(prefix):
    rows = []
    for angle in ("3.39444", "5.89444", "8.39444"):
        text = subprocess.run(["git", "show", f"{CFD}{prefix}b19-finned-12ms-a{angle}.json"],
                              cwd=HERE, capture_output=True, check=True).stdout
        data = json.loads(text)
        rows.append((data["conditions"]["alpha_deg"], data["terminal"]["cl"], data["terminal"]["cm"]))
    return data["mesh_quality"]["cells"], np.array(rows).T


def saved(path, **match):
    with (HERE.parent / path).open() as stream:
        return np.array([[float(row[key]) for key in ("alpha_deg", "CL", "Cm")] for row in csv.DictReader(stream)
                         if all(row[key] == value for key, value in match.items())]).T


def main():
    cases = {"AVL as archived": saved("avl/points.csv", variant="full"),
             "AVL CLAF 1": saved("avl/adjusted.csv", variant="claf1")}
    for prefix in ("coarse-", ""):
        cells, points = cfd(prefix)
        cases[f"CFD {cells} cells"] = points
    for chord in ("8", "24", "32"):
        cases[f"flow5 thick 48x{chord}"] = saved("flow5/points.csv", variant="full", mode="thick", span="48",
                                                 chord=chord, wake="30", nx="5")
    rows = []
    for name, (alpha, cl, cm) in cases.items():
        fit = np.polyfit(cl, cm, 2)
        rows.append(dict(case=name, alpha_deg=round(np.polyval(np.polyfit(cl, alpha, 2), MATCHED_CL), 3),
                         Cm=round(np.polyval(fit, MATCHED_CL), 4),
                         dCm_dCL=round(np.polyval(np.polyder(fit), MATCHED_CL), 4),
                         CL_per_deg=round(np.polyfit(alpha, cl, 1)[0], 4)))
    with (HERE / "comparison.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print((HERE / "comparison.csv").read_text())


if __name__ == "__main__":
    main()
