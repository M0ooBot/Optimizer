from copy import copy
import json
import pickle
import sys

import aerosandbox as asb
import numpy as np
import pytest

from planeopt import aero
from planeopt.atmosphere import STANDARD_ATMOSPHERE
from tools import screen_fw_trials


def _wing():
    return asb.Airplane(wings=[asb.Wing(symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=[0, 0, 0], chord=.26, airfoil=asb.Airfoil("naca2412")),
        asb.WingXSec(xyz_le=[.14, .42, .04], chord=.16, twist=-2, airfoil=asb.Airfoil("naca0012")),
    ])])


def test_large_lifting_line_velocity_recovery_keeps_every_vortex(monkeypatch):
    plane = _wing()
    stock = aero._lifting_line_model(plane, 14., 3., spanwise_resolution=8)
    expected = stock.run()
    monkeypatch.setattr(aero, "LL_VELOCITY_BLOCK_PAIRS", 40)
    blocked = aero._lifting_line_model(plane, 14., 3., spanwise_resolution=8)
    result = blocked.run()
    for key in ("CL", "CD", "Cm", "CY", "Cl", "Cn"):
        np.testing.assert_array_equal(result[key], expected[key])
    np.testing.assert_array_equal(blocked.vortex_strengths, stock.vortex_strengths)
    points = stock.vortex_centers + [0., 0., .01]
    np.testing.assert_array_equal(blocked.get_induced_velocity_at_points(points),
                                  stock.get_induced_velocity_at_points(points))


def test_public_section_polars_reuse_only_identical_queries(monkeypatch):
    calls = []
    polar = asb.Airfoil.get_aero_from_neuralfoil

    def recorded(self, **state):
        calls.append(len(state["alpha"]))
        return polar(self, **state)

    monkeypatch.setattr(asb.Airfoil, "get_aero_from_neuralfoil", recorded)
    foil = asb.Airfoil("naca2412")
    angles = np.array([-2., 2., 6.])
    reynolds = np.array([8e4, 8e4, np.nextafter(8e4, np.inf)])
    mach = np.full(3, .05)
    result = aero._SectionFoilPolars([foil] * 3, [[], [], []]).lift(angles, reynolds, mach)
    assert calls == [6]
    np.testing.assert_array_equal(result[0], result[1])
    for row, re in zip(result, reynolds, strict=True):
        expected = polar(foil, alpha=angles, Re=re, mach=.05, model_size=aero.NEURALFOIL_MODEL_SIZE)
        np.testing.assert_allclose(row, expected["CL"], atol=1e-12, rtol=0)


def test_trial_reuse_keys_geometry_mass_atmosphere_and_interval():
    plane = _wing()
    other_label = copy(plane)
    other_label.name = "another export label"
    atmosphere = STANDARD_ATMOSPHERE
    interval = (.12, .39)
    key = screen_fw_trials._stall_key(plane, .9195, atmosphere, interval)
    assert screen_fw_trials._stall_key(other_label, .9195, atmosphere, interval) == key
    assert screen_fw_trials._stall_key(plane, .92, atmosphere, interval) != key
    assert screen_fw_trials._stall_key(plane, .9195, atmosphere.with_density(1.), interval) != key
    assert screen_fw_trials._stall_key(plane, .9195, atmosphere, (.13, .39)) != key
    changed = _wing()
    changed.wings[0].xsecs[1].twist += .01
    assert screen_fw_trials._stall_key(changed, .9195, atmosphere, interval) != key


def test_staged_stall_loading_preserves_pickled_result_and_first_refusal():
    plane = _wing()
    loading = aero._prepare_stall_loading(plane, 12., STANDARD_ATMOSPHERE, 1., 4, None)
    expected = aero._stall_from_loading(loading)
    decoded = pickle.loads(pickle.dumps(loading))
    assert aero._stall_from_loading(decoded) == expected

    low, high = decoded.samples
    # A failed attached-flow sample precedes the chord-normal fit.
    low.freestream = -low.freestream
    high.normals = np.broadcast_to(high.freestream_direction, high.normals.shape)
    with pytest.raises(ValueError, match=r"Panel 0 at 90.00° is outside the attached-flow"):
        aero._stall_from_loading(decoded)

    # The first failed sample takes precedence over a malformed later roster.
    low.normals = np.broadcast_to(low.freestream_direction, low.normals.shape)
    high.control_surfaces = high.control_surfaces[:0]
    with pytest.raises(ValueError, match=r"Panel 0 at 90.00° is outside the attached-flow"):
        aero._stall_from_loading(decoded)


def test_trial_manifest_rejects_non_object_rows(tmp_path):
    manifest = tmp_path / "trials.json"
    manifest.write_text(json.dumps([123]), encoding="utf8")
    with pytest.raises(ValueError, match="Each trial must be an object"):
        list(screen_fw_trials._trials(manifest))


def test_trial_cli_preserves_the_venv_python_launcher(tmp_path, monkeypatch):
    launcher = tmp_path / "venv-python"
    try:
        launcher.symlink_to(sys.executable)
    except OSError:
        pytest.skip("This system cannot create a symlink to the test interpreter")
    manifest = tmp_path / "trials.json"
    manifest.write_text(json.dumps([{"revision": "trial", "mass_kg": .9, "bundle": "."}]), encoding="utf8")
    recorded = []

    async def run(args, trials):
        recorded.append(args.wing_builder_python)

    monkeypatch.setattr(screen_fw_trials, "_run", run)
    monkeypatch.setattr(sys, "argv", ["screen_fw_trials", str(manifest), "--output", str(tmp_path / "out"),
                                     "--wing-builder-python", str(launcher)])
    screen_fw_trials.main()
    assert recorded == [launcher]
