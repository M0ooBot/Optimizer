"""Selective direct checks on the installed discrete CG grid."""

from math import cos, isfinite, radians, sin

import numpy as np

from .fw_successor_avl import transfer_body_moment
from .fw_successor_direct import ANGLE_LIMIT_DEG, GRAVITY
from .fw_successor_mission_roll import coefficients
from .mvp_fw_checks import pitch_trim_check, static_margin_check
from .mvp_fw_screen import _normalized_margin


PITCH_ERROR_DEG = .25
STATIC_MARGIN_ERROR = .005
MAX_ANGLE_CHANGE_DEG = 2.
DIRECT_EXECUTIONS = ("dispatched", "reused")


def _rows(roster):
    return sorted((row for row in roster if row["phase"] == "grid" and not row["dispatch_gap"]),
                  key=lambda row: (row["condition"]["cg_xyz_m"][0], row["id"]))


def _comparable(source, target):
    # Native and profile bindings are already enforced by the mission runner.
    return (source["mode"] == "off"
            and source["execution"] in DIRECT_EXECUTIONS
            and all(source["condition"].get(key) == target["condition"].get(key)
                    for key in ("speed_m_s", "mass_kg", "atmosphere", "day", "mass_case")))


def _local(row, source):
    state = source["state"]
    if state.get("status") != "supported" or state.get("aero_status", "supported") != "supported":
        raise ValueError("Direct aerodynamic reference lacks normal or pitch equilibrium")
    target = row["condition"]
    old, new = source["condition"]["cg_xyz_m"], target["cg_xyz_m"]
    dimensions = state["avl"]["reference"]["dimensions"]
    qs = state["loads"]["state"]["q_pa"] * dimensions["area_m2"]
    qsc = qs * dimensions["chord_m"]
    totals = state["loads"]["totals"]
    force = totals["force_body_n"]
    d = coefficients(state)
    alpha, pitch = state["alpha_deg"], state["elevator_deg"]
    c, s = cos(radians(alpha)), sin(radians(alpha))
    # Body-axis force slope includes rotation of the existing wind-axis loads.
    lift, drag = totals["lift_n"], totals["drag_n"]
    lift_alpha = qs * d["CLa"]
    drag_alpha = qs * d.get("CDa", 0.)
    force_alpha = [lift_alpha*s + lift*c - drag_alpha*c + drag*s, 0.,
                   -lift_alpha*c + lift*s - drag_alpha*s - drag*c]
    lift_pitch = qs * d["CLd01"]
    drag_pitch = qs * d.get("CDd01", 0.)
    force_pitch = [lift_pitch*s - drag_pitch*c, 0., -lift_pitch*c - drag_pitch*s]
    cma = transfer_body_moment([0., qsc * d["Cma"], 0.], force_alpha, old, new)[1] / qsc
    cm_pitch = transfer_body_moment([0., qsc * d["Cmd01"], 0.], force_pitch, old, new)[1] / qsc
    moment = transfer_body_moment(state["avl"]["moment"]["body_about_cg_nm"], force, old, new)
    change = np.linalg.solve([[radians(lift_alpha), lift_pitch], [radians(qsc*cma), qsc*cm_pitch]],
                             [lift - target["mass_kg"] * GRAVITY, moment[1]])
    alpha, pitch = float(alpha-change[0]), float(pitch-change[1])
    if (not all(map(isfinite, (alpha, pitch, cma, *change))) or d["CLa"] <= 0
            or max(abs(alpha), abs(pitch)) > ANGLE_LIMIT_DEG or max(abs(change)) > MAX_ANGLE_CHANGE_DEG):
        raise ValueError("Station lies outside local retrim bounds")
    return dict(source_case=source["id"], alpha_deg=alpha, elevator_deg=pitch, static_margin=-cma/d["CLa"],
                transferred_moment_nm=moment)


def _checks(margin, pitch, quantities, travel):
    return {
        "W2": static_margin_check({"static_margin": margin}, quantities["static_margin_window"],
                                  avl_authoritative=True),
        "W3": pitch_trim_check({"deflection_deg": pitch}, quantities["pitch_trim_throw"], travel,
                               avl_authoritative=True),
    }


def _score(checks):
    if not all(checks.get(name, {}).get("evidence_resolved") for name in ("W2", "W3")):
        return None
    values = [_normalized_margin(checks[name]) for name in ("W2", "W3")]
    return None if None in values else min(values)


def _estimate(row, records, quantities, travel):
    condition = row["condition"]
    output = dict(status="unsupported", cg_xyz_m=condition.get("cg_xyz_m"), placement=condition.get("placement"),
                  direct=True)
    if row["dispatch_gap"]:
        return dict(output, reason=row["dispatch_gap"])
    try:
        cg = condition["cg_xyz_m"]
        sources = sorted((source for source in records.values() if _comparable(source, row)
                          and source["state"].get("status") == "supported" and source["id"] != row["id"]),
                         key=lambda source: np.linalg.norm(np.subtract(cg, source["condition"]["cg_xyz_m"])))
        local = []
        for source in sources[:3]:
            try:
                local.append(_local(row, source))
            except (AttributeError, KeyError, TypeError, ValueError, np.linalg.LinAlgError):
                continue
        if not local:
            return dict(output, reason="Compatible local direct solution unavailable")
        margin, pitch = local[0]["static_margin"], local[0]["elevator_deg"]
        checks = _checks(margin, pitch, quantities, travel)
        pitch_error = PITCH_ERROR_DEG + max(abs(sample["elevator_deg"]-pitch) for sample in local)
        margin_error = STATIC_MARGIN_ERROR + max(abs(sample["static_margin"]-margin) for sample in local)
        scores = [_score(_checks(m, p, quantities, travel))
                  for m in (margin-margin_error, margin, margin+margin_error)
                  for p in (pitch-pitch_error, pitch, pitch+pitch_error)]
        if any(score is None for score in scores):
            return dict(output, reason="Declared margin scales unavailable")
        # Score can be greatest at the centre of each required range.
        best_margin = min(max(sum(checks["W2"]["required_range"])/2, margin-margin_error), margin+margin_error)
        best_pitch = min(max(sum(checks["W3"]["required_range_deg"])/2, pitch-pitch_error), pitch+pitch_error)
        upper = _score(_checks(best_margin, best_pitch, quantities, travel))
        ambiguous = (checks["W2"]["status"] == "open" or checks["W3"]["status"] == "open") or any(
            abs(checks[key][edge]) <= error
            for key, error in (("W2", margin_error), ("W3", pitch_error))
            for edge in ("worst_margin", "best_margin")
        )
        return dict(output, status="estimated", **local[0], checks=checks, references=local,
                    pitch_error_deg=pitch_error, static_margin_error=margin_error,
                    score=_score(checks), lower_score=min(scores), upper_score=upper, ambiguous=ambiguous)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        return dict(output, reason=f"Local grid inputs unavailable: {error}")


def _disagrees(record):
    estimate = record.get("reduction_estimate") or record["state"].get("reduction_estimate") or {}
    if estimate.get("status") != "estimated":
        return False
    checks = record.get("checks", {})
    pitch = checks.get("W3", {}).get("deflection_deg")
    margin = checks.get("W2", {}).get("static_margin")
    return (pitch is None or margin is None
            or abs(pitch-estimate["elevator_deg"]) > estimate["pitch_error_deg"]
            or abs(margin-estimate["static_margin"]) > estimate["static_margin_error"])


def _schedule(roster, records, quantities, travel):
    rows = _rows(roster)
    estimates = {row["id"]: _estimate(row, records, quantities, travel)
                 for row in rows if row["id"] not in records}
    if not rows:
        return estimates, {}
    ids = [row["id"] for row in rows]
    direct = {key: "grid endpoint" for key in (ids[0], ids[-1]) if key in estimates}
    direct_rows = [records[key] for key in ids if key in records and records[key]["execution"] in DIRECT_EXECUTIONS]
    passes = [_score(record["checks"]) for record in direct_rows
              if all(record["checks"].get(name, {}).get("assessment") == "pass" for name in ("W2", "W3"))]
    floor = max((score for score in passes if score is not None), default=None)
    candidates = [key for key in ids[1:-1] if key in estimates and estimates[key]["status"] == "estimated"]
    checked_interior = any(record["id"] in ids[1:-1] for record in direct_rows)
    if candidates and not checked_interior:
        proposed = max(candidates, key=lambda key: estimates[key]["score"])
        direct.setdefault(proposed, "distinct proposed interior station")
    midpoint = ids[len(ids)//2]
    if len(ids) > 2 and midpoint in estimates:
        direct.setdefault(midpoint, "interior validation station")
    withdraw = any(_disagrees(record) for record in direct_rows)
    for key, estimate in estimates.items():
        if withdraw:
            estimate.update(status="withdrawn", reason="Direct check exceeded the local model error allowance")
            direct.setdefault(key, "check after model disagreement")
        elif estimate["status"] != "estimated":
            direct.setdefault(key, "local estimate unsupported")
        elif estimate["ambiguous"]:
            direct.setdefault(key, "ambiguous signed margin")
        elif floor is None or estimate["upper_score"] >= floor:
            direct.setdefault(key, "possible replacement or governing interior reversal")
    return estimates, direct


def select_grid_row(pending, roster, records, evaluator, quantities, travel, guards):
    """Reassess priorities against the direct evidence after each selected check."""
    estimates, direct = _schedule(roster, records, quantities, travel)
    pending = {row["id"]: row for row in pending}
    scheduled = [key for key in direct if key in pending]
    if scheduled:
        tier = {"grid endpoint": 0, "distinct proposed interior station": 1, "interior validation station": 1}
        key = min(scheduled, key=lambda key: (tier.get(direct[key], 2), -estimates[key].get("score", -1e9)))
        return pending[key]
    return next(iter(pending.values()))


def estimate_grid(row, roster, all_records, evaluator, quantities, travel, guards):
    estimates, direct = _schedule(roster, all_records, quantities, travel)
    key = row["id"]
    entry = estimates.get(key) or _estimate(row, all_records, quantities, travel)
    reason = direct.get(key, entry.get("reason") if row["dispatch_gap"] else None)
    return dict(entry, direct=reason is not None,
                direct_reason=reason or "Lower estimated headroom than a directly supported station")
