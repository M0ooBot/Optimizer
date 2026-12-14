"""Capture an isolated stock AVL comparison. Run under the M3 direct protocol."""

import argparse
from copy import copy
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from tarfile import LNKTYPE, TarInfo, open as open_tar
from time import perf_counter

import numpy as np

from planeopt.fw_successor_avl import FixedAVLState, enrich_avl, run_fixed_avl, transfer_body_moment
from planeopt.fw_successor_direct import DirectEvaluator
from planeopt.fw_successor_native import NativeResult, _loads, _totals
from planeopt.fw_successor_profile import SENSITIVITY_WINDOW, PRIMARY_WINDOW


M2_CASES = ("trim-repeat", "roll-negative", "roll-positive")
M2_FILES = ("airplane.avl", "commands.txt", "totals.txt", "stability.txt", "body.txt", "strips.txt", "cpoml.dat")
MOMENT_TOLERANCE_NM = .0001


def missing_m2_files(root):
    """Find missing or empty reference inputs before submitting any native cases."""
    return [f"{case}/{name}" for case in M2_CASES for name in M2_FILES
            if not (path := root / case / name).is_file() or not path.stat().st_size]


def printed_moment(state, totals_file):
    totals = _totals(totals_file.read_text())
    ref = state["avl"]["reference"]
    native_xyz = [totals[key] for key in ("Xref", "Yref", "Zref")]
    assert np.allclose(ref["point_geometry_m"], native_xyz, atol=.00005, rtol=0.)
    assert ref["actual_cg_geometry_m"] == ref["point_geometry_m"], "Expected same-reference comparison"
    dims = ref["dimensions"]
    span, chord = dims["span_m"], dims["chord_m"]
    q_area = state["loads"]["state"]["q_pa"] * dims["area_m2"]
    return q_area * np.array([span * totals["Cltot"], chord * totals["Cmtot"], span * totals["Cntot"]])


def replay_moments(output, m2_stock):
    """Verify saved capture hashes and same-reference comparison moments without native calls."""
    manifest = json.loads((output / "manifest.json").read_text())
    states = json.loads((output / "results.json").read_text())
    assert manifest["phase"] == "parity"
    for name, digest in manifest["source_sha256"].items():
        assert sha256((output / "source" / name).read_bytes()).hexdigest() == digest
    for index, artifacts in manifest["artifacts"].items():
        folder = output / f"native-{int(index):03d}"
        for name, digest in artifacts.items():
            assert sha256((folder / name).read_bytes()).hexdigest() == digest, (index, name)

    peers = {
        "baseline": output / "native-999", "shifted": output / "native-998",
        "roll--1": output / "native-997", "roll-+1": output / "native-996",
        "m2-roll-negative": m2_stock / "roll-negative", "m2-roll-positive": m2_stock / "roll-positive",
        "trim": m2_stock / "trim-repeat",
    }
    differences = {}
    for key, folder in peers.items():
        state = states[key]
        assert state["status"] == "supported"
        observed = state["avl"]["moment"]["body_about_cg_nm"]
        own_totals = output / f"native-{state['state_id']:03d}" / "totals.txt"
        assert np.allclose(observed, printed_moment(state, own_totals), atol=1e-12, rtol=0.), key
        difference = np.asarray(observed) - printed_moment(state, folder / "totals.txt")
        assert max(abs(difference)) <= MOMENT_TOLERANCE_NM, (key, difference)
        differences[key] = difference.tolist()
    print(json.dumps(dict(native_calls=0, published_moment_residuals_nm=differences), indent=2))


def pack_replay(output, archive):
    """Save verified parity files with relative names and deduplicated contents."""
    if archive.resolve().is_relative_to(output.resolve()):
        raise ValueError("Release archive must be outside the capture directory")
    manifest = json.loads((output / "manifest.json").read_text())
    executable = manifest["bindings"]["solver"]["executable"]
    portable_label = "<stock-avl-3.52>"
    redactions, canonical = {}, {}
    names = ["manifest.json", "results.json", *(f"source/{name}" for name in manifest["source_sha256"])]
    names.extend(f"native-{int(index):03d}/{name}" for index, files in manifest["artifacts"].items() for name in files)
    with open_tar(archive, mode="x:gz") as bundle:
        for name in sorted(names):
            path = output / name
            if not path.resolve().is_relative_to(output.resolve()):
                raise ValueError(f"Unexpected path in capture: {name}")
            if path.is_symlink():
                raise ValueError(f"Unexpected symlink in capture: {name}")
            raw = path.read_bytes()
            original = sha256(raw).hexdigest()
            if name in ("manifest.json", "results.json"):
                raw = raw.replace(executable.encode(), portable_label.encode())
            if executable.encode() in raw:
                raise ValueError(f"Executable path unexpectedly present in {name}")
            digest = sha256(raw).hexdigest()
            if digest != original:
                redactions[name] = dict(original_sha256=original, distributed_sha256=digest)
            item = TarInfo(name)
            if digest in canonical:
                item.type, item.linkname = LNKTYPE, canonical[digest]
                bundle.addfile(item)
            else:
                canonical[digest] = name
                item.size = len(raw)
                bundle.addfile(item, BytesIO(raw))
        data = json.dumps(redactions, sort_keys=True, indent=2).encode()
        item = TarInfo("path-redactions.json")
        item.size = len(data)
        bundle.addfile(item, BytesIO(data))
    print(f"{sha256(archive.read_bytes()).hexdigest()}  {archive.name}")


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
    parser.add_argument("--unsafe-reuse-diagnostic", action="store_true",
                        help="Reproduce the stopped CPOML reuse experiment in parity mode")
    parser.add_argument("--replay-only", action="store_true",
                        help="Check an extracted parity capture's raw files and same-reference moments")
    parser.add_argument("--pack-replay", type=Path,
                        help="After successful offline replay, write a new portable tar.gz beside the capture")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Direct capture and replay require Python assertions. Remove -O and unset PYTHONOPTIMIZE.")
    output = args.output
    if args.phase == "parity" and args.chords != 12:
        parser.error("Native parity is reserved for the stock reference mesh")
    if args.phase == "parity" and args.m2_stock is None:
        parser.error("Native parity requires --m2-stock with the extracted trim-repeat and both signed roll cases")
    if args.phase == "parity" and (missing := missing_m2_files(args.m2_stock)):
        parser.error(f"Missing or empty M2 inputs: {', '.join(missing)}")
    if args.unsafe_reuse_diagnostic and args.phase != "parity":
        parser.error("Unsafe native reuse is confined to parity diagnostics")
    if args.pack_replay and not args.replay_only:
        parser.error("--pack-replay requires --replay-only")
    if args.replay_only:
        if args.phase != "parity":
            parser.error("Offline moment replay expects a parity capture")
        replay_moments(output, args.m2_stock)
        if args.pack_replay:
            pack_replay(output, args.pack_replay)
        return
    output.mkdir(parents=True)
    artifacts = {}

    def save_artifacts(index, files):
        folder = output / f"native-{index:03d}"
        folder.mkdir()
        for name, data in files.items():
            (folder / name).write_bytes(data)
        artifacts[str(index)] = {name: sha256(data).hexdigest() for name, data in files.items()}

    options = dict(chords=args.chords, legacy_hinge=args.legacy_hinge, artifact_sink=save_artifacts,
                   profile_window=SENSITIVITY_WINDOW if args.sensitivity else PRIMARY_WINDOW,
                   fresh=not args.unsafe_reuse_diagnostic)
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

            def integrated_at_cg(avl):
                return transfer_body_moment(
                    avl["moment"]["strip_sum_body_about_reference_nm"],
                    avl["force"]["closure"]["strip_force_body_n"],
                    avl["reference"]["point_geometry_m"], avl["reference"]["actual_cg_geometry_m"],
                )

            def compare(first, second, second_avl):
                lhs, rhs = first["loads"], second
                assert [(r["strip_id"], r["surface"]) for r in lhs["strips"]] == [
                    (r["strip_id"], r["surface"]) for r in rhs["strips"]]
                assert len(lhs["strips"]) == 380
                for name in ("force_body_n", "force_wind_n"):
                    assert np.allclose(lhs["totals"][name], rhs["totals"][name], atol=.001, rtol=0.)
                assert abs(lhs["totals"]["trefftz_induced_drag_n"] - rhs["totals"]["trefftz_induced_drag_n"]) <= .00001
                assert np.allclose(integrated_at_cg(first["avl"]), integrated_at_cg(second_avl),
                                   atol=MOMENT_TOLERANCE_NM, rtol=0.)
                assert np.allclose(first["avl"]["moment"]["body_about_cg_nm"],
                                   second_avl["moment"]["body_about_cg_nm"],
                                   atol=MOMENT_TOLERANCE_NM, rtol=0.)
                compare_derivatives(first["avl"], second_avl)

            def compare_m2(fixed, m2, native_state):
                names = ("commands.txt", "totals.txt", "stability.txt", "body.txt", "strips.txt", "cpoml.dat")
                raw = {path.name: path.read_bytes() for path in m2.glob("airplane.avl*")}
                raw.update({name: (m2 / name).read_bytes() for name in names})
                q = .5 * condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"]**2
                loads = _loads(base, raw, q, physical["mass_kg"] * 9.80665, fixed["loads"]["state"]["target_cl"],
                               fixed_state=native_state)
                compare(fixed, loads, enrich_avl(base, NativeResult(loads, raw, {})))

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
            assert np.allclose(integrated_at_cg(state["avl"]), integrated_at_cg(transfer["avl"]),
                               atol=.0001, rtol=0.)
            compare(state, fresh_shifted.loads, independent)
            for sign in (-1., 1.):
                tag = "negative" if sign < 0. else "positive"
                fixed = save(f"m2-roll-{tag}", evaluator.evaluate(
                    condition, 5, -2, aileron_deg=sign*4., with_profile=False))
                compare_m2(fixed, args.m2_stock / f"roll-{tag}", {"Alpha": 5., "pitch": -2., "roll": sign*4.})
                state = save(f"roll-{sign:+g}", evaluator.evaluate(
                    control, 5, -2, aileron_deg=sign*4., p_rad_s=sign*1.2, with_profile=False))
                with DirectEvaluator(shifted_base, artifact_sink=lambda _, data: save_artifacts(
                    996 if sign > 0. else 997, data),
                ) as fresh_roll:
                    direct = fresh_roll.evaluate(control, 5, -2, aileron_deg=sign*4., p_rad_s=sign*1.2,
                                                 with_profile=False)
                compare(state, direct["loads"], direct["avl"])
            trim = save("trim", evaluator.trim(condition, "off"))
            compare_m2(trim, args.m2_stock / "trim-repeat", None)
            assert abs(trim["alpha_deg"] - 5.89444) <= .0001
            assert abs(trim["elevator_deg"] - 4.86756) <= .0001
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
