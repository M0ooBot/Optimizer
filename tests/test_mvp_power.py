from pathlib import Path

import pytest

from planeopt.atmosphere import STANDARD_ATMOSPHERE
from planeopt.mvp_power import TwinPower, catalog_parts

CATALOG = Path(__file__).resolve().parents[1] / "data" / "catalog"
IDS = ("cobra-2808-30", "apc-8x4e", "skywalker-20-mini", "tattu-funfly-1300")


def model(**kwargs):
    return TwinPower.from_catalog(catalog_parts(CATALOG), *IDS, allow_proposed=True, **kwargs)


def test_catalog_approval_and_identity():
    entries = catalog_parts(CATALOG)
    with pytest.raises(ValueError, match="approval"):
        TwinPower.from_catalog(entries, *IDS)
    for part in entries.values():
        assert part["datasheet"].startswith("https://")
        assert part["part_number"] and part["read_date"]


def test_twin_shared_pack_sag_energy_and_inverse():
    power = model()
    result = power.operating_point(0, STANDARD_ATMOSPHERE)
    current = result["pack_current_a"]
    assert current == pytest.approx(2 * result["motor_current_a"])
    assert result["pack_voltage_v"] == pytest.approx(14.8 - current * power.resistance_ohm)
    assert result["electrical_power_w"] == pytest.approx(result["pack_voltage_v"] * current)
    assert result["duty_fraction"] == pytest.approx(1)
    assert power.reserve_energy_wh == pytest.approx(.8 * 1.3 * 14.8 * .93)
    partial = power.operating_point(0, STANDARD_ATMOSPHERE, required_thrust_n=.65 * result["thrust_n"])
    assert partial["pack_current_a"] < current and not partial["violations"]
    assert partial["thrust_n"] == pytest.approx(.65 * result["thrust_n"])
    assert set(partial["proposal_ids"]) == set(IDS)


def test_worse_resistance_reduces_available_thrust_and_fit_is_bounded():
    weak = model(variations={(IDS[-1], "pack_resistance_ohm"): "high"})
    assert weak.operating_point(4, STANDARD_ATMOSPHERE)["thrust_n"] < model().operating_point(
        4, STANDARD_ATMOSPHERE)["thrust_n"]
    with pytest.raises(ValueError, match="domain"):
        weak.operating_point(150, STANDARD_ATMOSPHERE)
    over = model().operating_point(0, STANDARD_ATMOSPHERE, required_thrust_n=24)
    assert over["violations"]
