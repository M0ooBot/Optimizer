"""Replay public M7 previews, the B06 cutoff, and B19 DIRECT from pinned Git objects."""

from argparse import ArgumentParser
from collections import Counter
import gzip
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile

from measure import HERE, attempt_report, client_envelope, decode, hash_bytes, require, validate_events


PREVIEW_COMMIT = "a49bd9f1eb890b1a30881c4e9dd8e9421eb05a23"
CUTOFF_COMMIT = "942c9bfbc16318fd45f870ec4e8e48169d8bacaf"
SERVICE_COMMIT = "ee043e14f6efc4f5504986cc68c79e04c6f133ea"
DIRECT_STATUS = "62585f505fa2db1a1b1e6f9934a394c79d6a56b3"
DIRECT_COMMIT = "27ca95cee0d2f8f5aef95abc481d0092e4b7850f"
B06_DIRECT_COMMIT = "520b0b207083d9a58d11a3d367a76e414faa0ad7"
CONTRACT = "f8bf5a88701dc2564e90684ebcd1bf7e626f5edd"
CORRECTED_READER = "8d70dcd1dae579ee0488bf99043e5a02e33ca01b"
ROOT = HERE.parents[4]
M7 = "docs/studies/fw-integration/m7"
PREVIEW_HASHES = {
    "b19": ("20cfdb2b44587ea941bbc96a1d801450c409de4253bb1470eca4c8de6dabe8b0",
            "d8a22a90b20e79729fd4fedfa6c449ca7e377d3df772cebe1ad2f3aa2afd91ce"),
    "b06": ("610f68fe3fad3a0229785b5e94c45c1f897b19cbc4ae1085dc0cd4a76da870d0",
            "df8442329f8b1097534fc2a8cde47187bcb5f96b3e33c4d1016e30a897c25250"),
    "b06m7": ("dee757f00229718cea15811f05435a5893e0538a4d801a73f4d2e2f8d1033438",
              "357286c3f8058c778dd5cbd00d2846426ddf4c4855a364a831761b2ce257b621"),
}
ARCHIVE_SHA = "e891253550b8bda27745e52ea6f2718bb078a0dd831203e01edd184d6f50eedd"
EVENTS_SHA = "152c2727dc12816c90b21fcca9262578469058c2dce2d1b04bbe9a67206f31f7"
ARCHIVED_PREVIEW = "direct-ee043e14/preview-b06"
ARCHIVED_CUTOFF = "cutoff01"
WIRE_FILES = ("request.json", "response.json", "events.jsonl", "receipt.json")
DIRECT_SHA = "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837"
DIRECT_PREVIEW = "direct-ee043e14/preview-b19"
DIRECT_SCREEN = "direct01-b19"
DIRECT_FILES = {
    f"{DIRECT_PREVIEW}/request.json": "42f50878df302a1c85a673c5ad754e37c8414db1f57668197623777e588b50e5",
    f"{DIRECT_PREVIEW}/response.json": "4135c3eeb5cdc0d4c5af0872d7b5cf347ac9d555934b155508494264833e45ba",
    f"{DIRECT_PREVIEW}/events.jsonl": "b24dc873277c0ef45296c36ab629d2a1ee7a02f2e93ef9da7934d02ffc62d8c8",
    f"{DIRECT_PREVIEW}/receipt.json": "5e4dbd9c8f24352a8ce97fffa2b3932c47d15dd447dfee67f15ca1d15294b74d",
    f"{DIRECT_SCREEN}/request.json": PREVIEW_HASHES["b19"][0],
    f"{DIRECT_SCREEN}/response.json": "3a7c4ad2d733bd80b911d26c53eb48635900b196d0133b4b338063938471bd72",
    f"{DIRECT_SCREEN}/events.jsonl": "836df6a193f5dea29a6e73ae7d6bdb3f4aede7866d5a6dbbe798101fa939d46f",
    f"{DIRECT_SCREEN}/receipt.json": "1ca0be6ec2211b3985c46bf5e014361b22456ce252e7a9cd20ac9861b5d3c9fa",
}
B06_DIRECT_SHA = "5462ba8f03e6afc0deb65c2a5bc0bc22f36b943b107d675b3871816d8b2dcb0c"
B06_DIRECT_PREVIEW = "preview02-b06"
B06_DIRECT_SCREEN = "direct02-b06"
B06_DIRECT_FILES = {
    f"{B06_DIRECT_PREVIEW}/request.json": "8625c7563370c5efc31080037c9061b73bfa640cd4db0883315035c27341af5e",
    f"{B06_DIRECT_PREVIEW}/response.json": "5debbbdf6b412f6004a9895e55344dcc4dc82a7ade07629ea8d7e8d3c49d7a60",
    f"{B06_DIRECT_PREVIEW}/events.jsonl": "999763cbf38eda9bb60209af751ea8b3339c694a97cc13b47cf6c45db9d0c2a6",
    f"{B06_DIRECT_PREVIEW}/receipt.json": "280eac09bbf462dce372d92380a917cc6a152702db09faf5ef4175cd049df6e7",
    f"{B06_DIRECT_SCREEN}/request.json": PREVIEW_HASHES["b06"][0],
    f"{B06_DIRECT_SCREEN}/response.json": "2d1cd9ee5cc0353749d5d8d5c61e61aeed03fc2383f4d27041f0153508d1fe7b",
    f"{B06_DIRECT_SCREEN}/events.jsonl": "6f30cd16565fd1dd66775b405d492009ff161adf7e27e412b36b79427af4cc12",
    f"{B06_DIRECT_SCREEN}/receipt.json": "3e3b7345a0f5b69ffb15a23eecd54011b6bb4279fbf1fb4ef11dec38a83ce31d",
}
SCHEMA_SHA = "f2006e13ab9bb5fc382c8ba0aef848cf772f1c34bfe20a01c6a332ec003b5099"
REPLAY_FIELDS = ("status", "clock_basis", "plan_fingerprint", "exclusion_reasons", "work", "external_work_by_method",
                 "observations_s", "observation_history", "commit_event_s", "final_response_s", "server_startup_s",
                 "target_miss_s")


def public_blob(commit, name, expected):
    data = subprocess.check_output(["git", "show", f"{commit}:{M7}/{name}"], cwd=ROOT, timeout=20)
    require(hash_bytes(data) == expected, f"Public M7 {name} differs from the pinned digest")
    return data


def preview_pair(design):
    request_sha, preview_sha = PREVIEW_HASHES[design]
    request = json.loads(public_blob(PREVIEW_COMMIT, f"workflow/requests/{design}-screen.json", request_sha))
    preview = json.loads(gzip.decompress(public_blob(PREVIEW_COMMIT, f"workflow/previews/{design}.json.gz", preview_sha)))
    return request, preview


def wire_members(bundle, names):
    with tarfile.open(fileobj=BytesIO(bundle), mode="r:gz") as archive:
        members = archive.getmembers()
        require(len(members) == len(names) and {member.name for member in members} == names
                and all(member.isfile() for member in members), "Unexpected client archive member inventory")
        return {member.name: archive.extractfile(member).read() for member in members}


def cutoff_members():
    bundle = public_blob(CUTOFF_COMMIT, "workflow/cutoff/client.tar.gz", ARCHIVE_SHA)
    names = {f"{part}/{name}" for part in (ARCHIVED_PREVIEW, ARCHIVED_CUTOFF) for name in WIRE_FILES}
    return wire_members(bundle, names)


def verify_direct_members(members):
    require({name: hash_bytes(data) for name, data in members.items()} == DIRECT_FILES,
            "B19 DIRECT archive member bytes differ from the pinned wire exchange")


def direct_members():
    bundle = public_blob(DIRECT_COMMIT, "direct/b19-client.tar.gz", DIRECT_SHA)
    members = wire_members(bundle, set(DIRECT_FILES))
    verify_direct_members(members)
    return members


def b06_direct_members():
    bundle = public_blob(B06_DIRECT_COMMIT, "direct/b06-client.tar.gz", B06_DIRECT_SHA)
    members = wire_members(bundle, set(B06_DIRECT_FILES))
    require({name: hash_bytes(data) for name, data in members.items()} == B06_DIRECT_FILES,
            "B06 DIRECT archive member bytes differ from the pinned wire exchange")
    return members


def exchange(members, directory):
    files = {name: members[f"{directory}/{name}"] for name in WIRE_FILES}
    request, response, receipt = (json.loads(files[name]) for name in ("request.json", "response.json", "receipt.json"))
    require(receipt["request_sha256"] == hash_bytes(files["request.json"])
            and receipt["response_sha256"] == hash_bytes(files["response.json"]),
            "M7 receipt hashes differ from the raw request or response")
    return request, response, decode(files["events.jsonl"]), receipt


def matched_preview(members, preview_directory, request):
    prior, preview, events, receipt = exchange(members, preview_directory)
    frozen = ("design_folder", "engine", "configuration", "candidate_revision", "compute", "mission_declaration")
    require(prior["arguments"].get("preview") is True and "time_limit_s" not in prior["arguments"]
            and all(prior["arguments"][key] == request["arguments"][key] for key in frozen)
            and [event["event"] for event in events] == ["submitted", "plan_ready"],
            "Published preview and screen request bindings differ")
    client_envelope(events, receipt, prior)
    audit = validate_events(events, request, preview, None)
    require(not audit["unbound_launch"], "Published preview launch roles are unbound")
    return preview


def public_report():
    pairs = {}
    for design in PREVIEW_HASHES:
        request, preview = preview_pair(design)
        audit = validate_events([], request, preview, None)
        require(not audit["unbound_launch"], f"{design} launch roles remain unbound")
        by_category = dict(Counter(row["category"] for row in preview["cases"]))
        pairs[design] = dict(request_sha256=PREVIEW_HASHES[design][0], compressed_preview_sha256=PREVIEW_HASHES[design][1],
                             plan_fingerprint=audit["plan"], case_counts=by_category,
                             launch_roles={role: len(rows) for role, rows in audit["declared_launch_cases"].items()},
                             diagnostic_gaps=[row["case_id"] for row in preview["cases"]
                                              if row["category"] in {"vsm", "flow5"} and row.get("gap")])
    members = cutoff_members()
    require(hash_bytes(members[f"{ARCHIVED_CUTOFF}/events.jsonl"]) == EVENTS_SHA, "Published cutoff event digest differs")
    request, result, events, receipt = exchange(members, ARCHIVED_CUTOFF)
    require(request["arguments"].get("time_limit_s") == 90,
            "Expected an unrestricted preview paired with a 90-second cutoff")
    preview = matched_preview(members, ARCHIVED_PREVIEW, request)
    cutoff = attempt_report(events, request, preview, result, client_receipt=receipt)
    require(cutoff["status"] == "partial" and not cutoff["pending_attempts"] and cutoff["exclusion_reasons"],
            "Expected a closed partial cutoff")
    method_counts = result["work"]["method_counts"]
    vsm_account, = (event for event in events if event["event"] == "case_accounted" and event["case_id"] == "low-speed.vsm")
    vsm = vsm_account["counts"]
    require(vsm["native_calls"] == method_counts["vsm"]["native_invocations"],
            "VSM library calls differ between the case and method ledgers")
    report_keys = ("status", "clock_basis", "plan_fingerprint", "exclusion_reasons", "work", "external_work_by_method",
                   "observations_s", "observation_history", "commit_event_s", "final_response_s", "server_startup_s",
                   "target_miss_s")
    return dict(preview_commit=PREVIEW_COMMIT, cutoff_commit=CUTOFF_COMMIT, source_service_commit=SERVICE_COMMIT,
                cutoff_archive_sha256=ARCHIVE_SHA, cutoff_event_sha256=EVENTS_SHA, previews=pairs,
                cutoff={key: cutoff[key] for key in report_keys} | dict(
                    event_count=len(events), support_counts=dict(Counter(row["support"] for row in result["cases"])),
                    omitted_mission_cases=len(result["omissions"]),
                    vsm=dict(library_calls=vsm["native_calls"], supported_states=vsm["supported_states"],
                             requested_states=vsm["requested_states"]),
                    avl_method_ledger=method_counts["avl"], flow5_method_ledger=method_counts["flow5"],
                ), eligible_service_timing_pairs=0)


def reason_code_violations(result):
    schema = json.loads(public_blob(CONTRACT, "contract/schema-v1.json", SCHEMA_SHA))
    definitions = schema["$defs"]
    case_items = definitions["result"]["properties"]["cases"]["items"]
    rule = definitions["case"]["properties"]["reason_code"]
    require(case_items == {"$ref": "#/$defs/case"} and rule == {"type": "string", "minLength": 1}
            and "reason_code" not in definitions["case"]["required"], "Unexpected pinned v1 case reason rule")
    return [row for row in result["cases"] if "reason_code" in row
            and (not isinstance(row["reason_code"], str) or not row["reason_code"])]


def direct_reason_discrepancy(result):
    invalid = reason_code_violations(result)
    require(len(invalid) == 130 and all(row["support"] == "direct" and row["reason_code"] is None
                                       and "reason" in row and row["reason"] is None for row in invalid),
            "B19 original wire reason fields differ from the documented 130 null success rows")
    return dict(contract_commit=CONTRACT, schema_sha256=SCHEMA_SHA, scope="result/cases/*/reason_code",
                strict_case_reason_code_check_passed=False, invalid_row_count=len(invalid),
                retained_null_fields=[{key: row[key] for key in ("case_id", "reason_code", "reason")} for row in invalid])


def direct_flow5(result, preview, events):
    method = result["flow5"]
    record_rows = {row["case_id"]: row for row in result["cases"]}
    planned = {row["case_id"]: row for row in preview["cases"]}
    accounted = {event["case_id"]: event for event in events if event["event"] == "case_accounted"}
    external = [event for event in events if event.get("method") == "flow5" and event["event"] in {
        "native_started", "native_finished"}]
    require(method["enabled"] is True and set(method["comparisons"]) == set(method["selection"]) == {"cruise", "climb"}
            and method["counts"] == {"cases": 2, "native_invocations": 4, "operating_points": 12, "retries": 0}
            and len(external) == 8, "B19 DIRECT flow5 method accounting differs")
    groups = {}
    for phase, comparison in method["comparisons"].items():
        diagnostic = f"flow5.{phase}"
        source = method["selection"][phase]["selected"]["case_id"]
        require(comparison["case_id"] == source and source in planned[diagnostic]["depends_on"]
                and record_rows[source]["support"] == record_rows[diagnostic]["support"] == "direct"
                and comparison["status"] == "compared"
                and comparison["counts"] == accounted[diagnostic]["counts"] ==
                {"native_invocations": 2, "operating_points": 6},
                f"Flow5 diagnostic and selected physical source disagree for {phase}")
        attempts = []
        predecessor = max(accounted[key]["sequence"] for key in planned[diagnostic]["depends_on"])
        for stage, points in (("bracket", 5), ("direct", 1)):
            work = f"{diagnostic}.{stage}"
            pair = [event for event in external if event["work_id"] == work]
            require(len(pair) == 2 and [event["event"] for event in pair] == ["native_started", "native_finished"],
                    f"Missing unique flow5 process pair for {work}")
            start, finish = pair
            require(all(event["case_id"] == diagnostic and event["source_case_id"] == source
                        and event["operating_points"] == points for event in pair)
                    and start["attempt_id"] == finish["attempt_id"] and start["pid"] == finish["pid"]
                    and finish["status"] == "returned" and finish["returncode"] == 0
                    and finish["operating_points_completed"] == points
                    and predecessor < start["sequence"] < finish["sequence"] < accounted[diagnostic]["sequence"],
                    f"Flow5 grouped points or source order changed for {work}")
            predecessor = finish["sequence"]
            attempts.append(dict(stage=stage, attempt_id=start["attempt_id"], start_sequence=start["sequence"],
                                 reap_sequence=finish["sequence"], operating_points=points,
                                 returned_points=finish["operating_points_completed"]))
        groups[phase] = dict(diagnostic_case_id=diagnostic, source_case_id=source,
                             selected=method["selection"][phase], status=comparison["status"], attempts=attempts,
                             axial_tolerance_crossed=comparison["axial_tolerance_crossed"],
                             pitch_discrepancy=comparison["pitch_discrepancy"])
    return groups


def direct_gaps(result, preview):
    rows = {row["case_id"]: row for row in result["cases"]}
    by_case = {gap["case_id"]: gap for gap in result["gaps"]}
    require(by_case.keys() == {key for key, row in rows.items() if row["support"] in {"unresolved", "excluded", "missing"}}
            and len(by_case) == len(result["gaps"])
            and all(rows[key]["reason"] == gap["reason"] and rows[key]["reason_code"] == gap["reason_code"]
                    for key, gap in by_case.items())
            and all(by_case.get(gap["case_id"]) == gap and rows[gap["case_id"]]["support"] == "excluded"
                    for gap in preview["gaps"])
            and result["requirement_gaps"] == preview["requirement_gaps"] and not result["omissions"],
            "DIRECT genuine gaps no longer match the original case or requirement evidence")
    return dict(case_gaps=result["gaps"], requirement_gaps=result["requirement_gaps"],
                warnings=result["warnings"], omissions=result["omissions"])


def direct_cg_retraction(audit, preview, events, *, grid_count=9):
    provisional, = (row for row in audit["observation_history"] if row["milestone"] == "provisional_cg")
    complete, = (row for row in audit["observation_history"] if row["milestone"] == "complete_cg")
    retraction, = (event for event in events if event["event"] == "retraction")
    required = {row["case_id"]: row["category"] for row in preview["cases"] if row["category"] in {"grid", "cruise"}}
    require(provisional["retraction"] == retraction and retraction["replacement_id"] == complete["id"]
            and provisional["received_s"] < retraction["received_s"] <= complete["received_s"]
            and set(complete["sources"]) == required.keys()
            and Counter(required.values()) == {"grid": grid_count, "cruise": 24}
            and all(support == "direct" for support in complete["source_support"].values()),
            f"DIRECT provisional CG retraction or complete {grid_count}-grid/24-cruise evidence differs")
    return retraction


def completed_direct(members, preview_directory, screen_directory, design, event_count):
    request, result, events, receipt = exchange(members, screen_directory)
    preview = matched_preview(members, preview_directory, request)
    require(len(events) == event_count and "time_limit_s" not in request["arguments"]
            and request["arguments"]["candidate_revision"] == design
            and preview["resources"]["workers"] == 5 and result["configuration"]["id"] == "stock-direct-v1",
            f"Expected the uninterrupted {design} stock direct exchange")
    audit = attempt_report(events, request, preview, result, client_receipt=receipt)
    require(audit["status"] == "completed" and not audit["pending_attempts"],
            f"Expected all {design} direct attempts to finish")
    return preview, result, events, audit


def direct_work(result, audit, *, avl, flow5, flow_points, dispatches, mission_rows, support, aliases):
    counts = result["work"]["method_counts"]
    work = audit["work"]
    external = {"avl": dict(process_starts=avl, process_reaps=avl, attempted_points=avl, completed_points=avl)}
    if flow5:
        external["flow5"] = dict(process_starts=flow5, process_reaps=flow5,
                                 attempted_points=flow_points, completed_points=flow_points)
    require(len(audit["accounted"]) == sum(support.values()) and Counter(row["support"] for row in result["cases"]) == support
            and work["logical_cases_dispatched"] == dispatches and work["native_retries_started"] == 0
            and work["native_reuses"] == aliases and work["estimates_published"] == 0
            and audit["external_work_by_method"] == external and counts["flow5"]["process_starts"] == flow5
            and all(counts["avl"][key] == avl for key in ("process_starts", "native_invocations", "operating_points"))
            and counts["avl"]["lifting_line_attempts"] == 0 and counts["logical_cases_reused"] == aliases
            and counts["logical_cases_accounted"] == mission_rows, "DIRECT work classification differs")
    return dict(source_method_counts=counts, support_counts=support)


def direct_vsm(result, audit, events, *, library_calls, supported_states):
    account, = (event for event in events if event["event"] == "case_accounted" and event["case_id"] == "low-speed.vsm")
    vsm = result["vsm"]
    require(account["support"] == "unresolved" and account["counts"] == vsm["counts"]
            and vsm["counts"]["native_calls"] == result["work"]["method_counts"]["vsm"]["native_invocations"] == library_calls
            and vsm["counts"]["supported_states"] == supported_states and vsm["counts"]["requested_states"] == 9
            and audit["observations_s"]["low_speed"] is None, "DIRECT VSM diagnostic classification differs")
    return {key: vsm[key] for key in ("status", "reason", "counts", "events")}


def direct_client_evidence(preview, result, audit, events, *, grid_count):
    retraction = direct_cg_retraction(audit, preview, events, grid_count=grid_count)
    return dict(screen={key: audit[key] for key in REPLAY_FIELDS}, server_timing=result["timing"],
                response_minus_commit_event_s=audit["final_response_s"] - audit["commit_event_s"],
                provisional_cg_retraction_s=retraction["received_s"], eligible_service_timing_pairs=0,
                **direct_gaps(result, preview))


def direct_report():
    preview, result, events, audit = completed_direct(direct_members(), DIRECT_PREVIEW, DIRECT_SCREEN, "b19", 854)
    work = direct_work(result, audit, avl=275, flow5=4, flow_points=12, dispatches=134, mission_rows=147,
                       support={"direct": 130, "unresolved": 5, "excluded": 16}, aliases=1)
    reuse = [{key: event[key] for key in ("sequence", "case_id", "work_id", "source_id", "source_case_id")}
             for event in events if event["event"] == "native_reused"]
    require({row["case_id"]: row["source_case_id"] for row in reuse} == preview["aliases"],
            "B19 DIRECT native reuse differs from the preview alias")
    reason = direct_reason_discrepancy(result)
    return dict(schema="fw-m9-public-b19-direct-replay-v1", direct_status_commit=DIRECT_STATUS,
                direct_artifact_commit=DIRECT_COMMIT, source_service_commit=SERVICE_COMMIT,
                corrected_reader_commit=CORRECTED_READER, archive_sha256=DIRECT_SHA, member_sha256=DIRECT_FILES,
                configuration=result["configuration"], avl_executable_sha256=result["bindings"]["solver"]["executable_sha256"],
                original_wire_case_schema=reason, event_count=len(events), flow5=direct_flow5(result, preview, events),
                exact_reuses=reuse, vsm=direct_vsm(result, audit, events, library_calls=17, supported_states=4),
                **work, **direct_client_evidence(preview, result, audit, events, grid_count=9))


def b06_corrected_reason_fields(result):
    successful = [row for row in result["cases"] if row["support"] == "direct"]
    require(not reason_code_violations(result) and len(successful) == 136
            and all("reason_code" not in row and "reason" in row and row["reason"] is None for row in successful),
            "Corrected B06 wire reason fields differ from the documented omission")
    return dict(contract_commit=CONTRACT, schema_sha256=SCHEMA_SHA, scope="result/cases/*/reason_code",
                strict_case_reason_code_check_passed=True, invalid_row_count=0,
                direct_rows_with_reason_code_omitted=len(successful),
                retained_null_reason_fields=[dict(case_id=row["case_id"], reason=row["reason"]) for row in successful])


def b06_direct_report():
    members = b06_direct_members()
    cutoff = cutoff_members()
    require(all(members[f"{B06_DIRECT_PREVIEW}/{name}"] == cutoff[f"{ARCHIVED_PREVIEW}/{name}"]
                for name in ("request.json", "response.json")),
            "Corrected B06 preview request or response differs from the archived B06 cutoff preview")
    preview, result, events, audit = completed_direct(members, B06_DIRECT_PREVIEW, B06_DIRECT_SCREEN, "b06", 782)
    work = direct_work(result, audit, avl=236, flow5=0, flow_points=0, dispatches=141, mission_rows=155,
                       support={"direct": 136, "unresolved": 5, "excluded": 18}, aliases=0)
    flow_gaps = [row for row in result["gaps"] if row["case_id"] in {"flow5.cruise", "flow5.climb"}]
    require(len(flow_gaps) == 2 and all(row["reason_code"] == "flow5_geometry_unqualified" for row in flow_gaps)
            and result["flow5"]["enabled"] is False and not result["flow5"]["comparisons"]
            and result["flow5"]["counts"]["native_invocations"] == 0,
            "B06 DIRECT unqualified flow5 evidence differs")
    return dict(schema="fw-m9-public-b06-direct-replay-v1", direct_artifact_commit=B06_DIRECT_COMMIT,
                source_service_commit=CORRECTED_READER, archive_sha256=B06_DIRECT_SHA, member_sha256=B06_DIRECT_FILES,
                same_preview_request_and_response_as_cutoff=True,
                configuration=result["configuration"], avl_executable_sha256=result["bindings"]["solver"]["executable_sha256"],
                original_wire_case_schema=b06_corrected_reason_fields(result), event_count=len(events),
                flow5_gaps=flow_gaps, vsm=direct_vsm(result, audit, events, library_calls=15, supported_states=7),
                **work, **direct_client_evidence(preview, result, audit, events, grid_count=17))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    design = parser.add_mutually_exclusive_group()
    design.add_argument("--direct", action="store_true", help="Replay the complete published B19 DIRECT exchange")
    design.add_argument("--direct-b06", action="store_true", help="Replay the corrected uninterrupted B06 exchange")
    args = parser.parse_args()
    report = direct_report() if args.direct else b06_direct_report() if args.direct_b06 else public_report()
    if args.verify:
        require(json.loads(args.verify.read_bytes()) == report, "Saved M7 public replay differs")
        print(f"Verified {args.verify}")
    else:
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
