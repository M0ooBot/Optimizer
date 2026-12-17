"""Probe Windows no-replacement rename using only disposable one-byte D: fixtures."""

from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter_ns
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_storage as baseline


POWERSHELL = Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
WSLPATH = Path("/usr/bin/wslpath")
SCRIPT = Path(__file__).with_name("variants_winmove.ps1").resolve(strict=True)
POINTER = Path.home() / "fw-m9-storage-recovery-01" / "scratch"


def windows_path(path):
    return subprocess.check_output([str(WSLPATH), "-w", str(path)], text=True, timeout=5).strip()


def invoke(root, scenario):
    command = [str(POWERSHELL), "-NoLogo", "-NoProfile", "-NonInteractive", "-File", windows_path(SCRIPT),
               "-Root", windows_path(root), "-Scenario", scenario]
    start = perf_counter_ns()
    completed = subprocess.run(command, capture_output=True, timeout=20)
    return completed, perf_counter_ns() - start


def probe():
    baseline.require(sys.platform == "linux" and "microsoft" in os.uname().release.lower(),
                     "Use WSL for the Windows capability probe")
    baseline.require(POWERSHELL.is_file() and POWERSHELL.resolve(strict=True) == POWERSHELL
                     and WSLPATH.is_file(), "Expected fixed PowerShell and wslpath executables")
    baseline.require(POINTER.is_file() and not POINTER.is_symlink() and POINTER.stat().st_size < 4096,
                     "The local C-STORAGE-01 scratch pointer is unavailable")
    scratch = baseline.real_dir(Path(POINTER.read_text().strip()))
    baseline.require(baseline.WINDOWS_D in scratch.parents and baseline.filesystem(scratch) == "9p",
                     "Expected approved D: 9p scratch")
    baseline.require_scratch(scratch)
    with POWERSHELL.open("rb") as reader:
        executable_hash = file_digest(reader, "sha256").hexdigest()
    with SCRIPT.open("rb") as reader:
        script_hash = file_digest(reader, "sha256").hexdigest()
    root = scratch / f".fw-m9-winmove-{uuid4().hex}"
    root.mkdir()
    try:
        checks, call_ns = invoke(root, "checks")
        if checks.returncode != 0:
            # Retain the owned fixtures after an unexpected Windows outcome.
            return {"status": "probe_failed", "returncode": checks.returncode, "scratch_retained": True}
        result = json.loads(checks.stdout)
        lost, lost_wall_ns = invoke(root, "lost-receipt")
        lost_target = root / "lost-target"
        lost_payload = lost_target / "payload"
        lost_exact = (not (root / "lost-source").exists() and lost_target.is_dir() and not lost_target.is_symlink()
                      and list(lost_target.iterdir()) == [lost_payload] and lost_payload.is_file()
                      and not lost_payload.is_symlink() and lost_payload.read_bytes() == b"x")
        result["lost_receipt"] = {"expected_exit": lost.returncode == 74, "result_body_absent": not lost.stdout,
                                  "visible_through_wsl": lost_exact, "subprocess_wall_ns": lost_wall_ns}
        result["checks_subprocess_wall_ns"] = call_ns
        result["powershell_sha256"] = executable_hash
        result["script_sha256"] = script_hash
        ok = (result["occupied_error"] in {80, 183} and result["occupied_preserved"]
              and result["fresh_error"] == 0 and result["fresh_exact"] and len(result["races"]) == 8
              and all(row["invariant"] for row in result["races"])
              and lost.returncode == 74 and not lost.stdout and lost_exact)
        result["status"] = "capability_observed" if ok else "capability_unverified"
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        return {"status": "probe_failed", "fault": type(error).__name__, "scratch_retained": True}
    if not ok:
        result["scratch_retained"] = True
        return result
    # Only this invocation's exclusive, disposable one-byte fixture directory is eligible for cleanup.
    baseline.require(root.parent == scratch and root.resolve(strict=True) == root, "Unexpected disposable path")
    shutil.rmtree(root)
    result["scratch_retained"] = False
    return result


if __name__ == "__main__":
    try:
        result = probe()
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        result = {"status": "probe_failed", "fault": type(error).__name__}
    print(json.dumps(result, sort_keys=True))
    sys.exit(0 if result["status"] == "capability_observed" else 1)
