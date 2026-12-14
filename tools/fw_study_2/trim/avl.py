"""Raw stock AVL replay with a separately rebasable CG and identity guards."""

from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
import subprocess
import time

import numpy as np

from planeopt.mvp_fw_avl import _SESSION_PREFIX
from tools.aero29.baseline.solvers import _avl_analysis, _avl_geometry, _avl_strips, _checked_run, _fs_rows


FIELDS = ("CXtot", "CYtot", "CZtot", "Cltot", "Cmtot", "Cntot", "CLtot", "CDtot", "CDff")


class NoEvidence(ValueError):
    pass


class LimitReached(NoEvidence):
    pass


@dataclass
class Ledger:
    avl: int = 0
    profile: int = 0
    attempts: int = 0

    def charge(self, key):
        limit = {"avl": 180, "profile": 220, "attempts": 480}[key]
        if getattr(self, key) >= limit:
            raise LimitReached(f"{key} request allowance exhausted ({limit})")
        setattr(self, key, getattr(self, key) + 1)


def totals(raw):
    values = {}
    for line in raw.splitlines():
        data, sep, description = line.partition("|")
        if sep:
            names = description.strip().removeprefix("Trefftz Plane: ").split(", ")
            for name, value in zip(names, data.split()):
                if name in (*FIELDS, "Alpha", "Beta", "Mach", "Xref", "Yref", "Zref", "CDvis"):
                    values[name] = float(value)
    if not np.isfinite([values[key] for key in (*FIELDS, "Xref", "Yref", "Zref")]).all():
        raise NoEvidence("AVL totals are incomplete")
    block = raw.split("CONTROL\n", 1)[1].split("DESIGN", 1)[0]
    values.update({words[1]: float(words[0]) for line in block.splitlines() if len(words := line.split()) == 2})
    return values


def derivatives(raw):
    """Read AVL's stability-axis inc/side columns and held-control derivatives."""
    lines = raw.splitlines()
    index = next(i for i, line in enumerate(lines) if "CLa, CLb" in line)
    fields = {}
    for line in lines[index:]:
        data, sep, info = line.partition("|")
        if sep:
            for key, value in zip(info.strip().split(": ")[-1].split(", "), data.split()):
                if key in ("CLa", "Cma", "CLb", "CYb", "Clb", "Cnb"):
                    fields[key] = float(value)
                elif key in ("CLd*", "Cmd*", "Cld*", "Cnd*"):
                    fields[key.replace("*", "01")] = float(data.split()[0])
                    fields[key.replace("*", "02")] = float(data.split()[1])
                elif "Neutral point  Xnp" in key:
                    fields["Xnp"] = float(value)
    if not {"CLa", "Cma"} <= fields.keys():
        raise NoEvidence("AVL stability derivatives missing")
    return fields


class RawAVL:
    def __init__(self, study, root, ref, ledger):
        self.study, self.root, self.ref, self.ledger = study, Path(root), tuple(ref), ledger
        self.records = []
        self.process = None

    def __enter__(self):
        self.root.mkdir(parents=True)
        self.plane = self.study.avl.airplane
        air = self.study.atmospheres()["warm"]
        analysis = _avl_analysis(self.study.setup.candidate, self.plane, 12, air, 0, 0, self.ref,
                                 self.study.avl.executable)
        self.edges, self.tangents = _avl_geometry(analysis, 12, 40)
        deck = self.root / "wing.avl"
        deck.write_text(analysis.write_avl(deck).replace(deck.as_posix() + ".af", deck.name + ".af"))
        with ExitStack() as cleanup:
            log = cleanup.enter_context((self.root / "stdout.log").open("w"))
            self.commands = cleanup.enter_context((self.root / "commands.txt").open("w"))
            self.process = subprocess.Popen([self.study.avl.executable, deck.name], cwd=self.root,
                                            stdin=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            stdout=log, text=True)
            cleanup.callback(self.close_process)
            self.send([*_SESSION_PREFIX, "mrf"])
            self.cleanup = cleanup.pop_all()
        return self

    def __exit__(self, *exc):
        self.cleanup.close()

    def send(self, commands):
        command = "\n".join(commands) + "\n"
        self.commands.write(command)
        self.commands.flush()
        self.process.stdin.write(command)
        self.process.stdin.flush()

    def close_process(self):
        if self.process.poll() is not None:
            return
        try:
            self.send(["", "quit"])
            self.process.communicate(timeout=4)
        except (OSError, subprocess.SubprocessError):
            self.process.kill()
            self.process.wait(timeout=5)

    def run(self, label, air, speed, alpha, pitch, roll=0., *, cg=None, strips=False, stability=False, trim_cl=None):
        self.ledger.charge("avl")
        idx = len(self.records)
        cg = self.ref if cg is None else tuple(cg)
        label = f"{idx:03d}-{label}"
        rec = dict(id=label, speed=speed, alpha=alpha, pitch=pitch, roll=roll, cg=cg,
                   density=air.rho, viscosity=air.mu, strip_requested=strips, derivative_requested=stability,
                   cl_target=trim_cl)
        self.records.append(rec)
        stamp = time.perf_counter()
        try:
            base = ["m", "mn 0", f"v {speed:.15g}", f"d {air.rho:.15g}", "g 9.81",
                    *[f"{name} {value:.15g}" for name, value in zip("xyz", cg)], "",
                    f"a a {alpha:.12g}", "b b 0", "r r 0", "p p 0", "y y 0",
                    f"d1 d1 {pitch:.12g}", f"d2 d2 {roll:.12g}", "i"]
            if trim_cl is not None:
                base += [f"a c {trim_cl:.12g}", "d1 pm 0"]
            base += ["x", f"ft {label}.ft"]
            if stability:
                base += [f"st {label}.st"]
            if strips:
                base += [f"fs {label}.fs", f"fsb {label}.fsb"]
            self.send([*base, "s", f"{label}.ready"])
            while not (self.root / f"{label}.ready").is_file():
                if self.process.poll() is not None or time.perf_counter() - stamp > 35:
                    self.process.kill()
                    self.process.wait(timeout=5)
                    raise NoEvidence("AVL process exited or exceeded the 35 s per-action limit")
                time.sleep(.008)
            full = totals((self.root / f"{label}.ft").read_text())
            if not np.allclose([full[k] for k in ("Xref", "Yref", "Zref")], cg, atol=2e-10, rtol=0):
                raise NoEvidence("AVL raw output changed XYZ reference")
            if (abs(full["Beta"]) > 1e-9 or abs(full["Mach"]) > 1e-9 or abs(full["roll"] - roll) > 1e-7
                    or trim_cl is None and (abs(full["Alpha"] - alpha) > 1e-7 or abs(full["pitch"] - pitch) > 1e-7)
                    or trim_cl is not None and
                    (abs(full["CLtot"] - trim_cl) > 2e-5 or abs(full["Cmtot"]) > 1e-5)):
                raise NoEvidence("AVL raw output failed the prescribed-state/trim-constraint check")
            rec.update(total=full)
            if stability:
                rec["derivatives"] = derivatives((self.root / f"{label}.st").read_text())
            if strips:
                fs = _fs_rows((self.root / f"{label}.fs").read_text(), machine=True)
                body = _fs_rows((self.root / f"{label}.fsb").read_text(), machine=True, body=True)
                a = full["Alpha"]
                converted = _avl_strips(np.round(fs, 4), fs, body, self.edges, self.tangents, speed, a, air)
                q_s = .5 * air.rho * speed**2 * self.plane.s_ref
                rec["strip_run"] = _checked_run(dict(speed_m_s=speed, pitch_deg=full["pitch"], alpha_deg=a,
                                                     lift_N=q_s * full["CLtot"]), converted, .001)
            rec["status"] = "ok"
            return rec
        except (BrokenPipeError, OSError, KeyError, StopIteration, ValueError) as error:
            rec.update(status="unresolved", reason=str(error))
            if isinstance(error, NoEvidence):
                raise
            raise NoEvidence(f"{label}: {error}") from error
        finally:
            rec["elapsed_s"] = time.perf_counter() - stamp


def aero_geometry(coeff, q_s, chord, span):
    """Convert AVL body axes (forward, right, down) to geometry axes (aft, right, up)."""
    force = q_s * np.array([-coeff["CXtot"], coeff["CYtot"], -coeff["CZtot"]])
    moment = q_s * np.array([-span * coeff["Cltot"], chord * coeff["Cmtot"], -span * coeff["Cntot"]])
    return force, moment


def transfer(force, moment, reference, cg):
    return moment + np.cross(np.asarray(reference) - cg, force)


