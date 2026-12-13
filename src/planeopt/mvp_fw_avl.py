"""Shared AVL lattice and independent elevon commands for flying-wing checks."""

from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy
from itertools import count
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from threading import Lock
from time import perf_counter, sleep

import aerosandbox as asb
import numpy as np

from .mvp_controls import (
    AVL_CHORDWISE_PANELS, AVL_TIMEOUT_SECONDS, ControlSolveError, _CardAVL, _solver_surface, avl_strip_counts, run_avl,
)
from .mvp_runtime import active_runtime, infrastructure_failure, stage


# Set to 0 to run every AVL state in a fresh subprocess, as AeroSandbox does.
AVL_SESSIONS_ENV = "PLANEOPT_AVL_SESSIONS"
_SESSIONS = ContextVar("avl_sessions", default=None)
# AeroSandbox's keystrokes before its run-case settings. They switch off
# graphics, enter OPER and toggle body-axis rates, so a session sends them once.
_SESSION_PREFIX = ["plop", "g", "", "oper", "o", "r", ""]
_REFERENCE_HEADER = "#Xref    Yref    Zref\n"
_REFERENCE_COORDINATE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_BODY_CARD = re.compile(r"^[ \t]*BODY", re.IGNORECASE | re.MULTILINE)
_ST_REFERENCE = re.compile(r"^ +Xref = *(\S+) +Yref = *(\S+) +Zref = *(\S+) *$", re.MULTILINE)
# Strips asked for per half of the continuous wing. Every section interval gets at least one.
_STRIPS_PER_HALF = 40
_SESSION_POLL_SECONDS = .002
# A state that takes longer runs again in a fresh subprocess, which has AVL_TIMEOUT_SECONDS.
# The first state of a session also loads and factors the lattice. Measured on one device with
# FW-1 candidate A's geometry: up to 15.2 s at its own 3,216 vortices, and with strips added in
# a probe 19.5 s at 3,576 and over 20 s at 3,888.
_SESSION_TIMEOUT_SECONDS = 45
# Designer ruling 2026-12-12. AVL is linear and inviscid, so a state it solves
# far past stall can converge to a number with no physical meaning. A solved,
# not prescribed, angle of attack beyond this magnitude, from a trim or a
# lift-matched state, is unresolved evidence and never a result. Flying-wing
# launch trims near stall stay inside it.
AVL_ALPHA_LIMIT_DEG = 20.
# No elevon hinge reaches beyond this deflection and the linear control model
# means nothing there, so a solved command beyond it is unresolved. A command
# within it that exceeds the installed travel is a W3 or W4 verdict.
AVL_CONTROL_LIMIT_DEG = 90.


def avl_sessions_enabled():
    return os.environ.get(AVL_SESSIONS_ENV, "1") != "0"


def avl_execution():
    """Describe how flying-wing AVL states are executed, for the run record."""
    if avl_sessions_enabled():
        return ("persistent stock AVL session per case task and wing lattice with run-case moment references. "
                "Incomplete session states are retried in a fresh subprocess.")
    return "fresh stock AVL subprocess per state"


class AVLValidityError(ControlSolveError):
    """AVL converged to a state outside the range in which its linear inviscid model holds."""


def _validity_gap(result, *, cl, cm):
    """Name the solved angle or elevon outside AVL's validity range, or return None.

    AVL solves alpha for a lift target and the symmetric elevon for a pitch
    moment target. Prescribed values are not limited.
    """
    state = "AVL trim" if cm is not None else "AVL lift-matched state"
    if cl is not None and abs(result["alpha"]) > AVL_ALPHA_LIMIT_DEG:
        return (f"{state} at alpha {result['alpha']:.1f}° is outside the model's "
                f"{AVL_ALPHA_LIMIT_DEG:g}° validity range")
    if cm is not None and abs(result["pitch"]) > AVL_CONTROL_LIMIT_DEG:
        return (f"{state} at elevon {result['pitch']:+.1f}° is outside the model's "
                f"±{AVL_CONTROL_LIMIT_DEG:g}° validity range")
    return None


def _lattice_key_and_reference(lattice):
    """Ignore only the reference line of a recognized wing-only lattice."""
    before, header, rest = lattice.partition(_REFERENCE_HEADER)
    reference_line, newline, after = rest.partition("\n")
    fields = tuple(reference_line.split(" "))
    # AVL's cached body source and doublet strengths depend on XYZref.
    if (not header or not newline or len(fields) != 3 or _REFERENCE_HEADER in after
            or _BODY_CARD.search(after)):
        return lattice, None
    # Pass the header's decimal text through AVL's fixed-width command input.
    if not all(len(field) <= 64 and _REFERENCE_COORDINATE.fullmatch(field) and math.isfinite(float(field))
               for field in fields):
        return lattice, None
    return (before, after), fields


def _st_coordinate(value):
    """Round a coordinate to the five significant digits in AVL's ST header."""
    return float(f"{value:.5g}")


def _read_st_reference(output):
    reported = _ST_REFERENCE.search(output)
    if reported is None:
        return None
    try:
        coordinates = tuple(map(float, reported.groups()))
    except ValueError:
        return None
    return coordinates if all(map(math.isfinite, coordinates)) else None


class _AVLSession:
    """One running stock AVL process bound to one lattice.

    AVL reads the initial moment reference from the geometry header. The
    run-case parameters can move it for wing-only lattices while preserving
    the matrix factorization. Each state resets the run-case settings and
    operating constraints, executes, and writes stability output under a new
    name to avoid AVL's overwrite prompt. A run-case file saved after it marks
    the end of the state. AVL saves that file with or without a solution, so a
    marker without output means that AVL found no solution, as an unconverged
    trim does, and a fresh run then decides the state.
    """

    def __init__(self, executable, lattice, key, reference):
        self.key = key
        self._reference = reference
        self._reported_reference = None
        self.directory = tempfile.TemporaryDirectory(prefix="fw-avl-session-")
        self.states = count()
        self._prescribed_controls = None
        self.process = None
        try:
            Path(self.directory.name, "airplane.avl").write_text(lattice, encoding="utf-8")
            # The same text-mode pipe as AeroSandbox's fresh run, so line endings match.
            self.process = subprocess.Popen(
                [executable, "airplane.avl"], cwd=self.directory.name, stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True,
            )
            self._send(_SESSION_PREFIX)
        except BaseException:
            self.close()
            raise

    def _send(self, keystrokes):
        self.process.stdin.write("\n".join(keystrokes) + "\n")
        self.process.stdin.flush()

    def _reference_changes(self, reference):
        if reference is None or reference == self._reference:
            return ()
        pairs = zip(map(float, self._reference), map(float, reference), strict=True)
        return tuple((axis, new) for axis, (old, new) in enumerate(pairs) if old.hex() != new.hex())

    def can_serve(self, key, reference):
        if key != self.key:
            return False
        changes = self._reference_changes(reference)
        if not changes:
            return True
        # Use AVL's actual prior display. Its rounding can differ from
        # Python's at a tie. Treat the signs of zero as indistinguishable.
        return self._reported_reference is not None and all(
            self._reported_reference[axis] != _st_coordinate(new) for axis, new in changes
        )

    def run(self, key, reference, keystrokes, timeout, *, prescribed_controls=None):
        """Execute one state's keystrokes after the OPER prefix and return AVL's stability output.

        Return None when AVL stops, times out, fails to move the reference
        or finishes the state without a solution. The caller discards the session
        and runs the state in a fresh subprocess. After a state without a
        solution the session's input stays in step, since a refused `st`
        reads no further line.
        """
        if key != self.key:
            raise RuntimeError("An AVL session serves only its own lattice")
        state = next(self.states)
        output, marker = (Path(self.directory.name, f"state{state}.{suffix}") for suffix in ("st", "ready"))
        if output.exists() or marker.exists():
            raise RuntimeError("AVL session output names must be new")
        deadline = perf_counter() + timeout
        reference_changes = self._reference_changes(reference)
        if reference_changes:
            # OPER M sets the run-case reference that EXEC passes to GUCALC
            # and AERO. Insert the coordinates before the parameter menu exits.
            if self._reported_reference is None or keystrokes[:1] != ["m"] or "" not in keystrokes:
                return None
            settings_end = keystrokes.index("")
            coordinates = [f"{axis} {value}" for axis, value in zip("xyz", reference, strict=True)]
            keystrokes = [*keystrokes[:settings_end], *coordinates, *keystrokes[settings_end:]]
        # EXEC sets prescribed alpha, beta and rates before iterating. With
        # the same pitch, roll and reference, retaining the prescribed
        # controls saves a Newton step. Otherwise I gives a fresh start.
        retain_controls = (not reference_changes and prescribed_controls is not None
                           and prescribed_controls == self._prescribed_controls)
        self._prescribed_controls = None
        try:
            initialize = [] if retain_controls else ["i"]
            # ST only writes a solved state. S always writes the run cases.
            self._send([*keystrokes, *initialize, "x", f"st {output.name}", "s", marker.name])
        except OSError:
            return None
        while not marker.exists():
            if self.process.poll() is not None or perf_counter() > deadline:
                return None
            sleep(_SESSION_POLL_SECONDS)
        if not output.exists():
            # A fresh run confirms the unsolved state and gives its error message.
            return None
        try:
            result = output.read_text(encoding="utf-8")
        except OSError:
            return None
        if reference is not None and (reference_changes or self._reported_reference is None):
            reported = _read_st_reference(result)
            if reference_changes:
                # An unchanged coordinate keeps AVL's prior rounding.
                expected = [value.hex() for value in self._reported_reference]
                for axis, value in reference_changes:
                    expected[axis] = _st_coordinate(value).hex()
                if reported is None or [value.hex() for value in reported] != expected:
                    return None
            self._reported_reference = reported
        self._reference = reference
        self._prescribed_controls = prescribed_controls
        return result

    def close(self):
        process, self.process = self.process, None
        if process is not None:
            try:
                # Leave OPER and quit. AVL also exits at the end of its input.
                process.communicate("\nquit\n", timeout=5)
            except (OSError, ValueError, subprocess.SubprocessError):
                process.kill()
                process.wait()
        self.directory.cleanup()


class _Sessions:
    """The AVL session of one case task, reused for verifiable reference changes."""

    def __init__(self):
        self.session = None

    def run(self, executable, lattice, keystrokes, timeout, *, prescribed_controls=None):
        lattice_key, reference = _lattice_key_and_reference(lattice)
        key = executable, lattice_key
        reused = self.session is not None and self.session.can_serve(key, reference)
        if not reused:
            self.close()
            try:
                self.session = _AVLSession(executable, lattice, key, reference)
            except OSError:
                # AVL did not start or exited before its setup keystrokes.
                return None
        output = self.session.run(key, reference, keystrokes, timeout,
                                  prescribed_controls=prescribed_controls)
        if output is None:
            self.close()
        elif reused and (runtime := active_runtime()):
            runtime.hit("avl_session_state")
        return output

    def close(self):
        session, self.session = self.session, None
        if session is not None:
            session.close()


@contextmanager
def avl_session_scope():
    """Let flying-wing AVL states in this scope share one running AVL per lattice.

    A case task opens one scope. Its session closes when the scope ends, so a
    worker has at most one AVL child, which waits while the worker computes.
    """
    if _SESSIONS.get() is not None or not avl_sessions_enabled():
        yield
        return
    sessions = _Sessions()
    token = _SESSIONS.set(sessions)
    try:
        yield
    finally:
        _SESSIONS.reset(token)
        sessions.close()


def discard_avl_session():
    """Close the current session, so the next state starts in a new AVL process."""
    if (sessions := _SESSIONS.get()) is not None:
        sessions.close()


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
                wing, f"{wing.name} {side}", _STRIPS_PER_HALF, side=side, component=1,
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

    def run(self, run_command=None):
        """Run this state in the task's AVL session, or in a fresh subprocess."""
        sessions = _SESSIONS.get()
        if sessions is None or self.lattice_writer is None:
            return super().run(run_command)
        keystrokes = self._default_keystroke_file_contents()
        split = keystrokes.index("m")
        if keystrokes[:split] != _SESSION_PREFIX:
            raise RuntimeError("AeroSandbox's AVL keystroke prefix changed; the session cannot replay it")
        keystrokes = keystrokes[split:] + ([] if run_command is None else [run_command])
        prescribed_controls = tuple(keystrokes[-2:]) if run_command is None else None
        lattice = self.lattice_writer(super().write_avl, self.xyz_ref, None)
        output = sessions.run(self.avl_command, lattice, keystrokes,
                              min(self.timeout, _SESSION_TIMEOUT_SECONDS),
                              prescribed_controls=prescribed_controls)
        if output is None:
            # A fresh run decides the result of a state the session could not finish. It also tells
            # a state without a solution from an AVL that was killed or hung, which fails the evaluation.
            return super().run(run_command)
        return self._results(output)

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


def avl_process_memory(airplane):
    """The memory one AVL process holds for this wing's lattice.

    Its three influence matrices hold seven double-precision numbers per pair
    of vortices. The rest is the program and its smaller arrays. Lattices of
    3,216 and 3,696 vortices held 611 and 797 MiB, within 1% of this. The
    margin is in the lifting-line reservation that this is added to.
    """
    wing, = airplane.wings
    strips = 2 * int(avl_strip_counts([section.xyz_le for section in wing.xsecs], _STRIPS_PER_HALF).sum())
    return 64 * 1024**2 + 7 * 8 * (AVL_CHORDWISE_PANELS * strips)**2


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
                    before, separator, rest = content.partition(_REFERENCE_HEADER)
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
        content = before + reference + after
        if path is not None:
            Path(path).write_text(content, encoding="utf-8")
        return content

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
            timeout=AVL_TIMEOUT_SECONDS,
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
        except OSError as error:
            raise infrastructure_failure(f"AVL could not run: {error}") from error
        except (ValueError, KeyError) as error:
            discard_avl_session()
            raise ControlSolveError(f"AVL could not evaluate the flying wing: {error}") from error
        try:
            return self._checked(result, avl, speed, atmosphere, cg, alpha, pitch, roll, helix, cl, cm)
        except ControlSolveError:
            # After a rejected state the next state starts a new session, as
            # after any state the session could not finish.
            discard_avl_session()
            raise

    def _checked(self, result, avl, speed, atmosphere, cg, alpha, pitch, roll, helix, cl, cm):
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
        if reason := _validity_gap(result, cl=cl, cm=cm):
            raise AVLValidityError(reason)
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
                    diagnostics = run_avl(self.executable, directory, commands, timeout=AVL_TIMEOUT_SECONDS)
                rows = (directory / "roots.eig").read_text(encoding="utf-8").splitlines()
                roots = [complex(float(real), float(imag)) for _, real, imag in (
                    line.split() for line in rows if line.strip() and not line.startswith("#")
                )]
            except (OSError, ValueError) as error:
                raise ControlSolveError(f"AVL did not return native eigenvalues: {error}") from error
            if not roots or any(not math.isfinite(abs(root)) for root in roots):
                raise ControlSolveError(f"AVL native eigenvalues are missing or nonfinite: {diagnostics.strip()}")
            return roots
