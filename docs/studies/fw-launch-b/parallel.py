"""Run independent launch states and local signed control checks in separate AVL sessions."""
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

from planeopt import aero
from planeopt.mvp_controls import ControlSolveError
from planeopt.mvp_fw_avl import avl_session_scope
from planeopt.mvp_fw_checks import roll_settings, roll_setting
from replay import RawAVL, Ledger, load_study, write_json, saved_records, check, sha256


def one(args):
    base, v, label, angle, t = args
    with patch.object(aero, "_lifting_line_model", side_effect=AssertionError("Lifting line retired")):
        _, study, model = load_study(base / "frozen")
        mass = study.installed_cg().tracks["expected"][0]
        dest = base / f"{v}-{label}"
        with RawAVL(study, dest / "avl", mass.cg_xyz_m, Ledger()) as worker:
            case = check(study, model, worker, mass, v, label, angle, t, dest)
        print(v, label, case["status"], case.get("reason"), flush=True)
        write_json(dest / "case.json", dict(case=case, native=saved_records(worker)))


def controls(args):
    base, case, limit = args
    with patch.object(aero, "_lifting_line_model", side_effect=AssertionError("Lifting line retired")):
        _, study, model = load_study(base / "frozen")
        band = study.thresholds("pitch_trim_throw")["pitch_trim_band"]
        sample = case["state"]["sample"]
        calls = []
        original = model.coefficients

        def recorded(*args, **kwargs):
            ans = original(*args, **kwargs)
            calls.append({k: float(ans[k]) for k in ("alpha", "CL", "Cl", "pitch", "roll", "pb/2V")})
            return ans

        model.coefficients = recorded
        data = []
        with avl_session_scope():
            for setting in roll_settings(sample, study.thresholds("helix_angle"), study.travel, band,
                                         full_roll=limit):
                try:
                    ok, row = roll_setting(model, sample, setting)
                except (ControlSolveError, ValueError) as e:
                    ok, row = False, dict(reason=str(e))
                data.append(dict(setting=setting, available=ok, result=row))
        print(case["speed_ms"], case["mode"], "roll", sum(r["available"] for r in data), flush=True)
        return dict(local_roll=data, roll_calls=calls)


if __name__ == "__main__":
    start = perf_counter()
    base = Path(sys.argv[1])
    report = json.loads((base / "results.json").read_text())
    assert report["script_sha256"] == sha256(Path(__file__).with_name("replay.py"))
    if sys.argv[2] == "trim":
        with ProcessPoolExecutor(4) as pool:
            list(pool.map(one, [(base, 10, name, angle, t) for name, angle, t in
                                [("full", 15, report["full"]["10"]["thrust_n"]), ("off", 0, 0.),
                                 ("steady-cap", 15, 3.2), ("steady-level", 0, .8)]]))
    elif sys.argv[2] == "roll":
        assert len(report["cases"]) == 4 and all(c["speed_ms"] == 8 for c in report["cases"])
        for label in ("full", "off", "steady-cap", "steady-level"):
            other = json.loads((base / f"10-{label}" / "case.json").read_text())
            report["cases"].append(other["case"])
            report["native"].extend(other["native"])
        cases = [c for c in report["cases"] if "state" in c]
        limit = report["local_roll_limit_deg"] = min(c["state"]["roll_room_deg"] for c in cases)
        report["parallel_sha256"] = sha256(Path(__file__))
        with ProcessPoolExecutor(8) as pool:
            for case, result in zip(cases, pool.map(controls, [(base, c, limit) for c in cases]), strict=True):
                case.update(result)
                write_json(base / "combined.json", report)
        report["roll_wall_s"] = perf_counter()-start
        write_json(base / "combined.json", report)
