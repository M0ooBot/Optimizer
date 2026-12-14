"""Targeted tests for cruise section inversion and drag accounting."""

from types import SimpleNamespace

import numpy as np
import pytest

from tools.aero29.cruise import profiles
from tools.aero29.cruise.profiles import ProfileModel, attached_drag


def test_profile_inverse_uses_attached_branch_and_refuses_clipping():
    alpha = np.arange(-4., 5.)
    lift = np.array([-.5, -.6, -.5, -.3, -.1, .1, .3, .25, .1])
    polar = {"CL": lift, "CD": .020 + alpha * .001, "analysis_confidence": np.ones(len(alpha))}
    assert attached_drag(.2, alpha, polar) == pytest.approx((1.5, .0215, 1.))
    assert np.isnan(attached_drag(.45, alpha, polar)).all()


class Polar:
    def get_aero_from_neuralfoil(self, *, alpha, **_):
        return {"CL": .1 * alpha, "CD": np.full_like(alpha, .02), "analysis_confidence": np.ones_like(alpha)}


def test_profile_uses_one_projection_of_dynamic_pressure_and_one_of_force(monkeypatch):
    monkeypatch.setattr(profiles, "local_inputs", lambda *_: SimpleNamespace(groups=[(Polar(), (), [0, 1])]))
    air = SimpleNamespace(rho=1.2, asb=lambda: SimpleNamespace(speed_of_sound=lambda: 340.))
    model = ProfileModel(None, .5, air)
    n = 4
    rows = dict(y_m=np.array([-.6, -.1, .1, .6]), area_m2=np.full(n, .1),
                cl=np.full(n, .2), cl_norm=np.full(n, .4),
                re_streamwise=np.full(n, 120_000.), re_perp=np.full(n, 60_000.),
                v_perp_ratio=np.full(n, .5))
    run = SimpleNamespace(summary=dict(speed_m_s=10., pitch_deg=0.), strips=rows)
    streamwise, _ = model.evaluate(run, "streamwise")
    perpendicular, _ = model.evaluate(run, "perpendicular")
    assert streamwise["profile_N"] == pytest.approx(.48)
    assert streamwise["main_profile_N"] == pytest.approx(.24)
    assert streamwise["tip_blend_fin_profile_N"] == pytest.approx(.24)
    assert perpendicular["profile_N"] == pytest.approx(.48 / 8)
    assert perpendicular["mh45_drag_re_outside_area_fraction"] == 1.
    run.strips["cl"] = np.array([.2, 9., 9., .2])
    partial, _ = model.evaluate(run, "streamwise")
    assert partial["profile_N"] is None
    assert partial["main_profile_N"] is None
    assert partial["partial_supported_profile_N"] == pytest.approx(.24)
    assert partial["unsupported_strips"] == 2
