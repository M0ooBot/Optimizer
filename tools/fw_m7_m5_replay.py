"""Project the sealed M5 B19 selector onto native cases already measured by M7."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from planeopt.fw_results_adapters import _verify_mission_case, sparse_observation_status
from planeopt.fw_successor_mission import _common, _report, _travel, fingerprint, full_day_guard
from planeopt.fw_successor_reduction import roll_schedule
from planeopt.fw_successor_roster import build_roster
from planeopt.fw_successor_store import EvidenceError
from tools.fw_m7_compare import (
    M5_ARMS, M5_RELEASE, case_index, compare_metrics, load_m5, load_m7, logical_key,
    pick, reconcile, reduction_switches, require_b19_screen, value,
)


def verified_avl_starts(run, records):
    """Count only starts with a bound saved trace and a matching per-case ledger."""
    data = run["data"]
    trace = data.get("scheduler_evidence") or {}
    path = run["source"].parent / "scheduler.json"
    if trace.get("file") != path.name or not path.is_file() or path.resolve() != path:
        return None, "The bound M7 scheduler trace is unavailable"
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != trace.get("sha256"):
        return None, "The M7 scheduler trace differs from its recorded SHA-256"
    events = value(json.loads(raw), "events", "native_and_observations")
    if not isinstance(events, list):
        return None, "The bound M7 scheduler trace lacks a native event ledger"
    starts, finishes = {}, {}
    for row in events:
        if row.get("method") != "avl" or row.get("event") not in ("native_started", "native_finished"):
            continue
        attempt, key = row.get("attempt_id"), row.get("case_id")
        book = starts if row["event"] == "native_started" else finishes
        if not attempt or attempt in book or key not in records:
            return None, "The AVL ledger contains a repeated attempt or an unbound case"
        book[attempt] = key
    if starts != finishes:
        return None, "The AVL starts and reaps do not match by attempt and case"
    counts = Counter(starts.values())
    if (len(starts) != value(data, "work", "method_counts", "avl", "native_attempts_started")
            or any(counts[key] != row.get("counts", {}).get("process_starts", 0) for key, row in records.items())):
        return None, "The AVL starts do not reconcile with the saved run and per-case counters"
    return counts, None


def project_work(counts, reason, current_records, selected, historical):
    historical_counts = Counter({row["id"]: row["counts"].get("process_starts", 0)
                                 for row in historical["mission_result"]["records"].values()})
    old_roll = sum(historical_counts[row["id"]] for row in historical["mission_result"]["records"].values()
                   if row["phase"] == "roll")
    old_other = sum(historical_counts.values()) - old_roll
    old_total = value(historical, "counts", "process_starts")
    if old_total != old_roll + old_other:
        raise ValueError("Sealed M5 per-case AVL starts differ from the result total")
    m5 = dict(nonroll=old_other, selected_roll=old_roll, total=old_total)
    if counts is None:
        return dict(historical_m5_avl_starts=m5, measured_m7_avl_starts=None, projected_avl_starts=None, reason=reason)
    actual_roll = sum(count for key, count in counts.items() if current_records[key]["phase"] == "roll")
    actual_other = sum(counts.values()) - actual_roll
    kept_roll = sum(counts[key] for key in selected)
    return dict(historical_m5_avl_starts=m5, measured_m7_avl_starts=dict(
                    nonroll=actual_other, roll=actual_roll, total=actual_other + actual_roll),
                projected_avl_starts=dict(nonroll=actual_other, selected_roll=kept_roll, total=actual_other + kept_roll),
                removed_measured_roll_starts=actual_roll - kept_roll,
                difference_from_historical_m5=actual_other + kept_roll - old_total)


def forecast_check(old, probe, estimate, *, verification_gap=None):
    """Keep forecast accuracy and direct authority distinct on the same signed case."""
    old_forecast = value(old, "state", "reduction_estimate") or {}
    measured_state = probe.get("state", {})
    captured_forecast = measured_state.get("reduction_estimate") or {}
    forecast = dict(probe, execution="estimate-only", state=dict(status="estimate-only", reduction_estimate=estimate))
    missing = [verification_gap] if verification_gap else []
    if old_forecast.get("status") != "estimated":
        missing.append("The historical M5 estimate is unavailable")
    if estimate.get("status") != "estimated":
        missing.append("The replay estimate is unavailable")
    if measured_state.get("status") != "supported" or not measured_state.get("attempts"):
        missing.append("The retained M7 direct probe lacks supported attempts")
    if captured_forecast.get("status") != "estimated":
        missing.append("The measured M7 record lacks a saved forecast")
    if measured_state.get("parent_supported") is not True:
        missing.append("The direct probe lacks a supported parent for authority")
    return dict(
        historical_case_id=old["id"], measured_case_id=probe["id"], sign=probe["sign"], pitch_setting=probe["edge"],
        speed_m_s=probe["condition"]["speed_m_s"], replay_forecast=estimate,
        historical_forecast=old_forecast, saved_m7_forecast=captured_forecast,
        measured_probe=pick(measured_state, ("status", "assessment", "parent_supported", "parent_state_sha256",
                                             "authority_basis", "diagnostic_common_roll_deg", "required_roll_deg",
                                             "travel_margin_deg", "pitch_deg", "parent_lift_n")),
        historical_forecast_to_replay=compare_metrics(old, forecast, (True, True)),
        replay_forecast_to_probe=compare_metrics(forecast, probe, (True, True)) if not verification_gap else {},
        saved_forecast_to_replay=(compare_metrics(dict(forecast, state={"reduction_estimate": captured_forecast}),
                                                  forecast, (True, True)) if not verification_gap else {}),
        evidence_gaps=missing,
    )


def replay(current, historical):
    require_b19_screen(current, "stock-reduced-v1")
    data, old = current["data"], historical["data"]
    if old["mission"]["revision"] != "b19" or reduction_switches(old) != ["powered", "roll"]:
        raise ValueError("Expected the sealed M5 B19 powered/roll arm")
    if reduction_switches(data) != ["powered", "roll"]:
        raise ValueError("Expected the bound M7 powered/roll method")
    mission = data["mission"]
    mission_result = data["mission_result"]
    records, identity = mission_result["records"], mission_result["identity_data"]
    if (fingerprint(mission) != identity.get("mission") or fingerprint(identity) != mission_result.get("identity")):
        raise ValueError("The measured M7 mission and identity do not bind to its retained cases")
    roster = build_roster(mission)
    if set(records) != {row["id"] for row in roster}:
        raise ValueError("The measured M7 records do not account for the reconstructed roster")

    def check_case(key):
        row = records[key]
        if sparse_observation_status(row) is not True:
            return f"The saved M7 case summary has no verified observation binding: {key}"
        try:
            _verify_mission_case(data, current["source"].parent, row, key)
        except EvidenceError as error:
            return str(error)
        return None

    quantities = identity["quantities"]
    guards = full_day_guard([mission["primary"], *mission["variations"]], identity["day_stall"], identity["run_id"])
    travel = _travel(mission)
    common = _common(roster, records, quantities, travel, guards)
    parents = {row["parent"] for row in roster if row["phase"] == "roll"}
    selection_sources = sorted(parents | common["local_travel_deg"].keys())
    for key in selection_sources:
        if gap := check_case(key):
            raise ValueError(f"The historical selection has an unverified launch or common-travel source. {gap}")
    estimates, selection = roll_schedule(roster, records, travel,
                                         value(quantities, "pitch_trim_throw", "pitch_trim_band"),
                                         value(quantities, "helix_angle", "wingtip_helix_min"),
                                         common["diagnostic_roll_deg"], signed=False)
    earlier, observed = case_index(historical), case_index(current)
    if earlier.keys() != observed.keys():
        raise ValueError("Historical and measured B19 logical missions differ")
    historical_selected = {key for key, row in earlier.items()
                           if row["phase"] == "roll" and row["execution"] == "dispatched"}
    current_selected = {logical_key(records[key]) for key in selection}
    if current_selected != historical_selected:
        missing = sorted(earlier[key]["id"] for key in historical_selected - current_selected)
        extra = sorted(observed[key]["id"] for key in current_selected - historical_selected)
        raise ValueError(f"Historical M5 selected roles differ in replay. Missing {missing}. Extra {extra}.")
    if any(records[key]["execution"] != "dispatched" for key in selection):
        raise ValueError("A replay-selected roll role lacks a measured direct M7 case")
    matched = reconcile(historical, current)
    roll_pairs = {pair["second_id"]: pair for pair in matched["pairs"] if pair["phase"] == "roll"}
    if any(not pair["matched_operating_inputs"] for pair in roll_pairs.values()):
        raise ValueError("A historical roll role does not match the measured physical inputs")
    verification = {key: check_case(key) for key in estimates}
    forecast_checks, projected_records = [], dict(records)
    for key, estimate in estimates.items():
        if key in selection:
            continue
        row = records[key]
        old_row = earlier[logical_key(row)]
        if old_row["execution"] != "estimate-only":
            raise ValueError(f"Historical M5 role lacks the declared estimate disposition: {key}")
        forecast_checks.append(forecast_check(old_row, row, estimate, verification_gap=verification[key]))
        projected_records[key] = dict(row, execution="estimate-only", counts={},
                                      state=dict(status="estimate-only", assessment="unresolved", attempts=[],
                                                 reduction_estimate=estimate))
    projected_report = _report(mission, roster, projected_records, quantities, guards, routine=True)
    reports = [old["mission_result"]["report"], mission_result["report"], projected_report]
    counts, reason = verified_avl_starts(current, records)
    work = project_work(counts, reason, records, selection, old)
    work["diagnostics_measured"] = dict(
        historical_m5=dict(flow5=value(old, "flow5", "counts"), vsm=value(historical, "vsm", "counts")),
        current_m7=dict(flow5=value(data, "flow5", "counts"), vsm=value(data, "work", "method_counts", "vsm")),
    )
    nonroll = [dict(pair, m7_avl_starts=counts[pair["second_id"]] if counts is not None else None,
                    m5_avl_starts=pair["counts"][0].get("process_starts", 0))
               for pair in matched["pairs"] if pair["phase"] != "roll"]
    return dict(
        schema="fw-m7-historical-reduction-replay-v1", scope="Solver-free projection from measured B19 evidence",
        historical_m5=dict(label=historical["label"], result_sha256=historical["digest"]),
        measured_m7=dict(run_id=data["run_id"], result_sha256=current["digest"], scheduler_evidence=data["scheduler_evidence"]),
        selector="One limiting parent per speed, all six signed settings at that parent",
        projected_report_policy="M7 reporting rules over the historical selection and projected estimate-only evidence",
        verified_selection_source_case_ids=selection_sources,
        historical_common_travel=pick(value(reports[0], "requirements", "W4"), ("diagnostic_roll_deg", "scope", "governing_case")),
        measured_common_travel=pick(common, ("diagnostic_roll_deg", "scope", "governing_case")),
        retained_direct_roll=[{**roll_pairs[key], "selector_reason": selection[key],
                               "m7_avl_starts": counts[key] if counts is not None else None,
                               "m7_evidence_gap": verification[key],
                               "metrics": {} if verification[key] else roll_pairs[key]["metrics"]} for key in sorted(selection)],
        projected_estimate_only=sorted(forecast_checks, key=lambda row: row["measured_case_id"]),
        nonroll=nonroll, work=work,
        requirements={name: {key: pick(row, ("assessment", "governing_case", "governing_direct_setting",
                                              "primary_matrix_assessment", "tested_settings", "requested_settings"))
                              for key, row in report["requirements"].items()}
                      for name, report in zip(("historical_m5", "measured_m7", "projected_historical_selector"), reports)},
        limitations=["Process-count projection only. Retained cases were executed under the measured M7 policy.",
                     "Estimate-to-probe differences do not confer direct authority on estimates.",
                     "No projected elapsed time, resource use, or qualification decision."],
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("current", type=Path, help="Completed M7 B19 reduced receipt or result.json")
    parser.add_argument("output", type=Path)
    parser.add_argument("--m5-release", type=Path, default=M5_RELEASE)
    args = parser.parse_args()
    current = load_m7(args.current)
    historical = load_m5(args.m5_release, M5_ARMS["reduced"])
    result = replay(current, historical)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    print(args.output)


if __name__ == "__main__":
    main()
