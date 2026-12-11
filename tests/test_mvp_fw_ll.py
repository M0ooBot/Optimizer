"""Regression for the continuous-wing fin blend that folded under LL refinement."""

from types import SimpleNamespace

import aerosandbox as asb
import aerosandbox.numpy as asb_np
import numpy as np
import pytest

from planeopt import aero
from planeopt.atmosphere import STANDARD_ATMOSPHERE
from planeopt.mvp_fw_flight import _ll, _ruled_ll_model, ll_comparison
from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime
from tools.fw_ll_fin_regression import fin_blend_fixture


def test_fin_blend_reproduces_negative_reynolds_before_vortex_solve():
    geometry = fin_blend_fixture()
    cg = [.106, 0, 0]
    stock = aero._lifting_line_model(geometry, 12, 3, spanwise_resolution=16)
    with np.errstate(invalid="ignore", divide="ignore"):
        coefficients = stock.run()
    projection = -stock.local_forward_direction @ stock.steady_freestream_direction
    assert projection.min() < 0
    assert all(not np.isfinite(coefficients[key]) for key in ("CL", "CD", "Cm"))

    for strips in (8, 16):
        refined = _ruled_ll_model(geometry, 12, STANDARD_ATMOSPHERE, cg, 3, 0, strips)
        assert type(refined) is asb.LiftingLine
        mesh = refined.airplane.wings[0]
        assert type(mesh).mesh_thin_surface is asb.Wing.mesh_thin_surface
        for chord in (0, 1):
            original = geometry.wings[0].mesh_line(chord, add_camber=False)
            actual = mesh.mesh_line(chord, add_camber=False)
            np.testing.assert_allclose(actual[::strips], original, atol=1e-14)
        corrected = refined.run()
        assert np.all(-refined.local_forward_direction @ refined.steady_freestream_direction > 0)
        assert all(np.isfinite(corrected[key]) for key in ("CL", "CD", "Cm"))

    bare = _ll(fin_blend_fixture(fins=False), 12, STANDARD_ATMOSPHERE, cg, 3, 0, 16)
    assert all(np.isfinite(bare[key]) for key in ("CL", "CD", "Cm"))


def test_stock_section_inputs_cannot_reproduce_both_ruled_edges():
    airplane = fin_blend_fixture()
    solver = _ruled_ll_model(airplane, 12., STANDARD_ATMOSPHERE, [.106, 0., 0.], 3., 0., 16)
    ruled = solver.airplane.wings[0]
    stock = airplane.wings[0].subdivide_sections(16, spacing_function=asb_np.cosspace)
    leading = np.asarray(ruled.mesh_line(0, add_camber=False))
    trailing = np.asarray(ruled.mesh_line(1, add_camber=False))
    np.testing.assert_allclose(leading, stock.mesh_line(0, add_camber=False), atol=1e-14)
    span_axes = np.asarray([stock._compute_frame_of_WingXSec(i)[1] for i in range(len(stock.xsecs))])
    stock_chords = stock.mesh_line(1, add_camber=False) - leading
    np.testing.assert_allclose(np.sum(stock_chords * span_axes, axis=1), 0., atol=1e-14)
    assert np.max(np.abs(np.sum((trailing - leading) * span_axes, axis=1))) > .003


@pytest.mark.parametrize("fins", [False, True])
def test_full_comparison_tries_both_meshes_independently(monkeypatch, fins):
    def controlled_ll(airplane, speed, atmosphere, cg, alpha, pitch, strips, *, ruled):
        assert ruled is fins
        if strips == 8:
            raise ValueError("coarse-mesh error")
        return dict(CL=.1 * alpha, CD=.02, Cm=.01 * (alpha + pitch))

    monkeypatch.setattr("planeopt.mvp_fw_flight._ll", controlled_ll)
    geometry = fin_blend_fixture(fins=fins)
    atmosphere = STANDARD_ATMOSPHERE
    speed = 12
    target_cl = .3
    sample = dict(speed_ms=speed, cg_xyz_m=[.106, 0., 0.], motor_forces_xyz_n=[],
                  mass_kg=.5 * atmosphere.rho * speed**2 * geometry.s_ref * target_cl / 9.80665,
                  climb_angle_deg=0., thrust_pitch_nm=0., alpha_deg=3., deflection_deg=-3.,
                  static_margin=-.1, neutral_point_x_m=.09)
    travel = {"left": {"min": -20, "max": 20}, "right": {"min": -20, "max": 20}}
    comparison = ll_comparison(geometry, atmosphere, None, sample, travel=travel, ruled=fins)
    assert comparison["geometry"] == ("full continuous wing and fins" if fins else "full wing")
    coarse, fine = comparison["meshes"]
    assert coarse["reason"] == "coarse-mesh error"
    assert fine["valid"]
    assert fine["deflection_delta_vs_avl_deg"] == pytest.approx(0., abs=1e-6)
    assert fine["static_margin_delta_vs_avl"] == pytest.approx(0.)
    assert fine["normal_force_residual_n"] == pytest.approx(0., abs=1e-8)
    assert fine["pitch_residual_nm"] == pytest.approx(0., abs=1e-8)


def test_meshes_solved_apart_assemble_the_in_order_report(monkeypatch):
    from planeopt.mvp_fw_study import _assemble_ll_report, _ll_mesh, _ll_report

    def controlled_ll(airplane, speed, atmosphere, cg, alpha, pitch, strips, *, ruled):
        return dict(CL=.1 * alpha, CD=.02, Cm=.01 * (alpha + pitch) + .001 * strips)

    monkeypatch.setattr("planeopt.mvp_fw_flight._ll", controlled_ll)
    geometry = fin_blend_fixture()
    atmosphere, speed = STANDARD_ATMOSPHERE, 12
    sample = dict(speed_ms=speed, cg_xyz_m=[.106, 0., 0.], motor_forces_xyz_n=[],
                  mass_kg=.5 * atmosphere.rho * speed**2 * geometry.s_ref * .3 / 9.80665,
                  climb_angle_deg=0., thrust_pitch_nm=0., alpha_deg=3., deflection_deg=-3., static_margin=-.1)
    options = dict(same_geometry=True, travel=None)
    serial = _ll_report(geometry, atmosphere, None, sample, avl_authority=True, **options)
    assert [mesh["strips_per_interval"] for mesh in serial["meshes"]] == [8, 16]
    fine, coarse = (_ll_mesh(geometry, atmosphere, None, sample, ruled=True, strips=strips, **options)
                    for strips in (16, 8))
    assert _assemble_ll_report([coarse, fine], sample, same_geometry=True, avl_authority=True) == serial

    # The first exception in strip order decides the report, as when the comparison raised.
    failed = _assemble_ll_report([coarse, FloatingPointError("fine mesh")], sample, same_geometry=True,
                                 avl_authority=True)
    assert not failed["valid"] and failed["geometry"] == "full continuous wing and fins"
    assert [(mesh["strips_per_interval"], mesh["reason"]) for mesh in failed["meshes"]] == [
        (8, "fine mesh"), (16, "fine mesh")]
    with pytest.raises(AttributeError, match="^coarse mesh$"):
        _assemble_ll_report([AttributeError("coarse mesh"), FloatingPointError("fine mesh")], sample,
                            same_geometry=True, avl_authority=True)
    with pytest.raises(FloatingPointError):
        _assemble_ll_report([coarse, FloatingPointError("fine mesh")], sample, same_geometry=True,
                            avl_authority=False)


def test_memory_limited_comparison_keeps_coarse_mesh_and_explains_unresolved_fine_mesh(monkeypatch):
    geometry = fin_blend_fixture()
    atmosphere = STANDARD_ATMOSPHERE
    speed, alpha, pitch, cg = 12., 3., 0., [.106, 0., 0.]
    coefficients = _ll(geometry, speed, atmosphere, cg, alpha, pitch, 8, ruled=True)
    q_s = .5 * atmosphere.rho * speed**2 * geometry.s_ref
    sample = dict(speed_ms=speed, cg_xyz_m=cg, motor_forces_xyz_n=[],
                  mass_kg=q_s * coefficients["CL"] / 9.80665, climb_angle_deg=0.,
                  thrust_pitch_nm=-q_s * geometry.c_ref * coefficients["Cm"],
                  alpha_deg=alpha, deflection_deg=pitch)
    available = (1 << 30) + aero.LL_WORKSPACE_ALLOWANCE_BYTES + (2 << 20)
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=available, total=4 << 30))
    with EvaluationRuntime(ComputeSettings("custom", 1)).scope():
        assert type(_ruled_ll_model(geometry, speed, atmosphere, cg, alpha, pitch, 8)) is asb.LiftingLine
        comparison = ll_comparison(geometry, atmosphere, None, sample, ruled=True)
    coarse, fine = comparison["meshes"]
    assert coarse["valid"]
    assert not comparison["valid"] and not fine["valid"]
    assert "128 panels needs about" in fine["reason"]
    assert "available after the system reserve" in fine["reason"]
