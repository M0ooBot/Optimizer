"""Read one admitted B06 or B19 stock screen through the actual pinned Plane UI."""

import argparse
from base64 import b64decode
from contextlib import contextmanager
from hashlib import sha1, sha256
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import re
from select import select
import stat
import subprocess
import sys
from threading import Thread, get_ident
from time import monotonic_ns
from urllib.parse import urlencode, urlsplit
from zipfile import ZipFile, is_zipfile


UI_REV = "ab64350cd9e9277579e2417f2d2068f5659f8c9e"
SCHEMA = "fw-m7-stock-ui-readback-v1"
RUNTIME = "fw-m7-stock-ui-runtime-v1"
SAVE_POLICY = "ordinary-stock-atomic-save-correctness-only"
BUILD_ARTIFACTS = ("plane_ui_build", "plane_ui_importer", "plane_ui_driver")
WINGS = {"b06": 17, "b19": 9}
ENGINE = "fw-successor-routine-v1"
CONFIGS = {"stock-direct-v1", "stock-direct-v2"}
RUN_ID = re.compile(r"fw_routine-[0-9a-f]{32}\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
ROLE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,299}\Z")
FW1 = "flying-wing-1"
STUDY = "m7-stock-readback"
LIMIT = 64
BYTES = 128 * 1024**2
SEEDS = ("warm-high.launch.initial.level", "design-high.launch.initial.level")
SIGNED = tuple(f"warm-expected.launch.initial.{mode}.roll.{sign}.high"
               for mode in ("level", "full", "steady") for sign in ("minus", "plus"))
CRUISE = "warm-expected.cruise.pack_forward.level"
VSM = "low-speed.vsm"
FLOWS = ("flow5.cruise", "flow5.climb")
READ_ACTIONS = {
    "get_evaluation": set(), "get_mission_stability": set(), "get_design_geometry": set(),
    "list_results": {"section", "limit", "cursor"},
    "get_operating_point": {"case_id"},
    "get_solver_diagnostics": {"case_id", "limit", "cursor"},
    "get_spanwise_data": {"case_id", "evidence_id", "limit", "cursor"},
    "get_raw_solver_output": {"case_id", "artifact_id", "offset", "length"},
    "get_plot": {"case_id", "plot_id"},
}
BRIDGE_ACTIONS = READ_ACTIONS.keys() - {"get_evaluation", "get_mission_stability", "get_plot"}
RUNTIME_FIELDS = {"schema", "python_sha256", "playwright_version", "playwright_package_sha256",
                  "cfd_package_sha256", "playwright_origin", "cfd_origin", "chromium", "chromium_sha256"}


class CheckError(ValueError):
    pass


def require(test, reason):
    if not test:
        raise CheckError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def decode(raw):
    def pairs(items):
        result = dict(items)
        require(len(result) == len(items), "duplicate JSON property")
        return result

    def invalid(_):
        raise CheckError("nonfinite saved JSON")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def hash_file(path):
    require(path.resolve(strict=True) == path.absolute() and path.is_file(), "unowned source file")
    with path.open("rb") as stream:
        result = sha256()
        for block in iter(lambda: stream.read(1024**2), b""):
            result.update(block)
        return result.hexdigest()


def bound_file(path, expected, length=None):
    require(isinstance(expected, str) and SHA.fullmatch(expected)
            and path.resolve(strict=True) == path.absolute() and path.is_file(),
            "invalid sealed byte source")
    with path.open("rb") as stream:
        raw = stream.read(BYTES + 1)
    require(len(raw) <= BYTES and (length is None or len(raw) == length) and digest(raw) == expected,
            "sealed evidence bytes changed")
    return raw


def artifact(root, index, name):
    item = index["artifacts"][name]
    return bound_file(root / name, item["sha256"], item["bytes"])


def named_catalog(rows):
    result = {row["case_id"]: row for row in rows}
    require(len(result) == len(rows), "duplicate logical role in saved catalog")
    return result


def canonical_value(raw):
    value = decode(raw)
    require(encode(value) == raw, "noncanonical controller-chain artifact")
    return value


def registration_sources(arm, capture, index, expected):
    registration_sha = index["registration_sha256"]
    raw = artifact(capture, index, "registration.json")
    require(raw == bound_file(arm / "registration.json", registration_sha), "controller registration differs from its arm")
    registration = canonical_value(raw)
    prepared_sha = registration["prepared_sha256"]
    prepared = canonical_value(bound_file(arm / "prepared.json", prepared_sha))
    installed = canonical_value(bound_file(arm / "installed.json", prepared["installed"]))
    preview = canonical_value(bound_file(arm / "preview-receipt.json", registration["preview_receipt_sha256"]))
    deployment = prepared["deployment"]
    configuration = {"id": expected["configuration"], "fingerprint": expected["configuration_fingerprint"]}
    require(registration["schema"] == "fw-m7-stock-registration-v1"
            and prepared["schema"] == "fw-m7-stock-prepared-v1"
            and preview["schema"] == "fw-m7-stock-preview-receipt-v1"
            and deployment["schema"] == "fw-m7-stock-deployment-v1"
            and digest(encode(deployment)) == prepared["deployment_sha256"]
            and registration["save_policy"] == prepared["save_policy"] == SAVE_POLICY
            and registration["wing"] == prepared["wing"] == expected["revision"]
            and registration["configuration"] == configuration and prepared["configuration"] == configuration["id"]
            and registration["model_sha256"] == prepared["model_sha256"] == expected["model_sha256"]
            and registration["controller_sha256"] == deployment["controller"]["sha256"]
            and deployment["stock_avl"]["sha256"] == expected["avl_sha256"]
            and registration["plan_fingerprint"] == expected["plan_fingerprint"]
            and installed["input_hashes"] == expected["input_hashes"]
            and installed["snapshot_hashes"] == expected["snapshot_hashes"],
            "controller registration, preparation and approved run identities differ")
    screen = artifact(capture, index, "screen-request.json")
    preview_raw = artifact(capture, index, "preview-response.json")
    require(digest(screen) == registration["screen_request_sha256"] == prepared["requests"]["screen-request.json"]
            and preview["prepared_sha256"] == prepared_sha
            and preview["preview_request_sha256"] == prepared["requests"]["preview-request.json"]
            and digest(preview_raw) == preview["files"]["preview-response.json"]
            and canonical_value(preview_raw) == installed["plan"]
            and installed["plan"]["plan_fingerprint"] == expected["plan_fingerprint"]
            and installed["plan"]["configuration"] == configuration
            and installed["plan"]["revision"] == expected["revision"],
            "controller request or preview differs from the registered plan")
    return deployment, {"registration_sha256": registration_sha, "prepared_sha256": prepared_sha,
                        "deployment_sha256": prepared["deployment_sha256"],
                        "preview_receipt_sha256": registration["preview_receipt_sha256"]}


def receipt_sources(root, arm, capture, capture_sha, tree_path, tree_sha):
    index = decode(bound_file(capture / "capture-index.json", capture_sha))
    tree = decode(bound_file(tree_path, tree_sha))
    require(index["schema"] == "fw-m7-stock-controller-capture-v1" and index["capture"]["status"] == "completed"
            and tree["schema"] == "fw-m7-stock-tree-receipt-v1" and tree["mode"] == "capture"
            and tree["flushed"]["run"] and tree["root"] == str(root),
            "readback requires completed controller and post-receipt tree captures")
    raw_expected = artifact(capture, index, "verify-tree-expected.json")
    expected = canonical_value(raw_expected)
    require(tree["identity"] == expected and root == arm / "inputs" / "designs" / FW1 / "runs" / root.name
            and index["capture"]["verify_tree_expected_sha256"] == digest(raw_expected)
            and RUN_ID.fullmatch(root.name) and expected["run_id"] == root.name
            and expected["revision"] in WINGS and expected["configuration"] in CONFIGS
            and tree["inventory"]["result.json"]["sha256"] == expected["result_sha256"],
            "controller and tree captures do not identify the approved stock run")
    saved = decode(bound_file(root / "result.json", expected["result_sha256"]))
    response = decode(artifact(capture, index, "response.json"))
    require(saved["engine"] == ENGINE and saved["status"] == "completed" and saved["parent_run_id"] is None
            and saved["bindings"]["model_sha256"] == expected["model_sha256"]
            and saved["bindings"]["input_hashes"] == expected["input_hashes"]
            and saved["bindings"]["snapshot_hashes"] == expected["snapshot_hashes"]
            and all(response[key] == saved[key] == expected[key] for key in ("run_id", "revision", "plan_fingerprint"))
            and response["status"] == "completed" and response["configuration"] == saved["configuration"] ==
            {"id": expected["configuration"], "fingerprint": expected["configuration_fingerprint"]},
            "saved result and structured reply differ from the approved run")
    wire = [decode(line) for line in artifact(capture, index, "progress.jsonl").splitlines()]
    deployment, seals = registration_sources(arm, capture, index, expected)
    return expected, saved, wire, tree, deployment, seals


def progress_evidence(saved, wire):
    events = [(frame["at_ns"], decode(frame["message"])) for frame in wire]
    sequences = [event["sequence"] for _, event in events]
    times = [received for received, _ in events]
    require(sequences == list(range(1, len(events) + 1)) and all(type(value) is int for value in times)
            and times == sorted(times), "controller progress sequence or clock changed")
    observed = {label: [(at, event) for at, event in events if event["event"] == "observation"
                        and event.get("milestone") == label] for label in ("provisional_cg", "complete_cg", "low_speed")}
    require(all(len(observed[label]) == 1 for label in ("provisional_cg", "complete_cg")),
            "saved progress lacks the paired provisional and complete CG observations")
    (t0, before), (t2, after) = observed["provisional_cg"][0], observed["complete_cg"][0]
    retract = [(at, event) for at, event in events
               if event["event"] == "retraction" and event.get("observation_id") == before["observation_id"]]
    roles = named_catalog(saved["cases"])
    grid = {key for key, row in roles.items() if row["category"] == "grid"}
    cruise = {key for key, row in roles.items() if row["category"] == "cruise"}
    initial, final = set(before["source_ids"]), set(after["source_ids"])
    require(len(retract) == 1 and t0 <= retract[0][0] <= t2 and before["provisional"] is True
            and after["provisional"] is False and retract[0][1]["replacement_id"] == after["observation_id"]
            and len(grid) == WINGS[saved["revision"]] and len(cruise) == 24 and initial < final == grid | cruise
            and len(before["source_ids"]) == len(initial) and len(after["source_ids"]) == len(final),
            "CG replacement or complete grid/cruise source coverage differs")
    commit = [event for _, event in events if event["event"] == "committed"]
    require(len(commit) == 1 and commit[0] == events[-1][1] and commit[0]["run_id"] == saved["run_id"]
            and commit[0]["status"] == "completed", "controller commit does not close this exact stock run")
    low = observed["low_speed"]
    require(len(low) <= 1 and all(event["source_ids"] == [VSM] for _, event in low),
            "low-speed progress points outside the VSM diagnostic")
    return {"grid": len(grid), "cruise": len(cruise), "provisional_sources": before["source_ids"],
            "complete_sources": after["source_ids"], "retraction_reason": retract[0][1]["reason"],
            "provisional_to_complete_ns": t2 - t0, "low_speed_progress": bool(low),
            "low_speed_source_support": roles[VSM]["support"]}


def tool_slots(saved):
    """Plan the named historical readbacks plus current independently named governors."""
    records = saved["mission_result"]["records"]
    report = saved["mission_result"]["report"]
    wanted = list(SEEDS + SIGNED + (CRUISE,))
    require(all(key in records for key in wanted), "stock screen omitted a preregistered readback role")
    for key in SEEDS:
        row = records[key]
        require(row["phase"] == "launch" and row["mode"] == "level" and math.isclose(row["condition"]["speed_m_s"], 8),
                "LEVEL seed detail differs from registered launch role")
    for key in SIGNED:
        row = records[key]
        require(row["phase"] == "roll" and row["edge"] == "high" and row["sign"] == (-1 if ".minus." in key else 1)
                and math.isclose(row["condition"]["speed_m_s"], 8), "signed detail differs from registered roll role")
    requirements = report["requirements"]
    governors = {name: requirements.get(name, {}).get("governing_case") for name in ("W2", "W3", "W4")}
    w5 = requirements.get("W5", {})
    direct = w5.get("governing_direct_setting")
    if direct is not None:
        require(isinstance(direct, list) and len(direct) == 2, "invalid saved W5 governor")
        governors["W5.direct"] = direct[0]
    for group in w5.get("signed_governors", []):
        selected = group.get("governing") or {}
        governors[f"W5.{group['speed_m_s']}.{group['sign']}"] = selected.get("case_id")
    for name in ("W6", "W12"):
        governors[name] = (report["cruise_stability"][name].get("governing") or {}).get("case_id")
    require(all(case is None or case in records for case in governors.values()), "governor is outside the saved roster")
    return list(dict.fromkeys(wanted + [case for case in governors.values() if case])), governors


def request_args(action, options):
    require(action in READ_ACTIONS and isinstance(options, dict) and options.keys() <= READ_ACTIONS[action],
            "read-only adapter rejected operation or argument")
    for name, value in options.items():
        if name in {"offset", "length", "limit"}:
            require(type(value) is int and value >= (0 if name == "offset" else 1)
                    and (value <= 256 if name == "limit" else value <= BYTES), "unbounded read argument")
        elif name != "cursor":
            require(isinstance(value, str) and ROLE.fullmatch(value), "unsafe read identity")
        else:
            require(isinstance(value, str) and 0 < len(value) <= 512, "invalid read cursor")
    return options


def adapter_action(reader, design, run, action, args):
    request_args(action, args)
    if action == "get_evaluation":
        return reader["public"](reader["routine"](design, run))
    if action == "get_mission_stability":
        return reader["summary"](design, run)
    return reader["read"](design, run, action, **args)


def no_spawn(event, args):
    if event == "subprocess.Popen" and args and Path(os.fsdecode(args[0])).name == "fc-list":
        # Treat host fontconfig as absent. Matplotlib can use its bundled fonts
        # without allowing any external process in the saved adapter.
        raise FileNotFoundError("host font lookup disabled during saved readback")
    if event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty"}:
        raise CheckError("solver-disabled read scope refused a process launch")


def reader_exports():
    from planeopt.fw_results import inspect_saved, saved_mission_overview
    from planeopt.fw_successor_routine_report import public_record
    from planeopt.fw_successor_routine_store import read_routine_run
    return {"public": public_record, "routine": read_routine_run, "summary": saved_mission_overview,
            "read": inspect_saved}


def check_model(expected):
    from planeopt import fingerprint
    require(fingerprint._package_digest().hex() == expected, "installed Optimizer model differs from readback pin")


def adapter_mode(root, index_hash, model):
    sys.addaudithook(no_spawn)
    check_model(model)
    bound_file(root / "result.json", index_hash)
    reader = reader_exports()
    for line in sys.stdin.buffer:
        request = decode(line)
        require(set(request) == {"action", "args"}, "invalid saved read envelope")
        reply = adapter_action(reader, root.parent.parent, root.name, request["action"], request["args"])
        sys.stdout.buffer.write(encode(reply))
        sys.stdout.buffer.flush()


def reply_line(fd, timeout=120):
    deadline = monotonic_ns() + timeout * 10**9
    data = bytearray()
    while not data.endswith(b"\n"):
        remaining = (deadline - monotonic_ns()) / 10**9
        require(remaining > 0 and select([fd], [], [], remaining)[0], "fresh saved adapter timed out")
        chunk = os.read(fd, min(1024**2, BYTES + 1 - len(data)))
        require(chunk, "fresh saved adapter closed before a complete reply")
        data.extend(chunk)
        require(len(data) <= BYTES, "fresh saved adapter returned an oversized read")
    return decode(data)


@contextmanager
def fresh_adapter(root, expected, log):
    # Clean isolated interpreter with fixed run identity and no compute endpoints.
    with log.open("xb") as errors:
        with subprocess.Popen([sys.executable, "-I", "-B", "-X", f"pycache_prefix={log.parent / 'adapter-bytecode'}",
                               str(Path(__file__).resolve()), "_reader", str(root),
                               expected["result_sha256"], expected["model_sha256"]],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors) as child:
            def read(action, **args):
                request_args(action, args)
                child.stdin.write(encode({"action": action, "args": args}))
                child.stdin.flush()
                return reply_line(child.stdout.fileno())
            try:
                yield read
            finally:
                child.stdin.close()
                try:
                    exit_code = child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    raise CheckError("fresh saved adapter did not exit cleanly")
                require(exit_code == 0, "fresh saved adapter returned a failure")


def paginate(read, action, run, field, *, cursor_key=None, **options):
    args = dict(options, limit=LIMIT)
    first = read(action, **args)
    rows, seen = [], set()
    current = first
    total = first["counts"][field] if cursor_key else first["total_rows" if field == "rows" else "total_attempts"]
    while True:
        # Spanwise pages carry their owner case and run on the public series descriptor.
        identity = current if action == "get_spanwise_data" else current.get("run", {})
        require(identity.get("run_id") == run and all(current.get(key) == value for key, value in options.items()
                   if key in {"case_id", "evidence_id"}), "paged read changed run, case or evidence")
        if cursor_key:
            require(current["counts"][field] == total, "inventory count changed during readback")
            cursor = current["next_cursor"][cursor_key]
        else:
            require(current.get("total_rows", current.get("total_attempts")) == total
                    and (field != "rows" or current["first_row"] == len(rows)), "saved pages changed or are out of order")
            cursor = current["next_cursor"]
        rows.extend(current[field])
        require(len(rows) <= total, "paged record exceeds its sealed count")
        if cursor is None:
            break
        require(cursor not in seen and current[field], "saved read repeated an empty or used cursor")
        seen.add(cursor)
        current = read(action, **args, cursor=cursor)
    require(len(rows) == total, "saved pagination did not reach exact EOF")
    return first, rows


def installation_evidence(geometry, saved):
    found = geometry["geometry"]["installation"]
    require(found == saved["geometry"]["installation"] and found["model"] == "uncut" and found["W9"] == "open"
            and found["cutout"]["required_disc_clearance_mm"] == 15,
            "installation differs from saved uncut W9 evidence")
    stations = {"motor xyz m": found["motor"]["station_xyz_m"],
                "thrust xyz m": found["motor"]["thrust_point_xyz_m"],
                "disc xyz m": found["propeller_disc"]["station_xyz_m"]}
    require(all(len(xyz) == 3 and all(type(value) in (int, float) and math.isfinite(value) for value in xyz)
                and abs(xyz[1]) <= 1e-10 for xyz in stations.values())
            and found["propeller_disc"]["diameter_mm"] > 0 and all(found["interference"].get(name)
                                                                 for name in ("motor", "disc"))
            and found["cutout"]["state"], "saved motor, disc or cutout is incomplete")
    return {"stations": stations, "diameter_mm": found["propeller_disc"]["diameter_mm"],
            "interference": [found["interference"][key] for key in ("motor", "disc")],
            "cutout": found["cutout"]["state"]}


def plotted(read, descriptor, run):
    case, key = descriptor["case_id"], descriptor["evidence_id"]
    plot = descriptor["plot"]
    page, rows = paginate(read, "get_spanwise_data", run, "rows", case_id=case, evidence_id=key)
    image = read("get_plot", case_id=case, plot_id=key)
    require(image["run_id"] == run and image["case_id"] == case and image["plot_id"] == key
            and image["source_rows"] == len(rows) and image["format"] == "image/png"
            and image["x"] == plot["x"] and image["y"] == plot["y"]
            and all(image["units"][field] == page["columns"][field] for field in (plot["x"], plot["y"]))
            and b64decode(image["image_base64"], validate=True).startswith(b"\x89PNG\r\n\x1a\n"),
            "installed plot is not bound to the source series, row count and units")
    return {"descriptor": descriptor, "rows": rows, "columns": page["columns"], "image": image}


def raw_command(read, saved, case):
    entry = saved["evidence_index"].get(case)
    if entry is None:
        return None
    attempts = entry["attempts"]
    if not attempts:
        return None
    attempt_id = max(attempts, key=int)
    expected = attempts[attempt_id]["native"]["commands.txt"]
    raw = read("get_raw_solver_output", case_id=case, artifact_id=f"{attempt_id}:commands.txt",
               offset=0, length=65536)
    data = b64decode(raw["data"], validate=True)
    require(raw["run_id"] == saved["run_id"] and raw["case_id"] == case
            and raw["artifact_id"] == f"{attempt_id}:commands.txt" and raw["next_offset"] is None
            and raw["stored_bytes"] == len(data) and digest(data) == expected,
            "saved raw command differs from its owning attempt")
    return {"attempt_id": attempt_id, "sha256": expected, "bytes": len(data)}


def collect(read, saved, trace):
    run = saved["run_id"]
    evaluation = read("get_evaluation")
    require(all(evaluation[key] == saved[key] for key in
                ("run_id", "revision", "engine", "status", "configuration", "plan_fingerprint", "cases")),
            "fresh read-only service resolved a different stock evaluation")
    first, cases = paginate(read, "list_results", run, "cases", cursor_key="cases", section="cases")
    scopes = {label: paginate(read, "list_results", run, label, cursor_key=label, section=label)[1]
              for label in ("series", "warnings", "gaps")}
    named = named_catalog(cases)
    require(named.keys() == named_catalog(saved["cases"]).keys(), "saved reader changed the complete role roster")
    geometry = read("get_design_geometry")
    installation = installation_evidence(geometry, saved)
    stability = read("get_mission_stability")
    require(stability["run_id"] == run and stability["owner_verified"] and stability["run_id_verified"]
            and stability["cruise_stability"] == first["summary"]["cruise_stability"],
            "stability reader does not match the saved inventory")
    role_ids, governors = tool_slots(saved)
    for name in ("W6", "W12"):
        require(governors[name] == (stability["cruise_stability"][name].get("governing") or {}).get("case_id"),
                "cruise governor differs from the bound stability reader")
    points = {key: read("get_operating_point", case_id=key) for key in role_ids}
    for key, point in points.items():
        case = point["case"]
        require(point["run"]["run_id"] == run and case["case_id"] == key and case.get("dense_binding") != "mismatch"
                and case["observation_verified"] is not False, "fresh operating-point read is misbound")
    raw = {key: raw_command(read, saved, key) for key in dict.fromkeys(SEEDS + SIGNED + (CRUISE,))}
    require(raw[CRUISE], "registered cruise sample has no native attempt")

    low = read("get_solver_diagnostics", case_id=VSM)["diagnostics"]["low_speed"]
    require(low["physical_stall"] == "unresolved" and low["case_id"] == VSM, "saved VSM diagnosis asserted installed stall")
    flow = stability["flow5"]
    phases = flow["phases"]
    logical = named_catalog(saved["cases"])
    require(set(phases) == {"cruise", "climb"} and flow["diagnostic_only"] is True, "Flow5 phase evidence is incomplete")
    for key in FLOWS:
        phase = key.removeprefix("flow5.")
        item = phases[phase]
        if saved["revision"] == "b06":
            require(logical[key]["support"] == "excluded" and named[key]["status"] == "excluded" and item["status"] != "compared"
                    and "contour" in (named[key].get("reason") or "").lower(),
                    "B06 lost the explicit Flow5 contour exclusion")
        elif item["status"] == "compared":
            require(item["binding_verified"] is True and item["selected"]["case_id"] in named,
                    "B19 comparison lost its owning selected case")
        else:
            require(logical[key]["support"] in {"excluded", "unresolved", "missing"} and item["warnings"],
                    "B19 uncovered Flow5 phase lacks an explicit disposition")

    series = scopes["series"]
    cruise = next((row for row in series if row["case_id"] == CRUISE
                   and row["evidence_id"].endswith(":native-strips")), None)
    sweep = next((row for row in series if row["case_id"] == VSM and row["quantity"] == "vsm-lift-curve"), None)
    require(cruise is not None and sweep is not None, "required cruise strip or VSM curve series is missing")
    charts = {"cruise": plotted(read, cruise, run), "sweep": plotted(read, sweep, run)}
    for phase, item in phases.items():
        if item["status"] == "compared":
            flow_series = next((row for row in series if row["evidence_id"] == f"flow5.{phase}.projected_strips"), None)
            require(flow_series is not None and flow_series["case_id"] == item["selected"]["case_id"]
                    and flow_series["diagnostic_only"] is True, "bound Flow5 comparison lost its source-linked span plot")
            charts[f"flow5-{phase}"] = plotted(read, flow_series, run)
    require(charts["cruise"]["image"]["rows_plotted"] > 0
            and charts["sweep"]["image"]["source_rows"] == 9
            and charts["sweep"]["image"]["rows_plotted"] == low["counts"]["supported_states"],
            "plot support differs from the saved samples")
    return {"points": points, "raw_commands": raw, "governors": governors, "installation": installation,
            "geometry": geometry, "charts": charts, "vsm": low, "flow5": flow, "trace": trace,
            "warnings": scopes["warnings"], "catalog_counts": {name: len(rows) for name, rows in scopes.items()}}


def ui_source(repository, git):
    def call(*args):
        return subprocess.run([git, "--no-replace-objects", "-C", str(repository), *args],
                              check=True, capture_output=True).stdout

    require(call("rev-parse", f"{UI_REV}^{{commit}}").decode().strip() == UI_REV,
            "approved Plane UI revision is missing")
    members = {}
    for record in call("ls-tree", "-rz", UI_REV, "--", "plane_ui").split(b"\0"):
        if not record:
            continue
        metadata, name = record.split(b"\t", 1)
        mode, kind, sha = metadata.decode().split()
        relative = name.decode()
        parts = relative.split("/")
        require(mode in {"100644", "100755"} and kind == "blob" and len(parts) >= 2 and parts[0] == "plane_ui"
                and not {"", ".", ".."}.intersection(parts) and relative not in members
                and re.fullmatch(r"[a-f0-9]{40}", sha), "approved UI package has an unexpected source member")
        members[relative] = sha
    require({"plane_ui/__init__.py", "plane_ui/optimizer_results.py",
             "plane_ui/static/optimizer/evidence.js"} <= members.keys(), "approved Git tree lacks required UI sources")
    return members


def deployed_ui_root(deployment):
    importer = Path(deployment["plane_ui_importer"]["path"])
    require(importer.is_absolute() and importer.parts[-2:] == ("plane_ui", "optimizer_results.py")
            and importer.resolve(strict=True) == importer and importer.is_file(),
            "registered importer must be the canonical deployed Plane UI package file")
    return importer.parent.parent


def deployed_members(root, members):
    package = root / "plane_ui"
    expected_dirs = {path for name in members for path in Path(name).parents}
    seen = set()
    total = 0
    for path in package.rglob("*"):
        relative = path.relative_to(root)
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            require(relative in expected_dirs, "deployed UI contains an unreviewed package directory")
            continue
        name = relative.as_posix()
        require(stat.S_ISREG(info.st_mode) and name in members,
                "deployed UI contains a linked or unreviewed package file")
        total += info.st_size
        require(total <= BYTES, "deployed UI package exceeds its verification bound")
        with path.open("rb") as stream:
            raw = stream.read(info.st_size + 1)
        require(len(raw) == info.st_size and git_blob(raw) == members[name],
                "deployed UI package bytes differ from the approved raw Git blob")
        seen.add(name)
    require(seen == members.keys(), "deployed UI package omits a reviewed source file")


def git_blob(raw):
    return sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()


def build_members(build, members):
    require(is_zipfile(build), "sealed UI build must contain the actual package as a ZIP or wheel")
    with ZipFile(build) as archive:
        reviewed = set()
        total = 0
        for member in archive.infolist():
            name = member.filename
            if not name.startswith("plane_ui/") or member.is_dir():
                continue
            kind = stat.S_IFMT(member.external_attr >> 16)
            total += member.file_size
            require(name in members and name not in reviewed and kind in {0, stat.S_IFREG} and total <= BYTES,
                    "sealed UI build contains an unsafe, unreviewed or duplicate package member")
            with archive.open(member) as stream:
                require(git_blob(stream.read(member.file_size + 1)) == members[name],
                        "sealed UI build payload differs from the verified package")
            reviewed.add(name)
        require(reviewed == members.keys(), "sealed UI build omits a verified package member")


def deployment_pins(deployment, ui, members, driver):
    require(deployment["plane_ui_revision"] == UI_REV, "registered Plane UI revision differs")
    observed = {}
    for name in BUILD_ARTIFACTS:
        pin = deployment[name]
        source = Path(pin["path"])
        require(source.is_absolute() and hash_file(source.resolve(strict=True)) == pin["sha256"],
                "registered UI build, importer or driver bytes changed")
        observed[name] = pin["sha256"]
    require(ui == deployed_ui_root(deployment) and hash_file(driver) == observed["plane_ui_driver"],
            "loaded UI importer or driver differs from its registered artifact")
    deployed_members(ui, members)
    build_members(Path(deployment["plane_ui_build"]["path"]), members)
    return observed


def package_hash(root):
    entries = {}
    for path in root.rglob("*"):
        if "__pycache__" in path.relative_to(root).parts:
            continue
        require(not path.is_symlink(), "readback dependency has linked payload")
        if path.is_file() and path.suffix != ".pyc":
            entries[path.relative_to(root).as_posix()] = hash_file(path)
    require(entries, "readback dependency package inventory is empty")
    return digest(encode(entries))


def package_origin(name, spec, expected):
    require(spec is not None and spec.origin is not None and Path(spec.origin).absolute() == expected
            and expected.resolve(strict=True) == expected and expected.is_file()
            and list(spec.submodule_search_locations or ()) == [str(expected.parent)],
            f"unexpected {name} package origin")


def loaded_origin(module, expected):
    require(getattr(module, "__file__", None) == str(expected)
            and module.__spec__.origin == str(expected), "loaded readback module has an unexpected origin")


def runtime_pins(runtime, ui_sources, deployment):
    require(set(runtime) == RUNTIME_FIELDS and runtime["schema"] == RUNTIME, "unreviewed UI readback runtime")
    python = Path(sys.executable).resolve(strict=True)
    chromium = Path(runtime["chromium"])
    require(chromium.is_absolute() and hash_file(python) == runtime["python_sha256"] == deployment["python"]["sha256"]
            and importlib.metadata.version("playwright") == runtime["playwright_version"]
            and hash_file(chromium) == runtime["chromium_sha256"], "installed UI runtime differs from the sealed pins")
    require(not any(Path(entry).resolve().is_relative_to(root) for entry in sys.path for root in ui_sources),
            "UI source repository or deployed package is exposed as an import search root")
    origins = {}
    for name in ("cfd", "playwright"):
        expected = Path(runtime[f"{name}_origin"])
        require(expected.is_absolute() and expected.name == "__init__.py" and expected.parent.name == name
                and not any(expected.is_relative_to(root) for root in ui_sources) and name not in sys.modules,
                "unverified dependency package is already loaded or shadows the sealed runtime")
        package_origin(name, importlib.util.find_spec(name), expected)
        require(package_hash(expected.parent) == runtime[f"{name}_package_sha256"],
                "installed UI runtime package differs from its sealed inventory")
        origins[name] = expected
    return chromium, origins


def load_ui(ui, origins):
    require(not any(name == "plane_ui" or name.startswith("plane_ui.") for name in sys.modules),
            "Plane UI was imported before source verification")
    for name, children in {"cfd": ("server", "studies"), "playwright": ("sync_api",)}.items():
        origin = origins[name]
        package = importlib.import_module(name)
        loaded_origin(package, origin)
        package_origin(name, package.__spec__, origin)
        require(list(package.__path__) == [str(origin.parent)], "loaded dependency package search path differs")
        for child in children:
            submodule = importlib.import_module(f"{name}.{child}")
            actual = Path(submodule.__file__)
            require(actual in {origin.parent / f"{child}.py", origin.parent / child / "__init__.py"}
                    and actual.resolve(strict=True) == actual, "loaded dependency submodule is outside its sealed package")
            loaded_origin(submodule, actual)

    origin = ui / "plane_ui" / "__init__.py"
    spec = importlib.util.spec_from_file_location("plane_ui", origin, submodule_search_locations=[str(origin.parent)])
    package_origin("plane_ui", spec, origin)
    module = importlib.util.module_from_spec(spec)
    sys.modules["plane_ui"] = module
    try:
        spec.loader.exec_module(module)
        loaded_origin(module, origin)
        require(list(module.__path__) == [str(origin.parent)], "loaded Plane UI package search path differs")
        importer = importlib.import_module("plane_ui.optimizer_results")
        loaded_origin(importer, origin.parent / "optimizer_results.py")
        return importer.import_results
    except BaseException:
        for name in [name for name in sys.modules if name == "plane_ui" or name.startswith("plane_ui.")]:
            del sys.modules[name]
        raise


def bridge_checks(data, run, original, evidence):
    from plane_ui.optimizer import OptimizerStore
    from plane_ui.optimizer_results import read_result

    store = OptimizerStore(data)
    study, = store.studies(FW1)
    target, = study["runs"]
    require(study["id"] == STUDY and target["id"] == run, "Plane UI importer exposed another run")
    root = store.root / FW1 / STUDY

    def copied(action, **options):
        require(action in BRIDGE_ACTIONS, "unsupported UI bridge read")
        return read_result(root, study, target, action, "?" + urlencode(options))

    require(copied("get_design_geometry") == evidence["geometry"], "imported UI changed the saved geometry")
    for key, point in evidence["points"].items():
        require(copied("get_operating_point", case_id=key) == point, "imported UI changed an operating point")
    for chart in evidence["charts"].values():
        row = chart["descriptor"]
        page, rows = paginate(copied, "get_spanwise_data", run, "rows",
                              case_id=row["case_id"], evidence_id=row["evidence_id"])
        require(rows == chart["rows"] and page["columns"] == chart["columns"], "imported UI changed source plot rows")
    for name in ("warnings", "gaps"):
        _, rows = paginate(copied, "list_results", run, name, cursor_key=name, section=name)
        require(rows == original[name], "imported UI changed warnings or evidence gaps")
    return {"operating_points": len(evidence["points"]), "plot_sources": len(evidence["charts"]),
            "warnings": len(original["warnings"]), "gaps": len(original["gaps"]), "geometry": True}


@contextmanager
def read_only_ui_server(data):
    from cfd.studies import Studies
    from plane_ui import server as ui_server

    backend = ui_server._backend()
    handler = backend.Window
    owner_thread = get_ident()

    class SavedReadOnly(handler):
        def dispatch(self, method):
            if method != "GET":
                return self.respond(405, {"error": "Saved readback accepts GET only."})
            return super().dispatch(method)

    # This process may start Playwright, but a request handler may not start work.
    def guard(event, args):
        if get_ident() != owner_thread:
            no_spawn(event, args)

    sys.addaudithook(guard)
    backend.Window = SavedReadOnly
    try:
        with ui_server.serve(Studies(data), 0) as server:
            require(server.server_address[0] in {"localhost", "127.0.0.1", "::1"}, "UI server is not bound to loopback")
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                yield server.server_port
            finally:
                server.shutdown()
                worker.join(timeout=10)
                require(not worker.is_alive(), "local read-only UI server did not exit")
    finally:
        backend.Window = handler


def field_text(panel, name, expect):
    key = panel.locator("dt", has_text=re.compile(f"^{re.escape(name)}$", re.I)).first
    expect(key).to_be_visible()
    return key.locator("xpath=following-sibling::dd[1]").inner_text()


def installation_browser(panel, found, expect):
    expect(panel.get_by_text("Installation · W9 open", exact=True)).to_be_visible()
    expect(panel.get_by_text(re.compile(r"15 mm post-cut disc clearance"))).to_be_visible()
    expect(panel.get_by_role("heading", name=re.compile(r"^Uncut planform"))).to_be_visible()
    for label, expected in found["stations"].items():
        rendered = [float(value) for value in field_text(panel, label, expect).split(", ")]
        require(len(rendered) == len(expected)
                and all(math.isclose(a, b, rel_tol=0, abs_tol=1e-12) for a, b in zip(rendered, expected)),
                "browser motor, thrust or disc station differs from the saved coordinates")
    require(math.isclose(float(field_text(panel, "disc diameter mm", expect)), found["diameter_mm"],
                         rel_tol=0, abs_tol=1e-12), "browser disc diameter differs from the saved geometry")
    for label in set(found["interference"] + [found["cutout"]]):
        expect(panel.get_by_text(label, exact=True).first).to_be_visible()


def downloaded(page, button):
    with page.expect_download() as waiting:
        button.click()
    file = Path(waiting.value.path())
    require(file.is_file() and file.stat().st_size <= BYTES, "browser export is missing or oversized")
    return decode(file.read_bytes())


def plot_export(page, panel, chart, run, expect):
    descriptor = chart["descriptor"]
    key, case = descriptor["evidence_id"], descriptor["case_id"]
    series = panel.locator("p.ev-key").filter(has_text=re.compile(f"^{re.escape(key)}$"))
    expect(series).to_be_visible()
    data = downloaded(page, series.locator("xpath=preceding-sibling::*[1]").get_by_role("button", name="Export JSON"))
    actual_series = data["series"]
    require(data["run"]["run_id"] == run and actual_series["case_id"] == case and actual_series["evidence_id"] == key
            and data["rows"] == chart["rows"], "browser export differs from verified saved plot rows")
    for axis in ("x", "y"):
        field = descriptor["plot"][axis]
        require(data["chart"][axis]["field"] == field and data["chart"][axis]["units"] == chart["columns"][field],
                "rendered plot axis or units differ from source")
    expect(panel.locator(".ev-chart").first).to_be_visible()
    return {"case_id": case, "evidence_id": key, "rows": len(data["rows"]),
            "rows_sha256": digest(encode(data["rows"])), "chart": data["chart"]}


def browser_checks(data, output, run, evidence, chromium):
    from playwright.sync_api import expect, sync_playwright

    with read_only_ui_server(data) as port, sync_playwright() as client:
        with client.chromium.launch(executable_path=str(chromium), args=["--disable-gpu"]) as browser:
            context = browser.new_context(viewport={"width": 1366, "height": 860}, accept_downloads=True,
                                          service_workers="block")
            faults = []

            def network(route):
                address = urlsplit(route.request.url)
                if address.scheme == "blob":
                    address = urlsplit(address.path)
                if address.scheme != "http" or address.netloc != f"127.0.0.1:{port}" or route.request.method != "GET":
                    faults.append("request outside local GET-only UI")
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", network)
            page = context.new_page()
            page.set_default_timeout(15000)
            page.on("pageerror", lambda _: faults.append("browser page error"))
            page.on("response", lambda response: faults.append("saved evidence HTTP error")
                    if "/evidence/" in response.url and response.status >= 400 else None)
            panel = page.locator("#saved-evidence")
            nav = panel.locator("nav")
            first_case = evidence["charts"]["cruise"]["descriptor"]["case_id"]
            query = urlencode({"aircraft": FW1, "study": STUDY, "run": run, "case": first_case, "view": "overview"})
            page.goto(f"http://127.0.0.1:{port}/#results?{query}")
            expect(panel.get_by_label("Revision / saved run")).to_have_value(run)
            installation_browser(panel, evidence["installation"], expect)
            expect(panel.get_by_role("heading", name=re.compile(r"^Indexed evidence gaps · \d+$"))).to_be_visible()
            page.screenshot(path=output / "overview.png")

            def view(title):
                nav.get_by_text(title, exact=True).click()
                expect(panel.get_by_role("heading", name=title, exact=True)).to_be_visible()

            def select(case):
                panel.get_by_label("Operating case").select_option(case)
                expect(panel.get_by_label("Operating case")).to_have_value(case)

            checked_roles = []
            view("Balance & controls")
            for key, point in evidence["points"].items():
                select(key)
                prefix = re.compile(rf"^{re.escape(run)} · {re.escape(point['run']['revision'])} · {re.escape(key)} · ")
                expect(panel.get_by_text(prefix).first).to_be_visible()
                toolbar = panel.locator(".ev-bar").filter(has=panel.get_by_text("Operating point", exact=True))
                exported = downloaded(page, toolbar.get_by_role("button", name="Export JSON"))
                require(exported == point, "browser operating-point export differs from fresh saved read")
                checked_roles.append(key)
            grid = [key for key in evidence["trace"]["complete_sources"] if ".grid." in key]
            expect(panel.get_by_role("heading", name=re.compile(rf"^{len(grid)} station cases"))).to_be_visible()
            for key in grid:
                expect(panel.get_by_role("button", name=key, exact=True)).to_be_visible()
            page.screenshot(path=output / "balance.png")

            view("Cruise stability")
            for name in ("W6", "W12"):
                key = evidence["governors"][name]
                if key:
                    expect(panel.get_by_role("button", name=key, exact=True).first).to_be_visible()
                    expect(panel.locator("summary", has_text=re.compile(rf"^{name} · Governing conditions")).first).to_be_visible()
            page.screenshot(path=output / "stability.png")

            view("Wing loading")
            loading_plots = {}
            for name, chart in evidence["charts"].items():
                if name == "sweep":
                    continue
                case_id, evidence_id = (chart["descriptor"][key] for key in ("case_id", "evidence_id"))
                select(case_id)
                series_picker = panel.get_by_label("Solver / series")
                expect(series_picker.locator(f'option[value="{evidence_id}"]')).to_be_attached()
                if series_picker.input_value() != evidence_id:
                    series_picker.select_option(evidence_id)
                loading_plots[name] = plot_export(page, panel, chart, run, expect)
                if name == "cruise":
                    expect(panel.get_by_label("Station probe")).to_be_visible()
                    page.screenshot(path=output / "loading.png")

            view("Low speed")
            select(VSM)
            sweep_plot = plot_export(page, panel, evidence["charts"]["sweep"], run, expect)
            expect(panel.get_by_text("Modeled events and supporting brackets", exact=True)).to_be_visible()
            page.screenshot(path=output / "low-speed.png")

            view("flow5 check")
            expect(panel.get_by_text("Diagnostic comparison only. Excluded from the reported drag sum.", exact=True)).to_be_visible()
            for phase, saved in evidence["flow5"]["phases"].items():
                label = re.compile(rf"^{re.escape(phase)} · {re.escape(saved['status'])}$", re.I)
                expect(panel.locator("summary", has_text=label).first).to_be_visible()
            for warning in evidence["warnings"]:
                if warning.get("criterion") == "flow5":
                    expect(panel.locator(".ev-flag").filter(has_text=warning["case_id"]).first).to_be_visible()
            page.screenshot(path=output / "flow5.png")
            require(not faults, "browser readback encountered a page or network fault")
            context.close()
    return {"operating_point_exports": checked_roles, "cg_grid_rows": grid,
            "stability_governors": {key: evidence["governors"][key] for key in ("W6", "W12")},
            "plots": {**loading_plots, "vsm": sweep_plot}, "installation": True,
            "flow5_dispositions": {phase: row["status"] for phase, row in evidence["flow5"]["phases"].items()}}


def mount_check(root, tree, output):
    helper = Path(__file__).with_name("verify_tree.py")
    spec = importlib.util.spec_from_file_location("_stock_verify_tree", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require(module.mount_binding(root) == tree["mount"] and output.parent.stat().st_dev == root.stat().st_dev,
            "readback destination differs from the privately verified ext4 filesystem")


def write_new(path, data):
    with path.open("xb") as stream:
        stream.write(encode(data))


def private_output(output, protected):
    parent = output.parent
    require(output.is_absolute() and output.resolve() == output and not output.exists()
            and parent.resolve(strict=True) == parent, "readback output must be a fresh canonical path")
    info = parent.stat()
    require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700 and info.st_uid == os.geteuid(),
            "readback output parent must be an owned 0700 directory")
    for path in protected:
        require(not parent.is_relative_to(path) and not path.is_relative_to(parent),
                "private output parent overlaps an admitted source or runtime")


def run(args):
    require(sys.platform == "linux" and sys.flags.isolated and sys.dont_write_bytecode,
            "use the approved Linux interpreter in isolated no-bytecode mode")
    root, arm, capture, repository, output = (path.absolute() for path in
                                             (args.run, args.arm_root, args.capture, args.ui_source, args.output))
    require(all(path.resolve(strict=True) == path and path.is_dir() for path in (root, arm, capture, repository)),
            "readback needs canonical source directories")
    expected, saved, wire, tree, deployment, seals = receipt_sources(
        root, arm, capture, args.capture_sha256, args.tree_receipt, args.tree_sha256)
    ui = deployed_ui_root(deployment)
    runtime = canonical_value(bound_file(args.runtime, args.runtime_sha256))
    require(set(runtime) == RUNTIME_FIELDS and runtime["schema"] == RUNTIME, "unreviewed UI readback runtime")
    protected = [arm, capture, repository, ui, Path(deployment["plane_ui_build"]["path"]).resolve(strict=True),
                 args.tree_receipt.resolve(strict=True), args.runtime.resolve(strict=True).parent,
                 Path(sys.prefix).resolve(strict=True), Path(runtime["chromium"]).resolve(strict=True).parent]
    for name in ("cfd", "playwright"):
        protected.append(Path(runtime[f"{name}_origin"]).resolve(strict=True).parent.parent)
    private_output(output, protected)
    mount_check(root, tree, output)
    output.mkdir(mode=0o700)
    sys.pycache_prefix = str(output / "unused-bytecode")
    mark = monotonic_ns()
    trace = progress_evidence(saved, wire)
    chromium, origins = runtime_pins(runtime, (repository, ui), deployment)
    members = ui_source(repository, args.git)
    manifest = digest(encode(members))
    ui_artifacts = deployment_pins(deployment, ui, members, Path(__file__).resolve())
    check_model(expected["model_sha256"])
    import_results = load_ui(ui, origins)

    with fresh_adapter(root, expected, output / "adapter.stderr") as read:
        evidence = collect(read, saved, trace)
        original = {"warnings": evidence["warnings"],
                    "gaps": paginate(read, "list_results", saved["run_id"], "gaps",
                                     cursor_key="gaps", section="gaps")[1]}
    write_new(output / "adapter.json", evidence)
    adapter_ns = monotonic_ns() - mark

    data = output / "ui-store"
    imported = monotonic_ns()
    require(import_results(root.parent.parent, data, STUDY, [saved["run_id"]]) == 1,
            "real Plane UI importer did not register the one approved run")
    bridge = bridge_checks(data, saved["run_id"], original, evidence)
    bridge_ns = monotonic_ns() - imported
    write_new(output / "bridge.json", {"plane_ui_revision": UI_REV, "elapsed_ns": bridge_ns, "checks": bridge})
    browser_started = monotonic_ns()
    rendered = browser_checks(data, output, saved["run_id"], evidence, chromium)
    browser_ns = monotonic_ns() - browser_started

    bound_file(root / "result.json", expected["result_sha256"])
    check_model(expected["model_sha256"])
    screenshots = {name: hash_file(output / f"{name}.png")
                   for name in ("overview", "balance", "stability", "loading", "low-speed", "flow5")}
    write_new(output / "readback.json", {
        "schema": SCHEMA, "run_id": saved["run_id"], "wing": saved["revision"],
        "configuration": saved["configuration"], "result_sha256": expected["result_sha256"],
        "tree_receipt_sha256": args.tree_sha256, "controller_capture_sha256": args.capture_sha256, **seals,
        "plane_ui_revision": UI_REV, "plane_ui_package_manifest_sha256": manifest, "plane_ui_artifacts": ui_artifacts,
        "runtime_sha256": args.runtime_sha256, "verified_runtime_origins": {name: str(path) for name, path in origins.items()},
        "independent_cleanup_receipt_required": True,
        "adapter": {"path": "adapter.json", "contains_cg_retraction": True},
        "bridge": bridge, "browser": rendered, "screenshots_sha256": screenshots, "offline_elapsed_ns": {"adapter_and_bindings": adapter_ns,
                                                                     "import_and_bridge": bridge_ns, "browser": browser_ns},
    })
    write_new(output / "public.json", {
        "schema": "fw-m7-stock-ui-public-v1", "wing": saved["revision"], "configuration": saved["configuration"]["id"],
        "independent_cleanup_receipt_required": True,
        "adapter": {"operating_points": len(evidence["points"]), "cg_retraction": True,
                    "complete_grid_roles": trace["grid"], "complete_cruise_roles": trace["cruise"],
                    "vsm_supported_states": evidence["vsm"]["counts"]["supported_states"]},
        "bridge": bridge,
        "browser": {"exported_roles": rendered["operating_point_exports"],
                    "grid_rows": len(rendered["cg_grid_rows"]), "stability_governors": rendered["stability_governors"],
                    "plots": {label: {field: item[field] for field in ("case_id", "evidence_id", "rows")}
                              for label, item in rendered["plots"].items()},
                    "flow5_dispositions": rendered["flow5_dispositions"], "uncut_w9_installation": True},
    })
    return output


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "_reader":
        require(len(args) == 4, "invalid private adapter arguments")
        adapter_mode(Path(args[1]), args[2], args[3])
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--arm-root", type=Path, required=True)
    parser.add_argument("--capture-sha256", required=True)
    parser.add_argument("--tree-receipt", type=Path, required=True)
    parser.add_argument("--tree-sha256", required=True)
    parser.add_argument("--ui-source", type=Path, required=True,
                        help="canonical Git repository supplying the pinned raw Plane UI object tree")
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--runtime-sha256", required=True)
    parser.add_argument("--git", default="git")
    try:
        run(parser.parse_args(args))
    except CheckError as error:
        parser.exit(2, f"Stock Plane UI readback failed: {error}.\n")
    except Exception as error:
        parser.exit(2, f"Stock Plane UI readback failed ({type(error).__name__}); inspect the private partial evidence.\n")
    print("Stock readback checks completed. The independent cleanup receipt is required.")


if __name__ == "__main__":
    main()
