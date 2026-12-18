"""Inventory and verify the sibling M5 follow-up without running solvers."""

import argparse
import gzip
from hashlib import sha256
import json
import tarfile
from zipfile import BadZipFile, ZipFile

from tools import fw_m5_manifest as archive


STUDY = "docs/studies/fw-integration/m5-follow-up"
SEALED = f"{archive.STUDY}/{archive.MANIFEST}"
SCHEMA = "fw-m5-follow-up-evidence-v1"
CAMPAIGN = "m5-follow-up"
ARMS = ("promoted-stock", "earlier-cruise", "fresh-workers", "native-avl")
PAIRS = ("earlier-cruise", "worker-lifetime", "native-avl")
RELEASE = "release/release.json"
NATIVE_PROTOCOL = "271ec2d8"
VELOCITY = "native/velocity-evidence.tar.gz"
REQUIRED = (
    ".gitattributes", "README.md", "campaign-protocol.md", "cruise-policy-replay.json", "cruise-policy-replay.md",
    "manifest.md", "verification.md", "host/telemetry.jsonl", "host/rollup.json",
    "native/protocol.md", "native/velocity.md", VELOCITY, "recovery/README.md", "recovery/native-stale.json",
    "cfd/bare-protocol.md", "cfd/bare.md", "cfd/bare-evidence.tar.gz",
)


def isolated_binding(study, entry):
    with tarfile.open(archive.checked_path(study, VELOCITY), mode="r:gz") as evidence:
        with evidence.extractfile("build/build.json") as stream:
            build = json.load(stream)
        with evidence.extractfile("report.json") as stream:
            capture = stream.read()
    report = json.loads(capture)
    if report.get("eligible") is not True:
        raise ValueError("The isolated velocity evidence does not authorize an eligible full arm")
    return dict(
        archive_sha256=entry["sha256"], report_sha256=sha256(capture).hexdigest(),
        stock_avl_sha256=archive.digest_key(build["stock"]), candidate_avl_sha256=archive.digest_key(build["private"]),
    )


def comparison_document(study, release):
    campaign = release["campaigns"][CAMPAIGN]
    locator = campaign["metadata"].get("comparison.json")
    if locator is None:
        return None
    digest = locator["public"]
    data = bytearray()
    for number, member in release["objects"][digest]:
        path = archive.checked_path(study, f"release/chunks/{number}.zip")
        if not path.is_file():
            return None
        with ZipFile(path) as chunk:
            data.extend(chunk.read(member))
    raw = gzip.decompress(data)
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Public comparison object differs from its content address")
    return json.loads(raw)


def check_comparison(study, artifacts, isolated):
    if RELEASE not in artifacts:
        return
    release = archive.read_json(archive.checked_path(study, RELEASE))
    if release["reference"] is not None:
        raise ValueError("The follow-up release must contain its own objects")
    campaign = release["campaigns"][CAMPAIGN]
    schedule = [[round_name, list(ARMS if index % 2 == 0 else ARMS[::-1])]
                for index, round_name in enumerate(archive.ROUNDS)]
    order = [f"{round_name}-{arm}" for round_name, arms in schedule for arm in arms]
    if campaign["schedule"] != order:
        raise ValueError("Follow-up samples are out of frozen round order")
    comparison = comparison_document(study, release)
    if comparison is None:
        return
    if (comparison["experiment"] != CAMPAIGN or set(comparison["arms"]) != set(ARMS)
            or comparison["schedule"] != schedule):
        raise ValueError("Public comparison lacks the frozen follow-up arm order")
    if isolated is not None:
        check_native_approval(comparison, isolated)
    for round_name in archive.ROUNDS:
        stock = campaign["samples"].get(f"{round_name}-promoted-stock")
        candidate = campaign["samples"].get(f"{round_name}-native-avl")
        if stock and candidate and stock["mission_identities"][0] == candidate["mission_identities"][0]:
            raise ValueError(f"Stock and private AVL mission identities coincide in {round_name}")


def check_native_approval(comparison, isolated):
    stock = isolated["stock_avl_sha256"]
    candidate = isolated["candidate_avl_sha256"]
    approval = f'M5FU-{NATIVE_PROTOCOL}-{isolated["archive_sha256"]}-{candidate}'
    if (
        comparison["avl_sha256"] != stock or comparison["arms"]["native-avl"]["avl_sha256"] != candidate
        or candidate == stock or comparison.get("native_approval") != approval
    ):
        raise ValueError("Native full-arm binding does not identify the verified isolated velocity evidence")


def build(root, *, partial=False):
    study = archive.checked_path(root, STUDY)
    artifacts = archive.inventory(root, STUDY)
    missing = set(REQUIRED) - artifacts.keys()
    sealed_path = archive.checked_path(root, SEALED)
    sealed = None
    if sealed_path.is_file():
        if archive.read_json(sealed_path)["schema"] != archive.SCHEMA:
            raise ValueError("Unexpected sealed M5 manifest schema")
        sealed = archive.fingerprint(sealed_path, SEALED)
    else:
        missing.add(SEALED)
    isolated = isolated_binding(study, artifacts[VELOCITY]) if VELOCITY in artifacts else None
    campaign = archive.check_campaign(study, "", ARMS, artifacts, missing, pairs=PAIRS, campaign_name=CAMPAIGN)
    check_comparison(study, artifacts, isolated)
    if missing and not partial:
        raise ValueError("Incomplete follow-up evidence: " + ", ".join(sorted(missing)))
    return dict(
        schema=SCHEMA, status="partial" if partial else "complete", missing=sorted(missing),
        sealed_m5_manifest=sealed, isolated_velocity=isolated, campaign=campaign, artifacts=list(artifacts.values()),
    )


def verify(root, observed, *, partial=False):
    expected = build(root, partial=partial)
    if observed != expected:
        old = {item["path"]: item for item in observed.get("artifacts", [])}
        new = {item["path"]: item for item in expected["artifacts"]}
        differences = sorted(path for path in old.keys() | new.keys() if old.get(path) != new.get(path))
        if observed.get("sealed_m5_manifest") != expected["sealed_m5_manifest"]:
            differences.append(SEALED)
        raise ValueError("Follow-up inventory differs: " + (", ".join(differences) or "manifest status or bindings"))
    return len(expected["artifacts"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the sibling inventory")
    parser.add_argument("--partial", action="store_true", help="Write or verify an explicitly partial inventory")
    args = parser.parse_args()
    try:
        path = archive.checked_path(archive.ROOT, f"{STUDY}/{archive.MANIFEST}")
        if args.write:
            manifest = build(archive.ROOT, partial=args.partial)
            archive.write_manifest(path, manifest)
            count = len(manifest["artifacts"])
        else:
            count = verify(archive.ROOT, archive.read_json(path), partial=args.partial)
        action = "Wrote" if args.write else "Verified"
        print(f"{action} M5 follow-up evidence inventory ({count} files).")
    except (BadZipFile, tarfile.TarError, EOFError, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Invalid follow-up evidence manifest: {error}\n")


if __name__ == "__main__":
    main()
