"""Power-off AVL trims over CG for one saved evaluation, inside and outside the battery's travel.

    .venv/bin/python docs/studies/claf-default/cg.py DESIGNS CATALOG AVL REVISION EVALUATION.json OUT.csv CG_MM ...

Solves both CLAF settings at the W2 and W3 speeds, for the low, expected and high mass in cruise and fast flight and
the expected mass at launch, on both days. CG is in mm aft of the root leading edge.
"""
from concurrent.futures import ProcessPoolExecutor
import csv
import json
import os
from pathlib import Path
import sys


def solve(task):
    from planeopt.fw_successor_routine_bindings import STOCK_AVL_SHA256
    from planeopt.mvp_candidate import content_hash
    from planeopt.mvp_evaluate import _mass_setup, _read_bound_inputs, hand_launch_policy
    from planeopt.mvp_flight import GRAVITY
    from planeopt.mvp_fw_avl import FlyingWingAVL, avl_session_scope

    designs, catalog, executable, revision, speeds, claf, mm = task
    assert content_hash(Path(executable).read_bytes()) == STOCK_AVL_SHA256
    bound = _read_bound_inputs(Path(designs) / "flying-wing-1", revision, None, None, Path(catalog), "auto")
    mass_at, _ = _mass_setup(bound.candidate, bound.inputs, bound.catalog, bound.hashes, hand_launch=True)
    days = sorted(hand_launch_policy(bound.intent["flight_cases"])[:2], key=lambda day: -day.temperature_k)
    plane = bound.candidate.airplane
    root = float(bound.candidate.bare_airplane.wings[0].xsecs[0].xyz_le[0])
    forward = mass_at("pack_forward", 0., level="expected").cg_xyz_m
    cg = (root + mm / 1000, *map(float, forward[1:]))
    avl = FlyingWingAVL(bound.candidate, executable, claf=claf)
    rows = []
    with avl_session_scope():
        for day, air in zip(("warm", "cold"), days, strict=True):
            for phase, levels in (("launch", ["expected"]), ("cruise", ["low", "expected", "high"]),
                                  ("fast", ["low", "expected", "high"])):
                for level in levels:
                    speed = speeds[day][phase]
                    mass = mass_at("pack_forward", 0., level=level).mass_kg
                    cl = mass * GRAVITY / (.5 * air.rho * speed**2 * plane.s_ref)
                    result = avl.trim_coefficients(speed, air.asb(), cg, cl=cl, cm=0.)
                    rows.append(dict(claf=claf, cg_mm=mm, day=day, phase=phase, mass=level, speed_m_s=round(speed, 4),
                                     CL=round(cl, 5), alpha_deg=result["alpha"], elevon_deg=result["pitch"],
                                     neutral_point_mm=round(1000 * (result["Xnp"] - root), 3),
                                     static_margin=round((result["Xnp"] - cg[0]) / plane.c_ref, 5)))
    return rows


if __name__ == "__main__":
    designs, catalog, executable, revision, evaluation, out, *stations = sys.argv[1:]
    speeds = {day: value["speeds_ms"] for day, value in json.loads(Path(evaluation).read_text())["flight_evidence"].items()}
    tasks = [(designs, catalog, executable, revision, speeds, claf, float(mm))
             for claf in ("thickness", "1") for mm in stations]
    with ProcessPoolExecutor(int(os.environ.get("CLAF_WORKERS", "8"))) as pool:
        rows = [row for part in pool.map(solve, tasks) for row in part]
    with open(out, "x", newline="") as stream:
        writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
