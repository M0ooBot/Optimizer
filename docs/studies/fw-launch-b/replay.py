"""Fixed-speed B19 numerical launch diagnostic. Run in Study 2 at a78b47fb."""

from math import radians, sin, cos
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

import numpy as np
from planeopt import aero
from planeopt.mvp_flight import GRAVITY, _forward_up
from planeopt.mvp_fw_avl import avl_session_scope
from planeopt.mvp_fw_checks import full_roll_travel, pitch_trim_check, roll_setting, roll_settings
from tools.aero29.baseline.freeze import sha256, unpack, write_json
from tools.aero29.cruise.pitch import load_study
from tools.fw_study_2.drag import run as drag
from tools.fw_study_2.trim.avl import Ledger, RawAVL
from tools.fw_study_2.trim.characterize import saved_records


def profile(study, model, native, out):
    """Use the same deflected-contour, streamwise, matched-Cl rule as drag B."""
    data = native["strip_run"].strips
    right = data["y_m"] > 0
    assert right.sum() == 190 and len(right) == 380
    for key in ("area_m2", "cl", "re_streamwise"):
        np.testing.assert_allclose(data[key][right], data[key][~right][::-1], rtol=1e-6, atol=1e-7)
    tip = study.setup.candidate.bare_airplane.wings[0].xsecs[-1].xyz_le[1]
    cols = {name: data[key][right] for name, key in
            zip(["y_m", "area_m2", "section_cl", "reynolds", "strip_index"],
                ["y_m", "area_m2", "cl", "re_streamwise", "strip_index"])}
    cols.update(tip_blend_or_fin=cols["y_m"] > tip, section_cd=np.zeros(190))
    strips = np.rec.fromarrays(list(cols.values()), names=list(cols))
    details = dict(case=dict(speed=native["speed"], cg=native["cg"]),
                   equilibrium=dict(alpha_deg=native["alpha"], pitch_deg=native["pitch"]))
    with patch.object(drag, "selection", lambda *args: "neuralfoil"), patch.object(
            drag.PolarRun, "xfoil", side_effect=AssertionError("No XFOIL in B")):
        data_b = drag.run_installed("C", None, out / native["id"], study, model, details, strips)["numeric"]
    assert not data_b["all_native_attempts"]
    rows = data_b["points"]
    for row in rows:
        del row["prior_effective_angle_cd"]  # No comparison field for these new states.
    write_json(out / native["id"] / "result.json", data_b)
    good = [row for row in rows if row["section_cd"] is not None]
    return dict(covered=len(good), total=len(rows), profile_n=sum(r["known_drag_n"] for r in good)
                if len(good) == 190 else None, missing=[r["geometry_id"] for r in rows if r not in good],
                strips=rows)


def check(study, model, worker, mass, v, label, gamma, initial, out):
    """Direct AVL normal and moment balance. Iterate thrust only for steady states."""
    air, plane = model.atmosphere, study.avl.airplane
    cg = mass.cg_xyz_m
    w = mass.mass_kg * GRAVITY
    qs = .5 * air.rho * v**2 * float(plane.s_ref)
    chord = float(plane.c_ref)
    thrust = initial
    alpha, pitch = 10., 5.
    result = dict(mode=label, speed_ms=v, path_deg=gamma, status="unresolved", attempts=[])
    steady = label.startswith("steady")
    for iteration in range(12):
        if abs(alpha) > 20 or abs(pitch) > 20 or thrust < 0:
            result["reason"] = "outside angle, travel or thrust bounds"
            return result
        raw = worker.run(f"v{v}-{label}", air, v, alpha, pitch, cg=cg, strips=True, stability=True)
        coef, d = raw["total"], raw["derivatives"]
        forces, moments = study.installation.loads([thrust], cg)
        ax, up = _forward_up(forces.sum(axis=0), alpha)
        normal = qs*coef["CLtot"] + up - w*cos(radians(gamma))
        moment = qs*chord*coef["Cmtot"] + moments[:, 1].sum()
        step = dict(id=raw["id"], thrust_n=thrust, alpha_deg=alpha, pitch_deg=pitch,
                    normal_error_n=normal, pitch_error_nm=moment)
        result["attempts"].append(step)
        if abs(normal) > .003 or abs(moment) > .0003:
            jac = [[radians(qs*d["CLa"] + ax), qs*d["CLd01"]],
                   [radians(qs*chord*d["Cma"]), qs*chord*d["Cmd01"]]]
            da, dp = np.linalg.solve(jac, [normal, moment])
            alpha, pitch = float(alpha-da), float(pitch-dp)
            continue
        assert abs(coef["CDvis"]) < 1e-9 and coef["CDff"] > 0
        b = profile(study, model, raw, out)
        sample = dict(speed_ms=v, cg_xyz_m=cg, aircraft_cl=coef["CLtot"], deflection_deg=pitch)
        limits = study.thresholds("pitch_trim_throw")
        state = dict(**step, sample=sample, lift_n=qs*coef["CLtot"], forward_n=ax, upward_n=up,
                     pitch_check=pitch_trim_check(sample, limits, study.travel, avl_authoritative=True),
                     roll_room_deg=full_roll_travel(sample, study.travel, limits["pitch_trim_band"]),
                     induced_n=qs*coef["CDff"], profile=b)
        if label == "off":
            result.update(state=state, status="power-off reference")
            return result
        if b["profile_n"] is None:
            result.update(state=state, reason="Incomplete matched section profile drag")
            return result
        excess = ax - state["induced_n"] - b["profile_n"] - w*sin(radians(gamma))
        state["axial_error_n"] = excess
        if not steady:
            result.update(state=state, status="held path at full thrust")
            return result
        if abs(excess) <= .01:
            power = study.power.operating_point(v, air, required_thrust_n=thrust,
                                               auxiliary_power_w=study.setup.avionics_power_w.expected)
            valid = not power["violations"] and abs(power["thrust_n"]-thrust) <= .015
            result.update(state=state, power=power, status="numerical equilibrium" if valid else "power unresolved")
            return result
        step["axial_error_n"] = excess
        thrust *= 1 - excess/ax
    result["reason"] = "bounded iteration allowance exhausted"
    return result


def run(out):
    start = perf_counter()
    out.mkdir(parents=True)
    unpack(out / "frozen")
    manifest, study, model = load_study(out / "frozen")
    mass = study.installed_cg().tracks["expected"][0]
    cap = study.setup.study["climb_angle_max_deg"]
    assert cap == 15 and len(study.installation.axes) == 1
    ledger = Ledger()
    report = dict(script_sha256=sha256(Path(__file__)), archive_sha256=manifest["archive_sha256"],
                  avl_sha256=manifest["bindings"]["avl_sha256"], day="warm", mass_kg=mass.mass_kg,
                  cg=mass.cg_xyz_m, weight_n=mass.mass_kg*GRAVITY, rho=model.atmosphere.rho,
                  limits=study.thresholds("hand_launch_screen"), travel=study.travel, cases=[],
                  full={v: study.power_point(v, model.atmosphere) for v in (0, 8, 10)})
    report["static_tw"] = report["full"][0]["thrust_n"] / report["weight_n"]
    print("Setup", mass.mass_kg, mass.cg_xyz_m, report["limits"], report["static_tw"], flush=True)
    with RawAVL(study, out / "avl", mass.cg_xyz_m, ledger) as worker:
        for v in (8, 10):
            for label, angle, t in [("full", cap, report["full"][v]["thrust_n"]), ("off", 0, 0.),
                                     ("steady-cap", cap, 3.2), ("steady-level", 0, .8)]:
                try:
                    case = check(study, model, worker, mass, v, label, angle, t, out)
                except ValueError as e:
                    case = dict(speed_ms=v, mode=label, status="unresolved", reason=str(e))
                report["cases"].append(case)
                s = case.get("state", {})
                print(v, label, case["status"], case.get("reason"), s.get("alpha_deg"), s.get("pitch_deg"),
                      s.get("axial_error_n"), s.get("profile", {}).get("covered"), flush=True)
                report["native"] = saved_records(worker)
                write_json(out / "results.json", report)
    report["trim_elapsed_s"] = perf_counter()-start
    # Common across this local subset only. Full W4 includes more conditions.
    local_limit = min(c["state"]["roll_room_deg"] for c in report["cases"] if "state" in c)
    report["local_roll_limit_deg"] = local_limit
    band = study.thresholds("pitch_trim_throw")["pitch_trim_band"]
    with avl_session_scope():
        for case in report["cases"]:
            if "state" not in case:
                continue
            sample = case["state"]["sample"]
            roll = case["local_roll"] = []
            for setting in roll_settings(sample, study.thresholds("helix_angle"), study.travel, band,
                                         full_roll=local_limit):
                try:
                    ok, row = roll_setting(model, sample, setting)
                except ValueError as error:
                    ok, row = False, dict(reason=str(error))
                roll.append(dict(setting=setting, available=ok, result=row))
            print(case["speed_ms"], case["mode"], "roll", sum(r["available"] for r in roll), flush=True)
            write_json(out / "results.json", report)
    report["elapsed_s"] = perf_counter()-start
    write_json(out / "results.json", report)


if __name__ == "__main__":
    with patch.object(aero, "_lifting_line_model", side_effect=AssertionError("Lifting line retired")):
        run(Path(sys.argv[1]))
