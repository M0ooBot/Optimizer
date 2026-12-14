"""Rebuild the M4 cruise stability evidence from the frozen M3 result and case ledger."""

import argparse
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

from planeopt.fw_successor_mission import _cruise_stability, build_roster
from planeopt.fw_successor_stability import REQUIREMENTS, compare_cruise_stability, summarize_cruise_stability


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/studies/fw-integration"
FROZEN = STUDY / "m3/expanded"
EVIDENCE = STUDY / "m4/stability/replay.json"


def _replay(result_path, ledger_path):
    with gzip.open(result_path, "rt", encoding="utf-8") as source:
        receipt = json.load(source)
    result = receipt["mission_result"]
    with ledger_path.open(encoding="utf-8", newline="") as source:
        ledger_rows = [row for row in csv.DictReader(source) if row["phase"] == "cruise"]
    ledger = {row["id"]: row for row in ledger_rows}
    if len(ledger) != len(ledger_rows):
        raise ValueError("Duplicate cruise case in the archived CSV")
    identity = result["identity_data"]
    roster = [row for row in build_roster(receipt["mission"]) if row["phase"] == "cruise"]
    if len(roster) != 24 or {row["id"] for row in roster} != set(ledger):
        raise ValueError("Expected the 24 archived cruise cases in the declared roster and CSV")

    rebuilt = []
    original = []
    for row in roster:
        case_id = row["id"]
        record, flat = result["records"][case_id], ledger[case_id]
        if (row["condition"] != record["condition"] or flat["mode"] != record["mode"]
                or flat["day"] != row["condition"]["day"] or flat["mass_case"] != row["condition"]["mass_case"]
                or flat["placement"] != row["condition"]["placement"]
                or float(flat["mass_kg"]) != row["condition"]["mass_kg"]
                or flat["observation_sha256"] != record["observation_hashes"]["full"]):
            raise ValueError(f"Archived evidence binding differs for {case_id}")
        checks = record["checks"]
        tensor = checks["W12"].get("evidence", {}).get("inertia_kg_m2")
        recomputed = _cruise_stability(row, record["state"], identity["quantities"], None,
                                       lambda condition: tensor if condition == record["condition"] else None)
        for requirement in REQUIREMENTS:
            saved, replay = checks[requirement], recomputed[requirement]
            if (flat[f"{requirement}_assessment"] != saved["assessment"]
                    or flat[f"{requirement}_conditional"] != str(saved.get("conditional", False))
                    or replay["assessment"] != saved["assessment"]):
                raise ValueError(f"Archived verdict differs for {case_id} {requirement}")
            replay["conditional"] = saved.get("conditional", False)
        rebuilt.append(dict(row, checks=recomputed))
        original.append(record)
    archived = summarize_cruise_stability(original)
    replayed = summarize_cruise_stability(rebuilt)
    difference = compare_cruise_stability(archived, replayed)
    for requirement, comparison in difference.items():
        for case_id, case in comparison["cases"].items():
            for metric in case["metrics"].values():
                if (not metric["matching_limit"] or any(abs(value) > 1e-10 for value in metric["delta"].values())
                        or metric["direct"]["assessment"] != metric["candidate"]["assessment"]
                        or any(abs(a - b) > 1e-10 for a, b in zip(
                            metric["direct"]["uncertainty_band"] or (),
                            metric["candidate"]["uncertainty_band"] or (), strict=True))):
                    raise ValueError(f"Recomputed metric differs for {case_id} {requirement}")
    # Serialize archived precision so platform variation from the eigensolver cannot change the receipt.
    return dict(
        inputs={str(path.relative_to(ROOT).as_posix()): sha256(path.read_bytes()).hexdigest()
                for path in (result_path, ledger_path)},
        summary=archived,
    )


def generate():
    direct = _replay(FROZEN / "requests/expanded-cold/result.json.gz", FROZEN / "expanded-cold-cases.csv")
    reduced = _replay(FROZEN / "requests/mesh-six/result.json.gz", FROZEN / "mesh-six-cases.csv")
    comparison = compare_cruise_stability(direct["summary"], reduced["summary"])
    for scope in comparison.values():
        for case in scope["cases"].values():
            for metric in case["metrics"].values():
                metric.pop("direct")
                metric.pop("candidate")
    return dict(schema="fw-m4-cruise-stability-replay-v1", direct=direct,
                candidate={"description": "Historical six-panel mesh trial", **reduced}, comparison=comparison)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check the committed evidence")
    args = parser.parse_args()
    content = json.dumps(generate(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.check:
        if EVIDENCE.read_text(encoding="utf-8") != content:
            raise SystemExit("M4 stability replay evidence differs")
    else:
        EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
        EVIDENCE.write_text(content, encoding="utf-8")
    print("Replayed 24 direct and 24 six-panel cruise cases")


if __name__ == "__main__":
    main()
