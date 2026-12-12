"""Installed electric motor channels powered by one battery pack."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from functools import cache
from itertools import product
from pathlib import Path

from scipy.optimize import brentq

from . import propulsion
from .atmosphere import Atmosphere, STANDARD_ATMOSPHERE
from .types import BatteryConfig, MotorConfig, PowertrainConfig, PropConfig


def catalog_parts(directory: Path) -> dict[str, dict]:
    """Read exact part identities without changing their approval status."""
    parts = {}
    for path in sorted(directory.glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        if entry["id"] != path.stem or entry["id"] in parts:
            raise ValueError(f"Catalog identity disagrees with {path.name}")
        parts[entry["id"]] = entry
    return parts


_PROP_CORRECTIONS = ("thrust_ratio", "torque_ratio")
# Fitted values with a default when the catalog lacks them. An explicit null is
# an unfinished fit, so it leaves the power checks open instead.
_CALIBRATION_FIELDS = ("effective_voltage_ratio", *_PROP_CORRECTIONS)
# Fields the installed power model reads from each catalog part. Propeller
# coefficient corrections and the ESC peak rating are optional.
_POWER_FIELDS = {
    "motor": ("kv_rpm_per_v", "resistance_ohm", "no_load_current_a", "continuous_current_a",
              "continuous_input_power_4s_w"),
    "propeller": ("diameter_in", "pitch_in", "table_key", "max_rpm"),
    "esc": ("efficiency", "continuous_current_a", "cells_min", "cells_max"),
    "battery": ("cells", "capacity_mah", "nominal_voltage_v", "discharge_c", "usable_energy_wh",
                "pack_resistance_ohm"),
}
# How operating points above a propeller table's RPM or Reynolds range are
# treated. The advance-ratio range is always strict.
PROPELLER_TABLE_POLICIES = ("refuse", "hold_top_re")
_HELD_BASIS = ("Above the table's RPM or Reynolds range, Ct and Cp are held at the table's top "
               "Reynolds number")
_HELD_PAST_DATA = (". The table's {data} stop below it, so the held values are themselves the fit's "
                   "extrapolation past those measurements")
_UNRECORDED_BASIS = ("The table does not record which of its runs cover this condition, so Ct and Cp may "
                     "follow the fit past the measurements")
_EXTRAPOLATED_BASIS = ("Inside the table's overall range but outside the Reynolds numbers of its {data}, so Ct "
                       "and Cp follow the fit past those measurements")
_BETWEEN_RUNS_BASIS = ("The advance ratio lies between the static runs and the wind-tunnel runs, so Ct and Cp "
                       "follow the fit between those measurements")
# The held search reaches past the motor's no-load speed at full charge so that
# full duty always lies inside it.
_HELD_SPEED_ALLOWANCE = 1.5
_UNCALIBRATED_PROP_RATIO = {
    "low": .8, "expected": 1., "high": 1.2,
    "basis": "Uncalibrated coefficient sensitivity, covering the size of the largest observed static table error.",
}


def _table_data(table, j):
    """Return the data behind a table at an advance ratio, with its RPM, Reynolds and J ranges.

    A measured table's static runs often reach a higher RPM than its
    wind-tunnel runs, so its overall range does not describe forward flight.
    The ranges are None when the table does not record them for the condition.
    """
    meta = table.meta
    if not meta.get("measured"):
        return "computed table", meta["rpm_range"], meta["re_range"], meta["j_range"]
    if j == 0:
        ranges = meta.get("measured_ranges", {}).get("static", {})
        return "static runs", ranges.get("rpm_range"), ranges.get("re_range"), (0., 0.)
    ranges = meta.get("measured_ranges", {}).get("wind_tunnel", {})
    return "wind-tunnel runs", ranges.get("rpm_range"), ranges.get("re_range"), ranges.get("j_range")


def _distance_outside(value, limits):
    """Signed distance past the nearer limit, zero inside and None without limits."""
    if limits is None:
        return None
    low, high = limits
    distance = value - min(max(value, low), high)
    return 0. if abs(distance) <= 1e-9 * abs(value) else distance


def _stated(part):
    """Treat a null catalog value as missing, but keep a null fit so it cannot fall back to its default."""
    return {key: value for key, value in part.items() if value is not None or key in _CALIBRATION_FIELDS}


def _complete_range(spec):
    return isinstance(spec, dict) and all(spec.get(level) is not None for level in ("low", "expected", "high"))


def _propeller_with_ranges(entries, prop):
    """Supply wider fallback ranges and recognize frozen catalogs with motor-owned fits."""
    defaults = dict.fromkeys(_PROP_CORRECTIONS, _UNCALIBRATED_PROP_RATIO)
    if any(field in prop for field in _PROP_CORRECTIONS):
        return defaults | prop
    legacy = [
        bench for motor in entries.values()
        if (bench := motor.get("static_test")) and bench.get("prop_id") == prop["id"]
        and all(field in bench for field in _PROP_CORRECTIONS)
    ]
    if len(legacy) > 1:
        raise ValueError(f"Multiple legacy propeller calibrations for {prop['id']}")
    if legacy:
        return prop | {field: legacy[0][field] for field in _PROP_CORRECTIONS} | {
            "static_calibration": {"source": legacy[0]["source"]},
        }
    return defaults | prop


def _timed_motor_rating(motor):
    """Name the limits of a motor whose maker rates it for a limited time."""
    duration = motor.get("continuous_rating_duration_s")
    if duration is None:
        return None
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Catalog motor {motor['id']!r} continuous_rating_duration_s must be positive")
    return dict(duration_s=duration, reason=(
        f"The {motor['id']} current and power limits are the maker's {duration:g} s ratings, not continuous ratings"))


def motor_rating_notes(entries, motor_ids):
    """Return one note for each installed motor with a time-limited rating."""
    ratings = [_timed_motor_rating(entries[key]) for key in dict.fromkeys(motor_ids)]
    return [rating["reason"] for rating in ratings if rating]


def _bench_esc_efficiency(motor):
    if "effective_voltage_ratio" not in motor:
        return 1.
    return motor.get("static_test", {}).get("esc_efficiency")


def catalog_power_ranges(entries, motor_id, prop_id, esc_id, battery_id):
    """Return the catalog ranges that can affect the installed power set."""
    motor, prop, esc, pack = (_stated(entries.get(key, {}))
                              for key in (motor_id, prop_id, esc_id, battery_id))
    prop_ranges = _propeller_with_ranges(entries, prop) if prop else {}
    esc_fields = ("efficiency",) if _bench_esc_efficiency(motor) is not None else ()
    sources = (
        (motor_id, motor, ("resistance_ohm", "no_load_current_a", "effective_voltage_ratio")),
        (prop_id, prop_ranges, _PROP_CORRECTIONS),
        (esc_id, esc, esc_fields),
        (battery_id, pack,
         ("usable_energy_wh", "pack_resistance_ohm", "open_circuit_voltage_v")),
    )
    return {
        (part_id, field): part[field]
        for part_id, part, fields in sources
        for field in fields if field in part and _complete_range(part[field])
    }


@dataclass(frozen=True)
class _ChannelWindow:
    """One channel's searchable propeller speeds at an airspeed, in rev/s.

    [low, high] lies inside the table's overall RPM, J and Reynolds ranges.
    held_high extends it upward under the hold policy and equals high otherwise.
    """
    table: propulsion.PropTable
    low: float
    high: float
    held_high: float
    chain: object
    voltage_ratio: float
    current_limits: dict
    peak_allowed: bool
    describe: object


@dataclass(frozen=True)
class InstalledPower:
    train: PowertrainConfig
    resistance_ohm: float
    motor_power_w: float
    pack_current_a: float
    prop_max_rpm: float
    reserve_energy_wh: float  # Energy available after the landing reserve.
    proposal_ids: tuple[str, ...]
    open_circuit_voltage_range_v: tuple[float, float] = (14.8, 16.8)
    open_circuit_voltage_v: float | None = None
    esc_peak_current_a: float | None = None
    esc_peak_duration_s: float | None = None
    effective_voltage_ratio: float = 1.
    thrust_ratio: float = 1.
    bench_esc_efficiency: float | None = 1.  # None means a fitted ratio with an unknown bench ESC.
    propeller_calibration: str = "uncalibrated"
    motor_count: int = 2
    channel_models: tuple[InstalledPower, ...] = ()
    table_above_range: str = "refuse"
    motor_rating: dict | None = None  # Set when the maker rates the motor for a limited time.

    @classmethod
    def from_catalog(cls, entries, channels, battery_id, *, variations=None, **kwargs):
        channels = tuple(tuple(channel) for channel in channels)
        if not channels or any(len(channel) != 3 for channel in channels):
            raise ValueError("Each installed power channel needs a motor, propeller and ESC")
        if all(channel == channels[0] for channel in channels):
            return cls._from_catalog(entries, *channels[0], battery_id,
                                     motor_count=len(channels), variations=variations, **kwargs)
        models = []
        unused = dict(variations or {})
        for channel in channels:
            options = catalog_power_ranges(entries, *channel, battery_id)
            selected = {k: v for k, v in (variations or {}).items() if k in options}
            for key in selected:
                unused.pop(key, None)
            models.append(cls._from_catalog(entries, *channel, battery_id,
                                            motor_count=1, variations=selected, **kwargs))
        if unused:
            raise ValueError(f"Unknown catalog variations: {list(unused)}")
        proposals = tuple(dict.fromkeys(key for channel in models for key in channel.proposal_ids))
        peak_duration = min((model.esc_peak_duration_s for model in models
                             if model.esc_peak_duration_s is not None), default=None)
        return replace(models[0], channel_models=tuple(models), motor_count=len(models),
                       proposal_ids=proposals, esc_peak_duration_s=peak_duration)

    @classmethod
    def _from_catalog(cls, entries, motor_id, prop_id, esc_id, battery_id, *,
                      usable_energy_multiplier, variations=None, allow_proposed=False, motor_count=2,
                      table_above_range="refuse"):
        """A variation maps (part ID, quantity) to 'low' or 'high'.

        table_above_range names a PROPELLER_TABLE_POLICIES entry.
        """
        if table_above_range not in PROPELLER_TABLE_POLICIES:
            raise ValueError(f"Propeller table policy must be one of {PROPELLER_TABLE_POLICIES}")
        ids = (motor_id, prop_id, esc_id, battery_id)
        parts = []
        for key, kind in zip(ids, ("motor", "propeller", "esc", "battery"), strict=True):
            if key not in entries or entries[key]["kind"] != kind:
                from difflib import get_close_matches
                available = sorted(k for k, entry in entries.items() if entry["kind"] == kind)
                near = get_close_matches(key or "", available, n=3, cutoff=0) if available else []
                raise ValueError(f"Catalog lacks {kind} {key!r}; nearby part IDs: {near}")
            part = _stated(entries[key])
            if missing := [field for field in _POWER_FIELDS[kind] if field not in part]:
                raise ValueError(f"Catalog {kind} {key!r} lacks {', '.join(missing)}, "
                                 "so the installed power checks stay open")
            parts.append(part)
        unapproved = tuple(key for key in ids if entries[key]["approval"] != "approved")
        if unapproved and not allow_proposed:
            raise ValueError(f"Designer approval pending for {', '.join(unapproved)}")
        motor, prop, esc, pack = parts
        variants = dict(variations or {})

        def read(part, field):
            value = part[field]
            level = variants.pop((part["id"], field), "expected")
            if not _complete_range(value):
                raise ValueError(f"Catalog {part['kind']} {part['id']!r} lacks a complete {field} range, "
                                 "so the installed power checks stay open")
            values = [value[k] for k in ("low", "expected", "high")]
            if level not in ("low", "expected", "high") or not all(
                math.isfinite(x) and x > 0 for x in values
            ) or not values[0] <= values[1] <= values[2]:
                raise ValueError(f"Invalid {part['id']} {field} range")
            return value[level]

        if pack["cells"] != 4 or not esc["cells_min"] <= pack["cells"] <= esc["cells_max"]:
            raise ValueError("Power set needs a compatible 4S pack and ESC")
        efficiency = read(esc, "efficiency")
        if efficiency > 1:
            raise ValueError("ESC efficiency exceeds unity")
        if not math.isfinite(usable_energy_multiplier) or not 0 < usable_energy_multiplier <= 1:
            raise ValueError("Usable energy multiplier must be in (0, 1]")
        voltage_ratio = read(motor, "effective_voltage_ratio") if "effective_voltage_ratio" in motor else 1.
        if voltage_ratio > 1.:
            raise ValueError("Effective motor voltage ratio exceeds unity")
        bench_esc_efficiency = _bench_esc_efficiency(motor)
        if bench_esc_efficiency is not None and not 0 < bench_esc_efficiency <= 1:
            raise ValueError("Bench ESC efficiency must be in (0, 1]")
        prop = _propeller_with_ranges(entries, prop)
        thrust_ratio = read(prop, "thrust_ratio")
        torque_ratio = read(prop, "torque_ratio")
        calibrated = prop.get("static_calibration") and all(
            prop[field] is not _UNCALIBRATED_PROP_RATIO for field in _PROP_CORRECTIONS)
        config = PowertrainConfig(
            motor=MotorConfig(motor_id, motor["kv_rpm_per_v"], read(motor, "resistance_ohm"),
                              read(motor, "no_load_current_a"), motor["continuous_current_a"]),
            prop=PropConfig(prop_id, prop["diameter_in"] * .0254,
                            prop["pitch_in"] * .0254, prop["table_key"], folding_derate=1. / torque_ratio),
            battery=BatteryConfig(pack["capacity_mah"] / 1000, pack["nominal_voltage_v"], 1),
            esc_efficiency=efficiency, esc_continuous_current_a=esc["continuous_current_a"],
        )
        nominal, full = pack["nominal_voltage_v"], pack["cells"] * 4.2
        voltage_spec = pack.get("open_circuit_voltage_v", dict(low=nominal, expected=nominal, high=full))
        voltage = read(pack | {"open_circuit_voltage_v": voltage_spec}, "open_circuit_voltage_v")
        if voltage_spec["low"] != nominal or not math.isclose(voltage_spec["high"], full):
            raise ValueError("Pack voltage study range must span nominal to full charge")
        peak_current = esc.get("peak_current_a")
        peak_duration = esc.get("peak_duration_s")
        if peak_current is not None and (not math.isfinite(peak_current)
                                         or peak_current < esc["continuous_current_a"]):
            raise ValueError("ESC peak current must meet or exceed its continuous rating")
        if peak_duration is not None and (peak_current is None or not math.isfinite(peak_duration)
                                          or peak_duration <= 0):
            raise ValueError("ESC peak duration requires a peak current and positive duration")
        model = cls(
            config, read(pack, "pack_resistance_ohm"), motor["continuous_input_power_4s_w"],
            config.battery.capacity_ah * pack["discharge_c"], prop["max_rpm"],
            usable_energy_multiplier * read(pack, "usable_energy_wh"), unapproved,
            (nominal, full), voltage, peak_current, peak_duration, voltage_ratio, thrust_ratio,
            bench_esc_efficiency=bench_esc_efficiency,
            propeller_calibration="static bench" if calibrated else "uncalibrated",
            motor_count=motor_count, table_above_range=table_above_range,
            motor_rating=_timed_motor_rating(motor),
        )
        if variants:
            raise ValueError(f"Unknown catalog variations: {list(variants)}")
        return model

    def _channel_at_speed(self, speed_ms, atmosphere, segment_duration_s):
        peak_allowed = (self.esc_peak_duration_s is not None and self.esc_peak_current_a is not None
                        and segment_duration_s is not None
                        and segment_duration_s <= self.esc_peak_duration_s)
        current_limits = {
            "motor_current_a": self.train.motor.max_current_a,
            "esc_current_a": self.esc_peak_current_a if peak_allowed else self.train.esc_continuous_current_a,
        }
        table = propulsion.PropTable(self.train.prop.proxy_table)
        diameter = self.train.prop.diameter_m
        jmin, jmax = table.meta["j_range"]
        if speed_ms == 0 and jmin > 0:
            raise ValueError("Propeller fit excludes static operation at J=0")
        low, high = (rpm / 60 for rpm in table.meta["rpm_range"])
        table_top = high
        low = max(low, speed_ms / (diameter * jmax))
        j_top = speed_ms / (diameter * jmin) if jmin > 0 else math.inf
        high = min(high, j_top)
        # Re^2 is affine in n^2 at fixed forward speed (75%-span blade speed).
        k = float(table.reynolds(0, 1, atmosphere=atmosphere)) / propulsion.OMEGA_75
        def revs_at_re(re):
            return math.sqrt(max(0., (re / k)**2 - (speed_ms / diameter)**2)) / propulsion.OMEGA_75
        low = max(low, revs_at_re(table.re_range[0]))
        high = min(high, revs_at_re(table.re_range[1]))
        hold = self.table_above_range == "hold_top_re"
        held_high = high
        if hold:
            # Only the speeds above the table's window are held; J stays strict.
            no_load = self.train.motor.kv_rpm_per_volt * self.open_circuit_voltage_range_v[1] / 60
            held_high = max(high, min(j_top, _HELD_SPEED_ALLOWANCE * no_load))
        if low >= held_high or (not hold and low >= high):
            raise ValueError("No intersection of the propeller RPM, J and Reynolds fit domains")
        table_high = high
        # An empty table window leaves only held speeds above low.
        high = max(high, low)

        def table_chain(n):
            return propulsion.chain(speed_ms, n, self.train, atmosphere=atmosphere)

        def coefficient_revs(n):
            # The speed at the table's top RPM or Reynolds number at this advance ratio.
            j = speed_ms / (n * diameter)
            return min(n, table_top, table.re_range[1] / (k * math.sqrt(propulsion.OMEGA_75**2 + j**2)))

        def chain(n):
            if n <= table_high:
                return table_chain(n)
            return propulsion.chain(speed_ms, n, self.train, atmosphere=atmosphere,
                                    coefficient_revs=coefficient_revs(n))

        def describe(n):
            j = speed_ms / (n * diameter)
            re = float(table.reynolds(j, n, atmosphere=atmosphere))
            revs = n if n <= table_high else coefficient_revs(n)
            data, rpm_range, re_range, j_range = _table_data(table, j)
            recorded = re_range is not None and j_range is not None
            j_beyond, re_beyond = _distance_outside(j, j_range), _distance_outside(re, re_range)
            label = dict(table_key=table.key, rpm=n * 60, j=j, re_75=re, data=data,
                         data_rpm_max=rpm_range and rpm_range[1], data_re_max=re_range and re_range[1])
            # Ct and Cp depend only on J and Reynolds number, so those decide the status. RPM is reported.
            if revs == n and j_beyond == re_beyond == 0:
                return dict(status="measured" if table.meta.get("measured") else "computed", **label)
            label.update(rpm_beyond_data=_distance_outside(n * 60, rpm_range), re_beyond_data=re_beyond,
                         j_beyond_data=j_beyond)
            if revs == n:
                basis = (_UNRECORDED_BASIS if not recorded else "; ".join(
                    [_BETWEEN_RUNS_BASIS] * (j_beyond != 0) + [_EXTRAPOLATED_BASIS.format(data=data)] * (re_beyond != 0)))
                return dict(status="extrapolated", basis=basis, **label)
            coefficient_re = float(table.reynolds(j, revs, atmosphere=atmosphere))
            past_data = recorded and _distance_outside(coefficient_re, re_range) != 0
            return dict(status="held", basis=_HELD_BASIS + (_HELD_PAST_DATA.format(data=data) if past_data else "")
                        + (f". {_BETWEEN_RUNS_BASIS}" if recorded and j_beyond != 0 else ""),
                        coefficient_rpm=revs * 60, coefficient_re_75=coefficient_re, **label)

        # The bench fit starts at the ESC input. Adjust only for a known difference in ESCs.
        esc_adjustment = (self.train.esc_efficiency / self.bench_esc_efficiency
                          if self.bench_esc_efficiency is not None else 1.)
        voltage_ratio = self.effective_voltage_ratio * esc_adjustment
        return _ChannelWindow(table, low, high, held_high, chain if hold else table_chain,
                              voltage_ratio, current_limits, peak_allowed, describe)

    def _motor_input_power(self, state):
        # Use bench input power for the rating when motor and ESC losses cannot be split.
        return (state["voltage"] * state["current_a"] / self.effective_voltage_ratio
                * (self.bench_esc_efficiency or 1.))

    def operating_point(self, speed_ms: float, atmosphere: Atmosphere, *,
                        required_thrust_n: float | None = None, open_circuit_v: float | None = None,
                         segment_duration_s: float | None = None, auxiliary_power_w: float = 0.,
                         thrust_projection=None):
        """Solve available or requested total thrust with a shared throttle and pack.

        The stable pack voltage branch serves all channels and the auxiliary
        load. Segment durations without a qualified ESC peak rating use its
        continuous rating. Requested thrust is assessed at the requested point.
        A projection gives each channel's contribution to the requested thrust.
        """
        if not math.isfinite(speed_ms) or speed_ms < 0:
            raise ValueError("Airspeed must be finite and nonnegative")
        if required_thrust_n is not None and (not math.isfinite(required_thrust_n)
                                              or required_thrust_n <= 0):
            raise ValueError("Required thrust must be finite and positive")
        if thrust_projection is not None and (
            required_thrust_n is None or len(thrust_projection) != self.motor_count
            or any(not math.isfinite(weight) or weight <= 0 for weight in thrust_projection)
        ):
            raise ValueError("Projected thrust requires one positive weight per motor")
        if segment_duration_s is not None and (not math.isfinite(segment_duration_s)
                                               or segment_duration_s < 0):
            raise ValueError("Segment duration must be finite and nonnegative")
        if not math.isfinite(auxiliary_power_w) or auxiliary_power_w < 0:
            raise ValueError("Auxiliary power must be finite and nonnegative")
        voc = (self.open_circuit_voltage_v or self.train.battery.v_nominal
               if open_circuit_v is None else open_circuit_v)
        if not math.isfinite(voc) or not 0 < voc <= self.open_circuit_voltage_range_v[1]:
            raise ValueError("Open-circuit voltage lies outside the 4S model")
        if self.channel_models:
            return self._mixed_point(speed_ms, atmosphere, voc, required_thrust_n,
                                     segment_duration_s, auxiliary_power_w, thrust_projection)
        if thrust_projection is not None:
            required_thrust_n *= self.motor_count / math.fsum(thrust_projection)
        window = self._channel_at_speed(speed_ms, atmosphere, segment_duration_s)
        table, low, high, chain = window.table, window.low, window.high, window.chain
        voltage_ratio, current_limits, peak_allowed = window.voltage_ratio, window.current_limits, window.peak_allowed

        def full_duty_residual(state):
            voltage_at_full_duty = state["voltage"] / voltage_ratio
            return (voltage_at_full_duty + self.resistance_ohm
                    * (self.motor_count * state["current_a"] + auxiliary_power_w / voltage_at_full_duty) - voc)

        def residual(n):
            state = chain(n)
            if required_thrust_n is not None:
                return self.motor_count * self.thrust_ratio * state["thrust_n"] - required_thrust_n
            return full_duty_residual(state)

        def bus_power(state):
            return self.motor_count * state["voltage"] * state["current_a"] / voltage_ratio + auxiliary_power_w

        pack_limit_voltage = voc - self.resistance_ohm * self.pack_current_a
        # The pack current grows with power on the stable branch. A rating beyond the
        # branch's maximum current cannot impose a stricter bound than stability itself.
        pack_limit_power = (pack_limit_voltage * self.pack_current_a
                            if pack_limit_voltage >= voc / 2 else math.inf)

        def throttle_margins(n, state):
            return {
                **{key: limit - state["current_a"] for key, limit in current_limits.items()},
                "motor_input_w": self.motor_power_w - self._motor_input_power(state),
                "pack_cell_rating_a": pack_limit_power - bus_power(state),
                "propeller_rpm": self.prop_max_rpm - n * 60,
            }

        limiting_constraints = []
        lower, upper = residual(low), residual(high)
        in_domain = lower * upper <= 0
        held_high = window.held_high
        if in_domain:
            n = brentq(residual, low, high)
        elif lower < 0 and upper < 0 and held_high > high and residual(held_high) >= 0:
            # The point lies above the table's speeds, where the coefficients are held.
            n = brentq(residual, high, held_high)
            in_domain = True
        elif required_thrust_n is None and lower < 0 and upper < 0:
            # Full duty would exceed the data domain, but a limiter may intervene first.
            n = held_high
        else:
            raise ValueError("Operating point lies outside the fitted propeller domain")
        state = chain(n)
        if required_thrust_n is None:
            bounds = {}
            for key, margin in throttle_margins(n, state).items():
                if margin >= -1e-7:
                    continue

                def constraint(revs):
                    return throttle_margins(revs, chain(revs))[key]

                if constraint(low) < 0:
                    raise ValueError(f"{key} limit lies below the fitted propeller domain")
                # Search the table's speeds first when the limit already binds there.
                top = high if n > high and constraint(high) < 0 else n
                bounds[key] = brentq(constraint, low, top)
            if bounds:
                n = min(bounds.values())
                state = chain(n)
                limiting_constraints = [key for key, revs in bounds.items()
                                        if math.isclose(revs, n, abs_tol=1e-7)]
            elif not in_domain:
                raise ValueError("Operating point lies outside the fitted propeller domain")

        total_power = bus_power(state)
        discriminant = voc**2 - 4 * self.resistance_ohm * total_power
        if total_power <= 0 or state["thrust_n"] <= 0 or discriminant < 0:
            raise ValueError("No positive-thrust, stable-discharge operating point")
        voltage = (voc + math.sqrt(discriminant)) / 2
        pack_current = total_power / voltage
        duty = state["voltage"] / (voltage_ratio * voltage)
        if required_thrust_n is None and not limiting_constraints and not math.isclose(duty, 1, abs_tol=1e-7):
            raise ValueError("Full duty would operate on the unstable pack voltage branch")
        margins = {
            "motor_current_a": current_limits["motor_current_a"] - state["current_a"],
            "motor_input_w": self.motor_power_w - self._motor_input_power(state),
            "esc_current_a": current_limits["esc_current_a"] - state["current_a"],
            "pack_cell_rating_a": self.pack_current_a - pack_current,
            "propeller_rpm": self.prop_max_rpm - n * 60,
            "duty_fraction": 1 - duty,
        }
        return dict(
            thrust_n=float(self.motor_count * self.thrust_ratio * state["thrust_n"]),
            motor_thrusts_n=[float(self.thrust_ratio * state["thrust_n"])] * self.motor_count,
            rpm=n * 60, j=float(state["J"]),
            re_75=float(table.reynolds(state["J"], n, atmosphere=atmosphere)),
            electrical_power_w=float(total_power), pack_voltage_v=float(voltage),
            pack_current_a=float(pack_current), motor_current_a=float(state["current_a"]),
            duty_fraction=float(duty), margins={k: float(v) for k, v in margins.items()},
            violations=[k for k, v in margins.items() if v < -1e-7],
            open_circuit_v=voc, open_circuit_range_v=list(self.open_circuit_voltage_range_v),
            pack_loss_w=float(pack_current**2 * self.resistance_ohm),
            chemical_power_w=float(voc * pack_current), auxiliary_power_w=auxiliary_power_w,
            speed_ms=speed_ms, current_limits=current_limits,
            limiting_constraints=limiting_constraints, segment_duration_s=segment_duration_s,
            esc_rating="peak" if peak_allowed else "continuous",
            esc_peak_duration_s=self.esc_peak_duration_s, esc_peak_current_a=self.esc_peak_current_a,
            proposal_ids=list(self.proposal_ids), propeller_calibration=self.propeller_calibration,
            **({"propeller_table": window.describe(n)} if self.table_above_range != "refuse" else {}),
            **({"motor_rating": self.motor_rating} if self.motor_rating else {}),
        )

    def _mixed_point(self, speed, atmosphere, voc, required_thrust, duration, auxiliary, projection):
        # Search effective ESC input voltage, Vpack times duty. Every channel
        # receives the same command but solves for its own RPM and current.
        channel_windows = [model._channel_at_speed(speed, atmosphere, duration)
                           for model in self.channel_models]
        bounds = [(float(window.chain(window.low)["voltage"] / window.voltage_ratio),
                   float(window.chain(window.held_high)["voltage"] / window.voltage_ratio))
                  for window in channel_windows]
        minimum = max(lo for lo, _ in bounds)
        maximum = min(hi for _, hi in bounds)
        if not minimum < maximum:
            raise ValueError("Installed channels have no common fitted propeller command range")

        @cache
        def evaluate(command):
            motors = []
            margins = {}
            for index, (model, window, bounds_i) in enumerate(
                    zip(self.channel_models, channel_windows, bounds, strict=True), start=1):
                table, low, high, chain = window.table, window.low, window.held_high, window.chain
                ratio, current_limits, peak = window.voltage_ratio, window.current_limits, window.peak_allowed
                lower_voltage, upper_voltage = bounds_i
                if command <= lower_voltage:
                    n = low
                elif command >= upper_voltage:
                    n = high
                else:
                    n = brentq(lambda n: chain(n)["voltage"] / ratio - command, low, high)
                state = chain(n)
                current = float(state["current_a"])
                thrust = float(state["thrust_n"] * model.thrust_ratio)
                rpm = n * 60
                local_margins = {
                    **{key: limit - current for key, limit in current_limits.items()},
                    "motor_input_w": model.motor_power_w - model._motor_input_power(state),
                    "propeller_rpm": model.prop_max_rpm - rpm,
                }
                margins.update({f"motor_{index}.{key}": float(value) for key, value in local_margins.items()})
                motors.append(dict(
                    thrust_n=thrust, rpm=rpm, j=float(state["J"]), motor_current_a=current,
                    re_75=float(table.reynolds(state["J"], n, atmosphere=atmosphere)),
                    electrical_power_w=command * current, current_limits=current_limits,
                    esc_rating="peak" if peak else "continuous", propeller_calibration=model.propeller_calibration,
                    **({"propeller_table": window.describe(n)} if model.table_above_range != "refuse" else {}),
                    **({"motor_rating": model.motor_rating} if model.motor_rating else {}),
                ))
            total_power = auxiliary + math.fsum(motor["electrical_power_w"] for motor in motors)
            discriminant = voc**2 - 4 * self.resistance_ohm * total_power
            voltage = (voc + math.sqrt(max(0., discriminant))) / 2
            pack_current = total_power / voltage
            margins.update(pack_cell_rating_a=self.pack_current_a - pack_current,
                           duty_fraction=1 - command / voltage)
            if self.resistance_ohm > 0:
                margins["pack_stable_discharge_w"] = voc**2 / (4 * self.resistance_ohm) - total_power
            return motors, margins, total_power, voltage, pack_current

        if required_thrust is not None:
            weights = (1.,) * self.motor_count if projection is None else projection

            def thrust_residual(command):
                return math.fsum(weight * motor["thrust_n"] for weight, motor in
                                 zip(weights, evaluate(command)[0], strict=True)) - required_thrust

            if thrust_residual(minimum) > 0 or thrust_residual(maximum) < 0:
                raise ValueError("Requested thrust lies outside the common fitted propeller command range")
            command = brentq(thrust_residual, minimum, maximum)
            limiting = []
        else:
            lower_margins = evaluate(minimum)[1]
            if any(value < -1e-7 for value in lower_margins.values()):
                raise ValueError("An installed power limit lies below the common fitted propeller command range")
            limits = {
                key: brentq(lambda command: evaluate(command)[1][key], minimum, maximum)
                for key, value in evaluate(maximum)[1].items() if value < 0
            }
            if not limits:
                raise ValueError("Available thrust exceeds the common fitted propeller command range")
            command = min(limits.values())
            limiting = [key for key, voltage in limits.items()
                        if math.isclose(voltage, command, abs_tol=1e-7) and key != "duty_fraction"]

        motors, margins, power, voltage, current = evaluate(command)
        thrusts = [motor["thrust_n"] for motor in motors]
        if power <= 0 or math.fsum(thrusts) <= 0 or margins.get("pack_stable_discharge_w", 0.) < -1e-7:
            raise ValueError("No positive-thrust, stable-discharge operating point")
        return dict(
            thrust_n=math.fsum(thrusts), motor_thrusts_n=thrusts, motor_operating_points=motors,
            electrical_power_w=power, pack_voltage_v=voltage, pack_current_a=current,
            duty_fraction=command / voltage, margins=margins,
            violations=[key for key, margin in margins.items() if margin < -1e-7],
            open_circuit_v=voc, open_circuit_range_v=list(self.open_circuit_voltage_range_v),
            pack_loss_w=current**2 * self.resistance_ohm, chemical_power_w=voc * current,
            auxiliary_power_w=auxiliary, speed_ms=speed, limiting_constraints=limiting,
            esc_rating="peak" if any(motor["esc_rating"] == "peak" for motor in motors) else "continuous",
            segment_duration_s=duration, proposal_ids=list(self.proposal_ids),
            propeller_calibration=[motor["propeller_calibration"] for motor in motors],
        )


class TwinPower(InstalledPower):
    """Compatibility entry point for a matched pair of installed motors."""

    @classmethod
    def from_catalog(cls, entries, motor_id, prop_id, esc_id, battery_id, **kwargs):
        return cls._from_catalog(entries, motor_id, prop_id, esc_id, battery_id, **kwargs)


def static_test_report(entries):
    """Reproduce every catalog bench point and bracket the assumed model inputs.

    The listed voltage is imposed at the ESC input with zero source resistance,
    zero auxiliary load and the applicable bench ESC reference. The ratios are
    fitted against these points, so this is a calibration check.
    """
    battery_id = next(key for key, part in entries.items() if part["kind"] == "battery")
    reports = []
    for motor_id, motor in entries.items():
        if motor["kind"] != "motor" or "static_test" not in motor:
            continue
        test = motor["static_test"]
        prop_id = test["prop_id"]
        esc_id = motor["proposed_esc_id"]
        fields = [(motor_id, field) for field in
                  ("resistance_ohm", "no_load_current_a", "effective_voltage_ratio")]
        fields += [(prop_id, field) for field in _PROP_CORRECTIONS]

        def predict(levels):
            power = TwinPower.from_catalog(
                entries, motor_id, prop_id, esc_id, battery_id,
                variations=dict(zip(fields, levels, strict=True)),
                usable_energy_multiplier=1., allow_proposed=True,
            )
            # The bench has no shared-pack sag or flight current limits.
            train = replace(power.train, motor=replace(power.train.motor, max_current_a=math.inf),
                            esc_continuous_current_a=math.inf,
                            esc_efficiency=power.bench_esc_efficiency or power.train.esc_efficiency)
            bench = replace(power, train=train, resistance_ohm=0.)
            state = bench.operating_point(0., STANDARD_ATMOSPHERE, open_circuit_v=test["voltage_v"])
            return {"rpm": state["rpm"], "current_a": state["motor_current_a"],
                    "thrust_gf": state["thrust_n"] / (2 * .00980665)}

        expected = predict(("expected",) * len(fields))
        edges = [predict(levels) for levels in product(("low", "high"), repeat=len(fields))]
        reports.append({
            "motor_id": motor_id, "prop_id": prop_id, "source": test["source"],
            "bench_input_v": test["voltage_v"],
            "effective_model_voltage_v": {
                level: test["voltage_v"] * motor["effective_voltage_ratio"][level]
                for level in ("low", "expected", "high")
            },
            "metrics": {
                name: dict(
                    measured=test[name], expected=value,
                    low=min(edge[name] for edge in edges), high=max(edge[name] for edge in edges),
                    error_percent=100 * (value / test[name] - 1),
                )
                for name, value in expected.items()
            },
        })
    return reports
