"""Read-only mission-stability views shared by the MCP server and Plane UI."""

import gzip
import json

from .fw_successor_stability import REQUIREMENTS, summarize_cruise_stability


def read_saved_mission(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as source:
        return json.load(source)


def cruise_stability_overview(saved):
    """Return compact model outcomes. JSON pointers are relative to the mission result."""
    if not isinstance(saved, dict):
        return {}
    mission = saved.get("mission_result", saved)
    if not isinstance(mission, dict):
        return {}
    report = mission.get("report", {})
    summary = report.get("cruise_stability") if isinstance(report, dict) else None
    records = mission.get("records")
    if summary is None and isinstance(records, dict):
        declaration = saved.get("mission")
        if isinstance(declaration, dict) and mission.get("schema") == "fw-direct-mission-m3-v1":
            from .fw_successor_mission import build_roster

            rows = [dict(row, checks=records.get(row["id"], {}).get("checks", {}))
                    for row in build_roster(declaration) if row["phase"] == "cruise"]
        else:
            rows = [row for row in records.values() if row.get("phase") == "cruise"]
            if mission.get("schema") == "fw-direct-mission-m3-v1":
                for case_id in dict.fromkeys(mission.get("omitted", ())):
                    if case_id in records:
                        continue
                    _, cruise, suffix = case_id.rpartition(".cruise.")
                    placement, separator, mode = suffix.rpartition(".")
                    if cruise and separator and placement and mode in ("off", "level"):
                        rows.append(dict(id=case_id, phase="cruise", mode=mode,
                                         condition=dict(day="unknown", mass_case="unknown",
                                                        placement=placement)))
        if rows or mission.get("schema") == "fw-direct-mission-m3-v1":
            summary = summarize_cruise_stability(rows)
    if not isinstance(summary, dict) or not all(key in summary for key in REQUIREMENTS):
        return {}
    return {
        key: {field: summary[key][field] for field in ("assessment", "counts", "governing", "by_day", "evidence_level")}
        for key in REQUIREMENTS
    }


def read_cruise_stability_evidence(saved, pointer):
    value = saved.get("mission_result", saved)
    for key in pointer.split("/")[1:]:
        value = value[key.replace("~1", "/").replace("~0", "~")]
    return value
