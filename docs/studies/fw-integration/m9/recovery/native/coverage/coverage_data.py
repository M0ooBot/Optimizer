"""Bind the registered public AVL additions to the exact original ledger and saved artifacts."""

import gzip
import json
from math import copysign, isfinite
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent
M9 = NATIVE.parents[1]
sys.path[:0] = [str(NATIVE), str(M9 / "timing")]
import capture as original  # noqa: E402
from wire_export import Projector, lines, original_native_identity, parse  # noqa: E402


PROPOSAL = "956e165223d8e4cb7911b878b35639450405fb7d"
CONCURRENCE = "1a96d8d035c5fb229fa376ca5056bde0fa1b152c"
DISPOSITION = "8bc9a81e308db8477116636f97791cff645b18fe"
SCREEN = "065f583e586fb2dbb55f707f5c4585857f9bc6c46fb5649a1f0f728c18bc7705"
OWNER = "C NATIVE COVERAGE 01"
SCHEMA = "fw-m9-historical-native-coverage-v1"
WINGS = ("b19", "b06")
PUBLIC_PINS = {
    "b19": ("7fe4b137d0f732bac4595511852067334b4a8722a38f6d3c850e71cc15960876",
            "159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce"),
    "b06": ("ff81490d6eabcc1ceb35d8794f6f4efbe1f512f2d7f0182313a83e31072b5f47",
            "dea6e2890ef700e6163491c408e384260eaa50d0963111cf93181224f4dedfbd"),
}
ADDITIONS = {
    "b19": {
        "warm-expected.cruise.pack_forward.off": (1,),
        "warm-expected.grid.grid-4.off": (8,),
        "warm-low.fast.level": (37, 38, 39, 40),
        "warm-expected.launch.initial.level": (3, 4),
        "design-expected.launch.established.steady": (46, 47, 48, 49),
        "warm-expected.launch.initial.off.roll.minus.low": (16, 17),
        "warm-expected.launch.initial.off.roll.plus.low": (15, 16),
    },
    "b06": {
        "warm-expected.cruise.pack_forward.off": (1,),
        "warm-expected.grid.grid-8.off": (9,),
        "warm-high.fast.level": (33, 34, 35, 36),
        "warm-high.launch.initial.off": (31,),
        "warm-high.launch.initial.level": (32,),
        "design-high.launch.initial.off": (42,),
        "design-high.launch.initial.level": (43, 44, 45),
        "warm-expected.launch.initial.off.roll.minus.low": (18,),
        "warm-expected.launch.initial.off.roll.plus.low": (17,),
        "warm-expected.launch.initial.level.roll.minus.high": (19,),
        "warm-expected.launch.initial.level.roll.plus.high": (20,),
        "warm-expected.launch.initial.full.roll.minus.high": (20,),
        "warm-expected.launch.initial.full.roll.plus.high": (21,),
        "warm-expected.launch.initial.steady.roll.minus.high": (22,),
        "warm-expected.launch.initial.steady.roll.plus.high": (22,),
    },
}
STOPS = ("warm-expected.launch.initial.off.roll.minus.high", "warm-expected.launch.initial.off.roll.plus.high")
POWERED_FAILURES = tuple(f"warm-expected.launch.initial.{mode}.roll.{sign}.high"
                         for mode in ("level", "full", "steady") for sign in ("minus", "plus"))
COUNTS = {"b19": (11, 16, 248), "b06": (9, 20, 207)}
PHASES = ("cruise", "fast", "grid", "launch", "roll")
PHASE_COUNTS = {"b19": ((4, 1, 55), (0, 4, 25), (0, 1, 7), (3, 6, 73), (4, 4, 88)),
                "b06": ((4, 1, 54), (0, 4, 26), (0, 1, 16), (3, 6, 75), (2, 8, 36))}
NATIVE_EVENTS = {"native_started", "native_finished"}
PARTITIONS = ("accepted", "addition", "omitted")


def require(condition, message):
    original.require(condition, message)


def case_key(row):
    return row["case"], str(row["ordinal"])


def source_phase(case):
    if ".roll." in case:
        return "roll"
    phase, = (name for name in PHASES[:-1] if f".{name}." in case)
    return phase


def run_id(wing):
    return f"{wing}-warm-1-d"


def verified_disposition(disposition, git):
    require(disposition == DISPOSITION,
            "Supply A's separate recorded disposition commit")
    subprocess.run([git, "merge-base", "--is-ancestor", PROPOSAL, disposition], check=True, timeout=15)
    subprocess.run([git, "cat-file", "-e", f"{CONCURRENCE}^{{commit}}"], check=True, timeout=15)


def read_screen():
    screen = json.loads(original.bound_bytes(NATIVE / "screen", "screen.json", SCREEN))
    require(screen["status"] == "exact_native_match" and len(screen["pairs"]) == 20,
            "Earlier accepted native screen differs")
    return screen


def public_attempt(packed, wing):
    lines = iter(gzip.decompress(packed).splitlines())
    header = json.loads(next(lines))
    require(header["record"] == "campaign" and (header["workload"], header["purpose"]) == (wing, "nominal")
            and header["original_audit_sha256"] == PUBLIC_PINS[wing][1], "Projected ledger binds the wrong campaign")
    while first := next(lines, None):
        attempt = json.loads(first)
        require(attempt["record"] == "attempt", "Invalid public attempt boundary")
        progress = [json.loads(next(lines)) for _ in range(attempt["progress_records"])]
        if attempt["id"] == run_id(wing):
            require(attempt["round"] == "warm-1" and attempt["arm"] == "d", "Wrong captured direct arm")
            return attempt, progress
    raise ValueError("The fixed direct attempt is missing from the public ledger")


def pair_wire(raw_wire, public, saved):
    messages = lines(raw_wire)
    events = [parse(row["raw_message"]) for row in messages]
    observations = {event["observation_id"] for event in events if event["event"] == "observation"}
    projector = Projector({case["case_id"] for case in saved["cases"]}, observations)
    for sequence, (private, message, receipt) in enumerate(zip(events, messages, public, strict=True), 1):
        if private["event"] in NATIVE_EVENTS:
            original_native_identity(private)
        require(set(message) == {"at_ns", "raw_message"} and receipt["record"] == "progress"
                and message["at_ns"] == receipt["at_ns"]
                and private["sequence"] == sequence and projector.event(private) == receipt["event"],
                "Private wire does not reproduce the exact public progress projection")
        yield private, receipt["event"]


def original_attempts(saved, scheduler, wire, expected):
    reviewed = original.match_ledger(saved, scheduler, expected)
    scheduler_events = [(position, item) for position, item in enumerate(scheduler["events"]["native_and_observations"], 1)
                        if item.get("method") == "avl"]
    by_identity = {(event["event"], event["attempt_id"]): (i, event) for i, event in scheduler_events}
    require(len(by_identity) == len(scheduler_events) == expected * 2, "Original AVL scheduler identity is not unique")
    matched = {}
    cases = {}
    for private, public in wire:
        kind = private["event"]
        if kind == "case_accounted":
            case = private["case_id"]
            require(case not in cases, "Case was accounted more than once")
            cases[case] = {key: public[key] for key in ("execution", "support", "status", "reason_code", "reason") if key in public}
        if private.get("method") != "avl" or kind not in NATIVE_EVENTS:
            continue
        identity = (kind, private["attempt_id"])
        position, stored = by_identity[identity]
        fields = ("case_id", "worker_pid", "pid", "start_ticks", "operating_point", "command_sha256", "lattice_sha256")
        require(identity not in matched and all(stored[field] == private[field] for field in fields),
                "Wire and raw scheduler differ in native identity, worker or deck binding")
        if kind == "native_finished":
            require(all(stored.get(field) == private.get(field) for field in ("returncode", "status", "point_returned")),
                    "Recorded exit, return status or point count changed between original ledgers")
        matched[identity] = (position, public)
    require(matched.keys() == by_identity.keys(), "Private progress and raw scheduler cover different AVL invocations")
    starts = [(position, item) for position, item in scheduler_events if item["event"] == "native_started"]
    for row, (position, start) in zip(reviewed, starts, strict=True):
        identity = start["attempt_id"]
        _, public_start = matched["native_started", identity]
        reap_position, public_reap = matched["native_finished", identity]
        case, ordinal = case_key(row)
        require((case, ordinal) == (start["case_id"], str(start["operating_point"])) and case in cases
                and public_start["worker_pid"] == public_reap["worker_pid"] and public_start["sequence"] < public_reap["sequence"],
                "Matched AVL attempt does not retain its case, worker or reap order")
        evidence = saved["evidence_index"][case]["attempts"][ordinal]
        yield row | dict(scheduler_start_row=position, scheduler_reap_row=reap_position,
                         sequence=public_start["sequence"], reap_sequence=public_reap["sequence"],
                         attempt=public_start["attempt_id"], worker=public_start["worker_pid"],
                         raw_only="state" not in evidence, original_case=cases[case])


def stop_rows(wing, wire, attempts, saved):
    if wing != "b06":
        return []
    accounted = {event["case_id"]: event for _, event in wire if event["event"] == "case_accounted"}
    declared = {row["case_id"]: row for row in saved["cases"]}
    results = []
    for case in STOPS:
        require(not any(row["case"] == case for row in attempts), "An inverted-travel stop unexpectedly has a native attempt")
        row = accounted[case]
        record = saved["mission_result"]["records"][case]
        state = record["state"]
        lower, upper = state["available_roll_range_deg"]
        reason = "No signed differential travel interval at this pitch"
        require(state["gap"] == reason and reason in (row.get("reason"), declared[case].get("reason"))
                and state["assessment"] == "fail" and lower > upper and record["counts"].get("process_starts", 0) == 0
                and not saved["evidence_index"][case]["attempts"],
                "The zero-start case lacks its original inverted range, assessment or reason")
        results.append(dict(case=case, sequence=row["sequence"], native_starts=0, reason=reason,
                            available_roll_range_deg=[lower, upper], assessment=state["assessment"],
                            original_status=state["status"], support=row.get("support")))
    return results


def powered_failures(wing, additions, saved):
    if wing != "b06":
        return []
    output = []
    for case in POWERED_FAILURES:
        attempt, = (row for row in additions if row["case"] == case)
        record = saved["mission_result"]["records"][case]
        state = record["state"]
        reason = "Signed roll travel does not bracket a balanced command"
        require(state["gap"] == reason and state["assessment"] == "fail" and state["available_roll_range_deg"] == [0, 0]
                and record["counts"]["process_starts"] == 1 and attempt["returned"] and attempt["exit"] == 0,
                "The original powered signed diagnostic differs from its registered single raw start and failed assessment")
        output.append(dict(case=case, ordinal=attempt["ordinal"], native_starts=1, original_status=state["status"],
                           assessment=state["assessment"], reason=reason, raw_only=attempt["raw_only"],
                           available_roll_range_deg=state["available_roll_range_deg"]))
    return output


def partition(attempts, wing, accepted):
    accepted_ids = {case_key(row) for row in accepted if row["wing"] == wing}
    added_ids = {(case, str(ordinal)) for case, ordinals in ADDITIONS[wing].items() for ordinal in ordinals}
    available = {case_key(row) for row in attempts}
    require(len(available) == len(attempts) and accepted_ids.isdisjoint(added_ids)
            and accepted_ids | added_ids <= available, "Registered selection overlaps or lacks an exact original ordinal")
    require({key for key in available if key[0] in ADDITIONS[wing]} == added_ids,
            "A named added case has an unregistered native start")
    output = {name: [] for name in PARTITIONS}
    for row in attempts:
        identity = case_key(row)
        group = "addition" if identity in added_ids else "accepted" if identity in accepted_ids else "omitted"
        output[group].append(row)
    require(tuple(len(output[key]) for key in PARTITIONS) == COUNTS[wing], "Coverage partition denominator differs")
    actual = tuple(tuple(sum(source_phase(row["case"]) == phase for row in output[group]) for group in PARTITIONS) for phase in PHASES)
    require(actual == PHASE_COUNTS[wing], "Coverage partition phase counts differ")
    return output


def historical_pitch(wing, audit, groups):
    pair, = (row for row in audit["pairs"] if row["round"] == "warm-1")
    reduced_id = f"{wing}-warm-1-r"
    require(set(pair["attempts"]) == {run_id(wing), reduced_id}, "Historical pitch pair is bound to another stock capture")
    reduced, = (row["saved"]["saved_result_sha256"] for row in audit["attempts"] if row["id"] == reduced_id)
    source_hashes = {"d": original.BINDINGS[wing][0], "r": reduced}
    source = pair["saved_comparison"]["signed_pitch_load_changes"]
    cases = {row["d_case_id"]: row for row in source if row["field"] == "pitch_residual_nm"}
    body = {row["d_case_id"]: row for row in source if row["field"] == "body_y_moment_nm"}
    count, covered = (16, 3) if wing == "b19" else (17, 2)
    require(len(cases) == len(body) == count and len(source) == 2 * count and cases.keys() == body.keys(),
            "Historical pitch and Body-Y records no longer reconcile to physical roles")
    roles = {group: {row["case"] for row in groups[group]} for group in PARTITIONS}
    output = []
    for case, row in sorted(cases.items()):
        entries = (row, body[case])
        require(row["r_case_id"] == body[case]["r_case_id"] and
                all(entry["units"] == "N m" and entry["native_axes_match"] and entry["native_reference_match"]
                    and not entry["includes_zero"] for entry in entries)
                and all(isfinite(row[name]) and row[name] != 0 for name in ("d", "r"))
                and all(isfinite(body[case][name]) and body[case][name] != 0
                        and copysign(1, row[name]) == copysign(1, body[case][name]) for name in ("d", "r"))
                and copysign(1, row["d"]) != copysign(1, row["r"])
                and all(entry[f"{side}_source"]["saved_result_sha256"] == digest
                        and entry[f"{side}_source"]["case_id"] == entry[f"{side}_case_id"]
                        for entry in entries for side, digest in source_hashes.items()),
                "Historical pitch crossing does not bind to the original physical comparison")
        memberships = [group for group, names in roles.items() if case in names]
        chosen = next((group for group in ("accepted", "addition") if group in memberships), "uncovered")
        output.append(dict(case=case, reduced_case=row["r_case_id"], d_nm=row["d"], r_nm=row["r"],
                           d_support=row["d_source"]["support"], r_support=row["r_source"]["support"],
                           saved_result_sha256=source_hashes,
                           groups=memberships, historically_sampled=chosen,
                           stock_focused_and_installed_direct_v2_required=True))
    require(sum(row["historically_sampled"] != "uncovered" for row in output) == covered,
            "Coverage of historical physical pitch crossings differs from independent review")
    return output


def load_wing(wing, root, private_wire, screen):
    result_sha, scheduler_sha, count = original.BINDINGS[wing]
    saved = json.loads(original.bound_bytes(root, "result.json", result_sha))
    scheduler = json.loads(original.bound_bytes(root, "scheduler.json", scheduler_sha))
    require(saved["revision"] == wing and saved["run_id"] == root.name and saved["status"] == "completed"
            and saved["configuration"]["id"] == "stock-direct-v1" and saved["bindings"]["solver"]["executable_sha256"] == original.STOCK
            and saved["scheduler_evidence"] == {"file": "scheduler.json", "sha256": scheduler_sha},
            "Saved result is not the registered standalone stock direct run")
    timing = M9 / "timing" / wing
    wire_sha, audit_sha = PUBLIC_PINS[wing]
    audit = json.loads(original.bound_bytes(timing, "report.json", audit_sha))
    published, = (row for row in audit["attempts"] if row["id"] == run_id(wing))
    require(published["saved"]["saved_result_sha256"] == result_sha and published["saved"]["scheduler_sha256"] == scheduler_sha,
            "Public audit and exact historical saved source differ")
    header, public = public_attempt(original.bound_bytes(timing, "wire.jsonl.gz", wire_sha), wing)
    require(header["original_wire_sha256"] == published["artifact_sha256"]["wire"],
            "Public attempt header and original wire seal disagree")
    raw = original.bound_bytes(private_wire.parent, private_wire.name, header["original_wire_sha256"])
    events = list(pair_wire(raw, public, saved))
    attempts = list(original_attempts(saved, scheduler, events, count))
    require([row["sequence"] for row in attempts] == sorted(row["sequence"] for row in attempts),
            "Raw scheduler and public progress differ in original native start order")
    grouped = partition(attempts, wing, screen["pairs"])
    pitch = historical_pitch(wing, audit, grouped)
    stops = stop_rows(wing, events, attempts, saved)
    rosters = {}
    for group, rows in grouped.items():
        rosters[group] = []
        for row in rows:
            record = dict(wing=wing, tag=f"{wing}-{row['case']}-{row['ordinal']}", **row)
            bindings = row["files"] if group == "addition" else {name: row["files"][name] for name in original.REQUIRED_INPUTS}
            require(all(original.HASH.fullmatch(sha) and saved["blob_index"][sha] == f"objects/{sha}" for sha in bindings.values()),
                    "Original native file bindings do not belong to the sealed content index")
            if group != "addition":
                files = record.pop("files")
                record["deck_sha256"] = files["airplane.avl"]
                record["command_sha256"] = files["commands.txt"]
            rosters[group].append(record)
    return dict(source=dict(attempt_id=run_id(wing), result_sha256=result_sha, scheduler_sha256=scheduler_sha,
                            public_wire_sha256=wire_sha, audit_sha256=audit_sha, native_count=count),
                partition=rosters, historical_pitch=pitch, analytical_stops=stops,
                powered_failures=powered_failures(wing, grouped["addition"], saved))


def stage_attempt(root, target, row):
    files = row["files"]
    names = original.input_files(files)
    require(row["returned"] and row["exit"] == 0 and row["status"] == "returned" and not row["retry"]
            and set(files) == names | original.REQUIRED_OUTPUTS,
            "Original native attempt lacks complete outputs, return or successful exit")
    payload = {name: original.bound_bytes(root, f"objects/{sha}", sha) for name, sha in files.items()}
    require(all(payload[name].strip() for name in original.REQUIRED_OUTPUTS), "Historical native output is empty")
    original.check_inputs(payload["airplane.avl"], payload["commands.txt"], names)
    folder = target / row["tag"]
    folder.mkdir()
    for name, data in payload.items():
        original.write_new(folder / name, data)
    return sum(len(data) for data in payload.values())


def prepare(roots, wires, target, disposition, check):
    screen = read_screen()
    target.mkdir(mode=0o700)
    check()
    records = {}
    for wing in WINGS:
        records[wing] = load_wing(wing, roots[wing], wires[wing], screen)
        check()
    manifest = dict(schema=SCHEMA, proposal=PROPOSAL, concurrence=CONCURRENCE, disposition=disposition,
                    accepted_screen_projection_sha256=SCREEN, wings=records)
    data = original.encode(manifest)
    original.write_new(target / "manifest.json", data)
    digest = original.raw_hash(data)
    count = size = 0
    selected = [row for wing in WINGS for row in records[wing]["partition"]["addition"]]
    try:
        for row in selected:
            check()
            size += stage_attempt(roots[row["wing"]], target, row)
            count += 1
        check()
    except (OSError, ValueError, KeyError) as error:
        original.write_new(target / "blocked.json", original.encode(dict(status="unresolved",
                           candidate_tag=selected[count]["tag"] if count < len(selected) else None,
                           error_type=type(error).__name__, manifest_sha256=digest)))
        raise
    status = dict(status="prepared_requires_independent_review", manifest_sha256=digest, staged_attempts=count,
                  staged_logical_bytes=size, historical_selected_stock_seconds=sum(row["historical_process_s"] for row in selected))
    original.write_new(target / "prepared.json", original.encode(status))
    return status


def reviewed_manifest(root, expected, disposition):
    raw = original.bound_bytes(root, "manifest.json", expected)
    manifest = json.loads(raw)
    require((manifest["schema"], manifest["proposal"], manifest["concurrence"], manifest["disposition"],
             manifest["accepted_screen_projection_sha256"]) == (SCHEMA, PROPOSAL, CONCURRENCE, disposition, SCREEN),
            "Reviewed manifest does not bind the approved coverage proposal")
    status = json.loads((root / "prepared.json").read_bytes())
    require(not (root / "blocked.json").exists() and status["status"] == "prepared_requires_independent_review"
            and (status["manifest_sha256"], status["staged_attempts"]) == (expected, 36),
            "The reviewed coverage manifest does not have a complete preparation")
    screen = read_screen()
    require(tuple(manifest["wings"]) == tuple(sorted(WINGS)), "Reviewed preparation has an unexpected workload set")
    selected = []
    for wing in WINGS:
        evidence = manifest["wings"][wing]
        saved, scheduler, count = original.BINDINGS[wing]
        require(evidence["source"] == dict(attempt_id=run_id(wing), result_sha256=saved, scheduler_sha256=scheduler,
                                         public_wire_sha256=PUBLIC_PINS[wing][0], audit_sha256=PUBLIC_PINS[wing][1], native_count=count),
                "Reviewed roster lost its historical capture anchors")
        rosters = evidence["partition"]
        rows = [row for subset in PARTITIONS for row in rosters[subset]]
        new_partition = partition(rows, wing, screen["pairs"])
        require(new_partition == rosters and {row["wing"] for row in rows} == {wing}
                and len({row["sequence"] for row in rows}) == len({row["attempt"] for row in rows}) == count,
                "Reviewed roster is not a unique partition of the previous screen, additions and omissions")
        additions = rosters["addition"]
        require([row["sequence"] for row in additions] == sorted(row["sequence"] for row in additions),
                "Reviewed additions are not in original ledger order")
        for row in additions:
            case, ordinal = case_key(row)
            require(original.CASE.fullmatch(case) and ordinal.isascii() and ordinal.isdigit()
                    and row["tag"] == f"{wing}-{case}-{ordinal}" and row["returned"] and row["exit"] == 0
                    and row["status"] == "returned" and not row["retry"]
                    and set(row["files"]) == original.input_files(row["files"]) | original.REQUIRED_OUTPUTS
                    and all(original.HASH.fullmatch(sha) for sha in row["files"].values()),
                    "Prepared added attempt has invalid case, raw files or exit evidence")
        selected.extend(additions)
    return selected


def review_projection(root, expected, disposition, full_roster=False):
    additions = reviewed_manifest(root, expected, disposition)
    sealed = json.loads(original.bound_bytes(root, "manifest.json", expected))
    def attempt_projection(row):
        keys = ("wing", "case", "ordinal", "sequence", "attempt", "worker", "scheduler_start_row", "scheduler_reap_row",
                "reap_sequence", "status", "returned", "exit", "retry", "raw_only", "original_case")
        deck, command = ((row["files"]["airplane.avl"], row["files"]["commands.txt"]) if "files" in row
                         else (row["deck_sha256"], row["command_sha256"]))
        return {name: row[name] for name in keys} | dict(deck_sha256=deck, command_sha256=command)

    report = dict(status="manifest_review_only", manifest_sha256=expected, disposition=disposition,
                added_roster=[attempt_projection(row) for row in additions],
                historical_pitch={wing: sealed["wings"][wing]["historical_pitch"] for wing in WINGS},
                analytical_stops=sealed["wings"]["b06"]["analytical_stops"],
                powered_failures=sealed["wings"]["b06"]["powered_failures"],
                partition={wing: {group: len(sealed["wings"][wing]["partition"][group]) for group in PARTITIONS} for wing in WINGS})
    if full_roster:
        report["full_roster"] = {wing: {group: [attempt_projection(row) for row in sealed["wings"][wing]["partition"][group]]
                                       for group in PARTITIONS} for wing in WINGS}
    return report
