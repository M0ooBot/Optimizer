"""Coverage guards and lookup isolation for the successor profile path."""

from copy import deepcopy
from math import cos, fsum, radians, sin
from time import perf_counter
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np
import pytest

from planeopt import fw_successor_profile as profile
from planeopt.atmosphere import STANDARD_ATMOSPHERE
from planeopt.fw_successor_avl import transfer_body_moment
from planeopt.fw_successor_native import _body_strips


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
                               geometry=dict(reference_dimensions=dict(area_m2=.9, span_m=2., chord_m=.4)),
                               avl=SimpleNamespace(op_point=SimpleNamespace(velocity=12., beta=0., p=0., q=0., r=0.)))
    q = .5 * STANDARD_ATMOSPHERE.rho * 12**2
    raw_totals = dict(Alpha=5., Beta=0., pitch=2., roll=3., CDff=.015, CDvis=0.,
                      **{"pb/2V": 0., "qc/2V": 0., "rb/2V": 0.})
    raw = [
        (f"wing {side}", 12, [[i, 0., y, 0., .4, .4, 0., 0., cl+.1, cl, .02, 0., 0., 0., 0.]])
        for i, side, y, cl in ((1, "right", .5, .2), (2, "left", -.5, .35))
    ]
    monkeypatch.setattr(profile, "_native_strips", lambda _: raw)
    monkeypatch.setattr(profile, "_totals", lambda _: raw_totals)
    def body(_):
        lift = -profile.body_to_stability(raw_totals["Alpha"])[2]
        return {int(row[0]): [row[0], .1, *row[2:6], 0., 0., *(lift * row[9]), *([0.] * 5)]
                for _, _, rows in reversed(raw) for row in rows}

    monkeypatch.setattr(profile, "_body_strips", body)
    cg = [.1, 0., 0.]
    loads = dict(
        condition=dict(speed_ms=12., fins=True, pressure_pa=STANDARD_ATMOSPHERE.pressure_pa,
                       temperature_k=STANDARD_ATMOSPHERE.temperature_k),
        state=dict(q_pa=q, cg_xyz_m=cg, alpha_deg=5., pitch_deg=2., roll_deg=3.),
        totals=dict(coefficients=deepcopy(raw_totals), reference_xyz_m=cg, trefftz_induced_drag_n=q * .9 * .015),
        strips=[dict(strip_id=int(row[0]), surface=surface, leading_edge_xyz_m=row[1:4],
                     chord_m=row[4], area_m2=row[5], cl_normal=row[8], cl_local=row[9], cd_local=row[10])
                for surface, _, rows in raw for row in rows],
    )
    artifacts = {name: b"unit fixture" for name in ("airplane.avl", "strips.txt", "totals.txt", "body.txt")}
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
    assert unsupported["force_body_n"] is unsupported["moment_body_about_cg_nm"] is None
    assert unsupported["known_force_body_n"] == left["force_body_n"]
    assert unsupported["coverage"]["missing_strip_ids"] == [1]
    assert unsupported["coverage"]["missing_strip_reasons"] == [dict(strip_id=1, reason="withheld deflected section")]
    assert unsupported["strips"][0]["reason"] == "withheld deflected section"


def test_stale_strp_field_mapping_is_rejected(native_case):
    prepared, observed, _ = native_case
    for row in observed.loads["strips"]:
        row.update(cl_normal=row["cl_local"], cl_local=row["cd_local"], cd_local=0.)
    with pytest.raises(ValueError, match="machine-readable AVL strip geometry or coefficient fields"):
        profile.run_profile(prepared, observed)


@pytest.mark.parametrize("error", ["missing", "extra", "wrong position", "wrong normalization"])
def test_fsb_strip_join_and_lift_validation(native_case, monkeypatch, error):
    prepared, observed, _ = native_case
    body = profile._body_strips("")
    if error == "missing":
        del body[2]
    elif error == "extra":
        body[3] = body[2]
    elif error == "wrong position":
        body[1][1] += .01
    else:
        body[1][10] *= 1.01
    monkeypatch.setattr(profile, "_body_strips", lambda _: body)
    with pytest.raises(ValueError, match="FSB|extra native"):
        profile.run_profile(prepared, observed)


@pytest.fixture
def fixed_cd(native_case, monkeypatch):
    prepared, observed, totals = native_case
    op = prepared.avl.op_point
    monkeypatch.setattr(profile, "_match_sections", lambda demands, **kwargs:
                        ({item[0]: dict(section_cd=.02, matched_cl=item[-1]) for item in demands}, {}))

    def sample(rate=0., *, alpha=0., cg=(.1, 0., 0.)):
        rotation = profile.body_to_stability(alpha)
        op.p, op.q, op.r = rotation.T @ [0., 0., rate * 12.]
        totals.update(Alpha=alpha, **{"pb/2V": op.p / 12., "rb/2V": op.r / 12.})
        observed.loads["totals"]["coefficients"] = totals.copy()
        observed.loads["state"].update(alpha_deg=alpha, cg_xyz_m=list(cg))
        observed.loads["totals"]["reference_xyz_m"] = list(cg)
        return profile.run_profile(prepared, observed)

    return sample


def test_symmetric_quarter_span_yaw_damping_and_lift_matching(fixed_cd):
    rest = fixed_cd()
    q = rest["condition"]["q_pa"]
    drag = q * .8 * .02
    assert rest["moment_body_about_cg_nm"] == pytest.approx([0., 0., 0.])
    assert rest["drag_budget"]["profile_drag_n"] == pytest.approx(drag)
    assert rest["drag_budget"]["total_drag_n"] == pytest.approx(drag + q * .9 * .015)
    h = .005
    plus, minus = fixed_cd(h), fixed_cd(-h)
    yaw = plus["moment_body_about_cg_nm"][2]
    assert minus["moment_body_about_cg_nm"][2] == pytest.approx(-yaw)
    assert yaw / (h * q * .9 * 2.) == pytest.approx(-drag / (q * .9) / 4)
    for row in plus["strips"]:
        ratio = 1. - h * row["quarter_chord_xyz_m"][1]
        assert row["q_pa"] == pytest.approx(q * ratio**2)
        assert row["matched_cl"] == pytest.approx(row["strp_cl"] / ratio**2)
        assert row["matched_cl"] * row["area_m2"] * row["q_pa"] == pytest.approx(row["fsb_lift_n"])
        assert row["query_reynolds"] == round(STANDARD_ATMOSPHERE.reynolds(12. * ratio, .4))
        assert row["mach"] == pytest.approx(rest["condition"]["mach"] * ratio)


def test_rotation_force_direction_and_pitch_sign(fixed_cd):
    rest = fixed_cd(cg=(.1, 0., -.02))
    drag = rest["drag_budget"]["profile_drag_n"]
    assert rest["moment_body_about_cg_nm"][1] == pytest.approx(drag * .02)
    h = .01
    offset = fixed_cd(h, cg=(.4, 0., 0.))
    for row in offset["strips"]:
        assert row["velocity_body_m_s"][1] == pytest.approx(h * 12. * .3)
        assert row["force_body_n"][1] < 0.
    assert offset["drag_budget"]["axial_profile_drag_n"] < offset["drag_budget"]["profile_drag_n"]
    assert offset["moment_body_about_cg_nm"][2] < fixed_cd(h)["moment_body_about_cg_nm"][2]
    tilted = fixed_cd(h, alpha=12.)
    rotation = profile.body_to_stability(12.)
    assert rotation @ tilted["moment_body_about_cg_nm"] == pytest.approx(fixed_cd(h)["moment_body_about_cg_nm"])
    with pytest.raises(ValueError, match="local onset speed"):
        fixed_cd(2.)


def test_canted_fsb_projection_and_rotating_body_at_sideslip():
    # Construct the FSB force in *geometry* axes, including a nonzero drag
    # component that the lift projection must remove.
    alpha, beta, dihedral = map(radians, (7., -2., 75.))
    stream = np.array([cos(alpha)*cos(beta), -sin(beta), sin(alpha)*cos(beta)])
    span = np.array([0., cos(dihedral), sin(dihedral)])
    lift = np.cross(stream, span)
    lift /= np.linalg.norm(lift)
    cl = .42
    body = (cl*lift + .02*stream) * [-1, 1, -1]
    fsb = [1., .325, .5, .15, .1, .005, 75., 0., *body, *([0.] * 5)]
    cg = np.array([.2, -.03, .04])
    freestream = 12. * stream * [1, -1, 1]
    p, q, r = .3, -.4, .2
    flow = profile._strip_flow(fsb, [.3, .5, .15], .1, .005, cl, cg, freestream, np.array([p, q, r]),
                               12., 86.4)
    x, y, z = -.125, .53, -.11
    velocity = freestream + [q*z-r*y, r*x-p*z, p*y-q*x]
    assert flow["arm_body_m"] == pytest.approx([x, y, z])
    assert flow["velocity_body_m_s"] == pytest.approx(velocity)
    assert flow["q_pa"] == pytest.approx(.6 * (velocity @ velocity))
    assert flow["fsb_lift_n"] == pytest.approx(86.4 * .005 * cl)
    assert flow["target_cl"] * flow["q_pa"] * .005 == pytest.approx(flow["fsb_lift_n"])


def test_profile_moment_translation_at_fixed_attitude(fixed_cd):
    first, second = [.3, -.08, -.05], [.1, .02, .1]
    a, b = (fixed_cd(alpha=7., cg=cg) for cg in (first, second))
    assert a["force_body_n"] == pytest.approx(b["force_body_n"])
    expected = transfer_body_moment(a["moment_body_about_cg_nm"], a["force_body_n"], first, second)
    assert b["moment_body_about_cg_nm"] == pytest.approx(expected)


def test_duplicate_fsb_or_stale_rotary_state_cannot_supply_a_profile(native_case):
    line = "1 .1 .5 0 .4 .4 0 0 0 0 -.2 0 0 0 0 0\n"
    with pytest.raises(ValueError, match="Invalid strip identifier"):
        _body_strips("Standard axis orientation\n" + line*2)
    prepared, observed, raw = native_case
    prepared.avl.op_point.r = .12
    with pytest.raises(ValueError, match="rates"):
        profile.run_profile(prepared, observed)
    raw["rb/2V"] = observed.loads["totals"]["coefficients"]["rb/2V"] = .01
    observed.loads["totals"]["reference_xyz_m"] = [.21, 0., 0.]
    with pytest.raises(ValueError, match="rotation reference"):
        profile.run_profile(prepared, observed)
