"""Build B19 matched-state, event, failure and numerical direction evidence."""

from argparse import ArgumentParser
from collections import defaultdict
from math import atan2, isfinite, pi
from pathlib import Path
import csv
import json

from .core import (
    BANDS, DOCS, FROZEN, GRAVITY, LOWER, METHODS, RULES, SPEEDS, VARIANTS, direction, field,
    finite, folded_edges, folded_loads, reserve_value, rows_from_jsonl, station_rules, strip_rows,
    strip_values, truth, write_csv,
)

MATCH_METRICS = {
    "alpha_deg": "alpha_deg", "outer_lift_share": "regional_lift_share",
    "elevon_lift_share": "regional_lift_share", "outer_max_u": "local_utilization",
    "elevon_max_u": "local_utilization", "elevon_reserve": "section_reserve",
    "midpoint_reserve": "section_reserve", "whole_supported_max_y_fraction": "station_fraction",
}
EVENT_METRICS = {"limit_speed_ms": "conditional_limit_speed_ms",
                 "event_eta": "station_fraction", "event_alpha_deg": "alpha_deg"}


def speed_key(speed):
    return round(speed,8) if speed is not None else None


def variant_name(raw):
    return str(field(raw,"variant","fixture_id","geometry_variant","case_id",default="unresolved"))


def demand_name(raw):
    label = str(field(raw,"demand_target","target_id","match_target",default=""))
    return {"CL0.05":"cl_0.05","CL0.10":"cl_0.10","weight_matched":"weight","":None}.get(label,label)


def status_reason(raw):
    return field(raw,"failure_reason","reason","reason_code","refusal_reason","attached_reason","event_status",default="")


def extract_case(raw, strips, origin, sequence, edges, elevon):
    method = str(field(raw,"method","method_id",default=""))[:1]
    if method not in METHODS:
        raise ValueError(f"{origin}: missing recognized Study 1B method")
    variant = variant_name(raw)
    if variant not in VARIANTS and raw.get("scope") in {"common","controlled"}:
        raise ValueError(f"{origin}: unknown controlled geometry {variant}")
    direct = demand_name(raw)
    lift = finite(field(raw,"lift_n","L_N","lift_N"))
    summary,load_bins = folded_loads(strips,edges,lift,elevon)
    convergence = truth(field(raw,"solver_converged","converged","numerical_state_valid",default=False))
    numerical = convergence and truth(field(raw,"numerical_state_valid",default=True))
    lookup = field(raw,"final_domain_supported","final_table_coverage","operating_polar_supported")
    confidence = field(raw,"final_confidence_screen","operating_confidence_supported")
    attached = field(raw,"attached_domain_supported","attached_domain","attached_flow_supported")
    direct_support = field(raw,"demand_supported","matched_load_supported")
    scope = str(field(raw,"scope","comparison_scope",default="native"))
    row = dict(record_id=str(field(raw,"record_id","state_id","sample_id",default=f"{origin}:{sequence}")),
               origin=origin,method=method,variant=variant,
               geometry_sha256=field(raw,"geometry_sha256","section_hash"),
               w7_eligible=truth(field(raw,"w7_eligible",default=False)),
               trial_lookup_clipped=field(raw,"polar_queries_clipped","re_refresh_row_clips"),
               final_panels_outside_table=field(raw,"final_panels_outside_table"),
               physical_validation=field(raw,"physical_validation","validation_scope"),
               scope="common" if scope in {"common","controlled"} else scope,
               configuration=str(field(raw,"configuration","config","solver_configuration",default="primary")),
               resolution=str(field(raw,"resolution","resolution_label","target_resolution_parameter","half_panels",
                                    "panels_per_half",default="unspecified")),
               panels_per_half=finite(field(raw,"panels_per_half","half_panels")),
               branch=str(field(raw,"branch","direction",default="unspecified")),
               initialization=str(field(raw,"initialization","seed",default="unspecified")),
               work_stage=field(raw,"work_stage","attempt_stage",default=""),
               sweep_order=finite(field(raw,"sweep_order","sequence","sample_order")),
               speed_ms=speed_key(finite(field(raw,"speed_ms","speed_m_s"))),
               alpha_deg=finite(field(raw,"alpha_deg","incidence_deg")),
               lift_n=lift,
               cl=finite(field(raw,"cl","CL","aircraft_cl")),
               pitch_nm=finite(field(raw,"pitch_nm","pitch_Nm")),
               numerical=numerical, solver_converged=convergence,
               final_domain=lookup,final_confidence=confidence,attached_domain=attached,
               load_branch_supported=bool(numerical and truth(attached) and
                                          (lookup is None or truth(lookup)) and
                                          (confidence is None or truth(confidence))),
               raw_demand_support=direct_support,
               direct_match_permitted=bool(numerical and (truth(direct_support) or truth(
                   field(raw,"algebraic_demand_matched","direct_demand_matched",default=False)))),
               demand_target=direct,demand_residual_n=finite(field(raw,"demand_residual_n","lift_residual_n")),
               failure_reason=status_reason(raw),
               s_ref_m2=finite(field(raw,"s_ref_m2","area_m2")),
               rho_kg_m3=finite(field(raw,"rho_kg_m3","density")),
               **summary)
    station = row.get("whole_supported_max_y_m")
    row["whole_supported_max_y_fraction"] = station/edges[-1] if station is not None and row["whole_peak_support_complete"] else None
    return row,load_bins


def path_key(row):
    return tuple(row[k] for k in ("method","variant","scope","configuration","resolution","branch","speed_ms"))


def comparison_key(row):
    return tuple(row[k] for k in ("method","configuration","resolution","branch","speed_ms","target"))


def matching_signature(row):
    return tuple(row[k] for k in ("configuration","resolution","branch"))


def checked_path(states):
    """Order a path without bridging re-starts or trial states at a shared incidence."""
    if all(row["sweep_order"] is not None for row in states):
        returns = sorted(states,key=lambda row:row["sweep_order"])
    else:
        descends = states[0]["branch"].lower().startswith(("down","desc"))
        returns = sorted(states,key=lambda row:row["alpha_deg"] if row["alpha_deg"] is not None else float("inf"),reverse=descends)
    if len({row["alpha_deg"] for row in returns}) != len(returns):
        return []
    return returns


def matched_interpolation(states, target_cl):
    """Match only adjacent increasing loading on a connected, supported path."""
    states=checked_path(states)
    working=[]
    for row in states:
        value = row["cl"]
        eligible = row["load_branch_supported"] and row["span_loads_supported"] and value is not None
        if not eligible:
            break
        working.append(row)
    target = [row for row in working if abs(row["cl"]-target_cl)<=1e-10]
    if len(target)==1:
        return target[0],target[0],0.
    brackets=[]
    for a,b in zip(working[:-1],working[1:],strict=True):
        if a["cl"]==b["cl"] or (b["cl"]-a["cl"])*(b["alpha_deg"]-a["alpha_deg"]) <= 0:
            break
        if min(a["cl"],b["cl"])<target_cl<max(a["cl"],b["cl"]):
            brackets.append((a,b,(target_cl-a["cl"])/(b["cl"]-a["cl"])))
    return brackets[0] if len(brackets)==1 else None


def demand_for(path, target, weight, area, rho):
    first=path[0]
    key=dict(zip(("method","variant","scope","configuration","resolution","branch","speed_ms"),path_key(first),strict=True))
    match=dict(key,target=target,qualified_match=False,numerical_match=False,match_type="unresolved",
               failure_reason="",parent_left="",parent_right="",demand_residual_n=None)
    total=weight if target=="weight" else .5*rho*first["speed_ms"]**2*area*LOWER[target]
    match["required_lift_n"]=total
    direct=[row for row in path if row["demand_target"]==target]
    close=[]
    rejected=set()
    for row in direct:
        if not row["direct_match_permitted"] or not row["span_loads_supported"] or row["lift_n"] is None:
            continue
        recorded=row["demand_residual_n"]
        residual=row["lift_n"]-total
        if recorded is not None and abs(recorded-residual)>RULES["numerical_closure_n"]:
            rejected.add("direct_load_residual_disagrees_with_audited_demand")
        elif abs(residual)<=RULES["match_force_abs_n"]:
            close.append((row,residual))
        else:
            rejected.add("direct_load_residual_exceeds_tolerance")
    if len(close)==1:
        trial,residual=close[0]
        match.update(qualified_match=truth(trial["raw_demand_support"]) and trial["load_branch_supported"],
                     numerical_match=True,match_type="direct",parent_left=trial["record_id"],parent_right=trial["record_id"],
                     cl=trial["cl"],lift_n=trial["lift_n"],demand_residual_n=residual,
                     native_demand_residual_n=trial["demand_residual_n"],failure_reason=(trial["failure_reason"] or "independent_attachment_unresolved") if not trial["load_branch_supported"] else "",
                     **{name:trial.get(name) for name in MATCH_METRICS})
        return match,(trial["record_id"],trial["record_id"],0.)
    if len(close)>1:
        match["failure_reason"]="ambiguous_multiple_direct_states"
        return match,None
    if target!="weight":
        lookup=matched_interpolation([row for row in path if row["alpha_deg"] is not None and not row["demand_target"]],LOWER[target])
        if lookup:
            a,b,f=lookup
            lift=(1.-f)*a["lift_n"]+f*b["lift_n"]
            alpha=(1.-f)*a["alpha_deg"]+f*b["alpha_deg"]
            if abs(lift-total)>RULES["match_force_abs_n"]:
                match.update(failure_reason="interpolated_load_residual_exceeds_tolerance",demand_residual_n=lift-total)
                return match,None
            match.update(numerical_match=True,qualified_match=True,match_type="screened_interpolated_loading",
                         parent_left=a["record_id"],parent_right=b["record_id"],demand_residual_n=lift-total,
                         cl=LOWER[target],lift_n=lift,alpha_deg=alpha)
            return match,(a["record_id"],b["record_id"],f)
    rejected.update(str(r["failure_reason"]) for r in direct if r["failure_reason"])
    match["failure_reason"]=" | ".join(sorted(rejected)) or (
        "no_supported_direct_weight_match" if target=="weight" else "no_unique_supported_attached_bracket")
    return match,None


def paired_matches(paths, bins, edges, elevon):
    frozen=json.loads(FROZEN.read_text(encoding="utf-8"))
    weight=GRAVITY*frozen["issue_baseline"]["mass_kg"]
    area=frozen["geometry"]["main_wing_reference_area_m2"]
    rho=frozen["issue_baseline"]["atmosphere"]["density_kg_m3"]
    matched,folded=[],[]
    for key,path in sorted(paths.items(),key=lambda entry:str(entry[0])):
        if key[2]!="common" or key[-1] is None:
            continue
        desired=(*LOWER,"weight") if key[-1]==8. else ("weight",)
        for target in desired:
            match,references=demand_for(path,target,weight,area,rho)
            if not references:
                matched.append(match)
                continue
            left,right,f=references
            if left in bins and right in bins:
                for i,(a,b) in enumerate(zip(edges[:-1],edges[1:],strict=True)):
                    force=(1-f)*bins[left][i]+f*bins[right][i]
                    folded.append({k:match[k] for k in ("method","variant","configuration","resolution","branch","speed_ms",
                                                       "target","qualified_match","parent_left","parent_right")}|
                                  dict(y_lo_m=a,y_hi_m=b,wind_lift_n=force,wind_lift_per_span_n_m=force/(b-a)))
                if left!=right:
                    group=folded[-(len(edges)-1):]
                    lift=match["lift_n"]
                    if abs(lift)>1e-8:
                        match["outer_lift_share"]=sum(row["wind_lift_n"] for row in group
                                                      if row["y_lo_m"]>=.6*edges[-1])/lift
                        match["elevon_lift_share"]=sum(row["wind_lift_n"] for row in group
                                                       if row["y_lo_m"]>=elevon[0] and row["y_hi_m"]<=elevon[1])/lift
            matched.append(match)
    # Keep the entire prospective physical roster visible. Secondary meshes
    # are represented by real rows where attempted, not invented counterparts.
    present={(r["method"],r["variant"],r["speed_ms"],r["target"]) for r in matched}
    for method in METHODS:
        for variant in VARIANTS:
            for raw_speed in SPEEDS:
                speed=speed_key(raw_speed)
                for target in ((*LOWER,"weight") if speed==8. else ("weight",)):
                    if (method,variant,speed,target) not in present:
                        matched.append(dict(method=method,variant=variant,scope="common",configuration="unattempted",
                                            resolution="unattempted",branch="unattempted",speed_ms=speed,target=target,
                                            qualified_match=False,numerical_match=False,match_type="unattempted",
                                            failure_reason="no_compatible_case_submitted",parent_left="",parent_right="",
                                            demand_residual_n=None))
    return matched,folded


def metric_deltas(matched, measures, reference_key):
    paired=[]
    baseline=defaultdict(list)
    for row in matched:
        if row["variant"]=="base":
            baseline[reference_key(row)].append(row)
    for row in matched:
        if row["variant"]=="base":
            continue
        refs=baseline.get(reference_key(row),[])
        base=refs[0] if len(refs)==1 else None
        for quantity,band_name in measures.items():
            base_value=finite(base.get(quantity)) if base else None
            altered=finite(row.get(quantity))
            numerical=base_value is not None and altered is not None and base["numerical_match"] and row["numerical_match"]
            qualified=bool(numerical and base["qualified_match"] and row["qualified_match"])
            delta=altered-base_value if numerical else None
            paired.append({key:row.get(key) for key in ("method","variant","configuration","resolution","branch","speed_ms","target")}|
                          dict(quantity=quantity,meaningful_band=BANDS[band_name],base_value=base_value,variant_value=altered,
                               delta=delta,qualified_pair=qualified,numerical_pair=bool(numerical),
                               support_reason="" if qualified else "baseline_missing_or_unqualified_pair",
                               pair_direction=direction(delta,delta,BANDS[band_name]) if qualified else "unresolved",
                               baseline_record=base.get("parent_left") if base else "",
                               variant_record=row.get("parent_left")))
    return paired


def stability_matrix(pairs):
    groups=defaultdict(list)
    fields=("method","variant","speed_ms","target","quantity")
    for pair in pairs:
        groups[tuple(pair[key] for key in fields)].append(pair)
    result=[]
    for key,rows in sorted(groups.items(),key=lambda entry:str(entry[0])):
        usable=[row for row in rows if row["qualified_pair"]]
        values=[row["delta"] for row in usable]
        algebraic = [row for row in rows if row["numerical_pair"]]
        algebraic_values = [row["delta"] for row in algebraic]
        num_lo,num_hi = (min(algebraic_values),max(algebraic_values)) if algebraic_values else (None,None)
        lo,hi=(min(values),max(values)) if values else (None,None)
        qualified=len(usable)
        band=rows[0]["meaningful_band"]
        per_setting={r["pair_direction"] for r in usable}
        conclusion=direction(lo,hi,band)
        signatures={matching_signature(row) for row in usable}
        flips={"increase","decrease"}<=per_setting
        if flips:
            conclusion="reversal"
        elif qualified != len(rows) or len(signatures)<2:
            conclusion="insufficient_paired_settings" if qualified else "unresolved"
        result.append(dict(zip(fields,key,strict=True),paired_settings=qualified,attempted_settings=len(rows),
                           supported_setting_signs="/".join(sorted(per_setting)),delta_min=lo,delta_max=hi,
                           band=band,reversed=flips,sign_stability=conclusion,
                           algebraic_pair_count=len(algebraic),algebraic_delta_min=num_lo,algebraic_delta_max=num_hi,
                           algebraic_direction=direction(num_lo,num_hi,band),
                           validation="numerical_only_no_B19_physical_measurement"))
    return result


def saved_events(filename):
    if filename.suffix.lower()==".json":
        raw = json.loads(filename.read_text(encoding="utf-8-sig"))
        rows = raw["events"] if isinstance(raw,dict) else raw
        if isinstance(rows,dict):
            rows=[rows]
        return [dict(item.get("track",{})) | item for item in rows]
    with filename.open(encoding="utf-8-sig",newline="") as stream:
        return list(csv.DictReader(stream))


def event_comparisons(event_files, semispan):
    samples=[]
    for filename in event_files:
        for i,raw in enumerate(saved_events(filename),start=1):
            method=str(field(raw,"method","method_id",default=""))[:1]
            if method not in METHODS:
                continue
            scope=field(raw,"scope","comparison_scope",default="common")
            variant=variant_name(raw)
            if scope not in {"common","controlled","research"} or variant not in VARIANTS:
                continue
            speed = speed_key(finite(field(raw,"speed_ms")))
            conditional=finite(field(raw,"limit_speed_ms","conditional_speed_ms","event_speed_ms"))
            raw_target=field(raw,"event_kind","target","event",default="")
            is_speed = conditional is not None or "conditional" in raw_target or "root" in raw_target
            whole=truth(field(raw,"whole_wing_event_supported","whole_wing_supported","event_eligible","supported",default=False))
            anchor=truth(field(raw,"connected_higher_speed_anchor_established","connected_speed_branch",default=False))
            alpha=finite(field(raw,"event_alpha_deg","local_event_alpha_deg"))
            bracket=field(raw,"event_alpha_bracket_deg","alpha_interval_deg")
            if not isinstance(bracket,(tuple,list)) or len(bracket)!=2:
                bracket=(field(raw,"event_alpha_lo_deg"),field(raw,"event_alpha_hi_deg"))
            lo,hi=map(finite,bracket)
            qualified=whole and (anchor and conditional is not None if is_speed else alpha is not None)
            location=finite(field(raw,"event_eta","eta","limiting_fraction"))
            y=finite(field(raw,"limiting_y_m","event_y_m","station_m"))
            if location is None:
                location=abs(y)/semispan if y is not None else None
            samples.append(dict(method=method,variant=variant,configuration=str(field(raw,"configuration",default="primary")),
                                resolution=str(field(raw,"resolution","half_panels",default="unspecified")),
                                branch=str(field(raw,"branch",default="unspecified")),
                                speed_ms=None if is_speed else speed,
                                target="conditional_limit_speed" if is_speed else "first_local_limit",
                                limit_speed_ms=conditional,event_eta=location,event_y_m=y,event_alpha_deg=alpha,
                                event_alpha_lo_deg=lo,event_alpha_hi_deg=hi,event_lift_n=finite(field(raw,"event_lift_n")),
                                incidence_attempted=field(raw,"incidence_attempted","scheduled_states"),
                                whole_wing_event_supported=whole,connected_higher_speed_anchor=anchor,
                                numerical_match=qualified,qualified_match=qualified,
                                origin=filename.name,
                                parent_left=field(raw,"record_id","event_id",default=f"{filename.name}:{i}"),
                                failure_reason=status_reason(raw)))
    paths=defaultdict(list)
    scope=("method","variant","configuration","resolution","branch")
    for event in samples:
        paths[tuple(event[k] for k in scope)].append(event)
    for key,events in paths.items():
        if any(r["target"]=="conditional_limit_speed" for r in events):
            continue
        high_candidates=[r for r in events if r["speed_ms"]==max(SPEEDS)]
        anchored=any(r["qualified_match"] for r in high_candidates)
        reason="no_supported_weight_crossing_with_direct_resolve" if anchored else "no_supported_high_speed_anchor"
        if not high_candidates:
            reason="high_speed_anchor_not_sampled_on_this_path"
        samples.append(dict(zip(scope,key,strict=True),target="conditional_limit_speed",speed_ms=None,
                            numerical_match=False,qualified_match=False,connected_higher_speed_anchor=anchored,
                            origin="joint_event_coverage",failure_reason=reason))
    return samples


def cross_method_stability(matrix):
    """Compare numerical signs at the same physical target without merging solver means."""
    fields=("variant","speed_ms","target","quantity")
    grouped=defaultdict(dict)
    for row in matrix:
        key=tuple(row[k] for k in fields)
        grouped[key][row["method"]]=row
    rows=[]
    for key,methods in sorted(grouped.items(),key=lambda item:str(item[0])):
        signs={method:methods.get(method,{}).get("algebraic_direction","unresolved") for method in METHODS}
        qualified={method:methods.get(method,{}).get("sign_stability","unresolved") for method in METHODS}
        signed={method:sign for method,sign in signs.items() if sign in {"increase","decrease"}}
        if len(set(signed.values()))>1:
            outcome="opposed_numerical_directions"
        elif len(signed)==len(METHODS):
            outcome="all_methods_same_numerical_direction"
        else:
            outcome="missing_or_inconclusive_numerical_direction"
        rows.append(dict(zip(fields,key,strict=True),
                         **{f"{method}_algebraic_direction":signs[method] for method in METHODS},
                         **{f"{method}_screened_direction":qualified[method] for method in METHODS},
                         signed_methods=len(signed), outcome=outcome, physical_validation="unavailable"))
    return rows


def decision_rows(matches, stability, events):
    result=[]
    factors={"sweep_fwd":"sweep","sweep_aft":"sweep","twist_less":"twist","twist_more":"twist","taper_less":"taper",
             "taper_more":"taper","foil_mh45":"airfoil","foil_s8036":"airfoil"}
    for method in METHODS:
        for factor in sorted(set(factors.values())):
            variants=[name for name,value in factors.items() if value==factor]
            for observable in ("attached_load_transfer","weight_matched_reserve","first_local_encounter","conditional_limit_speed",
                               "observed_separation","controllability"):
                paired=None
                if observable=="attached_load_transfer":
                    candidates=[row for row in matches if row["method"]==method and row["variant"] in variants and
                                row["target"] in LOWER]
                    valid=[row for row in candidates if row["qualified_match"]]
                    paired=[row for row in stability if row["method"]==method and row["variant"] in variants and
                            row["target"] in LOWER and row["quantity"] in {"outer_lift_share","elevon_lift_share"}
                            and row["algebraic_pair_count"]>0]
                elif observable=="weight_matched_reserve":
                    valid=[row for row in matches if row["method"]==method and row["variant"] in variants and row["target"]=="weight"
                           and row["qualified_match"] and row.get("outer_max_u") is not None]
                elif observable in ("first_local_encounter","conditional_limit_speed"):
                    valid=[row for row in events if row["method"]==method and row["variant"] in variants and row["qualified_match"] and
                           row["target"]==("conditional_limit_speed" if observable=="conditional_limit_speed" else "first_local_limit")]
                else:
                    valid=[]
                disposition="diagnostic only" if valid else "unresolved"
                result.append(dict(method=method,specimen="B19",design_factor=factor,observable=observable,
                                   disposition=disposition,supported_samples=len(valid),
                                   algebraic_regional_pairs=None if paired is None else sum(r["algebraic_pair_count"] for r in paired),
                                   numerical_speed_samples="/".join(str(s) for s in sorted({r["speed_ms"] for r in valid
                                                                                             if r["speed_ms"] is not None})),
                                   physical_validation="unavailable"))
    return result


def plot(folded, margins, out):
    import os
    os.environ.setdefault("MPLBACKEND","Agg")
    from matplotlib import pyplot as plt

    figure,axes=plt.subplots(2,3,figsize=(12.6,6.3),sharex=True,layout="constrained")
    formats=(("cl_0.05","CL 0.05","#13688d"),("cl_0.10","CL 0.10","#b6552a"),("weight","Weight demand","#644e78"))
    for index,method in enumerate(METHODS):
        for target,label,color in formats:
            cand=[row for row in folded if row["method"]==method and row["variant"]=="base" and row["target"]==target and row["speed_ms"]==8.]
            groups=defaultdict(list)
            for row in cand:
                groups[row["parent_left"],row["parent_right"]].append(row)
            for slot,rows in enumerate(groups.values()):
                mid=[(r["y_lo_m"]+r["y_hi_m"])*500 for r in rows]
                axes[0,index].plot(mid,[r["wind_lift_per_span_n_m"] for r in rows],color=color,alpha=.65,
                                  linestyle="-" if rows[0]["qualified_match"] else ":",
                                  label=label if slot==0 else None)
            supported=[r for r in margins if r["method"]==method and r["variant"]=="base" and
                       r["target"]==target and r["speed_ms"]==8. and r["matched_numerical_demand"]]
            paths=defaultdict(list)
            for row in supported:
                paths[row["record_id"]].append(row)
            for group in paths.values():
                same_side=[r for r in group if r["y_signed_m"]>=0]
                same_side.sort(key=lambda r:r["y_signed_m"])
                axes[1,index].plot([r["y_signed_m"]*1000 for r in same_side],
                                   [float("nan") if r["reserve"] is None else r["reserve"] for r in same_side],
                                   color=color,marker=".",markersize=2,alpha=.7,
                                   linestyle="-" if group[0]["case_attached_supported"] else ":")
        axes[0,index].set_title(method)
        axes[1,index].set_xlabel("Distance from centerline (mm)")
    axes[0,0].set_ylabel("Wind-axis lift (N/m), folded")
    axes[1,0].set_ylabel("Section reserve (1 - U)")
    for axis in axes.flat:
        axis.grid(alpha=.24)
        if not axis.has_data():
            axis.text(.5,.5,"No supported output",ha="center",va="center",transform=axis.transAxes)
    for axis in axes[0]:
        if axis.get_legend_handles_labels()[0]:
            axis.legend(frameon=False,fontsize=7)
    figure.suptitle("B19 at 8 m/s | Numerical loading, with gaps in section reserve")
    figure.savefig(out/"b19-span-margin.png",dpi=155)
    plt.close(figure)


def direction_plot(pairs, out):
    """Show conservative paired algebraic ranges and mark supported subsets."""
    import os
    os.environ.setdefault("MPLBACKEND","Agg")
    from matplotlib import pyplot as plt
    from matplotlib.lines import Line2D

    study_variants = VARIANTS[1:]
    figure,axes=plt.subplots(2,2,sharex=True,sharey=True,figsize=(12,7.5))
    figure.subplots_adjust(left=.10,right=.985,bottom=.15,top=.89,wspace=.055,hspace=.12)
    palette={"A":"#2a6d8f","B":"#cd6136","C":"#587843"}
    for panel,(target,quantity) in zip(axes.flat,[(target,q) for target in LOWER
                                  for q in ("outer_lift_share","elevon_lift_share")],strict=True):
        panel.axvspan(-.02,.02,color="#eae9e5")
        panel.axvline(0,color="#666666",linewidth=.8,zorder=-1)
        subset=[r for r in pairs if r["speed_ms"]==8. and r["target"]==target and r["quantity"]==quantity]
        for i,variant in enumerate(study_variants):
            for step,method in zip((-.2,0.,.2),METHODS,strict=True):
                cases=[r for r in subset if r["variant"]==variant and r["method"]==method and r["numerical_pair"]]
                if not cases:
                    panel.scatter(0,i+step,marker="x",color="#aaaaaa",s=13)
                    continue
                changes=[r["delta"] for r in cases]
                low,high=min(changes),max(changes)
                qualified=all(r["qualified_pair"] for r in cases)
                color=palette[method]
                panel.plot([low,high],[i+step,i+step],color=color,linestyle="-" if qualified else ":",
                           linewidth=1.4)
                panel.scatter([low,high],[i+step,i+step],facecolors=color if qualified else "white",
                              edgecolors=color,s=20,linewidths=.8)
        panel.set_title(f"CL {LOWER[target]:.2f}, {quantity.replace('_',' ')}")
        panel.set_yticks(range(len(study_variants)),[v.replace("_"," ") for v in study_variants])
        panel.grid(axis="x",alpha=.22)
    handles=[Line2D([0],[0],color=color,label=method) for method,color in palette.items()]
    handles += [Line2D([0],[0],marker="o",markerfacecolor="white",color="#555555",linestyle=":",
                       label="Algebraic match, attachment unresolved"),
                Line2D([0],[0],marker="x",color="#aaaaaa",linestyle="none",label="No paired numerical loads")]
    figure.legend(handles=handles,loc="lower center",bbox_to_anchor=(.5,.013),ncols=5,frameon=False,fontsize=8)
    figure.supxlabel("Variant minus base regional lift share | gray band is +/-0.02",y=.069,fontsize=9)
    figure.suptitle("B19 at 8 m/s | Numerical direction on two low lift controls")
    figure.savefig(out/"b19-share-direction.png",dpi=155)
    plt.close(figure)


def incidence_plot(cases, out):
    """Plot direct states and the historical coverage independently of fit extrapolation."""
    import os
    os.environ.setdefault("MPLBACKEND","Agg")
    from matplotlib import pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    archive=json.loads(FROZEN.read_text(encoding="utf-8"))
    weight=archive["issue_baseline"]["mass_kg"]*GRAVITY
    area=archive["geometry"]["main_wing_reference_area_m2"]
    rho=archive["issue_baseline"]["atmosphere"]["density_kg_m3"]
    need=2*weight/(rho*64*area)
    figure,axes=plt.subplots(1,3,figsize=(12.5,4.9),sharex=True,sharey=True,layout="constrained")
    names={"A":"A | Lifting line","B":"B | AVL streamwise","C":"C | Rib-aligned VSM"}
    palette={"primary":"#196587","secondary":"#b7652f"}
    fit_colors={"fit":"#ddd9ef","tested":"#cbdce3"}
    any_failed=False
    for axis,method in zip(axes,METHODS,strict=True):
        lookup=DOCS/"attached"/f"native-{method.lower()}-baseline.json"
        if lookup.exists():
            baseline=json.loads(lookup.read_text(encoding="utf-8"))
            fit=baseline.get("fit_CL")
            if fit:
                axis.axhspan(min(fit),max(fit),color=fit_colors["fit"],alpha=.65)
            if method=="B":
                experiment=next((r for r in baseline.get("fitted",[]) if r["case"]=="bare-neutral-cl"
                                 and r["factor_scale"]==1.),None)
                if experiment:
                    tested=experiment["load_coverage"]["tested_CL_bounds"]
                    axis.axhline(max(tested),linestyle="-.",color="#7295a5",linewidth=1)
        mask=[row for row in cases if row["method"]==method and row["variant"]=="base" and row["scope"]=="common"
              and row["speed_ms"]==8. and row["alpha_deg"] is not None and not row["demand_target"]
              and row["resolution"] in {"primary","secondary"} and row["branch"] in {"up","independent"}
              and row["configuration"] not in {"branch_check","primary_timing"}]
        for res,color in palette.items():
            pool=[row for row in mask if row["resolution"]==res]
            supported=[r for r in pool if r["numerical"] and r["cl"] is not None and r["load_branch_supported"]]
            screened=[r for r in pool if r["numerical"] and r["cl"] is not None and not r["load_branch_supported"]]
            failed=[r for r in pool if not r["numerical"] or r["cl"] is None]
            axis.scatter([r["alpha_deg"] for r in supported],[r["cl"] for r in supported],c=color,s=24,zorder=4)
            axis.scatter([r["alpha_deg"] for r in screened],[r["cl"] for r in screened],edgecolors=color,
                         facecolors="none",s=30,zorder=3)
            any_failed = any_failed or bool(failed)
            axis.scatter([r["alpha_deg"] for r in failed],[.035]*len(failed),marker="x",c=color,s=18,
                         transform=axis.get_xaxis_transform(),zorder=4)
        axis.axhline(need,color="#353737",linestyle="--",linewidth=1.2)
        axis.grid(alpha=.2)
        axis.set(title=names[method],xlabel="Wing incidence (deg)")
    axes[0].set_ylabel("Aircraft CL")
    figure.suptitle("B19 base at 8 m/s | Direct samples and weight demand")
    parts=[Line2D([],[],marker="o",linestyle="none",color=color,label=f"{name.capitalize()} mesh") for name,color in palette.items()]
    parts+= [Line2D([],[],marker="o",markerfacecolor="white",markeredgecolor="#4c4c4c",linestyle="none",
                   label="Attachment unresolved"),
             Line2D([],[],color="#353737",linestyle="--",label=f"Weight demand CL {need:.3f}"),
             Patch(color=fit_colors["fit"],label="Legacy 0-4 deg fit CL range"),
             Line2D([],[],color="#7295a5",linestyle="-.",label="Legacy AVL tested CL ceiling")]
    if any_failed:
        parts.append(Line2D([],[],marker="x",linestyle="none",color="#4c4c4c",label="Failed direct attempt"))
    figure.legend(handles=parts,loc="outside lower center",ncols=3,frameon=False,fontsize=8)
    figure.savefig(out/"b19-direct-lift.png",dpi=155)
    plt.close(figure)


def reduce(state_files,event_files,out,*,plots=False,refused_files=()):
    out.mkdir(parents=True,exist_ok=True)
    semispan,elevon=station_rules()
    edges=folded_edges(semispan,elevon)
    cases,failures,margins,bins,paths=[],[],[],{},defaultdict(list)
    record_ids=set()
    for source in state_files:
        for sequence,(raw,strips) in enumerate(rows_from_jsonl(source),start=1):
            if str(field(raw,"dataset",default="B19")).lower().startswith("rpi") or variant_name(raw).startswith("rpi_"):
                continue
            row,forces=extract_case(raw,strips,source.parent.name+"/"+source.name,sequence,edges,elevon)
            rid=row["record_id"]
            if rid in record_ids:
                raise ValueError(f"Duplicate B19 record ID {rid}")
            record_ids.add(rid)
            cases.append(row)
            paths[path_key(row)].append(row)
            if forces is not None:
                bins[rid]=forces
            if row["demand_target"] and row["speed_ms"]==8. and row["variant"]=="base":
                for strip in strip_rows(strips):
                    values=strip_values(strip)
                    if values is None:
                        continue
                    _,_,_,y=values
                    utilization=reserve_value(strip)
                    margin=finite(field(strip,"event_margin","angle_margin_deg","demand_margin_cl","cl_margin"))
                    reserve=1.-utilization if utilization is not None and (margin is None or margin>=0.) else None
                    margins.append(dict(record_id=rid,method=row["method"],variant=row["variant"],speed_ms=8.,
                                        target=row["demand_target"],y_signed_m=y,reserve=reserve,
                                        case_attached_supported=row["load_branch_supported"],
                                        failure_reason=row["failure_reason"]))
            if not row["numerical"] or not row["span_loads_supported"] or row["failure_reason"] or (
                row["scope"]=="common" and not row["load_branch_supported"]
            ):
                failures.append({**row,"failure_scope":"native_state_or_domain"})
    for refusal in refused_files:
        prior=json.loads(refusal.read_text(encoding="utf-8-sig"))
        for rejected in (*prior.get("states",[]),*prior.get("demands",[])):
            if rejected.get("failure_reason"):
                failures.append(dict(rejected,origin=refusal.name,failure_scope="superseded_backend_refusal"))
    matches,folded=paired_matches(paths,bins,edges,elevon)
    matched_ids={row["parent_left"] for row in matches
                 if row["numerical_match"] and row["match_type"]=="direct"}
    for strip in margins:
        strip["matched_numerical_demand"]=strip["record_id"] in matched_ids
    for match in matches:
        if not match["qualified_match"]:
            failures.append({**match,"failure_scope":"matched_demand"})
    events=event_comparisons(event_files,semispan)
    for event in events:
        if not event["qualified_match"]:
            failures.append({**event,"failure_scope":"event"})
    pairs=metric_deltas(matches,MATCH_METRICS,comparison_key)+metric_deltas(events,EVENT_METRICS,comparison_key)
    matrix=stability_matrix(pairs)
    decisions=decision_rows(matches,matrix,events)
    for name,rows in (("cases",cases),("matched-demands",matches),("common-span-loads",folded),("native-span-margin",margins),
                      ("events",events),("paired-deltas",pairs),("sign-stability",matrix),
                      ("cross-method-stability",cross_method_stability(matrix)),
                      ("decision-table",decisions),("failures",failures)):
        write_csv(out/f"b19-{name}.csv",rows)
    if plots:
        plot(folded,margins,out)
        direction_plot(pairs,out)
        incidence_plot(cases,out)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--states",type=Path,action="append",required=True)
    parser.add_argument("--events",type=Path,action="append",default=[])
    parser.add_argument("--refusals",type=Path,action="append",default=[])
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--plots",action="store_true")
    args=parser.parse_args()
    reduce(args.states,args.events,args.output,plots=args.plots,refused_files=args.refusals)


if __name__=="__main__":
    main()
