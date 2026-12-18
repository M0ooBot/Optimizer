"""Atomic publication for a routine mission and its addressable evidence."""

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
from shutil import copytree
from tempfile import TemporaryDirectory
from time import perf_counter

from .fw_successor_store import EvidenceError, _json_bytes, _load_json, _run_dir


SCHEMA = "fw-routine-result-v1"
RUN_PREFIX = "fw_routine-"
MAX_BLOB_BYTES = 32 * 1024 * 1024
_DIGEST = re.compile(r"[a-f0-9]{64}")
_ARTIFACT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


def _object_file(root, digest):
    if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
        raise EvidenceError("Invalid routine evidence SHA-256")
    path = root / "objects" / digest
    if path.resolve() != path:
        raise EvidenceError("Routine evidence file leaves its owning record")
    return path


def read_object(root, digest):
    """Read and verify a bounded content-addressed evidence object."""
    with _object_file(root, digest).open("rb") as stream:
        data = stream.read(MAX_BLOB_BYTES + 1)
    if len(data) > MAX_BLOB_BYTES or sha256(data).hexdigest() != digest:
        raise EvidenceError("Routine evidence object exceeds its limit or differs from its index")
    return data


def read_parent(design, run_id):
    """Retain the exact parent index binding for rechecks and comparisons."""
    _, _, route = _run_dir(design, run_id)
    path = route / "result.json"
    if path.resolve() != path:
        raise EvidenceError("Symlinked routine result index")
    data = path.read_bytes()
    index = _load_json(data)
    if (not isinstance(index, dict) or index.get("schema") != SCHEMA
            or index.get("kind") != "mission" or index.get("run_id") != run_id
            or index.get("design_folder") != route.parent.parent.name
            or not run_id.startswith(RUN_PREFIX)):
        raise EvidenceError("Unsupported routine index or mismatched record owner")
    return index, route, sha256(data).hexdigest()


def read_routine_run(design, run_id):
    index, route, _ = read_parent(design, run_id)
    path = str(route / "result.json")
    return {**index, "result": path, "result_path": path}


def materialize_prior(parent, route, output):
    """Expose only checked dense case objects to request-local workers."""
    evidence = {}
    for case_id, row in parent["mission_result"]["records"].items():
        digest = parent["evidence_index"].get(case_id, {}).get("case")
        if digest is None:
            continue
        if row.get("id") != case_id:
            raise EvidenceError("Routine parent has an inconsistent saved case ID")
        data = read_object(route, digest)
        _object_file(output, digest).write_bytes(data)
        evidence[case_id] = {"case": {
            "file": f"objects/{digest}", "sha256": digest, "length": len(data),
        }}
    vsm = parent.get("vsm") or {}
    return {
        "mission": parent["mission_result"], "evidence": evidence,
        "vsm": _load_json(read_object(route, vsm["blob"])) if vsm.get("blob") else vsm,
        "flow5": parent.get("flow5") or {},
    }


def _normalize_scratch_evidence(stage, scratch, captured):
    def adopt(descriptor):
        digest = descriptor["sha256"]
        if descriptor["file"] != f"objects/{digest}":
            raise EvidenceError("Invalid routine scratch evidence path")
        target = _object_file(stage, digest)
        if not target.exists():
            data = read_object(scratch, digest)
            if len(data) != descriptor["length"]:
                raise EvidenceError("Routine scratch evidence differs from its recorded length")
            target.write_bytes(data)
        return digest

    result = {}
    for case_id, mapping in captured.items():
        case = mapping.get("case")
        # Cruise may reuse the grid trim but own its signed native attempts.
        if not case and not mapping.get("attempts"):
            continue
        attempts = {}
        for raw_number, attempt in mapping.get("attempts", {}).items():
            number = str(raw_number)
            if not number.isascii() or not number.isdecimal() or len(number) > 10:
                raise EvidenceError("Invalid routine attempt number")
            native = attempt.get("native", {})
            if any(not _ARTIFACT.fullmatch(name) for name in native):
                raise EvidenceError("Invalid routine native artifact name")
            states = [adopt(state) for state in attempt.get("states", [])]
            attempts[number] = dict(native={name: adopt(item) for name, item in native.items()})
            if states:
                attempts[number].update(state=states[-1], intermediate_states=states[:-1])
        result[case_id] = dict(case=adopt(case) if case else None, attempts=attempts)
    return result


def _inherit_case_objects(stage, parent, parent_route, records, changed):
    evidence = {}
    for case_id, parent_case in parent.get("evidence_index", {}).items():
        if case_id in changed or case_id not in records:
            continue
        current = records[case_id]
        previous = parent["mission_result"]["records"][case_id]
        if current.get("execution") == "reused" and (
                previous.get("execution") != "reused" or not parent_case.get("attempts")):
            continue
        if (current.get("observation_hashes") != previous.get("observation_hashes")
                or current.get("profile_derivatives") != previous.get("profile_derivatives")):
            raise EvidenceError(f"Routine child did not retain evidence for changed case {case_id}")
        digests = [parent_case["case"]] if parent_case.get("case") else []
        for attempt in parent_case.get("attempts", {}).values():
            digests.extend(attempt["native"].values())
            digests.extend(attempt.get("intermediate_states", []))
            if attempt.get("state"):
                digests.append(attempt["state"])
        for digest in digests:
            target = _object_file(stage, digest)
            if not target.exists():
                target.write_bytes(read_object(parent_route, digest))
        evidence[case_id] = parent_case
    return evidence


def _flow_files(stage, scratch, flow, parent_route=None, parent_flow=None):
    """Copy only files belonging to a live, checksum-bound diagnostic phase."""
    prior = (parent_flow or {}).get("comparisons", {})
    for phase, comparison in (flow or {}).get("comparisons", {}).items():
        if phase not in ("cruise", "climb"):
            raise EvidenceError("Invalid routine flow5 phase")
        source = scratch if comparison != prior.get(phase) else parent_route
        folder = source / "flow5" / phase
        if folder.resolve() != folder:
            raise EvidenceError("Routine flow5 phase leaves its evidence directory")
        for name, digest in comparison.get("artifacts", {}).items():
            relative = Path(name)
            if relative.is_absolute() or ".." in relative.parts:
                raise EvidenceError("Invalid routine flow5 artifact path")
            path = folder / relative
            if path.resolve() != path or not path.is_file():
                raise EvidenceError("Routine flow5 diagnostic file leaves its phase binding")
            data = path.read_bytes()
            if sha256(data).hexdigest() != digest:
                raise EvidenceError("Routine flow5 diagnostic file differs from its phase binding")
            target = stage / "flow5" / phase / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)


def save_routine_run(design, record, *, snapshot, scratch, runtime, check, commit, parent=None, parent_route=None):
    """Stage beside the final run and publish only after the request's recheck."""
    started = perf_counter()
    run_id = record["run_id"]
    design, runs, target = _run_dir(design, run_id)
    if target.exists():
        raise FileExistsError(f"Routine run already exists: {run_id}")
    records = runtime["mission"]["records"]
    if set(runtime.get("evidence", {})) - set(records):
        raise EvidenceError("Routine scratch evidence is outside the saved case set")
    runs.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".fw-stage-", dir=runs) as private:
        stage = Path(private) / "run"
        (stage / "objects").mkdir(parents=True)
        copytree(snapshot, stage / "inputs")
        evidence = _normalize_scratch_evidence(stage, scratch, runtime.get("evidence", {}))
        if parent is not None:
            evidence.update(_inherit_case_objects(stage, parent, parent_route, records, evidence))
        _flow_files(stage, scratch, runtime.get("flow5"), parent_route, parent.get("flow5") if parent else None)
        vsm = runtime.get("vsm") or {}
        if vsm.get("samples"):
            payload = _json_bytes(vsm)
            if len(payload) > MAX_BLOB_BYTES:
                raise EvidenceError("Routine VSM evidence exceeds the saved object limit")
            digest = sha256(payload).hexdigest()
            _object_file(stage, digest).write_bytes(payload)
            vsm = {key: value for key, value in vsm.items() if key != "samples"} | {"blob": digest}
        index = {
            **record, "kind": "mission", "schema": SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(), "design_folder": design.name,
            "mission_result": runtime["mission"],
            "evidence_index": evidence, "vsm": vsm, "flow5": runtime.get("flow5"),
            "blob_index": {path.name: f"objects/{path.name}" for path in (stage / "objects").iterdir()},
            "timing": {**record["timing"], "evidence_staging_s": perf_counter() - started},
        }
        trace = {"events": runtime.get("trace", []), "observations": runtime.get("observations", [])}
        trace_bytes = _json_bytes(trace)
        (stage / "scheduler.json").write_bytes(trace_bytes)
        index["scheduler_evidence"] = {"file": "scheduler.json", "sha256": sha256(trace_bytes).hexdigest()}
        (stage / "result.json").write_bytes(_json_bytes(index))
        check()
        if target.exists():
            raise FileExistsError(f"Routine run already exists: {run_id}")
        commit(lambda: stage.rename(target))
    result = str(target / "result.json")
    return {**index, "result": result, "result_path": result}
