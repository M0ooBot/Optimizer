"""Run frozen B19 sample matrix and direct held-out conditions."""

import argparse
from dataclasses import asdict
from importlib.metadata import version
import json
from pathlib import Path
import os
import platform
from time import perf_counter

from tools.aero29.baseline.freeze import STUDY, sha256, unpack, write_json
from tools.aero29.cruise.pitch import load_study

from .avl import Ledger, NoEvidence, RawAVL
from .models import FLOORS, HELD, MeasuredDrag, Sparse, error_summary


def saved_records(avl):
    return [{key: value if key != "strip_run" else value.summary for key, value in row.items()} for row in avl.records]


def provenance(frozen, manifest, study, ref):
    return dict(frozen_archive_sha256=manifest["archive_sha256"], sections_sha256=manifest["geometry"]["sections_sha256"],
                saved_result_sha256=sha256(frozen / "result.json"), avl_sha256=sha256(Path(study.avl.executable)),
                avl=str(study.avl.executable), path_axis="AeroSandbox geometry axes x aft, y right, z up",
                center_of_moment_xyz_m=ref, area_m2=float(study.avl.airplane.s_ref),
                mac_m=float(study.avl.airplane.c_ref), span_m=float(study.avl.airplane.b_ref),
                atmospheres={day: dict(density_kg_m3=air.rho, viscosity_pa_s=air.mu,
                                       temperature_k=air.temperature_k, pressure_pa=air.pressure_pa)
                             for day, air in study.atmospheres().items()},
                thrust_axes=study.installation.axes, thrust_points_m=study.installation.points,
                software={name: version(name) for name in ("aerosandbox", "neuralfoil", "numpy", "scipy", "psutil",
                                                          "threadpoolctl", "openpyxl")},
                python=platform.python_version(), affinity=sorted(os.sched_getaffinity(0)), kernel=platform.release())


def characterize(frozen, root):
    wall = perf_counter()
    manifest, study, _ = load_study(frozen)
    ref = manifest["cruise_reference"]["forward_grid_power_off"]["cg_xyz_m"]
    preparation_elapsed = perf_counter() - wall
    ledger = Ledger()
    drag = MeasuredDrag(study, ledger)
    with RawAVL(study, root / "sparse-native", ref, ledger) as surface:
        sparse = Sparse(surface, drag)
        write_json(root / "sparse-surface.json", dict(fits=sparse.fit_summary, build_s=sparse.build_s,
                  load_weights=sparse.load_weights.tolist(), differential=sparse.differential.tolist(),
                  provenance=provenance(frozen, manifest, study, ref)))
    print(f"Surface complete after {perf_counter()-wall:.2f} s", flush=True)

    held = []
    with RawAVL(study, root / "withheld-native", ref, ledger) as reference:
        for idx, (day, speed, alpha, pitch, roll) in enumerate(HELD):
            case = dict(day=day, speed=speed, alpha=alpha, pitch=pitch, roll=roll)
            held.append(case)
            try:
                state = reference.run(f"withheld-{idx}", drag.atmospheres[day], speed, alpha, pitch, roll,
                                      strips=True, stability=True)
                predicted = sparse.coeff(alpha, pitch, roll)
                case.update(native_action=state["id"], comparison=error_summary(predicted, state["total"], FLOORS),
                            derivatives=state["derivatives"], strip_closure=state["strip_run"].summary["closure_N"])
                if roll:
                    case["drag_gap"] = "Asymmetric command outside symmetric profile budget"
                    continue
                match, _ = drag.evaluate(day, speed, state)
                cd = sparse.predict_drag(day, speed, predicted["CLtot"], pitch)
                case["drag_comparison"] = error_summary({"CD": cd}, {"CD": match["CD"]}, {"CD": .0002})["CD"]
            except NoEvidence as error:
                case["unresolved"] = str(error)
    print(f"Withheld matrix complete after {perf_counter()-wall:.2f} s", flush=True)
    write_json(root / "characterization.json", dict(
        preparation_elapsed_s=preparation_elapsed, wall_s=perf_counter() - wall, ledger=asdict(ledger),
        sparse_native=saved_records(surface), reference_native=saved_records(reference),
        profile_attempts=drag.records, withheld=held, evidence=str(STUDY.relative_to(STUDY.parents[2])),
    ))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    out = args.out.resolve()
    unpack(out / "frozen")
    characterize(out / "frozen", out)


if __name__ == "__main__":
    main()

