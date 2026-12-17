"""Project sealed M9 progress into deterministic, path-free public event streams."""

import argparse
import gzip
from hashlib import sha256
from io import BytesIO
import json
from math import isfinite
from pathlib import Path, PurePosixPath
import re
import sys


SCHEMA = "fw-m9-public-progress-wire-v1"
EVENT_SCHEMA = "fw-routine-event-v1"
COMMON = frozenset("schema sequence event elapsed_s counters configuration occurred_elapsed_s".split())
NATIVE = "attempt_id case_id command_sha256 lattice_sha256 method operating_point operating_points pid returncode source_case_id start_ticks work_id worker_pid"
EVENT_FIELDS = {
    "submitted": "engine", "plan_ready": "plan_fingerprint work_bounds", "case_dispatched": "case_id phase",
    "case_accounted": "case_id counts estimate_observation_id execution phase reason reason_code source_ids status support",
    "observation": "authority_basis case_id data diagnostic_common_roll_deg direct_candidate_reason estimate milestone "
                   "observation_id observation_kind pitch_setting provisional role sign source_ids source_sha256 speed_m_s support",
    "native_started": NATIVE, "native_finished": NATIVE + " operating_points_completed point_returned status",
    "native_reused": "case_id source_case_id source_id work_id",
    "retraction": "case_id observation_id reason replacement_id", "committed": "result run_id status",
}
NESTED_FIELDS = frozenset("""
    W2 W6 W9 W10 W12 assessment best_margin conditional evidence_resolved expected_margin margin model_band
    provisional_status reason required_range static_margin status units worst_margin estimates_published logical_cases_accounted
    logical_cases_dispatched logical_cases_planned native_operating_points_attempted native_operating_points_completed
    native_processes_reaped native_processes_started native_retries_started native_reuses attempted_states direct_evaluations
    electrical_solves lifting_line_attempts lifting_line_calls matrix_builds native_calls native_invocations native_s
    operating_points picard_loops picard_updates polar_calls polar_operating_points process_starts re_refresh_row_clips
    refinement_allowance refinements requested_cases requested_states retries reynolds_updates scheduled_tasks supported_states
    trial_angle_clips trial_angle_queries trim_iterations xfoil_calls basis disc_relief motor_relief required_disc_clearance_mm
    state climb_rate_m_s counts cruise elevator_deg grid installation lift_n thrust_n alpha_deg available_roll_range_deg
    band_offset_deg command_band_deg diagnostic_common_roll_deg helix local_roll_range_deg local_travel_margin_deg pitch_deg
    required_roll_deg travel_margin_deg cutout frame interference model motor propeller_disc disc method root_chord_x_bounds_m
    catalog_id envelope_x_bounds_m part_id rotation_xyz_deg station_xyz_m thrust_axis_xyz thrust_point_xyz_m direct_points
    electrical_lookups local_iterations axis_xyz diameter_mm geometry_basis sweep_endpoints_xyz_m sweep_x_bounds_m execution
    direct_evaluations_per_roll flow5_selections logical_cases max_native_operating_points possible_roll_estimates
    powered_prediction task_dispatches trim_states_per_case vsm_method_retries vsm_native_invocations vsm_operating_points
""".split())
ENUMS = {key: set(values.split()) for key, values in {
    "configuration": "stock-direct-v1 stock-reduced-v1", "phase": "cruise fast flow flow5 geometry grid launch roll static sweep vsm",
    "milestone": "aerodynamic complete_cg geometry launch low_speed provisional_cg", "pitch_setting": "high low nominal",
    "role": "established initial", "provisional_status": "fail open", "W6": "fail", "W9": "open", "W10": "open", "W12": "fail",
    "assessment": "fail marginal", "state": "unresolved", "model": "uncut", "units": "MAC", "part_id": "motor prop",
    "execution": "declared-gap dispatched estimate-only reused", "observation_kind": "signed-roll-estimate",
    "status": "compared completed estimate-only estimated fail open operating_support_gap pending returned supported unresolved",
    "support": "direct estimated excluded unresolved", "motor": "possible_overlap", "disc": "possible_overlap separate_at_root_chord",
    "reason_code": "case_unresolved declared_case_gap flow5_geometry_unqualified", "engine": "fw-successor-routine-v1",
    "catalog_id": "aero-naut-camcarbon-z-10x6-folding tmotor-mn2806-evo-650", "method": "avl flow5",
}.items()}
ENUMS["method"].add("root chord axial projection screen")
ENUMS.update({"schema": {EVENT_SCHEMA}, "event": set(EVENT_FIELDS),
              "authority_basis": {"direct aerodynamic diagnostic"},
              "basis": {"Actual motor envelope and swept-disc CAD with post-cut clearance"},
              "direct_candidate_reason": {"Limiting or near-tied launch trim for this speed, sign and pitch setting"},
              "disc_relief": {"check full swept assembly against wing skin at the declared 15 mm post-cut clearance"},
              "frame": {"geometry: x aft, y right, z up"}, "geometry_basis": {"nominal zero-thickness disc"},
              "motor_relief": {"check transformed motor envelope against wing skin and internal structure"}})
REASONS = {
    "Compatible mission seed with supported aerodynamic loads unavailable",
    "Complete direct CG and cruise stability superseded the provisional view",
    "Direct roll evidence superseded a provisional estimate", "Full-thrust and steady launch remain unchecked at this mass variation",
    "Incomplete matched strip profile drag", "Native solution outside attached-flow angle or combined command bounds",
    "No qualified flow5 contour translation matches the bound geometry", "No signed differential travel interval at this pitch",
    "Signed roll estimate authorizing evidence or selection changed", "Signed roll travel does not bracket a balanced command",
    "State outside attached-flow angle or combined command bounds",
}
HEX = re.compile(r"[0-9a-f]{64}\Z")
SAFE_TOKEN = re.compile(r"[a-zA-Z0-9_.:-]{1,240}\Z")
RUN = re.compile(r"fw_routine-[0-9a-f]{32}")
WORK = re.compile(r"flow5\.(?:cruise|climb)\.(?:direct|bracket)\Z")
RAW_AVL = re.compile(r"avl:([1-9][0-9]*):([1-9][0-9]*)\Z")
RAW_FLOW = re.compile(r"flow5:(cruise|climb):(direct|bracket):([1-9][0-9]*)\Z")
PUBLIC_PID = re.compile(r"process-[0-9]{4,}\Z")
PUBLIC_TICK = re.compile(r"start-[0-9]{4,}\Z")
PUBLIC_AVL = re.compile(r"avl:(process-[0-9]{4,}):(start-[0-9]{4,})\Z")
PUBLIC_FLOW = re.compile(r"flow5:(cruise|climb):(direct|bracket):(process-[0-9]{4,})\Z")
RAW_PRIVATE = re.compile(rb"(?:/home/|/mnt/|/tmp/|/run/user/|[a-z]:[\\/]|\\Users\\|"
                         rb"avl:[0-9]+:[0-9]+|flow5:(?:cruise|climb):(?:direct|bracket):[0-9]+|fw_routine-[0-9a-f]{32}|"
                         rb"Bearer [A-Za-z0-9._-]{16,}|ghp_[A-Za-z0-9]{30,})", re.I)
CASE_FIELDS = {"case_id", "source_case_id", "work_id"}
OBS_FIELDS = {"observation_id", "estimate_observation_id", "replacement_id"}
NATIVE_ID_FIELDS = {"attempt_id", "source_id", "source_ids"}
PID_FIELDS = {"pid", "worker_pid", "start_ticks"}
WORK_KEYS = {"logical_cases_planned", "logical_cases_dispatched", "logical_cases_accounted", "native_processes_started",
             "native_processes_reaped", "native_operating_points_attempted", "native_operating_points_completed",
             "native_retries_started", "native_reuses", "estimates_published"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def parse(raw):
    def unique(entries):
        fields = dict(entries)
        require(len(fields) == len(entries), "Repeated JSON field")
        return fields

    def reject_constant(_):
        raise ValueError("Nonfinite JSON number")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)


def lines(raw):
    require(not raw or raw.endswith(b"\n"), "Incomplete original JSON line")
    return [parse(line) for line in raw.splitlines()]


def token(table, number, prefix):
    require(type(number) is int and number > 0, "Invalid original process field")
    return table.setdefault(number, f"{prefix}-{len(table) + 1:04d}")


class Projector:
    def __init__(self, case_ids, observation_ids, *, public=False):
        self.cases = case_ids
        self.observations = observation_ids
        self.public = public
        self.pids, self.ticks = {}, {}
        self.original_run = None

    def run_references(self, value):
        def replace(match):
            original_run = match.group()
            require(self.original_run is None or original_run == self.original_run,
                    "Event references a different original run")
            self.original_run = original_run
            return "run-0001"

        return RUN.sub(replace, value)

    def process(self, key, value):
        if self.public:
            pattern = PUBLIC_TICK if key == "start_ticks" else PUBLIC_PID
            require(isinstance(value, str) and pattern.fullmatch(value), "Unsafe public process identifier")
            return value
        return token(self.ticks, value, "start") if key == "start_ticks" else token(self.pids, value, "process")

    def native_id(self, value):
        if self.public:
            require(PUBLIC_AVL.fullmatch(value) or PUBLIC_FLOW.fullmatch(value), "Unsafe public attempt reference")
            return value
        if matched := RAW_AVL.fullmatch(value):
            pid, tick = map(int, matched.groups())
            return f"avl:{self.process('pid', pid)}:{self.process('start_ticks', tick)}"
        if matched := RAW_FLOW.fullmatch(value):
            phase, branch, pid = matched.groups()
            return f"flow5:{phase}:{branch}:{self.process('pid', int(pid))}"
        raise ValueError("Unreviewed native attempt identifier")

    def text(self, key, value):
        if key in ENUMS:
            require(value in ENUMS[key], "Unreviewed event vocabulary")
        elif key == "reason":
            require(value in REASONS or re.fullmatch(r"AVL static margin [+-][0-9]{1,2}\.[0-9]{2}% MAC with ±3% MAC model band",
                                                    value), "Unreviewed free-text reason")
        elif key.endswith("_sha256") or key == "plan_fingerprint":
            require(HEX.fullmatch(value), "Malformed evidence digest")
        elif key in CASE_FIELDS:
            require(value in self.cases or key == "work_id" and WORK.fullmatch(value), "Unreviewed physical case reference")
        elif key in OBS_FIELDS:
            require(value in self.observations, "Unreviewed observation reference")
            return value if self.public else self.run_references(value)
        elif key in NATIVE_ID_FIELDS:
            if key == "attempt_id" or value not in self.cases:
                return self.native_id(value)
        elif key == "run_id":
            require(value == "run-0001" if self.public else RUN.fullmatch(value), "Unreviewed run identifier")
            return value if self.public else self.run_references(value)
        else:
            raise ValueError("Unreviewed string field")
        return value

    def value(self, key, value):
        if key in PID_FIELDS:
            return self.process(key, value)
        if isinstance(value, dict):
            require(all(name in NESTED_FIELDS or name in self.cases for name in value), "Unreviewed nested event field")
            return {name: self.value(name, val) for name, val in sorted(value.items())}
        if isinstance(value, list):
            return [self.value(key, part) for part in value]
        if isinstance(value, str):
            return self.text(key, value)
        if key in ENUMS or key in CASE_FIELDS | OBS_FIELDS | NATIVE_ID_FIELDS | {"run_id", "reason", "plan_fingerprint"} or key.endswith("_sha256"):
            require(value is None, "String field carries an unsupported scalar")
        require(value is None or type(value) in (bool, int) or type(value) is float and isfinite(value),
                "Unsupported event value")
        return value

    def event(self, original):
        kind = original["event"]
        require(isinstance(kind, str) and kind in EVENT_FIELDS and set(original) <= COMMON | set(EVENT_FIELDS[kind].split())
                and original["schema"] == EVENT_SCHEMA and type(original["sequence"]) is int and original["sequence"] > 0,
                "Unreviewed event envelope")
        require(type(original["elapsed_s"]) in (float, int) and original["elapsed_s"] >= 0 and isfinite(original["elapsed_s"])
                and isinstance(original["counters"], dict)
                and all(type(value) is int and value >= 0 for value in original["counters"].values()),
                "Unreviewed event clock or counters")
        event = dict(original)
        if kind == "committed":
            if self.public:
                require("result" not in event, "Public committed event contains a result location")
            else:
                result = PurePosixPath(event.pop("result"))
                require(result.is_absolute() and result.parts[-3:] == ("runs", event["run_id"], "result.json"),
                        "Original committed location does not name its bound run")
        return {key: self.value(key, value) for key, value in sorted(event.items())}


def reference(evidence):
    report_raw = (evidence / "report.json").read_bytes()
    attribution_raw = (evidence / "attribution.json").read_bytes()
    detail_raw = gzip.decompress((evidence / "details.jsonl.gz").read_bytes())
    report, attribution = parse(report_raw), parse(attribution_raw)
    detail_sha = digest(detail_raw)
    workload, purpose = report["workload"], report["purpose"]
    require(report["schema"] == "fw-m9-candidate-timing-audit-v1"
            and attribution["schema"] == "fw-m9-candidate-attribution-v1"
            and (workload, purpose) in {("b19", "nominal"), ("b06", "nominal"), ("b19", "constrained")}
            and (workload, purpose) == (attribution["workload"], attribution["purpose"])
            and report["detail_sha256"] == detail_sha == attribution["original_sha256"]["audit_details_decoded"]
            and attribution["original_sha256"]["audit_report"] == digest(report_raw), "Public audit and attribution binding differs")
    header = dict(record="campaign", schema=SCHEMA, workload=workload, purpose=purpose,
                  original_audit_sha256=digest(report_raw), attribution_sha256=digest(attribution_raw),
                  audit_detail_decoded_sha256=detail_sha,
                  original_capture_index_sha256=report["exact_artifact_sha256"]["capture_index"])
    by_id = {row["id"]: row for row in lines(detail_raw) if row["kind"] == "attempt"}
    attempts = []
    require(len(report["attempts"]) == len(attribution["attempts"]) == len(by_id), "Public attempt inventory differs")
    for measured, attributed in zip(report["attempts"], attribution["attempts"]):
        key, side, round_name = measured["id"], measured["arm"], measured["round"]
        require(side in {"d", "r"} and round_name in {"cold", "warm-1", "warm-2", "warm-3"}
                and key == f"{workload}-{round_name}-{side}"
                and key == attributed["id"] and measured["status"] == attributed["status"] == "completed",
                "Unreviewed recorded attempt")
        artifacts = attributed["artifacts"]
        for name in ("wire", "capture"):
            require(artifacts[name]["sha256"] == measured["artifact_sha256"][name]
                    and HEX.fullmatch(artifacts[name]["sha256"])
                    and type(artifacts[name]["exact_bytes"]) is int and artifacts[name]["exact_bytes"] > 0,
                    "Original progress digests differ from audited artifacts")
        detail = by_id[key]
        case_ids = set(detail["cases"])
        observations = detail["observation_history"] + detail.get("signed_roll_history", [])
        observed = {row["id"]: row["received_s"] for row in observations}
        require(len(observations) == len(observed) and all(SAFE_TOKEN.fullmatch(value) and not RUN.fullmatch(value)
                and not RAW_AVL.fullmatch(value) and not RAW_FLOW.fullmatch(value) for value in case_ids | observed.keys()),
                "Public allowlist contains an unsafe or repeated identity")
        meta = dict(record="attempt", id=key, arm=side, round=round_name,
                    submission_ns=measured["submission_ns"], structured_response_ns=measured["endpoint_ns"],
                    original_wire_sha256=artifacts["wire"]["sha256"], original_capture_sha256=artifacts["capture"]["sha256"])
        attempts.append((meta, measured, artifacts, case_ids, observed))
    return header, attempts


def opened_private(root, relative, binding):
    path = root / relative
    require(path.resolve(strict=True) == path and path.is_relative_to(root), "Unbound original capture location")
    raw = path.read_bytes()
    require(len(raw) == binding["exact_bytes"] and digest(raw) == binding["sha256"], "Original progress stream digest differs")
    return lines(raw)


def project(root, header, spec):
    meta, _, artifacts, cases, observations = spec
    directory = Path(header["workload"]) / f"{meta['round']}-{meta['arm']}"
    wire = opened_private(root, directory / "wire.jsonl", artifacts["wire"])
    normalized = opened_private(root, directory / "capture.jsonl", artifacts["capture"])
    require(normalized[0]["record"] == "submission" and normalized[0]["at_ns"] == meta["submission_ns"]
            and normalized[-1]["record"] == "response" and normalized[-1]["at_ns"] == meta["structured_response_ns"],
            "Original client attempt boundaries differ")
    progress = normalized[1:-1]
    require(len(progress) == len(wire), "Original capture and wire progress lengths differ")
    projector = Projector(cases, set(observations))
    out = []
    for received, normalized_event in zip(wire, progress):
        require(set(received) == {"at_ns", "raw_message"} and normalized_event["record"] == "event"
                and all(received[key] == normalized_event[key] for key in received), "Original wire and captured event differ")
        original = parse(received["raw_message"])
        require(canonical(original) == canonical(normalized_event["event"]), "Captured event differs from raw payload")
        if original["event"] in {"native_started", "native_finished"}:
            original_native_identity(original)
        out.append(dict(record="progress", at_ns=received["at_ns"], event=projector.event(original)))
    return out


def original_native_identity(event):
    attempt, pid = event["attempt_id"], event["pid"]
    if matched := RAW_AVL.fullmatch(attempt):
        require(event["method"] == "avl" and tuple(map(int, matched.groups())) == (pid, event["start_ticks"]),
                "Original AVL event does not bind its process identity")
    elif matched := RAW_FLOW.fullmatch(attempt):
        phase, branch, original_pid = matched.groups()
        require(event["method"] == "flow5" and int(original_pid) == pid and event["work_id"] == f"flow5.{phase}.{branch}"
                and "start_ticks" not in event, "Original Flow5 event does not bind its process identity")
    else:
        raise ValueError("Unsupported original native identity")


def verify_progress(spec, progress):
    meta, measured, _, cases, observations = spec
    public_observations = {RUN.sub("run-0001", key): receipt for key, receipt in observations.items()}
    require(len(public_observations) == len(observations), "Anonymized observation identifiers collide")
    observations = public_observations
    projector = Projector(cases, set(observations), public=True)
    previous = meta["submission_ns"]
    starts, finished, observed = {}, {}, {}
    dispatched, accounted = set(), set()
    counters = dict.fromkeys(measured["work"], 0)
    require(set(counters) == WORK_KEYS, "Unreviewed public work ledger")
    require(progress and progress[0]["event"]["event"] == "submitted"
            and progress[-1]["event"]["event"] == "committed", "Public stream does not retain request endpoints")
    for selection, row in enumerate(progress, 1):
        at, event = row["at_ns"], row["event"]
        require(set(row) == {"record", "at_ns", "event"} and row["record"] == "progress" and type(at) is int
                and previous <= at <= meta["structured_response_ns"] and event["sequence"] == selection
                and projector.event(event) == event and not RAW_PRIVATE.search(canonical(event)),
                "Public progress time, order or payload differs")
        previous = at
        kind = event["event"]
        if kind in {"native_started", "native_finished"}:
            key = event["attempt_id"]
            if matched := PUBLIC_AVL.fullmatch(key):
                require(event["method"] == "avl" and matched.groups() == (event["pid"], event["start_ticks"]),
                        "Public AVL identity breaks lineage")
            elif matched := PUBLIC_FLOW.fullmatch(key):
                phase, branch, pid = matched.groups()
                require(event["method"] == "flow5" and pid == event["pid"] and event["work_id"] == f"flow5.{phase}.{branch}"
                        and "start_ticks" not in event, "Public Flow5 identity breaks lineage")
            else:
                raise ValueError("Unsupported public native identity")
            owner = event["case_id"], event["work_id"], event["pid"], event["worker_pid"]
            if kind == "native_started":
                require(key not in starts, "Public native identity has repeated starts")
                starts[key] = owner
                counters["native_processes_started"] += 1
                counters["native_operating_points_attempted"] += event.get("operating_points", 1)
            else:
                require(starts.get(key) == owner and key not in finished, "Public native reap lacks its original start")
                finished[key] = event["status"]
                counters["native_processes_reaped"] += 1
                returned = event.get("point_returned", event["status"] == "returned")
                counters["native_operating_points_completed"] += event.get(
                    "operating_points_completed", event.get("operating_points", 1) if returned else 0)
        else:
            references = [value for value in [*event.get("source_ids", []), event.get("source_id")]
                          if isinstance(value, str) and value not in cases]
            require(all(finished.get(value) == "returned" for value in references),
                    "Public event source lacks earlier returned native evidence")
        if kind == "plan_ready":
            require(counters["logical_cases_planned"] == 0 and event["work_bounds"]["logical_cases"] == len(cases),
                    "Public plan event does not bind its complete case roster")
            counters["logical_cases_planned"] = len(cases)
        elif kind in {"case_dispatched", "case_accounted"}:
            case = event["case_id"]
            group, counter = (dispatched, "logical_cases_dispatched") if kind == "case_dispatched" else (accounted, "logical_cases_accounted")
            require(case in cases and case not in group and (kind != "case_dispatched" or case not in accounted),
                    "Public case ledger repeats or reorders a dispatch or accounting row")
            group.add(case)
            counters[counter] += 1
        elif kind == "native_reused":
            source = starts[event["source_id"]]
            require((event["source_case_id"], event["work_id"]) == source[:2], "Public reuse differs from its returned case owner")
            counters["native_reuses"] += 1
        if kind == "observation":
            key = event["observation_id"]
            require(key not in observed, "Published observation repeated")
            observed[key] = (at - meta["submission_ns"]) / 1e9
            counters["estimates_published"] += int(event.get("observation_kind") == "signed-roll-estimate")
        require(event["counters"] == counters, "Intermediate public work counters differ from event records")
    require(starts.keys() == finished.keys() and accounted == cases and observed == observations
            and len(starts) == measured["work"]["native_processes_started"]
            and progress[-1]["event"]["counters"] == measured["work"]
            and (progress[-1]["at_ns"] - meta["submission_ns"]) / 1e9 == measured["client"]["commit_event_s"],
            "Public event ledger differs from the audited native, observation or commit records")


def packed(data):
    dest = BytesIO()
    with gzip.GzipFile(fileobj=dest, filename="", mode="wb", mtime=0, compresslevel=9) as stream:
        stream.write(data)
    return dest.getvalue()


def write(root, evidence):
    header, attempts = reference(evidence)
    root = root.resolve(strict=True)
    output = [header]
    for spec in attempts:
        progress = project(root, header, spec)
        verify_progress(spec, progress)
        output.append({**spec[0], "progress_records": len(progress)})
        output.extend(progress)
    return packed(b"".join(canonical(row) + b"\n" for row in output))


def verify(raw, evidence):
    header, attempts = reference(evidence)
    require(raw[:10] == b"\x1f\x8b\x08\0\0\0\0\0\x02\xff", "Deterministic gzip header differs")
    decoded = gzip.decompress(raw)
    found_header, *rows = lines(decoded)
    require(found_header == header and decoded == b"".join(canonical(row) + b"\n" for row in [found_header, *rows]),
            "Public stream header or JSON encoding differs")
    length, total = 0, 0
    for spec in attempts:
        meta = dict(rows[length])
        count = meta.pop("progress_records")
        require(meta == spec[0] and type(count) is int and count > 0, "Public attempt binding differs")
        progress = rows[length + 1:length + 1 + count]
        require(len(progress) == count, "Public attempt truncated")
        verify_progress(spec, progress)
        length += len(progress) + 1
        total += count
    require(length == len(rows), "Unexpected public record suffix")
    return dict(sha256=digest(raw), decoded_sha256=digest(decoded), attempts=len(attempts), progress_records=total)


class ControlledParser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "Invalid command arguments. See --help.\n")


def main():
    parser = ControlledParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    export = commands.add_parser("export", help="Write a new projection from sealed originals")
    export.add_argument("capture", type=Path)
    export.add_argument("evidence", type=Path)
    export.add_argument("bundle", type=Path)
    check = commands.add_parser("verify", help="Verify the public ledger and optionally regenerate from sealed originals")
    check.add_argument("evidence", type=Path)
    check.add_argument("bundle", type=Path)
    check.add_argument("--expected-sha256", required=True, help="Independently reviewed public archive digest")
    check.add_argument("--capture", type=Path)
    args = parser.parse_args()
    try:
        raw = write(args.capture, args.evidence) if args.mode == "export" else args.bundle.read_bytes()
        if args.mode == "verify":
            require(HEX.fullmatch(args.expected_sha256) and digest(raw) == args.expected_sha256,
                    "Public archive differs from the reviewed digest")
        summary = verify(raw, args.evidence)
        if args.mode == "verify" and args.capture:
            require(write(args.capture, args.evidence) == raw, "Public export does not reproduce from sealed originals")
        if args.mode == "export":
            with args.bundle.open("xb") as stream:
                stream.write(raw)
    except (OSError, EOFError, TypeError, ValueError, KeyError, IndexError, AttributeError, OverflowError) as error:
        sys.stderr.write(f"Public progress verification failed ({type(error).__name__}). Check reviewed inputs.\n")
        return 1
    print(canonical(summary).decode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
