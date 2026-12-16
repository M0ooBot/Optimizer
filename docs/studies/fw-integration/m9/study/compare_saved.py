"""Compare completed corrected-stock MCP and ordinary API receipts with their saved B19 evidence."""

import argparse
from hashlib import sha256
import json
from math import inf, isfinite, nextafter
from pathlib import Path
from subprocess import SubprocessError
import sys


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "timing"), str(HERE.parent / "publication")]
import api_driver as study
from evidence import checked_relative, read_saved
from measure import SCHEMA as MCP_SCHEMA, attempt_report, object_sha
from study_sink import physical, require_flow_lineage


transport = study.transport
ISSUES = (OSError, ValueError, TypeError, IndexError, KeyError, RuntimeError, StopIteration, SubprocessError)
SCHEMA = "fw-m9-corrected-b19-saved-comparison-v1"
SAMPLED_RESOURCES = {"peak_sampled_process_tree_rss_bytes", "sampled_cpu_s"}
MATCHED_GROUPS = ("groups", "cases", "avl_files", "flow5_files")


def digest(raw):
    return sha256(raw).hexdigest()


def raw_file(root, name, expected):
    raw = checked_relative(root, name).read_bytes()
    transport.require(digest(raw) == expected, f"Retained {Path(name).name} differs from its recorded SHA-256")
    return raw


def jsonl(raw):
    transport.require(raw.endswith(b"\n"), "Terminal evidence stream is truncated")
    return [json.loads(line) for line in raw.splitlines()]


def pilot_capture(attempt, attempt_sha):
    attempt = attempt.resolve(strict=True)
    index = json.loads(raw_file(attempt, "attempt.json", attempt_sha))
    transport.require(index["id"] == "b19-cold-baseline" and index["arm"] == "baseline" and index["round"] == "cold"
                      and index["workload"] == "b19" and index["status"] == "completed"
                      and not index["failure"] and not index["wire_errors"],
                      "Input is not a completed ordinary B19 MCP pilot receipt")
    files = index["artifacts"]
    names = {"request": "request.json", "preview": "preview.json", "response": "result.json", "capture": "capture.jsonl"}
    keys = {**files, "response": files["result"]}
    raw = {role: raw_file(attempt, name, keys[role]["sha256"]) for role, name in names.items()}
    records = jsonl(raw["capture"])
    transport.require(records[0]["kind"] == "normal" and records[0]["delivery"] == "ordinary"
                      and records[0]["clock_id"], "MCP pilot requires the original normal ordinary receipt clock")
    wire = jsonl(raw_file(attempt, "wire.jsonl", index["wire_capture"]["sha256"]))
    frames = [row for row in records if row["record"] == "event"]
    transport.require(wire == [{"at_ns": row["at_ns"], "raw_message": row["raw_message"]} for row in frames]
                      and all(json.loads(row["raw_message"]) == row["event"] for row in frames),
                      "MCP frames differ from original decoded receipt events")
    return raw, records


def ordinary_capture(capture, plan_sha, audit_sha):
    root = capture.resolve(strict=True)
    audit = json.loads(raw_file(root, "audit.json", audit_sha))
    transport.require(audit["mode"] == study.ORDINARY and audit["status"] == "completed" and "failure" not in audit
                      and audit["child_cleanup"] == "exited" and audit["event_reconciliation"] == "passed"
                      and audit["plan_sha256"] == plan_sha, "Input is not a completed unhooked ordinary API receipt")
    private = (root / "private").resolve(strict=True)
    transport.require(private == root / "private", "Private capture directory leaves its owner")
    names = {"request": "request.json", "preview": "preview.json", "response": "response.json", "capture": "capture.jsonl",
             "plan": "operator-plan.json", "wire": "wire.jsonl"}
    raw = {role: raw_file(private, name, audit["private_artifact_sha256"][name]) for role, name in names.items()}
    ready, *wire = jsonl(raw["wire"])
    header, *body = jsonl(raw["capture"])
    progress = [{"record": "event", "event": row["event"]} for row in body if row["record"] == "event"]
    transport.require(ready == {"record": "ready", "mode": study.ORDINARY, "plan_sha256": plan_sha}
                      and digest(raw["plan"]) == plan_sha
                      and header["schema"] == study.SCHEMA and header["mode"] == study.ORDINARY
                      and header["observer_checked_at_submission"] is True
                      and wire == [*progress, {"record": "response", "result": json.loads(raw["response"])}],
                      "Ordinary API frames differ from the guarded child protocol")
    transport.require(json.loads(raw["plan"])["study_mode"] == study.ORDINARY,
                      "Operator plan does not authorize the ordinary API mode")
    return raw, [dict(header, schema=MCP_SCHEMA, kind="normal", delivery="ordinary"), *body]


def verify_deployment(root, arm):
    bound = transport.pinned_file
    interpreter, wheel, dependencies = (bound(root, arm[field]) for field in ("server_python", "wheel", "dependency_paths"))
    transport.require(Path(sys.executable) == interpreter and arm["wheel"]["sha256"] == transport.CORRECTED_WHEEL
                      and arm["package_model_sha256"] == study.MODEL_SHA,
                      "Saved readback needs the exact reviewed corrected M7 installed wheel")
    transport.verify_installed_package(interpreter, wheel, dependencies)


def verify_receipt(raw, records, plan, *, reader=read_saved):
    _, operator, root, _ = plan
    workload, = operator["workloads"]
    arm = operator["arms"]["baseline"]
    slot = workload["arms"]["baseline"]
    request, preview, wire = (json.loads(raw[field]) for field in ("request", "preview", "response"))
    transport.require(all(digest(raw[field]) == slot[field]["sha256"] for field in ("request", "preview"))
                      and wire["status"] == "completed", "Response is not bound to its complete frozen request")
    transport.validate_response(wire, preview, arm, workload)
    report = attempt_report(records, request, preview, wire)
    transport.require(report["status"] == "completed" and report["final_response_s"] is not None
                      and report["commit_event_s"] is not None and report["transport_error"] is None,
                      "Original client receipt lacks a committed event and ordinary response")
    events = [row["event"] for row in records if row["record"] == "event"]
    design_root = transport.resolved_dir(root, slot["designs_root"])
    design = (design_root / request["arguments"]["design_folder"]).resolve(strict=True)
    transport.require(design.parent == design_root, "Saved receipt or design leaves its approved stage")
    saved, route, proof, details = reader(design, wire, events)
    proof = proof | {"client_reconciliation_exclusions": report["exclusion_reasons"]}
    return dict(saved=saved, route=route, wire=wire, proof=proof, original_files=details["original_files"],
                receipt_hashes={name: digest(raw[name]) for name in ("request", "preview", "response", "capture")})


def read_object(run, key):
    path = run["saved"]["blob_index"][key]
    original = run["original_files"][path]
    transport.require(original == key, "Saved object was not part of the verified object inventory")
    return json.loads(raw_file(run["route"], path, key))


def references(saved):
    mission = saved["mission_result"]
    refs = {mission["identity"]: "@MISSION@"}
    for key in sorted(saved["evidence_index"]):
        for scope, value in sorted(mission["records"][key]["observation_hashes"].items()):
            refs.setdefault(value, f"@OBSERVATION:{key}:{scope}@")
    return refs


def summarize_attempts(run, binding, refs):
    native, states, ordinals = {}, {}, []
    for local, (ordinal, attempt) in enumerate(sorted(binding["attempts"].items(), key=lambda item: int(item[0])), 1):
        slot = str(local)
        native[slot] = attempt["native"]
        original_states = [*attempt.get("intermediate_states", ())]
        if "state" in attempt:
            original_states.append(attempt["state"])
        states[slot] = [object_sha(physical(read_object(run, sha), refs)) for sha in original_states]
        ordinals.append(ordinal)
    return native, states, ordinals


def manifest(run):
    """Keep exact physical quantities while normalizing documented per-run IDs and performance clocks."""
    saved, wire = run["saved"], run["wire"]
    mission = saved["mission_result"]
    rows, index = mission["records"], saved["evidence_index"]
    refs = references(saved)

    def norm(value):
        return object_sha(physical(value, refs))

    dense, flow_sources = {}, {}
    for key, entry in index.items():
        row = read_object(run, entry["case"])
        dense[key] = norm(row)
        flow_sources[key] = {"state": {"state_id": row["state"].get("state_id")},
                             "observation_hashes": row["observation_hashes"]}
    cases, native, ordinals = {}, {}, {}
    for public in wire["cases"]:
        key = public["case_id"]
        row = rows.get(key)
        source = (row["shared_from"] or key) if row is not None else None
        binding = index.get(key)
        files, states, worker_ordinals = summarize_attempts(run, binding, refs) if binding is not None else ({}, {}, [])
        cases[key] = dict(public=norm(public), settled=norm(row), dense=dense.get(source), source_case=object_sha(source),
                          attempt_states=object_sha(states))
        native[key], ordinals[key] = files, worker_ordinals
    flow = saved["flow5"] or {}
    require_flow_lineage(flow, rows, flow_sources)
    flow_physical = dict(flow, comparisons={key: {name: value for name, value in row.items() if name != "artifacts"}
                                           for key, row in flow.get("comparisons", {}).items()})
    flow_files = {phase: row.get("artifacts", {}) for phase, row in flow.get("comparisons", {}).items()}
    vsm = saved["vsm"] or {}
    if "blob" in vsm:
        vsm = read_object(run, vsm["blob"])
    resources = saved["work"]["resources"]
    comparable_work = saved["work"] | {"resources": {key: value for key, value in resources.items()
                                                    if key not in SAMPLED_RESOURCES}}
    groups = dict(
        approved_inputs=norm({key: saved[key] for key in ("plan_fingerprint", "plan_fingerprint_input", "mission",
                                                          "mission_declaration", "input_hashes", "bindings",
                                                          "solver_deployment")}),
        exact_snapshot_files=object_sha(saved["bindings"]["snapshot_hashes"]),
        frozen_client_inputs=object_sha({key: run["receipt_hashes"][key] for key in ("request", "preview")}),
        case_roster=object_sha([row["case_id"] for row in wire["cases"]]),
        mission_identity_data=norm(mission["identity_data"]),
        decisions=norm({key: saved[key] for key in
                        ("coverage", "gaps", "requirement_gaps", "margins", "geometry", "omissions", "investigations",
                         "investigation", "comparison", "parent_run_id")}
                       | {"report": mission["report"], "mission_omitted": mission["omitted"]}),
        warnings=norm({"returned": wire["warnings"], "saved": saved["warnings"]}),
        executed_work=norm({"work": comparable_work, "counts": saved["counts"]}),
        vsm=norm(vsm), flow5=norm(flow_physical),
    )
    return dict(groups=groups, cases=cases, avl_files=native, flow5_files=flow_files, worker_attempt_ordinals=ordinals,
                sampled_resource_observations={key: resources.get(key) for key in sorted(SAMPLED_RESOURCES)})


def changes(before, after):
    """List stable changed channels without disclosing operational paths or changing data."""
    if isinstance(before, dict) and isinstance(after, dict):
        return {str(key): {"mcp_sha256": before.get(key), "api_sha256": after.get(key)}
                for key in sorted(before.keys() | after.keys())
                if key not in before or key not in after or before[key] != after[key]}
    return {"channels": {"mcp": before, "api": after}} if before != after else {}


def analyze(before, after):
    groups = changes(before["groups"], after["groups"])
    d, r = before["cases"], after["cases"]
    cases = {key: changes(d.get(key), r.get(key)) for key in sorted(d.keys() | r.keys())
             if object_sha(d.get(key)) != object_sha(r.get(key))}
    def flatten_avl(roles):
        return {(role, ordinal, name): sha for role, attempts in roles.items()
                for ordinal, files in attempts.items() for name, sha in files.items()}

    def flatten_flow(phases):
        return {(phase, name): sha for phase, files in phases.items() for name, sha in files.items()}

    def changed_files(key, flatten):
        first, second = flatten(before[key]), flatten(after[key])
        return [{"artifact": list(name), "mcp_sha256": first.get(name), "api_sha256": second.get(name)}
                for name in sorted(first.keys() | second.keys()) if first.get(name) != second.get(name)]

    native = dict(avl=changed_files("avl_files", flatten_avl), flow5=changed_files("flow5_files", flatten_flow))
    ordinals = [run["worker_attempt_ordinals"] for run in (before, after)]
    return dict(status="differences_found" if groups or cases or any(native.values()) else "matched",
                changed_groups=groups, changed_cases=cases, changed_native_artifacts=native,
                compared_cases=[len(d), len(r)],
                different_worker_attempt_ordinals={
                    key: {"mcp": ordinals[0].get(key), "api": ordinals[1].get(key)}
                    for key in sorted(ordinals[0].keys() | ordinals[1].keys()) if ordinals[0].get(key) != ordinals[1].get(key)},
                normalized_sha256=[object_sha({key: run[key] for key in MATCHED_GROUPS}) for run in (before, after)])


def self_check_mutations(pilot, records, original):
    """Challenge receipt, numerical and native-byte checks in memory only."""
    events = [row["event"] for row in records if row["record"] == "event"]
    changed_warning = {"id": "offline_mutation_witness"}
    wrong_wire = pilot["wire"] | {"warnings": [*pilot["wire"]["warnings"], changed_warning]}
    try:
        read_saved(pilot["route"].parent.parent, wrong_wire, events)
    except ValueError as error:
        transport.require("projection differs" in str(error), "Wrong saved-readback failure for receipt mutation")
    else:
        raise ValueError("Changed returned warning was accepted by the exact saved reader")

    cases = original["cases"]
    mission = pilot["saved"]["mission_result"]["records"]
    role = next(key for key, row in mission.items() if type(row["state"].get("pitch_residual_nm")) is float
                and isfinite(row["state"]["pitch_residual_nm"]))
    settled = mission[role]
    state = settled["state"]
    value = state["pitch_residual_nm"]
    changed_row = settled | {"state": state | {"pitch_residual_nm": nextafter(value, inf)}}
    changed_case = cases[role] | {"settled": object_sha(physical(changed_row, references(pilot["saved"])))}
    avl = original["avl_files"]
    native_role = next(key for key, evidence in avl.items() if evidence)
    ordinal = next(iter(avl[native_role]))
    files = avl[native_role][ordinal]
    bad_avl = avl | {native_role: avl[native_role] | {ordinal: files | {"airplane.avl": "0" * 64}}}
    altered = original | {"cases": cases | {role: changed_case}, "avl_files": bad_avl}
    delta = analyze(original, altered)
    transport.require(delta["status"] == "differences_found" and delta["changed_groups"] == {}
                      and set(delta["changed_cases"]) == {role} and set(delta["changed_cases"][role]) == {"settled"}
                      and delta["changed_native_artifacts"]["avl"] == [
                          {"artifact": [native_role, ordinal, "airplane.avl"], "mcp_sha256": files["airplane.avl"],
                           "api_sha256": "0" * 64}],
                      "Saved analysis lost a signed metric or original deck mutation")
    return dict(returned_warning_rejected_by_saved_readback=True, one_ulp_physical_change_detected=True,
                changed_deck_hash_detected=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot_attempt", type=Path)
    parser.add_argument("--pilot-plan", type=Path, required=True)
    parser.add_argument("--pilot-plan-sha256", required=True)
    parser.add_argument("--pilot-attempt-sha256", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--self-check", action="store_true", help="Verify and challenge the finished pilot in memory")
    mode.add_argument("--ordinary-capture", type=Path, help="Compare with a completed unhooked API control")
    parser.add_argument("--ordinary-plan-sha256")
    parser.add_argument("--ordinary-audit-sha256")
    args = parser.parse_args()
    if args.self_check and (args.ordinary_plan_sha256 or args.ordinary_audit_sha256):
        parser.error("Use ordinary digests only with a completed ordinary capture")
    if args.ordinary_capture and not (args.ordinary_plan_sha256 and args.ordinary_audit_sha256):
        parser.error("A matched comparison requires the reviewed ordinary plan and audit digests")

    report = dict(schema=SCHEMA, scope="self-check" if args.self_check else "mcp-versus-ordinary-api",
                  wheel_sha256=transport.CORRECTED_WHEEL, service_revision=transport.CORRECTED_SERVICE,
                  eligible_timing_claim=False, unverified=["timing_attribution", "independent_numerical_validation",
                                                          "raw_scheduler_trace_equality", "unlisted_storage_files_equality"])
    try:
        plan = transport.load_plan(args.pilot_plan, args.pilot_plan_sha256, pilot_only=True)
        verify_deployment(plan[2], plan[1]["arms"]["baseline"])
        raw, trace = pilot_capture(args.pilot_attempt, args.pilot_attempt_sha256)
        pilot = verify_receipt(raw, trace, plan)
        original = manifest(pilot)
        report["mcp"] = pilot["proof"] | pilot["receipt_hashes"] | {
            "plan_sha256": args.pilot_plan_sha256, "attempt_sha256": args.pilot_attempt_sha256,
            "m7_worker_resource_observations": original["sampled_resource_observations"]}
        if pilot["proof"]["client_reconciliation_exclusions"]:
            report["unverified"].append("mcp_client_qualification")
        if args.self_check:
            compared = original
            report["unverified"].append("independent_ordinary_api_capture")
            report["self_check_mutations"] = self_check_mutations(pilot, trace, original)
        else:
            raw, trace = ordinary_capture(args.ordinary_capture, args.ordinary_plan_sha256, args.ordinary_audit_sha256)
            plan_path = args.ordinary_capture / "private" / "operator-plan.json"
            ordinary_plan = transport.load_plan(plan_path, args.ordinary_plan_sha256, pilot_only=True)
            transport.require(ordinary_plan[1]["arms"] == plan[1]["arms"],
                              "Ordinary control and MCP pilot use different installed artifact bindings")
            ordinary = verify_receipt(raw, trace, ordinary_plan)
            transport.require(pilot["route"].parent.parent != ordinary["route"].parent.parent,
                              "The two arms require independently saved design stages")
            compared = manifest(ordinary)
            report["api"] = ordinary["proof"] | ordinary["receipt_hashes"] | {
                "plan_sha256": args.ordinary_plan_sha256, "audit_sha256": args.ordinary_audit_sha256,
                "m7_worker_resource_observations": compared["sampled_resource_observations"]}
            if ordinary["proof"]["client_reconciliation_exclusions"]:
                report["unverified"].append("ordinary_api_client_qualification")
        report.update(analyze(original, compared))
    except ISSUES as error:
        message = str(error)
        report.update(status="unverified", error_type=type(error).__name__,
                      issue=message if message and "/" not in message and "\\" not in message else "local_evidence_validation_failed")
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
    return int(report["status"] != "matched")


if __name__ == "__main__":
    raise SystemExit(main())
