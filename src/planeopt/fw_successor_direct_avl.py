"""Reusable AVL 3.52 session for captured direct native states."""

from copy import copy, deepcopy
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

from .fw_successor_native import NativeCutoff, NativeResult, _budget, _loads
from .mvp_fw_avl import _SESSION_PREFIX


class DirectAVLSession:
    """Run one stock process for one inviscid lattice, changing run case data in OPER."""

    def __init__(self, prepared, chords, work_dir=None, cutoff=None):
        self.template = copy(prepared.avl)
        self.template.airplane = deepcopy(self.template.airplane)
        self.template.lattice_writer = None
        for surface in self.template.airplane.wings:
            surface.analysis_specific_options[type(self.template)]["chordwise_resolution"] = chords
        self.executable = prepared.bindings["solver"]["executable"]
        self.digest = prepared.bindings["solver"]["executable_sha256"]
        self.work_dir = work_dir
        self.cutoff = cutoff
        self.directory = None
        self.process = None
        self.log = None
        self._log_offset = 0
        self.reference = tuple(self.template.xyz_ref)
        self.operating_points = 0
        self.process_starts = 0
        self.native_s = 0.
        self._files = {}

    def close(self):
        child, self.process = self.process, None
        if child is not None:
            try:
                child.communicate(b"quit\n", timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                child.kill()
                child.wait(timeout=5)
        if self.log is not None:
            self.log.close()
            self.log = None
        if self.directory is not None:
            self.directory.cleanup()
            self.directory = None

    def _start(self):
        _budget(self.cutoff)
        if sha256(Path(self.executable).read_bytes()).hexdigest() != self.digest:
            raise ValueError("AVL executable changed after binding")
        self.directory = TemporaryDirectory(prefix="fw-direct-avl-", dir=self.work_dir)
        self.path = Path(self.directory.name)
        mesh = self.path / "airplane.avl"
        content = self.template.write_avl(mesh)
        mesh.write_text(content.replace(str(self.path) + "/", "").replace(str(self.path) + chr(92), ""),
                        encoding="utf-8")
        self._files = {p.name: p.read_bytes() for p in self.path.iterdir() if p.is_file()}
        self.log = (self.path / "session.stdout").open("wb")
        self.process = subprocess.Popen([self.executable, mesh.name], cwd=self.path, stdin=subprocess.PIPE,
                                        stdout=self.log, stderr=subprocess.STDOUT)
        self.process_starts += 1
        self._log_offset = 0
        self.reference = tuple(self.template.xyz_ref)

    def run(self, prepared, expected, *, lift_constraint=None, pitch_constraint=None, artifact_sink=None):
        timeout = _budget(self.cutoff)
        start = perf_counter()
        fresh = self.process is None
        counts = dict(native_invocations=1, operating_points=1, retries=0, lifting_line_attempts=0,
                      process_starts=int(fresh), requested_cases=1, scheduled_tasks=1)
        try:
            if fresh:
                self._start()
            analysis = prepared.avl
            deck = [*_SESSION_PREFIX] if fresh else ["oper"]
            settings = analysis._default_keystroke_file_contents()
            if settings[:len(_SESSION_PREFIX)] != _SESSION_PREFIX:
                raise ValueError("Unexpected AVL run case command deck")
            if self.reference != tuple(analysis.xyz_ref):
                deck.append("re")
                # AVL 3.52's inline Y entry assigns ZREF. Use the separate
                # value prompt for all three axes, which assigns YREF correctly.
                for axis, value in zip("xyz", analysis.xyz_ref, strict=True):
                    deck.extend([axis, f"{value:.12g}"])
                deck.append("")
                self.reference = tuple(analysis.xyz_ref)
            deck.extend(settings[len(_SESSION_PREFIX):])
            if lift_constraint is not None:
                deck.append(f"a c {lift_constraint:.12g}")
            if pitch_constraint is not None:
                deck.append(f"d1 pm {pitch_constraint:.12g}")
            # Keep the lattice factorization and initialize operating states
            # independently. Prescribed controls retained by AVL can otherwise
            # alter printed loads even when the same state is requested again.
            deck.append("i")
            files = ("totals.txt", "body.txt", "stability.txt", "strips.txt", "cpoml.dat", "done.run")
            for name in files:
                (self.path / name).unlink(missing_ok=True)
            deck.extend(["x", "ft totals.txt", "fsb body.txt", "st stability.txt", "mrf", "fs strips.txt",
                         "cpom", "s", "done.run", "", ""])
            raw_deck = "\n".join(deck).encode("ascii")
            self.operating_points += 1
            self.process.stdin.write(raw_deck)
            self.process.stdin.flush()
            deadline = start + timeout
            while not (self.path / "done.run").is_file():
                if self.process.poll() is not None:
                    raise RuntimeError(f"AVL exited before completing the case ({self.process.returncode})")
                if perf_counter() >= deadline:
                    _budget(self.cutoff)
                    raise TimeoutError("AVL direct case exceeded native timeout")
                sleep(.005)
            _budget(self.cutoff)
            artifacts = dict(self._files, **{name: (self.path / name).read_bytes() for name in files[:-1]})
            with (self.path / "session.stdout").open("rb") as log:
                log.seek(self._log_offset)
                raw_log = log.read()
                self._log_offset = log.tell()
            log = raw_log.decode("ascii", errors="replace")
            if fresh:
                banner = re.search(r"Athena Vortex Lattice\s+Program\s+Version\s+(\d+\.\d+)", log)
                if banner is None or banner[1] != "3.52":
                    raise ValueError("Direct mission reference requires stock AVL 3.52")
            artifacts.update({"commands.txt": raw_deck, "stdout.txt": raw_log})
            native_s = perf_counter() - start
        except BaseException:
            self.close()
            raise
        finally:
            self.native_s += perf_counter() - start

        condition = prepared.geometry["condition"]
        q = .5 * condition["density_kg_m3"] * condition["speed_ms"] ** 2
        weight = prepared.geometry["mass"]["mass_kg"] * 9.80665
        target_cl = weight / (q * prepared.geometry["reference_dimensions"]["area_m2"])
        try:
            if artifact_sink is not None:
                artifact_sink(self.operating_points, artifacts)
            loads = _loads(prepared, artifacts, q, weight, target_cl, fixed_state=expected)
        except BaseException:
            self.close()
            raise
        loads["solver"] = dict(loads["solver"], avl_version="3.52",
                               cdcl_warning_count=log.count("* CDCL: input CL data out of order"))
        iterations = re.findall(r"^\s*(\d+)\s+(?:[+-]?\d\.\d+E[+-]\d+\s+){6}[+-]?\d\.\d+E[+-]\d+\s*$", log, re.M)
        return NativeResult(loads, artifacts, dict(counts, native_s=native_s, trim_iterations=len(iterations)))
