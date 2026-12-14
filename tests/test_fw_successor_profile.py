"""Coverage guards and lookup isolation for the successor profile path."""

from copy import deepcopy
from math import fsum
from time import perf_counter
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np
import pytest

from planeopt import fw_successor_profile as profile
from planeopt.atmosphere import STANDARD_ATMOSPHERE


class FixturePolar:
    def __init__(self):
        self.calls = []

    def get_aero_from_neuralfoil(self, *, alpha, Re, mach, **_):
        self.calls.append((alpha.copy(), Re.copy(), mach.copy()))
        ones = np.ones_like(alpha)
        return dict(CL=alpha / 10, CD=.02 + alpha**2 / 10_000, CM=ones * 0.,
                    Top_Xtr=ones, Bot_Xtr=ones, analysis_confidence=ones * .9)


def test_lookup_sensitivity_cannot_fill_primary_or_cross_query_inputs():
    foil = FixturePolar()
    demands = [(1, foil, "one", 80_000, .023, .812), (2, foil, "one", 80_000, .023, .600),
               (3, foil, "one", 80_001, .023, .600), (4, foil, "one", 80_000, .022, .600)]
    primary, counts = profile._match_sections(demands)
    sensitivity, extended_counts = profile._match_sections(demands, window=profile.SENSITIVITY_WINDOW)
    repeated, _ = profile._match_sections(demands)
    assert primary == repeated
    assert profile._policy(profile.PRIMARY_WINDOW)["sha256"] != profile._policy(profile.SENSITIVITY_WINDOW)["sha256"]
    assert "section_cd" not in primary[1]
    assert sensitivity[1]["matched_cl"] == pytest.approx(.812)
    assert primary[2]["section_cd"] == sensitivity[2]["section_cd"]
    assert counts["unique_flow_states"] == extended_counts["unique_flow_states"] == 3
    assert counts["neuralfoil_points"] == 3 * 61 and extended_counts["neuralfoil_points"] == 3 * 65
    assert len(foil.calls) == 3
    with pytest.raises(TimeoutError, match="cutoff"):
        profile._match_sections(demands, cutoff=perf_counter() - 1)
    assert len(foil.calls) == 3


def test_low_confidence_hole_prevents_matching_across_it():
    alpha = np.arange(-7., 8.25, .25)
    ones = np.ones_like(alpha)
    conf = np.where(alpha == 3., .49, .95)
    samples = np.array([alpha / 10, .03 * ones, 0. * ones, ones, ones, conf])
    failure = profile._match(.4, alpha, samples)
    assert failure["branch"] == dict(alpha_deg=[-7., 2.75], cl=[-.7, .275])
    assert "section_cd" not in failure
    assert profile._match(.25, alpha, samples)["confidence"] == .95


@pytest.fixture
def native_case(monkeypatch):
    foil = asb.Airfoil("naca0012")
    sections = [
        asb.WingXSec(xyz_le=[0., 0., 0.], chord=.45, airfoil=foil, control_surfaces=[
            asb.ControlSurface(name="elevon", symmetric=True, hinge_point=.75),
        ]),
        asb.WingXSec(xyz_le=[0., 1., 0.], chord=.35, airfoil=foil),
    ]
    aircraft = asb.Airplane(wings=[asb.Wing(name="wing", symmetric=True, xsecs=sections)])
    prepared = SimpleNamespace(full_airplane=aircraft, vsm_airplane=aircraft,
                               vsm_geometry=SimpleNamespace(hinge_fractions=(.75, .55)),
                               geometry=dict(reference_dimensions=dict(area_m2=.9)),
                               avl=SimpleNamespace(op_point=SimpleNamespace(velocity=12.)))
    q = .5 * STANDARD_ATMOSPHERE.rho * 12**2
    raw_totals = dict(Alpha=5., pitch=2., roll=3., CDff=.015, CDvis=0.)
    raw = [
        (f"wing {side}", 12, [[i, 0., y, 0., .4, .4, 0., 0., cl+.1, cl, .02, 0., 0., 0., 0.]])
        for i, side, y, cl in ((1, "right", .5, .2), (2, "left", -.5, .35))
    ]
    monkeypatch.setattr(profile, "_native_strips", lambda _: raw)
    monkeypatch.setattr(profile, "_totals", lambda _: raw_totals)
    loads = dict(
        condition=dict(speed_ms=12., fins=True, pressure_pa=STANDARD_ATMOSPHERE.pressure_pa,
                       temperature_k=STANDARD_ATMOSPHERE.temperature_k),
        state=dict(q_pa=q, alpha_deg=5., pitch_deg=2., roll_deg=3.),
        totals=dict(coefficients=deepcopy(raw_totals), trefftz_induced_drag_n=q * .9 * .015),
        strips=[dict(strip_id=int(row[0]), surface=surface, leading_edge_xyz_m=row[1:4],
                     chord_m=row[4], area_m2=row[5], cl_normal=row[8], cl_local=row[9], cd_local=row[10])
                for surface, _, rows in raw for row in rows],
    )
    artifacts = {name: b"unit fixture" for name in ("airplane.avl", "strips.txt", "totals.txt")}
    return prepared, SimpleNamespace(loads=loads, artifacts=artifacts), raw_totals


def test_signed_controls_and_withheld_direct_contour(native_case, monkeypatch):
    prepared, observed, raw_totals = native_case
    result = profile.run_profile(prepared, observed)
    assert result["status"] == "complete"
    assert result["counts"]["unique_contours"] == 2
    right, left = result["strips"]
    assert [row["controls"][0]["deflection_deg"] for row in (right, left)] == [5., -1.]
    assert [row["target_cl"] for row in (right, left)] == [.2, .35]
    assert right["contour_sha256"] != left["contour_sha256"]
    expected_hinge = (.45 * .75 + .35 * .55) / (.45 + .35)
    assert [row["controls"][0]["hinge_x_over_c"] for row in (right, left)] == pytest.approx([expected_hinge] * 2)
    assert expected_hinge != pytest.approx((.75 + .55) / 2)
    assert result["drag_budget"]["profile_drag_n"] == fsum(row["profile_drag_n"] for row in (right, left))
    clean = prepared.full_airplane.wings[0].xsecs[0].airfoil
    isolated = clean.blend_with_another_airfoil(clean, .5).add_control_surface(-1., expected_hinge, modify_polars=False)
    alpha = np.arange(-7., 8.25, .25)
    raw = isolated.get_aero_from_neuralfoil(alpha=alpha, Re=left["query_reynolds"], mach=left["mach"],
                                            n_crit=9., xtr_upper=1., xtr_lower=1.,
                                            model_size=profile.NEURALFOIL_MODEL_SIZE)
    manual_cd = float(np.interp(left["target_cl"], raw["CL"], raw["CD"]))
    assert left["section_cd"] == pytest.approx(manual_cd, abs=1e-11)
    raw_totals["CDvis"] = observed.loads["totals"]["coefficients"]["CDvis"] = .001
    viscous = profile.run_profile(prepared, observed)
    assert viscous["coverage"]["complete"]
    assert viscous["drag_budget"]["total_drag_n"] is None
    raw_totals["CDvis"] = observed.loads["totals"]["coefficients"]["CDvis"] = 0.
    deform = profile._effective_section

    def unavailable(sections, index, blend, controls):
        if controls[0]["deflection_deg"] == 5.:
            raise ValueError("withheld deflected section")
        return deform(sections, index, blend, controls)

    monkeypatch.setattr(profile, "_effective_section", unavailable)
    unsupported = profile.run_profile(prepared, observed)
    assert unsupported["status"] == "unsupported"
    assert unsupported["counts"]["neuralfoil_batches"] == 1
    assert unsupported["coverage"]["area_fraction"] == .5
    assert unsupported["drag_budget"]["known_profile_drag_n"] == left["profile_drag_n"]
    assert unsupported["drag_budget"]["total_drag_n"] is None
    assert unsupported["drag_budget"]["profile_drag_n"] is None
    assert not unsupported["drag_budget"]["supports_dependent_power"]
    assert unsupported["strips"][1] == left


def test_stale_strp_field_mapping_is_rejected(native_case):
    prepared, observed, _ = native_case
    for row in observed.loads["strips"]:
        row.update(cl_normal=row["cl_local"], cl_local=row["cd_local"], cd_local=0.)
    with pytest.raises(ValueError, match="machine-readable AVL strip geometry or coefficient fields"):
        profile.run_profile(prepared, observed)
