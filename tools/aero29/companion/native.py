"""Run the shared true-size FX 63-137 lifting-line and AVL baselines."""

import argparse
import json
from pathlib import Path
import subprocess
from time import perf_counter

from ..tunnel.predict import Atmosphere, FOIL_FX, ananda_wing, file_hash, run_avl, run_ll, version, write_csv


ANGLES = tuple(float(angle) for angle in range(-4, 21, 2))
REYNOLDS = (80_000, 100_000)
ATMOSPHERE = Atmosphere.from_pressure_temperature(101325., 293.15)


def run_baselines(avl, output):
    output.mkdir(parents=True, exist_ok=False)
    all_states, timings = [], []
    failures = (OSError, ValueError, RuntimeError, IndexError, KeyError, subprocess.SubprocessError)
    for reynolds in REYNOLDS:
        plane, _, reference, _, _ = ananda_wing(reynolds, full_size=True)
        case = f"Ananda-{reynolds}"
        speed = reynolds * ATMOSPHERE.mu / (ATMOSPHERE.rho * plane.c_ref)
        for solver, configuration, drag_kind in (("LL", "native", "total"), ("AVL", "inviscid", "induced")):
            print(case, solver, flush=True)
            common = dict(case=case, solver=solver, configuration=configuration, reynolds=reynolds,
                          model_branch="independent", CD_prediction_kind=drag_kind, speed_m_s=speed,
                          s_ref_m2=plane.s_ref, c_ref_m=plane.c_ref, b_ref_m=plane.b_ref, x_ref_m=reference[0])
            start = perf_counter()
            rows = []
            if solver == "AVL":
                try:
                    runs = run_avl(None, plane, ATMOSPHERE, speed, ANGLES, 0., reference, avl,
                                   output / (case + "-avl"), chordwise=12, spanwise=96)
                    for result in runs:
                        row = dict(common, alpha_deg=result.summary["alpha_deg"], status="ok",
                                   elapsed_basis="shared process, see batch wall time")
                        row.update({quantity: result.summary[quantity] for quantity in ("CL", "CD", "Cm", "closure_N")})
                        rows.append(row)
                except failures as error:
                    rows.extend(dict(common, alpha_deg=angle, status="failed", reason=str(error)) for angle in ANGLES)
            else:
                for angle in ANGLES:
                    state_start = perf_counter()
                    row = dict(common, alpha_deg=angle, elapsed_basis="per point, native call including analysis setup")
                    try:
                        result = run_ll(plane, ATMOSPHERE, speed, angle, 0., reference, spanwise=32)
                        row.update({quantity: result.summary[quantity] for quantity in ("CL", "CD", "Cm", "closure_N")})
                        row["status"] = "ok"
                    except failures as error:
                        row.update(status="failed", reason=str(error))
                    row["elapsed_s"] = perf_counter() - state_start
                    rows.append(row)
            all_states.extend(rows)
            timings.append(dict(common, elapsed_s=perf_counter() - start, elapsed_basis="whole angle sweep wall",
                                attempted=len(ANGLES), computed=sum(row["status"] == "ok" for row in rows)))
    write_csv(output / "native-fx.csv", all_states)
    write_csv(output / "native-fx-timing.csv", timings)
    details = dict(
        airfoil=str(FOIL_FX), airfoil_sha256=file_hash(FOIL_FX), atmosphere=ATMOSPHERE.provenance(),
        AeroSandbox=version("aerosandbox"), NeuralFoil=version("neuralfoil"), AVL_sha256=file_hash(avl),
        alpha_grid_deg=ANGLES, LL_span_per_half=32, AVL_span_per_half=96, AVL_chordwise=12, AVL_Mach=0.,
        timing="Whole sweep from immediately before first solver call through extraction and row registration.",
        confidence="The native LL adapter supplies no model-confidence screen. Outputs represent its raw configuration.",
    )
    (output / "native-fx-provenance.json").write_text(json.dumps(details, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avl", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run_baselines(args.avl, args.output)


if __name__ == "__main__":
    main()
