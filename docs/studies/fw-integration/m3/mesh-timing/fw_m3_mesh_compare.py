"""Frozen B19 M3 mesh roster and numerical comparison of direct evidence."""

import gzip
from hashlib import sha256
import json
from math import sqrt
from tarfile import open as open_tar

from tools.fw_m3_benchmark import read_json, replay
from tools.fw_m3_benchmark_evidence import read_blob

BOUNDS = {"lift_n": .10, "moment_nm": .02, "command_deg": .25, "strip_cl_rms": .10,
          "induced_drag": .10, "derivative": .05, "electrical_power": .05, "climb_margin_m_s": .10}


def mesh_roster(mission):
    from planeopt.fw_successor_mission import build_roster

    rows = {}
    for row in build_roster(mission):
        key, phase, mode = (row[name] for name in ("id", "phase", "mode"))
        if not row["primary"]:
            continue
        if (phase == "launch" and mode in ("full", "steady")
                or phase == "cruise" and row["condition"]["placement"] == mission["forward"]
                or phase == "roll" and row["parent"].endswith(".level")
                or phase == "fast" or phase == "grid" and row["condition"]["placement"] == "grid-4"):
            rows[key] = dict(row, withheld=phase in ("fast", "grid"))
    if len(rows) != 21 or sum(row["phase"] == "roll" for row in rows.values()) != 12:
        raise ValueError("Mesh protocol requires the frozen B19 comparison roster")
    return rows


def read_expanded(root):
    return json.loads(gzip.decompress((root / "result.json.gz").read_bytes()))


def full_row(root, result, case_id):
    record = result["mission_result"]["records"][case_id]
    entry = result["evidence"][record["shared_from"] or case_id]
    if entry["case"] is None:
        raise ValueError(f"Missing source observation for {case_id}")
    full = json.loads(read_blob(root, result["blob_index"], entry["case"]))
    return dict(record, state=full["state"])


def observed(row):
    state = row["state"]
    if row["phase"] != "roll":
        return state if state.get("loads") else None
    attempts = state.get("attempts", ())
    if not attempts:
        return None
    command = state.get("required_roll_deg")
    if command is not None:
        point = min(attempts, key=lambda point: abs(point["aileron_deg"] - command))
        if abs(point["aileron_deg"] - command) > .0001:
            raise ValueError(f"Balanced roll probe missing for {row['id']}")
        return point
    return min(attempts, key=lambda point: abs(point["avl"]["moment"]["body_about_cg_nm"][0]))


def fixed_command(row):
    point = observed(row)
    if point is None:
        return None
    command = {key: point[key] for key in ("alpha_deg", "elevator_deg", "aileron_deg",
                                           "gamma_deg", "thrust_n")}
    command["p_rad_s"] = 0.
    if row["phase"] == "roll":
        span = point["avl"]["reference"]["dimensions"]["span_m"]
        command["p_rad_s"] = 2 * row["condition"]["speed_m_s"] * row["state"]["helix"] / span
    return command


def reusable_point(row, command):
    point = observed(row)
    if point is None or point.get("profile") is None or command != fixed_command(row):
        return None
    # Recover the electrical state of an attempted but unsupported equilibrium.
    power = point.get("power") or point.get("attempted_power")
    if command["thrust_n"] and power is None:
        return None
    supported = not command["thrust_n"] or (point["modeled_drag_n"] is not None and not power["violations"])
    return dict(point, status="supported" if supported else "unresolved",
                electrical_power_w=power["electrical_power_w"] if power else None)


def strip_table(lhs, rhs):
    fields = ("strip_id", "surface", "area_m2", "cl_local", "cl_normal", "force_wind_n")
    tables = [[{name: row[name] for name in fields} for row in point["loads"]["strips"]]
              for point in (lhs, rhs)]
    left, right = tables
    identities = ("strip_id", "surface", "area_m2", "chord_m", "span_width_m", "leading_edge_xyz_m")
    geometry = [[tuple(row[key] for key in identities) for row in point["loads"]["strips"]]
                for point in (lhs, rhs)]
    if len(left) != 380 or geometry[0] != geometry[1]:
        return {"reference": left, "sensitivity": right, "geometry_matches": False}
    count = sum(row["area_m2"] for row in left)
    rms = sqrt(sum(a["area_m2"] * (b["cl_local"] - a["cl_local"])**2
                   for a, b in zip(left, right, strict=True)) / count)
    return {"reference": left, "sensitivity": right, "geometry_matches": True, "cl_rms": rms}


def verdict(left, right, limit, relative=False):
    if left is None or right is None:
        return dict(reference=left, sensitivity=right, result="unavailable")
    if relative and left == 0:
        return dict(reference=left, sensitivity=right,
                    result="pass" if right == 0 else "unavailable")
    delta = right-left
    error = abs(delta / left) if relative else abs(delta)
    return dict(reference=left, sensitivity=right, delta=delta, error=error, limit=limit,
                result="pass" if error <= limit else "fail")


def points(left, right, *, compare_profile=True):
    if left is None or right is None:
        return dict(eligibility="unavailable")
    a, b = left["loads"]["totals"], right["loads"]["totals"]
    checks = {}
    for key, limit in (("lift_n", BOUNDS["lift_n"]), *((key, BOUNDS["command_deg"]) for key in
                      ("alpha_deg", "elevator_deg", "aileron_deg", "gamma_deg"))):
        checks[key] = verdict(left.get(key), right.get(key), limit)
    for key, lvals, rvals in (
        ("moment_body_nm", left["moment_body_nm"], right["moment_body_nm"]),
        ("aero_moment_body_nm", left["avl"]["moment"]["body_about_cg_nm"],
         right["avl"]["moment"]["body_about_cg_nm"]),
    ):
        for component, x, y in zip("xyz", lvals, rvals, strict=True):
            checks[f"{key}.{component}"] = verdict(x, y, BOUNDS["moment_nm"])
    checks["CDff"] = verdict(a["coefficients"]["CDff"], b["coefficients"]["CDff"],
                            BOUNDS["induced_drag"], relative=True)
    derivatives = [point["avl"]["stability"]["coefficients"] for point in (left, right)]
    for key in ("CLa", "Cma", "Cld02"):
        checks[key] = verdict(derivatives[0].get(key), derivatives[1].get(key),
                              BOUNDS["derivative"], relative=True)
    power_a, power_b = (point.get("electrical_power_w") for point in (left, right))
    if left["thrust_n"] or right["thrust_n"] or power_a is not None or power_b is not None:
        checks["electrical_power_w"] = verdict(power_a, power_b, BOUNDS["electrical_power"], relative=True)
    strips = strip_table(left, right)
    checks["strip_cl_rms"] = verdict(0., strips.get("cl_rms"), BOUNDS["strip_cl_rms"])
    if not strips["geometry_matches"]:
        checks["strip_cl_rms"]["result"] = "fail"
    profiles = [point.get("profile") or {} for point in (left, right)]
    support = [dict(profile=p.get("status"), coverage=p.get("coverage"),
                    drag_budget=p.get("drag_budget"), state=point.get("status"), gap=point.get("gap"))
               for point, p in zip((left, right), profiles, strict=True)]
    same = support[0]["state"] == support[1]["state"]
    if compare_profile:
        a_profile, b_profile = [(p.get("status"), p.get("coverage", {}).get("missing_strip_ids"))
                                for p in profiles]
        same &= a_profile == b_profile
    checks["support"] = dict(result="pass" if same else "fail")
    return dict(checks=checks, strips=strips, support=support,
                residuals=[{key: point.get(key) for key in
                            ("thrust_n", "modeled_drag_n", "normal_residual_n", "pitch_residual_nm",
                             "axial_excess_n", "climb_rate_m_s")} for point in (left, right)],
                eligibility=eligibility(check["result"] for check in checks.values()))


def eligibility(values):
    labels = set(values)
    return next((status for status in ("fail", "unavailable") if status in labels), "pass")


def labels(value, path=()):
    result = {}
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("status", "assessment", "conditional", "conditional_assessment",
                       "evidence_resolved", "primary_matrix_assessment", "parent_supported"):
                result[".".join((*path, key))] = item
            elif isinstance(item, dict):
                result.update(labels(item, (*path, key)))
    return result


def classification_changes(left, right):
    a, b = labels(left), labels(right)
    return {key: [a.get(key), b.get(key)] for key in sorted(a.keys() | b.keys())
            if a.get(key) != b.get(key)}


def governing_changes(left, right):
    reports = [result["mission_result"]["report"] for result in (left, right)]
    requirements = [report["requirements"] for report in reports]
    changes = {}
    for kind in ("W2", "W3", "W4", "W5"):
        values = [result[kind].get("governing_case") if kind != "W5" else
                  (result[kind].get("governing_direct_setting") or [None])[0] for result in requirements]
        if values[0] != values[1]:
            changes[kind] = values
    for kind in ("climb", "cruise"):
        values = [(result["flow5_candidates"][kind]["selected"] or {}).get("case_id") for result in (left, right)]
        if values[0] != values[1]:
            changes[f"flow5.{kind}"] = values
    for key in ("conditional_station_m", "proposed_station_m"):
        values = [report["grid"].get(key) for report in reports]
        if values[0] != values[1]:
            changes[f"grid.{key}"] = values
    return changes


def verify_provenance(*roots):
    stamps = [read_json(root / "provenance.json") for root in roots]
    solver_sources = None
    for root, stamp in zip(roots, stamps, strict=True):
        sources = {name: digest for name, digest in stamp["source_sha256"].items()
                   if name.startswith("src/planeopt/")}
        if not sources or solver_sources is not None and sources != solver_sources:
            raise ValueError("Frozen solver source hashes differ between mesh arms")
        solver_sources = sources
        with open_tar(root / "source.tar.gz", "r:gz") as archive:
            archived = {item.name for item in archive if item.name.startswith("src/planeopt/")}
            if archived != set(sources):
                raise ValueError(f"Solver source inventory differs: {root}")
            for name, digest in sources.items():
                if sha256(archive.extractfile(name).read()).hexdigest() != digest:
                    raise ValueError(f"Archived solver source hash differs: {root}/{name}")
        for name, digest in stamp.get("standalone_source_sha256", {}).items():
            if sha256((root / name).read_bytes()).hexdigest() != digest:
                raise ValueError(f"Archived mesh tool source hash differs: {root}/{name}")
    for key in ("avl_sha256", "mission_sha256", "inputs_sha256", "dependencies"):
        if any(stamp[key] != stamps[0][key] for stamp in stamps[1:]):
            raise ValueError(f"Frozen mesh provenance differs in {key}")
    return stamps


def retrims(left, right):
    a, b = (row["state"] for row in (left, right))
    comparison = points(observed(left), observed(right), compare_profile=left["phase"] != "roll")
    changes = classification_changes(dict(checks=left["checks"], state={
        key: a[key] for key in ("status", "assessment", "parent_supported") if key in a}),
        dict(checks=right["checks"], state={
        key: b[key] for key in ("status", "assessment", "parent_supported") if key in b}))
    comparison.update(classification_changes=changes, reference_checks=left["checks"],
                      sensitivity_checks=right["checks"], observation_basis=[
                          state.get("status") if left["phase"] != "roll" else
                          ("balanced" if state.get("required_roll_deg") is not None else "closest probe")
                          for state in (a, b)])
    results = [comparison["eligibility"], "fail" if changes else "pass"]
    if left["mode"] == "steady":
        target = left["condition"]["climb_target_m_s"]
        margins = [state["climb_rate_m_s"] - target if state.get("climb_rate_m_s") is not None else None
                   for state in (a, b)]
        check = verdict(*margins, BOUNDS["climb_margin_m_s"])
        comparison["climb_margin_m_s"] = check
        results.append(check["result"])
    if left["phase"] == "roll":
        comparison["roll"] = [{key: state.get(key) for key in
                               ("required_roll_deg", "travel_margin_deg", "roll_residual", "helix",
                                "available_roll_range_deg", "pitch_deg", "status", "gap")}
                              for state in (a, b)]
        if any(state.get("required_roll_deg") is None for state in (a, b)):
            results.append("unavailable")
    comparison["eligibility"] = eligibility(results)
    return comparison


def validate_expanded(roots):
    for root in roots:
        replay(root)
    a, b = (read_expanded(root) for root in roots)
    if a["mission"] != b["mission"] or a["scope"] != b["scope"]:
        raise ValueError("Expanded arms must have identical mission and scope")
    if any(result["mission_result"]["omitted"] for result in (a, b)):
        raise ValueError("Expanded parity requires the complete mission roster")
    if any(result["counts"]["process_starts"] != result["counts"]["operating_points"] for result in (a, b)):
        raise ValueError("Expanded mesh observations require fresh native starts")
    bindings = [result["mission_result"]["identity_data"]["solver"] for result in (a, b)]
    if ([binding["chordwise_panels"] for binding in bindings] != [12, 6]
            or mesh_invariants(bindings[0]) != mesh_invariants(bindings[1])):
        raise ValueError("Expanded solver bindings must differ only in chordwise panels")
    verify_provenance(*roots)
    return a, b


def mesh_invariants(binding):
    return dict({key: value for key, value in binding.items() if key != "chordwise_panels"},
                solver={key: value for key, value in binding["solver"].items() if key != "executable"})
