"""Matched-lift AVL control authority and geometric V-tail volume for MVP-3."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile

import aerosandbox as asb
import numpy as np

from .mvp_inputs import ControlTravel
from .mvp_runtime import (
    MEMORY_ADVICE, WorkDeadlineExceeded, active_runtime, check_work_deadline, infrastructure_failure,
    record_solver_call, solver_timeout,
)

# A state takes about half a second, but 8.9 s with 16 busy processes per core and over 20 s with 48. Past this limit
# the AVL counts as hung and fails the evaluation.
AVL_TIMEOUT_SECONDS = 60
AVL_AUTHORITY_BAND = 0.25
PITCH_TRIM_BAND_DEG = 2.0
CG_REUSE_MAC = 0.01
CL_TOLERANCE = 2e-5
MOMENT_TOLERANCE = 5e-5
AVL_CHORDWISE_PANELS = 12
AVL_WING_TARGET_STRIPS = 24
AVL_TAIL_TARGET_STRIPS = 16
ROLL_RATE_PROBE = 0.05
YAW_PROBE_DEG = 10.0
# AVL's CLAF card on every wing section. AeroSandbox writes 1 + 0.77 t/c, which raises the lift slope of a
# thick section. AVL applies it by moving each control point aft, so with several chordwise panels it also moves
# the section's aerodynamic centre forward and raises a reflexed section's Cm0. The default therefore leaves the
# lattice uncorrected. "thickness" restores AeroSandbox's rule, for sensitivity runs and replays of older evidence.
# Evidence: docs/studies/fw-flow5-pitch, docs/studies/tailed-tunnel.
AVL_CLAF_ENV = "PLANEOPT_AVL_CLAF"
AVL_CLAF_UNIT = "1"
AVL_CLAF_THICKNESS = "thickness"


class ControlInputError(ValueError):
    """Evidence required by an individual control check is unavailable."""


class ControlSolveError(RuntimeError):
    """AVL did not produce usable evidence at the specified state."""


def avl_claf(setting=None):
    """Resolve the CLAF setting from an explicit choice, the environment or the default."""
    setting = os.environ.get(AVL_CLAF_ENV, AVL_CLAF_UNIT) if setting is None else setting
    if setting not in (AVL_CLAF_UNIT, AVL_CLAF_THICKNESS):
        raise ValueError(f"The AVL CLAF setting ({AVL_CLAF_ENV}) must be {AVL_CLAF_UNIT!r} or "
                         f"{AVL_CLAF_THICKNESS!r}, not {setting!r}")
    return setting


def _verdict(expected, worst, detail, *, expected_strict=False, worst_strict=False, **metrics):
    expected_status = "pass" if expected > 0 or (expected == 0 and not expected_strict) else "fail"
    worst_status = "pass" if worst > 0 or (worst == 0 and not worst_strict) else "fail"
    return dict(status=worst_status, expected_status=expected_status, worst_status=worst_status,
                expected_margin=expected, worst_margin=worst, detail=detail, **metrics)


def _combined_control_travel(pitch, pitch_band, differential, differential_range, minimum, maximum):
    """Add signed commands and measure nominal and worst remaining physical travel."""
    combined = pitch + differential
    low = pitch - pitch_band + differential_range[0]
    high = pitch + pitch_band + differential_range[1]
    expected = min(combined - minimum, maximum - combined)
    worst = min(low - minimum, maximum - high)
    return combined, [low, high], (expected, worst)


def _unavailable(status, detail):
    return dict(status=status, expected_margin=None, worst_margin=None, detail=detail)


def vertical_tail_volume(airplane, cg_xyz_m, volume_min):
    """Weight each tail interval by its true area and squared local cant."""
    tail = airplane.wings[1]
    edges = np.array([section.xyz_le for section in tail.xsecs])
    yz = np.diff(edges[:, 1:], axis=0)
    lengths_squared = (yz**2).sum(axis=1)
    if np.any(lengths_squared <= 0):
        raise ControlInputError("V-tail sections must have nonzero span in the YZ plane")
    sin_squared = yz[:, 1] ** 2 / lengths_squared
    true_areas = np.asarray(tail.area(_sectional=True)) * (2 if tail.symmetric else 1)
    effective_areas = true_areas * sin_squared
    arms = np.asarray(tail.aerodynamic_center(_sectional=True))[:, 0] - cg_xyz_m[0]
    volume = float(effective_areas @ arms / (airplane.s_ref * airplane.b_ref))
    margin = volume - volume_min
    return _verdict(margin, margin, f"Effective vertical-tail volume {volume:.4f}; minimum {volume_min:.4f}",
                    effective_vertical_tail_volume=volume, minimum=volume_min,
                    true_tail_area_m2=float(sum(true_areas)),
                    effective_vertical_area_m2=float(sum(effective_areas)),
                    sectional_quarter_mac_arms_m=arms.tolist(),
                    sectional_cant_deg=np.degrees(np.arctan2(yz[:, 1], yz[:, 0])).tolist(),
                    cg_xyz_m=list(cg_xyz_m))


def _gains_by_section(wing, control_name):
    """Read interval-start attachments, as used by the WingBuilder adapter."""
    hinges = []
    for section in wing.xsecs[:-1]:
        controls = [c for c in section.control_surfaces if c.name == control_name]
        if len(controls) > 1:
            raise ControlInputError(f"Multiple {control_name} hinges on one interval")
        hinge = None
        if controls:
            control = controls[0]
            hinge = float(control.hinge_point)
            if not control.trailing_edge or not 0 < hinge < 1:
                raise ControlInputError(f"Expected a trailing-edge {control_name} hinge")
        hinges.append(hinge)
    return hinges


def _section_hinges(wing, control_name):
    """Map sampled straight-hinge stations to AVL's two-ended intervals."""
    intervals = _gains_by_section(wing, control_name)
    indices = [i for i, hinge in enumerate(intervals) if hinge is not None]
    if not indices:
        return [None] * len(wing.xsecs)
    start, end = indices[0], indices[-1] + 1
    if indices != list(range(start, end)):
        raise ControlInputError(f"Expected one contiguous {control_name} hinge on each half")
    # WingBuilder attaches the hinge at the start of each controlled interval
    # and omits it at the outboard boundary. Infer the final hinge point from
    # the straight line through its two last sampled points in AVL coordinates.
    # A single-interval fixture has only one sample, so carry its fraction.
    boundary = intervals[end - 1]
    if end - start > 1:
        inner, outer, tip = wing.xsecs[end - 2:end + 1]
        xi = float(inner.xyz_le[0] + intervals[end - 2] * inner.chord)
        xo = float(outer.xyz_le[0] + boundary * outer.chord)
        yz_inner = np.asarray(outer.xyz_le[1:]) - inner.xyz_le[1:]
        yz_outer = np.asarray(tip.xyz_le[1:]) - outer.xyz_le[1:]
        fraction = float(np.linalg.norm(yz_outer) / np.linalg.norm(yz_inner))
        boundary = (xo + fraction * (xo - xi) - tip.xyz_le[0]) / tip.chord
        if not 0 < boundary < 1:
            raise ControlInputError(f"Inferred outboard {control_name} hinge lies outside its chord")
    return intervals[:end] + [boundary] + [None] * (len(intervals) - end)


def _oriented_half_surface(wing, name, side):
    """Copy one half with sections ordered in the positive span direction."""
    surface = deepcopy(wing)
    surface.name = name
    if side == "left":
        for section in surface.xsecs:
            section.xyz_le[1] *= -1
        surface.xsecs.reverse()
    surface.symmetric = False
    return surface


def avl_strip_counts(edges, nominal_strips):
    """Share out a half-surface's AVL strips by section interval, at least one each."""
    lengths = np.linalg.norm(np.diff(np.asarray(edges, dtype=float)[:, 1:], axis=0), axis=1)
    return np.maximum(1, np.round(nominal_strips * lengths / lengths.sum())).astype(int)


def _solver_surface(wing, name, nominal_strips, *, side, component=None, analysis_class=None):
    """Retain a continuous lattice and every sampled geometry station."""
    analysis_class = analysis_class or _ExactControlAVL
    edges = np.array([section.xyz_le for section in wing.xsecs])
    lengths = np.linalg.norm(np.diff(edges[:, 1:], axis=0), axis=1)
    if (not wing.symmetric or abs(edges[0, 1]) > 1e-8 or not len(lengths)
        or np.any(lengths <= 0)):
        raise ControlInputError(f"{wing.name} needs an ordered, centreline-rooted half-surface")
    counts = avl_strip_counts(edges, nominal_strips)
    surface = _oriented_half_surface(wing, name, side)
    if side == "left":
        counts = counts[::-1]
    # AeroSandbox looks up analysis options by the concrete class. Allocate
    # panels per interval so closely spaced samples each get a lattice strip.
    surface.analysis_specific_options[analysis_class] = dict(
        wing_level_spanwise_spacing=False, chordwise_resolution=AVL_CHORDWISE_PANELS,
        component=component,
    )
    for i, section in enumerate(surface.xsecs):
        section.control_surfaces = []
        if i < len(counts):
            section.analysis_specific_options[analysis_class] = dict(
                spanwise_resolution=int(counts[i]), spanwise_spacing="uniform",
            )
    return surface


def run_avl(executable, directory, keystrokes, timeout):
    """Run AVL on the directory's airplane.avl until it quits, and return its diagnostics.

    AVL exits normally whether or not it solved a state, so the caller reads
    from its output files what it found, and a missing one means no solution.
    An AVL that did not start, was killed, crashed or hung found nothing out
    about the candidate, so that fails the evaluation instead. AVL limits its
    iterations and solves a state in about half a second, so a timeout is not a
    slow convergence either.
    """
    effective_timeout, deadline_limited = solver_timeout(timeout)
    record_solver_call("avl_fresh")
    try:
        process = subprocess.run(
            [executable, "airplane.avl"], cwd=directory, input="\n".join(keystrokes),
            text=True, timeout=effective_timeout,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
    except subprocess.TimeoutExpired as error:
        if deadline_limited:
            raise WorkDeadlineExceeded from error
        raise infrastructure_failure(f"AVL did not finish a state within {timeout:g} s. The machine may be "
                                     f"overloaded. {MEMORY_ADVICE}") from error
    except OSError as error:
        raise infrastructure_failure(f"AVL could not run: {error}") from error
    if code := process.returncode:
        if code < 0:
            try:
                name = signal.Signals(-code).name
            except ValueError:
                name = f"signal {-code}"
            raise infrastructure_failure(f"An AVL process was ended by {name}. {MEMORY_ADVICE}")
        # A process that Windows killed only has an exit code. A Fortran run-time error explains itself.
        detail = process.stderr.strip()[-500:]
        raise infrastructure_failure(f"An AVL process ended abnormally with exit code {code}. "
                                     + (f"It reported: {detail}" if detail else MEMORY_ADVICE))
    check_work_deadline()
    return process.stderr


@contextmanager
def avl_work_directory(*, ignore_cleanup_errors=False):
    runtime = active_runtime()
    strict = runtime is not None and runtime.screening
    directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=ignore_cleanup_errors and not strict)
    try:
        yield Path(directory.name)
    finally:
        try:
            directory.cleanup()
        except OSError as error:
            if strict:
                raise infrastructure_failure(f"Could not clean up the AVL working directory: {error}") from error
            raise


class _CardAVL(asb.AVL):
    """Add explicit control cards and the CLAF setting to AeroSandbox geometry and airfoil exports."""

    def __init__(self, *, claf=None, **kwargs):
        super().__init__(**kwargs)
        self.claf = avl_claf(claf)
        # Analysis defaults reach every section, control sections included, without touching the airplane.
        # AeroSandbox applies its thickness rule where the factor is None.
        defaults = type(self).default_analysis_specific_options
        self.default_analysis_specific_options = {
            **defaults, asb.WingXSec: {**defaults[asb.WingXSec],
                                       "cl_alpha_factor": 1 if self.claf == AVL_CLAF_UNIT else None},
        }

    def run(self, run_command=None):
        """AeroSandbox 4.2.10's `AVL.run` in a fresh subprocess, telling no solution from a dead AVL.

        AeroSandbox reports both as the same missing output file.
        """
        check_work_deadline()
        with avl_work_directory(ignore_cleanup_errors=True) as directory:
            self.write_avl(directory / "airplane.avl")
            commands = [*self._default_keystroke_file_contents(), *([] if run_command is None else [run_command])]
            run_avl(self.avl_command, directory, [*commands, "x", "st", "output.txt", "o", "", "", "quit"],
                    self.timeout)
            output = directory / "output.txt"
            if not output.exists():
                raise ValueError("AVL found no solution for the state")
            return self._results(output.read_text(encoding="utf-8"))

    def _results(self, output_data):
        """AeroSandbox 4.2.10's `AVL.run` result from AVL's stability output, after its subprocess."""
        res = self.parse_unformatted_data_output(output_data, data_identifier=" =", overwrite=False)
        for key_to_lowerize in ["Alpha", "Beta", "Mach"]:
            res[key_to_lowerize.lower()] = res.pop(key_to_lowerize)
        for key in list(res.keys()):
            if "tot" in key:
                res[key.replace("tot", "")] = res.pop(key)
        q = self.op_point.dynamic_pressure()
        S = self.airplane.s_ref
        b = self.airplane.b_ref
        c = self.airplane.c_ref
        res["p"] = res["pb/2V"] * (2 * self.op_point.velocity / b)
        res["q"] = res["qc/2V"] * (2 * self.op_point.velocity / c)
        res["r"] = res["rb/2V"] * (2 * self.op_point.velocity / b)
        res["L"] = q * S * res["CL"]
        res["Y"] = q * S * res["CY"]
        res["D"] = q * S * res["CD"]
        res["l_b"] = q * S * b * res["Cl"]
        res["m_b"] = q * S * c * res["Cm"]
        res["n_b"] = q * S * b * res["Cn"]
        try:
            res["Clb Cnr / Clr Cnb"] = res["Clb"] * res["Cnr"] / (res["Clr"] * res["Cnb"])
        except ZeroDivisionError:
            res["Clb Cnr / Clr Cnb"] = np.nan
        res["F_w"] = [-res["D"], res["Y"], -res["L"]]
        res["F_b"] = self.op_point.convert_axes(*res["F_w"], from_axes="wind", to_axes="body")
        res["F_g"] = self.op_point.convert_axes(*res["F_b"], from_axes="body", to_axes="geometry")
        res["M_b"] = [res["l_b"], res["m_b"], res["n_b"]]
        res["M_g"] = self.op_point.convert_axes(*res["M_b"], from_axes="body", to_axes="geometry")
        res["M_w"] = self.op_point.convert_axes(*res["M_b"], from_axes="body", to_axes="wind")
        return res

    def write_avl(self, filepath=None):
        content = super().write_avl(filepath)
        if any(line.strip() == "CONTROL" for line in content.splitlines()):
            raise ControlInputError("Unexpected extra controls in AeroSandbox AVL geometry")
        section_cards = iter(self._cards)
        card = []
        lines = []
        for line in content.splitlines():
            keyword = line.strip()
            if keyword in ("SECTION", "SURFACE", "BODY"):
                lines.extend(card)
                card = next(section_cards, []) if keyword == "SECTION" else []
            lines.append(line)
        lines.extend(card)
        if next(section_cards, None) is not None:
            raise ControlInputError("AVL section export does not match the sampled geometry")
        content = "\n".join(lines) + "\n"
        if filepath is not None:
            Path(filepath).write_text(content, encoding="utf-8")
        return content


class _ExactControlAVL(_CardAVL):
    """Encode the linked commands used by the conventional control evaluator."""

    def __init__(self, *, airplane, gains, control_kind=None, **kwargs):
        wing, tail, *other = airplane.wings
        wing_hinges = (_section_hinges(wing, "aileron") if control_kind in (None, "aileron")
                       else [None] * len(wing.xsecs))
        pitch_name = "ruddervator" if any(
            c.name == "ruddervator" for section in tail.xsecs for c in section.control_surfaces
        ) else "elevator"
        tail_hinges = (_section_hinges(tail, pitch_name) if control_kind in (None, pitch_name)
                        else [None] * len(tail.xsecs))
        if not any(hinge is not None for hinge in wing_hinges + tail_hinges):
            raise ControlInputError("AVL geometry has no trailing-edge control intervals")
        parts = []
        self._cards = []
        for surface, hinges, control, strips, component in (
            (wing, wing_hinges, "aileron", AVL_WING_TARGET_STRIPS, 1),
            (tail, tail_hinges, pitch_name, AVL_TAIL_TARGET_STRIPS, None),
        ):
            for side in ("right", "left"):
                # Keep both wing halves in the same AVL component, as they
                # would be with YDUPLICATE, to preserve mutual vortex influence.
                parts.append(_solver_surface(
                    surface, f"{surface.name} {side}", strips, side=side, component=component,
                ))
                gain = gains.get(f"{control}_{side}", 0.0)
                side_hinges = hinges[::-1] if side == "left" else hinges
                self._cards.extend(
                    [] if hinge is None else [
                        "CONTROL", f"all_deflections {gain:.12g} {hinge:.12g} 0 0 0 1",
                    ]
                    for hinge in side_hinges
                )
        airplane = deepcopy(airplane)
        airplane.wings = parts + other
        super().__init__(airplane=airplane, **kwargs)

def _balance(run, coefficient, neutral, probe, *, minimum_slope=None):
    """Find a zero moment by secant updates and verify it in an AVL run."""
    def state(command):
        result = run(command)
        return command, result[coefficient]

    left = (0.0, neutral)
    right = state(probe)
    if minimum_slope is not None and (right[1] - neutral) / probe <= minimum_slope:
        raise ControlSolveError(f"Unexpected {coefficient} response to differential ruddervator command")
    for _ in range(5):
        if right[0] != 0 and abs(right[1]) <= MOMENT_TOLERANCE:
            return right
        slope = (right[1] - left[1]) / (right[0] - left[0])
        if abs(slope) < 1e-8:
            break
        command = right[0] - right[1] / slope
        if not math.isfinite(command) or command == right[0]:
            break
        left, right = right, state(command)
    if abs(right[1]) <= MOMENT_TOLERANCE:
        return right
    raise ControlSolveError(f"AVL did not balance {coefficient}; residual {right[1]:+.6f}")


class ControlEvaluator:
    """Per-candidate AVL evidence cache, independent of current LL pitch trim."""

    def __init__(self, airplane, travel: Mapping[str, ControlTravel], *, avl_command="avl",
                 tail_type="v_tail", atmosphere=None, helix_min,
                 sideslip_deg, Vv_min, claf=None):
        self.airplane = airplane
        self.claf = avl_claf(claf)
        self.travel = dict(travel)
        self.avl_command = avl_command
        executable = shutil.which(avl_command)
        self.executable = str(Path(executable).resolve()) if executable else None
        self.tail_type = tail_type
        self.atmosphere = atmosphere
        self.helix_min = helix_min
        self.sideslip_deg = sideslip_deg
        self.volume_min = Vv_min
        self._cache = {}

    def _physical_travel(self, kind):
        identifiers = [f"{kind}_{side}" for side in ("right", "left")]
        if not all(key in self.travel for key in identifiers):
            raise ControlInputError(f"Workbook travel required for both physical {kind} surfaces")
        for key in identifiers:
            travel = self.travel[key]
            if (travel.positive_direction != "trailing_edge_down"
                or not -90 <= travel.min_deflection_deg < 0 < travel.max_deflection_deg <= 90):
                raise ControlInputError(f"Invalid trailing-edge-down travel for {key}")
        return {key: self.travel[key] for key in identifiers}

    def _runner(self, speed, cl, cg, atmosphere, control_kind):
        def run(*, gains=None, beta=0.0, roll_rate=0.0):
            point = asb.OperatingPoint(
                velocity=speed, atmosphere=atmosphere, beta=beta,
                p=roll_rate * 2 * speed / self.airplane.b_ref,
            )
            avl = _ExactControlAVL(airplane=self.airplane, gains=gains or {}, op_point=point,
                                   control_kind=control_kind, xyz_ref=cg, avl_command=self.executable,
                                   timeout=AVL_TIMEOUT_SECONDS, claf=self.claf)
            # Low-speed incompressible lattice, with alpha free to match CL in
            # every run. Mach is held at zero so speed changes at equal CL are
            # equivalent for these nondimensional coefficients.
            try:
                result = avl.run(f"m\nmn 0\n\na c {cl:.12g}")
            except OSError as error:
                raise infrastructure_failure(f"AVL could not run: {error}") from error
            except (ValueError, KeyError) as error:
                raise ControlSolveError(f"AVL could not return matched-lift evidence: {error}") from error
            needed = ("alpha", "beta", "mach", "CL", "Cl", "Cn", "CY", "Cm", "pb/2V")
            if not all(k in result and math.isfinite(result[k]) for k in needed):
                raise ControlSolveError("AVL coefficients or prescribed state were missing or nonfinite")
            if (abs(result["CL"] - cl) > CL_TOLERANCE
                or abs(result["beta"] - beta) > 1e-4
                or abs(result["pb/2V"] - roll_rate) > 1e-4
                or abs(result["mach"]) > 1e-5):
                raise ControlSolveError("AVL did not achieve matched lift, beta, roll rate, or Mach")
            return result
        return run

    def _sample(self, key, speed, cl, cg, atmosphere, sample):
        previous = self._cache.get(key)
        distance = math.dist(previous["solved_cg_xyz_m"], cg) if previous else None
        same_cl = previous is not None and math.isclose(
            previous["target_cl"], cl, rel_tol=1e-6, abs_tol=1e-7,
        )
        reuse = same_cl and distance <= CG_REUSE_MAC * self.airplane.c_ref
        if reuse:
            reason = "matched incompressible lift coefficient and CG within 1% MAC"
            evidence = previous
        else:
            if previous is None:
                reason = "first solve for this control check"
            elif not same_cl:
                reason = "target lift coefficient changed"
            else:
                reason = "CG moved more than 1% MAC from the last solve"
            evidence = dict(
                target_cl=cl, solved_cg_xyz_m=list(cg), solved_speed_mps=speed,
                solved_density_kg_m3=float(atmosphere.density()),
                data=sample(self._runner(speed, cl, cg, atmosphere,
                                         "aileron" if key == "R7" else "ruddervator")),
            )
            self._cache[key] = evidence
        provenance = {k: v for k, v in evidence.items() if k != "data"}
        provenance.update(
            reused=reuse, reason=reason, requested_target_cl=cl, requested_speed_mps=speed,
            requested_cg_xyz_m=list(cg), requested_density_kg_m3=float(atmosphere.density()),
            cg_displacement_mac=math.dist(cg, evidence["solved_cg_xyz_m"]) / self.airplane.c_ref,
            solver="AVL", mach=0.0, executable=self.executable,
            chordwise_panels=AVL_CHORDWISE_PANELS, claf=self.claf,
            wing_target_strips_per_half=AVL_WING_TARGET_STRIPS,
            tail_target_strips_per_half=AVL_TAIL_TARGET_STRIPS,
            matched_lift_tolerance=CL_TOLERANCE, moment_residual_tolerance=MOMENT_TOLERANCE,
        )
        return evidence["data"], provenance

    def _roll_samples(self, run):
        travel = self._physical_travel("aileron")
        if not any(h is not None for h in _gains_by_section(self.airplane.wings[0], "aileron")):
            raise ControlInputError("Candidate has no aileron control interval")
        up = run(roll_rate=ROLL_RATE_PROBE)
        down = run(roll_rate=-ROLL_RATE_PROBE)
        damping = (up["Cl"] - down["Cl"]) / (2 * ROLL_RATE_PROBE)
        if damping >= -1e-8:
            raise ControlSolveError(f"AVL roll damping {damping:+.6f} is non-restoring")
        results = []
        for direction, expected_sign in (("right_down", -1), ("left_down", 1)):
            gains = {
                key: (limit.max_deflection_deg if key.endswith(direction.removesuffix("_down"))
                      else limit.min_deflection_deg)
                for key, limit in travel.items()
            }
            full = run(gains=gains)
            if full["Cl"] * expected_sign <= 0:
                raise ControlSolveError(f"AVL roll sign failed for {direction}")
            helix, residual = _balance(
                lambda rate: run(gains=gains, roll_rate=rate), "Cl",
                full["Cl"], -full["Cl"] / damping,
            )
            results.append(dict(direction=direction, deflection_deg=gains, helix=helix,
                                expected_helix=abs(helix),
                                worst_helix=abs(helix) * (1 - AVL_AUTHORITY_BAND),
                                best_helix=abs(helix) * (1 + AVL_AUTHORITY_BAND),
                                full_deflection_Cl=full["Cl"], roll_residual=residual,
                                matched_cl=full["CL"], alpha_deg=full["alpha"]))
        return dict(roll_damping=damping, directions=results)

    def _yaw_samples(self, run):
        self._physical_travel("ruddervator")
        tail = self.airplane.wings[1]
        if tail.xsecs[-1].xyz_le[2] < tail.xsecs[0].xyz_le[2]:
            raise ControlInputError("Inverted V-tail geometry is unsupported by the R10 yaw convention")
        if not any(h is not None for h in _gains_by_section(tail, "ruddervator")):
            raise ControlInputError("Candidate has no ruddervator control interval")
        results = []
        for beta in (-self.sideslip_deg, self.sideslip_deg):
            neutral = run(beta=beta)

            def differential(command):
                return run(beta=beta, gains={"ruddervator_right": command,
                                             "ruddervator_left": -command})

            # Right trailing edge down produces positive yaw; the two signed
            # beta runs independently establish the balancing commands.
            probe = math.copysign(YAW_PROBE_DEG, -neutral["Cn"])
            command, residual = _balance(differential, "Cn", neutral["Cn"], probe,
                                         minimum_slope=1e-8)
            results.append(dict(beta_deg=beta, neutral_Cn=neutral["Cn"], neutral_CY=neutral["CY"],
                                yaw_residual=residual, right_yaw_deg=command, left_yaw_deg=-command,
                                matched_cl=neutral["CL"], alpha_deg=neutral["alpha"]))
        return results

    def _mix(self, yaw_cases, pitch, case, provenance):
        travel = self._physical_travel("ruddervator")
        rows = []
        for sample in yaw_cases:
            for key, limits in travel.items():
                yaw = sample[f"{key.removeprefix('ruddervator_')}_yaw_deg"]
                # Lower control effectiveness requires larger command for
                # the same yaw moment. Apply both ends because a pitch/yaw
                # cancellation can make the higher effectiveness govern.
                yaw_band = sorted(yaw / (1 + offset * AVL_AUTHORITY_BAND) for offset in (-1, 1))
                combined, deflection_band, (mixed_expected, mixed_worst) = _combined_control_travel(
                    pitch, PITCH_TRIM_BAND_DEG, yaw, yaw_band, limits.min_deflection_deg, limits.max_deflection_deg,
                )
                yaw_expected = min(yaw - limits.min_deflection_deg, limits.max_deflection_deg - yaw)
                yaw_worst = min(yaw_band[0] - limits.min_deflection_deg,
                                limits.max_deflection_deg - yaw_band[1])
                rows.append(dict(
                    surface=key, beta_deg=sample["beta_deg"], yaw_deg=yaw,
                    yaw_only_residual_deg=yaw_expected, yaw_only_worst_residual_deg=yaw_worst,
                    expected_deflection_deg=combined, band_deflection_deg=deflection_band,
                    mixed_expected_residual_deg=mixed_expected, mixed_worst_residual_deg=mixed_worst,
                    expected_margin=min(yaw_expected, mixed_expected),
                    worst_margin=min(yaw_worst, mixed_worst), travel=asdict(limits),
                ))
        def governing_case(yaw_field, mixed_field):
            return min(
                ((row[field], strict, row) for row in rows
                 for field, strict in ((yaw_field, True), (mixed_field, False))),
                key=lambda check: (check[0], not check[1]),
            )

        expected_margin, expected_strict, expected_row = governing_case(
            "yaw_only_residual_deg", "mixed_expected_residual_deg",
        )
        worst_margin, worst_strict, worst_row = governing_case(
            "yaw_only_worst_residual_deg", "mixed_worst_residual_deg",
        )
        yaw_mode = "yaw alone"
        mixed_mode = "combined pitch and yaw"
        mode = yaw_mode if worst_strict else mixed_mode
        if worst_margin == 0:
            remaining = "no travel remaining"
        else:
            remaining = (f"{abs(worst_margin):.2f}° "
                         f"{'beyond travel' if worst_margin < 0 else 'travel remaining'}")
        detail = (f"{worst_row['surface']}, {case}, beta {worst_row['beta_deg']:+g}°, {mode}: "
                  f"{remaining} at model extreme")
        return _verdict(
            expected_margin, worst_margin, detail, expected_strict=expected_strict, worst_strict=worst_strict,
            expected_governing=dict(surface=expected_row["surface"], beta_deg=expected_row["beta_deg"],
                                    mode=yaw_mode if expected_strict else mixed_mode),
            worst_governing=dict(surface=worst_row["surface"], beta_deg=worst_row["beta_deg"], mode=mode),
            case=case, surfaces=rows, yaw_cases=yaw_cases, pitch_trim_deg=pitch,
            pitch_band_deg=PITCH_TRIM_BAND_DEG, authority_band=AVL_AUTHORITY_BAND,
            not_checked=["Combined nonlinear pitch trim and linear AVL yaw command superposition"],
            provenance=provenance,
        )

    def evaluate(self, *, speed_mps, target_cl, cg_xyz_m, pitch_trim_deg, case="approach",
                 include_roll=True, include_yaw=True, atmosphere=None):
        results = {}
        try:
            cg = tuple(float(value) for value in cg_xyz_m)
        except (TypeError, ValueError, OverflowError):
            cg = ()
        if len(cg) != 3 or not all(map(math.isfinite, cg)):
            return {key: _unavailable("cannot_assess", "A finite full candidate CG is required")
                    for key, included in (("R7", include_roll), ("R9", True), ("R10", include_yaw))
                    if included}
        if self.tail_type == "v_tail":
            try:
                results["R9"] = vertical_tail_volume(self.airplane, cg, self.volume_min)
            except ControlInputError as error:
                results["R9"] = _unavailable("cannot_assess", str(error))
        else:
            results["R9"] = _unavailable("cannot_assess", "V-tail geometry required by R9")
        atmosphere = atmosphere or self.atmosphere or asb.Atmosphere()
        if hasattr(atmosphere, "asb"):
            atmosphere = atmosphere.asb()
        checks = []
        if include_roll:
            checks.append(("R7", self._roll_samples))
        if include_yaw:
            checks.append(("R10", self._yaw_samples))
        for key, sampler in checks:
            try:
                if self.executable is None:
                    raise ControlInputError(f"AVL executable {self.avl_command!r} is unavailable")
                if (speed_mps is None or target_cl is None or not math.isfinite(speed_mps)
                    or not math.isfinite(target_cl) or speed_mps <= 0 or target_cl <= 0):
                    raise ControlInputError("Positive approach speed and matched lift coefficient required")
                if key == "R10" and self.tail_type != "v_tail":
                    raise ControlInputError("V-tail ruddervators required by R10")
                if key == "R10" and (pitch_trim_deg is None or not math.isfinite(pitch_trim_deg)):
                    raise ControlInputError("Converged lifting-line approach pitch trim required")
                data, provenance = self._sample(key, speed_mps, target_cl, cg, atmosphere, sampler)
                if key == "R10":
                    results[key] = self._mix(data, pitch_trim_deg, case, provenance)
                else:
                    governing = min(data["directions"], key=lambda row: row["worst_helix"])
                    expected = governing["expected_helix"] - self.helix_min
                    worst = governing["worst_helix"] - self.helix_min
                    detail = (f"{case}, {governing['direction']}: wingtip helix "
                              f"{governing['expected_helix']:.4f} expected, "
                              f"{governing['worst_helix']:.4f} at the model extreme, "
                              f"minimum {self.helix_min:.4f}")
                    results[key] = _verdict(expected, worst, detail, case=case, **data,
                                            authority_band=AVL_AUTHORITY_BAND,
                                            minimum_helix=self.helix_min, provenance=provenance)
            except ControlInputError as error:
                results[key] = _unavailable("cannot_assess", str(error))
            except ControlSolveError as error:
                results[key] = _unavailable("did_not_converge", str(error))
        return results
