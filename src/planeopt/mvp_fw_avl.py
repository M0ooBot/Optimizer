"""Shared AVL lattice and independent elevon commands for flying-wing checks."""

from copy import copy
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Lock

import aerosandbox as asb
import numpy as np

from .mvp_controls import ControlSolveError, _CardAVL, _solver_surface
from .mvp_runtime import active_runtime, stage


def _resolve_avl_command(command):
    executable = shutil.which(command) if command else None
    return str(Path(executable).resolve()) if executable else None


def default_avl_command():
    """Resolve the flying-wing study's default AVL command."""
    return _resolve_avl_command("avl") or _resolve_avl_command(str(Path.home() / ".local" / "bin" / "avl"))


class _ElevonAVL(_CardAVL):
    def __init__(self, *, airplane, hinges, direction, pitch, roll, **kwargs):
        wing, = airplane.wings
        airplane = copy(airplane)
        airplane.wings = []
        self.pitch, self.roll = pitch, roll
        self.lattice_writer = None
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

    def write_avl(self, filepath=None):
        if self.lattice_writer is None or filepath is None:
            return super().write_avl(filepath)
        with stage("avl_lattice_write"):
            return self.lattice_writer(super().write_avl, self.xyz_ref, filepath)

    def _default_keystroke_file_contents(self):
        commands = super()._default_keystroke_file_contents()
        mach = next(index for index, command in enumerate(commands) if command.startswith("mn "))
        commands[mach] = "mn 0"
        commands[-1:] = [f"d1 d1 {self.pitch:.12g}", f"d2 d2 {self.roll:.12g}"]
        return commands

    def apparent_mass_properties(self):
        """AVL's strip apparent mass and inertia about the CG per unit air density."""
        added_mass = np.zeros((3, 3))
        added_inertia = np.zeros((3, 3))
        for surface in self.airplane.wings:
            for inner, outer in zip(surface.xsecs[:-1], surface.xsecs[1:], strict=True):
                count = inner.analysis_specific_options[type(self)]["spanwise_resolution"]
                edge = outer.xyz_le - inner.xyz_le
                width = np.linalg.norm(edge[1:])
                normal = np.array([0, -edge[2], edge[1]]) / width
                # AVL's perpendicular chord is projected off the swept
                # mid-chord strip direction. Its moment arm is the strip center.
                chord_change = outer.chord - inner.chord
                sweep = edge + [chord_change / 2, 0, 0]
                tangent = sweep / np.linalg.norm(sweep)
                fractions = (np.arange(count) + .5) / count
                chord = inner.chord + chord_change * fractions
                perpendicular_chord = chord * width / np.linalg.norm(sweep)
                mass = chord * width / count * math.pi / 4 * perpendicular_chord
                midpoints = inner.xyz_le + fractions[:, None] * edge
                midpoints[:, 0] += chord / 2
                arms = np.cross(midpoints - np.asarray(self.xyz_ref), normal)
                added_mass += mass.sum() * np.outer(normal, normal)
                added_inertia += (arms.T * mass) @ arms
                added_inertia += sum(mass * perpendicular_chord**2 / 64) * np.outer(tangent, tangent)
        return added_mass.tolist(), added_inertia.tolist()


class FlyingWingAVL:
    """Evaluate one candidate with both tip fins and controls on a continuous lattice."""

    def __init__(self, candidate, executable="avl", *, fins=True):
        self.airplane = candidate.airplane if fins else candidate.bare_airplane
        geometry = candidate.fw_geometry
        wing, = self.airplane.wings
        self.hinges = geometry.hinge_fractions + (None,) * (len(wing.xsecs) - len(geometry.hinge_fractions))
        self.direction = geometry.hinge_direction_asb
        self.executable = _resolve_avl_command(executable)
        self._apparent_mass_properties = {}
        self._geometry_lock = Lock()
        self._state_template = None
        self._lattice_dir = None
        self._lattice_template = None

    def __getstate__(self):
        # A case worker process writes its own lattice files and state template.
        return {**self.__dict__, "_geometry_lock": None, "_state_template": None,
                "_lattice_dir": None, "_lattice_template": None}

    def __setstate__(self, state):
        self.__dict__.update(state, _geometry_lock=Lock())

    def _write_lattice(self, write_geometry, cg, path):
        # Only the CG in the header changes between normal flying-wing
        # solves. Keep immutable, shared airfoil sidecars for this candidate.
        with self._geometry_lock:
            if self._lattice_template is None:
                directory = tempfile.TemporaryDirectory(prefix="fw-avl-")
                try:
                    content = write_geometry(Path(directory.name) / "airplane.avl")
                    before, separator, rest = content.partition("#Xref    Yref    Zref\n")
                    reference, newline, after = rest.partition("\n")
                    if not separator or not newline or len(reference.split()) != 3:
                        raise ValueError("AVL reference coordinates are missing from the lattice")
                except BaseException:
                    directory.cleanup()
                    raise
                self._lattice_dir = directory
                self._lattice_template = before + separator, newline + after
            elif runtime := active_runtime():
                runtime.hit("avl_lattice")
            before, after = self._lattice_template
        reference = " ".join(str(coordinate) for coordinate in cg)
        Path(path).write_text(before + reference + after, encoding="utf-8")

    def _point(self, speed, atmosphere, alpha, helix):
        return asb.OperatingPoint(
            velocity=speed, atmosphere=atmosphere, alpha=alpha,
            p=helix * 2 * speed / self.airplane.b_ref,
        )

    def analysis(self, speed, atmosphere, cg, *, alpha=0., pitch=0., roll=0., helix=0.):
        if not self.executable:
            raise ControlSolveError("AVL executable is unavailable")
        point = self._point(speed, atmosphere, alpha, helix)
        return _ElevonAVL(
            airplane=self.airplane, op_point=point, xyz_ref=cg, hinges=self.hinges,
            direction=self.direction, pitch=pitch, roll=roll, avl_command=self.executable,
            timeout=20,
        )

    def trim_coefficients(self, speed, atmosphere, cg, *, cl, cm):
        """Let AVL vary alpha and symmetric elevon for fixed lift and pitch moment."""
        return self.run(speed, atmosphere, cg, cl=cl, cm=cm)

    def run(self, speed, atmosphere, cg, *, alpha=0., pitch=0., roll=0., helix=0., cl=None, cm=None):
        with stage("avl_lattice_setup", speed_ms=speed):
            with self._geometry_lock:
                if self._state_template is None:
                    self._state_template = self.analysis(speed, atmosphere, cg)
                avl = copy(self._state_template)
            avl.op_point = self._point(speed, atmosphere, alpha, helix)
            avl.xyz_ref, avl.pitch, avl.roll = cg, pitch, roll
        avl.lattice_writer = self._write_lattice
        commands = []
        if cl is not None:
            commands.append(f"a c {cl:.12g}")
        if cm is not None:
            commands.append(f"d1 pm {cm:.12g}")
        try:
            with stage("avl_call", speed_ms=speed):
                result = avl.run("\n".join(commands) or None)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            raise ControlSolveError(f"AVL could not evaluate the flying wing: {error}") from error
        cl_roll = result.get("Cld02", result.get("Cld2"))
        cn_roll = result.get("Cnd02", result.get("Cnd2"))
        needed = ("alpha", "pitch", "roll", "pb/2V", "mach", "CL", "CD", "Cm", "Cl", "Cn", "CLa", "Cma")
        if any(value is None or not math.isfinite(value) for value in (cl_roll, cn_roll)):
            raise ControlSolveError("AVL differential-elevon derivatives are missing or nonfinite")
        if not all(key in result and math.isfinite(result[key]) for key in needed):
            raise ControlSolveError("AVL flying-wing state or control derivatives are missing or nonfinite")
        if any(abs(result[key] - prescribed) > 1e-4 for key, prescribed in (
            ("alpha", alpha) if cl is None else ("CL", cl),
            ("pitch", pitch) if cm is None else ("Cm", cm),
            ("roll", roll), ("pb/2V", helix), ("mach", 0.),
        )):
            raise ControlSolveError("AVL did not achieve the prescribed flying-wing state")
        if cm is not None:
            # AeroSandbox transforms wind/body vectors at the input alpha,
            # which differs from the solved alpha for native trim.
            point = self._point(speed, atmosphere, result["alpha"], helix)
            result["F_b"] = point.convert_axes(*result["F_w"], from_axes="wind", to_axes="body")
            result["F_g"] = point.convert_axes(*result["F_w"], from_axes="wind", to_axes="geometry")
            result["M_w"] = point.convert_axes(*result["M_b"], from_axes="body", to_axes="wind")
        # AVL control derivatives are per degree. The sign interpretation is
        # independent of the selected convention for positive roll command.
        reference = tuple(cg)
        if reference not in self._apparent_mass_properties:
            self._apparent_mass_properties[reference] = avl.apparent_mass_properties()
        added_mass, added_inertia = self._apparent_mass_properties[reference]
        result.update(Cl_roll=cl_roll, Cn_roll=cn_roll,
                      apparent_mass_per_density=added_mass, apparent_inertia_per_density=added_inertia)
        return result

    def native_eigenvalues(self, speed, atmosphere, cg, *, mass, inertia, alpha=0., pitch=0.):
        """Run AVL MODE N against the same lattice and physical mass tensor."""
        avl = self.analysis(speed, atmosphere, cg, alpha=alpha, pitch=pitch)
        # Native APPGET integrates its apparent inertia about the file's
        # origin. Recenter its comparison lattice so that this is also the CG.
        reference = np.asarray(cg)
        for surface in avl.airplane.wings:
            for section in surface.xsecs:
                section.xyz_le = section.xyz_le - reference
        avl.xyz_ref = (0., 0., 0.)
        # AVL mass files expect products of inertia, the negatives of the
        # physical tensor's off-diagonal entries, ordered xy, xz, yz.
        row = (mass, *avl.xyz_ref, inertia[0][0], inertia[1][1], inertia[2][2],
               -inertia[0][1], -inertia[0][2], -inertia[1][2])
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            avl.write_avl(directory / "airplane.avl")
            (directory / "airplane.mass").write_text(
                "Lunit = 1.0 m\nMunit = 1.0 kg\nTunit = 1.0 s\ng = 9.81\n"
                f"rho = {float(atmosphere.density()):.12g}\n"
                + " ".join(f"{value:.12g}" for value in row) + "\n",
                encoding="utf-8",
            )
            commands = avl._default_keystroke_file_contents() + [
                "x", "", "mode", "m", f"e {alpha:.12g}", "", "n", "w", "roots.eig", "", "quit", "",
            ]
            try:
                with stage("avl_native_modes", speed_ms=speed):
                    process = subprocess.run(
                        [self.executable, "airplane.avl"], cwd=directory, text=True,
                        input="\n".join(commands), capture_output=True, check=True, timeout=20,
                    )
                rows = (directory / "roots.eig").read_text(encoding="utf-8").splitlines()
                roots = [complex(float(real), float(imag)) for _, real, imag in (
                    line.split() for line in rows if line.strip() and not line.startswith("#")
                )]
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                raise ControlSolveError(f"AVL did not return native eigenvalues: {error}") from error
            if not roots or any(not math.isfinite(abs(root)) for root in roots):
                raise ControlSolveError(f"AVL native eigenvalues are missing or nonfinite: {process.stderr.strip()}")
            return roots
