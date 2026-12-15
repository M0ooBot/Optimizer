"""Ready-queue dependency replays using bounded jobs and real mission aggregation."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from time import perf_counter, sleep

import pytest

from planeopt.fw_m5_schedule import run_ready_queue
from planeopt.fw_successor_flow import run_flow5
from planeopt.fw_successor_mission import build_roster, merge_mission_batches, run_mission
from planeopt.fw_successor_reduction import build_reduction
from test_fw_successor_mission import BINDING, Direct, mission  # noqa: F401


class Trim(Direct):
    def trim(self, condition, mode, initial):
        state = super().trim(condition, mode, initial)
        if condition["phase"] == "cruise" and condition["day"] == "cold" and mode == "level":
            state["elevator_deg"] = 11.
        if mode in ("level", "steady"):
            state.update(thrust_n=1., electrical_power_w=condition["cg_xyz_m"][0],
                         state_id=str(condition["cg_xyz_m"]),
                         profile=dict(coverage={"complete": True}, drag_budget={"supports_dependent_power": True}))
        return state


def replay(mission, *, workers=5, memory=12288, delays=None, flow=True, real_pool=False, switches=()):
    delays = delays or {}
    events, submissions = [], []

    def case(scope, prior):
        start = perf_counter()
        key, = scope
        sleep(delays.get(key, 0))
        reduction = build_reduction(switches, mission, prior=prior) if switches else None
        batch = run_mission(mission, Trim(), scope=scope, prior=prior, bindings=BINDING, reduction=reduction)
        return batch, {key: {}}, dict(scope=scope, started=start, finished=perf_counter())

    def sweep():
        start = perf_counter()
        return dict(started=start, finished=perf_counter())

    def compare(phase, prior):
        part = run_flow5(prior, mission=mission, enabled=False, prepared=None, worker=None, output=None,
                         phases=(phase,))
        part["comparisons"][phase] = dict(case_id=part["selection"][phase]["selected"]["case_id"])
        part["counts"]["cases"] = 1
        return part

    operations = dict(case=case, vsm=sweep, flow=compare)
    if real_pool:
        import os
        from planeopt.fw_m5_pool import RequestPool

        if not hasattr(os, "sched_getaffinity") or len(os.sched_getaffinity(0)) < workers:
            pytest.skip("Linux worker pool requires sufficient CPU affinity")
        executor = RequestPool(operations, lambda: None, (), workers=workers, cpu_slots=workers,
                               memory_mib=memory)
    else:
        executor = ThreadPoolExecutor(max_workers=workers)
    with executor as pool:
        def submit(key, name, *args):
            if real_pool:
                return pool.submit(key, name, *args, memory_mib=64)
            return pool.submit(operations[name], *args)
        def submit_case(scope, prior, evidence, *, memory_mib):
            submissions.extend(scope)
            return submit(scope[0], "case", scope, prior)

        def submit_sweep():
            submissions.append("vsm")
            return submit("vsm", "vsm")

        def submit_flow(phase, prior, evidence):
            submissions.append(f"flow5.{phase}")
            return submit(f"flow5.{phase}", "flow", phase, prior)

        result = run_ready_queue(mission, submit_case=submit_case, submit_sweep=submit_sweep,
                                 submit_flow=submit_flow, workers=workers, memory_mib=memory,
                                 switches=switches, emit=lambda **event: events.append(event), drain=lambda: None,
                                 flow_enabled=flow)
    return result, events, submissions


def test_opening_dependencies_and_independent_diagnostics(mission):
    forward = "warm-expected.cruise.pack_forward.off"
    aft = "warm-expected.cruise.pack_aft.off"
    early = "warm-expected.grid.grid-8.off"
    slow_grid = "warm-expected.grid.grid-1.off"
    slow_cruise = "warm-expected.cruise.pack_aft.level"
    slow_variation = "cold-high.cruise.pack_aft.off"
    result, events, submissions = replay(
        mission, delays={forward: .03, aft: .01, slow_grid: .12, slow_cruise: .07, slow_variation: .15})
    assert submissions[:6] == [forward, aft, "warm-expected.launch.initial.off",
                               "warm-expected.launch.established.off", "vsm", early]
    trace = result["trace"]
    assert trace[early]["submitted_at"] < trace[slow_grid]["completed_at"]
    assert trace[early]["completed_at"] < trace[slow_variation]["completed_at"]
    assert trace["flow5.climb"]["ready_at"] < trace[slow_cruise]["completed_at"]
    assert result["flow5"]["counts"]["cases"] == 2
    provisional = result["observations"]["provisional_cg_stability"]
    assert provisional["grid"][slow_grid] == {"status": "pending"}
    complete = result["observations"]["preliminary_cg_stability"]
    assert complete["at"] > provisional["at"]
    assert all(row["status"] != "pending" for row in complete["grid"].values())
    assert all(row["reasons"]["W6"] and row["reasons"]["W12"] for row in complete["cruise"].values())
    invalidations = [event for event in events if event["event"] == "provisional_roll_invalidated"]
    assert any(event["common_deg"] < event["previous_common_deg"] for event in invalidations)
    merged = merge_mission_batches(mission, result["batches"])
    rows = build_roster(mission)
    phases = (
        [row["id"] for row in rows if row["primary"] and row["phase"] not in ("grid", "roll")],
        [row["id"] for row in rows if not row["primary"]],
        [row["id"] for row in rows if row["phase"] == "grid"],
        [row["id"] for row in rows if row["phase"] == "roll"],
    )
    batches = []
    prior = None
    for scope in phases:
        batch = run_mission(mission, Trim(), scope=scope, prior=prior, bindings=BINDING)
        batches.append(batch)
        prior = dict(batch, records={key: row for item in batches for key, row in item["records"].items()})
    baseline = merge_mission_batches(mission, batches)
    reversed_order, _, _ = replay(mission, delays={forward: .01, aft: .05, slow_grid: .08})
    reversed_result = merge_mission_batches(mission, reversed_order["batches"])
    assert result["flow5"]["selection"] == reversed_order["flow5"]["selection"]
    assert merged["report"] == reversed_result["report"]
    assert list(merged["records"]) == list(reversed_result["records"])
    assert merged["report"] == baseline["report"]
    assert merged["records"].keys() == baseline["records"].keys()
    assert merged["records"]["warm-expected.grid.grid-0.off"]["shared_from"] == forward


@pytest.mark.parametrize(("workers", "memory"), [(1, 12288), (5, 1792)])
def test_mission_variants_and_constrained_admission(mission, workers, memory):
    mission = deepcopy(mission)
    mission["launch"] = [mission["launch"][0] | {"speed_m_s": 9.}]
    result, _, _ = replay(mission, workers=workers, memory=memory)
    merged = merge_mission_batches(mission, result["batches"])
    roll = [row for row in merged["records"].values() if row["phase"] == "roll"]
    assert len(roll) == 24 and {row["condition"]["speed_m_s"] for row in roll} == {9.}
    trace = result["trace"]
    boundaries = sorted((entry[bound], sign * entry["memory_mib"], sign)
                        for entry in trace.values() if "submitted_at" in entry
                        for bound, sign in (("submitted_at", 1), ("completed_at", -1)))
    busy_mib = busy_workers = 0
    for _, memory_delta, worker_delta in boundaries:
        busy_mib += memory_delta
        busy_workers += worker_delta
        assert 0 <= busy_mib <= memory
        assert 0 <= busy_workers <= workers

    mission["launch"] = []
    without_launch, _, _ = replay(mission, workers=workers, memory=memory)
    assert without_launch["flow5"]["selection"]["climb"]["status"] == "absent"
    assert not any(".launch." in key for key in without_launch["trace"])
    mission["launch"] = [{"id": "declared", "speed_m_s": None, "source": ""}]
    with_gap, _, _ = replay(mission, workers=workers, memory=memory)
    merged = merge_mission_batches(mission, with_gap["batches"])
    assert {row["execution"] for row in merged["records"].values() if row["phase"] == "launch"} == {"declared-gap"}
    assert with_gap["flow5"]["selection"]["climb"]["status"] == "unresolved"


def test_permanent_memory_refusal(mission):
    with pytest.raises(ValueError, match="cannot fit alone"):
        replay(mission, memory=100)


def test_real_pool_request_preserves_report_and_flow_selection(mission):
    mission["variations"] = []
    mission["launch"] = []
    real, _, _ = replay(mission, workers=2, real_pool=True)
    thread, _, _ = replay(mission, workers=2)
    assert real["flow5"] == thread["flow5"]
    assert merge_mission_batches(mission, real["batches"])["report"] == (
        merge_mission_batches(mission, thread["batches"])["report"]
    )


def test_coincident_endpoints_and_final_roll_authority(mission):
    for placement in mission["primary"]["placements"]:
        if placement["id"].startswith("grid-"):
            placement["cg_xyz_m"] = mission["primary"]["placements"][0]["cg_xyz_m"]
    delayed = "cold-expected.cruise.pack_aft.level"
    result, events, _ = replay(mission, switches=("roll",), delays={delayed: .15})
    assert result["trace"]["warm-expected.grid.grid-8.off"]["memory_mib"] == 64
    provisional = result["observations"]["provisional_cg_stability"]
    assert all(provisional["grid"][f"warm-expected.grid.grid-{index}.off"]["status"] != "pending"
               for index in (0, 8))
    roll_authority = [event for event in events if event["event"] == "provisional_roll"]
    invalidations = [event for event in events if event["event"] == "provisional_roll_invalidated"]
    assert roll_authority and all(event["estimates"] for event in roll_authority)
    assert any(event["common_deg"] < event["previous_common_deg"] for event in invalidations)
    records = merge_mission_batches(mission, result["batches"])["records"]
    observed = {key for key, row in records.items() if row["phase"] == "roll" and row["execution"] == "dispatched"}
    assert observed == set(roll_authority[-1]["direct_candidates"])
    assert len(observed) == 12
    assert all(result["trace"][key]["submitted_at"] > result["trace"][delayed]["completed_at"] for key in observed)
