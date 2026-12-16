"""Controls against omissions, wrong governors and unlike reduced evidence."""

from collections import Counter, defaultdict
from copy import deepcopy

import pytest

from pair import audit, check_measurement, load_inputs, original_expectation


CRUISE = "warm-expected.cruise.pack_forward.off"
ROLL = "warm-expected.launch.initial.off.roll.minus.low"
GOVERNOR = "warm-high.cruise.pack_aft.off"


@pytest.fixture(scope="module")
def pinned():
    direct, reduced, published = load_inputs()
    return direct, reduced, published, original_expectation(direct[0])


def record(run, key):
    return run["mission_result"]["records"][key]


def test_actual_pair_keeps_support_magnitudes_and_sign_exceptions(pinned):
    result = audit(*pinned)
    assert result["case_count"] == 147
    assert result["archived_comparison_counts"] == {"within": 821, "compared": 1095}
    assert result["direct"]["support"] == result["reduced"]["support"] == {"direct": 130, "excluded": 16, "unresolved": 5}
    assert not result["bounds"]["same_model_package"]
    assert result["direct"]["stability"]["W12"]["governor"] == result["reduced"]["stability"]["W12"]["governor"] == GOVERNOR
    assert result["bounded_quantity_maxima"]["lift_n"]["max_abs"] == pytest.approx(.0028052873)
    assert result["bounded_quantity_maxima"]["electrical_power_w"]["max_relative"] == pytest.approx(.0141696615)
    sign = result["m8_numeric_sign_changes"]
    assert len({item["case_id"] for item in sign}) == 16
    assert Counter(item["quantity"] for item in sign) == {"pitch_residual_nm": 16, "moment_body_nm": 16}
    assert {item["classification"] for item in sign} == {"crosses_zero"}
    assert not result["strict_sign_agreement"]
    assert not result["signed_zero_encodings"]
    assert Counter(item["quantity"] for item in result["unbounded_numeric_sign_changes"]) == {
        "axial_excess_n": 29, "normal_residual_n": 18,
    }
    assert result["axial_sign_change_roles"] == {
        "cruise.level.supported": 12, "launch.level.supported": 9,
        "fast.level.supported": 5, "launch.steady.supported": 3,
    }
    for groups in result["signed_groups"]:
        assert len(groups) == 12
        assert all(len(item["near_ties"]) == 4 for item in groups.values())
        assert sum(item["authority_gaps"] for item in groups.values()) == 12
    assert result["native_dispatches"] == 0


def drop_role(a, b, published):
    del b["mission_result"]["records"][CRUISE]


def substitute_same_density(a, b, published):
    for run in (a, b):
        case = next(row for row in run["cases"] if row["case_id"] == CRUISE)
        for row in (record(run, CRUISE), case):
            row["condition"]["atmosphere"]["density_kg_m3"] = 1.05


def relabel_as_estimate(a, b, published):
    record(b, ROLL)["execution"] = "estimate-only"


def stale_stability_governor(a, b, published):
    for run in (a, b):
        summary = run["mission_result"]["report"]["cruise_stability"]
        summary["W12"]["governing"]["case_id"] = CRUISE


def change_signed_role(a, b, published):
    record(b, ROLL)["state"]["helix"] *= -1


def drop_group_setting(a, b, published):
    group = published["signed_roll_governors"][1]["8 m/s, -1, low"]
    group["requested"] = 3


def substitute_metric_value(a, b, published):
    case = next(row for row in published["pairs"] if row["first_id"] == CRUISE)
    case["metrics"]["lift_n"]["second"] += .01


def remove_gap_reason(a, b, published):
    case = next(row for row in b["cases"] if row["support"] == "excluded")
    case["reason"] = None


def remove_reduced_warning(a, b, published):
    b["warnings"] = [entry for entry in b["warnings"] if entry["id"] != "W12-fail"]


def false_moment_frame(a, b, published):
    for run in (a, b):
        record(run, CRUISE)["state"]["loads"]["axes"]["body"][0] = "aft"


def substitute_both_stock_identities(a, b, published):
    for run in (a, b):
        run["configuration"]["fingerprint"] = "e" * 64
        run["plan_fingerprint"] = "f" * 64
        run["bindings"]["solver"]["executable_sha256"] = "d" * 64


def substitute_both_signed_inputs(a, b, published):
    for run in (a, b):
        case = next(row for row in run["cases"] if row["case_id"] == ROLL)
        for row in (record(run, ROLL), case):
            condition = row["condition"]
            condition["battery_x_m"] += .02
            condition["pitch_setting"] = "high"
            condition["climb_target_m_s"] += .1


def substitute_bounded_and_unbounded_units(a, b, published):
    case = next(row for row in published["pairs"] if row["first_id"] == CRUISE)
    case["metrics"]["lift_n"]["units"] = case["metrics"]["force_body_n"]["units"] = "deg"


@pytest.mark.parametrize(("mutate", "reason"), [
    (drop_role, "case inventory"),
    (substitute_same_density, "decorated case binding differs"),
    (relabel_as_estimate, "terminal estimate"),
    (stale_stability_governor, "W12 reported governor"),
    (change_signed_role, "imposed helix"),
    (drop_group_setting, "signed support and authority coverage"),
    (substitute_metric_value, "published reduced"),
    (remove_gap_reason, "public case support or reason"),
    (remove_reduced_warning, "reduced warning"),
    (false_moment_frame, "wrong numerical axes"),
    (substitute_both_stock_identities, "stock configuration, plan, package or executable digest"),
    (substitute_both_signed_inputs, "decorated case binding differs"),
    (substitute_bounded_and_unbounded_units, "published units differ"),
])
def test_reject_disposable_pair_faults(pinned, mutate, reason):
    direct, reduced, published, expectation = pinned
    a, b, comparison = deepcopy((direct[1], reduced[1], published))
    mutate(a, b, comparison)
    with pytest.raises(ValueError, match=reason):
        audit((direct[0], a), (reduced[0], b), comparison, expectation)


def test_power_limit_is_relative_to_direct_and_zero_is_exact():
    for old, new, limit in ((100., 105.01, 5.), (0., .0001, 0.)):
        witness = {"first": old, "second": new, "difference": new-old, "tolerance": limit, "status": "within", "units": "W"}
        with pytest.raises(ValueError, match="exceeds registered difference ceiling"):
            check_measurement(old, new, witness, "electrical_power_w", "case", {}, defaultdict(list))


def test_signed_zero_encoding_is_not_a_crossing():
    finding = defaultdict(list)
    witness = {"first": 0., "second": -0., "difference": -0., "tolerance": .25, "status": "within", "units": "deg"}
    check_measurement(0., -0., witness, "aileron_deg", "case", {}, finding)
    assert [item["classification"] for item in finding["signed_zero"]] == ["signed_zero_encoding"]
    assert not finding["registered"]
