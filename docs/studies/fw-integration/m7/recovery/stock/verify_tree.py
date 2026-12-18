"""Verify an installed stock M7 run after the client's ordinary receipt."""

import argparse
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
from time import monotonic_ns


ENGINE = "fw-successor-routine-v1"
STOCK = {"stock-direct-v1", "stock-direct-v2", "stock-powered-v2", "stock-roll-v2", "stock-reduced-v2"}
EXPECTED = "fw-m7-stock-tree-expected-v1"
RECEIPT = "fw-m7-stock-tree-receipt-v1"
PUBLIC = "fw-m7-stock-tree-public-v1"
IDENTITY = {
    "schema", "run_id", "design_folder", "revision", "configuration", "configuration_fingerprint",
    "plan_fingerprint", "model_sha256", "avl_sha256", "result_sha256", "input_hashes", "snapshot_hashes",
}
PINS = re.compile(r"[0-9a-f]{64}\Z")
RUN = re.compile(r"fw_routine-[0-9a-f]{32}\Z")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
COMPONENT = re.compile(r"[A-Za-z0-9_. -]{1,160}\Z")
CASE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,255}\Z")
ATTEMPT = re.compile(r"[0-9]{1,10}\Z")
FOIL = re.compile(r"airplane\.avl\.af[0-9]+\Z")
RETURNED_AVL = {"airplane.avl", "commands.txt", "totals.txt", "body.txt", "stability.txt",
                "strips.txt", "cpoml.dat", "stdout.txt"}
MAX_OBJECT = 32 * 1024**2
MAX_JSON = 128 * 1024**2


class TreeError(ValueError):
    pass


def check(value, reason):
    if not value:
        raise TreeError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def pin(value):
    check(isinstance(value, str) and PINS.fullmatch(value), "invalid SHA-256 binding")
    return value


def identity(value):
    return digest(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def document(raw):
    def unique(items):
        result = dict(items)
        check(len(result) == len(items), "duplicate JSON member")
        return result

    def invalid(_):
        raise TreeError("nonfinite JSON value")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def mapping(value):
    check(isinstance(value, dict), "expected indexed mapping")
    return value


def list_of(value):
    check(isinstance(value, list), "expected indexed list")
    return value


def relative(value):
    path = PurePosixPath(value)
    check(path.parts and not path.is_absolute() and path.as_posix() == value
          and all(COMPONENT.fullmatch(part) and part not in {".", ".."} for part in path.parts),
          "unsafe relative evidence path")
    return path.parts


def signature(info):
    return [info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def mount_binding(root):
    mounts = {}
    for row in Path("/proc/self/mountinfo").read_text().splitlines():
        first, second = row.split(" - ", 1)
        fields = first.split()
        point = Path(re.sub(r"\\([0-7]{3})", lambda item: chr(int(item[1], 8)), fields[4]))
        mounts[point] = (fields[0], fields[2], second.split()[0])
    check(not any(point != root and point.is_relative_to(root) for point in mounts),
          "nested mount under the saved run")
    nearest = next((point for point in (root, *root.parents) if point in mounts), None)
    check(nearest is not None and mounts[nearest][2] == "ext4", "approved destination is not an ext4 mount")
    return list(mounts[nearest])


def flags(directory=False):
    return (os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOATIME
            | (os.O_DIRECTORY if directory else 0))


@contextmanager
def open_parts(base, parts, *, directory=False):
    fd = os.dup(base)
    try:
        for index, part in enumerate(parts):
            child = os.open(part, flags(directory or index + 1 < len(parts)), dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


@contextmanager
def open_absolute_directory(root):
    # Ancestor dirs may belong to root, so O_NOATIME is only needed below the owned run.
    inherited = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for part in root.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=inherited)
            os.close(inherited)
            inherited = child
        yield inherited
    finally:
        os.close(inherited)


def same(fd, expected):
    check(signature(os.fstat(fd)) == expected, "tree entry changed during verification")


def check_dir(info, device):
    check(stat.S_ISDIR(info.st_mode) and info.st_dev == device and info.st_uid == os.geteuid()
          and info.st_mode & 0o022 == 0,
          "unowned or foreign evidence directory")


def snapshot(run_fd, expected_files, expected_dirs):
    files, directories, seen = {}, {}, set()
    device = os.fstat(run_fd).st_dev

    def record(info, directory):
        if directory:
            check_dir(info, device)
        else:
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_dev == device
                  and info.st_uid == os.geteuid(), "non-regular, aliased or foreign evidence file")
        key = (info.st_dev, info.st_ino)
        check(key not in seen, "aliased tree inode")
        seen.add(key)
        return signature(info)

    def walk(fd, prefix):
        directories[prefix] = record(os.fstat(fd), True)
        with os.scandir(fd) as entries:
            for entry in entries:
                path = f"{prefix}/{entry.name}" if prefix else entry.name
                relative(path)
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    check(path in expected_dirs, "extra evidence directory")
                    with open_parts(fd, (entry.name,), directory=True) as child:
                        same(child, signature(info))
                        walk(child, path)
                else:
                    check(path in expected_files, "extra evidence file")
                    files[path] = record(info, False)
        same(fd, directories[prefix])

    walk(run_fd, "")
    check(files.keys() == expected_files.keys() and directories.keys() == expected_dirs,
          "missing file or directory in saved inventory")
    return files, directories


def read_payload(run_fd, name, stamp=None, *, collect=False, limit=None):
    with open_parts(run_fd, relative(name)) as fd:
        info = os.fstat(fd)
        check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid()
              and info.st_dev == os.fstat(run_fd).st_dev, "non-regular or aliased evidence file")
        expected = signature(info) if stamp is None else stamp
        same(fd, expected)
        check(limit is None or info.st_size <= limit, "saved evidence exceeds its reader byte limit")
        hashing = sha256()
        parts, size = [], 0
        while chunk := os.read(fd, 1024**2):
            size += len(chunk)
            check(size <= info.st_size, "evidence grew while being reopened")
            hashing.update(chunk)
            if collect:
                parts.append(chunk)
        same(fd, expected)
        check(size == info.st_size, "evidence truncated during reopen")
        return hashing.hexdigest(), size, b"".join(parts)


def checked_json(run_fd, name, files, expected, *, limit=MAX_JSON):
    observed, _, raw = read_payload(run_fd, name, files.get(name), collect=True, limit=limit)
    check(observed == pin(expected), "saved byte digest differs from its binding")
    return mapping(document(raw))


def validate_identity(expected, root, saved):
    check(set(expected) == IDENTITY and expected["schema"] == EXPECTED, "invalid sealed expected identity")
    check(RUN.fullmatch(expected["run_id"]) and NAME.fullmatch(expected["design_folder"])
          and NAME.fullmatch(expected["revision"]) and expected["configuration"] in STOCK,
          "expected identity is outside installed stock scope")
    check(root.name == expected["run_id"] and root.parent.name == "runs"
          and root.parent.parent.name == expected["design_folder"], "wrong canonical run destination")
    check(saved["schema"] == "fw-routine-result-v1" and saved["kind"] == "mission" and saved["engine"] == ENGINE
          and saved["status"] == "completed" and saved["parent_run_id"] is None
          and saved.get("investigation") is None and not saved.get("omissions")
          and all(saved[field] == expected[field] for field in ("run_id", "design_folder", "revision")),
          "saved result is outside the expected complete stock screen")
    configuration = {"id": expected["configuration"], "fingerprint": pin(expected["configuration_fingerprint"])}
    preimage = saved["plan_fingerprint_input"]
    bindings = saved["bindings"]
    avl = pin(expected["avl_sha256"])
    input_hashes, snapshot_hashes = (mapping(expected[name]) for name in ("input_hashes", "snapshot_hashes"))
    check(input_hashes and snapshot_hashes and all(pin(value) for value in (*input_hashes.values(), *snapshot_hashes.values())),
          "missing preflight input hash maps")
    design = f"designs/{expected['design_folder']}"
    per_file = {"intent.yaml": f"{design}/intent.yaml", "workbook.xlsx": f"{design}/workbook.xlsx",
                "candidate.json": f"{design}/geometry/{expected['revision']}/candidate.json"}
    check(all(input_hashes.get(key) is not None and input_hashes[key] == snapshot_hashes.get(name)
              for key, name in per_file.items()), "preflight input hashes do not own their frozen snapshot members")
    check(saved["configuration"] == preimage["configuration"] == bindings["configuration"] == configuration
          and saved["plan_fingerprint"] == identity(preimage) == pin(expected["plan_fingerprint"])
          and preimage.get("scheduler", "static-v1") == "static-v1"
          and bindings["engine"] == ENGINE and bindings["revision"] == expected["revision"]
          and bindings["model_sha256"] == pin(expected["model_sha256"])
          and bindings["solver"]["executable_sha256"] == saved["solver_deployment"]["avl"]["sha256"] == avl
          and bindings["input_hashes"] == saved["input_hashes"] == input_hashes
          and bindings["snapshot_hashes"] == snapshot_hashes
          and bindings["mission_sha256"] == identity(saved["mission"]) == preimage["mission_sha256"]
          and bindings["mission_declaration_sha256"] == identity(saved["mission_declaration"]),
          "saved plan or installed binding differs from its sealed identity")
    visible = str(root / "result.json")
    check(saved["result"] == saved["evidence"]["result"] == visible, "saved index points outside its owning result")


def roster(rows):
    output = {}
    for row in list_of(rows):
        key = row["case_id"]
        check(isinstance(key, str) and CASE.fullmatch(key) and key not in output, "invalid or duplicate case identity")
        output[key] = row
    return output


def same_off(left, right):
    def physical(row):
        condition = row["condition"]
        cg = condition["cg_xyz_m"]
        return ([condition["atmosphere"][name] for name in ("pressure_pa", "temperature_k", "density_kg_m3")],
                condition["mass_kg"], condition["mass_case"], condition["speed_m_s"], cg,
                condition.get("native_reference_xyz_m") or cg)
    return left["mode"] == right["mode"] == "off" and physical(left) == physical(right)


def summary(value):
    if isinstance(value, dict):
        return {key: summary(item) for key, item in value.items() if key not in {"strips", "strip_profile", "strip_rows"}}
    if isinstance(value, list):
        return [summary(item) for item in value]
    return value


def compose(saved, result_pin):
    """Compose every owned loose path and cross-check the indexed source graph."""
    expected = {"result.json": pin(result_pin)}
    blobs = mapping(saved["blob_index"])
    trace = mapping(saved["scheduler_evidence"])
    check(set(trace) == {"file", "sha256"} and trace["file"] == "scheduler.json", "wrong scheduler evidence route")
    expected["scheduler.json"] = pin(trace["sha256"])
    for key, name in blobs.items():
        check(name == f"objects/{pin(key)}", "object points outside its digest location")
        expected[name] = key
    snapshot_keys = mapping(saved["bindings"]["snapshot_hashes"])
    check(snapshot_keys, "missing frozen input inventory")
    for name, key in snapshot_keys.items():
        parts = relative(name)
        check((parts[0] == "catalog" and len(parts) == 2)
              or (parts[:2] == ("designs", saved["design_folder"]) and len(parts) >= 3),
              "frozen input is outside its owning design and catalog")
        expected[f"inputs/{name}"] = pin(key)

    cases = roster(saved["cases"])
    planned = roster(saved["plan_fingerprint_input"]["cases"])
    check(list(cases) == list(planned) and "geometry" in cases, "saved case roster differs from its sealed plan")
    saved_mission = saved["mission_result"]
    mission_identity = mapping(saved_mission["identity_data"])
    mission_solver = mapping(mission_identity["solver"])
    bindings = saved["bindings"]
    check(saved_mission["identity"] == identity(mission_identity)
          and mission_identity["run_id"] == saved["run_id"] and mission_identity["mission"] == bindings["mission_sha256"]
          and mission_solver["routine_policy"] == saved["configuration"]["id"]
          and mission_solver.get("optional_policy") == bindings.get("experiment")
          and mission_solver["revision"] == saved["revision"] and mission_solver["input_hashes"] == saved["input_hashes"]
          and mission_solver["model_sha256"] == bindings["model_sha256"]
          and mission_solver["solver"]["executable_sha256"] == bindings["solver"]["executable_sha256"]
          and mission_solver["chordwise_panels"] == 12 and mission_solver["native_session_policy"] == "fresh per state",
          "saved mission identity disagrees with its bound run, model, configuration or executable")
    records = mapping(saved_mission["records"])
    evidence = mapping(saved["evidence_index"])
    ordinary = {key for key, row in cases.items() if row["category"] not in {"geometry", "vsm", "flow5"}}
    check(records.keys() == ordinary and evidence.keys() <= records.keys(), "missing or foreign mission case evidence")
    for key, case in cases.items():
        source_ids = list_of(case["source_ids"])
        dependencies = list_of(case["depends_on"]) + list_of(case.get("direct_recheck_depends_on", []))
        optional_sources = [case[field] for field in ("alias_of", "comparison_seed") if case.get(field) is not None]
        check(all(isinstance(source, str) and source for source in source_ids)
              and all(other in cases for other in dependencies + optional_sources),
              "invalid case source ID or dependency outside the sealed roster")
        check(all(case.get(field) == planned[key].get(field) for field in
                  ("category", "condition", "mode", "operation", "depends_on", "alias_of", "comparison_seed",
                   "direct_recheck_depends_on")),
              "saved case changes its planned condition or dependency")
    for row in list_of(saved["coverage"]):
        sources = list_of(row["source_ids"])
        check(all(key in cases for key in sources)
              and row["case_support"] == {key: cases[key]["support"] for key in sources}, "invalid coverage source")

    for row in list_of(saved.get("gaps", [])):
        check(row["case_id"] in cases, "gap references a foreign case")
    for warning in list_of(saved.get("warnings", [])):
        sources = list_of(warning["source_ids"])
        check(all(key in cases for key in sources)
              and ("diagnostic_case_id" not in warning or warning["diagnostic_case_id"] in cases),
              "warning references a foreign case")
    for investigation in list_of(saved.get("investigations", [])):
        for row in list_of(investigation["cases"]):
            sources = [row["case_id"]] + list_of(row["prerequisites"]) + list_of(row["missing_dependencies"])
            check(all(key in cases for key in sources), "investigation references a foreign case")

    referenced = set()
    def object_ref(key):
        check(pin(key) in blobs, "dangling saved object reference")
        referenced.add(key)

    for key, row in records.items():
        plan = planned[key]
        check(row["id"] == key and row["condition"] == plan["condition"]
              and row["phase"] == plan["category"] and row["mode"] == plan["mode"]
              and all(row.get(field) is None or row[field] in records for field in ("parent", "seed")),
              "sparse mission case condition, phase, mode or prerequisite differs from its planned owner")
        hashes = mapping(row["observation_hashes"])
        check(pin(hashes["summary"]) == identity(summary(row["state"])), "indexed case observation hash differs")
        pin(hashes["full"])
        alias = row.get("shared_from")
        if row["execution"] == "reused":
            source = records.get(alias)
            check(source is not None and alias != key and source["execution"] == "dispatched"
                  and same_off(row, source) and hashes == source["observation_hashes"]
                  and row["state"] == source["state"] and alias == cases[key].get("alias_of")
                  and alias in evidence and key not in evidence,
                  "invalid exact work reuse source")
            continue
        check(alias is None and key in evidence, "missing owning dense case or unexpected reuse source")
        capture = mapping(evidence[key])
        check(set(capture) == {"case", "attempts"}, "unknown saved case artifact layout")
        object_ref(capture["case"])
        attempts = mapping(capture["attempts"])
        counts = row["counts"]
        check(len(attempts) == counts.get("operating_points", 0), "saved attempt roster differs from native operating points")
        for number, attempt in attempts.items():
            check(ATTEMPT.fullmatch(number) and set(attempt) <= {"native", "state", "intermediate_states"},
                  "invalid saved attempt descriptor")
            native = mapping(attempt["native"])
            check({"commands.txt", "airplane.avl"} <= native.keys(), "missing native deck or command reference")
            for name, artifact in native.items():
                check(NAME.fullmatch(name), "unsafe native artifact identifier")
                object_ref(artifact)
            for obj in state_refs(attempt):
                object_ref(obj)

    vsm = mapping(saved["vsm"] or {})
    if vsm.get("blob") is not None:
        object_ref(vsm["blob"])
    elif cases.get("low-speed.vsm", {}).get("support") == "direct":
        raise TreeError("supported VSM result lacks its blob")
    check(not vsm.get("samples"), "unexpected inline VSM samples")
    flow = mapping(saved["flow5"] or {})
    if flow:
        flow_paths(flow, saved_mission, cases, expected)
        if flow.get("worker_sha256") is not None:
            check(pin(flow["worker_sha256"]) == saved["solver_deployment"]["flow5"]["worker"]["sha256"],
                  "Flow5 output differs from the saved worker binding")
    else:
        check(not any(row["category"] == "flow5" and row["support"] == "direct" for row in cases.values()),
              "supported Flow5 result lacks diagnostic data")
    check(referenced == blobs.keys(), "unreferenced object in the saved blob inventory")
    return expected


def state_refs(attempt):
    return ([attempt["state"]] if "state" in attempt else []) + list_of(attempt.get("intermediate_states", []))


def flow_paths(flow, mission, cases, files):
    phases = {"climb", "cruise"}
    selection, comparisons = mapping(flow["selection"]), mapping(flow["comparisons"])
    check(flow["schema"] == "fw-successor-flow5-v1" and flow["mission_identity"] == mission["identity"]
          and comparisons.keys() <= selection.keys() <= phases, "invalid Flow5 ownership or phase")
    records = mission["records"]
    for phase in phases:
        selected_row = mapping(selection.get(phase, {}))
        selected = selected_row.get("selected")
        considered = list_of(selected_row.get("considered_cases", []))
        eligible = list_of(selected_row.get("eligible", []))
        ties = list_of(selected_row.get("ties", []))
        check(all(key in records for key in considered)
              and all(row["case_id"] in considered for row in eligible)
              and all(key in considered for key in ties), "Flow5 selection references a foreign case")
        if selected:
            selected_case = selected["case_id"]
            check(any(row == selected for row in eligible)
                  and records[selected_case]["state"]["state_id"] == selected["state_id"],
                  "Flow5 selection differs from its saved state")
        comparison = comparisons.get(phase)
        if comparison is None:
            check(cases.get(f"flow5.{phase}", {}).get("support") != "direct", "supported Flow5 comparison is absent")
            continue
        check(selected and comparison["case_id"] == selected["case_id"], "Flow5 comparison has no owning selection")
        binding = comparison.get("binding")
        artifacts = mapping(comparison["artifacts"])
        if binding:
            owner = records[selected["case_id"]]
            check(binding["case_id"] == selected["case_id"] and binding["state_id"] == selected["state_id"]
                  and binding["state_sha256"] == owner["observation_hashes"]["full"],
                  "Flow5 comparison mismatches its owning state")
        if comparison["status"] == "compared":
            check(binding and artifacts, "completed Flow5 comparison lacks bound artifacts")
        for name, value in artifacts.items():
            relative(name)
            files[f"flow5/{phase}/{name}"] = pin(value)


def companions(deck):
    # Match the reviewed AFIL/AFILE evidence rule for the fresh stock session.
    lines = [line.partition("!")[0].strip() for line in deck.decode("utf-8").splitlines()]
    names = set()
    for index, line in enumerate(lines):
        token = line.split(maxsplit=1)[0].upper() if line else ""
        if token in {"AFIL", "AFILE"}:
            check(index + 1 < len(lines) and FOIL.fullmatch(lines[index + 1]), "unknown AVL airfoil reference")
            names.add(lines[index + 1])
        check(token not in {"INCLUDE", "BFILE", "BODY", "CFILE"}, "unregistered AVL external input")
    return names


def avl_attempt(event, cases):
    owner = event["case_id"]
    pid, ticks, ordinal = (event[field] for field in ("pid", "start_ticks", "operating_point"))
    check(owner in cases and cases[owner]["category"] not in {"geometry", "vsm", "flow5"}
          and all(type(value) is int and value > 0 for value in (pid, ticks, ordinal))
          and ordinal <= 9_999_999_999 and event["attempt_id"] == f"avl:{pid}:{ticks}"
          and event["work_id"] == owner and type(event["worker_pid"]) is int and event["worker_pid"] > 0,
          "AVL identity does not bind its owner, ordinal and process")
    return owner, ordinal, pid, ticks, event["worker_pid"], pin(event["command_sha256"]), pin(event["lattice_sha256"])


def flow_attempt(event, saved, cases):
    owner, work, selected = (event[key] for key in ("case_id", "work_id", "source_case_id"))
    phase = owner.removeprefix("flow5.")
    step = work.removeprefix(owner + ".")
    pid, points = event["pid"], event["operating_points"]
    check(owner in cases and cases[owner]["category"] == "flow5" and phase in {"cruise", "climb"}
          and work == f"{owner}.{step}" and step in {"bracket", "direct"}
          and type(pid) is int and pid > 0 and type(points) is int and points == (5 if step == "bracket" else 1)
          and event["attempt_id"] == f"flow5:{phase}:{step}:{pid}"
          and selected == saved["flow5"]["comparisons"][phase]["case_id"],
          "Flow5 identity does not bind its phase or selected source")
    return owner, work, selected, pid, points


def native_sources(events, saved):
    """Replay the scheduler-to-public receipt source mapping for this full screen."""
    cases = roster(saved["cases"])
    records = saved["mission_result"]["records"]
    starts, finishes, avl, aliases, estimates = {}, set(), {}, {}, {}
    returned = defaultdict(list)
    for event in events:
        kind = event["event"]
        if kind in {"native_started", "native_finished"}:
            key, method = event["attempt_id"], event["method"]
            check(method in {"avl", "flow5"}, "unexpected native method in installed stock trace")
            details = avl_attempt(event, cases) if method == "avl" else flow_attempt(event, saved, cases)
            if kind == "native_started":
                check(key not in starts, "duplicate native start")
                starts[key] = method, details
                continue
            check(starts.get(key) == (method, details) and key not in finishes,
                  "native finish differs from its started owner, process, ordinal or deck")
            finishes.add(key)
            check(type(event["returncode"]) is int, "native finish lacks process exit evidence")
            if method == "avl":
                owner, ordinal, _, _, _, command, lattice = details
                delivered = event.get("point_returned", False)
                check(type(delivered) is bool and event["status"] == ("returned" if delivered else "unresolved")
                      and (owner, ordinal) not in avl, "invalid or duplicate settled AVL ordinal")
                avl[owner, ordinal] = command, lattice, delivered
            else:
                owner, _, _, _, points = details
                completed = event["operating_points_completed"]
                check(type(completed) is int and 0 <= completed <= points
                      and event["status"] == ("returned" if completed else "failed"),
                      "invalid Flow5 point outcome")
                delivered = completed > 0
            if delivered:
                returned[owner].append(key)
        elif kind == "native_reused":
            owner, source = event["case_id"], event["source_id"]
            check(owner in records and source in records and owner not in aliases
                  and records[owner]["execution"] == "reused" and records[owner]["shared_from"] == source
                  and event["work_id"] == source, "reuse scheduler event disagrees with its producing case")
            aliases[owner] = (source, returned[source][-1:])
        elif kind == "observation" and event.get("observation_kind") == "signed-roll-estimate":
            key, owner = event["observation_id"], event["case_id"]
            check(key not in estimates and owner in records and cases[owner]["category"] == "roll",
                  "invalid signed estimate identity")
            estimates[key] = event, False
        elif kind == "retraction" and event["observation_id"] in estimates:
            key = event["observation_id"]
            original, retracted = estimates[key]
            check(not retracted and event["case_id"] == original["case_id"], "invalid signed estimate retraction")
            estimates[key] = original, True
    check(starts.keys() == finishes, "saved native attempts lack matching start or reap evidence")
    check(aliases.keys() == {key for key, row in records.items() if row["execution"] == "reused"},
          "exact work reuse has no corresponding scheduler event")
    for key, case in cases.items():
        estimate_id = case.get("estimate_observation_id")
        check((estimate_id is None) == (case.get("estimate_run_id") is None), "incomplete estimate receipt binding")
        if estimate_id is not None:
            event, retracted = estimates[estimate_id]
            row = records[key]
            parent = row["parent"]
            check(not retracted and event["case_id"] == key and case["estimate_run_id"] == saved["run_id"]
                  and row["execution"] == "estimate-only" and case["support"] == event["support"] == "estimated"
                  and event["source_ids"] == [parent] and case["depends_on"][0] == parent
                  and event["source_sha256"] == records[parent]["observation_hashes"]["full"],
                  "signed estimate cites a foreign or retracted source")
            expected_sources = [parent]
        elif key in aliases:
            owner, expected_sources = aliases[key]
            check(expected_sources == returned[owner][-1:], "alias predates the producer's last returned attempt")
        else:
            expected_sources = returned[key]
            check(records.get(key, {}).get("execution") != "estimate-only", "estimate-only case lacks its saved observation")
        check(case["source_ids"] == expected_sources, "public source IDs differ from the verified case receipt")
    return avl


def verify_payload_links(run_fd, saved, files, paths):
    trace = checked_json(run_fd, "scheduler.json", files, paths["scheduler.json"])
    check(set(trace) == {"events", "observations"}, "invalid saved scheduler envelope")
    events = list_of(mapping(trace["events"])["native_and_observations"])
    avl = native_sources(events, saved)

    def object_json(key):
        return checked_json(run_fd, f"objects/{key}", files, key, limit=MAX_OBJECT)

    decks = {}
    records = saved["mission_result"]["records"]
    for key, capture in saved["evidence_index"].items():
        owner = records[key]
        dense = object_json(capture["case"])
        check(summary(dense) == owner and identity(dense["state"]) == owner["observation_hashes"]["full"],
              "complete dense case summary does not match its owning observation")
        for number, attempt in capture["attempts"].items():
            ordinal = int(number)
            native = attempt["native"]
            match = avl.pop((key, ordinal), None)
            command, lattice = native["commands.txt"], native["airplane.avl"]
            check(match is not None and match[:2] == (command, lattice),
                  "native artifact differs from its settled owning AVL ordinal or deck")
            if lattice not in decks:
                path = f"objects/{lattice}"
                observed, _, deck = read_payload(run_fd, path, files[path], collect=True, limit=MAX_OBJECT)
                check(observed == lattice, "reopened AVL deck differs from its owning attempt")
                decks[lattice] = companions(deck)
            required_outputs = RETURNED_AVL if match[2] else {"airplane.avl", "commands.txt"}
            check(required_outputs <= native.keys(), "returned native output is missing")
            check(native.keys() - RETURNED_AVL == decks[lattice],
                  "captured AVL airfoil companions differ from the exact lattice references")
            states = state_refs(attempt)
            check(not states or match[2], "unreturned AVL attempt claims state snapshots")
            for obj in states:
                state = object_json(obj)
                avl_state = mapping(state["avl"])
                source = mapping(avl_state["source_sha256"])
                mesh = mapping(avl_state["mesh"]["lattice_sha256"])
                check(type(state["state_id"]) is int and state["state_id"] == ordinal
                      and all(native.get(name) == value for name, value in (source | mesh).items())
                      and mesh.get("airplane.avl") == lattice and source.get("commands.txt") == command,
                      "state snapshot differs from its owning attempt or model")
    check(not avl, "settled AVL ordinal lacks its artifact inventory")
    vsm = saved["vsm"] or {}
    if key := vsm.get("blob"):
        full = object_json(key)
        check(isinstance(full.get("samples"), list) and full["samples"]
              and {field: value for field, value in full.items() if field != "samples"} ==
              {field: value for field, value in vsm.items() if field != "blob"},
              "VSM blob disagrees with its saved diagnostic summary")


def flush_tree(run_fd, runs_fd, design_fd, files, directories, runs_stamp, design_stamp):
    for name, stamp in sorted(files.items()):
        with open_parts(run_fd, relative(name)) as fd:
            same(fd, stamp)
            os.fsync(fd)
            same(fd, stamp)
    subdirs = (name for name in directories if name)
    for name in sorted(subdirs, key=lambda value: (-value.count("/"), value)):
        with open_parts(run_fd, relative(name), directory=True) as fd:
            same(fd, directories[name])
            os.fsync(fd)
            same(fd, directories[name])
    for fd, stamp in ((run_fd, directories[""]), (runs_fd, runs_stamp), (design_fd, design_stamp)):
        same(fd, stamp)
        os.fsync(fd)
        same(fd, stamp)
    return {"files": len(files), "directories_below_run": len(directories) - 1, "run": True, "runs_parent": True,
            "design_parent": True}


def utc():
    return datetime.now(timezone.utc).isoformat()


def inspect_tree(root, expected, *, prior=None):
    """Read an approved immutable tree. Capture flushes, recheck only reads."""
    check(sys.platform == "linux", "post-receipt verification requires Linux")
    check(root.is_absolute() and root.resolve(strict=True) == root, "saved run path must be absolute and unaliased")
    if prior is not None:
        check(prior.get("schema") == RECEIPT and prior.get("mode") == "capture" and prior.get("root") == str(root)
              and prior.get("identity") == expected and prior.get("flushed", {}).get("run") is True
              and prior["flushed"].get("runs_parent") is True and prior["flushed"].get("design_parent") is True,
              "prior receipt is not an exact flushed capture for this run")
    phase_ns = {}
    began = monotonic_ns()
    started_utc = utc()
    mount = mount_binding(root)
    with open_absolute_directory(root.parent.parent) as design_fd:
        with open_parts(design_fd, ("runs",), directory=True) as runs_fd:
            with open_parts(runs_fd, (root.name,), directory=True) as run_fd:
                design_info, runs_info = os.fstat(design_fd), os.fstat(runs_fd)
                device = os.fstat(run_fd).st_dev
                check_dir(design_info, device)
                check_dir(runs_info, device)
                design_stamp, runs_stamp = signature(design_info), signature(runs_info)
                saved = checked_json(run_fd, "result.json", {}, expected["result_sha256"])
                validate_identity(expected, root, saved)
                paths = compose(saved, expected["result_sha256"])
                expected_dirs = {"", "objects"}
                for path in paths:
                    expected_dirs.update(str(parent) for parent in PurePosixPath(path).parents if str(parent) != ".")
                files, directories = snapshot(run_fd, paths, expected_dirs)
                phase_ns["bind_and_inventory"] = monotonic_ns() - began
                inventory = {}
                if prior is None:
                    checkpoint = monotonic_ns()
                    flushed = flush_tree(run_fd, runs_fd, design_fd, files, directories, runs_stamp, design_stamp)
                    phase_ns["flush"] = monotonic_ns() - checkpoint
                else:
                    flushed = None
                checkpoint = monotonic_ns()
                for path, key in sorted(paths.items()):
                    observed, size, _ = read_payload(run_fd, path, files[path],
                                                     limit=MAX_OBJECT if path.startswith("objects/") else None)
                    check(observed == key, "reopened saved-file digest differs")
                    inventory[path] = {"bytes": size, "sha256": observed, "stat": files[path]}
                phase_ns["reopen_and_hash"] = monotonic_ns() - checkpoint
                checkpoint = monotonic_ns()
                verify_payload_links(run_fd, saved, files, paths)
                check(snapshot(run_fd, paths, expected_dirs) == (files, directories),
                      "saved inventory changed during verification")
                with open_absolute_directory(root) as current:
                    same(current, directories[""])
                check(mount_binding(root) == mount, "destination mount changed during verification")
                same(runs_fd, runs_stamp)
                same(design_fd, design_stamp)
                phase_ns["logical_checks_and_final_scan"] = monotonic_ns() - checkpoint
    result = {"schema": RECEIPT, "mode": "recheck" if prior else "capture", "identity": expected,
              "root": str(root), "mount": mount, "directories": directories, "inventory": inventory,
              "flushed": flushed, "started_utc": started_utc, "finished_utc": utc(),
              "phase_elapsed_ns": phase_ns, "elapsed_ns": monotonic_ns() - began}
    if prior is not None:
        check(all(prior[field] == result[field] for field in ("mount", "directories", "inventory")),
              "saved tree no longer matches the immutable prior receipt")
    return result


def public_projection(receipt):
    return {"schema": PUBLIC, "mode": receipt["mode"], "status": "verified",
            "files": len(receipt["inventory"]), "bytes": sum(item["bytes"] for item in receipt["inventory"].values()),
            "directories": len(receipt["directories"]), "post_receipt_flush": receipt["flushed"],
            "offline_phase_elapsed_ns": receipt["phase_elapsed_ns"], "offline_elapsed_ns": receipt["elapsed_ns"]}


def bound(path, expected):
    check(path.resolve(strict=True) == path.absolute(), "sealed input path has an alias")
    fd = os.open(path, flags())
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid()
              and info.st_size <= MAX_JSON, "sealed input must be a bounded owned regular file")
        raw = stream.read(MAX_JSON + 1)
        same(fd, signature(info))
    check(len(raw) == info.st_size and digest(raw) == pin(expected), "sealed input file differs from its supplied digest")
    return mapping(document(raw))


def write_new(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(encode(value))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="mode", required=True)
    for mode, source in (("capture", "expected"), ("recheck", "prior")):
        command = subcommands.add_parser(mode)
        command.add_argument("run", type=Path)
        command.add_argument(f"--{source}", type=Path, required=True)
        command.add_argument(f"--{source}-sha256", required=True)
        command.add_argument("--receipt", type=Path, required=True)
        command.add_argument("--public", type=Path, required=True)
    args = parser.parse_args()
    try:
        check(sys.platform == "linux", "post-receipt verification requires Linux")
        targets = [args.receipt.absolute(), args.public.absolute()]
        check(len(set(targets)) == 2 and all(path.resolve() == path and not path.exists() and not path.is_symlink()
                                             and not path.is_relative_to(args.run) for path in targets),
              "output receipts require fresh paths outside the run")
        if args.mode == "capture":
            receipt = inspect_tree(args.run, bound(args.expected, args.expected_sha256))
        else:
            prior = bound(args.prior, args.prior_sha256)
            receipt = inspect_tree(args.run, prior["identity"], prior=prior)
            receipt["prior_receipt_sha256"] = args.prior_sha256
        write_new(args.receipt, receipt)
        write_new(args.public, public_projection(receipt))
    except TreeError as error:
        parser.exit(2, f"Stock tree verification failed: {error}.\n")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        parser.exit(2, f"Stock tree verification failed ({type(error).__name__}); retain the original evidence.\n")


if __name__ == "__main__":
    main()
