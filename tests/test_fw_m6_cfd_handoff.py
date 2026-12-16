"""Offline release and reopen controls for the synthetic CFD rehearsal."""

from hashlib import sha256
import json
from math import radians

import pytest

from tools.fw_m6_cfd_handoff import REHEARSAL, _changed_decision, digest_record, review


SOURCES = ("release.json", "installation-w9.json", "evidence.json")


def test_frozen_handoff_replays_and_preserves_release_and_installation():
    before = {name: (REHEARSAL / name).read_bytes() for name in SOURCES}
    result = review(REHEARSAL)
    assert json.loads((REHEARSAL / "follow-up.json").read_bytes()) == result
    assert result["source_sha256"] == {name: sha256(raw).hexdigest() for name, raw in before.items()}
    assert result["initial_release"] == json.loads(before["release.json"])
    assert result["initial_installation_W9"] == json.loads(before["installation-w9.json"])
    assert result["saved_modeled_W6"] == result["initial_release"]["modeled_W6"]
    assert result["saved_modeled_W6"]["saved_verdict"] == "fail"
    assert result["saved_modeled_W6"]["interpretation"] == "open"
    assert result["dynamic_stability"] == "unassessed"
    assert before == {name: (REHEARSAL / name).read_bytes() for name in SOURCES}


def test_review_withdraws_only_fin_direction_on_usable_material_match():
    result = review(REHEARSAL)
    pending, incompatible, matched, replay, failed, pending_again = result["checkpoints"]
    initial = result["initial_release"]["fin_recommendation"]
    assert (pending["review"], incompatible["review"], matched["review"]) == ("pending", "incompatible", "matched")
    assert pending["model_result"]["cn_beta_per_rad"] == .030
    assert pending["fin_recommendation"] == incompatible["fin_recommendation"] == initial
    assert incompatible["mismatched_conditions"] == ["geometry_sha256"]
    assert not pending["usable_comparison"] and not incompatible["usable_comparison"]
    assert "comparison_sha256" not in pending and "comparison_sha256" not in incompatible

    assessment, = result["dated_assessments"]
    decision = assessment["decision"]
    assert assessment["finding_id"] == "FW-CFD-02" and assessment["assessed_on"] == matched["reviewed_on"]
    assert assessment["comparison_sha256"] == digest_record(assessment["comparison"]) == matched["comparison_sha256"]
    assert decision["cfd_cn_beta_per_rad"] == pytest.approx(.050)
    assert decision["discrepancy_per_rad"] == pytest.approx(.020)
    assert decision["optimizer_margin_per_rad"] == pytest.approx(-.010)
    assert decision["cfd_margin_per_rad"] == pytest.approx(.010)
    assert decision["margin_crossed"] and decision["above_disagreement_band"] and decision["review_required"]

    condition = result["initial_release"]["fixed_condition"]
    scale = (.5 * condition["atmosphere"]["density_kg_m3"] * condition["operating_point"]["speed_ms"] ** 2
             * condition["reference_area_m2"] * condition["reference_span_m"])
    a, b = assessment["comparison"]["samples"]
    assert (a["beta_deg"], b["beta_deg"]) == (-2, 2)
    assert ((b["yaw_moment_nm"] - a["yaw_moment_nm"]) / (scale * radians(4))) == pytest.approx(.050)
    assert replay["comparison_sha256"] == matched["comparison_sha256"]
    assert [step["review"] for step in (replay, failed, pending_again)] == ["already_assessed", "failed", "pending"]
    reopened = result["final_fin_recommendation"]
    assert reopened["status"] == "reopened" and reopened["direction"] == "withheld"
    assert all(step["fin_recommendation"] == reopened for step in (matched, replay, failed, pending_again))
    assert {step["installation_w9_sha256"] for step in result["checkpoints"]} == {result["installation_w9_sha256"]}


@pytest.mark.parametrize("invalid", ["missing_positive_beta", "unbound_positive_beta", "unusable_run"])
def test_usable_paired_evidence_is_required(tmp_path, invalid):
    for name in SOURCES:
        (tmp_path / name).write_bytes((REHEARSAL / name).read_bytes())
    evidence = tmp_path / "evidence.json"
    packet = json.loads(evidence.read_bytes())
    sample = packet["evidence"]["matched"]
    if invalid == "missing_positive_beta":
        sample["samples"].pop()
    elif invalid == "unbound_positive_beta":
        sample["samples"][1]["condition_sha256"] = "0" * 64
    else:
        sample["usable"] = False
    evidence.write_text(json.dumps(packet), encoding="utf8")
    result = review(tmp_path)
    assert result["checkpoints"][2]["review"] == "unusable"
    assert not result["checkpoints"][2]["usable_comparison"]
    assert result["dated_assessments"] == []
    assert result["final_fin_recommendation"] == result["initial_release"]["fin_recommendation"]


def test_threshold_and_margin_sign_changes_are_independent():
    assert not _changed_decision(.030, .035, .040)["review_required"]
    over_band = _changed_decision(.020, .026, .040)
    assert over_band["review_required"] and not over_band["margin_crossed"]
    across_margin = _changed_decision(.039, .041, .040)
    assert across_margin["review_required"] and not across_margin["above_disagreement_band"]


def test_changed_release_bytes_invalidate_the_rehearsal(tmp_path):
    for name in SOURCES:
        (tmp_path / name).write_bytes((REHEARSAL / name).read_bytes())
    release = tmp_path / "release.json"
    release.write_bytes(release.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="input hash mismatch"):
        review(tmp_path)
