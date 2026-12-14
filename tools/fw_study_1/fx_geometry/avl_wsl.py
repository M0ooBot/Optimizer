"""Replay FX geometry variants through the original AVL binary in WSL."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import subprocess
import tarfile
from time import perf_counter
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from .sensitivity import VARIANTS, geometry_for, reduce
from tools.fw_study_1.fx.run import NATIVE, memory_peak_mib, score
from tools.aero29.baseline import solvers
from tools.aero29.companion.native import ATMOSPHERE

import aerosandbox as asb
import numpy as np
import pandas as pd


AVL_SHA="fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
ANGLES=score.ANGLES
REYNOLDS=score.REYNOLDS
EXPECTED=(OSError,ValueError,RuntimeError,subprocess.SubprocessError)


def localize_airfoil_paths(deck):
    original = deck.read_text(encoding="utf-8")
    portable = original.replace(str(deck) + ".af", deck.name + ".af")
    lines = [line.strip() for line in portable.splitlines()]
    airfoils = [lines[i+1] for i,line in enumerate(lines) if line == "AFIL"]
    if not airfoils or not all(Path(name).name == name and (deck.parent/name).is_file() for name in airfoils):
        raise ValueError("The WSL bridge requires portable airfoil paths pointing to staged files")
    deck.write_text(portable,encoding="utf-8",newline="\n")


def process(job):
    output, wsl, distribution, binary, variant=job
    start=perf_counter()
    geom, provenance=geometry_for(variant)
    xsecs=[asb.WingXSec(xyz_le=origin,chord=chord,airfoil=asb.Airfoil("FX",coordinates=profile))
           for origin,chord,profile in zip(geom.le,geom.chord,geom.profiles,strict=True)]
    plane=asb.Airplane(name=f"Ananda-80000-full-size" if variant=="baseline" else geom.name,
                        wings=[asb.Wing(symmetric=True,xsecs=xsecs)],s_ref=geom.area,c_ref=geom.mac,b_ref=geom.b_ref)
    lowest_speed=REYNOLDS[0]*ATMOSPHERE.mu/(ATMOSPHERE.rho*geom.mac)
    reference=(geom.mac/4,0.,0.)

    def bridge(argv, *, input, text, cwd, stdout, stderr, timeout, check):
        # Keep the stock wrapper's deck, inherited output, input sequence and
        # parser. Only replace the operating system process invocation.
        localize_airfoil_paths(cwd / argv[1])
        result = subprocess.run([str(wsl),"--distribution",distribution,"--cd",str(cwd),"--exec",binary,argv[1]],
                                input=input.encode("ascii"),cwd=cwd,stdout=stdout,stderr=stderr,
                                timeout=timeout,check=check)
        stdout.flush()
        if "Airfoil file not found" in Path(stdout.name).read_text(encoding="utf-8",errors="replace"):
            raise ValueError("Native AVL refused an AFIL input")
        return result

    result=[]
    failure=None
    with TemporaryDirectory(prefix="study1-fx-avl-") as temp:
        path=Path(temp)/"avl"
        try:
            subprocess_proxy=SimpleNamespace(run=bridge,STDOUT=subprocess.STDOUT)
            with patch.object(solvers,"subprocess",subprocess_proxy):
                result=solvers.run_avl(None,plane,ATMOSPHERE,lowest_speed,ANGLES,0.,reference,wsl,path,
                                       chordwise=12,spanwise=96)
        except EXPECTED as error:
            failure=f"{type(error).__name__}: {error}"
        with tarfile.open(output/f"{variant}-avl-raw.tar.gz","w:gz") as archive:
            for file in sorted(path.glob("*")):
                archive.add(file,arcname=file.name)
    rows=[]
    for reynolds in REYNOLDS:
        speed=reynolds*ATMOSPHERE.mu/(ATMOSPHERE.rho*geom.mac)
        for i,alpha in enumerate(ANGLES):
            row=dict(case=f"Ananda-{reynolds}",solver="AVL",configuration=variant,reynolds=reynolds,
                     model_branch="independent",CD_prediction_kind="induced",speed_m_s=speed,s_ref_m2=plane.s_ref,
                     c_ref_m=plane.c_ref,b_ref_m=plane.b_ref,x_ref_m=reference[0],alpha_deg=alpha,zero_mach=True,
                     normalized_solution_actual_reynolds=REYNOLDS[0],normalized_solution_reused=reynolds!=REYNOLDS[0])
            if failure:
                row.update(status="failed",reason=failure,CL=None,CD=None,Cm=None)
            else:
                sample=result[i].summary
                if sample["strip_count"] != 192:
                    raise ValueError(f"Unexpected native panel count for {variant}: {sample['strip_count']}")
                row.update(status="ok",**{qty:sample[qty] for qty in ("CL","CD","Cm","closure_N","strip_count")})
            rows.append(row)
    pd.DataFrame(rows).to_csv(output/f"{variant}-avl.csv",index=False)
    meta=dict(variant=variant,panel_count_per_half=96,chordwise=12,worker_peak_mib=memory_peak_mib(),
              wall_s=perf_counter()-start,failure=failure,geometry=provenance)
    (output/f"{variant}-avl-metadata.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")
    print(f"{variant} AVL completed in {meta['wall_s']:.1f} s"+(f"; {failure}" if failure else ""),flush=True)
    return meta


def parity(output):
    ref=pd.read_csv(NATIVE).query("solver=='AVL'")
    trial=pd.read_csv(output/"baseline-avl.csv")
    ids=["reynolds","alpha_deg"]
    paired=trial.merge(ref[ids+["CL","CD","Cm","status"]],on=ids,validate="one_to_one",suffixes=("", "_archive"))
    if len(paired)!=26 or not paired.status.eq("ok").all():
        raise ValueError("The archived AVL parity sweep did not complete")
    for quantity in ("CL","CD","Cm"):
        paired[f"delta_{quantity}"]=paired[quantity]-paired[f"{quantity}_archive"]
        np.testing.assert_allclose(paired[quantity],paired[f"{quantity}_archive"],rtol=0.,atol=1e-10)
    paired.to_csv(output/"baseline-avl-parity.csv",index=False)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--wsl",type=Path,default=Path("C:/windows/system32/wsl.exe"))
    parser.add_argument("--distribution",default="Ubuntu")
    parser.add_argument("--avl",default="/home/m0obot/.local/bin/avl")
    parser.add_argument("--workers",type=int,choices=range(1,6),default=4)
    parser.add_argument("--join-into",type=Path,help="Rebuild G06 summaries in an existing VSM/LL sensitivity folder")
    args=parser.parse_args()
    start=perf_counter()
    args.output.mkdir(parents=True,exist_ok=False)
    shell=[str(args.wsl),"--distribution",args.distribution,"--exec"]
    avi=subprocess.check_output([*shell,"sha256sum",args.avl],text=True).split()[0]
    if avi!=AVL_SHA:
        raise ValueError(f"Original AVL {AVL_SHA} required, got {avi}")
    job=(args.output,args.wsl,args.distribution,args.avl)
    reference=process((*job,"baseline"))
    parity(args.output)
    requested=[name for name in VARIANTS if name!="baseline"]
    with ProcessPoolExecutor(max_workers=args.workers) as workers:
        trials=list(workers.map(process,((*job,name) for name in requested)))
    result=dict(executable_sha256=avi,executable_version="AVL 3.52 stock",workers=args.workers,math_threads=1,
                wall_s=perf_counter()-start,baseline=reference,trials=trials)
    (args.output/"avl-sensitivity-timing.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    if args.join_into:
        reduce(args.join_into,list(VARIANTS),args.output)


if __name__=="__main__":
    main()
