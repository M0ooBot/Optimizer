"""Reconstruct both terms of flow5's far-field load, compare with native AVL and plot."""
import csv
import json
from pathlib import Path
import sys
import tarfile

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np
from tools.aero29.baseline.solvers import _avl_analysis, _avl_geometry, _avl_strips, _fs_rows
from run import HERE, STUDY, cases, load_study, read, GRIDS, LIMITS, unpack

root = Path(sys.argv[1]).resolve()
if not (root/"frozen").exists():
    unpack(root/"frozen")
_, study, model = load_study(root/"frozen")
launch, states = cases()
plane = study.avl.airplane
rho = launch["rho"]


def avl(v, state):
    if v == 12:
        case = read(STUDY/"trim/cruise-level-installation.json")
        name = case["equilibrium"]["native_action"]
        with tarfile.open(STUDY/"trim/trim-native.tar.gz") as tf:
            def get(ext):
                return tf.extractfile(f"direct-native/{name}.{ext}").read().decode()
            fs = _fs_rows(get("fs"),machine=True)
            body = _fs_rows(get("fsb"),machine=True,body=True)
        analysis = _avl_analysis(study.setup.candidate,plane,v,model.atmosphere,0,0,launch["cg"],study.avl.executable)
        edges,tangents = _avl_geometry(analysis,12,40)
        data = _avl_strips(np.round(fs,4),fs,body,edges,tangents,v,state["alpha"],model.atmosphere)
        rows = np.column_stack([data[k] for k in ("left_m","right_m","lift_N")])
    else:
        with (HERE.parent/"fw-launch-b/strip-loads.csv").open() as f:
            rows = np.array([[float(r[k]) for k in ("left_m","right_m","lift_N")]
                             for r in csv.DictReader(f) if r["case"]=="steady-cap" and int(r["speed_ms"])==v])
    assert len(rows)==380 and abs(rows[:,2].sum()-state["lift"])<.001
    return rows[rows[:,0]>=-1e-10]


def native(folder):
    path, = folder.glob("*/*/*/*.csv")
    return path.read_text().replace(",", " ").splitlines()


def reconstruct(target, v, grid, summary):
    audit = root/("audit-"+target.name)
    lines = native(target)
    assert lines==native(audit)
    if grid==48:
        assert " ".join(lines).split()==" ".join(native(root/("ref-"+target.name))).split()
    a, _, _, _, speed = map(float,lines[4].split())
    cl, _, _, cd, vis, _, cm, *_ = map(float,lines[7].split())
    assert v==speed and vis==0
    polar = summary["direct"]["samples"][0]
    qs = .5*rho*v**2*float(plane.s_ref)
    assert np.allclose([cl*qs,cd*qs,a,cm],[polar[k] for k in ("lift","induced","alpha","cm")],atol=1e-9)
    mesh = np.loadtxt(audit/"mesh.csv",delimiter=",")
    strips = np.array([list(map(float,line.split())) for line in lines[27:27+len(mesh)]])
    assert strips.shape==(2*grid,19)
    c,s = np.cos(np.radians(a)),np.sin(np.radians(a))
    # P3Analysis::inducedForce and ::trefftzDrag. Vd already has the 0.5 factor.
    strength = rho*strips[:,18,None]
    free = strength*np.cross([v*c,0,v*s],mesh[:,3:])
    wake = strength*np.cross(strips[:,12:15],mesh[:,3:])
    assert np.max(abs(free-strips[:,15:18]))<2e-6
    loads = (free+wake)@np.array([[-s,c],[0,0],[c,s]])
    errors = loads.sum(axis=0)-[cl*qs,cd*qs]
    assert np.max(abs(errors))<2e-5
    assert np.max(abs(loads-loads[::-1]))<2e-5
    rows = np.column_stack([mesh[:,1]-mesh[:,4]/2,mesh[:,1]+mesh[:,4]/2,loads])
    assert np.all(rows[:,1]>rows[:,0]) and np.allclose(rows[1:,0],rows[:-1,1])
    return rows[grid:],errors


def cumulative(rows,y):
    return np.interp(y,np.r_[rows[0,0],rows[:,1]],np.r_[0.,np.cumsum(rows[:,2])/rows[:,2].sum()])


fig, axes = plt.subplots(3,1,sharex=True,figsize=(10,7.6))
records, results = [], []
for ax,v in zip(axes,[8,10,12]):
    state = states[v]
    baseline = avl(v,state)
    profiles = {"AVL":baseline}
    tight = read(root/f"tight-{v}.json")
    neutral = read(root/f"neutral-{v}.json")["samples"][0]
    for grid,chord in GRIDS:
        name = f"v{v}-g{grid}"
        row = read(root/(name+".json"))
        r = row["direct"]["samples"][0]
        assert row["state"]==state
        assert abs(r["lift"]-state["lift"])<.015
        assert np.allclose(row["residual"],[state["normal"],state["moment"],
                            state["axial"]+state["induced"]-r["induced"]])
        assert np.all(abs(np.array(row["residual"]))<LIMITS)
        loads, errors = reconstruct(root/(name+"-direct"),v,grid,row)
        label = f"flow5 {grid} × {chord}"
        profiles[label] = loads
        y = np.union1d(baseline[:,:2],loads[:,:2])
        delta = np.abs(cumulative(baseline,y)-cumulative(loads,y))
        moment = study.installation.loads([state["thrust"]],launch["cg"])[1][:,1].sum()
        out = dict(speed_ms=v,grid=[grid,chord],avl_induced_n=state["induced"],profile_n=state["profile"],
                   flow_induced_n=r["induced"],change_pct=100*row["induced_delta"]/state["induced"],
                   alpha_delta_deg=row["angle_delta"],lift_error_n=row["lift_error"],
                   residuals=row["residual"],closure_error_n=errors.tolist(),
                   max_cumulative_difference_pp=100*delta.max(),location_m=y[delta.argmax()],
                   hypothetical_flow_pitch_residual_nm=moment+r["cm"]*.5*rho*v*v*float(plane.s_ref*plane.c_ref),
                   seconds=row["sweep"]["elapsed_s"]+row["direct"]["elapsed_s"])
        if grid==48:
            assert abs(neutral["alpha"]-r["alpha"])<1e-4
            assert abs(tight["lift_error"])<.015
            out.update(tight_induced_n=tight["direct"]["samples"][0]["induced"],
                       deflection_effect_n=r["lift"]-neutral["lift"])
            assert out["deflection_effect_n"]*state["pitch"]>0
        results.append(out)
    for (label,rows),color,style in zip(profiles.items(),["#17385c","#b15b22","#008477"],["-","--","-"]):
        assert abs(rows[0,0])<1e-8 and np.allclose(rows[1:,0],rows[:-1,1])
        width = rows[:,1]-rows[:,0]
        ax.stairs(rows[:,2]/width,1000*np.r_[rows[0,0],rows[:,1]],baseline=None,
                  label=label,color=color,lw=1.65,linestyle=style)
        for x in rows:
            records.append([v,label,*x[:3],x[3] if len(x)>3 else ""])
    ax.set_title(f"{v} m/s   ·   "+("Steady 15° climb" if v!=12 else "Level cruise"),loc="left",fontsize=11)
    ax.axvspan(239.46,453.17,color="#eff4fa",zorder=-2)
    ax.axvspan(473.708,642,color="#f3f1eb",zorder=-2)
    ax.grid(axis="y",alpha=.22)
    ax.spines[["top","right"]].set_visible(False)
    ax.set_ylabel("Lift (N/m)")
    ax.set_xlim(0,645)
axes[0].legend(ncol=3,loc="upper right",frameon=False,fontsize=9)
axes[-1].set_xlabel("Projected distance from centreline (mm)")
fig.suptitle("B19   /   Right half-wing loading at matched aircraft lift",x=.08,ha="left",weight="bold")
fig.text(.08,.02,"Blue shading marks the elevon. Beige marks the tip blend and fin. Each step spans one native strip.",fontsize=9)
fig.tight_layout(rect=[.01,.045,1,.98])
fig.savefig(root/"loading.png",dpi=155)
with (root/"loading.csv").open("w") as file:
    writer = csv.writer(file)
    writer.writerow(["speed_ms","method","left_m","right_m","lift_n","flow_induced_n"])
    writer.writerows(records)
(root/"results.json").write_text(json.dumps(results,indent=2)+"\n")
for r in results:
    print(" ".join(f"{k}={x:.6g}" for k,x in r.items() if isinstance(x,(int,float))))
