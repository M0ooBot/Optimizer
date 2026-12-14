"""Opt-in study MCP server that runs fixed-speed B19 cruise work early."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from time import perf_counter
from uuid import uuid4

import anyio

from planeopt import mvp_fw_development as dev
from planeopt import mvp_screen_service, mvp_server
from planeopt.mvp_fw_development_plan import Job, skipped
from planeopt.mvp_runtime import TaskResult, active_runtime


MAX_TASKS = 64
MAX_GRID = 32
TRIM_FIELDS = ("speed_ms", "mass_kg", "cg_xyz_m", "aircraft_cl", "alpha_deg",
               "deflection_deg", "static_margin", "valid")


class ProgressiveDevelopment(dev._Development):
    """Use stock preparations and use the existing publication path for final evidence."""

    def __init__(self, prepared, runtime, progress, *, extra_climb=False):
        super().__init__(prepared, runtime, None)
        self.progress = progress
        self.progress_request_id = uuid4().hex
        self.progress_input_sha256 = sha256(json.dumps(prepared.input_hashes, sort_keys=True,
                                                       separators=(",", ":")).encode("utf-8")).hexdigest()
        self.extra_climb = extra_climb
        self.sent = set()
        self.pending_acceptance = set()
        self.trim_tasks = {}

    def _build_grid(self):
        super()._build_grid()
        if self.grid is None or len(self.grid.stations) > MAX_GRID:
            raise ValueError(f"The replay permits a B19 grid of up to {MAX_GRID} stations")

    def _build_initial(self):
        super()._build_initial()
        self.fixed_speed = self.setup.study["cruise_speed_ms"]
        self.mass = self._mass(self.forward)
        self.guard = self.guard_task("warm")
        prior = None
        for mode in ("off", "on"):
            official = self.trim_keys["warm", "cruise", self.forward, mode]
            direct = f"fixed_speed/{official}"
            self.trim_tasks[mode] = direct
            dependencies = {prior: "Use the same warm expected OFF trim seed"} if prior else {}
            self.graph.add(direct, lambda mode=mode, prior=prior: self._fixed_trim(mode, prior),
                           dependencies)
            task = self.graph.tasks[official]
            task.dependencies[direct] = "Only publish fixed-speed trim when the original W7 guard admits it"
            # Existing trim IDs and their evidence payloads are preserved.
            task.prepare = lambda direct=direct: self._accept_trim(direct)
            for reason in sorted(task.required_by):
                self.graph.require(direct, reason)
            prior = direct
        if self.extra_climb:
            self.climb_case = self._launch_case("warm")
            self.climb_tasks = self.launch_tasks(self.climb_case, climb=True)
            for key in self.climb_tasks:
                self.graph.require(key, "Study 2 explicitly requested warm climb")
        if len(self.graph.tasks) + len(self.grid.stations) > MAX_TASKS:
            raise ValueError(f"Replay exceeded its {MAX_TASKS}-task declared ceiling")

    def _fixed_trim(self, mode, prior):
        if self.guard in self.graph.results:
            _, reason = self.speed("warm", "cruise", self.guard)
            if reason:
                return skipped(reason)
        if (not dev.checks.positive(self.fixed_speed) or not dev.checks.positive(self.mass.mass_kg)
                or not dev._finite_xyz(self.mass.cg_xyz_m)):
            return skipped("Fixed cruise speed, installed mass or CG is incomplete")
        seed = None
        if prior is not None:
            off = self._value(prior)
            if off is None:
                return skipped(f"Matching OFF trim is unavailable. {self._reason(prior)}")
            seed, _ = off
            if self.study.power is None:
                return skipped(self.study.power_gap or "Installed power model is unavailable")
        state = "warm", "cruise", self.forward, mode, self.mass, self.fixed_speed, seed
        return Job(dev.checks.trim, state, self.avl_memory if mode == "off" else self.trim_memory,
                   self.worker, signature=("trim", "warm", mode, self.fixed_speed,
                                           self.mass.mass_kg, tuple(self.mass.cg_xyz_m)))

    def _accept_trim(self, direct):
        _, reason = self.speed("warm", "cruise", self.guard)
        if reason:
            return skipped(reason)
        return self.graph.results[direct]

    def _send(self, task, status, method, **details):
        self.progress(dict(task_id=task, status=status, method=method,
                           request_id=self.progress_request_id, input_sha256=self.progress_input_sha256,
                           server_monotonic_s=perf_counter(),
                           server_utc=datetime.now(timezone.utc).isoformat(), **details))

    def _queue_grid(self):
        super()._queue_grid()
        for task, result in self.graph.results.items():
            if task in self.sent:
                continue
            self.sent.add(task)
            if result.status != "completed" or result.error is not None or result.value is None:
                continue
            if task == "geometry/installed":
                self._send(task, "observed", "bound light export and workbook", value=result.value)
            elif task == self.guard and (sample := self.stall_value(task)[0]) is not None:
                self._send(task, "observed", "stock neutral bare-wing first-section stall",
                           condition=dict(day="warm", mass_level="expected", power="off"),
                           value=sample.get("v_stall_ms"), units="m/s")
            elif task in self.trim_tasks.values():
                sample, _ = result.value
                trim = {key: sample[key] for key in TRIM_FIELDS if key in sample}
                guard_complete = self.guard in self.graph.results
                reason = self.speed("warm", "cruise", self.guard)[1] if guard_complete else None
                label = "superseded" if reason else ("guarded" if guard_complete else "provisional")
                if label == "provisional":
                    self.pending_acceptance.add(task)
                self._send(task, label, "direct stock full-geometry AVL and production power model",
                           condition=dict(day="warm", mass_level="expected", phase="cruise",
                                          power=task.split("/")[-1], speed_ms=self.fixed_speed,
                                          workbook_case=self.forward), value=trim, reason=reason)
            elif task in self.grid_dispatched:
                sample = result.value.get("sample")
                if sample is not None and dev.checks.usable_trim(sample):
                    guard_complete = self.guard in self.graph.results
                    reason = self.speed("warm", "cruise", self.guard)[1] if guard_complete else None
                    status = "superseded" if reason else ("guarded" if guard_complete else "provisional")
                    if status == "provisional":
                        self.pending_acceptance.add(task)
                    self._send(task, status, "stock direct full-geometry AVL CG sample",
                               condition=dict(day="warm", mass_level="expected", phase="cruise", power="off"),
                               value={key: sample[key] for key in TRIM_FIELDS if key in sample}, reason=reason)
        if self.guard in self.graph.results:
            _, reason = self.speed("warm", "cruise", self.guard)
            for task in sorted(self.pending_acceptance):
                self._send(task, "superseded" if reason else "guarded", "same-request warm expected W7 guard",
                           reason=reason)
            self.pending_acceptance.clear()

    def _report_launch(self, case, keys):
        return super()._report_launch(case, self.climb_tasks if self.extra_climb else keys)


def main():
    import os

    make_server = mvp_server.server
    extra_climb = os.environ.get("FW_STUDY2_EXTRA_CLIMB") == "1"

    def install_experiment(*args, **kwargs):
        server = make_server(*args, **kwargs)

        def run(prepared, *, requests=None):
            if requests is not None:
                return dev.run_development(prepared, requests=requests)
            context = server.get_context()
            count = 0

            def report(value):
                nonlocal count
                count += 1
                anyio.from_thread.run(context.report_progress, float(count), None, json.dumps(value))

            development = ProgressiveDevelopment(prepared, active_runtime(), report, extra_climb=extra_climb)
            return dict(development.run(), study_progress_request_id=development.progress_request_id,
                        study_progress_input_sha256=development.progress_input_sha256)

        mvp_screen_service.run_development = run
        return server

    mvp_server.server = install_experiment
    mvp_server.main()


if __name__ == "__main__":
    main()

