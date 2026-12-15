"""Freeze or verify the M4 evidence file inventory without running any solver."""

import argparse
from contextlib import ExitStack
import gzip
import hashlib
import json
from pathlib import Path
import re
from zipfile import BadZipFile

from tools.fw_m3_benchmark_evidence import atomic
from tools.fw_m3_manifest import canonical, identity
from tools.fw_m4_public import FILES as PUBLIC_FILES, read_manifest, safe_label
from tools.fw_m4_public_store import LIMIT, REFERENCE, Store, checked_key, child, safe_name
from tools.fw_m4_results import campaign_configuration


ROOT = Path(__file__).resolve().parents[1]
STUDY = "docs/studies/fw-integration/m4"
M3_MANIFEST = "docs/studies/fw-integration/m3/manifest.json"
MANIFEST = "manifest.json"
RELEASE = "release/release.json"
TABLES = "results/release-tables.json"
SCHEMA = "fw-m4-evidence-v1"
TEXT = {".csv", ".json", ".jsonl", ".md", ".py", ".sha256", ".stderr", ".stdout", ".txt"}
BLOCK_SIZE = 1024 * 1024
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
SWITCHES = ("variations", "roll", "grid", "powered")
FLOW_SOURCE_KEYS = ("bracket_amendment_commit", "flow5_revision", "m3_reference_commit",
                    "protocol_commit", "study2_source_commit")
REQUIRED_CAMPAIGNS = {"single", "flow-control"}
PROTOCOLS = ("campaign-protocol.md", "cfd/PROTOCOL.md", "flow5/protocol.md", "reduction-protocol.md")
REQUIRED = (*PROTOCOLS, ".gitattributes", "README.md", "manifest.md", "publication.md",
            "cfd/README.md", "cfd/LEDGER.md", "cfd/PREPARATION.md", "cfd/RECURRING.md",
            "cfd/avl-bare4.tar.gz", "cfd/dynamics-results.json", "cfd/proposed-states.json",
            "cfd/replay-inputs.json", "cfd/span-loads.png", "cfd/span-results.json",
            "flow5/manifest.sha256", "flow5/provenance.json", "stability/README.md",
            "stability/replay.json", "results/results.md", TABLES, RELEASE)


def fingerprint(root, name):
    path = child(root, name)
    lf = path.name == ".gitattributes" or path.suffix in TEXT
    digest, size, carry = hashlib.sha256(), 0, b""
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(BLOCK_SIZE), b""):
            if lf:
                block = carry + block
                carry = b"\r" if block.endswith(b"\r") else b""
                if carry:
                    block = block[:-1]
                block = block.replace(b"\r\n", b"\n")
            digest.update(block)
            size += len(block)
    digest.update(carry)
    return dict(path=name, encoding="lf" if lf else "binary",
                bytes=size + len(carry), sha256=digest.hexdigest())


def inventory(root):
    names = set()
    study = child(root, STUDY)
    for path in study.rglob("*"):
        name = safe_name(path.relative_to(study).as_posix())
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError(f"Symlink or junction in M4 evidence: {name}")
        if path.is_file() and name != MANIFEST:
            names.add(name)
        elif not (path.is_file() or path.is_dir()):
            raise ValueError(f"Unsupported filesystem entry: {name}")
    return {name: fingerprint(root, f"{STUDY}/{name}") for name in sorted(names)}


def read_json(directory, name):
    return json.loads(child(directory, name).read_text(encoding="utf-8"))


def git_id(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError("Expected a full Git source revision in evidence")
    return value


def m3_reference(root, missing):
    if not child(root, M3_MANIFEST).is_file():
        missing.add(M3_MANIFEST)
        return {}, {}
    reference = REFERENCE.as_posix()
    m3 = read_json(root, M3_MANIFEST)
    contract = read_json(root, f"{reference}/release.json")
    listed = {entry["path"]: entry for entry in m3["artifacts"]}
    names = [f"{reference}/release.json", *(f"{reference}/{name}" for name in contract["files_sha256"])]
    files = {name: fingerprint(root, name) for name in sorted(names)}
    if any(listed.get(name) != entry for name, entry in files.items()):
        raise ValueError("Expanded-cold request differs from its frozen M3 inventory")
    for name, digest in contract["files_sha256"].items():
        if files[f"{reference}/{name}"]["sha256"] != checked_key(digest):
            raise ValueError(f"M3 reference digest differs for {name}")
    return files | {M3_MANIFEST: fingerprint(root, M3_MANIFEST)}, contract


def study_sources(study, artifacts, missing):
    sources = {}
    if "flow5/provenance.json" in artifacts:
        flow = read_json(study, "flow5/provenance.json")
        sources["flow5"] = {key: git_id(flow[key]) for key in FLOW_SOURCE_KEYS}
        for key, path in (("flow5_patch_sha256", "flow5/upstream.patch"),
                          ("timed_source_sha256", "flow5/timed-source.tar.gz")):
            if path in artifacts and artifacts[path]["sha256"] != checked_key(flow[key]):
                raise ValueError(f"Flow5 provenance digest differs for {path}")
    if "cfd/span-results.json" in artifacts:
        sources["cfd_span"] = git_id(read_json(study, "cfd/span-results.json")["source_revision"])
    if "flow5/manifest.sha256" in artifacts:
        indexed = set()
        for row in child(study, "flow5/manifest.sha256").read_text(encoding="utf-8").splitlines():
            digest, name = row.split("  ", 1)
            name = "flow5/" + safe_name(name)
            if name in indexed:
                raise ValueError(f"Duplicate flow5 collection entry for {name}")
            indexed.add(name)
            checked_key(digest)
            if name not in artifacts:
                missing.add(name)
            elif artifacts[name]["sha256"] != digest:
                raise ValueError(f"Flow5 collection digest differs for {name}")
    return sources


def publication_chunks(release_dir, release, artifacts):
    expected = {}
    for number, chunk in release["chunks"].items():
        if not re.fullmatch(r"[0-9]{5,}", number):
            raise ValueError("Invalid publication chunk number")
        expected[f"release/chunks/{number}.zip"] = checked_key(chunk["sha256"])
    chunks_dir = child(release_dir, "chunks")
    actual = {f"release/chunks/{path.name}" for path in chunks_dir.iterdir()} if chunks_dir.exists() else set()
    if actual != expected.keys():
        raise ValueError("Publication chunk inventory includes uncommitted or missing files")
    for name, digest in expected.items():
        if name not in artifacts or artifacts[name]["sha256"] != digest or artifacts[name]["bytes"] >= LIMIT:
            raise ValueError(f"Publication chunk digest or size differs for {name}")
    members = {number: [] for number in release["chunks"]}
    for key, parts in release["objects"].items():
        checked_key(key)
        if parts is None:
            if release.get("reference") is None:
                raise ValueError("Publication object lacks its M3 reference")
            continue
        if not parts:
            raise ValueError("Publication object lacks a locator")
        for index, (number, member) in enumerate(parts):
            if member != f"{key}-{index}" or number not in members:
                raise ValueError("Invalid publication object locator")
            members[number].append(member)
    if any(sorted(names) != release["chunks"][number]["members"] for number, names in members.items()):
        raise ValueError("Publication object locators differ from the chunk member index")


def schedule_labels(name, configuration):
    arms = configuration["arms"]
    schedule = configuration["schedule"]
    arm_names = set(arms)
    if (tuple(round_name for round_name, _ in schedule) != ROUNDS or "disabled" not in arms
            or len(arms) < 2 or any(len(order) != len(arms) or set(order) != arm_names for _, order in schedule)):
        raise ValueError(f"{name} must schedule one cold and three warm rounds for every arm")
    if any(order[-1 if round_name == "warm-2" else 0] != "disabled" for round_name, order in schedule):
        raise ValueError(f"{name} must place the disabled control last in warm-2 and first in other rounds")
    if name == "single":
        expected = {arm: {"switches": [arm], "flow5": True} for arm in SWITCHES}
        expected["disabled"] = {"switches": [], "flow5": True}
        if arms != expected:
            raise ValueError("Single campaign must include the four isolated switches and direct control")
    if name == "flow-control" and arms != {
        "disabled": {"switches": [], "flow5": False}, "flow5": {"switches": [], "flow5": True}
    }:
        raise ValueError("Flow5 timing control must measure both direct diagnostic modes")
    return [f"{round_name}-{arm}" for round_name, order in schedule for arm in order]


def check_tables(study, artifacts, m3_contract):
    if TABLES not in artifacts:
        return {}
    tables = read_json(study, TABLES)
    if tables["schema"] != "fw-m4-release-evidence-v1":
        raise ValueError("Unsupported M4 results schema")
    if m3_contract:
        m3_pair = (tables["m3"]["result_sha256"], tables["m3"]["mission_identity"])
        known = {(m3_contract[key]["result.json.gz"], m3_contract[identity_key]) for key, identity_key in
                 (("files_sha256", "portable_mission_identity"), ("original_sha256", "original_mission_identity"))}
        if m3_pair not in known:
            raise ValueError("Results use a different M3 correctness reference")
    for name, campaign in tables["campaigns"].items():
        rounds = {f"{round_name}-{arm}": round_name
                  for round_name, order in campaign["configuration"]["schedule"] for arm in order}
        for label, pairs in campaign["comparisons"].items():
            if label not in rounds:
                raise ValueError(f"Unexpected results comparison sample for {name}/{label}")
            baselines = {"m3": "M3 expanded cold", "disabled": f"{rounds[label]}-disabled"}
            for reference, pair in pairs.items():
                if reference not in baselines or label == baselines[reference]:
                    raise ValueError(f"Unexpected results comparison baseline for {name}/{label}/{reference}")
                check_pair(study, artifacts, pair, f"{name}-{label}-vs-{reference}.json.gz",
                           [baselines[reference], label])
    for name, control in tables["standalone_controls"].items():
        for reference, pair in control.get("comparisons", {}).items():
            if reference != "m3":
                raise ValueError(f"Unexpected standalone comparison baseline for {name}/{reference}")
            check_pair(study, artifacts, pair, f"control-{name}-vs-m3.json.gz", ["M3 expanded cold", name])
    return tables["campaigns"]


def check_pair(study, artifacts, pair, filename, results):
    if pair["file"] != filename:
        raise ValueError(f"Results comparison filename differs for {filename}")
    path = "results/" + safe_name(filename)
    if path not in artifacts or artifacts[path]["sha256"] != checked_key(pair["sha256"]):
        raise ValueError(f"Results comparison digest differs for {path}")
    with gzip.open(child(study, path), "rt", encoding="utf-8") as stream:
        if json.load(stream).get("results") != results:
            raise ValueError(f"Results comparison labels differ for {path}")


def publications(root, artifacts, tables, reference, missing):
    if RELEASE not in artifacts:
        if any(name.startswith("release/chunks/") for name in artifacts):
            raise ValueError("Publication chunks exist without release.json")
        sources = {}
        for name in sorted(REQUIRED_CAMPAIGNS | tables.keys()):
            missing.add(f"published campaign {safe_label(name)}")
            if name in tables:
                table = tables[name]
                sources[name] = git_id(table["configuration"]["binding"]["source_revision"])
                check_campaign_tables(name, table, missing)
        return {}, sources

    release_dir = child(root, f"{STUDY}/release")
    release = read_manifest(release_dir)
    publication_chunks(release_dir, release, artifacts)
    if release.get("reference") is not None:
        m3_release = f"{REFERENCE.as_posix()}/release.json"
        if not reference or release["reference"] != reference[m3_release]["sha256"]:
            raise ValueError("Publication M3 reference release digest differs")

    published, sources = {}, {}
    campaigns = release["campaigns"]
    for name in REQUIRED_CAMPAIGNS | campaigns.keys() | tables.keys():
        safe_label(name)
        if name not in campaigns:
            missing.add(f"published campaign {name}")
            if name in tables:
                check_campaign_tables(name, tables[name], missing)
                sources[name] = git_id(tables[name]["configuration"]["binding"]["source_revision"])
        if name not in tables:
            missing.add(f"summary campaign {name}")
    with ExitStack() as stack:
        store = Store(release_dir, child(root, REFERENCE.as_posix()) if reference else None, release, stack)
        for name, campaign in sorted(campaigns.items()):
            samples, snapshots = campaign["samples"], campaign["metadata"]
            comparison = json.loads(store.fetch(snapshots["comparison.json"]["public"]))
            labels = schedule_labels(name, comparison)
            if (comparison["schema"] != "fw-m4-native-comparison-v2" or labels != campaign["schedule"]
                    or snapshots["comparison.json"]["original"] != campaign["original"] or set(samples) - set(labels)):
                raise ValueError(f"Public campaign schedule or comparison identity differs for {name}")
            receipt_index = (json.loads(store.fetch(snapshots["samples.json"]["public"]))
                             if "samples.json" in snapshots else {})
            if receipt_index.keys() - samples.keys():
                raise ValueError(f"Public receipt index differs for {name}")
            missing.update(f"indexed receipt {name}/{label}" for label in samples.keys() - receipt_index.keys())
            for label, sample in samples.items():
                files = sample["files"]
                if PUBLIC_FILES - files.keys() or set(files.values()) - release["objects"].keys():
                    raise ValueError(f"Publication sample object is missing for {name}/{label}")
            for label, receipt in receipt_index.items():
                if receipt["label"] != label or receipt["result_sha256"] != samples[label]["files"]["result.json.gz"]:
                    raise ValueError(f"Public receipt identity differs for {name}/{label}")
            sources[name] = git_id(comparison["binding"]["source_revision"])
            missing.update(f"published sample {name}/{label}" for label in set(labels) - samples.keys())
            audits = {f"audit-{round_name}-{arm}.json" for round_name, order in comparison["schedule"]
                      for arm in order if arm != "disabled"}
            missing.update(f"campaign metadata {name}/{key}" for key in
                           (audits | {"comparison-timing.json", "samples.json"}) - snapshots.keys())
            if any(entry["public"] not in release["objects"] for entry in snapshots.values()):
                raise ValueError(f"Publication metadata object is missing for {name}")
            published[name] = {"scheduled": len(labels), "published": len(samples)}
            if name in tables:
                check_campaign_tables(name, tables[name], missing, comparison, samples)
    return published, sources


def check_campaign_tables(name, table, missing, comparison=None, samples=None):
    configuration = table["configuration"]
    summary_samples = table["samples"]
    if comparison is not None and configuration != campaign_configuration(comparison):
        raise ValueError(f"Summary campaign configuration differs for {name}")
    labels = schedule_labels(name, configuration)
    comparisons = table["comparisons"]
    if (set(table["pending"]) != set(labels) - summary_samples.keys()
            or summary_samples.keys() - set(labels) or comparisons.keys() - summary_samples.keys()
            or table["arms"].keys() != configuration["arms"].keys()):
        raise ValueError(f"Summary campaign sample or arm inventory differs for {name}")
    if samples is not None:
        missing.update(f"unmatched summary or published sample {name}/{label}"
                       for label in summary_samples.keys() ^ samples.keys())
    schedule = {f"{round_name}-{arm}": (round_name, arm)
                for round_name, order in configuration["schedule"] for arm in order}
    for label, summary in summary_samples.items():
        round_name, arm = schedule[label]
        if summary["arm"] != arm or summary["round"] != round_name:
            raise ValueError(f"Summary sample arm or round differs for {name}/{label}")
        if samples is not None and label in samples:
            sample = samples[label]
            if (summary["result_sha256"] != sample["original"]["result.json.gz"]
                    or summary["mission_identity"] != sample["mission_identities"][0]):
                raise ValueError(f"Summary sample identity differs for {name}/{label}")
        pairs = comparisons.get(label, {})
        required = {"m3"} if arm == "disabled" else {"m3", "disabled"}
        if pairs.keys() - required:
            raise ValueError(f"Unexpected summary comparison for {name}/{label}")
        missing.update(f"summary comparison {name}/{label}/{pair}" for pair in required - pairs.keys())


def build(root, *, partial=False):
    artifacts = inventory(root)
    study = child(root, STUDY)
    missing = set(REQUIRED) - artifacts.keys()
    reference, contract = m3_reference(root, missing)
    sources = study_sources(study, artifacts, missing)
    tables = check_tables(study, artifacts, contract)
    published, sources["campaigns"] = publications(root, artifacts, tables, reference, missing)
    if missing and not partial:
        raise ValueError("Incomplete M4 evidence: " + ", ".join(sorted(missing)))
    return dict(schema=SCHEMA, status="partial" if partial else "complete", missing=sorted(missing),
                source=identity(sources), m3_reference=identity(list(reference.values())),
                protocol=identity([artifacts[name] for name in sorted(PROTOCOLS) if name in artifacts]),
                campaigns=published, artifacts=list(artifacts.values()))


def verify(root, recorded, *, partial=False):
    if recorded["schema"] != SCHEMA or recorded["status"] != ("partial" if partial else "complete"):
        raise ValueError("Evidence manifest schema or completion status differs")
    expected = build(root, partial=partial)
    if expected != recorded:
        observed = {entry["path"]: entry for entry in recorded["artifacts"]}
        actual = {entry["path"]: entry for entry in expected["artifacts"]}
        differences = sorted(path for path in observed.keys() | actual.keys()
                             if observed.get(path) != actual.get(path))
        raise ValueError("Evidence inventory differs: " + (", ".join(differences) or "manifest bindings or structure"))
    return len(expected["artifacts"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the evidence manifest")
    parser.add_argument("--partial", action="store_true", help="Write or verify a draft explicitly marked partial")
    args = parser.parse_args()
    try:
        study = child(ROOT, STUDY)
        if args.write:
            manifest = build(ROOT, partial=args.partial)
            atomic(child(study, MANIFEST), canonical(manifest))
            count = len(manifest["artifacts"])
        else:
            manifest = read_json(study, MANIFEST)
            count = verify(ROOT, manifest, partial=args.partial)
        action = "Wrote" if args.write else "Verified"
        status = "partial" if args.partial else "complete"
        print(f"{action} {status} M4 evidence inventory ({count} files).")
    except (OSError, ValueError, TypeError, KeyError, EOFError, BadZipFile) as error:
        parser.exit(1, f"Invalid M4 evidence manifest: {error}\n")


if __name__ == "__main__":
    main()
