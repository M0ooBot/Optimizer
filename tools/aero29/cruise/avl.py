"""Keep one stock AVL process per cruise lattice while saving its raw strip files."""

from contextlib import ExitStack
from itertools import count
from pathlib import Path
import subprocess
import time

import aerosandbox as asb
import numpy as np

from planeopt.mvp_fw_avl import _SESSION_PREFIX

from ..baseline.solvers import _avl_analysis, _avl_geometry, _avl_strips, _checked_run, _fs_rows, _ft_coefficients


class StripSession:
    """Each case sets speed, density, alpha, controls and rates before solving."""

    def __init__(self, directory, candidate, plane, air, cg, executable, chordwise, spanwise):
        self.directory = Path(directory).resolve()
        self.candidate, self.plane, self.air, self.cg = candidate, plane, air, cg
        self.executable, self.chordwise, self.spanwise = executable, chordwise, spanwise
        self.states = count()

    def __enter__(self):
        self.directory.mkdir(parents=True, exist_ok=False)
        self.analysis = _avl_analysis(self.candidate, self.plane, 12., self.air, 0., 0., self.cg, self.executable)
        self.edges, self.tangents = _avl_geometry(self.analysis, self.chordwise, self.spanwise)
        deck = self.directory / "wing.avl"
        lattice = self.analysis.write_avl(deck)
        deck.write_text(lattice.replace(deck.as_posix() + ".af", deck.name + ".af"))
        with ExitStack() as rollback:
            self.stdout = rollback.enter_context((self.directory / "stdout.log").open("w"))
            self.commands = rollback.enter_context((self.directory / "commands.txt").open("w"))
            self.process = subprocess.Popen(
                [self.executable, deck.name], cwd=self.directory, stdin=subprocess.PIPE,
                stdout=self.stdout, stderr=subprocess.STDOUT, text=True,
            )
            rollback.callback(self._quit)
            self._send([*_SESSION_PREFIX, "mrf"])
            self.resources = rollback.pop_all()
        return self

    def __exit__(self, *exc):
        self.resources.close()

    def _send(self, commands):
        text = "\n".join(commands) + "\n"
        self.commands.write(text)
        self.commands.flush()
        self.process.stdin.write(text)
        self.process.stdin.flush()

    def _quit(self):
        try:
            self._send(["", "quit"])
            self.process.communicate(timeout=5.)
        except (OSError, subprocess.SubprocessError):
            self.process.kill()
            self.process.wait(timeout=5.)

    def run(self, speed, alpha, pitch, label):
        if self.candidate is None and pitch != 0.:
            raise ValueError("An AVL lattice without controls cannot accept a pitch command")
        state = f"{label}-{next(self.states):03d}"
        files = tuple(f"{state}.{ext}" for ext in ("ft", "fs", "fsb", "ready"))
        total_file, strips_file, body_file, ready = (self.directory / name for name in files)
        self.analysis.op_point = asb.OperatingPoint(velocity=speed, atmosphere=self.air.asb(), alpha=alpha)
        self.analysis.pitch = pitch
        commands = self.analysis._default_keystroke_file_contents()
        if commands[:len(_SESSION_PREFIX)] != _SESSION_PREFIX:
            raise ValueError("AVL setup sequence differs from the frozen production path")
        commands = commands[len(_SESSION_PREFIX):]
        if self.candidate is None:
            commands = [command for command in commands if not command.startswith(("d1 ", "d2 "))]
        start = time.perf_counter()
        self._send([*commands, "i", "x",
                    f"ft {files[0]}", f"fs {files[1]}", f"fsb {files[2]}", "s", files[3]])
        while not ready.is_file():
            if self.process.poll() is not None or time.perf_counter() - start > 360.:
                raise RuntimeError(f"AVL stopped or timed out writing {state}")
            time.sleep(.02)

        total_text = total_file.read_text()
        total = _ft_coefficients(total_text)
        _, separator, control_rows = total_text.partition("CONTROL\n")
        if not separator:
            raise ValueError(f"AVL state {state} has no controls report")
        controls = {cells[1]: float(cells[0]) for line in control_rows.split("DESIGN", 1)[0].splitlines()
                    if len(cells := line.split()) == 2}
        expected_controls = {} if self.candidate is None else {"pitch": pitch, "roll": 0.}
        if (abs(total["Alpha"] - alpha) > 5.1e-6 or abs(total["Beta"]) > 5.1e-6
                or controls.keys() != expected_controls.keys()
                or any(abs(controls[key] - value) > 1e-6 for key, value in expected_controls.items())):
            raise ValueError(f"AVL state {state} did not achieve the prescribed conditions")
        precise = _fs_rows(strips_file.read_text(), machine=True)
        legacy = np.round(precise, 4)
        body = _fs_rows(body_file.read_text(), machine=True, body=True)
        strips = _avl_strips(legacy, precise, body, self.edges, self.tangents, speed, alpha, self.air)
        q_s = .5 * self.air.rho * speed**2 * self.plane.s_ref
        summary = dict(
            solver="AVL", alpha_deg=alpha, pitch_deg=pitch, speed_m_s=speed,
            s_ref_m2=self.plane.s_ref, c_ref_m=self.plane.c_ref, b_ref_m=self.plane.b_ref, xyz_ref_m=self.cg,
            CL=total["CLtot"], Cm=total["Cmtot"], CD=total["CDtot"], Cl=total["Cltot"], Cn=total["Cntot"],
            CD_induced=total["CDind"], CD_viscous=total["CDvis"], CD_trefftz=total["CDff"],
            lift_N=q_s * total["CLtot"], drag_N=q_s * total["CDtot"],
            pitch_Nm=q_s * self.plane.c_ref * total["Cmtot"],
            strip_count=len(self.edges), chordwise_count=self.chordwise, nominal_spanwise_per_half=self.spanwise,
            elapsed_s=time.perf_counter() - start, raw_case=f"{self.directory.name}/{state}",
        )
        return _checked_run(summary, strips, tolerance=.001)
