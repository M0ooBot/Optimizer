"""M6 saved diagnostic fixtures and comparison controls."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from planeopt.fw_archive_comparison import compare_distributions
from planeopt.fw_archive_sources import ISSUE_COMMIT, LOW_SPEED_COMMIT
from planeopt.fw_archive_sweep import saved_sweep_events
from planeopt.fw_results_archive import (
    AVL_CASE, LEGACY_ID, LL_CASE, LOW_SPEED_ID, MATCHED_ID,
    list_archive_runs, load_archive, read_archive_raw,
)
from tools.fw_m6_archive_prepare import prepare
from tools.fw_m6_review_read import _audit_hook, _configured_paths


@pytest.fixture(scope="module")
def frozen_design(tmp_path_factory):
    for commit in (ISSUE_COMMIT, LOW_SPEED_COMMIT):
        if subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True).returncode:
            pytest.skip(f"Frozen source Git object unavailable: {commit}")
    design = tmp_path_factory.mktemp("archive") / "flying-wing-1"
    prepare(design)
    return design


def _catalog(frozen_design, run_id):
    return load_archive(frozen_design, run_id)


def _evidence(catalog, evidence_id):
    return next(s for s in catalog["series"] if s["evidence_id"] == evidence_id)


def test_frozen_legacy_b19(frozen_design):
    assert {r["run_id"] for r in list_archive_runs(frozen_design)} == {LEGACY_ID, MATCHED_ID, LOW_SPEED_ID}
    legacy = _catalog(frozen_design, "b19-legacy-development")
    assert legacy["run"]["run_id"] == LEGACY_ID
    assert not legacy["comparisons"]
    case, = legacy["cases"]
    assert (case["case_id"], case["state"], case["outcome"]) == ("warm/expected", "direct", "fail")
    assert case["derived_status"] == "extrapolated"
    assert case["first_section_validated"] is True
    warning, = legacy["warnings"]
    assert warning["sample_alpha_deg"] == [0, 4]
    assert warning["sample_speed_ms"] == pytest.approx(9.6494354162)
    assert warning["aircraft_cl_samples"] == pytest.approx([-.0381406288, .1110690568])
    assert warning["aircraft_cl_required"] == pytest.approx(.7269430536)
    assert warning["reported_speed_ms"] == pytest.approx(9.0540251231)
    rows = _evidence(legacy, "stall.section_utilization")["rows"]
    assert len(rows) == 4544
    assert {r["source_index"] for r in rows} == set(range(4544))
    assert [r["y_m"] for r in rows] == sorted(r["y_m"] for r in rows)
    assert all("y_left_m" not in r and "lift_n" not in r for r in rows)
    assert warning["inner_peak"]["y_m"] == pytest.approx(.08436749425)
    assert abs(warning["outer_peak"]["y_m"]) == pytest.approx(.3039935534)
    assert warning["outer_peak"]["utilization"] == pytest.approx(.9710053738)
    assert {g["quantity"] for g in legacy["gaps"]} == {"wind_axis_lift", "paired_avl", "strip_boundaries"}


@pytest.mark.parametrize("suffix,counts", [("lift", (38, 38)), ("native_lift", (4544, 308))])
def test_matched_b19_lift_and_solver_closure(frozen_design, suffix, counts):
    catalog = _catalog(frozen_design, MATCHED_ID)
    ca, cb = catalog["cases"]
    a, b = (_evidence(catalog, f"{case}.{suffix}") for case in (LL_CASE, AVL_CASE))
    assert tuple(len(s["rows"]) for s in (a, b)) == counts
    report = compare_distributions(ca, a, cb, b, test_disagreement_threshold_pp=25)
    assert report["overlay_allowed"]
    assert report["basis"] == "fixed_angle"
    assert report["warnings"][0]["test_only"] is True
    assert report["a"]["center_share_pct"] == pytest.approx(23.86, abs=.01)
    assert report["b"]["center_share_pct"] == pytest.approx(52.80, abs=.01)
    assert report["center_share_delta_pp"] == pytest.approx(28.94, abs=.01)
    for arm, strip_n, solver_n in (("a", 1.5643783755, 1.5643783755), ("b", 1.8775927789, 1.8776361955)):
        side = report[arm]
        assert side["native_wing_total_n"] == pytest.approx(strip_n, abs=1e-8)
        assert side["binned_wing_total_n"] == pytest.approx(strip_n, abs=1e-8)
        assert side["solver_total_n"] == pytest.approx(solver_n, abs=1e-8)
        assert side["closure_residual_n"] == pytest.approx(strip_n - solver_n, abs=1e-8)
        assert side["uncovered_force_n"] == pytest.approx(0, abs=1e-8)
    if suffix == "lift":
        assert a["source_column"] == "Replay LL16" and b["source_column"] == "Replay AVL"
        for arm in ("a", "b"):
            center = next(r for r in report[arm]["bins"] if r["y_left_m"] == 0)
            outer = next(r for r in report[arm]["bins"] if r["y_left_m"] == pytest.approx(.275))
            if arm == "a":
                assert center["lift_density_n_m"] < .5 * outer["lift_density_n_m"]
            else:
                assert center["lift_density_n_m"] > outer["lift_density_n_m"]


def test_archived_native_bytes_are_case_scoped_and_bounded(frozen_design):
    aid = f"{LL_CASE}.native_csv"
    raw = read_archive_raw(frozen_design, MATCHED_ID, LL_CASE, aid, length=23)
    assert raw["data"] == b"left_m,right_m,y_m,x_qc"
    assert raw["next_offset"] == 23
    with pytest.raises(ValueError):
        read_archive_raw(frozen_design, MATCHED_ID, AVL_CASE, aid)
    with pytest.raises(ValueError):
        read_archive_raw(frozen_design, LEGACY_ID, LL_CASE, aid)
    with pytest.raises(ValueError):
        read_archive_raw(frozen_design, MATCHED_ID, LL_CASE, aid, length=65537)


def _arm(name, edges):
    case = {
        "case_id": name, "status": "ok", "lift_n": 4., "aircraft_cl": .4,
        "comparison_conditions": {
            "projected_semispan_m": .2, "symmetric_state": True, "geometry_hash": "uncut",
            "surface_inclusion": ["wing"], "reference_frame": "wind axes", "normalization": "absolute lift in N",
            "reference_dimensions": {"area_m2": 1., "chord_m": 1., "span_m": 1.},
            "axes_reference": [0, 0, 0], "speed_ms": 10.,
            "atmosphere": {"pressure_pa": 101325., "temperature_k": 288., "density_kg_m3": 1.2},
            "sideslip_deg": 0., "power": "off",
            "controls_deg": {"left": 0., "right": 0.}, "trim_basis": "fixed incidence",
            "initialization": "cold", "alpha_deg": 4., "lift_n": 4.,
        },
    }
    rows = [{"y_left_m": x, "y_right_m": y, "surface": "wing", "lift_n": 10 * (y - x), "support": "available"}
            for x, y in zip(edges, edges[1:])]
    return case, {"case_id": name, "evidence_id": f"{name}.lifts", "quantity": "wind_axis_lift",
                  "quantity_units": "N", "units": {"y_left_m": "m", "y_right_m": "m", "lift_n": "N"},
                  "support": "available", "rows": rows}


def test_unequal_meshes_recover_equal_force_density():
    a, sa = _arm("sparser", [-.2, -.08, .0, .2])
    b, sb = _arm("finer", [-.2, -.1, -.02, .03, .14, .2])
    r = compare_distributions(a, sa, b, sb, test_disagreement_threshold_pp=1)
    assert r["overlay_allowed"] and not r["warnings"]
    assert r["center_share_delta_pp"] == pytest.approx(0, abs=1e-9)
    assert [row["lift_density_n_m"] for row in r["a"]["bins"]] == pytest.approx([10] * len(r["a"]["bins"]))


@pytest.mark.parametrize("field,value", [
    ("surface_inclusion", ["wing", "tip-fin"]), ("controls_deg", {"left": 1., "right": 1.}),
    ("initialization", "previous angle"),
])
def test_mismatched_conditions_withdraw_overlay(field, value):
    a, sa = _arm("a", [-.2, .0, .2])
    b, sb = _arm("b", [-.2, .0, .2])
    b["comparison_conditions"][field] = value
    r = compare_distributions(a, sa, b, sb)
    assert not r["overlay_allowed"] and r["center_share_delta_pp"] is None
    assert [g["field"] for g in r["gaps"]] == [field]


def test_asymmetric_commands_missing_strip_near_zero_and_failed_branch():
    a, sa = _arm("a", [-.2, -.1, .0, .1, .2])
    b, sb = _arm("b", [-.2, .0, .2])
    for case in (a, b):
        case["comparison_conditions"].update(symmetric_state=False, controls_deg={"left": 2., "right": -2.})
    r = compare_distributions(a, sa, b, sb)
    assert r["overlay_allowed"] and r["symmetry_check"] == "inapplicable_or_unestablished"
    sa["rows"][1]["support"] = "unsupported"
    r = compare_distributions(a, sa, b, sb)
    assert not r["overlay_allowed"]
    assert r["a"]["center_share_pct"] is None
    assert any(bin["lift_density_n_m"] is None for bin in r["a"]["bins"])
    assert {g["reason"] for g in r["gaps"]} == {"unsupported_strip_rows", "strip_coverage_gap"}
    sa["rows"][1]["support"] = "available"
    a["aircraft_cl"] = .001
    r = compare_distributions(a, sa, b, sb)
    assert r["overlay_allowed"] and r["center_share_delta_pp"] is None
    assert r["warnings"][0]["warning"] == "regional_share_unavailable"
    a["status"] = "failed"
    r = compare_distributions(a, sa, b, sb)
    assert not r["overlay_allowed"] and r["gaps"] == [{"case_id": "a", "reason": "unsupported_operating_point"}]


def test_b19_lookup_window_replay(frozen_design):
    catalog = _catalog(frozen_design, LOW_SPEED_ID)
    for branch, (panels, alpha, lift) in zip(catalog["diagnostics"]["branches"], [(32, 6.21, 2.5813), (64, 6.33, 2.5563)], strict=True):
        event = branch["lookup_window_crossing"]
        assert branch["panels_per_half"] == panels
        assert branch["events"]["wing"]["status"] == "unresolved"
        assert event["alpha_deg"] == pytest.approx(alpha, abs=.005)
        assert event["lift_n"] == pytest.approx(lift, abs=.0001)
        assert event["w7_eligible"] is False and event["wider_crossing"] is None
        assert event["classification"] == "lookup_window_diagnostic"
        assert len(event["sample_ids"]) == 2
    assert {gap["state"] for gap in catalog["gaps"]} == {"unsupported"}


def test_low_speed_peak_withdraws_bracket_on_removed_flank_or_gap():
    samples = []
    for i, cl in enumerate((.3, .5, .4)):
        samples.append(dict(id=str(i), alpha_deg=3. + i, cl=cl, lift_n=cl * 10, lift_to_weight=cl,
                            operating_supported=True, history="ascending", speed_ms=8,
                            continuation_parent=str(i - 1) if i else None,
                            strips=[dict(strip_id=0, angle_margin_deg=None, alpha_section_deg=3. + i)]))
    record = dict(W7={"status": "unresolved"}, samples=samples)
    unchanged = deepcopy(record)
    peak = saved_sweep_events(record["samples"])["wing"]
    assert peak["status"] == "bracketed"
    assert peak["angle_bracket_deg"] == [3, 5]
    assert [s["id"] for s in peak["sources"]] == ["0", "1", "2"]
    lost = saved_sweep_events(samples[:-1])["wing"]
    assert lost["reason"] == "sweep_endpoint" and "angle_bracket_deg" not in lost
    gap = [dict(s, operating_supported=False) if s["id"] == "2" else s for s in samples]
    lost = saved_sweep_events(gap)["wing"]
    assert lost["reason"] == "missing_or_incompatible_flank" and "angle_bracket_deg" not in lost
    assert record == unchanged


def test_blind_read_runner_hashes_exact_payload(frozen_design, tmp_path):
    trace = tmp_path / "trace.jsonl"
    config = dict(os.environ, FW_REVIEW_ROOT=str(frozen_design.parent), FW_REVIEW_TRACE=str(trace),
                  FW_REVIEW_RUNS=json.dumps({frozen_design.name: [LEGACY_ID]}))
    # Test the command's own fresh interpreter so its process-level guard stays installed for the read.
    output = subprocess.run(
        [sys.executable, "-m", "tools.fw_m6_review_read", frozen_design.name, LEGACY_ID, "get_spanwise_data",
         "evidence_id=stall.section_utilization", "case_id=warm/expected", "fields=y_m,utilization", "limit=2"],
        env=config, capture_output=True, check=True,
    )
    row = json.loads(trace.read_text(encoding="utf8"))
    assert row["rows_returned"] == 2 and row["case_ids"] == ["warm/expected"]
    assert row["evidence_ids"] == ["stall.section_utilization"]
    assert row["response_sha256"] == hashlib.sha256(output.stdout.rstrip(b"\r\n")).hexdigest()
    assert json.loads(output.stdout)["total_rows"] == 4544
    with pytest.raises(ValueError, match="allowlist"):
        _configured_paths(config, frozen_design.name, LEGACY_ID, {"other_run_id": MATCHED_ID})


def test_blind_review_audit_blocks_processes_and_fixture_changes(tmp_path):
    guard = _audit_hook(tmp_path)
    source = str(tmp_path / "result.json")
    guard("open", (source, "r", os.O_RDONLY))
    with pytest.raises(PermissionError):
        guard("subprocess.Popen", ())
    with pytest.raises(PermissionError):
        guard("open", (source, "a", os.O_APPEND | os.O_WRONLY))
    with pytest.raises(PermissionError):
        guard("os.rename", (source, str(tmp_path / "other.json"), -1, -1))


def test_review_trace_appends_complete_lines_from_concurrent_processes(tmp_path):
    trace, gate = tmp_path / "trace.jsonl", tmp_path / "start"
    code = """
from pathlib import Path
import sys
from time import sleep
from tools.fw_m6_review_read import _append_trace

trace, gate = map(Path, sys.argv[1:3])
worker = int(sys.argv[3])
while not gate.exists():
    sleep(.01)
for entry in range(24):
    _append_trace(trace, dict(worker=worker, entry=entry, payload=str(worker) * 24000))
"""
    children = []
    try:
        for worker in range(4):
            children.append(subprocess.Popen([sys.executable, "-c", code, str(trace), str(gate), str(worker)]))
        gate.touch()
        assert all(child.wait(timeout=30) == 0 for child in children)
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait()

    rows = [json.loads(line) for line in trace.read_text(encoding="utf8").splitlines()]
    assert len(rows) == 96
    assert {(row["worker"], row["entry"]) for row in rows} == {(w, i) for w in range(4) for i in range(24)}
    assert all(row["payload"] == str(row["worker"]) * 24000 for row in rows)
