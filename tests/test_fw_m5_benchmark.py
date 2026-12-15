from tools.fw_m5_benchmark import cg_timings, schedule


def test_balanced_order_keeps_the_shared_arm_in_the_middle():
    rounds = dict(schedule())
    assert len(rounds) == 4
    assert rounds["cold"] == rounds["warm-2"] == tuple(reversed(rounds["warm-1"]))
    assert rounds["warm-1"] == rounds["warm-3"]
    assert all(order[1] == "queue-powered-roll" for order in rounds.values())


def test_pending_grid_cannot_count_as_complete_cg():
    first, last, cruise = "warm.grid.grid-0.off", "warm.grid.grid-8.off", "warm.cruise.off"
    records = {first: {"phase": "grid"}, last: {"phase": "grid"}, cruise: {"phase": "cruise"}}
    grid = {key: {"status": "supported", "W2": {"assessment": "marginal"}} for key in (first, last)}
    assessments = {cruise: {"W6": "fail", "W12": "unresolved"}}
    events = [
        dict(event="provisional_cg_stability", grid=grid, cruise=assessments, received_s=30),
        dict(event="preliminary_cg_stability", grid=grid | {last: {"status": "pending"}},
             cruise=assessments, received_s=31),
        dict(event="preliminary_cg_stability", grid=grid, cruise=assessments, received_s=120),
    ]
    assert cg_timings(events, records) == {
        "provisional_cg_stability": 30, "preliminary_cg_stability": 120,
    }
