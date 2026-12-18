"""B19 only. Run from the frozen Study 2 root with its adapter directory on PYTHONPATH."""
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

import flow5_probe as fp
from common import Geometry
from tools.aero29.baseline.freeze import unpack
from tools.aero29.cruise.pitch import load_study

HERE = Path(__file__).resolve().parent
STUDY = Path("docs/studies/fw-study-2")
IDS = [0,16,32,44,55,64,72,80,88,97,108,120,127,130,131,132,135,138,140,141,
       142,148,154,160,166,172,178,184,188,190]
LIMITS = np.array([.015, .002, .015])  # N, Nm, N
GRIDS = [(36,6),(48,8)]


def read(path):
    return json.loads(path.read_text())


def cases():
    launch = read(HERE.parent / "fw-launch-b/combined.json")
    cruise = read(STUDY / "trim/cruise-level-installation.json")
    assert cruise["archive_sha256"] == launch["archive_sha256"]
    assert cruise["case"]["cg"] == launch["cg"] and cruise["case"]["kg"] == launch["mass_kg"]
    drag = read(STUDY / "drag/b19-installed.json")["scores"]
    b = read(HERE.parent / "fw-drag-b/results.json")["results"]["b19"]
    e = cruise["equilibrium"]
    assert b["supported"] == 190
    rows = {12:dict(alpha=e["alpha_deg"], pitch=e["pitch_deg"], lift=e["lift_n"],
                    thrust=e["thrust_n"], forward=e["thrust_forward_n"], gamma=0,
                    induced=drag["induced_trefftz_n"], profile=b["profile_drag_n"],
                    normal=e["residuals"][0], moment=e["residuals"][1],
                    power=e["power"]["electrical_power_w"], derivatives=e["derivatives"])}
    for c in launch["cases"]:
        if c["mode"] != "steady-cap":
            continue
        s = c["state"]
        assert s["profile"]["covered"] == 190 and c["status"] == "numerical equilibrium"
        rows[c["speed_ms"]] = dict(alpha=s["alpha_deg"], pitch=s["pitch_deg"], lift=s["lift_n"],
            thrust=s["thrust_n"], forward=s["forward_n"], gamma=c["path_deg"], induced=s["induced_n"],
            profile=s["profile"]["profile_n"], normal=s["normal_error_n"], moment=s["pitch_error_nm"],
            power=c["power"]["electrical_power_w"],
            derivatives=next(r["derivatives"] for r in launch["native"] if r["id"] == s["id"]))
    for s in rows.values():
        s["axial"] = s["forward"] - s["induced"] - s["profile"] - launch["weight_n"]*np.sin(np.radians(s["gamma"]))
    return launch, rows


def shape(study, pitch):
    plane = study.avl.airplane
    xs = plane.wings[0].xsecs
    hinge = study.setup.candidate.fw_geometry.hinge_fractions
    assert len(xs) == 191 and [i for i,h in enumerate(hinge) if h] == list(range(131,142))
    le, te, profiles = [], [], []
    for i in IDS:
        f = xs[i]
        foil = f.airfoil
        if 131 <= i <= 141 and pitch:
            foil = foil.add_control_surface(pitch, hinge[i], modify_polars=False)
        pts = foil.coordinates
        end = (pts[0] + pts[-1])/2
        length = np.linalg.norm(end)
        theta = np.arctan2(end[1], end[0])
        c, s = np.cos(theta), np.sin(theta)
        profiles.append(pts @ [[c,-s],[s,c]] / length)
        twist = np.radians(f.twist) - theta
        vec = length*f.chord*np.array([np.cos(twist),0,-np.sin(twist)])
        # Adapter takes z from the submitted station for dihedral, rotates about c/4.
        origin = np.array(f.xyz_le)
        origin[2] += .25*vec[2]
        le.append(origin)
        te.append(origin+vec)
    le, te = np.array(le), np.array(te)
    vec = te-le
    return Geometry("b19-full", le, te, np.linalg.norm(vec,axis=1),
                    np.degrees(np.arctan2(-vec[:,2],vec[:,0])), np.stack(profiles),
                    float(plane.s_ref),float(plane.c_ref),float(plane.b_ref),"B19")


def solve(folder, grid, v, pitch, angles):
    start = perf_counter()
    geo = shape(study,pitch)
    fp.prepare(geo, folder, *grid, ["thick-inviscid"], False, v, launch["cg"],
               angles, all_geometry_rows=True)
    with (folder/"log.txt").open("wb") as log:
        subprocess.run([root/"worker/fw2_flow5_worker",folder], cwd=folder,
                       env=dict(os.environ, XDG_CONFIG_HOME=str(folder/"config")),
                       check=True, stdout=log, stderr=subprocess.STDOUT)
    meta = read(folder/"worker.json")
    assert meta["status"]=="exported" and not meta["plane_task_errors"]
    qs = .5*fp.RHO*v*v*geo.area
    rows = []
    for path in (folder/"native/b19-full/thick-inviscid").glob("*.csv"):
        lines = path.read_text().splitlines()
        alpha, beta, phi, ctrl, speed = map(float,lines[4].split(","))
        cl, _, cy, cd, vis, _, cm, *_ = map(float,lines[7].split(","))
        assert speed == v and vis == 0 and cd > 0 and abs(cy)<1e-5 and beta==phi==ctrl==0
        strips = np.array([[float(x) for x in row.split(",")[:19]] for row in lines[27:27+2*grid[0]]])
        assert strips.shape == (2*grid[0],19) and np.isfinite(strips).all()
        assert np.allclose(strips[:,0], -strips[::-1,0],atol=1e-5)
        a = np.radians(alpha)
        loads = strips[:,17]*np.cos(a)-strips[:,15]*np.sin(a)
        rows.append(dict(alpha=alpha, lift=cl*qs, induced=cd*qs, cm=cm,
                         lift_sum=loads.sum(), outer_share=loads[np.abs(strips[:,0])>.4737078].sum()/loads.sum()))
    rows.sort(key=lambda r:r["alpha"])
    assert len(rows)==meta["retained_3d_points"]==meta["requested_3d_states"]
    return dict(path=folder.name, grid=grid, speed=v, pitch=pitch, samples=rows,
                worker=meta, elapsed_s=perf_counter()-start)


def match(v, state, grid, name):
    low = {8:7,10:4,12:2}[v]
    sweep = solve(root/name, grid, v, state["pitch"], (low,low+8,2))
    lifts = [r["lift"] for r in sweep["samples"]]
    assert np.all(np.diff(lifts)>0) and lifts[0] <= state["lift"] <= lifts[-1], lifts
    angle = float(np.interp(state["lift"], lifts, [r["alpha"] for r in sweep["samples"]]))
    direct = solve(root/(name+"-direct"),grid,v,state["pitch"],(angle,angle,1))
    r = direct["samples"][0]
    delta = r["induced"]-state["induced"]
    residual = [state["normal"],state["moment"],state["axial"]-delta]
    result = dict(state=state, sweep=sweep, direct=direct, lift_error=r["lift"]-state["lift"],
                  angle_delta=r["alpha"]-state["alpha"], induced_delta=delta, residual=residual,
                  needs_check=bool(np.any(np.abs(residual)>LIMITS)))
    print(name, r, residual, result["lift_error"], flush=True)
    (root/(name+".json")).write_text(json.dumps(result,indent=2))
    return result


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    if not (root/"frozen").exists():
        unpack(root/"frozen")
    manifest, study, model = load_study(root/"frozen")
    launch, states = cases()
    fp.RHO, fp.MASS = launch["rho"], launch["mass_kg"]
    fp.NU = model.atmosphere.mu/fp.RHO
    assert abs(fp.RHO-model.atmosphere.rho)<1e-8
    for v in map(int,sys.argv[2:]):
        for grid in GRIDS:
            match(v,states[v],grid,f"v{v}-g{grid[0]}")
