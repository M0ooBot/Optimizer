"""Synthetic controls for the independent public raw-evidence audit."""

from copy import deepcopy

import pytest

from tools.fw_m7_evidence_audit import _roll_probe, audit_forces, audit_signed, fingerprint, read_object


def native_output(**extra):
    fields = {"Alpha": 0., "Beta": 0., "pb/2V": 0., "pitch": 0., "roll": 0., "CLtot": .5, "CDtot": .025,
              "CXtot": -.025, "CYtot": 0., "CZtot": -.5, "Cltot": 0., "Cmtot": 0., "Cntot": 0.,
              "CDff": .015, "Sref": .2, "Bref": 1., "Cref": .2, "Xref": .2, "Yref": 0., "Zref": 0.}
    return (" ".join(f"{key} = {value}" for key, value in (fields | extra).items()) + "\n").encode()


def exercise(mode):
    atmosphere = dict(pressure_pa=101325., temperature_k=288., density_kg_m3=1.2)
    logical = dict(atmosphere=atmosphere, speed_m_s=10., mass_kg=6 / 9.80665,
                   cg_xyz_m=[.2, 0., 0.], power_mode=mode)
    motor = dict(thrust_axis_xyz=[-1., 0., 0.], thrust_point_xyz_m=[.3, 0., .1])
    aerodynamic = dict(atmosphere, speed_ms=10., model="inviscid AVL without propulsion")
    thrust = 2. if mode == "level" else 0.
    boom = -.1 * thrust
    power = dict(motor_thrusts_n=[thrust], pack_voltage_v=6., pack_current_a=2., electrical_power_w=12.,
                 chemical_power_w=14., pack_loss_w=2.) if thrust else None
    installed = dict(mode=mode, thrust_n=thrust, thrust_axis_geometry=motor["thrust_axis_xyz"],
                     thrust_point_geometry_m=motor["thrust_point_xyz_m"], thrust_body_n=[thrust, 0., 0.],
                     thrust_moment_body_nm=[0., boom, 0.], power=power, electrical_power_w=12. if power else None)
    loads = dict(condition=aerodynamic, state=dict(cg_xyz_m=[.2, 0., 0.], q_pa=60., weight_n=6.),
                 totals=dict(force_body_n=[-.3, 0., -6.], force_wind_n=[-.3, 0., -6.], drag_n=.3,
                             coefficients={"CLtot": .5}),
                 strips=[dict(strip_id=index, chord_m=.2, area_m2=.1, force_body_n=[-.15, 0., -3.],
                              force_wind_n=[-.15, 0., -3.]) for index in (1, 2)])
    dims = dict(area_m2=.2, span_m=1., chord_m=.2)
    state = dict(loads=loads, aerodynamic_input=aerodynamic, installed_propulsion=installed,
                 thrust_n=thrust, thrust_body_n=[thrust, 0., 0.], thrust_moment_body_nm=[0., boom, 0.],
                 force_body_n=[thrust-.3, 0., -6.], modeled_force_body_n=[thrust-.3, 0., -6.], moment_body_nm=[0., boom, 0.],
                 normal_residual_n=0., pitch_residual_nm=boom, axial_excess_n=thrust-.3,
                 lift_n=6., modeled_drag_n=.3, alpha_deg=0., gamma_deg=0., elevator_deg=1.,
                 profile=dict(drag_budget=dict(trefftz_induced_drag_n=.18, profile_drag_n=.12),
                              strips=[dict(profile_drag_n=.06), dict(profile_drag_n=.06)]),
                 avl=dict(reference=dict(dimensions=dims, point_geometry_m=[.2, 0., 0.]),
                          moment=dict(body_about_cg_nm=[0., 0., 0.])))
    body = b"Standard axis orientation\n1 .2 -.25 0 .2 .1 0 0 -.025 0 -.5 0 0 0 0 0\n2 .2 .25 0 .2 .1 0 0 -.025 0 -.5 0 0 0 0 0\n"
    strip_header = b"j, Xle, Yle, Zle, Chord, Area, c_cl, ai, cl_perp, cl, cd, cdv, cm_c/4, cm_LE, C.P.x/c"
    geometry = (b"STRP\nVERSION 1.0\n" + strip_header +
                b"\n1 .15 -.25 0 .2 .1 0 0 0 .5 .025 0 0 0 .25\n2 .15 .25 0 .2 .1 0 0 0 .5 .025 0 0 0 .25\n")
    return state, logical, motor, {"totals.txt": native_output(), "stability.txt": native_output(),
                                  "body.txt": body, "strips.txt": geometry}


@pytest.mark.parametrize("mode", ["off", "level"])
def test_raw_strips_and_installed_balance(mode):
    result = audit_forces(*exercise(mode))
    assert result["strips"] == 2
    assert result["max_strip_force_error_n"] == pytest.approx(0.)
    assert result["max_strip_moment_error_nm"] == pytest.approx(0.)
    assert result["thrust_n"] == (2. if mode == "level" else 0.)


def test_quarter_chord_profile_moment_and_incomplete_trim():
    state, logical, motor, raw = exercise("off")
    profile = state["profile"]
    profile.update(schema="fw-successor-profile-v2", status="complete", reference_xyz_m=logical["cg_xyz_m"],
                   condition=dict(omega_body_rad_s=[0., 0., 0.]),
                   force_body_n=[-.12, 0., 0.], moment_body_about_cg_nm=[0., .012, 0.])
    # Raise both quarter chords 10 cm, offsetting the AVL strip moment
    # about each quarter chord so that the inviscid moment stays zero.
    raw["body.txt"] = (raw["body.txt"].replace(b"25 0 .2", b"25 .1 .2")
                       .replace(b"-.5 0 0 0", b"-.5 0 -.0125 0"))
    for i, y in enumerate((-.25, .25)):
        profile["strips"][i].update(strip_id=i+1, quarter_chord_xyz_m=[.2, y, .1], section_cd=.01,
                                    force_body_n=[-.06, 0., 0.], moment_body_about_cg_nm=[0., .006, y*.06])
    state.update(moment_body_nm=[0., .012, 0.], pitch_residual_nm=.012)
    audit = audit_forces(state, logical, motor, raw)
    assert audit["pitch_residual_nm"] == pytest.approx(.012)
    assert audit["max_strip_moment_error_nm"] == pytest.approx(0.)
    state["moment_body_nm"][1] = 0.
    with pytest.raises(ValueError, match="Applied aerodynamic and thrust moment"):
        audit_forces(state, logical, motor, raw)
    profile["status"] = state["status"] = "unsupported"
    with pytest.raises(ValueError, match="Incomplete profile"):
        audit_forces(state, logical, motor, raw)
    state.update(modeled_drag_n=None, modeled_force_body_n=None, moment_body_nm=None,
                 pitch_residual_nm=None, normal_residual_n=None, axial_excess_n=None)
    assert audit_forces(state, logical, motor, raw)["pitch_residual_nm"] is None


@pytest.mark.parametrize("fault, reason", [
    ("redistributed lift", "Strip 1 body force"),
    ("propulsion recast as inviscid", "claims installed propulsion"),
    ("wrong thrust moment", "Installed thrust moment"),
    ("wrong pack power", "Battery terminal power"),
    ("wrong control volumes", "Installed thrust point"),
    ("raw state mismatched", "different points"),
    ("sideslip mismatch", "Zero-sideslip"),
    ("wrong profile loading", "profile drag and strip sum"),
])
def test_raw_audit_fails_targeted_faults(fault, reason):
    state, logical, motor, raw = exercise("level")
    if fault == "redistributed lift":
        state["loads"]["strips"][0]["force_body_n"][2] -= .2
        state["loads"]["strips"][1]["force_body_n"][2] += .2
    elif fault == "propulsion recast as inviscid":
        state["loads"]["condition"]["power_mode"] = "off"
    elif fault == "wrong thrust moment":
        state["installed_propulsion"]["thrust_moment_body_nm"][1] *= -1
    elif fault == "wrong pack power":
        state["installed_propulsion"]["power"]["pack_current_a"] = 3.
    elif fault == "wrong control volumes":
        state["installed_propulsion"]["thrust_point_geometry_m"] = [.3, 0., -.1]
    elif fault == "sideslip mismatch":
        raw["totals.txt"] = raw["stability.txt"] = native_output(Beta=1.)
    elif fault == "wrong profile loading":
        state["profile"]["strips"][0]["profile_drag_n"] = .08
    else:
        raw["stability.txt"] = native_output(CLtot=.7)
    with pytest.raises(ValueError, match=reason):
        audit_forces(state, logical, motor, raw)


def test_roll_sign_and_exact_parent_identity():
    parent, *_ = exercise("level")
    probe, logical, _, _ = exercise("off")
    probe["aileron_deg"] = -3.
    logical.update(signed_helix_target=-.05, pitch_offset_deg=1.5)
    matched = dict(attempts=[probe, dict(probe, aileron_deg=4.)], parent_state_sha256=fingerprint(parent), sign=-1,
                   helix=-.05, pitch_deg=2.5, target_cl=.5, parent_lift_n=6., required_roll_deg=-3.,
                   available_roll_range_deg=[-5., 5.], roll_residual=0., travel_margin_deg=2.)
    raw = {"commands.txt": b"a c .5\nd1 d1 2.5\nd2 d2 -3\n",
           "totals.txt": native_output(**{"pb/2V": -.05, "roll": -3.})}
    assert audit_signed(matched, {"state": parent}, logical, raw) == probe
    rounded = dict(matched, required_roll_deg=-3.000004, travel_margin_deg=1.999996)
    precise = dict(raw, **{"commands.txt": b"a c .5\nd1 d1 2.5\nd2 d2 -3.000004\n"})
    assert audit_signed(rounded, {"state": parent}, logical, precise) == probe
    with pytest.raises(ValueError, match="Exact raw command"):
        audit_signed(rounded, {"state": parent}, logical, raw)
    with pytest.raises(ValueError, match="Reported roll residual"):
        audit_signed(dict(matched, roll_residual=.002), {"state": parent}, logical, raw)
    wrong_parent = deepcopy(parent)
    wrong_parent["elevator_deg"] = 1.1
    with pytest.raises(ValueError, match="different parent"):
        audit_signed(matched, {"state": wrong_parent}, logical, raw)
    raw["totals.txt"] = native_output(**{"pb/2V": .05, "roll": -3.})
    with pytest.raises(ValueError, match="Native signed roll rate"):
        audit_signed(matched, {"state": parent}, logical, raw)


def test_object_hash_rejects_stale_bytes(tmp_path):
    objects = tmp_path / "objects"
    objects.mkdir()
    key = "a" * 64
    (objects / key).write_bytes(b"wrong artifact")
    with pytest.raises(ValueError, match="hash differs"):
        read_object(tmp_path.resolve(), key)


def test_equal_printed_roll_angles_use_unique_exact_deck():
    first = dict(state_id=1, aileron_deg=7.63508)
    later = dict(state_id=2, aileron_deg=7.63508)
    required = 7.63508248975
    state = dict(required_roll_deg=required, attempts=[first, later])
    commands = {1: required, 2: 7.635084}
    assert _roll_probe(state, command_for=lambda attempt: commands[attempt["state_id"]]) == first
    with pytest.raises(ValueError, match="unique exact native deck"):
        _roll_probe(state, command_for=lambda _: required)
