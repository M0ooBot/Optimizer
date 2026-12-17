"""Executable public M8 recovery controls. No candidate or solver is launched."""

from copy import deepcopy
from functools import cache
from io import BytesIO
import json
from math import cos, fsum, radians, sin
from pathlib import Path
import sys
import tarfile

M8 = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(M8.parents[3]))
sys.path.insert(0, str(M8 / "timed"))
sys.path.insert(0, str(M8 / "direct"))

from decisions import audit as audit_b19
from decisions import check_longitudinal, load_public as load_b19
from b06_decisions import interval, roll_case
from b06_physics import ANCESTOR, DIRECT, KEY, checked_blob, diagnose_critical, source
from tools.fw_m3_balance_audit import Checks, run_roll_basis
from tools.fw_m8.physics import (
    bare_capture, check_bare_deck, check_native_capture, close, digest, moment_at, require,
)
from tools.fw_m8.policy import REGISTERED_LIMITS, compare_registered_numerics, registered_rule
from tools.fw_m8.scoring import (
    Axes, Band, DecisionKey, ExpectedDecision, GroupKey, MetricKey, MetricValue, RawDecision,
    Rule, SurfaceTravel, check_verdicts, compare_arms, compare_numerics, differential_limit,
    score_decisions, signed_roll_reserve,
)


B06_ARCHIVE_SHA = "5462ba8f03e6afc0deb65c2a5bc0bc22f36b943b107d675b3871816d8b2dcb0c"
W5 = "W5.travel"
ROLL_RULES = {W5: registered_rule(W5, Rule("deg", 0))}
INITIAL_MINUS = GroupKey(W5, (("speed", ("initial", 8)), ("sign", -1)))
NEAR_TIE = DecisionKey(W5, "warm-expected.launch.initial.level.roll.minus.low")
MOMENT = MetricKey(KEY, "moment")


@cache
def load_b06():
    raw = checked_blob(DIRECT, B06_ARCHIVE_SHA)
    with tarfile.open(fileobj=BytesIO(raw)) as archive:
        receipt = json.load(archive.extractfile("direct02-b06/receipt.json"))
        content = archive.extractfile("direct02-b06/response.json").read()
    return json.loads(digest(content, receipt["response_sha256"], "B06 DIRECT response"))


def reconstructed_roll_margin(state, pitch, cap, stops):
    """Recreate the observed failed bracket or empty-interval margin for ranking."""
    lower, upper = interval(stops, pitch, cap)
    if lower > upper:
        return upper - lower

    probes = [(attempt["loads"]["totals"]["coefficients"], attempt["avl"]["stability"]["coefficients"])
              for attempt in state["attempts"]]
    coefficients, stability = next((coefficients, stability) for coefficients, stability in probes
                                   if coefficients["roll"] == 0)
    angle = radians(coefficients["Alpha"])
    slope = cos(angle) * stability["Cld02"] - sin(angle) * stability["Cnd02"]
    endpoint_residuals = [min(probes, key=lambda probe: abs(probe[0]["roll"] - stop))[0]["Cltot"]
                          for stop in (lower, upper)]
    return -min(map(abs, endpoint_residuals)) / abs(slope)


def reconstruct_b06_roll(response, mission, roles):
    """Check compact probe arithmetic before projecting the full independent roll roster."""
    result = response["mission_result"]
    records, report = result["records"], result["report"]
    planned = {case_id: role for case_id, role in roles.items() if role.phase == "roll"}
    require(planned.keys() == {key for key, row in records.items() if row["phase"] == "roll"},
            "B06 signed roster differs from declared roles")
    stops = mission["signed_control_stops_deg"]
    band, = {role.pitch_offset_deg for role in planned.values() if role.pitch_offset_deg > 0}
    helix, = {abs(role.helix_target) for role in planned.values()}
    archived_quantities = response["mission"]["quantities"]
    close(archived_quantities["pitch_trim_throw"]["pitch_trim_band"], band, "B06 declared pitch band")
    close(archived_quantities["helix_angle"]["wingtip_helix_min"], helix, "B06 declared helix target")
    quantities = {"pitch_trim_throw": {"pitch_trim_band": band}, "helix_angle": {"wingtip_helix_min": helix}}
    checks = Checks()
    _, _, cap = run_roll_basis(checks, report, quantities, records, stops)
    require(not checks.issues, f"B06 roll mixing or common travel {checks.issues}")
    support = {row["case_id"]: row["support"] for row in response["cases"]}
    expected, raw, verdicts = [], {}, {}
    for case_id, role in planned.items():
        key = DecisionKey(W5, case_id)
        axes = Axes(role.role_id, role.speed_m_s, role.parent_id, role.pitch_offset_deg, role.sign)
        expected.append(ExpectedDecision(key, axes))
        row = records[case_id]
        parent = records[role.parent_id]
        require(row["condition"]["speed_m_s"] == role.speed_m_s and row["sign"] == role.sign
                and support[case_id] == "direct", f"{case_id} signed setting or direct role")
        plan = {"condition": {"signed_helix_target": role.helix_target, "pitch_offset_deg": role.pitch_offset_deg},
                "depends_on": [role.parent_id]}
        roll_case(case_id, row, parent, plan, support[case_id], cap, stops)
        pitch = parent["state"]["elevator_deg"] + role.pitch_offset_deg
        margin = reconstructed_roll_margin(row["state"], pitch, cap, stops)
        raw[key] = RawDecision("direct", Band.point(margin), "deg")
        verdicts[key] = row["state"]["assessment"]
    return expected, raw, verdicts


def published_b06_governors(w5, expected, score):
    speed_roles = {(item.axes.speed_m_s, item.axes.speed_role) for item in expected}
    roles_by_speed = dict(speed_roles)
    require(len(roles_by_speed) == len(speed_roles),
            "archived B06 summary cannot identify duplicate speed roles")
    governors = {}
    for row in w5["signed_governors"]:
        speed = row["speed_m_s"]
        group = GroupKey(W5, (("speed", (roles_by_speed[speed], speed)), ("sign", row["sign"])))
        require(group not in governors, "duplicate B06 published governor group")
        reported = row["governing"]
        key = DecisionKey(W5, reported["case_id"])
        require(key in score.rows, f"{group} B06 unknown signed governor")
        close(reported["margin_deg"], score.rows[key].margins.nominal, f"{group} B06 signed governor margin")
        require(reported["assessment"] == score.rows[key].verdict, f"{group} B06 signed governor assessment")
        governors[group] = key

    case_id, margin = w5["governing_direct_setting"]
    limiting = score.rankings[GroupKey(W5)].order[0]
    require(case_id == limiting.case_id, "B06 controlling direct setting")
    close(margin, score.rows[limiting].margins.nominal, "B06 controlling direct margin")
    return governors


def compare_roll_controls(response, mission, roles):
    expected, raw, verdicts = reconstruct_b06_roll(response, mission, roles)
    truth = score_decisions(expected, raw, ROLL_RULES)
    summary = response["mission_result"]["report"]["requirements"]["W5"]
    reports = published_b06_governors(summary, expected, truth)
    groups = tuple(group for group in truth.rankings if tuple(name for name, _ in group.coordinates) == ("speed", "sign"))
    baseline = compare_arms(truth, truth, reports, reports, groups, verdicts, verdicts)
    require(not baseline.findings, f"B06 unmodified roll replay {baseline.findings}")

    rank = truth.rankings[INITIAL_MINUS]
    winner = rank.order[0]
    require(NEAR_TIE in rank.ties and winner != NEAR_TIE and raw[NEAR_TIE].support == "direct",
            "B06 measured near-tie witness is missing")
    wrong_reports = reports | {INITIAL_MINUS: NEAR_TIE}
    wrong = compare_arms(truth, truth, wrong_reports, wrong_reports, groups, verdicts, verdicts)
    wrong_codes = sorted({finding.code for finding in wrong.findings})
    require(wrong_codes == ["candidate.wrong_governor", "changed_reported_governor", "direct.wrong_governor"],
            f"shared wrong winner escaped independent scoring {wrong.findings}")

    omitted = score_decisions(expected, {key: row for key, row in raw.items() if key != NEAR_TIE}, ROLL_RULES)
    loss = compare_arms(truth, omitted, reports, reports, groups, verdicts, verdicts)
    loss_codes = sorted({finding.code for finding in loss.findings if finding.item == NEAR_TIE})
    require(NEAR_TIE in truth.rankings[INITIAL_MINUS].ties and NEAR_TIE not in omitted.rankings[INITIAL_MINUS].ties
            and omitted.rankings[INITIAL_MINUS].order[0] == winner
            and {"candidate.missing_decision", "lost_direct_support", "unchecked_direct_critical_case"} <= set(loss_codes),
            f"missing near-tie support escaped full-roster check {loss.findings}")
    return {
        "roll_rows": len(expected), "signed_speed_groups": len(groups),
        "winner": winner.case_id, "near_tie": NEAR_TIE.case_id,
        "winner_margin_deg": raw[winner].measurement.nominal,
        "near_tie_margin_deg": raw[NEAR_TIE].measurement.nominal,
        "investigation_band_deg": ROLL_RULES[W5].tie_band,
        "shared_wrong_winner_findings": wrong_codes, "omitted_support_findings": loss_codes,
    }


def require_rejection(check, reason):
    """Pass a fault only if the expected independent check rejected it."""
    try:
        check()
    except ValueError as error:
        require(reason in str(error), f"wrong rejection for {reason}: {error}")
        return reason
    raise ValueError(f"fault was accepted: {reason}")


def pitch_control(records, model, mission, limits):
    original = records[KEY]
    require(check_longitudinal({KEY: original}, mission["installation"], limits, model)
            == {"installed": 1, "compact_aero": 1}, "B06 conditional observation was never reconstructed")

    def diagnose(row):
        return diagnose_critical(row, records[ANCESTOR], "d", limits["pitch_trim_throw"],
                                 mission["signed_control_stops_deg"])

    baseline = diagnose(original)
    changed = deepcopy(original)
    w3 = changed["checks"]["W3"]
    w3.update(assessment="unresolved", status="unresolved", provisional_status="unresolved",
              reason="Qualified powered trim unavailable", evidence_resolved=False, conditional=False)
    for key in ("margin", "expected_margin", "worst_margin", "best_margin", "deflection_deg"):
        del w3[key]
    require(changed["state"] == original["state"] and changed["state"]["status"] == "unresolved",
            "conditional W3 fault altered the raw point or powered case disposition")
    rejection = require_rejection(lambda: diagnose(changed), "critical conditional W3 failure")
    return {"W3": baseline["W3"], "pitch_deg": baseline["pitch_deg"], "worst_margin_deg": baseline["W3_worst_margin_deg"],
            "supported_strips": baseline["profile_strips"], "lost_conditional_failure": rejection}


def moment_observation(state):
    moment = state.get("moment_body_nm")
    if moment is None:
        return {}
    require(len(moment) == 3 and moment[1] == state["pitch_residual_nm"],
            "pitch residual and body Y must identify one signed observation")
    return {MOMENT: MetricValue(tuple(moment), "N m", "body about installed CG", "aerodynamic plus thrust moment")}


def moment_controls(row, installation):
    state, condition = row["state"], row["condition"]
    totals = state["loads"]["totals"]
    ref = condition["reference"]
    scale = 0.5 * condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"] ** 2 * ref["area_m2"]
    coeff = totals["coefficients"]
    aero_force = tuple(scale * coeff[name] for name in ("CXtot", "CYtot", "CZtot"))
    aero = tuple(scale * ref[length] * coeff[name] for length, name in (
        ("span_m", "Cltot"), ("chord_m", "Cmtot"), ("span_m", "Cntot")))
    cg = condition["cg_xyz_m"]
    aero = moment_at(aero, aero_force, totals["reference_xyz_m"], cg)
    thrust = tuple(sign * axis * state["thrust_n"] for sign, axis in zip(
        (-1, 1, -1), installation["thrust_axis"], strict=True))
    thrust_moment = moment_at((0, 0, 0), thrust, installation["thrust_point_xyz_m"], cg)
    assembled = tuple(a + b for a, b in zip(aero, thrust_moment, strict=True))

    observed = moment_observation(state)
    for axis, (saved, expected) in enumerate(zip(observed[MOMENT].value, assembled, strict=True)):
        close(saved, expected, f"B06 reconstructed moment component {axis}")
    altered = deepcopy(state)
    altered["pitch_residual_nm"] *= -1
    altered["moment_body_nm"][1] *= -1
    reversed_moment = moment_observation(altered)
    signed, = compare_registered_numerics([MOMENT], observed, reversed_moment)
    magnitudes_only, = compare_numerics([MOMENT], observed, reversed_moment)
    missing = dict(state)
    del missing["moment_body_nm"]
    omitted, = compare_registered_numerics([MOMENT], observed, moment_observation(missing))
    require(signed.status == "outside" and magnitudes_only.status == "within"
            and omitted.status == "missing" and signed.signed_errors[0] == signed.signed_errors[2] == 0,
            "vector absence or signed residual fault escaped the registered comparison")
    return {"body_y_before_nm": observed[MOMENT].value[1], "body_y_after_nm": reversed_moment[MOMENT].value[1],
            "difference_nm": signed.signed_errors[1], "magnitude_ceiling_nm": REGISTERED_LIMITS["moment"].maximum,
            "magnitude_only_status": magnitudes_only.status, "sign_reversal_status": signed.status,
            "missing_vector_status": omitted.status, "distinct_injected_sign_crossings": 1}


def bare_b19_controls():
    artifacts, record = bare_capture()
    geometry, captured = record["geometry"], record["loads"]
    reference = geometry["reference_dimensions"]
    condition = geometry["condition"]
    dimensions = tuple(reference[field] for field in ("area_m2", "chord_m", "span_m"))

    def native(loads):
        return check_native_capture(artifacts, loads, dimensions, (0, 0, 0),
                                    density=condition["density_kg_m3"], speed=condition["speed_ms"])

    baseline = native(captured)
    check_bare_deck(artifacts["airplane.avl"], geometry)
    changed = deepcopy(geometry)
    changed["surfaces"][0]["sections"][3]["twist_deg"] += 0.5
    stale = require_rejection(lambda: check_bare_deck(artifacts["airplane.avl"], changed), "deck section")

    swapped = deepcopy(captured)
    first, second = swapped["strips"][130:132]
    for field in ("force_body_n", "force_wind_n"):
        require(first[field] != second[field], "strip swap must change both addressed forces")
        first[field], second[field] = second[field], first[field]
        before = tuple(map(fsum, zip(*(row[field] for row in captured["strips"]), strict=True)))
        after = tuple(map(fsum, zip(*(row[field] for row in swapped["strips"]), strict=True)))
        require(before == after, f"strip swap changed integrated {field}")
    swap = require_rejection(lambda: native(swapped), "saved body force")
    reordered = deepcopy(captured)
    reordered["strips"].reverse()
    require(native(reordered) == baseline, "identity-preserving strip reordering is valid")
    return {"native_strips": baseline["strip_count"], "swapped_strip_ids": [first["strip_id"], second["strip_id"]],
            "swapped_loads": swap, "same_size_stale_geometry": stale, "intact_reordering_accepted": True}


def asymmetric_negative_control():
    """Accept a deliberately asymmetric signed publication and falsify a forced mirror."""
    surfaces = (SurfaceTravel("left", 4, -13, 14, -1), SurfaceTravel("right", 4, -11, 12, 1))
    expected, raw, published = [], {}, {}
    context = {}
    for sign, stated_margin, stated_verdict in ((-1, 0.5, "pass"), (1, -0.5, "fail")):
        sign_id = "negative" if sign < 0 else "positive"
        key = DecisionKey(W5, f"asymmetric.{sign_id}")
        expected.append(ExpectedDecision(key, Axes("initial", 8, "asymmetric", 0, sign)))
        local = differential_limit(surfaces, sign)
        required = sign * 8.5
        margin = signed_roll_reserve(required, local.command_deg, 9)
        close(margin, stated_margin, f"{sign_id} signed independent margin")
        raw[key] = RawDecision("direct", Band.point(margin), "deg")
        published[key] = stated_verdict
        context[sign_id] = {"binding_surface": local.surface_id, "binding_edge": local.edge,
                            "local_limit_deg": local.command_deg, "command_deg": required,
                            "margin_deg": margin, "verdict": stated_verdict}
    score = score_decisions(expected, raw, ROLL_RULES)
    require(not score.findings and not check_verdicts(score, published),
            "valid sign-dependent authority was falsely rejected")
    mirrored = check_verdicts(score, {key: "pass" for key in published})
    require({finding.code for finding in mirrored} == {"missed_failure", "unsupported_pass"},
            "forced symmetry hid the positive stop failure")
    return {"accepted": True, "signed_results": context, "forced_mirror_findings": sorted(f.code for f in mirrored)}


def run():
    b06 = load_b06()
    _, model, mission, roles, limits = source()
    records = b06["mission_result"]["records"]
    b19 = audit_b19(*load_b19())
    return {
        "b19_compact_baseline": {"cases_bound": b19["cases_bound"], "physics": b19["physics"],
                                 "W6": b19["stability"]["W6"]["governor"], "W12": b19["stability"]["W12"]["governor"]},
        "b06_roll": compare_roll_controls(b06, mission, roles),
        "b06_pitch": pitch_control(records, model, mission, limits),
        "b06_moment": moment_controls(records[KEY], mission["installation"]),
        "b19_native": bare_b19_controls(),
        "asymmetric_negative_control": asymmetric_negative_control(),
        "solver_dispatches": 0,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True, allow_nan=False))
