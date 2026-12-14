"""Run pinned LL and stock AVL attached equations without changing either solver."""

from dataclasses import dataclass
from pathlib import Path
import subprocess
from time import perf_counter

import numpy as np

from tools.aero29.baseline.freeze import sha256
from tools.aero29.baseline.solvers import StripRun, run_avl, run_ll

AVL_SHA = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
RESOLUTIONS = {"A": {"primary": 16, "secondary": 8}, "B": {"primary": 96, "secondary": 123}}
EXPECTED = (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError,
            FloatingPointError, np.linalg.LinAlgError, MemoryError)


def normalized_avl(base, speed):
    """Rescale only dimensional outputs of a verified zero-Mach solution."""
    ratio = speed/base.summary["speed_m_s"]
    summary = dict(base.summary, speed_m_s=speed, normalized_speed_reuse=True,
                   numerical_solver_speed_ms=base.summary["speed_m_s"])
    for key in ("lift_N", "drag_N", "pitch_Nm", "strip_lift_N", "closure_N",
                "max_mirror_lift_difference_N", "legacy_strip_lift_N"):
        summary[key] *= ratio**2
    strips = dict(base.strips)
    for key in ("lift_N", "drag_N", "local_lift_N", "local_drag_N", "force_x_N",
                "force_y_N", "force_z_N", "legacy_lift_N"):
        strips[key] = strips[key]*ratio**2
    for key in ("speed_perp_m_s", "re_streamwise", "re_perp"):
        strips[key] = strips[key]*ratio
    return StripRun(summary, strips)


def check_scale(original, direct):
    coefficients = max(abs(original.summary[k]-direct.summary[k]) for k in ("CL", "Cm", "CD"))
    fields = ("cl", "cl_norm", "downwash_rad", "y_m", "chord_m")
    strips = max(float(np.max(abs(original.strips[k]-direct.strips[k]))) for k in fields)
    scaled = normalized_avl(original, direct.summary["speed_m_s"])
    force = float(np.max(abs(scaled.strips["lift_N"]-direct.strips["lift_N"])))
    return dict(verified=coefficients <= 1e-10 and strips <= 1e-10 and force <= 1e-9,
                coefficient_max_delta=coefficients, strip_max_delta=bool(strips) and strips or 0.,
                strip_force_max_delta_n=force)


@dataclass
class Loader:
    method: str
    plane: object
    atmosphere: object
    reference: tuple
    path: Path
    resolution: str
    avl: Path
    candidate: object = None
    allow_scaling: bool = False

    def __post_init__(self):
        self.parameter = RESOLUTIONS[self.method][self.resolution]
        if self.method == "B" and sha256(self.avl) != AVL_SHA:
            raise ValueError("The exact original stock AVL 3.52 binary is required")
        self.original_avl = {}
        self.calls = []
        self.retries = 0

    def solve_many(self, speed, angles):
        output, pending = {}, []
        for angle in angles:
            if self.method == "B" and self.allow_scaling and angle in self.original_avl:
                output[angle] = normalized_avl(self.original_avl[angle], speed)
            else:
                pending.append(angle)
        if not pending:
            return output
        if self.method == "A":
            for angle in pending:
                output[angle] = self._ll(speed, angle)
        else:
            result = self._avl(speed, pending)
            if len(pending) == 1 or all(isinstance(value, StripRun) for value in result.values()):
                output.update(result)
            else:
                # A batch-level failure leaves native files intact. Recover
                # states independently once so one lost output cannot erase others.
                self.retries += len(pending)
                for angle in pending:
                    output.update(self._avl(speed, [angle]))
            for angle, run in output.items():
                if isinstance(run, StripRun) and not run.summary.get("normalized_speed_reuse"):
                    self.original_avl[angle] = run
        return output

    def _ll(self, speed, angle):
        start = perf_counter()
        try:
            run = run_ll(self.plane, self.atmosphere, speed, angle, 0., self.reference,
                         spanwise=self.parameter)
            self.calls.append(dict(speed_ms=speed, angles=[angle], status="ok", wall_s=perf_counter()-start))
            return run
        except EXPECTED as error:
            reason = f"{type(error).__name__}: {error}"
            self.calls.append(dict(speed_ms=speed, angles=[angle], status=reason, wall_s=perf_counter()-start))
            return reason

    def _avl(self, speed, angles):
        start = perf_counter()
        target = self.path / f"native-avl-{len(self.calls):04d}"
        try:
            runs = run_avl(self.candidate, self.plane, self.atmosphere, speed, angles, 0., self.reference,
                           self.avl, target, chordwise=12, spanwise=self.parameter, timeout=360)
            self.calls.append(dict(speed_ms=speed, angles=angles, status="ok",
                                   directory=target.name, wall_s=perf_counter()-start))
            return dict(zip(angles, runs, strict=True))
        except EXPECTED as error:
            reason = f"{type(error).__name__}: {error}"
            self.calls.append(dict(speed_ms=speed, angles=angles, status=reason,
                                   directory=target.name, wall_s=perf_counter()-start))
            return dict.fromkeys(angles, reason)
