"""Authenticate the local M9 saved B19 indexes and emit path-free audit results."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from functools import lru_cache
from gzip import GzipFile
from importlib import import_module
from io import BytesIO, StringIO
import json
from math import isfinite
import os
from pathlib import Path, PurePosixPath
import re
import stat
from subprocess import DEVNULL, check_output, run
import sys

import handoff
import identity
from identity import candidate, require


B19_MANIFEST = "5f792e47bfa8e7a593c3b30a99fe5097a18f30f664b6c75d018d9e4fc3deac31"
RUN = re.compile(r"fw_routine-[0-9a-f]{32}\Z")
GZIP_HEADER = bytes.fromhex("1f8b08000000000002ff")
MAX_MANIFEST = 128 * 1024
MAX_COMPRESSED = 8 * 1024**2
MAX_SAVED = 32 * 1024**2
DIR_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
FILE_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def configure_git():
    """Use the linked Windows repository's public Git object store from WSL."""
    root = Path(__file__).resolve().parents[5]
    test = run(("git", "cat-file", "-t", identity.PIN), cwd=root, stdout=DEVNULL, stderr=DEVNULL)
    if test.returncode == 0:
        return
    windows = check_output(("git.exe", "rev-parse", "--path-format=absolute", "--git-common-dir"),
                           cwd=root, stderr=DEVNULL).decode().strip()
    common = check_output(("wslpath", "-u", windows), stderr=DEVNULL).decode().strip()
    os.environ["GIT_DIR"] = common


@contextmanager
def directory(path, *, parent=None):
    descriptor = os.open(path, DIR_FLAGS, dir_fd=parent)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


@contextmanager
def confined_bundle(directory_path):
    require(sys.platform.startswith("linux"), "saved bundle replay requires Linux")
    path = Path(directory_path).expanduser().absolute()
    home = Path.home()
    require(".." not in path.parts and path != home and path.is_relative_to(home), "bundle must be under local home")
    descriptor = os.open("/", DIR_FLAGS)
    try:
        home_device = None
        for depth, part in enumerate(path.parts[1:], start=2):
            child = os.open(part, DIR_FLAGS, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
            if depth == len(home.parts):
                home_device = os.fstat(descriptor).st_dev
        info = os.fstat(descriptor)
        require(info.st_dev == home_device and info.st_uid == os.getuid() and info.st_mode & 0o077 == 0,
                "bundle must be owner-only on local home storage")
        yield descriptor
    finally:
        os.close(descriptor)


def read_regular(descriptor, name, bound):
    with os.fdopen(os.open(name, FILE_FLAGS, dir_fd=descriptor), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_dev == os.fstat(descriptor).st_dev
                and 0 < info.st_size <= bound, "invalid bundle file type or size")
        data = stream.read(bound + 1)
        require(len(data) == info.st_size, "bundle file size changed")
    return data


@lru_cache(maxsize=1)
def b19_anchors():
    configure_git()
    report, details = identity.load()
    identity.audit_report_identity(report, details, {"package": {"model_sha256": candidate.MODEL_HASH}})
    files = handoff.reference_bytes()
    reduced, manifest = candidate.load_reduced()
    reference = candidate.decode(reduced[f"designs/flying-wing-1/runs/{manifest['run_id']}/result.json"])
    return dict(
        key="b19", manifest_sha=B19_MANIFEST, report_sha=identity.REPORT_SHA, report=report,
        details=identity.index([row for row in details if row["kind"] == "attempt"], "id"),
        source_files=files, reference=reference,
    )


def verify_manifest(raw, anchors):
    report = anchors["report"]
    manifest = candidate.decode(candidate.verified(raw, anchors["manifest_sha"], "saved exchange manifest"))
    header = dict(
        schema="fw-m9-saved-result-exchange-v1", key=anchors["key"], workload=report["workload"], purpose=report["purpose"],
        scope="private_saved", saved_results_in_bundle=True, audit_sha256=anchors["report_sha"],
        source_revision=report["source"], wheel_sha256=report["service_wheel_sha256"],
        capture_index_sha256=report["exact_artifact_sha256"]["capture_index"],
        operator_plan_sha256=report["exact_artifact_sha256"]["plan"],
    )
    require(manifest.keys() == header.keys() | {"attempts", "files"} and all(manifest[key] == value for key, value in header.items())
            and manifest["saved_results_in_bundle"] is True, "private exchange campaign linkage differs")
    saved_entries = {}
    require(len(manifest["attempts"]) == len(report["attempts"]), "saved exchange attempt denominator differs")
    for row, attempt in zip(manifest["attempts"], report["attempts"], strict=True):
        saved, artifacts = attempt["saved"], attempt["artifact_sha256"]
        expected = {key: attempt[key] for key in ("id", "arm", "round", "original_attempt_sha256")}
        expected.update(saved_result_sha256=saved["saved_result_sha256"], saved_scheduler_sha256=saved["scheduler_sha256"],
                        returned_result_sha256=artifacts["result"], request_sha256=artifacts["request"], preview_sha256=artifacts["preview"])
        require(row == expected and attempt["status"] == "completed"
                and len({row["saved_result_sha256"], row["saved_scheduler_sha256"], row["returned_result_sha256"]}) == 3,
                "saved exchange attempt linkage differs")
        identifier = row["id"]
        require(re.fullmatch(r"[a-z0-9-]+", identifier) and identifier not in saved_entries, "invalid exchange attempt identity")
        for kind in ("request", "preview"):
            payload = anchors["source_files"][f"{row['arm']}/{kind}.json.gz"]
            require(candidate.digest(payload) == row[f"{kind}_sha256"], "attempt does not bind nominated request or preview bytes")
        item = manifest["files"][f"{identifier}/result.json.gz"]
        require(item.keys() == {"bytes", "gzip_bytes", "gzip_sha256", "private_disclosure_counts", "sha256"}
                and item["sha256"] == row["saved_result_sha256"] and identity.DIGEST.fullmatch(item["gzip_sha256"])
                and type(item["bytes"]) is int and 0 < item["bytes"] <= MAX_SAVED
                and type(item["gzip_bytes"]) is int and 0 < item["gzip_bytes"] <= MAX_COMPRESSED,
                "saved exchange member binding differs")
        saved_entries[identifier] = item
    require(manifest["files"].keys() == {f"{identifier}/result.json.gz" for identifier in saved_entries},
            "saved exchange has an extra or missing member")
    return saved_entries


def decode_saved(payload, spec):
    require(len(payload) == spec["gzip_bytes"] and payload.startswith(GZIP_HEADER)
            and candidate.digest(payload) == spec["gzip_sha256"], "compressed saved index differs from authenticated manifest")
    with GzipFile(fileobj=BytesIO(payload)) as packed:
        raw = packed.read(spec["bytes"] + 1)
    require(len(raw) == spec["bytes"] and candidate.digest(raw) == spec["sha256"],
            "decoded saved index differs from the sealed report")
    return candidate.decode(raw)


def verify_plan(saved, attempt, anchors):
    side = attempt["arm"]
    config = identity.CONFIGS[side]
    reference = anchors["reference"]
    revision = anchors["report"]["workload"]
    files = anchors["source_files"]
    request = candidate.decode(files[f"{side}/request.json.gz"])["arguments"]
    plan = candidate.decode(files[f"{side}/preview.json.gz"])
    preimage = saved["plan_fingerprint_input"]
    method = plan["configuration"]
    require(saved["schema"] == "fw-routine-result-v1" and saved["kind"] == "mission" and saved["status"] == "completed"
            and RUN.fullmatch(saved["run_id"]) and saved["parent_run_id"] is None and saved["investigation"] is None
            and saved["revision"] == request["candidate_revision"] == revision and saved["design_folder"] == request["design_folder"]
            and saved["engine"] == request["engine"] == candidate.ENGINE
            and saved["configuration"] == method == dict(id=config, fingerprint=candidate.CONFIGS[config]),
            "saved result deployment or status differs")
    require(preimage == plan["plan_fingerprint_input"] and preimage["cases"] == plan["cases"]
            and preimage["work_bounds"] == saved["work"]["bounds"] == plan["work_bounds"]
            and candidate.digest(candidate.canonical(preimage)) == saved["plan_fingerprint"] == plan["plan_fingerprint"]
            and saved["work"]["actual"] == attempt["work"], "saved result plan, bounds or realized work differs")
    mission = saved["mission"]
    declaration = saved["mission_declaration"]
    require(mission == reference["mission"] and declaration == reference["mission_declaration"] == request["mission_declaration"]
            and candidate.digest(candidate.canonical(mission)) == preimage["mission_sha256"]
            and candidate.digest(candidate.canonical(declaration)) == reference["bindings"]["mission_declaration_sha256"],
            "saved result physical mission differs")
    mission_result = saved["mission_result"]
    mission_identity = mission_result["identity_data"]
    require(candidate.digest(candidate.canonical(mission_identity)) == mission_result["identity"]
            and mission_identity["mission"] == preimage["mission_sha256"]
            and mission_identity["quantities"] == mission["quantities"] and mission_identity["run_id"] == saved["run_id"],
            "saved mission result identity differs")
    expected_bindings = reference["bindings"] | {"configuration": method}
    if side == "d":
        expected_bindings.pop("experiment")
    require(saved["bindings"] == expected_bindings and saved["input_hashes"] == expected_bindings["input_hashes"]
            and expected_bindings["model_sha256"] == candidate.MODEL_HASH and preimage["resource_policy"] == candidate.RESOURCES,
            "saved result runtime or input hashes differ")
    deployment = saved["solver_deployment"]
    flow = deployment["flow5"]
    require(deployment["host"] == "linux" and deployment["gaps"] == [] and deployment["avl"]["sha256"] == candidate.AVL
            and flow["worker"]["sha256"] == candidate.FLOW_WORKER
            and {key: row["sha256"] for key, row in flow["libraries"].items()} == candidate.FLOW_LIBS
            and saved["vsm"]["solver"] == expected_bindings["methods"]["vsm"]["solver"],
            "saved AVL, Flow5 or VSM deployment keys differ")
    require(saved["scheduler_evidence"] == {"file": "scheduler.json", "sha256": attempt["saved"]["scheduler_sha256"]},
            "saved scheduler hash or filename differs")
    resources = saved["work"]["resources"]
    require(resources["numerical_workers"] == candidate.RESOURCES["workers"]
            and resources["math_threads_per_worker"] == candidate.RESOURCES["math_threads_per_worker"]
            and sorted(resources["allowed_cpus"]) == sorted(anchors["report"]["host_policy"]["cpu_affinity"]),
            "saved realized resources differ from the approved arm")
    return plan


def verify_objects(saved, detail, attempt, plan):
    inventory = detail["original_files"]
    reported = attempt["saved"]
    require(len(inventory) == reported["original_file_count"] and identity.compact_sha(inventory) == reported["original_inventory_sha256"]
            and all(identity.DIGEST.fullmatch(sha) for sha in inventory.values())
            and inventory["result.json"] == detail["saved_result_sha256"] == reported["saved_result_sha256"]
            and inventory["scheduler.json"] == detail["scheduler_sha256"] == reported["scheduler_sha256"],
            "saved result or scheduler locator differs from the sealed file inventory")
    require({path.removeprefix("inputs/"): sha for path, sha in inventory.items() if path.startswith("inputs/")}
            == saved["bindings"]["snapshot_hashes"], "saved input snapshot does not bind the original inventory")
    objects = saved["blob_index"]
    require(len(objects) == reported["evidence_object_count"]
            and objects == {path.removeprefix("objects/"): path for path in inventory if path.startswith("objects/")}
            and all(identity.DIGEST.fullmatch(sha) and path == f"objects/{sha}" and inventory[path] == sha
                    for sha, path in objects.items()), "saved blob index is incomplete or has an invalid address")
    require(saved["vsm"]["blob"] in objects, "VSM object address is missing")
    native_attempts = 0
    for evidence in saved["evidence_index"].values():
        require(evidence.keys() == {"case", "attempts"} and evidence["case"] in objects,
                "dense case object address is missing")
        for identifier, node in evidence["attempts"].items():
            require(identifier.isdecimal() and node.keys() == {"state", "native", "intermediate_states"}
                    and node["state"] in objects and set(node["native"].values()) <= objects.keys()
                    and set(node["intermediate_states"]) <= objects.keys(), "native attempt object address is missing")
        native_attempts += len(evidence["attempts"])
    avl = saved["work"]["method_counts"]["avl"]
    require(native_attempts == avl["native_attempts_started"] == avl["native_attempts_reaped"]
            == attempt["external_work_by_method"]["avl"]["process_starts"],
            "saved attempts do not reconcile with the sealed AVL ledger")
    flow = saved["flow5"]
    flow_applicable = any(row["category"] == "flow5" and not row.get("gap") for row in plan["cases"])
    require(flow["enabled"] is flow_applicable, "Flow5 eligibility differs from frozen plan")
    if flow["enabled"]:
        require(flow["worker_sha256"] == candidate.FLOW_WORKER and flow["comparisons"].keys() == {"cruise", "climb"},
                "active Flow5 diagnostic identity differs")
        require(flow["mission_identity"] == saved["mission_result"]["identity"], "Flow5 mission identity differs")
    else:
        require(not flow["comparisons"], "excluded Flow5 has comparison evidence")
    for phase, comparison in flow["comparisons"].items():
        require(phase in {"cruise", "climb"} and comparison["artifacts"] and
                all(not PurePosixPath(name).is_absolute() and ".." not in PurePosixPath(name).parts
                    and inventory.get(f"flow5/{phase}/{name}") == sha for name, sha in comparison["artifacts"].items()),
                "Flow5 artifact locators differ from the sealed inventory")


def verify_cases(saved, plan, detail):
    observed = detail["cases"]
    planned = identity.index(plan["cases"], "case_id")
    rows = identity.index(saved["cases"], "case_id")
    records = saved["mission_result"]["records"]
    evidence = saved["evidence_index"]
    aliases = {key: row["alias_of"] for key, row in planned.items() if row.get("alias_of")}
    require(list(rows) == list(planned) and rows.keys() == observed.keys()
            and records.keys() == rows.keys() - identity.DIAGNOSTICS and evidence.keys() == records.keys() - aliases.keys()
            and not saved["omissions"] and not saved["mission_result"]["omitted"], "saved mission case coverage differs")
    for key, row in rows.items():
        want, projection = planned[key], observed[key]
        require(all(row.get(field) == value for field, value in want.items())
                and identity.compact_sha(row) == projection["public_case_sha256"]
                and row["category"] == projection["category"] and row["support"] == projection["support"],
                "saved case condition or published case digest differs")
        if key in identity.DIAGNOSTICS:
            continue
        record = records[key]
        observation = record["observation_hashes"]
        require(record["id"] == key and record["condition"] == row["condition"]
                and record["phase"] == row["category"] and record["mode"] == row["mode"]
                and observation == projection["observation_hashes"] and observation.keys() == {"full", "summary"}
                and identity.DIGEST.fullmatch(observation["full"])
                and candidate.digest(candidate.canonical(record["state"])) == observation["summary"],
                "saved mission record or retained state digest differs")
        wanted_support = ("excluded" if want.get("gap") else
                          "direct" if record["state"]["status"] == "supported" else "unresolved")
        require(row["support"] == wanted_support and bool(want.get("gap")) == bool(record["dispatch_gap"]),
                "saved record decision support differs")
        if key in aliases:
            source = aliases[key]
            parent = records[source]
            require(record["execution"] == "reused" and record["shared_from"] == projection["reused_from_case"] == source
                    and parent["execution"] == "dispatched" and observation == parent["observation_hashes"]
                    and record["state"] == parent["state"] and row["source_ids"] == rows[source]["source_ids"]
                    and projection["reused_dense_case_object_sha256"] == evidence[source]["case"]
                    and projection["reused_native_evidence_pointer"] == f"/evidence_index/{source}",
                    "saved reuse does not bind the plan-authorized source")
        else:
            execution = "declared-gap" if want.get("gap") else "dispatched"
            require(record["execution"] == execution and record["shared_from"] is None
                    and evidence[key]["case"] == projection["dense_case_object_sha256"]
                    and projection["native_evidence_pointer"] == f"/evidence_index/{key}",
                    "saved dense case differs from the sealed case locator")
            state = record["state"]
            retained_attempts = evidence[key]["attempts"]
            selected = [] if state.get("state_id") is None else [state["state_id"]]
            if record["phase"] == "roll":
                selected.extend(item["state_id"] for item in state.get("attempts", ()))
            require(len(retained_attempts) == record["counts"].get("process_starts", 0)
                    and {str(identifier) for identifier in selected} <= retained_attempts.keys(),
                    "saved case attempt ledger or selected point address differs")
    require(len({item["case"] for item in evidence.values()}) == len(evidence), "multiple saved cases claim one dense address")
    return dict(support=dict(Counter(row["support"] for row in rows.values())), cases=len(rows), mission_records=len(records),
                aliases=len(aliases), object_locators=len(saved["blob_index"]))


def authenticate(saved, attempt, anchors):
    detail = anchors["details"][attempt["id"]]
    plan = verify_plan(saved, attempt, anchors)
    verify_objects(saved, detail, attempt, plan)
    return verify_cases(saved, plan, detail)


def _verified_documents(bundle_dir, anchors):
    with confined_bundle(bundle_dir) as root:
        entries = verify_manifest(read_regular(root, "manifest.json", MAX_MANIFEST), anchors)
        require(set(os.listdir(root)) == entries.keys() | {"manifest.json"}, "saved exchange directory inventory differs")
        run_ids = set()
        for attempt in anchors["report"]["attempts"]:
            identifier = attempt["id"]
            with directory(identifier, parent=root) as member:
                require(os.fstat(member).st_dev == os.fstat(root).st_dev and os.listdir(member) == ["result.json.gz"],
                        "saved exchange member directory inventory differs")
                saved = decode_saved(read_regular(member, "result.json.gz", MAX_COMPRESSED), entries[identifier])
            summary = authenticate(saved, attempt, anchors)
            require(saved["run_id"] not in run_ids, "saved exchange repeats a run identity")
            run_ids.add(saved["run_id"])
            yield identifier, saved, summary


def iter_saved(bundle_dir):
    """Yield (public attempt ID, authenticated saved dict), in sealed order."""
    for identifier, saved, _ in _verified_documents(bundle_dir, b19_anchors()):
        yield identifier, saved


def safe_summary(value):
    """Reject path-like and uncontrolled values in downstream public output."""
    if value is None or type(value) in (bool, int):
        return
    if type(value) is float:
        require(isfinite(value), "summary contains a nonfinite value")
        return
    if type(value) is str:
        tokens = value.split()
        require(all("/" not in token or token.rstrip(",.;:") in {"m/s", "1/rad", "rad/s", "1/s"} for token in tokens)
                and "\\" not in value and all(ord(char) >= 32 for char in value)
                and not re.search(r"(?i)(?:file:|password=|token=|gh[pousr]_|github_pat_|PRIVATE KEY)", value),
                "summary contains an unsafe string")
        return
    if type(value) is dict:
        for name, item in value.items():
            require(type(name) is str, "summary contains a nontext key")
            safe_summary(name)
            safe_summary(item)
        return
    require(type(value) in (tuple, list), "summary contains an unsupported value")
    for item in value:
        safe_summary(item)


class QuietArguments(ArgumentParser):
    def error(self, _message):
        self.exit(2, "Invalid saved replay arguments. Use --help for the public invocation.\n")


def main():
    parser = QuietArguments(description=__doc__)
    parser.add_argument("bundle_dir", type=Path, help="locally authorized saved-index bundle")
    parser.add_argument("--identity-only", action="store_true", help="authenticate without downstream physics or decisions")
    args = parser.parse_args()
    stage = "authentication"
    try:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            anchors = b19_anchors()
            peers = {} if args.identity_only else {name: import_module(f"saved_{name}") for name in ("decisions", "physics")}
            per_attempt = {}
            downstream = {name: {} for name in peers}
            for identifier, saved, summary in _verified_documents(args.bundle_dir, anchors):
                per_attempt[identifier] = summary
                for name, module in peers.items():
                    stage = name
                    downstream[name][identifier] = module.audit_saved(identifier, saved)
                stage = "authentication"
            pairs = {}
            for name, module in peers.items():
                stage = name
                if hasattr(module, "audit_pairs"):
                    pairs[name] = module.audit_pairs(downstream[name])
            result = dict(authenticated=per_attempt, downstream=downstream, pairs=pairs,
                          scheduler_bodies_present=False, native_object_bodies_present=False)
            stage = "output"
            safe_summary(result)
    except Exception:
        parser.exit(2, f"Saved index replay stopped during {stage}. Details withheld.\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
