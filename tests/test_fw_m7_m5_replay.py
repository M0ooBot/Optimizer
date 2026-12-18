"""Solver-free controls for the historical selector and measured-work projection."""

from hashlib import sha256
import json

import pytest

from planeopt.fw_successor_mission import _common, _travel, full_day_guard
from planeopt.fw_successor_reduction import roll_schedule
from planeopt.fw_successor_roster import build_roster
from tools.fw_m7_compare import M5_ARMS, M5_RELEASE, load_m5
from tools.fw_m7_m5_replay import forecast_check, project_work, verified_avl_starts


def test_untouched_historical_selector_reproduces_sealed_m5_roll_cases():
    run = load_m5(M5_RELEASE, M5_ARMS["reduced"])["data"]
    mission, result = run["mission"], run["mission_result"]
    roster, records = build_roster(mission), result["records"]
    identity = result["identity_data"]
    quantities = identity["quantities"]
    guards = full_day_guard([mission["primary"], *mission["variations"]], identity["day_stall"], identity["run_id"])
    travel = _travel(mission)
    common = _common(roster, records, quantities, travel, guards)
    estimates, selected = roll_schedule(roster, records, travel, quantities["pitch_trim_throw"]["pitch_trim_band"],
                                         quantities["helix_angle"]["wingtip_helix_min"], common["diagnostic_roll_deg"],
                                         signed=False)
    assert set(selected) == {key for key, row in records.items() if row["phase"] == "roll" and row["execution"] == "dispatched"}
    assert len(selected) == 12 and len(estimates.keys() - selected.keys()) == 36
    assert sum(records[key]["counts"]["process_starts"] for key in selected) == 24


def test_projection_uses_verified_measured_nonroll_and_selected_roll_counts(tmp_path):
    phases = {"launch": "launch", "selected": "roll", "omitted": "roll"}
    paid = {"launch": 82, "selected": 24, "omitted": 80}
    records = {key: dict(id=key, phase=phase, counts=dict(process_starts=paid[key])) for key, phase in phases.items()}
    events = [dict(method="avl", case_id=key, attempt_id=f"{key}:{attempt}", event=event)
              for key, count in paid.items() for attempt in range(count) for event in ("native_started", "native_finished")]
    payload = json.dumps(dict(events=dict(native_and_observations=events))).encode()
    trace = tmp_path / "scheduler.json"
    trace.write_bytes(payload)
    run = dict(source=tmp_path / "result.json", data=dict(scheduler_evidence=dict(file=trace.name,
                                                                                 sha256=sha256(payload).hexdigest()),
                                                          work=dict(method_counts=dict(avl=dict(native_attempts_started=186)))))
    historical = dict(counts=dict(process_starts=106), mission_result=dict(records={
        key: row for key, row in records.items() if key != "omitted"
    }))
    counts, reason = verified_avl_starts(run, records)
    assert counts == paid and reason is None
    summary = project_work(counts, reason, records, {"selected"}, historical)
    assert summary["measured_m7_avl_starts"]["total"] == 186
    assert summary["projected_avl_starts"] == {"nonroll": 82, "selected_roll": 24, "total": 106}
    assert summary["removed_measured_roll_starts"] == 80
    trace.write_bytes(payload + b"\n")
    counts, reason = verified_avl_starts(run, records)
    missing = project_work(counts, reason, records, {"selected"}, historical)
    assert missing["projected_avl_starts"] is None and "SHA-256" in missing["reason"]


def test_forecast_error_uses_existing_limit_and_keeps_probe_authority_gaps():
    old_forecast = dict(status="estimated", required_roll_deg=1., travel_margin_deg=.75)
    estimate = dict(status="estimated", required_roll_deg=1.1, travel_margin_deg=.65)
    common = dict(id="initial.off.roll.minus.low", phase="roll", sign=-1, edge="low", condition=dict(speed_m_s=8.))
    old = dict(common, execution="estimate-only", state=dict(reduction_estimate=old_forecast))
    probe = dict(common, execution="dispatched", state=dict(status="supported", assessment="unresolved",
                                                            attempts=[{}], parent_supported=False,
                                                            required_roll_deg=1.6, travel_margin_deg=.5,
                                                            reduction_estimate=estimate))
    result = forecast_check(old, probe, estimate)
    assert result["historical_forecast_to_replay"]["required_roll_deg"]["status"] == "within"
    assert result["replay_forecast_to_probe"]["required_roll_deg"]["difference"] == pytest.approx(.5)
    assert result["replay_forecast_to_probe"]["required_roll_deg"]["status"] == "outside"
    assert result["replay_forecast_to_probe"]["required_roll_deg"]["tolerance"] == .25
    assert result["evidence_gaps"] == ["The direct probe lacks a supported parent for authority"]
    unbound = forecast_check(old, probe, estimate, verification_gap="Native observation checksum differs")
    assert unbound["replay_forecast_to_probe"] == {}
    assert "Native observation checksum differs" in unbound["evidence_gaps"]
