"""Two identical tractor motors and ESCs powered from one pack."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from scipy.optimize import brentq

from . import propulsion
from .atmosphere import Atmosphere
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
    reserve_energy_wh: float  # Energy available after the 20% landing reserve.
    proposal_ids: tuple[str, ...]

    @classmethod
    def from_catalog(cls, entries, motor_id, prop_id, esc_id, battery_id, *,
                     variations=None, allow_proposed=False):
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
        config = PowertrainConfig(
            motor=MotorConfig(motor_id, motor["kv_rpm_per_v"], read(motor, "resistance_ohm"),
                              read(motor, "no_load_current_a"), motor["continuous_current_a"]),
            prop=PropConfig(prop_id, prop["diameter_in"] * .0254,
                            prop["pitch_in"] * .0254, prop["table_key"]),
            battery=BatteryConfig(pack["capacity_mah"] / 1000, pack["nominal_voltage_v"], 1),
            esc_efficiency=efficiency, esc_continuous_current_a=esc["continuous_current_a"],
        )
        model = cls(config, read(pack, "pack_resistance_ohm"), motor["continuous_input_power_4s_w"],
                    config.battery.capacity_ah * pack["discharge_c"], prop["max_rpm"],
                    .8 * read(pack, "usable_energy_wh"), unapproved)
        if variants:
            raise ValueError(f"Unknown catalog variations: {list(variants)}")
        return model

    def operating_point(self, speed_ms: float, atmosphere: Atmosphere, *,
                        required_thrust_n: float | None = None, open_circuit_v: float | None = None):
        """Solve for full duty, or for a specified *total* thrust at partial duty.

        The ESC has a constant efficiency expressed as a voltage loss at full
        duty. At partial duty the battery supplies the combined motor input
        power divided by that efficiency. No automatic current limiter is assumed.
        """
        if not math.isfinite(speed_ms) or speed_ms < 0:
            raise ValueError("Airspeed must be finite and nonnegative")
        if required_thrust_n is not None and (not math.isfinite(required_thrust_n)
                                              or required_thrust_n <= 0):
            raise ValueError("Required thrust must be finite and positive")
        voc = self.train.battery.v_nominal if open_circuit_v is None else open_circuit_v
        if not math.isfinite(voc) or not 0 < voc <= 4 * 4.2:
            raise ValueError("Open-circuit voltage lies outside the 4S model")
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

        def residual(n):
            state = chain(n)
            if required_thrust_n is not None:
                return 2 * state["thrust_n"] - required_thrust_n
            return (state["voltage"] / self.train.esc_efficiency +
                    self.resistance_ohm * 2 * state["current_a"] - voc)

        if residual(low) * residual(high) > 0:
            raise ValueError("Operating point lies outside the fitted propeller domain")
        n = brentq(residual, low, high)
        state = chain(n)
        total_power = 2 * state["p_bus_w"]
        discriminant = voc**2 - 4 * self.resistance_ohm * total_power
        if total_power <= 0 or state["thrust_n"] <= 0 or discriminant < 0:
            raise ValueError("No positive-thrust, stable-discharge operating point")
        voltage = (voc + math.sqrt(discriminant)) / 2
        pack_current = total_power / voltage
        duty = state["voltage"] / (self.train.esc_efficiency * voltage)
        if required_thrust_n is None and not math.isclose(duty, 1, abs_tol=1e-7):
            raise ValueError("Full duty would operate on the unstable pack voltage branch")
        margins = {
            "motor_current_a": self.train.motor.max_current_a - state["current_a"],
            "motor_input_w": self.motor_power_w - state["current_a"] * state["voltage"],
            "esc_current_a": self.train.esc_continuous_current_a - state["current_a"],
            "pack_cell_rating_a": self.pack_current_a - pack_current,
            "propeller_rpm": self.prop_max_rpm - n * 60,
            "duty_fraction": 1 - duty,
        }
        return dict(
            thrust_n=float(2 * state["thrust_n"]), rpm=n * 60, j=float(state["J"]),
            re_75=float(table.reynolds(state["J"], n, atmosphere=atmosphere)),
            electrical_power_w=float(total_power), pack_voltage_v=float(voltage),
            pack_current_a=float(pack_current), motor_current_a=float(state["current_a"]),
            duty_fraction=float(duty), margins={k: float(v) for k, v in margins.items()},
            violations=[k for k, v in margins.items() if v < -1e-7],
            open_circuit_v=voc, proposal_ids=list(self.proposal_ids),
        )
