"""Two identical tractor motors and ESCs powered from one pack."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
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


@dataclass(frozen=True)
class TwinPower:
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

    @classmethod
    def from_catalog(cls, entries, motor_id, prop_id, esc_id, battery_id, *,
                     variations=None, allow_proposed=False, usable_energy_multiplier=.8):
        """A variation maps (part ID, quantity) to 'low' or 'high'."""
        ids = (motor_id, prop_id, esc_id, battery_id)
        parts = []
        for key, kind in zip(ids, ("motor", "propeller", "esc", "battery"), strict=True):
            if key not in entries or entries[key]["kind"] != kind:
                from difflib import get_close_matches
                available = sorted(k for k, entry in entries.items() if entry["kind"] == kind)
                near = get_close_matches(key or "", available, n=3, cutoff=0) if available else []
                raise ValueError(f"Catalog lacks {kind} {key!r}; nearby part IDs: {near}")
            parts.append(entries[key])
        unapproved = tuple(key for key in ids if entries[key]["approval"] != "approved")
        if unapproved and not allow_proposed:
            raise ValueError(f"Designer approval pending for {', '.join(unapproved)}")
        motor, prop, esc, pack = parts
        variants = dict(variations or {})

        def read(part, field):
            value = part[field]
            level = variants.pop((part["id"], field), "expected")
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
        bench = motor.get("static_test")
        calibration = motor if "effective_voltage_ratio" in motor else None
        voltage_ratio = read(calibration, "effective_voltage_ratio") if calibration else 1.
        if voltage_ratio > 1.:
            raise ValueError("Effective motor voltage ratio exceeds unity")
        paired = calibration and prop_id == bench["prop_id"]
        thrust_ratio = read(bench | {"id": motor_id}, "thrust_ratio") if paired else 1.
        torque_ratio = read(bench | {"id": motor_id}, "torque_ratio") if paired else 1.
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
        )
        if variants:
            raise ValueError(f"Unknown catalog variations: {list(variants)}")
        return model

    def operating_point(self, speed_ms: float, atmosphere: Atmosphere, *,
                        required_thrust_n: float | None = None, open_circuit_v: float | None = None,
                        segment_duration_s: float | None = None, auxiliary_power_w: float = 0.):
        """Solve for full duty, or for a specified *total* thrust at partial duty.

        For available thrust, find the highest modeled duty that meets the motor
        and ESC current ratings, plus the motor power, pack current and RPM limits. Unknown or unqualified segment durations use the
        continuous ESC rating. Requested thrust is assessed at the requested point.
        The pack supplies both channels and the auxiliary bus load through one
        resistance, using the stable voltage branch.
        """
        if not math.isfinite(speed_ms) or speed_ms < 0:
            raise ValueError("Airspeed must be finite and nonnegative")
        if required_thrust_n is not None and (not math.isfinite(required_thrust_n)
                                              or required_thrust_n <= 0):
            raise ValueError("Required thrust must be finite and positive")
        if segment_duration_s is not None and (not math.isfinite(segment_duration_s)
                                               or segment_duration_s < 0):
            raise ValueError("Segment duration must be finite and nonnegative")
        if not math.isfinite(auxiliary_power_w) or auxiliary_power_w < 0:
            raise ValueError("Auxiliary power must be finite and nonnegative")
        voc = (self.open_circuit_voltage_v or self.train.battery.v_nominal
               if open_circuit_v is None else open_circuit_v)
        if not math.isfinite(voc) or not 0 < voc <= self.open_circuit_voltage_range_v[1]:
            raise ValueError("Open-circuit voltage lies outside the 4S model")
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
        low = max(low, speed_ms / (diameter * jmax))
        if jmin > 0:
            high = min(high, speed_ms / (diameter * jmin))
        # Re^2 is affine in n^2 at fixed forward speed (75%-span blade speed).
        k = float(table.reynolds(0, 1, atmosphere=atmosphere)) / propulsion.OMEGA_75
        def revs_at_re(re):
            return math.sqrt(max(0., (re / k)**2 - (speed_ms / diameter)**2)) / propulsion.OMEGA_75
        low = max(low, revs_at_re(table.re_range[0]))
        high = min(high, revs_at_re(table.re_range[1]))
        if low >= high:
            raise ValueError("No intersection of the propeller RPM, J and Reynolds fit domains")

        def chain(n):
            return propulsion.chain(speed_ms, n, self.train, atmosphere=atmosphere)

        voltage_ratio = self.train.esc_efficiency * self.effective_voltage_ratio

        def full_duty_residual(state):
            voltage_at_full_duty = state["voltage"] / voltage_ratio
            return (voltage_at_full_duty + self.resistance_ohm
                    * (2 * state["current_a"] + auxiliary_power_w / voltage_at_full_duty) - voc)

        def residual(n):
            state = chain(n)
            if required_thrust_n is not None:
                return 2 * self.thrust_ratio * state["thrust_n"] - required_thrust_n
            return full_duty_residual(state)

        def motor_input_power(state):
            # Charge the pack for physical input power, including the fitted voltage discrepancy.
            return state["voltage"] * state["current_a"] / self.effective_voltage_ratio

        def bus_power(state):
            return 2 * motor_input_power(state) / self.train.esc_efficiency + auxiliary_power_w

        pack_limit_voltage = voc - self.resistance_ohm * self.pack_current_a
        # The pack current grows with power on the stable branch. A rating beyond the
        # branch's maximum current cannot impose a stricter bound than stability itself.
        pack_limit_power = (pack_limit_voltage * self.pack_current_a
                            if pack_limit_voltage >= voc / 2 else math.inf)

        def throttle_margins(n, state):
            return {
                **{key: limit - state["current_a"] for key, limit in current_limits.items()},
                "motor_input_w": self.motor_power_w - motor_input_power(state),
                "pack_cell_rating_a": pack_limit_power - bus_power(state),
                "propeller_rpm": self.prop_max_rpm - n * 60,
            }

        limiting_constraints = []
        lower, upper = residual(low), residual(high)
        in_domain = lower * upper <= 0
        if in_domain:
            n = brentq(residual, low, high)
        elif required_thrust_n is None and lower < 0 and upper < 0:
            # Full duty would exceed the data domain, but a limiter may intervene first.
            n = high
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
                bounds[key] = brentq(constraint, low, n)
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
            "motor_input_w": self.motor_power_w - motor_input_power(state),
            "esc_current_a": current_limits["esc_current_a"] - state["current_a"],
            "pack_cell_rating_a": self.pack_current_a - pack_current,
            "propeller_rpm": self.prop_max_rpm - n * 60,
            "duty_fraction": 1 - duty,
        }
        return dict(
            thrust_n=float(2 * self.thrust_ratio * state["thrust_n"]), rpm=n * 60, j=float(state["J"]),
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
            proposal_ids=list(self.proposal_ids),
        )



def static_test_report(entries):
    """Reproduce every catalog bench point and bracket the assumed model inputs.

    The reported input voltage is imposed directly on a bench power supply with
    zero source resistance and no separate ESC-efficiency correction. The ratios
    are fitted against these points, so this is a calibration check.
    """
    battery_id = next(key for key, part in entries.items() if part["kind"] == "battery")
    reports = []
    for motor_id, motor in entries.items():
        if motor["kind"] != "motor" or "static_test" not in motor:
            continue
        test = motor["static_test"]
        prop_id = test["prop_id"]
        esc_id = motor["proposed_esc_id"]
        fields = ("resistance_ohm", "no_load_current_a", "effective_voltage_ratio",
                  "thrust_ratio", "torque_ratio")

        def predict(levels):
            power = TwinPower.from_catalog(
                entries, motor_id, prop_id, esc_id, battery_id,
                variations={(motor_id, field): level for field, level in zip(fields, levels, strict=True)},
                allow_proposed=True,
            )
            # Remove flight-specific source and current limits from the bench supply.
            train = replace(power.train, motor=replace(power.train.motor, max_current_a=math.inf),
                            esc_efficiency=1., esc_continuous_current_a=math.inf)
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
