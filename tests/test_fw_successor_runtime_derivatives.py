"""Run the cruise mission, journal transport and accounting with a deterministic AVL stand-in."""

import pytest

from planeopt import fw_successor_reduction_powered as powered
from planeopt.fw_successor_derivatives import derivative_policy
from planeopt.fw_successor_mission import merge_mission_batches, run_mission
from planeopt.fw_successor_optional import optional_policy, optional_work_counts
from planeopt.fw_successor_reduction import build_reduction
from planeopt.fw_successor_routine_events import RoutineEvents
from planeopt.fw_successor_routine_report import routine_cases
from planeopt.fw_successor_runtime import _Ledger, _allowances, _count_work, _selection
from planeopt.fw_successor_runtime_evidence import WorkerEvents
from planeopt.fw_successor_runtime_worker import WorkContext
from test_fw_successor_optional import direct_plan


class SupervisorStop(BaseException):
    """Simulate a process being killed during the last yaw sign."""


class ScriptedWorker(WorkContext):
    def __init__(self, root, key, fail):
        self.root = root
        self.case_id = key
        self.attempts = {}
        self.trim_descriptor = None
        self.events = WorkerEvents(root / "worker-events")
        self.fail = fail
        self.mission_bindings = dict(profile_derivatives=derivative_policy())

    @property
    def counts(self):
        n = len(self.attempts)
        return dict(native_invocations=n, operating_points=n, process_starts=n)

    def evaluate(self, condition, **kwargs):
        number = len(self.attempts) + 1
        self.prepare_attempt(number, {"commands.txt": str(kwargs).encode(), "airplane.avl": b"body"})
        native = self.prepared_decks
        start = dict(event="avl_start", pid=number, start_ticks=number, operating_point=number,
                     command_sha256=native["commands.txt"]["sha256"],
                     lattice_sha256=native["airplane.avl"]["sha256"])
        self.trace_avl(start)
        last = kwargs.get("r_rad_s", 0.) > 0
        if last and self.fail == "deadline":
            raise SupervisorStop
        self.trace_avl(dict(start, event="avl_reaped", point_returned=not (last and self.fail)))
        if last and self.fail == "native":
            raise RuntimeError("Solver failed on positive yaw")
        cg = condition["cg_xyz_m"]
        reference = dict(point_geometry_m=cg, actual_cg_geometry_m=cg, dimensions=dict(span_m=2., area_m2=1.))
        profile = dict(status="complete", reference_xyz_m=cg, force_body_n=[-1., 0., 0.],
                       moment_body_about_cg_nm=[0., 0., 0.], coverage=dict(complete=True))
        coefficients = dict(CYb=-.1, CYp=0., CYr=0., Clb=-.1, Clp=-.4, Clr=.1, Cnb=.06, Cnp=0., Cnr=-.1)
        avl = dict(stability=dict(coefficients=coefficients), reference=reference, source_sha256={},
                   force=dict(body_n=[0., 0., 0.]), moment=dict(body_about_cg_nm=[0., 0., 0.]))
        return dict(state_id=number, status="supported", alpha_deg=0., elevator_deg=-1., aileron_deg=0.,
                    thrust_n=1., gamma_deg=0., profile=profile, avl=avl)

    def trim(self, condition, mode, initial):
        return self.evaluate(condition)


@pytest.mark.parametrize("fail", [None, "native", "deadline"])
def test_powered_cruise_direct_recheck_and_interrupted_sign(tmp_path, monkeypatch, fail):
    def bounded(worker, row, _seed, **kwargs):
        return dict(worker.evaluate(row["condition"]), direct_evaluations=1,
                    powered_prediction=dict(power_lookups=1, local_iterations=2))

    monkeypatch.setattr(powered, "trim_powered", bounded)
    policy = optional_policy("stock-powered-v1")
    plan = direct_plan()
    mission = plan.mission
    mission["quantities"]["lateral_directional"] = dict(cn_beta_min=.04, avl_band=.1)
    key = "day.cruise.forward.level"
    for recheck in (False, True):
        root = tmp_path / ("child" if recheck else "parent")
        (root / "objects").mkdir(parents=True)
        (root / "worker-events").mkdir()
        worker = ScriptedWorker(root, key, fail)
        ledger = _Ledger(worker.events, None)
        limits = _allowances(plan.roster, dict(vsm=None, flow5=False), {key}, {}, 4096, policy=policy,
                             rechecked={key} if recheck else ())
        queued = dict(evidence={}, batches=[], trace={key: {}})
        try:
            batch = run_mission(mission, worker, roster=plan.roster, scope=[key], routine=True, force_direct=recheck,
                                quantities=mission["quantities"], reduction=build_reduction(policy.switches, mission))
        except SupervisorStop:
            ledger.drain()
            ledger.account_group_cleanup()
            ledger.recover_cruise(root, queued)
        else:
            ledger.drain()
            queued["batches"].append(batch)
            queued["evidence"][key] = dict(attempts=worker.attempts)
        merged = merge_mission_batches(mission, queued["batches"], roster=plan.roster, routine=True,
                                       require_complete=False)
        record = merged["records"][key]
        assert record["state"]["status"] == "supported"
        assert record["checks"]["W6"]["assessment"] == "pass"
        evidence = record["profile_derivatives"]
        case, = routine_cases([dict(case_id=key)], dict(mission=merged), partial=fail == "deadline")
        if fail:
            assert case["support"] == "unresolved" and "Cnr" in case["reason"]
            assert evidence["signs"]["r+"]["reason"]
            assert record["checks"]["W12"]["assessment"] == "unresolved"
        else:
            assert not evidence["missing"]
        counts = _count_work(ledger.events, merged, queued["evidence"], limits, partial=fail == "deadline")["avl"]
        assert counts["native_attempts_started"] == counts["native_attempts_reaped"] == 7
        assert counts["profile_signed_points"] == 6
        reported = optional_work_counts(merged["records"], queued["evidence"], limits["optional_method_limits"], policy)
        assert reported["powered_prediction"]["direct_checks"] == (0 if recheck else 1)
        assert reported["powered_prediction"]["native_points"] == (0 if recheck else 1)
        evidence["signs"]["r+"]["native_calls"] = 0
        with pytest.raises(ValueError, match="charges differ"):
            _count_work(ledger.events, merged, queued["evidence"], limits, partial=fail == "deadline")


def test_grid_reuse_points_at_trim_instead_of_last_yaw_sign():
    events = RoutineEvents(0., None)
    for index in range(1, 8):
        attempt = dict(case_id="cruise", method="avl", attempt_id=f"avl:{index}", operating_point=index)
        events.runtime(dict(attempt, event="native_started"))
        events.runtime(dict(attempt, event="native_finished", point_returned=True))
    events.runtime(dict(event="native_reused", case_id="grid", source_id="cruise", source_operating_point=1))
    events.account("grid", "direct")
    assert events.case_receipts["grid"]["source_ids"] == ["avl:1"]


def test_rechecking_derivatives_invalidates_consumers_sharing_an_independent_grid_trim():
    roster = direct_plan().roster
    grid = "day.grid.forward.off"
    cruise = "day.cruise.forward.off"
    records = {grid: dict(shared_from=None), cruise: dict(shared_from=grid),
               "other": dict(shared_from=grid, profile_derivatives=dict(producer=cruise))}
    _, invalidated, retained = _selection(roster, [cruise], dict(mission=dict(records=records)))
    assert invalidated == {"other"}
    assert list(retained["records"]) == [grid]
