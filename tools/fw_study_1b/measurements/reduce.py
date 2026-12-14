"""Reduce frozen retrospective cases and new matched native S8036 outputs."""

from argparse import ArgumentParser
from collections import defaultdict
import csv
import gzip
import json
from math import fsum
from pathlib import Path

from tools.fw_study_1b.compare.core import (
    BANDS, ROOT, RULES, direction, finite, truth, write_csv,
)


LEGACY = ROOT/"docs/studies/fw-study-1"
TAPER = LEGACY/"taper"
FX = LEGACY/"fx/replay"
METHODS = ("LL", "AVL", "VSM")
VARIANTS = ("nominal", "printed_AR")
REGIME = tuple(RULES["s8036_numerical_screen"]["angles_deg"])
STRESS = tuple(range(10,21,2))
TAPERS = tuple(RULES["s8036_numerical_screen"]["tapers"])
REYNOLDS = tuple(RULES["s8036_numerical_screen"]["reynolds_mean_chord"])


def csv_rows(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        return list(csv.DictReader(stream))


def interpolate_observation(points, alpha):
    """Original adjacent marker rule, with enough metadata to audit digitization."""
    for a,cl,marker in points:
        if abs(a-alpha)<=1e-12:
            return cl, (marker,marker)
    matches = []
    for (a,cl,first),(b,other,last) in zip(points[:-1],points[1:],strict=True):
        if a < alpha < b and b-a<=3.:
            matches.append((cl+(other-cl)*(alpha-a)/(b-a),(first,last)))
    return matches[0] if len(matches)==1 else (None,())


def observation_bounds(points, alpha):
    central, markers = interpolate_observation(points,alpha)
    if central is None:
        return central,None,None,markers
    positions = [alpha-.03,alpha+.03,*(a for a,_,_ in points if abs(a-alpha)<.03)]
    values = [interpolate_observation(points,a)[0] for a in positions]
    if any(value is None for value in values):
        return central,None,None,markers
    return central,min([central,*values])-.003,max([central,*values])+.003,markers


def observed_tapers():
    data = defaultdict(list)
    for row in csv_rows(TAPER/"figure7-observations.csv"):
        data[float(row["taper"]),int(row["reynolds_mean_chord"])].append(
            (float(row["alpha_deg"]),float(row["cl"]),int(row["marker"])))
    return {key:sorted(value) for key,value in data.items()}


def taper_cases(native):
    """Retain native solver scope and VSM final polar evidence for nominal and variant."""
    cases = {}
    for row in csv_rows(native):
        key = (row["solver"],row["geometry_variant"],float(row["taper"]),int(row["reynolds_mean_chord"]),
               float(row["alpha_deg"]))
        if key in cases:
            raise ValueError(f"Duplicate native taper condition {key}")
        cases[key] = dict(value=finite(row.get("CL")),screened=row["status"]=="ok",
                          reason=row.get("reason") or row["status"], model_branch="independent",
                          reused=truth(row.get("normalized_solution_reused")))
    with gzip.open(TAPER/"s8036-predictions-raw.json.gz","rt",encoding="utf-8") as stream:
        archived = json.load(stream)["data"]
    for record in archived:
        # The paper publishes one force sequence. Descending VSM remains separate in Study 1.
        if record["direction"] != "up":
            continue
        for row in record["curve"]["samples"]:
            key = ("VSM",record["geometry_variant"],record["taper"],record["reynolds_mean_chord"],
                   row["alpha_deg"])
            if key in cases:
                raise ValueError(f"Duplicate VSM taper condition {key}")
            screened = truth(row["solver_converged"]) and truth(row["final_polar_screen_passes"])
            reason = "ok"
            if not screened:
                failures = [row["solver_status"],row.get("final_table_coverage"),row.get("final_confidence_screen")]
                reason = "/".join(str(v) for v in failures if v)
            cases[key] = dict(value=finite(row.get("cl")),screened=screened,reason=reason,
                              model_branch="up",reused=False)
    return cases


def taper_points(cases, measured):
    rows = []
    for method in METHODS:
        for geom in VARIANTS:
            for taper in TAPERS:
                for re in REYNOLDS:
                    for alpha in (*REGIME,*STRESS):
                        value,lo,hi,markers = observation_bounds(measured[taper,re],alpha)
                        trial = cases.get((method,geom,taper,re,alpha),{})
                        predicted = trial.get("value")
                        can_score = trial.get("screened") and predicted is not None and value is not None
                        reason = ("measurement_gap" if value is None else
                                  trial.get("reason","missing_prediction") if not can_score else "")
                        rows.append(dict(solver=method,geometry_variant=geom,taper=taper,reynolds_mean_chord=re,
                                         alpha_deg=alpha,regime="attached" if alpha in REGIME else "high angle",
                                         observation_id=f"S8036-{taper:g}-{re}-{alpha}", observation=value,
                                         marker_ids="/".join(str(marker) for marker in markers),
                                         observation_digitization_lo=lo,observation_digitization_hi=hi,
                                         prediction=predicted,prediction_supported=bool(trial.get("screened")),
                                         matched=bool(can_score),exclusion=reason,
                                         residual=predicted-value if can_score else None,
                                         numerical_branch=trial.get("model_branch"),
                                         normalized_solution_reused=trial.get("reused"),
                                         total_experimental_uncertainty="unresolved"))
    return rows


def metrics(rows, key="residual"):
    values=[row[key] for row in rows if row.get(key) is not None]
    return dict(attempted=len(rows),paired=len(values),complete=len(values)==len(rows),
                bias=fsum(values)/len(values) if values else None,
                mae=fsum(abs(v) for v in values)/len(values) if values else None,
                worst_abs=max(map(abs,values)) if values else None)


def by_condition(rows):
    fields=("solver","geometry_variant","taper","reynolds_mean_chord","regime")
    groups=defaultdict(list)
    for row in rows:
        groups[tuple(row[key] for key in fields)].append(row)
    result=[]
    for group,points in sorted(groups.items()):
        measured,strongest=metrics(points),max((p["observation"] for p in points if p["observation"] is not None),default=None)
        result.append(dict(zip(fields,group,strict=True),**measured,
                           largest_observed_on_comparison_grid=strongest,
                           aircraft_peak="unresolved_truncated_experiment"))
    return result


def taper_direction(points):
    lookup={(row["solver"],row["geometry_variant"],row["taper"],row["reynolds_mean_chord"],row["alpha_deg"]):row
            for row in points}
    results=[]
    for method in METHODS:
        for re in REYNOLDS:
            for taper in TAPERS[:-1]:
                for alpha in REGIME:
                    nominal,base=lookup[method,"nominal",taper,re,alpha],lookup[method,"nominal",1.,re,alpha]
                    measured = all(row["observation_digitization_lo"] is not None for row in (nominal,base))
                    observed_lo = nominal["observation_digitization_lo"]-base["observation_digitization_hi"] if measured else None
                    observed_hi = nominal["observation_digitization_hi"]-base["observation_digitization_lo"] if measured else None
                    observed_delta = (nominal["observation"]-base["observation"]
                                      if all(row["observation"] is not None for row in (nominal,base)) else None)
                    predicted={}
                    for representation in VARIANTS:
                        variant,reference=lookup[method,representation,taper,re,alpha],lookup[method,representation,1.,re,alpha]
                        if all(row["prediction_supported"] and row["prediction"] is not None for row in (variant,reference)):
                            predicted[representation]=variant["prediction"]-reference["prediction"]
                    lo,hi=(min(predicted.values()),max(predicted.values())) if len(predicted)==len(VARIANTS) else (None,None)
                    band=BANDS["cl"]
                    observed_sign=direction(observed_lo,observed_hi,band)
                    predicted_sign=direction(lo,hi,band)
                    nominal_delta=predicted.get("nominal")
                    nominal_sign=direction(nominal_delta,nominal_delta,band)
                    compared=observed_sign in {"increase","decrease"} and predicted_sign in {"increase","decrease"}
                    results.append(dict(solver=method,taper=taper,reynolds_mean_chord=re,alpha_deg=alpha,
                                        opportunity=f"S8036-{taper:g}-minus-1-{re}-{alpha}",
                                        nominal_delta_cl=nominal_delta,printed_ar_delta_cl=predicted.get("printed_AR"),
                                        prediction_delta_low=lo,prediction_delta_high=hi,
                                        nominal_direction=nominal_sign,paired_prediction_direction=predicted_sign,
                                        measurement_delta_cl=observed_delta,digitization_delta_low=observed_lo,
                                        digitization_delta_high=observed_hi,apparent_measured_direction=observed_sign,
                                        shared_signed_comparison=compared,
                                        outcome=("same_direction" if observed_sign==predicted_sign else "opposite_direction")
                                        if compared else "abstain",family="Traub_S8036",
                                        physical_directional_reliability="unresolved_total_measurement_uncertainty"))
    return results


def inverse_angle(points, target):
    """Invert only a connected increasing curve on the frozen attached grid."""
    hits = []
    previous = None
    opened = False
    for alpha, cl, valid in points:
        if not valid or cl is None:
            if opened:
                break
            continue
        opened = True
        if previous is not None:
            a, lift = previous
            if cl <= lift:
                break
            if lift < target < cl:
                hits.append(a+(alpha-a)*(target-lift)/(cl-lift))
        if abs(cl-target) < 1e-12:
            hits.append(alpha)
        previous = alpha, cl
    return hits[0] if len(hits)==1 and 0<=hits[0]<=8 else None


def inverse_measurement(points, target):
    limits = [interpolate_observation(points, x)[0] for x in (0.,8.)]
    geometry = [(0.,limits[0],limits[0] is not None)]
    geometry += [(a,cl,True) for a,cl,_ in points if 0<a<8]
    geometry += [(8.,limits[1],limits[1] is not None)]
    # Missing samples across >3 degrees are never bridged, including boundary intervals.
    connected=[]
    for row in geometry:
        if connected and row[0]-connected[-1][0]>3:
            break
        connected.append(row)
    center = inverse_angle(connected,target)
    lower,upper = (inverse_angle(connected,x) for x in (target-.003,target+.003))
    return center, lower-.03 if lower is not None else None, upper+.03 if upper is not None else None


def equal_lift_directions(cases, measured):
    """Exploratory lower-incidence comparison, not a stall-reserve score."""
    result = []
    for method in METHODS:
        for re in REYNOLDS:
            for taper in TAPERS[:-1]:
                for target in (.25,.50,.75):
                    measured_variant = inverse_measurement(measured[taper,re],target)
                    measured_ref = inverse_measurement(measured[1.,re],target)
                    mid,lo,hi = measured_variant
                    ref,ref_lo,ref_hi = measured_ref
                    measured_delta = mid-ref if mid is not None and ref is not None else None
                    lower = lo-ref_hi if lo is not None and ref_hi is not None else None
                    upper = hi-ref_lo if hi is not None and ref_lo is not None else None
                    predicted = {}
                    for geom in VARIANTS:
                        def numeric(specimen):
                            trace=[cases.get((method,geom,specimen,re,a),{}) for a in REGIME]
                            return inverse_angle([(a,row.get("value"),row.get("screened",False))
                                                  for a,row in zip(REGIME,trace,strict=True)],target)
                        first, second = numeric(taper), numeric(1.)
                        predicted[geom]=first-second if first is not None and second is not None else None
                    changes=list(predicted.values())
                    ok = all(x is not None for x in changes)
                    difference = direction(min(changes),max(changes),BANDS["alpha_deg"]) if ok else "unresolved"
                    nominal = predicted["nominal"]
                    result.append(dict(solver=method,reynolds_mean_chord=re,taper=taper,matched_cl=target,
                                       nominal_delta_alpha_deg=nominal,rounded_delta_alpha_deg=predicted["printed_AR"],
                                       measured_delta_alpha_deg=measured_delta,observed_digitization_lo_deg=lower,
                                       observed_digitization_hi_deg=upper,
                                       nominal_direction=direction(nominal,nominal,BANDS["alpha_deg"]),
                                       paired_geometry_direction=difference,
                                       apparent_measured_direction=direction(lower,upper,BANDS["alpha_deg"]),
                                       interpretation="exploratory_retrospective_attached_loading"))
    return result


def direction_scores(rows):
    by_opportunity=defaultdict(dict)
    for row in rows:
        by_opportunity[row["opportunity"]][row["solver"]]=row
    common={key for key,methods in by_opportunity.items() if all(
        name in methods and methods[name]["shared_signed_comparison"] for name in METHODS)}
    result=[]
    for method in METHODS:
        for label in ("individual","common_signed_opportunities"):
            selected=[r for r in rows if r["solver"]==method and (label=="individual" or r["opportunity"] in common)]
            called=sum(row["shared_signed_comparison"] for row in selected)
            correct=sum(row["outcome"]=="same_direction" for row in selected)
            result.append(dict(solver=method,scope=label,opportunities=len(selected),paired_apparent_calls=called,
                               apparent_same_direction=correct,apparent_opposite_direction=called-correct,
                               abstentions=len(selected)-called,conditional_agreement=correct/called if called else None,
                               distinct_variant_pairs=4,independent_experimental_families=1,
                               physical_reliability="unresolved_total_measurement_uncertainty"))
    return result


def rounding_discrepancy(points):
    lookup={(r["solver"],r["geometry_variant"],r["observation_id"]):r for r in points}
    result=[]
    for row in points:
        if row["geometry_variant"] != "nominal":
            continue
        other=lookup[row["solver"],"printed_AR",row["observation_id"]]
        a,b=row["residual"],other["residual"]
        compatible=a is not None and b is not None
        lo,hi=(min(a,b),max(a,b)) if compatible else (None,None)
        result.append(dict(solver=row["solver"],observation_id=row["observation_id"],taper=row["taper"],
                           reynolds_mean_chord=row["reynolds_mean_chord"],alpha_deg=row["alpha_deg"],regime=row["regime"],
                           nominal_residual=a,printed_ar_residual=b,variant_minus_nominal=b-a if compatible else None,
                           residual_low=lo,residual_high=hi,
                           disposition=("spans_central_observation" if lo<=0<=hi else "covers_part"
                                        if abs(b)<abs(a) else "no_reduction") if compatible else "unresolved",
                           cause_attribution="unresolved_no_as_built_or_complete_measurement_uncertainty"))
    return result


def fx_replay(out):
    all_rows=csv_rows(FX/"fx-points.csv")
    groups=defaultdict(list)
    fields=("solver","reynolds","reference_branch","phase","comparison","quantity")
    for r in all_rows:
        value=finite(r.get("prediction"))
        observed=finite(r.get("observed"))
        residual = value-observed if r["status"]=="valid" and value is not None and observed is not None else None
        groups[tuple(r[key] for key in fields)].append({"residual":residual})
    write_csv(out/"fx-recomputed-scores.csv",(dict(zip(fields,key,strict=True),**metrics(rows))
                                              for key,rows in sorted(groups.items())))
    out_rows=[]
    for peak in csv_rows(FX/"fx-peaks.csv"):
        bounded=peak["tunnel_peak_status"]==peak["model_peak_status"]=="bounded"
        row=dict(peak)
        row["bounded_pair"]=bounded
        row["CL_relative_error"]=None
        row["alpha_error_deg"]=None
        row["sampled_targets_met"]=None
        if bounded:
            row["CL_relative_error"]=float(peak["model_peak_CL"])/float(peak["tunnel_peak_CL"])-1
            row["alpha_error_deg"]=float(peak["model_peak_alpha_deg"])-float(peak["tunnel_peak_alpha_deg"])
            row["sampled_targets_met"]=abs(row["CL_relative_error"])<=.10 and abs(row["alpha_error_deg"])<=2.
        out_rows.append(row)
    write_csv(out/"fx-peak-gates.csv",out_rows)


def measurement_decisions(out, taper_scores):
    """Keep force predictions, directional reliability and stall outcomes distinct."""
    rows=[]
    names={"LL":"A","AVL":"B","VSM":"C"}
    for score in csv_rows(out/"fx-recomputed-scores.csv"):
        if score["quantity"]!="CL" or score["phase"]!="attached" or score["comparison"]!="fixed alpha" or (
            score["reference_branch"] not in {"up","down"}
        ):
            continue
        mae=finite(score["mae"])
        complete=score["complete"]=="True"
        eligible=names[score["solver"]]=="C" and complete and mae is not None and mae<=.05
        rows.append(dict(method=names[score["solver"]],specimen="FX 63-137",observable="attached CL by incidence",
                         factor="benchmark",reynolds=score["reynolds"],branch=score["reference_branch"],
                         attempted=score["attempted"],supported=score["paired"],metric=mae,
                         disposition="eligible for Study 2 comparison" if eligible else "diagnostic only" if mae is not None else "unresolved",
                         physical_scope="retrospective True-size FX only"))
    for peak in csv_rows(out/"fx-peak-gates.csv"):
        bounded=peak["bounded_pair"]=="True"
        rows.append(dict(method=names[peak["solver"]],specimen="FX 63-137",observable="bounded global lift peak",
                         factor="benchmark",reynolds=peak["reynolds"],branch=peak["reference_branch"],
                         attempted=1,supported=int(bounded),metric=peak["CL_relative_error"],
                         disposition="diagnostic only" if bounded else "unresolved",physical_scope="retrospective True-size FX only"))
    for score in taper_scores:
        if score["scope"]!="individual":
            continue
        rows.append(dict(method=names[score["solver"]],specimen="S8036",observable="taper effect on attached lift",
                         factor="taper",reynolds="100000 and 150000",branch="single published corrected series",
                         attempted=score["opportunities"],supported=score["paired_apparent_calls"],
                         metric=score["conditional_agreement"],disposition="diagnostic only",
                         physical_scope="one retrospective family with unresolved total uncertainty"))
    write_csv(out/"measurement-decisions.csv",rows)


def plot(rows, out):
    import os
    os.environ.setdefault("MPLBACKEND","Agg")
    from matplotlib import pyplot as plt

    figure,axes=plt.subplots(1,3,sharex=True,sharey=True,figsize=(11.5,4.4),layout="constrained")
    for method,ax in zip(METHODS,axes,strict=True):
        values=[r for r in rows if r["solver"]==method and r["nominal_delta_cl"] is not None
                and r["measurement_delta_cl"] is not None]
        bounds=BANDS["cl"]
        ax.axhspan(-bounds,bounds,color="#ededed",zorder=-1)
        ax.axvspan(-bounds,bounds,color="#ededed",zorder=-1)
        ax.plot([-.25,.25],[-.25,.25],linestyle=":",color="#777777")
        for re,label,color in ((100000,"Re 100k","#216887"),(150000,"Re 150k","#ad543a")):
            eligible=[r for r in values if r["reynolds_mean_chord"]==re]
            ax.scatter([r["measurement_delta_cl"] for r in eligible],[r["nominal_delta_cl"] for r in eligible],
                       s=22,facecolors="none",edgecolors=color,label=label)
        ax.grid(alpha=.22)
        ax.set(title=method,xlabel="Observed taper-minus-rectangle CL",xlim=(-.20,.20),ylim=(-.20,.20),aspect="equal")
    axes[0].set_ylabel("Predicted taper-minus-rectangle CL")
    axes[0].legend(frameon=False,fontsize=8)
    figure.supxlabel("Fixed corrected incidence. One retrospective experiment, with unresolved total measurement uncertainty.",fontsize=9)
    figure.savefig(out/"s8036-paired-directions.png",dpi=160)
    plt.close(figure)


def reduce(native, out, *, plots=False):
    out.mkdir(parents=True,exist_ok=True)
    cases=taper_cases(native)
    measured=observed_tapers()
    rows=taper_points(cases,measured)
    references=taper_direction(rows)
    for label,table in (("s8036-points",rows),("s8036-condition-scores",by_condition(rows)),
                        ("s8036-pair-directions",references),("s8036-direction-scores",direction_scores(references)),
                        ("s8036-geometry-residuals",rounding_discrepancy(rows)),
                        ("s8036-matched-lift-directions",equal_lift_directions(cases,measured))):
        write_csv(out/f"{label}.csv",table)
    fx_replay(out)
    measurement_decisions(out,direction_scores(references))
    if plots:
        plot(references,out)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--native",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--plots",action="store_true")
    args=parser.parse_args()
    reduce(args.native,args.output,plots=args.plots)


if __name__=="__main__":
    main()
