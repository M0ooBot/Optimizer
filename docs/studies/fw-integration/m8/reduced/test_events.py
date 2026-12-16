"""Positive replay and disposable counterfactuals using the pinned public capture."""
from pathlib import Path
import runpy

import pytest


API = runpy.run_path(str(Path(__file__).with_name("events.py")))


@pytest.fixture(scope="module")
def capture():
    return API["load"]()


def test_exact_nominated_reduced_exchange(capture):
    summary = API["audit"](*capture)
    assert summary["case_support"] == {"direct": 130, "excluded": 16, "unresolved": 5}
    assert summary["wire_events"] == 996
    assert summary["native_by_method"] == {"avl": 178, "flow5": 4}
    assert summary["flow5_operating_points"] == 12
    assert summary["vsm_in_process_calls"] == 17
    assert summary["roll_processes"] == 96
    assert summary["work"]["native_operating_points_completed"] == 190
    assert summary["powered_prediction_work"]["direct_checks"] == 44
    assert summary["estimate_changed"] == 120
    assert summary["estimate_replaced_by_direct"] == 48
    assert summary["terminal_estimate_only"] == 0 and summary["near_tie_groups"] == 12
    assert summary["direct_roll_without_parent_authority"] == 12
    assert summary["client_milestones_s"]["complete_cg"] > 90 and summary["client_final_s"] > 300
    assert summary["solver_dispatches"] == 0


def test_backdated_or_foreign_authorization(capture, monkeypatch):
    events = capture[0][1][3]
    estimate = next(event for event in events if event.get("observation_kind"))
    monkeypatch.setitem(estimate, "source_sha256", "f" * 64)
    with pytest.raises(ValueError, match="estimate authorizer"):
        API["audit"](*capture)


def test_retained_scheduler_parent_binding(capture, monkeypatch):
    events = capture[2]["events"]["native_and_observations"]
    parent = next(event for event in events if event["event"] == "case_accounted"
                  and event.get("case_id") == "warm-expected.launch.initial.off")
    monkeypatch.setitem(parent, "observation_sha256", "f" * 64)
    with pytest.raises(ValueError, match="full hash not bound"):
        API["audit"](*capture)


def test_wrong_retraction_keeps_orphan_estimate(capture, monkeypatch):
    events = capture[0][1][3]
    retraction = next(event for event in events if event.get("reason") == API["CHANGED"])
    monkeypatch.setitem(retraction, "observation_id", retraction["observation_id"][:-1] + "7")
    with pytest.raises(ValueError, match="estimate retraction lineage"):
        API["audit"](*capture)


def test_estimate_cannot_become_terminal_direct_support(capture, monkeypatch):
    events = capture[0][1][3]
    direct = next(event for event in events if event.get("reason") == API["DIRECT"])
    monkeypatch.setitem(direct, "reason", API["CHANGED"])
    with pytest.raises(ValueError, match="without direct evidence"):
        API["audit"](*capture)


def test_two_flow5_processes_are_not_two_points(capture, monkeypatch):
    events = capture[0][1][3]
    attempt = next(event for event in events if event["event"] == "native_finished" and event["method"] == "flow5")
    monkeypatch.setitem(attempt, "operating_points_completed", 1)
    with pytest.raises(ValueError, match="wire work counters"):
        API["audit"](*capture)


def test_scheduler_native_lineage_differs_with_same_counts(capture, monkeypatch):
    events = capture[2]["events"]["native_and_observations"]
    start = next(event for event in events if event["event"] == "native_started" and event["method"] == "avl")
    monkeypatch.setitem(start, "lattice_sha256", "d" * 64)
    with pytest.raises(ValueError, match="scheduler/wire differing lattice"):
        API["audit"](*capture)


def test_wrong_preview_worker_policy(capture, monkeypatch):
    preview = capture[0][0][1]
    monkeypatch.setitem(preview["resources"], "workers", 6)
    with pytest.raises(ValueError, match="plan preimage"):
        API["audit"](*capture)


def test_estimate_margin_must_follow_its_signed_travel(capture, monkeypatch):
    estimate = next(event for event in capture[0][1][3] if event.get("observation_kind"))
    monkeypatch.setitem(estimate["estimate"], "travel_margin_deg", estimate["estimate"]["travel_margin_deg"] + 1)
    with pytest.raises(ValueError, match="estimate travel"):
        API["audit"](*capture)



def test_complete_cg_requires_full_source_denominator(capture, monkeypatch):
    event = next(row for row in capture[0][1][3] if row.get("milestone") == "complete_cg")
    monkeypatch.setitem(event, "source_ids", event["source_ids"][1:])
    with pytest.raises(ValueError, match="complete CG source denominator"):
        API["audit"](*capture)


def test_native_measurement_does_not_fill_missing_parent_authority(capture, monkeypatch):
    key = "warm-expected.launch.initial.level.roll.minus.low"
    for result in (capture[0][1][1], capture[1]):
        state = result["mission_result"]["records"][key]["state"]
        monkeypatch.setitem(state, "parent_supported", True)
    with pytest.raises(ValueError, match="authority disagrees with parent"):
        API["audit"](*capture)



def test_dispatch_waits_for_all_planned_prerequisites(capture, monkeypatch):
    first = next(row for row in capture[0][1][3] if row["event"] == "case_dispatched")
    monkeypatch.setitem(first, "case_id", "warm-expected.launch.initial.off.roll.minus.low")
    with pytest.raises(ValueError, match="before prerequisite accounting"):
        API["audit"](*capture)


def test_common_travel_premise_cannot_be_inflated_in_both_surfaces(capture, monkeypatch):
    estimate = next(row for row in capture[0][1][3] if row.get("observation_kind"))
    retained = next(row for row in capture[2]["events"]["native_and_observations"]
                    if row.get("observation_id") == estimate["observation_id"])
    for event in (estimate, retained):
        state = event["estimate"]
        cap = event["diagnostic_common_roll_deg"] + 0.1
        monkeypatch.setitem(event, "diagnostic_common_roll_deg", cap)
        monkeypatch.setitem(state, "diagnostic_common_roll_deg", cap)
        monkeypatch.setitem(state, "available_roll_range_deg", [-cap, cap])
        monkeypatch.setitem(state, "travel_margin_deg", cap - abs(state["required_roll_deg"]))
    with pytest.raises(ValueError, match="currently observed travel premise"):
        API["audit"](*capture)



def test_consistently_wrong_native_work_identity(capture, monkeypatch):
    wire = capture[0][1][3]
    scheduler = capture[2]["events"]["native_and_observations"]
    attempt = next(row["attempt_id"] for row in wire if row["event"] == "native_started"
                   and row["case_id"] == "warm-expected.cruise.pack_aft.off")
    for stream in (wire, scheduler):
        for row in stream:
            if row.get("attempt_id") == attempt:
                monkeypatch.setitem(row, "work_id", "unrelated-work-id")
    with pytest.raises(ValueError, match="AVL attempt identity"):
        API["audit"](*capture)
