"""Optional M4 dispatch decisions for a bound mission request."""

from dataclasses import dataclass
from math import cos, degrees, isfinite, radians, sin

from .fw_successor_direct import NORMAL_TOL_N, PITCH_TOL_NM
from .fw_successor_mission_roll import coefficients
from .mvp_fw_checks import roll_settings


SWITCHES = frozenset({"variations", "roll", "grid", "powered"})
ROLL_COMMAND_BAND_DEG = .25
ROLL_RECOVERY_METHOD = "signed-parent-recovery-v2"


@dataclass(frozen=True)
class MissionReduction:
    switches: frozenset
    mission_sha256: str
    prior_identity: str | None
    read_case: object = None
    previous_roll_common_deg: float | None = None


def build_reduction(switches, mission, *, prior=None, read_case=None, previous_roll_common_deg=None):
    """Bind the experimental choices and any earlier wave of the same request."""
    from .fw_successor_mission import fingerprint

    switches = frozenset(switches)
    if unknown := switches - SWITCHES:
        raise ValueError(f"Unknown mission reduction switches: {sorted(unknown)}")
    if previous_roll_common_deg is not None and (
        "roll" not in switches or not _finite(previous_roll_common_deg) or previous_roll_common_deg < 0
    ):
        raise ValueError("Previous common roll travel requires the roll switch and a nonnegative limit")
    return MissionReduction(switches, fingerprint(mission), prior["identity"] if prior is not None else None,
                            read_case, previous_roll_common_deg)


def _finite(value):
    return type(value) in (int, float) and isfinite(value)


def estimate_roll(row, parent, travel, band, target, common, *, recover=False):
    """Linear, matched-lift demand using the parent trim's AVL derivatives."""
    if not parent:
        return dict(status="unsupported", reason="Launch trim unavailable")
    pitch, alpha = parent.get("elevator_deg"), parent.get("alpha_deg")
    if (not travel or not all(map(_finite, (pitch, alpha, band, target, common)))
            or band < 0 or common < 0 or not 0 < target < .10):
        return dict(status="unsupported", reason="Signed travel, helix or parent attitude unavailable")
    index = {"low": 0, "nominal": 2, "high": 4}[row["edge"]] + (row["sign"] == 1)
    offset, pitch, helix, low, high = roll_settings(
        {"deflection_deg": pitch}, {"wingtip_helix_min": target}, travel, band, full_roll=common
    )[index]
    _, _, _, raw_low, raw_high = roll_settings(
        {"deflection_deg": parent["elevator_deg"]}, {"wingtip_helix_min": target}, travel, band
    )[index]
    estimate = dict(band_offset_deg=offset, pitch_deg=pitch, helix=helix,
                    available_roll_range_deg=[low, high], diagnostic_common_roll_deg=common,
                    local_roll_range_deg=[raw_low, raw_high])
    if recover and low > high:
        return dict(estimate, status="unsupported", reason="No signed differential travel interval at this pitch")
    for name, tolerance in (("normal_residual_n", NORMAL_TOL_N), ("pitch_residual_nm", PITCH_TOL_NM)):
        value = parent.get(name)
        if not _finite(value) or abs(value) > tolerance:
            return dict(estimate, status="unsupported", reason="Parent equilibrium unavailable")
    d = coefficients(parent)
    terms = [d.get(name) for name in ("Clp", "Cnp", "Clr", "Cnr", "Cld02", "Cnd02")]
    if not all(map(_finite, terms)):
        return dict(estimate, status="unsupported", reason="Roll damping or control derivatives unavailable")
    if offset:
        cla, cl_pitch = d.get("CLa"), d.get("CLd01")
        if not _finite(cla) or cla <= 0 or not _finite(cl_pitch):
            return dict(estimate, status="unsupported", reason="Matched-lift pitch derivative unavailable")
        alpha -= degrees(offset * cl_pitch / cla)
    clp, cnp, clr, cnr, cl_delta, cn_delta = terms
    c, s = cos(radians(alpha)), sin(radians(alpha))
    damping = c * (c * clp - s * clr) - s * (c * cnp - s * cnr)
    effectiveness = c * cl_delta - s * cn_delta
    if damping >= 0. or abs(effectiveness) < 1e-8:
        return dict(estimate, status="unsupported", reason="Restoring damping or signed control unresolved")
    command = -helix * damping / effectiveness
    return dict(estimate, status="estimated", alpha_deg=alpha, required_roll_deg=command,
                travel_margin_deg=min(command-low, high-command, high-low),
                local_travel_margin_deg=min(command-raw_low, raw_high-command, raw_high-raw_low),
                command_band_deg=ROLL_COMMAND_BAND_DEG)


def _recovery_order(groups, estimates, records, rows, common, authority):
    """Prioritize outstanding signed checks. Forecasts cannot rule out a competitor."""
    ranked = []
    for parents in groups.values():
        settled, pending = [], []
        for key, in parents.values():
            row = rows[key]
            if row.get("dispatch_gap"):
                continue
            saved = records.get(key)
            state = saved["state"] if saved is not None else {}
            parent_hash = records.get(row["parent"], {}).get("observation_hashes", {}).get("full")
            if (saved is None or saved["execution"] != "dispatched" or parent_hash is None
                    or state.get("parent_state_sha256") != parent_hash
                    or state.get("diagnostic_common_roll_deg") != common
                    or state.get("authority_basis") != authority):
                pending.append(key)
                continue
            margin = state.get("travel_margin_deg")
            if (saved["counts"].get("direct_evaluations", 0)
                    and state.get("assessment") in ("pass", "marginal", "fail") and _finite(margin)):
                settled.append(margin)
        forecast_minimum = min(
            (estimates[key]["travel_margin_deg"] for key in pending if estimates[key]["status"] == "estimated"),
            default=float("inf"),
        )
        benchmark = min(settled, default=forecast_minimum)
        for key in pending:
            entry = estimates[key]
            if entry.get("reason") == "No signed differential travel interval at this pitch":
                ranked.append((0, 0., key, "Signed travel precheck required"))
            elif entry["status"] != "estimated":
                ranked.append((1, 0., key, "Signed estimate unavailable"))
            else:
                margin = entry["travel_margin_deg"]
                if margin <= 0.:
                    ranked.append((2, margin, key, "Forecast signed travel failure requires direct verification"))
                elif margin <= benchmark + ROLL_COMMAND_BAND_DEG:
                    ranked.append((3, margin, key, "Limiting or near-tied signed forecast requires direct verification"))
                else:
                    ranked.append((4, margin, key, "Signed forecast cannot rule out a limiting case"))
    return {key: reason for _, _, key, reason in sorted(ranked)}


def roll_schedule(roster, records, travel, band, target, common, *,
                  previous_common=None, signed=False, recover=False, authority=None):
    """Select direct work for the historical and signed experimental schedules."""
    estimates, groups, rows = {}, {}, {}
    for row in roster:
        if row["phase"] != "roll":
            continue
        parent = records.get(row["parent"], {}).get("state")
        key = row["id"]
        rows[key] = row
        if recover:
            estimates[key] = estimate_roll(row, parent, travel, band, target, common, recover=True)
        else:
            estimates[key] = estimate_roll(row, parent, travel, band, target, common)
        speed = row["condition"]["speed_m_s"]
        group = (speed, row["sign"], row["edge"]) if signed or recover else speed
        groups.setdefault(group, {}).setdefault(row["parent"], []).append(key)
    if recover:
        return estimates, _recovery_order(groups, estimates, records, rows, common, authority)
    selected = {}
    for parents in groups.values():
        if signed:
            available = []
            for key, in parents.values():
                entry = estimates[key]
                if entry["status"] == "estimated":
                    available.append(key)
                else:
                    selected[key] = "Signed estimate unavailable"
            if available:
                margin = min(estimates[key]["travel_margin_deg"] for key in available)
                for key in available:
                    if estimates[key]["travel_margin_deg"] <= margin + ROLL_COMMAND_BAND_DEG:
                        selected[key] = "Limiting or near-tied launch trim for this speed, sign and pitch setting"
            continue

        def rank(keys):
            rows = [estimates[key] for key in keys]
            calculable = [entry for entry in rows if entry["status"] == "estimated"]
            if not calculable:
                return float("inf"), float("inf")
            return (min(entry["travel_margin_deg"] for entry in calculable),
                    min(entry["local_travel_margin_deg"] for entry in calculable))

        for key in min(parents.values(), key=rank):
            selected[key] = "limiting launch trim at this speed"
    if previous_common is not None and common is not None and common < previous_common:
        for row in roster:
            if row["id"] not in estimates:
                continue
            entry = estimates[row["id"]]
            parent = records.get(row["parent"], {}).get("state")
            old = estimate_roll(row, parent, travel, band, target, previous_common)
            margin = entry.get("travel_margin_deg")
            old_margin = old.get("travel_margin_deg")
            if (margin is None or old_margin is None
                    or margin <= ROLL_COMMAND_BAND_DEG and old_margin >= -ROLL_COMMAND_BAND_DEG):
                selected.setdefault(row["id"], "affected by tighter common travel")
    return estimates, selected
