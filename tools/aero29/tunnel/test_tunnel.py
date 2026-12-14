"""Regression tests for tunnel measurement scores and quarter-chord translation."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tools.aero29.tunnel.predict import exact_quarter_chord_x
from tools.aero29.tunnel.score import ananda_scores, correct_naca_pitch, interpolate_supported


DATA = Path(__file__).resolve().parents[3] / "docs/studies/fw3-issue-28/tunnel"


def test_interpolation_rejects_extrapolation_and_the_failed_bracket():
    alpha = [0., 1., 2., 3., 4., 5.]
    force = [0., 10., 20., 99., 40., 50.]
    valid = [True, True, True, False, True, True]
    targets = [-.1, .5, 2., 2.5, 3., 3.5, 4., 4.5, 5.1]
    expected = [np.nan, 5., 20., np.nan, np.nan, np.nan, 40., 45., np.nan]
    np.testing.assert_allclose(interpolate_supported(alpha, force, targets, valid=valid), expected, equal_nan=True)


def test_interpolation_rejects_ambiguous_lift_on_disconnected_branches():
    cl = [0., .2, np.nan, .1, .3]
    cd = [0., .02, np.nan, .01, .03]
    output = interpolate_supported(cl, cd, [.05, .15, .25])
    np.testing.assert_allclose(output, [.005, np.nan, .025], equal_nan=True)


def test_ananda_reports_failed_attempts_for_fixed_angle_and_matched_lift():
    data = pd.read_csv(DATA / "ananda-observations.csv")
    predictions = pd.read_csv(DATA / "ananda-predictions.csv")
    predictions = predictions[(predictions.Re_MAC == 80000) & (predictions.solver == "LL")].copy()
    predictions.loc[predictions.alpha_deg.eq(4.), "status"] = "failed"
    baseline, _, _ = ananda_scores(data, predictions.assign(status="ok"))
    errors, points, _ = ananda_scores(data, predictions)
    by_quantity = {row["quantity"]: row for row in errors if row["branch"] == "up"}
    assert by_quantity["CL at matched alpha"]["attempted"] == 8
    assert by_quantity["CL at matched alpha"]["valid"] == 6
    predictions.loc[predictions.alpha_deg.eq(1.), "status"] = "failed"
    drag_errors, _, _ = ananda_scores(data, predictions)
    matching_drag = next(row for row in drag_errors if row["branch"] == "up" and row["quantity"] == "CD at matched CL")
    assert matching_drag["valid"] < next(
        row["valid"] for row in baseline if row["branch"] == "up" and row["quantity"] == "CD at matched CL"
    )
    assert all(row["attempted"] == 3 and row["valid"] == 0 for row in points if row["alpha_deg"] == 4.)


def test_ananda_keeps_unscored_groups_when_every_solve_fails():
    data = pd.read_csv(DATA / "ananda-observations.csv")
    predictions = pd.read_csv(DATA / "ananda-predictions.csv")
    predictions = predictions[(predictions.Re_MAC == 80000) & (predictions.solver == "LL")].assign(status="failed")
    errors, points, peaks = ananda_scores(data, predictions)
    assert len(errors) == len(points) == 6
    assert all(row["attempted"] > 0 and row["valid"] == 0 and row["MAE"] is None for row in errors)
    assert all(row["valid"] == 0 for row in points)
    assert len(peaks) == 2 and all(row["solver"] == "tunnel" for row in peaks)


def test_quarter_chord_integrates_the_quadratic_product():
    le, y, chord = np.array([[0., 2.], [0., 2.], [1., 3.]])
    assert exact_quarter_chord_x(le, y, chord) == pytest.approx(41 / 24)


def test_pitch_translation_uses_the_lift_and_drag_normal_component():
    prediction = pd.DataFrame([dict(case="wing", status="ok", alpha_deg=30., CL=.7, CD=.2, Cm=-.1,
                                    xyz_ref_m="[.3, 0., 0.]", c_ref_m=1.)])
    geometry = pd.DataFrame(dict(case=["wing", "wing"], x_le_m=[.1, .1], y_m=[0., .5], chord_m=[1., 1.]))
    translated = correct_naca_pitch(prediction, geometry)
    normal = .7 * np.cos(np.pi / 6) + .2 * np.sin(np.pi / 6)
    assert translated.Cm_corrected.item() == pytest.approx(-.1 + .05 * normal)
    assert translated.Cm.item() == -.1
