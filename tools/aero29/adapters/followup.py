"""Repeat B19 control signs and compare the new solvers to the Ananda AR4 measurements."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import time

# Import this first so the existing study runner enforces one compute thread.
from run_python import table_utilization

import numpy as np

from common import B19_KEY, NU, RHO, SPEED, Geometry, b19_geometry, json_ready
from flow5_probe import XFOIL_REYNOLDS, prepare, run
from mach_probe import MachProbe
from polars import PolarTable
from reduce_flow5 import native_probes
from review_metrics import with_model_assessment
from vsm_probe import VsmProbe

BRANCHES = ("up", "down")
ALPHA = 4.0


def write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8") as output:
        fields = list(dict.fromkeys(key for row in rows for key in row))
        writer = csv.DictWriter(output, fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def same_seed(bundle, output):
    geo = b19_geometry(bundle)
    rows = []
    for command in (0.0, 1.0):
        table = PolarTable(geo, command=command)
        probe = VsmProbe(geo, table, 32, (0.,)*3)
        for alpha in (0., 2., 4.):
            initialization = "zero_gamma" if probe.gamma is None else "previous_gamma"
            result, strips = probe.solve(alpha, SPEED)
            result.update(table_utilization(geo, table, strips))
            with_model_assessment(result)
            rows.append(dict(result, geometry=B19_KEY, deflection_deg=command, alpha_deg=alpha,
                             initialization=initialization, half_panels=32, speed_ms=SPEED))
    write_rows(output/"vsm-same-seed.csv", rows)
    return rows


def measured_geometry(path):
    """Appendix A section and the CHK-STD-1 dimensions from thesis Table 5.1."""
    raw = path.read_bytes()
    coordinates = np.loadtxt(path, delimiter=",", skiprows=1)
    chord = 3.5 * 0.0254
    span = 14.0 * 0.0254
    le = np.array([[0., 0., 0.], [0., span/2, 0.]])
    return Geometry("ananda-fx63137", le, le+[chord, 0., 0.], np.full(2, chord), np.zeros(2),
                    np.stack([coordinates, coordinates]), chord*span, chord, span,
                    hashlib.sha256(raw).hexdigest(), raw_qc=le+[chord/4, 0., 0.])


def references(inputs):
    nominal = {"0433aj": 80000, "0434aj": 100000}
    rows = {}
    with (inputs/"tunnel/ananda-4deg-numeric-crosscheck.csv").open(newline="", encoding="utf-8") as file:
        for point in csv.DictReader(file):
            if point["run"] not in nominal or float(point["alpha_deg"]) != ALPHA:
                continue
            row = rows.setdefault((nominal[point["run"]], point["branch"]),
                                  dict(source=f"thesis run {point['run']}",
                                       reynolds=float(point["Re_MAC"])))
            row[point["quantity"].lower()] = float(point["thesis"])
    return rows


def measured(geo, out, executable):
    modes, rows, strips, coverage = ("thin-inviscid", "thick-xfoil"), [], [], []
    table = PolarTable(geo)
    reference = (geo.mac/4, 0., 0.)
    for re in (100000, 80000):
        speed = re*NU/geo.mac
        for name, variant in [("vsm", "rib"), ("machupx", "nonlinear"), ("machupx", "linear")]:
            elapsed = time.perf_counter()
            probe = (VsmProbe(geo, table, 32, reference) if name == "vsm"
                     else MachProbe(geo, table, 32, reference, variant))
            packet = dict(id=f"{name}-{variant}-re{re}", solver=name, configuration=variant, reynolds=re,
                          speed_ms=speed, half_panels=32, alpha_deg=ALPHA)
            try:
                if name == "vsm":
                    for alpha in (0., 2., ALPHA):
                        result, data = probe.solve(alpha, speed)
                else:
                    result, data, log = probe.solve(ALPHA, speed)
                    (out/f"{packet['id']}.txt").write_text(log, encoding="utf-8")
                result.update(table_utilization(geo, table, data))
                packet.update(result)
                packet["elapsed_s"] = time.perf_counter()-elapsed
                strips.extend(dict(id=packet["id"], y=float(y), edge_lo=float(lo), edge_hi=float(hi),
                                   lift_n=float(lift), re=float(local_re), alpha_deg=float(alpha))
                              for y, lo, hi, lift, local_re, alpha in zip(
                                  data["y"], data["edge_lo"], data["edge_hi"], data["lift_n"],
                                  data["re"], data["alpha_section_deg"], strict=True))
            except Exception as error:
                packet.update(status="error", reason=f"{type(error).__name__}: {error}")
            rows.append(with_model_assessment(packet))
        for mode in modes:
            directory = out/f"flow5-ananda-re{re}-{mode}-n28-c8"
            xfoil = mode.endswith("xfoil")
            # The original grid starts at 85k. Extend its domain below Re 80k
            # while retaining the original knots, transition setup and solve settings.
            script = prepare(geo, directory, 28, 8, [mode], xfoil, speed, reference,
                             [ALPHA, ALPHA, 1.], xfoil_reynolds=(65000, *XFOIL_REYNOLDS))
            rc = run(executable, script)
            native_cases, native_strips, native_coverage = native_probes(directory)
            for entry in native_cases:
                entry.update(reynolds=re, process_exit=rc, chord_panels=8)
            rows.extend(native_cases)
            strips.extend(native_strips)
            coverage.append(native_coverage)
    for row in rows:
        row.update(source_profile_sha256=geo.source_sha, span_m=geo.span, chord_m=geo.mac,
                   area_m2=geo.area, quarter_chord_m=reference[0], kinematic_viscosity_m2_s=NU,
                   density_kg_m3=RHO, comparison="retrospective")
    write_rows(out/"ananda-solves.csv", rows)
    write_rows(out/"ananda-strips.csv", strips)
    (out/"ananda-coverage.json").write_text(json.dumps(coverage, indent=2, default=json_ready)+"\n")
    return rows


def score(rows, measured_rows, out):
    combined = []
    for row in rows:
        drag_kind = row.get("CD_prediction_kind")
        if not drag_kind:
            # Legacy saved cases predate the coverage label. Use the recorded strip count.
            config = row["configuration"]
            if config.endswith("-inviscid"):
                drag_kind = "inviscid"
            elif config.endswith("-xfoil"):
                strips = row.get("positive_profile_strips")
                half_panels = row.get("half_panels")
                drag_kind = ("total" if strips and half_panels and int(strips) == 2*int(half_panels)
                             else "partial_xfoil")
            else:
                drag_kind = "total"
        for branch in BRANCHES:
            measured = measured_rows[(int(row["reynolds"]), branch)]
            item = dict(row, branch=branch, tunnel_source=measured["source"],
                        tunnel_reynolds=measured["reynolds"],
                        drag_prediction_kind=drag_kind)
            for key in ("cl", "cd", "cm"):
                item[f"tunnel_{key}"] = measured[key]
                prediction = row.get(key)
                applicable = prediction not in (None, "") and (key != "cd" or drag_kind == "total")
                item[f"pred_minus_tunnel_{key}"] = float(prediction)-measured[key] if applicable else None
            combined.append(item)
    write_rows(out/"ananda-comparison.csv", combined)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--study-inputs", type=Path)
    parser.add_argument("--flow5", type=Path)
    parser.add_argument("--ananda-solves", type=Path, help="re-score these saved solves without running solvers")
    args = parser.parse_args()
    if args.ananda_solves and args.flow5:
        parser.error("choose fresh or saved Ananda results")
    if bool(args.study_inputs) != bool(args.flow5 or args.ananda_solves) or not (args.bundle or args.study_inputs):
        parser.error("use --bundle for the seed check or --study-inputs with an Ananda solve source")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.bundle:
        same_seed(args.bundle, args.output)
    if args.flow5:
        geo = measured_geometry(args.study_inputs/"cfd/fx63137-ananda-coordinates.csv")
        rows = measured(geo, args.output.resolve(), args.flow5.resolve())
        score(rows, references(args.study_inputs), args.output)
    if args.ananda_solves:
        with args.ananda_solves.open(newline="", encoding="utf-8") as file:
            score(list(csv.DictReader(file)), references(args.study_inputs), args.output)


if __name__ == "__main__":
    main()
