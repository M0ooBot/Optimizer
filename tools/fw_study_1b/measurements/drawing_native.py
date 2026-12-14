"""Separate nominal-reference S8036 drawing stress test using frozen raster corners."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter

from tools.fw_study_1b.compare.core import write_csv
from .reduce import REGIME, csv_rows
from .s8036_native import LEGACY, TAPERS, avl_run, check_binary, ll_run, setup


DRAWING=LEGACY/"figure2-planform-comparison.csv"


def fixture(taper, variant):
    if variant!="drawing":
        raise ValueError("Only the predeclared drawing stress test belongs to this batch")
    plane, air, mean, source = setup(taper,"nominal")
    rows=[row for row in csv_rows(DRAWING) if float(row["taper"])==taper]
    if len(rows)!=1:
        raise ValueError(f"One frozen raster drawing row required for taper {taper:g}")
    data=rows[0]
    root,tip=plane.wings[0].xsecs
    root.chord=float(data["drawing_root_chord_mm"])/1000.
    tip.chord=float(data["drawing_tip_chord_mm"])/1000.
    root.xyz_le[0]=-.25*root.chord
    qc=float(data["drawing_tip_quarter_chord_x_mm"])/1000.
    tip.xyz_le[0]=qc-.25*tip.chord
    source=dict(source,drawing_record=data,reference_area_fixed_m2=plane.s_ref,
                reference_mac_fixed_m=plane.c_ref,reference_span_fixed_m=plane.b_ref,
                fixed_mean_reynolds_chord_m=mean,drawing_scope="illustrative stress test only")
    return plane,air,mean,source


def preflight(out):
    checks=[]
    for taper in TAPERS:
        nominal,*_=setup(taper,"nominal")
        model,*_=fixture(taper,"drawing")
        root,tip=model.wings[0].xsecs
        if (model.s_ref,model.c_ref,model.b_ref)!=(nominal.s_ref,nominal.c_ref,nominal.b_ref):
            raise ValueError("Frozen drawing comparator changed coefficient references")
        checks.append(dict(taper=taper, root_chord_m=root.chord,tip_chord_m=tip.chord,
                           tip_quarter_chord_x_m=tip.xyz_le[0]+.25*tip.chord,planform_area_m2=.5*(root.chord+tip.chord)*model.b_ref,
                           reference_area_m2=model.s_ref,reference_span_m=model.b_ref,reference_mac_m=model.c_ref))
    write_csv(out/"drawing-geometry-check.csv",checks)


def run(job):
    solver,taper,out,args=job
    if solver=="LL":
        return ll_run(taper,"drawing",out,angles=REGIME,fixture=fixture)
    shell=[str(args.wsl),"--distribution",args.distribution] if args.wsl else []
    return avl_run(taper,"drawing",out,shell,args.avl,angles=REGIME,fixture=fixture)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--wsl",type=Path)
    parser.add_argument("--distribution",default="Ubuntu")
    parser.add_argument("--avl")
    parser.add_argument("--workers",type=int,choices=range(1,6),default=3)
    parser.add_argument("--geometry-only",action="store_true")
    args=parser.parse_args()
    started=perf_counter()
    args.output.mkdir(parents=True,exist_ok=False)
    preflight(args.output)
    if args.geometry_only:
        return
    if not args.avl:
        parser.error("--avl is required to execute the native stress tests")
    shell=[str(args.wsl),"--distribution",args.distribution] if args.wsl else []
    digest=check_binary(shell,args.avl)
    jobs=[(method,taper,args.output,args) for method in ("AVL","LL") for taper in TAPERS]
    with ProcessPoolExecutor(max_workers=args.workers) as workers:
        results=list(workers.map(run,jobs))
    write_csv(args.output/"drawing-native.csv",[row for rows,_ in results for row in rows])
    meta=dict(avl_sha256=digest,workers=args.workers,math_threads=1,elapsed_s=perf_counter()-started,
              workers_peak_scope="Windows processes exclude Linux AVL process",
              versions={name:version(name) for name in ("aerosandbox","neuralfoil","numpy","scipy")},
              batches=[details for _,details in results])
    (args.output/"drawing-native-timing.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
