"""Mutation tests for the timed B19 numerical and source replay."""

from copy import deepcopy

import pytest

from signs import audit, compare_history, load, load_public, original_expectation, sign_class


GOVERNOR = "warm-expected.launch.established.level"
ROLL = "warm-expected.launch.initial.off.roll.minus.low"


@pytest.fixture(scope="module")
def sealed():
    return (*load(), original_expectation(load_public()[0]))


def test_four_exact_candidate_pairs_reproduce_the_signed_exception(sealed):
    result = audit(*sealed)
    assert compare_history(result) == dict.fromkeys(("cold", "warm-1", "warm-2", "warm-3"), True)
    for pair in result.values():
        assert pair["pairs"] == {"within": 821, "compared": 1095}
        assert pair["recomputed_avl_and_trim_states"] == {"d": 77, "r": 77}
        assert len(pair["pitch_signs"]) == 16
        assert pair["registered_sign_fields"] == 32
        assert {row["classification"] for row in pair["pitch_signs"].values()} == {"crosses_zero"}
        assert not pair["strict_sign_agreement"]
        assert pair["signed_zero_encodings"] == 0
        assert pair["unbounded_sign_issues"] == {"axial_excess_n": 29, "normal_residual_n": 18}
        assert pair["axial_sign_modes"] == {"level": 26, "steady": 3}
        assert pair["maxima"]["electrical_power_w"]["max_relative"] == pytest.approx(.01416966146)
        assert pair["signed_roll"] == [
            {"cap_deg": pytest.approx(10.2747), "diagnostic_groups": 12, "near_tied_settings": 48, "authority_gaps": 12}
        ] * 2


def pair(rows):
    return next(row for row in rows if row["kind"] == "pair" and row["round"] == "cold")


def attempt(rows):
    return next(row for row in rows if row["kind"] == "attempt" and row["id"] == "b19-cold-d")


def change_original_object(report, rows):
    attempt(rows)["original_files"]["result.json"] = "9" * 64


def change_signed_source_pointer(report, rows):
    signed = report["pairs"][0]["saved_comparison"]["signed_pitch_load_changes"][0]
    signed["d_source"]["json_pointer"] = signed["d_source"]["json_pointer"].replace("moment_body_nm/1", "moment_body_nm/2")


def wrong_body_duplicate(report, rows):
    attempt(rows)["cases"][GOVERNOR]["values"]["pitch_residual_nm"] *= -1


def remove_crossing(report, rows):
    report["pairs"][0]["saved_comparison"]["signed_pitch_load_changes"].pop()


def duplicate_crossing(report, rows):
    found = report["pairs"][0]["saved_comparison"]["signed_pitch_load_changes"]
    found.append(deepcopy(found[0]))


def wrong_avl_coefficient(report, rows):
    attempt(rows)["cases"][GOVERNOR]["load_totals"]["coefficients"]["Cmtot"] *= -1


def wrong_governor(report, rows):
    group = pair(rows)["signed_roll_governors"][1]["8 m/s, -1, low"]
    group["diagnostic_governor"]["case_id"] = ROLL.replace(".off.", ".level.")


def wrong_metric_unit(report, rows):
    cases = pair(rows)["matched_cases"]
    next(row for row in cases if row["d"] == GOVERNOR)["metrics"]["moment_body_nm"]["units"] = "ft lbf"


def changed_paired_body_value(report, rows):
    cases = pair(rows)["matched_cases"]
    next(row for row in cases if row["d"] == GOVERNOR)["metrics"]["lift_n"]["second"] += .001


def false_axial_convergence(report, rows):
    cases = pair(rows)["matched_cases"]
    values = next(row for row in cases if row["d"] == GOVERNOR)["metrics"]["axial_excess_n"]
    values["second"] = .011
    values["difference"] = values["second"] - values["first"]


def exchange_axial_metric_with_excluded_case(report, rows):
    cases = {row["d"]: row for row in pair(rows)["matched_cases"]}
    metric = cases["warm-high.fast.level"]["metrics"].pop("axial_excess_n")
    cases["warm-low.launch.initial.full"]["metrics"]["axial_excess_n"] = metric


@pytest.mark.parametrize(("mutator", "message"), [
    (change_original_object, "original file inventory digest"),
    (change_signed_source_pointer, "signed value/result link"),
    (wrong_body_duplicate, "duplicate pitch representations disagree"),
    (remove_crossing, "pitch exception denominator"),
    (duplicate_crossing, "duplicate evidence"),
    (wrong_avl_coefficient, "AVL body moment"),
    (wrong_governor, "diagnostic_governor identity"),
    (wrong_metric_unit, "moment_body_nm units"),
    (changed_paired_body_value, "paired reading differs from attempt"),
    (false_axial_convergence, "recomputed axial residual"),
    (exchange_axial_metric_with_excluded_case, "paired metric inventory changed"),
])
def test_false_timed_evidence_is_rejected(sealed, mutator, message):
    report, rows, expected = sealed
    candidate, details = deepcopy((report, rows))
    mutator(candidate, details)
    with pytest.raises(ValueError, match=message):
        audit(candidate, details, expected)


def test_true_crossings_and_signed_zero_encoding_are_distinct():
    assert sign_class(-1e-15, 1e-15) == "crosses_zero"
    assert sign_class(-1e-15, 0.0) == "reaches_zero"
    assert sign_class(-0.0, -1e-15) == "departs_zero"
    assert sign_class(-0.0, 0.0) == "signed_zero_encoding"
