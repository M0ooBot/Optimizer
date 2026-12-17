"""Authenticate B06 saved indexes and replay public receipt and storage evidence offline."""

from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from functools import lru_cache
from gzip import decompress
from importlib import import_module
from io import StringIO
import json
import os
from pathlib import Path

import handoff
import resources
import saved
from saved import candidate, identity, require


PIN = "dd628e3fe6d484cd355da383cf98261c363f0d97"
FOLDER = "docs/studies/fw-integration/m9/timing/b06"
FILES = {
    "report.json": "dea6e2890ef700e6163491c408e384260eaa50d0963111cf93181224f4dedfbd",
    "details.jsonl.gz": "04df221a5525dd49529ed502bc916c91c3b17b572e05b86d2ab68c34bbe435d6",
    "disk.jsonl.gz": "d4dafac44e28dd742092729c05c47db24a2ca007efb259f962b7e7b3e6c41dc0",
    "tree-end.json": "cb2a92e917e26dc6f3565f069bba520c544c38f53cb7bd8508e4b93cd5a9139f",
    "attribution.json": "f67b72b0ee40e4049948ac7e25afad374d5a95e41e10aa1b11ec351ecbf4f21c",
    "handoff/manifest.json": "b64bac99c6881bedc73997fd928dd35c4eb76a5b4d2eacf9920c5ea05672d0aa",
}
PRIVATE_MANIFEST = "1ee2f778f60015e0041ebb9d455b8f679d6231d8d8dd24d914eea2b254fa2115"
DETAIL = "30410a5ed6c80422dc7eef29c9342a3502061295157bb0b9a47166bcc2c466c1"
ORDER = ("rd", "dr", "rd", "dr")
R_PLAN = "9c1abb43debcf3fd2371a87e569837de4697087b9959bb30faf63994c9beb155"
PLAN = {"d": candidate.PLANS["b06", candidate.D], "r": R_PLAN}


def bound_file(name):
    return candidate.verified(candidate.blob(PIN, f"{FOLDER}/{name}"), FILES[name], "B06 public evidence")


def audit_campaign(report, details):
    require(report["schema"] == "fw-m9-candidate-timing-audit-v1" and report["workload"] == "b06"
            and report["purpose"] == "nominal" and report["campaign_completed"] is True and not report["campaign_issues"],
            "B06 campaign identity differs")
    require((report["candidate"], report["source"], report["service_wheel_sha256"], report["model_sha256"],
             report["stock_avl_sha256"]) == (candidate.CANDIDATE, candidate.SOURCE, candidate.WHEEL_HASH,
                                             candidate.MODEL_HASH, candidate.AVL), "B06 deployment differs from nomination")
    require(report["host_policy"]["cpu_affinity"] == list(range(8))
            and report["host_policy"]["service_memory_limit_mib"] == candidate.RESOURCES["memory_mib"],
            "B06 admission policy differs")
    order = [(f"b06-{round_name}-{side}", side, round_name)
             for round_name, pair in zip(identity.ROUNDS, ORDER, strict=True) for side in pair]
    require([(a["id"], a["arm"], a["round"]) for a in report["attempts"]] == order
            and list(details) == [name for name, _, _ in order]
            and all(row["status"] == row["client"]["status"] == "completed" for row in report["attempts"]),
            "B06 registered attempt order or completion differs")
    for values in ([a["artifact_sha256"][key] for a in report["attempts"]] for key in ("capture", "result", "wire")):
        require(len(set(values)) == len(order) and all(identity.DIGEST.fullmatch(value) for value in values),
                "B06 logged attempt artifact is duplicated or unbound")
    for field in ("saved_result_sha256", "scheduler_sha256"):
        require(len({row["saved"][field] for row in report["attempts"]}) == len(order),
                "B06 saved result or scheduler identity is duplicated")
    attempts = report["attempts"]
    require(all(first["submission_ns"] < first["endpoint_ns"] < second["submission_ns"]
                for first, second in zip(attempts, attempts[1:])), "B06 ordinary attempts overlap or run out of order")
    require(set(report["server_boundaries_monotonic_ns"]) == {"d", "r"}, "B06 persistent server identities differ")
    for side, boundary in report["server_boundaries_monotonic_ns"].items():
        first = next(row for row in attempts if row["arm"] == side)
        require(boundary["server_start"] < boundary["server_ready"] < first["submission_ns"]
                and attempts[-1]["endpoint_ns"] < boundary["cleanup_start"] <= boundary["cleanup_end"],
                "B06 persistent server start or cleanup order differs")


def portable_inputs(report):
    manifest = candidate.decode(bound_file("handoff/manifest.json"))
    require(manifest["schema"] == "fw-m9-saved-result-exchange-v1" and manifest["workload"] == manifest["key"] == "b06"
            and manifest["purpose"] == report["purpose"] and manifest["scope"] == "portable_previews"
            and manifest["saved_results_in_bundle"] is False and manifest["audit_sha256"] == FILES["report.json"]
            and manifest["source_revision"] == report["source"] and manifest["wheel_sha256"] == report["service_wheel_sha256"]
            and manifest["capture_index_sha256"] == report["exact_artifact_sha256"]["capture_index"]
            and manifest["operator_plan_sha256"] == report["exact_artifact_sha256"]["plan"]
            and manifest["files"].keys() == handoff.MEMBERS, "B06 portable handoff linkage differs")
    require(len(manifest["attempts"]) == len(report["attempts"]), "B06 portable attempt denominator differs")
    for entry, attempt in zip(manifest["attempts"], report["attempts"], strict=True):
        require(entry == {k: attempt[k] for k in ("id", "arm", "round", "original_attempt_sha256")} | {
            "request_sha256": attempt["artifact_sha256"]["request"], "preview_sha256": attempt["artifact_sha256"]["preview"],
            "returned_result_sha256": attempt["artifact_sha256"]["result"],
            "saved_result_sha256": attempt["saved"]["saved_result_sha256"], "saved_scheduler_sha256": attempt["saved"]["scheduler_sha256"],
        }, "B06 portable saved or returned hash differs")
    files = {}
    for name, spec in manifest["files"].items():
        packed = candidate.verified(candidate.blob(PIN, f"{FOLDER}/handoff/{name}"), spec["gzip_sha256"], "B06 gzip member")
        raw = candidate.verified(decompress(packed), spec["sha256"], "B06 portable member")
        require(len(packed) == spec["gzip_bytes"] and len(raw) == spec["bytes"], "B06 portable member sizes differ")
        files[name] = raw
    earlier = candidate.tar_files(candidate.verified(
        candidate.blob(candidate.CANDIDATE, f"{candidate.BASE}/candidate/stock-previews.tar.gz"),
        candidate.PREVIEW_HASH, "M7 B06 D preview archive"))
    require(files["d/preview.json.gz"] == earlier["candidate-b06/response.json"], "B06 D preview differs from the M7 nomination")
    return files


def check_previews(files, reference):
    mission = reference["mission"]
    declaration = reference["mission_declaration"]
    expected, roles = candidate.derive_roles("b06", declaration, mission)
    schemas = {name: candidate.decode(candidate.verified(candidate.blob(candidate.SOURCE, f"{candidate.BASE}/contract/{name}"),
                                                        sha, name)) for name, sha in candidate.SCHEMAS.items()}
    rows = {}
    for side, config in identity.CONFIGS.items():
        request = candidate.decode(files[f"{side}/request.json.gz"])
        preview = candidate.decode(files[f"{side}/preview.json.gz"])
        candidate.validate(request, schemas, config, "request")
        candidate.validate(preview, schemas, config, "preview")
        args = request["arguments"]
        preimage = preview["plan_fingerprint_input"]
        require(request["name"] == "screen_design" and args["engine"] == preview["engine"] == candidate.ENGINE
                and args["candidate_revision"] == preview["revision"] == "b06"
                and not args.get("preview") and args.get("time_limit_s") is None
                and args["compute"] == dict(mode="custom", cpu_limit=8, use_accelerators=False)
                and args["mission_declaration"] == declaration and args["configuration"] == config
                and preimage["configuration"] == preview["configuration"] == dict(id=config, fingerprint=candidate.CONFIGS[config]),
                "B06 request or configuration differs")
        require(candidate.digest(candidate.canonical(preimage)) == preview["plan_fingerprint"] == PLAN[side]
                and preimage["mission_sha256"] == candidate.digest(candidate.canonical(mission))
                and preimage["cases"] == preview["cases"] and preimage["work_bounds"] == preview["work_bounds"]
                and preimage["resource_policy"] == candidate.RESOURCES, "B06 frozen plan fingerprint or mission differs")
        require(preview.get("policy") == (candidate.EXPERIMENT if side == "r" else None)
                and preview["installation"] == mission["installation"] and preview["reference"] == mission["reference"]
                and preview["thresholds"] == mission["quantities"], "B06 preview policy or physical setup differs")
        rows[side] = identity.index(preview["cases"], "case_id")
        candidate.audit_roles(rows[side], "b06", expected, roles)
    for key, left in rows["d"].items():
        right = rows["r"][key]
        deps = list(left["depends_on"])
        if left["category"] == "launch" and left["mode"] == "full" and not left["gap"]:
            deps.append(key.removesuffix(".full") + ".off")
        require(all(right.get(field) == left.get(field) for field in ("category", "mode", "condition", "gap"))
                and right["depends_on"] == deps, "B06 D/R physical case or dependency differs")
    return rows


@lru_cache(maxsize=1)
def anchors():
    saved.configure_git()
    report = candidate.decode(bound_file("report.json"))
    detail = candidate.verified(decompress(bound_file("details.jsonl.gz")), DETAIL, "B06 detail stream")
    require(report["detail_sha256"] == DETAIL, "B06 detail digest linkage differs")
    details = identity.index([row for row in map(candidate.decode, detail.splitlines()) if row["kind"] == "attempt"], "id")
    audit_campaign(report, details)
    source_files = portable_inputs(report)
    release, digest, _, route = candidate.PRIOR["b06"]
    historical = candidate.tar_files(candidate.verified(candidate.blob(release, f"{candidate.BASE}/direct/b06-client.tar.gz"),
                                                        digest, "historical B06 physical input capture"))
    _, prior, _, _ = candidate.capture(historical, route)
    shared_runtime = saved.b19_anchors()["reference"]["bindings"]
    reference = {name: prior[name] for name in ("mission", "mission_declaration", "bindings")}
    reference["bindings"] = prior["bindings"] | {key: shared_runtime[key] for key in ("model_sha256", "methods", "solver", "experiment")}
    inputs = candidate.public_inputs("b06")
    hashes = {}
    for name, data in inputs.members.items():
        local = name.removeprefix(f"{inputs.design}/")
        if local != name:
            key = f"designs/flying-wing-1/{local}"
        else:
            key = f"catalog/{name.rsplit('/', 1)[-1]}"
        hashes[key] = candidate.digest(data)
    require(hashes == reference["bindings"]["snapshot_hashes"], "B06 original input snapshot differs")
    check_previews(source_files, reference)
    return dict(key="b06", manifest_sha=PRIVATE_MANIFEST, report_sha=FILES["report.json"], report=report, details=details,
                source_files=source_files, reference=reference)


def b06_objects(document, detail, attempt):
    """Match the B06 locator ledger, including native returns without a state."""
    inventory = detail["original_files"]
    reported = attempt["saved"]
    require(len(inventory) == reported["original_file_count"]
            and identity.compact_sha(inventory) == reported["original_inventory_sha256"]
            and all(identity.DIGEST.fullmatch(sha) for sha in inventory.values())
            and inventory["result.json"] == detail["saved_result_sha256"] == reported["saved_result_sha256"]
            and inventory["scheduler.json"] == detail["scheduler_sha256"] == reported["scheduler_sha256"],
            "B06 result or scheduler locator differs from the sealed file inventory")
    require({path.removeprefix("inputs/"): sha for path, sha in inventory.items() if path.startswith("inputs/")}
            == document["bindings"]["snapshot_hashes"], "B06 snapshot does not bind the original file inventory")
    objects = document["blob_index"]
    require(len(objects) == reported["evidence_object_count"]
            and objects == {path.removeprefix("objects/"): path for path in inventory if path.startswith("objects/")}
            and all(path == f"objects/{sha}" and inventory[path] == sha for sha, path in objects.items())
            and document["vsm"]["blob"] in objects, "B06 content object address differs")
    require(document["flow5"]["enabled"] is False and not document["flow5"]["comparisons"]
            and not any(path.startswith("flow5/") for path in inventory)
            and set(attempt["external_work_by_method"]) == {"avl"} and attempt["diagnostics"]["flow5"] is None,
            "B06 ineligible Flow5 processed native work")
    records = document["mission_result"]["records"]
    native_only = total = 0
    for key, evidence in document["evidence_index"].items():
        require(evidence.keys() == {"case", "attempts"} and evidence["case"] in objects, "B06 dense case address differs")
        for identifier, entry in evidence["attempts"].items():
            require(identifier.isdecimal() and entry["native"] and set(entry["native"].values()) <= objects.keys(),
                    "B06 native attempt address differs")
            if entry.keys() == {"native"}:
                record = records[key]
                require(record["phase"] == "launch" and record["mode"] == "off"
                        and record["state"]["status"] == "unresolved" and record["state"].get("state_id") is None
                        and len(evidence["attempts"]) == 1, "B06 native-only attempt claims resolved state")
                native_only += 1
            else:
                require(entry.keys() == {"state", "native", "intermediate_states"}
                        and entry["state"] in objects and set(entry["intermediate_states"]) <= objects.keys(),
                        "B06 native attempt state or intermediate address differs")
            total += 1
    avl = document["work"]["method_counts"]["avl"]
    require(native_only == 2 and total == avl["native_attempts_started"] == avl["native_attempts_reaped"]
            == attempt["external_work_by_method"]["avl"]["process_starts"], "B06 native work denominator differs")
    return native_only


def check_estimate(key, row, wanted, observation, records, evidence):
    record = records[key]
    state = record["state"]
    hashes = record["observation_hashes"]
    parent = key.split(".roll.")[0]
    require(wanted["depends_on"][0] == record["parent"] == parent
            and state["parent_state_sha256"] == records[parent]["observation_hashes"]["full"],
            "B06 terminal estimate has a different parent observation")
    require(all(row.get(field) == value for field, value in wanted.items())
            and row["category"] == observation["category"] == record["phase"] == "roll"
            and row["support"] == observation["support"] == "estimated" and row["source_ids"] == [parent]
            and wanted["method_bounds"]["estimate_possible"] is True and not record["dispatch_gap"]
            and record["id"] == key and record["mode"] == row["mode"] and record["condition"] == row["condition"]
            and record["shared_from"] is None and state["status"] == "estimate-only"
            and state["reduction_estimate"]["status"] == "estimated"
            and not record["counts"].get("process_starts") and not evidence[key]["attempts"],
            "B06 terminal estimate claims direct evidence or changed physical role")
    require(identity.compact_sha(row) == observation["public_case_sha256"]
            and hashes.keys() == {"full", "summary"} and hashes == observation["observation_hashes"]
            and identity.DIGEST.fullmatch(hashes["full"])
            and candidate.digest(candidate.canonical(state)) == hashes["summary"]
            and evidence[key]["case"] == observation["dense_case_object_sha256"]
            and observation["native_evidence_pointer"] == f"/evidence_index/{key}",
            "B06 terminal estimate evidence locator or retained digest differs")


def b06_cases(document, plan, detail, side):
    cases = identity.index(document["cases"], "case_id")
    records = document["mission_result"]["records"]
    evidence = document["evidence_index"]
    estimated = {key for key, row in records.items() if row["execution"] == "estimate-only"}
    require(estimated == {key for key, row in cases.items() if row["support"] == "estimated"}
            and len(estimated) == (6 if side == "r" else 0), "B06 terminal estimated scope differs")
    if not estimated:
        return saved.verify_cases(document, plan, detail) | {"terminal_estimated": 0}
    predicted = identity.index(plan["cases"], "case_id")
    observed = detail["cases"]
    require(len({item["case"] for item in evidence.values()}) == len(evidence), "B06 shared dense case address")
    for key in estimated:
        check_estimate(key, cases[key], predicted[key], observed[key], records, evidence)
    direct_records = {key: value for key, value in records.items() if key not in estimated}
    view = document | {"cases": [row for row in document["cases"] if row["case_id"] not in estimated],
                       "mission_result": document["mission_result"] | {"records": direct_records},
                       "evidence_index": {key: value for key, value in evidence.items() if key not in estimated}}
    direct_plan = plan | {"cases": [row for row in plan["cases"] if row["case_id"] not in estimated]}
    direct_detail = detail | {"cases": {key: value for key, value in observed.items() if key not in estimated}}
    result = saved.verify_cases(view, direct_plan, direct_detail)
    return result | {"cases": len(cases), "mission_records": len(records), "terminal_estimated": len(estimated),
                     "support": dict(Counter(row["support"] for row in cases.values()))}


def _verified_documents(bundle_dir, anchors):
    with saved.confined_bundle(bundle_dir) as root:
        entries = saved.verify_manifest(saved.read_regular(root, "manifest.json", saved.MAX_MANIFEST), anchors)
        require(set(os.listdir(root)) == entries.keys() | {"manifest.json"}, "B06 saved exchange directory inventory differs")
        ids = set()
        for attempt in anchors["report"]["attempts"]:
            identifier = attempt["id"]
            with saved.directory(identifier, parent=root) as member:
                require(os.fstat(member).st_dev == os.fstat(root).st_dev and os.listdir(member) == ["result.json.gz"],
                        "B06 saved exchange member inventory differs")
                document = saved.decode_saved(saved.read_regular(member, "result.json.gz", saved.MAX_COMPRESSED), entries[identifier])
            plan = saved.verify_plan(document, attempt, anchors)
            detail = anchors["details"][identifier]
            native_only = b06_objects(document, detail, attempt)
            summary = b06_cases(document, plan, detail, attempt["arm"])
            require(document["run_id"] not in ids and summary["cases"] == 159 and summary["mission_records"] == 155,
                    "B06 saved result identity or case coverage differs")
            ids.add(document["run_id"])
            yield identifier, document, summary | {"native_without_state": native_only}


def iter_saved(bundle_dir):
    """Yield authenticated B06 attempt IDs and parsed indexes in sealed order."""
    for identifier, document, _ in _verified_documents(bundle_dir, anchors()):
        yield identifier, document


def client_clocks(attempt, detail):
    client = attempt["client"]
    elapsed = (attempt["endpoint_ns"] - attempt["submission_ns"]) / 1e9
    commit = client["commit_event_s"]
    resources.close(client["response_s"], elapsed, "B06 submitted or responded clock differs")
    resources.close(client["receipt_after_commit_event_s"], elapsed - commit, "B06 client commit gap differs")
    require(0 < commit < elapsed, "B06 client commit order differs")
    observations = identity.index(detail["observation_history"], "milestone")
    require(observations.keys() == resources.TARGETS.keys() - {"committed_receipt"}
            and all(isinstance(row["id"], str) and row["id"] for row in observations.values())
            and len({row["id"] for row in observations.values()}) == len(observations), "B06 milestone identities differ")
    cases = detail["cases"]
    found = {"committed_receipt": elapsed}
    for name, row in observations.items():
        chosen = row["sources"]
        require(len(chosen) == len(set(chosen)) > 0 and set(chosen) <= cases.keys()
                and row["source_support"] == {key: cases[key]["support"] for key in chosen}
                and 0 <= row["server_s"] <= row["received_s"] < commit and row["provisional"] is (name == "provisional_cg"),
                "B06 milestone source or clock differs")
        categories = {"geometry": {"geometry"}, "low_speed": {"vsm"}, "aerodynamic": {"cruise", "launch", "grid", "fast", "roll"},
                      "launch": {"launch", "roll"}}
        if name in categories:
            require(len(chosen) == 1 and cases[chosen[0]]["category"] in categories[name], "B06 milestone source role differs")
        if name == "complete_cg":
            minimum = {key for key, case in cases.items() if case["category"] in {"cruise", "grid"}}
            require(len(minimum) == 41 and set(chosen) == minimum, "B06 complete CG denominator differs")
        qualified = all(cases[key]["support"] == "direct" for key in chosen)
        require(row["qualified_for_milestone"] is qualified and qualified is (name != "low_speed"), "B06 milestone credit differs")
        found[name] = row["received_s"] if qualified else None
    early, complete = (observations[key] for key in ("provisional_cg", "complete_cg"))
    replacement = early["retraction"]
    require(replacement["event"] == "retraction" and replacement["observation_id"] == early["id"]
            and replacement["replacement_id"] == complete["id"] and early["server_s"] < replacement["elapsed_s"] <= complete["server_s"]
            and all(row["retraction"] is None for name, row in observations.items() if name != "provisional_cg"),
            "B06 provisional CG replacement differs")
    for name, when in found.items():
        target = resources.TARGETS[name]
        if when is None:
            require(client["milestones_s"][name] is None and client["target_miss_s"][name] is None, "B06 unsupported VSM credited")
            continue
        resources.close(client["milestones_s"][name], when, "B06 qualified milestone receipt differs")
        if target is not None:
            resources.close(client["target_miss_s"][name], max(0, when - target), "B06 milestone target miss differs")
    return found | {"commit_event_s": commit}


def sampled_public_increases(disk, attempts, attrs):
    samples = [(row["started_monotonic_ns"], row["finished_monotonic_ns"], row["groups"]["public_retained"])
               for row in disk[1:-1]]
    stable = [(start, finish, groups) for start, finish, groups in samples
              if all(groups[key] == 0 for key in ("disappeared_entries", "unreadable_entries", "skipped_links_or_special"))]
    cumulative, previous = 0, 0
    result = {}
    for attempt, attr in zip(attempts, attrs, strict=True):
        commit = attempt["submission_ns"] + round(attempt["client"]["commit_event_s"] * 1e9)
        end = cumulative + attempt["saved"]["original_file_count"]
        before = next((g for start, stop, g in reversed(stable) if previous <= start <= stop <= commit
                       and g["files"] == cumulative), None)
        after = next((g for start, _, g in stable if start >= commit and g["files"] == end), None)
        require(before is not None and after is not None, "B06 retained public size sample is missing")
        delta = {key: after[key] - before[key] for key in ("files", "file_bytes", "allocated_bytes")}
        require(delta == attr["saved"]["sampled_retained_public_increment"] and all(value > 0 for value in delta.values()),
                "B06 sampled retained public increment differs")
        result[attempt["id"]] = delta
        previous, cumulative = commit, end
    return result


def audit_receipts(anchors, attrib, disk, tree):
    report, details = anchors["report"], anchors["details"]
    require(attrib["schema"] == "fw-m9-candidate-attribution-v1" and attrib["workload"] == report["workload"]
            and attrib["purpose"] == report["purpose"] and attrib["audited_campaign_completed"] is True
            and attrib["original_sha256"] == dict(audit_report=FILES["report.json"], audit_details_decoded=DETAIL,
                                                   audit_details_file=FILES["details.jsonl.gz"], disk_stream=FILES["disk.jsonl.gz"]),
            "B06 attribution provenance differs")
    require(attrib["eligible_timing_claim"] is report["eligible_timing_claim"] is False
            and report["nominal_timing_evidence_complete"] is False and report["m8_independent_review_required"] is True
            and attrib["source_usable_warm_pairs"] == report["usable_warm_pairs"] == 0,
            "B06 unqualified timing or review status differs")
    attempts = report["attempts"]
    by_id = {}
    for attr, attempt in zip(attrib["attempts"], attempts, strict=True):
        identifier = attempt["id"]
        detail = details[identifier]
        require(all(attr[name] == attempt[name] for name in ("id", "arm", "round", "status"))
                and attr["saved"]["exact_saved_result_sha256"] == detail["saved_result_sha256"]
                and attr["saved"]["exact_saved_scheduler_sha256"] == detail["scheduler_sha256"]
                and attr["saved"]["exact_original_inventory_sha256"] == attempt["saved"]["original_inventory_sha256"]
                and attr["saved"]["exact_original_file_count"] == attempt["saved"]["original_file_count"]
                and attr["saved"]["original_public_bytes_exact"] is None, "B06 attribution and attempt identities differ")
        bound = attempt["artifact_sha256"] | {"attempt": attempt["original_attempt_sha256"]}
        require(attr["artifacts"].keys() == bound.keys() and all(
                value["sha256"] == bound[key] and type(value["exact_bytes"]) is int and value["exact_bytes"] > 0
                for key, value in attr["artifacts"].items()), "B06 attributed client capture hash differs")
        require(attr["exact_private_file_count"] == len(bound)
                and attr["exact_private_bytes"] == sum(value["exact_bytes"] for value in attr["artifacts"].values())
                and all(attr["artifacts"][kind]["exact_bytes"] == len(anchors["source_files"][f"{attempt['arm']}/{kind}.json.gz"])
                        for kind in ("request", "preview")), "B06 attributed client capture lengths differ")
        values = client_clocks(attempt, detail)
        require(values["complete_cg"] > 90 and values["committed_receipt"] > 300, "B06 client target outcome differs")
        staging = handoff.stages(attr, values, attempt["work"]["native_processes_reaped"])
        by_id[identifier] = {"milestones_s": values, "staging": staging, "capacity": resources.capacity(attempt)}
    disk_summary = resources.disk_summary(disk, attempts)
    increments = sampled_public_increases(disk, attempts, attrib["attempts"])
    resources.check_sampled(tree)
    require(tree["state"] == "tracked_processes_absent" and report["resources"]["sampled_tree_cleanup_confirmed"] is True,
            "B06 campaign sampled cleanup differs")
    ranges = []
    for name, order, pair, attr in zip(identity.ROUNDS, ORDER, report["pairs"], attrib["pairs"], strict=True):
        names = [f"b06-{name}-{side}" for side in order]
        require(pair["round"] == attr["round"] == name and pair["attempts"] == names and attr["order"] == list(order)
                and pair["complete_client_pair"] is attr["completed_client_pair"] is True
                and pair["timing_evidence_ready"] is attr["source_timing_evidence_ready"] is False
                and attr["source_issue_count"] == len(pair["issues"]),
                "B06 timing pair registration differs")
        d, r = (by_id[f"b06-{name}-{side}"] for side in "dr")
        for key, item in pair["observed"].items():
            first, second = (row["milestones_s"][key] for row in (d, r))
            if first is None:
                require(second is item["d"] is item["r"] is item["r_minus_d_s"] is None, "B06 unsupported timing paired")
            else:
                resources.close(item["d"], first, "B06 paired D receipt differs")
                resources.close(item["r"], second, "B06 paired R receipt differs")
                resources.close(item["r_minus_d_s"], second - first, "B06 paired time delta differs")
        staging_delta = r["staging"]["staging_s"] - d["staging"]["staging_s"]
        resources.close(attr["r_minus_d_server_evidence_staging_s"], staging_delta, "B06 paired staging delta differs")
        if name != "cold":
            ranges.append(pair["observed"])
    require(len(ranges) == report["observed_warm_pairs"] == 3, "B06 warm timing pairs differ")
    return dict(attempts=by_id, disk=disk_summary, sampled_public_increases=increments,
                warm_observed=resources.warm_summary(ranges, report["warm_observed_summary"]), timing_qualified=False)


def main():
    parser = saved.QuietArguments(description=__doc__)
    parser.add_argument("bundle_dir", type=Path, help="locally authorized saved-index bundle")
    parser.add_argument("--identity-only", action="store_true", help="run identity, receipt and storage checks only")
    args = parser.parse_args()
    stage = "authentication"
    try:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            inputs = anchors()
            attribution = candidate.decode(bound_file("attribution.json"))
            attributes = identity.index(attribution["attempts"], "id")
            disk = [candidate.decode(line) for line in decompress(bound_file("disk.jsonl.gz")).splitlines()]
            receipts = audit_receipts(inputs, attribution, disk, candidate.decode(bound_file("tree-end.json")))
            peers = {} if args.identity_only else {name: import_module(f"b06_{name}") for name in ("decisions", "physics")}
            summaries = {}
            downstream = {name: {} for name in peers}
            for identifier, document, summary in _verified_documents(args.bundle_dir, inputs):
                summaries[identifier] = summary
                record = attributes[identifier]["saved"]
                for before, after in (("elapsed_s", "server_pre_saver_elapsed_s"),
                                      ("work_and_cleanup_s", "server_worker_and_cleanup_duration_s"),
                                      ("evidence_staging_s", handoff.STAGING)):
                    resources.close(document["timing"][before], record[after], "B06 exact saved stage duration differs")
                for name, module in peers.items():
                    stage = name
                    downstream[name][identifier] = module.audit_saved(identifier, document)
                stage = "authentication"
            pairs = {}
            for name, module in peers.items():
                stage = name
                if hasattr(module, "audit_pairs"):
                    pairs[name] = module.audit_pairs(downstream[name])
                for result in downstream[name].values():
                    result.pop("metric_inventory", None)
            stage = "output"
            result = dict(authenticated=summaries, receipts=receipts, downstream=downstream, pairs=pairs,
                          scheduler_bodies_present=False, native_object_bodies_present=False)
            saved.safe_summary(result)
    except Exception:
        parser.exit(2, f"B06 replay stopped during {stage}. Details withheld.\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
