"""Counterfactuals for the public B19 timing identity and decision review."""

from copy import deepcopy

import pytest

import identity


@pytest.fixture(scope="module")
def sealed():
    return (*identity.load(), identity.load_reference())


def test_all_eight_timed_receipts_and_four_decisions(sealed):
    result = identity.audit(*sealed)
    attempts = result["attempts"]
    assert len(attempts) == 8
    assert all(row["roles"] == 151 and row["inputs"] == 96 for row in attempts.values())
    assert [attempts[f"b19-{name}-r"]["estimate_publications"] for name in identity.ROUNDS] == [180, 180, 168, 168]
    for pair in result["pair_decisions"].values():
        assert pair["mission_roles"] == 147
        assert pair["governors"] == {
            "W2": "design-expected.cruise.pack_aft.level",
            "W3": "design-expected.fast.off",
            "W4": "design-expected.fast.off",
            "W5": "warm-expected.launch.initial.off.roll.minus.low",
            "W6_retained_minimum": "warm-high.cruise.pack_aft.off",
            "W12_retained_minimum": "warm-high.cruise.pack_aft.off",
            "roll_without_parent_authority": 12,
        }
        assert pair["flow5"] == {"cruise": "warm-expected.cruise.pack_aft.level",
                                 "climb": "warm-expected.launch.initial.steady"}


def wrong_stock_wheel(report, details):
    report["service_wheel_sha256"] = "d" * 64


def same_request_different_arm_preview(report, details):
    report["attempts"][0]["artifact_sha256"]["preview"] = report["attempts"][1]["artifact_sha256"]["preview"]


def replace_rehashed_workbook(report, details):
    detail = details[0]
    files = detail["original_files"]
    files["inputs/designs/flying-wing-1/workbook.xlsx"] = "b" * 64
    report["attempts"][0]["saved"]["original_inventory_sha256"] = identity.compact_sha(files)


def borrow_object_from_other_case(report, details):
    cases = details[0]["cases"]
    cases["warm-expected.cruise.pack_aft.off"]["dense_case_object_sha256"] = cases[
        "warm-expected.cruise.pack_aft.level"
    ]["dense_case_object_sha256"]


def change_cg_without_changing_input_bytes(report, details):
    case = details[0]["cases"]["warm-expected.cruise.pack_aft.off"]
    case["avl_reference"]["point_geometry_m"][0] += .02


def replace_estimate_parent(report, details):
    estimate = details[1]["signed_roll_history"][0]
    estimate["source_id"] = "warm-expected.launch.initial.level"
    estimate["source_sha256"] = details[1]["cases"][estimate["source_id"]]["observation_hashes"]["full"]


def overlap_estimate_generations(report, details):
    estimates = details[1]["signed_roll_history"]
    first = estimates[0]
    second = next(row for row in estimates[1:] if row["case_id"] == first["case_id"])
    second["received_s"] = (first["received_s"] + first["retraction_received_s"]) / 2


def change_both_cases_to_estimates(report, details):
    item = next(row for row in details[2]["matched_cases"] if row["d"] == "warm-expected.launch.initial.off.roll.minus.low")
    item["evidence_kind"] = ["estimate-only", "estimate-only"]


def invert_both_cruise_decisions(report, details):
    item = next(row for row in details[2]["matched_cases"] if row["d"] == "warm-high.cruise.pack_aft.off")
    for checks in item["checks"]:
        checks["W6"]["assessment"] = "pass"


def replace_both_roll_governors(report, details):
    for arm in details[2]["signed_roll_governors"]:
        arm["8 m/s, -1, low"]["supported_authority_governor"]["case_id"] = "warm-expected.launch.initial.level.roll.minus.low"


def change_nongoverning_roll_margin_in_both_arms(report, details):
    key = "warm-expected.launch.initial.steady.roll.plus.nominal"
    item = next(row for row in details[2]["matched_cases"] if row["d"] == key)
    for arm in ("first", "second"):
        item["metrics"]["travel_margin_deg"][arm] += .5


def replace_qualified_flow5_source(report, details):
    for arm in details[2]["diagnostic_readback"]["flow5"]:
        arm["selection"]["cruise"]["selected"] = arm["selection"]["cruise"]["eligible"][0]
        arm["comparisons"]["cruise"]["case_id"] = arm["selection"]["cruise"]["selected"]["case_id"]


def promote_vsm_both_arms(report, details):
    for arm in details[2]["diagnostic_readback"]["vsm"]:
        arm["status"] = "supported"
        arm["samples"][-1]["operating_supported"] = True


@pytest.mark.parametrize(("mutate", "message"), [
    (wrong_stock_wheel, "nominated stock deployment"),
    (same_request_different_arm_preview, "request or preview identity"),
    (replace_rehashed_workbook, "staged B19 input bytes differ"),
    (borrow_object_from_other_case, "duplicate or missing dense case object"),
    (change_cg_without_changing_input_bytes, "AVL reference differs"),
    (replace_estimate_parent, "estimate lacks its authorized role or parent"),
    (overlap_estimate_generations, "published before retraction"),
    (change_both_cases_to_estimates, "estimate, reduction or reuse classification"),
    (invert_both_cruise_decisions, "W6 directional classification"),
    (replace_both_roll_governors, "supported_authority_governor differs"),
    (change_nongoverning_roll_margin_in_both_arms, "signed parent pitch or command travel differs"),
    (replace_qualified_flow5_source, "Flow5 cruise governor"),
    (promote_vsm_both_arms, "VSM coverage or remaining gap"),
])
def test_detects_coherent_portable_evidence_substitutions(sealed, mutate, message):
    stock, observed, reference = sealed
    report, details = deepcopy((stock, observed))
    mutate(report, details)
    with pytest.raises(ValueError, match=message):
        identity.audit(report, details, reference)
