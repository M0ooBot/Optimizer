"""Verify saved K7 trials and write compact evidence after the timed receipt."""

import argparse
from collections import Counter, defaultdict
from importlib.util import module_from_spec, spec_from_file_location
import json
from math import isclose, isfinite
import os
from pathlib import Path, PurePosixPath
import re
from time import monotonic_ns


STOCK = Path(__file__).resolve().parents[2] / "stock" / "verify_tree.py"
SPEC = spec_from_file_location("k7_stock_tree", STOCK)
tree = module_from_spec(SPEC)
SPEC.loader.exec_module(tree)
ENGINE = "fw-successor-routine-v1"
ARMS = {"b06-v1": ("b06", "stock-direct-v1"), "b06-v2": ("b06", "stock-direct-v2"),
        "b06m7-v2": ("b06m7", "stock-direct-v2"), "b06m7-v1": ("b06m7", "stock-direct-v1"),
        "b06-recheck": ("b06", "stock-direct-v2")}
PATH = re.compile(r"(?<![\w.])(?:[a-zA-Z]:[\\/]|\\\\|//|/(?!/))[^\s,;()\[\]'\"<>]+")
JSON_POINTER = re.compile(r"/(?:mission_result|mission|cases|report|records)(?:/[A-Za-z0-9_~.-]+)*\Z")
REQUIREMENTS = {"W2", "W3", "W4", "W5", "W6", "W7", "W9", "W10", "W12", "P1"}
STATE = ("elevator_deg", "alpha_deg", "electrical_power_w", "required_thrust_n", "applied_thrust_n",
         "assessment", "sign", "helix", "pitch_deg", "band_offset_deg", "travel_margin_deg", "parent_supported",
         "available_roll_range_deg", "endpoint_residuals", "required_roll_deg", "gap")
CASES = ("case_id", "category", "mode", "operation", "condition", "depends_on", "direct_recheck_depends_on",
         "support", "status", "execution", "reason", "reason_code", "source_ids", "alias_of", "comparison_seed")


def only(value, fields):
    return {key: value[key] for key in fields if key in value}


def sanitize(value):
    if isinstance(value, dict):
        return {sanitize(key): row if key in {"pointer", "json_pointer"} and isinstance(row, str)
                and JSON_POINTER.fullmatch(row) else sanitize(row) for key, row in value.items()
                if key not in {"pid", "ppid", "start_ticks", "boot_id", "invocation", "host", "command", "argv",
                               "result", "result_path", "server_command", "path", "cwd", "root"}}
    if isinstance(value, (list, tuple)):
        return [sanitize(row) for row in value]
    if isinstance(value, str):
        match = PATH.search(value)
        if match:
            return value[:match.start()] + "[local path removed]"
    return value


def read_doc(path):
    raw = path.read_bytes()
    return tree.document(raw), tree.digest(raw)


def output(path, value):
    with path.open("xb") as stream:
        stream.write(tree.encode(value))
        stream.flush()
        os.fsync(stream.fileno())


def source(file, pointer=""):
    tree.relative(file)
    return {"file": file, "pointer": pointer}


def pointer(key):
    return str(key).replace("~", "~0").replace("/", "~1")


def complete_cg(milestones, retracts, *, expected):
    full = [item for item in milestones if item["milestone"] == "complete_cg"]
    provisional = [item for item in milestones if item["milestone"] == "provisional_cg"]
    tree.check(len(full) <= 1 and len(provisional) <= 1, "Duplicate CG observations")
    if not full:
        tree.check(not expected, "Completed mission is missing its complete CG observation")
        return None
    final = full[0]
    sources = final.get("source_ids")
    tree.check(final.get("provisional") is False and final.get("observation_id") and isinstance(sources, list)
               and sources and len(sources) == len(set(sources)), "Complete CG observation lacks distinct verified source IDs")
    if provisional:
        first = provisional[0]
        first_sources = first.get("source_ids") or []
        links = [row for row in retracts if row.get("observation_id") == first.get("observation_id")]
        tree.check(first.get("provisional") is True and first.get("observation_id") != final["observation_id"]
                   and first_sources and len(first_sources) == len(set(first_sources)) and set(first_sources) <= set(sources)
                   and len(links) == 1 and links[0].get("replacement_id") == final["observation_id"]
                   and first["event_line"] < links[0]["event_line"] < final["event_line"],
                   "Provisional CG retraction and complete replacement disagree")
    return final


def client(arm, folder, *, receipt_sha256, delivery_sha256):
    receipt, receipt_sha = read_doc(folder / "receipt.json")
    delivery, delivery_sha = read_doc(folder / "delivery.json")
    tree.check(receipt_sha == tree.pin(receipt_sha256), "Client receipt differs from the independently recorded digest")
    tree.check(delivery_sha == tree.pin(delivery_sha256), "Client delivery differs from the independently recorded digest")
    request, request_sha = read_doc(folder / "request.json")
    response, response_sha = read_doc(folder / "response.json")
    tree.check(delivery["receipt_sha256"] == receipt_sha and receipt["request_sha256"] == request_sha
               and receipt["response_sha256"] == response_sha, "Client request, response or delivery digest differs")
    revision, configuration = ARMS[arm]
    args = request["arguments"]
    tree.check(args["engine"] == ENGINE and args["configuration"] == configuration
               and args["design_folder"] == "flying-wing-1"
               and ((arm == "b06-recheck" and request["name"] == "investigate")
                    or (arm != "b06-recheck" and request["name"] == "screen_design" and args["preview"] is False
                        and args["candidate_revision"] == revision)), "Client request is outside the named K7 arm")
    event_bytes = (folder / "events.jsonl").read_bytes()
    event_sha = tree.digest(event_bytes)
    tree.check(receipt.get("events_sha256") == event_sha, "Client event stream differs from its authenticated receipt")
    request_id = 2 if receipt.get("pre_submit_preview_sha256") else 1
    events = []
    for line_index, line in enumerate(event_bytes.splitlines(), 1):
        row = tree.document(line)
        if row["request_id"] == request_id:
            events.append((line_index, row))
    milestones, retracts, counts, method_counts = [], [], Counter(), defaultdict(Counter)
    start_ids, reap_ids = set(), set()
    previous = 0.0
    for index, row in events:
        event, received = row["event"], row["received_s"]
        tree.check(type(received) in (float, int) and isfinite(received) and received >= previous,
                   "Client event clock moved backwards")
        previous = received
        counts[event["event"]] += 1
        if event["event"] in {"native_started", "native_finished"}:
            key = event["attempt_id"]
            dest = start_ids if event["event"] == "native_started" else reap_ids
            tree.check(key not in dest and (dest is start_ids or key in start_ids), "Native event ownership differs")
            dest.add(key)
            method_counts[event.get("method", "unidentified")]["starts" if dest is start_ids else "reaps"] += 1
        observation = {**only(event, ("milestone", "observation_id", "replacement_id", "provisional", "source_ids")),
                       "received_s": received, "event_line": index}
        if event.get("milestone"):
            milestones.append(observation)
        elif event["event"] == "retraction":
            retracts.append(observation)
    elapsed = delivery.get("submission_through_committed_receipt_s")
    resolved = receipt["status"] == "committed" and isinstance(response, dict) and response.get("status") == "completed"
    complete = complete_cg(milestones, retracts, expected=resolved and arm != "b06-recheck")
    committed = [row for _, row in events if row["event"]["event"] == "committed"]
    if resolved:
        tree.check(receipt.get("server_cleanup_ok") is True and len(committed) == 1 and start_ids == reap_ids,
                   "Completed receipt lacks exact native waits, client cleanup or commit observation")
        commit = committed[0]["event"]
        tree.check(all(commit.get(name) == response[name] for name in ("run_id", "status", "result")),
                   "Native commit event differs from the ordinary reply")
        tree.check(commit == receipt.get("commit_notice") and committed[0]["received_s"] == receipt.get("commit_notice_received_s"),
                   "Native commit event or clock differs from the authenticated client receipt")
    public = dict(schema="fw-k7-client-public-v1", arm=arm, revision=revision, configuration=configuration,
                  hashes=dict(receipt=receipt_sha, delivery=delivery_sha, request=request_sha, response=response_sha,
                              progress=event_sha),
                  status=receipt["status"], resolved_complete=resolved, overrun=delivery["receipt_deadline_missed"],
                  requested=only(args, ("compute", "time_limit_s", "mission_declaration", "run_id", "requests")),
                  cleanup=only(receipt, ("server_cleanup_ok", "server_returncode", "server_pidfd_exit_observed",
                                         "late_reply", "late_result_status", "cancellation_sent", "interruption_observed")),
                  work=dict(event_counts=dict(counts), native_starts=len(start_ids), native_reaps=len(reap_ids),
                            by_method=dict(method_counts), last_counters=events[-1][1]["event"].get("counters") if events else None),
                  clocks=dict(**only(receipt, ("startup_s", "ordinary_request_roundtrip_s", "commit_notice_received_s",
                                                "submission_through_ordinary_reply_s", "elapsed_before_receipt_commit_s")),
                              submission_through_committed_receipt_s=elapsed,
                              complete_cg_received_s=complete["received_s"] if complete else None,
                              complete_cg_excess_over_90_s=max(0, complete["received_s"] - 90) if complete else None,
                              receipt_excess_over_300_s=max(0, elapsed - 300) if resolved and elapsed is not None else None,
                              attached_readback_ui_and_export_s=None),
                  milestones=milestones, retractions=retracts)
    return receipt, response, sanitize(public)


def trial_identity(saved, result_sha):
    return {"schema": tree.EXPECTED, "result_sha256": result_sha,
            **only(saved, ("run_id", "design_folder", "revision", "plan_fingerprint", "input_hashes")),
            "configuration": saved["configuration"]["id"], "configuration_fingerprint": saved["configuration"]["fingerprint"],
            "model_sha256": saved["bindings"]["model_sha256"],
            "avl_sha256": saved["solver_deployment"]["avl"]["sha256"],
            "snapshot_hashes": saved["bindings"]["snapshot_hashes"]}


def child_paths(saved, result_sha):
    # The complete evaluator's validation requires every native object to originate in the current scheduler.
    # A recheck also retains authenticated objects inherited from its separately inventoried parent.
    paths = {"result.json": tree.pin(result_sha), "scheduler.json": tree.pin(saved["scheduler_evidence"]["sha256"])}
    tree.check(saved["scheduler_evidence"]["file"] == "scheduler.json", "Unexpected child scheduler route")
    for key, file in saved["blob_index"].items():
        tree.check(file == f"objects/{tree.pin(key)}", "Unexpected child object route")
        paths[file] = key
    for file, key in saved["bindings"]["snapshot_hashes"].items():
        tree.relative(file)
        paths[f"inputs/{file}"] = tree.pin(key)
    if saved.get("flow5"):
        tree.flow_paths(saved["flow5"], saved["mission_result"], tree.roster(saved["cases"]), paths)
    return paths


def investigation_tree(root, saved, expected, *, prior=None):
    began = monotonic_ns()
    mount = tree.mount_binding(root)
    paths = child_paths(saved, expected["result_sha256"])
    dirs = {"", "objects"} | {str(parent) for path in paths for parent in PurePosixPath(path).parents if str(parent) != "."}
    with tree.open_absolute_directory(root.parent.parent) as design:
        with tree.open_parts(design, ("runs",), directory=True) as runs:
            with tree.open_parts(runs, (root.name,), directory=True) as run:
                files, directories = tree.snapshot(run, paths, dirs)
                interval = {"bind_and_inventory": monotonic_ns() - began}
                started = monotonic_ns()
                flushed = None if prior else tree.flush_tree(run, runs, design, files, directories,
                                                            tree.signature(os.fstat(runs)), tree.signature(os.fstat(design)))
                interval["flush"] = monotonic_ns() - started if not prior else 0
                started = monotonic_ns()
                inventory = {}
                for file, digest in sorted(paths.items()):
                    actual, size, _ = tree.read_payload(run, file, files[file])
                    tree.check(actual == digest, "Investigated saved-file digest differs")
                    inventory[file] = dict(bytes=size, sha256=actual, stat=files[file])
                interval["reopen_and_hash"] = monotonic_ns() - started
                tree.check(tree.snapshot(run, paths, dirs) == (files, directories) and tree.mount_binding(root) == mount,
                           "Investigated result changed during inventory")
    if prior:
        tree.check(all(prior[key] == found for key, found in (("root", str(root)), ("identity", expected),
                   ("mount", mount), ("inventory", inventory), ("directories", directories))), "Investigated saved tree changed")
    return dict(schema=tree.RECEIPT, mode="recheck" if prior else "capture", root=str(root), identity=expected,
                mount=mount, inventory=inventory, directories=directories, flushed=flushed, phase_elapsed_ns=interval,
                elapsed_ns=monotonic_ns() - began)


def bind_saved(arm, design, receipt, response):
    revision, configuration = ARMS[arm]
    run_id = response["run_id"]
    tree.check(tree.RUN.fullmatch(run_id), "Unsafe or unknown routine run ID")
    root = design / "runs" / run_id
    tree.check(root.resolve(strict=True) == root and str(root / "result.json") == response["result"],
               "Ordinary reply does not locate the independently scoped saved run")
    saved, digest = read_doc(root / "result.json")
    tree.check(receipt["saved_result_sha256"] == digest and saved["revision"] == revision
               and saved["configuration"]["id"] == configuration and saved["run_id"] == run_id
               and saved["plan_fingerprint"] == tree.identity(saved["plan_fingerprint_input"])
               and saved["bindings"]["mission_sha256"] == tree.identity(saved["mission"])
               and saved["status"] == "completed", "Saved result differs from the authenticated ordinary receipt or plan")
    return root, saved, digest


def guard_projection(folder, client_folder):
    terminal, terminal_sha = read_doc(folder / "terminal.json")
    closure, closure_sha = read_doc(folder / "closure.json")
    ledger = (folder / "observations.jsonl").read_bytes()
    tree.check(terminal["hold"] is None and terminal["original_wait"] == 0 and terminal["returncode"] == 0
               and closure["status"] == "clear" and closure["unit_wait"] == 0 and closure["operation_succeeded"]
               and closure["terminal_sha256"] == terminal_sha and tree.digest(ledger) == terminal["observations_sha256"],
               "Original guarded operation or separate closure remains unverified")
    samples = [tree.document(line) for line in ledger.splitlines()]
    sampled = [row for row in samples if "memory_peak_bytes" in row]
    released, = [row for row in samples if row["event"] == "go"]
    argv = released["argv"]
    outputs = [value for index, value in enumerate(argv[1:]) if argv[index] == "--output"]
    tree.check(outputs == [str(client_folder.resolve())] and released["pid"] == terminal["original_pid"],
               "Guard scope does not own the authenticated installed client output")
    tree.check(sampled and samples[-1]["event"] == "exit", "No sealed terminal resource observation")
    return dict(terminal_sha256=terminal_sha, closure_sha256=closure_sha, sampled_count=len(sampled),
                cpu_quota_chain=sampled[-1]["cpu_quota_chain"], cpu_quota=terminal["cpu_quota"],
                maximum_memory_peak_bytes=max(row["memory_peak_bytes"] for row in sampled),
                maximum_swap_bytes=max(row["swap_bytes"] for row in sampled),
                maximum_memory_full_avg10=max(row["memory_full_avg10"] for row in sampled),
                minimum_guest_available_bytes=min(row["host_available_bytes"] for row in sampled),
                outstanding_tail_sightings=sum(len(row.get("tail_absent_before_identification", [])) for row in sampled))


def ui_projection(path, saved, digest, client_hashes):
    receipt, receipt_sha = read_doc(path)
    tree.check(receipt["schema"] == "fw-b06-trial-ui-readback-v1" and receipt["run_id"] == saved["run_id"]
               and receipt["revision"] == saved["revision"] and receipt["result_sha256"] == digest
               and receipt["receipt_sha256"] == client_hashes["receipt"]
               and receipt["delivery_sha256"] == client_hashes["delivery"],
               "UI receipt is bound to a different saved evaluation")
    return sanitize(dict(receipt_sha256=receipt_sha, scope_closure="requires separate UI guard evidence",
                **only(receipt, ("plane_ui_revision", "plane_ui_members_sha256",
                "adapter_s", "import_and_bridge_s", "timings", "limiting_cases", "warning_count", "screenshots_sha256"))))


def control(args):
    receipt, response, wire = client(args.arm, args.receipt_dir,
                                     receipt_sha256=args.receipt_sha256, delivery_sha256=args.delivery_sha256)
    if args.action == "capture":
        args.out.mkdir(mode=0o700)
        output(args.out / "client-public.json", wire)
    tree.check(wire["resolved_complete"], "Client disposition retained without a complete eligible saved tree")
    root, saved, digest = bind_saved(args.arm, args.design, receipt, response)
    expected = trial_identity(saved, digest)
    prior = None if args.action == "capture" else read_doc(args.out / "capture-private.json")[0]
    if args.arm == "b06-recheck":
        tree.check(args.parent_capture is not None, "Supply the original parent's private capture for a recheck")
        parent, _ = read_doc(args.parent_capture)
        tree.check(saved["parent_run_id"] == parent["identity"]["run_id"] != saved["run_id"]
                   and saved["input_hashes"]["parent_result_sha256"] == parent["identity"]["result_sha256"],
                   "Investigation does not bind the authenticated saved parent")
    else:
        tree.check(saved["parent_run_id"] is None, "Independent trial arm unexpectedly has a parent")
    if args.action == "read":
        tree.check(prior["identity"] == expected and prior["root"] == str(root), "Installed read changed its captured owner")
        report = read_saved(args.design, saved, digest)
        output(args.out / "reader-public.json", sanitize(report))
        return
    if args.arm == "b06-recheck":
        scanned = investigation_tree(root, saved, expected, prior=prior)
    else:
        scanned = tree.inspect_tree(root, expected, prior=prior)
    if args.action == "capture":
        bounds, work = (saved["work"][key] for key in ("bounds", "actual"))
        tree.check(work["native_processes_started"] == wire["work"]["native_starts"]
                   and work["native_processes_reaped"] == wire["work"]["native_reaps"]
                   and work["logical_cases_accounted"] == bounds["logical_cases"],
                   "Saved work totals differ from client native and logical accounting")
        if args.arm != "b06-recheck":
            recorded = {key for row in wire["milestones"] if row["milestone"] == "complete_cg" for key in row["source_ids"]}
            expected_cg = {case["case_id"] for case in saved["cases"] if case["category"] in {"grid", "cruise"}}
            tree.check(recorded == expected_cg, "Complete CG sources do not match the saved grid and cruise roster")
        guard = guard_projection(args.guard_dir, args.receipt_dir) if args.guard_dir is not None else None
        output(args.out / "capture-private.json", scanned)
        output(args.out / "run-public.json", sanitize(dict(
            schema="fw-k7-saved-public-v1", arm=args.arm, identity=expected,
            bindings=only(saved["bindings"], ("methods", "mission_sha256", "mission_declaration_sha256", "solver")),
            parent_run_id=saved["parent_run_id"], scope=saved.get("investigation"), work=dict(bounds=bounds, actual=work,
                resources=only(saved["plan_fingerprint_input"]["resource_policy"], ("workers", "cpu_slots", "memory_mib",
                    "worker_memory_mib", "coordinator_memory_mib", "math_threads_per_worker")),
                counts=saved.get("counts")), guard=guard, coverage=saved["coverage"], gaps=saved["gaps"],
            omitted_requirements=saved.get("requirement_gaps"), timings=saved["timing"],
            inventory=tree.public_projection(scanned), evidence=source("result.json"))))
    else:
        ui = ui_projection(args.ui_receipt, saved, digest, wire["hashes"]) if args.ui_receipt is not None else None
        output(args.out / "recheck-private.json", scanned)
        output(args.out / "recheck-public.json", tree.public_projection(scanned) | {"run_id": saved["run_id"],
               "result_sha256": digest, "unchanged_from_capture": True, "ui_readback": ui})


def state_values(state):
    values = only(state, STATE)
    propulsion = state.get("installed_propulsion") or {}
    values["propulsion"] = only(propulsion, ("mode", "electrical_equilibrium_supported", "electrical_power_w",
                                              "required_thrust_n", "applied_thrust_n", "thrust_n", "delivered_thrust_n"))
    return values


def raw_reference(saved, case_id, raw):
    case_ref = source("result.json", f"/mission_result/records/{pointer(case_id)}")
    owner = raw.get("shared_from") or case_id
    capture = saved["evidence_index"].get(owner) or {}
    attempts = []
    for number, record in capture.get("attempts", {}).items():
        relevant = only(record.get("native", {}), ("totals.txt", "stability.txt", "strips.txt", "body.txt", "commands.txt"))
        attempts.append(dict(ordinal=number, artifacts={kind: source(f"objects/{tree.pin(digest)}")
                                                      for kind, digest in relevant.items()}))
    return dict(record=case_ref, owner_case_id=owner, dense=(source(f"objects/{tree.pin(capture['case'])}")
                if capture.get("case") else None), attempts=attempts)


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def ranks(points):
    checks, roll = defaultdict(list), defaultdict(list)
    unranked = []
    for identifier, row in points.items():
        reader = row["reader"]
        verified = reader.get("observation_verified") is True and reader.get("dense_binding") != "incomplete"
        for key, check in row["checks"].items():
            margin = check.get("worst_margin", check.get("margin"))
            if finite(margin) and not check.get("conditional") and verified and row.get("checks_source") == "installed reader":
                checks[(key, str(check.get("units")))].append(dict(case_id=identifier, margin=margin,
                                                                    assessment=check.get("assessment")))
        state = row["state"]
        if row["planned"]["category"] == "roll":
            limits = state.get("available_roll_range_deg")
            if isinstance(limits, list) and len(limits) == 2 and all(map(finite, limits)) and limits[0] > limits[1]:
                basis = "empty signed interval"
            elif finite(state.get("required_roll_deg")) and state.get("assessment") == "pass":
                basis = "clearance to signed stop"
            elif isinstance(state.get("endpoint_residuals"), list) and len(state["endpoint_residuals"]) == 2 and all(
                    map(finite, state["endpoint_residuals"])):
                basis = "non-bracketing equivalent command shortfall"
            else:
                basis = None
            if not (verified and reader.get("execution") == "dispatched" and state.get("parent_supported") is True
                    and state.get("assessment") in {"pass", "fail", "marginal"} and finite(state.get("travel_margin_deg"))
                    and basis is not None):
                unranked.append(dict(case_id=identifier, reader_support=reader.get("support"),
                                     parent_supported=state.get("parent_supported"), measure_basis=basis,
                                     assessment=state.get("assessment")))
                continue
            roll[(str(row["planned"]["condition"].get("speed_m_s")), str(state.get("sign")), basis)].append(
                dict(case_id=identifier, margin_deg=state["travel_margin_deg"], assessment=state.get("assessment"),
                     execution=row["reader"].get("execution")))

    def lowest(rows, metric):
        ordered = sorted(rows, key=lambda row: (row[metric], row["case_id"]))
        return [row for index, row in enumerate(ordered) if index < 3 or row[metric] == ordered[0][metric]]

    return dict(requirements=[dict(requirement=key, units=units, lowest=lowest(rows, "margin"))
                              for (key, units), rows in sorted(checks.items())],
                signed_roll=[dict(speed_m_s=speed, sign=sign, basis=basis, lowest=lowest(rows, "margin_deg"))
                             for (speed, sign, basis), rows in sorted(roll.items())], unranked_signed_roll=unranked)


def read_saved(design, saved, digest):
    from planeopt import fw_results as reader

    began = monotonic_ns()
    run_id = saved["run_id"]
    catalog, route, loaded = reader._load(design, run_id)
    identity = catalog["run"]
    tree.check(loaded == saved and identity["run_id"] == run_id and identity["revision"] == saved["revision"]
               and identity["owner_verified"] and identity["run_id_verified"], "Installed saved reader did not reopen the captured result")
    geometry = reader.inspect_saved(design, run_id, "get_design_geometry")
    installation = geometry["geometry"]["installation"]
    tree.check(installation == saved["mission"]["installation"] and installation["W9"] == "open",
               "Saved installation readback changed or lost open W9")
    points = {}
    for index, case in enumerate(saved["cases"]):
        identifier = case["case_id"]
        view = reader._operating_point(catalog, route, loaded, identifier)
        observed = view["case"]
        raw = saved["mission_result"]["records"].get(identifier) or {}
        point = observed.get("point") or {}
        state = state_values(point.get("state") or {})
        raw_state = state_values(raw.get("state") or {})
        if observed.get("observation_verified") and observed.get("dense_binding") != "incomplete":
            shared = set(state) & set(raw_state) - {"propulsion"}
            tree.check(all(state[key] == raw_state[key] for key in shared), "Installed point differs from saved raw state")
        reported_checks = point.get("checks") or {}
        checks = {key: value for key, value in (reported_checks or raw.get("checks") or {}).items()
                  if key in REQUIREMENTS}
        points[identifier] = dict(planned=only(case, CASES), reader=only(observed, ("support", "execution", "status",
                "observation_verified", "dense_binding", "dense_binding_reason", "reason")),
            state=state, raw_state=raw_state, checks=checks, checks_source="installed reader" if reported_checks else "saved raw record",
            evidence_ids=view["evidence_ids"], gaps=view["gaps"],
            case_source=source("result.json", f"/cases/{index}"), raw=raw_reference(saved, identifier, raw) if raw else None)
    stability = reader.saved_mission_overview(design, run_id)
    low_speed = reader._low_speed_detail(catalog, route, loaded, None)
    vsm = saved.get("vsm") or {}
    summary = catalog["summary"]
    return dict(schema="fw-k7-reader-public-v1", run=identity, saved_result_sha256=digest,
                installed_read_s=(monotonic_ns() - began) / 1e9, reader_verified=True,
                installation=installation, installation_source=source("result.json", "/mission/installation"),
                reference=saved["mission"].get("reference"),
                requirements=tree.mapping(saved["mission_result"]["report"]["requirements"]),
                requirements_source=source("result.json", "/mission_result/report/requirements"),
                cruise_stability=stability.get("cruise_stability"), flow5=stability.get("flow5"),
                stability_source=source("result.json", "/mission_result/report/cruise_stability"),
                low_speed=low_speed, low_speed_source=source(f"objects/{tree.pin(vsm['blob'])}") if vsm.get("blob") else None,
                cg=(summary.get("mission") or {}).get("grid"), warnings=catalog["warnings"],
                margins=saved["margins"], independent_lowest=ranks(points), points=points)


def verify_strips(design, report, case_id, row, span, start):
    from planeopt import fw_results as reader
    from planeopt.fw_results_adapters import native_comparison

    run_id = report["run"]["run_id"]
    catalog, route, record = design
    view = reader._operating_point(catalog, route, record, case_id)
    evidence = reader._get(catalog["series"], "evidence_id", row["evidence_id"])
    tree.check(row["evidence_id"] in view["evidence_ids"] and evidence["case_id"] == case_id,
               "Compared native wing strips do not belong to the matched saved case")
    _, strips, _ = native_comparison(view["case"], evidence, reader._all_rows(evidence, route, record), record)

    def integrate(left, right):
        total = 0.0
        for strip in strips:
            lo, hi = strip["y_left_m"], strip["y_right_m"]
            if strip["surface"] == "wing" and hi > lo:
                overlap = max(0.0, min(hi, right) - max(lo, left))
                total += strip["lift_n"] * overlap / (hi - lo)
        return total

    main = integrate(-span, span)
    outer = integrate(-span, -start) + integrate(start, span)
    tree.check(isclose(main, row["main_wing_lift_n"], abs_tol=1e-10)
               and isclose(outer, row["outer_lift_n"], abs_tol=1e-10)
               and isclose(100 * outer / main, row["outer_share_pct"], abs_tol=1e-10),
               f"Installed comparison strip integration differs for {run_id} {case_id}")


def comparison(args):
    actual, digest = read_doc(args.comparison)
    unmatched_rows = tree.mapping(actual.get("unmatched"))
    tree.check(set(unmatched_rows) == {"baseline", "edited"}, "Comparison requires exact baseline and edited unmatched groups")
    from planeopt import fw_results as reader
    from planeopt.fw_routine_compare import _condition_key, _physical

    reports = {key: read_doc(path)[0] for key, path in (("baseline", args.baseline_reader), ("edited", args.edited_reader))}
    runs, covered, verified = {}, defaultdict(set), Counter()
    for key, revision in (("baseline", "b06"), ("edited", "b06m7")):
        report, side = reports[key], actual[key]
        run_id = report["run"]["run_id"]
        tree.check(report["saved_result_sha256"] == side["result_sha256"] and side["run"]["run_id"] == run_id
                   and side["run"]["revision"] == report["run"]["revision"] == revision
                   and side["run"]["configuration"]["id"] == report["run"]["configuration"]["id"] == "stock-direct-v2",
                   "Comparison input differs from the independently read B06 result")
        runs[key] = reader._load(args.design, run_id)
        tree.check(tree.digest((runs[key][1] / "result.json").read_bytes()) == report["saved_result_sha256"],
                   "Comparison input changed after reader verification")
    metrics = {"pitch_trim_deg": "elevator_deg", "electrical_power_w": "electrical_power_w",
               "signed_roll_travel_margin_deg": "travel_margin_deg"}
    pairs = []
    for row in actual["matched"]:
        ids = {key: row[key]["case_id"] for key in reports}
        baseline_case, edited_case = (reports[key]["points"][ids[key]]["planned"] for key in reports)
        baseline_key, edited_key = _condition_key(baseline_case), _condition_key(edited_case)
        tree.check(baseline_key[0] is not None and baseline_key == edited_key
                   and row["matched_condition"] == _physical(baseline_case), "Comparison grouped different physical conditions")
        distrib = row.get("load_distribution") or {}
        for key, report in reports.items():
            key_id = ids[key]
            saved = report["points"][key_id]
            tree.check(key_id not in covered[key] and row[key]["condition"] == saved["planned"]["condition"],
                       "Duplicate or changed comparison condition")
            covered[key].add(key_id)
            for metric, field in metrics.items():
                sample = (row["metrics"].get(metric) or {}).get(key)
                if sample and sample["supported"]:
                    tree.check(saved["reader"].get("observation_verified") is True
                               and sample["value"] == saved["state"].get(field), "Compared value differs from the installed saved point")
                    verified[metric] += 1
            if (distrib.get("outer_share") or {}).get(key, {}).get("supported"):
                verify_strips(runs[key], report, key_id, distrib[key], distrib["common_semispan_m"], distrib["outer_start_y_m"])
                verified["outer_share"] += 1
        for measure in [*row["metrics"].values(), *([distrib["outer_share"]] if "outer_share" in distrib else [])]:
            if measure["status"] == "matched":
                tree.check(measure["delta"] == measure["edited"]["value"] - measure["baseline"]["value"],
                           "Comparison delta differs from verified sides")
            else:
                tree.check(measure.get("delta") is None, "Comparison emitted a delta without compatible support")
        pairs.append(dict(cases=ids, phase=row["phase"], mode=row["mode"], metrics=row["metrics"],
                          load_distribution=distrib, installed_input_changes=row["installed_input_changes"]))
    unmatched = {}
    for key, rows in unmatched_rows.items():
        unmatched[key] = []
        for row in rows:
            identifier = row["case"]["case_id"]
            tree.check(identifier not in covered[key], "Case appears in matched and unmatched comparison rows")
            covered[key].add(identifier)
            unmatched[key].append(dict(case_id=identifier, **only(row, ("reason", "other_role_candidates"))))
        tree.check(covered[key] == reports[key]["points"].keys(), "Comparison omitted or invented a saved case")
    tree.check(len(pairs) == actual["matched_count"], "Comparison matched count differs from the verified rows")
    output(args.output, sanitize(dict(schema="fw-k7-verified-comparison-public-v1", comparison_sha256=digest,
           inputs={key: dict(run_id=report["run"]["run_id"], result_sha256=report["saved_result_sha256"])
                   for key, report in reports.items()}, verified_supported_values=dict(verified),
           matched=pairs, unmatched=unmatched, warnings=actual["warnings"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("capture", "read", "recheck"):
        command = actions.add_parser(name)
        command.add_argument("--arm", choices=tuple(ARMS), required=True)
        for field in ("design", "receipt-dir", "out"):
            command.add_argument(f"--{field}", type=Path, required=True)
        command.add_argument("--receipt-sha256", required=True)
        command.add_argument("--delivery-sha256", required=True)
        command.add_argument("--parent-capture", type=Path)
        command.add_argument("--guard-dir", type=Path)
        command.add_argument("--ui-receipt", type=Path)
    compare = actions.add_parser("compare")
    for field in ("design", "comparison", "baseline-reader", "edited-reader", "output"):
        compare.add_argument(f"--{field}", type=Path, required=True)
    args = parser.parse_args()
    try:
        args.design = args.design.resolve(strict=True)
        (comparison if args.action == "compare" else control)(args)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
        parser.exit(1, f"B06 postcheck held. {error}\n")


if __name__ == "__main__":
    main()
