"""Guard source block boundaries, branch coverage, and failure bookkeeping."""

import numpy as np
import pytest

from tools.aero29.sections.score import attached_branch, drag_score, match_drag, peak
from tools.aero29.sections.solvers import parse_xfoil_log, parse_xfoil_polar
from tools.aero29.sections.sources import load_sources


def test_frozen_observations_keep_independent_runs_and_reversals():
    blocks = load_sources()
    lift, drag = [list(b for b in blocks if b.kind == kind) for kind in ("lift", "drag")]
    assert [block.reynolds for block in lift] == [61400, 102100, 203700, 304900]
    assert [block.reynolds for block in drag] == [60900, 61600, 101100, 102500, 201900, 204700, 204200, 302600, 306500]
    assert [len(block.readings) for block in drag] == [10, 2, 11, 2, 11, 1, 1, 10, 2]
    for block in lift:
        assert len(block.readings) == 33
        for direction, indices in block.branches().items():
            alpha_step = np.diff(block.readings[indices, 0])
            assert np.all(alpha_step > 0.) if direction == "ascending" else np.all(alpha_step < 0.)


def test_attached_matching_stops_at_failed_point_and_lift_turn():
    alpha = np.arange(-3., 4.)
    polynomial = [{"cl": cl, "cd": cd} for cl, cd in zip(
        [-.3, -.2, -.1, .0, .4, .6, .55],
        [.015, .013, .011, .01, .012, .02, .035], strict=True)]
    polynomial[1] = {}
    branch = attached_branch(alpha, polynomial)
    assert branch.tolist() == [2, 3, 4, 5]
    assert match_drag(.2, alpha, polynomial, branch)["predicted_cd"] == pytest.approx(.011)
    assert match_drag(.601, alpha, polynomial, branch) == {}
    assert match_drag(-.2, alpha, polynomial, branch) == {}
    polynomial[3] = {}
    assert not len(attached_branch(alpha, polynomial))


def test_drag_keeps_solver_specific_and_common_coverage():
    grid = np.arange(-7.5, 18.51, .25)
    xfoil = {a: {"cl": a / 10, "cd": .01} for a in grid if a != 2.}
    neural = {a: {"cl": a / 10, "cd": .011} for a in grid}
    observations = [
        {"alpha_deg": a, "observed_cd": .012, "observed_cl": a / 10}
        for a in (1., 3., 10.)
    ]
    rows, scores = drag_score(observations, {"XFOIL": xfoil, "NeuralFoil": neural})
    assert [r["status"] for r in rows["XFOIL"]] == ["ok", "outside_model_branch", "outside_tunnel_window"]
    assert [r["status"] for r in rows["NeuralFoil"]] == ["ok", "outside_other_model_branch", "outside_tunnel_window"]
    assert [m["common_matched_cd"]["n"] for _, m in scores] == [1, 1]
    assert [m["model_supported"] for _, m in scores] == [1, 2]


def test_peak_needs_both_adjacent_points():
    alpha = np.arange(4.)
    assert not peak(alpha, np.array([.5, .6, .7, np.nan]))["bracketed"]
    assert peak(alpha, np.array([.5, .6, .7, .65]))["alpha_bracket_deg"] == [1., 3.]


def test_native_xfoil_parser_uses_saved_points_and_transition(tmp_path):
    path = tmp_path / "replay.pol"
    path.write_text(
        "XFOIL Version 6.99\n  ------ --------\n"
        " 0.000  0.2212 0.01420 0.00410 -0.0234 0.8211 1.0000 12.3214 150.0\n"
        " 1.000  0.3132 0.01563 0.00444 -0.0256 0.7989 0.9954 15.6653 148.0\n", encoding="ascii",
    )
    points = parse_xfoil_polar(path)
    assert set(points) == {0., 1.}
    assert points[1.] == {"cl": .3132, "cd": .01563, "cm": -.0256, "top_xtr": .7989, "bottom_xtr": .9954}
    assert parse_xfoil_polar(tmp_path / "missing.pol") == {}


def test_console_recovery_requires_native_stored_point_marker():
    log = b""" Side 1 free transition at x/c = 0.8211
 Side 2 forced transition at x/c = 1.0000
      a =  0.000      CL =  0.2212
      Cm = -0.0234     CD =  0.01420
 Point added to stored polar  1
 Side 1 free transition at x/c = 0.7989
 Side 2 free transition at x/c = 0.9954
      a =  1.000      CL =  0.3132
      Cm = -0.0256     CD =  0.01563
 VISCAL:  Convergence failed
      a =  2.000      CL =  0.4190
      Cm = -0.0289     CD =  0.01604"""
    points = parse_xfoil_log(log)
    assert set(points) == {0.}
    assert points[0.]["top_xtr"] == .8211
    assert points[0.]["cd"] == .0142



def test_as_built_common_kulfan_contour_preserves_the_angle_reference():
    from aerosandbox import Airfoil
    from tools.aero29.sections.contour import kulfan_in_original_frame, turn_angles
    from tools.aero29.sections.sources import GEOMETRIES, SOURCES

    contour = np.loadtxt(SOURCES / GEOMETRIES["as-built"], skiprows=1)
    assert contour[46:48].tolist() == [[.00004, .00053], [.00631, -.00670]]
    turns = turn_angles(contour)
    assert np.argmax(np.abs(turns)) + 2 == 47
    assert abs(turns[45]) == pytest.approx(63.8, abs=.1)

    foil = Airfoil("MH45 as-built", coordinates=contour)
    output, metadata = kulfan_in_original_frame(foil)
    x, y = metadata["translation_chord"]
    scale = metadata["scale"]
    angle = np.radians(metadata["rotation_deg"])
    actual = output.translate(translate_x=x, translate_y=y).scale(scale_x=scale, scale_y=scale).rotate(angle=angle)
    reference = foil.normalize().to_kulfan_airfoil(
        n_weights_per_side=8, normalize_coordinates=False,
    ).to_airfoil(n_coordinates_per_side=200)
    np.testing.assert_allclose(actual.coordinates, reference.coordinates, rtol=0, atol=1e-14)
