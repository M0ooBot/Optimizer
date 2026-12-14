"""Replay B19 finned coverage and evaluate diagnostic signed control residuals."""

from time import perf_counter

START = perf_counter()

import argparse
import gzip
from importlib.metadata import distribution, version
from itertools import product
import json
from pathlib import Path
import sys
import traceback

from tools.fw_study_1.fx.run import ROOT, memory_peak_mib
from tools.aero29.baseline.freeze import ARCHIVE, BUNDLE, MANIFEST, sha256, unpack, verify_inputs

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from scipy.optimize import least_squares

from common import RHO, b19_geometry, json_ready, wind_vectors
from polars import PolarTable
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_flight import GRAVITY, ThrustInstallation, _forward_up
from planeopt.mvp_inputs import read_workbook
from planeopt.mvp_power import InstalledPower, catalog_parts
from tools.fw_study_1.controls.probe import MomentProbe, SignedTable, WIDE_RE_GRID


SPEEDS = (16., 14., 12., 11., 10., 9., 8., 7.)
CRUISE_ANGLES = (3.39444, 5.89444, 8.39444)
TRIM_FORCE_RESIDUAL_N = .01
TRIM_PITCH_RESIDUAL_NM = .003
PITCH_STOP_DEG = 20.
SIGN_FORCE_N = .0002
SIGN_MOMENT_NM = .0001
DATA = ROOT/"docs/studies/fw3-issue-28"
SNAPSHOT = json.loads(MANIFEST.read_text())
REF = SNAPSHOT["cruise_reference"]["forward_grid_power_off"]
WARM = SNAPSHOT["issue_baseline"]["atmosphere"]
WEIGHT = GRAVITY * REF["mass_kg"]
CG = tuple(REF["cg_xyz_m"])
EXPECTED = (ValueError, RuntimeError, FloatingPointError, np.linalg.LinAlgError)


def pack_commands(pitch, roll):
    """Left and right trailing-edge-down angles for the declared mixer."""
    return pitch + roll, pitch - roll


def sweep_commands(trim_deg):
    """Sectors in command space, two local steps and points on actual travel faces."""
    endpoints = set()
    for pitch_dir, roll_dir in product((-1., 0., 1.), repeat=2):
        if pitch_dir == roll_dir == 0:
            continue
        ratios = pack_commands(pitch_dir, roll_dir)
        extent = min((np.sign(val)*PITCH_STOP_DEG - trim_deg)/val for val in ratios if val)
        for step in sorted({min(2., extent), min(5., extent), extent}):
            pitch, roll = trim_deg + step*pitch_dir, step*roll_dir
            key = round(pitch, 9), round(roll, 9)
            if step > 1e-7 and key not in endpoints:
                endpoints.add(key)
                yield pitch, roll, pitch_dir, roll_dir, step, extent


def installation(root):
    design = root/"inputs/designs/flying-wing-1"
    intent = yaml.safe_load((design/"intent.yaml").read_text(encoding="utf-8"))
    wb = read_workbook(design/"workbook.xlsx", intent)
    travel = list(wb.control_travel.values())
    if len(travel) != 2 or any(t.positive_direction != "trailing_edge_down" or
                               (t.min_deflection_deg,t.max_deflection_deg) != (-20,20) for t in travel):
        raise ValueError("Frozen travel source changed")
    motors = [wb.parts[group[0]] for group in wb.power_channels]
    load = ThrustInstallation.from_motors(motors)
    channels = [[wb.parts[key].catalog_id for key in group] for group in wb.power_channels]
    catalog = catalog_parts(root/"inputs/catalog")
    # Preserve the same catalog voltage/energy policy as the archived warm cruise case.
    power = InstalledPower.from_catalog(catalog, channels, wb.parts["battery"].catalog_id,
        usable_energy_multiplier=.8, table_above_range=intent["configuration"]["propeller_table_above_range"])
    atmosphere = Atmosphere.from_pressure_temperature(WARM["pressure_pa"], WARM["temperature_k"])
    return load, power, atmosphere, dict(motor_stations_xyz_m=[m.station_xyz_m for m in motors],
                                         axes=load.axes, thrust_points_xyz_m=load.points, catalog_channels=channels,
                                         battery=wb.parts["battery"].catalog_id, propeller_stations_xyz_m=[
                                             wb.parts[group[1]].station_xyz_m for group in wb.power_channels])


def hypothesized_balance(row, thrust_load=None):
    """Evaluate wind-axis and pitch residuals at this state using the VSM drag."""
    if "lift_n" not in row:
        return {"vertical_residual_n": np.nan, "pitch_residual_nm": np.nan}
    if thrust_load is None:
        return dict(vertical_residual_n=row["lift_n"] - WEIGHT, pitch_residual_nm=row["pitch_nm"],
                    axial_residual_n=-row["drag_n"], thrust_required_n=0., thrust_up_n=0., thrust_pitch_nm=0.)
    unit_force, unit_moment = (np.asarray(load).sum(axis=0) for load in thrust_load.loads(1., CG))
    forward, up = _forward_up(unit_force, row["alpha_deg"])
    if forward <= 0 or row["drag_n"] <= 0:
        return {"vertical_residual_n": np.nan, "pitch_residual_nm": np.nan,
                "power_issue": "positive thrust demand unavailable"}
    thrust = row["drag_n"] / forward
    return dict(thrust_required_n=thrust, thrust_up_n=up*thrust, thrust_pitch_nm=unit_moment[1]*thrust,
                axial_residual_n=forward*thrust - row["drag_n"],
                vertical_residual_n=row["lift_n"] + thrust*up - WEIGHT,
                pitch_residual_nm=row["pitch_nm"] + thrust*unit_moment[1])


class Ledger:
    def __init__(self, raw):
        self.raw = raw
        self.rows = []

    def sample(self, probe, label, speed, alpha, left=0., right=0., *, previous=False):
        started = perf_counter()
        key = len(self.rows)
        try:
            row, strips = probe.sample(alpha, speed, left, right, previous_gamma=previous)
        except EXPECTED as error:
            probe.gamma = None
            row = dict(status="failed", solver_status="failed", reason=f"{type(error).__name__}: {error}",
                       traceback=traceback.format_exc(), geometry=probe.geometry.name,
                       half_panels=probe.half_panels, speed_ms=speed, alpha_deg=alpha, left_deg=left, right_deg=right,
                       elapsed_s=perf_counter()-started, numerically_screened=False)
            strips = {}
        row.update(label=label, case_id=key)
        self.rows.append(row)
        self.raw.write(json.dumps({"case":row,"strips":strips}, default=json_ready, allow_nan=True)+"\n")
        return row, strips


def archive_coverage(ledger, bare, finned, run="cold"):
    # Match the continuation of the saved case, including initial alpha and mean hinge.
    for label, geo, command, re_grid in (
        ("bare-neutral", bare, 0., None),
        ("finned-neutral", finned, 0., None),
        ("bare-archive-command", bare, REF["deflection_deg"], None),
        ("finned-archive-command", finned, REF["deflection_deg"], None),
        ("finned-archive-command-expanded-re", finned, REF["deflection_deg"], WIDE_RE_GRID),
    ):
        start = perf_counter()
        table = PolarTable(geo, command, **({"re_grid":re_grid} if re_grid is not None else {}))
        probe = MomentProbe(geo, table, 32, CG)
        prep = perf_counter() - start
        for alpha in CRUISE_ANGLES:
            row, _ = ledger.sample(probe, f"{label}-{run}", 12., alpha, command, command, previous=True)
        row["prepare_s"] = prep


def mirror_error(first, second, field, signs):
    a, b = np.asarray(first[field]),np.asarray(second[field])[::-1]
    return float(np.max(abs(a - b*np.asarray(signs))))


def control_signs(ledger, bare, finned, table, contour):
    results = []
    for kind, geometry, polars, n in (("bare-prescribed",bare,PolarTable(bare,0.),32),
        ("finned-effective",finned,table,32),("finned-effective",finned,table,64),
        ("finned-contour",finned,contour,32),("finned-contour",finned,contour,64)):
        probe = MomentProbe(geometry,polars,n,CG)
        settable = hasattr(polars,"set_commands")
        for speed in (12.,16.) if settable else (12.,):
            pairs = [(0.,0.),(5.,-5.),(-5.,5.),(5.,5.),(-5.,-5.),(5.,0.),(0.,5.)] if settable else [(0.,0.)]
            variants = {}
            for left, right in pairs:
                variants[left,right] = ledger.sample(probe,f"sign-{kind}",speed,4.,left,right)
            neutral, ns = variants[0.,0.]
            result = {"configuration":kind,"half_panels":n,"speed_ms":speed,"alpha_deg":4.}
            entries = [pair[0] for pair in variants.values()]
            result["closure_and_convergence"] = all(row.get("closure_passes") and row.get("solver_converged") for row in entries)
            result["polar_screen_all"] = all(row.get("numerically_screened") for row in entries)
            if ns:
                result.update(neutral_force_mirror_error_n=mirror_error(ns,ns,"force_xyz_n",[1.,-1.,1.]),
                              neutral_moment_mirror_error_nm=mirror_error(ns,ns,"moment_cg_xyz_nm",[-1.,1.,-1.]),
                              neutral_roll_nm=neutral["roll_nm"])
            if settable and all(pair[1] for pair in variants.values()):
                left, ls = variants[5.,-5.]
                right, rs = variants[-5.,5.]
                lsolo, lss = variants[5.,0.]
                rsolo, rss = variants[0.,5.]
                pd, pus = variants[5.,5.][0],variants[-5.,-5.][0]
                result.update(differential_force_mirror_error_n=mirror_error(ls,rs,"force_xyz_n",[1.,-1.,1.]),
                              differential_moment_mirror_error_nm=mirror_error(ls,rs,"moment_cg_xyz_nm",[-1.,1.,-1.]),
                              differential_roll_left_down_nm=left["roll_nm"],
                              differential_roll_right_down_nm=right["roll_nm"],
                              solo_roll_left_down_nm=lsolo["roll_nm"],solo_roll_right_down_nm=rsolo["roll_nm"],
                              solo_force_mirror_error_n=mirror_error(lss,rss,"force_xyz_n",[1.,-1.,1.]),
                              solo_moment_mirror_error_nm=mirror_error(lss,rss,"moment_cg_xyz_nm",[-1.,1.,-1.]),
                              positive_pitch_lift_delta_n=pd["lift_n"]-neutral["lift_n"],
                              negative_pitch_lift_delta_n=pus["lift_n"]-neutral["lift_n"],
                              positive_pitch_moment_delta_nm=pd["pitch_nm"]-neutral["pitch_nm"],
                              negative_pitch_moment_delta_nm=pus["pitch_nm"]-neutral["pitch_nm"])
                result["signed_roll_reversal_and_mirror"] = bool(result["closure_and_convergence"] and
                    left["roll_nm"] < -SIGN_MOMENT_NM < SIGN_MOMENT_NM < right["roll_nm"] and
                    lsolo["roll_nm"] < -SIGN_MOMENT_NM < SIGN_MOMENT_NM < rsolo["roll_nm"] and
                    max(result[f"{mode}_force_mirror_error_n"] for mode in ("neutral","differential","solo")) <= SIGN_FORCE_N and
                    max(result[f"{mode}_moment_mirror_error_nm"] for mode in ("neutral","differential","solo")) <= SIGN_MOMENT_NM)
            results.append(result)
    return results


def search(ledger, probe, speed, guess, label, thrust_load=None):
    memo = {}

    def residual(values):
        alpha, pitch = np.clip(values, -20.,20.)
        key = float(alpha),float(pitch)
        if key not in memo:
            air, _ = ledger.sample(probe,label,speed,alpha,pitch,pitch)
            reaction = hypothesized_balance(air,thrust_load)
            memo[key] = (air,reaction)
        reaction = memo[key][1]
        lift, pitch_res = (reaction[k] for k in ("vertical_residual_n","pitch_residual_nm"))
        if np.isfinite([lift,pitch_res]).all():
            return np.array([lift,pitch_res/probe.geometry.mac])
        return np.array([5*WEIGHT + .1*(alpha - 10),5*WEIGHT + .1*pitch])

    fit = least_squares(residual,np.clip(guess,-19.99,19.99),bounds=(-20.,20.),max_nfev=14,
                        diff_step=0.006,xtol=1e-3,ftol=1e-4,gtol=1e-4,x_scale=[8.,8.])
    residual(fit.x)
    air, reaction = memo[tuple(fit.x)]
    trim = dict(air,**reaction,solver_candidate_steps=len(memo),fit_success=fit.success,fit_cost=fit.cost,
                bounds_active=tuple(bool(abs(x)>19.995) for x in fit.x))
    trim["residual_small"] = bool(abs(reaction["vertical_residual_n"]) <= TRIM_FORCE_RESIDUAL_N and
                                abs(reaction["pitch_residual_nm"]) <= TRIM_PITCH_RESIDUAL_NM)
    trim["diagnostic_numerical_candidate"] = bool(trim["residual_small"] and air.get("numerically_screened") and
                                                not any(trim["bounds_active"]))
    return trim, fit.x


def powered_status(row, power, atmo):
    start = perf_counter()
    speed = row["speed_ms"]
    info = {"physical_balance_supported":False}
    try:
        full = power.operating_point(speed,atmo,auxiliary_power_w=2.)
        info.update(catalog_available_thrust_n=full["thrust_n"],catalog_available_violations=full["violations"],
                    catalog_available_table=full["propeller_table"])
    except EXPECTED as error:
        info["catalog_available_issue"] = str(error)
    try:
        point = power.operating_point(speed,atmo,required_thrust_n=row["thrust_required_n"],auxiliary_power_w=2.)
        info.update(catalog_tabled_thrust_n=point["thrust_n"],catalog_demand_violations=point["violations"],
                    catalog_demand_table=point["propeller_table"],catalog_electrical_power_w=point["electrical_power_w"])
        info["axial_residual_at_catalog_point_n"] = (point["thrust_n"]/row["thrust_required_n"] - 1)*row["drag_n"]
    except (KeyError,*EXPECTED) as error:
        info["catalog_demand_issue"] = str(error)
    info["catalog_elapsed_s"] = perf_counter()-start
    row.update(info)


def speed_sweeps(ledger, finned, table, root):
    load,power,atmo,install = installation(root)
    probe = MomentProbe(finned,table,32,CG)
    trims,command_rows = [],[]
    guess = [REF["alpha_deg"],REF["deflection_deg"]]
    on_guess = guess
    for speed in SPEEDS:
        off,guess = search(ledger,probe,speed,guess,"off-diagnostic")
        off.update(power_mode="off",physical_balance_supported=False)
        on,on_guess = search(ledger,probe,speed,on_guess,"on-conditional",load)
        on["power_mode"]="powered conditional"
        powered_status(on,power,atmo)
        q_s = .5 * RHO * speed**2 * finned.area
        if on.get("thrust_required_n"):
            unit_forward,_ = _forward_up(load.loads(1.,CG)[0].sum(axis=0),on["alpha_deg"])
            on["archived_drag_sensitivity_delta_thrust_n"] = q_s * .005 / unit_forward
        trims.extend((off,on))
        if "lift_n" not in off:
            continue
        for pitch,roll,pitch_dir,roll_dir,step,extent in sweep_commands(off["left_deg"]):
            row,_ = ledger.sample(probe,"finite-authority",speed,off["alpha_deg"],*pack_commands(pitch,roll))
            summary = dict(row,trim_case_id=off["case_id"],trim_candidate_supported=off["diagnostic_numerical_candidate"],
                           pitch_direction=pitch_dir,roll_direction=roll_dir,step_deg=step,
                           travel_boundary_deg=extent,travel_boundary_reached=abs(step-extent)<=1e-6)
            if "lift_n" in row:
                summary.update(roll_delta_nm=row["roll_nm"]-off["roll_nm"],
                               pitch_delta_nm=row["pitch_nm"]-off["pitch_nm"],
                               vertical_load_change_n=row["lift_n"]-off["lift_n"])
            # There is no measured authority requirement or validated powered trim.
            summary["authority_evidence_supported"]=False
            command_rows.append(summary)
        print(f"{speed:g} m/s complete, off lift residual {off['vertical_residual_n']:.3f} N",flush=True)
    return trims,command_rows,install


def plot(out, trims, commands):
    from matplotlib.lines import Line2D

    figure, axes = plt.subplots(1, 3, figsize=(13.8, 5.4), layout="constrained")
    figure.suptitle("B19 control diagnostics | No physically supported speed interval", fontsize=15, weight="bold")
    figure.supxlabel("Markers are fixed-incidence simulations. Shading marks speeds where the sampled power-off trim misses its numerical checks.",
                      fontsize=9)
    lower = trims.loc[(trims.power_mode == "off") & ~trims.diagnostic_numerical_candidate, "speed_ms"]
    for axis in axes:
        if not lower.empty:
            axis.axvspan(lower.min()-.25, lower.max(), color="#d8d4cb", alpha=.35, zorder=-1)
        axis.set(xticks=sorted(trims.speed_ms.unique()), xlabel="Speed (m/s)")
        axis.axhline(0., color="#252525", linewidth=.7)
        axis.grid(alpha=.22)

    for (label, rows), color in zip(trims.groupby("power_mode", sort=False), ("#13688d", "#bd5f27"), strict=True):
        good = rows.diagnostic_numerical_candidate
        axes[0].scatter(rows.speed_ms[good], rows.vertical_residual_n[good], marker="o", edgecolors=color,
                        facecolors="white", linewidths=1.5, s=33, label=label)
        axes[0].scatter(rows.speed_ms[~good], rows.vertical_residual_n[~good], marker="x", color=color, s=29)
    axes[0].set(ylabel="Vertical residual (N)", title="Weight balance at trim candidate")
    handles, labels = axes[0].get_legend_handles_labels()
    handles.append(Line2D([],[],ls="none", marker="x", color="#777777", label="Candidate fails numerical screen"))
    axes[0].legend(handles=handles, fontsize=8, frameon=False)

    for axis, quantity, coordinate in zip(axes[1:], ("pitch", "roll"), ("+y", "+x"), strict=True):
        values = f"{quantity}_delta_nm"
        other = "roll" if quantity == "pitch" else "pitch"
        for speed, rows in commands.groupby("speed_ms"):
            if values not in rows:
                continue
            good = rows.numerically_screened & rows.trim_candidate_supported
            rejected = rows[~good]
            axis.scatter(np.full(len(rejected), speed), rejected[values], marker="x", c="#777777",
                         alpha=.4, s=11, linewidths=.7)
            for label, select, color, marker in (
                ("Single-axis", rows[f"{other}_direction"].eq(0.), "#13688d", "o"),
                ("Combined", rows[f"{other}_direction"].ne(0.) & rows[f"{quantity}_direction"].ne(0.),
                 "#bd5f27", "D"),
            ):
                # Vertical range bars compare commands at one fixed speed only.
                usable = rows.loc[good & select, values].dropna()
                if not usable.empty:
                    axis.plot([speed, speed], [usable.min(), usable.max()], color=color, alpha=.65)
                    axis.scatter([speed,speed], [usable.min(),usable.max()], color=color, marker=marker, s=19)
        axis.set(ylabel=f"Moment change about body {coordinate} at CG (N m)",
                 title=f"{quantity.title()} from off-trim candidate")
    axes[1].legend(handles=[
        Line2D([],[],marker="o", color="#13688d", label="Single-axis screened-in range"),
        Line2D([],[],marker="D", color="#bd5f27", label="Combined screened-in range"),
        Line2D([],[],ls="none",marker="x", color="#777777", label="Command or trim fails screen"),
    ], fontsize=8, frameon=False)
    figure.savefig(out/"speed-diagnostics.png", dpi=160)
    plt.close(figure)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen",type=Path,required=True,help="Fresh path to unpack or an existing verified archive directory")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    started=perf_counter()
    if args.frozen.exists():
        verify_inputs(args.frozen,SNAPSHOT)
        bundle=args.frozen/BUNDLE
    else:
        bundle=unpack(args.frozen)
    bare=b19_geometry(bundle)
    finned=b19_geometry(bundle,finned=True)
    extraction_geometry_s=perf_counter()-started
    with gzip.open(out/"states.jsonl.gz","wt",encoding="utf-8",compresslevel=5) as raw:
        ledger=Ledger(raw)
        started=perf_counter()
        archive_coverage(ledger,bare,finned)
        archive_s=perf_counter()-started
        started=perf_counter()
        archive_coverage(ledger,bare,finned,run="warm")
        archive_warm_s=perf_counter()-started
        started=perf_counter()
        table=SignedTable(finned)
        effective_prep_s=perf_counter()-started
        started=perf_counter()
        contour=SignedTable(finned,mode="deflected-contour")
        deflection_prep_s=perf_counter()-started
        started=perf_counter()
        sign=control_signs(ledger,bare,finned,table,contour)
        sign_s=perf_counter()-started
        pd.DataFrame(sign).to_csv(out/"sign-audit.csv",index=False)
        started=perf_counter()
        trims,commands,install=speed_sweeps(ledger,finned,table,args.frozen)
        sweeps_s=perf_counter()-started
    pd.DataFrame(ledger.rows).drop(columns=["traceback"],errors="ignore").to_csv(out/"states.csv",index=False)
    t=pd.DataFrame(trims)
    c=pd.DataFrame(commands)
    t.drop(columns=["traceback"],errors="ignore").to_csv(out/"residuals.csv",index=False)
    c.drop(columns=["traceback"],errors="ignore").to_csv(out/"finite-commands.csv",index=False)
    if not c.empty:
        plot(out,t,c)
    meta=dict(weight_n=WEIGHT,cg_xyz_m=CG,speed_schedule_ms=SPEEDS,ambient=WARM,
              vsm_origin=json.loads(distribution("VSM").read_text("direct_url.json") or "{}"),
              versions={name:version(name) for name in ("VSM","aerosandbox","neuralfoil","numba","numpy","pandas","scipy",
                                                         "matplotlib","openpyxl","pyyaml","psutil")},
              python=sys.version,installation=install,frozen_archive_sha256=sha256(ARCHIVE),
              workers=1,math_threads=1,extraction_geometry_s=extraction_geometry_s,archive_replay_s=archive_s,
              warm_archive_replay_s=archive_warm_s,effective_angle_prep_s=effective_prep_s,
              deflected_contour_prep_s=deflection_prep_s,
              signed_checks_s=sign_s,diagnostic_sweep_s=sweeps_s,peak_working_set_mib=memory_peak_mib(),
              total_wall_s=perf_counter()-START,n_attempted=len(ledger.rows),
              uncut_geometry=True,w9_open=True,connected_controllable_interval_ms=None,
              unresolved=["measured control effectiveness","credible installed drag and propeller flow",
                          "measured authority requirement","physical trim validation","yaw and side-force trim"])
    (out/"evidence.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
