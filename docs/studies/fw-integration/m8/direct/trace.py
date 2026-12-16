"""Offline audit of the pinned public B19 and B06 DIRECT client archives."""

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from math import isclose, radians, sin
from pathlib import Path
import sys
import tarfile

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from tools.fw_m8.binding import _close, _fresh_roster, _git, public_inputs
from tools.fw_m8.contract import audit_exchange
from tools.fw_m8.mass import compare_mission, reconstruct_model


ARCHIVES = {
    "b19": (
        "27ca95cee0d2f8f5aef95abc481d0092e4b7850f",
        "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837",
        "direct-ee043e14/preview-b19", "direct01-b19",
    ),
    "b06": (
        "520b0b207083d9a58d11a3d367a76e414faa0ad7",
        "5462ba8f03e6afc0deb65c2a5bc0bc22f36b943b107d675b3871816d8b2dcb0c",
        "preview02-b06", "direct02-b06",
    ),
}
DIAGNOSTICS = {"geometry", "low-speed.vsm", "flow5.cruise", "flow5.climb"}
OPERATIONS = {
    "stock AVL direct trim": "off", "stock AVL direct trim + NeuralFoil + installed propulsion": "powered",
    "stock AVL direct signed roll": "off", "flow5 thick panel comparison": "flow5", "bare neutral VSM": "vsm",
}


@dataclass(frozen=True)
class Capture:
    preview_request: dict
    request: dict
    preview: dict
    result: dict
    events: list
    receipt: dict


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def indexed(rows, key):
    result = {row[key]: row for row in rows}
    require(len(result) == len(rows), f"duplicate {key}")
    return result


def load_capture(revision="b19"):
    pin, sha256, preview_path, screen_path = ARCHIVES[revision]
    archive_path = f"{pin}:docs/studies/fw-integration/m7/direct/{revision}-client.tar.gz"
    raw = _git("cat-file", "blob", archive_path)
    require(digest(raw) == sha256, "client archive hash")
    with tarfile.open(fileobj=BytesIO(raw)) as tar:
        def exchange(prefix):
            data = {name: tar.extractfile(f"{prefix}/{name}.json").read() for name in ("request", "response", "receipt")}
            receipt = json.loads(data["receipt"])
            require(receipt["is_error"] is False, "client reports an MCP error")
            for name in ("request", "response"):
                require(digest(data[name]) == receipt[f"{name}_sha256"], f"client {name} digest")
            events = [json.loads(line) for line in tar.extractfile(f"{prefix}/events.jsonl") if line.strip()]
            return json.loads(data["request"]), json.loads(data["response"]), events, receipt
        preview_request, preview, _, _ = exchange(preview_path)
        request, result, events, receipt = exchange(screen_path)
    return Capture(preview_request, request, preview, result, events, receipt)


def independent_input(revision, declaration):
    source = public_inputs(revision)
    model = reconstruct_model(source.geometry, source.workbook, source.catalog)
    intent = yaml.safe_load(source.members[f"{source.design}/intent.yaml"])
    static = any(row["check"] == "hand_launch_screen" for row in intent["requirements"])
    mission, rows, _, clearance = _fresh_roster(source, model, dict(declaration, static=static), intent)
    return mission, {row.case_id: row for row in rows}, model, clearance, intent


def audit_identity(capture, expected_input):
    pub, run = capture.preview, capture.result
    request = capture.request["arguments"]
    prior = dict(capture.preview_request["arguments"])
    require(prior.pop("preview") is True and prior == request and "time_limit_s" not in request,
            "normal preview/screen request binding differs")
    require(capture.preview_request["name"] == capture.request["name"] == "screen_design", "unexpected client operation")
    require(request["candidate_revision"] == pub["revision"] == run["revision"] == expected_input["revision"]
            and request["engine"] == pub["engine"] == run["engine"] == "fw-successor-routine-v1"
            and request["configuration"] == pub["configuration"]["id"] == run["configuration"]["id"] == "stock-direct-v1"
            and request["mission_declaration"] == run["mission_declaration"], "DIRECT request identity")
    require(run["status"] == "completed" and run["parent_run_id"] is None, "not a completed stock parent")
    require(run["mission"]["source_hashes"] == expected_input["source_hashes"], "original input provenance")
    require(run["plan_fingerprint_input"] == pub["plan_fingerprint_input"], "preview/screen plan preimage differs")
    preimage = pub["plan_fingerprint_input"]
    for item, bounds in ((pub, pub["work_bounds"]), (run, run["work"]["bounds"])):
        require(preimage["work_bounds"] == bounds, "work bounds outside pinned plan")
        require(digest(json.dumps(preimage, sort_keys=True, allow_nan=False).encode()) == item["plan_fingerprint"],
                "published plan fingerprint")
    require(preimage["cases"] == pub["cases"], "preview rows differ from the plan preimage")
    require(pub["thresholds"] == run["mission"]["quantities"], "preview and committed thresholds differ")
    resource_keys = ("workers", "cpu_slots", "memory_mib", "worker_memory_mib", "coordinator_memory_mib", "math_threads_per_worker")
    resource_policy = {key: pub["resources"][key] for key in resource_keys}
    resources = run["work"]["resources"]
    require(preimage["resource_policy"] == resource_policy
            and resources["numerical_workers"] == resource_policy["workers"] == 5
            and resources["math_threads_per_worker"] == resource_policy["math_threads_per_worker"] == 1
            and resource_policy["cpu_slots"] == request["compute"]["cpu_limit"] == len(resources["allowed_cpus"]),
            "bound worker and memory configuration differs")
    mission_digest = digest(json.dumps(run["mission"], sort_keys=True, allow_nan=False).encode())
    declaration_digest = digest(json.dumps(run["mission_declaration"], sort_keys=True, allow_nan=False).encode())
    require(preimage["mission_sha256"] == run["bindings"]["mission_sha256"] == mission_digest
            and run["bindings"]["mission_declaration_sha256"] == declaration_digest, "committed mission binding")
    for surface in (pub["reference"], run["mission"]["reference"]):
        for key, wanted in expected_input["reference"].items():
            actual = surface[key]
            require(isclose(actual, wanted, rel_tol=0, abs_tol=1e-8) if isinstance(wanted, float) else actual == wanted,
                    f"independent reference {key}")


def audit_roster(capture, expected_input, expected, model, clearance):
    preview, result = capture.preview, capture.result
    planned, published = indexed(preview["cases"], "case_id"), indexed(result["cases"], "case_id")
    require(planned.keys() == published.keys() == expected.keys() | DIAGNOSTICS, "independent case inventory")
    mass = compare_mission(model, result["mission"])
    contexts = {item["id"]: item for item in [expected_input["primary"], *expected_input["variations"]]}
    positions = {(context["id"], place["id"]): place for context in contexts.values() for place in context["placements"]}
    for key, first in planned.items():
        final = published[key]
        require(all(first.get(field) == final.get(field) for field in (
            "category", "operation", "condition", "depends_on", "max_native_invocations",
        )), f"{key} preview/receipt case binding")
        if key not in expected:
            continue
        row, condition = expected[key], final["condition"]
        require(final["category"] == row.phase and condition["placement"] == row.placement_id
                and condition["speed_m_s"] == row.speed_m_s, f"{key} independently declared physical case")
        if row.phase != "static":
            require(condition["speed_source"] == row.speed_source, f"{key} input speed source")
        context = contexts[row.context_id]
        placement = positions[row.context_id, row.placement_id]
        require(condition["day"] == context["atmosphere"]["day"] and condition["mass_case"] == context["mass_case"]
                and condition["phase"] == ("launch" if row.parent_id else row.phase)
                and condition["role"] == (row.role_id if row.phase in {"launch", "roll"} else row.phase)
                and condition["climb_path_limit_deg"] == expected_input["climb_path_limit_deg"]
                and condition["climb_target_m_s"] == expected_input["climb_target_m_s"],
                f"{key} phase, condition or mass context")
        for field in ("battery_xyz_m", "battery_x_m", "mass_kg", "cg_xyz_m", "inertia_kg_m2"):
            require(_close(condition[field], placement[field]), f"{key} independent case {field}")
        for field, tolerance in (("pressure_pa", 0.01), ("temperature_k", 1e-8),
                                 ("density_kg_m3", 1e-6), ("dynamic_viscosity_pa_s", 1e-10)):
            require(_close(condition["atmosphere"][field], context["atmosphere"][field], tolerance),
                    f"{key} independently reconstructed atmosphere {field}")
        for field, actual in condition["reference"].items():
            require(field in expected_input["reference"] and _close(actual, expected_input["reference"][field]),
                    f"{key} independently reconstructed reference {field}")
        require(condition["reference"].keys() == expected_input["reference"].keys(),
                f"{key} incomplete aerodynamic reference")
        require(condition["power_mode"] == ("off" if row.parent_id else row.mode), f"{key} command power mode")
        require((final["support"] == "excluded") == bool(row.gap), f"{key} declared case gap")
        if row.phase == "roll":
            require(condition["parent_power_mode"] == expected[row.parent_id].mode
                    and row.parent_id in final["depends_on"]
                    and condition["signed_helix_target"] == row.helix_target
                    and condition["pitch_offset_deg"] == row.pitch_offset_deg
                    and condition["pitch_setting"] == key.rsplit(".", 1)[-1],
                    f"{key} independent signed roll setting")
    install = result["geometry"]["installation"]
    require(install == preview["installation"] == result["mission"]["installation"]
            and install["W9"] == "open" and install["model"] == "uncut"
            and install["cutout"]["state"] == "unresolved"
            and install["cutout"]["required_disc_clearance_mm"] == clearance, "W9 installation binding")
    original = expected_input["installation"]
    require(all(list(actual) == list(original[key]) for actual, key in (
        (install["motor"]["station_xyz_m"], "motor_xyz_m"),
        (install["motor"]["thrust_point_xyz_m"], "thrust_point_xyz_m"),
        (install["propeller_disc"]["station_xyz_m"], "disc_center_xyz_m"),
        (install["propeller_disc"]["axis_xyz"], "thrust_axis"),
    )), "independent motor, thrust or disc geometry")
    records = result["mission_result"]["records"]
    require(records.keys() == expected.keys() and not result["mission_result"]["omitted"] and not result["omissions"],
            "completed mission omits expected rows")
    for key, record in records.items():
        row = expected[key]
        receipt = published[key]
        require(record["id"] == key and record["phase"] == row.phase and record["mode"] == row.mode
                and record["condition"] == receipt["condition"], f"{key} retained evidence binding")
        support = "excluded" if row.gap else "direct" if record["state"]["status"] == "supported" else "unresolved"
        require(receipt["support"] == support, f"{key} published support differs from retained evidence")
    return mass


def audit_coverage(capture, intent, expected):
    checks = {
        "static_margin_window": ({"cruise", "grid"}, None),
        "pitch_trim_throw": ({"cruise", "grid", "launch", "fast"}, None),
        "throttle_trim_change": ({"launch"}, {"off", "full"}),
        "control_mixing_travel": ({"cruise", "grid", "launch", "fast", "roll"}, None),
        "helix_angle": ({"roll"}, None), "lateral_directional": ({"cruise"}, None),
        "lateral_modes": ({"cruise"}, None), "cruise_endurance": ({"cruise"}, {"level"}),
        "hand_launch_screen": ({"static", "launch"}, {"static", "full", "steady"}),
    }
    declared = {row["id"]: set(row["check"] if isinstance(row["check"], list) else [row["check"]])
                for row in intent["requirements"]}
    coverage = indexed(capture.result["coverage"], "requirement")
    preview = indexed(capture.preview["coverage"], "requirement")
    cases = indexed(capture.result["cases"], "case_id")
    require(coverage.keys() == preview.keys() == declared.keys(), "requirement coverage inventory")
    quantities = capture.result["mission"]["quantities"]
    require(quantities.keys() == set().union(*declared.values()), "independent aircraft threshold check inventory")
    for requirement, names in declared.items():
        source = next(item for item in intent["requirements"] if item["id"] == requirement)
        wanted = {name: item["value"] for name, item in source.get("numbers", {}).items()}
        actual = {key: value for name in sorted(names) for key, value in quantities[name].items()}
        require(all(wanted.get(key) == value for name in names for key, value in quantities[name].items())
                and actual == wanted, f"{requirement} independently declared aircraft thresholds")
        row, baseline = coverage[requirement], preview[requirement]
        require(row["checks"].keys() == baseline["checks"].keys() == names, f"{requirement} check inventory")
        required_sources = set()
        for name, check in row["checks"].items():
            phases, modes = checks.get(name, (set(), None))
            applicable = {key for key, case in expected.items() if case.phase in phases
                          and (modes is None or case.mode in modes)}
            gaps = {key for key in applicable if expected[key].gap}
            supported = applicable - gaps
            require(set(check["case_ids"]) == supported and len(check["case_ids"]) == len(supported)
                    and check["case_gaps"].keys() == gaps
                    and check == baseline["checks"][name], f"{requirement} {name} coverage")
            required_sources.update(supported)
        require(set(row["source_ids"]) == required_sources and len(row["source_ids"]) == len(required_sources)
                and row["case_support"] == {key: cases[key]["support"] for key in required_sources},
                f"{requirement} source/support inventory")


def audit_flow5(capture, expected, mission):
    result = capture.result
    flow5 = result["flow5"]
    enabled = mission["revision"] == "b19"
    require(flow5["enabled"] is enabled, "unexpected deployment of Flow5 for the bound public geometry")
    selection = flow5["selection"]
    published = indexed(result["cases"], "case_id")
    raw_rows = result["mission_result"]["records"]
    planned = indexed(capture.preview["cases"], "case_id")
    for kind, phase, mode in (("cruise", "cruise", "level"), ("climb", "launch", "steady")):
        expected_ids = {key for key, row in expected.items() if row.phase == phase and row.mode == mode
                        and row.context_id == mission["primary"]["id"]}
        report = selection[kind]
        considered = report["considered_cases"]
        require(set(considered) == expected_ids and len(considered) == len(expected_ids)
                and considered == planned[f"flow5.{kind}"]["depends_on"], f"Flow5 {kind} roster binding")
        values = {}
        for key in considered:
            state = raw_rows[key]["state"]
            if state["status"] == "supported":
                values[key] = (state["installed_propulsion"]["electrical_power_w"] if kind == "cruise"
                               else expected[key].speed_m_s * sin(radians(state["gamma_deg"])) - mission["climb_target_m_s"])
        require(bool(values), f"Flow5 {kind} has no eligible independent state")
        eligible = indexed(report["eligible"], "case_id")
        require(eligible.keys() == values.keys() and all(isclose(item["value"], values[key], rel_tol=0, abs_tol=1e-8)
                and item["state_id"] == raw_rows[key]["state"]["state_id"] for key, item in eligible.items()),
                f"Flow5 {kind} eligible metric or state binding")
        select = max if kind == "cruise" else min
        selected = select(values, key=values.get)
        require(report["selected"] == eligible[selected]
                and report["ties"] == [key for key in considered if values.get(key) == values[selected]],
                f"Flow5 {kind} independent governor")
        if not enabled:
            diagnostic = published[f"flow5.{kind}"]
            require(not flow5["comparisons"] and not any(flow5["counts"].values())
                    and diagnostic["support"] == "excluded" and diagnostic["source_ids"] == []
                    and diagnostic["reason_code"] == "flow5_geometry_unqualified"
                    and not planned[f"flow5.{kind}"]["max_native_invocations"]
                    and not planned[f"flow5.{kind}"]["max_native_operating_points"],
                    f"Flow5 {kind} excluded translation was replaced or dispatched")
            continue
        comparison = flow5["comparisons"][kind]
        require(comparison["case_id"] == comparison["binding"]["case_id"] == selected
                and comparison["binding"]["state_id"] == raw_rows[selected]["state"]["state_id"]
                and comparison["binding"]["condition"] == raw_rows[selected]["condition"]
                and comparison["binding"]["state_sha256"] == raw_rows[selected]["observation_hashes"]["full"],
                f"Flow5 {kind} independent governor or state binding")
        require(len(comparison["bracket"]) == 5 and comparison["point"]
                and comparison["counts"] == {"native_invocations": 2, "operating_points": 6},
                f"Flow5 {kind} bracket/result point inventory")
    return {kind: selection[kind]["selected"]["case_id"] for kind in selection}


def analytical_roll_failures(capture, expected, mission):
    """Prove geometric travel failures without fabricating an AVL return."""
    records = capture.result["mission_result"]["records"]
    stops = mission["signed_control_stops_deg"]
    accounted = indexed([row for row in capture.events if row["event"] == "case_accounted"], "case_id")
    started = {row["case_id"] for row in capture.events if row["event"] == "native_started"}
    analytical = {}
    for key, row in expected.items():
        if row.phase != "roll":
            continue
        event = accounted[key]
        if event["support"] != "direct" or event["source_ids"]:
            continue
        require(row.parent_id is not None and key not in started, f"{key} missing native roll source")
        parent = records[row.parent_id]
        state = records[key]["state"]
        pitch = parent["state"]["elevator_deg"] + row.pitch_offset_deg
        right_min, right_max = stops["right"]
        left_min, left_max = stops["left"]
        # Positive differential deflects the right elevon down and the left up.
        low = max(right_min - pitch, pitch - left_max)
        high = min(right_max - pitch, pitch - left_min)
        require(low > high, f"{key} feasible roll is missing its returned native source")
        require(parent["state"]["status"] == "supported"
                and accounted[row.parent_id]["source_ids"]
                and state["parent_state_sha256"] == parent["observation_hashes"]["full"]
                and state["parent_supported"] is True and not state["attempts"]
                and state["assessment"] == "fail" and state["status"] == "supported"
                and _close(state["sign"], row.sign) and _close(state["helix"], row.helix_target)
                and _close(state["band_offset_deg"], row.pitch_offset_deg)
                and all(_close(state["parent_observation"][field], parent["state"][field])
                        for field in ("state_id", "status", "elevator_deg", "alpha_deg"))
                and _close(state["pitch_deg"], pitch)
                and _close(state["available_roll_range_deg"], (low, high))
                and _close(state["travel_margin_deg"], high - low)
                and all(event["counts"][name] == 0 for name in ("native_invocations", "operating_points", "process_starts")),
                f"{key} analytical roll failure evidence or verdict")
        analytical[key] = {"pitch_deg": pitch, "margin_deg": high - low}
    return analytical


def audit_wire(capture, expected, governors, analytical):
    events, preview, result = capture.events, capture.preview, capture.result
    planned = indexed(preview["cases"], "case_id")
    source = indexed([row for row in events if row["event"] == "native_started"], "attempt_id")
    closed = indexed([row for row in events if row["event"] == "native_finished"], "attempt_id")
    require(source.keys() == closed.keys(), "wire native start/reap inventory")
    aliases = indexed([row for row in events if row["event"] == "native_reused"], "case_id")
    require({key: row["source_case_id"] for key, row in aliases.items()} == preview["aliases"], "wire alias ledger")
    records = result["mission_result"]["records"]
    for key, alias in aliases.items():
        producer = alias["source_case_id"]
        native = source.get(alias["source_id"], {})
        require(key != producer and producer in expected and key in expected
                and expected[key].physical_sha256 == expected[producer].physical_sha256
                and expected[key].mode == expected[producer].mode == "off"
                and native.get("case_id") == producer and alias["work_id"] == native.get("work_id") == producer
                and planned[key]["alias_of"] == producer and producer in planned[key]["depends_on"]
                and records[key]["shared_from"] == producer and records[key]["execution"] == "reused"
                and not any(row["case_id"] == key for row in source.values()), "alias changes physical work")
    require({key: row.get("alias_of") for key, row in planned.items() if row.get("alias_of")} == preview["aliases"]
            and {key for key, row in records.items() if row["execution"] == "reused"} == aliases.keys(),
            "alias metadata disagrees with wire")
    # Project the explicit installed vocabulary into the unchanged M8 example
    # checker after independently binding the case-scoped operating points.
    p, r, projected = deepcopy((preview, result, events))
    points, work_ids = {}, {}
    stage_counts = Counter()
    processes_by_case = Counter()
    points_by_case = Counter()
    for identity, start in source.items():
        finish = closed[identity]
        require(all(start.get(key) == finish.get(key) for key in ("method", "case_id", "work_id", "pid"))
                and finish["sequence"] > start["sequence"] and finish["status"] == "returned"
                and ("retry_of" not in finish or finish.get("retry_of") == start.get("retry_of"))
                and finish.get("returncode") == 0, "native identity or cleanup")
        method = start["method"]
        case = start["case_id"]
        processes_by_case[case] += 1
        if method == "avl":
            require(case in expected and planned[case]["operation"].startswith("stock AVL")
                    and start["work_id"] == case
                    and all(start.get(key) == finish.get(key) for key in ("operating_point", "start_ticks"))
                    and all(start.get(key) == finish.get(key) and len(start.get(key, "")) == 64
                            for key in ("command_sha256", "lattice_sha256"))
                    and finish.get("point_returned") is True, "AVL finished a different native point")
            work_ids[identity] = "/".join(start[key] for key in ("work_id", "command_sha256", "lattice_sha256"))
            points_by_case[case] += 1
        else:
            phase = case.removeprefix("flow5.")
            stage = start["work_id"].rsplit(".", 1)[-1]
            require(method == "flow5" and case == f"flow5.{phase}" and phase in governors
                    and stage in {"bracket", "direct"} and start["work_id"] == f"{case}.{stage}"
                    and start["source_case_id"] == finish["source_case_id"] == governors[phase], "Flow5 native source or method")
            expected_points = len(result["flow5"]["comparisons"][phase]["bracket"]) if stage == "bracket" else 1
            require(start["operating_points"] == finish["operating_points"]
                    == finish["operating_points_completed"] == expected_points, "Flow5 process/point count mismatch")
            stage_counts[phase, stage] += 1
            points[identity] = (expected_points, expected_points)
            work_ids[identity] = start["work_id"]
            points_by_case[case] += expected_points
    for case, count in processes_by_case.items():
        require(count <= planned[case]["max_native_invocations"]
                and points_by_case[case] <= planned[case]["max_native_operating_points"],
                f"{case} per-case native allowance exceeded")
    require(stage_counts == Counter({(phase, stage): 1 for phase in governors for stage in ("bracket", "direct")}),
            "Flow5 bracket/direct process inventory")
    require(len(set(work_ids.values())) == len(work_ids), "repeated fresh native work identity")
    for envelope in (p, r):
        rows = indexed(envelope["cases"], "case_id")
        for row in rows.values():
            row["operation"] = OPERATIONS.get(row["operation"], row["operation"])
            if row["case_id"] in analytical:
                row["operation"] = "analytical roll travel failure"
            if row["category"] == "grid":
                row["category"] = "cg"
        for key, alias in aliases.items():
            rows[key]["condition"] = rows[alias["source_case_id"]]["condition"]
    for row in projected:
        if row["event"] in {"native_started", "native_finished"}:
            row["work_id"] = work_ids[row["attempt_id"]]
            if row["method"] == "avl":
                row["method"] = "AVL"
        elif row["event"] == "native_reused":
            row["work_id"] = work_ids[row["source_id"]]
    contract = audit_exchange(p, projected, r, native_point_counts=points)
    require(sum(points[item][0] for item in points) + len(source) - len(points)
            == contract["counters"]["native_operating_points_attempted"], "independent native operating-point total")
    count_by_method = result["work"]["method_counts"]
    retries = Counter(row["method"] for row in source.values() if row.get("retry_of") is not None)
    require(result["counts"] == count_by_method
            and count_by_method["avl"]["retries"] == retries["avl"]
            and result["flow5"]["counts"]["retries"] == retries["flow5"]
            and count_by_method["logical_cases_reused"] == len(aliases), "retry, alias or method count indicators disagree")
    require(count_by_method["avl"]["process_starts"] == len(source) - len(points)
            and count_by_method["avl"]["operating_points"] == len(source) - len(points)
            and count_by_method["avl"]["native_invocations"] == len(source) - len(points)
            and count_by_method["avl"]["native_attempts_started"] == len(source) - len(points)
            and count_by_method["avl"]["native_attempts_reaped"] == len(closed) - len(points)
            and count_by_method["flow5"]["process_starts"] == len(points)
            and result["flow5"]["counts"]["operating_points"] == sum(value[0] for value in points.values()),
            "finished method counters")
    return contract


def audit(capture):
    arguments = capture.request["arguments"]
    revision = arguments["candidate_revision"]
    require(revision in ARCHIVES, "not a pinned public DIRECT revision")
    mission, expected, model, clearance, intent = independent_input(revision, arguments["mission_declaration"])
    audit_identity(capture, mission)
    mass = audit_roster(capture, mission, expected, model, clearance)
    audit_coverage(capture, intent, expected)
    governors = audit_flow5(capture, expected, mission)
    flow5_enabled = capture.result["flow5"]["enabled"]
    analytical = analytical_roll_failures(capture, expected, mission)
    contract = audit_wire(capture, expected, governors if flow5_enabled else {}, analytical)
    if revision == "b06":
        for row in (*capture.result["cases"], *capture.events):
            if row.get("support") == "direct":
                require("reason_code" not in row, "corrected B06 successful row retained an optional reason code")
    observations = indexed([row for row in capture.events if row["event"] == "observation"], "milestone")
    expected_milestones = {"geometry", "low_speed", "aerodynamic", "provisional_cg", "launch", "complete_cg"}
    require(observations.keys() == expected_milestones, "DIRECT observation milestones")
    require(observations["provisional_cg"]["provisional"] and not observations["complete_cg"]["provisional"]
            and set(observations["complete_cg"]["source_ids"]) == {
                key for key, row in expected.items() if row.phase in {"cruise", "grid"}
            }, "complete CG coverage or provisional status")
    retractions = [row for row in capture.events if row["event"] == "retraction"]
    require(len(retractions) == 1 and retractions[0]["observation_id"] == observations["provisional_cg"]["observation_id"]
            and retractions[0]["replacement_id"] == observations["complete_cg"]["observation_id"]
            and observations["provisional_cg"]["sequence"] < retractions[0]["sequence"] < observations["complete_cg"]["sequence"],
            "complete CG did not supersede the provisional observation")
    for milestone, row in observations.items():
        require(capture.receipt["progress_received_s"][f"{milestone}_s"] == row["received_s"],
                f"{milestone} wire/client receipt time")
    require(capture.receipt["progress_received_s"]["committed_s"] == capture.events[-1]["received_s"]
            and capture.receipt["received_s"] >= capture.events[-1]["received_s"], "terminal client receipt chronology")
    vsm = capture.result["vsm"]
    vsm_row = next(row for row in capture.result["cases"] if row["case_id"] == "low-speed.vsm")
    require(vsm_row["support"] == "unresolved" and vsm["counts"]["native_calls"] == vsm["dispatch"]["native_invocations"]
            == capture.result["work"]["method_counts"]["vsm"]["native_invocations"]
            and 0 < vsm["counts"]["supported_states"] < vsm["counts"]["attempted_states"]
            <= capture.preview["work_bounds"]["vsm_operating_points"], "VSM independent diagnostic counts")
    return dict(
        revision=revision, wire_events=len(capture.events), core_cases=len(expected), public_cases=len(capture.result["cases"]),
        independently_bound_mass=mass, contract=contract, flow5_governors=governors, flow5_dispatched=flow5_enabled,
        analytical_roll_failures=analytical,
        unresolved=[row["case_id"] for row in capture.result["cases"] if row["support"] == "unresolved"],
        vsm={key: vsm["counts"][key] for key in ("attempted_states", "supported_states", "native_calls")},
        null_success_reason_codes=sum(row["support"] == "direct" and "reason_code" in row and row["reason_code"] is None
                                      for row in capture.result["cases"]),
        milestones_s={name: row["received_s"] for name, row in observations.items()},
        client_final_receipt_s=capture.receipt["received_s"], solver_dispatches=0,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", nargs="?", choices=sorted(ARCHIVES), default="b19")
    args = parser.parse_args()
    print(json.dumps(audit(load_capture(args.revision)), indent=2, sort_keys=True))
