"""Fault checks for the compact B19 timing and disk replay."""
from pathlib import Path
import runpy

import pytest


API = runpy.run_path(str(Path(__file__).with_name("resources.py")))


@pytest.fixture(scope="module")
def pinned():
    return API["load"]()


def test_pinned_receipts_and_raw_sample_peaks(pinned):
    summary = API["audit"](*pinned)
    assert len(summary["attempts"]) == 8
    assert len(summary["pairs"]) == 4
    assert summary["disk"]["samples"] == 897
    assert summary["disk"]["peaks"]["combined"] == {"allocated_bytes": 8024498176, "file_bytes": 6359887099}
    assert summary["disk"]["peaks"]["public_retained"]["allocated_bytes"] == 7146569728
    assert summary["resource_observation"]["whole_tree_claim_adjusted_samples"] == 0
    assert not summary["eligible_timing_claim"]
    for key, row in summary["attempts"].items():
        assert row["client"]["complete_cg"] > 90 and row["client"]["committed_receipt"] > 300
        assert row["client"]["low_speed"] is None
        assert row["client"]["low_speed_delivered_unqualified_s"] < 150
        assert row["work"]["flow5_processes"] == 4 and row["work"]["flow5_points"] == 12
        assert row["work"]["vsm_library_calls"] == 17
        assert row["work"]["native_processes_started"] == (279 if key.endswith("-d") else 182)
    assert summary["warm_observed"]["committed_receipt"]["paired_percent_change"]["median"] == pytest.approx(-32.05969)
    assert summary["warm_observed"]["complete_cg"]["paired_percent_change"]["median"] == pytest.approx(-32.36374)


def test_commit_progress_clock_cannot_replace_full_client_receipt(pinned, monkeypatch):
    row = pinned[0]["attempts"][0]["client"]
    monkeypatch.setitem(row, "response_s", row["commit_event_s"])
    with pytest.raises(ValueError, match="submit/endpoint response clock"):
        API["audit"](*pinned)


def test_bare_vsm_arrival_cannot_start_qualified_low_speed_clock(pinned, monkeypatch):
    row = next(row for row in pinned[1][0]["observation_history"] if row["milestone"] == "low_speed")
    monkeypatch.setitem(row, "qualified_for_milestone", True)
    milestones = pinned[0]["attempts"][0]["client"]["milestones_s"]
    monkeypatch.setitem(milestones, "low_speed", row["received_s"])
    with pytest.raises(ValueError, match="milestone qualification low_speed"):
        API["audit"](*pinned)


def test_complete_cg_cannot_omit_supported_case(pinned, monkeypatch):
    row = next(row for row in pinned[1][0]["observation_history"] if row["milestone"] == "complete_cg")
    omitted, *remaining = row["sources"]
    monkeypatch.setitem(row, "sources", remaining)
    monkeypatch.delitem(row["source_support"], omitted)
    with pytest.raises(ValueError, match="complete CG denominator"):
        API["audit"](*pinned)


def test_flow5_point_boundary_against_other_sources(pinned, monkeypatch):
    row = pinned[0]["attempts"][0]
    monkeypatch.setitem(row["external_work_by_method"]["flow5"], "completed_points", 4)
    monkeypatch.setitem(row["diagnostics"]["flow5"], "completed_points", 4)
    monkeypatch.setitem(row["work"], "native_operating_points_completed", 279)
    with pytest.raises(ValueError, match="Flow5 process and point totals"):
        API["audit"](*pinned)


def test_no_substitution_of_scheduler_capacity_for_missing_claim_adjusted_sample(pinned, monkeypatch):
    row = pinned[0]["attempts"][0]
    claimed = row["saved"]["concurrency"]["min_pool_host_available_after_outstanding_claims_mib"]
    monkeypatch.setitem(row["resources"], "minimum_claim_adjusted_headroom_mib", claimed)
    monkeypatch.setitem(row["resources"], "minimum_claim_adjusted_or_host_headroom_mib", claimed)
    with pytest.raises(ValueError, match="unmeasured claim-adjusted"):
        API["audit"](*pinned)


def test_d_and_r_clock_pairs_are_predeclared(pinned, monkeypatch):
    pair = pinned[0]["pairs"][1]
    monkeypatch.setitem(pair, "attempts", list(reversed(pair["attempts"])))
    with pytest.raises(ValueError, match="pair declared eligible|pair order"):
        API["audit"](*pinned)


def test_no_descriptive_speed_claim_without_resource_gate(pinned, monkeypatch):
    monkeypatch.setitem(pinned[0], "eligible_timing_claim", True)
    monkeypatch.setitem(pinned[0], "usable_warm_pairs", 3)
    with pytest.raises(ValueError, match="campaign eligibility overstatement"):
        API["audit"](*pinned)


def test_disk_peak_is_recomputed_from_simultaneous_records(pinned, monkeypatch):
    end = pinned[2][-1]["observed_peaks"]
    combined = sum(values["allocated_bytes"] for group, values in end.items() if group != "combined")
    monkeypatch.setitem(end["combined"], "allocated_bytes", combined)
    with pytest.raises(ValueError, match="disk peak ledger"):
        API["audit"](*pinned)


def test_disk_measurement_rejects_wrong_group_sums(pinned, monkeypatch):
    row = pinned[2][102]
    monkeypatch.setitem(row["groups"]["scratch"], "file_bytes", row["groups"]["scratch"]["file_bytes"] - 1)
    with pytest.raises(ValueError, match="simultaneous groups"):
        API["audit"](*pinned)



def test_receipt_estimate_may_not_overlap_its_active_predecessor(pinned, monkeypatch):
    history = pinned[1][1]["signed_roll_history"]
    first = history[0]
    later = next(row for row in history[1:] if row["case_id"] == first["case_id"])
    midpoint = (first["received_s"] + first["retraction_received_s"]) / 2
    monkeypatch.setitem(later, "server_s", first["server_s"])
    monkeypatch.setitem(later, "received_s", midpoint)
    with pytest.raises(ValueError, match="overlapping or reappearing"):
        API["audit"](*pinned)



def test_clock_milestones_require_distinct_observations(pinned, monkeypatch):
    milestones = {row["milestone"]: row for row in pinned[1][0]["observation_history"]}
    monkeypatch.setitem(milestones["aerodynamic"], "id", milestones["geometry"]["id"])
    with pytest.raises(ValueError, match="duplicate milestone observation identity"):
        API["audit"](*pinned)
