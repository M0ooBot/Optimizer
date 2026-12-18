"""Reconstruct Campaign 01 electrical cache misses from committed case and worker histories."""

import argparse
import gzip
from hashlib import sha256
from pathlib import Path

from tools import fw_m4_benchmark as m4
from tools import fw_m5_benchmark as m5
from tools.fw_m3_benchmark_evidence import atomic, encoded
from tools.fw_m5_gates import flow5_physical_parity


def power_counts(result):
    previous = set()
    observed = {}
    cases = result["mission_result"]["records"]
    for job in sorted(result["jobs"], key=lambda row: row["started"]):
        for case_id in job["scope"]:
            row = cases[case_id]
            policy = row["state"].get("powered_prediction", {})
            logical = policy.get("power_lookups", 0)
            static = int(row["phase"] == "static" and row["execution"] == "dispatched")
            electrical = row["counts"].get("electrical_solves", 0)
            if not (logical or static or electrical):
                continue
            condition = row["condition"]
            atmosphere = condition["atmosphere"]
            key = (condition["speed_m_s"], atmosphere["pressure_pa"], atmosphere["temperature_k"],
                   condition.get("auxiliary_power_w"), condition.get("segment_duration_s"),
                   condition.get("open_circuit_v"))
            resident = job["worker"], key
            hit = resident in previous
            expected = logical + static - hit
            previous.add(resident)
            if not (logical or static) or electrical != expected or case_id in observed:
                raise ValueError(f"Case electrical count does not reconstruct at {case_id}")
            observed[case_id] = dict(worker=job["worker"], key=key, prediction_lookups=logical,
                                     static_lookup=static, worker_cache_hit=hit,
                                     required_thrust_lookups=logical + static - 1,
                                     expected_electrical_solves=expected, electrical_solves=electrical)
    solved = sum(item["electrical_solves"] for item in observed.values())
    if solved != result["counts"]["electrical_solves"]:
        raise ValueError("Worker-cache reconstruction differs from committed electrical aggregate")
    return dict(case_rows=len(cases), case_power_rows=observed,
                prediction_lookups=sum(item["prediction_lookups"] for item in observed.values()),
                static_lookups=sum(item["static_lookup"] for item in observed.values()),
                distinct_worker_cache_keys=len(previous), electrical_solves=solved)


def audit(campaign):
    manifest = campaign / "comparison.json"
    rounds = {}
    for round_name, _ in m5.schedule():
        rows = {}
        results = []
        for arm in ("phase-powered-roll", "queue-powered-roll"):
            label = f"{round_name}-{arm}"
            folder = campaign / label
            client = m4.read_json(folder / "client.json")
            result = m4.read_result(folder, client)
            results.append(result)
            rows[arm] = power_counts(result) | dict(sample=label, result_sha256=client["result_sha256"])
        pair = m4.read_json(campaign / f"audit-{round_name}-scheduling.json")
        rounds[round_name] = dict(arms=rows, frozen_scheduling_qualified=pair["review"]["qualifies"],
                                  frozen_native_work_changes=pair["review"]["native_work_changes"],
                                  flow5_physical_parity_issues=flow5_physical_parity(results))
    return dict(schema="fw-m5-campaign01-electrical-audit-v1",
                comparison_sha256=sha256(manifest.read_bytes()).hexdigest(),
                interpretation="Omitted cases requested zero electrical solves. Null condition fields inherit the request binding.",
                rounds=rounds, new_solver_calls=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    atomic(args.output, gzip.compress(encoded(audit(args.campaign)), mtime=0))


if __name__ == "__main__":
    main()
