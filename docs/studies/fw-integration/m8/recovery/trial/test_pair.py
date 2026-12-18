"""Checks against the pinned comparison and disposable faults in those public records."""

from copy import deepcopy
import json
from pathlib import Path
import runpy

import pytest


PAIR = runpy.run_path(str(Path(__file__).with_name("pair.py")))
LEVEL_HIGH = "warm-expected.launch.initial.level.roll.plus.high"
LEVEL_OTHER = "warm-expected.launch.initial.level.roll.minus.high"
DESIGN_HIGH = "design-high.launch.initial.level"
WARM_HIGH = "warm-high.launch.initial.level"
CRUISE = "warm-expected.cruise.pack_forward.level"
GRID = "warm-expected.grid.grid-0.off"
GOVERNOR = "warm-expected.launch.initial.off"
ROLL_GROUP = "8 m/s, +1, high"


@pytest.fixture(scope="module")
def public():
    replay = runpy.run_path(str(PAIR["M8"] / "edit/replay.py"))
    captures, _ = replay["load"]()
    return tuple(item[2] for item in captures), json.loads(replay["git_blob"](replay["REGIONAL"]))


@pytest.fixture(scope="module")
def view(public):
    return PAIR["compare_saved"](*public[0])


def reported(comparison, key):
    return next(row for row in comparison["shape"]["pairs"] if row["first_id"] == key)


def test_pinned_public_comparison():
    result = PAIR["historical_replay"]()
    assert result["matched_conditions"] == 138
    assert list(result["condition_mismatches"][GRID]) == ["condition.battery_xyz_m", "condition.battery_x_m"]
    assert len(result["condition_mismatches"]) == 17
    assert not result["parent_only"] and not result["edit_only"]
    assert len(result["signed_limiters"][0]) == len(result["signed_limiters"][1]) == 12
    assert [row["absolute_command_deg"] for row in result["trim_limiters"]] == [18.28510, 18.84085]
    assert [row["case_ids"] for row in result["trim_limiters"]] == [[GOVERNOR], [GOVERNOR]]
    assert result["pairs"][CRUISE]["metrics"]["electrical_power_w"]["delta"] == pytest.approx(0.32958387)
    assert result["reported_outer_share_delta_percentage_points"][CRUISE] == pytest.approx(-0.52397466)
    assert result["case_support_counts"] == [{"direct": 136, "excluded": 18, "unresolved": 5}] * 2


def test_saved_failures_survive_when_historical_differences_are_withheld(public, view):
    runs, comparison = public
    flagged = PAIR["verify_m7_comparison"](comparison, view, runs)
    assert [(row["case_id"], row["historical_difference"]) for row in flagged["historical_differences_to_withhold"]] == [
        (DESIGN_HIGH, pytest.approx(-14.77053)),
        (LEVEL_OTHER, pytest.approx(6.827628410937319)),
        (LEVEL_HIGH, pytest.approx(6.827628410937319)),
        (WARM_HIGH, pytest.approx(0.0)),
    ]
    roll = view["pairs"][LEVEL_HIGH]
    assert roll["roll"]["basis"] == ["native_no_bracket", "empty_interval"]
    assert [status["assessment"] for status in roll["support"]] == ["fail", "fail"]
    assert roll["metrics"]["travel_margin_deg"]["delta"] is None
    trim = view["pairs"][DESIGN_HIGH]
    assert trim["checks"][0]["W3"] == {"assessment": "fail", "conditional": True, "evidence_resolved": True}
    assert trim["checks"][1]["W3"]["assessment"] == "unresolved"
    assert trim["metrics"]["elevator_deg"]["delta"] is None


@pytest.mark.parametrize(("fault", "error"), [
    ("omit_pair", "shown paired IDs"),
    ("swap_sign", "shown condition pairing"),
    ("admit_moving_grid", "shown condition pairing"),
    ("erase_conditional", "shown decisions"),
    ("omit_required_roll", "omitted required_roll_deg"),
    ("swap_power_endpoints", "shown electrical_power_w endpoints"),
    ("promote_non_governor", "supported_authority_governor"),
    ("swap_run", "first shown identity"),
])
def test_historical_readout_faults(public, view, fault, error):
    runs, source = public
    comparison = deepcopy(source)
    shape = comparison["shape"]
    if fault == "omit_pair":
        shape["pairs"].pop()
    elif fault == "swap_sign":
        reported(comparison, LEVEL_HIGH)["second_id"] = LEVEL_OTHER
    elif fault == "admit_moving_grid":
        reported(comparison, GRID)["matched_operating_inputs"] = True
    elif fault == "erase_conditional":
        reported(comparison, DESIGN_HIGH)["checks"][0].pop("W3")
    elif fault == "omit_required_roll":
        reported(comparison, LEVEL_HIGH)["metrics"].pop("required_roll_deg")
    elif fault == "swap_power_endpoints":
        power = reported(comparison, CRUISE)["metrics"]["electrical_power_w"]
        power["first"], power["second"] = power["second"], power["first"]
    elif fault == "promote_non_governor":
        selected = shape["signed_roll_governors"][0][ROLL_GROUP]["supported_authority_governor"]
        alternative = "warm-expected.launch.initial.off.roll.plus.high"
        selected.update(case_id=alternative,
                        margin_deg=runs[0]["mission_result"]["records"][alternative]["state"]["travel_margin_deg"])
    else:
        shape["first"]["label"] = runs[1]["run_id"]
    with pytest.raises(ValueError, match=error):
        PAIR["verify_m7_comparison"](comparison, view, runs)


def test_pair_does_not_infer_match_when_command_or_roster_changes(public):
    parent, edit = deepcopy(public[0])
    rows = edit["mission_result"]["records"]
    rows[LEVEL_HIGH]["condition"]["signed_helix_target"] *= -1
    case = next(row for row in edit["cases"] if row["case_id"] == LEVEL_HIGH)
    case["condition"] = rows[LEVEL_HIGH]["condition"]
    with pytest.raises(ValueError, match="inventories disagree"):
        removed = rows.pop(CRUISE)
        PAIR["compare_saved"](parent, edit)
    assert removed["id"] == CRUISE
    edit["cases"] = [row for row in edit["cases"] if row["case_id"] != CRUISE]
    result = PAIR["compare_saved"](parent, edit)
    assert result["parent_only"] == [CRUISE]
    assert result["condition_mismatches"][LEVEL_HIGH] == ["condition.signed_helix_target"]
    assert result["pairs"][LEVEL_HIGH]["metrics"] == {}


def test_recheck_cannot_substitute_for_an_edit(public):
    parent, edit = deepcopy(public[0])
    edit["parent_run_id"] = parent["run_id"]
    with pytest.raises(ValueError, match="without a parent run"):
        PAIR["compare_saved"](parent, edit)


@pytest.mark.parametrize(("fault", "error"), [
    ("same_wrong_engine", "bound trial engine"),
    ("same_wrong_configuration", "bound trial engine"),
    ("same_enabled_shortcut", "uses reductions"),
    ("stale_direct_binding", "wrong direct method binding"),
    ("wrong_sections", "edit sections digest differs"),
    ("swapped_arms", "parent sections digest differs"),
    ("different_design", "expected FW1 design"),
    ("shared_missing_role", "B06 roster union differs"),
    ("shared_empty_roster", "B06 roster union differs"),
    ("derived_mismatch", "derived state disagrees with mission"),
])
def test_saved_pair_rejects_invalid_shared_scope(public, fault, error):
    parent, edit = deepcopy(public[0])
    if fault == "same_wrong_engine":
        for arm in (parent, edit):
            arm["engine"] = arm["bindings"]["engine"] = "other-engine"
    elif fault == "same_wrong_configuration":
        for arm in (parent, edit):
            arm["configuration"]["id"] = arm["bindings"]["configuration"]["id"] = "stock-roll-v2"
    elif fault == "same_enabled_shortcut":
        for arm in (parent, edit):
            arm["bindings"]["experiment"] = {"reductions": ["roll"]}
    elif fault == "stale_direct_binding":
        edit["bindings"]["experiment"] = deepcopy(PAIR["V2_BINDING"])
    elif fault == "wrong_sections":
        edit["input_hashes"]["sections.json"] = edit["bindings"]["input_hashes"]["sections.json"] = "1" * 64
    elif fault == "swapped_arms":
        parent, edit = edit, parent
    elif fault == "different_design":
        edit["design_folder"] = "another-design"
    elif fault in {"shared_missing_role", "shared_empty_roster"}:
        missing = {CRUISE} if fault == "shared_missing_role" else parent["mission_result"]["records"].keys()
        missing = set(missing)
        for arm in (parent, edit):
            for key in missing:
                arm["mission_result"]["records"].pop(key)
            arm["cases"] = [row for row in arm["cases"] if row["case_id"] not in missing]
    else:
        row = edit["mission_result"]["records"][CRUISE]
        row["condition"]["mass_kg"] += 1
        next(case for case in edit["cases"] if case["case_id"] == CRUISE)["condition"] = row["condition"]
    with pytest.raises(ValueError, match=error):
        PAIR["compare_saved"](parent, edit)


def test_changed_speed_source_is_visible_without_equating_conditions(public):
    parent, edit = deepcopy(public[0])
    condition = edit["mission_result"]["records"][CRUISE]["condition"]
    before = condition["speed_source"]
    condition["speed_source"] = "other-source"
    next(row for row in edit["cases"] if row["case_id"] == CRUISE)["condition"] = condition
    result = PAIR["compare_saved"](parent, edit)
    assert result["pairs"][CRUISE]["condition_values"]["condition.speed_source"] == [before, "other-source"]
    assert result["pairs"][CRUISE]["metrics"] == {}


@pytest.mark.parametrize("fault", ["unresolved_assessment", "failed_attempt", "missing_endpoint", "stale_parent", "out_of_range_proof"])
def test_roll_authority_and_deltas_require_the_same_evidence(public, fault):
    parent, edit = deepcopy(public[0])
    key = "warm-expected.launch.initial.off.roll.plus.low"
    for arm in (parent, edit):
        state = arm["mission_result"]["records"][key]["state"]
        if fault == "unresolved_assessment":
            state["assessment"] = "unresolved"
        elif fault == "failed_attempt":
            state["attempts"][0]["status"] = "unresolved"
        elif fault == "stale_parent":
            state["parent_state_sha256"] = "1" * 64
        elif fault == "out_of_range_proof":
            state.pop("endpoint_residuals")
            state.update(required_roll_deg=100, roll_residual=99, assessment="pass")
        else:
            state.pop("endpoint_residuals")
    result = PAIR["compare_saved"](parent, edit)
    metric = result["pairs"][key]["metrics"]["travel_margin_deg"]
    assert metric["delta"] is None
    assert metric["blocked"] == "unsupported_roll_authority"
    for groups in result["signed_limiters"]:
        assert any(key in group["unresolved_authority"] for group in groups)


def test_direct_marginal_requirement_keeps_supported_trim(public):
    parent, edit = deepcopy(public[0])
    next(case for case in edit["cases"] if case["case_id"] == CRUISE)["support"] = "marginal"
    result = PAIR["compare_saved"](parent, edit)
    assert result["pairs"][CRUISE]["metrics"]["elevator_deg"]["delta"] == pytest.approx(0.6472)