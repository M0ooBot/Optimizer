"""Quantify the separate, exploratory S8036 drawing stress test."""

from argparse import ArgumentParser
from pathlib import Path

from tools.fw_study_1b.compare.core import BANDS, direction, finite, write_csv
from .reduce import METHODS, REGIME, REYNOLDS, TAPERS, csv_rows


def reduce(nominal, drawing_native, drawing_vsm, out):
    out.mkdir(parents=True,exist_ok=True)
    reference={}
    for row in csv_rows(nominal):
        if row["geometry_variant"]=="nominal" and float(row["alpha_deg"]) in REGIME:
            key=(row["solver"],float(row["taper"]),int(row["reynolds_mean_chord"]),float(row["alpha_deg"]))
            reference[key]=row
    drawing={}
    for source in (drawing_native,drawing_vsm):
        if source is None:
            continue
        for row in csv_rows(source):
            if float(row["alpha_deg"]) not in REGIME:
                continue
            key=(row["solver"],float(row["taper"]),int(row["reynolds_mean_chord"]),float(row["alpha_deg"]))
            if key in drawing:
                raise ValueError(f"Duplicate drawing method/condition {key}")
            drawing[key]=row
    residuals, directions = [], []
    summary=[]
    keys=("solver","taper","reynolds_mean_chord","alpha_deg")
    band=BANDS["cl"]
    for method in METHODS:
        for re in REYNOLDS:
            for taper in TAPERS:
                for alpha in REGIME:
                    key=method,taper,re,alpha
                    before=reference[key]
                    after=drawing.get(key,{})
                    observed=finite(before.get("observation"))
                    native=finite(before.get("prediction"))
                    modified=finite(after.get("CL"))
                    base_ok=before["prediction_supported"]=="True" and native is not None
                    draw_ok=after.get("status")=="ok" and modified is not None
                    score=base_ok and draw_ok and observed is not None
                    nominal_error,drawing_error=(native-observed,modified-observed) if score else (None,None)
                    low,high=(min(nominal_error,drawing_error),max(nominal_error,drawing_error)) if score else (None,None)
                    nominal_vs_drawing=modified-native if base_ok and draw_ok else None
                    residuals.append(dict(zip(keys,key,strict=True),measured_cl=observed,
                                          nominal_cl=native,drawing_cl=modified, paired=score,
                                          drawing_minus_nominal_cl=nominal_vs_drawing,
                                          nominal_residual=nominal_error,drawing_residual=drawing_error,
                                          tested_residual_low=low,tested_residual_high=high,
                                          disposition=("spans_central_observation" if low<=0<=high else "covers_part"
                                                       if abs(drawing_error)<abs(nominal_error) else "no_reduction")
                                          if score else "unresolved",
                                          failure=after.get("reason") or ("" if draw_ok else "drawing_prediction_unavailable")))
    lookup={tuple(row[k] for k in keys):row for row in residuals}
    for method in METHODS:
        for re in REYNOLDS:
            for taper in TAPERS[:-1]:
                for alpha in REGIME:
                    a,b=lookup[method,taper,re,alpha],lookup[method,1.,re,alpha]
                    # Require the same measured pair and both model representations.
                    paired=bool(a["paired"] and b["paired"])
                    nd,dd=(a["nominal_cl"]-b["nominal_cl"],a["drawing_cl"]-b["drawing_cl"]) if paired else (None,None)
                    ndir=direction(nd,nd,band)
                    ddir=direction(dd,dd,band)
                    span=direction(min(nd,dd),max(nd,dd),band) if paired else "unresolved"
                    directions.append(dict(solver=method,reynolds_mean_chord=re,taper=taper,alpha_deg=alpha,
                                           observed_cl_delta=a["measured_cl"]-b["measured_cl"] if paired else None,
                                           nominal_delta_cl=nd,drawing_delta_cl=dd,nominal_direction=ndir,
                                           drawing_direction=ddir,nominal_to_drawing_range_direction=span,
                                           paired=paired,direction_changed=paired and ndir!=ddir,
                                           range_changes_direction=paired and span!=ndir,
                                           drawing_scope="exploratory_raster_no_manufacturing_bound"))
        examined=[r for r in residuals if r["solver"]==method]
        paired=[r for r in examined if r["paired"]]
        pair_cases=[r for r in directions if r["solver"]==method]
        present=[r for r in pair_cases if r["paired"]]
        summary.append(dict(solver=method,absolute_points_attempted=len(examined),absolute_points_paired=len(paired),
                            max_abs_CL_change=max((abs(r["drawing_minus_nominal_cl"]) for r in paired),default=None),
                            residuals_spanning_central_observation=sum(r["disposition"]=="spans_central_observation"
                                                                       for r in paired),
                            residuals_partly_reduced=sum(r["disposition"]=="covers_part" for r in paired),
                            taper_directions_attempted=len(pair_cases),taper_directions_paired=len(present),
                            changed_drawing_directions=sum(r["direction_changed"] for r in present),
                            changed_combined_range_directions=sum(r["range_changes_direction"] for r in present)))
    write_csv(out/"drawing-residuals.csv",residuals)
    write_csv(out/"drawing-directions.csv",directions)
    write_csv(out/"drawing-summary.csv",summary)

def plot(out, rounding_dir):
    import os
    os.environ.setdefault("MPLBACKEND","Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    data=csv_rows(out/"drawing-directions.csv")
    rounded={(r["solver"],int(r["reynolds_mean_chord"]),float(r["taper"]),float(r["alpha_deg"])):
             finite(r["printed_ar_delta_cl"]) for r in csv_rows(rounding_dir)}
    figure,axes=plt.subplots(2,3,figsize=(12.6,6.65),sharex=True,sharey=True,layout="constrained")
    colors={"base":"#414a50","rounded":"#3983a0","drawing":"#bd6029","changed":"#5d327d"}
    for i,re in enumerate(REYNOLDS):
        for j,method in enumerate(METHODS):
            ax=axes[i,j]
            ax.axhspan(-BANDS["cl"],BANDS["cl"],color="#eae8e2",alpha=.85)
            ax.axhline(0,color="#b4ada4",linewidth=.8)
            slots=[row for row in data if row["solver"]==method and int(row["reynolds_mean_chord"])==re]
            for index,row in enumerate(slots):
                x=index+(index//5)*.6
                key=(method,re,float(row["taper"]),float(row["alpha_deg"]))
                base=finite(row["nominal_delta_cl"])
                draw=finite(row["drawing_delta_cl"])
                ar=rounded.get(key)
                if base is None or draw is None:
                    ax.plot(x,0.,marker="x",color="#8e9395",markersize=5)
                    continue
                if ar is not None:
                    ax.plot([x-.15,x-.15],[base,ar],color=colors["rounded"],linewidth=1.,alpha=.8)
                    ax.plot(x-.15,ar,marker="_",color=colors["rounded"],markersize=5)
                changed=row["direction_changed"]=="True"
                ax.plot([x+.15,x+.15],[base,draw],color=colors["drawing"],linewidth=1.1,alpha=.8)
                ax.scatter([x],[base],color=colors["base"],s=9,zorder=3)
                ax.scatter([x+.15],[draw],facecolor=colors["drawing"] if not changed else "white",
                           edgecolor=colors["drawing"] if not changed else colors["changed"],
                           marker="o" if not changed else "D",s=14 if not changed else 22,zorder=3)
            ax.set_title(f"{method}  |  Re {re:,}",fontsize=11)
            ax.set_xticks([2,7.6,13.2,18.8],["0.2","0.4","0.6","0.8"])
            ax.grid(axis="y",alpha=.24)
            if j==0:
                ax.set_ylabel("Taper minus rectangle, CL")
            if i==1:
                ax.set_xlabel("Taper ratio, each group contains 0 to 8 deg")
    figure.suptitle("S8036 | Drawing dimensions change some tie classifications",fontsize=15,weight="bold")
    figure.legend(handles=[
        Line2D([],[],color=colors["base"],linestyle="none",marker="o",label="Nominal"),
        Line2D([],[],color=colors["rounded"],marker="_",label="Printed aspect ratio"),
        Line2D([],[],color=colors["drawing"],marker="o",label="Raster outline"),
        Line2D([],[],color=colors["changed"],marker="D",markerfacecolor="white",linestyle="none",label="Changed call involving tie"),
        Line2D([],[],color="#8e9395",marker="x",linestyle="none",label="Unpaired"),
    ],loc="outside lower center",ncols=5,fontsize=8,frameon=False)
    figure.savefig(out/"drawing-directions.png",dpi=160)
    plt.close(figure)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--nominal",type=Path,required=True)
    parser.add_argument("--native",type=Path,required=True)
    parser.add_argument("--vsm",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--rounding-directions",type=Path,help="Include figure with printed aspect-ratio comparator")
    args=parser.parse_args()
    reduce(args.nominal,args.native,args.vsm,args.output)
    if args.rounding_directions:
        plot(args.output,args.rounding_directions)


if __name__=="__main__":
    main()
