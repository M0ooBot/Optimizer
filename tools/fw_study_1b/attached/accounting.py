"""Count aerodynamic attempts across the retained A/B workloads."""

from argparse import ArgumentParser
from collections import Counter
import csv
from io import TextIOWrapper
import json
from pathlib import Path
from tarfile import open as open_tar

from tools.aero29.baseline.freeze import write_json
from tools.aero29.sections.benchmark import write_csv


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def summarize(method, scope, groups):
    states = [row for group in groups for row in group["states"]]
    calls = [call for group in groups for call in group["calls"]]
    numerical = sum(row["numerical_state_valid"] for row in states)
    stages = Counter(row["work_stage"] for row in states)
    return dict(method=method, scope=scope, groups=len(groups), state_attempts=len(states),
                numerical_states=numerical, refused_states=len(states)-numerical,
                native_process_or_ll_calls=len(calls), native_incidence_requests=sum(len(call["angles"]) for call in calls),
                call_failures=sum(call["status"] != "ok" for call in calls), retries=sum(g["retries"] for g in groups),
                verified_speed_reuse=sum(bool(row.get("normalized_speed_reuse")) for row in states),
                max_unique_angles=max((len(g["states"]) for g in groups), default=0),
                load_refinements=stages["load-refine"], event_refinements=stages["event-refine"])


def inventory(output):
    rows = []
    for method in ("A", "B"):
        for scope, paths in (
            ("common_matrix", (output/"states"/method).glob("*/*/v-*/batch.json")),
            ("historical_root_probes", (output/"historical"/method).glob("v-*/batch.json")),
            ("rpi_retrospective", (output/"rpi"/method).glob("*/*/batch.json")),
        ):
            rows.append(summarize(method, scope, [read(path) for path in sorted(paths)]))
        timing = read(output/f"{method}-timing.json")["trials"]
        trial_states = sum(row["attempted"] for row in timing)
        trial_success = sum(row["direct_numerical_states"] for row in timing)
        rows.append(dict(method=method, scope="candidate_timing", groups=len(timing),
                         state_attempts=trial_states, numerical_states=trial_success,
                         refused_states=trial_states-trial_success,
                         native_process_or_ll_calls=sum(row["calls"] for row in timing),
                         native_incidence_requests=sum(len(call["angles"]) for row in timing
                                                       for call in row["retained_calls"]),
                         call_failures=sum(call["status"] != "ok" for row in timing for call in row["retained_calls"]),
                         retries=sum(row["retries"] for row in timing), verified_speed_reuse=0,
                         max_unique_angles=max(row["attempted"] for row in timing),
                         load_refinements=sum(row["direct_load_refinements"] for row in timing),
                         event_refinements=sum(row["event_refinements"] for row in timing)))
    native_a = read(output/"native-a-baseline.json")
    count = len(native_a["fit_alpha_deg"])
    rows.append(dict(method="A", scope="native_w7_fit", groups=1, state_attempts=count, numerical_states=count,
                     refused_states=0, native_process_or_ll_calls=count, native_incidence_requests=count))
    for scope, filename in (("native_avl_fit", "native-b-baseline.json"),
                            ("initial_alternate_avl_fit", "b-alternate-mesh-native-fit.json"),
                            ("independent_avl_speed_parity", "b-stock-avl-speed-scaling.json")):
        result = read(output/filename)
        calls = result["calls"]
        count = sum(len(row["angles"]) for row in calls)
        rows.append(dict(method="B", scope=scope, groups=len(calls), state_attempts=count, numerical_states=count,
                         refused_states=0, native_process_or_ll_calls=len(calls), native_incidence_requests=count,
                         call_failures=sum(call["status"] != "ok" for call in calls)))
    rows.append(summarize("B", "original_secondary_192_refusal",
                          [read(output/"b-secondary-target192-refusal.json")]))
    write_csv(output/"attempt-accounting.csv", rows)

    sections = Counter()
    with open_tar(output/"targeted-xfoil-raw.tar.gz", "r:gz") as archive:
        for name in archive.getnames():
            if name.endswith("/points.csv"):
                with TextIOWrapper(archive.extractfile(name), encoding="utf-8") as stream:
                    for row in csv.DictReader(stream):
                        sections["xfoil_angle_requests"] += 1
                        sections["xfoil_angles_with_cl"] += bool(row["cl"])
                sections["section_conditions"] += 1
    write_json(output/"attempt-accounting.json", dict(
        scope="Attached A/B work only. Study 1B S8036 measurement replays, drawing sensitivity and VSM are reported separately.",
        total_candidate_states={method: sum(row["state_attempts"] for row in rows if row["method"] == method)
                                for method in ("A", "B")},
        candidate_accounting_note="Unique states per workload group; demand annotations are aliases of direct states.",
        native_incidence_requests_note="Counts incidences sent to a solver, including those in interrupted batches. "
                                       "An interrupted batch may not have reached every requested state.",
        orchestration_stops=[
            "LL16 baseline runner stopped after the complete 8 m/s batch so a separate worker could use the amended speed schedule.",
            "LL16 variant runner stopped after the complete taper_more batch to avoid duplicating the dedicated airfoil worker.",
        ],
        stock_w7_scope="Two actual LL fit states, followed by the original section-polar root search.",
        section_source_sensitivity=dict(sections), repeated_section_source_batches=2,
        new_physical_specimen_runs=0,
        limits=dict(unique_angles_per_group=24, refinements_per_target=4, event_refinements_per_group=8, retries_per_state=1,
                    controlled_Ll16_workers_max=3, targeted_xfoil_workers=4, math_threads_per_worker=1,
                    maximum_standalone_artifact_bytes=45_000_000),
    ))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    inventory(parser.parse_args().out)
