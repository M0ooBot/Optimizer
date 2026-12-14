"""Locate conditional first-section-limit/W7 points on converged VSM branches."""

import argparse
import json
from pathlib import Path

from run_python import table_utilization
from common import MASS, SPEED, b19_geometry, json_ready
from polars import PolarTable
from review_metrics import w7_crossing_assessment, with_model_assessment
from vsm_probe import VsmProbe


def first_crossing(geo, table, speed, half_panels, factors):
    probe = VsmProbe(geo, table, half_panels, (0, 0, 0))
    data, crossings = [], {}
    for alpha in range(0, 23):
        summary, strips = probe.solve(alpha, speed)
        summary.update(table_utilization(geo, table, strips))
        with_model_assessment(summary)
        summary["w7_eligible"] = False
        summary["fraction_semispan"] = summary["peak_station_mm"]/(geo.span*500)
        summary["alpha_deg"] = alpha
        data.append(summary)
        if len(data) == 1 or not summary["solver_converged"] or not data[-2]["solver_converged"]:
            continue
        before, after = data[-2:]
        for factor in factors:
            if factor in crossings or not before["peak_utilization"] < factor <= after["peak_utilization"]:
                continue
            weight = (factor-before["peak_utilization"])/(after["peak_utilization"]-before["peak_utilization"])
            lift = before["lift_n"] + weight*(after["lift_n"]-before["lift_n"])
            midpoint = (before["elevon_midpoint_utilization"] +
                        weight*(after["elevon_midpoint_utilization"]-before["elevon_midpoint_utilization"]))
            crossings[factor] = dict(lift_n=lift, alpha_deg=alpha-1+weight,
                                     alpha_bracket=[alpha-1, alpha],
                                     station_low_mm=before["peak_station_mm"],
                                     station_high_mm=after["peak_station_mm"],
                                     elevon_midpoint_utilization=midpoint/factor,
                                     **w7_crossing_assessment(before, after))
        if len(crossings) == len(factors):
            break
    return dict(speed_ms=speed, half_panels=half_panels, samples=data, crossings=crossings)


def weight_crossings(curves, factors):
    limits = {}
    for factor in factors:
        for row0, row1 in zip(curves[:-1], curves[1:], strict=True):
            low = row0["crossings"].get(factor)
            high = row1["crossings"].get(factor)
            weight_n = MASS*9.80665
            if not low or not high or not low["w7_eligible"] or not high["w7_eligible"]:
                continue
            if not low["lift_n"] <= weight_n <= high["lift_n"]:
                continue
            f = (weight_n-low["lift_n"])/(high["lift_n"]-low["lift_n"])
            limits[factor] = dict(speed_ms=row0["speed_ms"]+f*(row1["speed_ms"]-row0["speed_ms"]),
                                  endpoint_speed_bracket_ms=[row0["speed_ms"], row1["speed_ms"]],
                                  endpoint_station_brackets_mm=[
                                      [low["station_low_mm"], low["station_high_mm"]],
                                      [high["station_low_mm"], high["station_high_mm"]],
                                  ],
                                  endpoint_elevon_utilization_bracket=[
                                      low["elevon_midpoint_utilization"], high["elevon_midpoint_utilization"],
                                  ])
            break
    return limits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--half-panels", type=int, nargs="+", default=[32, 64])
    args = parser.parse_args()
    geo = b19_geometry(args.bundle)
    table = PolarTable(geo)
    factors = (0.9, 1.0, 1.1)
    speeds = (7.0, 8.0, 9.0, SPEED, 10.5, 11.5)
    all_rows = []
    for n in args.half_panels:
        curves = [first_crossing(geo, table, speed, n, factors) for speed in speeds]
        summary = weight_crossings(curves, factors)
        all_rows.append(dict(half_panels=n, weight_limits=summary, curves=curves, supported_speed_ms=None,
                             w7_eligible=False))
        print(n, summary, flush=True)
    args.output.write_text(json.dumps(all_rows, indent=2, default=json_ready) + "\n")


if __name__ == "__main__":
    main()
