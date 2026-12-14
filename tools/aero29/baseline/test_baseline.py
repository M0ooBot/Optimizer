"""Focused regression checks for the baseline study adapters."""

import numpy as np
import pytest

from tools.aero29.baseline.replay import rectangular_wing
from tools.aero29.baseline.solvers import _ft_coefficients, _fs_rows, _projection, bin_force


def test_physical_overlap_conserves_signed_strip_forces():
    left = [-.024, 0., .009]
    right = [0., .009, .023]
    forces = [12., -9., 14.]
    edges = [-.024, -.020, 0., .020, .023]
    observed = bin_force(left, right, forces, edges)
    np.testing.assert_allclose(observed, [2., 10., 2., 3.])
    assert observed.sum() == sum(forces)


def test_bin_rejects_zero_or_negative_width():
    with pytest.raises(ValueError, match="positive projected width"):
        bin_force([0], [0], [1], [-1, 1])


def test_avl_fs_requires_contiguous_strip_indices():
    row = " ".join(["0."] * 14)
    assert _fs_rows(f"1 {row}\n2 {row}").shape == (2, 15)
    with pytest.raises(ValueError, match="Invalid AVL"):
        _fs_rows(f"1 {row}\n3 {row}")


def test_avl_mrf_tot_retains_precision_and_trefftz_separate():
    ft = """FT
VERSION 1.0
4.0 0.0 0.0 | Alpha, pb/2V, p'b/2V
0.0 0.0 | Beta, qc/2V
0.00677 0.0 0.0 | CXtot, Cltot, Cl'tot
0.0 -0.105682126110 | CYtot, Cmtot
-0.13316 0.0 0.0 | CZtot, Cntot, Cn'tot
0.1333069021489276 | CLtot
0.002538832628441468 | CDtot
0.0 0.002538832628441468 | CDvis, CDind
0.13348 0.002373907017174145 0.0 0.365 | Trefftz Plane: CLff, CDff, CYff, e
"""
    result = _ft_coefficients(ft)
    assert result["CLtot"] == 0.1333069021489276
    assert result["Cmtot"] < 0
    assert result["CDff"] < result["CDind"]


def test_synthetic_wing_reference_and_force_axes():
    aircraft = rectangular_wing()
    assert aircraft.wings[0].symmetric
    assert aircraft.wings[0].area() == aircraft.s_ref == .25
    assert aircraft.b_ref**2 / aircraft.s_ref == 4
    np.testing.assert_allclose(_projection(0), [0, 0, 1])
    assert _projection(4)[0] < 0


def test_w7_coverage_flags_remain_distinct_from_threshold_arithmetic():
    from tools.aero29.baseline.w7 import with_prediction_evidence

    states = [
        {"alpha_deg": angle, "CL": cl, "speed_m_s": 9.6494354162}
        for angle, cl in ((0, -.11), (4, .13), (2, .01), (6, .25), (8, .375))
    ]
    row = {"case": "bare-neutral-cl", "v_stall_m_s": 7.73, "lift_coefficient_at_first_limit": .998,
           "launch_speed_m_s": 9.276, "hinge_mid_utilization": .77, "critical_eta": .3}
    streamwise = with_prediction_evidence(row, states)
    assert all(streamwise["numerical_threshold_checks"].values())
    assert streamwise["decision_status"] == "insufficient_evidence"
    assert streamwise["load_coverage"]["root_CL_status"] == "outside_tested_band"
    perpendicular = with_prediction_evidence({**row, "case": "bare-neutral-cl_norm",
                                              "v_stall_m_s": 15.46, "lift_coefficient_at_first_limit": .249}, states)
    assert perpendicular["load_coverage"]["root_CL_status"] == "within_tested_band"
    assert perpendicular["load_coverage"]["root_speed_status"] == "outside_tested_band"
    assert perpendicular["launch_approval_status"] == "not_assessed"


def test_geometry_force_matching_applies_each_areas_coefficient():
    from tools.aero29.baseline.geometry_sweep import _match_record

    edges = [-.25, -.05, .05, .25]
    small = _match_record("LL", "small", .25, (1., 3.), (2., 6.), (.1, .3),
                          [[.1, .8, .1], [.7, 1.6, .7]], (1., 3.), 2., "matched_force_N", edges)
    large = _match_record("LL", "large", .5, (1., 3.), (2., 6.), (.05, .15),
                          [[.1, .8, .1], [.7, 1.6, .7]], (1., 3.), 2., "matched_force_N", edges)
    assert small[0]["total_lift_N"] == large[0]["total_lift_N"] == 2.
    assert np.isclose(small[0]["CL"], .2) and np.isclose(large[0]["CL"], .1)
    np.testing.assert_allclose(small[1], large[1])
    assert np.isclose(small[0]["inner_50_share"], .6)
