"""Worker adapters for a bound stock-direct flying-wing routine request."""

from dataclasses import replace
from functools import partial
from multiprocessing.util import Finalize
import os
from time import perf_counter

from .fw_results_observation import observation_summary
from .fw_successor_direct import DirectEvaluator
from .fw_successor_direct_avl import ATTEMPT_TRACE
from .fw_successor_flow import run_flow5
from .fw_successor_mission import run_mission
from .fw_successor_reduction import build_reduction
from .fw_successor_runtime_evidence import put_evidence, read_dense_case


def installed_propulsion(state, mode, *, equilibrium=False, installation=None):
    """Describe applied thrust separately from an equilibrium's released electrical values."""
    applied_power = state.get("power") or state.get("attempted_power")
    if applied_power is None and state.get("insufficient_thrust"):
        applied_power = state.get("available_power")
    thrust = state.get("thrust_n")
    motor = (installation or {}).get("motor", {})
    return dict(
        mode=mode,
        status=("unavailable" if thrust is None else "observed" if state.get("status") == "supported"
                else "attempted"),
        thrust_n=thrust,
        thrust_body_n=state.get("thrust_body_n"),
        thrust_moment_body_nm=state.get("thrust_moment_body_nm"),
        forward_n=state.get("motor_forward_n", state.get("forward_thrust_n")),
        up_n=state.get("motor_up_n"),
        power=applied_power,
        electrical_power_w=applied_power.get("electrical_power_w") if applied_power is not None else None,
        duty_fraction=applied_power.get("duty_fraction") if applied_power is not None else None,
        electrical_equilibrium_supported=equilibrium and state.get("status") == "supported" and state.get("power") is not None,
        thrust_axis_geometry=motor.get("thrust_axis_xyz"), thrust_point_geometry_m=motor.get("thrust_point_xyz_m"),
        basis="Power off; no propulsion loads or electrical trim modeled" if mode == "off" else "Applied installed thrust",
        **({"requested_thrust_n": state["requested_thrust_n"]} if "requested_thrust_n" in state else {}),
    )


def describe_state(row, state, installation=None):
    if row["phase"] == "roll":
        return state
    return dict(state, installed_propulsion=installed_propulsion(state, row["mode"], equilibrium=True,
                                                                  installation=installation))


class RoutineEvaluator(DirectEvaluator):
    """Capture each direct stock AVL state and its actual propulsion accounting."""

    def __init__(self, prepared, *args, artifact_sink, state_sink, **kwargs):
        geometry = dict(prepared.geometry)
        atmosphere = {name: value for name, value in geometry["condition"].items()
                      if name not in ("power_mode", "thrust_n")}
        geometry["condition"] = dict(atmosphere, model="inviscid AVL without propulsion")
        super().__init__(replace(prepared, geometry=geometry), *args, artifact_sink=artifact_sink, **kwargs)
        self.state_sink = state_sink
        self.installed_mode = "off"

    def _forces(self, *args, **kwargs):
        state = super()._forces(*args, **kwargs)
        state["aerodynamic_input"] = state["condition"]
        state["installed_propulsion"] = installed_propulsion(state, self.installed_mode,
                                                             installation=self.prepared.geometry["installation"])
        self.state_sink(state["state_id"], state)
        return state

    def describe_state(self, row, state):
        return describe_state(row, state, self.prepared.geometry["installation"])


class WorkContext:
    def __init__(self, options, mission, roster, events, deadline):
        self.options, self.mission, self.roster = options, mission, roster
        self.events, self.deadline = events, deadline
        self.case_id = None
        self.attempts = {}
        root = options["output"]
        self.root = root
        work_dir = root / "workers" / str(os.getpid())
        work_dir.mkdir()
        ATTEMPT_TRACE.set(self.trace_avl)
        self.evaluator = RoutineEvaluator.from_revision(
            options["design"], mission["revision"], catalog_dir=options["catalog_dir"],
            avl_command=options["avl_command"], chords=options["chords"],
            cutoff=deadline, work_dir=work_dir, native_speed_ms=options["anchor_speed"],
            artifact_sink=self.capture_native, state_sink=self.capture_state,
        )
        Finalize(self.evaluator, self.evaluator.close, exitpriority=10)
        self.evaluator.mission_bindings.update(routine_policy=options["configuration"],
                                               native_diagnostics=options["diagnostics"])
        if "optional_policy" in options:
            self.evaluator.mission_bindings["optional_policy"] = options["optional_policy"]
        self.rows = {row["id"]: row for row in roster}

    def trace_avl(self, value):
        self.events.put(dict(value, at=perf_counter(), case_id=self.case_id, method="avl"))

    def capture_native(self, number, artifacts):
        self.attempts.setdefault(number, {})["native"] = {
            name: put_evidence(self.root, data) for name, data in artifacts.items()
        }

    def capture_state(self, number, state):
        self.attempts.setdefault(number, {}).setdefault("states", []).append(put_evidence(self.root, state))

    def case(self, scope, prior, evidence, switches):
        key, = scope
        self.case_id = key
        row = self.rows[key]
        self.evaluator.installed_mode = "off" if row["phase"] == "roll" else row["mode"]
        # A prior worker's other assignments must not affect work counts for this case.
        self.evaluator._available.clear()
        self.attempts = {}
        begin = perf_counter()
        reduction = None
        if switches:
            reader = partial(read_dense_case, self.root, prior["records"], evidence) if prior else None
            reduction = build_reduction(switches, self.mission, prior=prior, read_case=reader)
        batch = run_mission(
            self.mission, self.evaluator, roster=self.roster, scope=scope, prior=prior,
            run_id=self.options["mission_run_id"], reduction=reduction,
            routine=True, force_direct=key in self.options["rechecked"], quantities=self.mission["quantities"],
            inertia=lambda condition: condition.get("inertia_kg_m2"),
        )
        record = batch["records"][key]
        case = None if record["execution"] == "reused" else put_evidence(self.root, record)
        captured = {key: dict(worker=os.getpid(), case=case, attempts=self.attempts, missing_native=[])}
        end = perf_counter()
        return observation_summary(batch), captured, dict(worker=os.getpid(), started=begin, finished=end,
                                                           scope=scope, reduction_s=batch["reduction_s"])

    def sweep(self):
        from .fw_successor_vsm import run_vsm
        from .fw_successor_vsm_polar import BareWing

        start = perf_counter()
        condition = self.mission["low_speed"]
        primary = self.mission["primary"]
        place, = (row for row in primary["placements"] if row["id"] == self.mission["forward"])
        base = self.evaluator.prepared
        geometry = dict(base.geometry, condition=dict(base.geometry["condition"], **primary["atmosphere"],
                                                        mass_level=primary["mass_case"], workbook_case=place["id"]),
                        mass=dict(base.geometry["mass"], mass_kg=place["mass_kg"], cg_xyz_m=place["cg_xyz_m"]))
        last_native = 0

        def progress(dispatch):
            nonlocal last_native
            now = dispatch["native_invocations"]
            if now != last_native:
                self.events.put(dict(event="vsm_native", at=perf_counter(), worker_pid=os.getpid(),
                                     case_id="low-speed.vsm", count=now, dispatch=dispatch))
                last_native = now

        diagnostic = replace(base, geometry=geometry)
        try:
            BareWing(diagnostic, condition["speed_m_s"])
        except ValueError as error:
            result = dict(status="unresolved", reason=str(error), counts={})
        else:
            result = run_vsm(diagnostic, condition["speed_m_s"], cutoff=self.deadline, on_progress=progress)
        return dict(result, started=start, finished=perf_counter())

    def flow(self, phase, prior, evidence):
        return run_flow5(
            prior, prepared=self.evaluator.prepared, worker=self.options["flow5_worker"],
            output=self.root / "flow5", read_case=partial(read_dense_case, self.root, prior["records"], evidence),
            mission=self.mission, roster=self.roster, phases=(phase,), cutoff=self.deadline,
            on_invocation=lambda value: self.events.put(dict(value, at=perf_counter(), method="flow5",
                                                               worker_pid=os.getpid())),
        )


_WORKER = None


def init_worker(options, mission, roster, events, deadline):
    global _WORKER
    _WORKER = WorkContext(options, mission, roster, events, deadline)


def run_case(*args):
    return _WORKER.case(*args)


def run_sweep():
    return _WORKER.sweep()


def run_flow(*args):
    return _WORKER.flow(*args)
