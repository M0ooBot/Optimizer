"""Fixed Windows finalizer for the guarded M9 research arms."""

import errno
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter_ns
from uuid import uuid4

import replay_storage as baseline
from variants_winmove_probe import POWERSHELL, windows_path


SCRIPT = Path(__file__).with_name("variants_winmove_commit.ps1").resolve()
SCRIPT_SHA = "5ef67fc3bb422dd3af9e0747405e69e783aa2e17fde4c861cfe249f25b5ccb84"
POWERSHELL_SHA = "95ce2acbc6cd9d7f4a22759d39a8d40fc2a53ceeecf068ef856849f0d2076961"


class MoveAmbiguous(OSError):
    """The native call may have crossed visibility without a verified receipt."""


def check_helper():
    baseline.require(POWERSHELL.is_file() and POWERSHELL.resolve(strict=True) == POWERSHELL,
                     "The reviewed Windows executable is unavailable")
    with POWERSHELL.open("rb") as reader:
        baseline.require(file_digest(reader, "sha256").hexdigest() == POWERSHELL_SHA,
                         "The Windows executable differs from the reviewed bytes")
    baseline.require(sha256(SCRIPT.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == SCRIPT_SHA,
                     "The Windows finalizer script differs from the reviewed bytes")


def move(root, stage, target):
    nonce = uuid4().hex
    baseline.require(root.resolve(strict=True) == root and stage.resolve(strict=True) == stage
                     and target.parent.resolve(strict=True) == target.parent
                     and root in target.parents and stage.parent.parent == target.parent,
                     "Windows finalizer escaped the owned trial")
    baseline.require_scratch(root)
    journal = target.parent / f".fw-winmove-{nonce}.jsonl"
    command = [str(POWERSHELL), "-NoLogo", "-NoProfile", "-NonInteractive", "-File", windows_path(SCRIPT),
               "-Root", windows_path(root), "-Source", windows_path(stage),
               "-Target", windows_path(target), "-Nonce", nonce]
    intent_path = target.parent / f".fw-winmove-intent-{nonce}.json"
    with intent_path.open("x", encoding="utf-8") as intent:
        json.dump({"nonce": nonce, "command": command, "source": str(stage), "target": str(target)}, intent)
        intent.flush()
        os.fsync(intent.fileno())
    descriptor = os.open(target.parent, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    start = perf_counter_ns()
    try:
        completed = subprocess.run(command, capture_output=True, timeout=30)
        outer_ns = perf_counter_ns() - start
        if completed.returncode != 0:
            raise MoveAmbiguous("Windows finalizer did not return a trusted disposition")
        started, returned = (json.loads(line) for line in journal.read_bytes().splitlines())
        identity = {key: returned[key] for key in ("pid", "started_ticks", "nonce")}
        baseline.require(started == identity | {"phase": "started"} and identity["nonce"] == nonce
                         and all(type(identity[key]) is int and identity[key] > 0 for key in ("pid", "started_ticks"))
                         and returned["phase"] == "returned" and returned == json.loads(completed.stdout)
                         and type(returned["error"]) is int and type(returned["call_ticks"]) is int
                         and type(returned["frequency"]) is int and returned["frequency"] > 0,
                         "Windows lifecycle receipt differs")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        raise MoveAmbiguous("Windows finalizer needs operator reconciliation") from error
    error = returned["error"]
    if error in {80, 183}:
        raise FileExistsError(errno.EEXIST, "Windows finalizer preserved an occupied destination")
    if error != 0:
        raise OSError(errno.EIO, "Windows finalizer reported a failed move")
    return {"subprocess_wall_ns": outer_ns, "native_call_ns": returned["call_ticks"] * 10**9 // returned["frequency"],
            "receipt": "windows_process_exited_with_verified_lifecycle"}
