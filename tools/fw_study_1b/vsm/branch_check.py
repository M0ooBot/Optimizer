"""Check the ambiguous C CL=0.10 direct point from different seeds."""

from argparse import ArgumentParser
import gzip
import json
from pathlib import Path

from ..geometry.fixtures import CASE_IDS, adapter_geometry, load_fixture
from .peak import is_continuous
from .run import DensePolarTable, Track, emit, write_json


def run(fixtures, source, output, *, case_name="base", lower_subinterval=False, reverse_only=False):
    output.mkdir(parents=True, exist_ok=True)
    fixture = load_fixture(fixtures, case_name)
    table = DensePolarTable(adapter_geometry(fixture))
    with gzip.open(source, "rt", encoding="utf-8") as stream:
        all_rows = [json.loads(line) for line in stream]
    metadata = []
    stem = f"{case_name}-cl010-" + ("lower-subinterval" if lower_subinterval else "seed-check")
    with gzip.open(output / f"{stem}.jsonl.gz", "wt", encoding="utf-8") as stream:
        for n in (32, 64):
            geometry_rows = [r for r in all_rows if r["case"]["speed_ms"] == 8.
                             and r["case"]["panels_per_half"] == n]
            primary = [row for row in geometry_rows if row["case"].get("demand_target") == "cl_0.10"]
            if any(row["case"].get("demand_supported") for row in primary):
                metadata.append(dict(variant=case_name, panels_per_half=n, reason="primary_direct_match_available"))
                continue
            prior = next((row for row in primary if row["case"].get("failure_reason") == "direct_branch_disagreement"
                          and row["case"]["attempt_stage"] == "demand_refinement"), None)
            if prior is None or prior["case"].get("demand_residual_n") is None:
                metadata.append(dict(variant=case_name, panels_per_half=n, reason="no_bracketed_proposal_to_split"))
                continue
            c = prior["case"]
            around = {row["case"]["record_id"]: row for row in geometry_rows}
            upper = around[c["demand_initial_bracket"][1]]
            if lower_subinterval:
                earlier = around[c["demand_initial_bracket"][0]]
                target = c["required_lift_n"]
                connected = (is_continuous(earlier, prior) and earlier["case"]["operating_polar_supported"]
                             and c["operating_polar_supported"] and earlier["case"]["lift_n"] <= target <= c["lift_n"])
                result = dict(
                    variant=case_name, panels_per_half=n, original_record_id=c["record_id"],
                    original_refusal=c.get("failure_reason"),
                    earlier_record_id=earlier["case"]["record_id"], lower_subinterval_connected=connected,
                    original_residual_n=c["demand_residual_n"], upper_parent_discarded=upper["case"]["record_id"],
                )
                if connected:
                    track = Track(fixture, table, 8., n, branch="lower_connected",
                                  configuration="cl_0.10_lower_subinterval", primary_budget=3)
                    last = track.demand([earlier, prior], "cl_0.10", target)["case"]
                    for row in track.rows:
                        row["case"]["scope"] = "diagnostic"
                    result.update(diagnostic_matched=last["demand_supported"],
                                  diagnostic_target_residual_n=last["demand_residual_n"],
                                  diagnostic_alpha_deg=last["alpha_deg"], diagnostic_cl=last.get("cl"),
                                  diagnostic_refusal=last.get("failure_reason"),
                                  test_record_ids=[row["case"]["record_id"] for row in track.rows])
                    emit(stream, track.rows)
                metadata.append(result)
                continue
            for name, initial in ((("reverse_seed", upper),) if reverse_only else
                                  (("reverse_seed", upper), ("fresh", None))):
                track = Track(fixture, table, 8., n, branch=name, configuration="cl_0.10_seed_check")
                recovered = track.evaluate(c["alpha_deg"], initial, stage="independent_seed_diagnostic")
                r = recovered["case"]
                r["scope"] = "diagnostic"
                compare = dict(
                    variant=case_name, initial_branch=name, panels_per_half=n, alpha_deg=c["alpha_deg"],
                    original_record_id=c["record_id"], diagnostic_record_id=r["record_id"],
                    original_refusal=c.get("failure_reason"), original_residual_n=c["demand_residual_n"],
                    comparison_made=r["operating_polar_supported"],
                    diagnostic_weight_conclusion="not_applicable_to_this_shared_lower_CL_control",
                )
                if compare["comparison_made"]:
                    local = [abs(v["alpha_section_deg"] - z["alpha_section_deg"]) for v, z in zip(
                        recovered["strips"], prior["strips"], strict=True,
                    )]
                    i = max(range(len(local)), key=local.__getitem__)
                    compare.update(diagnostic_cl=r["cl"], delta_cl=r["cl"] - c["cl"],
                                   diagnostic_target_residual_n=r["lift_n"] - c["required_lift_n"],
                                   max_alpha_section_difference_deg=local[i],
                                   max_difference_station_mm=abs(recovered["strips"][i]["y_m"]) * 1000)
                metadata.append(compare)
                emit(stream, track.rows)
    write_json(output / f"{stem}.json", dict(variant=case_name,
        data=metadata, effect="The original paired demand classification is retained.",
    ))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=CASE_IDS, default="base")
    parser.add_argument("--lower-subinterval", action="store_true")
    parser.add_argument("--reverse-only", action="store_true")
    args = parser.parse_args()
    run(args.fixtures, args.source, args.output, case_name=args.case,
        lower_subinterval=args.lower_subinterval, reverse_only=args.reverse_only)
