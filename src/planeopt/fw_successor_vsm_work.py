"""Solver-free work protocol shared by the planner and native VSM adapter."""

from dataclasses import dataclass


@dataclass(frozen=True)
class VSMWork:
    angles_deg: tuple[float, ...]
    refinements: int
    native_per_angle: int
    retries_per_angle: int

    @property
    def angle_limit(self):
        return len(self.angles_deg) + self.refinements

    @property
    def native_limit(self):
        return self.angle_limit * self.native_per_angle

    def limits(self):
        return dict(requested_angles=len(self.angles_deg), refinements=self.refinements,
                    angles=self.angle_limit, native_per_angle=self.native_per_angle,
                    native_invocations=self.native_limit, retries_per_angle=self.retries_per_angle)


ACTIVE_VSM_WORK = VSMWork((0., 2., 4., 6., 8., 10., 12., 14., 16.), 4, 8, 1)


class VSMBudgetExhausted(ArithmeticError):
    """A VSM angle or native dispatch has no remaining allowance."""


class VSMDispatch:
    def __init__(self, work, on_progress=None):
        self.work = work
        self.on_progress = on_progress
        self.requested = self.refinements = self.native = self.retries = 0
        self.angle_native = self.angle_retries = 0
        self._progress()

    def begin_angle(self, angle, *, refinement=False):
        if refinement:
            if self.requested != len(self.work.angles_deg):
                raise ValueError("VSM refinements require the base sweep first")
            if self.refinements >= self.work.refinements:
                raise VSMBudgetExhausted("VSM refinement allowance exhausted")
            self.refinements += 1
        else:
            if self.requested >= len(self.work.angles_deg):
                raise VSMBudgetExhausted("VSM requested angle allowance exhausted")
            if angle != self.work.angles_deg[self.requested]:
                raise ValueError("VSM dispatch angle differs from the active protocol")
            self.requested += 1
        self.angle_native = self.angle_retries = 0
        self._progress()

    def available(self, *, retry=False):
        return (self.requested + self.refinements > 0
                and self.angle_native < self.work.native_per_angle
                and self.native < self.work.native_limit
                and (not retry or self.angle_retries < self.work.retries_per_angle))

    def invoke(self, *, retry=False):
        if not self.available(retry=retry):
            raise VSMBudgetExhausted("VSM native invocation allowance exhausted")
        self.angle_native += 1
        self.native += 1
        if retry:
            self.angle_retries += 1
            self.retries += 1
        self._progress()

    def _progress(self):
        if self.on_progress is not None:
            self.on_progress(self.record())

    def record(self):
        return dict(limits=self.work.limits(), requested_angle_dispatches=self.requested,
                    refinement_dispatches=self.refinements, native_invocations=self.native,
                    retries=self.retries)
