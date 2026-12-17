"""Focused archive and manufactured controls for the compact thrust checker."""

from copy import deepcopy
from io import BytesIO
import json
from math import cos, radians, sin
from pathlib import Path
from subprocess import check_output
import tarfile

import pytest

from check_thrust import audit_row, corrected_row, historical_row, matched_moment
from tools.fw_m8.physics import digest, read_public_mission
from tools.fw_m8.policy import REGISTERED_LIMITS


REPO = Path(__file__).resolve().parents[6]
LEVEL = "warm-expected.cruise.pack_forward.level"
REFERENCE_SHA256 = "3a7c4ad2d733bd80b911d26c53eb48635900b196d0133b4b338063938471bd72"


@pytest.fixture(scope="module")
def public():
    path = "docs/studies/fw-integration/m7/direct/b19-client.tar.gz"
    raw = check_output(("git", "cat-file", "blob", f"27ca95cee0d2f8f5aef95abc481d0092e4b7850f:{path}"), cwd=REPO)
    digest(raw, "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837", "B19 client archive")
    with tarfile.open(fileobj=BytesIO(raw)) as archive:
        response = archive.extractfile("direct01-b19/response.json").read()
    payload = json.loads(digest(response, REFERENCE_SHA256, "B19 DIRECT response"))
    assert payload["configuration"]["id"] == "stock-direct-v1"
    return payload["mission_result"]["records"], read_public_mission()["installation"]


@pytest.mark.parametrize("key", [
    LEVEL,
    "warm-expected.launch.established.full",
    "warm-expected.cruise.pack_forward.off",
    "warm-expected.static",
])
def test_historical_receipt(public, key):
    records, installation = public
    summary = historical_row(records[key], installation)
    if key == LEVEL:
        assert summary["requested_n"] == .5235014505758804
        assert summary["delivered_n"] == .52350145057588
        # The roundoff-sized difference still distinguishes copied scalars.
        with pytest.raises(ValueError, match="published thrust scalar"):
            audit_row(records[key], installation, requested_n=summary["requested_n"])
    else:
        assert summary["requested_n"] is None


@pytest.fixture
def inclination(public):
    """One published input edit and manufactured loads at a shifted native reference."""
    records, base_installation = public
    row = deepcopy(records[LEVEL])
    state, condition = row["state"], row["condition"]
    prop = state["installed_propulsion"]
    loads, aero = state["loads"], state["loads"]["totals"]
    installation = dict(base_installation)
    inventory = json.loads((Path(__file__).resolve().parents[1] / "variants/challenges.json").read_text())
    variant = next(item for item in inventory["challenges"] if item["id"] == "b19-inclined-thrust")
    assert LEVEL in variant["states"]
    slope = radians(variant["pitch_deg"])
    mx, _, mz = installation["motor_xyz_m"]
    arm = installation["thrust_point_xyz_m"][0] - mx
    x, z = mx + arm*cos(slope), mz - arm*sin(slope)
    installation.update(thrust_axis=[-cos(slope), 0., sin(slope)], thrust_point_xyz_m=[x, 0., z])
    prop.update(thrust_axis_geometry=installation["thrust_axis"], thrust_point_geometry_m=[x, 0., z])

    delivered = state["power"]["motor_thrusts_n"][0]
    request = delivered + .005
    # Closed-form component values for the inclined centreline installation.
    alpha = radians(state["alpha_deg"])
    cx, cy, cz = condition["cg_xyz_m"]
    fx, fz = delivered*cos(slope), -delivered*sin(slope)
    pitch = -(z - cz)*fx + (x - cx)*fz
    force, torque = [fx, 0., fz], [cy*fz, pitch, -cy*fx]
    forward, upward = delivered*cos(alpha + slope), delivered*sin(alpha + slope)
    prop.update(thrust_n=delivered, thrust_body_n=force.copy(), thrust_moment_body_nm=torque.copy(),
                forward_n=forward, up_n=upward)
    state.update(thrust_n=delivered, thrust_body_n=force, thrust_moment_body_nm=torque,
                 motor_forward_n=forward, motor_up_n=upward)

    q = condition["atmosphere"]["density_kg_m3"]*condition["speed_m_s"]**2/2
    qa = q*condition["reference"]["area_m2"]
    length = condition["reference"]["chord_m"]
    weight = condition["mass_kg"]*9.80665
    assert state["gamma_deg"] == 0
    lift = weight - upward
    drag = forward
    force_x = -drag*cos(alpha) + lift*sin(alpha)
    force_z = -drag*sin(alpha) - lift*cos(alpha)
    offset = .013
    ref = [cx + offset, cy, cz]
    native_pitch = -pitch - offset*force_z + 2e-7
    coefficients = aero["coefficients"]
    coefficients.update(CXtot=force_x/qa, CYtot=0., CZtot=force_z/qa,
                        Cltot=0., Cmtot=native_pitch/(qa*length), Cntot=0.,
                        CLtot=lift/qa, CDtot=drag/qa)
    aero.update(reference_xyz_m=ref, force_body_n=[force_x, 0., force_z],
                moment_body_about_reference_nm=[0., native_pitch, 0.], lift_n=lift, drag_n=drag)
    state["avl"]["reference"]["point_geometry_m"] = ref
    state["avl"]["moment"]["body_about_cg_nm"] = [0., -pitch + 2e-7, 0.]
    state.update(force_body_n=[force_x + fx, 0., force_z + fz], lift_n=lift,
                 normal_residual_n=0., modeled_drag_n=drag, axial_excess_n=0.,
                 moment_body_nm=[torque[0], 2e-7, torque[2]], pitch_residual_nm=2e-7)
    return row, installation, request


def test_inclined_thrust_references(inclination):
    row, installation, request = inclination
    actual = audit_row(row, installation, requested_n=request)
    assert actual["requested_n"] - actual["delivered_n"] == pytest.approx(.005)
    assert actual["force_body_n"][2] < 0
    assert actual["thrust_moment_body_nm"][1] < 0
    assert actual["q_pa"] > 0


def _encode_corrected_request(state, request):
    prop = state["installed_propulsion"]
    actual_attempt = next(attempt for attempt in state["attempts"] if attempt["state_id"] == state["state_id"])
    actual_attempt["thrust_n"] = state["thrust_n"]
    for record in (state, prop, prop["power"], state["power"], actual_attempt):
        record["requested_thrust_n"] = request
    return actual_attempt


@pytest.mark.parametrize("fault", [None, "state", "power", "power_missing", "attempt", "available"])
def test_corrected_compact_adapter(inclination, fault):
    row, installation, request = inclination
    state = row["state"]
    prop = state["installed_propulsion"]
    actual_attempt = _encode_corrected_request(state, request)
    if fault == "state":
        del state["requested_thrust_n"]
    elif fault == "power":
        prop["power"]["requested_thrust_n"] = state["thrust_n"]
    elif fault == "power_missing":
        for source in (state, prop):
            del source["power"]["requested_thrust_n"]
    elif fault == "attempt":
        actual_attempt["requested_thrust_n"] = state["thrust_n"]
    elif fault == "available":
        state["available_power"]["thrust_n"] = request-.001
    if fault:
        message = {
            "state": "missing requested-thrust field",
            "power": "requested-thrust sources disagree",
            "power_missing": "missing requested-thrust field",
            "attempt": "different setpoint",
            "available": "exceeds saved availability",
        }[fault]
        with pytest.raises(ValueError, match=message):
            corrected_row(row, installation)
    else:
        assert corrected_row(row, installation)["requested_n"] == request


def test_lookup_and_publication_are_separate(inclination):
    row, installation, request = inclination
    with pytest.raises(ValueError, match="no requested thrust"):
        audit_row(row, installation, requested_n=None)
    with pytest.raises(ValueError, match="lookup tolerance"):
        audit_row(row, installation, requested_n=request+.011)
    # Leave the requested thrust valid, but apply it to both copies of the force.
    state = row["state"]
    scale = request / state["thrust_n"]
    for source in (state, state["installed_propulsion"]):
        source["thrust_body_n"] = [scale*v for v in source["thrust_body_n"]]
    with pytest.raises(ValueError, match="delivered thrust body vector"):
        audit_row(row, installation, requested_n=request)


@pytest.mark.parametrize(("fault", "message"), [
    ("channel", "single-channel delivered thrust"),
    ("vertical", "delivered thrust body vector"),
    ("motor_station", "thrust application point"),
    ("cg_moment", "delivered thrust moment about CG"),
    ("pressure", "dynamic pressure"),
    ("native_reference", "AVL moment reference"),
    ("electrical", "terminal power"),
])
def test_inclined_faults(inclination, fault, message):
    row, installation, request = inclination
    state = row["state"]
    prop = state["installed_propulsion"]
    if fault == "channel":
        for source in (state, prop):
            del source["power"]["motor_thrusts_n"]
    elif fault == "vertical":
        state["thrust_body_n"][2] *= -1
    elif fault == "motor_station":
        prop["thrust_point_geometry_m"] = installation["motor_xyz_m"]
    elif fault == "cg_moment":
        # Use the moment about the deliberately offset AVL native reference.
        offset = state["loads"]["totals"]["reference_xyz_m"][0] - row["condition"]["cg_xyz_m"][0]
        state["thrust_moment_body_nm"][1] -= offset * state["thrust_body_n"][2]
    elif fault == "pressure":
        state["loads"]["state"]["q_pa"] *= .99
    elif fault == "native_reference":
        state["loads"]["totals"]["reference_xyz_m"] = row["condition"]["cg_xyz_m"]
    elif fault == "electrical":
        for source in (state, prop):
            source["power"]["pack_voltage_v"] *= .9
    with pytest.raises(ValueError, match=message):
        audit_row(row, installation, requested_n=request)


@pytest.fixture
def attempted(inclination):
    row, installation, request = inclination
    state = row["state"]
    _encode_corrected_request(state, request)
    state.update(status="unresolved", attempted_power=state["power"], power=None, electrical_power_w=None,
                 modeled_drag_n=None, axial_excess_n=None)
    state["installed_propulsion"].update(status="attempted", electrical_equilibrium_supported=False)
    return row, installation, request


def test_attempted_state_keeps_physical_observation(attempted):
    row, installation, _ = attempted
    actual = corrected_row(row, installation)
    assert actual["applied_power_source"] == "attempted_power"
    assert actual["delivered_n"] > 0
    assert actual["axial_excess_n"] is None
    assert actual["body_moment_nm"][1] == 2e-7


def test_unresolved_steady_uses_attempt_before_maximum(public):
    records, installation = public
    row = deepcopy(records["warm-expected.launch.established.steady"])
    state = row["state"]
    prop = state["installed_propulsion"]
    requested = state["thrust_n"]
    delivered = prop["power"]["motor_thrusts_n"][0]
    state["thrust_n"] = prop["thrust_n"] = delivered
    _encode_corrected_request(state, requested)
    # Leave available power present as a separate diagnostic source.
    assert state["available_power"]["thrust_n"] > delivered
    state.update(status="unresolved", attempted_power=state["power"], power=None, electrical_power_w=None,
                 modeled_drag_n=None, axial_excess_n=None)
    prop.update(status="attempted", electrical_equilibrium_supported=False)
    actual = corrected_row(row, installation)
    assert actual["applied_power_source"] == "attempted_power"
    assert actual["requested_n"] == requested
    assert actual["delivered_n"] == delivered
    assert actual["axial_excess_n"] is None


@pytest.mark.parametrize("fault", ["stale_attempt", "skipped_release", "skipped_attempt", "ungated_availability"])
def test_applied_power_must_match_saved_source(attempted, fault):
    row, installation, _ = attempted
    state = row["state"]
    prop = state["installed_propulsion"]
    # These alternatives retain the delivered channel and all electrical products.
    different_point = dict(prop["power"], rpm=prop["power"]["rpm"] + 1.)
    if fault == "stale_attempt":
        prop["power"] = different_point
    elif fault == "skipped_release":
        state["power"] = different_point
    elif fault == "skipped_attempt":
        state.update(insufficient_thrust=True, available_power=different_point)
        prop["power"] = different_point
    elif fault == "ungated_availability":
        state.update(attempted_power=None, available_power=prop["power"])
    with pytest.raises(ValueError, match="installed power differs from saved source"):
        corrected_row(row, installation)


@pytest.mark.parametrize("fault", [None, "below_maximum", "stale_available", "wrong_attempt", "wrong_applied"])
def test_insufficient_thrust_uses_unannotated_maximum(inclination, fault):
    row, installation, _ = inclination
    state = row["state"]
    prop = state["installed_propulsion"]
    available = deepcopy(state["power"])
    request = available["thrust_n"]
    if fault == "below_maximum":
        request -= .001
    actual_attempt = _encode_corrected_request(state, request)
    state.update(status="unresolved", insufficient_thrust=True, available_power=available,
                 power=None, electrical_power_w=None)
    prop.update(status="attempted", power=deepcopy(available), electrical_equilibrium_supported=False)
    if fault == "stale_available":
        prop["power"]["rpm"] += 1.
    elif fault == "wrong_attempt":
        actual_attempt["requested_thrust_n"] -= .001
    elif fault == "wrong_applied":
        actual_attempt["thrust_n"] -= .001
    if fault:
        message = {
            "below_maximum": "setpoint differs from saved maximum",
            "stale_available": "installed power differs from saved source",
            "wrong_attempt": "different setpoint",
            "wrong_applied": "different applied thrust",
        }[fault]
        with pytest.raises(ValueError, match=message):
            corrected_row(row, installation)
    else:
        actual = corrected_row(row, installation)
        assert actual["applied_power_source"] == "available_power"
        assert actual["requested_n"] == actual["delivered_n"] == request


@pytest.mark.parametrize("omission", [None, "drag_and_axial", "axial", "request"])
def test_corrected_full_has_no_setpoint_and_retains_axial_observation(public, omission):
    records, installation = public
    row = deepcopy(records["warm-expected.launch.established.full"])
    state = row["state"]
    _encode_corrected_request(state, None)
    if omission == "drag_and_axial":
        state.update(modeled_drag_n=None, axial_excess_n=None)
    elif omission == "axial":
        del state["axial_excess_n"]
    elif omission == "request":
        del state["requested_thrust_n"]
    if omission:
        message = {
            "drag_and_axial": "supported FULL state lacks modeled drag or axial balance",
            "axial": "missing axial value for modeled drag",
            "request": "missing requested-thrust field",
        }[omission]
        with pytest.raises(ValueError, match=message):
            corrected_row(row, installation)
    else:
        actual = corrected_row(row, installation)
        assert actual["requested_n"] is None
        assert actual["applied_power_source"] == "power"
        assert actual["axial_excess_n"] is not None


@pytest.mark.parametrize(("after", "count", "status"), [
    (-2e-7, 1, "outside"),
    (0., 1, "outside"),
    (1e-7, 0, "within"),
])
def test_one_exact_sign_result_per_pitch_observation(inclination, after, count, status):
    first, installation, request = inclination
    second = deepcopy(first)
    state = second["state"]
    length = second["condition"]["reference"]["chord_m"]
    area = second["condition"]["reference"]["area_m2"]
    qa = state["loads"]["state"]["q_pa"] * area
    delta = after - state["pitch_residual_nm"]
    aero = state["loads"]["totals"]
    aero["coefficients"]["Cmtot"] += delta/(qa*length)
    aero["moment_body_about_reference_nm"][1] += delta
    state["avl"]["moment"]["body_about_cg_nm"][1] += delta
    state["moment_body_nm"][1] = state["pitch_residual_nm"] = after
    for row in (first, second):
        audit_row(row, installation, requested_n=request)
    result, crossings = matched_moment(LEVEL, first, second)
    assert crossings == count
    assert result.status == status
    assert abs(result.signed_errors[1]) < REGISTERED_LIMITS["moment"].maximum


def test_signed_zero_encoding_is_not_a_pitch_sign_change(inclination):
    first, _, _ = inclination
    second = deepcopy(first)
    for row, value in ((first, -0.), (second, 0.)):
        row["state"]["moment_body_nm"][1] = row["state"]["pitch_residual_nm"] = value
    result, crossings = matched_moment(LEVEL, first, second)
    assert (result.status, crossings) == ("within", 0)


def test_missing_moment_and_alias_disagreement_have_no_signed_zero(inclination):
    first, _, _ = inclination
    second = deepcopy(first)
    del second["state"]["moment_body_nm"]
    with pytest.raises(ValueError, match="missing or invalid body moment"):
        matched_moment(LEVEL, first, second)
    del second["state"]["pitch_residual_nm"]
    result, crossings = matched_moment(LEVEL, first, second)
    assert (result.status, crossings) == ("missing", 0)
    second = deepcopy(first)
    second["state"]["pitch_residual_nm"] = 2e-7 + 1e-20
    with pytest.raises(ValueError, match="body Y disagree"):
        matched_moment(LEVEL, first, second)
