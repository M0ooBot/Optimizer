"""AVL 3.52 process and raw evidence capture for direct native states."""

from contextvars import ContextVar
from copy import copy, deepcopy
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

from .fw_successor_native import NativeCutoff, NativeResult, _budget, _loads
from .mvp_fw_avl import _SESSION_PREFIX


ATTEMPT_TRACE = ContextVar("fw_m5_avl_attempt_trace", default=None)


class DirectAVLSession:
    """Capture a stock state. CPOML invalidates the cached LU pivot indices."""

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
        self._trace = None
        self.attempt_sink = None

    def close(self):
        child, self.process = self.process, None
        if child is not None:
            try:
                child.communicate(b"quit\n", timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                child.kill()
                child.wait(timeout=5)
            if self._trace is not None:
                ATTEMPT_TRACE.get()(dict(self._trace, event='avl_reaped', returncode=child.returncode))
                self._trace = None
        if self.log is not None:
            self.log.close()
            self.log = None
        if self.directory is not None:
            self.directory.cleanup()
            self.directory = None

    def _prepare(self, reference):
        _budget(self.cutoff)
        if sha256(Path(self.executable).read_bytes()).hexdigest() != self.digest:
            raise ValueError("AVL executable changed after binding")
        self.directory = TemporaryDirectory(prefix="fw-direct-avl-", dir=self.work_dir)
        self.path = Path(self.directory.name)
        mesh = self.path / "airplane.avl"
        analysis = copy(self.template)
        analysis.xyz_ref = list(reference)
        content = analysis.write_avl(mesh)
        mesh.write_text(content.replace(str(self.path) + "/", "").replace(str(self.path) + chr(92), ""),
                        encoding="utf-8")
        self._files = {p.name: p.read_bytes() for p in self.path.iterdir() if p.is_file()}
        self.log = (self.path / "session.stdout").open("wb")
        self._log_offset = 0
        self.reference = tuple(reference)

    def run(self, prepared, expected, *, lift_constraint=None, pitch_constraint=None, artifact_sink=None):
        timeout = _budget(self.cutoff)
        start = perf_counter()
        fresh = self.process is None
        if not fresh and ATTEMPT_TRACE.get() is not None:
            raise RuntimeError('M5 requires a fresh stock AVL process for every operating point')
        counts = dict(native_invocations=1, operating_points=1, retries=0, lifting_line_attempts=0,
                      process_starts=int(fresh), requested_cases=1, scheduled_tasks=1)
        try:
            analysis = prepared.avl
            if fresh:
                self._prepare(analysis.xyz_ref)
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
            # Make initial operating variables explicit even in fresh processes.
            deck.append("i")
            files = ("totals.txt", "body.txt", "stability.txt", "strips.txt", "cpoml.dat", "done.run")
            for name in files:
                (self.path / name).unlink(missing_ok=True)
            deck.extend(["x", "ft totals.txt", "fsb body.txt", "st stability.txt", "mrf", "fs strips.txt",
                         "cpom", "s", "done.run", "", ""])
            raw_deck = "\n".join(deck).encode("ascii")
            if self.attempt_sink is not None:
                # A failed or interrupted AVL process may never produce a full artifact set.
                self.attempt_sink(self.operating_points + 1, {"commands.txt": raw_deck,
                                                             "airplane.avl": self._files["airplane.avl"]})
            _budget(self.cutoff)
            if fresh:
                self.process = subprocess.Popen([self.executable, "airplane.avl"], cwd=self.path,
                                                stdin=subprocess.PIPE, stdout=self.log, stderr=subprocess.STDOUT)
                self.process_starts += 1
            self.operating_points += 1
            if (trace := ATTEMPT_TRACE.get()) is not None:
                pid = self.process.pid
                stat = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()
                self._trace = dict(event='avl_start', pid=pid, start_ticks=int(stat[19]),
                                   worker_pid=os.getpid(), operating_point=self.operating_points,
                                   command_sha256=sha256(raw_deck).hexdigest(),
                                   lattice_sha256=sha256(self._files['airplane.avl']).hexdigest())
                trace(self._trace)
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
            if self._trace is not None:
                self._trace["point_returned"] = True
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
