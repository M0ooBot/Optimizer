"""Compare B19's archived grid with independent rebased solves and bounded test intervals."""

import argparse
from dataclasses import asdict
from math import isfinite, pi
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.optimize import brentq

from planeopt.mvp_flight import GRAVITY, _forward_up
from planeopt.mvp_fw_checks import pitch_trim_check, static_margin_check
from planeopt.mvp_fw_study import installed_cg_at
from tools.aero29.baseline.freeze import write_json

from .avl import Ledger, NoEvidence, RawAVL, aero_geometry, transfer
from .characterize import saved_records
from .equilibrium import Case, Trim
from .intervals import challenges
from .models import MeasuredDrag
from .run_trim import context


UNCERTAINTY = {"static_margin_window": .002, "pitch_trim_throw": .10}


def assess(study, sample):
    checks = dict(
        static_margin_window=static_margin_check(sample, study.thresholds("static_margin_window"),
                                                avl_authoritative=True),
        pitch_trim_throw=pitch_trim_check(sample, study.thresholds("pitch_trim_throw"), study.travel,
                                          avl_authoritative=True),
    )
    allowed = {}
    for name, check in checks.items():
        if "worst_margin" not in check:
            allowed[name] = dict(status="unresolved")
            continue
        worst = check["worst_margin"] - UNCERTAINTY[name]
        best = check["best_margin"] + UNCERTAINTY[name]
        status = "excluded" if best < 0 else "feasible" if worst >= 0 else "marginal"
        allowed[name] = dict(status=status, worst_margin=worst, best_margin=best)
    names = ("static_margin_window", "pitch_trim_throw")
    weights = dict(static_margin_window=.03, pitch_trim_throw=2.)
    lower, upper, expected = ({k: rows[k][value] / weights[k] for k in names if value in rows[k]} for rows, value in (
        (allowed, "worst_margin"), (allowed, "best_margin"), (checks, "expected_margin"),
    ))
    governing = {key: min(values, key=values.get) if values else None for key, values in (
        ("robust", lower), ("favorable", upper), ("nominal", expected),
    )}
    return dict(checks=checks, with_additional_error=allowed, governing=governing, normalized={
        name: min(data.values()) if len(data) == len(names) else None for name, data in (
            ("robust", lower), ("nominal", expected), ("favorable", upper),
        )
    })


def estimate_stability(trim, point):
    # Native AVL Cma is per radian, while the sparse polynomial uses degrees.
    a, pitch, thrust, _ = trim.unpack(point)
    delta = .001
    shifted = []
    for alpha in (a - delta, a + delta):
        c = trim.sparse.coeff(alpha, pitch)
        force, moment = aero_geometry(c, trim.qs, trim.chord, trim.span)
        shifted.append((c["CLtot"], transfer(force, moment, trim.sparse.reference, trim.case.cg)[1] /
                        (trim.qs * trim.chord)))
    cla, cma = (np.asarray(shifted[1]) - shifted[0]) / (2 * delta * pi / 180)
    force = trim.study.installation.loads(thrust, trim.case.cg)[0].sum(axis=0)
    augmented = cla + _forward_up(force, a + 90)[1] / trim.qs
    return dict(static_margin=-cma / augmented if augmented > 0 else None, deflection_deg=pitch,
                CLa=cla, Cma=cma)


def track_case(track, label, x, *, stressed=False, mode="off"):
    kg, position = installed_cg_at(x, track)
    if stressed:
        weight = (x - track[0].cg_xyz_m[0]) / (track[-1].cg_xyz_m[0] - track[0].cg_xyz_m[0])
        perturbation = .005 * (1 - 2 * weight)
        position = (position[0], position[1] + perturbation, position[2] - perturbation)
    return Case(label, "warm", 12., kg, position, mode)


def row_estimate(study, sparse, drag, ledger, case, *, drag_shift=0.):
    solver = Trim(study, sparse, drag, ledger, case, drag_shift_cd=drag_shift)
    try:
        point, info = solver.predict()
    except (NoEvidence, np.linalg.LinAlgError) as error:
        return dict(status="unresolved", reason=str(error), case=asdict(case))
    state = estimate_stability(solver, point)
    return dict(status="provisional", case=asdict(case), equilibrium=info, **state, **assess(study, state))


def direct_station(study, avl, case, ledger):
    air = study.atmospheres()[case.day]
    q_s = .5 * air.rho * case.speed**2 * study.avl.airplane.s_ref
    ledger.charge("attempts")
    try:
        raw = avl.run(case.name, air, case.speed, 6., 4., cg=case.cg, stability=True,
                      trim_cl=case.kg * GRAVITY / q_s)
    except NoEvidence as error:
        return dict(status="unresolved", reason=str(error))
    cla, cma = (raw["derivatives"][field] for field in ("CLa", "Cma"))
    if not (isfinite(cla) and isfinite(cma) and cla > 1e-6):
        return dict(status="unresolved", reason="No positive finite held-trim lift slope", native_action=raw["id"])
    state = dict(static_margin=-cma / cla, deflection_deg=raw["total"]["pitch"], alpha_deg=raw["total"]["Alpha"])
    return dict(status="direct", case=asdict(case), native_action=raw["id"], **state,
                derivatives=raw["derivatives"], **assess(study, state))


def restored_grid(study, sparse, drag, ledger, archived, installed):
    count = dict(compared=0, false_exclusions=0, false_inclusions=0, changed_check_status=0, unresolved=0,
                 missed_governing=0, changed_with_unresolved_reference=0)
    rows = []
    our_grid = installed.grid()
    archive = archived["cg_screen"]
    if len(our_grid) != len(archive["grid"]):
        raise ValueError("Recomputed B19 grid differs in count")
    for x, old in zip(our_grid, archive["grid"], strict=True):
        case = track_case(installed.tracks["expected"], f"archive-grid-{old['grid_index']}", x)
        if not np.allclose(case.cg, old["cg_xyz_m"], atol=1e-12, rtol=0.):
            raise ValueError("Installed B19 grid does not match the archived stations")
        values = row_estimate(study, sparse, drag, ledger, case)
        row = dict(old_grid_index=old["grid_index"], station_mm=old["station_mm"], candidate=values,
                   reference_status=old["raw_outcome"], reference_checks=old["raw_checks"])
        rows.append(row)
        if values["status"] != "provisional" or not old["sample"]:
            count["unresolved"] += 1
            continue
        for field, original in old["raw_checks"].items():
            count["compared"] += 1
            current = values["checks"][field]
            count["false_exclusions"] += int(current["status"] == "fail" and original["status"] == "pass")
            count["false_inclusions"] += int(current["status"] == "pass" and original["status"] == "fail")
            count["changed_with_unresolved_reference"] += int(
                original["status"] == "open" and current["status"] != "open")
            count["changed_check_status"] += int(current["status"] != original["status"])
            if current["status"] != original["status"]:
                row.setdefault("changed", []).append(field)
        row["deltas"] = dict(static_margin=values["static_margin"] - old["sample"]["static_margin"],
                             deflection_deg=values["deflection_deg"] - old["sample"]["deflection_deg"])
        scales = {"static_margin_window": .03, "pitch_trim_throw": 2.}
        governing = min(old["raw_checks"], key=lambda k: old["raw_checks"][k]["worst_margin"] / scales[k])
        count["missed_governing"] += int(governing != values["governing"]["robust"])
        row["governing_scaled_archived"] = governing
    return rows, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", required=True, type=Path)
    parser.add_argument("--surface", required=True, type=Path)
    parser.add_argument("--trim-results", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    write_json(args.out / "interval-challenges.json", [
        dict(row, intervals=[asdict(interval) for interval in row["intervals"]]) for row in challenges()
    ])
    _, study, archived, sparse, input_s = context(args.frozen, args.surface)
    from json import loads
    ledger = Ledger(**loads(args.trim_results.read_text())["ledger"])
    drag = MeasuredDrag(study, ledger)
    installed = study.installed_cg()
    grid, counts = restored_grid(study, sparse, drag, ledger, archived, installed)
    stations = []
    transfer_tests = []
    wall = perf_counter()
    split = 0
    scan = []
    candidates = {}

    def reduced(x, kind):
        nonlocal split
        split += 1
        if split > 16 or ledger.attempts >= 480:
            raise NoEvidence("CG subdivision or total attempt allowance exhausted")
        case = track_case(installed.tracks["expected"], "root-probe", x)
        margin = row_estimate(study, sparse, drag, ledger, case).get("normalized", {}).get(kind)
        if margin is None or not isfinite(margin):
            raise NoEvidence("A boundary probe is inside an unresolved CG interval")
        return margin

    ends = [grid[i]["candidate"].get("normalized", {}) for i in (0, -1)]
    first, last = grid[0]["station_mm"] / 1000, grid[-1]["station_mm"] / 1000
    for kind in ("robust", "nominal", "favorable"):
        left, right = [end.get(kind) for end in ends]
        if left is not None and right is not None and left * right < 0:
            try:
                x = brentq(lambda station: reduced(station, kind), first, last, xtol=.00005, maxiter=8)
                candidates[kind] = x
                scan.append(dict(kind=kind, predicted_boundary_x_m=x))
            except (NoEvidence, KeyError, RuntimeError, ValueError) as error:
                scan.append(dict(kind=kind, boundary_unresolved=str(error)))
        else:
            scan.append(dict(kind=kind, endpoint_margins=[left, right], predicted_boundary_x_m=None))
    ranked = [row for row in grid if row["candidate"].get("normalized", {}).get("nominal") is not None]
    best = max(ranked, key=lambda row: row["candidate"]["normalized"]["nominal"], default=None)
    proposed_x = best["station_mm"] / 1000 if best else None
    scheduled = []
    for level, track in installed.tracks.items():
        lo, hi = track[0].cg_xyz_m[0], track[-1].cg_xyz_m[0]
        scheduled.extend((level, title, track_case(track, f"{level}-{title}", x, stressed=True))
                         for title, x in (("forward", lo), ("interior", (hi + lo) / 2), ("aft", hi)))
    exact_roster = [(f"nominal-{kind}-{sign}", x + delta)
                    for kind, x in candidates.items() for sign, delta in (("lower", -.00005), ("upper", .00005))
                    if first <= x + delta <= last]
    if len(exact_roster) <= 2 and proposed_x is not None:
        exact_roster.append(("nominal-best-grid", proposed_x))
    if len(exact_roster) <= 2 and proposed_x is not None:
        exact_roster.append(("nominal-neighbor", min(last, proposed_x + .00005)))
    if len(exact_roster) <= 2:
        exact_roster.append(("nominal-original-interior", (first + last) / 2))
    scheduled.extend(("expected", name, track_case(installed.tracks["expected"], name, x))
                     for name, x in exact_roster[:3])

    def publish(avl):
        write_json(args.out / "cg-results.json", dict(
            input_preparation_s=input_s, wall_s=perf_counter()-wall, ledger=asdict(ledger), splits=split,
            archived_grid=grid, grid_audit=counts, domain=installed.domain, case_names=installed.cases,
            native=saved_records(avl), profile_attempts=drag.records, direct_stations=stations,
            fixed_state_transfer=transfer_tests, interval_scan=scan, provisional_ranked_x_m=proposed_x,
            certified_intervals=[], continuous_installed_domain_status="unresolved",
            reason="No certified bound for the B19 model between checks and across all required conditions",
            archived_screen_status=archived["cg_screen"]["status"],
            live_full_verification="Unfilled. Screen findings remain conditional to their recorded scope.",
        ))

    with RawAVL(study, args.out / "stock-rebased", sparse.reference, ledger) as avl:
        air = drag.atmospheres["warm"]
        first_state = avl.run("fixed-reference", air, 12., 6., 4.)
        sample_cg = scheduled[1][2].cg
        second_state = avl.run("fixed-rebased", air, 12., 6., 4., cg=sample_cg)
        plane = study.avl.airplane
        q_s = .5 * air.rho * 12**2 * plane.s_ref
        old_force, old_moment = aero_geometry(first_state["total"], q_s, plane.c_ref, plane.b_ref)
        true_force, true_moment = aero_geometry(second_state["total"], q_s, plane.c_ref, plane.b_ref)
        predicted = transfer(old_force, old_moment, sparse.reference, sample_cg)
        transfer_tests.append(dict(fixed_alpha_deg=6., fixed_pitch_deg=4., ref_xyz_m=sparse.reference,
                                   new_cg_xyz_m=sample_cg, direct_nm=true_moment.tolist(),
                                   model_nm=predicted.tolist(), delta_nm=(predicted-true_moment).tolist(),
                                   delta_force_n=(old_force-true_force).tolist(),
                                   within_frozen_coeff_and_force_floors=bool(np.max(abs(predicted-true_moment)) < .003)))
        publish(avl)
        for level, label, case in scheduled:
            approx = row_estimate(study, sparse, drag, ledger, case)
            direct = direct_station(study, avl, case, ledger)
            row = dict(label=label, level=level, cg_xyz_m=case.cg, power_off=dict(candidate=approx, reference=direct))
            stations.append(row)
            if not label.startswith("nominal-"):
                powered = track_case(installed.tracks[level], f"{level}-{label}-powered", case.cg[0],
                                     stressed=True, mode="level")
                solver = Trim(study, sparse, drag, ledger, powered)
                base, _, _ = solver.run(avl, "sparse+guard")
                evidence = dict(guard=base, drag_sensitivity=[
                    row_estimate(study, sparse, drag, ledger, powered, drag_shift=shift) for shift in (-.005, .005)
                ])
                if base["status"] == "equilibrium":
                    sample = dict(static_margin=base["static_margin"], deflection_deg=base["pitch_deg"])
                    evidence["requirements"] = assess(study, sample)
                row["powered"] = evidence
            publish(avl)
            print(f"{case.name}: {direct['status']}", flush=True)


if __name__ == "__main__":
    main()
