"""Capture an isolated stock AVL comparison. Run under the M3 direct protocol."""

import argparse
from copy import copy
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter

import numpy as np

from planeopt.fw_successor_avl import FixedAVLState, enrich_avl, run_fixed_avl
from planeopt.fw_successor_direct import DirectEvaluator
from planeopt.fw_successor_native import NativeResult, _loads
from planeopt.fw_successor_profile import SENSITIVITY_WINDOW, PRIMARY_WINDOW


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("phase", choices=("parity", "launch", "cruise", "fast"))
    parser.add_argument("--chords", type=int, default=12)
    parser.add_argument("--speed", type=int, choices=(8, 10), default=8)
    parser.add_argument("--legacy-hinge", action="store_true")
    parser.add_argument("--sensitivity", action="store_true")
    parser.add_argument("--source-revision", help="Commit under local captured edits, for copied worktrees")
    parser.add_argument("--m2-stock", type=Path, help="Extracted M2 reference stock directory")
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True)
    if args.phase == "parity" and args.chords != 12:
        parser.error("Native parity is reserved for the stock reference mesh")
    if args.phase == "parity" and args.m2_stock is None:
        parser.error("Native parity requires --m2-stock with the extracted roll-negative and roll-positive cases")
    artifacts = {}

    def save_artifacts(index, files):
        folder = output / f"native-{index:03d}"
        folder.mkdir()
        for name, data in files.items():
            (folder / name).write_bytes(data)
        artifacts[str(index)] = {name: sha256(data).hexdigest() for name, data in files.items()}

    options = dict(chords=args.chords, legacy_hinge=args.legacy_hinge, artifact_sink=save_artifacts,
                   profile_window=SENSITIVITY_WINDOW if args.sensitivity else PRIMARY_WINDOW)
    records = {}
    started = perf_counter()
    with DirectEvaluator.from_revision(args.inputs / "designs/flying-wing-1", "b19", **options) as evaluator:
        base = evaluator.prepared
        physical = base.geometry["mass"]
        condition = dict(speed_m_s=12, mass_kg=physical["mass_kg"], cg_xyz_m=physical["cg_xyz_m"],
                         atmosphere=base.geometry["condition"], climb_path_limit_deg=15.,
                         climb_target_m_s=1.5, day="warm", placement="pack_forward", mass_case="expected")
        source = Path(__file__).resolve().parents[4]
        files = [Path(__file__), *(source / "src/planeopt").glob("fw_successor_direct*.py"),
                 *(source / "src/planeopt" / name for name in (
                     "fw_successor_native.py", "fw_successor_profile.py", "fw_successor_avl.py",
                 ))]
        manifest = dict(bindings=evaluator.mission_bindings, phase=args.phase, artifacts=artifacts,
                        source_sha256={path.name: sha256(path.read_bytes()).hexdigest() for path in files})
        archive = output / "source"
        archive.mkdir()
        for path in files:
            (archive / path.name).write_bytes(path.read_bytes())
        manifest["revision"] = args.source_revision or subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
        manifest["affinity"] = sorted(os.sched_getaffinity(0))
        manifest["threads"] = {name: os.environ.get(name) for name in (
            "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
        )}

        def save(key, state):
            records[key] = state
            print(key, state.get("status"), state.get("alpha_deg"), state.get("elevator_deg"),
                  state.get("axial_excess_n"),
                  (state.get("profile") or {}).get("coverage", {}).get("supported_strips"),
                  state.get("gap"), state.get("counts"), flush=True)
            manifest.update(elapsed_s=perf_counter() - started, counts=evaluator.counts)
            (output / "results.json").write_text(json.dumps(records, indent=2, allow_nan=False))
            (output / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False))
            return state

        if args.phase == "parity":
            anchor = save("baseline", evaluator.evaluate(condition, 5, -2, with_profile=False))
            fresh = run_fixed_avl(base, FixedAVLState(5., -2., 0.), output)
            save_artifacts(999, fresh.artifacts)
            a = anchor["loads"]["totals"]["coefficients"]
            b = fresh.loads["totals"]["coefficients"]
            assert max(abs(a[name] - b[name]) for name in a) <= .0001
            def compare_derivatives(first, second):
                one, two = (row["stability"]["coefficients"] for row in (first, second))
                assert one.keys() == two.keys()
                assert max(abs(one[name] - two[name]) for name in one) <= .0001

            def compare(first, second, second_avl):
                lhs, rhs = first["loads"], second
                assert [(r["strip_id"], r["surface"]) for r in lhs["strips"]] == [
                    (r["strip_id"], r["surface"]) for r in rhs["strips"]]
                assert len(lhs["strips"]) == 380
                for name in ("force_body_n", "force_wind_n"):
                    assert np.allclose(lhs["totals"][name], rhs["totals"][name], atol=.001, rtol=0.)
                assert abs(lhs["totals"]["trefftz_induced_drag_n"] - rhs["totals"]["trefftz_induced_drag_n"]) <= .00001
                assert np.allclose(first["avl"]["moment"]["body_about_cg_nm"],
                                   second_avl["moment"]["body_about_cg_nm"], atol=.0001, rtol=0.)
                compare_derivatives(first["avl"], second_avl)

            compare(anchor, fresh.loads, enrich_avl(base, fresh))
            shifted = np.asarray(condition["cg_xyz_m"]) + [.018, .007, -.012]
            control = dict(condition, cg_xyz_m=shifted.tolist())
            state = save("shifted", evaluator.evaluate(control, 5, -2, with_profile=False))
            transfer = save("transfer", evaluator.evaluate(
                dict(control, native_reference_xyz_m=condition["cg_xyz_m"]), 5, -2, with_profile=False))
            ref = copy(base.avl)
            ref.xyz_ref = shifted.tolist()
            shifted_base = replace(base, avl=ref, geometry=dict(
                base.geometry, mass=dict(base.geometry["mass"], cg_xyz_m=shifted.tolist())))
            fresh_shifted = run_fixed_avl(shifted_base, FixedAVLState(5., -2., 0.), output)
            save_artifacts(998, fresh_shifted.artifacts)
            independent = enrich_avl(shifted_base, fresh_shifted)
            moment = state["avl"]["moment"]["body_about_cg_nm"]
            assert np.allclose(moment, transfer["avl"]["moment"]["body_about_cg_nm"], atol=.0001, rtol=0.)
            compare(state, fresh_shifted.loads, independent)
            for sign in (-1., 1.):
                tag = "negative" if sign < 0. else "positive"
                fixed = save(f"m2-roll-{tag}", evaluator.evaluate(
                    condition, 5, -2, aileron_deg=sign*4., with_profile=False))
                m2 = args.m2_stock / f"roll-{tag}"
                names = ("commands.txt", "totals.txt", "stability.txt", "body.txt", "strips.txt", "cpoml.dat")
                raw = {path.name: path.read_bytes() for path in m2.glob("airplane.avl*")}
                raw.update({name: (m2 / name).read_bytes() for name in names})
                q = .5 * condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"]**2
                loads = _loads(base, raw, q, physical["mass_kg"] * 9.80665, fixed["loads"]["state"]["target_cl"],
                               fixed_state={"Alpha": 5., "pitch": -2., "roll": sign*4.})
                compare(fixed, loads, enrich_avl(base, NativeResult(loads, raw, {})))
                state = save(f"roll-{sign:+g}", evaluator.evaluate(
                    control, 5, -2, aileron_deg=sign*4., p_rad_s=sign*1.2, with_profile=False))
                with DirectEvaluator(shifted_base, artifact_sink=lambda _, data: save_artifacts(
                    996 if sign > 0. else 997, data),
                ) as fresh_roll:
                    direct = fresh_roll.evaluate(control, 5, -2, aileron_deg=sign*4., p_rad_s=sign*1.2,
                                                 with_profile=False)
                compare(state, direct["loads"], direct["avl"])
            save("trim", evaluator.trim(condition, "off"))
        elif args.phase == "launch":
            condition.update(speed_m_s=args.speed, phase="launch")
            save("static", evaluator.static(condition))
            off = save("off", evaluator.trim(condition, "off"))
            full = save("full", evaluator.trim(condition, "full", initial=off))
            save("steady", evaluator.trim(condition, "steady", initial=full))
            save("level", evaluator.trim(condition, "level", initial=off))
        else:
            if args.phase == "fast":
                mass = evaluator.mass_at("pack_aft")
                condition.update(speed_m_s=16., cg_xyz_m=mass.cg_xyz_m, mass_kg=mass.mass_kg, placement="pack_aft")
            condition["phase"] = args.phase
            off = save("off", evaluator.trim(condition, "off"))
            save("level", evaluator.trim(condition, "level", initial=off))


if __name__ == "__main__":
    main()
