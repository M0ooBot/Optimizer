"""Compare proof-bound, complete installed D1/D2 saves without calling either service."""
import argparse
from io import BytesIO
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from math import copysign, isfinite
from pathlib import Path
import re
import subprocess
import sys
from types import ModuleType


ROOT = Path(__file__).resolve().parents[6]
STUDY = "docs/studies/fw-integration/m7/recovery"
TREE = ("dff9b075663cfed8020e7e8de3652e3a7ba42962", "stock/verify_tree.py",
        "0d75f13402f05d4be1e459e52577ca4a8dabd1bc8a567d56f3581cba6c872ff2")
UI = ("c658e3b23a74e39d192924a181ba5e6a406e0fb5", "stock/ui_readback.py",
      "a98ae85318a10f52b899374064f064e090afb3cacaf1828f941af39a33484113")
HISTORY = ("dfc2aa1bcc943b7ecd5aec059adae9a13cf7f8c2", "checkpoints/historical-sign-continuity.json",
           "d8222ab8a7ab325d24ca139fe58ed9c521223002c5e6738063bf237910883831")
POLICY = "a9cf3ddfd53b094db65d0f715af649589aecbd1a"
CONFIGS = {
    "stock-direct-v1": "e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c",
    "stock-direct-v2": "bdfbb1fcc48a9110496c9a691e1ec54d722d5383b70cfeb9a8be73e0cab82a78",
}
CONTROLLER = "77b5f6d828de687138a4f37643c4a15aa6ce4f636c7ca0af26e9b27a25ee248c"
SUPERVISOR = "43c7c3a2696c88a631ebe6449040b535bbcc2496"
TRUSTED = "trusted-development"
PREFLIGHT_SHA = "82401fc4775f03441bb7371bf11f862b7d92874b572d3d1d7321083965f4d9d4"
CLOSURE_HELPER_SHA = "8400ac2211c4ec59fdc2839ce78163e53a3b1375fb2aeb1d3dbe62047b798dee"
MCP_DRIVER = "27569adb4caa98a6d343da0e02b49989e1fbe8f30caab76f66968b8ef3c31d37"
POSTCHECKS = ("tree-capture", "mcp-reader", "plane-ui", "tree-recheck")
READER_OUTPUT = {"tree-capture": "reader/tree-receipt.json", "tree-recheck": "reader/tree-receipt.json",
                 "mcp-reader": "reader/mcp/mcp-readback.json", "plane-ui": "reader/ui/readback.json"}
WHEEL = "6cee0a6d229fa53dd622e8ee1a36fa5712d4512880e1517378c4f7f307859522"
MODEL = "45db869c8666cc55272638b849597e649f94cb7026b3851e24674ae1b7e7cdb4"
AVL = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
WINGS = {"b06": (159, 17, 17), "b19": (151, 9, 16)}
BODY = ["forward", "right", "down"]
GEOMETRY = ["aft", "right", "up"]
ROLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,255}\Z")
TAG = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_. -]{0,80}\Z")
MISSING = object()
PLAN_FIELDS = ("category", "condition", "mode", "operation", "gap", "depends_on", "alias_of",
               "comparison_seed", "direct_recheck_depends_on", "max_native_invocations", "max_native_operating_points")
PHYSICAL_FIELDS = ("day", "mass_case", "phase", "role", "placement", "speed_m_s", "mass_kg", "cg_xyz_m",
                   "native_reference_xyz_m",
                   "pitch_setting", "pitch_offset_deg", "signed_helix_target", "power_mode")
SUPPORT_FIELDS = ("assessment", "conditional", "conditional_assessment", "evidence_resolved", "worst_status")
BALANCE_LIMITS = {"normal_residual_n": .003, "pitch_residual_nm": .0003, "axial_excess_n": .01}
CLOCKS = ("at_ns", "utc_ns")


class ComparisonError(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise ComparisonError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def public_bytes(report):
    unsafe = re.compile(r"[\\/]|-----BEGIN |fw_routine-|gh[pousr]_[a-z0-9]|"
                        r"\bavl:[0-9]+:[0-9]+\b|[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", re.I)
    slash_units = {"m/s", "1/rad", "1/s"}

    def check(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                require(not unsafe.search(key), "Report contains a private key or identity")
                check(item, (*path, key))
        elif isinstance(value, list):
            for i, item in enumerate(value):
                check(item, (*path, i))
        elif isinstance(value, str) and unsafe.search(value):
            unit_location = len(path) == 5 and path[0] == "roles" and path[2] == "metrics" and path[4] == "unit"
            require(unit_location and value in slash_units, "Report contains a private path or identity")

    check(report, ())
    return encode(report)


def blob(git, pin):
    revision, name, expected = pin
    raw = subprocess.check_output((git, "cat-file", "blob", f"{revision}:{STUDY}/{name}"),
                                  cwd=ROOT, timeout=30, stderr=subprocess.DEVNULL)
    require(digest(raw) == expected, "Pinned public source bytes differ")
    return raw


def helper(git, pin):
    module = ModuleType(Path(pin[1]).stem)
    module.__file__ = str(ROOT / STUDY / pin[1])
    exec(compile(blob(git, pin), module.__file__, "exec"), module.__dict__)
    return module


@lru_cache(maxsize=1)
def closure_reader():
    directory = ROOT / STUDY / "stock"
    source = directory / "supervisor.py"
    preflight = directory / "preflight.py"
    raw = source.read_bytes()
    require(digest(raw) == CLOSURE_HELPER_SHA and digest(preflight.read_bytes()) == PREFLIGHT_SHA,
            "Observer closure helper or its preflight dependency differs from the pinned source")
    review = ModuleType("stock_pinned_observer_closure")
    review.__file__ = str(source)
    exec(compile(raw, review.__file__, "exec"), review.__dict__)
    require(digest(preflight.read_bytes()) == PREFLIGHT_SHA, "Observer closure prerequisite changed during import")
    return review.review_observer_closure


def review_closure(profile, terminal, terminal_sha, closure_sha):
    return closure_reader()(profile, terminal, terminal_sha, closure_sha)


def absolute(value):
    path = Path(value)
    require(path.is_absolute() and path.resolve(strict=True) == path, "Evidence path is not absolute and unaliased")
    return path


def ordered_clocks(*boundaries):
    for key in CLOCKS:
        values = [boundary.get(key) for boundary in boundaries]
        if not all(type(value) is int and value >= 0 for value in values) or values != sorted(values):
            return False
    return True


def supervisor_log_span(ui_tool, path, sealed, role, terminal):
    rows = BytesIO(ui_tool.bound_file(path, sealed["sha256"], sealed["bytes"]))
    stamps = {"child_started": [], "child_exited": [], "pre_spawn": []}
    for raw in rows:
        event = ui_tool.decode(raw)
        kind = event["event"]
        if kind == "resource_sample" and event.get("stage") == role + "_before_child":
            require(event["initial"] is True and event["complete"] is True, "Supervisor pre-spawn sample is incomplete")
            kind = "pre_spawn"
        elif event.get("role") != role or kind not in {"child_started", "child_exited"}:
            continue
        require(kind != "child_exited" or event["exit_code"] == 0, "Supervisor recorded an unsuccessful child exit")
        stamps[kind].append(pick(event, CLOCKS))
    starts, exits, before = stamps["child_started"], stamps["child_exited"], stamps["pre_spawn"]
    require(len(starts) == len(exits) == len(before) == 1 and ordered_clocks(before[0], starts[0], exits[0], terminal),
            "Supervisor lacks one ordered successful child span on both clocks")
    return dict(pre_spawn=before[0], child_exit=exits[0], terminal=pick(terminal, CLOCKS))


def reviewed_phase_terminal(receipt, binding, path, reviewer):
    profile = receipt.get("resource_profile", "strict")
    require(profile in {"strict", TRUSTED}, "Unknown supervisor resource profile")
    if profile == "strict":
        require("closure_sha256" not in binding and "observer" not in receipt
                and receipt.get("independent_closure_required", False) is False
                and "independent_observer" not in receipt["result"]["final_resource_sample"],
                "Strict supervisor receipts cannot carry observer closure evidence")
        return profile, pick(receipt, CLOCKS)
    approved = binding.get("closure_sha256")
    require(isinstance(approved, str) and re.fullmatch(r"[a-f0-9]{64}", approved) is not None
            and receipt.get("independent_closure_required") is True and isinstance(receipt.get("observer"), dict),
            "Trusted supervisor receipt requires an independently approved closure SHA-256")
    closure = reviewer(receipt["observer"], path, binding["sha256"], approved)
    require(closure["status"] == "observed_clear" and closure["terminal_sha256"] == binding["sha256"]
            and ordered_clocks(receipt, closure), "Observer closure does not finalize this supervisor receipt")
    return profile, pick(closure, CLOCKS)


def supervised_binding(tree_tool, ui_tool, binding, kind, registration, capture_sha, *, reviewer=review_closure):
    require(set(binding) in ({"path", "sha256"}, {"path", "sha256", "closure_sha256"}),
            "Unexpected supervisor binding fields")
    path = absolute(binding["path"])
    receipt = tree_tool.bound(path, binding["sha256"])
    result = receipt["result"]
    submit = kind == "submit"
    scope = receipt["scope"]
    require(scope["memory_max_bytes"] == 12_884_901_888 and scope["swap_max_bytes"] == 0
            and scope["cpu_affinity"] == list(range(8)), "Unexpected supervisor resource scope")
    require(path.name == "supervisor-receipt.json" and receipt["schema"] == "fw-m7-stock-supervisor-result-v1"
            and receipt["mode"] == ("submit" if submit else "postcheck")
            and receipt["registration_sha256"] == registration and result["status"] == "completed"
            and result["cleanup_verified"] is True and result["exit_code"] == 0 and result["failure"] is None
            and result["controller_capture_sha256"] == capture_sha and bool(result["final_resource_sample"])
            and type(receipt["at_ns"]) is int and receipt["at_ns"] <= receipt["approved_deadline_ns"]
            and (submit or result["reader_kind"] == kind), "Supervisor did not complete the exact registered phase")
    profile, admitted = reviewed_phase_terminal(receipt, binding, path, reviewer)
    span = supervisor_log_span(ui_tool, path.parent / "supervision.jsonl", receipt["files"]["supervision.jsonl"],
                               "controller" if submit else "postcheck_reader", receipt)
    span.update(resource_profile=profile, admitted=admitted)
    if submit:
        return span, path.parent / "controller", capture_sha
    restriction = receipt["files"]["restriction-proof.json"]
    proof = tree_tool.bound(path.parent / "restriction-proof.json", restriction["sha256"])
    require(result["restriction_proof_sha256"] == restriction["sha256"]
            and proof["schema"] == "fw-m7-stock-postcheck-restriction-v1" and proof["landlock_abi"] >= 3
            and all(proof[k] is True for k in ("prohibited_exec", "prohibited_write", "permitted_scratch_write")),
            "Reader confinement proof is absent or disagrees with its supervisor")
    output = READER_OUTPUT[kind]
    sealed = result["reader_files"][output]
    output_path = absolute(path.parent / output)
    require(output_path.stat().st_size == sealed["bytes"], "Reader artifact length differs from its supervisor")
    return span, output_path, sealed["sha256"]


def supervised_order(spans):
    # Each phase validated its own monotonic and UTC clocks. Monotonic readings from
    # different supervisors cannot prove order across a WSL reboot.
    for earlier, later in (("submit", "tree-capture"), ("tree-capture", "mcp-reader"),
                           ("tree-capture", "plane-ui"), ("mcp-reader", "tree-recheck"), ("plane-ui", "tree-recheck")):
        sealed = spans[earlier]["admitted"].get("utc_ns")
        opening = spans[later]["pre_spawn"].get("utc_ns")
        require(type(sealed) is int and type(opening) is int and 0 <= sealed <= opening,
                "Sealed UTC order disagrees with the required sequence of admitted supervised phases")


def same_tree_capture(tree, recheck, prior_sha):
    return (tree["mode"] == "capture" and recheck["schema"] == tree["schema"]
            and recheck["mode"] == "recheck" and recheck["flushed"] is None
            and recheck.get("prior_receipt_sha256") == prior_sha
            and all(recheck[k] == tree[k] for k in ("identity", "root", "mount", "directories", "inventory"))
            and all(tree["flushed"][key] is True for key in ("run", "runs_parent", "design_parent")))


def check_readback_identities(ui_tool, ui, mcp, common, deployment, controller_artifacts):
    require(ui["schema"] == ui_tool.SCHEMA and all(ui[k] == value for k, value in common.items())
            and ui["independent_cleanup_receipt_required"] is True
            and ui["plane_ui_revision"] == deployment["plane_ui_revision"] == ui_tool.UI_REV,
            "UI proof refers to different evidence")
    require(mcp["schema"] == "fw-m7-stock-mcp-readback-v1" and all(mcp[k] == value for k, value in common.items())
            and mcp["driver_sha256"] == MCP_DRIVER and mcp["model_sha256"] == MODEL
            and mcp["python_sha256"] == deployment["python"]["sha256"]
            and mcp["initialize_sha256"] == controller_artifacts["initialize.json"]["sha256"]
            and mcp["server_tools_sha256"] == controller_artifacts["server-tools.json"]["sha256"]
            and mcp["stdio"]["eof"] is True and mcp["stdio"]["independent_cleanup_receipt_required"] is True
            and mcp["stdio"]["server"]["exit_status"] == 0,
            "MCP proof refers to different evidence, handshake or unclean stdio")


def pinned_arm(tree_tool, ui_tool, spec, wing, configuration):
    require(set(spec) == {"run", "arm", "capture", "capture_sha256", "supervision"}, "Unexpected arm manifest fields")
    run, arm, capture = (absolute(spec[k]) for k in ("run", "arm", "capture"))
    capture_sha = spec["capture_sha256"]
    index = ui_tool.decode(ui_tool.bound_file(capture / "capture-index.json", capture_sha))
    registration = index["registration_sha256"]
    supervision = spec["supervision"]
    require(set(supervision) == {"submit", *POSTCHECKS}, "Exact submission and four postcheck receipts required")
    evidence = {kind: supervised_binding(tree_tool, ui_tool, supervision[kind], kind, registration, capture_sha)
                for kind in ("submit", *POSTCHECKS)}
    supervised_order({kind: item[0] for kind, item in evidence.items()})
    require(evidence["submit"][1] == capture, "Controller capture belongs to a different submission scope")
    _, tree_path, tree_sha = evidence["tree-capture"]
    _, recheck_path, recheck_sha = evidence["tree-recheck"]
    _, mcp_path, mcp_sha = evidence["mcp-reader"]
    _, ui_path, ui_sha = evidence["plane-ui"]
    expected, saved, wire, tree, deployment, seals = ui_tool.receipt_sources(
        run, arm, capture, capture_sha, tree_path, tree_sha)
    completed = index["capture"]
    require(completed["cleanup_verified"] is True and completed["service_status"] == "completed"
            and completed["saved_result_sha256"] == expected["result_sha256"] and not index["unverified_candidates"]
            and completed["saved_run"] == str(run) and completed["failure"] is None and completed["stop_reason"] is None
            and completed["ordinary_commit"] and completed["ordinary_reply"], "Incomplete controller proof")
    require(expected["revision"] == wing and expected["configuration"] == configuration
            and expected["configuration_fingerprint"] == CONFIGS[configuration]
            and expected["avl_sha256"] == AVL and expected["model_sha256"] == MODEL
            and deployment["wheel"]["sha256"] == WHEEL and deployment["controller"]["sha256"] == CONTROLLER
            and deployment["plane_ui_driver"]["sha256"] == UI[2], "Unexpected installed stock identity")
    tree_tool.validate_identity(expected, run, saved)
    observed = tree_tool.bound(recheck_path, recheck_sha)
    require(same_tree_capture(tree, observed, tree_sha), "Tree recheck does not bind the exact flushed receipt")
    paths = tree_tool.compose(saved, expected["result_sha256"])
    require(paths == {key: entry["sha256"] for key, entry in observed["inventory"].items()},
            "Verified inventory differs from the saved artifact graph")
    ui = tree_tool.bound(ui_path, ui_sha)
    mcp = tree_tool.bound(mcp_path, mcp_sha)
    common = dict(run_id=saved["run_id"], wing=wing, configuration=saved["configuration"],
                  result_sha256=expected["result_sha256"], tree_receipt_sha256=tree_sha,
                  controller_capture_sha256=capture_sha, **seals)
    check_readback_identities(ui_tool, ui, mcp, common, deployment, index["artifacts"])
    trace = tree_tool.bound(run / "scheduler.json", paths["scheduler.json"])
    native = tree_tool.native_sources(trace["events"]["native_and_observations"], saved)
    traces = controller_progress(wire, completed, ui_tool.decode)
    submission_span = evidence["submit"][0]
    require(ordered_clocks(submission_span["pre_spawn"], completed["submission"],
                           completed["ordinary_reply"], submission_span["child_exit"]),
            "Controller's ordinary capture falls outside its supervised process on one or both clocks")
    proofs = dict(seals, capture_sha256=capture_sha, tree_sha256=tree_sha, recheck_sha256=recheck_sha,
                  mcp_sha256=mcp_sha, ui_sha256=ui_sha, result_sha256=expected["result_sha256"],
                  scheduler_sha256=paths["scheduler.json"], configuration_fingerprint=expected["configuration_fingerprint"],
                  plan_fingerprint=expected["plan_fingerprint"],
                  supervisor_receipts_sha256={kind: item["sha256"] for kind, item in supervision.items()},
                  supervisor_resource_profiles={kind: item[0]["resource_profile"] for kind, item in evidence.items()},
                  observer_closures_sha256={kind: item["closure_sha256"] for kind, item in supervision.items()
                                            if "closure_sha256" in item})
    return saved, native, traces, proofs


def controller_progress(wire, completed, decode):
    traces = [(frame["at_ns"], decode(frame["message"])) for frame in wire]
    committed = [frame for frame, (_, event) in zip(wire, traces, strict=True) if event["event"] == "committed"]
    require(len(committed) == 1, "Expected one controller commit frame")
    clocks = pick(committed[0], CLOCKS)
    require(clocks == completed["ordinary_commit"] == completed["ordinary_commit_observed"]
            and ordered_clocks(completed["submission"], clocks, completed["ordinary_reply"]),
            "Controller commit, submission or reply clocks differ")
    return traces


def finite(value):
    return type(value) in (float, int) and isfinite(value)


def sign_class(before, after):
    if before == after == 0 and copysign(1, before) != copysign(1, after):
        return "signed_zero_encoding"
    if (before > 0, before < 0) == (after > 0, after < 0):
        return None
    return "crosses_zero" if before and after else "departs_zero" if after else "reaches_zero"


def pick(mapping, keys):
    return {key: mapping[key] for key in keys if key in mapping}


def lookup(mapping, path):
    for part in path:
        if isinstance(mapping, dict) or isinstance(mapping, list) and type(part) is int and 0 <= part < len(mapping):
            mapping = mapping.get(part, MISSING) if isinstance(mapping, dict) else mapping[part]
        else:
            return MISSING
    return mapping


def row_index(rows):
    indexed = {}
    for row in rows:
        key = row["case_id"]
        require(ROLE.fullmatch(key) and key not in indexed, "Duplicate or invalid physical role")
        indexed[key] = row
    return indexed


def safe_label(value):
    return value if isinstance(value, str) and TAG.fullmatch(value) else None


def identity_label(value):
    return digest(encode(value)) if value is not None else None


def sources(saved, role, record, native):
    owner = record.get("shared_from") or role
    owned = saved["evidence_index"].get(owner)
    result = {"owner_role": owner, "observation_sha256": record["observation_hashes"]["full"]}
    if owned is None:
        return result
    result["dense_case_sha256"] = owned["case"]
    points = {}
    for key, attempt in owned["attempts"].items():
        number = int(key)
        command, lattice, returned = native[owner, number]
        files = attempt["native"]
        require((command, lattice) == (files["commands.txt"], files["airplane.avl"]),
                "Native locator disagrees with settled scheduler point")
        points[number] = dict(operating_point=number, returned=returned, command_sha256=command,
                              lattice_sha256=lattice, totals_sha256=files.get("totals.txt"),
                              stability_sha256=files.get("stability.txt"))
    result["indexed_attempts"] = list(points.values())
    result["returned_points"] = sorted(number for number, point in points.items() if point["returned"])
    result["unreturned_points"] = sorted(points.keys() - set(result["returned_points"]))
    selected = record["state"].get("state_id")
    if type(selected) is int:
        result["selected_point"] = points.get(selected)
    return result


def roll_basis(record, source):
    state = record["state"]
    limits = state.get("available_roll_range_deg")
    margin = state.get("travel_margin_deg")
    starts = record["counts"].get("process_starts", 0)
    if record["execution"] == "estimate-only":
        return "estimated"
    if not isinstance(limits, list) or len(limits) != 2 or not all(map(finite, limits)):
        return "unprobed"
    if limits[0] > limits[1]:
        return "analytical_stop" if not starts and margin == limits[1] - limits[0] else "inconsistent_roll"
    has_return = bool(source.get("returned_points"))
    if not starts:
        return "unprobed" if margin is None and state.get("assessment", "unresolved") == "unresolved" else "inconsistent_roll"
    if (state.get("assessment") == "unresolved" and margin is None
            and state.get("endpoint_residuals") is None and state.get("required_roll_deg") is None):
        return "native_probe_unresolved"
    if not has_return or not finite(margin):
        return "inconsistent_roll"
    if state.get("endpoint_residuals") is not None:
        ends = state["endpoint_residuals"]
        if (isinstance(ends, list) and len(ends) == 2 and all(finite(x) and abs(x) > .00002 for x in ends)
                and ends[0]*ends[1] > 0 and margin < 0):
            return "native_balance_failure"
    elif finite(state.get("required_roll_deg")) and finite(state.get("roll_residual")) and abs(state["roll_residual"]) <= .00002:
        return "native_balanced"
    return "inconsistent_roll"


def pitch_alias(state, condition):
    pitch = state.get("pitch_residual_nm")
    body = lookup(state, ("moment_body_nm", 1))
    if not finite(pitch):
        return "unavailable" if not finite(body) else "missing_residual"
    if not finite(body) or pitch != body or sign_class(pitch, body):
        return "conflicting_alias"
    avl = state.get("avl") or {}
    cg = lookup(avl, ("reference", "actual_cg_geometry_m"))
    if (not isinstance(cg, list) or len(cg) != 3 or not all(map(finite, cg))
            or cg != condition.get("cg_xyz_m") or lookup(avl, ("axes", "body")) != BODY
            or lookup(avl, ("axes", "geometry")) != GEOMETRY):
        return "unbound_reference"
    return "verified_saved_alias"


def propulsion_representation(record, configuration):
    state = record["state"]
    prop = state.get("installed_propulsion") or {}
    applied = state.get("thrust_n")
    installed_applied = prop.get("thrust_n")
    delivered = (prop.get("power") or {}).get("thrust_n")
    requested = prop.get("requested_thrust_n", MISSING)
    state_request = state.get("requested_thrust_n", MISSING)
    staged = []
    if requested is MISSING:
        request_form = "absent"
    elif requested is None and record["mode"] == "full":
        request_form = "full_power"
    elif finite(requested):
        request_form = "explicit_setpoint"
    else:
        request_form = "invalid"
    if request_form == "invalid" or requested != state_request:
        staged.append("inconsistent_requested_field")
    if configuration == "stock-direct-v1" and request_form != "absent":
        staged.append("unexpected_v1_requested_field")
    if finite(applied) and applied != installed_applied:
        staged.append("inconsistent_applied_field")
    powered = record["mode"] != "off" and record["phase"] != "static"
    delivery_conflict = finite(applied) and finite(delivered) and applied != delivered
    bound_delivery = (all(map(finite, (applied, installed_applied, delivered)))
                      and applied == installed_applied == delivered)
    if powered and configuration == "stock-direct-v2" and delivery_conflict:
        staged.append("v2_applied_differs_from_catalog_delivered")
    if not powered:
        semantics = "off_or_static_native_model"
    elif record["mode"] == "full":
        semantics = "full_catalog_delivered_load" if bound_delivery else "unbound_full_catalog_load"
    elif configuration == "stock-direct-v1":
        semantics = "legacy_applied_scalar"
    elif bound_delivery:
        semantics = "v2_delivered_applied_scalar"
    elif delivery_conflict:
        semantics = "v2_delivery_conflict"
    else:
        semantics = "v2_delivery_unverified"
        if finite(applied) and not finite(delivered):
            staged.append("v2_catalog_delivery_missing")
    return dict(request_form=request_form, requested_n=requested if finite(requested) else None,
                applied_n=applied if finite(applied) else None, delivered_n=delivered if finite(delivered) else None,
                applied_scalar_semantics=semantics,
                released_electrical_equilibrium=prop.get("electrical_equilibrium_supported") is True,
                checks=staged)


def role_arm(saved, case, record, native):
    row = {"support": safe_label(case.get("support")), "reason_code": safe_label(case.get("reason_code")),
           "reason_sha256": identity_label(case.get("reason")), "source_count": len(case["source_ids"])}
    if record is None:
        return row | {"basis": "indexed_diagnostic", "checks": {}, "source": {}}
    state = record["state"]
    source = sources(saved, case["case_id"], record, native)
    point = source.get("selected_point")
    if record["phase"] == "roll":
        basis = roll_basis(record, source)
    elif record["execution"] == "estimate-only":
        basis = "estimated"
    elif point and point["returned"]:
        basis = "selected_native"
    elif record["phase"] == "static":
        basis = "static_model"
    else:
        basis = "no_selected_state"
    checks = {key: {name: value if type(value) is bool else safe_label(value)
                    for name, value in pick(view, SUPPORT_FIELDS).items()}
              for key, view in record["checks"].items() if ROLE.fullmatch(key) and isinstance(view, dict)}
    return row | dict(basis=basis, source=source, checks=checks, execution=safe_label(record["execution"]),
                      state_status=safe_label(state.get("status")), aero_status=safe_label(state.get("aero_status")),
                      parent=record.get("parent"), counts=pick(record["counts"], ("process_starts", "operating_points",
                                                                                 "direct_evaluations")),
                      w5_assessment=safe_label(state.get("assessment", "unresolved")) if record["phase"] == "roll" else None,
                      parent_supported=state.get("parent_supported"),
                      authority_basis=safe_label(state.get("authority_basis")) if record["phase"] == "roll" else None,
                      diagnostic_common_roll_deg=state.get("diagnostic_common_roll_deg") if record["phase"] == "roll" else None,
                      roll_interval_deg=state.get("available_roll_range_deg") if record["phase"] == "roll" else None,
                      roll_endpoint_residuals=state.get("endpoint_residuals") if record["phase"] == "roll" else None,
                      propulsion=propulsion_representation(record, saved["configuration"]["id"])
                      if record["phase"] != "roll" else None,
                      pitch_alias=pitch_alias(state, record["condition"]) if record["phase"] != "roll" else None)


# Registered M4/M8 paired widths. A None width preserves numerical evidence as unassessed.
METRICS = {
    "lift_n": ("N", .10), "alpha_deg": ("deg", .25), "elevator_deg": ("deg", .25),
    "aileron_deg": ("deg", .25), "gamma_deg": ("deg", .25), "normal_residual_n": ("N", None),
    "pitch_residual_nm": ("N m", .02), "axial_excess_n": ("N", None), "modeled_drag_n": ("N", None),
    "climb_rate_m_s": ("m/s", .10), "required_roll_deg": ("deg", .25), "pitch_deg": ("deg", .25),
    "travel_margin_deg": ("deg", .25), "parent_lift_n": ("N", .10), "roll_residual": ("1", None),
    "Cn_beta_per_rad": ("1/rad", .005), "Cl_beta_per_rad": ("1/rad", .005),
    "dutch_roll_damping_ratio": ("1", .005), "spiral_time_to_double_s": ("s", None),
    "roll_time_constant_s": ("s", None), "thrust_to_weight": ("1", None),
}
ROLL_METRICS = {"required_roll_deg", "pitch_deg", "travel_margin_deg", "parent_lift_n", "roll_residual"}
STABILITY_METRICS = {"Cn_beta_per_rad", "Cl_beta_per_rad", "dutch_roll_damping_ratio",
                     "spiral_time_to_double_s", "roll_time_constant_s"}


def metric_specs(phase, records):
    if phase == "roll":
        names = ROLL_METRICS
    elif phase == "static":
        names = {"thrust_to_weight"}
    else:
        names = METRICS.keys() - ROLL_METRICS - {"thrust_to_weight"}
        if phase != "cruise":
            names -= STABILITY_METRICS
        if phase != "climb" and not (phase == "launch" and any(row["mode"] == "steady" for row in records)):
            names -= {"climb_rate_m_s"}
    specs = {name: ([("state", name)], *METRICS[name], False) for name in names}
    if phase == "cruise":
        for name in STABILITY_METRICS:
            path = ("checks", "W6", "evidence", name) if name in {"Cn_beta_per_rad", "Cl_beta_per_rad"} else (
                "checks", "W12", "evidence", "expected", name)
            specs[name] = ([path], *METRICS[name], False)
    if phase not in {"roll", "static"}:
        specs["pitch_residual_nm"][0].append(("state", "moment_body_nm", 1))
        for field, units, width, positions in (
            ("force_body_n", "N", None, (0, 1, 2)), ("moment_body_nm", "N m", .02, (0, 2)),
            ("thrust_body_n", "N", None, (0, 1, 2)), ("thrust_moment_body_nm", "N m", .02, (0, 1, 2)),
        ):
            for i in positions:
                specs[f"{field}.{('x', 'y', 'z')[i]}"] = ([("state", field, i)], units, width, False)
        specs["avl_body_y_moment_nm"] = ([("state", "avl", "moment", "body_about_cg_nm", 1)], "N m", .02, False)
    if phase != "roll":
        specs.update({
            "applied_thrust_n": ([("state", "thrust_n")], "N", None, False),
            "requested_thrust_n": ([("state", "installed_propulsion", "requested_thrust_n")], "N", None, False),
            "catalog_delivered_thrust_n": ([("state", "installed_propulsion", "power", "thrust_n")], "N", None, False),
            "electrical_power_w": ([("state", "installed_propulsion", "electrical_power_w")], "W", .05, True),
        })
    rule_fields = {"W2": ("MAC", None), "W3": ("deg", .25), "climb": ("m/s", .10)}
    for check, (units, width) in rule_fields.items():
        if any(check in record.get("checks", {}) for record in records):
            for field in ("expected_margin", "worst_margin", "best_margin", "margin"):
                if any(field in record.get("checks", {}).get(check, {}) for record in records):
                    specs[f"{check}.{field}"] = ([("checks", check, field)], units, width, False)
    return specs


def metric_side(record, role_view, metric, paths, configuration):
    value = lookup(record, paths[0])
    state = record["state"]
    present = value is not MISSING
    observation = value if finite(value) else None
    if value is MISSING:
        availability = "missing_field"
    elif value is None:
        availability = "explicit_null"
    elif not finite(value):
        availability = "non_numeric"
    else:
        availability = "numeric"
    basis = role_view["basis"]
    power = state.get("installed_propulsion") or {}
    if metric == "requested_thrust_n":
        if not present and configuration == "stock-direct-v1":
            availability = "v1_field_absent"
        if value is None and record["mode"] == "full":
            availability = "full_power_request"
        basis = "requested_setpoint"
    elif metric == "applied_thrust_n" and record["mode"] != "off" and record["phase"] != "static":
        basis = role_view["propulsion"]["applied_scalar_semantics"]
        if basis in {"unbound_full_catalog_load", "v2_delivery_conflict", "v2_delivery_unverified"} and availability == "numeric":
            availability = basis
    elif metric in {"electrical_power_w", "catalog_delivered_thrust_n"}:
        if power.get("electrical_equilibrium_supported") is True:
            basis = "released_electrical_equilibrium"
        elif power.get("status") in {"observed", "attempted"}:
            basis = "unreleased_electrical_observation"
        else:
            basis = "unavailable_electrical_basis"
    elif metric == "axial_excess_n":
        basis = f"{basis}_" + ("held_path_surplus" if record["mode"] == "full" else
                                "steady_equilibrium_residual" if record["mode"] in {"level", "steady"} else "off_path_residual")
    if metric == "pitch_residual_nm" and availability == "numeric" and role_view["pitch_alias"] != "verified_saved_alias":
        availability = role_view["pitch_alias"]
    return dict(value=observation, field_present=present, availability=availability, basis=basis)


def compare_metric(before, after, limit, proportional, *, comparable_role):
    a, b = before["value"], after["value"]
    if before["availability"] != "numeric" or after["availability"] != "numeric":
        return {"status": "unavailable"}
    if not comparable_role or before["basis"] != after["basis"]:
        return {"status": "incompatible_basis"}
    width = limit * abs(a) if limit is not None and proportional else limit
    change = b - a
    return dict(status="comparable", delta=change, sign_change=sign_class(a, b), limit=width,
                magnitude_assessment="unassessed" if width is None else "within" if abs(change) <= width else "outside")


def comparable(view):
    if view.get("support") in {"excluded", "missing", "estimated"}:
        return False
    return view["basis"] in {"selected_native", "static_model", "native_balanced", "native_balance_failure",
                             "analytical_stop"}


def same_historical_role(physical, history):
    names = ("day", "mass_case", "phase", "placement", "power_mode", "role", "speed_m_s")
    return all(name in physical and name in history and physical[name] == history[name] for name in names)


def compare_roles(left, right, before_native, after_native, historical):
    plans = tuple(row_index(saved["plan_fingerprint_input"]["cases"]) for saved in (left, right))
    cases = tuple(row_index(saved["cases"]) for saved in (left, right))
    records = tuple(saved["mission_result"]["records"] for saved in (left, right))
    require(plans[0].keys() == plans[1].keys() == cases[0].keys() == cases[1].keys()
            and records[0].keys() == records[1].keys(), "Physical role roster differs across verified saves")
    roster, findings = {}, []
    metrics = defaultdict(Counter)
    signs = []
    for key in plans[0]:
        a, b = (p[key] for p in plans)
        same_condition = encode(pick(a, PLAN_FIELDS)) == encode(pick(b, PLAN_FIELDS))
        if not same_condition:
            findings.append(dict(role=key, kind="planned_basis_changed"))
        phase = a["category"]
        views = [role_arm(saved, table[key], rec.get(key), native) for saved, table, rec, native in
                 zip((left, right), cases, records, (before_native, after_native), strict=True)]
        x, y = views
        result = dict(phase=phase, mode=a.get("mode"), condition_sha256=[identity_label(a.get("condition")),
                      identity_label(b.get("condition"))], same_planned_basis=same_condition,
                      physical=pick(a.get("condition") or {}, PHYSICAL_FIELDS),
                      prerequisites=pick(a, ("depends_on", "alias_of", "comparison_seed", "direct_recheck_depends_on")),
                      d1=x, d2=y, metrics={})
        roster[key] = result
        historical_match = key in historical and all(same_historical_role(plan.get("condition") or {},
                                                                          historical[key]["physical_role"])
                                                      for plan in (a, b))
        result["historical_role_identity"] = None if key not in historical else historical_match
        if key in historical and not historical_match:
            findings.append(dict(role=key, kind="historical_physical_role_differs"))
        if x["support"] == "direct" and y["support"] != "direct":
            findings.append(dict(role=key, kind="lost_direct_support"))
        for tag in ("support", "basis", "state_status", "aero_status", "w5_assessment", "parent_supported",
                    "authority_basis", "diagnostic_common_roll_deg", "checks"):
            if x.get(tag) != y.get(tag):
                findings.append(dict(role=key, kind="disposition_changed", field=tag))
        if key not in records[0]:
            continue
        r1, r2 = (record[key] for record in records)
        if x["propulsion"] is not None:
            for label, view in (("d1", x), ("d2", y)):
                findings.extend(dict(role=key, arm=label, kind=check) for check in view["propulsion"]["checks"])
            result["propulsion_field_appearance"] = {
                "d1": x["propulsion"]["request_form"], "d2": y["propulsion"]["request_form"]}
        if any(view.get("pitch_alias") in {"conflicting_alias", "missing_residual", "unbound_reference"} for view in views):
            findings.append(dict(role=key, kind="pitch_alias_or_reference_unverified"))
        if any(view["basis"] == "inconsistent_roll" for view in views):
            findings.append(dict(role=key, kind="inconsistent_saved_roll_disposition"))
        old_eligible, new_eligible = map(comparable, views)
        if old_eligible and not new_eligible:
            findings.append(dict(role=key, kind="lost_measured_basis"))
        for name, (paths, unit, width, proportional) in sorted(metric_specs(phase, (r1, r2)).items()):
            old, new = [metric_side(rec, view, name, paths, config) for rec, view, config in
                        zip((r1, r2), views, CONFIGS, strict=True)]
            usable = same_condition and old_eligible and new_eligible and x["basis"] == y["basis"]
            if phase == "roll" and any(x[tag] != y[tag] for tag in ("authority_basis", "diagnostic_common_roll_deg")):
                usable = False
            if (name.startswith("W3.") and x["checks"].get("W3") != y["checks"].get("W3")
                    or name == "electrical_power_w" and old["basis"] != "released_electrical_equilibrium"):
                usable = False
            comparison = compare_metric(old, new, width, proportional, comparable_role=usable)
            result["metrics"][name] = dict(unit=unit, pointers=[["mission_result", "records", key, *path] for path in paths],
                                          d1=old, d2=new, **comparison)
            counts = metrics[name]
            counts[comparison["status"]] += 1
            counts[f"d1_{old['availability']}"] += 1
            counts[f"d2_{new['availability']}"] += 1
            if comparison["status"] == "incompatible_basis":
                counts["incompatible_physical_role_or_evidence"] += 1
            if comparison.get("sign_change"):
                signs.append(dict(role=key, metric=name, change=comparison["sign_change"],
                                  historical_pitch_role=historical_match and name == "pitch_residual_nm"))
            if comparison.get("magnitude_assessment") == "outside":
                findings.append(dict(role=key, kind="width_exceeded", metric=name))
            if name in BALANCE_LIMITS:
                for label, rec, view, side in (("d1", r1, x, old), ("d2", r2, y, new)):
                    if (name != "axial_excess_n" or rec["mode"] in {"level", "steady"}) and view["state_status"] == "supported":
                        if side["availability"] != "numeric" or abs(side["value"]) > BALANCE_LIMITS[name]:
                            findings.append(dict(role=key, arm=label, kind="saved_balance_unresolved_or_outside", metric=name))
    continuity = {}
    for key, row in historical.items():
        observed = roster.get(key, {})
        current = observed.get("metrics", {}).get("pitch_residual_nm")
        status = ("missing_role_or_metric" if current is None else current["status"]
                  if observed["historical_role_identity"] else "incompatible_historical_role")
        continuity[key] = dict(physical_role=row["physical_role"], historical=row["historical"], current=current,
                               status=status)
        if not observed:
            findings.append(dict(role=key, kind="historical_role_missing"))
    return dict(roles=roster, metric_counts=dict(metrics), exact_sign_changes=signs, findings=findings,
                historical_pitch=continuity)


def cg_evidence(saved, wire, wing):
    cases = row_index(saved["cases"])
    grid = {k for k, row in cases.items() if row["category"] == "grid"}
    cruise = {k for k, row in cases.items() if row["category"] == "cruise"}
    require(len(grid) == WINGS[wing][1] and len(cruise) == 24, "Complete grid or cruise denominator differs")
    require([row["sequence"] for _, row in wire] == list(range(1, len(wire) + 1)), "Progress sequence differs")
    clocks = [stamp for stamp, _ in wire]
    require(clocks and all(type(x) is int for x in clocks) and clocks == sorted(clocks), "Receipt clocks differ")
    def observation(name):
        match = [(i, stamp, row) for i, (stamp, row) in enumerate(wire)
                 if row["event"] == "observation" and row["milestone"] == name]
        require(len(match) == 1, "Missing or duplicate CG milestone")
        return match[0]
    i, t0, before = observation("provisional_cg")
    j, t2, after = observation("complete_cg")
    retract = [(k, stamp, row) for k, (stamp, row) in enumerate(wire) if row["event"] == "retraction"
               and row["observation_id"] == before["observation_id"]]
    require(len(retract) == 1, "Missing or duplicate provisional CG retraction")
    k, t1, middle = retract[0]
    initial, final = map(set, (before["source_ids"], after["source_ids"]))
    require(i < k < j and initial < final == grid | cruise and len(initial) == len(before["source_ids"])
            and len(final) == len(after["source_ids"]) and before["provisional"] is True and after["provisional"] is False
            and middle["replacement_id"] == after["observation_id"], "CG replacement chain or coverage differs")
    commits = [row for _, row in wire if row["event"] == "committed"]
    require(len(commits) == 1 and commits[0] == wire[-1][1] and commits[0]["run_id"] == saved["run_id"]
            and commits[0]["status"] == "completed", "Controller progress does not close this exact run")
    report = saved["mission_result"]["report"]["grid"]
    require(set(report["cases"]) == grid, "Saved CG report does not account for its grid roles")
    return dict(provisional_roles=sorted(initial), complete_roles=sorted(final), newly_accounted_roles=sorted(final-initial),
                retraction_reason_sha256=identity_label(middle.get("reason")), receipt_offset_ns=[0, t1-t0, t2-t0],
                event_elapsed_s=[row["elapsed_s"] for row in (before, middle, after)],
                occurred_elapsed_s=[row.get("occurred_elapsed_s") for row in (before, middle, after)],
                complete_support={key: safe_label(cases[key]["support"]) for key in sorted(final)},
                grid_status=pick(report, ("status", "complete", "guard", "conditional_station_m", "proposed_station_m")),
                grid_cases=report["cases"])


def signed_governors(saved, roster, arm):
    records = saved["mission_result"]["records"]
    roll = {key: row for key, row in records.items() if row["phase"] == "roll"}
    require(len(roll) == 48, "Signed denominator differs from the registered matrix")
    by_group = defaultdict(list)
    requirements = saved["mission_result"]["report"]["requirements"]
    report, w4 = requirements["W5"], requirements["W4"]
    scope, diagnostic, qualified_travel = (w4[k] for k in ("scope", "diagnostic_roll_deg", "common_roll_deg"))
    require((diagnostic is None or finite(diagnostic) and diagnostic >= 0)
            and ((scope == "direct aerodynamic diagnostic" and qualified_travel is None
                  and w4["assessment"] == "unresolved")
                 or (scope == "expected installed nominal roster" and finite(diagnostic)
                     and qualified_travel == diagnostic)), "Invalid saved W4 common-travel disposition")
    for key, row in roll.items():
        state, view = row["state"], roster[key][arm]
        group = row["condition"]["speed_m_s"], row["sign"], row["edge"]
        supported = view["parent_supported"]
        if row["execution"] == "dispatched":
            parent = records[row["parent"]]
            require(supported is (parent["state"]["status"] == "supported")
                    and state["parent_state_sha256"] == parent["observation_hashes"]["full"]
                    and state["authority_basis"] == scope and state["diagnostic_common_roll_deg"] == diagnostic,
                    "Signed parent or W4 common-travel authority differs")
        outcome = view["basis"]
        assessment = ({"native_balanced": "pass", "native_balance_failure": "fail",
                       "analytical_stop": "fail"}.get(outcome, "unresolved") if supported is True else "unresolved")
        require(view["w5_assessment"] == assessment and (assessment == "unresolved" or finite(diagnostic)),
                "Signed W5 verdict lacks its bound travel and parent evidence")
        by_group[group].append((key, state.get("travel_margin_deg"), view))
    require(set(by_group) == {(speed, sign, pitch) for speed in (8, 10) for sign in (-1, 1)
                             for pitch in ("low", "nominal", "high")}
            and all(len(members) == 4 for members in by_group.values()),
            "Signed speed, sign or pitch denominator differs")

    def rank(members, qualified):
        picked = sorted((margin, key) for key, margin, view in members
                        if finite(margin) and view["basis"] in {"native_balanced", "native_balance_failure",
                                                               "analytical_stop"}
                        and (not qualified or (view["w5_assessment"] in {"pass", "marginal", "fail"}
                                               and view["parent_supported"] is True)))
        return dict(margin_deg=picked[0][0] if picked else None,
                    winners=[key for margin, key in picked if margin == picked[0][0]],
                    missing=sorted({key for key, _, _ in members} - {key for _, key in picked}))

    groups = [dict(speed_m_s=speed, sign=sign, pitch=pitch, diagnostic=rank(members, False),
                   qualified=rank(members, True)) for (speed, sign, pitch), members in sorted(by_group.items())]
    supplied = {(row["speed_m_s"], row["sign"]): row for row in report["signed_governors"]}
    require(len(supplied) == len(report["signed_governors"]) == 4, "Stored signed governor groups differ")
    for (speed, sign), value in supplied.items():
        members = [member for key, rows in by_group.items() if key[:2] == (speed, sign) for member in rows]
        wanted = rank(members, True)
        require([x["case_id"] for x in value["ties"]] == wanted["winners"]
                and all(x["margin_deg"] == wanted["margin_deg"] for x in value["ties"])
                and sorted(value["unavailable_case_ids"]) == wanted["missing"]
                and (value["governing"]["case_id"] if value["governing"] else None) ==
                (wanted["winners"][0] if wanted["winners"] else None)
                and (value["governing"]["margin_deg"] if value["governing"] else None) == wanted["margin_deg"],
                "Stored signed governor disagrees with ranked measured margins")
    return dict(groups=groups, common_travel=pick(w4, ("scope", "assessment", "diagnostic_roll_deg", "common_roll_deg")),
                source_assessment=pick(report, ("assessment", "primary_matrix_assessment",
                                                               "tested_settings", "requested_settings")))


def compare_pair(wing, first, second, history):
    left, one, wire1, proof1 = first
    right, two, wire2, proof2 = second
    require(left["run_id"] != right["run_id"] and proof1["deployment_sha256"] == proof2["deployment_sha256"]
            and proof1["result_sha256"] != proof2["result_sha256"], "Pair must be distinct runs on one reviewed deployment")
    require(all(encode(left[key]) == encode(right[key]) for key in ("input_hashes", "mission", "mission_declaration"))
            and all(left["bindings"][key] == right["bindings"][key] for key in
                    ("snapshot_hashes", "mission_sha256", "mission_declaration_sha256", "methods")),
            "Pair does not share the exact frozen mission, model methods and physical inputs")
    require(len(left["cases"]) == len(right["cases"]) == WINGS[wing][0] and len(history) == WINGS[wing][2],
            "Complete mission or 33-role historical denominator differs")
    report = compare_roles(left, right, one, two, history)
    cg = {arm: cg_evidence(saved, wire, wing) for arm, saved, wire in (("d1", left, wire1), ("d2", right, wire2))}
    signed = {arm: signed_governors(saved, report["roles"], arm)
              for arm, saved in (("d1", left), ("d2", right))}
    for a, b in zip(signed["d1"]["groups"], signed["d2"]["groups"], strict=True):
        for scope in ("diagnostic", "qualified"):
            if a[scope]["winners"] != b[scope]["winners"]:
                report["findings"].append(dict(kind="signed_governor_changed", scope=scope,
                                               speed_m_s=a["speed_m_s"], sign=a["sign"], pitch=a["pitch"]))
    if cg["d1"]["grid_status"] != cg["d2"]["grid_status"] or cg["d1"]["grid_cases"] != cg["d2"]["grid_cases"]:
        report["findings"].append(dict(kind="cg_disposition_changed"))
    return dict(schema="fw-m7-stock-direct-comparison-v1", wing=wing, policy_revision=POLICY,
                historical_ledger_sha256=HISTORY[2], supervisor_protocol_revision=SUPERVISOR,
                observer_closure_verifier_sha256=(CLOSURE_HELPER_SHA if any(
                    proof.get("observer_closures_sha256") for proof in (proof1, proof2)) else None),
                proofs=dict(d1=proof1, d2=proof2), cg=cg,
                signed_governors=signed,
                disposition="hold_for_findings" if report["findings"] or report["exact_sign_changes"] else
                "pending_independent_engineering_review",
                required_followups=["raw_native_physics", "propulsion_and_electrical_closure", "coverage_and_decision_audit",
                                    "paired_other_wing_and_b_review"], **report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    try:
        tree = helper(args.git, TREE)
        ui = helper(args.git, UI)
        manifest = tree.bound(absolute(args.manifest), args.manifest_sha256)
        require(set(manifest) == {"schema", "wing", "d1", "d2"} and manifest["schema"] == "fw-m7-stock-compare-input-v1"
                and manifest["wing"] in WINGS, "Invalid stock comparison input manifest")
        wing = manifest["wing"]
        history = ui.decode(blob(args.git, HISTORY))["wings"][wing]["roles"]
        d1, d2 = [pinned_arm(tree, ui, manifest[arm], wing, config) for arm, config in zip(("d1", "d2"), CONFIGS, strict=True)]
        report = compare_pair(wing, d1, d2, history)
        sys.stdout.buffer.write(public_bytes(dict(report, input_manifest_sha256=args.manifest_sha256)))
    except ComparisonError as error:
        parser.exit(1, f"Stock comparison rejected: {error}.\n")
    except (ValueError, TypeError, AttributeError, OSError, KeyError, subprocess.SubprocessError) as error:
        # Bound reader exceptions may contain a private filename, so only report the class for them.
        parser.exit(1, f"Stock comparison rejected ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
