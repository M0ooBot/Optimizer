"""Regression checks for the study's strip and geometry adapters."""

import numpy as np
import pytest

from common import control_geometry, force_metrics, mirror, panel_overlap, span_nodes, wind_vectors
from flow5_probe import prepare
from reduce_flow5 import wing_edges


def test_conservative_strips_and_symmetry():
    edges = [[-0.50, -0.10], [-0.10, 0], [0, 0.10], [0.50, 0.10]]
    lift = [2.0, 1.0, 1.0, 2.0]
    assert panel_overlap(edges, lift, -0.15, 0.15) == pytest.approx(2.5)
    assert panel_overlap(edges, lift, -0.5, 0.5) == pytest.approx(6.0)
    summary = force_metrics(edges, lift, 6.0)
    assert summary["center_150_share"] == pytest.approx(2.5/6)
    assert summary["mirror_error_n"] == pytest.approx(0.0)
    assert summary["closure_n"] == 0.0
    lift = [2.0, 1.0, -1.0, -2.0]
    assert force_metrics(edges, lift, 0.0)["center_150_share"] is None


def test_rectangular_control_pose():
    geometry = control_geometry()
    assert geometry.area == 0.25
    assert geometry.span == 1.0
    assert geometry.planform == 0.25
    assert geometry.span**2/geometry.area == 4
    nodes = span_nodes(geometry, 8)
    le, te, profiles = geometry.sample(nodes)
    assert len(profiles) == 9
    le, te = mirror(le), mirror(te)
    assert le[:, 1] == pytest.approx(np.linspace(-0.5, 0.5, 17))
    assert (te-le)[:, 0] == pytest.approx(np.full(17, 0.25))
    drag, lift = wind_vectors(4.0)
    assert np.dot(drag, lift) == pytest.approx(0.0)
    assert lift[0] < 0 < lift[2]


def test_flow5_one_variant_and_physical_strip_bounds(tmp_path):
    geometry = control_geometry()
    folder = tmp_path/"valid"
    prepare(geometry, folder, 28, 8, ["thin-inviscid"], False, 9.649, (0.,)*3, [0, 8, 2])
    edges, arc, x, z, chord, twist = wing_edges(folder/"plane.xml")
    assert edges.shape == (56, 2)
    assert edges[:, 0] == pytest.approx(np.linspace(-0.5, 0.5, 57)[:-1])
    assert edges[:, 1] == pytest.approx(np.linspace(-0.5, 0.5, 57)[1:])
    assert arc == pytest.approx(edges.mean(axis=1))
    assert x == pytest.approx(np.full(56, 0.0625))
    assert chord == pytest.approx(np.full(56, 0.25))
    assert z == pytest.approx(np.zeros(56))
    assert twist == pytest.approx(np.zeros(56))
    with pytest.raises(ValueError, match="one polar"):
        prepare(geometry, tmp_path/"bad", 28, 8, ["thin-inviscid", "thick-inviscid"],
                False, 9.649, (0.,)*3, [0, 8, 2])


def test_final_table_coverage_is_separate_from_solver_convergence():
    from review_metrics import section_coverage, with_model_assessment

    coverage, flags = section_coverage([21644, 35000, 550000], [0, -22, 33], [0.012, 0.7, 0.9])
    assert coverage["final_panels_outside_table"] == 2
    assert flags["final_re_below_table"].tolist() == [True, False, False]
    assert flags["final_alpha_above_table"].tolist() == [False, False, True]
    result = with_model_assessment(dict(status="ok", **coverage))
    assert result["solver_converged"] is True
    assert result["final_polar_screen_passes"] is False
    assert result["status"] == "diagnostic_only"


def test_low_confidence_crossing_excluded_from_w7():
    from review_metrics import w7_crossing_assessment

    valid = dict(final_table_coverage="within", final_confidence_screen="passes")
    low = dict(final_table_coverage="within", final_confidence_screen="below_floor")
    result = w7_crossing_assessment(valid, low)
    assert result["w7_eligible"] is False
    assert result["crossing_final_polar_screen"] == "fails_final_polar_screen"
    assert w7_crossing_assessment(valid, valid)["w7_eligible"] is False


def test_flow5_geometry_anchors_match_rectangle(tmp_path):
    from geometry_parity import compare_at_stations, flow5_xml_centres

    geometry = control_geometry()
    folder = tmp_path / "rectangle"
    prepare(geometry, folder, 28, 8, ["thin-inviscid"], False, 9.649, (0.,)*3, [4, 4, 1])
    y, coords, count = flow5_xml_centres(geometry, folder/"plane.xml")
    assert count == 2
    errors = compare_at_stations(geometry, y, *coords)
    assert errors[:, 3:] == pytest.approx(np.zeros((2, 4)))


def test_archived_vsm_perturbation_seed_is_flagged():
    from review_archives import audit_python_cases

    common = dict(solver="vsm", configuration="rib", geometry="b19-bare", half_panels=32,
                  speed_ms=9.6494354162, direction="up", reference=[0, 0, 0], status="ok",
                  gamma_converged=True)
    rows = [dict(common, id="neutral2", alpha_deg=2, deflection_deg=0),
            dict(common, id="neutral4", alpha_deg=4, deflection_deg=0),
            dict(common, id="plus4", alpha_deg=4, deflection_deg=1)]
    audit_python_cases(rows, {})
    assert rows[1]["initialization"] == "previous_gamma"
    assert rows[2]["initialization"] == "zero_gamma"
    assert "legacy seed" in rows[2]["control_sign_comparison"]


def test_true_scale_ananda_and_thesis_reference():
    from pathlib import Path
    from followup import measured_geometry, references

    study = Path(__file__).resolve().parents[3]/"docs/studies/fw3-issue-28"
    geometry = measured_geometry(study/"cfd/fx63137-ananda-coordinates.csv")
    assert geometry.mac == pytest.approx(0.0889)
    assert geometry.span == pytest.approx(0.3556)
    assert geometry.area == pytest.approx(0.03161284)
    assert geometry.qc[0, 0] == pytest.approx(0.022225)
    truth = references(study)
    assert truth[(100000, "up")]["cl"] == pytest.approx(0.710744)
    assert truth[(80000, "up")]["cd"] == pytest.approx(0.0855123711)


def test_flow5_dense_grid_coarse_geometry_control(tmp_path):
    from dataclasses import replace
    from geometry_parity import flow5_xml_centres

    original = control_geometry()
    y = np.linspace(0.0, 0.5, 51)
    le = np.c_[0.02*np.sin(2*np.pi*y/0.15), y, np.zeros_like(y)]
    le[y > 0.15, 0] = 0.0
    shape = replace(original, name="b19-test", le=le, te=le+[0.25,0,0],
                    profiles=np.repeat(original.profiles[:1], len(y), axis=0),
                    centre_y=0.15, control=(0.22, 0.4), hinge=(0.64, 0.64))
    dense_dir, coarse_dir = tmp_path/"dense", tmp_path/"coarse"
    prepare(shape, dense_dir, 28, 4, ["thin-inviscid"], False, 10, (0.,)*3, [4,4,1],
            full_centre_rows=True)
    prepare(shape, coarse_dir, 28, 4, ["thin-inviscid"], False, 10, (0.,)*3, [4,4,1],
            full_centre_rows=True, coarse_centre_on_dense_grid=True)
    dense_edges, *_ = wing_edges(dense_dir/"plane.xml")
    coarse_edges, *_ = wing_edges(coarse_dir/"plane.xml")
    assert coarse_edges == pytest.approx(dense_edges)
    _, dense, _ = flow5_xml_centres(shape, dense_dir/"plane.xml")
    _, coarse, _ = flow5_xml_centres(shape, coarse_dir/"plane.xml")
    assert np.max(np.abs(dense[0]-coarse[0])) > 0.005


def test_ananda_reports_only_comparable_total_drag(tmp_path):
    import csv
    from pathlib import Path

    from followup import references, score

    study = Path(__file__).resolve().parents[3]/"docs/studies/fw3-issue-28"
    scores = [
        dict(id="thin", configuration="thin-inviscid", reynolds="80000", cl="0.7", cd="0.04", cm="-0.15"),
        dict(id="thick", configuration="thick-xfoil", reynolds="80000", cl="0.7", cd="0.09", cm="-0.15",
             CD_prediction_kind="total"),
        dict(id="partial", configuration="thick-xfoil", reynolds="80000", cl="0.7", cd="0.09", cm="-0.15",
             CD_prediction_kind="partial_xfoil"),
    ]
    score(scores, references(study), tmp_path)
    with (tmp_path/"ananda-comparison.csv").open(newline="", encoding="utf-8") as file:
        results = {(row["id"], row["branch"]): row for row in csv.DictReader(file)}
    thin = results[("thin", "up")]
    assert thin["pred_minus_tunnel_cd"] == ""
    assert thin["drag_prediction_kind"] == "inviscid"
    assert float(thin["cd"]) == pytest.approx(0.04)
    assert float(thin["pred_minus_tunnel_cl"]) == pytest.approx(0.16494845)
    assert thin["tunnel_source"] == "thesis run 0433aj"
    assert float(results[("thick", "up")]["pred_minus_tunnel_cd"]) == pytest.approx(0.004487629)
    assert results[("partial", "up")]["pred_minus_tunnel_cd"] == ""


def test_tunnel_sweep_status_schema_uses_published_naca_datum():
    from pathlib import Path

    from run_tunnel import FX_ANGLES, NACA_ANGLES, models, point_metadata

    study = Path(__file__).resolve().parents[3]/"docs/studies/fw3-issue-28"
    geometry = list(models(study, "naca"))
    assert [row[0] for row in geometry] == ["TN2284-00", "TN2284-35", "TN2284-45"]
    assert [row[2] for row in geometry] == [1490000, 1820000, 1990000]
    assert geometry[0][3][0] == pytest.approx(0.11397214177934258)
    assert [len(row[1].le) for row in geometry] == [10, 10, 10]
    assert len(FX_ANGLES) == 13
    assert NACA_ANGLES == (-2., 0., 2., 4., 6.)
    key = point_metadata("Ananda-80000", "flow5", "thin-inviscid", "independent", 3, 2.)
    assert key["CD_prediction_kind"] == "inviscid"
    assert key["sweep_order"] == 4
    assert key["score_band"] == "primary_attached"


def test_naca_extended_reynolds_grid_covers_high_reynolds_strip():
    from review_metrics import section_coverage
    from run_tunnel import NACA_REYNOLDS_GRID

    coverage, _ = section_coverage([1_500_000], [3.], [.8], NACA_REYNOLDS_GRID)
    assert coverage["final_table_coverage"] == "within"


@pytest.mark.parametrize("problem,expected", [
    ("none", "total"),
    ("missing_profile", "partial_xfoil"),
    ("warning_at_point", "partial_xfoil"),
    ("warning_at_other_point", "total"),
    ("missing_strip_file", "partial_xfoil"),
])
def test_native_flow5_drag_requires_all_strips_and_clean_xfoil(tmp_path, problem, expected):
    from reduce_flow5 import native_probes

    folder = tmp_path/"control-c4"
    prepare(control_geometry(), folder, 4, 4, ["thick-xfoil"], True, 9.649,
            (0.,)*3, [4,4,1])
    native = folder/"script_test"
    case = native/"control"
    strips = case/"thick-xfoil"
    strips.mkdir(parents=True)
    message = "-----Starting plane analyses-----\n"
    message += "  α=4°, β=0°\n"
    if problem == "warning_at_point":
        message += "    ...Viscous interpolation failures:\n"
    if problem == "warning_at_other_point":
        message += "  α=6°, β=0°\nWarning: XFOIL Reynolds number out of range\n"
    (native/"script_test.log").write_text("-----Starting plane analyses-----\n", encoding="utf-8")
    (folder/"process.log").write_text(message, encoding="utf-8")
    totals = np.zeros(36)
    totals[[1, 4, 5, 9, 19, 20]] = [4, .6, .09, -.15, 1.2, .1]
    (case/"thick-xfoil.csv").write_text("Ctrl\n"+" ".join(map(str, totals))+"\n", encoding="utf-8")
    if problem != "missing_strip_file":
        strip_rows = np.zeros((8, 19))
        _, arc, *_ = wing_edges(folder/"plane.xml")
        strip_rows[:, 0] = arc
        strip_rows[:, 4] = .01
        if problem == "missing_profile":
            strip_rows[-1, 4] = 0.
        (strips/"alpha4.csv").write_text(
            "control\nthick-xfoil\nα\n4\ny(m)\n"
            + "\n".join(" ".join(map(str, r)) for r in strip_rows) + "\n", encoding="utf-8",
        )

    [row], _, _ = native_probes(folder)
    assert row["status"] == "ok"
    assert row["cl"] == .6 and row["cm"] == -.15
    assert row["CD_prediction_kind"] == expected
    if expected == "total":
        assert row["cd"] == .09
    else:
        assert row.get("cd") is None
        assert row["cd_native_unscored"] == .09
