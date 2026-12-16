"""Focused identity and physical-source faults for the public DIRECT replay."""

from copy import deepcopy

import pytest

from raw import (
    attempt_row, case_row, check_native_event, check_power_binding,
    flow_point, object_name, validate_projected,
)


def events():
    serialized = dict(case_id="case-a", method="avl", operating_point=4,
                      command_sha256="a" * 64, lattice_sha256="b" * 64,
                      attempt_id="avl:5:11", work_id="case-a", pid=5, worker_pid=7, start_ticks=11)
    return [
        dict(serialized, event="native_started", sequence=1),
        dict(serialized, event="native_finished", sequence=2, status="returned", point_returned=True, returncode=0),
        dict(event="case_accounted", case_id="case-a", sequence=3, source_ids=["avl:5:11"]),
    ]


def test_native_command_and_lattice_bind_to_returned_case():
    assert check_native_event(events(), "case-a", 4, "a" * 64, "b" * 64) == "avl:5:11"


@pytest.mark.parametrize(("event", "field", "replacement", "pattern"), [
    (0, "case_id", "case-b", "unique returned attempt"),
    (1, "operating_point", 5, "unique returned attempt"),
    (1, "command_sha256", "c" * 64, "unique returned attempt"),
    (1, "lattice_sha256", "c" * 64, "unique returned attempt"),
    (1, "status", "failed", "unique returned attempt"),
    (1, "returncode", 1, "unique returned attempt"),
    (1, "start_ticks", 12, "identity changed"),
    (1, "sequence", 1, "event order"),
    (2, "source_ids", ["avl:6:12"], "outside the accounted evidence"),
])
def test_native_attempt_identity_and_completion_cannot_be_substituted(event, field, replacement, pattern):
    trace = events()
    trace[event][field] = replacement
    with pytest.raises(ValueError, match=pattern):
        check_native_event(trace, "case-a", 4, "a" * 64, "b" * 64)


def test_observation_projection_rejects_changed_compact_value():
    summary = {"id": "case-a", "phase": "cruise", "mode": "off", "condition": {"speed_m_s": 12},
               "state": {"loads": {"totals": {"lift_n": 4.5}}}}
    dense = deepcopy(summary)
    dense["state"]["loads"]["strips"] = [{"lift_n": 4.5}]
    plan = {"case_id": "case-a", "category": "cruise", "mode": "off", "condition": {"speed_m_s": 12}}
    result = {"mission_result": {"records": {"case-a": summary}}, "cases": [plan]}
    assert case_row(result, "case-a", dense) == dense
    dense["state"]["loads"]["totals"]["lift_n"] = 4.6
    with pytest.raises(ValueError, match="different observation"):
        case_row(result, "case-a", dense)


def test_native_roll_attempt_rejects_stale_signed_state():
    original = {"state_id": 17, "aileron_deg": -7.4, "condition": {"speed_ms": 8}}
    row = {"phase": "roll", "state": {"attempts": [original]}}
    assert attempt_row(row, original) == original
    with pytest.raises(ValueError, match="selected state"):
        attempt_row(row, dict(original, aileron_deg=7.4))


def test_inviscid_metadata_cannot_claim_installed_propulsion():
    installation = {"thrust_axis": [-1, 0, 0], "thrust_point_xyz_m": [.42, 0, .016]}
    fields = {"thrust_n": 1., "thrust_body_n": [1, 0, 0], "thrust_moment_body_nm": [0, -.016, 0],
              "power": {"thrust_n": 1.}, "electrical_power_w": 6.}
    state = dict(fields, mode="level", aerodynamic_input={"model": "inviscid AVL without propulsion"},
                 installed_propulsion=dict(fields, mode="level", thrust_axis_geometry=[-1, 0, 0],
                                           thrust_point_geometry_m=[.42, 0, .016]))
    check_power_binding(state, "level", installation)
    state["aerodynamic_input"]["power_mode"] = "off"
    with pytest.raises(ValueError, match="inviscid and installed"):
        check_power_binding(state, "level", installation)


def test_object_key_does_not_bind_to_a_different_address():
    key = "a" * 64
    assert object_name({"blob_index": {key: f"objects/{key}"}}, key) == f"objects/{key}"
    with pytest.raises(ValueError, match="object binding"):
        object_name({"blob_index": {key: "objects/" + "b" * 64}}, key)


def test_flow5_csv_and_projection_reject_row_swap_preserving_totals():
    raw = b"b19-full\nthick-inviscid\n\nangles\n4.5,0,0,0,12\n\nCL,CD_inviscid,CD_viscous,Cm_inviscid\n.5,.02,0,-.03\n"
    computed = flow_point(raw, 20, .3)
    assert computed == pytest.approx(dict(alpha_deg=4.5, speed_m_s=12, lift_n=10, cm=-.03,
                                          induced_drag_n=.4, pressure_pitch_nm=-.18))
    group = {"columns": ["left_m", "right_m", "lift_n", "induced_drag_n"],
             "projected_strips": [[-1, 0, 4, .1], [0, 1, 6, .3]]}
    validate_projected(group, computed)
    group["projected_strips"].reverse()
    with pytest.raises(ValueError, match="overlapping or out-of-order"):
        validate_projected(group, computed)
