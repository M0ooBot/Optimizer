"""Package exact M9 saved results privately and verified previews for a portable handoff."""

import argparse
from contextlib import contextmanager
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory


sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit import expected_attempts
from evidence import CANDIDATE, METHODS, MODEL, SOURCE, STOCK, WHEEL, require
from measure import canonical


SCHEMA = "fw-m9-saved-result-exchange-v1"
AUDIT_SCHEMA = "fw-m9-candidate-timing-audit-v1"
CAPTURE_SCHEMA = "fw-m9-stock-candidate-capture-v1"
SHA = re.compile(r"[0-9a-f]{64}\Z")
RUN = re.compile(r"fw_routine-[0-9a-f]{32}\Z")
ABSOLUTE = re.compile(r"(?<![\w:/])(?:file:/+|[A-Za-z]:[\\/]|\\\\|~[\\/]|/(?![./\s])[\w~.-])")
SECRET_TEXT = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:gh[pousr]_[A-Za-z0-9]{20,}|"
                         r"github_pat_[A-Za-z0-9_]{20,})\b|://[^ /]+:[^ /]+@")
SECRET_KEYS = {"access_token", "api_key", "authorization", "credential", "credentials", "password",
               "private_key", "refresh_token", "secret", "token"}
GZIP_HEADER = bytes.fromhex("1f8b08000000000002ff")


def digest(data):
    return sha256(data).hexdigest()


def bound(raw, expected):
    require(isinstance(expected, str) and SHA.fullmatch(expected) and digest(raw) == expected,
            "Artifact SHA-256 differs from its sealed binding")
    return raw


def regular(root, relative):
    """Stay inside the named tree without following a symlink into another volume."""
    suffix = Path(relative)
    require(not suffix.is_absolute() and suffix.parts and ".." not in suffix.parts, "Invalid evidence path")
    path = root.absolute()
    for parent in (*reversed(path.parents), path):
        require(stat.S_ISDIR(parent.lstat().st_mode), "Evidence root is not a plain directory")
    for component in suffix.parts[:-1]:
        path /= component
        require(stat.S_ISDIR(path.lstat().st_mode), "Evidence directory is missing or symlinked")
    path /= suffix.parts[-1]
    require(stat.S_ISREG(path.lstat().st_mode), "Evidence artifact is missing or symlinked")
    return path


def read_bound(root, name, expected):
    return bound(regular(root, name).read_bytes(), expected)


def read_audit(path, expected):
    report = json.loads(bound(path.read_bytes(), expected))
    require(report["schema"] == AUDIT_SCHEMA and report["campaign_completed"] is True
            and (report["candidate"], report["source"], report["service_wheel_sha256"],
                 report["model_sha256"], report["stock_avl_sha256"]) == (CANDIDATE, SOURCE, WHEEL, MODEL, STOCK),
            "Report does not describe a sealed completed candidate campaign")
    wing, purpose = report["workload"], report["purpose"]
    require((purpose == "nominal" and wing in {"b19", "b06"}) or (purpose == "constrained" and wing == "b19"),
            "Unexpected candidate campaign scope")
    workload = {"id": wing, "starting_arm": "r" if wing == "b06" else "d"}
    schedule = expected_attempts(workload, purpose)
    audited = report["attempts"]
    require(len(audited) == len(schedule), "Audit omits registered attempts")
    for row, step in zip(audited, schedule):
        require(all(row[key] == step[key] for key in ("id", "arm", "round")) and row["status"] == "completed"
                and all(SHA.fullmatch(value) for value in (row["original_attempt_sha256"],
                    row["saved"]["saved_result_sha256"], row["saved"]["scheduler_sha256"],
                    *(row["artifact_sha256"][name] for name in ("request", "preview", "result"))))
                and row["saved"]["saved_result_sha256"] != row["artifact_sha256"]["result"],
                "Audit lacks separate exact saved and returned evidence for an attempt")
    return report, "constrained" if purpose == "constrained" else wing


def campaign(report, capture):
    hashes = report["exact_artifact_sha256"]
    plan = json.loads(read_bound(capture, "operator-plan.json", hashes["plan"]))
    index = json.loads(read_bound(capture, "capture-index.json", hashes["capture_index"]))
    require(index["schema"] == CAPTURE_SCHEMA and index["plan_sha256"] == hashes["plan"]
            and index["completed"] is True and index["cleanup_failed"] is False and index["not_run"] == []
            and index["purpose"] == plan["purpose"] == report["purpose"]
            and index["clock_id"] == report["clock_id"], "Capture index does not match the sealed campaign audit")
    workload, = plan["workloads"]
    require(workload["id"] == report["workload"] and len(index["attempts"]) == len(report["attempts"]),
            "Capture index has different campaign work")
    attempts = []
    run_ids = set()
    for raw, audited in zip(index["attempts"], report["attempts"]):
        directory = Path(workload["id"]) / f"{audited['round']}-{audited['arm']}"
        index_copy = read_bound(capture, directory / "attempt.json", audited["original_attempt_sha256"])
        require(raw == json.loads(index_copy) and raw["status"] == audited["status"] == "completed"
                and raw["workload"] == workload["id"]
                and all(raw[key] == audited[key] for key in ("id", "arm", "round"))
                and not raw["failure"] and not raw.get("publication_failure") and not raw["wire_errors"],
                "Attempt record differs from the indexed successful capture")
        original = raw["publication"]
        require(RUN.fullmatch(original["run_id"]) and original["run_id"] not in run_ids
                and all(original[name] == audited["saved"][name] for name in ("saved_result_sha256", "scheduler_sha256")),
                "Published identity or hash differs from the completed saved readback")
        run_ids.add(original["run_id"])
        for artifact in ("request", "preview", "result"):
            pin = raw["artifacts"][artifact]
            require(pin == {"path": (directory / f"{artifact}.json").as_posix(),
                            "sha256": audited["artifact_sha256"][artifact]},
                    "Attempt artifact does not match its sealed path and hash")
        slot = workload["arms"][audited["arm"]]
        require(all(slot[name]["sha256"] == audited["artifact_sha256"][name] for name in ("request", "preview")),
                "Frozen input differs from the operator plan")
        attempts.append((audited, raw))
    return workload, attempts


def disclosure_findings(document):
    """Report only classes and counts so the scanner itself never exports path values."""
    result = {}

    def found(label):
        result[label] = result.get(label, 0) + 1

    def text(value):
        if ABSOLUTE.search(value):
            found("absolute_path_like_value")
        if SECRET_TEXT.search(value):
            found("credential_like_value")

    def walk(value):
        if isinstance(value, dict):
            for key, element in value.items():
                text(key)
                if key.lower().replace("-", "_") in SECRET_KEYS and element:
                    found("credential_named_field")
                walk(element)
        elif isinstance(value, list):
            for element in value:
                walk(element)
        elif isinstance(value, str):
            text(value)

    walk(document)
    return result


def expected_entries(report, scope):
    if scope == "private_saved":
        return {f"{row['id']}/result.json.gz": row["saved"]["saved_result_sha256"] for row in report["attempts"]}
    require(scope == "portable_previews", "Unknown evidence exchange scope")
    result = {}
    for row in report["attempts"]:
        for role in ("request", "preview"):
            name = f"{row['arm']}/{role}.json.gz"
            value = row["artifact_sha256"][role]
            require(result.setdefault(name, value) == value, "An arm changed its frozen request or preview")
    return result


def gzip_entry(stage, name, raw):
    path = stage / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream, GzipFile(filename="", mode="wb", fileobj=stream, compresslevel=9, mtime=0) as member:
        member.write(raw)
    compressed = path.read_bytes()
    require(compressed.startswith(GZIP_HEADER), "Unexpected deterministic gzip header")
    return dict(sha256=digest(raw), bytes=len(raw), gzip_sha256=digest(compressed), gzip_bytes=len(compressed))


def metadata(report, key, audit_sha, scope):
    return dict(schema=SCHEMA, key=key, workload=report["workload"], purpose=report["purpose"], scope=scope,
                audit_sha256=audit_sha, source_revision=SOURCE, wheel_sha256=WHEEL,
                capture_index_sha256=report["exact_artifact_sha256"]["capture_index"],
                operator_plan_sha256=report["exact_artifact_sha256"]["plan"],
                saved_results_in_bundle=(scope == "private_saved"),
                attempts=[dict(id=row["id"], arm=row["arm"], round=row["round"],
                               original_attempt_sha256=row["original_attempt_sha256"],
                               saved_result_sha256=row["saved"]["saved_result_sha256"],
                               returned_result_sha256=row["artifact_sha256"]["result"],
                               saved_scheduler_sha256=row["saved"]["scheduler_sha256"],
                               request_sha256=row["artifact_sha256"]["request"], preview_sha256=row["artifact_sha256"]["preview"])
                          for row in report["attempts"]])


@contextmanager
def new_bundle(output, *, private=False):
    output = output.absolute()
    require(not output.exists() and not output.is_symlink(), "Use a fresh exchange destination")
    if private:
        require(all(not (parent / ".git").exists() for parent in output.resolve().parents),
                "Private saved originals must stay outside Git worktrees")
    with TemporaryDirectory(prefix=".m9-exchange-", dir=output.parent) as scratch:
        stage = Path(scratch)
        yield stage
        output.mkdir(mode=0o700)
        for entry in stage.iterdir():
            if entry.name != "manifest.json":
                entry.rename(output / entry.name)
        (stage / "manifest.json").rename(output / "manifest.json")


def pack(args, report, key, *, private):
    workload, attempts = campaign(report, args.capture)
    scope = "private_saved" if private else "portable_previews"
    expected = expected_entries(report, scope)
    manifest = metadata(report, key, args.audit_sha256, scope)
    inventory = {}
    with new_bundle(args.output, private=private) as stage:
        for audited, raw in attempts:
            arm = audited["arm"]
            if private:
                design = args.d_design if arm == "d" else args.r_design
                run_id = raw["publication"]["run_id"]
                name = f"{audited['id']}/result.json.gz"
                original = read_bound(design, Path("runs") / run_id / "result.json", expected[name])
                saved = json.loads(original)
                require(saved["schema"] == "fw-routine-result-v1" and saved["kind"] == "mission"
                        and saved["run_id"] == run_id and saved["revision"] == workload["id"] and saved["status"] == "completed"
                        and saved["configuration"] == dict(zip(("id", "fingerprint"), METHODS[arm]))
                        and saved["scheduler_evidence"]["sha256"] == audited["saved"]["scheduler_sha256"]
                        and saved["bindings"]["model_sha256"] == MODEL and saved["bindings"]["input_hashes"] == workload["input_hashes"]
                        and saved["bindings"]["solver"]["executable_sha256"] == STOCK, "Saved bytes have unexpected campaign metadata")
                inventory[name] = gzip_entry(stage, name, original) | {"private_disclosure_counts": disclosure_findings(saved)}
            else:
                for role in ("request", "preview"):
                    name = f"{arm}/{role}.json.gz"
                    if name in inventory:
                        continue
                    original = read_bound(args.capture, raw["artifacts"][role]["path"], expected[name])
                    require(not disclosure_findings(json.loads(original)), "Path or credential pattern in proposed portable artifact")
                    inventory[name] = gzip_entry(stage, name, original)
        require(inventory.keys() == expected.keys(), "Exchange artifact inventory is incomplete")
        data = canonical(manifest | {"files": inventory}) + b"\n"
        (stage / "manifest.json").write_bytes(data)
    return dict(scope=scope, key=key, manifest_sha256=digest(data), artifacts=len(inventory))


def verify(args, report, key):
    raw = read_bound(args.bundle, "manifest.json", args.manifest_sha256)
    manifest = json.loads(raw)
    scope = manifest["scope"]
    expected = expected_entries(report, scope)
    inventory = manifest.pop("files")
    require(manifest == metadata(report, key, args.audit_sha256, scope) and inventory.keys() == expected.keys(),
            "Bundle manifest differs from the sealed campaign")
    actual, directories = set(), set()
    for path in args.bundle.rglob("*"):
        mode = path.lstat().st_mode
        require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), "Bundle contains a symlink or special file")
        entries = actual if stat.S_ISREG(mode) else directories
        entries.add(path.relative_to(args.bundle).as_posix())
    expected_dirs = {parent.as_posix() for name in inventory for parent in Path(name).parents if parent != Path(".")}
    require(actual == inventory.keys() | {"manifest.json"} and directories == expected_dirs,
            "Bundle has an unlisted or missing entry")
    for name, row in inventory.items():
        data = read_bound(args.bundle, name, row["gzip_sha256"])
        require(len(data) == row["gzip_bytes"] and data.startswith(GZIP_HEADER)
                and type(row["bytes"]) is int and row["bytes"] > 0 and row["sha256"] == expected[name],
                "Compressed artifact differs from its sealed byte inventory")
        with GzipFile(fileobj=BytesIO(data), mode="rb") as stream:
            original = stream.read(row["bytes"] + 1)
        require(len(original) == row["bytes"], "Uncompressed artifact length differs")
        bound(original, expected[name])
        findings = disclosure_findings(json.loads(original))
        require(findings == row.get("private_disclosure_counts", {}) if scope == "private_saved" else not findings,
                "Artifact disclosure scan differs from its exchange scope")
    return dict(scope=scope, key=key, manifest_sha256=digest(raw), artifacts=len(inventory), verified=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("handoff", "private-saved", "verify"):
        sub = commands.add_parser(name)
        sub.add_argument("--audit", type=Path, required=True)
        sub.add_argument("--audit-sha256", required=True)
        if name == "verify":
            sub.add_argument("--bundle", type=Path, required=True)
            sub.add_argument("--manifest-sha256", required=True)
        else:
            sub.add_argument("--capture", type=Path, required=True)
            sub.add_argument("--output", type=Path, required=True)
            if name == "private-saved":
                sub.add_argument("--d-design", type=Path, required=True)
                sub.add_argument("--r-design", type=Path, required=True)
    args = parser.parse_args()
    try:
        report, key = read_audit(args.audit, args.audit_sha256)
        result = (verify(args, report, key) if args.command == "verify"
                  else pack(args, report, key, private=args.command == "private-saved"))
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError) as error:
        message = str(error)
        parser.exit(2, (message if not isinstance(error, OSError) and not ABSOLUTE.search(message)
                        else f"Exchange could not be verified ({type(error).__name__})") + "\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
