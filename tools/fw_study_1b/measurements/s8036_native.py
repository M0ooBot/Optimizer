"""Matched native lifting-line and AVL calculations for the S8036 taper series."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import gzip
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

from tools.fw_study_1.fx.run import json_ready, memory_peak_mib
from tools.fw_study_1.fx_geometry.avl_wsl import AVL_SHA, localize_airfoil_paths
from tools.aero29.baseline import solvers
from planeopt.atmosphere import Atmosphere
from common import NU

import aerosandbox as asb
import numpy as np

from tools.fw_study_1b.compare.core import ROOT, FROZEN, RULES, write_csv


LEGACY = ROOT / "docs/studies/fw-study-1/taper"
ANGLES = tuple(range(-4, 21, 2))
TAPERS = tuple(RULES["s8036_numerical_screen"]["tapers"])
REYNOLDS = tuple(RULES["s8036_numerical_screen"]["reynolds_mean_chord"])
GEOMETRIES = ("nominal", "printed_AR")
EXPECTED = (OSError, ValueError, RuntimeError, FloatingPointError, np.linalg.LinAlgError, subprocess.SubprocessError)


def setup(taper, geometry_variant):
    source = json.loads((LEGACY/"geometry.json").read_text(encoding="utf-8"))
    assumption = source["assumptions"]
    semispan = assumption["reflection_plane_semispan_m"]
    mean = assumption["reynolds_chord_m"]
    contour = np.asarray(source["section_data"]["uiuc_coordinates"])
    geometric_mean = mean if geometry_variant == "nominal" else 2*semispan/5.56
    chord_root = 2*geometric_mean/(1+taper)
    chord_tip = taper*chord_root
    nominal_root = 2*mean/(1+taper)
    mac = 2*nominal_root/3*(1+taper+taper*taper)/(1+taper)
    foil = asb.Airfoil("UIUC S8036", coordinates=contour)
    xsecs = [asb.WingXSec(xyz_le=[-.25*chord,y,0.], chord=chord, airfoil=foil)
             for y,chord in ((0.,chord_root),(semispan,chord_tip))]
    wing = asb.Wing(name=f"S8036 taper {taper:g}", symmetric=True, xsecs=xsecs)
    plane = asb.Airplane(name=wing.name, wings=[wing], s_ref=2*semispan*mean, c_ref=mac, b_ref=2*semispan)
    atmosphere = json.loads(FROZEN.read_text(encoding="utf-8"))["issue_baseline"]["atmosphere"]
    air = Atmosphere.from_pressure_temperature(atmosphere["pressure_pa"], atmosphere["temperature_k"])
    return plane, air, mean, source["source"]


def common_row(solver, taper, variant, re, alpha, plane, speed):
    return dict(solver=solver, taper=taper, reynolds_mean_chord=re, alpha_deg=alpha, model_branch="independent",
                speed_ms=speed, s_ref_m2=plane.s_ref, c_ref_m=plane.c_ref, b_ref_m=plane.b_ref,
                moment_datum_x_m=0., density_basis="Study 1 VSM warm atmosphere",
                geometry_variant=variant, case_kind="S8036 retrospective", observed_quantity="CL only")


def ll_run(taper, variant, output, *, angles=ANGLES, fixture=setup):
    started = perf_counter()
    plane, air, mean, source = fixture(taper,variant)
    prepared = perf_counter() - started
    rows = []
    with gzip.open(output/f"ll-taper-{taper:g}-{variant}.jsonl.gz","wt",encoding="utf-8",compresslevel=5) as raw:
        for re in REYNOLDS:
            speed = re*NU/mean
            for alpha in angles:
                state_start = perf_counter()
                row = common_row("LL",taper,variant,re,alpha,plane,speed)
                strips = {}
                try:
                    result = solvers.run_ll(plane,air,speed,alpha,0.,(0.,0.,0.),spanwise=32)
                    row.update(status="ok", confidence_screen="not_supplied_by_native_LL", normalized_solution_reused=False,
                               **{name:result.summary[name] for name in ("CL","CD","Cm","closure_N","strip_count")})
                    strips = result.strips
                except EXPECTED as error:
                    row.update(status="failed", reason=f"{type(error).__name__}: {error}")
                row["wall_s"] = perf_counter()-state_start
                rows.append(row)
                raw.write(json.dumps({"case":row,"strips":strips},default=json_ready,allow_nan=False)+"\n")
    return rows, dict(solver="LL",taper=taper,geometry_variant=variant,preparation_s=prepared,wall_s=perf_counter()-started,
                      worker_peak_mib=memory_peak_mib(),attempted=len(rows),geometry=source)


def avl_run(taper, variant, output, shell, binary, *, angles=ANGLES, fixture=setup):
    started = perf_counter()
    plane, air, mean, source = fixture(taper,variant)
    prepared = perf_counter() - started
    actual_speed = REYNOLDS[0]*NU/mean
    rows = []
    with TemporaryDirectory(prefix="study1b-s8036-avl-") as temp:
        deck = Path(temp)/"avl"
        failure = None
        results = []
        try:
            if shell:
                solved = Path(shell[0])
                def run_wsl(argv, *, input, text, cwd, stdout, stderr, timeout, check):
                    localize_airfoil_paths(cwd/argv[1])
                    result = subprocess.run([*shell,"--cd",str(cwd),"--exec",binary,argv[1]],
                                            input=input.encode("ascii"),cwd=cwd,stdout=stdout,stderr=stderr,
                                            timeout=timeout,check=check)
                    stdout.flush()
                    if "Airfoil file not found" in Path(stdout.name).read_text(encoding="utf-8",errors="replace"):
                        raise ValueError("Native AVL refused an AFIL input")
                    return result
                proxy = SimpleNamespace(run=run_wsl,STDOUT=subprocess.STDOUT)
            else:
                solved = Path(binary)
                proxy = subprocess
            with patch.object(solvers,"subprocess",proxy):
                results = solvers.run_avl(None,plane,air,actual_speed,angles,0.,(0.,0.,0.),solved,deck,
                                          chordwise=12,spanwise=96)
            if len(results) != len(angles) or any(r.summary["strip_count"] != 192 for r in results):
                raise ValueError(f"Expected {len(angles)} normalized native AVL results, each with 192 strip rows")
        except EXPECTED as error:
            failure=f"{type(error).__name__}: {error}"
        with tarfile.open(output/f"avl-taper-{taper:g}-{variant}.tar.gz","w:gz") as archive:
            for item in sorted(deck.glob("*")):
                archive.add(item,arcname=item.name)
    for re in REYNOLDS:
        for i,alpha in enumerate(angles):
            row = common_row("AVL",taper,variant,re,alpha,plane,re*NU/mean)
            row.update(zero_mach=True,normalized_solution_actual_reynolds=REYNOLDS[0],
                       normalized_solution_reused=re!=REYNOLDS[0],confidence_screen="not_applicable_inviscid")
            if failure:
                row.update(status="failed",reason=failure)
            else:
                value = results[i].summary
                row.update(status="ok",**{key:value[key] for key in ("CL","CD","Cm","closure_N","strip_count")})
            rows.append(row)
    return rows, dict(solver="AVL",taper=taper,geometry_variant=variant,preparation_s=prepared,wall_s=perf_counter()-started,
                      worker_peak_mib=memory_peak_mib(),attempted=len(angles),geometry=source,failure=failure)


def run_case(job):
    mode,taper,variant,output,shell,binary=job
    if mode == "LL":
        rows, meta = ll_run(taper,variant,output)
    else:
        rows, meta = avl_run(taper,variant,output,shell,binary)
    print(f"{mode} taper {taper:g} {variant}: {meta['attempted']} attempted in {meta['wall_s']:.1f} s",flush=True)
    return rows,meta


def check_binary(shell, binary):
    if shell:
        digest = subprocess.check_output([*shell,"--exec","sha256sum",binary],text=True).split()[0]
    else:
        import hashlib
        with Path(binary).open("rb") as stream:
            digest = hashlib.file_digest(stream,"sha256").hexdigest()
    if digest != AVL_SHA:
        raise ValueError(f"Expected the original AVL SHA-256 {AVL_SHA}, got {digest}")
    return digest


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--wsl",type=Path)
    parser.add_argument("--distribution",default="Ubuntu")
    parser.add_argument("--avl",required=True)
    parser.add_argument("--workers",type=int,choices=range(1,6),default=4)
    args = parser.parse_args()
    begin = perf_counter()
    shell = [str(args.wsl),"--distribution",args.distribution] if args.wsl else []
    digest = check_binary(shell,args.avl)
    args.output.mkdir(parents=True,exist_ok=False)
    result = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for geometry in GEOMETRIES:
            jobs = [(solver,taper,geometry,args.output,shell,args.avl)
                    for solver in ("AVL","LL") for taper in TAPERS]
            result.extend(pool.map(run_case,jobs))
    write_csv(args.output/"native-s8036.csv", [row for rows,_ in result for row in rows])
    meta = dict(avl_sha256=digest,avl_build="stock 3.52",workers=args.workers,math_threads=1,
                memory_scope="Windows worker RSS excludes AVL process in WSL",wall_s=perf_counter()-begin,
                versions={package:version(package) for package in ("aerosandbox","neuralfoil","numpy","scipy")},
                cases=[details for _,details in result])
    (args.output/"native-s8036-timing.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
