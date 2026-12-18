"""Pure study verifier. Inputs are approved expectations and retained observations."""

from collections import deque
import hashlib
import json
from pathlib import PurePosixPath
import posixpath
import re
import stat
import struct


GATES = ("initial", "pre_dispatch", "post_wait", "closure")
MAGIC = b"glibc-ld.so.cache1.1"
WRAPPERS = ("/usr/bin/systemd-run", "/usr/bin/taskset", "/usr/bin/timeout", "/usr/bin/env")
BUILD_LIMITS = ("MemoryAccounting=yes", "MemoryMax=7516192768", "MemorySwapMax=0",
                "CPUQuota=100%", "TasksMax=8", "Delegate=no")
BUILD_SOURCE_SHA256 = "7a5d3f1115bc1fede07b624a27a4a208ff6e699dd4ee358f3485890486df7bdf"


class EvidenceError(ValueError):
    """The supplied records cannot establish the requested checks."""


def require(ok, message):
    if not ok:
        raise EvidenceError(message)


def keys(row, names, name):
    require(type(row) is dict and set(row) == set(names.split()), f"invalid {name} fields")


def scalar(value, low=0):
    return type(value) is int and value >= low


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    return hashlib.sha256(raw).hexdigest()


def is_sha(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def absolute(value):
    return (type(value) is str and value.startswith("/") and not value.startswith("//")
            and not {"..", "."}.intersection(PurePosixPath(value).parts)
            and str(PurePosixPath(value)) == value and "\x00" not in value)


def unique(rows, name):
    require(type(rows) is list and len(rows) == len({digest(row) for row in rows}), f"repeated {name}")


def stamp(row, kind):
    require(type(row) is list and len(row) == 9 and all(scalar(v) for v in row) and scalar(row[1], 1)
            and scalar(row[5], 1) and kind(row[2]), "invalid recorded file stamp")


def decode_scoped_cache(raw, names):
    """Decode ordered scoped rows from a bounded little-endian glibc v1.1 image."""
    require(type(raw) is bytes and 48 <= len(raw) <= 4 * 1024**2 and raw.startswith(MAGIC),
            "invalid bounded cache image")
    require(0 < len(names) <= 128 and all(type(name) is str and re.fullmatch(r"[A-Za-z0-9_.+-]{1,90}", name)
                                           for name in names), "invalid scoped library names")
    count, length = struct.unpack_from("<II", raw, 20)
    start = 48 + 24 * count
    end = start + length
    require(count <= 16384 and start <= end <= len(raw), "invalid cache table extent")

    def text(offs):
        require(start <= offs < end, "invalid cache string offset")
        stop = raw.find(b"\0", offs, end)
        require(stop > offs, "invalid cache string terminator")
        return raw[offs:stop].decode("ascii")

    result = {name: [] for name in sorted(names)}
    for index in range(count):
        flags, key, value, version, hwcap = struct.unpack_from("<IIIIQ", raw, 48 + 24 * index)
        name = text(key)
        if name in result:
            path = text(value)
            require(absolute(path), "noncanonical mapping path")
            result[name].append({"path": path, "flags": flags, "version": version, "hwcap": hwcap})
    require(sum(map(len, result.values())) <= 1024, "too many scoped cache rows")
    for rows in result.values():
        require(len(rows) == len({row["path"] for row in rows}), "repeated or conflicting scoped cache path")
    return result


def scope(row):
    boot, namespaces, mounts = row["boot_id"], row["namespaces"], row["mounts"]
    require(type(boot) is str and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot),
            "invalid original boot ID")
    keys(namespaces, "mnt pid user", "namespace")
    for name, value in namespaces.items():
        require(type(value) is str and re.fullmatch(rf"{name}:\[[1-9][0-9]*\]", value), "invalid namespace identity")
    unique(mounts, "mount record")
    seen_id, seen_target = set(), set()
    for mount in mounts:
        keys(mount, "mount_id parent_id device root target filesystem source", "mount")
        ident, target = mount["mount_id"], mount["target"]
        require(scalar(ident, 1) and scalar(mount["parent_id"], 1) and scalar(mount["device"])
                and absolute(target) and absolute(mount["root"])
                and all(type(mount[key]) is str and mount[key] for key in ("filesystem", "source"))
                and ident not in seen_id and target not in seen_target, "invalid or conflicting mount identity")
        seen_id.add(ident)
        seen_target.add(target)
    require(0 < len(mounts) <= 128, "missing or excessive relevant mounts")
    return {"boot_id": boot, "namespaces": namespaces, "mounts": mounts}


def covering(path, mounts):
    candidates = [mount for mount in mounts if path == mount["target"] or path.startswith(mount["target"].rstrip("/") + "/")]
    require(candidates, "missing covering mount")
    return max(candidates, key=lambda item: len(item["target"]))


def mounted(path, mount_id, current_stamp, mounts):
    require(absolute(path) and scalar(mount_id, 1), "missing path or mount identity")
    mount = covering(path, mounts)
    require(mount["mount_id"] == mount_id and current_stamp[0] == mount["device"], "file is outside its approved mount")


def file_identity(row, mounts):
    keys(row, "canonical mount_id stamp links", "file identity")
    stamp(row["stamp"], stat.S_ISREG)
    mounted(row["canonical"], row["mount_id"], row["stamp"], mounts)
    require(type(row["links"]) is list and len(row["links"]) <= 8, "invalid file link chain")
    seen = set()
    for link in row["links"]:
        keys(link, "path target mount_id stamp", "link")
        stamp(link["stamp"], stat.S_ISLNK)
        mounted(link["path"], link["mount_id"], link["stamp"], mounts)
        require(type(link["target"]) is str and link["target"] and "\x00" not in link["target"]
                and link["path"] not in seen, "repeated or invalid link chain")
        seen.add(link["path"])


def expected_file(row, mounts):
    keys(row, "path identity sha256", "approved file")
    require(absolute(row["path"]) and is_sha(row["sha256"]), "missing requested file path or SHA")
    file_identity(row["identity"], mounts)


def stable_read(expected, read, mounts):
    """Check a path/open-handle bracket attestation without touching the filesystem."""
    keys(read, "path path_before path_after handle_before handle_after size sha256", "read")
    identity = expected["identity"]
    require(read["path"] == expected["path"] and scalar(read["size"]) and read["size"] == identity["stamp"][6]
            and read["sha256"] == expected["sha256"], "read does not bind the approved path or bytes")
    for name in ("path_before", "path_after"):
        actual = read[name]
        file_identity(actual, mounts)
        require(actual == identity, "path identity changed across read")
    tokens = []
    for name in ("handle_before", "handle_after"):
        handle = read[name]
        keys(handle, "token canonical mount_id stamp", "retained handle")
        stamp(handle["stamp"], stat.S_ISREG)
        mounted(handle["canonical"], handle["mount_id"], handle["stamp"], mounts)
        require(type(handle["token"]) is str and handle["token"] and all(handle[key] == identity[key]
                for key in ("canonical", "mount_id", "stamp")), "open-file identity changed across read")
        tokens.append(handle["token"])
    require(tokens[0] == tokens[1], "read records do not use the same retained handle")


def measured_files(rows, name):
    require(type(rows) is dict and rows, f"missing {name} evidence")
    for row in rows.values():
        keys(row, "path sha256", name)
        require(absolute(row["path"]) and is_sha(row["sha256"]), f"invalid {name} identity")


def reject_excluded(path, aliases):
    require(not any(path == alias or path.startswith(alias + "/") for alias in aliases),
            "lookup enters an untraversed alias")


def resolve_lookup(requested, aliases, nodes, *, recorded_links=None):
    """Resolve known links before interpreting a following dot or dot-dot."""
    reject_excluded(requested, aliases)
    pending = deque(PurePosixPath(requested).parts[1:])
    resolved = []
    steps = iter(recorded_links) if recorded_links is not None else None
    next_link = next(steps, None) if steps is not None else None
    traversals = 0
    while pending:
        part = pending.popleft()
        if part == ".":
            continue
        if part == "..":
            if resolved:
                resolved.pop()
            continue
        path = "/" + "/".join((*resolved, part))
        reject_excluded(path, aliases)
        node = nodes.get(path)
        if node and node[0] == "file" and pending:
            require(steps is None, "selected lookup passes through a regular file")
            return None
        if node is None or node[0] != "link":
            resolved.append(part)
            continue
        target = node[2]
        if steps is None and not pending:
            return path  # An existing link itself contradicts a negative lookup at that name.
        if steps is not None:
            require(next_link is not None and next_link["path"] == path and next_link["target"] == target,
                    "selected lookup contains an unrecorded or out-of-order link traversal")
            next_link = next(steps, None)
        traversals += 1
        require(traversals <= 40 and "\x00" not in target, "lookup cannot resolve its known link chain")
        if target.startswith("/"):
            resolved.clear()
        parts = [component for component in target.split("/") if component]
        if target.endswith("/"):
            parts.append(".")
        pending.extendleft(reversed(parts))
    require(next_link is None, "selected lookup contains an unrecorded or out-of-order link traversal")
    return "/" + "/".join(resolved)


def reject_absent(search, present, nodes=None):
    required = set(present)
    for path in present:
        required.update(map(str, PurePosixPath(path).parents))
    nodes = nodes or {}
    aliases = search.get("untraversed_aliases", ())
    for check in search["negative_checks"]:
        if check["result"] != "absent":
            continue
        path = check["path"]
        require(path not in required and resolve_lookup(path, aliases, nodes) not in required,
                "absent lookup conflicts with a present path or its ancestor")


def build_wrapper_argv(driver, cwd, environment, unit):
    """Exact native compile vector for the reviewed Build01 wrapper chain."""
    manager, affinity, timeout, env = WRAPPERS
    properties = [value for setting in BUILD_LIMITS for value in ("-p", setting)]
    exports = [f"{name}={environment[name]}" for name in ("PATH", "LC_ALL", "HOME", "TMPDIR")]
    return [manager, "--user", "--scope", "--quiet", "--unit", unit, *properties,
            affinity, "-c", "0-7", timeout, "--signal=TERM", "--kill-after=2s", "13s", env, "-i", *exports,
            driver, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread",
            posixpath.join(cwd, "leader_sibling.c"), "-o", posixpath.join(cwd, "leader_sibling")]


def verify_compiler_selection(command, search, *, scope_path, build_source, artifact_path):
    """Require the reviewed wrapped build vector and independently observed inputs."""
    argv, cwd, environment = (command[key] for key in ("argv", "cwd", "environment"))
    compiler = search["programs"]["driver"]
    driver = compiler["path"]
    keys(build_source, "path sha256", "observed build source")
    require(type(argv) is list and argv and all(type(value) is str and value and "\x00" not in value for value in argv)
            and absolute(driver) and is_sha(compiler["sha256"]) and command["source_sha256"] == compiler["sha256"]
            and absolute(cwd) and cwd == search["working_directory"]
            and digest(environment) == digest(search["environment"]),
            "exact native compiler driver, working directory or environment differs")
    require(build_source == {"path": posixpath.join(cwd, "leader_sibling.c"), "sha256": BUILD_SOURCE_SHA256}
            and artifact_path == posixpath.join(cwd, "leader_sibling"), "reviewed build source or output differs")
    require(absolute(scope_path) and scope_path.endswith(".scope") and
            argv == build_wrapper_argv(driver, cwd, environment, posixpath.basename(scope_path)),
            "exact native compiler driver or approved wrapped build vector differs")
    present = {driver, cwd, environment["HOME"], environment["TMPDIR"], build_source["path"], *WRAPPERS}
    for path in (*present, artifact_path):
        reject_excluded(path, search.get("untraversed_aliases", ()))
    reject_absent(search, present)


def search_policy(row, targets, mappings):
    keys(row, "working_directory environment program_directories include_paths library_directories "
              "programs startup_files headers interpreter dependencies binary_search_paths negative_checks "
              "untraversed_aliases", "effective lookup")
    require(absolute(row["working_directory"]), "missing effective working directory")
    env = row["environment"]
    keys(env, "PATH LC_ALL HOME TMPDIR", "controlled environment")
    require(type(env["PATH"]) is str and all(absolute(x) for x in env["PATH"].split(":"))
            and env["LC_ALL"] == "C" and absolute(env["HOME"]) and absolute(env["TMPDIR"]), "unreviewed lookup environment")
    for key in ("program_directories", "include_paths", "library_directories", "untraversed_aliases"):
        unique(row[key], key)
        require(row[key] and all(absolute(x) for x in row[key]), "incomplete lookup directory evidence")
    require(len(row["untraversed_aliases"]) == 2, "untraversed directory aliases not fully identified")
    for name in ("programs", "startup_files", "headers"):
        measured_files(row[name], name)
    require({"driver", "frontend", "link_helper", "assembler", "linker"} <= row["programs"].keys(),
            "required program selections missing")
    require(type(row["interpreter"]) is str and row["interpreter"] in targets and row["binary_search_paths"] == [],
            "missing approved interpreter or unexpected embedded lookup paths")
    require(type(row["dependencies"]) is dict and row["dependencies"].keys() == mappings.keys(),
            "incomplete scoped dependency selections")
    paths = {row["interpreter"]}
    for name, selected in row["dependencies"].items():
        require(type(selected) is str and selected in targets, "missing approved library target")
        paths.add(selected)
        canonical = targets[selected]["identity"]["canonical"]
        for alternative in mappings[name]:
            path = alternative["path"]
            require(path in targets and alternative["hwcap"] == 0
                    and targets[path]["identity"]["canonical"] == canonical, "unreviewed loader alternative")
            paths.add(path)
    require(paths == targets.keys(), "target evidence does not match exact scoped selections")

    unique(row["negative_checks"], "negative lookup observation")
    seen, aliases = set(), set()
    for check in row["negative_checks"]:
        keys(check, "kind path result", "lookup observation")
        kind, path = check["kind"], check["path"]
        require(absolute(path) and (kind, path) not in seen, "duplicate or invalid negative lookup observation")
        if kind == "alias":
            require(check["result"] == "not_traversed", "unapproved include alias traversal")
            aliases.add(path)
        else:
            require(kind in {"preload", "program", "header", "library", "specs", "hwcaps"} and check["result"] == "absent",
                    "unreviewed lookup override")
        seen.add((kind, path))
    require({"preload", "program", "header", "library", "specs", "hwcaps"} <= {kind for kind, _ in seen}
            and aliases == set(row["untraversed_aliases"]), "required lookup guard evidence missing")


def check_clock(row):
    keys(row, "utc_ns monotonic_before_ns monotonic_after_ns", "paired clock")
    require(all(scalar(x, 1) for x in row.values()) and row["monotonic_before_ns"] <= row["monotonic_after_ns"],
            "invalid paired clock")
    return row["utc_ns"], row["monotonic_before_ns"], row["monotonic_after_ns"]


def reference_file(record, requested, index, requests):
    require(absolute(requested) and absolute(record["canonical"]), "invalid toolchain reference path")
    original = record["file"]
    require(is_sha(original["sha256"]), "missing reference file digest")
    stamp(original["stamp"], stat.S_ISREG)
    canonical = record["canonical"]
    index.add(canonical, "file", original["stamp"], original["sha256"])
    index.links(record["links"])
    binding = (canonical, original["stamp"], original["sha256"])
    require(requests.setdefault(requested, binding) == binding, "conflicting identity for a requested path")


class IdentityIndex:
    def __init__(self, mounts):
        self.mounts = mounts
        self.paths = {}
        self.physical = {}
        self.names = {}

    def add(self, path, kind, fields, content):
        node = (kind, fields, content)
        require(self.paths.setdefault(path, node) == node, "conflicting object type or identity for a path")
        require(self.physical.setdefault(tuple(fields[:2]), node) == node,
                "conflicting type, metadata or digest for a physical identity")
        if kind == "file":
            mount = covering(path, self.mounts)
            require(fields[0] == mount["device"], "canonical file device differs from covering mount")
            names = self.names.setdefault((mount["mount_id"], *fields[:2]), set())
            names.add(path)
            require(len(names) <= fields[5], "canonical names on one mount exceed observed link count")

    def links(self, rows):
        for link in rows:
            require(absolute(link["path"]) and type(link["target"]) is str and link["target"],
                    "invalid reference link")
            stamp(link["stamp"], stat.S_ISLNK)
            self.add(link["path"], "link", link["stamp"], link["target"])

    def check_canonical_ancestors(self):
        for path, (kind, _, _) in self.paths.items():
            for parent in PurePosixPath(path).parents:
                ancestor = self.paths.get(str(parent))
                require(ancestor is None or ancestor[0] == "directory" or kind == ancestor[0] == "link",
                        "canonical path has a regular or symbolic ancestor")

    def check_selected(self, requested, record, aliases):
        """Follow only recorded link steps, in POSIX component order."""
        require(resolve_lookup(requested, aliases, self.paths, recorded_links=record["links"]) == record["canonical"],
                "selected lookup does not join its recorded link chain and canonical path")


def toolchain_reference(approved, reference, search_reference):
    """Join evidence to already authenticated, independent reference inputs."""
    keys(search_reference, "search mappings program_roles startup_roles header_records target_roles", "search reference")
    search = approved["search"]
    require(digest(search) == digest(search_reference["search"]) and
            digest(approved["mappings"]) == digest(search_reference["mappings"]),
            "search or mappings differ from independent commitment")
    roles, headers = reference["roles"], reference["header_sets"]
    cache = approved["cache"]
    cache_role = roles[cache["path"]]
    cache_file = cache_role["file"]
    observed = cache["identity"]
    require(observed["canonical"] == cache_role["canonical"] and cache["sha256"] == cache_file["sha256"] and
            digest([fields for i, fields in enumerate(observed["stamp"]) if i not in (1, 7, 8)]) ==
            digest([fields for i, fields in enumerate(cache_file["stamp"]) if i not in (1, 7, 8)]) and
            digest([{k: v for k, v in link.items() if k != "mount_id"} for link in observed["links"]]) ==
            digest(cache_role["links"]), "cache evidence changed outside the immutable three-field policy")

    index, requests = IdentityIndex(approved["mounts"]), {}
    selected = [(cache["path"], observed)]
    for path, row in roles.items():
        if row.get("absent") is True:
            continue
        if path == cache["path"]:
            row = {"canonical": observed["canonical"], "links": observed["links"],
                   "file": {"stamp": observed["stamp"], "sha256": cache["sha256"]}}
        reference_file(row, path, index, requests)
    for tree, leaves in headers.items():
        require(absolute(tree), "invalid header tree in reference")
        for name, row in leaves.items():
            path = posixpath.join(tree, name)
            require(path.startswith(tree.rstrip("/") + "/"), "header leaves its reference tree")
            reference_file(row, path, index, requests)
    aliases = reference["include_directory_aliases_not_traversed"]
    require(set(aliases) == set(search["untraversed_aliases"]), "untraversed aliases differ from reference")
    for row in aliases.values():
        require(absolute(row["canonical"]), "invalid canonical directory in reference")
        stamp(row["stamp"], stat.S_ISDIR)
        index.add(row["canonical"], "directory", row["stamp"], None)
        index.links(row["links"])

    for actual, expected in ((search["programs"], search_reference["program_roles"]),
                             (search["startup_files"], search_reference["startup_roles"])):
        require(type(expected) is dict and actual.keys() == expected.keys(), "missing native role commitment")
        for name, role in expected.items():
            require(actual[name] == {"path": role, "sha256": roles[role]["file"]["sha256"]},
                    "native program or startup file differs from immutable reference")
            selected.append((role, roles[role]))
    committed_headers = search_reference["header_records"]
    require(type(committed_headers) is dict and search["headers"].keys() == committed_headers.keys(),
            "missing selected header commitment")
    for name, location in committed_headers.items():
        require(type(location) is list and len(location) == 2, "invalid header commitment")
        tree, leaf = location
        require(search["headers"][name] == {"path": posixpath.join(tree, leaf),
                                             "sha256": headers[tree][leaf]["file"]["sha256"]},
                "selected header differs from immutable reference")
        selected.append((posixpath.join(tree, leaf), headers[tree][leaf]))
    driver = roles[search_reference["program_roles"]["driver"]]["elf"]
    require(driver and driver["interpreter"] == [search["interpreter"]], "interpreter differs from reference driver")
    needed = {name for row in roles.values() for name in (row.get("elf") or {}).get("needed", [])}
    require(needed <= search["dependencies"].keys(), "known reference dependency missing from search scope")

    targets, target_roles = approved["targets"], search_reference["target_roles"]
    require(type(target_roles) is dict and targets.keys() == target_roles.keys(), "missing independent mapping target commitment")
    for path, target in targets.items():
        commitment = target_roles[path]
        keys(commitment, "role links", "mapping target commitment")
        role = roles[commitment["role"]]
        identity = target["identity"]
        require(identity["canonical"] == role["canonical"] and identity["stamp"] == role["file"]["stamp"] and
                target["sha256"] == role["file"]["sha256"] and digest(identity["links"]) == digest(commitment["links"]),
                "loader mapping target differs from immutable reference or approved aliases")
        reference_file({"canonical": identity["canonical"], "links": identity["links"],
                        "file": {"stamp": identity["stamp"], "sha256": target["sha256"]}}, path, index, requests)
        selected.append((path, identity))
    index.check_canonical_ancestors()
    for path, record in selected:
        index.check_selected(path, record, aliases)
    present = set(index.paths) | set(requests) | set(aliases)
    present.update(mount["target"] for mount in approved["mounts"])
    present.update((search["working_directory"], search["environment"]["HOME"], search["environment"]["TMPDIR"]))
    reject_absent(search, present, index.paths)


def verify_evidence(approved, events, cache_reads, *, reference, search_reference,
                    first_only=False, pre_dispatch_only=False):
    """Verify a requested approved gate prefix or every gate through closure."""
    try:
        return _verify(approved, events, cache_reads, reference, search_reference, first_only, pre_dispatch_only)
    except EvidenceError:
        raise
    except (KeyError, TypeError, ValueError, UnicodeError, struct.error) as exc:
        raise EvidenceError("malformed cache evidence") from exc


def _verify(approved, events, cache_reads, reference, search_reference, first_only, pre_dispatch_only):
    keys(approved, "boot_id namespaces mounts source_sha256 cache mappings targets search schedule", "approved evidence")
    expected_scope = scope(approved)
    source, cache, mappings, targets = (approved[key] for key in ("source_sha256", "cache", "mappings", "targets"))
    require(is_sha(source) and type(mappings) is dict and mappings and type(targets) is dict,
            "exact source or decoded mapping approval missing")
    expected_file(cache, approved["mounts"])
    for path, expected in targets.items():
        expected_file(expected, approved["mounts"])
        identity = expected["identity"]
        require(expected["path"] == path and path != cache["path"] and identity["canonical"] != cache["identity"]["canonical"],
                "target identity does not bind its mapping path")
    search_policy(approved["search"], targets, mappings)
    toolchain_reference(approved, reference, search_reference)
    schedule = approved["schedule"]
    keys(schedule, "not_before_utc_ns gates", "approved schedule")
    keys(schedule["gates"], "initial pre_dispatch post_wait closure", "approved gate schedule")
    deadlines = [schedule["gates"][gate] for gate in GATES]
    require(scalar(schedule["not_before_utc_ns"], 1) and all(scalar(x, 1) for x in deadlines)
            and all(a < b for a, b in zip([schedule["not_before_utc_ns"], *deadlines], deadlines)),
            "invalid approved gate deadlines")
    require(type(first_only) is bool and type(pre_dispatch_only) is bool and not (first_only and pre_dispatch_only),
            "explicit verification phase required")
    phase, count = ("first", 1) if first_only else ("pre_dispatch", 2) if pre_dispatch_only else ("through_close", 4)
    gates = GATES[:count]
    require(isinstance(events, (list, tuple)) and isinstance(cache_reads, (list, tuple))
            and len(events) == len(cache_reads) == len(gates), "required cache checks missing, repeated or extra")
    last_utc, last_mono = schedule["not_before_utc_ns"], 0
    evidence = set()
    anchor = None
    for gate, event, raw in zip(gates, events, cache_reads):
        keys(event, "gate boot_id namespaces mounts source_sha256 evidence_sha256 before after "
                    "cache_read targets search", "observed evidence")
        pin = event["evidence_sha256"]
        require(event["gate"] == gate and is_sha(pin) and pin not in evidence and event["source_sha256"] == source
                and digest(scope(event)) == digest(expected_scope), "boot, namespace, mount, source or gate changed")
        evidence.add(pin)
        first, low, first_upper = check_clock(event["before"])
        finish, last_lower, high = check_clock(event["after"])
        require(last_utc <= first <= finish < schedule["gates"][gate]
                and last_mono <= low <= first_upper <= last_lower <= high,
                "observation clock left its approved gate")
        if anchor is None:
            anchor = (first, low)
        require(high - anchor[1] < schedule["gates"][gate] - anchor[0],
                "monotonic observation exceeded the approved gate")
        last_utc, last_mono = finish, high
        stable_read(cache, event["cache_read"], approved["mounts"])
        require(type(raw) is bytes and len(raw) == cache["identity"]["stamp"][6]
                and hashlib.sha256(raw).hexdigest() == cache["sha256"], "raw generated cache bytes changed")
        require(digest(decode_scoped_cache(raw, mappings)) == digest(mappings), "scoped decoded mappings changed")
        require(type(event["targets"]) is dict and event["targets"].keys() == targets.keys(),
                "mapped target evidence missing or extra")
        for path, expected in targets.items():
            stable_read(expected, event["targets"][path], approved["mounts"])
        require(digest(event["search"]) == digest(approved["search"]), "effective lookup evidence changed")
    return {"boot_id": expected_scope["boot_id"], "scope_sha256": digest(expected_scope),
            "cache_sha256": cache["sha256"], "cache_stamp": list(cache["identity"]["stamp"]),
            "mapping_sha256": digest({"mappings": mappings, "targets": targets}),
            "search_sha256": digest(approved["search"]), "gates": list(gates),
            "phase": phase}
