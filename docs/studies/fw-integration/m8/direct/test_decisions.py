"""Mutation checks for the standalone B19 compact decision replay."""

from copy import deepcopy

import pytest

from decisions import audit, load_public, original_expectation


CRUISE = "warm-high.cruise.pack_aft.off"
ROLL = "warm-expected.launch.initial.off.roll.minus.low"
POWERED = "warm-expected.launch.initial.level"


@pytest.fixture(scope="module")
def public_capture():
    request, response = load_public()
    return request, response, original_expectation(request)


def records(data):
    return data["mission_result"]["records"]


def report(data):
    return data["mission_result"]["report"]


def test_pinned_direct_decisions(public_capture):
    result = audit(*public_capture)
    assert result["cases_bound"] == 147
    assert result["case_support"] == {"direct": 130, "excluded": 16, "unresolved": 5}
    assert result["physics"] == {"installed": 83, "compact_aero": 77}
    assert result["stability"]["W6"]["governor"] == result["stability"]["W12"]["governor"] == CRUISE
    assert result["stability"]["W12"]["nominal"] == pytest.approx(.01811938777)
    assert result["roll"]["tested"] == 48
    assert result["roll"]["diagnostic_cap_deg"] == pytest.approx(10.2747)
    assert result["diagnostics"]["vsm_supported"] == 4
    assert result["diagnostics"]["grid"] == "inconclusive"
    assert result["diagnostics"]["flow5"]["cruise"]["pitch_warning"]
    assert result["diagnostics"]["flow5"]["climb"]["pitch_warning"]
    assert result["solver_dispatches"] == 0


def test_nominal_and_all_row_governors_have_distinct_scopes(public_capture):
    windows = audit(*public_capture)["windows"]
    w2, w3 = windows["W2"], windows["W3"]
    assert w2["nominal_governor"] == "design-expected.cruise.pack_aft.level"
    assert w2["all_rows_minimum"] == "design-low.cruise.pack_aft.level"
    assert w2["nominal_assessment"] == w2["all_rows_minimum_assessment"] == "marginal"
    assert w3["nominal_governor"] == "design-expected.fast.off"
    assert w3["all_rows_minimum"] == "design-low.fast.off"
    assert w3["nominal_assessment"] == "unresolved"
    assert w3["all_rows_minimum_assessment"] == "marginal"
    for row in windows.values():
        assert row["all_rows_minimum_worst_margin"] < row["nominal_governor_worst_margin"]


def wrong_cg_on_both_surfaces(data):
    case = next(row for row in data["cases"] if row["case_id"] == CRUISE)
    for row in (case, records(data)[CRUISE]):
        row["condition"]["cg_xyz_m"][0] += .003


def wrong_power_support(data):
    next(row for row in data["cases"] if row["case_id"] == POWERED)["support"] = "direct"


def missing_aero(data):
    del records(data)[CRUISE]["state"]["loads"]


def altered_off_thrust(data):
    records(data)[CRUISE]["state"]["installed_propulsion"]["thrust_n"] = .6


def wrong_static_threshold(data):
    data["mission"]["quantities"]["hand_launch_screen"]["thrust_to_weight_min"] = .1


def false_nominal_pass(data):
    report(data)["requirements"]["W3"]["assessment"] = "pass"


def substituted_w2_governor(data):
    substitute = "design-low.cruise.pack_aft.level"
    report(data)["requirements"]["W2"]["governing_case"] = substitute
    next(row for row in data["warnings"] if row["id"] == "W2-marginal")["source_ids"] = [substitute]


def stale_w12_root(data):
    records(data)[CRUISE]["checks"]["W12"]["evidence"]["expected"]["roots_per_s"][1]["real"] += .05


def missing_w12_edge(data):
    records(data)[CRUISE]["checks"]["W12"]["evidence"]["sensitivity"].pop()


def sign_reversal(data):
    records(data)[ROLL]["state"]["helix"] *= -1


def unsupported_roll_parent_credit(data):
    key = "warm-expected.launch.initial.level.roll.plus.nominal"
    records(data)[key]["state"].update(parent_supported=True, assessment="pass")


def unsupported_cg_recommendation(data):
    report(data)["grid"]["proposed_station_m"] = .13


def false_w9_closure(data):
    data["geometry"]["installation"]["W9"] = "closed"


def mismapped_warning(data):
    next(row for row in data["warnings"] if row["id"] == "W3-unresolved")["source_ids"] = [POWERED]


def mismapped_flow_parent(data):
    data["flow5"]["selection"]["cruise"]["selected"]["case_id"] = "warm-expected.cruise.pack_forward.level"


def missing_endurance(data):
    del records(data)["warm-expected.cruise.pack_forward.level"]["checks"]["W11"]


def missing_climb(data):
    del records(data)["design-expected.launch.established.steady"]["checks"]["climb"]


def missing_power_operating_point(data):
    del records(data)["warm-expected.launch.established.level"]["state"]["installed_propulsion"]["power"]


def contradictory_powered_thrust(data):
    records(data)["warm-expected.launch.established.level"]["state"]["thrust_n"] = 0


def changed_source_provenance(data):
    data["mission"]["source_hashes"]["intent"] = "0" * 64


def changed_disc_axis(data):
    data["geometry"]["installation"]["propeller_disc"]["axis_xyz"] = [0, 0, 1]


def substituted_w5_governor(data):
    report(data)["requirements"]["W5"]["governing_direct_setting"][0] = "warm-expected.launch.initial.off.roll.plus.low"
    next(row for row in data["warnings"] if row["id"] == "W5-unresolved")["source_ids"] = [
        "warm-expected.launch.initial.off.roll.plus.low"
    ]


def invented_day_guard_sample(data):
    report(data)["day_guards"]["warm"]["levels"]["expected"]["sample"] = {"alpha_deg": 12.0}


def flipped_throttle_pitch_delta(data):
    report(data)["launch_throttle_pitch_change_deg"]["warm-expected.launch.established.full"] *= -1


@pytest.mark.parametrize(("mutate", "reason"), [
    (wrong_cg_on_both_surfaces, "cg_xyz_m"),
    (wrong_power_support, "published support differs"),
    (missing_aero, "compact AVL loads"),
    (altered_off_thrust, "installed thrust vector"),
    (wrong_static_threshold, "workbook/intent threshold"),
    (false_nominal_pass, "W3 summary classification"),
    (substituted_w2_governor, "W2 reported governor"),
    (stale_w12_root, "independently reconstructed roots"),
    (missing_w12_edge, "missing W12 sensitivity"),
    (sign_reversal, "imposed helix"),
    (unsupported_roll_parent_credit, "rolled probe/reserve mismatch|parent support leaked"),
    (unsupported_cg_recommendation, "unsupported CG recommendation"),
    (false_w9_closure, "W9 closed without CAD"),
    (mismapped_warning, "W3 warning lost its source"),
    (mismapped_flow_parent, "Flow5 wrong selected parent"),
    (missing_endurance, "missing required W11 check"),
    (missing_climb, "missing required climb check"),
    (missing_power_operating_point, "supported powered point lost its operating point"),
    (contradictory_powered_thrust, "reported thrust versus installed context"),
    (changed_source_provenance, "original source hashes"),
    (changed_disc_axis, "W9 installed thrust_axis"),
    (substituted_w5_governor, "W5 global reported governor"),
    (invented_day_guard_sample, "unsupported day guard sample"),
    (flipped_throttle_pitch_delta, "throttle pitch comparison"),
])
def test_rejects_disposable_b19_decision_faults(public_capture, mutate, reason):
    request, response, expectation = public_capture
    modified = deepcopy(response)
    mutate(modified)
    with pytest.raises(ValueError, match=reason):
        audit(request, modified, expectation)
