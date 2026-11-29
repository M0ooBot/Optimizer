import pytest

from planeopt.mvp_mission import ground_roll, mission_energy, payload_search


def test_constant_net_force_matches_hand_calculation_and_energy():
    mass = 1.5
    def forces(v):
        return 7, 0, .5, 120, 10
    ground = ground_roll(mass, 7, .04, forces, liftoff_to_stall=1.1)
    net = 7 - .5 - .04 * mass * 9.80665
    assert ground["distance_m"] == pytest.approx(mass * 7.7**2 / (2 * net))
    assert ground["energy_wh"] == pytest.approx(120 * ground["time_s"] / 3600)
    trip = mission_energy(ground, mass, climb_speed_ms=10, climb_thrust_n=6, climb_drag_n=3,
                          climb_power_w=150, cruise_power_w=30, approach_power_w=20, approach_s=20,
                          duration_s=240., climb_height_m=30.48, climb_angle_max_deg=15.)
    assert sum(s["time_s"] for s in trip["segments"].values()) == pytest.approx(240)
    stopped = ground_roll(1, 7, .04, lambda v: (0, 0, 1, 120, 10), liftoff_to_stall=1.1)
    assert not stopped["reached_liftoff"]


def test_payload_search_multiple_passing_islands_and_unknown():
    def islands(m):
        return ((.1 <= m <= .24) or (.5 <= m <= .82), "R5")
    best = payload_search(1, islands)
    assert best["non_monotonic_scan"] and best["payload_kg"] == pytest.approx(.24, abs=.001)
    assert best["reason"] == "R5"
    assert payload_search(1, lambda m: (True, "passes"))["reason"] == "R1 weight cap"
    result = payload_search(1, lambda m: (True, "") if m < .5 else (None, "No spar evidence"))
    assert result["payload_kg"] is None and result["confirmed_lower_bound_kg"] > 0


@pytest.mark.parametrize("known_failure", [False, True])
def test_unknown_sample_breaks_the_first_connected_payload_bracket(known_failure):
    def assess(mass):
        if .4 <= mass < .6:
            return None, "R5 missing trim evidence"
        if known_failure and .19 < mass < .4:
            return False, "R5 outside margin window"
        return True, None

    result = payload_search(1, assess, intervals=5)
    assert result["unassessed_sample"] == {"payload_kg": .4, "reason": "R5 missing trim evidence"}
    assert result["non_monotonic_scan"] == known_failure
    if known_failure:
        assert result["payload_kg"] == pytest.approx(.19, abs=.001)
        assert result["failing_must"] == "R5"
    else:
        assert result["payload_kg"] is None
        assert result["status"] == "cannot assess"
        assert result["confirmed_lower_bound_kg"] < .4



@pytest.mark.parametrize(("upper_cutoff", "expected_payload", "limiter"), [
    (1.1, 1., "R1 weight cap"),
    (.75, .75, "R6 outside trim range"),
])
def test_leading_failures_are_reported_below_the_selected_payload(upper_cutoff, expected_payload, limiter):
    def assess(mass):
        if mass < .2:
            return False, "R5 aft CG outside margin window"
        if mass > upper_cutoff:
            return False, "R6 outside trim range"
        return True, None

    result = payload_search(1, assess)
    assert result["payload_kg"] == pytest.approx(expected_payload, abs=.001)
    assert result["reason"] == limiter
    assert result["non_monotonic_scan"]
    assert result["failing_must"] == "R5"
    assert result["failing_interval"] == {
        "lower_payload_kg": 0., "upper_payload_kg": .1, "reentry_payload_kg": .2,
    }
