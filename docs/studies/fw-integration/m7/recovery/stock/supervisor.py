"""Supervise one study-only stock submission or one approved saved-reader job."""

import argparse
from contextlib import contextmanager
import ctypes
import errno
from importlib.util import module_from_spec, spec_from_file_location
import json
from math import isfinite
import os
from pathlib import Path, PurePosixPath
import platform
import re
import select
import shutil
import signal
import socket
import stat
import subprocess
import sys
from threading import Event
from time import monotonic_ns, sleep, time_ns
from types import ModuleType, SimpleNamespace


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[5]
CONTROLLER_REV = "fa703c1944fc811a440f6ca488b52902dc5bc0e9"
CONTROLLER_SHA = "77b5f6d828de687138a4f37643c4a15aa6ce4f636c7ca0af26e9b27a25ee248c"
M9_REV = "13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53"
MONITOR_PATH = "docs/studies/fw-integration/m9/resources/sample.py"
MONITOR_SHA = "b1f972e15e97c276c98fdc8da5930faf1da04cebea3ba3055621bc55ea36af77"
TREE_READER_SHA = "0d75f13402f05d4be1e459e52577ca4a8dabd1bc8a567d56f3581cba6c872ff2"
MCP_READER_SHA = "27569adb4caa98a6d343da0e02b49989e1fbe8f30caab76f66968b8ef3c31d37"
MCP_PROTOCOL = "fw-m7-stock-mcp-read-protocol-v1"
UI_ENVIRONMENT = "fw-m7-stock-ui-environment-v1"
UI_RUNTIME_FIELDS = ("schema", "python_sha256", "playwright_version", "playwright_package_sha256",
                     "cfd_package_sha256", "playwright_origin", "cfd_origin", "chromium", "chromium_sha256")
MCP_HANDSHAKE = {"initialize.json": "initialize_sha256", "server-tools.json": "server_tools_sha256"}
MCP_TRANSCRIPT = {"public.json", "server.stderr", "server-start.json", "client.jsonl", "server.jsonl", "wire-clocks.jsonl"}
PLAN = "fw-m7-stock-supervisor-plan-v1"
REPORT = "fw-m7-stock-supervisor-result-v1"
TRUSTED_PROFILE = "trusted-development"
TASKSET_POLICY = "inherited-taskset-seccomp-v1"
OBSERVER_ADMISSION = "fw-m7-stock-observer-admission-v1"
OBSERVER_WATCH = "fw-m7-stock-observer-watch-v1"
OBSERVER_CLOSURE = "fw-m7-stock-observer-closure-v1"
UNIT_NAME = re.compile(r"fw-m7-stock-[0-9a-f]{32}[.]service")
INVOCATION_ID = re.compile(r"[0-9a-f]{32}")
MIB = 2**20
NS = 10**9
WATCH_MAX_AGE_NS = 6 * NS
OBSERVER_ADDRESS_CAP = 128 * MIB
OBSERVER_HOST_RESERVE = 2 * OBSERVER_ADDRESS_CAP
MEMORY = 12288 * MIB
CPUS = list(range(8))
LIMIT_EVENTS = ("max", "oom", "oom_kill", "oom_group_kill")
READER_NAMES = {"tree-capture": "verify_tree.py", "tree-recheck": "verify_tree.py",
                "plane-ui": "ui_readback.py", "mcp-reader": "mcp_readback.py"}


class SupervisorError(ValueError):
    """Fail an operator or live admission without taking ownership of the holder."""


def must(test, reason):
    if not test:
        raise SupervisorError(reason)


def module_file(name, path):
    spec = spec_from_file_location(name, path)
    value = module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


preflight = module_file("stock_supervisor_preflight", HERE / "preflight.py")


def reviewed_git_blob(git, common, revision, path, expected):
    args = (str(git),) if common is None else (str(git), f"--git-dir={common}")
    raw = subprocess.check_output((*args, "show", f"{revision}:{path}"), cwd=REPO, timeout=30)
    must(preflight.digest(raw) == expected, "Reviewed Git helper digest differs")
    return raw


def load_monitor(git, common=None):
    raw = reviewed_git_blob(git, common, M9_REV, MONITOR_PATH, MONITOR_SHA)
    module = ModuleType("stock_pinned_monitor")
    sys.modules[module.__name__] = module
    exec(compile(raw, MONITOR_PATH, "exec"), module.__dict__)
    return module


def load_linux_holder(controller, git, common):
    raw = reviewed_git_blob(git, common, controller.HOLDER_REVISION, controller.HOLDER_PATH, controller.HOLDER_SHA256)
    module = ModuleType("stock_pinned_linux_holder")
    module.__file__ = str(REPO / controller.HOLDER_PATH)
    exec(compile(raw, module.__file__, "exec"), module.__dict__)

    def read_common(args, *, cwd, text):
        must(tuple(args) == (str(git), "rev-parse", "--path-format=absolute", "--git-common-dir")
             and Path(cwd) == REPO and text is True, "Unexpected holder helper command in Linux-only mode")
        value = subprocess.check_output((str(git), f"--git-dir={common}", *args[1:]),
                                        cwd=REPO, text=True, timeout=30)
        must(Path(value.strip()) == common and common.resolve(strict=True) == common,
             "Linux Git did not resolve the reviewed common directory")
        return value

    # The pinned helper's process/UTC/path validation stays intact. Only Git lookup is adapted.
    module.subprocess = SimpleNamespace(check_output=read_common)
    return module


def load_controller():
    path = HERE / "controller.py"
    raw = path.read_bytes()
    must(preflight.digest(raw) == CONTROLLER_SHA, "Stock controller differs from the reviewed revision")
    module = ModuleType("stock_pinned_controller")
    module.__file__ = str(path)
    exec(compile(raw, module.__file__, "exec"), module.__dict__)
    return module


def clocks():
    return {"at_ns": monotonic_ns(), "utc_ns": time_ns()}


class Window:
    def __init__(self, stopped, duration):
        self.stopped, self.deadline = stopped, monotonic_ns() + int(duration * NS)
        self.reason = None

    def observe(self):
        if self.reason is None:
            if self.stopped.is_set():
                self.reason = "operator_stop"
            elif monotonic_ns() > self.deadline:
                self.reason = "approved_window_expired"
        return self.reason

    def check(self):
        if reason := self.observe():
            raise SupervisorError(reason)


def event(stream, name, **fields):
    stream.write(preflight.canonical({"event": name, **clocks(), **fields}))
    stream.flush()


def real_directory(path):
    return path.is_absolute() and path.resolve(strict=True) == path and path.is_dir()


def numeric(value, minimum, maximum):
    return type(value) in (int, float) and isfinite(value) and minimum <= value <= maximum


def early_ui_probe(post):
    return (post["kind"] == "plane-ui" and "ui_environment" in post["inputs"]
            and post["submission_supervisor"] is None)


def validate_plan(value, *, probe_only=False, trusted_development=False):
    fields = ("schema", "mode", "arm_root", "registration_sha256", "holder", "cgroup", "limits", "postcheck")
    must(isinstance(value, dict) and ("trusted_development" in value) == trusted_development,
         "Trusted development requires both the sealed profile and explicit CLI opt-in")
    if trusted_development:
        fields += ("trusted_development",)
    preflight.require_keys(value, fields, "Unexpected supervisor plan fields")
    must(value["schema"] == PLAN and value["mode"] in {"submit", "postcheck"}
         and preflight.seal(value["registration_sha256"]) and Path(value["arm_root"]).is_absolute(),
         "Unreviewed supervisor plan, mode or arm")
    group = value["cgroup"]
    preflight.require_keys(group, ("path", "memory_max_bytes", "swap_max_bytes", "cpu_affinity"),
                           "Unexpected cgroup scope fields")
    path = PurePosixPath(group["path"])
    must(path.is_absolute() and path.as_posix() == group["path"] and path != PurePosixPath("/")
         and ".." not in path.parts and type(group["memory_max_bytes"]) is int and group["memory_max_bytes"] == MEMORY
         and type(group["swap_max_bytes"]) is int and group["swap_max_bytes"] == 0
         and group["cpu_affinity"] == CPUS and all(type(cpu) is int for cpu in group["cpu_affinity"]),
         "Require the private reviewed non-root 12 GiB cgroup with zero swap and CPUs 0–7")
    if trusted_development:
        profile = value["trusted_development"]
        profile_fields = ("unit", "invocation_id", "cgroup_device", "cgroup_inode", "observer_dir", "admission_sha256")
        if "affinity_policy" in profile:
            profile_fields += ("affinity_policy", "affinity_launcher_sha256", "affinity_guard_sha256")
            must(profile["affinity_policy"] == TASKSET_POLICY and all(preflight.seal(profile.get(key))
                 for key in ("affinity_launcher_sha256", "affinity_guard_sha256")),
                 "Unknown affinity policy or missing exact affinity launcher and guard digests")
        preflight.require_keys(profile, profile_fields, "Unexpected trusted development fields")
        must(UNIT_NAME.fullmatch(profile["unit"]) and INVOCATION_ID.fullmatch(profile["invocation_id"])
             and profile["invocation_id"] != "0" * 32 and path.name == profile["unit"]
             and all(preflight.positive_int(profile[key]) for key in ("cgroup_device", "cgroup_inode"))
             and Path(profile["observer_dir"]).is_absolute() and preflight.seal(profile["admission_sha256"]),
             "Trusted profile requires a fresh bound systemd user service and reviewed observer admission")
    holder = value["holder"]
    preflight.require_keys(holder, ("path", "owner", "host", "pid", "start_ticks", "start_utc"),
                           "Unexpected reservation identity")
    must(Path(holder["path"]).is_absolute() and holder["host"] == socket.gethostname()
         and isinstance(holder["owner"], str) and bool(holder["owner"])
         and isinstance(holder["start_utc"], str)
         and type(holder["pid"]) is int and holder["pid"] > 1
         and type(holder["start_ticks"]) is int and holder["start_ticks"] > 0,
         "Wrong reservation owner, host or live identity")
    limits = value["limits"]
    preflight.require_keys(limits, ("startup_s", "hard_receipt_s", "cleanup_s", "escalation_s", "window_s", "sample_s",
                                   "host_reserve_bytes", "scope_reserve_bytes", "memory_full_avg10_max"),
                           "Unexpected supervisor resource limits")
    must(all(numeric(limits[key], .1, 5400) for key in ("startup_s", "hard_receipt_s", "cleanup_s", "escalation_s"))
         and numeric(limits["window_s"], limits["hard_receipt_s"] + limits["cleanup_s"], 14400)
         and numeric(limits["sample_s"], .05, 1)
         and type(limits["host_reserve_bytes"]) is int and limits["host_reserve_bytes"] >= 384 * MIB
         and type(limits["scope_reserve_bytes"]) is int and 0 < limits["scope_reserve_bytes"] < MEMORY
         and numeric(limits["memory_full_avg10_max"], 0, 100), "Invalid reviewed request, headroom or cleanup bounds")
    if value["mode"] == "submit":
        must(value["postcheck"] is None and not probe_only, "Solver-free probe is for a postcheck plan only")
    else:
        post = value["postcheck"]
        fields = ("kind", "controller_capture", "controller_capture_sha256", "submission_supervisor", "script",
                  "linux_git", "inputs", "exec_files", "storage_bytes", "storage_inodes")
        if isinstance(post, dict) and "allow_null_device" in post:
            must(post["allow_null_device"] is True and post.get("kind") in ("plane-ui", "mcp-reader"),
                 "Only an explicit Plane UI or MCP reader plan can allow null-device writes")
            fields += ("allow_null_device",)
        preflight.require_keys(post, fields, "Unexpected read-only command fields")
        must(post["kind"] in READER_NAMES and isinstance(post["inputs"], dict) and isinstance(post["exec_files"], dict)
             and preflight.positive_int(post["storage_bytes"]) and preflight.positive_int(post["storage_inodes"]),
             "Require a sealed typed saved-reader command and executable list")
        if early_ui_probe(post):
            must(probe_only and all(post[key] is None for key in ("controller_capture", "controller_capture_sha256"))
                 and "prior_tree_supervisor" in post["inputs"] and post["inputs"]["prior_tree_supervisor"] is None,
                 "Only a separate UI confinement probe can omit all submission, capture and tree references")
        else:
            must(preflight.seal(post["controller_capture_sha256"])
                 and isinstance(post["controller_capture"], str) and Path(post["controller_capture"]).is_absolute(),
                 "Require the reviewed controller capture and digest")
        if post["kind"] == "tree-capture":
            fields = ()
        elif post["kind"] == "tree-recheck":
            fields = ("prior_tree_supervisor",)
        elif post["kind"] == "plane-ui":
            fields = ("prior_tree_supervisor", "ui_source", "runtime")
            if "ui_environment" in post["inputs"]:
                binding = post["inputs"]["ui_environment"]
                preflight.require_keys(binding, ("path", "sha256"), "Unexpected UI environment reference")
                must(isinstance(binding["path"], str) and Path(binding["path"]).is_absolute()
                     and preflight.seal(binding["sha256"]), "Require the exact reviewed UI environment reference")
                fields += ("ui_environment",)
        else:
            fields = ("prior_tree_supervisor", "read_protocol")
        preflight.require_keys(post["inputs"], fields, "Unexpected typed reader inputs")
        roles = {"python", "elf_interpreter"}
        if post["kind"] == "plane-ui":
            roles |= {"linux_git", "playwright_node", "chromium", "chromium_crashpad"}
        preflight.require_keys(post["exec_files"], roles, "Executable inventory differs from the reviewed reader roles")



def original_registration(plan):
    arm = Path(plan["arm_root"])
    preflight.private_path(arm)
    index = preflight.owned_json(arm, "registration.json", plan["registration_sha256"])
    prepared = preflight.owned_json(arm, "prepared.json", index["prepared_sha256"])
    must(index["schema"] == preflight.REGISTERED and prepared["schema"] == preflight.PREPARED
         and index["controller_sha256"] == CONTROLLER_SHA and prepared["deployment"]["controller"]["sha256"] == CONTROLLER_SHA
         and prepared["preflight_sha256"] == preflight.checksum(HERE / "preflight.py")
         and prepared["resources"] == preflight.RESOURCES and prepared["cpu_affinity"] == CPUS
         and prepared["configuration"] in preflight.CONFIGURATIONS and prepared["save_policy"] == preflight.SAVE_POLICY,
         "Preflight registration, method, resource profile or controller pin differs")
    for filename, seal in prepared["requests"].items():
        preflight.owned_json(arm, filename, seal)
    receipt = preflight.owned_json(arm, "preview-receipt.json", index["preview_receipt_sha256"])
    preview = preflight.owned_json(arm, "preview-response.json", receipt["files"]["preview-response.json"])
    must(preview["plan_fingerprint"] == index["plan_fingerprint"] and preview["configuration"] == index["configuration"]
         and preview["plan_fingerprint_input"]["resource_policy"] == preflight.RESOURCES,
         "Registered configuration or preview resources differ")
    preflight.verify_budget(prepared, preview["work_bounds"])
    installed = preflight.owned_json(arm, "installed.json", prepared["installed"])
    must(installed["plan"] == preview, "Installed plan and captured preview differ")
    return arm, prepared, preview, installed


def linux_elf(path):
    with path.open("rb") as stream:
        return stream.read(4) == b"\x7fELF"


def linked_git_common(repo):
    pointer = repo / ".git"
    if pointer.is_dir():
        return pointer.resolve(strict=True)
    line = pointer.read_text().strip()
    must(line.startswith("gitdir: ") and "\n" not in line, "Unrecognized linked M7 Git pointer")
    location = line.removeprefix("gitdir: ").replace(chr(92), "/")
    drive = re.fullmatch(r"([A-Za-z]):/(.+)", location)
    if drive:
        location = f"/mnt/{drive[1].lower()}/{drive[2]}"
    metadata = (repo / location).resolve(strict=True)
    relative = Path((metadata / "commondir").read_text().strip())
    common = (metadata / relative).resolve(strict=True)
    must(metadata.parent.parent == common and metadata.parent.name == "worktrees"
         and common.is_dir() and common.name == ".git", "Linked M7 pointer did not bind the common Git directory")
    return common


def windows_sample(receipt):
    mount = preflight.validate_backing(receipt)
    must(os.environ.get("WSL_DISTRO_NAME") == receipt["distribution"] and real_directory(mount) and mount.is_mount(),
         "Current WSL distro or guest mounting differs from review")
    got = subprocess.check_output(("/usr/bin/findmnt", "--json", "--list", "--output", "TARGET,SOURCE,FSTYPE",
                                   "--target", str(mount)), timeout=15)
    must(json.loads(got)["filesystems"] == [{"target": str(mount), "source": receipt["guest_source"],
                                           "fstype": receipt["guest_filesystem"]}], "Wrong Windows volume mount")
    win = preflight.read_windows_backing(receipt["distribution_id"])
    must(win["distribution"] == receipt["distribution"]
         and all(isinstance(win[key], str) and win[key].casefold() == receipt[key].casefold()
                 for key in ("vhdx_windows_path", "windows_volume_path", "windows_drive"))
         and preflight.positive_int(win["free_bytes"]), "Underlying Windows VHDX/volume attribution changed")
    mount_info = mount.stat()
    free = os.statvfs(mount)
    return {**clocks(), "mount_device": mount_info.st_dev, "mount_inode": mount_info.st_ino,
            "guest_mount_free_bytes": free.f_bavail * free.f_frsize, "windows_volume_free_bytes": win["free_bytes"]}


class Disk:
    def __init__(self, arm, output, prepared, postcheck):
        self.arm, self.output = arm, output
        self.storage = prepared["storage"]
        self.mount = preflight.validate_backing(self.storage["backing_receipt"])
        fs = self.storage["filesystem"]
        must(preflight.filesystem(arm) == preflight.filesystem(output) == preflight.filesystem(Path("/")) == fs,
             "Arm and supervisor outputs must share the reviewed WSL root ext4 device")
        self.device = fs["device"]
        components = self.storage["budget"]["components"]
        self.live_bytes = components["host_reserve"]["bytes"] + components["archive"]["bytes"]
        self.live_inodes = components["host_reserve"]["inodes"] + components["archive"]["inodes"]
        if postcheck is None:
            self.initial_floors = {key: self.storage[key] for key in
                                   ("min_free_bytes", "min_free_inodes", "min_backing_free_bytes")}
        else:
            aggregate = self.live_bytes + postcheck["storage_bytes"]
            self.initial_floors = dict(min_free_bytes=aggregate, min_backing_free_bytes=aggregate,
                                       min_free_inodes=self.live_inodes + postcheck["storage_inodes"])
        self.backing = None

    def windows(self, *, initial):
        seen = windows_sample(self.storage["backing_receipt"])
        seen["binding_sha256"] = self.storage["backing_receipt_sha256"]
        threshold = self.initial_floors["min_backing_free_bytes"] if initial else self.live_bytes
        must(min(seen["guest_mount_free_bytes"], seen["windows_volume_free_bytes"]) >= threshold,
             "Confirmed Windows backing free space is below the reviewed floor")
        self.backing = seen
        return seen

    def review_guest_backing(self):
        mount = self.mount.stat()
        receipt = self.storage["backing_receipt"]
        must(self.mount.is_mount() and os.environ.get("WSL_DISTRO_NAME") == receipt["distribution"],
             "Live mounted drive differs from the registered backing")
        raw = subprocess.check_output(("/usr/bin/findmnt", "--json", "--list", "--output", "TARGET,SOURCE,FSTYPE",
                                       "--target", str(self.mount)), timeout=15)
        must(json.loads(raw)["filesystems"] == [{"target": str(self.mount), "source": receipt["guest_source"],
                                                "fstype": receipt["guest_filesystem"]}],
             "Live Linux guest backing mount changed")
        return {"binding_sha256": self.storage["backing_receipt_sha256"],
                "mount_device": mount.st_dev, "mount_inode": mount.st_ino}

    def review_inherited_backing(self, seen):
        guest = self.review_guest_backing()
        must(all(seen.get(key) == value for key, value in guest.items()),
             "Live mounted drive differs from authenticated submission backing")
        self.backing = seen

    def review_probe_backing(self):
        guest = self.review_guest_backing()
        must(self.backing is None or self.backing == guest, "Guest backing mount changed during confinement probe")
        self.backing = guest
        return guest

    def sample(self, *, initial):
        for path in (self.arm, self.output):
            must(real_directory(path) and path.stat().st_dev == self.device, "Private ext4 output ownership changed")
        mount = self.mount.stat()
        must(self.backing is not None and (mount.st_dev, mount.st_ino)
             == (self.backing["mount_device"], self.backing["mount_inode"]), "Reviewed Windows mount identity changed")
        linux, guest = os.statvfs(self.arm), os.statvfs(self.mount)
        observed = dict(ext4_free_bytes=linux.f_bavail * linux.f_frsize, ext4_free_inodes=linux.f_favail,
                        windows_guest_mount_free_bytes=guest.f_bavail * guest.f_frsize)
        limit = self.initial_floors if initial else {"min_free_bytes": self.live_bytes, "min_free_inodes": self.live_inodes,
                                               "min_backing_free_bytes": self.live_bytes}
        good = (observed["ext4_free_bytes"] >= limit["min_free_bytes"]
                and observed["ext4_free_inodes"] >= limit["min_free_inodes"]
                and observed["windows_guest_mount_free_bytes"] >= limit["min_backing_free_bytes"])
        return observed | {"floors": {name: limit[name] for name in
                                      ("min_free_bytes", "min_free_inodes", "min_backing_free_bytes")}, "passes": good}


class Lease:
    def __init__(self, holder, controller, git, *, common=None):
        self.holder = holder
        self.controller = controller
        self.lock = Path(holder["path"])
        self.marker = self.lock / "owner.json"
        original = self.marker.lstat()
        must(stat.S_ISREG(original.st_mode), "Reservation marker is not a regular file")
        if common is None:
            helper = controller.load_holder(git)
        else:
            helper = load_linux_holder(controller, git, common)
        verified = helper.require_reservation(self.lock, holder["owner"], str(git))
        dev, inode, raw, pid, ticks = verified
        content = json.loads(raw)
        must((pid, ticks, content["host"], content["start_utc"]) == (
            holder["pid"], holder["start_ticks"], holder["host"], holder["start_utc"]), "Live reservation differs")
        current = self.marker.lstat()
        must(stat.S_ISREG(current.st_mode) and (current.st_dev, current.st_ino) == (original.st_dev, original.st_ino),
             "Reservation marker changed during validation")
        self.seal = (dev, inode, current.st_ino, raw)
        self.pidfd = os.pidfd_open(pid)
        self.poll = select.poll()
        self.poll.register(self.pidfd, select.POLLIN)

    def check(self):
        must(not self.poll.poll(0) and self.controller.process_identity(self.holder["pid"])["start_ticks"]
             == self.holder["start_ticks"], "Reservation holder exited or changed")
        must(self.lock.resolve(strict=True) == self.lock and self.marker.resolve(strict=True) == self.marker,
             "Reservation marker path replaced")
        info = self.lock.stat()
        with os.fdopen(os.open(self.marker, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC), "rb") as stream:
            marker = os.fstat(stream.fileno())
            must(stat.S_ISREG(marker.st_mode) and (info.st_dev, info.st_ino, marker.st_ino) == self.seal[:3]
                 and stream.read(len(self.seal[3]) + 1) == self.seal[3], "Reservation marker changed")

    def close(self):
        os.close(self.pidfd)


def member_group(pid):
    rows = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
    own = [row[3:] for row in rows if row.startswith("0::")]
    must(len(own) == 1, "Process lacks unified cgroup")
    return own[0]


def integer(path):
    value = path.read_text().strip()
    must(value.isdecimal(), "Expected a finite numeric cgroup limit or counter")
    return int(value)


def cgroup_events(path):
    counters = {}
    for line in path.read_text().splitlines():
        key, amount = line.split()
        must(key not in counters and amount.isdecimal(), "Malformed cgroup event counters")
        counters[key] = int(amount)
    must(set(("max", "oom", "oom_kill")) <= set(counters), "Missing required kernel memory-event counters")
    return counters


def own_lineage(rows, known, supervisor):
    included = {pid for pid, row in rows.items()
                if (pid, row["start_ticks"]) in known or (pid, row["start_ticks"]) == supervisor}
    for _ in rows:
        inherited = {pid for pid, row in rows.items() if row["ppid"] in included and row["ppid"] in rows
                     and rows[row["ppid"]]["start_ticks"] <= row["start_ticks"]}
        if inherited <= included:
            break
        included |= inherited
    return included


def live_process(pid):
    try:
        raw = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return (int(raw[19]), raw[0])
    except (FileNotFoundError, ProcessLookupError):
        return None


def identity_live(identity):
    return (observed := live_process(identity["pid"])) is not None and observed[0] == identity["start_ticks"] and observed[1] != "Z"


def verify_cpuset(path, policy):
    cpuset = path / "cpuset.cpus.effective"
    if policy == TASKSET_POLICY:
        try:
            cpuset.lstat()
        except FileNotFoundError:
            return
        raise SupervisorError("Inherited affinity requires an unavailable leaf cpuset controller")
    must(policy is None and cpuset.read_text().strip() == "0-7", "Kernel cpuset affinity changed")


def cpu_bandwidth(path, root=Path("/sys/fs/cgroup")):
    must(path.is_relative_to(root), "CPU quota chain is outside cgroup v2")
    nodes = list(reversed((path, *(parent for parent in path.parents if parent.is_relative_to(root)))))
    result = []
    delegated = False
    for node in nodes:
        controller = node / "cpu.max"
        try:
            quota, period = controller.read_text().split()
        except FileNotFoundError:
            must(not delegated, "Delegated CPU bandwidth evidence is missing")
            cap = None
        else:
            must(period.isdecimal() and int(period) > 0
                 and (quota == "max" or quota.isdecimal() and int(quota) >= len(CPUS) * int(period)),
                 "An effective CPU quota is below the registered eight slots or is unreadable")
            cap = {"quota_us": None if quota == "max" else int(quota), "period_us": int(period)}
        delegated = "cpu" in (node / "cgroup.subtree_control").read_text().split()
        result.append({"cpu_max": cap, "delegates_cpu": delegated})
    return result


def valid_cpu_bandwidth(chain, group):
    must(isinstance(chain, list) and len(chain) == len(PurePosixPath(group).parts),
         "Incomplete effective CPU quota chain")
    delegated = False
    for row in chain:
        cap = row["cpu_max"]
        must(type(row["delegates_cpu"]) is bool and (cap is not None or not delegated),
             "Delegated CPU quota omitted from evidence")
        if cap is not None:
            must(preflight.positive_int(cap["period_us"]) and (cap["quota_us"] is None
                 or preflight.positive_int(cap["quota_us"]) and cap["quota_us"] >= len(CPUS) * cap["period_us"]),
                 "Observed CPU quota is below the registered slots")
        delegated = row["delegates_cpu"]


def task_state(pid, tid):
    status = Path(f"/proc/{pid}/task/{tid}/status")
    fields = ("Tgid", "NoNewPrivs", "Seccomp", "Seccomp_filters")
    values = {}
    for line in status.read_text().splitlines():
        key, _, value = line.partition(":")
        if key in fields:
            values[key] = int(value)
    return values


def locked_threads(pid, cpus, minimum_filters, *, start_ticks=None):
    root = Path(f"/proc/{pid}/task")
    leader = live_process(pid)
    if leader is None or leader[1] == "Z" or (start_ticks is not None and leader[0] != start_ticks):
        raise ProcessLookupError
    minimum = None
    seen, vanished = 0, 0
    for tid in sorted(int(path.name) for path in root.iterdir()):
        before = live_process(tid)
        if before is None or before[1] == "Z":
            vanished += 1
            continue
        try:
            state = task_state(pid, tid)
            mask = os.sched_getaffinity(tid)
        except (FileNotFoundError, ProcessLookupError):
            vanished += 1
            continue
        after = live_process(tid)
        if after is None or after[0] != before[0] or after[1] == "Z":
            vanished += 1
            continue
        must(mask == cpus and state.get("Tgid") == pid and state.get("NoNewPrivs") == 1
             and state.get("Seccomp") == 2 and state.get("Seccomp_filters", 0) >= minimum_filters,
             "Observed live thread differs from reviewed affinity or inherited filter")
        count = state["Seccomp_filters"]
        minimum = count if minimum is None else min(minimum, count)
        seen += 1
    final = live_process(pid)
    if final is None or final[0] != leader[0] or final[1] == "Z":
        raise ProcessLookupError
    must(seen > 0, "No live thread verified for the observed process")
    return {"sampled_threads": seen, "vanished_threads": vanished, "minimum_seccomp_filters": minimum,
            "cpu_affinity": sorted(cpus)}


def valid_thread_evidence(observation, cpus, minimum_filters):
    must(observation["cpu_affinity"] == sorted(cpus) and preflight.positive_int(observation["sampled_threads"])
         and type(observation["vanished_threads"]) is int and observation["vanished_threads"] >= 0
         and preflight.positive_int(observation["minimum_seccomp_filters"])
         and observation["minimum_seccomp_filters"] >= minimum_filters,
         "Thread affinity or no-new-privileges filter evidence is invalid")


class SockFilter(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte), ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint32)]


class SockFprog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(SockFilter))]


def confirm_affinity_locked(cpus):
    must(os.sched_getaffinity(0) == cpus, "Start under the exact approved taskset CPU mask")
    try:
        os.sched_setaffinity(0, cpus)
    except OSError as error:
        must(error.errno == errno.EPERM, "The inherited filter did not return the expected affinity denial")
    else:
        raise SupervisorError("The inherited filter did not deny an affinity change")


def lock_taskset(cpus):
    """Enter the reviewed unprivileged affinity guard before starting children or threads."""
    must(sys.platform == "linux" and platform.machine() == "x86_64" and os.geteuid() != 0
         and cpus and cpus <= set(CPUS) and os.sched_getaffinity(0) == cpus
         and list(Path("/proc/self/task").iterdir()) == [Path(f"/proc/self/task/{os.getpid()}")],
         "Set the reviewed taskset mask first in the single-threaded, unprivileged x86-64 launcher")
    previous = task_state(os.getpid(), os.getpid()).get("Seccomp_filters", 0)
    # Linux seccomp_data loads the architecture at offset 4 and syscall number at offset 0.
    # Deny non-x86-64 and x32 syscalls before comparing the x86-64 sched_setaffinity number.
    return_errno, return_allow = 0x00050000, 0x7fff0000
    code = (SockFilter * 9)(
        (0x20, 0, 0, 4), (0x15, 1, 0, 0xc000003e), (0x06, 0, 0, return_errno | errno.ENOSYS),
        (0x20, 0, 0, 0), (0x45, 0, 1, 0x40000000), (0x06, 0, 0, return_errno | errno.ENOSYS),
        (0x15, 0, 1, 203), (0x06, 0, 0, return_errno | errno.EPERM), (0x06, 0, 0, return_allow))
    program = SockFprog(len(code), code)
    libc = ctypes.CDLL(None, use_errno=True)
    must(libc.prctl(38, 1, 0, 0, 0) == 0 and libc.prctl(22, 2, ctypes.byref(program), 0, 0) == 0,
         "Could not apply the no-new-privileges affinity filter")
    confirm_affinity_locked(cpus)
    return locked_threads(os.getpid(), cpus, previous + 1)


class TrustedObserver:
    affinity_policy = None

    def __init__(self, plan, supervisor, output):
        profile = plan["trusted_development"]
        root = Path(profile["observer_dir"])
        for private in (output, Path(plan["arm_root"])):
            must(not root.is_relative_to(private) and not private.is_relative_to(root),
                 "Independent observer evidence must be disjoint from arm and supervisor output")
        preflight.private_path(root)
        info = root.stat()
        must(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700
             and info.st_dev == output.stat().st_dev and preflight.filesystem(root) == preflight.filesystem(output),
             "Observer evidence requires an owned 0700 directory on the arm ext4 device")
        self.root = root
        self.pin = profile["admission_sha256"]
        self.group = plan["cgroup"]["path"]
        self.binding = preflight.owned_json(root, "admission.json", self.pin)
        expected = {key: profile[key] for key in ("unit", "invocation_id", "cgroup_device", "cgroup_inode")}
        expected.update(schema=OBSERVER_ADMISSION, group=self.group, output=str(output),
                        supervisor={"pid": supervisor.pid, "start_ticks": supervisor.start_ticks},
                        address_cap_bytes=OBSERVER_ADDRESS_CAP,
                        holder={key: plan["holder"][key] for key in ("pid", "start_ticks")})
        must(all(self.binding[key] == value for key, value in expected.items())
             and os.environ.get("INVOCATION_ID") == profile["invocation_id"],
             "Observer admission or systemd invocation differs from the reviewed scope")
        self.affinity_policy = profile.get("affinity_policy")
        must(self.affinity_policy == self.binding.get("affinity_policy"), "Observer CPU affinity policy differs from plan")
        if self.affinity_policy == TASKSET_POLICY:
            must(all(preflight.positive_int(self.binding[key])
                     for key in ("supervisor_affinity_filters", "observer_affinity_filters"))
                 and self.binding["affinity_launcher_sha256"] == profile["affinity_launcher_sha256"]
                 and self.binding["affinity_guard_sha256"] == profile["affinity_guard_sha256"] == preflight.checksum(Path(__file__)),
                 "Observed affinity launcher or filter bindings differ from plan")
            valid_cpu_bandwidth(self.binding["cpu_bandwidth"], self.group)
        self.observer = self.binding["observer"]
        self.cpu = self.binding["observer_cpu"]
        must(type(self.cpu) is int and self.cpu in CPUS, "Observer requires one CPU in the reviewed mask")
        must(all(preflight.positive_int(self.observer[key]) for key in ("pid", "start_ticks"))
             and self.observer["pid"] not in (supervisor.pid, plan["holder"]["pid"]),
             "Observer must have its own external process identity")
        self.check()

    def check(self):
        must(identity_live(self.observer) and member_group(self.observer["pid"]) != self.group
             and os.sched_getaffinity(self.observer["pid"]) == {self.cpu},
             "Independent observer exited, changed identity or affinity, or entered the scope")
        status = preflight.owned_json(self.root, "watch.json", None)
        if self.affinity_policy == TASKSET_POLICY:
            locked_threads(self.observer["pid"], {self.cpu}, self.binding["observer_affinity_filters"],
                           start_ticks=self.observer["start_ticks"])
            must(status.get("affinity_policy") == TASKSET_POLICY
                 and status.get("cpu_bandwidth") == self.binding["cpu_bandwidth"],
                 "Independent observer CPU quota or affinity evidence is missing")
        age = monotonic_ns() - status["at_ns"]
        must(status["schema"] == OBSERVER_WATCH and status["admission_sha256"] == self.pin
             and type(status["at_ns"]) is int and 0 <= age <= WATCH_MAX_AGE_NS and status["status"] == "observed",
             "Independent observer evidence is stale, mismatched or held")
        return status


class Scope:
    affinity_policy = None

    def __init__(self, plan, monitor, output=None):
        self.group = plan["cgroup"]
        self.path = Path("/sys/fs/cgroup") / self.group["path"].lstrip("/")
        self.monitor = monitor
        self.holder = plan["holder"]["pid"]
        self.supervisor = monitor.process_stat(Path("/proc"), os.getpid()).identity
        self.known = {(self.supervisor.pid, self.supervisor.start_ticks)}
        self.migrated = {}
        info = self.path.stat()
        self.inode = info.st_dev, info.st_ino
        self.trusted = None
        self.unknown = {}
        self.limit_fault = None
        if profile := plan.get("trusted_development"):
            must(os.geteuid() != 0 and output is not None
                 and self.inode == (profile["cgroup_device"], profile["cgroup_inode"]),
                 "Trusted unit inode differs or supervisor is privileged")
            self.trusted = TrustedObserver(plan, self.supervisor, output)
            self.affinity_policy = self.trusted.affinity_policy
            if self.affinity_policy == TASKSET_POLICY:
                confirm_affinity_locked(set(CPUS))
        self.validate()
        must(self.list_pids() == {self.supervisor.pid} and member_group(self.holder) != self.group["path"],
             "Start in a dedicated scope containing only this supervisor, with the holder outside it")
        self.baseline = cgroup_events(self.path / "memory.events")
        if self.trusted is not None:
            must(not any(self.baseline.get(key, 0) for key in LIMIT_EVENTS),
                 "Trusted transient scope has pre-existing memory limit or OOM events")

    def check_undelegated(self):
        parents = (self.path, *self.path.parents)
        nodes = [path / field for path in parents if path.is_relative_to("/sys/fs/cgroup")
                 for field in ("cgroup.procs", "cgroup.threads", "cgroup.subtree_control")]
        must(os.geteuid() != 0 and not os.access(self.path, os.W_OK, effective_ids=True)
             and not any(node.exists() and os.access(node, os.W_OK, effective_ids=True)
                                          for node in nodes), "Use a private undelegated scope with no writable migration controls")

    def validate_identity(self):
        info = self.path.stat()
        must(self.path.resolve(strict=True) == self.path and (info.st_dev, info.st_ino) == self.inode
             and member_group(self.supervisor.pid) == self.group["path"]
             and not any(path.is_dir() for path in self.path.iterdir()), "Own resource scope identity changed")

    def validate(self):
        self.validate_identity()
        if self.trusted is None:
            self.check_undelegated()
        else:
            self.trusted.check()
        self.validate_limits()

    def validate_limits(self):
        must(sorted(os.sched_getaffinity(0)) == CPUS
             and integer(self.path / "memory.max") == MEMORY and integer(self.path / "memory.swap.max") == 0,
             "Own resource scope limits or affinity changed")
        verify_cpuset(self.path, self.affinity_policy)
        if self.affinity_policy == TASKSET_POLICY:
            must(cpu_bandwidth(self.path) == self.trusted.binding["cpu_bandwidth"], "Effective CPU quota chain changed")
            locked_threads(self.supervisor.pid, set(CPUS), self.trusted.binding["supervisor_affinity_filters"],
                           start_ticks=self.supervisor.start_ticks)

    def list_pids(self):
        values = (self.path / "cgroup.procs").read_text().split()
        must(all(value.isdecimal() and int(value) > 1 for value in values), "Invalid cgroup membership")
        return {int(value) for value in values}

    def process(self, pid, *, cleanup):
        before = self.monitor.process_stat(Path("/proc"), pid)
        first_group = member_group(pid)
        status = (Path("/proc") / str(pid) / "status").read_text()
        after = self.monitor.process_stat(Path("/proc"), pid)
        if (before.identity != after.identity or before.parent_pid != after.parent_pid
                or first_group != self.group["path"] or member_group(pid) != self.group["path"]):
            return None
        ranges = self.monitor.cpu_ranges(status)
        if not cleanup:
            must(ranges is not None and all(0 <= start <= end <= 7 for start, end in ranges),
                 "Observed process escaped the reviewed CPU mask")
        rss = self.monitor.key_kib(status, "VmRSS")
        row = dict(pid=pid, start_ticks=before.identity.start_ticks, ppid=before.parent_pid, state=after.state,
                   rss_bytes=None if rss is None else rss * 1024, affinity=ranges)
        if self.affinity_policy == TASKSET_POLICY:
            try:
                row["thread_affinity"] = locked_threads(pid, set(CPUS), self.trusted.binding["supervisor_affinity_filters"],
                                                        start_ticks=before.identity.start_ticks)
            except SupervisorError as error:
                if not cleanup:
                    raise
                self.limit_fault = self.limit_fault or str(error)
        return row

    def escaped(self, members):
        retired = set()
        for pid, ticks in self.known:
            if pid in members or pid == self.supervisor.pid:
                continue
            try:
                before = self.monitor.process_stat(Path("/proc"), pid)
                if before.identity.start_ticks != ticks or before.state == "Z":
                    retired.add((pid, ticks))
                    continue
                group = member_group(pid)
                after = self.monitor.process_stat(Path("/proc"), pid)
                if before.identity == after.identity and after.state != "Z" and group != self.group["path"]:
                    self.migrated[(pid, ticks)] = {"pid": pid, "start_ticks": ticks, "observed_group": group}
            except (FileNotFoundError, ProcessLookupError):
                retired.add((pid, ticks))
        self.known.difference_update(retired)
        return list(self.migrated.values())

    def sample(self, *, cleanup=False):
        if cleanup:
            self.validate_identity()
            if self.trusted is not None:
                try:
                    self.validate_limits()
                except (OSError, ValueError) as error:
                    self.limit_fault = str(error) if isinstance(error, SupervisorError) else type(error).__name__
        else:
            self.validate()
        before = self.list_pids()
        rows = {}
        for pid in before:
            try:
                row = self.process(pid, cleanup=cleanup)
            except (FileNotFoundError, ProcessLookupError):
                row = None
            if row is not None:
                rows[pid] = row
        after = self.list_pids()
        rows = {pid: row for pid, row in rows.items() if pid in after}
        owned = own_lineage(rows, self.known, (self.supervisor.pid, self.supervisor.start_ticks))
        self.known.update((pid, rows[pid]["start_ticks"]) for pid in owned)
        unknown = set(rows) - owned
        if self.trusted is not None:
            self.unknown.update({(pid, rows[pid]["start_ticks"]): rows[pid] for pid in unknown})
            unknown.update(pid for pid, _ in self.unknown)
        must(self.supervisor.pid in owned and self.holder not in before | after,
             "Supervisor missing or holder inside the monitored scope")
        charge = integer(self.path / "memory.current")
        swap = integer(self.path / "memory.swap.current")
        values = cgroup_events(self.path / "memory.events")
        changes = {key: values.get(key, 0) - self.baseline.get(key, 0) for key in LIMIT_EVENTS}
        sample = dict(members=sorted(after), escaped_pids=self.escaped(after),
                      observed=[rows[pid] | {"owned": pid in owned} for pid in sorted(rows)],
                      complete=before == after == set(rows), unknown_pids=sorted(unknown),
                      memory_current_bytes=charge, memory_peak_bytes=self.monitor.number(self.path / "memory.peak"),
                      swap_current_bytes=swap, memory_event_deltas=changes,
                      aggregate_rss_bytes=sum(row["rss_bytes"] for row in rows.values())
                      if before == after == set(rows) and all(row["rss_bytes"] is not None for row in rows.values()) else None)
        if self.trusted is not None:
            sample["limit_fault"] = self.limit_fault
        if self.affinity_policy == TASKSET_POLICY:
            sample["affinity_policy"] = self.affinity_policy
            sample["cpu_bandwidth"] = self.trusted.binding["cpu_bandwidth"]
        return sample

    def signal_owned(self, pid, sig):
        if getattr(self, "trusted", None) is not None:
            return False
        self.validate_identity()
        if pid <= 1 or pid in (self.holder, self.supervisor.pid) or pid not in self.list_pids():
            return False
        try:
            first = self.monitor.process_stat(Path("/proc"), pid).identity
            if ((pid, first.start_ticks) not in self.known or (pid, first.start_ticks) in self.migrated
                    or member_group(pid) != self.group["path"]):
                return False
            handle = os.pidfd_open(pid)
            try:
                second = self.monitor.process_stat(Path("/proc"), pid).identity
                if second != first or member_group(pid) != self.group["path"] or pid not in self.list_pids():
                    return False
                signal.pidfd_send_signal(handle, sig)
                return True
            finally:
                os.close(handle)
        except (FileNotFoundError, ProcessLookupError):
            return False

    def reap(self, leader):
        # Leave the direct child's wait status to Popen before collecting adopted children.
        if leader is None or leader.poll() is None:
            return
        while True:
            try:
                pid, _ = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                return
            if not pid:
                return


def host_sample(monitor):
    proc = Path("/proc")
    free = monitor.key_kib(monitor.optional_text(proc / "meminfo"), "MemAvailable")
    pressure = monitor.pressure(proc)
    must(type(free) is int and free > 0 and pressure["memory"]["full"] is not None,
         "Linux host memory headroom or pressure unavailable")
    return dict(host_available_bytes=free * 1024, pressure=pressure)


def admission_sample(scope, disk, monitor, limits, *, initial, expected_claim_ceiling, stream, stage):
    members = scope.sample()
    fs = disk.sample(initial=initial)
    host = host_sample(monitor)
    observer_reserve = OBSERVER_HOST_RESERVE if getattr(scope, "trusted", None) is not None else 0
    row = dict(stage=stage, initial=initial, **members, **host, storage=fs, preview_claim_ceiling_bytes=expected_claim_ceiling,
               observer_host_reserve_bytes=observer_reserve, live_unused_claims_bytes=None,
               live_claim_adjusted_headroom_bytes=None)
    if stream is not None:
        event(stream, "resource_sample", **row)
    must(not members["unknown_pids"] and not members["escaped_pids"],
         "Unrelated process or migrated owned descendant observed")
    must(members.get("limit_fault") is None, "Trusted scope limits changed during cleanup")
    must(members["swap_current_bytes"] == 0 and not any(members["memory_event_deltas"].values()),
         "Cgroup swapped, hit its charge limit, or encountered an OOM event")
    must(MEMORY - members["memory_current_bytes"] >= limits["scope_reserve_bytes"]
         and host["host_available_bytes"] >= limits["host_reserve_bytes"] + observer_reserve
         + (expected_claim_ceiling if initial else 0)
         and host["pressure"]["memory"]["full"]["avg10"] <= limits["memory_full_avg10_max"]
         and fs["passes"], "Reviewed resource or headroom floor crossed")
    return row


def exact_admission(plan, controller, supervisor_id):
    limits = plan["limits"]
    entry = dict(schema=controller.ADMISSION, registration_sha256=plan["registration_sha256"],
                 holder=plan["holder"], supervisor=supervisor_id.as_dict(), cgroup=plan["cgroup"],
                 hard_receipt_timeout_s=limits["hard_receipt_s"], cleanup_timeout_s=limits["cleanup_s"])
    controller.review_admission(entry, plan["registration_sha256"])
    return entry


def send_frame(channel, payload):
    try:
        return channel is not None and channel.send(payload) == len(payload)
    except (BrokenPipeError, ConnectionResetError):
        return False


def wait_initial(scope, disk, monitor, plan, lease, leader, stream, window, ceiling):
    deadline = min(window.deadline, monotonic_ns() + int(plan["limits"]["startup_s"] * NS))
    while monotonic_ns() <= deadline:
        window.check()
        lease.check()
        must(leader.poll() is None, "Controller exited before GO")
        row = admission_sample(scope, disk, monitor, plan["limits"], initial=True, expected_claim_ceiling=ceiling,
                               stream=stream, stage="before_go")
        if (row["complete"] and set(row["members"]) == {scope.supervisor.pid, leader.pid}
                and all(item["owned"] for item in row["observed"])):
            return
        sleep(plan["limits"]["sample_s"])
    raise SupervisorError("No complete controller scope sample before the GO deadline")


def drain_scope(scope, leader, channel, *, limits, stream, reason, window):
    """Wait, then signal only proven descendants of this supervisor in its original scope."""
    stop_sent = False
    started = monotonic_ns()
    orderly = started + int(limits["cleanup_s"] * NS)
    terminate = orderly + int(limits["escalation_s"] * NS / 2)
    cooperative = getattr(scope, "trusted", None) is not None
    deadline = orderly if cooperative else orderly + int(limits["escalation_s"] * NS)
    acted = set()
    while True:
        latched = window.observe()
        if (reason or latched) and not stop_sent:
            event(stream, "stop_sent", reason=reason or latched, delivered=send_frame(channel, b"STOP\n"))
            stop_sent = True
        scope.reap(leader)
        sample = scope.sample(cleanup=True)
        left = set(sample["members"]) - {scope.supervisor.pid}
        observed = monotonic_ns()
        if not left or observed >= deadline:
            escaped = sample["escaped_pids"]
            leader_exited = leader is None or leader.poll() is not None
            success = (not left and not escaped and observed <= orderly and not acted
                       and (not cooperative or (leader_exited and sample["complete"] and not sample["unknown_pids"]
                                                and sample.get("limit_fault") is None)))
            event(stream, "cleanup_observed", verified=success, empty=not left, first_observed_ns=observed,
                  orderly_deadline_ns=orderly, escalation_deadline_ns=deadline, remaining=sorted(left),
                  leader_exited=leader_exited, observed=sample["observed"], unknown_pids=sample["unknown_pids"], escaped_pids=escaped,
                  outer_stop=window.observe())
            return success
        if not cooperative and observed >= orderly:
            sig = signal.SIGKILL if observed >= terminate else signal.SIGTERM
            for row in sample["observed"]:
                pid = row["pid"]
                key = pid, row["start_ticks"], sig
                if pid in left and row["owned"] and key not in acted and scope.signal_owned(pid, sig):
                    acted.add(key)
                    event(stream, "owned_pidfd_signal", signal=sig.name, pid=pid, start_ticks=row["start_ticks"])
        next_boundary = orderly if observed < orderly else terminate if observed < terminate else deadline
        sleep(min(limits["sample_s"], max(0., (next_boundary - monotonic_ns()) / NS)))


def reviewed_document(binding):
    path = preflight.artifact(binding)
    must(path.resolve(strict=True) == path and path.stat().st_size <= 128 * MIB, "Unsafe or oversized reviewed JSON")
    return path, preflight.read_json(path, binding["sha256"], exact=True)


def checked_capture(plan, arm, prepared, preview, installed):
    post = plan["postcheck"]
    receipt_dir = Path(post["controller_capture"])
    preflight.private_path(receipt_dir)
    capture = preflight.owned_json(receipt_dir, "capture-index.json", post["controller_capture_sha256"])
    body = capture["capture"]
    must(capture["schema"] == "fw-m7-stock-controller-capture-v1"
         and capture["registration_sha256"] == plan["registration_sha256"] and body["status"] == "completed"
         and body["cleanup_verified"] is True, "Postcheck requires the original successful registered controller receipt")
    name = "verify-tree-expected.json"
    expected_path = receipt_dir / name
    expected_sha = body["verify_tree_expected_sha256"]
    must(capture["artifacts"][name] == {"sha256": expected_sha, "bytes": expected_path.stat().st_size}
         and expected_path.stat().st_size <= 128 * MIB, "Controller capture index does not own the expected tree file")
    expected = preflight.owned_json(receipt_dir, name, expected_sha)
    run = Path(body["saved_run"])
    result = run / "result.json"
    must(expected["schema"] == "fw-m7-stock-tree-expected-v1"
         and re.fullmatch(r"fw_routine-[0-9a-f]{32}", expected["run_id"]) is not None
         and expected["design_folder"] == "flying-wing-1"
         and run == arm / "inputs/designs/flying-wing-1/runs" / expected["run_id"] and real_directory(run)
         and expected["revision"] == prepared["wing"] and expected["configuration"] == prepared["configuration"]
         and expected["configuration_fingerprint"] == preview["configuration"]["fingerprint"]
         and expected["plan_fingerprint"] == preview["plan_fingerprint"]
         and expected["model_sha256"] == prepared["model_sha256"] and expected["avl_sha256"] == preflight.AVL
         and expected["input_hashes"] == installed["input_hashes"]
         and expected["snapshot_hashes"] == installed["snapshot_hashes"]
         and body["saved_result_sha256"] == expected["result_sha256"]
         and result.resolve(strict=True) == result and result.is_file() and result.stat().st_size <= 128 * MIB,
         "Postcheck owning run, approved inputs or controller index differs")
    saved = preflight.read_json(result, expected["result_sha256"])
    must(saved["run_id"] == expected["run_id"] and saved["status"] == "completed" and saved["parent_run_id"] is None
         and saved["configuration"] == preview["configuration"]
         and saved["plan_fingerprint"] == expected["plan_fingerprint"]
         and saved["input_hashes"] == expected["input_hashes"]
         and saved["bindings"]["snapshot_hashes"] == expected["snapshot_hashes"],
         "Saved index no longer binds controller and preflight input identities")
    return dict(directory=receipt_dir, expected=expected, expected_path=expected_path, expected_sha=expected_sha,
                run=run, artifacts=capture["artifacts"])


def previous_supervision(binding, plan, kind):
    must(isinstance(binding, dict) and set(binding) in ({"path", "sha256"}, {"path", "sha256", "closure_sha256"}),
         "Unexpected prior supervisor reference")
    path, prior = reviewed_document({key: binding[key] for key in ("path", "sha256")})
    must(path.name == "supervisor-receipt.json" and prior["schema"] == REPORT
         and prior["registration_sha256"] == plan["registration_sha256"]
         and prior["mode"] == ("submit" if kind == "controller" else "postcheck")
         and prior["result"]["status"] == "completed" and prior["result"]["cleanup_verified"] is True
         and prior["result"]["controller_capture_sha256"] == plan["postcheck"]["controller_capture_sha256"],
         "Prior supervisor capture did not verify this same controller arm and reader")
    profile = prior.get("resource_profile", "strict")
    must(profile in ("strict", TRUSTED_PROFILE), "Unknown prior supervisor resource profile")
    trusted = profile == TRUSTED_PROFILE
    if not trusted:
        final_sample = prior["result"].get("final_resource_sample", {})
        must(not {"observer", "independent_closure_required"}.intersection(prior)
             and isinstance(final_sample, dict) and "independent_observer" not in final_sample,
             "Strict prior supervisor receipt contains observer evidence")
    must(("closure_sha256" in binding) == trusted, "Trusted prior supervision requires an independent closure SHA")
    prior_policy = prior["observer"].get("affinity_policy") if trusted else None
    current_policy = plan.get("trusted_development", {}).get("affinity_policy")
    must(prior_policy == current_policy, "The selected CPU affinity policy must match across submission and readers")
    if trusted:
        review_observer_closure(prior["observer"], path, binding["sha256"], binding["closure_sha256"])
    return path.parent, prior["result"]


def review_observer_closure(profile, terminal, terminal_sha, closure_sha):
    root = Path(profile["observer_dir"])
    preflight.private_path(root)
    admission_sha = profile["admission_sha256"]
    must(preflight.seal(closure_sha) and preflight.seal(terminal_sha), "Review the exact terminal and independent closure SHA")
    admission = preflight.owned_json(root, "admission.json", admission_sha)
    closed = preflight.owned_json(root, "closure.json", closure_sha)
    receipt = preflight.owned_json(terminal.parent, terminal.name, terminal_sha)
    gate = receipt["result"]["final_resource_sample"]["independent_observer"]
    identity = ("unit", "invocation_id", "cgroup_device", "cgroup_inode", "group", "supervisor", "observer")
    must(root.stat().st_dev == terminal.stat().st_dev and terminal.name == "supervisor-receipt.json"
         and closed["schema"] == OBSERVER_CLOSURE and closed["status"] == "observed_clear"
         and closed["admission_sha256"] == admission_sha and closed["terminal_path"] == str(terminal)
         and closed["terminal_sha256"] == terminal_sha and closed["processes_remaining"] == []
         and receipt["schema"] == REPORT and receipt["resource_profile"] == TRUSTED_PROFILE
         and receipt["observer"] == profile and receipt["independent_closure_required"] is True
         and receipt["result"]["status"] == "completed" and receipt["result"]["cleanup_verified"] is True
         and admission["schema"] == OBSERVER_ADMISSION and admission["output"] == str(terminal.parent)
         and admission["group"] == receipt["scope"]["path"] and all(admission[key] == closed[key] for key in identity)
         and all(admission[key] == profile[key] for key in identity[:4])
         and closed["at_ns"] >= receipt["at_ns"] >= gate["at_ns"] >= admission["at_ns"],
         "Trusted developmental receipt needs independent observer closure for the exact scope")
    policy = profile.get("affinity_policy")
    must(policy in (None, TASKSET_POLICY) and closed.get("affinity_policy") == admission.get("affinity_policy") == policy,
         "Trusted developmental closure CPU affinity policy differs from admission")
    if policy == TASKSET_POLICY:
        must(receipt.get("timing_eligible") is False
             and all(preflight.positive_int(admission[key])
                     for key in ("supervisor_affinity_filters", "observer_affinity_filters"))
             and preflight.seal(profile["affinity_launcher_sha256"])
             and admission["affinity_launcher_sha256"] == closed["affinity_launcher_sha256"] == profile["affinity_launcher_sha256"]
             and admission["affinity_guard_sha256"] == closed["affinity_guard_sha256"] == profile["affinity_guard_sha256"]
             == preflight.checksum(Path(__file__)),
             "Inherited-affinity closure lacks verified launcher, filters or timing exclusion")
        valid_cpu_bandwidth(admission["cpu_bandwidth"], admission["group"])
    evidence = closed["evidence"]
    preflight.require_keys(evidence, ("admission.json", "observations.jsonl", "watch.json"),
                           "Independent observer evidence inventory differs")
    must(evidence["admission.json"]["sha256"] == admission_sha, "Independent observer admission changed")
    for name, entry in evidence.items():
        file = root / name
        must(file.resolve(strict=True) == file and file.is_file() and file.stat().st_size <= 128 * MIB and entry ==
             {"sha256": preflight.checksum(file), "bytes": file.stat().st_size}, "Independent observer evidence changed")
    watch = preflight.owned_json(root, "watch.json", evidence["watch.json"]["sha256"])
    last = None
    gate_seen = False
    with (root / "observations.jsonl").open("rb") as stream:
        while line := stream.readline(MIB):
            row = json.loads(line)
            must(line == preflight.canonical(row) and row["schema"] == OBSERVER_WATCH
                 and row["admission_sha256"] == admission_sha and row["status"] == "observed" and row["issue"] is None
                 and row["unknown"] == [] and row["escaped"] == []
                 and 0 < row["at_ns"] - (admission if last is None else last)["at_ns"] <= WATCH_MAX_AGE_NS,
                 "Observer ledger has a gap or a held sample")
            if policy == TASKSET_POLICY:
                must(row.get("affinity_policy") == policy and row.get("cpu_bandwidth") == admission["cpu_bandwidth"]
                     and row.get("thread_affinity", {}).keys()
                     == {"observer", "scope_members"}
                     and str(admission["supervisor"]["pid"]) in row["thread_affinity"]["scope_members"],
                     "Independent inherited-affinity ledger is missing thread observations")
                valid_thread_evidence(row["thread_affinity"]["observer"], {admission["observer_cpu"]},
                                      admission["observer_affinity_filters"])
                for item in row["thread_affinity"]["scope_members"].values():
                    valid_thread_evidence(item, set(CPUS), admission["supervisor_affinity_filters"])
            gate_seen |= row == gate
            last = row
    must(gate_seen and last == watch and watch["at_ns"] <= closed["at_ns"],
         "Observer ledger does not close the sampled terminal observation")
    return closed


def prior_tree(plan, captured):
    base, prior = previous_supervision(plan["postcheck"]["inputs"]["prior_tree_supervisor"], plan, "tree-capture")
    name = "reader/tree-receipt.json"
    must(prior["reader_kind"] == "tree-capture" and prior["reader_files"][name]["bytes"] <= 128 * MIB
         and (base / name).stat().st_size == prior["reader_files"][name]["bytes"], "Prior tree receipt is not a reviewed capture")
    sha = prior["reader_files"][name]["sha256"]
    receipt = preflight.owned_json(base, name, sha)
    must(receipt["schema"] == "fw-m7-stock-tree-receipt-v1" and receipt["mode"] == "capture"
         and receipt["root"] == str(captured["run"]) and receipt["identity"] == captured["expected"],
         "Reviewed tree capture does not bind the exact controller run")
    return base / name, sha, receipt


def reader_argv(kind, target, captured, arm, post, *, prior=None, runtime=None, linux_git=None, protocol=None):
    run, capture = str(captured["run"]), str(captured["directory"])
    if kind == "tree-capture":
        return ["capture", run, "--expected", str(captured["expected_path"]), "--expected-sha256", captured["expected_sha"],
                "--receipt", str(target / "tree-receipt.json"), "--public", str(target / "public.json")]
    if kind == "tree-recheck":
        return ["recheck", run, "--prior", str(prior[0]), "--prior-sha256", prior[1],
                "--receipt", str(target / "tree-receipt.json"), "--public", str(target / "public.json")]
    binding = ["--arm-root", str(arm), "--capture-sha256", post["controller_capture_sha256"],
               "--tree-receipt", str(prior[0]), "--tree-sha256", prior[1]]
    if kind == "mcp-reader":
        return [run, capture, str(target / "mcp"), *binding, "--read-protocol", str(protocol),
                "--read-protocol-sha256", post["inputs"]["read_protocol"]["sha256"]]
    must(kind == "plane-ui", "Unreviewed reader kind")
    return [run, capture, str(target / "ui"), *binding, "--ui-source", post["inputs"]["ui_source"],
            "--runtime", str(runtime), "--runtime-sha256", post["inputs"]["runtime"]["sha256"], "--git", str(linux_git)]


def reviewed_reader_script(post):
    kind = post["kind"]
    reader = preflight.artifact(post["script"])
    must(reader == HERE / READER_NAMES[kind] and reader.resolve(strict=True) == reader,
         "Reader script path differs from its review")
    if kind.startswith("tree-"):
        must(post["script"]["sha256"] == TREE_READER_SHA, "Tree script differs from its reviewed raw bytes")
    if kind == "mcp-reader":
        must(post["script"]["sha256"] == MCP_READER_SHA, "MCP reader differs from its reviewed raw bytes")
    return reader


def reviewed_mount_helper(kind):
    if kind in {"plane-ui", "mcp-reader"}:
        return reviewed_reader_script({"kind": "tree-capture", "script": {
            "path": str(HERE / READER_NAMES["tree-capture"]), "sha256": TREE_READER_SHA,
        }})
    return None


def mcp_reader_inputs(plan, arm, prepared, captured):
    helper = preflight.artifact(prepared["deployment"]["plane_ui_driver"])
    must(helper == HERE / READER_NAMES["plane-ui"] and helper.resolve(strict=True) == helper,
         "MCP shared receipt helper path differs from registration")
    binding = plan["postcheck"]["inputs"]["read_protocol"]
    path, protocol = reviewed_document(binding)
    preflight.require_keys(protocol, ("schema", "methods", "page_rows", "raw_chunk_bytes", "max_frame_bytes",
                                      "max_requests", "rpc_timeout_s", *MCP_HANDSHAKE.values()),
                           "Unexpected MCP read protocol fields")
    pins = {field: captured["artifacts"][name]["sha256"] for name, field in MCP_HANDSHAKE.items()}
    must(protocol["schema"] == MCP_PROTOCOL
         and all(preflight.seal(pin) and protocol[field] == pin for field, pin in pins.items()),
         "MCP protocol does not bind the original initialize and tools/list")
    for name, field in MCP_HANDSHAKE.items():
        original = captured["directory"] / name
        must(original.resolve(strict=True) == original and original.is_file()
             and original.stat().st_size == captured["artifacts"][name]["bytes"] <= 128 * MIB
             and preflight.checksum(original) == pins[field], "MCP controller handshake evidence changed")
    registration = preflight.owned_json(arm, "registration.json", plan["registration_sha256"])
    captured["mcp_pins"] = dict(registration_sha256=plan["registration_sha256"],
                                prepared_sha256=registration["prepared_sha256"],
                                deployment_sha256=prepared["deployment_sha256"],
                                preview_receipt_sha256=registration["preview_receipt_sha256"],
                                **pins)
    return path


def reviewed_ui_importer(binding):
    importer = preflight.artifact(binding)
    must(importer.parts[-2:] == ("plane_ui", "optimizer_results.py") and importer.resolve(strict=True) == importer,
         "Plane UI importer must be the canonical file in its registered export")
    return importer


def separate_ui_environment(post, deployment, service_python, settings, arm, output):
    _, environment = reviewed_document(post["inputs"]["ui_environment"])
    preflight.require_keys(environment, ("schema", "python", "site_inventory_sha256", "browser_inventory_sha256"),
                           "Unexpected separate UI environment fields")
    preflight.require_keys(settings, UI_RUNTIME_FIELDS, "Unexpected separate UI runtime fields")
    must(environment["schema"] == UI_ENVIRONMENT and environment["python"] == post["exec_files"]["python"]
         and all(preflight.seal(environment[key]) for key in ("site_inventory_sha256", "browser_inventory_sha256"))
         and environment["python"]["sha256"] == deployment["python"]["sha256"],
         "Separate UI interpreter or inventory pins differ from review")
    python = preflight.artifact(environment["python"], executable=True)
    prefix, service_prefix = python.parent.parent, service_python.parent.parent
    preflight.private_path(prefix)
    browser = Path(settings["chromium"]).parent
    must(prefix != service_prefix and real_directory(browser)
         and all(not root.is_relative_to(other) and not other.is_relative_to(root)
                 for root in (prefix, browser) for other in (arm, output, service_prefix))
         and not browser.is_relative_to(prefix) and not prefix.is_relative_to(browser),
         "Separate UI venv or browser is not isolated from the service, arm and scratch")
    # CPython can inspect startup files outside site-packages before the child checks its import paths.
    bin_dir, lib = prefix / "bin", prefix / "lib"
    stdlib = lib / "python3.12"
    site = stdlib / "site-packages"
    layout = {prefix: {"bin", "lib", "pyvenv.cfg"}, bin_dir: {"python"},
              lib: {"python3.12"}, stdlib: {"site-packages"}}
    must(all(real_directory(path) and {entry.name for entry in path.iterdir()} == names for path, names in layout.items())
         and real_directory(site), "Unexpected separate UI venv startup layout")
    interpreter = service_python.resolve(strict=True)
    must(python == bin_dir / "python" and python.is_symlink() and python.readlink() == interpreter,
         "Separate UI venv must link directly to the registered interpreter")
    config = prefix / "pyvenv.cfg"
    must(config.resolve(strict=True) == config and config.is_file() and config.stat().st_size <= 65536,
         "Separate UI venv configuration is missing or unsafe")
    entries = [line.partition("=") for line in config.read_text().splitlines() if line.strip()]
    metadata = {key.strip().casefold(): value.strip() for key, _, value in entries}
    allowed = {"home", "include-system-site-packages", "implementation", "uv", "version_info"}
    must(len(entries) == len(metadata) and metadata.keys() <= allowed
         and all(separator == "=" and key.strip() == key.strip().casefold() for key, separator, _ in entries)
         and metadata.get("include-system-site-packages") == "false",
         "Separate UI venv startup configuration must use unique approved keys with system packages disabled")
    home = Path(metadata.get("home", ""))
    must(home.is_absolute() and home.resolve(strict=True) == interpreter.parent,
         "Separate UI venv does not use the registered interpreter base")
    must(all(settings[f"{name}_origin"] == str(site / name / "__init__.py") for name in ("cfd", "playwright")),
         "Separate UI dependency pins must identify the selected venv's packages")
    spec = {"python": environment["python"], "wheel": deployment["wheel"],
            "client_mcp": {"path": str(site / "mcp/__init__.py"), "sha256": deployment["client_mcp"]["sha256"]}}
    preflight.artifact(spec["client_mcp"])
    must(spec["wheel"]["sha256"] == preflight.WHEEL, "Separate UI reader requires the registered recovery wheel")
    preflight.artifact(spec["wheel"])
    preflight.verify_wheel(spec)
    inventory = preflight.isolated_inventory(spec)
    must(preflight.digest(preflight.canonical(inventory)) == environment["site_inventory_sha256"]
         and preflight.digest(preflight.canonical(preflight.folder_inventory(browser))) == environment["browser_inventory_sha256"],
         "Separate UI venv or browser bytes differ from the reviewed inventory")
    return python, spec


def capture_reader(plan, arm, prepared, preview, installed, output, linux_git):
    post, deployment = plan["postcheck"], prepared["deployment"]
    kind = post["kind"]
    reviewed_mount_helper(kind)
    early = early_ui_probe(post)
    captured = None if early else checked_capture(plan, arm, prepared, preview, installed)
    prior = None if early or kind == "tree-capture" else prior_tree(plan, captured)
    python = preflight.artifact(deployment["python"], executable=True)
    reader = reviewed_reader_script(post)
    separate = kind == "plane-ui" and "ui_environment" in post["inputs"]
    if not separate:
        must(post["exec_files"]["python"] == deployment["python"], "Reader interpreter differs from its review")
    reference = {"python": python.resolve(strict=True), "elf_interpreter": Path("/lib64/ld-linux-x86-64.so.2").resolve(strict=True)}
    runtime = protocol = ui_startup = None
    if kind == "mcp-reader":
        protocol = mcp_reader_inputs(plan, arm, prepared, captured)
    if kind == "plane-ui":
        must(post["script"] == deployment["plane_ui_driver"] and deployment["plane_ui_revision"]
             == "ab64350cd9e9277579e2417f2d2068f5659f8c9e", "Plane UI driver or revision differs from registration")
        for key in ("plane_ui_build", "plane_ui_driver"):
            preflight.artifact(deployment[key])
        importer = reviewed_ui_importer(deployment["plane_ui_importer"])
        runtime, settings = reviewed_document(post["inputs"]["runtime"])
        source = Path(post["inputs"]["ui_source"])
        must(real_directory(source) and settings["schema"] == "fw-m7-stock-ui-runtime-v1"
             and settings["python_sha256"] == deployment["python"]["sha256"]
             and post["exec_files"]["linux_git"] == post["linux_git"]
             and post["exec_files"]["chromium"] == {"path": settings["chromium"], "sha256": settings["chromium_sha256"]},
             "Plane UI runtime, Git source or Chromium pins differ from registration")
        if separate:
            must(prepared["configuration"] in (preflight.D1, preflight.D2) and prepared["model_sha256"] == preflight.MODEL,
                 "Separate UI reader requires the registered direct configuration and model")
            python, context = separate_ui_environment(post, deployment, python, settings, arm, output)
            reference["python"] = python.resolve(strict=True)
            ui_startup = {"context": context, "driver": str(reader), "runtime": settings,
                          "ui_roots": [str(source), str(importer.parent.parent)], "model": preflight.MODEL}
        chromium = Path(settings["chromium"])
        reference |= {"linux_git": linux_git.resolve(strict=True), "chromium": chromium,
                      "chromium_crashpad": chromium.with_name("chrome_crashpad_handler"),
                      "playwright_node": Path(settings["playwright_origin"]).parent / "driver/node"}
    files = {}
    for role, item in post["exec_files"].items():
        executable = preflight.artifact(item, executable=True).resolve(strict=True)
        with executable.open("rb") as stream:
            header = stream.read(4)
        must(executable == reference[role] and executable not in files
             and item["sha256"] not in {preflight.AVL, preflight.FLOW5} and header == b"\x7fELF",
             "Postcheck executable differs from its exact approved runtime role")
        files[executable] = item["sha256"]
    argv = None if early else reader_argv(kind, output / "reader", captured, arm, post, prior=prior, runtime=runtime,
                                         linux_git=linux_git, protocol=protocol)
    return python, reader, sorted(files), argv, captured, prior, ui_startup



# x86_64 Linux UAPI. ABI 3 is required to mediate file truncation as well as creation and removal.
LANDLOCK_RULESET_VERSION = 1
LANDLOCK_CREATE, LANDLOCK_ADD, LANDLOCK_RESTRICT = 444, 445, 446
LANDLOCK_PATH_BENEATH = 1
EXECUTE = 1
WRITE_FILE = 1 << 1
READ_ONLY_GUARD = ((1 << 15) - 1) & ~((1 << 2) | (1 << 3))
WRITE_GUARD = READ_ONLY_GUARD & ~EXECUTE


class Ruleset(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64)]


class PathBeneath(ctypes.Structure):
    _layout_ = "ms"  # The UAPI structure is explicitly packed and has no bitfields.
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def landlock_abi(libc):
    must(sys.platform == "linux" and platform.machine() == "x86_64", "Require Linux x86-64 Landlock support")
    abi = libc.syscall(LANDLOCK_CREATE, None, 0, LANDLOCK_RULESET_VERSION)
    must(abi >= 3, "Landlock ABI 3 executable and write restrictions are not available")
    return abi


def landlock_setup(executables, writable, *, allow_null_device=False):
    libc = ctypes.CDLL(None, use_errno=True)
    landlock_abi(libc)
    settings = Ruleset(READ_ONLY_GUARD)
    rules = libc.syscall(LANDLOCK_CREATE, ctypes.byref(settings), ctypes.sizeof(settings), 0)
    must(rules >= 0, "Could not make a Landlock postcheck ruleset")

    def add_rule(opened, access):
        binding = PathBeneath(access, opened)
        must(libc.syscall(LANDLOCK_ADD, rules, LANDLOCK_PATH_BENEATH, ctypes.byref(binding), 0) == 0,
             "Could not install an exact Landlock path rule")

    try:
        flags = os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW
        for path, access in [(path, EXECUTE) for path in executables] + [(path, WRITE_GUARD) for path in writable]:
            opened = os.open(path, flags)
            try:
                add_rule(opened, access)
            finally:
                os.close(opened)
        if allow_null_device:
            dev = os.open("/dev", flags | os.O_DIRECTORY)
            try:
                null = os.open("null", flags, dir_fd=dev)
                try:
                    info = os.fstat(null)
                    must(info.st_uid == 0 and stat.S_ISCHR(info.st_mode) and info.st_rdev == os.makedev(1, 3),
                         "Expected the root-owned /dev/null character device 1:3")
                    add_rule(null, WRITE_FILE)
                finally:
                    os.close(null)
            finally:
                os.close(dev)
        must(libc.prctl(38, 1, 0, 0, 0) == 0 and libc.syscall(LANDLOCK_RESTRICT, rules, 0) == 0,
             "Could not enforce the Landlock child restriction")
    finally:
        os.close(rules)


def become_subreaper():
    libc = ctypes.CDLL(None, use_errno=True)
    must(libc.prctl(36, 1, 0, 0, 0) == 0, "Cannot adopt orphaned descendants for cleanup")


def probe_arguments(python_args, output, writable, *, ui_startup=None, allow_null_device=False):
    denied_exe = output / "probe-unlisted-executable"
    denied_write = output / "probe-unlisted-write"
    permitted = writable / "probe-write-control"
    shutil.copyfile("/usr/bin/true", denied_exe)
    denied_exe.chmod(0o700)
    command = """
import errno
from pathlib import Path
import subprocess
import sys

def expect_denied(action):
    try:
        action()
    except OSError as error:
        if error.errno in (errno.EACCES, errno.EPERM):
            return
        raise
    raise RuntimeError('a forbidden operation succeeded')

expect_denied(lambda: subprocess.run([sys.argv[1]], check=True))
expect_denied(lambda: Path(sys.argv[2]).write_bytes(b'forbidden'))
Path(sys.argv[3]).write_bytes(b'permitted')
"""
    arguments = [str(denied_exe), str(denied_write), str(permitted)]
    if allow_null_device:
        command += """
import os
import stat

with open("/dev/null", "r+b", buffering=0, opener=lambda path, flags: os.open(path, flags | os.O_NOFOLLOW)) as null:
    info = os.fstat(null.fileno())
    if (info.st_uid != 0 or not stat.S_ISCHR(info.st_mode) or info.st_rdev != os.makedev(1, 3)
            or null.read(1) != b"" or null.write(b"\\0") != 1 or null.read(1) != b""):
        raise RuntimeError("null-device write and EOF control failed")
zero = os.stat("/dev/zero", follow_symlinks=False)
if (zero.st_uid != 0 or not stat.S_ISCHR(zero.st_mode) or zero.st_rdev != os.makedev(1, 5)
        or not zero.st_mode & stat.S_IWOTH):
    raise RuntimeError("unrelated device control is not a world-writable /dev/zero")
expect_denied(lambda: os.close(os.open("/dev/zero", os.O_WRONLY | os.O_CLOEXEC | os.O_NOFOLLOW)))
"""
    if ui_startup is not None:
        command += """
import importlib.util
import json
import runpy

checks = json.loads(sys.argv[5])
context = checks["context"]
runpy.run_path(sys.argv[4])["verify_python_context"](context, Path(sys.pycache_prefix))
ui = runpy.run_path(checks["driver"])
ui["runtime_pins"](checks["runtime"], tuple(map(Path, checks["ui_roots"])), context)
model = Path(context["client_mcp"]["path"]).parent.parent / "planeopt/__init__.py"
ui["package_origin"]("planeopt", importlib.util.find_spec("planeopt"), model)
ui["check_model"](checks["model"])
"""
        arguments += [str(HERE / "preflight.py"), json.dumps(ui_startup)]
    return python_args + ["-c", command, *arguments], denied_write, permitted


def pool_claims(saved, pool):
    """Reconcile authoritative per-job claims at the worker's saved admission points."""
    queued, active, rows = {}, {}, []
    for item in pool:
        kind = item["event"]
        if kind not in ("pool_submit", "pool_start", "pool_finish"):
            continue
        key = item["job"]
        if kind == "pool_submit":
            must(key not in queued and key not in active and preflight.positive_int(item["memory_mib"])
                 and preflight.positive_int(item["cpus"]), "Invalid or duplicate saved pool claim")
            queued[key] = (item["memory_mib"], item["cpus"])
        elif kind == "pool_start":
            must(key in queued and key not in active and preflight.positive_int(item["slot_pid"]),
                 "Unmatched saved pool admission")
            active[key] = queued.pop(key)
            accounted = item["total_accounted_memory_mib"]
            available = item["available_host_memory_mib"]
            outstanding = item["outstanding_host_memory_mib"]
            cpus = sum(cores for _, cores in active.values())
            must(len(active) <= 5 and cpus == item["reserved_cpus"] <= 8
                 and sum(mib for mib, _ in active.values()) <= item["reserved_memory_mib"] <= accounted <= 11904
                 and 0 <= outstanding <= min(item["reserved_memory_mib"], available),
                 "Saved pool aggregate or unused guest claim failed admission proof")
            rows.append(dict(job=key, slot_pid=item["slot_pid"], reserved_job_mib=active[key][0],
                             active_claims={job: {"memory_mib": mib, "cpus": cores} for job, (mib, cores) in active.items()},
                             total_accounted_mib=accounted, effective_available_memory_mib=available, unused_guest_claim_mib=outstanding,
                             effective_headroom_after_unused_mib=available-outstanding, event_at=item["at"]))
        else:
            must(key in active, "Saved pool finished a nonactive claim")
            active.pop(key)
    must(saved["status"] == "completed" and rows and not active and not queued, "Full stock pool claim ledger did not close")
    return rows


def stock_claim_receipt(output, arm, plan):
    capture = output / "controller"
    path = capture / "capture-index.json"
    must(path.resolve(strict=True) == path and path.is_file(), "Missing canonical controller capture")
    index_sha = preflight.checksum(path)
    index = preflight.owned_json(capture, "capture-index.json", index_sha)
    outcome = index["capture"]
    must(index["schema"] == "fw-m7-stock-controller-capture-v1" and outcome["status"] == "completed"
         and outcome["cleanup_verified"] is True and index["registration_sha256"] == plan["registration_sha256"],
         "Controller did not seal a complete clean receipt")
    expected = preflight.owned_json(capture, "verify-tree-expected.json", outcome["verify_tree_expected_sha256"])
    run_id = expected["run_id"]
    must(isinstance(run_id, str) and re.fullmatch(r"fw_routine-[0-9a-f]{32}", run_id)
         and expected["design_folder"] == "flying-wing-1", "Unsafe saved run identity in expected receipt")
    run = arm / "inputs/designs/flying-wing-1/runs" / run_id
    must(str(run) == outcome["saved_run"] and real_directory(run), "Saved scope claims leave their owning run")
    result = run / "result.json"
    must(result.resolve(strict=True) == result and result.is_file() and result.stat().st_size <= 128 * MIB,
         "Saved run index is not a bounded regular owned file")
    saved = preflight.read_json(result, expected["result_sha256"])
    trace = run / "scheduler.json"
    must(trace.resolve(strict=True) == trace and trace.is_file() and saved["scheduler_evidence"]["file"] == trace.name
         and trace.stat().st_size <= 128 * MIB, "Saved scheduler claims lack an owned artifact")
    scheduler = preflight.read_json(trace, saved["scheduler_evidence"]["sha256"])
    claims = pool_claims(saved, scheduler["events"]["pool"])
    path = output / "pool-claims.json"
    return dict(controller_capture_sha256=index_sha, claims_sha256=preflight.write_json(path, {
        "schema": "fw-m7-stock-posthoc-pool-claims-v1", "scheduler_sha256": saved["scheduler_evidence"]["sha256"],
        "controller_capture_sha256": index_sha, "admissions": claims,
    }), saved_admissions=len(claims))


def run_leader(launch, *, name, channel, scope, disk, monitor, lease, plan, stream, window, ceiling):
    leader = None
    reason = None
    try:
        lease.check()
        window.check()
        row = admission_sample(scope, disk, monitor, plan["limits"], initial=True, expected_claim_ceiling=ceiling,
                               stream=stream, stage=name + "_before_child")
        must(row["complete"] and row["members"] == [scope.supervisor.pid], "Scope is not clean before a new child")
        window.check()
        leader = launch()
        actor = monitor.process_stat(Path("/proc"), leader.pid)
        actor_key = (actor.identity.pid, actor.identity.start_ticks)
        observed_group = member_group(leader.pid)
        if scope.trusted is not None and actor.parent_pid == scope.supervisor.pid:
            scope.known.add(actor_key)
            if observed_group != scope.group["path"]:
                scope.migrated[actor_key] = {"pid": actor_key[0], "start_ticks": actor_key[1], "observed_group": observed_group}
                event(stream, "direct_child_migration", **scope.migrated[actor_key])
        must(observed_group == scope.group["path"] and actor.parent_pid == scope.supervisor.pid,
             "Spawned leader left the dedicated scope or process lineage")
        identity = actor.identity.as_dict()
        scope.known.add(actor_key)
        event(stream, "child_started", role=name, process=identity)
        if channel is not None:
            wait_initial(scope, disk, monitor, plan, lease, leader, stream, window, ceiling)
            lease.check()
            window.check()
            must(send_frame(channel, b"GO\n"), "Controller control channel failed before GO")
            event(stream, "go_sent", controller=identity)
        while leader.poll() is None:
            window.check()
            lease.check()
            admission_sample(scope, disk, monitor, plan["limits"], initial=False, expected_claim_ceiling=ceiling,
                             stream=stream, stage=name + "_active")
            sleep(plan["limits"]["sample_s"])
        event(stream, "child_exited", role=name, exit_code=leader.returncode)
        window.check()
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
        reason = str(error) if isinstance(error, (SupervisorError, preflight.PreflightError)) else type(error).__name__
        event(stream, "supervision_failure", role=name, reason=reason)
    finally:
        try:
            clean = drain_scope(scope, leader, channel, limits=plan["limits"], stream=stream, reason=reason, window=window)
        except (OSError, RuntimeError, ValueError) as error:
            clean = False
            event(stream, "cleanup_unverified", role=name, reason=type(error).__name__)
    code = leader.poll() if leader is not None else None
    reason = reason or window.observe()
    return dict(cleanup_verified=clean, status="completed" if code == 0 and clean and reason is None else "held",
                exit_code=code, failure=reason)


def controller_mode(plan, controller, prepared, preview, arm, output, scope, disk, monitor, lease, stream, window):
    cpus = preview["resources"]
    worker_cap = cpus["max_concurrent_reserved_mib"]
    must(type(worker_cap) is int and 0 < worker_cap <= 11904, "Nominal preview did not bind its peak worker allocation")
    limits = plan["limits"]
    must(prepared["time_limit_s"] < limits["hard_receipt_s"] < prepared["client_timeout_s"],
         "Expected service cutoff, hard receipt and transport limits in order")
    admission = exact_admission(plan, controller, scope.supervisor)
    admission_path = output / "admission.json"
    admission_sha = preflight.write_json(admission_path, admission)
    cfg = prepared["deployment"]
    prefix = preflight.bytecode_roots(arm, cfg)["client"]
    argv = [*preflight.python_entry(cfg, prefix), str(HERE / "controller.py"), str(arm), str(output / "controller"),
            "--expected-registration-sha256", plan["registration_sha256"], "--admission", str(admission_path),
            "--expected-admission-sha256", admission_sha]
    env = {key: value for key, value in os.environ.items()
           if key not in {"PYTHONPATH", "PYTHONHOME", "LD_PRELOAD", "LD_AUDIT", "LD_LIBRARY_PATH"}}
    env.update(preflight.THREADS)
    parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    try:
        with parent, child, (output / "controller-stdout.log").open("xb") as stdout, (
                output / "controller-stderr.log").open("xb") as stderr:
            def launch():
                fd = child.fileno()
                must(preflight.checksum(HERE / "controller.py") == CONTROLLER_SHA, "Controller changed before spawn")
                leader = subprocess.Popen(argv + ["--control-fd", str(fd)], cwd=REPO, env=env, pass_fds=(fd,),
                                          stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, start_new_session=True)
                child.close()
                return leader

            result = run_leader(launch, name="controller", channel=parent, scope=scope, disk=disk, monitor=monitor,
                                lease=lease, plan=plan, stream=stream, window=window, ceiling=worker_cap * MIB)
    finally:
        parent.close()
        child.close()
    if result["status"] == "completed":
        window.check()
        lease.check()
        result.update(stock_claim_receipt(output, arm, plan))
        window.check()
    return result


def mcp_receipts(base, post, captured, prior, prepared, receipt, seal):
    body = receipt(base / "mcp-readback.json")
    expected = captured["expected"]
    binding = dict(schema="fw-m7-stock-mcp-readback-v1", run_id=expected["run_id"], wing=expected["revision"],
                   configuration={"id": expected["configuration"], "fingerprint": expected["configuration_fingerprint"]},
                   result_sha256=expected["result_sha256"], model_sha256=expected["model_sha256"],
                   controller_capture_sha256=post["controller_capture_sha256"], tree_receipt_sha256=prior[1],
                   read_protocol_sha256=post["inputs"]["read_protocol"]["sha256"], driver_sha256=MCP_READER_SHA,
                   python_sha256=prepared["deployment"]["python"]["sha256"], **captured["mcp_pins"])
    preflight.require_keys(body, (*binding, "claims", "artifacts_sha256", "stdio", "started", "sealed"),
                           "Unexpected MCP reader receipt fields")
    must(all(body[key] == value for key, value in binding.items()),
         "Produced MCP receipt differs from the reviewed run, prior tree, protocol or deployment")

    stdio = body["stdio"]
    calls, server = stdio["calls"], stdio["server"]
    must(stdio["eof"] is True and stdio["independent_cleanup_receipt_required"] is True
         and type(server["exit_status"]) is int and server["exit_status"] == 0
         and type(calls) is int and 1 <= calls <= 2048
         and stdio["frames_from_client"] == calls + 3 and stdio["frames_from_server"] == calls + 2,
         "MCP reader did not report a complete, orderly local stdio session")

    public = receipt(base / "public.json")
    public_binding = dict(schema="fw-m7-stock-mcp-public-v1", wing=expected["revision"],
                          configuration=expected["configuration"], independent_cleanup_receipt_required=True)
    must(isinstance(body["claims"], dict) and not set(body["claims"]) & public_binding.keys()
         and preflight.canonical(public) == preflight.canonical(public_binding | body["claims"]),
         "Provisional MCP public projection differs from its private receipt")
    artifacts = body["artifacts_sha256"]
    required = MCP_TRANSCRIPT | MCP_HANDSHAKE.keys()
    exports = base / "exports"
    must(real_directory(exports), "MCP export directory is missing or unsafe")
    exported = {f"exports/{path.name}" for path in exports.iterdir()}
    must(isinstance(artifacts, dict) and set(artifacts) == required | exported
         and "exports/joins.json" in exported, "MCP transcript or export inventory differs from its receipt")
    for name, sha in artifacts.items():
        ceiling = post["storage_bytes"] if name in exported or name in MCP_TRANSCRIPT else 128 * MIB
        must(preflight.seal(sha) and seal(base / name, ceiling=ceiling) == sha,
             "MCP transcript or export bytes differ from the reader manifest")
    must(all(artifacts[name] == binding[field] for name, field in MCP_HANDSHAKE.items()),
         "Reopened MCP initialize or tools/list bytes differ from original controller")
    start = receipt(base / "server-start.json")
    must(preflight.positive_int(server["pid"]) and server["pid"] > 1 and preflight.positive_int(server["start_ticks"])
         and all(start[name] == server[name] for name in ("pid", "start_ticks", "started")),
         "MCP local server identity differs from its startup record")


def reader_receipts(output, plan, captured, prior, prepared):
    post, run, expected = plan["postcheck"], captured["run"], captured["expected"]
    kind = post["kind"]
    base = output / "reader"
    files = {}

    def seal(path, *, ceiling=128 * MIB):
        must(path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= ceiling,
             "Reader artifact is missing, unsafe, or exceeds its storage bound")
        pin, size = preflight.checksum(path), path.stat().st_size
        files[path.relative_to(output).as_posix()] = {"bytes": size, "sha256": pin}
        return pin

    def receipt(path):
        return preflight.read_json(path, seal(path), exact=True)

    if kind.startswith("tree-"):
        body, public = receipt(base / "tree-receipt.json"), receipt(base / "public.json")
        mode = kind.removeprefix("tree-")
        must(body["schema"] == "fw-m7-stock-tree-receipt-v1" and body["mode"] == mode
             and body["identity"] == expected and body["root"] == str(run)
             and body["inventory"]["result.json"]["sha256"] == expected["result_sha256"]
             and public["schema"] == "fw-m7-stock-tree-public-v1" and public["mode"] == mode
             and public["status"] == "verified" and public["post_receipt_flush"] == body["flushed"],
             "Produced tree receipt differs from the reviewed run or operation")
        if mode == "capture":
            must(all(body["flushed"].get(key) is True for key in ("run", "runs_parent", "design_parent"))
                 and body["flushed"]["files"] == len(body["inventory"]), "Tree capture omitted required flush proof")
        else:
            must(body["prior_receipt_sha256"] == prior[1] and body["flushed"] is None
                 and all(body[name] == prior[2][name] for name in ("inventory", "directories", "mount")),
                 "Tree recheck did not match the reviewed flushed capture")
    elif kind == "mcp-reader":
        mcp_receipts(base / "mcp", post, captured, prior, prepared, receipt, seal)
    else:
        ui = base / "ui"
        body, public = receipt(ui / "readback.json"), receipt(ui / "public.json")
        deployment = prepared["deployment"]
        must(body["schema"] == "fw-m7-stock-ui-readback-v1" and body["run_id"] == expected["run_id"]
             and body["result_sha256"] == expected["result_sha256"]
             and body["configuration"] == {"id": expected["configuration"], "fingerprint": expected["configuration_fingerprint"]}
             and body["registration_sha256"] == plan["registration_sha256"]
             and body["deployment_sha256"] == prepared["deployment_sha256"]
             and body["controller_capture_sha256"] == post["controller_capture_sha256"]
             and body["tree_receipt_sha256"] == prior[1] and body["runtime_sha256"] == post["inputs"]["runtime"]["sha256"]
             and body["plane_ui_revision"] == deployment["plane_ui_revision"]
             and body["plane_ui_artifacts"] == {key: deployment[key]["sha256"] for key in
                                                  ("plane_ui_build", "plane_ui_importer", "plane_ui_driver")}
             and body["independent_cleanup_receipt_required"] is True
             and public["schema"] == "fw-m7-stock-ui-public-v1" and public["configuration"] == expected["configuration"],
             "Produced UI receipt differs from the reviewed run, reader or deployment")
        names = {"overview", "balance", "stability", "loading", "low-speed", "flow5"}
        must(set(body["screenshots_sha256"]) == names, "UI receipt screenshot inventory differs")
        for name in names:
            must(seal(ui / f"{name}.png") == body["screenshots_sha256"][name], "UI screenshot differs from its receipt")
        seal(ui / "adapter.json")
        seal(ui / "bridge.json")
    return files


def postcheck_mode(plan, prepared, preview, installed, arm, output, scope, disk, monitor, lease, stream, window,
                   linux_git, *, probe_only):
    window.check()
    abi = landlock_abi(ctypes.CDLL(None, use_errno=True))
    bindings = capture_reader(plan, arm, prepared, preview, installed, output, linux_git)
    python, reader, executables, command, captured, prior, ui_startup = bindings
    home, scratch, destinations, bytecode = (output / name for name in ("home", "tmp", "reader", "bytecode"))
    for path in (home, scratch, destinations, bytecode):
        path.mkdir(mode=0o700)
    writable = (home, scratch, destinations)
    env = preflight.THREADS | {"PATH": "/usr/bin:/bin", "HOME": str(home), "TMPDIR": str(scratch),
                              "XDG_RUNTIME_DIR": str(scratch), "XDG_CACHE_HOME": str(home / "cache"),
                              "PYTHONSAFEPATH": "1", "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
                              "PYTHONPYCACHEPREFIX": str(bytecode), "NUMBA_CACHE_DIR": str(home / "numba"),
                              "QT_QPA_PLATFORM": "offscreen", "NO_PROXY": "127.0.0.1,localhost"}
    entry = [str(python), "-I", "-B", "-X", f"pycache_prefix={bytecode}"]
    allow_null_device = plan["postcheck"].get("allow_null_device", False)
    probe, denied, permitted = probe_arguments(entry, output, scratch, ui_startup=ui_startup,
                                               allow_null_device=allow_null_device)

    def restricted(argv, label):
        with (output / (label + "-stdout.log")).open("xb") as stdout, (
                output / (label + "-stderr.log")).open("xb") as stderr:
            def launch():
                return subprocess.Popen(argv, cwd=REPO, env=env, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                        start_new_session=True, preexec_fn=lambda: landlock_setup(
                                            executables, writable, allow_null_device=allow_null_device))

            return run_leader(launch, name=label, channel=None, scope=scope, disk=disk, monitor=monitor, lease=lease,
                              plan=plan, stream=stream, window=window, ceiling=0)

    safety = restricted(probe, "postcheck_restriction_probe")
    must(safety["status"] == "completed" and not denied.exists() and permitted.read_bytes() == b"permitted"
         and not any(bytecode.iterdir()), "Read-only postcheck executable/write denial probe failed")
    window.check()
    evidence = dict(schema="fw-m7-stock-postcheck-restriction-v1", landlock_abi=abi, prohibited_exec=True,
                    prohibited_write=True, permitted_scratch_write=True)
    if allow_null_device:
        evidence["null_device_write"] = {"major": 1, "minor": 3, "write_rule_mask": WRITE_FILE,
                                         "read_write_reopen": True, "write_discard_and_eof": True,
                                         "unrelated_device_write_open_denied": True}
    if ui_startup is not None:
        evidence.update(ui_environment_sha256=plan["postcheck"]["inputs"]["ui_environment"]["sha256"],
                        ui_isolated_startup_verified=True)
    proof = preflight.write_json(output / "restriction-proof.json", evidence)
    if probe_only:
        return safety | {"mode": "probe-only", "restriction_proof_sha256": proof}
    must(command is not None, "A confinement-only plan cannot dispatch a saved reader")
    must(capture_reader(plan, arm, prepared, preview, installed, output, linux_git) == bindings,
         "Typed reader inputs changed after the restriction probe")
    window.check()
    verified = restricted(entry + [str(reader), *command], "postcheck_reader")
    must(not any(bytecode.iterdir()), "Readback bytecode prefix did not remain empty")
    if verified["status"] == "completed":
        window.check()
        verified.update(reader_kind=plan["postcheck"]["kind"], reader_files=reader_receipts(output, plan, captured, prior, prepared),
                        controller_capture_sha256=plan["postcheck"]["controller_capture_sha256"],
                        restriction_proof_sha256=proof)
        window.check()
    return verified


@contextmanager
def stop_flag():
    flag = Event()
    def stop(_sig, _frame):
        flag.set()
    old = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield flag
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)


def verify_final_admission(scope, disk, monitor, limits, lease, window):
    window.check()
    lease.check()
    row = admission_sample(scope, disk, monitor, limits, initial=False, expected_claim_ceiling=0,
                           stream=None, stage="terminal_promotion")
    must(row["complete"] and row["members"] == [scope.supervisor.pid],
         "Unexpected process remains at final scope verification")
    lease.check()
    window.check()
    if getattr(scope, "trusted", None) is not None:
        row["independent_observer"] = scope.trusted.check()
    return {**clocks(), **row}


def supervise(plan, output, stream, window, *, probe_only, finalize):
    window.check()
    arm, prepared, preview, installed = original_registration(plan)
    if "trusted_development" in plan:
        must(prepared["configuration"] in (preflight.D1, preflight.D2)
             and preview["configuration"]["id"] == prepared["configuration"],
             "Trusted development is limited to registered D1 and D2 direct configurations")
    controller = load_controller()
    preflight.verify_python_context(prepared["deployment"], Path(prepared["deployment"]["client_bytecode_root"]))
    linux_git, common, inherited = None, None, None
    early = plan["mode"] == "postcheck" and early_ui_probe(plan["postcheck"])
    must(not early or probe_only, "A pre-submission UI plan is confinement-only")
    if plan["mode"] == "submit":
        git = prepared["git"]
        must(Path(git.replace(chr(92), "/")).name.casefold() == "git.exe",
             "Windows-linked M7 submission requires its registered Git for Windows")
    else:
        post = plan["postcheck"]
        linux_git = preflight.artifact(post["linux_git"], executable=True)
        must(linux_git.name == "git" and linux_elf(linux_git), "Postcheck requires pinned Linux Git without Windows interop")
        git = linux_git
        common = linked_git_common(REPO)
        if not early:
            _, submission = previous_supervision(post["submission_supervisor"], plan, "controller")
            inherited = submission["backing_after_children"]
    monitor = load_monitor(git, common)
    window.check()
    scope = Scope(plan, monitor, output)
    lease = Lease(plan["holder"], controller, git, common=common)
    try:
        lease.check()
        disk = Disk(arm, output, prepared, plan["postcheck"])
        event(stream, "reviewed_scope", own_identity=scope.supervisor.as_dict(), group=scope.group,
              registration_sha256=plan["registration_sha256"], m9_monitor_sha256=MONITOR_SHA,
              controller_source=CONTROLLER_REV, controller_sha256=CONTROLLER_SHA,
              resource_profile=TRUSTED_PROFILE if scope.trusted is not None else "strict",
              cgroup_device=scope.inode[0], cgroup_inode=scope.inode[1])
        window.check()
        if early:
            event(stream, "registered_guest_backing_checked", phase="initial", observation=disk.review_probe_backing())
        elif inherited is None:
            first = disk.windows(initial=True)
            event(stream, "windows_backing_verified", phase="initial", observation=first)
        else:
            disk.review_inherited_backing(inherited)
            event(stream, "windows_backing_proof_reused", phase="initial", observation=inherited)
        window.check()
        become_subreaper()
        if plan["mode"] == "submit":
            result = controller_mode(plan, controller, prepared, preview, arm, output, scope, disk, monitor,
                                     lease, stream, window)
        else:
            result = postcheck_mode(plan, prepared, preview, installed, arm, output, scope, disk, monitor, lease,
                                    stream, window, linux_git, probe_only=probe_only)
        try:
            lease.check()
            if result["cleanup_verified"]:
                window.check()
                if early:
                    event(stream, "registered_guest_backing_checked", phase="after_children",
                          observation=disk.review_probe_backing())
                elif inherited is None:
                    last_backing = disk.windows(initial=False)
                    event(stream, "windows_backing_verified", phase="after_children", observation=last_backing)
                    result["backing_after_children"] = last_backing
                else:
                    disk.review_inherited_backing(inherited)
                    event(stream, "windows_backing_proof_reused", phase="after_children", observation=inherited)
                window.check()
                last = scope.sample(cleanup=True)
                must(last["complete"] and not last["escaped_pids"] and last["members"] == [scope.supervisor.pid],
                     "Unexpected or migrated process remains at final scope verification")
                event(stream, "scope_closed", **last)
                lease.check()
            window.check()
        except (OSError, RuntimeError, TypeError, ValueError, KeyError, subprocess.SubprocessError) as error:
            reason = str(error) if isinstance(error, (SupervisorError, preflight.PreflightError)) else type(error).__name__
            event(stream, "postflight_held", reason=reason)
            result.update(status="held", postflight_failure=reason)
        def final_gate():
            return verify_final_admission(scope, disk, monitor, plan["limits"], lease, window)

        event(stream, "supervisor_postflight_finished", status=result["status"])
        return finalize(result, final_gate)
    finally:
        lease.close()


def read_plan(path, sha, probe_only, output, *, trusted_development=False):
    preflight.private_path(output, fresh=True)
    must(sys.platform == "linux" and hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"),
         "Require Linux pidfd supervision")
    plan = preflight.read_json(path, sha, exact=True)
    validate_plan(plan, probe_only=probe_only, trusted_development=trusted_development)
    arm = Path(plan["arm_root"])
    must(not arm.is_relative_to(output) and not output.is_relative_to(arm) and output.parent.stat().st_dev == arm.stat().st_dev,
         "Use a fresh disjoint private supervisor output on the arm's ext4 device")
    return plan


def seal_terminal(output, plan, plan_sha, result, window, *, final_gate=None):
    def latest():
        reason = window.observe()
        if reason is not None and result["status"] == "completed":
            return {**result, "status": "held", "failure": reason}
        return result

    files = {path.name: {"sha256": preflight.checksum(path), "bytes": path.stat().st_size}
             for path in sorted(output.iterdir()) if path.is_file() and not path.is_symlink()}
    if latest()["status"] == "completed":
        try:
            must(final_gate is not None, "Missing immediate pre-promotion resource sample")
            resource = final_gate()
            result = {**result, "final_resource_sample": resource}
        except (OSError, RuntimeError, TypeError, ValueError, KeyError, subprocess.SubprocessError) as error:
            reason = str(error) if isinstance(error, (SupervisorError, preflight.PreflightError)) else type(error).__name__
            result = {**result, "status": "held", "final_admission_failure": reason}
    current = latest()
    receipt = dict(schema=REPORT, plan_sha256=plan_sha, registration_sha256=plan["registration_sha256"],
                   mode=plan["mode"], scope=plan["cgroup"], result=current, files=files,
                   live_claim_adjusted_proof=False, approved_deadline_ns=window.deadline, **clocks())
    if profile := plan.get("trusted_development"):
        receipt.update(resource_profile=TRUSTED_PROFILE, observer=profile, independent_closure_required=True)
        if profile.get("affinity_policy") == TASKSET_POLICY:
            receipt["timing_eligible"] = False
    staged = output / ".supervisor-receipt.pending"
    terminal = output / "supervisor-receipt.json"
    sha = preflight.write_json(staged, receipt)
    if latest() != current:
        current = latest()
        receipt.update(result=current)
        staged.write_bytes(preflight.canonical(receipt))
        sha = preflight.checksum(staged)
    os.link(staged, terminal)
    staged.unlink()
    if latest() != current:
        # The printed terminal digest is the admission signal. Demote the owned receipt
        # if stop/deadline crossed even during its short atomic publication.
        current = latest()
        receipt.update(result=current)
        sha = preflight.write_json(staged, receipt)
        os.replace(staged, terminal)
    return current["status"], sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--expected-plan-sha256", required=True)
    parser.add_argument("--probe-only", action="store_true")
    parser.add_argument("--trusted-development", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        plan = read_plan(args.plan, args.expected_plan_sha256, args.probe_only, args.output,
                         trusted_development=args.trusted_development)
        args.output.mkdir(mode=0o700)
        preflight.write_json(args.output / "operator-plan.json", plan)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as error:
        parser.exit(1, f"Stock supervisor setup rejected ({type(error).__name__}).\n")
    with stop_flag() as stopped:
        window = Window(stopped, plan["limits"]["window_s"])
        with (args.output / "supervision.jsonl").open("xb") as stream:
            try:
                status, sha = supervise(
                    plan, args.output, stream, window, probe_only=args.probe_only,
                    finalize=lambda result, gate: seal_terminal(args.output, plan, args.expected_plan_sha256,
                                                                 result, window, final_gate=gate),
                )
            except (OSError, RuntimeError, TypeError, ValueError, KeyError, subprocess.SubprocessError) as error:
                reason = str(error) if isinstance(error, (SupervisorError, preflight.PreflightError)) else type(error).__name__
                event(stream, "supervision_held", reason=reason)
                status, sha = seal_terminal(args.output, plan, args.expected_plan_sha256,
                                             dict(status="held", failure=reason), window)
    print(sha)
    return 0 if status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
