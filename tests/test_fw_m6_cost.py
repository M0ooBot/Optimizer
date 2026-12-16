"""Offline invariants of the M6 capture/read cost probe."""

from copy import deepcopy
from pathlib import Path

import pytest

from tools.fw_m6_cost import SolverGuard, summarize, synthetic
from tools.fw_successor_benchmark import ORDER


def test_synthetic_capture_shares_output_and_reads_one_page(tmp_path):
    report = synthetic(tmp_path, count=129, page_repeats=2)
    assert report["rows_per_attempt"] == 129
    assert report["bytes"]["object_references"] == 9
    assert report["bytes"]["unique_objects"] == 6
    assert report["shared_consumer_output_reused"] and report["distinct_attempt_outputs"]
    assert report["attempts"][1]["retry_of"] == report["attempts"][0]["attempt_id"]
    assert report["outlier"] == {"strip_id": 38, "lift_n": 1.2}
    assert report["recorded_solver_counts"] == {"native_invocations": 2, "retries": 1}
    assert report["page"]["total_rows"] == 129 and report["page"]["rows"] == 64
    assert len(report["page"]["repeated"]) == 2
    assert report["page"]["decoded_values_equal"]
    accesses = report["page"]["files_opened"]
    assert accesses == {"result.json": 1, f"objects/{report['page']['page_sha256']}": 1}
    assert report["page"]["content_bytes_read"] == sum(report["page"]["bytes_by_file"].values())
    assert report["inspection_environment"]["solver_calls"] == 0


def test_paired_stats_preserve_missing_client_events():
    samples = []
    for i, (label, capture) in enumerate(ORDER):
        samples.append(dict(label=label, capture=capture, aircraft=dict(lift_n=9., pitch_nm=.05),
                            input_manifest_sha256="same",
                            inspection={"bytes": {"input_snapshot_bytes": 100}},
                            metrics=dict(client_geometry_s=1. if capture == "on" else None,
                                         service_geometry_ready_s=1., committed_reply_s=40. + i)))
    pairs, warm = summarize(samples)
    assert [p["on_minus_off"]["committed_reply_s"] for p in pairs] == [-1, -1, 1, -1]
    assert all(p["on_minus_off"]["client_geometry_s"] is None for p in pairs)
    assert warm["off"]["client_geometry_s"] is None
    assert warm["on_minus_off"]["service_geometry_ready_s"]["median"] == 0
    changed = deepcopy(samples)
    changed[-1]["aircraft"]["lift_n"] += .01
    with pytest.raises(ValueError, match="force or trim"):
        summarize(changed)
    changed = deepcopy(samples)
    changed[-1]["input_manifest_sha256"] = "changed"
    with pytest.raises(ValueError, match="input snapshot"):
        summarize(changed)


def test_offline_guard_records_and_blocks_process_launch():
    guard = SolverGuard()
    with guard.track():
        with pytest.raises(RuntimeError, match="process launch"):
            guard._audit("subprocess.Popen", (Path("avl"),))
    assert guard.solver_calls == ["avl"]
