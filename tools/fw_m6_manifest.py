"""Write and verify the M6 evidence inventory without running any solvers."""

import argparse
from hashlib import sha256
from pathlib import Path
import re
from stat import S_ISREG
from zipfile import BadZipFile

from tools import fw_m5_manifest as archive


ROOT = Path(__file__).resolve().parents[1]
STUDY = "docs/studies/fw-integration/m6"
MANIFEST = archive.MANIFEST
SCHEMA = "fw-m6-evidence-v1"
PRESSURE_RELEASE = "performance/release/release.json"
PRESSURE_SCHEMA = "fw-m6-pressure-release-v1"
SEALED_M5 = "docs/studies/fw-integration/m5/manifest.json"
FOLLOWUP_M5 = "docs/studies/fw-integration/m5-follow-up"
M3_REFERENCE = "docs/studies/fw-integration/m3/expanded/requests/expanded-cold/release.json"
REQUIRED = ("RELEASE.md", "performance/README.md", PRESSURE_RELEASE)

# Bind the saved reader, its entry points, and M6 reproducibility tools separately
# from the released study bytes. Frozen numerical source is bound by each archive.
SOURCE_PINS = (
    "docs/FW_ENGINEERING_REVIEW.md",
    "docs/FW_RESULTS_AND_DIAGNOSTICS.md",
    "docs/FW_SAVED_READER.md",
    "src/planeopt/fw_archive_comparison.py",
    "src/planeopt/fw_archive_sources.py",
    "src/planeopt/fw_archive_sweep.py",
    "src/planeopt/fw_results.py",
    "src/planeopt/fw_results_adapters.py",
    "src/planeopt/fw_results_archive.py",
    "src/planeopt/fw_results_observation.py",
    "src/planeopt/fw_successor_client.py",
    "src/planeopt/fw_successor_mission.py",
    "src/planeopt/fw_successor_roster.py",
    "src/planeopt/fw_successor_service.py",
    "src/planeopt/fw_successor_stability_view.py",
    "src/planeopt/fw_successor_store.py",
    "src/planeopt/fw_successor_vsm_events.py",
    "src/planeopt/fw_variant_comparison.py",
    "src/planeopt/mvp_screen_service.py",
    "src/planeopt/mvp_server.py",
    "tools/fw_m4_public.py",
    "tools/fw_m5_manifest.py",
    "tools/fw_m6_archive_prepare.py",
    "tools/fw_m6_cfd_handoff.py",
    "tools/fw_m6_cost.py",
    "tools/fw_m6_manifest.py",
    "tools/fw_m6_pressure.py",
    "tools/fw_m6_review_read.py",
    "tools/fw_m6_tern.py",
    "tools/fw_successor_benchmark.py",
    "tools/fw_successor_benchmark_replay.py",
)


def fingerprint(path, name, *, exact=False):
    if not exact:
        return archive.fingerprint(path, name)
    data = path.read_bytes()
    return dict(path=name, encoding="exact", bytes=len(data), sha256=sha256(data).hexdigest())


def inventory(study):
    def fail(error):
        raise error

    artifacts = {}
    for directory, subdirs, files in study.walk(on_error=fail):
        for basename in subdirs + files:
            path = directory / basename
            name = path.relative_to(study).as_posix()
            if archive.linked(path):
                raise ValueError(f"Symlink or junction in M6 evidence: {name}")
            if "\\" in basename or ":" in basename:
                raise ValueError(f"Invalid portable M6 evidence path: {name}")
            if basename in files:
                if not S_ISREG(path.stat().st_mode):
                    raise ValueError(f"Unsupported M6 filesystem entry: {name}")
                if name != MANIFEST:
                    # These JSON bytes are also hashed directly by the offline readers.
                    exact = name == PRESSURE_RELEASE or (
                        path.suffix == ".json" and name.startswith(("review/inputs/", "cfd/rehearsal/"))
                    )
                    artifacts[name] = fingerprint(path, f"{STUDY}/{name}", exact=exact)
    return dict(sorted(artifacts.items()))


def pin(root, name, *, optional=False, schema=None, status=None, exact=False):
    path = archive.checked_path(root, name)
    if optional and not path.exists():
        return None
    if not path.is_file():
        raise ValueError(f"Missing or unsupported evidence file: {name}")
    if schema:
        record = archive.read_json(path)
        if record.get("schema") != schema or (status and record.get("status") != status):
            raise ValueError(f"Unexpected evidence schema or status: {name}")
    return fingerprint(path, name, exact=exact)


def check_pressure(root, study, artifacts):
    release = archive.read_json(study / PRESSURE_RELEASE)
    if not isinstance(release, dict) or release.get("schema") != PRESSURE_SCHEMA or set(release) != {
        "schema", "reference", "chunks", "objects", "sample", "report",
    }:
        raise ValueError("Invalid constrained request release index")
    if release["reference"] is not None:
        if archive.digest_key(release["reference"]) != pin(root, M3_REFERENCE, exact=True)["sha256"]:
            raise ValueError("Constrained request reference digest differs")

    missing = set()
    if not archive.check_chunks(study, "performance", release, artifacts, missing):
        raise ValueError("Constrained request release has no chunks")
    if missing:
        raise ValueError("Missing constrained request chunks: " + ", ".join(sorted(missing)))

    files, report = release["sample"]["files"], release["report"]
    result = archive.digest_key(files["result.json.gz"])
    objects = release["objects"]
    if (report.get("label") != "pressure-cold" or report.get("result_sha256") != result
            or any(archive.digest_key(key) not in objects for key in files.values())):
        raise ValueError("Constrained request sample index differs from its report or object index")


def git_revision(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise ValueError("Plane UI revision must be a full lowercase Git SHA-1")
    return value


def build(root, *, ui_revision):
    ui_revision = git_revision(ui_revision)
    study = archive.checked_path(root, STUDY)
    if not study.is_dir():
        raise ValueError(f"Missing M6 evidence directory: {STUDY}")
    artifacts = inventory(study)
    missing = [name for name in REQUIRED if not artifacts.get(name, {}).get("bytes")]
    if missing:
        raise ValueError("Incomplete M6 release: " + ", ".join(missing))
    check_pressure(root, study, artifacts)
    upstream = {
        "sealed_m5_manifest": pin(root, SEALED_M5, schema=archive.SCHEMA, status="complete"),
        "m5_followup_manifest": pin(root, f"{FOLLOWUP_M5}/manifest.json", optional=True,
                                    schema="fw-m5-follow-up-evidence-v1", status="complete"),
        "m5_followup_release": pin(root, f"{FOLLOWUP_M5}/release/release.json", optional=True,
                                   schema="fw-m4-offline-publication-v1"),
    }
    return dict(schema=SCHEMA, status="complete", plane_ui_revision=ui_revision, upstream=upstream,
                source=[pin(root, name) for name in SOURCE_PINS], artifacts=list(artifacts.values()))


def verify(root, observed, *, ui_revision=None):
    if not isinstance(observed, dict) or observed.get("schema") != SCHEMA or observed.get("status") != "complete":
        raise ValueError("Unsupported or incomplete M6 inventory")
    recorded = git_revision(observed.get("plane_ui_revision"))
    if ui_revision is not None and git_revision(ui_revision) != recorded:
        raise ValueError("Plane UI revision differs from the recorded revision")
    expected = build(root, ui_revision=recorded)
    if expected != observed:
        old = {item["path"]: item for item in observed["artifacts"] + observed["source"]}
        new = {item["path"]: item for item in expected["artifacts"] + expected["source"]}
        differences = sorted(path for path in old.keys() | new.keys() if old.get(path) != new.get(path))
        differences.extend(name for name, value in expected["upstream"].items()
                           if observed["upstream"].get(name) != value)
        raise ValueError("M6 evidence inventory differs: " + (", ".join(differences) or "inventory structure"))
    return len(expected["artifacts"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Write the complete evidence inventory")
    parser.add_argument("--ui-revision", help="Full Git SHA-1 of the companion Plane UI checkout")
    args = parser.parse_args()
    if args.write and args.ui_revision is None:
        parser.error("--write requires --ui-revision")
    try:
        path = archive.checked_path(ROOT, f"{STUDY}/{MANIFEST}")
        if args.write:
            manifest = build(ROOT, ui_revision=args.ui_revision)
            archive.write_manifest(path, manifest)
            count = len(manifest["artifacts"])
        else:
            count = verify(ROOT, archive.read_json(path), ui_revision=args.ui_revision)
        action = "Wrote" if args.write else "Verified"
        print(f"{action} complete M6 evidence inventory ({count} files).")
    except (AttributeError, BadZipFile, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Invalid M6 evidence inventory: {error}\n")


if __name__ == "__main__":
    main()
