"""Checks for the companion score's quantity and interpolation boundaries."""

import numpy as np
import pandas as pd

from tools.aero29.companion.score import ANGLES, branch_grid, drag_at_lift, scoreable


def test_unsupported_profile_retains_the_inviscid_lift_and_moment():
    row = dict(status="profile_unsupported", CL=1.1, Cm=-.08, CD=.06, CL_valid=True,
               Cm_valid=True, CD_valid=False, CD_prediction_kind="total")
    assert scoreable(row, "CL") == "valid"
    assert scoreable(row, "Cm") == "valid"
    assert scoreable(row, "CD") != "valid"


def test_force_rows_with_failed_confidence_remain_diagnostics():
    row = dict(status="diagnostic_only", CL=1.1, CL_valid=True, CD=.05, CD_prediction_kind="total")
    assert scoreable(row, "CL") == "diagnostic_only"
    assert scoreable(row, "CD") == "diagnostic_only"


def test_matched_lift_never_bridges_missing_angles_or_clamps_to_edges():
    grid = pd.DataFrame([
        dict(reynolds=80000, model_branch="independent", alpha_deg=angle, status="ok", CL=.5 + .05 * angle,
             CD=.03 + .001 * angle, CD_prediction_kind="total")
        for angle in ANGLES if angle != 2.
    ])
    grid, _ = branch_grid(grid, 80000, "up")
    assert np.isnan(drag_at_lift(grid, .6)[0])  # Would need the omitted 2° sample.
    assert np.isnan(drag_at_lift(grid, .29)[0])
    assert np.isnan(drag_at_lift(grid, .91)[0])
    drag, lo, hi = drag_at_lift(grid, .75)
    np.testing.assert_allclose([drag, lo, hi], [.035, 4., 6.])


def test_matched_lift_stops_at_the_first_confirmed_turn():
    grid = pd.DataFrame([
        dict(reynolds=80000, model_branch="independent", alpha_deg=angle, status="ok",
             CL=cl, CD=.03 + .001 * angle, CD_prediction_kind="total")
        for angle, cl in [(-4., .3), (-2., .4), (0., .5), (2., .45), (4., .6), (6., .7), (8., .9)]
    ])
    grid, _ = branch_grid(grid, 80000, "up")
    assert np.isnan(drag_at_lift(grid, .65)[0])
