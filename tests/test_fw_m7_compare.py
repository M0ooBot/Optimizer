from copy import deepcopy
from hashlib import sha256
import json
import sys

import pytest

from tools import fw_m7_compare

from tools.fw_m7_compare import (
    M5_ARMS, M5_RELEASE, compare_metrics, governors, load_m5, logical_key, reconcile, reduction_switches,
)


def _row(identifier, day):
    return dict(
        id=identifier, phase="cruise", mode="off", execution="dispatched",
        condition=dict(atmosphere=dict(day=day, pressure_pa=100000., temperature_k=273.15,
                                       density_kg_m3=1.21, dynamic_viscosity_pa_s=1.7e-5),
                       mass_case="expected"),
        state=dict(status="supported", lift_n=5., force_body_n=[1., 2., 3.]),
    )


def test_case_join_matches_atmosphere_but_preserves_mission_role_and_air_speed_evidence():
    old = _row("cold-expected.cruise.forward.off", "cold")
    new = _row("design-expected.cruise.forward.off", "design")
    assert logical_key(new) == logical_key(old)
    new["condition"]["atmosphere"]["temperature_k"] += .1
    assert logical_key(new) != logical_key(old)
    new = _row("design-expected.launch.initial.off", "design")
    assert logical_key(new) != logical_key(old)


def test_required_values_remain_missing_even_when_both_outputs_omit_them():
    before = _row("cold-expected.cruise.forward.off", "cold")
    after = deepcopy(before)
    results = compare_metrics(before, after, (True, True))
    assert results["lift_n"]["status"] == "within"
    assert results["elevator_deg"]["status"] == "missing"
    after["state"]["units"] = {"lift_n": "lbf"}
    after["state"]["force_body_n"].pop()
    results = compare_metrics(before, after, (True, True))
    assert results["lift_n"]["status"] == "incompatible"
    assert results["force_body_n"]["status"] == "incompatible"


def test_m5_public_direct_and_reduced_replay_keep_full_signed_matrix_and_diagnostics():
    direct, reduced = [load_m5(M5_RELEASE, arm) for arm in M5_ARMS.values()]
    result = reconcile(direct, reduced)
    assert result["first_cases"] == result["second_cases"] == result["matching_logical_roles"] == 147
    assert result["compatible_physical_inputs"] == 147
    assert result["first_only"] == result["second_only"] == []
    left, right = result["signed_roll_governors"]
    assert sum(group["requested"] for group in left.values()) == 48
    assert sum(group["requested"] for group in right.values()) == 48
    assert len(left) == len(right) == 12
    assert result["first"]["vsm"]["samples"] and result["second"]["vsm"]["samples"]
    assert set(result["first"]["flow5"]["comparisons"]) == {"cruise", "climb"}
    assert result["metric_status_counts"]["missing"] > 0
    assert any(arm and "legacy_metadata_ambiguity" in arm for row in result["pairs"] for arm in row["propulsion"])


def test_equal_scalars_with_conflicting_axes_or_moment_reference_are_incompatible():
    a = _row("cold-expected.cruise.forward.off", "cold")
    b = deepcopy(a)
    for item in (a, b):
        item["state"].update(modeled_drag_n=.4, axial_excess_n=.01, normal_residual_n=.002,
                             pitch_residual_nm=.0002)
    wrong_axes = compare_metrics(a, b, (True, False))
    assert all(wrong_axes[name]["status"] == "incompatible" for name in
               ("lift_n", "modeled_drag_n", "axial_excess_n", "normal_residual_n", "pitch_residual_nm"))
    wrong_ref = compare_metrics(a, b, (False, True))
    assert wrong_ref["pitch_residual_nm"]["status"] == "incompatible"
    assert wrong_ref["lift_n"]["status"] == "within"


def test_diagnostic_signed_limit_does_not_displace_supported_governor():
    examples = [
        dict(id="plus-unsupported", phase="roll", sign=1, edge="low", execution="dispatched",
             condition={"speed_m_s": 8.}, state=dict(travel_margin_deg=-2., status="supported",
                                                    assessment="unresolved", parent_supported=False)),
        dict(id="plus-supported", phase="roll", sign=1, edge="low", execution="dispatched",
             condition={"speed_m_s": 8.}, state=dict(travel_margin_deg=.2, status="supported",
                                                    assessment="pass", parent_supported=True)),
        dict(id="minus-supported", phase="roll", sign=-1, edge="low", execution="dispatched",
             condition={"speed_m_s": 8.}, state=dict(travel_margin_deg=.1, status="supported",
                                                    assessment="pass", parent_supported=True)),
    ]
    groups = governors(examples)
    plus = groups["8 m/s, +1, low"]
    minus = groups["8 m/s, -1, low"]
    assert plus["diagnostic_governor"]["case_id"] == "plus-unsupported"
    assert plus["supported_authority_governor"]["case_id"] == "plus-supported"
    assert plus["unresolved_authority"] == 1
    assert minus["supported_authority_governor"]["case_id"] == "minus-supported"


DIRECT = "stock-direct-v1"
REDUCED = "stock-reduced-v1"
PARENT = "warm-expected.launch.initial.full"
SIGNED = PARENT + ".roll.plus.low"
SOURCE_SHA = "1" * 64
AVL_SHA = "2" * 64


def _published_receipt(root, configuration, *, revision="b19", status="completed"):
    reduced = configuration == REDUCED
    label = configuration
    root.mkdir()
    receipt = root / "client"
    receipt.mkdir()
    result = root / "result.json"
    case = dict(_row(PARENT, "warm"), phase="launch", mode="full")
    case["condition"].update(speed_m_s=8.)
    case["observation_hashes"] = {"full": SOURCE_SHA}
    signed = dict(_row(SIGNED, "warm"), phase="roll", mode="roll", sign=1, edge="low", parent=PARENT)
    signed["condition"].update(speed_m_s=8.)
    signed["counts"] = {"process_starts": 2, "operating_points": 2}
    signed["state"] = dict(status="supported", required_roll_deg=1.2, travel_margin_deg=.6,
                           parent_supported=True, assessment="pass", attempts=[{}])
    planned_cases = [dict(case_id=PARENT, category="launch", support="direct"),
                     dict(case_id=SIGNED, category="roll", support="direct"),
                     dict(case_id="flow5.cruise", category="flow5", support="excluded", reason="Unqualified fixture")]
    switches, bindings, events, methods = [], {"solver": {"executable_sha256": AVL_SHA}}, [], {}
    if reduced:
        switches = ["powered", "roll"]
        bindings["experiment"] = {"reductions": switches}
        case["state"]["powered_prediction"] = {"local_iterations": 3}
        signed.update(execution="estimate-only", counts={"direct_evaluations": 0}, state=dict(
            status="estimate-only", assessment="unresolved", parent_state_sha256=SOURCE_SHA,
            reduction_estimate=dict(required_roll_deg=1.7, travel_margin_deg=.1),
        ))
        planned_cases[1].update(support="estimated", estimate_observation_id="final", estimate_run_id=label)
        source = dict(event="observation", observation_kind="signed-roll-estimate", case_id=SIGNED,
                      source_sha256=SOURCE_SHA, source_ids=[PARENT])
        events = [dict(source, observation_id="initial"),
                  dict(event="retraction", observation_id="initial", reason="Prior authority replaced"),
                  dict(source, observation_id="final"), dict(event="case_accounted", case_id=SIGNED,
                                                           execution="estimate-only", estimate_observation_id="final")]
        methods = {"selective_roll": {"estimate_only": 1}, "powered_prediction": {
            "direct_checks": 1, "native_points": 1, "electrical_lookups": 1, "local_iterations": 3,
        }}
    trace = json.dumps({"events": {"native_and_observations": events}}).encode()
    (root / "scheduler.json").write_bytes(trace)
    starts = 2 if reduced else 5
    data = dict(schema="fw-routine-result-v1", revision=revision, status=status, run_id=label,
                parent_run_id=None, configuration=dict(id=configuration), plan_fingerprint="fixture-" + configuration,
                input_hashes={"fixture": "matched"}, mission_declaration={"revision": revision},
                mission=dict(revision=revision, installation={}), bindings=bindings, cases=planned_cases,
                solver_deployment={"avl": {"sha256": AVL_SHA}},
                mission_result=dict(records={PARENT: case, SIGNED: signed}, report={},
                                    identity_data=dict(reduction=dict(switches=switches))),
                scheduler_evidence=dict(file="scheduler.json", sha256=sha256(trace).hexdigest()),
                work=dict(actual=dict(native_processes_started=starts, native_processes_reaped=starts,
                                      native_operating_points_attempted=starts, native_retries_started=0,
                                      logical_cases_planned=3, logical_cases_accounted=3,
                                      estimates_published=sum(event["event"] == "observation" for event in events)),
                          bounds=dict(native_processes_started=10, max_native_operating_points=10, native_retries_started=0),
                          method_counts=methods),
                timing={"complete_cg_target_s": 90., "final_receipt_target_s": 300.})
    result.write_text(json.dumps(data), encoding="utf-8")
    response = json.dumps(dict(run_id=label, revision=revision, configuration=data["configuration"], status=status,
                               result=str(result), plan_fingerprint=data["plan_fingerprint"],
                               timing={"committed_receipt_s": 301.})).encode()
    (receipt / "response.json").write_bytes(response)
    (receipt / "receipt.json").write_text(json.dumps(dict(is_error=False, response_sha256=sha256(response).hexdigest(),
                                                          received_s=305., progress_received_s={"complete_cg_s": 99.})), encoding="utf-8")
    return receipt


@pytest.mark.parametrize(("revision", "status", "error"), [("b06", "completed", "B19 revision"),
                                                           ("b19", "partial", "completed screen")])
def test_b19_rejects_wrong_revision_or_partial_before_loading_history(tmp_path, monkeypatch, revision, status, error):
    receipt = _published_receipt(tmp_path / "arm", DIRECT, revision=revision, status=status)
    monkeypatch.setattr(fw_m7_compare, "load_m5", lambda *_: pytest.fail("An ineligible input reached historical matching"))
    monkeypatch.setattr(sys, "argv", ["fw_m7_compare.py", "b19", str(receipt), str(tmp_path / "unused.json")])
    with pytest.raises(ValueError, match=error):
        fw_m7_compare.main()


def test_b19_current_cli_keeps_estimate_lineage_and_compares_exact_work(tmp_path, monkeypatch):
    first = _published_receipt(tmp_path / "first", DIRECT)
    second = _published_receipt(tmp_path / "second", REDUCED)
    output = tmp_path / "pair.json"
    monkeypatch.setattr(sys, "argv", ["fw_m7_compare.py", "b19-current", str(first), str(second), str(output)])
    fw_m7_compare.main()
    pair = json.loads(output.read_bytes())["m7_direct_to_reduced"]
    assert pair["status"] == "review_required" and pair["first"]["reduction_switches"] == []
    assert pair["second"]["reduction_switches"] == ["powered", "roll"]
    assert reduction_switches({"switches": ["roll"]}) == ["roll"]
    assert pair["stock_avl_sha256"] == AVL_SHA
    assert pair["matching_logical_roles"] == 2
    signed = next(row for row in pair["pairs"] if row["first_id"] == SIGNED)
    assert signed["evidence_types"] == ["direct", "estimate-only"] and signed["includes_estimate_only_evidence"]
    assert signed["metrics"]["required_roll_deg"]["difference"] == pytest.approx(.5)
    assert signed["metrics"]["required_roll_deg"]["status"] == "outside"
    assert signed["metrics"]["required_roll_deg"]["tolerance"] == .25
    assert pair["evidence"]["reduced"]["cases"]["flow5.cruise"]["kind"] == "excluded"
    ledger = pair["evidence"]["reduced"]["estimates"]
    assert ledger["trace_status"] == "read" and ledger["terminal"] == {SIGNED: "final"}
    assert ledger["published_count"] == 2 and ledger["reported_terminal"] == 1
    assert ledger["publication_count_matches"] and ledger["terminal_count_matches"]
    assert ledger["accounted_observation_ids"] == {SIGNED: ["final"]}
    assert [r["observation_id"] for r in ledger["retractions"]] == ["initial"]
    assert not ledger["unfinished_observation_ids"] and not ledger["invalid_terminal_cases"]
    assert pair["evidence"]["reduced"]["cases"][SIGNED]["native_operating_points"] == 0
    work = pair["work_reconciliation"]
    assert work["delta"]["native_processes_started"] == dict(direct=5, reduced=2, difference=-3)
    assert work["delta"]["estimates_published"] == dict(direct=0, reduced=2, difference=2)
    assert work["delta"]["terminal_roll_estimates"] == dict(direct=0, reduced=1, difference=1)
    assert work["delta"]["powered_prediction_local_iterations"]["difference"] == 3
    assert work["reduced_checks"]["within_published_ceiling"]["vsm_library_calls"] is None
    assert pair["timing_observations"]["reduced"]["client_targets"]["complete_cg"]["seconds_over_target"] == 9.
    assert pair["timing_observations"]["reduced"]["response_timing"]["committed_receipt_s"] == 301.


def test_current_b19_reports_unverified_trace_and_rejects_changed_inputs(tmp_path):
    before = fw_m7_compare.load_m7(_published_receipt(tmp_path / "direct", DIRECT))
    after = fw_m7_compare.load_m7(_published_receipt(tmp_path / "reduced", REDUCED))
    (after["source"].parent / "scheduler.json").write_bytes(b"{}")
    result = fw_m7_compare.compare_b19_current(before, after)
    ledger = result["evidence"]["reduced"]["estimates"]
    assert ledger["trace_status"] == "unavailable" and "SHA-256" in ledger["reason"]
    after["response_identity"]["revision"] = "b06"
    with pytest.raises(ValueError, match="receipt and saved screen have different revision"):
        fw_m7_compare.compare_b19_current(before, after)
    after["response_identity"]["revision"] = "b19"
    after["data"]["input_hashes"] = {"fixture": "different"}
    with pytest.raises(ValueError, match="same bound inputs"):
        fw_m7_compare.compare_b19_current(before, after)


@pytest.mark.parametrize("fault", ["mismatch", "duplicate", "extra"])
def test_current_b19_reconciles_raw_estimate_finalizations(tmp_path, fault):
    arm = fw_m7_compare.load_m7(_published_receipt(tmp_path / "reduced", REDUCED))
    trace_path = arm["source"].parent / "scheduler.json"
    trace = json.loads(trace_path.read_bytes())
    events = trace["events"]["native_and_observations"]
    final = events[-1]
    if fault == "mismatch":
        final["estimate_observation_id"] = "initial"
    elif fault == "duplicate":
        events.append(final.copy())
    else:
        events.append(dict(final, case_id="other.roll"))
    payload = json.dumps(trace).encode()
    trace_path.write_bytes(payload)
    arm["data"]["scheduler_evidence"]["sha256"] = sha256(payload).hexdigest()
    ledger = fw_m7_compare.estimate_ledger(arm, fw_m7_compare.case_evidence(arm["data"]))
    assert ledger["trace_status"] == "read" and ledger["issues"]
    assert ledger["invalid_terminal_cases"] == ([] if fault == "extra" else [SIGNED])
