"""Audit the frozen M2 workload rerun on the M3 starting revision."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

import fw_m2_accumulated_audit as audit
import fw_m2_accumulated_replay as replay
from fw_m2_manifest import verify as verify_manifest


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/studies/fw-integration"
SOURCE = "f70728d37383ebdd43f738e96f16a53393c40ead"
ARCHIVES = {
    "refresh-evidence.tar.gz": "e14434f4e72c8569a98c23f5424fcdb2767282670deea43dd09accb64a20a0ab",
    "refresh-nocache-1.tar.gz": "cb7b6484c83041ef35897b0205698a675c58fce799e3c4a4f5e80607794fce34",
    "refresh-nocache-2.tar.gz": "2b0c5a1585a7fc207d49a2ad03ee67d977b13547d9eb04680c13040ad93cda41",
    "refresh-source.tar.gz": "a5e25496961b4c2fa572150bae6efbbb75df5d8d6c5c9f07819f520f462b740e",
}
REPEAT_HASH = "306fa521229cdf3892c4593582cf2c83952c32ce258333419bc04792d3f9980f"


def source_hashes(path):
    with tarfile.open(path) as bundle:
        audit.require(bundle.pax_headers.get("comment") == SOURCE, "Unexpected Git archive revision")
        return {member.name: sha256(bundle.extractfile(member).read()).hexdigest()
                for member in bundle if member.isfile()}


def verify_block(path, sources, baseline, earlier):
    with TemporaryDirectory() as directory, tarfile.open(path) as bundle:
        root = Path(directory)
        bundle.extractall(root, filter="data")
        records, attempts = replay.load_samples(root / "measurements.jsonl")
        manifest = records[0]
        audit.require(manifest["package_source_hashes"] == {
            key.removeprefix("src/planeopt/"): digest for key, digest in sources.items()
            if key.startswith("src/planeopt/")
        } and manifest["uv_lock_sha256"] == sources["uv.lock"], "Source or lock hash mismatch")
        for key in replay.FILES:
            audit.require(audit.digest(root / key) == sources[key], f"Source mismatch for {key}")
        for key, expected in earlier["bindings"].items():
            audit.require(manifest[key] == expected, f"Compared workload binding differs for {key}")
        physics = replay.verify(root, baseline, source=SOURCE)
        for key in ("cruise_profile", "vsm_curve"):
            audit.require(physics[key] == earlier["physics"][key], f"Physical evidence changed for {key}")
        rows = [audit.verify_row(root, attempt, manifest) for attempt in attempts]
        startup_s = {row["arm"]: row["elapsed_s"] for row in records if row.get("event") == "startup"}
        audit.require(all(isfinite(seconds) and seconds > 0 for seconds in startup_s.values()),
                      "Invalid per-arm server startup timing")
        last = datetime.fromisoformat(manifest["started_utc"])
        for attempt, row, checked in zip(attempts, rows, physics["attempts"], strict=True):
            started = datetime.fromisoformat(attempt["submitted_utc"])
            finished = datetime.fromisoformat(attempt["replied_utc"])
            audit.require(last <= started < finished and row["saved_bytes"] == checked["evidence_bytes"],
                          "Overlapping requests or inconsistent saved evidence sizes")
            last = finished
        warm, pairs = audit.aggregate(rows)
        hosts = [attempt[key] for attempt in attempts for key in ("system_before", "system_after")]
        host_bounds = {key: [min(values), max(values)] for key, values in (
            ("loadavg_1m", [host["loadavg"][0] for host in hosts]),
            ("available_gib", [host["available_bytes"] / 2**30 for host in hosts]),
            ("swap_gib", [host["swap_used_bytes"] / 2**30 for host in hosts]),
        )}
        if path.name == "refresh-evidence.tar.gz":
            printed = [f"{row['label']} {row['arm']} {row['receipt_s']} {row['result']['status']}" for row in attempts]
            audit.require((path.parent / "refresh-standard.stdout").read_text().splitlines() == printed
                          and (path.parent / "refresh-standard.stderr").read_bytes() == b"",
                          "Standard process streams disagree with the benchmark")
        return dict(startup_s=startup_s, rows=rows, warm=warm, paired_on_minus_off=pairs,
                    host_bounds=host_bounds, physics=physics)


def verify():
    m1 = STUDY / "m1/benchmark-replay.json"
    m2 = STUDY / "m2"
    m3 = STUDY / "m3"
    count, errors = verify_manifest(ROOT, json.loads((m2 / "manifest.json").read_bytes()))
    audit.require(count == 32 and not errors, f"M2 manifest verification failed: {errors}")
    earlier = audit.audit(m2 / "accumulated-evidence.tar.gz", m2 / "accumulated-repeat-evidence.tar.gz",
                          REPEAT_HASH, m1)
    frozen = (m2 / "accumulated-repeat-audit.json").read_bytes().replace(b"\r\n", b"\n")
    audit.require((json.dumps(earlier, indent=2, allow_nan=False) + "\n").encode() == frozen,
                  "M2 two-block audit changed")
    for name, digest in ARCHIVES.items():
        audit.require(audit.digest(m3 / name) == digest, f"Archive checksum mismatch for {name}")
    source = source_hashes(m3 / "refresh-source.tar.gz")
    baseline = json.loads(m1.read_bytes())[0]
    return dict(schema_version=1, solver_calls=0, source_revision=SOURCE, m2_manifest_artifacts=count,
                m2_audit_sha256=sha256(frozen).hexdigest(), archived_sha256=ARCHIVES,
                blocks={name: verify_block(m3 / name, source, baseline, earlier["repeat"])
                        for name in ARCHIVES if name != "refresh-source.tar.gz"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(verify(), indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
