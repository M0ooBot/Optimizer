from copy import deepcopy

from tools.fw_m7_compare import (
    M5_ARMS, M5_RELEASE, compare_metrics, governors, load_m5, logical_key, reconcile,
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
