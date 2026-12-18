"""Compare public M7 screens with historical arms, paired work, or a screened shape."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import ExitStack
import gzip
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path

from tools.fw_m4_public import checked_index, read_manifest
from tools.fw_m4_public_store import Store


M5_RELEASE = Path("docs/studies/fw-integration/m5/original/release")
M5_ARMS = {"direct": "cold-queue-direct", "reduced": "cold-queue-powered-roll"}
ATMOSPHERE_FIELDS = ("pressure_pa", "temperature_k", "density_kg_m3", "dynamic_viscosity_pa_s")
AIR_METRICS = {
    "lift_n": ("N", .1), "alpha_deg": ("deg", .25), "elevator_deg": ("deg", .25),
    "aileron_deg": ("deg", .25), "gamma_deg": ("deg", .25), "normal_residual_n": ("N", None),
    "pitch_residual_nm": ("N m", None), "moment_body_nm": ("N m", .02),
    "force_body_n": ("N", None), "thrust_n": ("N", None), "thrust_body_n": ("N", None),
    "thrust_moment_body_nm": ("N m", .02),
}
ADDITIONAL_METRICS = {
    "modeled_drag_n": ("N", None), "electrical_power_w": ("W", None),
    "axial_excess_n": ("N", None), "climb_rate_m_s": ("m/s", .1),
}
ROLL_METRICS = {"required_roll_deg": ("deg", .25), "travel_margin_deg": ("deg", .25),
                "pitch_deg": ("deg", .25), "parent_lift_n": ("N", None)}
STATIC_METRICS = {"thrust_n": ("N", None), "thrust_to_weight": ("1", None)}
VECTOR_FIELDS = {"moment_body_nm", "force_body_n", "thrust_body_n", "thrust_moment_body_nm"}
AXIS_SCALARS = {"lift_n", "modeled_drag_n", "normal_residual_n", "axial_excess_n", "alpha_deg", "pitch_residual_nm"}
REFERENCE_FIELDS = {"thrust_moment_body_nm", "moment_body_nm", "pitch_residual_nm"}
BODY_AXES = ["forward", "right", "down"]
WIND_AXES = ["along velocity", "right at zero sideslip", "down normal to velocity"]
DECISION_FIELDS = ("assessment", "conditional", "evidence_resolved", "expected_status", "worst_status")
STABILITY_METRICS = {
    "Cn_beta_per_rad": (("W6", "evidence", "Cn_beta_per_rad"), "1/rad", .005),
    "Cl_beta_per_rad": (("W6", "evidence", "Cl_beta_per_rad"), "1/rad", .005),
    "dutch_roll_damping_ratio": (("W12", "evidence", "expected", "dutch_roll_damping_ratio"), "1", .005),
    "roll_time_constant_s": (("W12", "evidence", "expected", "roll_time_constant_s"), "s", None),
    "spiral_time_to_double_s": (("W12", "evidence", "expected", "spiral_time_to_double_s"), "s", None),
}
STATUS_FIELDS = ("status", "aero_status", "assessment", "gap")


def value(record, *keys):
    for key in keys:
        if not isinstance(record, dict):
            return None
        record = record.get(key)
    return record


def pick(record, keys):
    return {key: (record or {}).get(key) for key in keys}


def finite(number):
    return type(number) in (int, float) and isfinite(number)


def vector(data):
    return isinstance(data, (tuple, list)) and len(data) == 3 and all(map(finite, data))


def equal(a, b):
    if finite(a) and finite(b):
        return isclose(a, b, abs_tol=1e-10, rel_tol=1e-10)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equal(a[key], b[key]) for key in a)
    if isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    return a == b


def load_m5(release, label):
    stamp = read_manifest(release)
    sample = stamp["campaigns"]["m5"]["samples"][label]
    files = sample["files"]
    with ExitStack() as stack:
        store = Store(release.resolve(), None, stamp, stack)
        data = json.loads(gzip.decompress(store.fetch(files["result.json.gz"])))
        checked_index(data, sample)
        client = json.loads(store.fetch(files["client.json"]))
        if client["label"] != label or client["result_sha256"] != files["result.json.gz"]:
            raise ValueError("Sealed M5 receipt does not match the requested run")
        vsm_blob = value(data, "vsm", "blob")
        vsm = json.loads(store.fetch(vsm_blob)) if vsm_blob else None
    return dict(data=data, client=client, vsm=vsm, label=label, digest=files["result.json.gz"])


def load_m7(source):
    source = source.resolve(strict=True)
    client, response = None, None
    if source.is_dir() and (source / "receipt.json").is_file():
        receipt = json.loads((source / "receipt.json").read_bytes())
        response_bytes = (source / "response.json").read_bytes()
        if receipt["is_error"] or receipt["response_sha256"] != sha256(response_bytes).hexdigest():
            raise ValueError("The M7 client response is failing or lacks its recorded content binding")
        client = receipt
        response = json.loads(response_bytes)
        result = value(response, "evidence", "result") or response.get("result")
        if response.get("status") not in ("completed", "partial") or not result:
            raise ValueError("Comparison needs a committed public M7 result")
        source = Path(result).resolve(strict=True)
    raw = source.read_bytes()
    data = json.loads(raw)
    if data.get("schema") != "fw-routine-result-v1" or data.get("status") not in ("completed", "partial"):
        raise ValueError("Invalid saved M7 routine record")
    if client is not None and (data["run_id"] != response["run_id"]
                              or data["plan_fingerprint"] != response["plan_fingerprint"]):
        raise ValueError("The M7 receipt and saved result identities disagree")
    vsm = data.get("vsm")
    if key := (vsm or {}).get("blob"):
        from planeopt.fw_successor_routine_store import read_object

        vsm = json.loads(read_object(source.parent, key))
    return dict(data=data, client=client, response_timing=value(response, "timing"),
                response_identity=pick(response, ("revision", "configuration", "status")) if response else None,
                vsm=vsm, label=data["run_id"], digest=sha256(raw).hexdigest(), source=source)


def native_info(state):
    """Identify relevant native conventions without using installed thrust as an AVL input."""
    native = state.get("aerodynamic_input", state.get("condition")) or {}
    load = state.get("loads") or {}
    reference = value(state, "avl", "reference") or {}
    return dict(
        alpha_deg=value(load, "state", "alpha_deg"),
        axes=pick(load.get("axes"), ("body", "wind", "geometry")),
        reference=pick(reference, ("point_geometry_m", "actual_cg_geometry_m", "dimensions")),
        solver=value(load, "solver", "method"), declared_inviscid_input=pick(native, ("model", "power_mode", "thrust_n")),
        moment_about_cg_nm=value(state, "avl", "moment", "body_about_cg_nm"),
        raw_force_body_n=value(load, "totals", "force_body_n"),
    )


def installation_frame(mission):
    installed = mission["installation"]
    if motor := installed.get("motor"):
        return motor.get("thrust_axis_xyz"), motor.get("thrust_point_xyz_m")
    return installed.get("thrust_axis"), installed.get("thrust_point_xyz_m")


def propulsion(row, mission, routine):
    state = row.get("state", {})
    thrust = state.get("thrust_n")
    if not finite(thrust) or row["mode"] in ("static", "roll"):
        return None
    calculated = {}
    thrust_vector, thrust_moment = state.get("thrust_body_n"), state.get("thrust_moment_body_nm")
    if row["mode"] == "off" and (thrust != 0 or not equal(thrust_vector, [0., 0., 0.])):
        calculated["off_nonzero_thrust"] = thrust
    if routine:
        installed = state.get("installed_propulsion") or {}
        input_state = state.get("aerodynamic_input") or {}
        if any(not equal(state.get(name), installed.get(name))
               for name in ("thrust_n", "thrust_body_n", "thrust_moment_body_nm")):
            calculated["installed_propulsion_disagreement"] = True
        if "thrust_n" in input_state or "power_mode" in input_state:
            calculated["aerodynamic_input_carries_installed_thrust"] = True
    elif thrust > 0 and value(state, "condition", "power_mode") == "off":
        calculated["legacy_metadata_ambiguity"] = "Legacy native metadata describes the inviscid input; state carries thrust"
    axis, point = installation_frame(mission)
    cg = value(row, "condition", "cg_xyz_m")
    if not all(map(vector, (axis, point, cg, thrust_vector, thrust_moment))):
        return dict(calculated, missing_force_or_moment_basis=True)
    x, y, z = (t - c for t, c in zip(point, cg))
    fx, fy, fz = (thrust * scalar for scalar in axis)
    force = [-fx, fy, -fz]
    moment = [-(y*fz-z*fy), z*fx-x*fz, -(x*fy-y*fx)]
    base = native_info(state)
    if not equal(thrust_vector, force) or not equal(thrust_moment, moment):
        calculated["installed_force_or_moment_disagreement"] = True
    for key, native, applied in (("force_body_n", base["raw_force_body_n"], force),
                                 ("moment_body_nm", base["moment_about_cg_nm"], moment)):
        if not vector(native) or not equal(state.get(key), [a + b for a, b in zip(native, applied)]):
            calculated[f"integrated_{key}_disagreement"] = True
    return dict(calculated, applied_thrust_n=thrust, reconstructed_force_body_n=force,
                reconstructed_moment_body_nm=moment)


def expected_metrics(row):
    state = row.get("state", {})
    supported = state.get("status") == "supported"
    if row["phase"] == "roll":
        required = {"required_roll_deg", "parent_lift_n", "pitch_deg"} if state.get("attempts") and supported else set()
        return ROLL_METRICS, required
    if row["phase"] == "static":
        return STATIC_METRICS, set(STATIC_METRICS) if supported else set()
    required = set(AIR_METRICS) if supported or state.get("aero_status") == "supported" else set()
    if supported and row["mode"] in ("level", "steady"):
        required.update(("electrical_power_w", "modeled_drag_n", "axial_excess_n"))
        if row["mode"] == "steady":
            required.add("climb_rate_m_s")
    return AIR_METRICS | ADDITIONAL_METRICS, required


def metric_values(row):
    state = row.get("state", {})
    return dict(state, **(state.get("reduction_estimate") or {})) if row.get("execution") == "estimate-only" else state


def compare_metrics(first, second, comparable):
    a, b = metric_values(first), metric_values(second)
    specification, expected = expected_metrics(first)
    _, expected_second = expected_metrics(second)
    reference, axes = comparable
    metrics = {}
    for key, (units, tolerance) in specification.items():
        left, right = a.get(key), b.get(key)
        if left is right is None and key not in expected | expected_second:
            continue
        row = dict(first=left, second=right, units=units, tolerance=tolerance)
        if left is None or right is None:
            row["status"] = "missing"
        elif (value(a, "units", key) not in (None, units) or value(b, "units", key) not in (None, units)
              or key in AXIS_SCALARS and not axes
              or key in VECTOR_FIELDS and (not axes or not vector(left) or not vector(right))
              or key in REFERENCE_FIELDS and not reference):
            row["status"] = "incompatible"
        elif key in VECTOR_FIELDS:
            row["difference"] = [v - u for u, v in zip(left, right)]
        elif finite(left) and finite(right):
            row["difference"] = right - left
            if key == "electrical_power_w":
                row["tolerance"] = abs(left) * .05
        else:
            row["status"] = "incompatible"
        if "difference" in row:
            difference = row["difference"]
            maximum = max(map(abs, difference)) if isinstance(difference, list) else abs(difference)
            bound = row["tolerance"]
            row["status"] = "compared" if bound is None else "outside" if maximum > bound else "within"
        metrics[key] = row
    return metrics



def check_metrics(a, b):
    left, right = a.get("checks", {}), b.get("checks", {})
    scalar_margins = ("margin", "expected_margin", "worst_margin", "best_margin")
    results = {}
    for key in sorted(left.keys() | right.keys()):
        checks = left.get(key, {}), right.get(key, {})
        units = [check.get("units") for check in checks]
        for metric in scalar_margins:
            readings = [check.get(metric) for check in checks]
            if readings == [None, None]:
                continue
            result = dict(first=readings[0], second=readings[1], units=units)
            if any(reading is None for reading in readings):
                result["status"] = "missing"
            elif not all(map(finite, readings)) or not units[0] or units[0] != units[1]:
                result["status"] = "incompatible"
            else:
                result.update(status="compared", difference=readings[1] - readings[0])
            results[f"{key}.{metric}"] = result
    for name, (path, units, tolerance) in STABILITY_METRICS.items():
        readings = [value(checks, *path) for checks in (left, right)]
        if readings == [None, None] and not any(value(checks, path[0], "assessment") in ("pass", "marginal", "fail")
                                                for checks in (left, right)):
            continue
        result = dict(first=readings[0], second=readings[1], units=units, tolerance=tolerance)
        if any(reading is None for reading in readings):
            result["status"] = "missing"
        elif not all(map(finite, readings)):
            result["status"] = "incompatible"
        else:
            change = readings[1] - readings[0]
            result.update(difference=change, status="compared" if tolerance is None else
                          "outside" if abs(change) > tolerance else "within")
        results[name] = result
    return results

def logical_key(row):
    """Join logical purposes first and use physical atmosphere to resolve historical day labels."""
    condition = row["condition"]
    atmosphere = condition["atmosphere"]
    atmospheric_values = tuple(round(atmosphere[key], 12) for key in ATMOSPHERE_FIELDS)
    role = row["id"].split(".", 1)[1]
    return role, condition["mass_case"], *atmospheric_values


def case_index(run):
    result = run["data"]
    rows = result["mission_result"]["records"]
    declared = {case["case_id"]: case for case in result.get("cases", ())
                if case.get("category") in {"static", "launch", "cruise", "fast", "grid", "roll"}}
    extras = set(rows) - set(declared) if declared else set()
    if extras:
        raise ValueError(f"Saved evidence is outside the M7 plan: {sorted(extras)}")
    index = {}
    for identity in dict.fromkeys([*declared, *rows]):
        preview = declared.get(identity, {})
        row = rows.get(identity) or dict(id=identity, phase=preview["category"], mode=preview["mode"],
                                        condition=preview["condition"], execution="missing", state={})
        key = logical_key(row)
        if key in index:
            raise ValueError(f"Ambiguous case keys for {identity} and {index[key]['id']}")
        index[key] = row
    return index


def _physical(row):
    return pick(row["condition"], ("speed_m_s", "mass_kg", "cg_xyz_m", "battery_x_m", "climb_path_limit_deg",
                                  "climb_target_m_s"))


def case_delta(first, second, arms, shape):
    a, b = native_info(first.get("state", {})), native_info(second.get("state", {}))
    physical = _physical(first), _physical(second)
    physical_differences = {key: (physical[0][key], physical[1][key]) for key in physical[0]
                            if not equal(physical[0][key], physical[1][key])}
    allowed_changes = {"mass_kg", "cg_xyz_m"} if shape and first["phase"] != "grid" else set()
    compatible = not (physical_differences.keys() - allowed_changes)
    axes_match = a["axes"] == b["axes"] and a["axes"]["body"] == BODY_AXES and a["axes"]["wind"] == WIND_AXES
    reference_match = (vector(a["reference"]["point_geometry_m"]) and vector(b["reference"]["point_geometry_m"])
                       and bool(a["reference"]["dimensions"]) and equal(a["reference"], b["reference"]))
    records = (first, second)
    summaries = [pick(row.get("state"), STATUS_FIELDS) for row in records]
    assessments = [{key: pick(check, DECISION_FIELDS) for key, check in row.get("checks", {}).items()}
                   for row in records]
    support = [value(row, "state", "profile", "coverage") for row in records]
    phase = first["phase"]
    metrics = (compare_metrics(first, second, (reference_match, axes_match)) | check_metrics(first, second)
               if compatible else {})
    propulsion_results = [propulsion(row, arm["data"]["mission"], arm["data"].get("schema") == "fw-routine-result-v1")
                          for row, arm in zip(records, arms)]
    return dict(
        first_id=first["id"], second_id=second["id"], phase=phase, mode=first["mode"],
        matched_operating_inputs=compatible, physical_input_differences=physical_differences,
        native_axes_match=axes_match if a["axes"]["body"] or b["axes"]["body"] else None,
        native_reference_match=reference_match if a["reference"]["dimensions"] or b["reference"]["dimensions"] else None,
        execution=[row.get("execution") for row in records], declared_gaps=[row.get("dispatch_gap") for row in records],
        support=summaries, support_changed=not equal(*summaries), profile_coverage=support,
        profile_coverage_changed=not equal(*support), checks=assessments, checks_changed=not equal(*assessments),
        metrics=metrics, propulsion=propulsion_results, counts=[row.get("counts") for row in records],
        roll=pick(first, ("sign", "edge", "parent")) if phase == "roll" else None,
    )


def governors(records):
    result = {}
    for row in records:
        if row["phase"] != "roll":
            continue
        sign, edge = row["sign"], row["edge"]
        speed = row["condition"]["speed_m_s"]
        key = f"{speed:g} m/s, {sign:+d}, {edge}" if finite(speed) else f"undeclared speed, {sign:+d}, {edge}"
        margin = value(row, "state", "travel_margin_deg")
        group = result.setdefault(key, dict(requested=0, direct_margins=0, unresolved_authority=0,
                                           diagnostic_governor=None, supported_authority_governor=None))
        group["requested"] += 1
        if row.get("execution") != "dispatched" or not finite(margin):
            continue
        state = row["state"]
        supported = (state.get("assessment") in ("pass", "marginal", "fail") and state.get("status") == "supported"
                     and state.get("parent_supported") is True)
        group["direct_margins"] += 1
        if not supported:
            group["unresolved_authority"] += 1
        proposed = {"case_id": row["id"], "margin_deg": margin, "assessment": state.get("assessment"),
                    "parent_supported": state.get("parent_supported")}
        labels = ("diagnostic_governor", "supported_authority_governor") if supported else ("diagnostic_governor",)
        for label in labels:
            current = group[label]
            if current is None or (margin, row["id"]) < (current["margin_deg"], current["case_id"]):
                group[label] = proposed
    return result


def reduction_switches(data):
    if data.get("schema") != "fw-routine-result-v1":
        return data.get("switches", [])
    bound = value(data, "bindings", "experiment", "reductions")
    return bound if bound is not None else value(data, "mission_result", "identity_data", "reduction", "switches") or []


def observations(run, *, include_m7_reductions=True):
    data = run["data"]
    flow = data.get("flow5") or {}
    vsm = run["vsm"] or data.get("vsm") or {}
    samples = [pick(row, ("id", "alpha_deg", "operating_supported", "numerical_status", "failure_reason", "lift_n"))
               for row in vsm.get("samples", [])]
    comparisons = {key: pick(row, ("case_id", "status", "reason", "pitch_discrepancy", "lift_error_n",
                                  "induced_drag_delta_n", "axial_tolerance_crossed", "counts"))
                   for key, row in flow.get("comparisons", {}).items()}
    summary = data["mission_result"]["report"]
    return dict(
        label=run["label"], digest=run["digest"], revision=data["mission"]["revision"],
        configuration=data.get("configuration"),
        reduction_switches=reduction_switches(data) if include_m7_reductions else data.get("switches", []),
        bindings=data.get("bindings") or data["mission_result"]["identity_data"].get("solver"),
        timing=dict(client=run["client"], service=data.get("timing"), cleanup_s=data.get("cleanup_s"),
                    phase_intervals=data.get("phase_intervals"), publication_partition_s=data.get("partition_s"),
                    measurement_scope="committed client receipts" if run["client"] else "saved service counters"),
        work=data.get("work") or data.get("counts"), omitted=data.get("omissions", data["mission_result"].get("omitted")),
        grid=summary.get("grid"),
        requirements={key: pick(row, ("assessment", "governing_case", "governing_direct_setting", "reason"))
                      for key, row in summary.get("requirements", {}).items()},
        vsm=dict(pick(vsm, ("status", "reason", "condition", "counts")), samples=samples),
        flow5=dict(selection=flow.get("selection"), comparisons=comparisons, counts=flow.get("counts")),
    )


def reconcile(first, second, *, shape=False):
    left, right = case_index(first), case_index(second)
    pairs = [case_delta(row, right[key], (first, second), shape) for key, row in left.items() if key in right]
    counts = Counter(metric["status"] for case in pairs for metric in case["metrics"].values())
    summaries = [observations(arm, include_m7_reductions=not shape) for arm in (first, second)]
    mapping = {pair["first_id"]: pair["second_id"] for pair in pairs}
    reqs = summaries[0]["requirements"], summaries[1]["requirements"]
    requirements = {}
    for requirement in sorted(reqs[0].keys() | reqs[1].keys()):
        before, after = (report.get(requirement, {}) for report in reqs)
        before_case, after_case = before.get("governing_case"), after.get("governing_case")
        requirements[requirement] = dict(
            first=before, second=after, assessment_changed=before.get("assessment") != after.get("assessment"),
            matched_governor=mapping.get(before_case) == after_case if before_case and after_case else None,
        )
    return dict(
        first=summaries[0], second=summaries[1], first_cases=len(left), second_cases=len(right),
        matching_logical_roles=len(pairs), compatible_physical_inputs=sum(row["matched_operating_inputs"] for row in pairs),
        first_only=sorted(left[key]["id"] for key in left.keys() - right.keys()),
        second_only=sorted(right[key]["id"] for key in right.keys() - left.keys()),
        metric_status_counts=dict(counts), pairs=pairs, requirement_comparison=requirements,
        signed_roll_governors=[governors(index.values()) for index in (left, right)],
    )



def require_b19_screen(run, configuration=None):
    data = run["data"]
    if data.get("revision") != "b19" or value(data, "mission", "revision") != "b19":
        raise ValueError("B19 comparison requires the B19 revision and mission")
    if data.get("status") != "completed" or data.get("parent_run_id") is not None:
        raise ValueError("B19 comparison requires a completed screen")
    if run.get("response_identity") and run["response_identity"] != pick(data, ("revision", "configuration", "status")):
        raise ValueError("The B19 client receipt and saved screen have different revision, method or status")
    if configuration is not None and value(data, "configuration", "id") != configuration:
        raise ValueError(f"Expected the {configuration} B19 screen")


def case_evidence(data):
    records = data["mission_result"]["records"]
    result = {}
    for case in data["cases"]:
        key = case["case_id"]
        record = records.get(key, {})
        state, counts = record.get("state", {}), record.get("counts", {})
        execution = record.get("execution")
        if case["support"] in ("missing", "excluded"):
            kind = case["support"]
        elif execution in ("estimate-only", "reused"):
            kind = execution
        elif state.get("powered_prediction") is not None:
            kind = "bounded-powered"
        elif case["category"] in ("geometry", "vsm", "flow5", "static"):
            kind = case["category"]
        else:
            kind = "direct" if execution == "dispatched" else execution or "missing"
        result[key] = dict(kind=kind, support=case["support"], category=case["category"], execution=execution,
                           reason=case.get("reason"), native_process_starts=counts.get("process_starts", 0) if record else None,
                           native_operating_points=counts.get("operating_points", 0) if record else None,
                           direct_evaluations=counts.get("direct_evaluations"), shared_from=record.get("shared_from"),
                           estimate_observation_id=case.get("estimate_observation_id"),
                           estimate_run_id=case.get("estimate_run_id"),
                           estimate_parent_state_sha256=state.get("parent_state_sha256") if kind == "estimate-only" else None)
    return result


def estimate_ledger(run, cases):
    data = run["data"]
    terminals = {key: row["estimate_observation_id"] for key, row in cases.items() if row["kind"] == "estimate-only"}
    reported = value(data, "work", "actual", "estimates_published")
    method_count = value(data, "work", "method_counts", "selective_roll", "estimate_only")
    result = dict(terminal=terminals, reported_publications=reported, reported_terminal=method_count,
                  terminal_count_matches=(method_count == len(terminals) if method_count is not None else None))
    trace = data.get("scheduler_evidence") or {}
    path = run["source"].parent / "scheduler.json"
    if trace.get("file") != path.name or not path.is_file() or path.resolve() != path:
        return dict(result, trace_status="unavailable", reason="The bound scheduler evidence is unavailable")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != trace.get("sha256"):
        return dict(result, trace_status="unavailable", reason="The scheduler evidence SHA-256 differs")
    events = value(json.loads(raw), "events", "native_and_observations")
    if not isinstance(events, list):
        return dict(result, trace_status="unavailable", reason="The scheduler evidence has no observation stream")
    published, active, retractions, errors = {}, set(), [], []
    finalized, finalized_ids = {}, set()
    for event in events:
        name, identifier = event.get("event"), event.get("observation_id")
        if name == "observation" and event.get("observation_kind") == "signed-roll-estimate":
            if identifier in published or not identifier:
                errors.append("Missing or repeated signed estimate observation ID")
            published[identifier] = event
            active.add(identifier)
        elif name == "retraction" and identifier in published:
            if identifier not in active or identifier in finalized_ids:
                errors.append(f"Repeated or post-finalization signed estimate retraction: {identifier}")
            active.discard(identifier)
            retractions.append(dict(observation_id=identifier, reason=event.get("reason")))
        elif name == "case_accounted" and (event.get("execution") == "estimate-only" or "estimate_observation_id" in event):
            key, final_id = event.get("case_id"), event.get("estimate_observation_id")
            if not isinstance(key, str) or not key:
                errors.append("A signed estimate finalization has no case ID")
                continue
            if (event.get("execution") != "estimate-only" or final_id not in active or final_id in finalized_ids
                    or published.get(final_id, {}).get("case_id") != key or key not in terminals):
                errors.append(f"Invalid signed estimate finalization: {key}")
            finalized.setdefault(key, []).append(final_id)
            finalized_ids.add(final_id)
    invalid = []
    for key, identifier in terminals.items():
        case = cases[key]
        observation = published.get(identifier, {})
        sources = observation.get("source_ids")
        source_digest = observation.get("source_sha256")
        parent = value(data, "mission_result", "records", key, "parent")
        if (identifier not in active or finalized.get(key) != [identifier] or observation.get("case_id") != key
                or not parent or sources != [parent]
                or case["estimate_run_id"] != data["run_id"] or case["support"] != "estimated" or not source_digest
                or case["native_process_starts"] != 0 or case["native_operating_points"] != 0
                or case["direct_evaluations"] != 0 or source_digest != case["estimate_parent_state_sha256"]
                or source_digest != value(data, "mission_result", "records", parent, "observation_hashes", "full")):
            invalid.append(key)
    return dict(result, trace_status="read", published_count=len(published), retractions=retractions,
                accounted_observation_ids=finalized,
                publication_count_matches=reported == len(published), invalid_terminal_cases=invalid,
                unfinished_observation_ids=sorted(active - set(terminals.values()), key=str), issues=errors)


def measured_change(first, second):
    return dict(direct=first, reduced=second,
                difference=second - first if all(map(finite, (first, second))) else None)


def work_comparison(before, after, cases):
    def ledger(run, evidence):
        data = run["data"]
        work = data.get("work") or {}
        actual, bounds = work.get("actual", {}), work.get("bounds", {})
        methods = work.get("method_counts", {})
        values = dict(actual, avl_process_starts=value(methods, "avl", "native_attempts_started"),
                      avl_process_reaps=value(methods, "avl", "native_attempts_reaped"),
                      avl_operating_points=value(methods, "avl", "operating_points"),
                      avl_trim_iterations=value(methods, "avl", "trim_iterations"),
                      avl_electrical_solves=value(methods, "avl", "electrical_solves"),
                      vsm_library_calls=value(methods, "vsm", "native_invocations"),
                      flow5_process_starts=value(methods, "flow5", "process_starts"),
                      flow5_attempted_operating_points=value(data, "flow5", "counts", "operating_points"),
                      terminal_roll_estimates=sum(row["kind"] == "estimate-only" and row["category"] == "roll"
                                                  for row in evidence.values()),
                      dispatched_roll_settings=sum(row["execution"] == "dispatched" and row["category"] == "roll"
                                                   for row in evidence.values()))
        for key in ("direct_checks", "native_points", "electrical_lookups", "local_iterations"):
            values[f"powered_prediction_{key}"] = (value(methods, "powered_prediction", key)
                                                      if "powered" in reduction_switches(data) else 0)
        ceiling_fields = {"native_processes_started": "native_processes_started",
                          "native_operating_points_attempted": "max_native_operating_points",
                          "native_retries_started": "native_retries_started", "vsm_library_calls": "vsm_native_invocations"}
        within_ceiling = {key: (values[key] <= bounds[bound]
                                if all(map(finite, (values.get(key), bounds.get(bound)))) else None)
                          for key, bound in ceiling_fields.items()}
        accounting = {"process_starts_reconcile_with_reaps": [actual.get("native_processes_started"),
                                                               actual.get("native_processes_reaped")],
                      "planned_cases_reconcile_with_accounted": [actual.get("logical_cases_planned"),
                                                                 actual.get("logical_cases_accounted")]}
        checks = {key: first == second if all(map(finite, (first, second))) else None
                  for key, (first, second) in accounting.items()}
        matched_methods = (values["avl_process_starts"], values["flow5_process_starts"], actual.get("native_processes_started"))
        checks["avl_and_flow5_starts_match_process_total"] = (sum(matched_methods[:2]) == matched_methods[2]
                                                             if all(map(finite, matched_methods)) else None)
        return values, dict(within_published_ceiling=within_ceiling, **checks)

    left, left_checks = ledger(before, cases[0])
    right, right_checks = ledger(after, cases[1])
    return dict(delta={key: measured_change(left.get(key), right.get(key)) for key in sorted(left.keys() | right.keys())},
                direct_checks=left_checks, reduced_checks=right_checks)


def client_timing(run):
    data = run["data"]
    saved = data.get("timing") or {}
    targets = (("complete_cg", value(run["client"], "progress_received_s", "complete_cg_s"), "complete_cg_target_s"),
               ("final_receipt", value(run["client"], "received_s"), "final_receipt_target_s"))
    return {kind: dict(client_seconds=elapsed, target_seconds=saved.get(target),
                       seconds_over_target=elapsed - saved[target]
                       if all(map(finite, (elapsed, saved.get(target)))) else None)
            for kind, elapsed, target in targets}


def compare_b19_current(before, after):
    require_b19_screen(before, "stock-direct-v1")
    require_b19_screen(after, "stock-reduced-v1")
    direct, reduced = before["data"], after["data"]
    if (reduction_switches(direct) or reduction_switches(reduced) != ["powered", "roll"]
            or value(reduced, "mission_result", "identity_data", "reduction", "switches") != ["powered", "roll"]):
        raise ValueError("Current B19 pair does not bind the expected direct and reduced methods")
    if any(not direct.get(key) or not equal(direct[key], reduced.get(key)) for key in ("input_hashes", "mission_declaration")):
        raise ValueError("Current B19 pair requires the same bound inputs and mission declaration")
    avl = value(direct, "bindings", "solver", "executable_sha256")
    if not avl or any(value(arm, "bindings", "solver", "executable_sha256") != avl
                      or value(arm, "solver_deployment", "avl", "sha256") != avl for arm in (direct, reduced)):
        raise ValueError("Current B19 pair requires the same bound stock AVL executable")
    result = reconcile(before, after)
    evidence = case_evidence(direct), case_evidence(reduced)
    for pair in result["pairs"]:
        first, second = evidence[0][pair["first_id"]], evidence[1][pair["second_id"]]
        pair["evidence_types"] = [first["kind"], second["kind"]]
        pair["includes_estimate_only_evidence"] = any(row["kind"] == "estimate-only" for row in (first, second))
    known = (("mission", ("bindings", "mission_sha256")), ("model_package", ("bindings", "model_sha256")),
             ("diagnostic_methods", ("bindings", "methods")), ("plan_resources", ("plan_fingerprint_input", "resource_policy")))
    binding_comparison = {label: equal(value(direct, *path), value(reduced, *path))
                          if all(value(arm, *path) is not None for arm in (direct, reduced)) else None for label, path in known}
    return dict(
        **result, status="review_required", comparison_scope="one completed B19 pair", stock_avl_sha256=avl,
        binding_comparison=binding_comparison,
        evidence={label: dict(cases=rows, type_counts=dict(Counter(row["kind"] for row in rows.values())),
                              estimates=estimate_ledger(arm, rows))
                  for label, arm, rows in zip(("direct", "reduced"), (before, after), evidence)},
        work_reconciliation=work_comparison(before, after, evidence),
        cruise_stability={label: value(arm, "mission_result", "report", "cruise_stability")
                          for label, arm in (("direct", direct), ("reduced", reduced))},
        timing_observations={label: dict(client_targets=client_timing(arm), response_timing=arm.get("response_timing"))
                             for label, arm in (("direct", before), ("reduced", after))},
        unresolved_qualification=[
            "Existing numerical tolerances describe deltas. Estimate-only evidence requires direct verification for authority.",
            "Review changed support, governing cases, W6/W12, VSM and flow5 outcomes, and native evidence independently.",
            "One B19 pair cannot establish the cold and alternating warm timing sample or second-wing performance.",
        ],
    )



def load_region(arm, key, *, centre, outer):
    from planeopt.fw_results import EvidenceError, inspect_saved

    data = arm["data"]
    run, source = data["run_id"], arm["source"]
    design = source.parent.parent.parent
    case = inspect_saved(design, run, "get_operating_point", case_id=key)
    series = f"{key}:native-strips"
    state = case["case"]["point"].get("state") or {}
    if series not in case["evidence_ids"] or state.get("status") != "supported":
        return dict(status="unresolved", reason="Matched trim lacks verified direct strip support", case_id=key)
    total = region = area = 0.
    cursor = None
    try:
        while True:
            page = inspect_saved(design, run, "get_spanwise_data", case_id=key, evidence_id=series,
                                 fields=["surface", "y_left_m", "y_right_m", "lift_n"], limit=256, cursor=cursor)
            columns = page["columns"]
            if any(columns.get(name) != units for name, units in (("y_left_m", "m"), ("y_right_m", "m"), ("lift_n", "N"))):
                return dict(status="unresolved", reason="Native strip units disagree with the declared integration basis", case_id=key)
            for row in page["rows"]:
                if not row["surface"].lower().startswith("wing"):
                    continue
                lo, hi, force = (row[name] for name in ("y_left_m", "y_right_m", "lift_n"))
                if not all(map(finite, (lo, hi, force))) or hi <= lo:
                    return dict(status="unresolved", reason="Invalid native force or strip span", case_id=key)
                share = max(0., min(hi, centre) - max(lo, -centre))
                outer_share = (max(0., min(hi, -outer) - max(lo, -centre))
                               + max(0., min(hi, centre) - max(lo, outer)))
                area += share
                total += force * share / (hi - lo)
                region += force * outer_share / (hi - lo)
            cursor = page["next_cursor"]
            if cursor is None:
                break
    except EvidenceError as error:
        return dict(status="unresolved", reason=str(error), case_id=key)
    if not isclose(area, 2 * centre, abs_tol=1e-7, rel_tol=0.) or abs(total) <= 1e-4:
        return dict(status="unresolved", reason="Common wing region lacks full strip coverage or meaningful lift", case_id=key)
    return dict(status="integrated", case_id=key, evidence_id=series,
                wing_region_lift_n=total, outer_region_lift_n=region, outer_fraction=region / total)


def shape_proposal_evidence(before, after, comparison):
    from planeopt.fw_results import inspect_saved

    geometry = [inspect_saved(arm["source"].parent.parent.parent, arm["label"], "get_design_geometry")["geometry"]
                for arm in (before, after)]
    joint_mm = [value(view, "candidate", "tip_fin", "joint_plane_right", "point_mm") for view in geometry]
    centre = min(abs(joint[0]) / 1000 for joint in joint_mm) if all(map(vector, joint_mm)) else None
    outer = .6 * centre if centre else None
    records = [arm["data"]["mission_result"]["records"] for arm in (before, after)]
    primary = [arm["data"]["mission"]["primary"]["id"] for arm in (before, after)]
    matched = [pair for pair in comparison["pairs"] if pair["phase"] == "cruise"
               and pair["matched_operating_inputs"] and pair["first_id"].startswith(primary[0] + ".")
               and pair["second_id"].startswith(primary[1] + ".")]
    regions = []
    for pair in matched:
        saved = (pair["first_id"], pair["second_id"])
        region = [load_region(arm, key, centre=centre, outer=outer) for arm, key in zip((before, after), saved)] if centre else []
        fractions = [row.get("outer_fraction") for row in region]
        regions.append(dict(case_ids=saved, region=region,
                            outer_fraction_delta=(fractions[1] - fractions[0]) if len(fractions) == 2
                            and all(map(finite, fractions)) else None))
    pitch = []
    for arm_records in records:
        options = [(abs(row["state"]["elevator_deg"]), key)
                   for key, row in arm_records.items()
                   if row["phase"] in ("cruise", "fast", "launch") and value(row, "state", "status") == "supported"
                   and finite(value(row, "state", "elevator_deg"))]
        pitch.append(dict(case_id=max(options)[1], absolute_command_deg=max(options)[0], supported_cases=len(options))
                     if options else None)
    return dict(
        status="review_required", common_wing_half_span_m=centre, outer_start_y_m=outer,
        region_basis="Outer 40 percent of the shared projected main-wing span, excluding the outboard fin region",
        force_assumption="Uniform lift across each retained native strip's projected span",
        regional_loading=regions, governing_observed_absolute_pitch=pitch,
        governing_signed_roll=comparison["signed_roll_governors"],
        prerequisites=[
            "Check complete applicable cases, both roll directions, model bands and changed governors",
            "Check stability, power, installation and support gaps before inferring an improvement",
            "Qualified physical stall, release and final CAD remain open",
        ],
    )

def main():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    b19 = commands.add_parser("b19")
    b19.add_argument("current", type=Path, help="M7 client receipt directory or its committed result.json")
    b19.add_argument("output", type=Path)
    b19.add_argument("--m5-release", type=Path, default=M5_RELEASE)
    current = commands.add_parser("b19-current", help="Compare the completed M7 stock direct and stock reduced screens")
    current.add_argument("direct", type=Path)
    current.add_argument("reduced", type=Path)
    current.add_argument("output", type=Path)
    shape = commands.add_parser("shape")
    shape.add_argument("before", type=Path)
    shape.add_argument("after", type=Path)
    shape.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.mode == "b19":
        current = load_m7(args.current)
        require_b19_screen(current)
        direct, reduced = [load_m5(args.m5_release, label) for label in M5_ARMS.values()]
        if direct["data"]["switches"] or reduced["data"]["switches"] != ["powered", "roll"]:
            raise ValueError("Baseline samples do not have the required direct and reduced workloads")
        result = dict(m7_to_m5_direct=reconcile(direct, current), m5_direct_to_reduced=reconcile(direct, reduced),
                      m7_to_m5_reduced=reconcile(reduced, current))
    elif args.mode == "b19-current":
        result = dict(m7_direct_to_reduced=compare_b19_current(load_m7(args.direct), load_m7(args.reduced)))
    else:
        before, after = load_m7(args.before), load_m7(args.after)
        if before["data"]["configuration"] != after["data"]["configuration"]:
            raise ValueError("Shape pairs require the same qualified configuration")
        comparison = reconcile(before, after, shape=True)
        result = dict(shape=comparison, proposal_evidence=shape_proposal_evidence(before, after, comparison))
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(dict(schema="fw-m7-public-comparison-v1", **result), stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    print(args.output)


if __name__ == "__main__":
    main()
