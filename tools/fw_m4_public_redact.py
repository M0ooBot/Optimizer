"""Path redaction and digest rebinding for ordinary M4 request replay."""

import gzip
from io import BytesIO
import json
import re
from tarfile import TarInfo, open as tar_open
from urllib.parse import quote

from tools.fw_m3_benchmark_evidence import encoded
from tools.fw_m3_publish_archive import digest, labels
from tools.fw_m4_public_store import safe_name


LOCAL = re.compile(
    r"""(?<![\w/])(?:file:///?(?=[A-Za-z]:|/))?(?:[A-Za-z]:[\\/]+|\\\\[^\\\s]+\\|"""
    r"""/(?:home|root|mnt|tmp|var|private|Users|opt|usr|lib(?:64)?|run/user|media|srv|data|scratch|workspace|work|Volumes)/)"""
    r"""[^\s"'<>()[\]{};,\x00]+"""
)


LOCAL_PREFIXES = ("/home/", "/root/", "/mnt/", "/tmp/", "/var/tmp/", "/private/", "/Users/",
                  "/opt/", "/usr/", "/lib/", "/lib64/", "/run/user/", "/media/", "/var/", "/srv/", "/data/", "/scratch/", "/workspace/", "/work/", "/Volumes/", ":/", ":\\", "\\\\")



PATH_FIELDS = {"path", "file_path", "directory", "cwd", "executable", "flow5_path", "direct_path", "candidate_path"}
PATH_LISTS = {"dependency_paths", "sys.path", "sys_path"}
PATH_MAPS = {"flow5_runtime_sha256", "linked_libraries"}
ABSOLUTE = re.compile(r"^(?:/|[a-z]:[\\/]|\\\\)", re.I)


class Redaction:
    def __init__(self, provenance=None):
        self.explicit = {}
        self.rules = ()
        self.observations = {}
        self.blobs = {}
        if provenance:
            for path, token in labels(provenance).items():
                self.remember(path, token)
            self.observe(provenance)

    def remember(self, path, token="<local-path>"):
        if not isinstance(path, str) or len(path) < 2 or not ABSOLUTE.match(path):
            return
        spellings = {path}
        if re.match(r"^[a-z]:", path, re.I) or path.startswith("\\\\"):
            spellings |= {path.replace("\\", "/"), path.replace("/", "\\")}
        spellings |= {json.dumps(item)[1:-1] for item in spellings}
        spellings |= {quote(item, safe="/:\\") for item in spellings}
        for spelling in spellings:
            if spelling not in self.explicit:
                pattern = re.compile(re.escape(spelling) + r"(?![\w.-])")
                self.explicit[spelling] = pattern, token
                self.rules = ()

    def observe(self, value):
        if isinstance(value, list):
            for item in value:
                self.observe(item)
        if not isinstance(value, dict):
            return
        for field, item in value.items():
            if field in PATH_FIELDS or field.endswith(("_path", "_directory")):
                self.remember(item)
            elif field in PATH_LISTS and isinstance(item, list):
                for path in item:
                    self.remember(path)
            elif field in PATH_MAPS and isinstance(item, dict):
                for path in item:
                    self.remember(path)
            elif field == "LD_LIBRARY_PATH" and isinstance(item, str):
                delimiter = ";" if ";" in item or re.match(r"^[a-z]:[\\/]", item, re.I) else ":"
                for path in item.split(delimiter):
                    self.remember(path)
            self.observe(item)

    def text(self, value, *, source=False):
        if self.explicit:
            if not self.rules:
                self.rules = tuple(sorted(self.explicit.items(), key=lambda item: -len(item[0])))
            for path, (pattern, replacement) in self.rules:
                if path in value:
                    value = pattern.sub(lambda _: replacement, value)
        if any(prefix in value for prefix in LOCAL_PREFIXES):
            def replace(match):
                path = match[0].replace("\\", "/")
                if source and (path.startswith(("/usr/", "/lib/", "/lib64/"))
                               or re.fullmatch(r"/mnt/[a-z]/?", path, re.I)
                               or re.match(r"[a-z]:/Windows/", path, re.I)):
                    return match[0]
                return "<local-path>"

            value = LOCAL.sub(replace, value)
        self.require_no_paths(value)
        return value

    def require_no_paths(self, value):
        if isinstance(value, bytes):
            value = value.decode("utf-8", errors="surrogateescape")
        if any(path in value and pattern.search(value) for path, (pattern, _) in self.explicit.items()):
            raise ValueError("Observed local path remains after redaction")


    def value(self, value):
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.value(item) for item in value]
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                clean = self.text(key)
                if key != clean:
                    clean = f"{clean}:{digest(key.encode())}"
                if clean in result:
                    raise ValueError("Redacted metadata key collision")
                result[clean] = self.value(item)
            return result
        return value

    def raw(self, data, *, source=False):
        # Preserve bytes outside UTF-8 while keeping Unicode text paths intact.
        text = data.decode("utf-8", errors="surrogateescape")
        return self.text(text, source=source).encode("utf-8", errors="surrogateescape")

    def json(self, data):
        before = json.loads(data)
        self.observe(before)
        after = self.value(before)
        return (encoded(after) if after != before else data), after


def tar_members(data):
    members = {}
    with tar_open(fileobj=BytesIO(data), mode="r:gz") as archive:
        for entry in archive:
            name = safe_name(entry.name)
            if not entry.isfile() or name.casefold() in (prior.casefold() for prior in members):
                raise ValueError("Unexpected or duplicate source member")
            members[name] = archive.extractfile(entry).read()
    return members


def clean_source(data, redaction):
    members = tar_members(data)
    original = {name: digest(raw) for name, raw in members.items()}
    public = {name: redaction.raw(raw, source=True) for name, raw in members.items()}
    portable = {name: digest(raw) for name, raw in public.items()}
    if portable == original:
        # Drop the raw archive's timestamp and local gzip header so a
        # source snapshot common to many requests occupies one object.
        return gzip.compress(gzip.decompress(data), mtime=0), original, portable
    stream = BytesIO()
    with tar_open(fileobj=stream, mode="w") as archive:
        for name, raw in public.items():
            member = TarInfo(name)
            member.size = len(raw)
            archive.addfile(member, BytesIO(raw))
    return gzip.compress(stream.getvalue(), mtime=0), original, portable


def rebind(value, identities):
    if isinstance(value, str):
        return identities.get(value, value)
    if isinstance(value, list):
        return [rebind(item, identities) for item in value]
    if isinstance(value, dict):
        return {key: rebind(item, identities) for key, item in value.items()}
    return value


def public_evidence(result, archive, store, redaction):
    from planeopt.fw_successor_mission import fingerprint, observation_summary

    remap = redaction.blobs

    def retain(key, raw):
        public = store.put(raw)
        if key in remap and remap[key] != public:
            raise ValueError("Conflicting transformations for an evidence digest")
        remap[key] = public
        return public

    def retain_json(key, bindings):
        original = archive.fetch(key)
        _, clean = redaction.json(original)
        after = rebind(clean, bindings)
        return retain(key, original if json.loads(original) == after else encoded(after))

    # Learn paths before transforming any artifact. A dense-only field may
    # identify a path that also appears in a sparse record or an earlier log.
    json_keys = set()
    for entry in result["evidence"].values():
        if entry.get("case"):
            json_keys.add(entry["case"])
        for capture in entry["attempts"].values():
            json_keys.update(capture.get("intermediate_states", ()))
            if capture.get("state"):
                json_keys.add(capture["state"])
    if result["vsm"]:
        json_keys.add(result["vsm"]["blob"])
    for key in sorted(json_keys):
        redaction.observe(json.loads(archive.fetch(key)))

    result = redaction.value(result)
    report = result["mission_result"]
    evidence = result["evidence"]
    records = report["records"]
    for entry in evidence.values():
        for capture in entry["attempts"].values():
            for native in capture["native"].values():
                if native not in remap:
                    retain(native, redaction.raw(archive.fetch(native)))
            for key in [*capture.get("intermediate_states", ()), capture.get("state")]:
                if key:
                    retain_json(key, remap)

    # A roll observation can refer to its direct parent's full-state digest.
    for row in sorted(records.values(), key=lambda row: row["phase"] == "roll"):
        entry = evidence[row["id"]]
        key = entry["case"]
        if row["execution"] == "reused":
            continue
        original = archive.fetch(key) if key else None
        full = rebind(redaction.value(json.loads(original)) if key else row,
                      remap | redaction.observations)
        old = row["observation_hashes"]
        state = full["state"]
        new = dict(full=fingerprint(state), summary=fingerprint(observation_summary(state)))
        for kind in new:
            if old[kind] != new[kind]:
                redaction.observations[old[kind]] = new[kind]
        full["observation_hashes"] = new
        records[row["id"]] = observation_summary(full)
        if key:
            retain(key, original if json.loads(original) == full else encoded(full))

    for row in records.values():
        if row["execution"] == "reused":
            source = records[row["shared_from"]]
            row.update(state=source["state"], observation_hashes=source["observation_hashes"])

    if result["vsm"]:
        retain_json(result["vsm"]["blob"], remap)
    if archive.index.keys() != remap.keys():
        raise ValueError("Publication failed to account for the complete evidence roster")
    result["evidence"] = rebind(evidence, remap)
    if result["vsm"]:
        result["vsm"]["blob"] = remap[result["vsm"]["blob"]]
    report["identity"] = fingerprint(report["identity_data"])
    result["blob_index"] = {remap[key]: part for key, part in archive.index.items()}
    return result
