"""Exploratory VSM replay of the Figure 2 raster drawing dimensions."""

from argparse import ArgumentParser
import csv
from dataclasses import replace
import json
from pathlib import Path
from time import perf_counter

from tools.fw_study_1.replay.run import IMPORT_SECONDS, environment, path_run, peak_rss_bytes, write_json
from tools.fw_study_1.taper.geometry import MEAN_CHORD_M, model

import numpy as np

from common import NU, RHO
from polars import PolarTable


def draw_geometry(nominal, dimensions):
    c = np.array([float(dimensions["drawing_root_chord_mm"]), float(dimensions["drawing_tip_chord_mm"])]) / 1000
    qc = nominal.qc.copy()
    qc[1, 0] = float(dimensions["drawing_tip_quarter_chord_x_mm"]) / 1000
    vector = np.c_[c, np.zeros((2, 2))]
    return replace(nominal, le=qc - .25 * vector, te=qc + .75 * vector, chord=c)


def run(directory, output):
    output.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    source = json.loads((directory / "geometry.json").read_bytes())
    points = np.asarray(source["section_data"]["uiuc_coordinates"])
    raw, results = [], []
    with (directory / "figure2-planform-comparison.csv").open(encoding="utf-8", newline="") as stream:
        for dimensions in csv.DictReader(stream):
            began = perf_counter()
            taper = float(dimensions["taper"])
            nominal = model(taper, points)
            geo = draw_geometry(nominal, dimensions)
            lookup = PolarTable(geo)
            prepared = perf_counter() - began
            for reynolds in (100_000, 150_000):
                speed = reynolds * NU / MEAN_CHORD_M
                trajectory = path_run(geo, lookup, speed, 32, (-4., -2., 0., 2., 4., 6., 8.),
                                      weight_n=None, validation="raster_drawing_stress_test_only")
                context = dict(solver="VSM", taper=taper, reynolds_mean_chord=reynolds,
                               geometry_variant="drawing", speed_ms=speed)
                raw.append(dict(context, geometry=dimensions, preparation_seconds=prepared,
                                reference_area_m2=geo.area, reference_mac_m=geo.mac, data=trajectory))
                for row in trajectory["samples"]:
                    if row["alpha_deg"] < 0.:
                        continue
                    screen = row["final_polar_screen_passes"]
                    reason = []
                    if not row["solver_converged"]:
                        reason.append(row.get("solver_status", "solver_error"))
                    if row.get("final_table_coverage") != "within":
                        reason.append("final_lookup_outside")
                    if row.get("final_confidence_screen") != "passes":
                        reason.append("final_confidence_below_floor")
                    results.append(dict(context, alpha_deg=row["alpha_deg"], CL=row.get("cl"),
                                        status="ok" if screen else "unsupported", reason="|".join(reason)))
                print(f"S8036 taper {taper:g}, mean Re {reynolds}: "
                      f"{sum(s['final_polar_screen_passes'] for s in trajectory['samples'])}/7 pass polar screen",
                      flush=True)
    with (output / "drawing-C-scores.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, results[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    write_json(output / "drawing-C-raw.json.gz", dict(data=raw, source=source["source"],
               environment=environment(), rho_kg_m3=RHO, nu_m2_s=NU,
               elapsed_seconds=perf_counter() - start, import_seconds=IMPORT_SECONDS,
               peak_rss_bytes=peak_rss_bytes()))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--study-1-taper", type=Path, default=Path("docs/studies/fw-study-1/taper"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.study_1_taper, args.output)
