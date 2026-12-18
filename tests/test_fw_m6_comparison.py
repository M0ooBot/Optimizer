"""Fail-closed controls for comparing saved physical lift distributions."""

from copy import deepcopy

import pytest

from planeopt.fw_archive_comparison import compare_distributions


@pytest.fixture
def paired_wing_and_fins():
    conditions = dict(
        geometry_hash="same-saved-geometry", surface_inclusion=["wing", "fin-left", "fin-right"],
        reference_frame="wind axes", normalization="absolute lift in N",
        reference_dimensions=dict(area_m2=.4, chord_m=.5, span_m=.8),
        axes_reference=[.2, 0., 0.], speed_ms=10.,
        atmosphere=dict(pressure_pa=101325., temperature_k=288., density_kg_m3=1.2),
        sideslip_deg=0., power="off", controls_deg=dict(left=0., right=0.),
        trim_basis="prescribed incidence", initialization="direct prescribed operating point",
        alpha_deg=4., lift_n=5., projected_semispan_m=.4,
    )
    rows = [
        dict(surface="wing", lift_n=2., support="available", y_left_m=-.4, y_right_m=0.),
        dict(surface="wing", lift_n=2., support="available", y_left_m=0., y_right_m=.4),
        dict(surface="fin-left", lift_n=1., support="available"),
        dict(surface="fin-right", lift_n=0., support="available"),
    ]
    arms = []
    for case_id in ("baseline", "replay"):
        arms.extend((
            dict(case_id=case_id, comparison_conditions=deepcopy(conditions), status="ok",
                 aircraft_cl=.2, lift_n=5.),
            dict(case_id=case_id, evidence_id=f"{case_id}:lift", quantity="wind_axis_lift", quantity_units="N",
                 units=dict(lift_n="N", y_left_m="m", y_right_m="m"), support="available", rows=deepcopy(rows)),
        ))
    return arms


def _blocked(result, reason, **details):
    assert not result["overlay_allowed"]
    assert result["center_share_delta_pp"] is None
    assert any(g["reason"] == reason and all(g.get(key) == value for key, value in details.items())
               for g in result["gaps"])
    for side in ("a", "b"):
        assert result.get(side, {}).get("center_share_pct") is None
        assert result.get(side, {}).get("center_lift_n") is None


def test_physical_force_closes_with_explicit_fin_loads_kept_separate(paired_wing_and_fins):
    result = compare_distributions(*paired_wing_and_fins)
    assert result["overlay_allowed"] and result["gaps"] == []
    assert result["a"]["fin_loads_n"] == {"fin-left": 1., "fin-right": 0.}
    assert result["a"]["native_wing_total_n"] == 4.
    assert result["a"]["binned_wing_total_n"] == pytest.approx(4.)
    assert result["a"]["solver_total_n"] == 5.
    assert result["a"]["closure_residual_n"] == pytest.approx(0.)
    assert result["a"]["center_share_pct"] == pytest.approx(37.5)
    assert result["center_share_delta_pp"] == pytest.approx(0.)


@pytest.mark.parametrize("field,value", [
    ("geometry_hash", ""),
    ("reference_dimensions", None),
    ("reference_dimensions", {}),
    ("reference_dimensions", []),
    ("reference_dimensions", {"area_m2": 1., "chord_m": 1.}),
    ("reference_dimensions", {"area_m2": 1., "chord_m": 1., "span_m": 0.}),
    ("axes_reference", []),
    ("axes_reference", [0., 0., "unknown"]),
    ("reference_frame", "body axes"),
    ("normalization", "local cl"),
    ("atmosphere", []),
    ("atmosphere", {}),
    ("atmosphere", {"pressure_pa": 101325., "density_kg_m3": 1.2}),
    ("controls_deg", []),
    ("controls_deg", {}),
    ("controls_deg", {"elevon": None}),
    ("power", {}),
    ("power", "powered"),
    ("power", {"mode": "off", "thrust_body_n": [1., 0., 0.]}),
    ("power", {"mode": "powered", "thrust_body_n": [0., 0.]}),
    ("trim_basis", ""),
    ("initialization", []),
    ("initialization", "unknown"),
    ("sideslip_deg", False),
    ("alpha_deg", float("nan")),
    ("speed_ms", 0.),
    ("surface_inclusion", []),
    ("surface_inclusion", ["wing", "wing"]),
    ("projected_semispan_m", 0.),
])
def test_matching_malformed_or_missing_conditions_do_not_establish_compatibility(
        paired_wing_and_fins, field, value):
    case_a, _, case_b, _ = paired_wing_and_fins
    for case in (case_a, case_b):
        case["comparison_conditions"][field] = value
    _blocked(compare_distributions(*paired_wing_and_fins), "missing_condition", field=field)


@pytest.mark.parametrize("conditions", [None, {}, []])
def test_missing_condition_record_is_reported(paired_wing_and_fins, conditions):
    paired_wing_and_fins[0]["comparison_conditions"] = conditions
    _blocked(compare_distributions(*paired_wing_and_fins), "missing_condition", field="geometry_hash")


@pytest.mark.parametrize("target,field,value,reason", [
    (0, "operating_supported", False, "unsupported_operating_point"),
    (0, "support", "partial", "unsupported_operating_point"),
    (1, "case_id", "another-case", "mismatched_series_case"),
    (1, "support", None, "unsupported_series"),
    (1, "support", "unsupported", "unsupported_series"),
    (1, "case_support", "unsupported", "unsupported_series"),
    (1, "support_status", "unsupported", "unsupported_series"),
    (1, "operating_supported", False, "unsupported_series"),
    (1, "quantity", "local_cl", "incompatible_force_quantity"),
    (1, "quantity_units", "lbf", "incompatible_force_quantity"),
    (1, "units", dict(lift_n="N", y_left_m="mm", y_right_m="mm"), "incompatible_force_quantity"),
    (1, "closure_tolerance_n", float("inf"), "invalid_force_closure_tolerance"),
])
def test_identical_numeric_loads_do_not_override_series_or_case_support(
        paired_wing_and_fins, target, field, value, reason):
    paired_wing_and_fins[target][field] = value
    _blocked(compare_distributions(*paired_wing_and_fins), reason)


def test_unsupported_zero_force_fin_is_a_gap_even_with_full_wing_coverage(paired_wing_and_fins):
    paired_wing_and_fins[1]["rows"][-1]["operating_supported"] = False
    result = compare_distributions(*paired_wing_and_fins)
    _blocked(result, "unsupported_strip_rows", count=1)
    _blocked(result, "missing_strip_surfaces", surfaces=["fin-right"])
    assert result["a"]["coverage_complete"]
    assert result["a"]["closure_residual_n"] == pytest.approx(0.)


def test_missing_or_unexpected_rows_fail_even_with_force_closure(paired_wing_and_fins):
    rows = paired_wing_and_fins[1]["rows"]
    rows.pop()
    _blocked(compare_distributions(*paired_wing_and_fins), "missing_strip_surfaces", surfaces=["fin-right"])
    rows.extend([dict(surface="fin-right", lift_n=0., support="available"),
                 dict(surface="unknown", lift_n=0., support="available")])
    result = compare_distributions(*paired_wing_and_fins)
    _blocked(result, "unsupported_strip_rows", count=1)
    assert result["a"]["closure_residual_n"] == pytest.approx(0.)


def test_closure_failure_suppresses_centers_on_both_sides(paired_wing_and_fins):
    paired_wing_and_fins[1]["rows"][0]["lift_n"] += .001
    result = compare_distributions(*paired_wing_and_fins)
    _blocked(result, "force_closure_failure")
    assert result["a"]["closure_residual_n"] == pytest.approx(.001)
    assert result["b"]["closure_residual_n"] == pytest.approx(0.)


def test_matched_lift_uses_independent_solver_total_and_requires_both_angles(paired_wing_and_fins):
    case_a, series_a, case_b, _ = paired_wing_and_fins
    case_b["comparison_conditions"]["alpha_deg"] = 5.
    assert compare_distributions(*paired_wing_and_fins, basis="matched_lift")["overlay_allowed"]
    _blocked(compare_distributions(*paired_wing_and_fins), "mismatched_condition", field="alpha_deg")

    case_a["lift_n"] += .1
    series_a["rows"][0]["lift_n"] += .1
    _blocked(compare_distributions(*paired_wing_and_fins, basis="matched_lift"),
             "lift_basis_disagrees_with_solver_total")
    del case_b["comparison_conditions"]["alpha_deg"]
    _blocked(compare_distributions(*paired_wing_and_fins, basis="matched_lift"),
             "missing_condition", field="alpha_deg")

def test_powered_state_requires_same_bound_thrust(paired_wing_and_fins):
    case_a, _, case_b, _ = paired_wing_and_fins
    for case in (case_a, case_b):
        case["comparison_conditions"]["power"] = dict(mode="powered", thrust_body_n=[2., 0., 0.])
    assert compare_distributions(*paired_wing_and_fins)["overlay_allowed"]
    case_b["comparison_conditions"]["power"]["thrust_body_n"][1] = .1
    _blocked(compare_distributions(*paired_wing_and_fins), "mismatched_condition", field="power")
