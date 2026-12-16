"""Independent public replay of the frozen B06 washout withdrawal criteria."""

from collections import defaultdict
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from math import cos, isclose, isfinite, radians, sin
from pathlib import Path
import sys
import tarfile

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from tools.fw_m3_balance_audit import Checks, audit_roll
from tools.fw_m8.binding import _close, _fresh_roster, _git, public_inputs
from tools.fw_m8.deck import _wing_geometry
from tools.fw_m8.mass import FILES, compare_mission, reconstruct_model
from tools.fw_m8.policy import REGISTERED_LIMITS


CAPTURES = {
    "b06": ("520b0b207083d9a58d11a3d367a76e414faa0ad7", "5462ba8f03e6afc0deb65c2a5bc0bc22f36b943b107d675b3871816d8b2dcb0c"),
    "b06m7": ("7c749c45889b8b9ba6078636abdf5b85cf735f79", "32660482718064b74a6629e8f24f686f3dfb45cbdd55a19719afa42a3a500af8"),
}
ONE_EDIT = "eb60101e60a0ce74956dbdd58384872d18658292:docs/studies/fw-integration/m7/workflow/B06-PROPOSAL.md"
DERIVED = "2ec5d6f5888b60f55eaadbdcb139613d09432fd6:docs/studies/fw-integration/m7/workflow/b06m7.tar.gz"
REGIONAL = "22420cd2311bcda69c463e0ed33a4ccd640bd5e7:docs/studies/fw-integration/m7/workflow/b06/shape-comparison.json"
BUILDER = "06946dcab3d137175d2a87506b2701c41cf45dd1"
ANGLE_LIMIT = REGISTERED_LIMITS["remaining_control_travel"].maximum


def require(condition, label):
    if not condition:
        raise ValueError(label)


def verified(raw, expected, label):
    require(sha256(raw).hexdigest() == expected, f"{label} digest differs")
    return raw


def git_blob(path):
    return _git("cat-file", "blob", path)


def load():
    verified(git_blob(ONE_EDIT), "f24b66f8abd32719eb0f826bf423efbf53d120f34f6dc15832c2e6cf8630a283", "sealed proposal")
    parent = public_inputs("b06")
    variant_tar = verified(git_blob(DERIVED), "123eb8e5187c51352e7c38607005794eb867e476b49ee1f5fb1b425c55679eeb", "edited geometry")
    with tarfile.open(fileobj=BytesIO(variant_tar)) as tar:
        variant_geometry = {f"{parent.design}/geometry/b06m7/{name}": tar.extractfile(f"b06m7/{name}").read() for name in FILES}
    variant = replace(parent, revision="b06m7", members={**parent.members, **variant_geometry})
    regional = json.loads(verified(git_blob(REGIONAL), "9e0db8f257091ae6a4555abb52f54553bc9606f24011d33cd9fb3ba87bc7996c",
                                  "published regional comparison"))["proposal_evidence"]
    results = []
    for source in (parent, variant):
        revision = source.revision
        pin, sha = CAPTURES[revision]
        raw = verified(git_blob(f"{pin}:docs/studies/fw-integration/m7/direct/{revision}-client.tar.gz"), sha, revision)
        with tarfile.open(fileobj=BytesIO(raw)) as tar:
            def read(name):
                return tar.extractfile(f"direct02-{revision}/{name}.json").read()
            receipt = json.loads(read("receipt"))
            answers = [json.loads(verified(read(name), receipt[f"{name}_sha256"], f"{revision} {name}"))
                       for name in ("request", "response")]
        results.append((source, *answers))
    return results, regional


def geometry_pair(parent, variant):
    geometries = (parent.geometry, variant.geometry)
    manifests = [json.loads(g["candidate.json"]) for g in geometries]
    definitions = [json.loads(g["definition.json"]) for g in geometries]
    require(all(item["wingbuilder_commit"] == BUILDER for item in manifests), "pinned exporter differs")
    require([item["wing"]["washout_deg"] for item in definitions] == [2.5, 3.5], "not the proposed washout change")
    for item in definitions:
        require(all(item["wing"][name] == target for name, target in (
            ("half_span_mm", 452), ("root_chord_mm", 239), ("tip_chord_mm", 148), ("sweep_mm", 200),
        )), "a locked outer-panel geometry parameter changed")
    first, second = definitions
    exclude = {"realized_controls", "source_definition_sha256", "wing"}
    require({k: v for k, v in first.items() if k not in exclude} == {k: v for k, v in second.items() if k not in exclude}
            and {**first["wing"], "washout_deg": 3.5} == second["wing"], "more than one independent edit")
    angles, joints = [], []
    for g, manifest in zip(geometries, manifests, strict=True):
        rows = json.loads(g["sections.json"])[manifest["wing_key"]]
        incidence = _wing_geometry(rows)[2]
        panel_root = next(i for i, (station, _) in enumerate(rows)
                          if station == manifest["centre_section"]["outer_station_mm"])
        angles.append((incidence[panel_root], incidence[-1]))
        joints.append(rows[-1][0] / 1000)
    require(_close(angles[0][0], angles[1][0]) and angles[1][1] < angles[0][1],
            "fixed sampled panel root or lower sampled fin-joint incidence not confirmed")
    return angles, joints


def bind_run(source, request, result):
    model = reconstruct_model(source.geometry, source.workbook, source.catalog)
    intent = yaml.safe_load(source.members[f"{source.design}/intent.yaml"])
    args = request["arguments"]
    require(result["revision"] == args["candidate_revision"] == source.revision
            and args["engine"] == result["engine"] == "fw-successor-routine-v1"
            and args["configuration"] == result["configuration"]["id"] == "stock-direct-v1"
            and result["status"] == "completed" and result["mission_declaration"] == args["mission_declaration"],
            "receipt is not the bound completed stock-direct screen")
    predicted, expected_rows, _, _ = _fresh_roster(source, model, args["mission_declaration"] | {"static": True}, intent)
    compare_mission(model, result["mission"])
    require(result["mission"]["source_hashes"] == predicted["source_hashes"], "public input provenance")
    require(result["input_hashes"]["sections.json"] == sha256(source.geometry["sections.json"]).hexdigest(),
            "receipt reuses stale sections")
    expected = {row.case_id: row for row in expected_rows}
    records = result["mission_result"]["records"]
    cases = {row["case_id"]: row for row in result["cases"]}
    require(records.keys() == expected.keys() and len(cases) == len(result["cases"])
            and cases.keys() - expected.keys() == {"geometry", "low-speed.vsm", "flow5.cruise", "flow5.climb"},
            "required case inventory differs")
    contexts = {c["id"]: c for c in [predicted["primary"], *predicted["variations"]]}
    placements = {(c["id"], place["id"]): place for c in contexts.values() for place in c["placements"]}
    for key, row in expected.items():
        record = records[key]
        condition = record["condition"]
        require(record["condition"] == cases[key]["condition"] and record["phase"] == row.phase
                and record["mode"] == row.mode and condition["speed_m_s"] == row.speed_m_s
                and condition["placement"] == row.placement_id and record["context"] == row.context_id,
                f"{key} case/condition differs from the independently required role")
        require(bool(row.gap) == (cases[key]["support"] == "excluded"), f"{key} declared omission")
        context = contexts[row.context_id]
        require(condition["mass_case"] == context["mass_case"] and condition["day"] == context["atmosphere"]["day"],
                f"{key} mass and atmosphere role")
        for field, tolerance in (("density_kg_m3", 1e-6), ("dynamic_viscosity_pa_s", 1e-10),
                                 ("pressure_pa", 0.01), ("temperature_k", 1e-8)):
            require(isclose(condition["atmosphere"][field], context["atmosphere"][field],
                            abs_tol=tolerance, rel_tol=0), f"{key} independently rebuilt atmosphere {field}")
        place = placements[row.context_id, row.placement_id]
        for field in ("battery_xyz_m", "mass_kg", "cg_xyz_m", "inertia_kg_m2"):
            require(_close(condition[field], place[field]), f"{key} independently rebuilt case {field}")
        supported = record["state"]["status"] == "supported"
        require(cases[key]["support"] == ("excluded" if row.gap else "direct" if supported else "unresolved"),
                f"{key} changed compact support")
        if row.phase in {"cruise", "fast", "launch", "grid"} and not row.gap:
            require("W3" in record["checks"], f"{key} missing applicable W3 evidence")
        if row.phase == "roll":
            require(record["parent"] == row.parent_id and record["sign"] == row.sign
                    and _close(condition["signed_helix_target"], row.helix_target)
                    and _close(condition["pitch_offset_deg"], row.pitch_offset_deg)
                    and condition["power_mode"] == "off", f"{key} signed command or parent")
    require(all(cases[f"flow5.{phase}"]["reason_code"] == "flow5_geometry_unqualified"
                and cases[f"flow5.{phase}"]["support"] == "excluded" for phase in ("climb", "cruise")),
            "a declared unqualified diagnostic was used")
    return records, expected, cases


def pitch(record, bounds):
    row = record["checks"].get("W3")
    value = record["state"].get("elevator_deg")
    if row is None or value is None or record["state"]["status"] != "supported":
        return None
    threshold, width = bounds
    nominal = threshold - abs(value)
    expected = "pass" if nominal >= width else "fail" if nominal < -width else "marginal"
    require(_close(row["deflection_deg"], value) and _close(row["worst_margin"], nominal - width)
            and row["assessment"] == expected, "W3 command or threshold class disagrees with compact state")
    return abs(value)


def common_travel(records, mission, report, band):
    stops = mission["signed_control_stops_deg"]
    primary = mission["primary"]["id"]
    bounds = {}
    for key, row in records.items():
        condition = row["condition"]
        applicable = condition["mass_case"] == "expected" and row["phase"] in {"cruise", "fast", "launch"} and (
            row["mode"] in {"off", "level"} or row["phase"] == "launch" and row["context"] == primary
        )
        position = row["state"].get("elevator_deg")
        if not applicable or position is None:
            continue
        bounds[key] = min(min(position-band-low, high-position-band) for low, high in stops.values())
    w4 = report["requirements"]["W4"]
    governor = min(bounds, key=bounds.get)
    cap = max(0, bounds[governor])
    require(w4["assessment"] == "unresolved" and w4["common_roll_deg"] is None
            and _close(w4["diagnostic_roll_deg"], cap)
            and w4["governing_case"] == governor and _close(w4["local_travel_deg"][governor], bounds[governor]),
            "common W4 travel or governing geometry differs")
    return {"diagnostic_cap_deg": cap, "governing_case": governor, "limiting_margin_deg": bounds[governor],
            "qualified_common_roll_deg": None}


def roll(record, parent, row, stops):
    state = record["state"]
    pitch_value = parent["state"]["elevator_deg"] + row.pitch_offset_deg
    require(state["parent_supported"] == (parent["state"]["status"] == "supported")
            and state["sign"] == row.sign and _close(state["helix"], row.helix_target)
            and _close(state["band_offset_deg"], row.pitch_offset_deg) and _close(state["pitch_deg"], pitch_value),
            f"{row.case_id} signed roll evidence")
    probes = []
    for attempt in state["attempts"]:
        coefficients = attempt["loads"]["totals"]["coefficients"]
        stability = attempt["avl"]["stability"]["coefficients"]
        alpha = radians(coefficients["Alpha"])
        probes.append({
            "helix": coefficients["pb/2V"], "lift_n": attempt["lift_n"],
            "pitch_command_deg": coefficients["pitch"], "roll_command_deg": coefficients["roll"],
            "roll_coefficient": coefficients["Cltot"],
            "roll_control_per_deg": cos(alpha) * stability["Cld02"] - sin(alpha) * stability["Cnd02"],
        })
    check = Checks()
    parent_state = parent["state"]
    audit_roll(check, state, probes, {"lift_n": parent_state["lift_n"],
                                    "pitch_command_deg": parent_state["elevator_deg"],
                                    "status": parent_state["status"]}, stops)
    require(not check.issues, f"{row.case_id} signed roll evidence {check.issues}")
    margin = state["travel_margin_deg"]
    require(isfinite(margin), f"{row.case_id} missing signed margin")
    low, high = state["available_roll_range_deg"]
    if low > high:
        return "empty_interval", margin
    expected = "fail" if state.get("required_roll_deg") is None else "pass"
    require(state["assessment"] == expected, f"{row.case_id} compact roll assessment contradicts probes")
    return ("native_balanced" if expected == "pass" else "native_failure"), margin


def loading_checked(regional, joints, pairs):
    span = min(joints)
    require(_close(regional["common_wing_half_span_m"], span)
            and _close(regional["outer_start_y_m"], 0.6 * span), "reported loading does not use the common main-wing region")
    expected = {f"warm-expected.cruise.pack_{position}.{mode}"
                for position in ("forward", "aft") for mode in ("off", "level")}
    rows = {}
    for entry in regional["regional_loading"]:
        key, other = entry["case_ids"]
        require(key == other and key in expected and key not in rows, "reported outer load is mispaired")
        fractions = []
        for report, record in zip(entry["region"], pairs[key], strict=True):
            require(record["state"]["status"] == "supported"
                    and record["state"]["profile"]["coverage"]["complete"] is True and report["case_id"] == key
                    and report["evidence_id"] == f"{key}:native-strips" and report["status"] == "integrated",
                    "reported strip source mismatches the supported cruise condition")
            outer, total = (report[field] for field in ("outer_region_lift_n", "wing_region_lift_n"))
            require(0 < outer < total and _close(report["outer_fraction"], outer / total), "reported outer fraction arithmetic")
            fractions.append(outer / total)
        delta = fractions[1] - fractions[0]
        require(_close(entry["outer_fraction_delta"], delta), "reported outer fraction delta arithmetic")
        rows[key] = 100 * delta
    require(rows.keys() == expected, "missing regional loading row")
    return rows


def independent_withdraw(pitch_delta, adverse_roll, hard_failures, outer_verified, limiting_travel_improved,
                         adverse_tradeoff=False):
    if pitch_delta > ANGLE_LIMIT or adverse_roll or hard_failures or adverse_tradeoff:
        return "withdraw_proposal_preference"
    if not (outer_verified and limiting_travel_improved and pitch_delta < -ANGLE_LIMIT):
        return "withhold_preference_inconclusive"
    return "retain_for_investigation"


def audit(results, regional):
    first, second = results
    (a, request_a, result_a), (b, request_b, result_b) = first, second
    require(a.revision == "b06" and b.revision == "b06m7", "parent and edit are reversed")
    input_a, input_b = (run["input_hashes"] for run in (result_a, result_b))
    require(all(input_a[key] == input_b[key] for key in ("workbook.xlsx", "catalog", "intent.yaml"))
            and input_a["sections.json"] != input_b["sections.json"]
            and result_a["configuration"] == result_b["configuration"]
            and result_a["bindings"]["solver"] == result_b["bindings"]["solver"], "parent/edit comparison basis")
    declaration_a, declaration_b = (req["arguments"]["mission_declaration"] for req in (request_a, request_b))
    require({**declaration_a, "revision": b.revision} == declaration_b, "parent/edit mission declaration differs")
    angles, joints = geometry_pair(a, b)
    ra, ea, ca = bind_run(*first)
    rb, eb, cb = bind_run(*second)
    require(ra.keys() == rb.keys() and len(ra) == 155, "matched role inventory incomplete")
    pairs, moving_grid = {}, []
    hard_failures, lost_decisions = [], []
    for key, old in ra.items():
        new = rb[key]
        condition_a, condition_b = (case["condition"] for case in (old, new))
        if not _close(condition_a["battery_xyz_m"], condition_b["battery_xyz_m"]):
            require(old["phase"] == new["phase"] == "grid", "fixed battery station moved")
            moving_grid.append(key)
            continue
        require(all(condition_a[name] == condition_b[name] for name in (
            "speed_m_s", "power_mode", "phase", "placement", "day", "mass_case", "atmosphere",
        )), f"{key} unlike matched physical condition")
        pairs[key] = old, new
        for check in ("W2", "W3", "W6", "W12", "climb", "W11"):
            x, y = (row["checks"].get(check, {}).get("assessment") for row in (old, new))
            if (x in {"pass", "marginal"} and y == "fail"
                    and all(row["state"]["status"] == "supported" for row in (old, new))):
                hard_failures.append((key, check, x, y))
            if x is not None and (y is None or y == "unresolved" and x != y):
                lost_decisions.append((key, check, x, y))
    require(len(moving_grid) == 17 and len(pairs) == 138, "moving grid silently admitted or a fixed role lost")
    proposal_intent = yaml.safe_load(a.members[f"{a.design}/intent.yaml"])
    numbers_by_id = {row["id"]: row.get("numbers", {}) for row in proposal_intent["requirements"]}
    travel = numbers_by_id["W3"]
    bounds = (travel["elevon_throw"]["value"] * travel["trim_throw_max"]["value"], travel["pitch_trim_band"]["value"])
    common = [common_travel(records, result["mission"], result["mission_result"]["report"], bounds[1])
              for records, result in ((ra, result_a), (rb, result_b))]
    governors = []
    for index in (0, 1):
        ranked = {key: pitch(pair[index], bounds) for key, pair in pairs.items()}
        eligible = {key: value for key, value in ranked.items() if value is not None}
        key = max(eligible, key=eligible.get)
        require((result_a, result_b)[index]["mission_result"]["report"]["requirements"]["W3"]["governing_case"] == key,
                "reported W3 governor disagrees with supported records")
        governors.append((key, eligible[key]))
    adverse_roll, changed_basis = [], []
    groups = [defaultdict(dict), defaultdict(dict)]
    native_edges = [defaultdict(dict), defaultdict(dict)]
    row_by_case = (ea, eb)
    evidence_by_case = (ra, rb)
    for key, pair in pairs.items():
        if pair[0]["phase"] != "roll":
            continue
        signed = []
        for index, result in enumerate((result_a, result_b)):
            row = row_by_case[index][key]
            parent = evidence_by_case[index][row.parent_id]
            require(_close(pair[index]["state"]["diagnostic_common_roll_deg"], common[index]["diagnostic_cap_deg"]),
                    f"{key} roll used another travel cap")
            basis, margin = roll(pair[index], parent, row, result["mission"]["signed_control_stops_deg"])
            signed.append((basis, margin))
            groups[index][row.speed_m_s, row.sign][key] = margin
            if basis != "empty_interval":
                native_edges[index][row.speed_m_s, row.sign, row.pitch_offset_deg][key] = margin
        if signed[0][0] != signed[1][0]:
            changed_basis.append((key, signed[0][0], signed[1][0]))
        elif signed[1][1] - signed[0][1] < -ANGLE_LIMIT:
            adverse_roll.append((key, signed[0][0], signed[0][1], signed[1][1]))
    numbers = {}
    for speed_sign, room in groups[0].items():
        alternative = groups[1][speed_sign]
        name = f"{speed_sign[0]}m/s sign {speed_sign[1]:+d}"
        keys = [min(group, key=lambda key: (group[key], key)) for group in (room, alternative)]
        numbers[name] = [(keys[0], room[keys[0]]), (keys[1], alternative[keys[1]])]
    for grouped, result in zip(groups, (result_a, result_b), strict=True):
        stated = result["mission_result"]["report"]["requirements"]["W5"]["signed_governors"]
        require({(row["speed_m_s"], row["sign"]) for row in stated} == grouped.keys(), "published signed group coverage")
        for row in stated:
            identity = row["speed_m_s"], row["sign"]
            governor = row["governing"]
            require(governor["case_id"] in grouped[identity]
                    and _close(governor["margin_deg"], grouped[identity][governor["case_id"]])
                    and _close(governor["margin_deg"], min(grouped[identity].values())), "published signed governor changed")
    changed_edge_governors = {}
    require(native_edges[0].keys() == native_edges[1].keys(), "a native speed/sign/pitch group was lost")
    for identity, room in native_edges[0].items():
        alternative = native_edges[1][identity]
        names = [min(rows, key=lambda key: (rows[key], key)) for rows in (room, alternative)]
        if names[0] != names[1]:
            changed_edge_governors[f"{identity[0]}m/s sign {identity[1]:+d} pitch {identity[2]:+g}"] = [
                (names[0], room[names[0]]), (names[1], alternative[names[1]]),
            ]
    power, damping, yaw, roll_slopes = {}, {}, {}, {}
    for key, (old, new) in pairs.items():
        states = old["state"], new["state"]
        if all(state["status"] == "supported" for state in states):
            watts = [(state.get("installed_propulsion") or {}).get("electrical_power_w") for state in states]
            if all(watts):
                power[key] = watts[1] / watts[0] - 1
            if old["phase"] == "cruise":
                coeffs = [state["avl"]["stability"]["coefficients"] for state in states]
                yaw[key] = coeffs[1]["Cnb"] - coeffs[0]["Cnb"]
                roll_slopes[key] = coeffs[0]["Clb"] - coeffs[1]["Clb"]
                measured = [item["checks"]["W12"]["evidence"]["expected"]["dutch_roll_damping_ratio"] for item in (old, new)]
                damping[key] = measured[1] - measured[0]
    outer = loading_checked(regional, joints, pairs)
    geometry_a, geometry_b = (run["geometry"]["installation"] for run in (result_a, result_b))
    require(geometry_a == geometry_b and geometry_a["model"] == "uncut" and geometry_a["W9"] == "open"
            and geometry_a["cutout"]["required_disc_clearance_mm"] == 15, "changed installation or prematurely closed W9")
    margins = [pair[1][1]-pair[0][1] for pair in numbers.values()]
    most_negative = {key: min(values.items(), key=lambda item: item[1])
                     for key, values in (("yaw", yaw), ("roll_signed", roll_slopes), ("damping", damping))}
    power_worst = max(power.items(), key=lambda item: item[1])
    adverse_tradeoff = power_worst[1] > REGISTERED_LIMITS["electrical_power"].maximum or any(
        value < -REGISTERED_LIMITS[metric].maximum
        for (_, (_, value)), metric in zip(most_negative.items(), ("cn_beta", "cl_beta", "dutch_roll_damping"), strict=True)
    )
    stability_governors = []
    for index, result in enumerate((result_a, result_b)):
        selected = {}
        compact = result["mission_result"]["report"]["cruise_stability"]
        cruise = {key: pair[index] for key, pair in pairs.items() if pair[index]["phase"] == "cruise"}
        for criterion, measurement in (
            ("W6", lambda row: row["state"]["avl"]["stability"]["coefficients"]["Cnb"]),
            ("W12", lambda row: min(item["dutch_roll_damping_ratio"]
                                   for item in [row["checks"]["W12"]["evidence"]["expected"],
                                                *row["checks"]["W12"]["evidence"]["sensitivity"]])),
        ):
            winner = min(cruise, key=lambda key: measurement(cruise[key]))
            summary = compact[criterion]["governing"]
            require(winner == summary["case_id"] and compact[criterion]["assessment"] == "fail",
                    f"{criterion} changed compact governing stability case")
            selected[criterion] = (winner, summary["value"], summary["worst_margin"])
        stability_governors.append(selected)
    return {
        "disposition": independent_withdraw(governors[1][1]-governors[0][1], adverse_roll, hard_failures, False,
                                             all(value > ANGLE_LIMIT for value in margins), adverse_tradeoff),
        "independent_physical_preference": "unassessed",
        "installed_pitch_governors": governors, "sampled_root_and_joint_incidence_deg": angles,
        "sampled_fin_joint_semispan_m": joints, "matched_fixed_roles": len(pairs), "unpaired_moving_grid_roles": moving_grid,
        "matched_signed_minima": numbers, "native_pitch_edge_governor_changes": changed_edge_governors,
        "material_matched_roll_losses": adverse_roll, "roll_failure_basis_changes": changed_basis,
        "crossings_into_failure": hard_failures, "lost_case_decisions": lost_decisions,
        "unresolved_by_revision": [[key for key, row in cases.items() if row["support"] == "unresolved"] for cases in (ca, cb)],
        "common_roll": common, "stability_governors": stability_governors,
        "matched_power_max_increase": power_worst, "most_negative_stability_deltas": most_negative,
        "adverse_power_or_stability_tradeoff": adverse_tradeoff,
        "reported_outer_fraction_change_percentage_points": outer,
        "outer_strip_integration_reproduced": False,
        "schema": "fw-m8-public-washout-withdrawal-v1", "solver_dispatches": 0,
    }


if __name__ == "__main__":
    print(json.dumps(audit(*load()), indent=2, sort_keys=True))
