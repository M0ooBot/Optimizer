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


def replay(mission, *, retained=True, earlier_cruise_parents=False, workers=5, memory=12288, delays=None, flow=True, real_pool=False, switches=(), alias_verifier=None, immediate_alias=True,
           prioritize_cg=False):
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
                               memory_mib=memory, retained=retained)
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
                                 flow_enabled=flow, verify_alias=alias_verifier, immediate_alias=immediate_alias,
                                 prioritize_cg=prioritize_cg, earlier_cruise_parents=earlier_cruise_parents)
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


@pytest.mark.parametrize(("retained", "earlier"), [(True, False), (False, False), (True, True)])
def test_real_pool_request_preserves_report_and_flow_selection(mission, retained, earlier):
    flags = dict(workers=2, switches=("roll",), prioritize_cg=True)
    real, events, _ = replay(mission, real_pool=True, retained=retained, earlier_cruise_parents=earlier, **flags)
    thread, baseline_events, _ = replay(mission, **flags)
    observed = merge_mission_batches(mission, real["batches"])
    baseline = merge_mission_batches(mission, thread["batches"])
    assert real["flow5"] == thread["flow5"]
    assert observed["report"] == baseline["report"]
    assert observed["records"].keys() == baseline["records"].keys()
    for kind in ("provisional_cg_stability", "preliminary_cg_stability", "case"):
        assert {event.get("case_id") for event in events if event["event"] == kind} == {
            event.get("case_id") for event in baseline_events if event["event"] == kind
        }


def test_coincident_endpoints_and_final_roll_authority(mission):
    for placement in mission["primary"]["placements"]:
        if placement["id"].startswith("grid-"):
            placement["cg_xyz_m"] = mission["primary"]["placements"][0]["cg_xyz_m"]
    delayed = "cold-expected.cruise.pack_aft.level"
    result, events, _ = replay(mission, switches=("roll",), delays={delayed: .15})
    assert result["trace"]["warm-expected.grid.grid-8.off"]["memory_mib"] == 0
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


def test_alias_publishes_with_other_workers_busy_and_uses_no_slot(mission):
    forward = "warm-expected.cruise.pack_forward.off"
    aft = "warm-expected.grid.grid-8.off"
    alias = "warm-expected.grid.grid-0.off"
    delayed = ["warm-expected.cruise.pack_aft.off", "warm-expected.launch.initial.off",
               "warm-expected.launch.established.off"]
    result, events, submissions = replay(mission, delays={forward: .12, **dict.fromkeys(delayed, .27)})
    trace = result["trace"]
    assert trace[alias]["kind"] == "alias"
    assert trace[alias]["dependencies"] == [forward]
    assert trace[alias]["shared_from"] == forward
    assert "submitted_at" not in trace[alias]
    assert alias not in submissions
    assert all(alias not in job["scope"] for job in result["jobs"])
    assert result["evidence"][alias] == dict(worker=None, case=None, attempts={}, missing_native=[])
    event, = [event for event in events if event.get("case_id") == alias]
    assert event["execution"] == "reused" and event["counts"] == {}
    assert all(trace[key]["submitted_at"] < event["at"] < trace[key]["completed_at"] for key in delayed)
    assert trace[alias]["completed_at"] < trace["warm-expected.cruise.pack_forward.level"]["submitted_at"]
    assert result["observations"]["provisional_cg_stability"]["at"] >= max(event["at"], trace[aft]["completed_at"])
    merged = merge_mission_batches(mission, result["batches"])
    assert merged["records"][alias]["observation_hashes"] == merged["records"][forward]["observation_hashes"]


def test_bad_source_does_not_forward(mission):
    checked = []

    def reject(source, paths):
        assert paths == {}
        checked.append(source["id"])
        raise ValueError("Exact alias source evidence differs")

    with pytest.raises(ValueError, match="Exact alias source evidence differs"):
        replay(mission, alias_verifier=reject)
    assert checked == ["warm-expected.cruise.pack_forward.off"]


def test_runtime_alias_proof_rejects_altered_or_incomplete_evidence(mission):
    from tools.fw_m3_benchmark import sparse
    from tools.fw_m3_benchmark_evidence import encoded
    from tools.fw_m5_runtime import verify_exact_alias

    key = "warm-expected.cruise.pack_forward.off"
    record = run_mission(mission, Trim(), scope=[key], bindings=BINDING)["records"][key]
    expected = sparse(record)
    paths = dict(case="proof", missing_native=[], attempts={"1": {}})
    verify_exact_alias(expected, paths, fetch=lambda _: encoded(record))
    with pytest.raises(ValueError, match="incomplete evidence"):
        verify_exact_alias(expected, paths | {"attempts": {}}, fetch=lambda _: encoded(record))
    altered = dict(record, state=dict(record["state"], loads={"strips": []}))
    with pytest.raises(ValueError, match="source evidence differs"):
        verify_exact_alias(expected, paths, fetch=lambda _: encoded(altered))


def test_offline_endpoint_replay_keeps_real_and_counterfactual_receipts_distinct():
    from tools.fw_m5_alias_replay import AFT_ENDPOINT, FORWARD_ALIAS, FORWARD_SOURCE, replay

    events = [
        dict(event="case", case_id=FORWARD_SOURCE, received_s=37.35, execution="dispatched"),
        dict(event="case", case_id=AFT_ENDPOINT, received_s=44.59, execution="dispatched"),
        dict(event="case", case_id=FORWARD_ALIAS, received_s=147.8607, execution="reused", counts={}),
        dict(event="provisional_cg_stability", received_s=147.8608,
             grid={key: dict(status="supported", W2={"assessment": "marginal"})
                   for key in (AFT_ENDPOINT, FORWARD_ALIAS)},
             cruise={FORWARD_SOURCE: dict(W6="fail", W12="fail")}),
    ]
    result = replay(events)
    assert result["recorded_provisional_cg_receipt_s"] == 147.8608
    assert result["immediate_alias_availability_proxy_s"] == 44.59
    assert result["difference_from_proxy_s"] == pytest.approx(103.2708)
    events[2]["counts"] = {"operating_points": 1}
    with pytest.raises(ValueError, match="verified forward alias"):
        replay(events)


def test_cg_priority_keeps_opening_and_verdicts(mission):
    baseline, _, original_order = replay(mission)
    selected, _, selected_order = replay(mission, prioritize_cg=True)
    assert original_order[:5] == selected_order[:5]
    assert selected_order.index("warm-high.cruise.pack_forward.off") < original_order.index(
        "warm-high.cruise.pack_forward.off")
    assert merge_mission_batches(mission, baseline["batches"])["report"] == merge_mission_batches(
        mission, selected["batches"])["report"]
    assert selected["evidence"].keys() == baseline["evidence"].keys()
    assert selected["flow5"]["selection"] == baseline["flow5"]["selection"]


def test_followup_arms_hold_roster_and_results_while_isolating_alias_dispatch(mission):
    results = []
    for immediate_alias, prioritize_cg in ((False, False), (True, False), (True, True)):
        result, _, submissions = replay(mission, switches=("roll",), immediate_alias=immediate_alias,
                                        prioritize_cg=prioritize_cg)
        key = "warm-expected.grid.grid-0.off"
        trace = result["trace"][key]
        assert trace["dependencies"] == ["warm-expected.cruise.pack_forward.off"]
        assert trace["priority"] == 8
        assert (key in submissions) is not immediate_alias
        assert ("submitted_at" in trace) is not immediate_alias
        assert trace["memory_mib"] == (0 if immediate_alias else 64)
        assert result["evidence"].keys() == result["trace"].keys() - {"vsm", "flow5.cruise", "flow5.climb"}
        merged = merge_mission_batches(mission, result["batches"])
        assert merged["records"][key]["execution"] == "reused"
        assert merged["records"][key]["counts"] == {}
        assert merged["records"][key]["shared_from"] == "warm-expected.cruise.pack_forward.off"
        results.append((merged["report"], result["flow5"]["selection"]))
    assert results[0] == results[1] == results[2]


@pytest.mark.parametrize(("config", "immediate_alias", "prioritize_cg"), [
    ({}, True, False),
    ({"immediate_alias": False, "prioritize_cg": False}, False, False),
    ({"immediate_alias": True, "prioritize_cg": False}, True, False),
    ({"immediate_alias": True, "prioritize_cg": True}, True, True),
])
def test_runtime_passes_bound_followup_flags(monkeypatch, config, immediate_alias, prioritize_cg):
    from types import SimpleNamespace

    from tools import fw_m5_runtime

    runtime = fw_m5_runtime.Runtime.__new__(fw_m5_runtime.Runtime)
    runtime.config = config
    runtime.args = SimpleNamespace(workers=5, switches=("powered", "roll"), flow5=True)
    runtime.executor = SimpleNamespace(memory_mib=12288)
    monkeypatch.setattr(fw_m5_runtime, "run_ready_queue", lambda mission, **options: options)
    options = runtime.queue({}, lambda key: b"", lambda: None)
    assert options["immediate_alias"] is immediate_alias
    assert options["prioritize_cg"] is prioritize_cg
    assert options["switches"] == ("powered", "roll")


def test_cruise_parents_bypass_promoted_grid_while_preserving_opening_and_fairness():
    from planeopt.fw_m5_schedule import dispatch_key

    parent = dispatch_key(12, "cruise", 10., 2, prioritize_cg=True, cruise_parent=True)
    younger = dispatch_key(11, "cruise", 11., 2, prioritize_cg=True, cruise_parent=True)
    grid = dispatch_key(8, "grid", 0., 2, prioritize_cg=True)
    launch = dispatch_key(6, "launch", 12., 2, prioritize_cg=True)
    other = dispatch_key(12, "fast", 0., 3, prioritize_cg=True)
    assert launch < other < parent < younger < grid
    assert dispatch_key(0, "cruise", 0., 0, prioritize_cg=True, cruise_parent=True) < launch
    assert grid < dispatch_key(12, "cruise", 10., 2, prioritize_cg=True)
