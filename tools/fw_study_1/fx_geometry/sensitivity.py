"""Run the locked FX geometry perturbations and compare only matched observations."""

from time import perf_counter

START = perf_counter()

from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import argparse
import gzip
import hashlib
import json
from pathlib import Path

from tools.fw_study_1.fx.run import MEASUREMENTS, NATIVE, memory_peak_mib, peak_comparisons, replay, score, write_rows
from tools.fw_study_1.fx_geometry.audit import APPENDIX, CHORD, SPAN

import aerosandbox as asb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.integrate import trapezoid

from common import Geometry, NU, json_ready
from polars import PolarTable
from tools.aero29.baseline.solvers import run_ll
from tools.aero29.companion.native import ATMOSPHERE


VARIANTS = {
    "baseline": ("baseline", 0., 0.), "thickness-minus": ("process", -1., 0.),
    "thickness-plus": ("process", 1., 0.), "camber-minus": ("process", 0., -1.),
    "camber-plus": ("process", 0., 1.), "combined-mm": ("process", -.5, -.5),
    "combined-mp": ("process", -.5, .5), "combined-pm": ("process", .5, -.5),
    "combined-pp": ("process", .5, .5), "TE-text-opening": ("hypothesis", 0., 0.),
    "tip-corner-relief": ("exploratory",0.,0.), "historical-six-sevenths": ("scale",0.,0.),
}
PROCESS_LIMIT = .127 / 1000
EXPECTED = (OSError, ValueError, RuntimeError, FloatingPointError, np.linalg.LinAlgError)


def geometry_for(variant):
    profile=np.loadtxt(APPENDIX,delimiter=",",skiprows=1)
    nominal = profile.copy()
    family, thickness, camber=VARIANTS[variant]
    scale=6/7 if family=="scale" else 1.
    chord=CHORD*scale
    span=SPAN*scale
    stations=np.array([0.,.97,1.]) if variant=="tip-corner-relief" else np.array([0.,1.])
    # The ramp is linear within the last 3% of semispan. The nominal
    # quarter chord and global reference dimensions do not move.
    contraction=.10*np.clip((stations-.97)/.03,0.,1.) if variant=="tip-corner-relief" else np.zeros(2)
    chords=chord*(1.-contraction)
    le=np.column_stack([chord*contraction/4,stations*span/2,np.zeros_like(stations)])
    te=le+np.column_stack([chords,np.zeros_like(stations),np.zeros_like(stations)])
    if family=="process":
        nose=int(np.argmin(profile[:,0]))
        sign=np.where(np.arange(len(profile)) < nose,1.,-1.)
        profile[:,1]+=PROCESS_LIMIT/CHORD*(camber+thickness*sign)*np.sin(np.pi*np.clip(profile[:,0],0,1))**2
        if abs(profile-nominal).max()*CHORD > PROCESS_LIMIT + 1e-12:
            raise ValueError("Combined perturbation exceeds the locked process-sized envelope")
    if variant=="TE-text-opening":
        old_gap=profile[0,1]-profile[-1,1]
        change=.020*.0254/CHORD-old_gap
        blend=np.clip((profile[:,0]-.8)/(.998715-.8),0.,1.)
        sign=np.where(np.arange(len(profile)) < int(np.argmin(profile[:,0])), 1.,-1.)
        profile[:,1]+=sign*(change/2)*blend*blend*(3-2*blend)
        if not np.isclose((profile[0,1]-profile[-1,1])*CHORD,.020*.0254,atol=1e-12):
            raise ValueError("Expected the text TE opening")
    profiles=np.repeat(profile[None,:,:],len(stations),axis=0)
    geo=Geometry(f"FX-{variant}",le,te,chords,np.zeros_like(stations),profiles,chord*span,chord,span,
                 hashlib.sha256(profile.tobytes()).hexdigest(),raw_qc=le+.25*(te-le))
    marks={"name":variant,"family":family,"displaced_ordinate_max_mm":float(abs(profile-nominal).max()*CHORD*1000),
           "planform_area_m2":float(2*trapezoid(chords,x=le[:,1])),"reference_area_m2":geo.area,
           "reference_chord_m":geo.mac,"reference_span_m":geo.b_ref,"pitch_datum_x_m":float(geo.mac/4),
           "stations_xyz_m":le.tolist(),"section_points":profile.tolist()}
    return geo,marks


def ll_states(geo, variant, raw_file):
    """Keep archived LL strip count for the unchanged two-station planform."""
    if len(geo.le) != 2:
        return [], "Native LL uses a fixed subdivision per geometry interval. Extra tip anchors would increase panel count."
    xsecs=[asb.WingXSec(xyz_le=x,chord=c,airfoil=asb.Airfoil("FX",coordinates=p))
           for x,c,p in zip(geo.le,geo.chord,geo.profiles,strict=True)]
    plane=asb.Airplane(wings=[asb.Wing(symmetric=True,xsecs=xsecs)],s_ref=geo.area,c_ref=geo.mac,b_ref=geo.b_ref)
    rows=[]
    with gzip.open(raw_file,"wt",encoding="utf-8",compresslevel=5) as raw:
        for reynolds in score.REYNOLDS:
            speed=reynolds*ATMOSPHERE.mu/(ATMOSPHERE.rho*geo.mac)
            for alpha in score.ANGLES:
                start=perf_counter()
                row=dict(case=f"Ananda-{reynolds}",solver="LL",configuration=variant,reynolds=reynolds,
                         alpha_deg=alpha,model_branch="independent",CD_prediction_kind="total",speed_m_s=speed,
                         s_ref_m2=geo.area,c_ref_m=geo.mac,b_ref_m=geo.b_ref,x_ref_m=geo.mac/4,half_panels=32,
                         initialization="independent",CL=None,CD=None,Cm=None)
                strips={}
                try:
                    computed=run_ll(plane,ATMOSPHERE,speed,alpha,0.,[geo.mac/4,0.,0.],spanwise=32)
                    row.update({k:computed.summary[k] for k in ("CL","CD","Cm","closure_N")})
                    row["status"]="ok"
                    strips=computed.strips
                except EXPECTED as error:
                    row.update(status="failed",reason=f"{type(error).__name__}: {error}")
                row["elapsed_s"]=perf_counter()-start
                raw.write(json.dumps({"case":row,"strips":strips},default=json_ready)+"\n")
                rows.append(row)
    return rows,None


def run_variant(job):
    out, variant, baseline=job
    folder=out/variant
    folder.mkdir()
    start=perf_counter()
    geometry,shape=geometry_for(variant)
    preparation=perf_counter()-start
    table_start=perf_counter()
    if variant=="baseline":
        # This is the same 69-point contour and identical reference geometry.
        # The cold main VSM replay is the locked baseline, and is kept byte for byte.
        vsm=pd.read_csv(baseline).assign(configuration="baseline")
        vsm.to_csv(folder/"vsm.csv",index=False)
        table_s=0.
        batches=[]
    else:
        table=PolarTable(geometry)
        table_s=perf_counter()-table_start
        points,batches=replay(geometry,table,folder/"vsm-raw.jsonl.gz",configuration=variant)
        write_rows(folder/"vsm.csv",points)
    ll_start=perf_counter()
    if variant=="baseline":
        native=pd.read_csv(NATIVE)
        native[native.solver.eq("LL")].assign(configuration="baseline").to_csv(folder/"ll.csv",index=False)
        limitation=None
    else:
        ll,limitation=ll_states(geometry,variant,folder/"ll-raw.jsonl.gz")
        if ll:
            write_rows(folder/"ll.csv",ll)
    item=dict(geometry=shape,geometry_preparation_s=preparation,polar_preparation_s=table_s,
              total_wall_s=perf_counter()-start,vsm_batches=batches,ll_wall_s=perf_counter()-ll_start,
              ll_limitation=limitation,AVL_limitation="New variants require the original archived AVL executable and extraction path.",
              process_peak_mib=memory_peak_mib())
    (folder/"provenance.json").write_text(json.dumps(item,indent=2)+"\n",encoding="utf-8")
    print(variant, f"{item['total_wall_s']:.1f} s",flush=True)
    return item


def reduce(out, names, avl_out=None):
    observed=pd.read_csv(MEASUREMENTS)
    names=[name for name in names if name!="historical-six-sevenths"]
    inputs = [path for name in names for path in sorted((out/name).glob("*.csv"))]
    if avl_out:
        inputs.extend(avl_out/f"{name}-avl.csv" for name in names)
    predictions = score.read_predictions(inputs)
    if not avl_out:
        archived_avl = pd.read_csv(NATIVE).query("solver=='AVL'").assign(configuration="baseline")
        predictions = pd.concat([predictions,archived_avl],ignore_index=True)
    points,_=score.points_and_peaks(observed,predictions)
    peaks=peak_comparisons(observed,predictions)
    peaks.to_csv(out/"geom-peaks.csv",index=False)
    for solver in ("vsm","ll","avl") if avl_out else ("vsm","ll"):
        fields=["CL","CD","Cm"]
        keys=["reynolds","model_branch","alpha_deg"]
        trial_path = avl_out/"historical-six-sevenths-avl.csv" if solver=="avl" else out/"historical-six-sevenths"/f"{solver}.csv"
        baseline_path = avl_out/"baseline-avl.csv" if solver=="avl" else out/"baseline"/f"{solver}.csv"
        trial=pd.read_csv(trial_path)
        baseline=pd.read_csv(baseline_path)
        scaled=trial[keys+fields+["status"]].merge(baseline[keys+fields+["status"]],on=keys,
                                                    suffixes=("_scaled","_true_size"),validate="one_to_one")
        for field in fields:
            scaled[f"delta_{field}_scaled_minus_true_size"]=scaled[f"{field}_scaled"]-scaled[f"{field}_true_size"]
        scaled.to_csv(out/f"historical-size-{solver}-comparison.csv",index=False)
    scores,paired=score.summarize(points)
    scores.to_csv(out/"geom-scores.csv",index=False)
    paired.to_csv(out/"geom-paired-errors.csv",index=False)
    fixed=points[points.reference_branch.isin(score.BRANCHES)].copy()
    keys=["solver","reynolds","reference_branch","alpha_deg","phase","comparison","quantity"]
    reference=fixed[fixed.configuration.eq("baseline")][keys+["prediction","error","status"]]
    reference=reference.rename(columns={"prediction":"baseline_prediction","error":"baseline_error",
                                        "status":"baseline_status"})
    joined=fixed.merge(reference,on=keys,how="left",validate="many_to_one")
    joined["prediction_delta"]=joined.prediction-joined.baseline_prediction
    joined["variant_family"]=joined.configuration.map({key:value[0] for key,value in VARIANTS.items()})
    joined.to_csv(out/"geom-point-residuals.csv",index=False)
    ranges=[]
    for group, rows in joined.groupby(keys,sort=False):
        case=dict(zip(keys,group,strict=True))
        baseline=rows.baseline_error.iloc[0]
        for family, selections in (("process", ("baseline","process")), ("hypothesis",("baseline","hypothesis")),
                                   ("exploratory",("baseline","exploratory"))):
            subset=rows[rows.variant_family.isin(selections)]
            errors=subset.error.where(subset.baseline_error.notna()).dropna()
            attempted=len(subset)-1
            supported=max(0,len(errors)-1)
            if not np.isfinite(baseline) or supported<=0:
                outcome="unresolved"
            elif errors.min()<=0<=errors.max():
                outcome="range spans observation"
            elif errors.abs().min() < abs(baseline):
                outcome="range covers part of discrepancy"
            else:
                outcome="no tested reduction"
            ranges.append(dict(case,family=family,baseline_error=baseline,
                               residual_min=errors.min(),residual_max=errors.max(),supported=supported,
                               attempted=max(0,attempted),outcome=outcome,
                               digitization_coefficient_abs=.002 if case["quantity"]=="CL" else .001,
                               full_test_uncertainty="unresolved for these points"))
    result=pd.DataFrame(ranges)
    result.to_csv(out/"geom-residual-ranges.csv",index=False)
    figure,axes=plt.subplots(2,2,figsize=(10.4,7.4),sharex=True,layout="constrained")
    for re,axs in zip(score.REYNOLDS,axes,strict=True):
        for branch,axis in zip(score.BRANCHES,axs,strict=True):
            for solver,color in (("VSM","#075f8a"),("LL","#a24626"),("AVL","#754f97")):
                series=result[(result.solver==solver) & (result.reynolds==re) & (result.reference_branch==branch) &
                              (result.quantity=="CL") & (result.family=="process")].sort_values("alpha_deg")
                axis.plot(series.alpha_deg,series.baseline_error,".-",color=color,label=f"{solver} baseline")
                valid=series.supported.gt(0)
                axis.fill_between(series.alpha_deg,series.residual_min.where(valid),series.residual_max.where(valid),
                                  color=color,alpha=.19,label=f"{solver} geometry range")
            axis.axhline(0.,color="#343434",linestyle="--",linewidth=.8)
            axis.set(title=f"Re {re:,}, {branch}",xlabel="Incidence (deg)",ylabel="CL prediction minus tunnel")
            axis.grid(alpha=.2)
    axes[0,0].legend(frameon=False,fontsize=8,ncol=2)
    figure.savefig(out/"geom-residuals.png",dpi=160)
    plt.close(figure)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--baseline",type=Path,required=True)
    parser.add_argument("--workers",type=int,choices=range(1,6),default=4)
    args=parser.parse_args()
    candidates=list(VARIANTS)
    args.output.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        metadata=list(pool.map(run_variant,((args.output,name,args.baseline) for name in candidates)))
    elapsed=perf_counter()-START
    reduce(args.output,candidates)
    summary=dict(workers=args.workers,threads_per_worker=1,wall_with_workers_and_preparation_s=elapsed,
                 total_wall_s=perf_counter()-START,process_peak_mib=memory_peak_mib(),
                 max_single_worker_peak_mib=max(row["process_peak_mib"] for row in metadata),
                 separate_historical_scale="historical-six-sevenths",baseline_sha256=hashlib.sha256(args.baseline.read_bytes()).hexdigest())
    (args.output/"timing.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
