"""Run the cruise mission, journal transport and accounting with a deterministic AVL stand-in."""

from concurrent.futures import Future
from types import SimpleNamespace

import pytest

from planeopt.fw_m5_schedule import run_ready_queue
from planeopt.fw_successor_direct import DirectEvaluator, GRAVITY, MAX_TRIM_STATES
from planeopt.fw_successor_derivatives import derivative_policy
from planeopt.fw_successor_mission import merge_mission_batches, run_mission
from planeopt.fw_successor_optional import optional_policy, optional_work_counts
from planeopt.fw_successor_reduction import build_reduction
from planeopt.fw_successor_routine_events import RoutineEvents
from planeopt.fw_successor_routine_report import routine_cases
from planeopt.fw_successor_routine_store import _inherit_case_objects, _normalize_scratch_evidence
from planeopt.fw_successor_runtime import _Ledger, _allowances, _count_work, _selection
from planeopt.fw_successor_runtime_evidence import WorkerEvents
from planeopt.fw_successor_runtime_worker import WorkContext
from planeopt.mvp_flight import ThrustInstallation
from test_fw_successor_optional import direct_plan


class SupervisorStop(BaseException):
    """Simulate a process being killed during the last yaw sign."""


class ScriptedWorker(WorkContext):
    """Exercise both production trim algorithms on a wing with exact equilibrium at 0.8 N."""

    trim = DirectEvaluator.trim
    max_trim_states = MAX_TRIM_STATES
    installation = ThrustInstallation.from_motors([((-1., 0., 0.), (.5, 0., 0.))])

    def __init__(self, root, key, fail):
        (root / "objects").mkdir(parents=True)
        (root / "worker-events").mkdir()
        self.root = root
        self.session = SimpleNamespace(operating_points=0)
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
        reference = dict(point_geometry_m=condition.get("native_reference_xyz_m", cg), actual_cg_geometry_m=cg,
                         dimensions=dict(span_m=2., area_m2=1., chord_m=.5))
        profile = dict(status="complete", reference_xyz_m=cg, force_body_n=[-.8, 0., 0.],
                       moment_body_about_cg_nm=[0., 0., 0.], coverage=dict(complete=True))
        coefficients = dict(CYb=-.1, CYp=0., CYr=0., Clb=-.1, Clp=-.4, Clr=.1, Cnb=.06, Cnp=0., Cnr=-.1)
        coefficients.update(CLa=4., Cma=-.5, CLd01=.1, Cmd01=-.3)
        avl = dict(stability=dict(coefficients=coefficients), reference=reference, source_sha256={},
                   force=dict(body_n=[0., 0., 0.]), moment=dict(body_about_cg_nm=[0., 0., 0.]))
        self.session.operating_points = number
        return dict(state_id=number, status="supported", alpha_deg=0., elevator_deg=-1., aileron_deg=0.,
                    thrust_n=kwargs.get("thrust_n", 0.), gamma_deg=0., profile=profile, avl=avl)

    def _inputs(self, condition):
        return condition["speed_m_s"], condition["mass_kg"], condition["cg_xyz_m"], None

    def _power(self, condition, required=None):
        return dict(thrust_n=required if required is not None else 4., violations=[])

    def _capture(self, condition, *args):
        return self.evaluate(condition)

    def _forces(self, condition, captured, gamma, thrust, power, with_profile):
        assert with_profile
        return dict(captured, power=power, thrust_n=thrust, thrust_moment_body_nm=[0., 0., 0.],
                    normal_residual_n=0., pitch_residual_nm=0., axial_excess_n=thrust-.8,
                    lift_n=GRAVITY, modeled_drag_n=.8, counts={}, loads=dict(state=dict(q_pa=100.)))

    def _trim_state(self, condition, mode, alpha, pitch, gamma, thrust, power, *, seed):
        state = self._forces(condition, self._capture(condition), gamma, thrust, power, True)
        return dict(state, aero_status="supported"), 0., -1.


@pytest.mark.parametrize("fail", [None, "native", "deadline"])
def test_powered_cruise_direct_recheck_and_interrupted_sign(tmp_path, fail):
    policy = optional_policy("stock-powered-v1")
    plan = direct_plan()
    mission = plan.mission
    mission["quantities"]["lateral_directional"] = dict(cn_beta_min=.04, avl_band=.1)
    key = "day.cruise.forward.level"
    seed = "day.cruise.forward.off"
    prior = run_mission(mission, ScriptedWorker(tmp_path/"seed", seed, None), roster=plan.roster,
                        scope=[seed], routine=True, quantities=mission["quantities"],
                        reduction=build_reduction(policy.switches, mission))
    for recheck in (False, True):
        root = tmp_path / ("child" if recheck else "parent")
        worker = ScriptedWorker(root, key, fail)
        ledger = _Ledger(worker.events, None)
        limits = _allowances(plan.roster, dict(vsm=None, flow5=False), {key}, {}, 4096, policy=policy,
                             rechecked={key} if recheck else ())
        queued = dict(evidence={}, batches=[prior], trace={key: {}})
        try:
            batch = run_mission(mission, worker, roster=plan.roster, scope=[key], routine=True, force_direct=recheck,
                                quantities=mission["quantities"], prior=prior,
                                reduction=build_reduction(policy.switches, mission, prior=prior))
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
        if recheck:
            assert "powered_prediction" not in record["state"]
        else:
            assert record["state"]["powered_prediction"]["outcome"] == "first-pass"
            _, _, prior = _selection(plan.roster, [key], dict(mission=merged))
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


@pytest.mark.parametrize("grid_first", [False, True])
@pytest.mark.parametrize("off_cg", [False, True])
def test_scoped_queue_retains_shared_trim_and_separate_signs(tmp_path, grid_first, off_cg):
    plan = direct_plan()
    grid, cruise = "day.grid.forward.off", "day.cruise.forward.off"
    roster = [row for row in plan.roster if row["id"] in (grid, cruise)]
    if off_cg:
        for row in roster:
            row["condition"]["native_reference_xyz_m"] = [.25, 0., 0.]
    alias = "duplicate.cruise.forward.off"
    roster.append(dict(next(row for row in roster if row["id"] == cruise), id=alias))
    first, second = (grid, cruise) if grid_first else (cruise, grid)
    worker = ScriptedWorker(tmp_path, first, None)
    ledger = _Ledger(worker.events, None)
    prior = run_mission(plan.mission, worker, roster=roster, scope=[first], routine=True)
    prior["evidence"] = {first: dict(attempts=worker.attempts)}
    ledger.drain()
    ledger.events.clear()
    worker.attempts = {}
    worker.trim_descriptor = None

    def submit(scope, previous, paths, *, memory_mib):
        key, = scope
        worker.case_id = key
        batch = run_mission(plan.mission, worker, roster=roster, scope=scope, prior=previous, routine=True)
        assert batch["records"][key]["execution"] == "reused"
        result = Future()
        result.set_result((batch, {key: dict(case=None, attempts=worker.attempts)}, dict(started=0., finished=1.)))
        return result

    verified = []
    queue = run_ready_queue(plan.mission, roster=roster, scope=[second, alias], prior=prior, routine=True,
                            verify_alias=lambda row, paths: verified.append((row["id"], paths)),
                            submit_case=submit, submit_sweep=None, submit_flow=None, workers=1, memory_mib=2048,
                            switches=(), emit=ledger.emit, drain=ledger.drain, flow_enabled=False, vsm_enabled=False)
    assert verified == [(first, prior["evidence"][first])]
    batches = [prior, *queue["batches"]]
    for order in (batches, reversed(batches)):
        merged = merge_mission_batches(plan.mission, order, roster=roster, routine=True)
        rows = merged["records"]
        assert rows[grid]["observation_hashes"] == rows[cruise]["observation_hashes"]
        assert rows[cruise]["profile_derivatives"] == rows[alias]["profile_derivatives"]
        assert rows[cruise]["checks"] == rows[alias]["checks"]
        assert rows[cruise]["profile_derivatives"]["producer"] == cruise
        assert not rows[alias]["counts"]
        case, = routine_cases([dict(case_id=alias)], dict(mission=merged), partial=False)
        assert case["source_ids"] == ([grid, cruise] if grid_first else [cruise])
        assert case["trim_source_id"] == first
        assert case["profile_derivative_source_id"] == cruise
    limits = _allowances(roster, dict(vsm=None, flow5=False), {second, alias}, {alias: cruise, grid: cruise}, 4096)
    counts = _count_work(ledger.events, merged, queue["evidence"], limits, partial=False)["avl"]
    assert counts["native_attempts_started"] == (6 + off_cg if grid_first else 0)
    stage, child = tmp_path / "stage", tmp_path / "child"
    for folder in (stage, child):
        (folder / "objects").mkdir(parents=True)
    index = _normalize_scratch_evidence(stage, tmp_path, queue["evidence"])
    if grid_first:
        assert index[cruise]["case"] is None and len(index[cruise]["attempts"]) == 6 + off_cg
        parent = dict(evidence_index=index, mission_result=merged)
        assert _inherit_case_objects(child, parent, stage, rows, {}) == index
    else:
        assert not index
