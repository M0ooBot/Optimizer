"""Check the published K7 Plane UI exports and preservation receipts offline."""

from hashlib import sha256
from itertools import product
import json
from math import fsum, isclose
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[6]
SOURCE = "db5dc6c2ce1654eba418f62faa284f4f3451c31a:docs/studies/fw-integration/m7/recovery/b06-trial"
CRUISE = "warm-expected.cruise.pack_forward.level"
VSM = "low-speed.vsm"
OFF = "warm-expected.launch.initial.off"
HIGH = {f"{OFF}.roll.{word}.high": sign for word, sign in (("minus", -1), ("plus", 1))}
OPERATING = {
    CRUISE, OFF, "warm-high.launch.initial.level", "design-high.launch.initial.level",
    "design-expected.cruise.pack_aft.level", "warm-high.cruise.pack_aft.level",
    "warm-high.cruise.pack_aft.off", *HIGH,
    *(f"warm-expected.launch.initial.{mode}.roll.{sign}.high"
      for mode, sign in product(("level", "full", "steady"), ("minus", "plus"))),
    *(f"warm-expected.launch.{role}.off.roll.{sign}.low"
      for role, sign in product(("initial", "established"), ("minus", "plus"))),
}
SERIES = {(CRUISE, f"{CRUISE}:native-strips"), (VSM, f"{VSM}:vsm-lift-curve")}
IDENTITY = ("run_id", "result_sha256")
SIZE = ("files", "bytes", "directories")
UI_REVISION = "ab64350cd9e9277579e2417f2d2068f5659f8c9e"
GAP = "No signed differential travel interval at this pitch"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def close(left, right):
    return isclose(left, right, rel_tol=0, abs_tol=1e-10)


def subset(mapping, fields):
    return {field: mapping[field] for field in fields}


def digest(text):
    return isinstance(text, str) and re.fullmatch("[0-9a-f]{64}", text) is not None


def rows_digest(rows):
    canonical = json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256((canonical + "\n").encode()).hexdigest()


def blob(path):
    return subprocess.check_output(["git", "show", f"{SOURCE}/{path}"], cwd=ROOT)


def load_public():
    def read(path):
        return json.loads(blob(f"preflight/{path}.json"))

    arms = read("b06-parent-postcheck")["arms"] | read("b06m7-v2-postcheck")["arms"]
    retained = {f"original-{tag}": (arms[tag]["identity"], arms[tag]["postcheck_inventory"])
                for tag in ("v1", "v2")}
    retained["edit-v2"] = (arms["edit"]["identity"], arms["edit"]["postcheck_inventory"])
    for tag in ("v1", "v2"):
        reverse = read(f"b06-{tag}-reverse-postcheck")
        retained[f"reverse-{tag}"] = (reverse["identity"], reverse["inventory"])
    child = read("b06-signed-forces")["runs"]["targeted-child"]
    retained["targeted-child"] = (child, dict(files=2225, bytes=514459295, directories=8))
    signed = {(row["arm"], row["case_id"]): row["observation_sha256"]
              for row in map(json.loads, blob("preflight/b06-signed-forces.jsonl").splitlines())}
    saved = {}
    for tag in ("v2", "edit"):
        arm = arms[tag]
        raw = blob(f"preflight/{arm['points']['file']}")
        check(sha256(raw).hexdigest() == arm["points"]["sha256"], f"{tag} points digest")
        saved[tag] = {row["case_id"]: row for row in map(json.loads, raw.splitlines())}

    compare = read("b06-washout-comparison.raw")
    cruise = next(row for row in compare["matched"] if row["baseline"]["case_id"] == CRUISE)
    for side, tag in (("baseline", "v2"), ("edited", "edit")):
        identity = arms[tag]["identity"]
        check(compare[side]["run"]["run_id"] == identity["run_id"]
              and compare[side]["result_sha256"] == identity["result_sha256"]
              and cruise[side]["case_id"] == CRUISE
              and subset(cruise[side]["condition"], saved[tag][CRUISE]["condition"]) == saved[tag][CRUISE]["condition"],
              f"{side} matched load owner")
    return (json.loads(blob("browser/evidence.json")), read("b06-final-inventories"),
            retained, arms, saved, signed, cruise)


def check_inventories(final, retained):
    artifacts = final["artifacts"]
    check(final["schema"] == "fw-k7-b06-final-inventories-public-v1"
          and artifacts.keys() == retained.keys(), "final inventory roster")
    for tag, entry in artifacts.items():
        identity, initial = retained[tag]
        check(subset(entry, IDENTITY) == subset(identity, IDENTITY)
              and subset(entry, SIZE) == subset(initial, SIZE), f"{tag} retained identity or size")
        check(entry["same_inventory"] is True
              and all(entry[key] == 0 for key in ("guard_payload_wait", "original_unit_wait", "output_copy_wait"))
              and all(digest(entry[key]) for key in ("initial_capture_sha256", "recheck_projection_sha256",
                                                      "recheck_closure_sha256", "recheck_terminal_sha256")),
              f"{tag} preservation or closure")
    check(len({entry["run_id"] for entry in artifacts.values()}) == 6
          and len({entry["initial_capture_sha256"] for entry in artifacts.values()}) == 6
          and all(final[key] == sum(entry[key] for entry in artifacts.values()) for key in SIZE),
          "inventory uniqueness or totals")
    return artifacts


def check_coverage(report, arm, rows):
    readonly = report["browser_export_transactions"]
    transactions = {(tx["case_id"], tx["evidence_id"]): tx for tx in readonly}
    check(len(readonly) == len(transactions) == 21
          and transactions.keys() == {(case_id, None) for case_id in OPERATING} | SERIES
          and {key for key, _ in SERIES} <= rows.keys()
          and all(digest(tx["sha256"]) and tx["bytes"] > 0 and tx["elapsed_s"] > 0 for tx in readonly)
          and close(fsum(tx["elapsed_s"] for tx in readonly), report["browser_export_sum_click_to_file_s"]),
          "export transaction coverage")
    visits = report["visited_operating_case_ids"]
    check(len(visits) == 19 and set(visits) == OPERATING <= rows.keys(), "operating case selections")
    check(len(report["cg_station_case_ids"]) == 17
          and set(report["cg_station_case_ids"]) == arm["cg"]["cases"].keys(), "CG coverage")
    plot = report["plots"]["vsm"]
    low = arm["low_speed"]
    check(plot["case_id"] == VSM and plot["evidence_id"] in rows[VSM]["evidence_ids"]
          and plot["rows"] == low["counts"]["attempted_states"] == 9
          and report["low_speed"] == dict(subset(low, ("status", "physical_stall")),
                                            **subset(low["counts"], ("attempted_states", "supported_states")))
          and report["flow5"] == {key: value["status"] for key, value in arm["flow5"]["phases"].items()}
          and report["warning_count"] == len(arm["warnings"]) == 13, "support or warning coverage")

    expected = {key: arm["requirements"][key]["governing_case"] for key in ("W2", "W3", "W4")}
    stability = {key: value["governing"]["case_id"] for key, value in arm["stability"].items()}
    roll = arm["requirements"]["W5"]
    expected |= stability | {"W5.direct": roll["governing_direct_setting"][0]}
    expected |= {f"W5.{item['speed_m_s']}.{item['sign']}": item["governing"]["case_id"]
                 for item in roll["signed_governors"]}
    check(report["stability_governors"] == stability and report["limiting_cases"].keys() == expected.keys(),
          "limiting case roster")
    for key, case_id in expected.items():
        row = rows[case_id]
        state = row["state"]
        actual = report["limiting_cases"][key]
        check(actual == dict(case_id=case_id, **subset(row["reader"], ("status", "support")),
                             roll_travel_margin_deg=state.get("travel_margin_deg"),
                             roll_travel_basis=("signed travel does not bracket balance (equivalent command shortfall)"
                                                if key.startswith("W5.") else None))
              and case_id in visits, f"{key} limiting case")
    return transactions


def check_installation(report, saved):
    install = report["installation"]
    motor, disc = install["motor"], install["propeller_disc"]
    overlap = install["interference"]
    root_low, root_high = overlap["root_chord_x_bounds_m"]
    motor_low, motor_high = motor["envelope_x_bounds_m"]
    check(install == saved and install["model"] == "uncut" and install["W9"] == "open"
          and install["cutout"]["state"] == "unresolved" and install["cutout"]["required_disc_clearance_mm"] == 15
          and motor["station_xyz_m"] == [0.3687, 0, 0.016]
          and motor["thrust_point_xyz_m"] == disc["station_xyz_m"] == [0.401, 0, 0.016]
          and disc["diameter_mm"] == 254 and disc["sweep_x_bounds_m"] == [0.401, 0.401]
          and overlap["motor"] == "possible_overlap" and max(root_low, motor_low) < min(root_high, motor_high)
          and overlap["disc"] == "separate_at_root_chord" and root_high < disc["sweep_x_bounds_m"][0],
          "installation or W9")


def read_export(revision, filename, report, transactions, key, identity, read_blob):
    raw = read_blob(f"browser/{revision}/{filename}")
    tx = transactions[key]
    check(len(raw) == tx["bytes"]
          and sha256(raw).hexdigest() == tx["sha256"] == report["public_assets_sha256"][filename],
          f"{revision} {filename} byte binding")
    data = json.loads(raw)
    run = data["run"]
    check(subset(run, ("run_id", "revision", "model_sha256"))
          == subset(identity, ("run_id", "revision", "model_sha256"))
          and run["kind"] == "mission" and run["engine"] == "fw-successor-routine-v1"
          and run["owner_verified"] is run["run_id_verified"] is True and run["status"] == "completed"
          and run["parent_run_id"] is None and run["design_folder"] == "flying-wing-1"
          and run["configuration"] == dict(id="stock-direct-v2", fingerprint=identity["configuration_fingerprint"])
          and run["solver"]["executable_sha256"] == identity["avl_sha256"],
          f"{revision} {filename} export owner")
    return data


def check_roll(data, row, parent, focus, observation, sign):
    case = data["case"]
    point = case["point"]
    state = point["state"]
    fields = ("assessment", "available_roll_range_deg", "gap", "helix", "pitch_deg", "sign", "travel_margin_deg")
    low, high = state["available_roll_range_deg"]
    check(case["case_id"] == point["id"] == row["case_id"] and point["parent"] == OFF
          and case["condition"] == point["condition"]
          and subset(point["condition"], row["condition"]) == row["condition"]
          and case["status"] == state["status"] == row["reader"]["status"] == "supported"
          and case["support"] == row["reader"]["support"] == "available"
          and case["observation_verified"] is True and point["observation_hashes"]["full"] == observation
          and point["sign"] == state["sign"] == sign and state["helix"] == sign * 0.07
          and state["assessment"] == "fail" and state["gap"] == GAP and state["attempts"] == []
          and point["counts"]["native_invocations"] == 0
          and close(state["pitch_deg"], parent["state"]["elevator_deg"] + 2)
          and low > high and close(high - low, state["travel_margin_deg"])
          and subset(state, fields) == subset(row["state"], fields)
          and focus == dict(subset(state, fields), status="supported"),
          f"{row['case_id']} signed empty interval export")


def check_loading(data, report, saved, observation, comparison, side):
    plot, series = report["plots"]["cruise"], data["series"]
    rows = data["rows"]
    check(plot["case_id"] == series["case_id"] == series["source_case_id"] == CRUISE
          and plot["evidence_id"] == series["evidence_id"] == f"{CRUISE}:native-strips"
          and series["evidence_id"] in saved["evidence_ids"] and series["method"] == "AVL"
          and series["observation_sha256"] == observation
          and series["support"] == saved["reader"]["support"] == "available"
          and data["chart"] == plot["chart"] and plot["rows"] == len(rows) == 284
          and plot["rows_sha256"] == rows_digest(rows)
          and {row["strip_id"] for row in rows} == set(range(1, 285)), "wing-loading selection or strip coverage")
    distribution = comparison["load_distribution"]
    edge, start = distribution["common_semispan_m"], distribution["outer_start_y_m"]
    expected = distribution[side]
    main, outer, fins = [], [], {"left": [], "right": []}
    for row in rows:
        lo, hi = row["y_left_m"], row["y_right_m"]
        density, lift = row["lift_per_span_n_m"], row["lift_n"]
        check(lo < row["y_m"] < hi and close(lift, -row["force_wind_n"][2])
              and close(lift, density * (hi - lo))
              and row["side"] in fins and row["span_region"] in ("wing", "tip_blend_or_fin"), "strip force or geometry")
        if row["span_region"] == "wing":
            for clip, measures in ((0, main), (start, outer)):
                width = max(0, min(hi, edge) - max(lo, clip)) + max(0, min(hi, -clip) - max(lo, -edge))
                measures.append(density * width)
        else:
            fins[row["side"]].append(lift)
    total = fsum(main)
    share = 100 * fsum(outer) / total
    power = saved["state"]["electrical_power_w"]
    check(close(start, 0.6 * edge) and close(edge, expected["integrated_span_m"])
          and expected["evidence_id"] == series["evidence_id"]
          and close(total, expected["main_wing_lift_n"]) and close(fsum(outer), expected["outer_lift_n"])
          and close(share, expected["outer_share_pct"])
          and all(close(fsum(values), expected["fin_loads_n"][f"tip_blend_or_fin {fin}"]) for fin, values in fins.items())
          and power == comparison["metrics"]["electrical_power_w"][side]["value"]
          and report["propulsion"] == dict(case_id=CRUISE, electrical_power_w=power),
          "matched cruise load distribution or displayed power")
    return dict(lift_n=fsum(row["lift_n"] for row in rows), outer_share_pct=share, electrical_power_w=power)


def verify(evidence, final, retained, arms, saved, signed, cruise, read_blob=blob):
    artifacts = check_inventories(final, retained)
    launcher = evidence["launcher"]["observed"]
    launch_op = evidence["launcher"]["operation"]
    selections = {}
    result = {}
    check(evidence["schema"] == "fw-b06-installed-plane-ui-evidence-v1"
          and evidence["browser"].keys() == {"b06", "b06m7"} and launcher["plane_ui_revision"] == UI_REVISION
          and launcher["server_returncode"] == 0 and launcher["pidfd_exit_observed"] is True
          and launcher["signals_sent"] == ["SIGINT"] and launch_op["guard_closure"] == "clear"
          and all(launch_op[key] == 0 for key in ("attached_wait", "original_guard_child_wait", "tee_wait")),
          "launcher identity or exit")
    for revision, tag, artifact, signed_arm, side in (
        ("b06", "v2", "original-v2", "parent-v2", "baseline"),
        ("b06m7", "edit", "edit-v2", "edit-v2", "edited"),
    ):
        report, arm, rows = evidence["browser"][revision], arms[tag], saved[tag]
        identity = arm["identity"]
        finished, op = artifacts[artifact]["browser"], report["operation"]
        selections[identity["run_id"]] = dict(case_id=CRUISE, revision=revision,
                                              status="supported", support="available",
                                              result_sha256=identity["result_sha256"])
        check(subset(report, IDENTITY) == subset(identity, IDENTITY)
              and report["model_sha256"] == launcher["model_sha256"] == identity["model_sha256"]
              and report["plane_ui_revision"] == UI_REVISION
              and report["original_client_receipt_sha256"] == arm["source_sha256"]["receipt"]
              and report["original_client_delivery_sha256"] == arm["source_sha256"]["delivery"],
              f"{revision} saved browser identity")
        check(op["guard_closure"] == "clear"
              and all(op[key] == 0 for key in ("attached_wait", "original_guard_child_wait", "tee_wait"))
              and finished["readback_sha256"] == op["receipt_sha256"]
              and finished["termination_sha256"] == op["terminal_sha256"]
              and finished["closure_sha256"] == op["closure_sha256"]
              and finished["both_browser_inventories_match_initial_capture"] is True
              and digest(report["saved_inventory_before_sha256"])
              and report["saved_inventory_before_sha256"] == report["saved_inventory_after_sha256"]
              and report["saved_inventory_files"] == artifacts[artifact]["files"],
              f"{revision} browser preservation or closure")
        transactions = check_coverage(report, arm, rows)
        check_installation(report, arm["installation"])
        check(set(finished["focused_roll_cases"]) == report["focused_power_off_roll"].keys() == HIGH.keys()
              and finished["operating_point_export_count"] == len(OPERATING) and finished["installation_verified"] is True,
              f"{revision} signed OFF export or installation coverage")
        for case_id, sign in HIGH.items():
            filename = f"off-high-roll-{'minus' if sign < 0 else 'plus'}-export.json"
            data = read_export(revision, filename, report, transactions, (case_id, None), identity, read_blob)
            check_roll(data, rows[case_id], rows[OFF], report["focused_power_off_roll"][case_id],
                       signed[signed_arm, case_id], sign)
        data = read_export(revision, "wing-loading-export.json", report, transactions,
                           (CRUISE, f"{CRUISE}:native-strips"), identity, read_blob)
        result[revision] = check_loading(data, report, rows[CRUISE], signed[signed_arm, CRUISE], cruise, side)
    check(launcher["saved_runs"] == selections, "launcher saved selections")
    return result


if __name__ == "__main__":
    print(json.dumps(verify(*load_public()), indent=2))