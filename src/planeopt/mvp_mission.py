"""Fixed-wing ground departure, segment accounting and bounded mass searches."""

import math

import numpy as np
from scipy.integrate import simpson


def ground_roll(mass_kg, stall_ms, friction, forces, *, liftoff_to_stall, stations=25):
    """Integrate dt/dV and dx/dV from rest on a level runway.

    At each speed the callback supplies forward thrust, positive-up combined
    aerodynamic lift and vertical thrust, drag, power drawn from stored pack energy,
    and pack current.
    """
    if not all(math.isfinite(x) for x in (mass_kg, stall_ms, friction)) or (
        mass_kg <= 0 or stall_ms <= 0 or friction < 0 or stations < 3
    ):
        raise ValueError("Invalid ground-roll inputs")
    if not math.isfinite(liftoff_to_stall) or liftoff_to_stall < 1:
        raise ValueError("Liftoff needs a finite stall-speed multiple of at least one")
    speeds = np.linspace(0, liftoff_to_stall * stall_ms, stations)
    times, powers, currents = [], [], []
    for v in speeds:
        thrust, lift, drag, power, current = forces(float(v))
        if not all(math.isfinite(x) for x in (thrust, lift, drag, power, current)):
            raise ValueError("Ground-roll force or electrical value is nonfinite")
        normal = max(0., mass_kg * 9.80665 - lift)
        net = thrust - drag - friction * normal
        if net <= 0:
            return {"reached_liftoff": False, "governing_speed_ms": float(v),
                    "net_force_n": float(net)}
        times.append(mass_kg / net)
        powers.append(power)
        currents.append(current)
    return dict(reached_liftoff=True, liftoff_ms=float(speeds[-1]),
                distance_m=float(simpson(speeds * times, x=speeds)),
                time_s=float(simpson(times, x=speeds)),
                energy_wh=float(simpson(np.multiply(powers, times), x=speeds) / 3600),
                peak_current_a=float(max(currents)))


class MissionInfeasible(ValueError):
    """A valid segment model found a physical or timing failure."""


def mission_energy(ground, mass_kg, *, climb_speed_ms, climb_thrust_n, climb_drag_n,
                   climb_power_w, cruise_power_w, approach_power_w,
                   duration_s, approach_s, climb_height_m, climb_angle_max_deg):
    """Steady excess-power climb followed by circuits and a timed approach."""
    inputs = (mass_kg, climb_speed_ms, climb_power_w, cruise_power_w, approach_power_w,
              duration_s, approach_s, climb_height_m)
    if not all(x is not None and math.isfinite(x) and x > 0 for x in inputs):
        raise ValueError("Mission segment inputs must be finite and positive")
    if not ground["reached_liftoff"]:
        raise ValueError("Ground roll did not reach liftoff")
    excess = climb_thrust_n - climb_drag_n
    rate = climb_speed_ms * excess / (mass_kg * 9.80665)
    if math.isfinite(rate) and rate <= 0:
        raise MissionInfeasible("Available thrust does not support a climb")
    if not math.isfinite(rate) or rate >= climb_speed_ms:
        raise ValueError("Steady-climb excess-thrust model cannot resolve the climb")
    angle = math.degrees(math.asin(rate / climb_speed_ms))
    if not 0 < climb_angle_max_deg < 90 or angle > climb_angle_max_deg + 1e-6:
        raise ValueError("Requested climb exceeds the declared shallow-climb model angle")
    climb_s = climb_height_m / rate
    circuits_s = duration_s - ground["time_s"] - approach_s - climb_s
    if circuits_s < 0:
        raise MissionInfeasible("Takeoff, climb and approach exceed mission duration")
    segments = {
        "takeoff": {"time_s": ground["time_s"], "energy_wh": ground["energy_wh"]},
        "climb": {"time_s": climb_s, "energy_wh": climb_s * climb_power_w / 3600},
        "circuits": {"time_s": circuits_s, "energy_wh": circuits_s * cruise_power_w / 3600},
        "approach": {"time_s": approach_s, "energy_wh": approach_s * approach_power_w / 3600},
    }
    return dict(segments=segments, energy_wh=sum(s["energy_wh"] for s in segments.values()),
                climb_rate_ms=rate, climb_angle_deg=angle, climb_angle_max_deg=climb_angle_max_deg)


def payload_search(max_payload_kg, assess, *, intervals=10, tolerance_kg=.001):
    """Refine the first passing interval's upper edge.

    assess returns (True/False/None, governing requirement/reason). Unknown
    samples break the interval, so a later pass cannot establish the bound.
    Report the first failure interval separately from the selected payload's limiter.
    """
    if (not math.isfinite(max_payload_kg) or max_payload_kg < 0 or intervals < 2 or
            not math.isfinite(tolerance_kg) or tolerance_kg <= 0):
        raise ValueError("Invalid payload search domain")
    masses = np.linspace(0, max_payload_kg, intervals + 1) if max_payload_kg else (0.,)
    samples = [(float(mass), *assess(float(mass))) for mass in masses]
    first_pass = next((i for i, (_, ok, _) in enumerate(samples) if ok is True), len(samples))
    bracket_failure = next((i for i in range(first_pass + 1, len(samples)) if samples[i][1] is False),
                           len(samples))
    first_failure = next((i for i, (_, ok, _) in enumerate(samples) if ok is False), len(samples))
    reentry = next((mass for mass, ok, _ in samples[first_failure + 1:] if ok is True), None)
    unknown = next((i for i, (_, ok, _) in enumerate(samples) if ok is None), len(samples))
    result = dict(non_monotonic_scan=reentry is not None, scan=samples, resolution_kg=tolerance_kg,
                  failing_interval=None, failing_must=None, unassessed_sample=None)

    def set_unknown(mass, reason):
        result["unassessed_sample"] = {
            "payload_kg": mass, "reason": reason or "Assessment incomplete",
        }

    def unresolved(lower=None):
        return {**result, "status": "cannot assess", "payload_kg": None,
                "confirmed_lower_bound_kg": lower, "reason": result["unassessed_sample"]["reason"]}

    if unknown < len(samples):
        set_unknown(samples[unknown][0], samples[unknown][2])
    if first_failure < len(samples) and first_pass < len(samples):
        last_fail = first_failure
        while last_fail + 1 < len(samples) and samples[last_fail + 1][1] is False:
            last_fail += 1
        result["failing_interval"] = dict(lower_payload_kg=samples[first_failure][0],
                                          upper_payload_kg=samples[last_fail][0],
                                          reentry_payload_kg=reentry)
        result["failing_must"] = _must_from_reason(samples[first_failure][2])
    if unknown < first_pass:
        return unresolved()
    if first_pass == len(samples):
        reason = samples[0][2]
        return {**result, "status": "no passing sample", "payload_kg": None,
                "reason": reason, "failing_must": _must_from_reason(reason)}
    if unknown < bracket_failure:
        return unresolved(samples[unknown - 1][0])
    if bracket_failure == len(samples):
        return {**result, "status": "bounded", "payload_kg": max_payload_kg, "reason": "R1 weight cap"}

    low = samples[bracket_failure - 1][0]
    high, _, reason = samples[bracket_failure]
    while high - low > tolerance_kg:
        mid = (low + high) / 2
        ok, why = assess(mid)
        if ok is None:
            set_unknown(mid, why)
            return unresolved(low)
        if ok:
            low = mid
        else:
            high, reason = mid, why
    if bracket_failure == first_failure:
        result["failing_interval"]["lower_payload_kg"] = high
        result["failing_must"] = _must_from_reason(reason)
    return {**result, "status": "bounded", "payload_kg": low, "reason": reason}


def _must_from_reason(reason):
    prefix = reason.split(maxsplit=1)[0] if reason and reason.strip() else ""
    return prefix if prefix.startswith("R") and prefix[1:].isdigit() else None
