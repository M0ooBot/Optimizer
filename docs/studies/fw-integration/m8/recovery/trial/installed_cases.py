"""Audit the three first-pass installed B06 case projections without a solver."""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
import json
from math import isclose
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[6]
SOURCE = "91be7259:docs/studies/fw-integration/m7/recovery/b06-trial/preflight"
ARMS = {
    "v1": ("b06", "stock-direct-v1", "b6e976220c714c869c9f0fc9f7501288",
           "563e1833873287ba01b04310950b16a4d20c583465690ed547f551309a219725",
           "b06-v1-points.jsonl"),
    "v2": ("b06", "stock-direct-v2", "20da0add3f314b86850fdcdc79140686",
           "c4bfe27a13d32cd04c2b048c609b8287e44393e77e1a6c2119bf70e2a0634ae4",
           "b06-v2-points.jsonl"),
    "edit": ("b06m7", "stock-direct-v2", "59b8a7d333dd4d1a96ae6467e84097c9",
             "77f5af01c67027ebe3a5b194f226c954328cb9717988cbe7e55adaf8eebcf643",
             "b06m7-v2-points.jsonl"),
}
FLIGHT = {"launch", "cruise", "fast"}
NONRECORDS = {"geometry", "vsm", "flow5"}
EMPTY = "empty signed interval"
NO_BRACKET = "non-bracketing equivalent command shortfall"
EDGES = {"low": -2, "nominal": 0, "high": 2}
START_CHANGES = {
    "design-high.launch.initial.level": (3, 1),
    "warm-high.cruise.pack_aft.level": (3, 2),
    "warm-high.fast.level": (4, 2),
    "warm-expected.launch.initial.level.roll.minus.high": (1, 0),
    "warm-expected.launch.initial.level.roll.plus.high": (1, 0),
}
SEED = "design-high.launch.initial.level"
RECHECK = "warm-expected.launch.initial.level"


def check(condition, label):
    if not condition:
        raise ValueError(label)


def close(a, b):
    return isclose(a, b, abs_tol=1e-10, rel_tol=0)


def git_blob(name):
    return subprocess.check_output(["git", "show", f"{SOURCE}/{name}"], cwd=ROOT)


def load_public():
    parent = json.loads(git_blob("b06-parent-postcheck.json"))
    edit = json.loads(git_blob("b06m7-v2-postcheck.json"))
    approval = json.loads(git_blob("approval-observed-exit.json"))
    check(parent["installed_wheel_sha256"] == edit["installed_wheel_sha256"]
          == approval["installation"]["package_sha256"], "wheel identity")
    return (parent["arms"] | edit["arms"],
            {tag: git_blob(spec[-1]) for tag, spec in ARMS.items()},
            approval, edit["native_work_difference"])


def check_inventory(tag, arm, raw, approval):
    revision, configuration, run, index, filename = ARMS[tag]
    preview = approval["previews"][f"{revision}-{configuration}"]
    identity = arm["identity"]
    check(identity == dict(revision=revision, configuration=configuration,
                           run_id=f"fw_routine-{run}", result_sha256=index,
                           plan_fingerprint=preview["plan_fingerprint"],
                           configuration_fingerprint=preview["configuration"]["fingerprint"],
                           model_sha256=approval["installation"]["installed_model_sha256"],
                           avl_sha256=approval["installation"]["native"]["avl_sha256"]),
          f"{tag} saved/preview identity")
    check(arm["points"] == dict(file=filename, rows=159, sha256=sha256(raw).hexdigest()),
          f"{tag} projection binding")
    rows = list(map(json.loads, raw.splitlines()))
    cases = {row["case_id"]: row for row in rows}
    check(len(rows) == len(cases) == 159, f"{tag} duplicate or missing role")
    check(Counter(row["category"] for row in rows) == preview["case_categories"]
          and Counter(row["planned_support"] for row in rows)
          == arm["case_support_counts"] == {"direct": 136, "excluded": 18, "unresolved": 5}, f"{tag} role categories or planned support")
    declaration = approval["source"]["revisions"][revision]["mission_declaration"]
    speeds = {phase: declaration[phase]["speed_m_s"] for phase in ("cruise", "fast")}
    launch_speeds = {row["id"]: row["speed_m_s"] for row in declaration["launch"]}
    expected = {(role, mode, sign, edge) for role, mode, sign, edge in
                product(launch_speeds, ("off", "level", "full", "steady"), (-1, 1), EDGES)}
    roll_settings = set()
    for key, row in cases.items():
        source, condition, category = row["source"], row["condition"], row["category"]
        check(row["run_id"] == identity["run_id"] and source["case"]["file"] == "result.json",
              f"{tag} {key} owner")
        check(all(item["case_id"] == key for item in row["gaps"])
              and all(item.startswith(f"{key}:") for item in row["evidence_ids"]),
              f"{tag} {key} gap/evidence links")
        if category in NONRECORDS:
            check(set(source) == {"case"}, f"{tag} {key} unexpected mission record")
            continue
        check(source["record"] == dict(file="result.json", pointer=f"/mission_result/records/{key}")
              and source["owner_case_id"] == key and source["dense"]["pointer"] == ""
              and re.fullmatch(r"objects/[0-9a-f]{64}", source["dense"]["file"])
              and row["reader"]["observation_verified"] is True, f"{tag} {key} source binding")
        speed = launch_speeds[condition["role"]] if category in {"launch", "roll"} else (
            speeds.get("cruise" if category == "grid" else category, 0))
        check(condition["speed_m_s"] == speed, f"{tag} {key} speed")
        if category == "roll":
            parent = cases[row["parent"]]
            mode, sign, edge = condition["parent_power_mode"], row["state"]["sign"], condition["pitch_setting"]
            sign_word = {-1: "minus", 1: "plus"}[sign]
            check(parent["category"] == "launch" and parent["reader"]["support"] == "available"
                  and key == f"{row['parent']}.roll.{sign_word}.{edge}"
                  and parent["condition"] == {k: condition[k] for k in parent["condition"] if k != "power_mode"}
                  | {"power_mode": mode}
                  and condition["power_mode"] == "off"
                  and close(condition["signed_helix_target"], sign * 0.07)
                  and row["state"]["helix"] == condition["signed_helix_target"]
                  and EDGES[edge] == row["state"]["band_offset_deg"] == condition["pitch_offset_deg"]
                  and close(row["state"]["pitch_deg"], parent["state"]["elevator_deg"] + EDGES[edge]),
                  f"{tag} {key} signed launch parent or state")
            roll_settings.add((condition["role"], mode, sign, edge))
    check(roll_settings == expected, f"{tag} signed roster")
    check({row["source"]["case"]["pointer"] for row in rows} == {f"/cases/{i}" for i in range(159)},
          f"{tag} case index pointers")
    return cases


def check_work(tag, arm, cases):
    reader = Counter((row["reader"].get("execution"), row["reader"]["status"]) for row in cases.values())
    check(reader == {("dispatched", "supported"): 135, ("dispatched", "unresolved"): 4,
                     ("declared-gap", "unresolved"): 16, (None, "supported"): 1,
                     (None, "operating_support_gap"): 1, (None, "excluded"): 2},
          f"{tag} available and unavailable case counts")
    actual = arm["saved_work"]["actual"]
    count = 229 if tag == "edit" else 236
    check(actual == arm["original_client_work"]["last_counters"] and actual == dict(
        estimates_published=0, logical_cases_accounted=159, logical_cases_dispatched=141,
        logical_cases_planned=159, native_operating_points_attempted=count, native_operating_points_completed=count,
        native_processes_reaped=count, native_processes_started=count, native_retries_started=0, native_reuses=0),
        f"{tag} native work accounting")
    client = arm["original_client_work"]
    work = arm["saved_work"]["counts"]
    check(client["native_starts"] == client["native_reaps"] == work["avl"]["native_invocations"] == count
          and client["by_method"] == {"avl": {"reaps": count, "starts": count}}
          and work["logical_cases_accounted"] == sum("record" in row["source"] for row in cases.values()) == 155
          and work["vsm"]["native_invocations"] == 15 and work["flow5"]["process_starts"] == 0
          and arm["native_waits_matched"] is True and arm["postcheck_inventory"]["status"] == "verified"
          and all(scope["original_wait"] == scope["unit_wait"] == 0 for scope in arm["postcheck_scopes"].values()),
          f"{tag} work/retained closure bindings")


def check_pitch_and_static_margin(tag, arm, cases):
    result = {}
    for requirement, value_key, units, count in (("W2", "static_margin", "MAC", 41),
                                                  ("W3", "deflection_deg", "deg", 81)):
        margins = []
        for key, row in cases.items():
            view = row["checks"].get(requirement, {})
            if view.get("evidence_resolved") is not True:
                continue
            value = view[value_key]
            suffix = "_deg" if units == "deg" else ""
            lower, upper = view["required_range" + suffix]
            band = view["model_band" + suffix]
            expected_window = (-20 / 3, 20 / 3, 2) if requirement == "W3" else (.04, .15, .03)
            check(all(close(actual, expected) for actual, expected in zip((lower, upper, band), expected_window))
                  and (requirement != "W3" or value == row["state"]["elevator_deg"]), f"{tag} {key} {requirement} inputs")
            margin = min(value - lower, upper - value)
            best = min(margin + band, (upper - lower) / 2)
            worst = margin - band
            check(all(close(view[field], target) for field, target in (
                ("expected_margin", margin), ("margin", worst), ("worst_margin", worst), ("best_margin", best)))
                and view["assessment"] == ("fail" if best < 0 else "marginal" if worst < 0 else "pass"),
                f"{tag} {key} {requirement} decision")
            if not view["conditional"]:
                margins.append((view["margin"], key, view["assessment"]))
        margins.sort()
        check(len(margins) == count, f"{tag} {requirement} independent coverage")
        reported = next(x for x in arm["ranked_lowest"]["requirements"] if x["requirement"] == requirement)
        check(reported["units"] == units and reported["lowest"] == [
            dict(margin=margin, case_id=key, assessment=assessment) for margin, key, assessment in margins[:3]],
            f"{tag} {requirement} wider ranking")
        formal = next(item for item in margins if cases[item[1]]["category"] in FLIGHT
                      and cases[item[1]]["condition"]["mass_case"] == "expected")
        check(arm["requirements"][requirement] == dict(assessment="fail", governing_case=formal[1]),
              f"{tag} {requirement} formal governor")
        result[requirement] = dict(formal=formal, wider=margins[0])
    seed = cases[SEED]
    seed_view = seed["checks"]["W3"]
    expected_gap = ("State outside attached-flow angle or combined command bounds" if tag == "edit"
                    else "Incomplete matched strip profile drag")
    check(seed["state"]["gap"] == expected_gap and seed["reader"]["status"] == "unresolved"
          and seed["state"]["electrical_power_w"] is None
          and seed["state"]["propulsion"]["electrical_equilibrium_supported"] is False,
          f"{tag} design-high initial LEVEL gap")
    if tag == "edit":
        check(seed_view["assessment"] == "unresolved" and seed_view["evidence_resolved"] is False,
              f"{tag} unsupported W3 promoted")
    else:
        check(seed_view.get("conditional") is True and seed_view["assessment"] == "fail"
              and seed_view["worst_margin"] < result["W3"]["formal"][0],
              f"{tag} conditional W3 failure not retained")
    powered = sorted((abs(row["state"]["elevator_deg"]), key) for key, row in cases.items()
                     if row["category"] in FLIGHT and row["condition"]["power_mode"] != "off"
                     and row["reader"]["status"] == "supported")
    if tag != "edit":
        check(powered[-1] == (17.51503, RECHECK) and powered[-2][0] < powered[-1][0],
              f"{tag} powered recheck governor")
    return result | {"conditional_W3": seed_view.get("worst_margin"), "top_two_powered_pitch": powered[-2:]}


def check_roll(tag, arm, cases):
    requirement = arm["requirements"]["W4"]
    local = {key: 18 - abs(row["state"]["elevator_deg"]) for key, row in cases.items()
             if row["category"] in FLIGHT and row["condition"]["mass_case"] == "expected"
             and row["reader"]["support"] == "available"
             and (row["condition"]["day"] == "warm" or row["condition"]["power_mode"] in {"off", "level"})}
    reported_travel = requirement["local_travel_deg"]
    check(local.keys() == reported_travel.keys() and len(local) == 24
          and all(close(value, reported_travel[key]) for key, value in local.items())
          and min(local, key=local.get) == requirement["governing_case"]
          and requirement["governing_edge"] == "high" and requirement["governing_surface"] == "elevon_left"
          and requirement["assessment"] == "unresolved" and requirement["common_roll_deg"] is None
          and requirement["diagnostic_roll_deg"] == max(0, min(local.values()))
          and set(requirement["blocked_days"]) == {"design", "warm"}, f"{tag} W4 travel or support")
    groups = defaultdict(list)
    bases = {}
    for key, row in cases.items():
        if row["category"] != "roll":
            continue
        state = row["state"]
        low, high = state["available_roll_range_deg"]
        residual = state.get("endpoint_residuals")
        margin, sign = state["travel_margin_deg"], state["sign"]
        check(state["assessment"] == "fail" and state["parent_supported"] is True
              and row["reader"]["execution"] == "dispatched"
              and close(low, -high) and close(high, min(0, 20 - abs(state["pitch_deg"]))) and margin < 0,
              f"{tag} {key} supported signed trial outcome")
        if low > high:
            check(residual is None and close(high - low, margin)
                  and state["gap"] == "No signed differential travel interval at this pitch",
                  f"{tag} {key} empty interval arithmetic or basis")
            basis = EMPTY
        else:
            check(residual is not None and len(residual) == 2 and all(sign * r < -2e-5 for r in residual)
                  and state["gap"] == "Signed roll travel does not bracket a balanced command",
                  f"{tag} {key} missing or reversed endpoint residuals")
            basis = NO_BRACKET
        bases[key] = basis
        groups[(row["condition"]["speed_m_s"], sign, basis)].append((margin, key))
    for values in groups.values():
        values.sort()
    ranked = {(int(item["speed_m_s"]), int(item["sign"]), item["basis"]): item["lowest"]
              for item in arm["ranked_lowest"]["signed_roll"]}
    check(groups.keys() == ranked.keys() and arm["ranked_lowest"]["unranked_signed_roll"] == []
          and all(ranked[group] == [dict(case_id=key, margin_deg=margin, assessment="fail", execution="dispatched")
                                    for margin, key in values[:3]] for group, values in groups.items()),
          f"{tag} signed roll ranking by basis")
    w5 = arm["requirements"]["W5"]
    tested = sum(basis == NO_BRACKET for basis in bases.values())
    check(w5["assessment"] == "unresolved" and w5["primary_matrix_assessment"] == "fail"
          and (w5["tested_settings"], w5["requested_settings"]) == (tested, 48)
          and tested == (44 if tag == "edit" else 46), f"{tag} W5 tested and assessed coverage")
    check(len(w5["signed_governors"]) == 4, f"{tag} W5 signed governor count")
    for governor in w5["signed_governors"]:
        speed, sign = governor["speed_m_s"], governor["sign"]
        # Check the saved winner against both bases, while retaining the separate rankings above.
        pooled = sorted(row for basis in (NO_BRACKET, EMPTY) for row in groups.get((speed, sign, basis), []))
        margin, key = pooled[0]
        chosen = dict(case_id=key, margin_deg=margin, assessment="fail", parent=cases[key]["parent"],
                      pitch_setting=cases[key]["condition"]["pitch_setting"])
        check(governor["governing"] == chosen and governor["ties"] == [chosen]
              and governor["coverage"] == "complete" and governor["unavailable_case_ids"] == [],
              f"{tag} W5 signed governor and support")
    return bases, {f"{s} m/s sign {n:+} {basis}": values[0] for (s, n, basis), values in groups.items()}



def check_stability_and_warnings(tag, arm, cases):
    cruise = {key: row for key, row in cases.items() if row["category"] == "cruise"}
    for requirement, limit, units in (("W6", .04, "1/rad"), ("W12", .08, "ratio")):
        report = arm["stability"][requirement]
        labels = Counter(row["checks"][requirement]["assessment"] for row in cruise.values())
        check(labels == {"fail": 24} and report["counts"]["applicable"] == report["counts"]["fail"] == 24
              and report["assessment"] == "fail" and set(report["by_day"]) == {"warm", "design"},
              f"{tag} {requirement} cruise coverage")
        daily = [row["governing"] for row in report["by_day"].values()]
        check(report["governing"] == min(daily, key=lambda row: row["normalized_worst_margin"]),
              f"{tag} {requirement} reported day governor")
        for row in daily:
            condition = cruise[row["case_id"]]["condition"]
            check((row["day"], row["mass_case"], row["mass_kg"], row["placement"], row["power_state"])
                  == tuple(condition[field] for field in ("day", "mass_case", "mass_kg", "placement", "power_mode"))
                  and row["limit"] == limit and row["units"] == units
                  and close(row["margin"], row["value"] - limit)
                  and close(row["worst_margin"], row["uncertainty_band"][0] - limit)
                  and close(row["normalized_worst_margin"], row["worst_margin"] / limit),
                  f"{tag} {requirement} condition or limit arithmetic")
    expected = {f"{key}-{requirement['assessment']}" for key, requirement in arm["requirements"].items()}
    expected |= {"final_cad_clearance_pending", "flow5.climb-coverage", "flow5.cruise-coverage"}
    warnings = {row["id"]: row for row in arm["warnings"] if "id" in row}
    check(warnings.keys() == expected and len(arm["warnings"]) == 13, f"{tag} warning roster")
    for key, requirement in arm["requirements"].items():
        case_id = (requirement["governing_direct_setting"][0] if key == "W5"
                   else requirement.get("governing_case"))
        warning = warnings[f"{key}-{requirement['assessment']}"]
        check(warning["case_id"] == case_id and warning["criterion"] == key
              and warning["source_ids"] == ([case_id] if case_id else []),
              f"{tag} {key} warning governor reference")
    for case_id, warning_id in (("geometry", "final_cad_clearance_pending"),
                                ("flow5.cruise", "flow5.cruise-coverage"),
                                ("flow5.climb", "flow5.climb-coverage")):
        warning = warnings[warning_id]
        check(warning["case_id"] == case_id and warning["source_ids"] == [case_id]
              and (case_id == "geometry" or warning["reason"] == cases[case_id]["reader"]["reason"]),
              f"{tag} {case_id} warning reference")
    stability_warnings = [row for row in arm["warnings"] if "id" not in row]
    check(Counter(row["criterion"] for row in stability_warnings) == {"W6": 1, "W12": 1},
          f"{tag} stability warning roster")
    for warning in stability_warnings:
        governor = arm["stability"][warning["criterion"]]["governing"]
        check(warning["warning"] == "cruise_stability_fail"
              and all(warning[key] == value for key, value in governor.items())
              and warning["inspect"] == cases[warning["case_id"]]["evidence_ids"],
              f"{tag} stability warning reference")


def check_cg_stall_and_installation(tag, arm, cases, approval):
    grid = {key: row["checks"]["W2"]["assessment"] for key, row in cases.items() if row["category"] == "grid"}
    cg = arm["cg"]
    check(len(grid) == 17 and set(grid.values()) == {"fail"}
          and cg == dict(cases=grid, counts={"fail": 17}, complete=True, guard="unavailable",
                         status="inconclusive", conditional_station_m=None, proposed_station_m=None),
          f"{tag} completed CG coverage or proposed station")
    stages = {row["observation_id"]: row for row in arm["milestones"]}
    initial, final = stages["provisional_cg"], stages["complete_cg"]
    sources = grid.keys() | {key for key, row in cases.items() if row["category"] == "cruise"}
    check(initial["provisional"] is True and final["provisional"] is False
          and len(initial["source_ids"]) == len(set(initial["source_ids"])) == 4
          and set(initial["source_ids"]) <= sources
          and len(final["source_ids"]) == 41 and set(final["source_ids"]) == sources
          and len(arm["retractions"]) == 1, f"{tag} CG sources or retraction")
    retraction = arm["retractions"][0]
    check((retraction["observation_id"], retraction["replacement_id"]) == ("provisional_cg", "complete_cg")
          and initial["event_line"] < retraction["event_line"] < final["event_line"],
          f"{tag} CG retraction order")
    vsm = arm["low_speed"]
    check(vsm["status"] == cases["low-speed.vsm"]["reader"]["status"] == "operating_support_gap"
          and vsm["physical_stall"] == vsm["events"]["local"]["status"] == vsm["events"]["wing"]["status"] == "unresolved"
          and tuple(vsm["counts"][key] for key in ("attempted_states", "supported_states")) == (9, 7)
          and {(row["alpha_deg"], row["failure_reason"], row["support"]) for row in vsm["sample_gaps"]}
          == {(angle, "section_polar_support_gap", "unsupported") for angle in (14, 16)},
          f"{tag} low-speed coverage")
    flow5 = {key: row["reader"]["reason"] for key, row in cases.items() if row["category"] == "flow5"
             and row["reader"]["status"] == "excluded"}
    revision, configuration = ARMS[tag][:2]
    preview = approval["previews"][f"{revision}-{configuration}"]
    check(flow5 == preview["flow5_dispositions"] and arm["flow5"]["enabled"] is False
          and arm["flow5"]["diagnostic_only"] is True, f"{tag} Flow5 exclusions")
    install = arm["installation"]
    motor, disc, cutout = (install[key] for key in ("motor", "propeller_disc", "cutout"))
    check(dict(W9=install["W9"], model=install["model"], motor_xyz_m=motor["station_xyz_m"],
               thrust_xyz_m=motor["thrust_point_xyz_m"], disc_xyz_m=disc["station_xyz_m"],
               clearance_after_cut_mm=cutout["required_disc_clearance_mm"]) == preview["installation_stations"]
          and install["W9"] == "open" and install["model"] == "uncut" and cutout["state"] == "unresolved"
          and install["frame"] == "geometry: x aft, y right, z up"
          and cutout["required_disc_clearance_mm"] == 15 and disc["diameter_mm"] == 254
          and motor["thrust_axis_xyz"] == disc["axis_xyz"] == [-1, 0, 0],
          f"{tag} installation or open cutout")
    overlap = install["interference"]
    root_lo, root_hi = overlap["root_chord_x_bounds_m"]
    motor_lo, motor_hi = motor["envelope_x_bounds_m"]
    disc_lo, disc_hi = disc["sweep_x_bounds_m"]
    check(root_lo <= motor_lo <= root_hi <= motor_hi and root_hi < disc_lo == disc_hi == disc["station_xyz_m"][0]
          and overlap["motor"] == "possible_overlap" and overlap["disc"] == "separate_at_root_chord"
          and "motor envelope" in cutout["motor_relief"] and "swept assembly" in cutout["disc_relief"]
          and arm["installation_source"] == dict(file="result.json", pointer="/mission/installation"),
          f"{tag} interference projection or cutout record")


def check_power(arms):
    demand = {}
    for tag, cases in arms.items():
        demand[tag] = {}
        for key, row in cases.items():
            state = row["state"]
            drive = state["propulsion"]
            if not drive:
                continue
            check(drive["mode"] == row["condition"]["power_mode"], f"{tag} {key} propulsion mode")
            if drive["electrical_equilibrium_supported"]:
                watts = state["electrical_power_w"]
                check(row["reader"]["support"] == "available" and watts > 0
                      and drive["electrical_power_w"] == watts and drive["thrust_n"] > 0,
                      f"{tag} {key} supported electrical demand")
                demand[tag][key] = watts
            else:
                check(state.get("electrical_power_w") is None, f"{tag} {key} unsupported power")
    check(demand["v1"].keys() == demand["v2"].keys() == demand["edit"].keys()
          and len(demand["edit"]) == 42, "electrical demand support across arms")
    deltas = {key: demand["edit"][key] - parent for key, parent in demand["v2"].items()}
    check(sum(delta > 1e-10 for delta in deltas.values()) == 32
          and sum(close(delta, 0) for delta in deltas.values()) == 10, "electrical demand changes")
    return {"matched_rows": len(deltas), "maximum_increase": max((delta, key) for key, delta in deltas.items()),
            "warm_expected_level_cruise_increases_w": {
                placement: deltas[f"warm-expected.cruise.{placement}.level"]
                for placement in ("pack_forward", "pack_aft")}}


def check_parent_bridge(first, second):
    changed = defaultdict(list)
    for key, a in first.items():
        b = second[key]
        compared = {"run_id", "source", "state"}
        check({k: v for k, v in a.items() if k not in compared} == {k: v for k, v in b.items() if k not in compared},
              f"{key} parent bridge case, condition or decision drift")
        check(a["source"].get("record") == b["source"].get("record")
              and a["source"]["case"] == b["source"]["case"], f"{key} parent bridge source pointers")
        x, y = a["state"], b["state"]
        observed_fields = {"electrical_power_w", "propulsion"}
        check({k: v for k, v in x.items() if k not in observed_fields}
              == {k: v for k, v in y.items() if k not in observed_fields}, f"{key} parent bridge state drift")
        check({k: v for k, v in x["propulsion"].items() if k not in {"electrical_power_w", "thrust_n"}}
              == {k: v for k, v in y["propulsion"].items() if k not in {"electrical_power_w", "thrust_n"}},
              f"{key} parent bridge propulsion support drift")
        for field, before, after in (
            ("state_power_w", x.get("electrical_power_w"), y.get("electrical_power_w")),
            ("propulsion_power_w", x["propulsion"].get("electrical_power_w"), y["propulsion"].get("electrical_power_w")),
            ("thrust_n", x["propulsion"].get("thrust_n"), y["propulsion"].get("thrust_n")),
        ):
            if before != after:
                check(before is not None and after is not None and close(before, after)
                      and (before > 0) == (after > 0) and (before < 0) == (after < 0),
                      f"{key} parent bridge {field} drift")
                changed[field].append((abs(after - before), key))
    check({key: len(rows) for key, rows in changed.items()}
          == dict(state_power_w=19, propulsion_power_w=19, thrust_n=33), "parent bridge changed field counts")
    return {key: dict(count=len(rows), maximum_absolute_change=max(rows)) for key, rows in changed.items()}


def check_native_diff(arms, cases, bases, ledger):
    parent, edit = cases["v2"], cases["edit"]
    check(ledger["parent_run_id"] == arms["v2"]["identity"]["run_id"]
          and ledger["parent_index_sha256"] == arms["v2"]["identity"]["result_sha256"]
          and ledger["parent_progress_sha256"] == arms["v2"]["source_sha256"]["progress"]
          and (ledger["parent_attempts"], ledger["edit_attempts"]) == (236, 229), "native difference ledger identity")
    check({row["case_id"]: (row["parent_attempts"], row["edit_attempts"]) for row in ledger["roles"]} == START_CHANGES
          and len(ledger["roles"]) == len(START_CHANGES), "native difference role inventory")
    by_category = Counter()
    used = defaultdict(set)
    basis_changes = {key for key in bases["v2"] if bases["v2"][key] != bases["edit"][key]}
    check(basis_changes == {key for key, (_, last) in START_CHANGES.items() if last == 0},
          "unexpected signed roll failure-basis transition")
    for row in ledger["roles"]:
        key = row["case_id"]
        before, after = parent[key], edit[key]
        delta = row["edit_attempts"] - row["parent_attempts"]
        check(row["delta"] == delta and row["category"] == before["category"] == after["category"]
              and row["edit_record"] == after["source"]["record"]
              and row["edit_execution"] == after["reader"]["execution"] == "dispatched"
              and row["edit_gap"] == after["state"].get("gap"), f"{key} native difference saved state")
        by_category[row["category"]] += delta
        for arm in ("parent", "edit"):
            refs = row[f"{arm}_event_lines"]
            check(len(refs) == row[f"{arm}_attempts"], f"{key} {arm} changed count references")
            for ref in refs:
                start, finish = ref["native_started"], ref["native_finished"]
                check(0 < start < finish and not {start, finish} & used[arm], f"{key} {arm} duplicated event line")
                used[arm].update({start, finish})
    check(by_category == ledger["by_category"] and sum(by_category.values()) == 229 - 236,
          "native difference seven-start reconciliation")
    return dict(by_category=by_category, signed_basis_changes=sorted(basis_changes))


def audit(arms, raw_points, approval, ledger):
    cases = {tag: check_inventory(tag, arm, raw_points[tag], approval) for tag, arm in arms.items()}
    check(cases["v1"].keys() == cases["v2"].keys() == cases["edit"].keys(), "logical roster across arms")
    check(arms["v1"]["installation"] == arms["v2"]["installation"] == arms["edit"]["installation"],
          "uncut installation drift")
    check(approval["source"]["revisions"]["b06"]["washout_deg"] == 2.5
          and approval["source"]["revisions"]["b06m7"]["washout_deg"] == 3.5, "approved washout inputs")
    all_points = sum(len(arm_cases) for arm_cases in cases.values())
    result = {"case_rows": all_points, "arms": {}}
    bases = {}
    for tag, arm in arms.items():
        rows = cases[tag]
        check_work(tag, arm, rows)
        pitch = check_pitch_and_static_margin(tag, arm, rows)
        bases[tag], signed = check_roll(tag, arm, rows)
        check_stability_and_warnings(tag, arm, rows)
        check_cg_stall_and_installation(tag, arm, rows, approval)
        result["arms"][tag] = dict(pitch=pitch, signed_roll=signed)
    result["electrical_demand"] = check_power(cases)
    result["parent_compact_bridge"] = check_parent_bridge(cases["v1"], cases["v2"])
    result["native_work_difference"] = check_native_diff(arms, cases, bases, ledger)
    return result


if __name__ == "__main__":
    print(json.dumps(audit(*load_public()), indent=2, allow_nan=False))
