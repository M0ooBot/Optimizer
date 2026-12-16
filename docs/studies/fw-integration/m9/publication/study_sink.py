"""Publication-only cost control for a dedicated M9 study process."""

from base64 import b64encode
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
from threading import Lock
from time import monotonic_ns
from zipfile import ZipFile


WHEEL_SHA = "e93ba564c65a25afef4b1ae459d1ecdf57ec39ae9a13a7e541031150d2512a50"
MODEL_SHA = "9d82a819adc1af30848341fd07c6064b1af289952fc1e4acfbf08598ff58062a"
STOCK_SHA = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
SERVICE = "planeopt.fw_successor_routine_service"
PUBLISH = "full-publish"
SINK = "publication-sink"
STUDY_MARKER = b"fw-m9-private-publication-study-v1\n"
ACTIVE_STUDY = Lock()
TIMING_KEYS = {"at", "started", "finished", "started_s", "finished_s", "completed_s", "elapsed_s",
               "timing_s", "timings_s", "native_s", "elapsed_s_total", "wall_s", "reduction_s"}
REQUEST_KEYS = {"run_id", "mission_run_id", "state_id", "observation_hashes"}
RUN_PATTERN = re.compile(r"\bfw_routine-[0-9a-f]{32}\b")
FORENSIC_BYTE_LIMIT = 8 * 1024 * 1024
FLOW_WORKER_FILES = {"worker.json", "worker.log"}


class _SinkFinished(BaseException):
    """Leave before the routine's committed event or public result is constructed."""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def require_deployment(service, wheel):
    require(service.__name__ == SERVICE and digest(wheel) == WHEEL_SHA,
            "Publication control requires the corrected M7 wheel")
    with ZipFile(wheel) as archive:
        source = archive.read("planeopt/fw_successor_routine_service.py")
    require(Path(service.__file__).read_bytes() == source, "Installed routine service differs from the approved wheel")


def physical(value, references):
    """Remove identified request identities and performance clocks from comparison data."""
    if isinstance(value, dict):
        return {key: physical(item, references) for key, item in value.items()
                if key not in TIMING_KEYS and key not in REQUEST_KEYS}
    if isinstance(value, list):
        return [physical(item, references) for item in value]
    if isinstance(value, str):
        return references.get(value, RUN_PATTERN.sub("@RUN@", value))
    return value


def verified_object(scratch, record, inventory):
    sha = record["sha256"]
    require(re.fullmatch(r"[a-f0-9]{64}", sha) and record["file"] == f"objects/{sha}",
            "Unbound scratch evidence object")
    path = scratch / record["file"]
    length = record["length"]
    if sha not in inventory:
        require(path.resolve(strict=True) == path and path.stat().st_size == length and digest(path) == sha,
                "Scratch evidence object differs from its descriptor")
        inventory[sha] = length
    require(inventory[sha] == length, "Conflicting lengths for a scratch evidence object")
    return path


def native_manifest(scratch, evidence, inventory, summarize):
    facts = {}
    for case_id, row in sorted(evidence.items()):
        attempts = []
        for _, attempt in sorted(row["attempts"].items(), key=lambda item: int(item[0])):
            native = attempt["native"]
            require({"airplane.avl", "commands.txt"} <= native.keys(), "A direct attempt lacks its native deck or commands")
            files = {name: verified_object(scratch, descriptor, inventory).name for name, descriptor in native.items()}
            states = [summarize(json.loads(verified_object(scratch, descriptor, inventory).read_bytes()))
                      for descriptor in attempt.get("states", [])]
            attempts.append(dict(files=files, states=states))
        facts[case_id] = attempts
    return facts


def diagnostic_files(scratch, flow):
    verified = {}
    for phase, comparison in sorted(flow.get("comparisons", {}).items()):
        require(phase in {"cruise", "climb"}, "Unexpected diagnostics phase")
        folder = scratch / "flow5" / phase
        verified[phase] = {}
        for name, sha in sorted(comparison.get("artifacts", {}).items()):
            relative = Path(name)
            path = folder / relative
            require(not relative.is_absolute() and ".." not in relative.parts
                    and path.resolve(strict=True) == path and digest(path) == sha,
                    "Flow5 artifact differs from the checked physical comparison")
            verified[phase][name] = sha
    return verified


def require_flow_lineage(flow, rows, dense):
    selected_sources = {}
    for phase, selection in flow.get("selection", {}).items():
        selected = selection.get("selected")
        if selected is not None:
            key = selected["case_id"]
            source = rows[key].get("shared_from") or key
            state = dense[source]["state"]
            require(selected["state_id"] == state["state_id"], "Flow5 selection differs from the dense source state")
            selected_sources[phase] = (key, state["state_id"], dense[source]["observation_hashes"]["full"])
    for phase, comparison in flow.get("comparisons", {}).items():
        key, state_id, state_sha = selected_sources[phase]
        binding = comparison.get("binding")
        linked = binding is not None and (binding["case_id"], binding["state_id"], binding["state_sha256"]) == (
            key, state_id, state_sha)
        require(comparison["case_id"] == key and (linked or binding is None and comparison["status"] == "unresolved"),
                "Flow5 comparison differs from the selected source state")


def require_complete_record(record, runtime):
    bindings = record["bindings"]
    require(record["status"] == "completed" and runtime["status"] == "completed"
            and record["engine"] == "fw-successor-routine-v1" and record["configuration"]["id"] == "stock-direct-v1"
            and bindings["model_sha256"] == MODEL_SHA and bindings["solver"]["executable_sha256"] == STOCK_SHA
            and not record.get("omissions") and not runtime.get("omissions"),
            "Publication control requires a complete corrected stock routine workload")
    actual = record["work"]["actual"]
    require(actual["logical_cases_planned"] == actual["logical_cases_accounted"] == len(record["cases"])
            and actual["native_processes_started"] == actual["native_processes_reaped"] > 0,
            "Publication control requires all cases and native cleanup")


def comparable_record(record, runtime, scratch):
    mission = runtime["mission"]
    rows = mission["records"]
    evidence = runtime["evidence"]
    require(set(evidence) == set(rows), "Case scratch evidence does not match the settled workload")
    inventory = {}
    references = {mission["identity"]: "@MISSION@"}
    dense = {}
    for key, row in rows.items():
        entry = evidence[key]
        require(not entry.get("missing_native"), "Uncaptured native files in settled workload")
        if row.get("shared_from"):
            require(row["shared_from"] in rows and not entry.get("case") and not entry["attempts"],
                    "Invalid source alias in the settled workload")
            continue
        case = json.loads(verified_object(scratch, entry["case"], inventory).read_bytes())
        require(case["id"] == key and case["observation_hashes"] == row["observation_hashes"],
                "Dense evidence is misbound for settled case")
        raw_hashes = case["observation_hashes"]
        original_state = json.dumps(case["state"], sort_keys=True, allow_nan=False).encode()
        require(sha256(original_state).hexdigest() == raw_hashes["full"], "Dense state differs from its observation")
        for basis, digest_value in raw_hashes.items():
            # Identical states may be shared by more than one condition. Keep the roster's first binding.
            references.setdefault(digest_value, f"@OBSERVATION:{key}:{basis}@")
        dense[key] = case

    def summarize(value):
        return sha256(canonical(physical(value, references))).hexdigest()

    cases = []
    for row in record["cases"]:
        key = row["case_id"]
        source = (rows[key].get("shared_from") or key) if key in rows else None
        cases.append(dict(case_id=key, condition=row["condition"], category=row["category"], operation=row["operation"],
                          depends_on=row["depends_on"], support=row["support"], reason_code=row.get("reason_code"),
                          source_case=source, case_state_sha256=summarize(rows.get(key)),
                          dense_case_sha256=summarize(dense[source]) if source is not None else None))
    flow = runtime.get("flow5") or {}
    require_flow_lineage(flow, rows, dense)
    attempts = native_manifest(scratch, evidence, inventory, summarize)
    require(sum(map(len, attempts.values())) == record["work"]["method_counts"]["avl"]["process_starts"],
            "Captured AVL attempts differ from the settled workload")
    return dict(plan_fingerprint=record["plan_fingerprint"], revision=record["revision"],
                binding_sha256=summarize(record["bindings"]), cases=cases, native=attempts,
                flow5_files=diagnostic_files(scratch, flow), flow5_sha256=summarize(flow),
                vsm_sha256=summarize(runtime.get("vsm")),
                decision_sha256=summarize({"report": mission["report"], **{field: record[field] for field in
                    ("warnings", "gaps", "requirement_gaps", "coverage", "margins", "geometry") if field in record}}),
                work={"actual": record["work"]["actual"],
                      "method_counts": physical(record["work"]["method_counts"], references)})


def retain_forensics(record, runtime, scratch, facts, published):
    """Capture diagnostic evidence without changing the timed interval or parity facts."""
    remaining = FORENSIC_BYTE_LIMIT
    issues, worker_files, lineage = [], {}, {}

    def encode(data, expected=None):
        nonlocal remaining
        value = sha256(data).hexdigest()
        require(len(data) <= remaining, "Private supplemental byte budget exhausted")
        require(expected is None or value == expected, "Supplemental bytes differ from the original digest")
        remaining -= len(data)
        return {"encoding": "base64", "length": len(data), "sha256": value, "data": b64encode(data).decode("ascii")}

    for phase, artifacts in sorted(facts["flow5_files"].items()):
        worker_files[phase] = {}
        folder = scratch / "flow5" / phase
        for name, expected in artifacts.items():
            if Path(name).name in FLOW_WORKER_FILES:
                try:
                    path = folder / name
                    require(path.resolve(strict=True) == path and path.is_relative_to(folder),
                            "Flow5 supplemental file leaves its checked path")
                    with path.open("rb") as stream:
                        raw = stream.read(remaining + 1)
                    worker_files[phase][name] = encode(raw, expected)
                except (OSError, ValueError) as error:
                    issues.append({"channel": "flow5_worker_bytes", "phase": phase, "file": name,
                                   "error_type": type(error).__name__})

    vsm = None
    if runtime.get("vsm") is not None:
        try:
            # Match M7's saved VSM JSON bytes, before the saver replaces its samples with the blob reference.
            raw = (json.dumps(runtime["vsm"], ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()
            expected = ((published or {}).get("vsm") or {}).get("blob")
            vsm = encode(raw)
            if expected is not None and vsm["sha256"] != expected:
                issues.append({"channel": "vsm", "reason": "saved_blob_digest_differs"})
        except (TypeError, ValueError) as error:
            issues.append({"channel": "vsm", "error_type": type(error).__name__})

    mission = runtime["mission"]["records"]
    flow = runtime.get("flow5") or {}
    for phase, selection in sorted(flow.get("selection", {}).items()):
        selected = selection.get("selected")
        if selected is None:
            continue
        key = selected["case_id"]
        source = mission[key].get("shared_from") or key
        scratch_source = runtime["evidence"][source]
        lineage[phase] = {"selected": selected, "source_case_id": source,
                          "comparison_binding": flow.get("comparisons", {}).get(phase, {}).get("binding"),
                          "observation_hashes": mission[source]["observation_hashes"],
                          "dense_object_sha256": scratch_source["case"]["sha256"],
                          "native_attempts": [{"worker_attempt_ordinal": ordinal,
                                               "native_sha256": {name: descriptor["sha256"] for name, descriptor
                                                                 in attempt.get("native", {}).items()},
                                               "state_sha256": [item["sha256"] for item in attempt.get("states", [])]}
                                              for ordinal, attempt in sorted(scratch_source["attempts"].items(),
                                                                             key=lambda row: int(row[0]))]}
    related = {entry["source_case_id"] for entry in lineage.values()}
    events = [event for event in runtime.get("trace", {}).get("native_and_observations", ())
              if event["event"] == "vsm_progress" or (event["event"] in {"native_started", "native_finished"}
              and (event.get("case_id") in related or event.get("method") == "flow5"))]
    return dict(schema="fw-m9-publication-forensics-v1", issues=issues, flow5_worker_files=worker_files, vsm=vsm,
                case_source_ids={case["case_id"]: case.get("source_ids", []) for case in record["cases"]},
                flow5_source_lineage=lineage, native_source_events=events)


async def run_arm(service, invoke, *, wheel, mode, design, study_root):
    """Invoke one direct routine through an injected callable in an isolated study process.

    The callable is the study harness's entry to M7, without an MCP server. The
    hook changes only the post-computation publication action and is always restored.
    """
    require(mode in {PUBLISH, SINK} and design.is_absolute() and design.resolve(strict=True) == design
            and design.is_dir() and study_root.resolve(strict=True) == study_root and design != study_root
            and design.is_relative_to(study_root) and (study_root / ".m9-publication-study").read_bytes() == STUDY_MARKER,
            "Use a marked isolated publication study root and a private design under it")
    require_deployment(service, wheel)
    original = service.save_routine_run
    require(ACTIVE_STUDY.acquire(blocking=False), "Publication hooks may not overlap")
    outcome = None

    def publication(used_design, record, *, snapshot, scratch, runtime, check, commit, parent=None, parent_route=None):
        nonlocal outcome
        require(outcome is None and Path(used_design).resolve() == design and parent is None and parent_route is None,
                "Study hook only supports a single independent routine screen")
        run_id = record["run_id"]
        require(re.fullmatch(r"fw_routine-[0-9a-f]{32}", run_id), "Unexpected study run identifier")
        target = design / "runs" / run_id / "result.json"
        require(not target.parent.exists(), "Study result already exists")
        require_complete_record(record, runtime)
        published = None
        started = monotonic_ns()
        if mode == PUBLISH:
            published = original(used_design, record, snapshot=snapshot, scratch=scratch, runtime=runtime,
                                 check=check, commit=commit, parent=parent, parent_route=parent_route)
        else:
            check()
        interval = monotonic_ns() - started
        facts = comparable_record(record, runtime, Path(scratch).resolve())
        outcome = dict(mode=mode, publication_or_check_ns=interval, facts=facts,
                       facts_sha256=sha256(canonical(facts)).hexdigest(), eligible_service_timing=False)
        try:
            outcome["forensics"] = retain_forensics(record, runtime, Path(scratch).resolve(), facts, published)
        except Exception as error:
            outcome["forensics"] = {"schema": "fw-m9-publication-forensics-v1",
                                    "issues": [{"channel": "forensic_retention", "error_type": type(error).__name__}]}
        if mode == SINK:
            require(not target.parent.exists(), "The publication sink staged or committed a result")
            outcome.update(status="study_sink_incomplete", published=False, committed_receipt=None)
            raise _SinkFinished()
        require(target.is_file() and Path(published["result"]).resolve() == target, "Full publication lacks its saved result")
        outcome.update(status="full_published", published=True)
        return published

    try:
        service.save_routine_run = publication
        try:
            returned = await invoke()
        except _SinkFinished:
            require(mode == SINK and outcome is not None, "Unexpected sink termination")
        else:
            require(mode == PUBLISH and outcome is not None and returned["status"] == "completed",
                    "Full publish did not return its normal result or sink unexpectedly returned")
        return outcome
    finally:
        service.save_routine_run = original
        ACTIVE_STUDY.release()


def compare(full, sink):
    require(full["mode"] == PUBLISH and full["published"] is True and sink["mode"] == SINK
            and sink["published"] is False and sink["committed_receipt"] is None,
            "Expected one full private publication and one incomplete sink")
    require(full["facts_sha256"] == sink["facts_sha256"] == sha256(canonical(full["facts"])).hexdigest()
            and full["facts"] == sink["facts"],
            "Numerical work, evidence or decisions differ across the study pair")
    return dict(full_publication_ns=full["publication_or_check_ns"], sink_recheck_ns=sink["publication_or_check_ns"],
                publication_delta_ns=full["publication_or_check_ns"] - sink["publication_or_check_ns"],
                eligible_service_timing=False, compared_scope="publication-only")
