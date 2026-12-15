"""Within-request available-power memoization for isolated numerical workers."""

from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import pickle
from tempfile import NamedTemporaryFile
from time import perf_counter, sleep

from .fw_successor_native import NativeCutoff, TIMEOUT_S, _budget


POLICY = "request-single-flight-v1"


class AvailablePowerCache:
    def __init__(self, directory, cutoff, trace):
        self.directory = Path(directory)
        self.cutoff = cutoff
        self.trace = trace

    def _identity(self, key):
        values = [None if value is None else (float(value) + 0.).hex() for value in key]
        return sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()

    @contextmanager
    def _lock(self, path):
        deadline = perf_counter() + _budget(self.cutoff)
        with path.open("ab") as stream:
            while True:
                _budget(self.cutoff)
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    if perf_counter() >= deadline:
                        raise NativeCutoff(f"Available power cache wait exceeded {TIMEOUT_S:g} seconds")
                    sleep(.005)
                else:
                    yield
                    return

    def lookup(self, key, solve):
        identity = self._identity(key)
        path = self.directory / f"{identity}.value"
        started = perf_counter()
        with self._lock(self.directory / f"{identity}.lock"):
            waited = perf_counter() - started
            if path.exists():
                raw = path.read_bytes()
                outcome = pickle.loads(raw)
                self.trace("power_cache_hit", key=identity, wait_s=waited, outcome=outcome[0],
                           outcome_sha256=sha256(raw).hexdigest())
            else:
                self.trace("power_call", mode="available", key=identity, wait_s=waited)
                try:
                    outcome = ("value", solve())
                except ValueError as error:
                    outcome = ("numerical_gap", str(error))
                _budget(self.cutoff)
                raw = pickle.dumps(outcome, protocol=pickle.HIGHEST_PROTOCOL)
                with NamedTemporaryFile(dir=self.directory, delete=False) as stream:
                    temporary = Path(stream.name)
                    try:
                        stream.write(raw)
                        stream.close()
                        temporary.replace(path)
                    finally:
                        temporary.unlink(missing_ok=True)
                self.trace("power_cache_result", key=identity, outcome=outcome[0],
                           outcome_sha256=sha256(raw).hexdigest())
            _budget(self.cutoff)
            if outcome[0] == "numerical_gap":
                raise ValueError(outcome[1])
            return outcome[1]
