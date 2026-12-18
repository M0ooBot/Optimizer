"""Exercise the draft routes with a simulated pool. Never start a numerical process."""

from concurrent.futures import Future
from copy import deepcopy
from hashlib import sha256

import pytest

from planeopt import fw_m5_pool, fw_successor_runtime as runtime, fw_successor_mission as model
from planeopt import fw_successor_reduction_powered as reduced, fw_successor_runtime_worker as worker
from planeopt.fw_results_observation import observation_summary
from planeopt.fw_successor_optional import optional_policy, plan_optional
from planeopt.fw_successor_reduction import build_reduction
from test_fw_successor_optional import direct_plan


class DirectDouble:
    quantities = {}

    def __init__(self, bindings):
        self.mission_bindings = bindings

    def close(self):
        pass

    def trim(self, condition, mode, initial):
        if mode == "static":
            return dict(status="supported", thrust_to_weight=.6)
        pitch = {"off": 0., "level": 2., "full": 3., "steady": 4.}[mode]
        effectiveness = {"off": .016, "level": .003, "full": .012, "steady": .009}[mode]
        derivatives = dict(CLa=4., Cma=-.4, Clp=-.25, Clr=0., Cnp=0., Cnr=0., Cld02=effectiveness, Cnd02=0.)
        return dict(status="supported", aero_status="supported", mode=mode,
                    installed_propulsion={"mode": mode}, alpha_deg=0., elevator_deg=pitch,
                    normal_residual_n=0., pitch_residual_nm=0., lift_n=9., thrust_n=0. if mode == "off" else 1.,
                    avl=dict(stability={"coefficients": derivatives}))


def fixture(monkeypatch):
    calls = []

    class SimulatedContext:
        def __init__(self, options, mission, roster, events, deadline):
            self.options, self.mission, self.roster = options, mission, roster
            bindings = dict(routine_policy=options["configuration"], native_diagnostics=options["diagnostics"])
            if "optional_policy" in options:
                bindings["optional_policy"] = options["optional_policy"]
            self.evaluator = DirectDouble(bindings)

        def case(self, scope, prior, evidence, switches):
            key, = scope
            force = key in self.options["rechecked"]
            calls.append((key, switches, force))
            reduction = build_reduction(switches, self.mission, prior=prior) if switches else None
            batch = model.run_mission(self.mission, self.evaluator, roster=self.roster, scope=scope,
                                      prior=prior, run_id=self.options["mission_run_id"], reduction=reduction,
                                      routine=True, force_direct=force, quantities=self.mission["quantities"])
            return observation_summary(batch), {key: {"attempts": {}}}, dict(started=0., finished=0.)

    class SimulatedPool:
        events = ()
        peak_rss_bytes = peak_idle_rss_bytes = 0

        def __init__(self, operations, initializer, args, **kwargs):
            self.context = SimulatedContext(*args)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def shutdown(self, *, cancel):
            assert cancel

        def submit(self, key, method, *args, memory_mib):
            assert method == "case", "A numerical diagnostic should not run in this test"
            future = Future()
            future.set_result(self.context.case(*args))
            return future

    def trim_powered(evaluator, row, seed, **kwargs):
        assert seed is not None
        return dict(evaluator.trim(row["condition"], row["mode"], seed), direct_evaluations=0,
                    powered_prediction=dict(power_lookups=4, local_iterations=72))

    def solve_roll(evaluator, condition, parent, offset, sign, travel, band, target, common):
        return dict(status="supported", assessment="pass", travel_margin_deg=2., attempts=[])

    monkeypatch.setattr(worker, "WorkContext", SimulatedContext)
    monkeypatch.setattr(fw_m5_pool, "RequestPool", SimulatedPool)
    monkeypatch.setattr(fw_m5_pool, "memory_capacity_mib", lambda: (12288, 12288))
    monkeypatch.setattr(runtime, "_diagnostics", lambda *args: dict(vsm=None, flow5=False, flow5_sha256=None, gaps={}))
    monkeypatch.setattr(reduced, "trim_powered", trim_powered)
    monkeypatch.setattr(model, "solve_roll", solve_roll)
    return calls


@pytest.mark.parametrize("name", ["stock-direct-v1", "stock-powered-v1", "stock-roll-v1", "stock-reduced-v1"])
def test_route_and_child_remain_within_explicit_bounds(tmp_path, monkeypatch, name):
    calls = fixture(monkeypatch)
    base = direct_plan()
    base.mission["signed_control_stops_deg"] = dict(left=[-18., 18.], right=[-18., 18.])
    policy = optional_policy(name) if name != "stock-direct-v1" else None
    plan = plan_optional(base, policy) if policy is not None else base
    switches = policy.switches if policy is not None else ()
    avl = tmp_path / "must-not-run"
    avl.write_bytes(b"test only")
    avl.chmod(0o700)
    args = dict(opening=plan.preview["opening"], design=tmp_path, catalog_dir=tmp_path, avl_command=avl,
                workers=1, cpu_slots=1, memory_mib=9000,
                options={"configuration": name, "avl_sha256": sha256(b"test only").hexdigest()})
    result = runtime.run_routine(plan.mission, plan.roster, output=tmp_path/"parent", run_id="parent", **args)
    assert result["status"] == "completed"
    assert result["counts"]["avl"]["native_attempts_started"] == 0
    assert all(config == switches and not force for _, config, force in calls)
    data = result["mission"]
    picked = "day.launch.one.level"
    if "powered" in switches:
        assert result["allowances"]["avl_points_by_case"][picked] == 3
        assert result["counts"]["powered_prediction"]["cases"] > 0
        assert data["records"][picked]["state"]["powered_prediction"]["local_iterations"] == 72
    else:
        assert result["allowances"]["avl_points_by_case"][picked] == 12
        assert "powered_prediction" not in result["counts"]
    if "roll" in switches:
        predicted = [key for key,row in data["records"].items() if row["execution"] == "estimate-only"]
        assert predicted and result["counts"]["selective_roll"]["estimate_only"] == len(predicted)
        assert any(e["event"] == "observation" and e.get("observation_kind") == "signed-roll-estimate"
                   for e in result["trace"]["native_and_observations"])
        picked = predicted[0]
    else:
        assert "selective_roll" not in result["counts"]
    previous = deepcopy(data)
    calls.clear()
    child = runtime.run_routine(plan.mission, plan.roster, output=tmp_path/"child", run_id="child",
                                selected=[picked], prior=result, **args)
    assert calls == [(picked, switches, True)]
    assert child["mission"]["records"][picked]["execution"] == "dispatched"
    mode = data["records"][picked]["mode"]
    assert child["allowances"]["avl_points_by_case"][picked] == (9 if mode == "roll" else 12)
    assert "powered_prediction" not in child["mission"]["records"][picked]["state"]
    assert previous == data


def _options(tmp_path, base=None):
    base = direct_plan() if base is None else base
    base.mission["signed_control_stops_deg"] = dict(left=[-18., 18.], right=[-18., 18.])
    binary = tmp_path/"never-executed"
    binary.write_bytes(b"foil")
    binary.chmod(0o700)

    def plan_for(name):
        planned = plan_optional(base, optional_policy(name)) if name != "stock-direct-v1" else base
        return planned.mission, planned.roster, dict(
            opening=planned.preview["opening"], design=tmp_path, catalog_dir=tmp_path, avl_command=binary,
            workers=1, cpu_slots=1, memory_mib=9000,
            options={"configuration": name, "avl_sha256": sha256(b"foil").hexdigest()},
        )

    return plan_for


@pytest.mark.parametrize(("before", "after"), [
    ("stock-direct-v1", "stock-reduced-v1"),
    ("stock-reduced-v1", "stock-direct-v1"),
    ("stock-powered-v1", "stock-roll-v1"),
])
def test_cross_policy_parent_rejected_before_pool(tmp_path, monkeypatch, before, after):
    fixture(monkeypatch)
    plan_for = _options(tmp_path)
    mission, roster, args = plan_for(before)
    parent = runtime.run_routine(mission, roster, output=tmp_path/"parent", run_id="parent", **args)
    mission, roster, args = plan_for(after)
    calls = []

    def fail_pool(*args, **kwargs):
        calls.append("requested")
        pytest.fail("A cross-policy request must not be admitted")

    monkeypatch.setattr(fw_m5_pool, "RequestPool", fail_pool)
    with pytest.raises(ValueError, match="Recheck policy differs from the saved parent"):
        runtime.run_routine(mission, roster, output=tmp_path/"child", run_id="child",
                            selected=["day.launch.one.level"], prior=parent, **args)
    assert not calls and not (tmp_path/"child").exists()


def test_partial_stop_retracts_outstanding_roll_estimates(tmp_path, monkeypatch):
    fixture(monkeypatch)
    mission, roster, args = _options(tmp_path)("stock-roll-v1")
    observed = []

    def emit(**event):
        observed.append(event)

    def stopping():
        return any(event.get("observation_kind") == "signed-roll-estimate" for event in observed)

    result = runtime.run_routine(mission, roster, output=tmp_path/"partial", run_id="partial", emit=emit,
                                 stopping=stopping, **args)
    assert result["status"] == "partial"
    offered = {event["observation_id"] for event in observed
               if event.get("observation_kind") == "signed-roll-estimate"}
    closed = {event["observation_id"] for event in observed if event["event"] == "retraction"}
    assert offered and offered == closed
    assert all(event["reason"] == "Request stopped before the signed roll case was accounted for"
               for event in observed if event["event"] == "retraction")
    assert result["counts"]["avl"]["native_attempts_started"] == 0


def test_selected_full_direct_recheck_does_not_expand_prediction_seed(tmp_path, monkeypatch):
    calls = fixture(monkeypatch)
    mission, roster, args = _options(tmp_path)("stock-powered-v1")
    parent = runtime.run_routine(mission, roster, output=tmp_path/"parent", run_id="parent", **args)
    key = "day.launch.one.full"
    recorded = parent["mission"]["records"][key]
    partial = dict(parent, status="partial", mission=dict(parent["mission"], records={key: recorded}))
    calls.clear()
    child = runtime.run_routine(mission, roster, output=tmp_path/"child", run_id="child",
                                selected=[key], prior=partial, **args)
    assert child["status"] == "completed"
    assert calls == [(key, ("powered",), True)]
    assert child["allowances"]["avl_points_by_case"] == {key: 12}
    assert "powered_prediction" not in child["mission"]["records"][key]["state"]


def test_missing_declared_roll_prerequisite_settles_with_zero_native_work(tmp_path, monkeypatch):
    calls = fixture(monkeypatch)
    base = direct_plan()
    gap_id = "day.launch.same.full"
    next(row for row in base.roster if row["id"] == gap_id)["dispatch_gap"] = "No measured climb path"
    mission, roster, args = _options(tmp_path, base)("stock-roll-v1")
    parent = runtime.run_routine(mission, roster, output=tmp_path/"parent", run_id="parent", **args)
    previous = parent["mission"]["records"]
    assert previous[gap_id]["execution"] == "declared-gap"
    partial = dict(parent, status="partial", mission=dict(parent["mission"],
                   records={key: row for key, row in previous.items() if key != gap_id}))
    key = next(key for key, row in previous.items() if row["execution"] == "estimate-only")
    calls.clear()
    child = runtime.run_routine(mission, roster, output=tmp_path/"child", run_id="child",
                                selected=[key, gap_id], prior=partial, **args)
    assert calls == [(key, ("roll",), True)]
    assert child["allowances"]["avl_points_by_case"][gap_id] == 0
    assert child["mission"]["records"][gap_id]["state"]["gap"] == "No measured climb path"
    assert child["trace"]["queue"][gap_id]["interval_source"] == "coordinator declaration"
    unrelated = tmp_path/"unrelated"
    with pytest.raises(ValueError, match="declared gap cannot be directly rechecked"):
        runtime.run_routine(mission, roster, output=unrelated, run_id="unrelated",
                            selected=["day.cruise.forward.level", gap_id], prior=partial, **args)
    assert not unrelated.exists()


def test_unchanged_estimate_is_invalidated_when_peer_recheck_changes_signed_limiter(monkeypatch):
    from planeopt import fw_successor_reduction as roll_reduction

    mission = direct_plan().mission
    basis = dict(diagnostic_roll_deg=10., scope="same common-travel basis")
    monkeypatch.setattr(model, "_common", lambda *_: basis)

    def estimate(_row, parent, *_):
        return dict(status="estimated", travel_margin_deg=parent["margin"], local_travel_margin_deg=parent["margin"])

    monkeypatch.setattr(roll_reduction, "estimate_roll", estimate)
    parents = {
        "a": dict(state={"margin": -1.}, observation_hashes={"full": "prior-a"}),
        "b": dict(state={"margin": 1.}, observation_hashes={"full": "same-b"}),
        "c": dict(state={"margin": 8.}, observation_hashes={"full": "same-c"}),
    }
    roster = [dict(id=f"roll-{key}", parent=key, phase="roll", sign=-1, edge="low",
                   condition={"speed_m_s": 8.}) for key in parents]
    _, original_direct = roll_reduction.roll_schedule(roster, parents, None, 2., .07, 10., signed=True)
    assert list(original_direct) == ["roll-a"]
    previous = {
        f"roll-{key}": dict(phase="roll", parent=key, shared_from=None,
                            execution="estimate-only" if key == "b" else "dispatched",
                            state=dict(parent_state_sha256=value["observation_hashes"]["full"],
                                       diagnostic_common_roll_deg=10., authority_basis=basis["scope"]))
        for key, value in parents.items()
    }
    base = dict(records={key: row for key, row in parents.items() if key != "a"},
                identity_data=dict(run_id="parent", day_stall={}, quantities=mission["quantities"],
                                   reduction={"switches": ["roll"]}))
    replacement = {"records": {"a": dict(state={"margin": 5.}, observation_hashes={"full": "changed-a"})}}
    restored, invalidated, reasons = runtime._restore_unchanged(mission, roster, base, [replacement], previous, set(previous))
    assert set(restored) == {"roll-c"}
    assert restored["roll-c"] == previous["roll-c"]
    assert invalidated == {"roll-a", "roll-b"}
    assert reasons == {"roll-b": "Signed roll selection changed and now requires direct verification"}
