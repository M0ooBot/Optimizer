"""Regressions for section support, confidence and incomplete sampled peaks."""

import numpy as np

from tools.aero29.sections.sources import Block
from tools.fw_study_1.sections.compare_wing import GRID, PanelTables, sampled_peak
from tools.fw_study_1.sections.score_mh45 import eligible_prediction, qualified_peak, score_lift


def coefficients():
    rows = np.zeros((len(GRID), 4))
    rows[:, 0] = -(GRID-6.)**2
    rows[:, 1] = .015
    rows[:, 3] = .9
    return rows


def test_xfoil_trial_fill_cannot_supply_a_supported_stencil():
    raw = np.array([[coefficients(), coefficients()]])
    target = int(np.searchsorted(GRID, 1.))
    raw[0, 0, target, :] = np.nan
    table = PanelTables([dict(station_m=.08, reynolds=[40000, 50000])], raw)
    assert np.isfinite(table.filled[..., :3]).all()
    assert np.isnan(table.raw[0, 0, target]).all()
    assert table.sample(.08, 45000, 1.25)[1] == "missing_section_sample"
    assert table.sample(.08, 50000, 1.0)[1] == "ok"
    assert table.sample(.08, 50001, 1.0)[1] == "re_outside"
    assert table.sample(.08, 50000, 32.01)[1] == "alpha_outside"
    assert table.sample(.08, 45000, 1.5)[1] == "ok"


def test_section_peak_requires_unique_maximum_and_two_supported_flanks():
    section = coefficients()
    assert sampled_peak(section, (-2., 24.))["peak_bracketed"]
    section[GRID == 6.5, 0] = np.nan
    assert not sampled_peak(section, (-2., 24.))["peak_bracketed"]
    section = coefficients()
    section[GRID == 18., 0] = 0.
    assert not sampled_peak(section, (-2., 24.))["peak_bracketed"]
    assert not qualified_peak(np.arange(5.), np.array([0., 1., 0., 1., 0.]))["bracketed"]
    assert not qualified_peak(np.arange(3.), np.array([0., 1., 1.1]))["bracketed"]


def test_low_confidence_physical_points_are_retained_but_excluded_from_pair():
    readings = np.array([[-2., .2, 0.], [0., .4, 0.], [2., .6, 0.],
                         [4., .8, 0.], [6., 1., 0.]])
    block = Block("lift", 100000, "synthetic", readings)
    polar = {name: {alpha: dict(cl=cl) for alpha, cl, _ in readings} for name in ("XFOIL", "NeuralFoil")}
    for row in polar["NeuralFoil"].values():
        row["confidence"] = .8
    polar["NeuralFoil"][0.]["confidence"] = .49
    points, summaries = score_lift(block, "ascending", range(len(readings)), polar)
    assert all(summary["paired"] == 4 and summary["paired_before_confidence"] == 5 for summary in summaries)
    refused = next(p for p in points if p["solver"] == "NeuralFoil" and p["alpha_deg"] == 0.)
    assert refused["status"] == "below_confidence_floor" and refused["predicted_cl"] == .4
    assert eligible_prediction("XFOIL", {"cl": .4})
