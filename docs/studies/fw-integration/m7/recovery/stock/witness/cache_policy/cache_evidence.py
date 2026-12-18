"""Pure study verifier. Inputs are approved expectations and retained observations."""

import hashlib
import json
from pathlib import PurePosixPath
import posixpath
import re
import stat
import struct


GATES = ("initial", "pre_dispatch", "post_wait", "closure")
MAGIC = b"glibc-ld.so.cache1.1"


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
            and kind(row[2]), "invalid recorded file stamp")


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
    current = row["path"]
    for link in row["identity"]["links"]:
        prefix = link["path"]
        require(current == prefix or current.startswith(prefix + "/"), "link step is outside its requested path")
        target = posixpath.join(posixpath.dirname(prefix), link["target"])
        current = posixpath.normpath(target + current[len(prefix):])
    require(current == row["identity"]["canonical"], "file does not join its recorded link chain")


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


def verify_evidence(approved, events, cache_reads, *, first_only=False):
    """Verify explicit initial evidence, or every approved gate through closure."""
    try:
        return _verify(approved, events, cache_reads, first_only)
    except EvidenceError:
        raise
    except (KeyError, TypeError, ValueError, UnicodeError, struct.error) as exc:
        raise EvidenceError("malformed cache evidence") from exc


def _verify(approved, events, cache_reads, first_only):
    keys(approved, "boot_id namespaces mounts source_sha256 cache mappings targets search schedule", "approved evidence")
    expected_scope = scope(approved)
    source, cache, mappings, targets = (approved[key] for key in ("source_sha256", "cache", "mappings", "targets"))
    require(is_sha(source) and type(mappings) is dict and mappings and type(targets) is dict,
            "exact source or decoded mapping approval missing")
    expected_file(cache, approved["mounts"])
    canonical_targets = {}
    for path, expected in targets.items():
        expected_file(expected, approved["mounts"])
        identity = expected["identity"]
        require(expected["path"] == path and path != cache["path"] and identity["canonical"] != cache["identity"]["canonical"],
                "target identity does not bind its mapping path")
        physical = (identity["mount_id"], identity["stamp"], expected["sha256"])
        canonical = identity["canonical"]
        require(canonical_targets.setdefault(canonical, physical) == physical, "conflicting identity for a canonical target")
    aliases = {}
    for expected in (cache, *targets.values()):
        for link in expected["identity"]["links"]:
            require(aliases.setdefault(link["path"], link) == link, "conflicting identity for a shared link")
    search_policy(approved["search"], targets, mappings)
    schedule = approved["schedule"]
    keys(schedule, "not_before_utc_ns gates", "approved schedule")
    keys(schedule["gates"], "initial pre_dispatch post_wait closure", "approved gate schedule")
    deadlines = [schedule["gates"][gate] for gate in GATES]
    require(scalar(schedule["not_before_utc_ns"], 1) and all(scalar(x, 1) for x in deadlines)
            and all(a < b for a, b in zip([schedule["not_before_utc_ns"], *deadlines], deadlines)),
            "invalid approved gate deadlines")
    require(type(first_only) is bool, "explicit verification phase required")
    gates = GATES[:1] if first_only else GATES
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
            "phase": "first" if first_only else "through_close"}
