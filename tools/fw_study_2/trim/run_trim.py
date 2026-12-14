"""Exercise the frozen trim roster, failure branches, and one paired timing case."""

import argparse
from contextlib import ExitStack
from dataclasses import asdict, replace
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from tools.aero29.baseline.freeze import STUDY, sha256, write_json
from tools.aero29.baseline.solvers import write_strips
from tools.aero29.cruise.pitch import load_study

from .avl import Ledger, NoEvidence, RawAVL
from .characterize import saved_records
from .equilibrium import CHANGES, Trim, new_cases
from .models import MeasuredDrag, Sparse


def context(frozen, surface):
    start = perf_counter()
    manifest, study, _ = load_study(frozen)
    archived = json.loads((frozen / "result.json").read_text())
    bound = json.loads(surface.read_text())
    if (manifest["archive_sha256"] != bound["provenance"]["frozen_archive_sha256"] or
            sha256(frozen / "result.json") != bound["provenance"]["saved_result_sha256"]):
        raise ValueError("Sparse response does not match the B19 inputs and archive")
    return manifest, study, archived, Sparse.restore(bound), perf_counter() - start


def write_powered_case(directory, study, manifest, case, result, detail, raw):
    if result["status"] != "equilibrium" or detail is None:
        return
    data = raw["strip_run"].strips
    main_wing = study.setup.candidate.bare_airplane.wings[0]
    intervals = [(float(main_wing.xsecs[i].xyz_le[1]), float(main_wing.xsecs[i+1].xyz_le[1]))
                 for i, (a, b) in enumerate(zip(study.setup.candidate.fw_geometry.hinge_fractions[:-1],
                                                study.setup.candidate.fw_geometry.hinge_fractions[1:]))
                 if a is not None and b is not None]
    positive_y = detail["y_m"]
    fin = positive_y > float(main_wing.xsecs[-1].xyz_le[1])
    elevon = np.logical_or.reduce([(lo <= positive_y) & (positive_y <= hi) for lo, hi in intervals])
    ids = data["strip_index"][data["y_m"] > 0]
    write_strips(directory / f"{case.name}-strips.csv", dict(detail, strip_index=ids.astype(int),
                 tip_blend_or_fin=fin.astype(int), elevon_hinge_present=elevon.astype(int)))
    write_json(directory / f"{case.name}-installation.json", dict(
        geometry_id="issue-28 b19-frozen uncut", archive_sha256=manifest["archive_sha256"],
        sections_sha256=manifest["geometry"]["sections_sha256"],
        AVL=dict(chordwise=12, nominal_half_spanwise=40, strips=380, sha256=manifest["bindings"]["avl_sha256"]),
        axes="AeroSandbox geometry axes x aft, y right, z up", strip_representation="starboard half, mirror for port",
        fin_tag="tip blend and fin outboard of frozen bare-wing tip",
        case=asdict(case), equilibrium={key: value for key, value in result.items() if key != "iterations"},
        thrust_axes=study.installation.axes, thrust_points_xyz_m=study.installation.points,
        motor_stations=[motor.mount_xyz_m for motor in study.setup.motors] if all(
            hasattr(motor, "mount_xyz_m") for motor in study.setup.motors) else None,
        w9="Open. Original uncut configuration and installed model.",
    ))


def compare(a, b):
    if a["status"] != b["status"]:
        return dict(status="different", decisions=[a["status"], b["status"]])
    if a["status"] != "equilibrium":
        return dict(status="unresolved")
    fields = ("alpha_deg", "pitch_deg", "thrust_n", "gamma_deg", "lift_n", "drag_n", "aero_pitch_nm")
    tolerances = np.r_[CHANGES, .02, .01, .003]
    rows = {}
    for field, tolerance in zip(fields, tolerances, strict=True):
        if a.get(field) is None or b.get(field) is None:
            continue
        delta = a[field] - b[field]
        rows[field] = dict(candidate=a[field], direct=b[field], delta=delta, tolerance=float(tolerance),
                           passed=bool(abs(delta) <= tolerance))
    return dict(status="compared", values=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", required=True, type=Path)
    parser.add_argument("--surface", required=True, type=Path)
    parser.add_argument("--characterization", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    manifest, study, archived, sparse, prep_s = context(args.frozen, args.surface)
    tally = json.loads(args.characterization.read_text())["ledger"]
    ledger = Ledger(**tally)
    drag = MeasuredDrag(study, ledger)
    rows, timings = [], []
    compare_started = perf_counter()

    def save(worker_a, worker_b):
        write_json(args.out / "trim-results.json", dict(
            sparse_preparation_s=sparse.build_s, input_preparation_s=prep_s,
            wall_s=perf_counter() - compare_started, ledger=asdict(ledger),
            cold_means="fresh AVL session, ordinary OS page cache",
            warm_means="same stock process and lattice, fresh solutions, no repeated result reuse",
            saved_W7=archived["cg_screen"]["stall_guard"]["stall_speed_ms"], result_roster=rows,
            timing_roster=timings, profile_attempts=drag.records,
            direct_native=saved_records(worker_a), sparse_guard_native=saved_records(worker_b),
            out_of_scope=["Full roster and verification", "B19 absolute drag", "W9 installation clearance"],
        ))

    cases = new_cases(study, archived)
    nominal = next(case for case in cases if case.name == "cruise-level")
    with ExitStack() as owned:
        direct = owned.enter_context(RawAVL(study, args.out / "direct-native", sparse.reference, ledger))
        check = owned.enter_context(RawAVL(study, args.out / "candidate-native", sparse.reference, ledger))
        for number in range(4):
            elapsed = {}
            for method, worker in ((("direct", direct), ("sparse+guard", check)) if number % 2 == 0 else
                                   (("sparse+guard", check), ("direct", direct))):
                values, detail, raw = Trim(study, sparse, drag, ledger, nominal).run(worker, method)
                elapsed[method] = values
                if number == 0 and method == "direct":
                    write_powered_case(args.out, study, manifest, nominal, values, detail, raw)
                print(f"timing {number} {method}: {values['status']} {values['elapsed_s']:.3f} s", flush=True)
            timings.append(dict(repeat=number, temperature="cold" if number == 0 else "warm",
                                **elapsed, comparison=compare(elapsed["sparse+guard"], elapsed["direct"])))
            save(direct, check)
        rows.append(dict(case=asdict(nominal), reference=timings[0]["direct"], candidate=timings[0]["sparse+guard"],
                         comparison=timings[0]["comparison"]))

        for case in [case for case in cases if case.name != nominal.name]:
            direct_values, detail, raw = Trim(study, sparse, drag, ledger, case).run(direct, "direct")
            approx, _, _ = Trim(study, sparse, drag, ledger, case).run(check, "sparse+guard")
            if case.mode != "off":
                write_powered_case(args.out, study, manifest, case, direct_values, detail, raw)
            rows.append(dict(case=asdict(case), reference=direct_values, candidate=approx,
                             comparison=compare(approx, direct_values)))
            print(f"{case.name}: {direct_values['status']} / {approx['status']}", flush=True)
            save(direct, check)

        cap = replace(nominal, name="capped-thrust", thrust_limit_n=.1)
        capped, _, _ = Trim(study, sparse, drag, ledger, cap).run(check, "sparse+guard")
        fault = replace(nominal, name="failed-refinement")
        failed, _, _ = Trim(study, sparse, drag, ledger, fault).run(check, "sparse+guard", fail_refinement=True)
        rows += [dict(case=asdict(cap), candidate=capped), dict(case=asdict(fault), candidate=failed)]
        air = drag.atmospheres["warm"]
        historical = json.loads((STUDY / "cruise/b19-cruise.json").read_text())
        shared = next(case for case in historical["cases"] if case["case"] == "v12-fixed-power-on")["state"]
        try:
            perpendicular = direct.run("perpendicular-challenge", air, shared["speed_m_s"], shared["alpha_deg"],
                                       shared["elevon_deg"], strips=True)
            comparison, _ = drag.evaluate("warm", 12., perpendicular, convention="perpendicular")
            rows.append(dict(challenge="perpendicular-unsupported", status="unexpected_support", data=comparison))
        except NoEvidence as error:
            rows.append(dict(challenge="perpendicular-unsupported", status="unresolved", reason=str(error)))

        cfd = json.loads((STUDY / "cfd/comparison.json").read_text())["finned_b19_neutral_pitch_secant"]
        endpoint = json.loads((STUDY / "cfd/b19-finned-12ms-avl.json").read_text())["states"][-1]
        archived_avl = endpoint.get("Cm")
        if archived_avl is None:
            state = endpoint.get("coefficients", {})
            archived_avl = state.get("Cm")
        rows.append(dict(challenge="cross-model-pitch", status="unresolved", cfd_comparison=cfd,
                         archived_avl_endpoint=endpoint, force_pair="finned neutral fixed CG 8.39444 degrees",
                         reason="Material pitch difference blocks a cross-model confirmation"))
        save(direct, check)


if __name__ == "__main__":
    main()

