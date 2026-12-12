from dataclasses import replace
from pathlib import Path

import pytest

from planeopt import propulsion
from planeopt.atmosphere import STANDARD_ATMOSPHERE
from planeopt.mvp_power import TwinPower, catalog_parts, catalog_power_ranges, static_test_report

CATALOG = Path(__file__).resolve().parents[1] / "data" / "catalog"
RESERVE = .8
IDS = ("cobra-2808-30", "apc-8x4e", "skywalker-20-mini", "tattu-funfly-1300")


def model(*, usable_energy_multiplier=RESERVE, **kwargs):
    return TwinPower.from_catalog(
        catalog_parts(CATALOG), *IDS, allow_proposed=True,
        usable_energy_multiplier=usable_energy_multiplier, **kwargs,
    )


def test_catalog_approval_and_identity():
    entries = catalog_parts(CATALOG)
    with pytest.raises(ValueError, match="approval"):
        TwinPower.from_catalog(entries, *IDS, usable_energy_multiplier=RESERVE)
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
    assert set(partial["proposal_ids"]) == {"cobra-2808-30", "apc-8x4e"}


def test_worse_resistance_reduces_available_thrust_and_fit_is_bounded():
    weak = model(variations={(IDS[-1], "pack_resistance_ohm"): "high"})
    assert weak.operating_point(4, STANDARD_ATMOSPHERE)["thrust_n"] < model().operating_point(
        4, STANDARD_ATMOSPHERE)["thrust_n"]
    with pytest.raises(ValueError, match="domain"):
        weak.operating_point(150, STANDARD_ATMOSPHERE)
    over = model().operating_point(0, STANDARD_ATMOSPHERE, required_thrust_n=24)
    assert over["violations"]


def test_available_thrust_caps_current_and_preserves_the_requested_thrust_failure():
    parts = catalog_parts(CATALOG)
    power = TwinPower.from_catalog(
        parts, IDS[0], "apc-9x6e", IDS[2], IDS[3], allow_proposed=True, usable_energy_multiplier=RESERVE,
    )
    result = power.operating_point(0, STANDARD_ATMOSPHERE, open_circuit_v=16.8)
    assert result["motor_current_a"] == pytest.approx(20)
    assert result["limiting_constraints"] == ["motor_current_a", "esc_current_a"]
    assert not result["violations"]
    assert result["speed_ms"] == 0
    over = power.operating_point(
        0, STANDARD_ATMOSPHERE, open_circuit_v=16.8, required_thrust_n=result["thrust_n"] * 1.03,
    )
    assert {"motor_current_a", "esc_current_a"} <= set(over["violations"])


def test_all_catalog_bench_points_match_calibration_and_stay_inside_band():
    parts = catalog_parts(CATALOG)
    reports = static_test_report(parts)
    reported = {row["motor_id"] for row in reports}
    assert {"cobra-2808-30", "cobra-2814-16", "cobra-2814-20"} <= reported
    assert reported == {key for key, part in parts.items() if part["kind"] == "motor" and "static_test" in part}
    for row in reports:
        for metric in row["metrics"].values():
            assert metric["low"] <= metric["measured"] <= metric["high"], row
            assert abs(metric["error_percent"]) < .01, row


def test_segment_duration_uses_a_documented_peak_and_falls_back_to_continuous():
    parts = catalog_parts(CATALOG)
    ids = ("cobra-2814-16", "apc-10x5e", "skywalker-20-mini", "cnhl-3000")
    power = TwinPower.from_catalog(parts, *ids, allow_proposed=True, usable_energy_multiplier=RESERVE)
    args = (0, STANDARD_ATMOSPHERE)
    assert power.operating_point(*args, segment_duration_s=1)["esc_rating"] == "continuous"
    # Hypothetical part with a documented three-second peak rating.
    documented = replace(power, esc_peak_duration_s=3)
    at_limit = documented.operating_point(*args, open_circuit_v=16.8, segment_duration_s=3)
    too_long = documented.operating_point(*args, open_circuit_v=16.8, segment_duration_s=3.1)
    assert at_limit["esc_rating"] == "peak"
    assert at_limit["current_limits"] == {"motor_current_a": 30, "esc_current_a": 40}
    assert at_limit["motor_current_a"] == pytest.approx(30)
    assert at_limit["limiting_constraints"] == ["motor_current_a"]
    assert too_long["esc_rating"] == "continuous"
    assert too_long["motor_current_a"] == pytest.approx(20)
    assert too_long["limiting_constraints"] == ["esc_current_a"]
    assert at_limit["thrust_n"] > too_long["thrust_n"]


def test_pack_charge_and_auxiliary_power_enter_voltage_and_energy_balance():
    power = model(usable_energy_multiplier=.75)
    args = (0, STANDARD_ATMOSPHERE)
    baseline = power.operating_point(*args)
    with_aux = power.operating_point(*args, auxiliary_power_w=5)
    reserve_less = power.reserve_energy_wh
    full_pack = model(variations={(IDS[-1], "open_circuit_voltage_v"): "high"})
    full = full_pack.operating_point(*args)
    assert full["open_circuit_range_v"] == [14.8, 16.8]
    assert full["open_circuit_v"] == 16.8
    assert full["thrust_n"] > baseline["thrust_n"] > with_aux["thrust_n"]
    assert reserve_less == pytest.approx(.75 * 1.3 * 14.8 * .93)
    current = with_aux["pack_current_a"]
    assert current == pytest.approx(
        2 * with_aux["motor_current_a"] + 5 / with_aux["pack_voltage_v"]
    )
    assert with_aux["chemical_power_w"] == pytest.approx(14.8 * current)
    assert with_aux["chemical_power_w"] - with_aux["electrical_power_w"] == pytest.approx(
        with_aux["pack_loss_w"]
    )



@pytest.mark.parametrize(("field", "value", "limiter"), [
    ("pack_current_a", 15., "pack_cell_rating_a"),
    ("motor_power_w", 70., "motor_input_w"),
    ("prop_max_rpm", 8000., "propeller_rpm"),
])
def test_available_thrust_caps_other_hardware_limits(field, value, limiter):
    power = replace(model(), **{field: value})
    args = (0, STANDARD_ATMOSPHERE)
    result = power.operating_point(*args)
    assert result["limiting_constraints"] == [limiter]
    assert result["margins"][limiter] == pytest.approx(0, abs=1e-7)
    assert result["duty_fraction"] < 1
    assert result["thrust_n"] < model().operating_point(*args)["thrust_n"]
    assert not result["violations"]
    excess = power.operating_point(*args, required_thrust_n=result["thrust_n"] * 1.01)
    assert limiter in excess["violations"]


def test_hardware_limit_below_fit_domain_and_overloaded_pack_are_reported():
    args = (0, STANDARD_ATMOSPHERE)
    with pytest.raises(ValueError, match="pack_cell_rating_a limit lies below"):
        replace(model(), pack_current_a=.01).operating_point(*args)
    with pytest.raises(ValueError, match="stable-discharge"):
        replace(model(), resistance_ohm=2.).operating_point(
            *args, required_thrust_n=10.,
        )



@pytest.mark.parametrize("motor_id", ["cobra-2808-30", "cobra-2814-16", "cobra-2814-20"])
def test_flight_path_matches_static_bench_at_the_loaded_terminal_voltage(motor_id):
    parts = catalog_parts(CATALOG)
    motor = parts[motor_id]
    bench = motor["static_test"]
    power = TwinPower.from_catalog(
        parts, motor_id, bench["prop_id"], motor["proposed_esc_id"], "cnhl-3000",
        allow_proposed=True, usable_energy_multiplier=RESERVE,
    )
    loaded_v = bench["voltage_v"]
    auxiliary_w = 5.
    current_a = 2 * bench["current_a"] + auxiliary_w / loaded_v
    open_circuit_v = loaded_v + power.resistance_ohm * current_a
    point = power.operating_point(
        0., STANDARD_ATMOSPHERE, open_circuit_v=open_circuit_v, auxiliary_power_w=auxiliary_w,
    )
    assert point["pack_voltage_v"] == pytest.approx(loaded_v, rel=1e-5)
    assert point["duty_fraction"] == pytest.approx(1.)
    assert point["thrust_n"] / (2 * .00980665) == pytest.approx(bench["thrust_gf"], rel=.0001)
    assert point["rpm"] == pytest.approx(bench["rpm"], rel=.0001)
    assert point["motor_current_a"] == pytest.approx(bench["current_a"], rel=.0001)
    assert point["electrical_power_w"] == pytest.approx(loaded_v * current_a, rel=.0001)


def test_propeller_torque_and_thrust_corrections_transfer_to_another_motor():
    parts = catalog_parts(CATALOG)
    power = TwinPower.from_catalog(
        parts, IDS[0], "apc-9x6e", *IDS[2:], allow_proposed=True, usable_energy_multiplier=RESERVE,
    )
    speed = 5.
    point = power.operating_point(speed, STANDARD_ATMOSPHERE)
    raw_train = replace(power.train, prop=replace(power.train.prop, folding_derate=1.))
    raw = propulsion.chain(speed, point["rpm"] / 60, raw_train, atmosphere=STANDARD_ATMOSPHERE)
    no_load_a = power.train.motor.no_load_current_a
    assert point["thrust_n"] / (2 * raw["thrust_n"]) == pytest.approx(.848156)
    assert (point["motor_current_a"] - no_load_a) / (raw["current_a"] - no_load_a) == pytest.approx(.894408)
    assert point["propeller_calibration"] == "static bench"


def test_uncalibrated_propeller_uses_wider_sampled_study_ranges():
    parts = catalog_parts(CATALOG)
    prop_id = "uncalibrated-prop"
    parts[prop_id] = {
        key: value for key, value in parts[IDS[1]].items()
        if key not in ("static_calibration", "thrust_ratio", "torque_ratio")
    } | {"id": prop_id}
    ids = (IDS[0], prop_id, *IDS[2:])

    def predict(name, level):
        power = TwinPower.from_catalog(
            parts, *ids, allow_proposed=True, usable_energy_multiplier=RESERVE,
            variations={(prop_id, name): level},
        )
        return power.operating_point(0., STANDARD_ATMOSPHERE)

    low, expected, high = (predict("thrust_ratio", level) for level in ("low", "expected", "high"))
    assert low["thrust_n"] < expected["thrust_n"] < high["thrust_n"]
    assert expected["propeller_calibration"] == "uncalibrated"
    low, expected, high = (predict("torque_ratio", level) for level in ("low", "expected", "high"))
    assert low["motor_current_a"] < expected["motor_current_a"] < high["motor_current_a"]

    study_ranges = catalog_power_ranges(parts, *ids)
    paired_ranges = catalog_power_ranges(parts, *IDS)
    for name in ("thrust_ratio", "torque_ratio"):
        study_range = study_ranges[prop_id, name]
        paired_range = paired_ranges[IDS[1], name]
        assert study_range["expected"] == 1.
        assert study_range["high"] - study_range["low"] > paired_range["high"] - paired_range["low"]


def test_reserve_multiplier_is_required_for_catalog_power():
    with pytest.raises(TypeError, match="usable_energy_multiplier"):
        TwinPower.from_catalog(catalog_parts(CATALOG), *IDS, allow_proposed=True)



def test_esc_efficiency_is_sampled_as_a_difference_from_a_declared_bench_esc():
    parts = catalog_parts(CATALOG)
    baseline = model()
    motor = parts[IDS[0]]
    motor["static_test"]["esc_efficiency"] = parts[IDS[2]]["efficiency"]["expected"]

    def predict(**kwargs):
        power = TwinPower.from_catalog(
            parts, *IDS, allow_proposed=True, usable_energy_multiplier=RESERVE, **kwargs,
        )
        return power.operating_point(0., STANDARD_ATMOSPHERE)

    baseline_point = baseline.operating_point(0., STANDARD_ATMOSPHERE)
    same_esc = predict()
    better_esc = predict(variations={(IDS[2], "efficiency"): "high"})
    assert same_esc["thrust_n"] == pytest.approx(baseline_point["thrust_n"])
    assert better_esc["thrust_n"] > same_esc["thrust_n"]

    assert (IDS[2], "efficiency") in catalog_power_ranges(parts, *IDS)
    assert (IDS[2], "efficiency") not in catalog_power_ranges(catalog_parts(CATALOG), *IDS)


def test_folding_catalog_propellers_record_their_fitted_table_domain():
    folding = [entry for entry in catalog_parts(CATALOG).values()
               if entry["kind"] == "propeller" and entry.get("folding") is True]
    assert len(folding) >= 6
    for entry in folding:
        meta = propulsion.PropTable(entry["table_key"]).meta
        domain = entry["fit_domain"]
        assert domain["rpm_range"] == meta["rpm_range"]
        assert domain["j_range"] == pytest.approx(meta["j_range"], abs=1e-4)
        assert domain["re_range"] == pytest.approx(meta["re_range"], abs=1)
        if meta.get("measured"):
            ranges = meta["measured_ranges"]
            assert f"static runs reach {ranges['static']['rpm_range'][1]:,} rpm" in domain["basis"]
            assert "cover only {:,} to {:,} rpm".format(*ranges["wind_tunnel"]["rpm_range"]) in domain["basis"]
            assert meta["folding"] is True
            assert (meta["diameter_in"], meta["pitch_in"]) == (entry["diameter_in"], entry["pitch_in"])


def test_missing_motor_ratings_leave_the_power_checks_open_instead_of_crashing():
    from planeopt.mvp_evaluate import _power_installation
    from planeopt.mvp_inputs import read_workbook
    from planeopt.mvp_power import InstalledPower
    import yaml

    design = CATALOG.parents[1] / "designs" / "flying-wing-1"
    inputs = read_workbook(design / "workbook.xlsx", yaml.safe_load((design / "intent.yaml").read_bytes()))
    motor_id = inputs.parts["motor"].catalog_id
    parts = {key: entry | {"approval": "approved"} for key, entry in catalog_parts(CATALOG).items()}
    power, _, gap, _ = _power_installation(inputs, parts, RESERVE)
    assert gap == "" and power({}).train.motor.max_current_a == parts[motor_id]["continuous_current_a"]

    ratings = ("continuous_current_a", "continuous_input_power_4s_w")
    parts[motor_id] = {k: v for k, v in parts[motor_id].items() if k not in ratings}
    power, _, gap, _ = _power_installation(inputs, parts, RESERVE)
    assert power is None
    assert gap == (f"Catalog motor {motor_id!r} lacks continuous_current_a, continuous_input_power_4s_w, "
                   "so the installed power checks stay open")
    with pytest.raises(ValueError, match="lacks continuous_current_a"):
        InstalledPower.from_catalog(parts, [(motor_id, "aero-naut-camcarbon-9x6-folding",
                                             "skywalker-30-mini")], "tattu-funfly-1300",
                                    allow_proposed=True, usable_energy_multiplier=RESERVE)


@pytest.mark.parametrize(("part_id", "field", "value", "message"), [
    ("tmotor-mn2806-evo-650", "resistance_ohm", None, "Catalog motor 'tmotor-mn2806-evo-650' lacks resistance_ohm"),
    ("tmotor-mn2806-evo-650", "continuous_current_a", None,
     "Catalog motor 'tmotor-mn2806-evo-650' lacks continuous_current_a"),
    ("skywalker-20-mini", "efficiency", None, "Catalog esc 'skywalker-20-mini' lacks efficiency"),
    ("tattu-funfly-1300", "pack_resistance_ohm", None, "Catalog battery 'tattu-funfly-1300' lacks pack_resistance_ohm"),
    ("tmotor-mn2806-evo-650", "resistance_ohm", {"low": .1, "expected": None, "high": .12},
     "Catalog motor 'tmotor-mn2806-evo-650' lacks a complete resistance_ohm range"),
])
def test_null_catalog_ratings_leave_the_power_checks_open(part_id, field, value, message):
    from planeopt.mvp_evaluate import _power_installation
    from planeopt.mvp_inputs import read_workbook
    import yaml

    design = CATALOG.parents[1] / "designs" / "flying-wing-1"
    inputs = read_workbook(design / "workbook.xlsx", yaml.safe_load((design / "intent.yaml").read_bytes()))
    parts = {key: entry | {"approval": "approved"} for key, entry in catalog_parts(CATALOG).items()}
    assert part_id in {part.catalog_id for part in inputs.parts.values()}
    parts[part_id] |= {field: value}
    power, ranges, gap, _ = _power_installation(inputs, parts, RESERVE)
    assert power is None and gap == f"{message}, so the installed power checks stay open"
    assert (part_id, field) not in ranges


def test_null_optional_ratings_use_their_defaults():
    parts = catalog_parts(CATALOG)
    ids = ("kde2315xf-965", "aero-naut-camcarbon-8x4-folding", "skywalker-30-mini", "tattu-funfly-1300")

    def point():
        return TwinPower.from_catalog(parts, *ids, allow_proposed=True, usable_energy_multiplier=RESERVE
                                      ).operating_point(0., STANDARD_ATMOSPHERE)

    stated = point()
    parts[ids[0]] |= {"static_test": None, "continuous_rating_duration_s": None}
    parts[ids[1]] |= {"static_calibration": None}
    parts[ids[2]] |= {"peak_current_a": None}
    parts[ids[3]] |= {"open_circuit_voltage_v": None}
    assert point()["thrust_n"] == stated["thrust_n"]


@pytest.mark.parametrize(("part_id", "field"), [
    ("cobra-2808-30", "effective_voltage_ratio"), ("apc-8x4e", "thrust_ratio"), ("apc-8x4e", "torque_ratio"),
])
def test_null_calibration_leaves_the_power_checks_open(part_id, field):
    parts = catalog_parts(CATALOG)
    kwargs = dict(allow_proposed=True, usable_energy_multiplier=RESERVE)
    fitted = TwinPower.from_catalog(parts, *IDS, **kwargs).operating_point(0., STANDARD_ATMOSPHERE)
    assert fitted["propeller_calibration"] == "static bench"
    parts[part_id][field] = None
    with pytest.raises(ValueError, match=f"{part_id}' lacks a complete {field} range, so the installed power checks stay open"):
        TwinPower.from_catalog(parts, *IDS, **kwargs)
    assert (part_id, field) not in catalog_power_ranges(parts, *IDS)
    # Without the key the documented default applies, and a propeller is no longer called bench calibrated.
    del parts[part_id][field]
    default = TwinPower.from_catalog(parts, *IDS, **kwargs).operating_point(0., STANDARD_ATMOSPHERE)
    expected = "static bench" if field == "effective_voltage_ratio" else "uncalibrated"
    assert default["propeller_calibration"] == expected


def test_null_ratio_in_a_motor_owned_calibration_names_the_gap():
    parts = catalog_parts(CATALOG)
    prop = parts["apc-8x4e"]
    bench = parts["cobra-2808-30"]["static_test"]
    for field in ("thrust_ratio", "torque_ratio"):
        bench[field] = prop.pop(field)
    del prop["static_calibration"]
    kwargs = dict(allow_proposed=True, usable_energy_multiplier=RESERVE)
    point = TwinPower.from_catalog(parts, *IDS, **kwargs).operating_point(0., STANDARD_ATMOSPHERE)
    assert point["propeller_calibration"] == "static bench"
    bench["thrust_ratio"] = None
    assert ("apc-8x4e", "thrust_ratio") not in catalog_power_ranges(parts, *IDS)
    with pytest.raises(ValueError, match="lacks a complete thrust_ratio range"):
        TwinPower.from_catalog(parts, *IDS, **kwargs)


@pytest.mark.parametrize("motor_id", ["kde2315xf-965", "tmotor-mn2806-evo-650"])
def test_proposed_esc_covers_a_180_s_motor_rating(motor_id):
    parts = catalog_parts(CATALOG)
    motor = parts[motor_id]
    esc = parts[motor["proposed_esc_id"]]
    assert esc["kind"] == "esc" and esc["continuous_current_a"] >= motor["continuous_current_a"]
    assert motor["continuous_input_power_4s_w"] == motor["maker_180_s_power_w"]
    assert motor["continuous_current_a"] == motor["maker_180_s_current_a"]
    assert motor["continuous_rating_duration_s"] == 180


def test_mn2806_effective_resistance_reproduces_the_maker_bench():
    motor = catalog_parts(CATALOG)["tmotor-mn2806-evo-650"]
    # An unfitted propeller cannot enter the static bench calibration.
    assert "static_test" not in motor and len(motor["bench_test"]["points"]) == 2

    def rpm(point, resistance):
        return motor["kv_rpm_per_v"] * (point["voltage_v"] - point["current_a"] * resistance)

    for point in motor["bench_test"]["points"]:
        assert point["input_power_w"] == pytest.approx(point["voltage_v"] * point["current_a"], rel=1e-3)
        assert rpm(point, motor["resistance_ohm"]["expected"]) == pytest.approx(point["rpm"], rel=.01)
        assert rpm(point, motor["resistance_ohm"]["high"]) < point["rpm"] < rpm(point, motor["resistance_ohm"]["low"])
        assert rpm(point, motor["listed_resistance_ohm"]) > 1.15 * point["rpm"]


def _mn2806_10x6(parts=None, **kwargs):
    from planeopt.mvp_power import InstalledPower

    return InstalledPower.from_catalog(
        parts or catalog_parts(CATALOG),
        [("tmotor-mn2806-evo-650", "aero-naut-camcarbon-z-10x6-folding", "skywalker-20-mini")], "tattu-funfly-1300",
        allow_proposed=True, usable_energy_multiplier=RESERVE, table_above_range="hold_top_re", **kwargs,
    )


def test_mn2806_bench_fit_counts_the_esc_loss_once():
    parts = catalog_parts(CATALOG)
    ids = ("tmotor-mn2806-evo-650", "aero-naut-camcarbon-z-10x6-folding", "skywalker-20-mini", "tattu-funfly-1300")
    assert ("skywalker-20-mini", "efficiency") not in catalog_power_ranges(parts, *ids)
    stated = _mn2806_10x6(parts).operating_point(0., STANDARD_ATMOSPHERE)
    parts["skywalker-20-mini"]["efficiency"] = {"low": .5, "expected": .6, "high": .7}
    assert _mn2806_10x6(parts).operating_point(0., STANDARD_ATMOSPHERE)["thrust_n"] == stated["thrust_n"]


def test_mn2806_power_limit_holds_a_fresh_pack_at_160_w():
    power = _mn2806_10x6()
    nominal = power.operating_point(0., STANDARD_ATMOSPHERE, auxiliary_power_w=2.)
    assert nominal["limiting_constraints"] == [] and nominal["duty_fraction"] == pytest.approx(1)
    assert nominal["margins"]["motor_input_w"] > 0
    fresh = power.operating_point(0., STANDARD_ATMOSPHERE, auxiliary_power_w=2., open_circuit_v=16.8)
    assert fresh["limiting_constraints"] == ["motor_input_w"] and fresh["duty_fraction"] < 1
    assert fresh["electrical_power_w"] == pytest.approx(162.)
    assert fresh["motor_current_a"] < 16


def test_power_points_name_a_time_limited_motor_rating():
    from planeopt.mvp_power import InstalledPower

    parts = catalog_parts(CATALOG)
    channel = ("kde2315xf-965", "aero-naut-camcarbon-8x4-folding", "skywalker-30-mini")
    kwargs = dict(allow_proposed=True, usable_energy_multiplier=RESERVE)
    rating = InstalledPower.from_catalog(parts, [channel], "tattu-funfly-1300", **kwargs).operating_point(
        0., STANDARD_ATMOSPHERE)["motor_rating"]
    assert rating["duration_s"] == 180 and "maker's 180 s ratings, not continuous" in rating["reason"]
    mixed = InstalledPower.from_catalog(parts, [channel, IDS[:3]], "tattu-funfly-1300", **kwargs)
    timed, continuous = mixed.operating_point(0., STANDARD_ATMOSPHERE)["motor_operating_points"]
    assert timed["motor_rating"] == rating and "motor_rating" not in continuous
    assert "motor_rating" not in model().operating_point(0., STANDARD_ATMOSPHERE)
    parts[channel[0]]["continuous_rating_duration_s"] = 0
    with pytest.raises(ValueError, match="continuous_rating_duration_s must be positive"):
        InstalledPower.from_catalog(parts, [channel], "tattu-funfly-1300", **kwargs)


def _kde_folding(policy="hold_top_re", prop="aero-naut-camcarbon-9x6-folding"):
    from planeopt.mvp_power import InstalledPower

    kwargs = {} if policy is None else {"table_above_range": policy}
    return InstalledPower.from_catalog(
        catalog_parts(CATALOG), [("kde2315xf-965", prop, "skywalker-30-mini")], "tattu-funfly-1300",
        allow_proposed=True, usable_energy_multiplier=RESERVE, **kwargs,
    )


def test_measured_tables_record_their_static_and_wind_tunnel_coverage():
    # Every aero-naut CAM folding table records it, and so does every measured table the catalog uses.
    measured = {key: meta for key, meta in propulsion.catalogue().items() if meta.get("measured_ranges")}
    assert len(measured) >= 40
    used = {entry["table_key"] for entry in catalog_parts(CATALOG).values() if entry["kind"] == "propeller"}
    assert {key for key in used if propulsion.PropTable(key).meta.get("measured")} <= measured.keys()
    for key, meta in measured.items():
        ranges = meta["measured_ranges"]
        assert ranges.keys() <= {"static", "wind_tunnel"}, key
        for name in ("rpm_range", "re_range"):
            assert min(group[name][0] for group in ranges.values()) == meta[name][0], key
            assert max(group[name][1] for group in ranges.values()) == meta[name][1], key
        if "wind_tunnel" in ranges:
            assert ranges["wind_tunnel"]["j_range"][1] == meta["j_range"][1], key
    # UIUC volume 3 files ancf_9x6_static_0875od, ancf_9x6_0876od_3026 and ancf_9x6_0881od_6043.
    nine_six = measured["uiuc_ancf_9x6"]["measured_ranges"]
    assert nine_six["static"]["rpm_range"] == [980, 7453]
    assert nine_six["wind_tunnel"]["rpm_range"] == [3026, 6043]


def test_held_folding_table_assesses_full_throttle_above_its_measured_rpm():
    power = _kde_folding()
    meta = propulsion.PropTable("uiuc_ancf_9x6").meta
    for speed, runs, data in ((0., "static", "static runs"), (9., "wind_tunnel", "wind-tunnel runs")):
        point = power.operating_point(speed, STANDARD_ATMOSPHERE, auxiliary_power_w=2.)
        table = point["propeller_table"]
        assert table["status"] == "held" and table["table_key"] == "uiuc_ancf_9x6"
        assert point["duty_fraction"] == pytest.approx(1) and not point["violations"]
        assert table["rpm"] == pytest.approx(point["rpm"]) and point["rpm"] > meta["rpm_range"][1]
        assert table["coefficient_rpm"] <= meta["rpm_range"][1]
        assert table["coefficient_re_75"] <= meta["re_range"][1] * (1 + 1e-12)
        # The distance is measured from the runs taken at the point's condition.
        limits = meta["measured_ranges"][runs]
        assert table["data"] == data and table["data_rpm_max"] == limits["rpm_range"][1]
        assert table["rpm_beyond_data"] == pytest.approx(point["rpm"] - limits["rpm_range"][1])
        assert table["re_beyond_data"] == pytest.approx(point["re_75"] - limits["re_range"][1])
        assert ("extrapolation past those measurements" in table["basis"]) == (speed > 0)
        # Thrust at the held point uses the coefficients at the table's top Reynolds number.
        held = propulsion.PropTable("uiuc_ancf_9x6")
        n = point["rpm"] / 60
        thrust = (held.ct(point["j"], table["coefficient_rpm"] / 60, atmosphere=STANDARD_ATMOSPHERE)
                  * STANDARD_ATMOSPHERE.rho * n**2 * power.train.prop.diameter_m**4)
        assert point["thrust_n"] == pytest.approx(power.thrust_ratio * thrust)
    with pytest.raises(ValueError, match="outside the fitted propeller domain"):
        _kde_folding("refuse").operating_point(0., STANDARD_ATMOSPHERE, auxiliary_power_w=2.)


def test_held_folding_table_reports_a_limit_that_binds_above_the_measured_range():
    point = _kde_folding(prop="aero-naut-camcarbon-11x6-folding").operating_point(0., STANDARD_ATMOSPHERE)
    assert point["limiting_constraints"] == ["motor_current_a"]
    assert point["motor_current_a"] == pytest.approx(26)
    assert point["propeller_table"]["status"] == "held"


def test_forward_flight_above_the_wind_tunnel_runs_is_labelled_extrapolated():
    power = _kde_folding()
    # 6,043 rpm is the fastest wind-tunnel run and 7,453 rpm the fastest static run.
    def label(speed, rpm):
        window = power._channel_at_speed(speed, STANDARD_ATMOSPHERE, None)
        return window.describe(rpm / 60)

    assert label(0., 7000.)["status"] == "measured"
    # The wind-tunnel runs start at J = 0.1235, so a slower point lies between them and the static runs.
    creeping = label(.1, 5000.)
    assert creeping["status"] == "extrapolated" and creeping["j_beyond_data"] < 0 == creeping["re_beyond_data"]
    assert "between the static runs and the wind-tunnel runs" in creeping["basis"]
    assert label(9., 5500.)["status"] == "measured"
    above = label(9., 7000.)
    assert above["status"] == "extrapolated" and "wind-tunnel runs" in above["basis"]
    assert above["rpm_beyond_data"] == pytest.approx(957) and above["re_beyond_data"] > 0
    assert "coefficient_rpm" not in above
    below = label(3., 2500.)
    assert below["status"] == "extrapolated" and below["rpm_beyond_data"] == pytest.approx(-526)
    assert label(9., 8000.)["status"] == "held"
    # Between the two limits a solved point carries the label and follows the fit.
    point = power.operating_point(9., STANDARD_ATMOSPHERE, required_thrust_n=4.)
    assert 6043 < point["rpm"] < 7453 and point["propeller_table"]["status"] == "extrapolated"
    strict = _kde_folding("refuse").operating_point(9., STANDARD_ATMOSPHERE, required_thrust_n=4.)
    assert point["thrust_n"] == strict["thrust_n"] and point["rpm"] == strict["rpm"]


def test_table_labels_follow_reynolds_number_not_rpm():
    from planeopt.atmosphere import Atmosphere

    # Warm air lowers the Reynolds number, so 6,100 rpm stays inside the runs measured up to 6,044 rpm.
    power = _kde_folding(prop="aero-naut-camcarbon-z-9x5-folding")
    top = propulsion.PropTable("uiuc_ancf_9x5").meta["measured_ranges"]["wind_tunnel"]["re_range"][1]
    # Standard pressure at 150 m.
    warm, cold = (power.operating_point(12., Atmosphere.from_pressure_temperature(99536., kelvin),
                                        required_thrust_n=1.5) for kelvin in (293.15, 273.15))
    assert warm["rpm"] > 6044 and warm["re_75"] < top
    assert warm["propeller_table"]["status"] == "measured"
    assert cold["re_75"] > top and cold["propeller_table"]["status"] == "extrapolated"
    assert cold["propeller_table"]["re_beyond_data"] == pytest.approx(cold["re_75"] - top)


def test_table_labels_do_not_call_computed_or_missing_data_measured(monkeypatch):
    computed = _kde_folding(prop="aero-naut-camcarbon-8x4-folding").operating_point(9., STANDARD_ATMOSPHERE)
    assert computed["propeller_table"]["status"] == "computed"
    assert computed["propeller_table"]["data"] == "computed table"

    power = _kde_folding()
    meta = propulsion.PropTable("uiuc_ancf_9x6").meta
    tunnel_only = {"wind_tunnel": meta["measured_ranges"]["wind_tunnel"]}
    monkeypatch.setitem(meta, "measured_ranges", tunnel_only)
    static = power._channel_at_speed(0., STANDARD_ATMOSPHERE, None).describe(5000. / 60)
    assert static["status"] == "extrapolated" and static["data"] == "static runs"
    assert static["data_rpm_max"] is None and static["rpm_beyond_data"] is None
    assert "does not record which of its runs" in static["basis"]
    monkeypatch.delitem(meta, "measured_ranges")
    held = power.operating_point(9., STANDARD_ATMOSPHERE)["propeller_table"]
    assert held["status"] == "held" and held["rpm_beyond_data"] is None


def test_held_policy_leaves_cruise_inside_the_table_unchanged():
    held = _kde_folding().operating_point(12., STANDARD_ATMOSPHERE, required_thrust_n=1.5, auxiliary_power_w=2.)
    strict = _kde_folding(None).operating_point(12., STANDARD_ATMOSPHERE, required_thrust_n=1.5, auxiliary_power_w=2.)
    label = held.pop("propeller_table")
    assert label["status"] == "measured" and "coefficient_rpm" not in label
    assert held == strict
    assert "propeller_table" not in strict


def test_held_policy_keeps_the_advance_ratio_range_strict():
    power = _kde_folding()
    jmax = propulsion.PropTable("uiuc_ancf_9x6").meta["j_range"][1]
    with pytest.raises(ValueError, match="outside the fitted propeller domain"):
        # A tiny thrust at speed needs a slower propeller than J's upper bound allows.
        power.operating_point(25., STANDARD_ATMOSPHERE, required_thrust_n=.05)
    point = power.operating_point(25., STANDARD_ATMOSPHERE, required_thrust_n=1.)
    assert point["j"] <= jmax


def test_held_policy_labels_each_channel_of_a_mixed_installation():
    from planeopt.mvp_power import InstalledPower

    channels = [("kde2315xf-965", prop, "skywalker-30-mini")
                for prop in ("aero-naut-camcarbon-9x6-folding", "aero-naut-camcarbon-z-9x5-folding")]
    power = InstalledPower.from_catalog(catalog_parts(CATALOG), channels, "tattu-funfly-1300", allow_proposed=True,
                                        usable_energy_multiplier=RESERVE, table_above_range="hold_top_re")
    point = power.operating_point(0., STANDARD_ATMOSPHERE)
    assert [motor["propeller_table"]["status"] for motor in point["motor_operating_points"]] == ["held", "held"]
    strict = InstalledPower.from_catalog(catalog_parts(CATALOG), channels, "tattu-funfly-1300", allow_proposed=True,
                                         usable_energy_multiplier=RESERVE)
    with pytest.raises(ValueError):
        strict.operating_point(0., STANDARD_ATMOSPHERE)
    with pytest.raises(ValueError, match="policy must be one of"):
        InstalledPower.from_catalog(catalog_parts(CATALOG), channels, "tattu-funfly-1300", allow_proposed=True,
                                    usable_energy_multiplier=RESERVE, table_above_range="extrapolate")


def test_measured_folding_table_refuses_full_throttle_beyond_its_rpm_and_solves_cruise():
    from planeopt.mvp_power import InstalledPower

    power = InstalledPower.from_catalog(
        catalog_parts(CATALOG), [("cobra-2808-30", "aero-naut-camcarbon-9x6-folding", "skywalker-20-mini")],
        "tattu-funfly-1300", allow_proposed=True, usable_energy_multiplier=RESERVE,
    )
    with pytest.raises(ValueError, match="outside the fitted propeller domain"):
        power.operating_point(0, STANDARD_ATMOSPHERE)
    cruise = power.operating_point(12, STANDARD_ATMOSPHERE, required_thrust_n=1.5)
    assert cruise["thrust_n"] == pytest.approx(1.5)
    assert cruise["rpm"] < 7453
