"""Prepare and register one public stock MCP preview. This module never screens a mission."""

import argparse
import base64
import asyncio
from copy import deepcopy
from datetime import timedelta
from hashlib import file_digest, sha256
from importlib.util import find_spec
import json
from math import isfinite
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from time import monotonic_ns
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[5]
SOURCE = "8a795b22a04e0728ea89ebef56c839b43b492f2c"
WHEEL = "6cee0a6d229fa53dd622e8ee1a36fa5712d4512880e1517378c4f7f307859522"
MODEL = "45db869c8666cc55272638b849597e649f94cb7026b3851e24674ae1b7e7cdb4"
MODEL_BINDINGS = "12851acb60715828259a9e9b99255f26e982ba5e421d56bb307887c1f54b5edd"
UV_STARTUP_FILES = {
    "_virtualenv.pth": (18, "69ac3d8f27e679c81b94ab30b3b56e9cd138219b1ba94a1fa3606d5a76a1433d"),
    "_virtualenv.py": (5246, "cfb3db86aaa53bb62b5ff764970bec2d71c9228590a0ebec57f6ec926cc0bf1a"),
}
AVL = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
FLOW5 = "81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75"
LIBRARIES = {
    "libflow5-io-lib.so.1": "662e3509f0fd28200a15bf4c09b2316e2b045d63270c9cca72d4d8c23bca3b58",
    "libflow5-lib.so.1": "3d65efa4be4b4830cb6bd8df85d22e4d69a73ef2b7bf1e8d6bba64b5e0e8c5e0",
    "libXFoil.so.1": "42904e5b307dfffc5c5f7f3204bf3f5825a91f9995d47ce144eabb08fb5660dc",
}
ENGINE = "fw-successor-routine-v1"
D1, D2, R2 = "stock-direct-v1", "stock-direct-v2", "stock-roll-v2"
CONFIGURATIONS = (D1, D2, R2)
RESOURCES = dict(workers=5, cpu_slots=8, memory_mib=12288, worker_memory_mib=11904,
                 coordinator_memory_mib=384, math_threads_per_worker=1)
CPUS = list(range(8))
COMPUTE = dict(mode="custom", cpu_limit=8, use_accelerators=False)
THREADS = dict.fromkeys(("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                         "NUMBA_NUM_THREADS", "BLIS_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                         "VECLIB_MAXIMUM_THREADS"), "1")
FILES = ("python", "client_mcp", "wheel", "stock_avl", "flow5_worker", "controller", "plane_ui_build",
         "plane_ui_importer", "plane_ui_driver")
REQUESTS = ("screen-request.json", "preview-request.json")
CAPTURE = ("preview-response.json", "preview-events.json", "preview-receipt.json", "tool-schema.json", "preview-server.log")
COMMON_FIELDS = ("schema", "engine", "revision", "installation", "reference", "thresholds", "coverage", "gaps",
                 "requirement_gaps", "native_host", "native_availability", "opening", "aliases")
CASE_FIELDS = ("case_id", "category", "condition", "gap", "depends_on", "alias_of",
               "max_native_invocations", "max_native_operating_points")
PREPARED = "fw-m7-stock-prepared-v1"
PREVIEW = "fw-m7-stock-preview-receipt-v1"
REGISTERED = "fw-m7-stock-registration-v1"
PUBLIC = "fw-m7-stock-registration-public-v1"
DEPLOYMENT = "fw-m7-stock-deployment-v1"
STORAGE_BUDGET = "fw-m7-stock-storage-budget-v1"
BACKING_RECEIPT = "fw-m7-stock-wsl-backing-v1"
# Public A-CAL-01 allocated-byte proxies and M9 historical full saved file counts.
CALIBRATION = {
    "b06": (2_883_584, 26_234_880, 7_127_040, 2_279),
    "b19": (3_899_392, 40_710_144, 9_715_712, 2_795),
}
BUDGET_COMPONENTS = ("retained_evidence", "scratch", "stage", "archive", "diagnostics", "host_reserve")
GIB = 1024**3
SAVE_POLICY = "ordinary-stock-atomic-save-correctness-only"
ROSTER_SEALS = {
    "b06": "9a811b29871f617e1c929152c6653dbfbe503cec16a903f089e3d860376541f2",
    "b19": "4dc74f81d5b86e422cdb922f3710fffa1811e54ffbb0f6078b2fb2289197f64c",
}
OPERATOR_INPUTS = (
    REPO / "tools/fw_m7_workflow.py",
    HERE.parent / "focused/calibrate_signed_storage.py",
    HERE.parent / "focused/native_check.py",
    HERE.parent / "focused/projection.py",
    HERE.parent / "experimental-v2.json",
    HERE.parent.parent / "contract/schema-v1.json",
)


class PreflightError(ValueError):
    """A registration check failed without exposing a private path."""


def require(test, reason):
    if not test:
        raise PreflightError(reason)


def digest(data):
    return sha256(data).hexdigest()


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def identity(value):
    # Match the installed routine's fingerprint serialization.
    return digest(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def seal(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def read_json(path, expected=None, *, exact=False):
    raw = path.read_bytes()
    require(expected is None or (seal(expected) and digest(raw) == expected), "JSON digest differs")
    value = json.loads(raw)
    require(not exact or raw == canonical(value), "Registration JSON is not canonical")
    return value


def write_json(path, value):
    raw = canonical(value)
    with path.open("xb") as stream:
        stream.write(raw)
    return digest(raw)


def require_keys(value, names, reason):
    require(isinstance(value, dict) and set(value) == set(names), reason)


def artifact(entry, *, executable=False):
    require_keys(entry, ("path", "sha256"), "Artifact binding fields differ")
    path = Path(entry["path"])
    require(path.is_absolute() and Path(os.path.normpath(path)) == path and seal(entry["sha256"]),
            "Invalid artifact binding")
    real = path.resolve(strict=True)
    require(real.is_file() and (not executable or os.access(real, os.X_OK)), "Bound artifact is unavailable")
    require(checksum(real) == entry["sha256"], "Bound artifact bytes changed")
    return path


def verify_deployment(spec):
    require_keys(spec, ("schema", *FILES, "flow5_libraries", "plane_ui_revision", "runtime_sha256",
                        "loader_sha256", "client_bytecode_root"), "Unexpected deployment fields")
    require(spec["schema"] == DEPLOYMENT and seal(spec["runtime_sha256"]) and seal(spec["loader_sha256"])
            and isinstance(spec["plane_ui_revision"], str) and re.fullmatch(r"[0-9a-f]{40}", spec["plane_ui_revision"]),
            "Unsealed deployment, runtime, loader or Plane UI revision")
    for name in FILES:
        artifact(spec[name], executable=name in {"python", "stock_avl", "flow5_worker"})
    require(spec["wheel"]["sha256"] == WHEEL and spec["stock_avl"]["sha256"] == AVL
            and spec["flow5_worker"]["sha256"] == FLOW5, "Reviewed wheel or solver identity differs")
    require_keys(spec["flow5_libraries"], LIBRARIES, "Expected the three registered Flow5 libraries")
    for name, pinned in LIBRARIES.items():
        entry = spec["flow5_libraries"][name]
        path = artifact(entry)
        require(path.name == name and entry["sha256"] == pinned, "Flow5 library name or pin differs")


def private_path(path, *, fresh=False):
    require(sys.platform == "linux" and path.is_absolute() and Path(os.path.normpath(path)) == path
            and not path.is_relative_to("/mnt") and not path.is_relative_to(REPO),
            "Use an absolute private Linux arm root outside mounted and repository storage")
    parent = path.parent
    require(parent.resolve(strict=True) == parent and parent.is_dir()
            and parent.stat().st_uid == os.getuid() and not parent.stat().st_mode & 0o077,
            "Use an owned permission-restricted output parent")
    if fresh:
        require(not path.exists() and not path.is_symlink(), "Arm output already exists")
    else:
        require(path.resolve(strict=True) == path and path.is_dir()
                and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077,
                "Arm root must stay private and unsymlinked")


def filesystem(path):
    raw = subprocess.check_output(("/usr/bin/findmnt", "-n", "-o", "FSTYPE", "--target", str(path)), text=True)
    fragment = os.statvfs(path).f_frsize
    require(raw.strip() == "ext4" and fragment > 0, "Arm output requires a real ext4 filesystem")
    return dict(type="ext4", device=path.stat().st_dev, fragment_size_bytes=fragment)


def positive_int(value):
    return type(value) is int and value > 0


def expected_bounds(reference, configuration):
    method_bounds = {} if configuration == D1 else {"powered_prediction": None, "possible_roll_estimates": 0}
    return reference["work_bounds"] | method_bounds


def storage_floors(budget, wing, configuration, plan_bounds, fragment):
    require_keys(budget, ("schema", "wing", "configuration", "resources", "work_bounds", "components",
                          "compressed_evidence"), "Unexpected whole-mission budget fields")
    require(budget["schema"] == STORAGE_BUDGET and budget["wing"] == wing and budget["configuration"] == configuration
            and budget["resources"] == RESOURCES and budget["work_bounds"] == plan_bounds
            and positive_int(fragment), "Whole-mission budget does not match the registered arm or caps")
    components = budget["components"]
    require_keys(components, BUDGET_COMPONENTS, "Whole-mission storage components differ")
    for entry in components.values():
        require_keys(entry, ("bytes", "inodes", "measurement_sha256"), "Unreviewed storage component")
        require(positive_int(entry["bytes"]) and positive_int(entry["inodes"]) and seal(entry["measurement_sha256"]),
                "Storage component requires allocated bytes, inodes and a reviewed evidence seal")
    evidence = {}
    require(isinstance(budget["compressed_evidence"], list), "Compressed public archive evidence is unregistered")
    for entry in budget["compressed_evidence"]:
        require_keys(entry, ("wing", "configuration", "bytes", "measurement_sha256"), "Unexpected archive budget fields")
        key = entry["wing"], entry["configuration"]
        require(key[0] in CALIBRATION and key[1] in CONFIGURATIONS and key not in evidence
                and positive_int(entry["bytes"]) and seal(entry["measurement_sha256"]),
                "Missing, unreviewed or duplicate arm archive budget")
        evidence[key] = entry["bytes"]
    pair = {D2, R2} if configuration == R2 else {D1, D2}
    require(all((wing, arm) in evidence for arm in pair), "Budget compressed evidence for both paired configurations")
    attempt, case, inputs, files = CALIBRATION[wing]
    require(all(positive_int(plan_bounds.get(key)) for key in ("logical_cases", "native_processes_started",
                                                                "vsm_operating_points")),
            "Whole-mission storage requires positive sealed native and diagnostic bounds")
    proxy = attempt * plan_bounds["native_processes_started"] + case * plan_bounds["logical_cases"]
    require(type(plan_bounds.get("flow5_selections")) is int
            and plan_bounds["flow5_selections"] == (2 if wing == "b19" else 0),
            "Whole-mission diagnostic storage differs from nominal eligibility")
    flow_files = 158 if wing == "b19" else 0
    diagnostic_files = 1 + flow_files
    hard_bytes = {"retained_evidence": max(evidence.values()), "scratch": proxy, "stage": proxy + 2 * inputs,
                  "archive": 2 * sum(evidence.values()), "host_reserve": 2 * GIB, "diagnostics": fragment * diagnostic_files}
    hard_inodes = {"retained_evidence": files, "scratch": files, "stage": files, "archive": 2 * len(evidence),
                   "diagnostics": diagnostic_files, "host_reserve": 1}
    for name in BUDGET_COMPONENTS:
        require(components[name]["bytes"] >= hard_bytes[name] and components[name]["inodes"] >= hard_inodes[name],
                f"Whole-mission {name} budget falls below its measured or derived floor")
    floor = sum(entry["bytes"] for entry in components.values())
    return dict(min_free_bytes=floor, min_free_inodes=sum(entry["inodes"] for entry in components.values()),
                min_backing_free_bytes=floor)


def validate_backing(receipt):
    require_keys(receipt, ("schema", "distribution", "distribution_id", "vhdx_windows_path",
                           "windows_volume_path", "windows_drive", "guest_mount", "guest_source",
                           "guest_filesystem"), "Unexpected WSL backing-volume receipt fields")
    drive = receipt["windows_drive"]
    require(receipt["schema"] == BACKING_RECEIPT and isinstance(receipt["distribution"], str)
            and bool(receipt["distribution"]) and isinstance(receipt["distribution_id"], str)
            and re.fullmatch(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}", receipt["distribution_id"])
            and isinstance(drive, str) and re.fullmatch("[A-Z]", drive)
            and receipt["guest_mount"] == "/mnt/" + drive.lower() and receipt["guest_filesystem"] in {"9p", "drvfs"}
            and isinstance(receipt["guest_source"], str) and bool(receipt["guest_source"])
            and isinstance(receipt["vhdx_windows_path"], str) and receipt["vhdx_windows_path"].casefold().startswith(drive.lower() + ":" + chr(92))
            and receipt["vhdx_windows_path"].casefold().endswith(".vhdx")
            and isinstance(receipt["windows_volume_path"], str)
            and receipt["windows_volume_path"].casefold().startswith(chr(92) * 2 + "?" + chr(92) + "volume{"),
            "Receipt must identify an actual WSL 2 VHDX and its Windows drive mount")
    return Path(receipt["guest_mount"])


def read_windows_backing(distribution_id):
    require(re.fullmatch(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}", distribution_id),
            "Invalid WSL registry identity")
    script = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss' + [IO.Path]::DirectorySeparatorChar + '__DISTRIBUTION__'
$reg = Get-ItemProperty -LiteralPath $key
if ([int]$reg.Version -ne 2) { throw 'Expected WSL 2' }
$name = $reg.VhdFileName
if (-not $name) { $name = 'ext4.vhdx' }
if ([IO.Path]::GetFileName($name) -ne $name) { throw 'Invalid registered VHDX filename' }
$vhd = Get-Item -LiteralPath (Join-Path ([Environment]::ExpandEnvironmentVariables($reg.BasePath)) $name)
if ($vhd.PSIsContainer -or $vhd.Extension -ine '.vhdx') { throw 'Missing registered VHDX' }
$volumes = @(Get-Volume -FilePath $vhd.FullName)
if ($volumes.Count -ne 1) { throw 'Expected the exact containing Windows volume' }
$volume = $volumes[0]
@{ distribution = $reg.DistributionName; vhdx_windows_path = $vhd.FullName; windows_volume_path = $volume.Path;
   windows_drive = [string]$volume.DriveLetter; free_bytes = [long]$volume.SizeRemaining } | ConvertTo-Json -Compress
""".replace("__DISTRIBUTION__", distribution_id)
    result = subprocess.check_output(("powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                                      base64.b64encode(script.encode("utf-16-le")).decode()), timeout=30)
    return json.loads(result)


def verify_backing(receipt, min_free_bytes):
    mount = validate_backing(receipt)
    require(os.environ.get("WSL_DISTRO_NAME") == receipt["distribution"] and mount.resolve(strict=True) == mount
            and mount.is_mount(), "WSL distro or reviewed Windows guest mount differs")
    raw = subprocess.check_output(("/usr/bin/findmnt", "--json", "--list", "--output", "TARGET,SOURCE,FSTYPE",
                                   "--target", str(mount)), timeout=15)
    require(json.loads(raw)["filesystems"] == [dict(target=str(mount), source=receipt["guest_source"],
                                                    fstype=receipt["guest_filesystem"])],
            "Actual guest backing mount identity changed")
    windows = read_windows_backing(receipt["distribution_id"])
    require_keys(windows, ("distribution", "vhdx_windows_path", "windows_volume_path", "windows_drive", "free_bytes"),
                 "Incomplete live Windows VHDX or volume identity")
    require(windows["distribution"] == receipt["distribution"]
            and all(isinstance(windows.get(name), str) and windows[name].casefold() == receipt[name].casefold()
                    for name in ("vhdx_windows_path", "windows_volume_path", "windows_drive")),
            "The live WSL VHDX or containing Windows volume differs from independent review")
    guest = os.statvfs(mount)
    require(positive_int(windows["free_bytes"]) and min(windows["free_bytes"], guest.f_bavail * guest.f_frsize)
            >= min_free_bytes, "Actual WSL backing volume is below its whole-mission floor")


def verify_storage(root, storage, *, created):
    path = root if created else root.parent
    require(filesystem(path) == filesystem(Path("/")) == storage["filesystem"],
            "Arm ext4 must stay on the reviewed distribution root VHDX")
    space = os.statvfs(path)
    require(space.f_bavail * space.f_frsize >= storage["min_free_bytes"]
            and space.f_favail >= storage["min_free_inodes"], "Private ext4 free space or inode floor failed")
    verify_backing(storage["backing_receipt"], storage["min_backing_free_bytes"])
    if created:
        for name in ("inputs", "tmp", "home", "server", "probe-bytecode", "server-bytecode"):
            target = root / name
            require(target.resolve(strict=True) == target and target.is_dir()
                    and target.stat().st_dev == storage["filesystem"]["device"],
                    "Arm stage, scratch, bytecode prefix or server directory leaves its ext4 binding")


def check_compute():
    require(set(os.sched_getaffinity(0)) == set(CPUS), "Apply the reviewed CPU affinity 0–7")


def folder_inventory(root, *, skip_bytecode=False):
    inventory = {}
    device = root.stat().st_dev
    for path in sorted(root.rglob("*")):
        if skip_bytecode and "__pycache__" in path.relative_to(root).parts:
            continue
        info = path.lstat()
        require(info.st_dev == device, "Sealed tree crosses a filesystem boundary")
        rel = path.relative_to(root).as_posix()
        if stat.S_ISDIR(info.st_mode):
            inventory[rel + "/"] = None
        else:
            require(stat.S_ISREG(info.st_mode), "Found a symlink or non-regular file in a sealed tree")
            inventory[rel] = checksum(path)
    return inventory


def helpers():
    # These study helpers read only the registered public Git objects.
    paths = (REPO / "tools", HERE.parent / "focused")
    original = sys.path.copy()
    try:
        sys.path[:0] = [str(path) for path in paths]
        import calibrate_signed_storage
        import fw_m7_workflow
        import native_check
        import projection

        for module, directory in ((calibrate_signed_storage, paths[1]), (fw_m7_workflow, paths[0]),
                                  (native_check, paths[1]), (projection, paths[1])):
            require(Path(module.__file__).resolve() == directory / f"{module.__name__}.py",
                    "A public source helper resolved outside its approved location")
        return calibrate_signed_storage, fw_m7_workflow, native_check
    finally:
        sys.path[:] = original


def operator_inputs():
    return {path.relative_to(REPO).as_posix(): checksum(path) for path in OPERATOR_INPUTS}


def public_reference(git, wing):
    require(Path.cwd().resolve() == REPO and wing in ROSTER_SEALS,
            "Use a registered public wing and the linked M7 repository root")
    calibration, _, native = helpers()
    commit = calibration.PINS[wing][3]
    source_files = calibration.public_stage_roster(git, wing, commit)
    roster_sha = digest(canonical(source_files)[:-1])
    require(roster_sha == ROSTER_SEALS[wing], "Historical public stage roster seal differs")
    request, preview = native.read_seals(git, wing)
    return source_files, request, preview, dict(
        source_commit=commit, source_roster_sha256=roster_sha, handoff_commit=native.M9_REVISION, handoff_manifest_sha256=native.MANIFESTS[wing],
        reference_request_sha256=digest(canonical(request)), reference_preview_sha256=digest(canonical(preview)),
        mission_sha256=preview["plan_fingerprint_input"]["mission_sha256"],
    )


def verify_inputs(root, wing, historical):
    calibration, _, _ = helpers()
    stage = root / "inputs"
    intake = read_json(stage / "intake.json")
    expected = calibration.authenticated_staged_files(wing, intake, historical) | {
        "intake.json": checksum(stage / "intake.json"),
    }
    actual = folder_inventory(stage)
    dirs = {parent.as_posix() + "/" for name in expected for parent in Path(name).parents if parent != Path(".")}
    require(actual == expected | dict.fromkeys(dirs), "Staged input, export or directory roster changed")
    return actual


def requests(reference, wing, configuration, time_limit):
    require(configuration in CONFIGURATIONS and type(time_limit) in (int, float)
            and isfinite(time_limit) and 0 < time_limit <= 5400, "Unsupported selector or mission cutoff")
    request = deepcopy(reference)
    require(request["name"] == "screen_design" and request["arguments"]["engine"] == ENGINE
            and request["arguments"]["candidate_revision"] == wing
            and request["arguments"]["design_folder"] == "flying-wing-1"
            and request["arguments"]["configuration"] == D1 and request["arguments"]["compute"] == COMPUTE,
            "Sealed ordinary public request differs")
    request["arguments"].update(configuration=configuration, time_limit_s=time_limit, preview=False)
    preview = deepcopy(request)
    preview["arguments"]["preview"] = True
    return dict(zip(REQUESTS, (request, preview), strict=True))


def verify_empty_bytecode(path):
    private_path(path)
    require(not any(path.iterdir()), "Reviewed Python bytecode prefix is not empty")


def python_entry(spec, bytecode):
    return [spec["python"]["path"], "-I", "-B", "-X", f"pycache_prefix={bytecode}"]


def python_import_path(value, prefix, base, base_exec):
    if not value:
        return False
    path = Path(value)
    if not path.is_absolute() or Path(os.path.normpath(path)) != path:
        return False
    for root in (prefix, base):
        if path.is_relative_to(root):
            return path.resolve().is_relative_to(root.resolve())
    lib_dynload = Path("lib/python3.12/lib-dynload")
    if path != base_exec / lib_dynload:
        return False
    try:
        return (base.is_dir() and base_exec.is_dir() and base.samefile(base_exec)
                and path.is_dir() and path.resolve(strict=True) == base.resolve(strict=True) / lib_dynload)
    except OSError:
        return False


def verify_python_context(spec, bytecode):
    verify_empty_bytecode(bytecode)
    python = Path(spec["python"]["path"])
    prefix = python.parent.parent
    site = prefix / "lib/python3.12/site-packages"
    require(sys.platform == "linux" and sys.implementation.name == "cpython"
            and sys.version_info[:5] == (3, 12, 14, "final", 0)
            and sys.flags.isolated == 1 and sys.flags.safe_path and sys.dont_write_bytecode
            and sys.pycache_prefix == str(bytecode)
            and Path(sys.executable) == python and Path(sys.prefix) == prefix
            and all(python_import_path(path, prefix, Path(sys.base_prefix), Path(sys.base_exec_prefix))
                    for path in sys.path),
            "Require the pinned isolated client/probe venv and reviewed empty bytecode prefix")
    mcp = find_spec("mcp")
    expected = site / "mcp/__init__.py"
    require(Path(spec["client_mcp"]["path"]) == expected and expected.resolve(strict=True) == expected
            and mcp is not None and mcp.origin == str(expected) and checksum(expected) == spec["client_mcp"]["sha256"],
            "Effective installed MCP origin or bytes differ from the reviewed client")


def bytecode_roots(root, spec):
    return dict(client=Path(spec["client_bytecode_root"]), probe=root / "probe-bytecode", server=root / "server-bytecode")


def check_bytecode_roots(root, spec, *, created, expected=None):
    paths = bytecode_roots(root, spec)
    require(len(set(paths.values())) == len(paths)
            and not paths["client"].is_relative_to(root) and not root.is_relative_to(paths["client"]),
            "Client and arm bytecode prefixes must use distinct private directories")
    bindings = {}
    for name, path in paths.items():
        if name == "client" or created:
            verify_empty_bytecode(path)
            info = path.stat()
            bindings[name] = dict(path=str(path), device=info.st_dev, inode=info.st_ino)
    require(expected is None or bindings == expected, "A sealed empty Python bytecode directory was replaced")
    return bindings


def check_server_cwd(root, server, expected=None):
    cwd = Path(server["cwd"])
    require(cwd == root / "server", "Server working directory leaves its registered arm")
    private_path(cwd)
    require(not any(cwd.iterdir()), "The private server working directory is not empty")
    info = cwd.stat()
    binding = dict(path=str(cwd), device=info.st_dev, inode=info.st_ino)
    require(expected is None or binding == expected, "The sealed server working directory was replaced")
    return binding


def server_spec(root, spec, configuration):
    require(configuration in CONFIGURATIONS, "Unsupported stock launch selector")
    bytecode = bytecode_roots(root, spec)["server"]
    args = ["-m", "planeopt.mvp_server", "--designs-root", str(root / "inputs/designs"),
            "--catalog", str(root / "inputs/catalog"), "--compute-mode", "custom", "--cpu-limit", "8",
            "--no-accelerators", "--routine-scheduler", "static-v1", "--routine-avl", spec["stock_avl"]["path"],
            "--routine-avl-sha256", AVL, "--routine-flow5", spec["flow5_worker"]["path"]]
    for name in LIBRARIES:
        args += ["--routine-flow5-lib", spec["flow5_libraries"][name]["path"]]
    if configuration != D1:
        args += ["--routine-experiment", configuration]
    env = THREADS | dict.fromkeys(("TMPDIR", "TMP", "TEMP"), str(root / "tmp")) | {
        "PATH": "/usr/bin:/bin", "HOME": str(root / "home"), "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": "", "PYTHONHOME": "", "LD_LIBRARY_PATH": "", "LD_PRELOAD": "", "LD_AUDIT": "",
        "XDG_CACHE_HOME": str(root / "home/cache"), "NUMBA_CACHE_DIR": str(root / "home/cache/numba"),
        "PYTHONSAFEPATH": "1", "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPYCACHEPREFIX": str(bytecode),
    }
    return dict(argv=python_entry(spec, bytecode) + args, cwd=str(root / "server"), environment=env)


def isolated_inventory(spec):
    prefix = Path(spec["python"]["path"]).parent.parent
    settings = prefix / "pyvenv.cfg"
    site = prefix / "lib/python3.12/site-packages"
    native_lib = prefix / "lib64"
    require(settings.resolve(strict=True) == settings and site.resolve(strict=True) == site
            and (not (native_lib.exists() or native_lib.is_symlink())
                 or native_lib.resolve(strict=True) == site.parent.parent),
            "Expected an isolated CPython 3.12 venv without dependency overrides")
    config = dict(tuple(part.strip() for part in line.split("=", 1))
                  for line in settings.read_text().splitlines() if "=" in line)
    require(config.get("include-system-site-packages") == "false", "System packages are enabled in the venv")
    names = {path.name for path in site.iterdir()}
    require(not any(name in ("sitecustomize", "usercustomize") or name.startswith(("sitecustomize.", "usercustomize."))
                    for name in names), "Python site customization is forbidden in the isolated venv")
    startup = {name for name in names if name.endswith(".pth") or name == "_virtualenv" or name.startswith("_virtualenv.")}
    require(not startup or (startup == UV_STARTUP_FILES.keys() and config.get("uv") == "0.12.17"
                            and config.get("implementation") == "CPython" and config.get("version_info") == "3.12"),
            "Unexpected isolated venv startup files or uv 0.12.17 metadata")
    files = folder_inventory(site)
    if startup:
        require(all(files.get(name) == sha and (site / name).stat().st_size == size
                    for name, (size, sha) in UV_STARTUP_FILES.items()), "Reviewed uv startup file length or SHA-256 differs")
    require(not any(name.endswith(".pyc") and "__pycache__" not in Path(name).parts for name in files),
            "Isolated runtime contains legacy standalone bytecode")
    return dict(pyvenv_cfg_sha256=checksum(settings), files_sha256=digest(canonical(files)),
                file_count=sum(value is not None for value in files.values()))


def verify_wheel(spec):
    prefix = Path(spec["python"]["path"]).parent.parent
    package = prefix / "lib/python3.12/site-packages/planeopt"
    with ZipFile(spec["wheel"]["path"]) as wheel:
        entries = [name for name in wheel.namelist() if name.startswith("planeopt/") and not name.endswith("/")]
        expected = {name.removeprefix("planeopt/"): digest(wheel.read(name)) for name in entries}
    observed = {name: sha for name, sha in folder_inventory(package, skip_bytecode=True).items() if sha is not None}
    require(len(expected) == len(entries) and expected == observed and "__init__.py" in observed,
            "Installed service/worker bytes differ from the sealed wheel")


def parse_loader(text):
    """Keep semantic ELF loader names and paths, with no unstable address fields."""
    entries = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"\s*(.+?)\s+\(0x[0-9a-fA-F]+\)\s*", line)
        require(match is not None, "Malformed solver loader record")
        raw = match.group(1)
        if " => " in raw:
            name, path = raw.split(" => ", 1)
            require(re.fullmatch(r"[A-Za-z0-9_.+-]+", name) is not None and path.startswith("/")
                    and " => " not in path, "Malformed required loader library")
            kind = "needed"
        elif raw == "linux-vdso.so.1":
            name, path, kind = raw, None, "vdso"
        elif raw.startswith("/"):
            name, path, kind = Path(raw).name, raw, "interpreter"
        else:
            raise PreflightError("Unrecognized solver loader record")
        require(name not in entries, "Duplicate solver loader name")
        entries[name] = {"kind": kind, "path": path}
    kinds = [item["kind"] for item in entries.values()]
    require(kinds.count("interpreter") == 1 and kinds.count("vdso") == 1 and "needed" in kinds,
            "Solver loader must identify one interpreter, the vDSO and its required libraries")
    return entries


def verify_loader(spec, server):
    worker = Path(spec["flow5_worker"]["path"]).resolve(strict=True)
    entries = spec["flow5_libraries"]
    library_paths = [str(Path(entries[name]["path"]).parent) for name in LIBRARIES]
    environment = server["environment"] | {"LD_LIBRARY_PATH": ":".join(dict.fromkeys(library_paths))}
    loaders = {}
    for name, path in (("flow5", worker), ("avl", Path(spec["stock_avl"]["path"]).resolve(strict=True))):
        text = subprocess.check_output(("/usr/bin/ldd", str(path)), cwd=server["cwd"], env=environment,
                                       text=True, timeout=30)
        resolved = parse_loader(text)
        for record in resolved.values():
            if record["path"] is not None:
                target = Path(record["path"]).resolve(strict=True)
                record.update(path=str(target), sha256=checksum(target))
        loaders[name] = resolved
    for name, entry in entries.items():
        require(loaders["flow5"].get(name) == {"kind": "needed", "path": str(Path(entry["path"]).resolve(strict=True)),
                                                 "sha256": entry["sha256"]}, "Effective Flow5 loader binding differs")
    return loaders


def installed_probe(prepared):
    # This runs only as a separate process under the vetted installed interpreter.
    spec, server = prepared["deployment"], prepared["server"]
    root = Path(server["cwd"]).parent
    verify_python_context(spec, bytecode_roots(root, spec)["probe"])
    from planeopt import __file__ as origin, fingerprint
    from planeopt.fw_successor_routine_bindings import RoutineServerSettings, model_bindings, native_bindings
    from planeopt.fw_successor_routine_events import RoutineEvents
    from planeopt.fw_successor_routine_service import _run_bound
    from planeopt.fw_successor_service import _CommitHandoff, _capture_snapshot
    from planeopt.mvp_evaluate import _read_bound_inputs
    from planeopt.mvp_runtime import ComputeSettings
    from planeopt.mvp_server import input_snapshot
    from planeopt.fw_successor_optional import optional_policy
    from threading import Event
    from time import perf_counter

    require(Path(origin).resolve().is_relative_to(Path(sys.prefix)), "Installed service import location differs")
    methods = model_bindings()
    fingerprint.require_unchanged_package()
    require(fingerprint._package_digest().hex() == MODEL
            and digest(canonical(methods).rstrip(b"\n")) == MODEL_BINDINGS
            and methods["vsm"]["status"] == "available", "Installed model/profile/VSM binding differs")
    configuration = prepared["configuration"]
    experiment = None if configuration == D1 else optional_policy(configuration)
    settings = RoutineServerSettings(avl_path=Path(spec["stock_avl"]["path"]),
                                     flow5_path=Path(spec["flow5_worker"]["path"]),
                                     flow5_libraries=tuple(Path(spec["flow5_libraries"][name]["path"])
                                                           for name in LIBRARIES),
                                     experiments=() if experiment is None else (configuration,))
    native = native_bindings(settings)
    stage = Path(server["cwd"]).parent / "inputs"
    design, catalog = stage / "designs/flying-wing-1", stage / "catalog"
    args = prepared["preview_arguments"]
    compute = ComputeSettings("custom", 8, False)
    with input_snapshot() as snapshot:
        local, frozen_catalog, snapshot_hashes, check_source = _capture_snapshot(design, prepared["wing"], catalog, snapshot)
        bound = _read_bound_inputs(local, prepared["wing"], None, None, frozen_catalog, "auto")
        check_source()
    plan = _run_bound(design, prepared["wing"], catalog, compute, settings, compute, configuration, None, {},
                      _CommitHandoff(), Event(), RoutineEvents(perf_counter(), None), True,
                      args["mission_declaration"], None, None, None, experiment)
    return dict(plan=plan, input_hashes=bound.hashes, snapshot_hashes=snapshot_hashes, model_bindings=methods,
                native=native, python="3.12.14")


def runtime_report(spec, server):
    verify_wheel(spec)
    runtime = isolated_inventory(spec)
    loaders = verify_loader(spec, server)
    return dict(runtime=runtime, loader=loaders, runtime_sha256=digest(canonical(runtime)),
                loader_sha256=digest(canonical(loaders)))


def verify_installed(prepared):
    spec, server = prepared["deployment"], prepared["server"]
    root = Path(server["cwd"]).parent
    check_server_cwd(root, server, prepared["server_cwd"])
    report = runtime_report(spec, server)
    for name in ("runtime_sha256", "loader_sha256"):
        require(report[name] == spec[name], "Reviewed runtime or effective dynamic-loader inventory changed")
    bytecode = bytecode_roots(root, spec)["probe"]
    argv = python_entry(spec, bytecode) + [str(__file__), "_installed-probe"]
    raw = subprocess.check_output(argv, cwd=server["cwd"], env=server["environment"],
                                  input=canonical(prepared), timeout=120)
    check_bytecode_roots(root, spec, created=True, expected=prepared["bytecode_prefixes"])
    check_server_cwd(root, server, prepared["server_cwd"])
    report.update(json.loads(raw))
    return report

COUNTERS = (
    "logical_cases_planned", "logical_cases_dispatched", "logical_cases_accounted", "native_processes_started",
    "native_processes_reaped", "native_operating_points_attempted", "native_operating_points_completed",
    "native_retries_started", "native_reuses", "estimates_published",
)


def validate_plan(value, reference, wing, configuration):
    require(value.get("schema") == "fw-routine-preview-v1" and value.get("engine") == ENGINE
            and value.get("revision") == wing and value.get("native_host") == "linux"
            and value.get("native_availability") == [], "Expected a complete installed Linux preview")
    before, after = reference["plan_fingerprint_input"], value["plan_fingerprint_input"]
    require_keys(after, ("configuration", "planner_sha256", "mission_sha256", "resource_policy", "cases",
                         "work_bounds"), "Unexpected static plan fingerprint preimage")
    require(after["mission_sha256"] == before["mission_sha256"] and seal(after["planner_sha256"])
            and after["resource_policy"] == RESOURCES and identity(after) == value["plan_fingerprint"],
            "Mission, static resources or plan fingerprint differs")
    for name in ("cases", "work_bounds", "configuration"):
        require(value[name] == after[name], "Preview fields and fingerprint disagree")
    require(all(value["resources"].get(key) == item for key, item in RESOURCES.items()),
            "Effective resource settings differ")
    require_keys(value["configuration"], ("id", "fingerprint"), "Configuration envelope differs")
    require(value["configuration"]["id"] == configuration and seal(value["configuration"]["fingerprint"]),
            "Installed configuration does not match the requested arm")
    require(all(value[field] == reference[field] for field in COMMON_FIELDS),
            "Physical installation, coverage, exclusions, opening or aliases changed")
    require([[row.get(key) for key in CASE_FIELDS] for row in value["cases"]]
            == [[row.get(key) for key in CASE_FIELDS] for row in reference["cases"]],
            "Physical case order, conditions, dependencies, aliases or per-case allowances changed")
    require(len({row["case_id"] for row in value["cases"]}) == len(value["cases"]),
            "Public preview contains duplicate logical cases")
    bounds = value["work_bounds"]
    legacy = reference["work_bounds"]
    require(all(type(bounds.get(key)) is int and bounds[key] == item for key, item in legacy.items())
            and bounds["logical_cases"] == len(value["cases"]) and bounds["trim_states_per_case"] == 12
            and bounds["direct_evaluations_per_roll"] == 9, "Whole-mission work ceiling changed")
    require(value["methods"]["avl"] == "stock direct" and value["methods"]["lifting_line"] is False
            and value["methods"]["process_reuse"] is False, "Native method or process policy changed")
    if configuration == D1:
        require(value["configuration"] == reference["configuration"] and value["plan_fingerprint"]
                == reference["plan_fingerprint"] and "policy" not in value and bounds == legacy
                and value["methods"]["approximation_switches"] == [], "D1 differs from the sealed nominal plan")
        return
    switches = [] if configuration == D2 else ["roll"]
    policy = value["policy"]
    require(value["methods"]["approximation_switches"] == policy["reductions"] == switches
            and policy["configuration"] == configuration and policy["powered"] is None
            and policy["direct_powered_method"] == "stock-avl-direct-delivered-thrust-v2"
            and (policy["roll"] is None if configuration == D2 else isinstance(policy["roll"], dict))
            and bounds == legacy | {"powered_prediction": None, "possible_roll_estimates": 0},
            "V2 thrust or isolated switch policy differs")
    if configuration == R2:
        require(policy["roll"]["direct_points_per_setting"] == 9
                and policy["roll"]["command_band_deg"] == .25, "Roll-only cap or command band changed")


def storage_binding(fs, budget, budget_sha, backing, backing_sha, wing, configuration, bounds):
    require(digest(canonical(budget)) == budget_sha and digest(canonical(backing)) == backing_sha,
            "Independent whole-mission budget or WSL receipt seal differs")
    validate_backing(backing)
    floors = storage_floors(budget, wing, configuration, bounds, fs["fragment_size_bytes"])
    return dict(filesystem=fs, budget=budget, budget_sha256=budget_sha, backing_receipt=backing,
                backing_receipt_sha256=backing_sha, **floors)


def verify_budget(prepared, plan_bounds):
    storage = prepared["storage"]
    computed = storage_binding(storage["filesystem"], storage["budget"], storage["budget_sha256"],
                               storage["backing_receipt"], storage["backing_receipt_sha256"],
                               prepared["wing"], prepared["configuration"], plan_bounds)
    require(computed == storage, "Derived ext4 or Windows backing admission floors changed")


def prepare(args):
    root = args.root
    private_path(root, fresh=True)
    check_compute()
    spec = read_json(args.deployment, args.expected_deployment_sha256, exact=True)
    verify_deployment(spec)
    check_bytecode_roots(root, spec, created=False)
    verify_python_context(spec, bytecode_roots(root, spec)["client"])
    require(isfinite(args.client_timeout_s) and args.time_limit_s < args.client_timeout_s <= 14400,
            "Register a transport timeout greater than the matching service cutoff")
    historical, reference, old_plan, lineage = public_reference(args.git, args.wing)
    planned_requests = requests(reference, args.wing, args.configuration, args.time_limit_s)
    budget = read_json(args.storage_budget, args.expected_storage_budget_sha256, exact=True)
    backing = read_json(args.backing_receipt, args.expected_backing_receipt_sha256, exact=True)
    storage = storage_binding(filesystem(root.parent), budget, args.expected_storage_budget_sha256,
                              backing, args.expected_backing_receipt_sha256, args.wing, args.configuration,
                              expected_bounds(old_plan, args.configuration))
    verify_storage(root, storage, created=False)
    root.mkdir(mode=0o700)
    for name in ("inputs", "tmp", "home", "server", "probe-bytecode", "server-bytecode"):
        (root / name).mkdir(mode=0o700)
    _, intake, _ = helpers()
    (intake.stage_b06 if args.wing == "b06" else intake.stage_b19)(args.git, root / "inputs")
    verify_storage(root, storage, created=True)
    bytecode = check_bytecode_roots(root, spec, created=True)
    server = server_spec(root, spec, args.configuration)
    prepared = dict(
        schema=PREPARED, wing=args.wing, configuration=args.configuration, deployment=spec, bytecode_prefixes=bytecode,
        deployment_sha256=args.expected_deployment_sha256, storage=storage, cpu_affinity=CPUS, resources=RESOURCES,
        source=SOURCE, model_sha256=MODEL, save_policy=SAVE_POLICY, lineage=lineage, git=args.git,
        preflight_sha256=checksum(Path(__file__)), operator_inputs=operator_inputs(),
        client_timeout_s=args.client_timeout_s,
        time_limit_s=args.time_limit_s, preview_arguments=planned_requests["preview-request.json"]["arguments"],
        input_tree=verify_inputs(root, args.wing, historical),
        server=server, server_cwd=check_server_cwd(root, server),
        requests={name: write_json(root / name, value) for name, value in planned_requests.items()},
    )
    installed = verify_installed(prepared)
    validate_plan(installed["plan"], old_plan, args.wing, args.configuration)
    verify_budget(prepared, installed["plan"]["work_bounds"])
    prepared["installed"] = write_json(root / "installed.json", installed)
    return write_json(root / "prepared.json", prepared)


def owned_json(root, name, expected):
    path = root / name
    require(path.resolve(strict=True) == path and path.is_file(), "Sealed registration file is missing or moved")
    return read_json(path, expected, exact=True)


def load_prepared(root, expected):
    private_path(root)
    check_compute()
    prepared = owned_json(root, "prepared.json", expected)
    require(prepared["schema"] == PREPARED and prepared["preflight_sha256"] == checksum(Path(__file__))
            and prepared["source"] == SOURCE and prepared["model_sha256"] == MODEL and prepared["save_policy"] == SAVE_POLICY
            and prepared["resources"] == RESOURCES and prepared["cpu_affinity"] == CPUS
            and prepared["operator_inputs"] == operator_inputs(),
            "Prepared operator, package or resource identity changed")
    wing, configuration, git = prepared["wing"], prepared["configuration"], prepared["git"]
    historical, historical_request, reference, lineage = public_reference(git, wing)
    require(prepared["lineage"] == lineage and prepared["input_tree"] == verify_inputs(root, wing, historical),
            "Historical ancestry or staged public originals changed")
    expected_requests = requests(historical_request, wing, configuration, prepared["time_limit_s"])
    require_keys(prepared["requests"], REQUESTS, "Expected one full and one preview request")
    captured = {name: owned_json(root, name, prepared["requests"][name]) for name in REQUESTS}
    require(captured == expected_requests and prepared["preview_arguments"] == captured["preview-request.json"]["arguments"]
            and type(prepared["client_timeout_s"]) in (int, float)
            and prepared["time_limit_s"] < prepared["client_timeout_s"] <= 14400,
            "Sealed real/preview requests or timeout differ from the approved arm")
    spec = prepared["deployment"]
    require(digest(canonical(spec)) == prepared["deployment_sha256"]
            and server_spec(root, spec, configuration) == prepared["server"], "Operator environment or command changed")
    check_server_cwd(root, prepared["server"], prepared["server_cwd"])
    verify_deployment(spec)
    check_bytecode_roots(root, spec, created=True, expected=prepared["bytecode_prefixes"])
    verify_python_context(spec, bytecode_roots(root, spec)["client"])
    verify_budget(prepared, expected_bounds(reference, configuration))
    verify_storage(root, prepared["storage"], created=True)
    installed = owned_json(root, "installed.json", prepared["installed"])
    require(verify_installed(prepared) == installed, "Installed deployment or independently recomputed plan changed")
    validate_plan(installed["plan"], reference, wing, configuration)
    verify_budget(prepared, installed["plan"]["work_bounds"])
    return prepared, captured, installed, reference


def validate_events(events, value, configuration):
    require(isinstance(events, list) and len(events) == 2, "Expected only two MCP preview progress records")
    previous = 0
    elapsed = -1
    for row, expected_name in zip(events, ("submitted", "plan_ready"), strict=True):
        require_keys(row, ("message", "received_ns", "progress", "total"), "Unexpected captured progress fields")
        event = json.loads(row["message"])
        require(type(row["received_ns"]) is int and row["received_ns"] >= previous
                and event["event"] == expected_name and event["schema"] == "fw-routine-event-v1"
                and type(event["sequence"]) is int and event["sequence"] == (1 if expected_name == "submitted" else 2)
                and row["progress"] == event["sequence"] and type(event["elapsed_s"]) in (int, float)
                and isfinite(event["elapsed_s"]) and event["elapsed_s"] >= max(0, elapsed),
                "MCP preview progress sequence or clock differs")
        previous, elapsed = row["received_ns"], event["elapsed_s"]
        counts = dict.fromkeys(COUNTERS, 0)
        if expected_name == "submitted":
            require(event["engine"] == ENGINE and event["configuration"] == configuration,
                    "MCP submitted event carries another request")
        else:
            counts["logical_cases_planned"] = value["work_bounds"]["logical_cases"]
            require(event["plan_fingerprint"] == value["plan_fingerprint"]
                    and event["work_bounds"] == value["work_bounds"]
                    and event.get("configuration") == (None if configuration == D1 else configuration),
                    "MCP plan-ready event differs from its preview")
        require(event["counters"] == counts and all(type(n) is int for n in event["counters"].values()),
                "MCP preview progress has unexpected native or task work")


async def mcp_preview(root, prepared, request, prepared_sha256):
    spec = prepared["deployment"]
    check_bytecode_roots(root, spec, created=True, expected=prepared["bytecode_prefixes"])
    verify_python_context(spec, bytecode_roots(root, spec)["client"])
    server = prepared["server"]
    require(server == server_spec(root, spec, prepared["configuration"]), "Actual MCP server launch binding differs")
    check_server_cwd(root, server, prepared["server_cwd"])
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parameters = StdioServerParameters(command=server["argv"][0], args=server["argv"][1:],
                                       cwd=server["cwd"], env=server["environment"])
    events = []

    async def progress(progress, total, message):
        require(isinstance(message, str) and len(events) < 2, "Unexpected MCP preview progress")
        events.append(dict(progress=progress, total=total, message=message, received_ns=monotonic_ns()))

    with (root / "preview-server.log").open("x", encoding="utf8") as log:
        async with stdio_client(parameters, errlog=log) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                initialization = await session.initialize()
                listed = await session.list_tools()
                tools = [tool.model_dump(mode="json", by_alias=True) for tool in listed.tools if tool.name == "screen_design"]
                require(len(tools) == 1, "Installed MCP did not advertise exactly one screen_design tool")
                require(request["name"] == "screen_design" and request["arguments"]["preview"] is True,
                        "Preflight may invoke only a preview")
                submitted_ns = monotonic_ns()
                result = await session.call_tool("screen_design", arguments=request["arguments"], progress_callback=progress,
                                                 read_timeout_seconds=timedelta(seconds=prepared["client_timeout_s"]))
                received_ns = monotonic_ns()
    check_bytecode_roots(root, spec, created=True, expected=prepared["bytecode_prefixes"])
    check_server_cwd(root, server, prepared["server_cwd"])
    verify_python_context(spec, bytecode_roots(root, spec)["client"])
    require(not result.isError and isinstance(result.structuredContent, dict), "Installed MCP preview failed")
    response = result.structuredContent
    validate_events(events, response, prepared["configuration"])
    files = {
        "preview-response.json": write_json(root / "preview-response.json", response),
        "preview-events.json": write_json(root / "preview-events.json", events),
        "tool-schema.json": write_json(root / "tool-schema.json", tools[0]),
        "preview-server.log": checksum(root / "preview-server.log"),
    }
    return write_json(root / "preview-receipt.json", dict(
        schema=PREVIEW, prepared_sha256=prepared_sha256, files=files,
        preview_request_sha256=prepared["requests"]["preview-request.json"],
        submitted_ns=submitted_ns, received_ns=received_ns,
        protocol_version=initialization.protocolVersion, tool="screen_design",
    ))


def load_preview(root, expected, prepared, prepared_sha256, installed, reference):
    receipt = owned_json(root, "preview-receipt.json", expected)
    require_keys(receipt, ("schema", "prepared_sha256", "files", "preview_request_sha256",
                           "submitted_ns", "received_ns", "protocol_version", "tool"), "Unexpected MCP receipt fields")
    require(receipt["schema"] == PREVIEW and receipt["prepared_sha256"] == prepared_sha256
            and receipt["preview_request_sha256"] == prepared["requests"]["preview-request.json"]
            and receipt["tool"] == "screen_design" and isinstance(receipt["protocol_version"], str)
            and type(receipt["submitted_ns"]) is int and type(receipt["received_ns"]) is int
            and 0 < receipt["submitted_ns"] <= receipt["received_ns"], "MCP receipt does not bind this preview")
    files = receipt["files"]
    require_keys(files, set(CAPTURE) - {"preview-receipt.json"}, "MCP preview file inventory differs")
    result, events, tool = (owned_json(root, name, files[name])
                            for name in ("preview-response.json", "preview-events.json", "tool-schema.json"))
    log = root / "preview-server.log"
    require(log.resolve(strict=True) == log and log.is_file() and checksum(log) == files[log.name],
            "MCP server log is missing or changed")
    require(tool["name"] == "screen_design" and set(prepared["preview_arguments"]) <= set(tool["inputSchema"]["properties"]),
            "MCP tool schema differs from the screened arguments")
    validate_events(events, result, prepared["configuration"])
    require(all(row["received_ns"] >= receipt["submitted_ns"] for row in events),
            "MCP preview event precedes submission")
    validate_plan(result, reference, prepared["wing"], prepared["configuration"])
    require(result == installed["plan"], "Real MCP preview differs from the isolated installed recomputation")
    verify_budget(prepared, result["work_bounds"])
    return result, receipt


def public_index(prepared, result, receipt, registration_sha):
    return dict(schema=PUBLIC, registration_sha256=registration_sha, wing=prepared["wing"],
                configuration=result["configuration"], plan_fingerprint=result["plan_fingerprint"],
                mission_sha256=prepared["lineage"]["mission_sha256"], source=SOURCE, wheel_sha256=WHEEL,
                model_sha256=MODEL, stock_avl_sha256=AVL, flow5_worker_sha256=FLOW5, flow5_libraries=LIBRARIES,
                runtime_sha256=prepared["deployment"]["runtime_sha256"], loader_sha256=prepared["deployment"]["loader_sha256"],
                controller_sha256=prepared["deployment"]["controller"]["sha256"],
                client_mcp_sha256=prepared["deployment"]["client_mcp"]["sha256"],
                storage_budget_sha256=prepared["storage"]["budget_sha256"],
                backing_receipt_sha256=prepared["storage"]["backing_receipt_sha256"],
                plane_ui_revision=prepared["deployment"]["plane_ui_revision"], preflight_sha256=prepared["preflight_sha256"],
                plane_ui_artifacts={name: prepared["deployment"][name]["sha256"]
                                    for name in ("plane_ui_build", "plane_ui_importer", "plane_ui_driver")},
                input_roster_sha256=prepared["lineage"]["source_roster_sha256"],
                screen_request_sha256=prepared["requests"]["screen-request.json"],
                preview_request_sha256=prepared["requests"]["preview-request.json"],
                preview_response_sha256=receipt["files"]["preview-response.json"],
                tool_schema_sha256=receipt["files"]["tool-schema.json"], save_policy=SAVE_POLICY,
                cpu_affinity=CPUS, resource_policy=RESOURCES, work_bounds=result["work_bounds"])


def registration_record(prepared, result, prepared_sha, preview_sha):
    return dict(schema=REGISTERED, prepared_sha256=prepared_sha, preview_receipt_sha256=preview_sha,
                configuration=result["configuration"], wing=prepared["wing"], plan_fingerprint=result["plan_fingerprint"],
                screen_request_sha256=prepared["requests"]["screen-request.json"], model_sha256=MODEL,
                controller_sha256=prepared["deployment"]["controller"]["sha256"], save_policy=SAVE_POLICY)


def register(root, prepared_sha, preview_sha):
    prepared, _, installed, reference = load_prepared(root, prepared_sha)
    value, receipt = load_preview(root, preview_sha, prepared, prepared_sha, installed, reference)
    record = registration_record(prepared, value, prepared_sha, preview_sha)
    require(all(not (root / name).exists() and not (root / name).is_symlink()
                for name in ("registration.json", "public.json")), "Registration output already exists")
    registration_sha = digest(canonical(record))
    write_json(root / "public.json", public_index(prepared, value, receipt, registration_sha))
    return write_json(root / "registration.json", record)


def load_registration(root, expected_sha256):
    """Reverify a one-shot registration immediately before an independently authorized submission."""
    private_path(root)
    record = owned_json(root, "registration.json", expected_sha256)
    require(record.get("schema") == REGISTERED, "Unexpected registration schema")
    prepared_sha, preview_sha = record["prepared_sha256"], record["preview_receipt_sha256"]
    prepared, bound, installed, reference = load_prepared(root, prepared_sha)
    preview, receipt = load_preview(root, preview_sha, prepared, prepared_sha, installed, reference)
    require(record == registration_record(prepared, preview, prepared_sha, preview_sha)
            and owned_json(root, "public.json", None) == public_index(prepared, preview, receipt, expected_sha256),
            "Registration or public projection differs from its sealed source")
    spec = prepared["deployment"]
    check_bytecode_roots(root, spec, created=True, expected=prepared["bytecode_prefixes"])
    check_server_cwd(root, prepared["server"], prepared["server_cwd"])
    verify_python_context(spec, bytecode_roots(root, spec)["client"])
    return dict(registration=record, prepared=prepared, request=bound["screen-request.json"],
                preview=preview, server=prepared["server"], input_hashes=installed["input_hashes"],
                snapshot_hashes=installed["snapshot_hashes"])


def main():
    if sys.argv[1:] == ["_installed-probe"]:
        print(canonical(installed_probe(json.load(sys.stdin))).decode(), end="")
        return
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("wing", choices=("b06", "b19"))
    prepare_parser.add_argument("configuration", choices=CONFIGURATIONS)
    prepare_parser.add_argument("root", type=Path)
    prepare_parser.add_argument("--deployment", type=Path, required=True)
    prepare_parser.add_argument("--expected-deployment-sha256", required=True)
    for name in ("storage-budget", "backing-receipt"):
        prepare_parser.add_argument("--" + name, type=Path, required=True)
        prepare_parser.add_argument("--expected-" + name + "-sha256", required=True)
    prepare_parser.add_argument("--time-limit-s", type=float, required=True)
    prepare_parser.add_argument("--client-timeout-s", type=float, required=True)
    prepare_parser.add_argument("--git", default="git.exe")
    inventory = sub.add_parser("inventory")
    inventory.add_argument("root", type=Path)
    inventory.add_argument("--deployment", type=Path, required=True)
    for name in ("preview", "register"):
        child = sub.add_parser(name)
        child.add_argument("root", type=Path)
        child.add_argument("--expected-prepared-sha256", required=True)
        if name == "register":
            child.add_argument("--expected-preview-sha256", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.command == "prepare":
            print(prepare(args))
        elif args.command == "inventory":
            private_path(args.root)
            check_compute()
            filesystem(args.root)
            spec = read_json(args.deployment, exact=True)
            verify_deployment(spec)
            verify_python_context(spec, Path(spec["client_bytecode_root"]))
            server = server_spec(args.root, spec, D1)
            server["cwd"] = str(args.root)
            output = runtime_report(spec, server)
            verify_python_context(spec, Path(spec["client_bytecode_root"]))
            print(canonical({name: output[name] for name in ("runtime_sha256", "loader_sha256")}).decode(), end="")
        elif args.command == "preview":
            seal_prepared = args.expected_prepared_sha256
            prepared, bound, _, _ = load_prepared(args.root, seal_prepared)
            require(not any((args.root / name).exists() or (args.root / name).is_symlink() for name in CAPTURE),
                    "Preview output exists. Retain the original attempt")
            print(asyncio.run(mcp_preview(args.root, prepared, bound["preview-request.json"], seal_prepared)))
        else:
            print(register(args.root, args.expected_prepared_sha256, args.expected_preview_sha256))
    except PreflightError as error:
        parser.exit(1, f"Stock preflight rejected: {error}\n")
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RuntimeError,
            ExceptionGroup, subprocess.SubprocessError) as error:
        parser.exit(1, f"Stock preflight failed: {type(error).__name__}. Retain private logs and output.\n")


if __name__ == "__main__":
    main()
