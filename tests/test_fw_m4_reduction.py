"""Exercise M4 dispatch without a native solver."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from planeopt.fw_successor_mission import build_roster, merge_mission_batches, observation_summary, run_mission
from planeopt.fw_successor_reduction import build_reduction, roll_schedule
from test_fw_successor_mission import BINDING, Direct, QUANTITIES, mission


class SignedDirect(Direct):
    def state(self, condition, pitch, roll):
        state = super().state(condition, pitch, roll)
        state["avl"]["stability"]["coefficients"].update(
            Clp=-1., Cnp=0., Clr=0., Cnr=0., CLd01=0.)
        return state


def test_disabled_reproduces_direct_observation_identity(mission):
    direct = run_mission(mission, SignedDirect(), bindings=BINDING)
    disabled = run_mission(mission, SignedDirect(), bindings=BINDING,
                           reduction=build_reduction([], mission))
    assert disabled["identity"] == direct["identity"]
    assert disabled["report"] == direct["report"]
    for key, record in direct["records"].items():
        assert disabled["records"][key]["observation_hashes"] == record["observation_hashes"]


def test_selective_roll_retains_roster_and_signed_governing_margin(mission):
    full = run_mission(mission, SignedDirect(), bindings=BINDING)
    roster = build_roster(mission)
    parents = {row["id"] for row in roster if row["phase"] != "roll"}
    first = run_mission(mission, SignedDirect(), scope=parents, bindings=BINDING,
                        reduction=build_reduction({"roll"}, mission))
    prior = observation_summary(first)
    second = run_mission(mission, SignedDirect(), scope=set(full["records"]) - parents, prior=prior,
                         bindings=BINDING, reduction=build_reduction({"roll"}, mission, prior=prior))
    report = merge_mission_batches(mission, [first, second])
    assert len(report["records"]) == 147
    estimated = [row for row in second["records"].values() if row["execution"] == "estimate-only"]
    tested = [row for row in second["records"].values() if row["execution"] == "dispatched"]
    assert len(tested) == 12
    assert len(estimated) == 36
    for row in estimated:
        assert row["counts"]["direct_evaluations"] == 0
        assert row["state"]["reduction_estimate"]["required_roll_deg"] == pytest.approx(row["sign"]*7.)
        assert row["state"]["assessment"] == "unresolved"
    for speed in {row["condition"]["speed_m_s"] for row in tested}:
        assert {(row["sign"], row["edge"]) for row in tested if row["condition"]["speed_m_s"] == speed} == {
            (sign, edge) for sign in (-1, 1) for edge in ("low", "nominal", "high")}
    w5 = report["report"]["requirements"]["W5"]
    assert w5["assessment"] == "unresolved"
    assert w5["governing_direct_setting"][1] == pytest.approx(
        full["report"]["requirements"]["W5"]["governing_direct_setting"][1])
    assert sum(row["execution"] == "declared-gap" for row in report["records"].values()) == 16


def test_tighter_common_travel_rechecks_affected_decisions_within_roster(mission):
    direct = run_mission(mission, SignedDirect(), bindings=BINDING)
    roster = build_roster(mission)
    travel = {f"elevon_{side}": {"min": stops[0], "max": stops[1]}
              for side, stops in mission["signed_control_stops_deg"].items()}
    band = QUANTITIES["pitch_trim_throw"]["pitch_trim_band"]
    helix = QUANTITIES["helix_angle"]["wingtip_helix_min"]
    estimates, selected = roll_schedule(roster, direct["records"], travel, band, helix, 14.)
    tighter, rechecked = roll_schedule(
        roster, direct["records"], travel, band, helix, 6., previous_common=14.)
    assert len(estimates) == len(tighter) == 48
    assert len(selected) == 12
    assert 12 < len(rechecked) <= 48
    assert all(row["travel_margin_deg"] < 0 for row in tighter.values())
    assert any(reason == "affected by tighter common travel" for reason in rechecked.values())


def test_tighter_common_travel_dispatches_rechecks_on_bound_waves(mission):
    mission["signed_control_stops_deg"] = {"left": [-12., 12.], "right": [-12., 12.]}
    roster = build_roster(mission)
    longitudinal = {row["id"] for row in roster if row["phase"] != "roll"}
    roll = {row["id"] for row in roster if row["phase"] == "roll"}
    options = {"previous_roll_common_deg": 14.}
    start = run_mission(mission, SignedDirect(), scope=longitudinal, bindings=BINDING,
                        reduction=build_reduction({"roll"}, mission, **options))
    prior = observation_summary(start)
    with pytest.raises(ValueError, match="bindings"):
        run_mission(mission, SignedDirect(), scope=roll, prior=prior, bindings=BINDING,
                    reduction=build_reduction({"roll"}, mission, prior=prior))
    finish = run_mission(mission, SignedDirect(), scope=roll, prior=prior, bindings=BINDING,
                         reduction=build_reduction({"roll"}, mission, prior=prior, **options))
    merged = merge_mission_batches(mission, [start, finish])
    assert start["identity"] == finish["identity"] == merged["identity"]
    rechecks = [row for row in finish["records"].values()
                if row["state"]["reduction_estimate"].get("direct_reason") == "affected by tighter common travel"]
    assert rechecks
    assert 12 < sum(row["execution"] == "dispatched" for row in finish["records"].values()) <= 48
    for row in rechecks:
        assert row["state"]["diagnostic_common_roll_deg"] == pytest.approx(6.)
        assert row["state"]["attempts"]
        assert 0 < row["counts"]["direct_evaluations"] <= 9
        assert row["state"]["travel_margin_deg"] == pytest.approx(-1.)
    assert merged["report"]["requirements"]["W5"]["assessment"] == "unresolved"


def test_roll_prefers_calculable_limits_and_preserves_unsupported_estimates(mission):
    class MissingOffDamping(SignedDirect):
        def trim(self, condition, mode, initial):
            result = super().trim(condition, mode, initial)
            if mode == "off":
                del result["avl"]["stability"]["coefficients"]["Clp"]
            return result

    result = run_mission(mission, MissingOffDamping(), bindings=BINDING,
                         reduction=build_reduction({"roll"}, mission))
    roll = [row for row in result["records"].values() if row["phase"] == "roll"]
    tested = [row for row in roll if row["execution"] == "dispatched"]
    unsupported = [row for row in roll if row["state"]["reduction_estimate"]["status"] == "unsupported"]
    assert len(tested) == len(unsupported) == 12
    assert all(row["state"]["reduction_estimate"]["status"] == "estimated" for row in tested)
    assert all(row["execution"] == "estimate-only" and row["state"]["reduction_estimate"]["reason"]
               and not row["state"]["attempts"] for row in unsupported)
    assert result["report"]["requirements"]["W5"]["assessment"] == "unresolved"


def test_variations_leave_all_cruise_and_day_guards_paired(mission):
    direct = run_mission(mission, SignedDirect(), bindings=BINDING)
    reduced = run_mission(mission, SignedDirect(), bindings=BINDING,
                          reduction=build_reduction({"variations"}, mission))
    assert direct["identity"] != reduced["identity"]
    assert reduced["report"]["day_guards"] == direct["report"]["day_guards"]
    assert reduced["report"]["cruise_stability"] == direct["report"]["cruise_stability"]
    for key, record in reduced["records"].items():
        assert record["checks"] == direct["records"][key]["checks"]
        if not record["primary"]:
            estimate = record.get("reduction_estimate") or record["state"]["reduction_estimate"]
            assert estimate["status"] == "unsupported"
            assert estimate["reason"]
    assert reduced["records"]["cold-expected.cruise.pack_aft.level"]["execution"] == "dispatched"
    assert reduced["records"]["warm-high.cruise.pack_aft.level"]["execution"] == "dispatched"
    with pytest.raises(ValueError, match="bindings"):
        run_mission(mission, SignedDirect(), scope=[], prior=reduced,
                    reduction=build_reduction({"roll"}, mission, prior=reduced), bindings=BINDING)
    changed = deepcopy(mission)
    changed["static"] = False
    with pytest.raises(ValueError, match="reduction"):
        run_mission(changed, SignedDirect(), scope=[], bindings=BINDING,
                    reduction=build_reduction({"roll"}, mission))


def test_variation_recomputes_local_section_conditions(mission, monkeypatch):
    from planeopt import fw_successor_reduction_variations as variations
    from planeopt.fw_successor_mission import _observation_hashes

    roster = build_roster(mission)
    row = next(item for item in roster if item["id"] == "warm-high.cruise.pack_aft.level")
    reference = next(item for item in roster if item["id"] == "warm-expected.cruise.pack_aft.level")
    row = deepcopy(row)
    base = reference["condition"]
    row["condition"].update(mass_kg=base["mass_kg"]*1.01, cg_xyz_m=base["cg_xyz_m"])
    condition = row["condition"]
    density = condition["atmosphere"]["density_kg_m3"]
    speed = condition["speed_m_s"]
    lift = base["mass_kg"] * variations.GRAVITY
    cl = lift / (.5*density*speed**2)
    state = dict(
        status="supported", gamma_deg=0., alpha_deg=3., elevator_deg=2., motor_up_n=0., motor_forward_n=0.,
        thrust_body_n=[0., 0., 0.], thrust_moment_body_nm=[0., 0., 0.], condition={"fins": False},
        loads={"totals": {"lift_n": lift, "force_body_n": [0., 0., -lift], "coefficients": {"CLtot": cl}}},
        avl={"reference": {"dimensions": {"area_m2": 1., "chord_m": 1.}},
             "stability": {"coefficients": {"CLa": 4., "Cma": -.4, "CLd01": .01, "Cmd01": -.01}},
             "moment": {"body_about_cg_nm": [0., 0., 0.]}},
        profile={"coverage": {"complete": True}, "strips": [
            {"strip_id": 1, "side": "left", "leading_edge_xyz_m": [.1, -.5, 0.],
             "area_m2": 1., "chord_m": .25, "target_cl": cl}]},
    )
    source = dict(reference, state=state, execution="dispatched", observation_hashes=_observation_hashes(state))
    tensor = [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]
    air = SimpleNamespace(rho=density, provenance=lambda: condition["atmosphere"],
                          asb=lambda: SimpleNamespace(speed_of_sound=lambda: 325.),
                          reynolds=lambda v, c: 245_000.)
    evaluator = SimpleNamespace(
        _inputs=lambda bound: (speed, bound["mass_kg"], bound["cg_xyz_m"], air),
        mass_at=lambda place, level: SimpleNamespace(missing=False, mass_kg=condition["mass_kg"],
                                                    cg_xyz_m=condition["cg_xyz_m"], inertia_kg_m2=tensor),
        prepared=object(), legacy_hinge=False, cutoff=None, profile_window=(-7., 8.))
    monkeypatch.setattr(variations, "_wing_geometry", lambda prepared, fins: (None, [], None))
    monkeypatch.setattr(variations, "_strip_geometry", lambda *args, **kwargs: (0, 0., []))
    monkeypatch.setattr(variations, "_effective_section", lambda *args: (object(), "sha"))
    calls = []

    def match(demands, **options):
        calls.extend(demands)
        assert options["window"] == (-7., 8.)
        return {1: {"section_cd": .01}}, {}

    monkeypatch.setattr(variations, "_match_sections", match)
    estimate, seed = variations.variation_estimate(
        row, roster, {source["id"]: observation_summary(source)}, evaluator, QUANTITIES, None, {}, None,
        lambda key: source)
    assert estimate["status"] == "estimated"
    assert estimate["inertia_kg_m2"] == tensor
    assert estimate["section_support"]["supported_area_m2"] == pytest.approx(1.)
    assert calls[0][3:] == pytest.approx((245_000., speed/325., cl*1.01))
    assert estimate["checks"]["W2"]["conditional"]
    for check in ("W6", "W11", "W12"):
        assert estimate["checks"][check]["assessment"] == "unresolved"
        assert "Direct varied" in estimate["checks"][check]["reason"]
    assert seed is None



def test_combined_powered_arm_uses_bound_off_seed(mission, monkeypatch):
    from planeopt import fw_successor_reduction_powered as powered
    from planeopt import fw_successor_reduction_variations as variations

    def local_variation(row, *args):
        estimate = {"status": "estimated"}
        if row["mode"] == "level":
            return estimate, dict(mode="off", alpha_deg=.123, elevator_deg=.456)
        return estimate, None

    captured = {}

    def powered_trim(evaluator, row, initial, **options):
        captured[row["id"]] = initial
        return evaluator.trim(row["condition"], mode=row["mode"], initial=initial)

    monkeypatch.setattr(variations, "variation_estimate", local_variation)
    monkeypatch.setattr(powered, "trim_powered", powered_trim)
    result = run_mission(mission, SignedDirect(), bindings=BINDING,
                         reduction=build_reduction({"powered", "variations"}, mission))
    key = "warm-high.cruise.pack_aft.level"
    record = result["records"][key]
    assert captured[key] == result["records"][record["seed"]]["state"]
    assert captured[key]["mode"] == "off"
    assert captured[key]["alpha_deg"] != .123
    assert record["state"]["reduction_estimate"]["seed_role"] == "unused"
