"""Flying-wing screens from measured solver and installed-control evidence."""

from dataclasses import dataclass
from math import isfinite

import numpy as np
from scipy.optimize import brentq, minimize_scalar

from . import aero
from .mvp_controls import _combined_control_travel
from .mvp_flight import GRAVITY
from .mvp_fw_flight import MESH_CHECK_STRIPS


_TRAVEL_TOLERANCE_DEG = 1e-12


def _band(value, minimum, maximum, width):
    expected = min(value - minimum, maximum - value)
    low = expected - width
    best = min((maximum - minimum) / 2, expected + width)
    return expected, low, best


def _row(expected, worst, best, reason, *, units, unresolved=None, **detail):
    if units == "deg":
        expected, worst, best = (0. if abs(margin) <= _TRAVEL_TOLERANCE_DEG else margin
                                 for margin in (expected, worst, best))
    provisional = "fail" if best < 0 else "open" if worst < 0 else "pass"
    status = "open" if unresolved else provisional
    if status == "open" and unresolved:
        reason = f"{reason}. {unresolved}"
    return dict(status=status, reason=reason, margin=worst, expected_margin=expected,
                worst_margin=worst, best_margin=best, units=units, provisional_status=provisional,
                evidence_resolved=not unresolved, **detail)


def open_row(reason, **detail):
    return dict(status="open", reason=reason, margin=None, evidence_resolved=False, **detail)


def _comparison_gap(sample, key, band):
    alternate = sample.get("ll_full", {})
    if not alternate.get("valid"):
        return "No usable same-geometry lifting-line comparison"
    difference = max(abs(sample[key] - result[key]) for result in alternate["meshes"])
    if difference > band:
        return f"Independent AVL and lifting-line {key.replace('_', ' ')} differ by {difference:.4g}"
    return None


def _pitch_comparison_gap(sample, key, band, avl_authoritative):
    return None if avl_authoritative else _comparison_gap(sample, key, band)


def static_margin_check(sample, quantities, *, avl_authoritative=False):
    margin = sample.get("static_margin")
    if margin is None or not isfinite(margin):
        return open_row("No positive held-trim lift slope for static margin")
    minimum = quantities["static_margin_min"]
    maximum = quantities["static_margin_max"]
    band = quantities["static_margin_band"]
    return _row(*_band(margin, minimum, maximum, band),
                f"AVL static margin {100*margin:+.2f}% MAC with ±{100*band:g}% MAC model band",
                unresolved=_pitch_comparison_gap(sample, "static_margin", band, avl_authoritative), units="MAC",
                static_margin=margin, model_band=band, required_range=[minimum, maximum])


def pitch_trim_check(sample, quantities, travel, *, avl_authoritative=False):
    band = quantities["pitch_trim_band"]
    fraction = quantities["trim_throw_max"]
    minimum = max(limit["min"] for limit in travel.values()) * fraction
    maximum = min(limit["max"] for limit in travel.values()) * fraction
    pitch = sample.get("deflection_deg")
    if pitch is None or not isfinite(pitch):
        return open_row("AVL pitch trim is unavailable")
    return _row(*_band(pitch, minimum, maximum, band),
                f"AVL symmetric elevon {pitch:+.2f}° with ±{band:g}° model band",
                unresolved=_pitch_comparison_gap(sample, "deflection_deg", band, avl_authoritative), units="deg",
                deflection_deg=pitch, required_range_deg=[minimum, maximum], model_band_deg=band)


def full_roll_travel(sample, travel, band):
    """Signed space for a differential command in either direction at either pitch-band edge."""
    pitch = sample.get("deflection_deg")
    if pitch is None or not isfinite(pitch):
        raise ValueError("AVL pitch trim is unavailable")
    if travel is None or band is None:
        raise ValueError("Installed elevon travel or pitch model band is unavailable")
    return min(min(pitch - band - travel[side]["min"], travel[side]["max"] - (pitch + band))
               for side in ("elevon_right", "elevon_left"))


def mixing_travel_check(sample, travel, band, full_roll, *, avl_authoritative=False):
    if full_roll is None:
        return open_row("Full-roll differential command is missing from the study")
    if travel is None or band is None:
        return open_row("Installed elevon travel or pitch model band is unavailable")
    pitch = sample.get("deflection_deg")
    if pitch is None or not isfinite(pitch):
        return open_row("AVL pitch trim is unavailable")
    surfaces = []
    for direction in (-1, 1):
        for side, sign in (("elevon_right", 1), ("elevon_left", -1)):
            roll = sign * direction * full_roll
            limit = travel[side]
            actual, deflection_band, (expected, worst) = _combined_control_travel(
                pitch, band, roll, (roll, roll), limit["min"], limit["max"],
            )
            best = min((limit["max"] - limit["min"]) / 2, expected + band)
            surfaces.append(dict(surface=side, roll_direction=direction, roll_command_deg=roll,
                                 deflection_deg=actual, deflection_band_deg=deflection_band,
                                 travel_deg=limit, margins_deg=(expected, worst, best)))
    governing = min(surfaces, key=lambda row: row["margins_deg"][1])
    lower, upper = governing["deflection_band_deg"]
    limit = governing["travel_deg"]
    edge = lower if lower - limit["min"] <= limit["max"] - upper else upper
    minimum = max(row["travel_deg"]["min"] - row["roll_command_deg"] for row in surfaces)
    maximum = min(row["travel_deg"]["max"] - row["roll_command_deg"] for row in surfaces)
    return _row(*_band(pitch, minimum, maximum, band),
                f"{governing['surface']} reaches {edge:+.2f}° at the model-band edge "
                f"({governing['deflection_deg']:+.2f}° nominal)",
                unresolved=_pitch_comparison_gap(sample, "deflection_deg", band, avl_authoritative), units="deg",
                full_roll_deg=full_roll, governing_surface=governing["surface"],
                governing_roll_direction=governing["roll_direction"], governing_deflection_deg=edge,
                surfaces=surfaces)


def roll_settings(sample, quantities, travel, band, *, full_roll=None):
    """The ordered pitch-band and helix settings of a direct roll check, with their roll ranges."""
    target = quantities["wingtip_helix_min"]
    if not 0 < target < .10:
        return []
    settings = []
    for delta in (-band, 0., band):
        pitch = sample["deflection_deg"] + delta
        right, left = travel["elevon_right"], travel["elevon_left"]
        low = max(right["min"] - pitch, pitch - left["max"])
        high = min(right["max"] - pitch, pitch - left["min"])
        if full_roll is not None:
            low, high = max(low, -full_roll), min(high, full_roll)
        if 0 < low - high <= _TRAVEL_TOLERANCE_DEG:
            low = high = (low + high) / 2 if full_roll is None else min(max(low, -full_roll), full_roll)
        settings.extend((delta, pitch, helix, low, high) for helix in (-target, target))
    return settings


def roll_setting(model, sample, setting):
    """Balance the rolling moment at one setting.

    Return the setting's sample, or an open row that ends the whole check.
    The settings are independent, so they can be solved concurrently.
    """
    delta, pitch, helix, low, high = setting
    speed, cg, cl = sample["speed_ms"], sample["cg_xyz_m"], sample["aircraft_cl"]

    cached = {}

    def rolling(roll):
        # The bracket finds its endpoints before Brent's method reads them
        # again. It also verifies the final root using the same input.
        key = float(roll).hex()
        if key not in cached:
            cached[key] = model.coefficients(speed, cg, 0., pitch, roll=roll, helix=helix, cl=cl)
        return cached[key]

    if low > high:
        margin = high - low
        roll = residual = None
    else:
        neutral = rolling(0.)
        neutral_cl, derivative = neutral["Cl"], neutral.get("Cl_roll", 0.)
        if neutral_cl * helix >= 0:
            return False, open_row("AVL did not predict restoring roll damping at the prescribed helix")
        if abs(derivative) < 1e-8:
            return False, open_row("AVL has no resolved roll effectiveness over the remaining travel")
        roll = -neutral_cl / derivative
        if low - _TRAVEL_TOLERANCE_DEG <= roll <= high + _TRAVEL_TOLERANCE_DEG:
            roll = min(max(roll, low), high)
        residual = float("inf")
        for _ in range(2):
            if not low <= roll <= high:
                break
            residual = rolling(roll)["Cl"]
            if abs(residual) <= 2e-5:
                break
            roll -= residual / derivative
        else:
            residual = float("inf")
        if low <= roll <= high and abs(residual) <= 2e-5:
            margin = min(roll - low, high - roll)
        else:
            def moment(command):
                return rolling(command)["Cl"]

            low_cl, high_cl = moment(low), moment(high)
            if low_cl * high_cl > 0:
                roll = residual = None
                margin = -min(abs(low_cl), abs(high_cl)) / abs(derivative)
            else:
                roll = brentq(moment, low, high, xtol=1e-4)
                residual = moment(roll)
                if abs(residual) > 2e-5:
                    return False, open_row("AVL did not balance the rolling moment at the prescribed helix")
                margin = min(roll - low, high - roll)
    return True, dict(helix=helix, pitch_deg=pitch, band_offset_deg=delta,
                      available_roll_range_deg=[low, high], required_roll_deg=roll,
                      roll_residual=residual, travel_margin_deg=margin)


def roll_authority_check(model, sample, quantities, travel, band, *, full_roll=None, avl_authoritative=False,
                         solved=None):
    """Check both signs of target helix directly within the quasi-steady range.

    `solved` holds each setting's precomputed `roll_setting` outcome, or the
    exception it raised, in setting order. The check reads them in order and
    stops where the in-order solve would stop.
    """
    target = quantities["wingtip_helix_min"]
    if not 0 < target < .10:
        return open_row("The helix target must lie within AVL's quasi-steady range below 0.10")
    settings = roll_settings(sample, quantities, travel, band, full_roll=full_roll)
    outcomes = (roll_setting(model, sample, setting) for setting in settings) if solved is None else solved
    samples = []
    for outcome in outcomes:
        if isinstance(outcome, Exception):
            raise outcome
        resolved, row = outcome
        if not resolved:
            return row
        samples.append(row)
    worst = min(row["travel_margin_deg"] for row in samples)
    expected = min(row["travel_margin_deg"] for row in samples if row["band_offset_deg"] == 0)
    best = max(min(row["travel_margin_deg"] for row in samples if row["band_offset_deg"] == offset)
               for offset in (-band, 0., band))
    return _row(expected, worst, best, f"AVL roll travel margin {worst:+.2f}° at |pb/(2V)|={target:g}",
                unresolved=_pitch_comparison_gap(sample, "deflection_deg", band, avl_authoritative), units="deg",
                full_roll_deg=full_roll, samples=samples)


def roll_command_limits(row, sample, quantities, travel, band, full_roll):
    """Whether the W4 full-roll command, not the sample's own travel, holds a direct roll check back."""
    if full_roll is None:
        return False
    if full_roll <= 0:
        return True
    if row["margin"] is None or row["margin"] >= 0:
        return False
    own = roll_settings(sample, quantities, travel, band)
    worst = min(range(len(own)), key=lambda index: row["samples"][index]["travel_margin_deg"])
    *_, low, high = own[worst]
    return low <= high and row["samples"][worst]["available_roll_range_deg"] != [low, high]


@dataclass
class _WingStallLoading:
    loading: aero._StallLoading
    wing_root_m: float
    wing_tip_m: float
    elevon_mid_m: float


def wing_stall_polar_memory(airplane):
    """Reserve the interpreter, bounded NeuralFoil batches and prepared strips."""
    return 512 * 1024**2 + 16 * 1024 * aero._panel_count(airplane, MESH_CHECK_STRIPS)


def prepare_wing_stall(airplane, mass_kg, atmosphere, hinge_interval_m, *, section_factor, pitch=0.):
    """Prepare the W7 loads for an independent, lower-memory polar solve."""
    loading = aero._prepare_stall_loading(
        airplane, mass_kg * GRAVITY, atmosphere, section_factor, MESH_CHECK_STRIPS, {"elevon": pitch},
    )
    wing = airplane.wings[0]
    root, tip = (float(wing.xsecs[index].xyz_le[1]) for index in (0, -1))
    return _WingStallLoading(loading, root, tip, sum(hinge_interval_m) / 2)


def finish_wing_stall(prepared):
    result = aero._stall_from_loading(prepared.loading)
    root, tip, mid = prepared.wing_root_m, prepared.wing_tip_m, prepared.elevon_mid_m
    positions = np.asarray(result["stations_y"])
    right = np.flatnonzero(positions >= root)
    right = right[np.argsort(positions[right])]
    if not len(right) or not positions[right[0]] <= mid <= positions[right[-1]]:
        raise ValueError("No LL strips bracket the elevon's projected midspan")
    result["elevon_mid_y_m"] = mid
    result["critical_semispan_fraction"] = abs(result["critical_y"] - root) / (tip - root)
    result["elevon_section_lift_fraction"] = float(np.interp(
        mid, positions[right], np.asarray(result["ratios_at_stall"])[right],
    ))
    result["geometry"] = "bare main wing with elevons, omitting tip-fin blend and fins"
    return result


def wing_stall(airplane, mass_kg, atmosphere, hinge_interval_m, *, section_factor, pitch=0.):
    return finish_wing_stall(prepare_wing_stall(
        airplane, mass_kg, atmosphere, hinge_interval_m, section_factor=section_factor, pitch=pitch,
    ))


def fit_loading_exponent(eta, circulation):
    """Least-squares fit with free circulation scale and a nonnegative exponent."""
    eta = np.abs(np.asarray(eta, dtype=float))
    gamma = np.asarray(circulation, dtype=float)
    if (eta.shape != gamma.shape or len(eta) < 3 or not np.isfinite([eta, gamma]).all()
            or np.any(eta >= 1) or np.linalg.norm(gamma) <= 1e-9):
        raise ValueError("Span loading fit needs finite nonzero circulation within the main semispan")
    shape = 1 - eta**2

    def loss(power):
        basis = shape**power
        scale = (basis @ gamma) / (basis @ basis)
        return float(np.linalg.norm(scale * basis - gamma) ** 2)

    fit = minimize_scalar(loss, bounds=(0., 5.), method="bounded")
    return dict(exponent=float(fit.x), normalized_rms_error=float(np.sqrt(fit.fun / (gamma @ gamma))),
                main_wing_strip_count=len(eta))


def span_loading(airplane, atmosphere, sample):
    wing = airplane.wings[0]
    y0, y1 = [float(wing.xsecs[i].xyz_le[1]) for i in (0, -1)]
    cg = sample["cg_xyz_m"]
    configured = aero.with_control_deflection(airplane, "elevon", sample["deflection_deg"])
    lattice = aero._lifting_line_model(
        configured, sample["speed_ms"], sample["alpha_deg"], atmosphere=atmosphere,
        spanwise_resolution=MESH_CHECK_STRIPS, xyz_ref=cg,
    )
    aero._run_ll_model(lattice)
    y = (lattice.front_left_vertices[:, 1] + lattice.front_right_vertices[:, 1]) / 2
    gamma = np.ravel(lattice.vortex_strengths)
    return dict(**fit_loading_exponent((y - y0) / (y1 - y0), gamma),
                geometry="bare main wing only", method="LL circulation at full-wing AVL cruise command")
