"""Compare the archived LL16 loading fit with direct probes at its W7 root speed."""

from argparse import ArgumentParser
import json
import os

from .core import DOCS, FROZEN, GRAVITY, finite, rows_from_jsonl, write_csv


FIT = DOCS/"attached/native-a-w7-full.json"
DIRECT = DOCS/"attached/historical/A/v-9.05402512/states.jsonl.gz"
OUT = DOCS/"compare/historical-w7"
PROBE_ANGLES = {0.,4.,8.,12.,14.,16.,18.,20.,22.,24.}


def reduce(fit_path, direct_path, out, *, plots=False):
    estimate=json.loads(fit_path.read_text(encoding="utf-8-sig"))
    legacy_alpha=estimate["linear_load_sample_alpha_deg"]
    legacy_cl=estimate["linear_load_sample_cl"]
    legacy_speed=estimate["linear_load_sample_speed_ms"]
    root_speed=estimate["v_stall_ms"]
    records=[r for r,_ in rows_from_jsonl(direct_path) if r.get("work_stage")=="fixed-incidence" and not r.get("demand_target")]
    if legacy_alpha!=[0.,4.] or len(legacy_cl)!=2:
        raise ValueError("Historical loading fit must use the two original fit angles")
    if len(records)!=len(PROBE_ANGLES) or {r["alpha_deg"] for r in records}!=PROBE_ANGLES:
        raise ValueError("Historical LL16 direct probe roster differs from the retained 0–24 degree probes")
    if any((r["method"],r["dataset"],r["resolution"],r["target_resolution_parameter"])!=
           ("A","B19-historical","primary",16) or abs(r["speed_ms"]-root_speed)>1e-8 or r["w7_eligible"]
           for r in records):
        raise ValueError("Invalid historical LL16 direct root-speed conventions")
    if len({(r["geometry_sha256"],r["rho_kg_m3"],r["s_ref_m2"],r["panels_per_half"]) for r in records})!=1:
        raise ValueError("Historical LL16 direct probe geometry, atmosphere, area or resolution varies")
    reference=records[0]
    baseline=json.loads(FROZEN.read_text(encoding="utf-8"))
    weight=baseline["issue_baseline"]["mass_kg"]*GRAVITY
    target=2*weight/(reference["rho_kg_m3"]*root_speed**2*reference["s_ref_m2"])
    if abs(target-estimate["cl_at_first_section_stall"])>1e-5:
        raise ValueError("The archived fitted requirement and reconstructed weight demand disagree")
    fit=[dict(series="fit_sample",speed_ms=legacy_speed,alpha_deg=a,aircraft_cl=cl)
         for a,cl in zip(legacy_alpha,legacy_cl,strict=True)]
    finished=sorted(records,key=lambda row:row["alpha_deg"])
    direct=[dict(series="direct_probe",speed_ms=row["speed_ms"],alpha_deg=row["alpha_deg"],
                 aircraft_cl=finite(row.get("aircraft_cl")),lift_n=finite(row.get("lift_n")),
                 numerical_state_valid=row["numerical_state_valid"],
                 local_attached_screen_pass=row["attached_domain_supported"],
                 status=row.get("attached_reason") or row.get("failure_reason"),record_id=row["record_id"],
                 decision_eligible=False)
            for row in finished]
    largest=max((r for r in direct if r["numerical_state_valid"] and r["aircraft_cl"] is not None),
                key=lambda row:row["aircraft_cl"])
    largest["largest_sampled_direct_cl"]=True
    slope=(legacy_cl[1]-legacy_cl[0])/(legacy_alpha[1]-legacy_alpha[0])
    edge=direct[-1]["alpha_deg"]
    extension=[dict(series="fit_extrapolation",speed_ms=legacy_speed,alpha_deg=a,
                    aircraft_cl=legacy_cl[1]+slope*(a-legacy_alpha[1]),status="extrapolated_fit")
               for a in (legacy_alpha[1],edge)]
    demand=dict(series="weight_demand",speed_ms=root_speed,aircraft_cl=target,lift_n=weight)
    out.mkdir(parents=True,exist_ok=True)
    write_csv(out/"ll16-w7-direct.csv",[*fit,*extension,*direct,demand])
    if plots:
        plot(out,fit,extension,direct,largest,demand)


def plot(out,fit,extension,direct,largest,demand):
    os.environ.setdefault("MPLBACKEND","Agg")
    from matplotlib import pyplot as plt

    figure,axis=plt.subplots(figsize=(10.1,5.7),layout="constrained")
    fit_color="#49689b"
    direct_color="#a44e24"
    xs=[r["alpha_deg"] for r in fit]
    ys=[r["aircraft_cl"] for r in fit]
    axis.axvspan(min(xs),max(xs),color=fit_color,alpha=.09)
    axis.plot(xs,ys,color=fit_color,marker="s",linewidth=2,
              label=f"0–4° fit samples at {fit[0]['speed_ms']:.3f} m/s",zorder=3)
    axis.plot([r["alpha_deg"] for r in extension],[r["aircraft_cl"] for r in extension],
              color=fit_color,linestyle="--",linewidth=1.5,label="Legacy linear extrapolation")
    valid=[r for r in direct if r["numerical_state_valid"] and r["aircraft_cl"] is not None]
    for key,label,face in ((True,"Direct probe passes pointwise screen",direct_color),
                           (False,"Direct probe has unresolved attachment","white")):
        subset=[r for r in valid if bool(r["local_attached_screen_pass"])==key]
        axis.scatter([r["alpha_deg"] for r in subset],[r["aircraft_cl"] for r in subset],
                     s=48,facecolors=face,edgecolors=direct_color,label=label,zorder=5)
    failed=[r for r in direct if r not in valid]
    if failed:
        axis.scatter([r["alpha_deg"] for r in failed],[.04]*len(failed),marker="x",c=direct_color,
                     transform=axis.get_xaxis_transform(),label="Failed probe")
    axis.axhline(demand["aircraft_cl"],color="#292d31",linestyle="-.",linewidth=1.4,
                 label=f"Weight demand CL {demand['aircraft_cl']:.3f} ({demand['lift_n']:.3f} N)")
    axis.annotate(f"Highest sampled direct CL {largest['aircraft_cl']:.3f}\nLift {largest['lift_n']:.2f} N",
                  xy=(largest["alpha_deg"],largest["aircraft_cl"]),xytext=(12.,.51),ha="right",va="center",
                  arrowprops=dict(arrowstyle="->",color="#713211",shrinkB=6),color="#713211")
    axis.set(xlim=(-.65,24.65),ylim=(-.08,.93),xticks=range(0,25,4),
             xlabel="Wing incidence (deg)",ylabel="Aircraft CL")
    axis.grid(alpha=.2)
    figure.suptitle(f"B19 LL16 | Direct probes at the {demand['speed_ms']:.3f} m/s legacy W7 root",fontsize=15)
    figure.legend(loc="outside lower center",ncols=3,frameon=False,fontsize=8.5)
    figure.savefig(out/"ll16-w7-direct.png",dpi=165)
    plt.close(figure)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--plots",action="store_true")
    args=parser.parse_args()
    reduce(FIT,DIRECT,OUT,plots=args.plots)


if __name__=="__main__":
    main()
