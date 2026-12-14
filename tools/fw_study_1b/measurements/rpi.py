"""Retrospective RPI interval bookkeeping for observed surface reverse flow."""

import json

from tools.fw_study_1b.compare.core import METHODS, finite, field, truth, write_csv
from .reduce import csv_rows
from tools.fw_study_1b.compare.reduce import saved_events


SHAPES = ("nominal", "te_sweep_rounding")
INCIDENCE_RESOLUTION_DEG = 2.
LOCATION_RESOLUTION_SEMISPAN = .10


def score_interval(lower, upper, prediction):
    if None in (lower,upper,prediction):
        return None
    if lower>upper:
        raise ValueError("RPI observation interval is inverted")
    return prediction-lower if prediction<lower else prediction-upper if prediction>upper else 0.


def interval_field(value):
    if isinstance(value,str):
        try:
            value=json.loads(value)
        except ValueError:
            return None,None
    if not isinstance(value,(tuple,list)) or len(value)!=2:
        return None,None
    lo,hi=map(finite,value)
    return (lo,hi) if lo is not None and hi is not None and lo<=hi else (None,None)


def model_angle(item):
    explicit=finite(field(item,"event_alpha_deg","local_event_alpha_deg","alpha_deg","limit_alpha_deg"))
    a,b=interval_field(field(item,"alpha_interval_deg","event_alpha_bracket_deg"))
    if a is None:
        a,b=(finite(field(item,key)) for key in ("event_alpha_lo_deg","event_alpha_hi_deg"))
    return explicit if explicit is not None else (a+b)/2 if a is not None and b is not None else None


def reduce_rpi(observations, model_inputs, output):
    records=csv_rows(observations)
    models={}
    for path in model_inputs:
        for item in saved_events(path):
            specimen=field(item,"specimen_id","variant","case_id")
            if not specimen or not specimen.startswith("rpi_"):
                continue
            method=str(field(item,"method","method_id",default=""))[:1]
            if method not in METHODS:
                continue
            geometry=field(item,"geometry_variant","fixture","representation",default="nominal")
            if geometry in {"primary","baseline",specimen}:
                geometry="nominal"
            if geometry not in SHAPES:
                raise ValueError(f"Unrecognized RPI geometry variant {geometry!r} in {path}")
            key=method,specimen,geometry
            # Different numerical resolutions and retained trials are preserved,
            # never collapsed silently into a uniquely measured physical event.
            models.setdefault(key,[]).append(item)
    result=[]
    for source in records:
        specimen=source["specimen_id"]
        obs_a,obs_b=(finite(source[k]) for k in ("last_clear_deg","first_reversed_deg"))
        eta0,eta1=(finite(source[k]) for k in ("eta_min","eta_max"))
        censored=obs_a is None or obs_b is None
        eta_width=eta1-eta0 if eta0 is not None and eta1 is not None else None
        measured_location=eta_width is not None and eta_width<1.
        localizable=measured_location and not censored
        for method in METHODS:
            row=dict(source,method=method,observation_left_or_right_censored=censored,
                     observed_angle_bracket_available=not censored,
                     observed_angle_resolution_pass=not censored and obs_b-obs_a<=INCIDENCE_RESOLUTION_DEG,
                     observed_location_interval_width_eta=eta_width,
                     observed_location_interval_descriptive_available=localizable,
                     observed_location_resolution_pass=localizable and eta_width<=LOCATION_RESOLUTION_SEMISPAN,
                     physical_station_threshold_eligible=False,
                     physically_equivalent_event=False)
            for shape in SHAPES:
                candidates=models.get((method,specimen,shape),[])
                if len(candidates)!=1:
                    raise ValueError(f"Expected one RPI event attempt for {method}/{specimen}/{shape}; found {len(candidates)}")
                item=candidates[0]
                eligible=(truth(field(item,"whole_wing_event_supported","whole_wing_supported","event_eligible",default=False))
                          and model_angle(item) is not None)
                raw=item.get("native_event",{})
                attempted=field(item,"incidence_attempted",default=field(raw,"scheduled_states"))
                status=str(field(item,"failure_reason","event_status","reason","status",default="incompatible_model_event"))
                row.update({f"{shape}_model_branch":field(item,"branch"),
                            f"{shape}_incidence_states":attempted,
                            f"{shape}_event_eligible":eligible,
                            f"{shape}_event_status":status})
            row["model_attempts"]=len(SHAPES)
            row["eligible_model_events"]=sum(row[f"{shape}_event_eligible"] for shape in SHAPES)
            row["unresolved_model_events"]=row["model_attempts"]-row["eligible_model_events"]
            candidate=models[method,specimen,"nominal"][0] if row["nominal_event_eligible"] else None
            if candidate is None:
                row.update(disposition="abstention",exclusion=row["nominal_event_status"])
            else:
                alpha=model_angle(candidate)
                alpha_low,alpha_high=interval_field(field(candidate,"alpha_interval_deg","event_alpha_bracket_deg"))
                if alpha_low is None:
                    alpha_low,alpha_high=(finite(field(candidate,key)) for key in ("event_alpha_lo_deg","event_alpha_hi_deg"))
                eta=finite(field(candidate,"event_eta","eta_at_first","eta","limiting_fraction"))
                eta_low,eta_high=interval_field(field(candidate,"eta_interval","event_eta_bracket"))
                if eta is None and eta_low is not None and eta_high is not None:
                    eta=(eta_low+eta_high)/2
                row.update(disposition="diagnostic_comparison" if not censored else "observation_censored",
                           model_local_limit_deg=alpha,modeled_alpha_lo_deg=alpha_low,modeled_alpha_hi_deg=alpha_high,
                           model_eta=eta,modeled_eta_lo=eta_low,modeled_eta_hi=eta_high,
                           descriptive_angle_offset_to_observed_interval_deg=score_interval(obs_a,obs_b,alpha),
                           descriptive_eta_offset_to_reported_interval=score_interval(eta0,eta1,eta) if localizable else None,
                           exclusion="" if not censored else "missing_observed_flank")
            row["validation_scope"]="retrospective_surface_reverse_flow_distinct_from_local_polar_limit"
            row["directional_reliability"]="unresolved"
            result.append(row)
    if len(records)!=5 or len(result)!=15:
        raise ValueError("RPI roster requires five published specimens and three methods each")
    write_csv(output,result,fields=("specimen_id","method","branch"))
