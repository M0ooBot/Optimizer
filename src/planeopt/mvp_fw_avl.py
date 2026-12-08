"""Shared AVL lattice and independent elevon commands for flying-wing checks."""

from copy import copy
import math
from pathlib import Path
import shutil

import aerosandbox as asb

from .mvp_controls import ControlSolveError, _CardAVL, _solver_surface


class _ElevonAVL(_CardAVL):
    def __init__(self, *, airplane, hinges, direction, pitch, roll, **kwargs):
        wing, = airplane.wings
        airplane = copy(airplane)
        airplane.wings = []
        self.pitch, self.roll = pitch, roll
        self._cards = []
        for side in ("right", "left"):
            airplane.wings.append(_solver_surface(
                wing, f"{wing.name} {side}", 40, side=side, component=1,
                analysis_class=type(self),
            ))
            # Order both halves along +y so a positive symmetric command moves
            # both trailing edges down. Positive roll uses right down, left up.
            left = side == "left"
            axis = (-direction[0], direction[1], -direction[2]) if left else direction
            vector = " ".join(f"{coordinate:.12g}" for coordinate in axis)
            gain = -1 if left else 1
            self._cards.extend(
                [] if hinge is None else [
                    "CONTROL", f"pitch 1 {hinge:.12g} {vector} 1",
                    "CONTROL", f"roll {gain} {hinge:.12g} {vector} 1",
                ]
                for hinge in (reversed(hinges) if left else hinges)
            )
        super().__init__(airplane=airplane, **kwargs)

    def _default_keystroke_file_contents(self):
        commands = super()._default_keystroke_file_contents()
        mach = next(index for index, command in enumerate(commands) if command.startswith("mn "))
        commands[mach] = "mn 0"
        commands[-1:] = [f"d1 d1 {self.pitch:.12g}", f"d2 d2 {self.roll:.12g}"]
        return commands


class FlyingWingAVL:
    """Evaluate one candidate with both tip fins and controls on a continuous lattice."""

    def __init__(self, candidate, executable="avl", *, fins=True):
        self.airplane = candidate.airplane if fins else candidate.bare_airplane
        geometry = candidate.fw_geometry
        wing, = self.airplane.wings
        self.hinges = geometry.hinge_fractions + (None,) * (len(wing.xsecs) - len(geometry.hinge_fractions))
        self.direction = geometry.hinge_direction_asb
        command = shutil.which(executable) if executable else None
        self.executable = str(Path(command).resolve()) if command else None

    def analysis(self, speed, atmosphere, cg, *, alpha=0., pitch=0., roll=0., helix=0.):
        if not self.executable:
            raise ControlSolveError("AVL executable is unavailable")
        point = asb.OperatingPoint(
            velocity=speed, atmosphere=atmosphere, alpha=alpha,
            p=helix * 2 * speed / self.airplane.b_ref,
        )
        return _ElevonAVL(
            airplane=self.airplane, op_point=point, xyz_ref=cg, hinges=self.hinges,
            direction=self.direction, pitch=pitch, roll=roll, avl_command=self.executable,
            timeout=20,
        )

    def run(self, speed, atmosphere, cg, *, alpha=0., pitch=0., roll=0., helix=0., cl=None):
        avl = self.analysis(speed, atmosphere, cg, alpha=alpha, pitch=pitch, roll=roll, helix=helix)
        try:
            result = avl.run(None if cl is None else f"a c {cl:.12g}")
        except (OSError, ValueError, KeyError) as error:
            raise ControlSolveError(f"AVL could not evaluate the flying wing: {error}") from error
        needed = ("alpha", "pitch", "roll", "pb/2V", "CL", "CD", "Cm", "Cl", "Cn", "CLa", "Cma", "Cld02", "Cnd02")
        if not all(key in result and math.isfinite(result[key]) for key in needed):
            raise ControlSolveError("AVL flying-wing state or control derivatives are missing or nonfinite")
        if any(abs(result[key] - prescribed) > 1e-4 for key, prescribed in (
            ("alpha", alpha) if cl is None else ("CL", cl), ("pitch", pitch), ("roll", roll), ("pb/2V", helix), ("mach", 0.),
        )):
            raise ControlSolveError("AVL did not achieve the prescribed flying-wing state")
        # AVL control derivatives are per degree. The sign interpretation is
        # independent of the selected convention for positive roll command.
        result.update(Cl_roll=result["Cld02"], Cn_roll=result["Cnd02"])
        return result
