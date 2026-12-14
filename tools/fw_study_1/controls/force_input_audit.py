"""Replay the CG reconstruction discrepancy using the pinned force-law inputs."""

import argparse
import gzip
from pathlib import Path

from tools.fw_study_1.controls.run import CG, CRUISE_ANGLES, Ledger, REF
from tools.aero29.baseline.freeze import BUNDLE

from common import b19_geometry
from polars import PolarTable

from .probe import MOMENT_CLOSURE_NM, MomentProbe, SignedTable

import pandas as pd


def run(frozen, original, out):
    states=pd.read_csv(original)
    bare=b19_geometry(frozen/BUNDLE)
    finned=b19_geometry(frozen/BUNDLE,finned=True)
    worst=states.loc[states.cg_reconstruction_error_nm.idxmax()]
    with gzip.open(out/"force-input-regression-raw.jsonl.gz","wt",encoding="utf-8") as raw:
        ledger=Ledger(raw)
        for label, geometry, command in (
            ("bare-neutral-cold",bare,0.),
            ("finned-neutral-cold",finned,0.),
            ("finned-archive-command-cold",finned,REF["deflection_deg"]),
        ):
            probe=MomentProbe(geometry,PolarTable(geometry,command),32,CG)
            for alpha in CRUISE_ANGLES:
                row,_=ledger.sample(probe,label,12.,alpha,command,command,previous=True)
        table=SignedTable(finned)
        probe=MomentProbe(finned,table,int(worst.half_panels),CG)
        ledger.sample(probe,worst.label,worst.speed_ms,worst.alpha_deg,worst.left_deg,worst.right_deg)
        probe=MomentProbe(finned,table,32,CG)
        for left,right in ((5.,-5.),(-5.,5.)):
            ledger.sample(probe,"sign-finned-effective",12.,4.,left,right)
    fitted=pd.DataFrame(ledger.rows)
    keys=["label","speed_ms","half_panels","alpha_deg","left_deg","right_deg"]

    fields=["cg_reconstruction_error_nm","numerically_screened","final_polar_screen_passes",
            "final_panels_outside_table","section_confidence_min","roll_nm","pitch_nm"]
    # Round operating keys only so CSV roundoff cannot make a matched case look missing.
    for table in (states,fitted):
        for key in keys[1:]:
            table[key]=table[key].round(9)
    compared=fitted.merge(states[keys+fields],on=keys,how="left",validate="one_to_one",suffixes=("", "_original"))
    compared["independent_CG_audit_near_or_exceeds_threshold"]=compared.cg_reconstruction_error_nm>=MOMENT_CLOSURE_NM/2
    if len(compared)!=12 or compared.numerically_screened_original.isna().any():
        raise AssertionError("Regression cases did not all match the original sweep")
    if (
            compared.cg_reconstruction_using_force_inputs_nm.max()>=MOMENT_CLOSURE_NM or
            compared.numerically_screened.ne(compared.numerically_screened_original).any() or
            compared.final_polar_screen_passes.ne(compared.final_polar_screen_passes_original).any() or
            compared.final_panels_outside_table.ne(compared.final_panels_outside_table_original).any()):
        raise AssertionError("Force-based ledger does not close or the coverage verdict changed")
    if not compared.independent_CG_audit_near_or_exceeds_threshold.any():
        raise AssertionError("Missing the expected final gamma reconstruction discrepancy")
    compared.to_csv(out/"force-input-regression.csv",index=False)
    print(compared[["label","speed_ms","alpha_deg","cg_reconstruction_error_nm","cg_reconstruction_using_force_inputs_nm",
                    "final_polar_screen_passes"]].to_string(index=False))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen",type=Path,required=True)
    parser.add_argument("--original",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    run(args.frozen,args.original,args.output)


if __name__=="__main__":
    main()
