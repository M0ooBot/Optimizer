"""Controls for the saved parent-to-variant point comparison."""

import asyncio
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil

import pytest

from planeopt.fw_results import EvidenceError, inspect_saved
from tools.fw_m6_review_read import _configured_paths, _typed_args


_REPO = Path(__file__).resolve().parents[1]
_TERN = _REPO / "docs/studies/fw-integration/m6/review/inputs/tern"


def _compare(design, run_id, case_id="cruise", *, parent="t24", parent_case=None):
    return inspect_saved(design, run_id, "get_operating_point", case_id=case_id,
                         other_run_id=parent, other_case_id=parent_case)["comparison"]


def _quantities(comparison):
    return {row["quantity"]: row for row in comparison["deltas"]}


def _blocked(result, reason):
    assert result["status"] == "unavailable"
    assert result["deltas"] == [] and result["coverage"]["paired_quantities"] == 0
    assert reason in {gap["reason"] for gap in result["gaps"]}


def test_frozen_tern_compares_exact_edit_and_modeled_tradeoffs():
    result = _compare(_TERN, "t25", "slow")
    assert result["status"] == "matched"
    assert (result["baseline_run_id"], result["variant_run_id"]) == ("t24", "t25")
    assert (result["baseline_case_id"], result["variant_case_id"]) == ("slow", "slow")
    geometry = result["geometry"]
    assert geometry["status"] == "verified"
    assert [geometry[key]["id"] for key in ("baseline", "variant")] == ["T-1", "T-2"]
    assert geometry["baseline"]["sha256"] != geometry["variant"]["sha256"]
    assert geometry["changes"] == [dict(field="fins.height_mm", before=100, after=130, units="mm")]
    quantities = _quantities(result)
    assert quantities["cn_beta_lower_per_rad"]["delta"] == pytest.approx(.010308194937)
    assert quantities["drag_fin_n"]["baseline"] == pytest.approx(.011664)
    assert "baseline" in quantities["drag_fin_n"]["derivation"]
    assert quantities["mass_kg"]["delta"] == pytest.approx(.0036)
    assert quantities["reserve_deg"]["delta"] == pytest.approx(-.0772212544)


def test_alternative_includes_both_edits_and_unavailable_point_retains_coverage():
    alternative = _compare(_TERN, "t26")
    assert alternative["status"] == "matched"
    assert {row["field"]: row["after"] for row in alternative["geometry"]["changes"]} == {
        "fins.height_mm": 140, "fins.chord_mm": 95,
    }
    assert _quantities(alternative)["drag_fin_n"]["delta"] > _quantities(_compare(_TERN, "t25"))["drag_fin_n"]["delta"]

    incomplete = _compare(_TERN, "t27")
    assert incomplete["status"] == "matched"
    assert incomplete["coverage"]["variant"] == dict(
        run_complete=False, case_support="available", available_cases=1, total_cases=2,
    )
    slow = _compare(_TERN, "t27", "slow")
    _blocked(slow, "unsupported_operating_point")
    assert slow["geometry"]["status"] == "verified"
    assert slow["coverage"]["variant"]["case_support"] == "unavailable"
    assert "outside the scope" in slow["gaps"][0]["detail"]


@pytest.fixture
def tern(tmp_path):
    return shutil.copytree(_TERN, tmp_path / "tern")


def _rewrite(design, run_id, edit):
    path = design / "runs" / run_id / "result.json"
    record = json.loads(path.read_bytes())
    edit(record)
    path.write_bytes(json.dumps(record).encode())


def test_read_rejects_other_run_and_verifies_exact_parent_bytes(tern):
    _blocked(_compare(tern, "t25", parent="t26"), "requested_run_is_not_the_saved_parent")
    _blocked(_compare(tern, "t25", parent_case="unknown"), "unsupported_operating_point")

    p = tern / "runs/t24/result.json"
    p.write_bytes(p.read_bytes() + b"\n")
    _blocked(_compare(tern, "t25"), "parent_result_unverified")
    _rewrite(tern, "t25", lambda record: record.pop("input_hashes"))
    _blocked(_compare(tern, "t25"), "missing_parent_result_binding")


@pytest.mark.parametrize("edit,reason", [
    (lambda r: r.update(engine="different-model"), "incompatible_model"),
    (lambda r: r["diagnostics"].update(stability="different derivative model"), "incompatible_model"),
    (lambda r: r["cases"][0]["condition"].update(speed_ms=11.), "condition_mismatch"),
    (lambda r: r["cases"][0]["condition"].update(density_kg_m3=None), "required_condition_missing"),
    (lambda r: r["cases"][0]["condition"].update(cg_x_m=.2), "installed_condition_binding_mismatch"),
    (lambda r: r["cases"][0]["point"].update(lift_n=7.5), "installed_lift_binding_mismatch"),
    (lambda r: r["cases"][0].update(operating_supported=False), "unsupported_operating_point"),
    (lambda r: r["geometry"]["fins"].update(height_m=.14), "geometry_edit_binding_mismatch"),
    (lambda r: r["geometry"]["parameter_inputs"][0].update(parent_value=101), "geometry_edit_binding_mismatch"),
])
def test_verified_parent_does_not_waive_model_geometry_or_operating_support(tern, edit, reason):
    _rewrite(tern, "t25", edit)
    _blocked(_compare(tern, "t25"), reason)


def test_generic_bound_variant_needs_explicit_matching_point_units_and_conditions(tmp_path):
    design = tmp_path / "generic"
    conditions = dict(
        surface_inclusion=["wing"], reference_frame="wind axes", normalization="absolute lift in N",
        reference_dimensions=dict(area_m2=.4, chord_m=.5, span_m=.8), axes_reference=[0., 0., 0.],
        speed_ms=10., atmosphere=dict(pressure_pa=101325., temperature_k=288., density_kg_m3=1.2),
        sideslip_deg=0., power="off", controls_deg=dict(elevon=0.),
        trim_basis="fixed incidence", initialization="cold", alpha_deg=4.,
    )
    base = dict(
        schema="fw-saved-results-v1", kind="evaluation", design_folder="generic", run_id="base", revision="R1",
        engine="verified-model", model_sha256="a" * 64,
        geometry=dict(axes="x aft, y starboard, z up", wing=dict(tip_twist_deg=3.),
                      edit_parameters=[dict(id="wing.tip", value=3., units="deg",
                                            geometry_path=["wing", "tip_twist_deg"])]),
        cases=[dict(case_id="cruise", comparison_conditions=conditions, support="available",
                    condition=dict(speed_m_s=10., beta_deg=0.),
                    point=dict(lift_n=4., moment=2.), point_units=dict(lift_n="N", moment="N m"))],
    )
    variant = deepcopy(base)
    variant.update(run_id="variant", revision="R2", parent_run_id="base")
    variant["geometry"]["edit_parameters"][0]["value"] = 4.
    variant["geometry"]["wing"]["tip_twist_deg"] = 4.
    variant["geometry"]["parameter_inputs"] = [dict(id="wing.tip", parent_value=3., value=4., units="deg")]
    variant["cases"][0]["point"].update(lift_n=5.5, moment=1.)
    variant["cases"][0]["point_units"]["moment"] = "lbf ft"
    baseline_bytes = json.dumps(base).encode()
    variant["input_hashes"] = dict(parent_result_sha256=sha256(baseline_bytes).hexdigest())
    for name, data in (("base", baseline_bytes), ("variant", json.dumps(variant).encode())):
        path = design / "runs" / name / "result.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(data)

    result = _compare(design, "variant", parent="base")
    assert result["status"] == "matched"
    assert _quantities(result) == {
        "lift_n": dict(quantity="lift_n", baseline=4., variant=5.5, delta=1.5, units="N"),
    }
    assert result["gaps"] == [dict(reason="missing_or_incompatible_paired_quantity", quantity="moment")]
    assert result["conditions"]["variant"]["speed_ms"] == 10.
    _rewrite(design, "variant", lambda r: r["cases"][0]["condition"].update(speed_m_s=99.))
    _blocked(_compare(design, "variant", parent="base"), "operating_condition_binding_mismatch")
    _rewrite(design, "variant", lambda r: r["cases"][0]["condition"].update(speed_m_s=10.))
    _rewrite(design, "variant", lambda r: r["cases"][0]["comparison_conditions"].update(controls_deg={}))
    _blocked(_compare(design, "variant", parent="base"), "required_condition_missing")
    _rewrite(design, "variant", lambda r: r["geometry"]["wing"].update(span_m=1.))
    _blocked(_compare(design, "variant", parent="base"), "undeclared_geometry_change")


def test_point_read_remains_backward_compatible_and_guarded_cli_authorizes_both_runs(tmp_path):
    result = inspect_saved(_TERN, "t25", "get_operating_point", case_id="cruise")
    assert result["case"]["case_id"] == "cruise" and "comparison" not in result
    with pytest.raises(EvidenceError, match="parent run"):
        inspect_saved(_TERN, "t25", "get_operating_point", case_id="cruise", other_case_id="slow")
    options = _typed_args("get_operating_point", ["case_id=cruise", "other_run_id=t24"])
    config = dict(FW_REVIEW_ROOT=str(_TERN.parent), FW_REVIEW_TRACE=str(tmp_path / "trace.jsonl"),
                  FW_REVIEW_RUNS=json.dumps({"tern": ["t25"]}))
    with pytest.raises(ValueError, match="allowlist"):
        _configured_paths(config, "tern", "t25", options)
    config["FW_REVIEW_RUNS"] = json.dumps({"tern": ["t24", "t25"]})
    assert _configured_paths(config, "tern", "t25", options)[1] == _TERN.resolve()


def test_mcp_operating_point_exposes_verified_parent_comparison(monkeypatch):
    pytest.importorskip("mcp")
    from planeopt import mvp_server

    monkeypatch.setattr(mvp_server, "remove_abandoned_snapshots", lambda: None)
    service = mvp_server.server(_TERN.parent, _REPO / "data/catalog")
    _, result = asyncio.run(service.call_tool("get_operating_point", {
        "design_folder": "tern", "run_id": "t25", "case_id": "cruise", "other_run_id": "t24",
    }))
    assert result["comparison"]["status"] == "matched"
    assert _quantities(result["comparison"])["drag_fin_n"]["delta"] == pytest.approx(.0062208)


def test_unsupported_sources_do_not_produce_derived_quantities(tern):
    _rewrite(tern, "t25", lambda r: r["cases"][0].update(point_support={
        "cn_beta_per_rad": "unsupported",
    }))
    comparison = _compare(tern, "t25")
    assert comparison["status"] == "matched"
    assert {"cn_beta_per_rad", "cn_beta_lower_per_rad"}.isdisjoint(_quantities(comparison))


def test_tern_rejects_consistent_mass_labels_without_matching_fin_mass(tern):
    def alter(record):
        record["geometry"]["installed"]["mass_kg"] = .85
        for case in record["cases"]:
            case["condition"]["mass_kg"] = .85

    _rewrite(tern, "t25", alter)
    _blocked(_compare(tern, "t25"), "geometry_edit_binding_mismatch")


def test_explicit_units_and_point_gaps_withhold_only_affected_quantities(tern):
    def alter(record):
        record["cases"][0]["point_units"] = {"drag_fin_n": "lbf"}
        record["gaps"].append(dict(case_id="cruise", quantity="lift_n", status="unavailable"))
        record["gaps"].append(dict(case_id="cruise", quantity="cn_beta_per_rad", status="unavailable"))

    _rewrite(tern, "t25", alter)
    result = _compare(tern, "t25")
    assert result["status"] == "matched"
    assert {"drag_fin_n", "lift_n", "cn_beta_per_rad", "cn_beta_lower_per_rad"}.isdisjoint(_quantities(result))

    _rewrite(tern, "t25", lambda r: r["gaps"].append(dict(case_id="cruise", quantity="operating point",
                                                     status="unavailable", reason="Selective case omitted.")))
    blocked = _compare(tern, "t25")
    _blocked(blocked, "unsupported_operating_point")
    assert blocked["gaps"][0]["detail"] == "Selective case omitted."
    assert blocked["coverage"]["variant"]["available_cases"] == 1


def test_duplicate_parent_case_withholds_comparison_and_keeps_variant_point(tern):
    _rewrite(tern, "t24", lambda result: result["cases"].append(result["cases"][0]))
    digest = sha256((tern / "runs/t24/result.json").read_bytes()).hexdigest()
    _rewrite(tern, "t25", lambda result: result["input_hashes"].update(parent_result_sha256=digest))
    saved = inspect_saved(tern, "t25", "get_operating_point", case_id="cruise", other_run_id="t24")
    assert saved["case"]["case_id"] == "cruise"
    _blocked(saved["comparison"], "parent_case_unverified")
