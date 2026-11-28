"""Fixed-wing ground departure, segment accounting and bounded mass searches."""

import math

import numpy as np
from scipy.integrate import simpson


def ground_roll(mass_kg, stall_ms, friction, forces, *, stations=25):
    """Integrate dt/dV and dx/dV from rest on a level runway.

    At each speed the callback supplies forward thrust, positive-up combined
    aerodynamic lift and vertical thrust, drag, bus power and pack current.
    """
    if not all(math.isfinite(x) for x in (mass_kg, stall_ms, friction)) or (
        mass_kg <= 0 or stall_ms <= 0 or friction < 0 or stations < 3
    ):
        raise ValueError("Invalid ground-roll inputs")
    speeds = np.linspace(0, 1.1 * stall_ms, stations)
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
                   duration_s=240., approach_s, climb_height_m=30.48):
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
                climb_rate_ms=rate)


def payload_search(max_payload_kg, assess, *, intervals=10, tolerance_kg=.001):
    """Find the largest sampled feasible payload and refine its upper edge.

    assess returns (True/False/None, governing requirement/reason). A missing
    assessment above the best confirmed result leaves the optimum open.
    """
    if (not math.isfinite(max_payload_kg) or max_payload_kg < 0 or intervals < 2 or
            not math.isfinite(tolerance_kg) or tolerance_kg <= 0):
        raise ValueError("Invalid payload search domain")
    samples = [(float(m), *assess(float(m))) for m in np.linspace(0, max_payload_kg, intervals+1)]
    feasible = [i for i, (_, ok, _) in enumerate(samples) if ok is True]
    reentry = any(samples[i-1][1] is False and samples[i][1] is True
                  for i in range(1, len(samples)))
    result = {"non_monotonic_scan": reentry, "scan": samples, "resolution_kg": tolerance_kg}
    if not feasible:
        unknown = next((reason for _, ok, reason in samples if ok is None), None)
        return {**result, "status": "cannot assess" if unknown is not None else "no passing sample",
                "payload_kg": None, "reason": (unknown or "Assessment incomplete") if unknown is not None else samples[0][2]}
    index = feasible[-1]
    if index == len(samples) - 1:
        return {**result, "status": "bounded", "payload_kg": max_payload_kg, "reason": "R1 weight cap"}
    low = samples[index][0]
    unknown = next((why for _, ok, why in samples[index+1:] if ok is None), None)
    if unknown is not None:
        return {**result, "status": "cannot assess", "payload_kg": None,
                "confirmed_lower_bound_kg": low, "reason": unknown}
    high, _, reason = samples[index+1]
    while high - low > tolerance_kg:
        mid = (low + high) / 2
        ok, why = assess(mid)
        if ok is None:
            return {**result, "status": "cannot assess", "payload_kg": None,
                    "confirmed_lower_bound_kg": low, "reason": why}
        if ok:
            low = mid
        else:
            high, reason = mid, why
    return {**result, "status": "bounded", "payload_kg": low, "reason": reason}
