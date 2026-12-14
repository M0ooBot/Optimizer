"""Derive the cross-adapter P04/P06 scorecard and 25 mm comparison from raw runs."""

import argparse
import csv
import gzip
import json
from pathlib import Path
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from common import panel_overlap
from geometry_parity import export_parity
from review_archives import audit_python_cases, audit_w7_archive

PICKS = {
    ("vsm", "rib", 32): "VSM rib",
    ("machupx", "nonlinear", 32): "MachUpX nonlinear*",
    ("flow5", "thin-inviscid", 28): "flow5 thin",
    ("flow5", "thick-inviscid", 28): "flow5 thick",
}


def write_csv(path, rows):
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def select_cases(cases, geometry, alpha=None):
    return [row for row in cases if row.get("solver_converged", row["status"] == "ok") and row["geometry"] == geometry
            and abs(row["speed_ms"] - 9.6494354162) < 1e-6
            and row.get("direction", "up") == "up" and row.get("deflection_deg", 0) == 0
            and (alpha is None or row["alpha_deg"] == alpha)]


def pick(row):
    if row["solver"] == "flow5" and "c8-" not in row["id"]:
        return None
    return PICKS.get((row["solver"], row["configuration"], row["half_panels"]))


def aggregate(rows, bins):
    fields = lambda key: np.array([float(row[key]) for row in rows])
    edges = np.c_[fields("edge_lo"), fields("edge_hi")]
    return np.array([panel_overlap(edges, fields("lift_n"), low, high)
                     for low, high in zip(bins[:-1]/1000, bins[1:]/1000, strict=True)])


def compress(src, target):
    with src.open("rb") as infile, target.open("wb") as compressed:
        with gzip.GzipFile(fileobj=compressed, mode="wb", mtime=0) as stream:
            shutil.copyfileobj(infile, stream)


def plot(output, bins, cases, bins_by_case, reference):
    labels = {"LL16_N": "LL16", "AVL_N": "AVL", "CFD_finer_N": "OpenFOAM issue mesh (finer)"}
    figure, axes = plt.subplots(2, 2, figsize=(13.5, 8.4), layout="constrained")
    ax, slope, geom, high = axes.ravel()
    for k, label in labels.items():
        ax.stairs(np.array([float(row[k]) for row in reference]), bins, label=label,
                  linestyle="--", linewidth=1.0, alpha=.7)
    for row in select_cases(cases, "b19-bare", 4):
        label = pick(row)
        if label:
            ax.stairs(bins_by_case[row["id"]], bins, label=label)
    ax.set(title="Bare B19 at 4°", xlabel="Projected span station (mm)", ylabel="Lift per 25 mm band (N)")
    ax.axvspan(-150, 150, color="tab:blue", alpha=.045)
    ax.legend(fontsize=8, ncol=2)
    for label in PICKS.values():
        rows = sorted([row for row in select_cases(cases, "b19-bare")
                       if pick(row) == label and row["alpha_deg"] in (0, 2, 4)],
                      key=lambda row: row["alpha_deg"])
        if len(rows) < 3:
            continue
        cl = np.array([row["cl"] for row in rows])
        matrix = np.array([bins_by_case[row["id"]] for row in rows])
        fit = ((cl-cl.mean()) @ (matrix-matrix.mean(axis=0)))/np.sum((cl-cl.mean())**2)
        slope.stairs(fit, bins, label=label)
    slope.set(title="Attached-range loading sensitivity", xlabel="Projected span station (mm)",
              ylabel="d(strip lift)/dCL (N)")
    slope.legend(fontsize=8)
    # Use a common CL requiring an actual monotonic bracket in each geometry.
    for geo, label in (("b19-centre-continuation", "Constant centre continuation"),
                       ("b19-centre-planform", "Exported centre planform"),
                       ("b19-centre-profiles", "Restored profiles"),
                       ("b19-bare", "Restored twist / bare B19")):
        rows = sorted([row for row in select_cases(cases, geo) if pick(row) == "VSM rib"
                       and row["alpha_deg"] <= 8], key=lambda row: row["alpha_deg"])
        cl = np.array([row["cl"] for row in rows])
        if not len(rows) or not (cl.min() <= .16 <= cl.max()) or np.any(np.diff(cl) <= 0):
            continue
        matrix = np.array([bins_by_case[row["id"]] for row in rows])
        values = [np.interp(.16, cl, column) for column in matrix.T]
        geom.stairs(values, bins, label=label)
    geom.set(title="VSM centre changes at matched CL = 0.16", xlabel="Projected span station (mm)",
             ylabel="Lift per 25 mm band (N)")
    geom.legend(fontsize=8)
    for label in ("VSM rib", "MachUpX nonlinear*"):
        for direction, style in (("up", "-"), ("down", "--")):
            cases_sorted = sorted([r for r in cases if r["geometry"] == "b19-bare"
                                   and pick(r) == label and r.get("direction") == direction
                                   and r.get("deflection_deg", 0) == 0 and r.get("speed_ms", 0) < 10.0],
                                  key=lambda r: r["alpha_deg"])
            high.plot([r["alpha_deg"] for r in cases_sorted],
                      [r.get("cl", np.nan) if r.get("solver_converged", r["status"] == "ok") else np.nan for r in cases_sorted],
                      style, marker=".", label=f"{label} {direction}")
    high.set(title="B19 angle continuation and solve gaps", xlabel="Angle of attack (°)",
             ylabel="Aircraft CL")
    high.legend(fontsize=8)
    figure.savefig(output, dpi=150)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--flow5", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--flow5-inputs", type=Path, nargs="+", default=[])
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    cases = []
    raw = {}
    for directory, prefix in ((args.python, "python"), (args.flow5, "flow5")):
        for row in json.loads((directory / f"{prefix}-cases.json").read_text()):
            if row["solver"] == "machupx":
                row["solver_source"] = "9935476 + explicit-coordinate sweep correction"
            if row.get("reason"):
                row["reason"] = row["reason"].splitlines()[0]
            cases.append(row)
        src = directory / f"{prefix}-strips.csv"
        with src.open(encoding="utf-8") as fp:
            for row in csv.DictReader(fp):
                raw.setdefault(row["id"], []).append(row)
        compress(src, output / f"{prefix}-strips.csv.gz")
    compress(args.python / "python-cases.json", output / "python-raw-cases.json.gz")
    audit_python_cases(cases, raw)
    w7 = audit_w7_archive(json.loads((args.python / "vsm-w7.json").read_text()))
    with (output / "vsm-w7.json.gz").open("wb") as file:
        with gzip.GzipFile(fileobj=file, mode="wb", mtime=0) as compressed:
            compressed.write((json.dumps(w7, indent=2) + "\n").encode("utf-8"))
    if args.bundle:
        export_parity(output, cases, raw, args.bundle, args.flow5_inputs)
    compress(args.flow5 / "flow5-xfoil.json", output / "flow5-xfoil.json.gz")
    write_csv(output / "scorecard.csv", cases)
    smoke = [r for r in cases if r["geometry"] in ("b19-bare", "control") and r["alpha_deg"] == 4
             and r.get("direction", "up") == "up" and r.get("deflection_deg", 0) == 0]
    write_csv(output / "smoke-4deg.csv", smoke)
    with args.reference.open(encoding="utf-8") as fp:
        reference = list(csv.DictReader(fp))
    bins = np.array([float(reference[0]["left_mm"])] + [float(r["right_mm"]) for r in reference])
    bare = [row for row in cases if row["geometry"].startswith("b19-") and row["geometry"] != "b19-full" and row["id"] in raw]
    integrated = {row["id"]: aggregate(raw[row["id"]], bins) for row in bare}
    write_csv(output / "b19-25mm-runs.csv", [
        dict(id=key, left_mm=left, right_mm=right, lift_n=lift)
        for key, values in integrated.items()
        for left, right, lift in zip(bins[:-1], bins[1:], values, strict=True)
    ])
    plot(output / "b19-adapter-comparisons.png", bins, cases, integrated, reference)


if __name__ == "__main__":
    main()
