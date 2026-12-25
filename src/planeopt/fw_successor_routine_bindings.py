"""Operator-owned bindings for the flying-wing routine."""

from dataclasses import dataclass
from hashlib import sha256
from importlib.metadata import version
import os
from pathlib import Path
import re
import sys

import psutil

from .mvp_controls import avl_claf
from .mvp_runtime import EvaluationRuntime

ENGINE = "fw-successor-routine-v1"
CONFIGURATION = "stock-direct-v1"
STOCK_AVL_SHA256 = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
STOCK_AVL_METHOD = "avl-stock-3.52-v1"
STATIC_SCHEDULER = "static-v1"
PROMOTED_CG_SCHEDULER = "promoted-cg-v1"
ROUTINE_SCHEDULERS = (STATIC_SCHEDULER, PROMOTED_CG_SCHEDULER)
KNOWN_NONSTOCK_AVL = {
    "avl-velsum64-v1": "8ed4e54477d2a28cbcbb85b7a07ba660e1f950bdbcff127550a7df54bd7accab",
}
# The M5 follow-up retains a different historical private executable.
_HISTORICAL_NONSTOCK_AVL = frozenset({"d447a86d1cfeda671a76523477fd2034b241d58393d36061deacf54ff455ebba"})
FLOW5_LIBRARIES = {
    "libflow5-io-lib.so.1": "662e3509f0fd28200a15bf4c09b2316e2b045d63270c9cca72d4d8c23bca3b58",
    "libflow5-lib.so.1": "3d65efa4be4b4830cb6bd8df85d22e4d69a73ef2b7bf1e8d6bba64b5e0e8c5e0",
    "libXFoil.so.1": "42904e5b307dfffc5c5f7f3204bf3f5825a91f9995d47ce144eabb08fb5660dc",
}
POLICY = {
    "configuration": CONFIGURATION, "scheduler": "opening-breadth-v1",
    "attempt_policy": "fresh-stock-avl-per-point", "avl_chordwise_panels": 12,
    "lifting_line": False, "reductions": [], "math_threads_per_worker": 1,
    "default_workers": 5, "ceiling_mib": 12288,
}
_DIGEST = re.compile(r"[0-9a-f]{64}")


def routine_policy():
    """The fixed policy with the CLAF setting that every AVL deck of this process carries."""
    return {**POLICY, "avl_claf": avl_claf()}


class RoutineUnavailable(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def require_configuration(configuration, operator=None):
    if configuration == CONFIGURATION:
        return None
    if configuration is None:
        raise ValueError(f"The routine requires explicit configuration {CONFIGURATION!r}")
    from .fw_successor_optional import optional_policy

    try:
        policy = optional_policy(configuration)
    except ValueError:
        raise ValueError(f"Unknown routine configuration {configuration!r}") from None
    if operator is None or configuration not in operator.experiments:
        raise ValueError(f"Routine configuration {configuration!r} is reserved and is not enabled")
    return policy


def require_scheduler(scheduler, *, configuration=CONFIGURATION):
    if not isinstance(scheduler, str) or scheduler not in ROUTINE_SCHEDULERS:
        raise ValueError(f"Unknown routine scheduler {scheduler!r}")
    if scheduler == PROMOTED_CG_SCHEDULER and configuration != CONFIGURATION:
        raise ValueError(f"The promoted CG scheduler requires {CONFIGURATION}")
    return scheduler


@dataclass(frozen=True)
class RoutineServerSettings:
    """Reviewed paths established by the server operator."""

    avl_path: Path | None = None
    avl_sha256: str = STOCK_AVL_SHA256
    flow5_path: Path | None = None
    flow5_libraries: tuple[Path, ...] = ()
    experiments: tuple[str, ...] = ()
    scheduler: str = STATIC_SCHEDULER

    def __post_init__(self):
        require_scheduler(self.scheduler)
        if type(self.experiments) is not tuple:
            raise ValueError("Routine experiments must be an immutable tuple of approved configuration IDs")
        if self.experiments:
            if self.scheduler != STATIC_SCHEDULER:
                raise ValueError("The promoted CG scheduler cannot be combined with routine experiments")
            from .fw_successor_optional import optional_policy

            for name in self.experiments:
                optional_policy(name)
        if not isinstance(self.avl_sha256, str) or not _DIGEST.fullmatch(self.avl_sha256):
            raise ValueError("A routine AVL build pin must be a lowercase SHA-256")
        if self.avl_sha256 in KNOWN_NONSTOCK_AVL.values() or self.avl_sha256 in _HISTORICAL_NONSTOCK_AVL:
            raise ValueError("A known nonstock AVL executable cannot be used by a stock routine")
        if self.avl_path is None and self.avl_sha256 != STOCK_AVL_SHA256:
            raise ValueError("An alternate reviewed stock AVL digest requires its operator path")
        if (self.flow5_path is None) != (not self.flow5_libraries):
            raise ValueError("Routine flow5 needs its worker and its qualified libraries together")
        if self.flow5_libraries and (
            len(self.flow5_libraries) != len(FLOW5_LIBRARIES)
            or {Path(path).name for path in self.flow5_libraries} != set(FLOW5_LIBRARIES)
        ):
            raise ValueError("Routine flow5 needs one path for each qualified library")


def _file_binding(path, expected, label, *, executable=False):
    if path is None:
        raise RoutineUnavailable("native_binary_unavailable", f"Configure the qualified {label} executable")
    source = Path(path).expanduser()
    try:
        real = source.resolve(strict=True)
        if not real.is_file() or (executable and not os.access(real, os.X_OK)):
            raise OSError("not a readable executable file" if executable else "not a readable file")
        digest = sha256(real.read_bytes()).hexdigest()
    except OSError as error:
        raise RoutineUnavailable("native_binary_unavailable", f"The qualified {label} is not readable") from error
    if digest != expected:
        raise RoutineUnavailable("native_binary_unqualified", f"The {label} bytes do not match their qualification pin")
    return {"path": str(real), "source": str(source.absolute()), "sha256": digest}


def native_bindings(settings, *, preview=False):
    """Hash reviewed artifacts without starting a native executable."""
    if sys.platform != "linux":
        if not preview:
            raise RoutineUnavailable("unsupported_native_host", "The routine requires Linux or WSL process supervision")
        return {"host": "unsupported_native_host", "avl": None, "flow5": None}
    from .fw_successor_flow import WORKER_SHA256
    from .mvp_fw_avl import default_avl_command

    avl, flow5 = None, None
    gaps = []
    try:
        avl = _file_binding(settings.avl_path or default_avl_command(), settings.avl_sha256,
                            "stock AVL 3.52", executable=True)
    except RoutineUnavailable as error:
        if not preview:
            raise
        gaps.append(dict(method="AVL", reason_code=error.code, reason=str(error)))
    if settings.flow5_path:
        try:
            worker = _file_binding(settings.flow5_path, WORKER_SHA256, "flow5 worker", executable=True)
            libraries = {Path(path).name: _file_binding(path, FLOW5_LIBRARIES[Path(path).name], Path(path).name)
                         for path in settings.flow5_libraries}
            flow5 = {"worker": worker, "libraries": libraries}
        except RoutineUnavailable as error:
            if not preview:
                raise
            gaps.append(dict(method="flow5", reason_code=error.code, reason=str(error)))
    return {"host": "linux", "avl": avl, "flow5": flow5, "gaps": gaps}


def check_binaries(bindings):
    avl, flow = bindings["avl"], bindings["flow5"]
    entries = [(avl, "stock AVL 3.52", True)] if avl else []
    if flow:
        entries.extend([(flow["worker"], "flow5 worker", True),
                        *((item, key, False) for key, item in flow["libraries"].items())])
    for record, label, executable in entries:
        current = _file_binding(record["source"], record["sha256"], label, executable=executable)
        if current != record:
            raise RoutineUnavailable("stale_solver_binding", f"The bound {label} was replaced")


def model_bindings():
    from .fw_successor_derivatives import derivative_policy
    from .fw_successor_m2 import reference_identities
    from .fw_successor_runtime import vsm_availability

    profile = reference_identities({"low_speed": None}, vsm_enabled=False)["profile"]
    vsm, reason = vsm_availability()
    return {
        "profile": profile,
        "profile_derivatives": derivative_policy(),
        "vsm": {"status": "available", "solver": vsm} if vsm else {"status": "unavailable", "reason": reason},
        "versions": {name: version(name) for name in ("aerosandbox", "numpy", "scipy", "neuralfoil")},
    }


def resource_limits(compute, server_compute):
    try:
        cpus = len(psutil.Process().cpu_affinity())
    except (AttributeError, NotImplementedError, psutil.Error):
        cpus = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    slots = min(cpus, server_compute.cpu_limit or cpus, compute.cpu_limit or cpus)
    memory = min(POLICY["ceiling_mib"], EvaluationRuntime.available_worker_memory() // (1024 * 1024))
    coordinator = 384
    if memory <= coordinator:
        raise RoutineUnavailable("resource_memory_exhausted", "Available memory is below the routine coordinator reserve")
    return {
        "workers": min(POLICY["default_workers"], slots),
        "cpu_slots": slots, "memory_mib": memory,
        "worker_memory_mib": memory - coordinator, "coordinator_memory_mib": coordinator,
        "math_threads_per_worker": 1,
    }
