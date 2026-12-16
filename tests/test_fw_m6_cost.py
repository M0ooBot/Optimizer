"""Offline invariants of the M6 capture/read cost probe."""

from copy import deepcopy
import gzip
import json
from pathlib import Path
import tarfile

import pytest

from tools.fw_m6_cost import (
    SolverGuard, _bound_trace_telemetry, _trace_sample, summarize, synthetic, synthetic_paired,
)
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


@pytest.fixture(scope="module")
def cold_off_index(tmp_path_factory):
    artifact = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m6/cost"
    with gzip.open(artifact / "measurements.jsonl.gz", "rt", encoding="utf8") as trace:
        row = next(entry for entry in map(json.loads, trace)
                   if entry.get("label") == "cold" and entry.get("capture") == "off")
    relative = f"off/flying-wing-1/runs/{row['result']['run_id']}/result.json"
    with tarfile.open(artifact / "runs.tar.gz") as archive, archive.extractfile(relative) as source:
        index_bytes = source.read()
    folder = tmp_path_factory.mktemp("cold-off")
    path = folder / relative
    path.parent.mkdir(parents=True)
    path.write_bytes(index_bytes)
    return row, folder, json.loads(index_bytes)


def test_trace_stage_provenance_distinguishes_index_from_receipts(cold_off_index):
    row, _, index = cold_off_index
    counts, timing, sources = _bound_trace_telemetry(index, row["result"])
    assert counts["native_s"] == 35.34782303898828
    assert timing["evidence_staging_s"] == 0.00730587198631838
    assert timing["elapsed_s"] is None
    assert "evidence_staging_s" in sources["saved_index_verified"]
    assert "publication_s" in sources["service_reply_only"]
    assert "receipt_s" in sources["client_trace_only"]


@pytest.mark.parametrize("section,field,value,error", [
    ("solver_counts", "native_s", 0, "Solver counts differ"),
    ("solver_counts", "trim_iterations", 1, "Solver counts differ"),
    ("solver_counts", "undeclared_counter", 1, "Solver counts differ"),
    ("timing", "evidence_staging_s", 100, "evidence_staging_s differs"),
    ("timing", "precommit_elapsed_s", 0, "precommit_elapsed_s differs"),
    ("timing", "geometry_ready_s", 0, "geometry_ready_s differs"),
])
def test_trace_sample_refuses_telemetry_mutations(cold_off_index, section, field, value, error):
    row, folder, _ = cold_off_index
    tampered = deepcopy(row)
    tampered["result"][section][field] = value
    with pytest.raises(ValueError, match=error):
        _trace_sample(tampered, folder, SolverGuard(), page_repeats=1)


def test_paired_synthetic_publication_replays_shared_retries_and_control(tmp_path):
    report = synthetic_paired(tmp_path, count=129, page_repeats=2)
    samples = report["samples"]
    assert [(row["label"], row["capture"]) for row in samples] == list(ORDER)
    assert len({arm["payload_sha256"] for arm in report["startup"]}) == 1
    assert len({row["source_summary_sha256"] for row in samples}) == 1
    assert report["solver_calls"] == 0
    for row in samples:
        assert row["metrics"]["publication_s"] > row["metrics"]["staging_s"] > 0
        assert row["metrics"]["publication_peak_python_bytes"] > 0
        assert [attempt["attempt_id"] for attempt in row["attempts"]] == ["attempt-1", "attempt-2"]
        assert row["recorded_solver_counts"] == {"native_invocations": 2, "retries": 1}
        if row["capture"] == "on":
            assert row["status"] == "completed"
            assert row["bytes"]["unique_objects"] == 6
            pages = row["pages"]
            assert pages["page_lengths"] == [64, 64, 1] and pages["lossless"]
            assert pages["tail_page"]["files_opened"] == {
                "result.json": 1, f"objects/{pages['tail_page']['page_sha256']}": 1,
            }
            assert pages["outlier"] == {"strip_id": 38, "lift_n": 1.2}
        else:
            assert row["status"] == "inconclusive"
            assert row["bytes"]["unique_objects"] == 0 and row["pages"] is None
    assert all(pair["on_minus_off"]["evidence_bytes"] > 0 for pair in report["paired"])
