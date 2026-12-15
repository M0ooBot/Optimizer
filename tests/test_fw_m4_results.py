"""Offline release report coverage using bound archived cases and synthetic clients."""
import hashlib
import json

import pytest

from planeopt.fw_successor_stability import summarize_cruise_stability
from tools.fw_m4_benchmark_comparison import HELD_OUT, audit
from tools.fw_m4_results import (
    EMPTY_PATCH_SHA256, M3, advancement_band, arm_summary, flow5_component_control, flow5_signature, load_committed, native_vsm, public,
    paired_evidence, sample_matches_manifest, sample_record, summarize_campaign,
)
from tools.fw_m4_results_review import balanced_probe, generic_check_failures, review, roll_estimator


def test_changed_w6_and_unmeasured_roll_governor_are_disqualifying():
    _, direct = load_committed(M3)
    _, candidate = load_committed(M3)
    candidate["switches"] = ["roll"]
    rows = candidate["mission_result"]["records"]
    reference = audit(direct, candidate)
    lost_governor = reference["roll"]["direct"][0][1]
    excluded = rows[lost_governor]
    excluded["state"] = dict(status="estimate-only", reduction_estimate=dict(required_roll_deg=3))
    excluded["execution"] = "estimate-only"
    excluded["counts"] = {}
    lost_w6 = "warm-high.cruise.pack_aft.level"
    rows[lost_w6]["checks"]["W6"]["assessment"] = "unresolved"

    evidence = audit(direct, candidate)
    summary = review(evidence, direct, candidate)

    assert set(summary["held_out"]) == HELD_OUT
    assert summary["roll"]["nominal_estimate_only_cases"] == [lost_governor]
    assert summary["roll"]["candidate_direct_settings"] == reference["roll"]["direct_settings"] - 1
    assert {issue["case_id"] for issue in summary["disqualifiers"]} >= {lost_w6, lost_governor}
    assert any(issue.get("requirement") == "W6" for issue in summary["disqualifiers"])
    assert not summary["held_out"][lost_w6]["decision"]


def test_timing_comparison_requires_all_warm_pairs():
    def sample(round_name, seconds):
        provenance = dict.fromkeys(("source_revision", "source_sha256", "tracked_patch_sha256", "inputs_sha256",
                                    "mission_sha256", "avl_sha256", "flow5_sha256", "workers", "affinity", "threads",
                                    "flow5_runtime_sha256", "python", "kernel"), "bound")
        provenance.update(timing_host_conformant=True, affinity=[0, 1],
                          tracked_patch_sha256=EMPTY_PATCH_SHA256, tracked_patch_verified=True)
        return dict(
            round=round_name, routine_measured=True, timing=dict(receipt_s=seconds), targets={},
            resources=dict(peak_sampled_service_tree_rss_bytes=234, mean_occupied_workers=4.4),
            provenance=provenance, case_rows=147, omitted=[],
            phases=dict(launch=dict(execution={"declared-gap": 16})),
            vsm=dict(counts={"native_calls": 17}),
            flow5=dict(enabled=True, selection={mode: dict(selected=dict(case_id=mode),
                                                              eligible=[dict(case_id=mode)])
                                               for mode in ("climb", "cruise")},
                       comparisons={mode: dict(case_id=mode, status="compared", counts=dict(native_invocations=2))
                                    for mode in ("climb", "cruise")}),
        )

    plan = ["cold-roll", "warm-1-roll", "warm-2-roll", "warm-3-roll"]
    inputs = {"cold-roll": sample("cold", 500), "cold-disabled": sample("cold", 550)}
    for index in (1, 2, 3):
        prefix = f"warm-{index}"
        inputs[f"{prefix}-roll"] = sample(prefix, index * 100)
        inputs[f"{prefix}-disabled"] = sample(prefix, index * 120)
    result = arm_summary(inputs, plan, baseline="disabled")
    assert result["warm_receipt_s"] == dict(samples=3, median=200, min=100, max=300)
    assert result["warm_change_pct"] == pytest.approx(-100 / 6)
    assert result["advancement_band"] == "faster"
    inputs["cold-disabled"]["provenance"]["affinity"] = [1, 0, 1]
    assert arm_summary(inputs, plan, baseline="disabled")["advancement_band"] == "faster"
    # Identical dirty patches across all requests are still ineligible.
    for sample_row in inputs.values():
        sample_row["provenance"]["tracked_patch_sha256"] = hashlib.sha256(b"patch").hexdigest()
    assert arm_summary(inputs, plan, baseline="disabled")["advancement_withheld"] == [
        "Timed samples require a verified empty tracked patch",
    ]
    for sample_row in inputs.values():
        sample_row["provenance"]["tracked_patch_sha256"] = EMPTY_PATCH_SHA256
    inputs["cold-disabled"]["provenance"]["tracked_patch_verified"] = False
    assert arm_summary(inputs, plan, baseline="disabled")["advancement_band"] is None
    inputs["cold-disabled"]["provenance"]["tracked_patch_verified"] = True
    inputs["cold-disabled"]["provenance"]["timing_host_conformant"] = False
    result = arm_summary(inputs, plan, baseline="disabled")
    assert result["warm_change_pct"] == pytest.approx(-100 / 6)
    assert result["advancement_band"] is None
    assert any("Timing host" in reason for reason in result["advancement_withheld"])
    inputs["cold-disabled"]["provenance"]["timing_host_conformant"] = True
    inputs["warm-1-roll"]["provenance"]["mission_sha256"] = "different"
    inputs["warm-2-roll"]["flow5"]["comparisons"].clear()
    result = arm_summary(inputs, plan, baseline="disabled")
    assert result["advancement_band"] is None
    assert len(result["advancement_withheld"]) == 2
    inputs.pop("warm-3-disabled")
    assert "warm_change_pct" not in arm_summary(inputs, plan, baseline="disabled")
    assert advancement_band(20) != advancement_band(20.01)


def test_committed_samples_and_path_redaction(tmp_path):
    _, archive = load_committed(M3)
    manifest = dict(schema="fw-m4-native-comparison-v2", arms={
        "disabled": dict(switches=[], flow5=True), "roll": dict(switches=["roll"], flow5=True),
    }, schedule=[["cold", ["disabled", "roll"]]], workers=5, cpus="0-7",
        mission_sha256="frozen", avl_sha256="avl", flow5_sha256="flow5", binding={
            key: "test" for key in ("source_revision", "memory_total_bytes", "source_protocol_sha256",
                                    "dependency_records", "fixture_sha256", "executable_sha256",
                                    "python", "kernel", "threads")
        })
    manifest["binding"]["flow5_runtime_sha256"] = {"/usr/lib/local/libExample.so": "digest"}
    (tmp_path / "comparison.json").write_text(json.dumps(manifest), encoding="utf8")
    interrupted = tmp_path / "cold-disabled"
    interrupted.mkdir()
    (interrupted / "result.json.gz").write_bytes(b"uncommitted")
    (tmp_path / "out").mkdir()
    report = summarize_campaign(tmp_path, "isolated", tmp_path / "out", (archive, {}))
    assert report["samples"] == {}
    assert report["pending"] == ["cold-disabled", "cold-roll"]
    assert list((tmp_path / "out").iterdir()) == []
    assert report["configuration"]["binding"]["flow5_runtime_sha256"] == ["digest"]
    bad_hash = hashlib.sha256(b"other").hexdigest()
    (interrupted / "client.json").write_text(json.dumps(dict(label="cold-disabled", result_sha256=bad_hash)))
    with pytest.raises(ValueError, match="Committed result hash differs for cold-disabled"):
        summarize_campaign(tmp_path, "isolated", tmp_path / "out", (archive, {}))
    data = public(dict(reason="Missing at /tmp/private/input", pointer="/records/case",
                       extras={"C:/Users/local/file": 1, "backup": "C:\\Users\\local\\file"}))
    assert data == dict(reason="Missing at [local path]", pointer="/records/case",
                        extras={"backup": "[local path]"})


def test_sample_table_uses_real_coverage_and_installed_ledger():
    client, archive = load_committed(M3)
    rows = archive["mission_result"]["records"]
    archive.update(switches=[], flow5=dict(enabled=False), flow5_s=0, phase_intervals={},
                   critical_path={}, reservations={})
    archive["mission_result"]["report"]["cruise_stability"] = summarize_cruise_stability(rows.values())
    client.update(label="cold-disabled", targets={}, before_load={})
    sample = sample_record(client, archive, native_vsm(M3, archive), arm="disabled", round_name="cold",
                           preparation=[])
    assert sample["case_rows"] == 147
    assert sample["held_out_visible"] == sorted(HELD_OUT)
    assert sample["phases"]["cruise"]["profile"]["supported_strips"] > 0
    assert sum(phase["execution"].get("declared-gap", 0) for phase in sample["phases"].values()) == 16
    assert all(sample["stability"][name]["counts"]["fail"] == 24 for name in ("W6", "W12"))



def test_archival_flow5_component_remains_a_standalone_control():
    folder = M3.parents[3] / "m4/flow5/timing"
    control = flow5_component_control(folder)
    assert control["status"] == "archival flow5 component diagnostic only"
    assert control["warm_receipt_s"]["enabled"]["samples"] == 3
    assert control["warm_receipt_s"]["disabled"]["samples"] == 3
    assert "conditioning-disabled" in control["observations"]
    assert "request" not in control["observations"]["cold-enabled"]



def test_historical_comparison_retains_model_and_only_canonicalizes_binary_path():
    _, direct = load_committed(M3)
    _, trial = load_committed(M3)
    binding = trial["mission_result"]["identity_data"]["solver"]
    binding["solver"]["executable"] = "/home/private/bin/avl"
    native = native_vsm(M3, direct)
    assert paired_evidence((direct, native), (trial, native))["binding_review"]["mode"] == "matching binding"
    original_model = binding["model_sha256"]
    binding["model_sha256"] = "new-package"
    with pytest.raises(ValueError, match="incompatible"):
        paired_evidence((direct, native), (trial, native))
    result = paired_evidence((direct, native), (trial, native), historical=True)
    assert result["binding_review"]["mode"] == "cross-revision observation"
    assert result["binding_review"]["model_sha256"] == dict(direct=original_model, candidate="new-package")
    binding["solver"]["method"] = "different method"
    with pytest.raises(ValueError, match="incompatible"):
        paired_evidence((direct, native), (trial, native), historical=True)


def test_generic_check_gates_and_changed_grid_launch_and_governor():
    assert list(generic_check_failures(dict(assessment="fail"), dict(assessment="pass")))
    assert list(generic_check_failures(dict(assessment="marginal", evidence_resolved=True), {}))
    assert list(generic_check_failures(dict(assessment="unresolved"), dict(assessment="pass")))
    _, direct = load_committed(M3)
    _, trial = load_committed(M3)
    report = trial["mission_result"]["report"]
    report["grid"].update(status="candidate", guard="valid", proposed_station_m=.3)
    report["launch_speed_criterion"]["warm-expected"].update(assessment="pass", evidence_resolved=True)
    requirement = report["requirements"]["W2"]
    old = requirement["governing_case"]
    new = next(key for key in requirement["cases"] if key != old)
    requirement["governing_case"] = new
    result = review(audit(direct, trial), direct, trial)
    assert set(result["grid_decision_changes"]) >= {"status", "guard", "proposed_station_m"}
    assert result["launch_criterion_changes"]["warm-expected"]["decision"]["assessment"] == ["unresolved", "pass"]
    assert {"CG grid", "Launch speed"} <= {item.get("requirement") for item in result["disqualifiers"]}
    ranking = result["requirements"]["W2"]["rankings"]
    assert ranking[old]["direct"]["rank"] == 1
    assert ranking[new]["direct"]["rank"] >= 2
    assert ranking[new]["candidate"]["worst_margin"] == ranking[new]["direct"]["worst_margin"]


def test_cli_creates_output_directory_for_pending_control(tmp_path, monkeypatch):
    from tools.fw_m4_results import main

    output = tmp_path / "new" / "release"
    monkeypatch.setattr("sys.argv", ["fw_m4_results", "--output", str(output),
                                     "--control", f"pending={tmp_path / 'absent'}"])
    main()
    assert (output / "results.md").is_file()
    assert json.loads((output / "release-tables.json").read_bytes())["standalone_controls"]["pending"] == {
        "status": "pending",
    }



def test_sample_binds_shared_source_hashes_and_affinity_to_manifest():
    manifest = dict(mission_sha256="mission", avl_sha256="avl", flow5_sha256="flow5", workers=5, cpus="1,0,1",
                    binding=dict(source_revision="source", threads={"OPENBLAS_NUM_THREADS": "1"},
                                 fixture_sha256={"input": "hash"}, flow5_runtime_sha256=[],
                                 python="3.12", kernel="linux",
                                 source_protocol_sha256={"shared": "expected", "pyproject.toml": "frozen project",
                                                         "src/planeopt/solver.py": "required",
                                                         "tools/benchmark.py": "tool"}))
    stamp = dict(mission_sha256="mission", avl_sha256="avl", flow5_sha256="flow5", workers=5,
                 affinity=[0, 1], source_revision="source", threads={"OPENBLAS_NUM_THREADS": "1"},
                 inputs_sha256={"input": "hash"}, flow5_runtime_sha256=[], python="3.12", kernel="linux",
                 source_sha256={"shared": "expected", "receipt-only": "extra",
                                "src/planeopt/solver.py": "required", "tools/benchmark.py": "tool"})
    assert sample_matches_manifest(stamp, manifest)
    assert not sample_matches_manifest(stamp | {"affinity": [0, 2]}, manifest)
    assert not sample_matches_manifest(stamp | {"source_sha256": {"shared": "different"}}, manifest)
    assert not sample_matches_manifest(stamp | {"source_sha256": {"receipt-only": "extra"}}, manifest)
    assert not sample_matches_manifest(stamp | {"source_sha256": {"shared": "expected"}}, manifest)
    without_tool = {key: value for key, value in stamp["source_sha256"].items() if key != "tools/benchmark.py"}
    assert not sample_matches_manifest(stamp | {"source_sha256": without_tool}, manifest)
    with_project = stamp["source_sha256"] | {"pyproject.toml": "modified"}
    assert not sample_matches_manifest(stamp | {"source_sha256": with_project}, manifest)



def test_roll_estimator_uses_the_balanced_probe_for_selected_and_other_settings():
    key = "signed-roll"
    direct_state = dict(status="supported", required_roll_deg=4.100002, travel_margin_deg=2.4, pitch_deg=1,
                        attempts=[dict(status="supported", aileron_deg=0., alpha_deg=0., state_id=1),
                                  dict(status="supported", aileron_deg=4.1, alpha_deg=5., state_id=2)])
    direct = {key: dict(state=direct_state)}
    row = dict(phase="roll", condition=dict(speed_m_s=8), execution="estimate-only",
               state=dict(reduction_estimate=dict(status="estimated", alpha_deg=5.003, pitch_deg=1,
                                                  required_roll_deg=4.101002, travel_margin_deg=2.399)))
    assert balanced_probe(direct_state)["state_id"] == 2
    study = roll_estimator(direct, {key: row})
    assert study["status"] == "all reported estimates within tolerance"
    assert study["cases"][key]["direct_alpha_probe"] == 2
    assert study["metrics"]["alpha_deg"]["max_abs_difference"] == pytest.approx(.003)
    assert study["travel_margin_error"]["max_abs_difference"] == pytest.approx(.001)
    assert not study["by_speed"]["8"]["governor_measured"]
    row["execution"] = "dispatched"
    row["state"]["travel_margin_deg"] = 2.4
    row["state"]["reduction_estimate"]["alpha_deg"] = 5.3
    study = roll_estimator(direct, {key: row})
    assert study["metrics"]["alpha_deg"]["selected_statuses"] == {"outside": 1}
    assert study["status"] == "outside tolerance"
    assert study["by_speed"]["8"]["governor_measured"]



def test_flow5_signature_requires_both_eligible_native_comparisons():
    def diagnostic(mode):
        selected = dict(case_id=f"case-{mode}", state_id=1)
        return dict(selected=selected, eligible=[selected])

    selection = {mode: diagnostic(mode) for mode in ("climb", "cruise")}
    comparisons = {mode: dict(case_id=f"case-{mode}", status="compared", counts=dict(native_invocations=2))
                   for mode in selection}
    flow = dict(enabled=True, selection=selection, comparisons=comparisons)
    assert flow5_signature(flow) == {"climb": "case-climb", "cruise": "case-cruise"}
    assert flow5_signature(flow | {"comparisons": {}}) is None
    comparisons["climb"]["counts"]["native_invocations"] = 1
    assert flow5_signature(flow) is None
    comparisons["climb"]["counts"]["native_invocations"] = 2
    comparisons["climb"]["status"] = "unresolved"
    assert flow5_signature(flow) is None
    comparisons["climb"]["status"] = "compared"
    comparisons["climb"]["case_id"] = "other"
    assert flow5_signature(flow) is None
    comparisons["climb"]["case_id"] = "case-climb"
    selection["cruise"]["eligible"] = []
    assert flow5_signature(flow) is None
    selection["cruise"]["selected"] = None
    assert flow5_signature(flow) is None
