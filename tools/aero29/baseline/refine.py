"""Run B19 span/chord checks and a signed elevon perturbation."""

import argparse
import json
from pathlib import Path

from .replay import _record
import numpy as np
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import read_candidate

from .freeze import MANIFEST, write_json
from .solvers import bin_force, run_avl, run_ll


def with_bands(row, folder):
    a = np.genfromtxt(folder / row["strip_file"], names=True, delimiter=",")
    for band in (.05, .15):
        lift = bin_force(a["left_m"], a["right_m"], a["lift_N"], [-band, band])[0]
        row[f"share_within_{int(band * 1000)}mm"] = float(lift / row["lift_N"])
    return row


def holdout_ll(directory, output):
    prefix = "bare_exported-ll-pitch0.0000-a"
    def state(angle):
        key = directory / f"{prefix}{angle}"
        return (
            json.loads(Path(str(key) + ".json").read_text()),
            np.genfromtxt(Path(str(key) + "-strips.csv"), names=True, delimiter=","),
        )
    lo, hi = [state(angle) for angle in (0, 4)]
    slope = (hi[1]["section_cl"] - lo[1]["section_cl"]) / (hi[0]["CL"] - lo[0]["CL"])
    intercept = lo[1]["section_cl"] - lo[0]["CL"] * slope
    result = []
    for angle in (2, 6, 8):
        summary, strips = state(angle)
        if not np.array_equal(strips["y_m"], lo[1]["y_m"]):
            raise ValueError("LL holdout strip geometry differs from the fit")
        error = intercept + slope * summary["CL"] - strips["section_cl"]
        width = strips["right_m"] - strips["left_m"]
        result.append(dict(angle_deg=angle, mesh="LL4", aircraft_CL=summary["CL"],
                           section_lift_mae=float(np.average(np.abs(error), weights=width)),
                           section_lift_bias=float(np.average(error, weights=width)),
                           section_lift_max_abs_error=float(np.max(np.abs(error)))))
    write_json(output / "ll-holdout-loading.json", result)


def main(args):
    output = args.out
    output.mkdir(exist_ok=False, parents=True)
    manifest = json.loads(MANIFEST.read_text())
    issue = manifest["issue_baseline"]
    air = Atmosphere.from_provenance(issue["atmosphere"])
    speed = issue["speed_m_s"]
    candidate = read_candidate(args.bundle)
    plane = candidate.bare_airplane
    cg = manifest["cruise_reference"]["forward_grid_power_off"]["cg_xyz_m"]
    rows = []

    # The geometry-series baseline uses chord 6 and span 40 nominal. P03 uses
    # chord 12 and the same span counts. Here change span only from P03.
    for chord, span in ((12, 40), (12, 80)):
        label = f"avl-chord{chord}-span{span}"
        run, = run_avl(candidate, plane, air, speed, (4.,), 0., cg, args.avl, output / label,
                       chordwise=chord, spanwise=span)
        rows.append(with_bands(_record(output, label, run), output))
    for method in ("avl", "ll"):
        label = f"{method}-pitch-plus1"
        if method == "avl":
            result, = run_avl(candidate, plane, air, speed, (4.,), 1., cg, args.avl, output / label, chordwise=6)
        else:
            result = run_ll(plane, air, speed, 4, 1, cg, spanwise=4)
        rows.append(with_bands(_record(output, label, result), output))
    write_json(output / "mesh-and-sign-summary.json", rows)
    holdout_ll(args.p06, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--p06", type=Path, required=True)
    parser.add_argument("--avl", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args())
