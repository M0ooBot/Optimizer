"""Offline M8 checks of selected public M7 DIRECT evidence from pinned Git bytes."""

from argparse import ArgumentParser
from collections import defaultdict
from copy import deepcopy
import csv
from hashlib import sha256
from io import BytesIO
import json
from math import fsum
from pathlib import Path
import re
from subprocess import check_output
import tarfile
from zipfile import ZipFile

from tools.fw_m3_balance_audit import GRAVITY, Checks, assignments, native_balance
from tools.fw_m8.deck import Commands, build_deck, check_commands, check_geometry
from tools.fw_m8.mass import FILES, reconstruct_model
from tools.fw_m8.physics import (
    RAW, check_cruise_stability, check_native_capture,
    close, read_public_mission, vector,
)


ROOT = Path(__file__).resolve().parents[5]
ARCHIVE = "7f29f4d3c37d1e3da1f9d715fd4da1354e52b7f1"
DIRECT = "27ca95cee0d2f8f5aef95abc481d0092e4b7850f"
READER = "f93ae544515f2b4c9e1af65f5cf47b224598d6df"
ARCHIVE_DIR = "docs/studies/fw-integration/m7/workflow/b19/archive"
READER_REPORT = "docs/studies/fw-integration/m7/workflow/b19/raw-reader.json"
ARCHIVE_SHA256 = "f4b0f73341ead16216202f5462a14fe46698889817f77229e93375031ecbf53c"
RESULT_SHA256 = "54c154c16288e9915b44bed2d53b7d6aa7ba4b5c7cec7f0156e7cfe507ac0c9d"
CLIENT_ARCHIVE_SHA256 = "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837"
EVENTS_SHA256 = "836df6a193f5dea29a6e73ae7d6bdb3f4aede7866d5a6dbbe798101fa939d46f"
SCHEDULER_SHA256 = "74a593ee5bb69f1e7e06847b06612d6c88c68153c293afbde6d03227e9a2d993"
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
PART = re.compile(r"part-\d{4}\.zip\Z")
LATTICE = re.compile(r"airplane\.avl(?:\.af\d+)?\Z")
STRIP = re.compile(r"(?:bracket|direct)/native/b19-full/thick-inviscid/[^/]+\.csv\Z")
CRUISE = "warm-high.cruise.pack_aft.off"
ROLL_CASES = (
    "warm-expected.launch.initial.off.roll.minus.low",
    "warm-expected.launch.initial.off.roll.plus.low",
    "warm-expected.launch.established.off.roll.minus.nominal",
    "warm-expected.launch.established.off.roll.plus.nominal",
)
FLOW_CASES = {
    "cruise": "warm-expected.cruise.pack_aft.level",
    "climb": "warm-expected.launch.initial.steady",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def git_bytes(revision, name, git="git"):
    return check_output([git, "show", f"{revision}:{name}"], cwd=ROOT)


class Archive:
    """Fetch selected, verified archive members without materializing a run."""

    def __init__(self, git="git"):
        self.git = git
        raw = git_bytes(ARCHIVE, f"{ARCHIVE_DIR}/manifest.json", git)
        require(digest(raw) == ARCHIVE_SHA256, "public archive manifest mismatch")
        self.index = json.loads(raw)
        require(self.index["schema"] == "fw-m7-public-archive-v1", "unexpected archive schema")
        run, = self.index["runs"]
        require(run["revision"] == "b19" and run["result_sha256"] == RESULT_SHA256,
                "unexpected archive run")
        self.root = run["path"]
        self.run_id = run["run_id"]
        self.files = {}
        self.verified_parts = set()

    def read_many(self, names):
        requested = set(names)
        grouped = defaultdict(set)
        for name in requested - self.files.keys():
            descriptor = self.index["files"][name]
            require(0 <= descriptor["length"] <= 32 * 1024**2, "archive file exceeds read bound")
            for key in descriptor["chunks"]:
                chunk = self.index["chunks"][key]
                require(DIGEST.fullmatch(key) and PART.fullmatch(chunk["part"])
                        and 0 < chunk["length"] <= 8 * 1024**2, "invalid chunk address")
                grouped[chunk["part"]].add(key)
        chunks = {}
        for part, keys in sorted(grouped.items()):
            expected = self.index["parts"][part]
            data = git_bytes(ARCHIVE, f"{ARCHIVE_DIR}/{part}", self.git)
            require(len(data) == expected["length"] and len(data) <= 64 * 1024**2
                    and digest(data) == expected["sha256"], "public archive part mismatch")
            with ZipFile(BytesIO(data)) as archive:
                require(len(archive.namelist()) == len(set(archive.namelist())), "duplicate public ZIP entry")
                for key in keys:
                    info = archive.getinfo(key)
                    require(info.file_size == self.index["chunks"][key]["length"], "public chunk length mismatch")
                    value = archive.read(info)
                    require(digest(value) == key, "public archive chunk mismatch")
                    chunks[key] = value
            self.verified_parts.add(part)
            del data
        for name in requested - self.files.keys():
            descriptor = self.index["files"][name]
            raw = b"".join(chunks[key] for key in descriptor["chunks"])
            require(len(raw) == descriptor["length"] and digest(raw) == descriptor["sha256"],
                    "public artifact mismatch")
            if name.startswith(self.root + "/objects/"):
                require(name.rsplit("/", 1)[1] == descriptor["sha256"], "content-addressed object key mismatch")
            self.files[name] = raw
        return {name: self.files[name] for name in requested}

    def read(self, name):
        return self.read_many([name])[name]


def object_name(result, key):
    require(isinstance(key, str) and DIGEST.fullmatch(key)
            and result["blob_index"].get(key) == f"objects/{key}", "invalid saved object binding")
    return f"objects/{key}"


def compact_state(dense):
    state = deepcopy(dense)
    for name in ("loads", "profile"):
        if state.get(name):
            state[name].pop("strips", None)
    if state.get("avl"):
        state["avl"]["moment"].pop("strips", None)
        for mesh in state["avl"]["mesh"]["surfaces"]:
            mesh.pop("strips", None)
    if "attempts" in state:
        state["attempts"] = [compact_state(attempt) for attempt in dense["attempts"]]
    return state


def case_row(result, identity, captured):
    row = result["mission_result"]["records"][identity]
    require(captured.get("id") == identity and dict(captured, state=compact_state(captured["state"])) == row,
            "case object is bound to a different observation")
    plan, = [case for case in result["cases"] if case["case_id"] == identity]
    require(plan["category"] == row["phase"] and plan["mode"] == row["mode"]
            and plan["condition"] == row["condition"], "stored case differs from the plan")
    return captured


def attempt_row(row, captured):
    state = row["state"]
    selected = state["attempts"][-1] if row["phase"] == "roll" else state
    stable = ("state_id", "condition", "loads", "avl", "profile", "alpha_deg", "elevator_deg", "aileron_deg",
              "aerodynamic_input", "thrust_body_n", "thrust_moment_body_nm", "force_body_n", "moment_body_nm")
    require(all(captured.get(key) == selected.get(key) for key in stable),
            "native attempt object disagrees with the selected state")
    return selected


def case_parts(result, identity):
    row = result["mission_result"]["records"][identity]
    selected = row["state"]["attempts"][-1] if row["phase"] == "roll" else row["state"]
    case = result["evidence_index"][identity]
    attempt = case["attempts"][str(selected["state_id"])]
    native = {key: object_name(result, value) for key, value in attempt["native"].items()
              if key in RAW or LATTICE.fullmatch(key)}
    require(set(RAW) <= native.keys(), "native artifact inventory is incomplete")
    return object_name(result, case["case"]), object_name(result, attempt["state"]), native


def declared_condition(case_id, row, declaration, model):
    condition = row["condition"]
    day, = [item["atmosphere"] for item in [declaration["primary"], *declaration["variations"]]
            if item["mass_case"] == condition["mass_case"]
            and item["atmosphere"]["temperature_k"] == condition["atmosphere"]["temperature_k"]]
    for key in ("density_kg_m3", "dynamic_viscosity_pa_s", "pressure_pa", "temperature_k"):
        close(condition["atmosphere"][key], day[key], f"{case_id} declared {key}", 1e-12)
    phase = row["phase"]
    if phase in ("launch", "roll"):
        role = case_id.split(".")[2]
        point, = [launch for launch in declaration["launch"] if launch["id"] == role]
        placement = declaration["forward"]
    else:
        point = declaration[phase]
        placement = case_id.split(".")[2]
        require(placement in declaration["cruise_placements"], "unknown declared cruise installation")
    require(condition["placement"] == placement, "published placement differs from declaration")
    close(condition["speed_m_s"], point["speed_m_s"], "declared mission speed")
    mass = model.evaluate(placement, condition["mass_case"])
    close(condition["mass_kg"], mass["mass_kg"], "independent case mass")
    vector(condition["cg_xyz_m"], mass["cg_xyz_m"], "independent case CG")
    return dict(speed_m_s=point["speed_m_s"], atmosphere=day, mass_kg=mass["mass_kg"],
                cg_xyz_m=mass["cg_xyz_m"])


def roll_command(identity, row, final, parent, parent_native, scale, band):
    parent_id, sign_label, edge = identity.rsplit(".", 2)
    parent_id = parent_id.removesuffix(".roll")
    sign = {"minus": -1, "plus": 1}[sign_label]
    offset = {"low": -band, "nominal": 0., "high": band}[edge]
    state = row["state"]
    require(row["parent"] == parent_id == parent["id"] and row["sign"] == sign and row["edge"] == edge,
            "signed roll is bound to the wrong launch parent or pitch case")
    require(state["sign"] == sign and state["parent_state_sha256"] == parent["observation_hashes"]["full"],
            "signed roll parent evidence differs")
    parent_cl = assignments(parent_native["totals.txt"])["CLtot"]
    pitch = parent["state"]["elevator_deg"] + offset
    close(state["target_cl"], parent_cl, "roll matched parent lift coefficient")
    close(state["parent_lift_n"], scale * parent_cl, "roll matched parent lift", .002)
    close(state["pitch_deg"], pitch, "roll pitch band")
    close(state["band_offset_deg"], offset, "declared pitch band edge")
    close(state["helix"], sign * .07, "declared signed launch helix")
    close(final["aileron_deg"], state["required_roll_deg"], "published roll command", 5e-6)
    return dict(roll_deg=state["required_roll_deg"], helix=sign * .07, pitch_deg=pitch,
                lift_coefficient=parent_cl)


def check_power_binding(state, mode, installation):
    applied = state["installed_propulsion"]
    solver = state["aerodynamic_input"]
    require(applied["mode"] == state["mode"] == mode and solver["model"] == "inviscid AVL without propulsion"
            and "power_mode" not in solver and "thrust_n" not in solver, "inviscid and installed mode binding differs")
    vector(applied["thrust_axis_geometry"], installation["thrust_axis"], "installed thrust axis")
    vector(applied["thrust_point_geometry_m"], installation["thrust_point_xyz_m"], "installed thrust point")
    close(applied["thrust_n"], state["thrust_n"], "installed thrust magnitude")
    vector(applied["thrust_body_n"], state["thrust_body_n"], "installed thrust vector")
    vector(applied["thrust_moment_body_nm"], state["thrust_moment_body_nm"], "installed thrust moment")
    require(applied["power"] == state["power"] and applied["electrical_power_w"] == state["electrical_power_w"],
            "installed electrical evidence differs")


def artifacts_for(archive, result, cases):
    requests = {identity: case_parts(result, identity) for identity in cases}
    names = {archive.root + "/" + name for case, attempt, native in requests.values()
             for name in (case, attempt, *native.values())}
    data = archive.read_many(names)
    by_name = {name.removeprefix(archive.root + "/"): raw for name, raw in data.items()}
    out = {}
    for identity, (case, attempt, native) in requests.items():
        row = case_row(result, identity, json.loads(by_name[case]))
        final = attempt_row(row, json.loads(by_name[attempt]))
        out[identity] = row, final, {name: by_name[locator] for name, locator in native.items()}
    return out


def audit_cases(result, archive, *, dynamics, reader):
    declaration = read_public_mission()
    issued = result["mission"]["installation"]
    original = declaration["installation"]
    for field, wanted in (
        (issued["motor"]["station_xyz_m"], original["motor_xyz_m"]),
        (issued["motor"]["thrust_point_xyz_m"], original["thrust_point_xyz_m"]),
        (issued["motor"]["thrust_axis_xyz"], original["thrust_axis"]),
        (issued["propeller_disc"]["station_xyz_m"], original["disc_center_xyz_m"]),
    ):
        vector(field, wanted, "uncut installed geometry")
    require(issued["model"] == "uncut" and issued["W9"] == "open", "W9 installation state differs")
    design = f"designs/{result['design_folder']}"
    suffixes = {name: f"{design}/geometry/b19/{name}" for name in FILES}
    workbook_key = f"{design}/workbook.xlsx"
    expected = result["bindings"]["snapshot_hashes"]
    catalog_keys = [key for key in expected if key.startswith("catalog/")]
    source_keys = [*suffixes.values(), *catalog_keys, workbook_key]
    sources = archive.read_many(archive.root + f"/inputs/{key}" for key in source_keys)
    def source(key):
        data = sources[archive.root + f"/inputs/{key}"]
        require(digest(data) == expected[key], "input snapshot binding differs")
        return data
    export = {name: source(key) for name, key in suffixes.items()}
    catalog = {key.removeprefix("catalog/"): source(key) for key in catalog_keys}
    workbook = source(workbook_key)
    model = reconstruct_model(export, workbook, catalog)
    cases = list(dict.fromkeys([
        CRUISE, *FLOW_CASES.values(), *ROLL_CASES,
        *(row["case_id"] for kind in ("points", "signed") for row in reader[kind]),
        *sorted({identity.rsplit(".roll.", 1)[0] for identity in ROLL_CASES}),
    ]))
    evidence = artifacts_for(archive, result, cases)
    quantities = result["mission_result"]["identity_data"]["quantities"]
    close(quantities["pitch_trim_throw"]["pitch_trim_band"], 2., "B19 pitch model band")
    close(quantities["helix_angle"]["wingtip_helix_min"], .07, "B19 launch helix target")
    summaries = {}
    for identity in cases:
        row, saved, native = evidence[identity]
        condition = declared_condition(identity, row, declaration, model)
        cg = condition["cg_xyz_m"]
        rho, speed = condition["atmosphere"]["density_kg_m3"], condition["speed_m_s"]
        deck = build_deck(export, workbook, catalog, reference_xyz_m=cg, fins=True)
        lattice = check_geometry(deck, {name: raw for name, raw in native.items() if LATTICE.fullmatch(name)})
        summary = check_native_capture(native, saved["loads"], deck.dimensions, cg, density=rho, speed=speed)
        scale = rho * speed**2 * deck.dimensions[0] / 2
        totals = assignments(native["totals.txt"])
        if row["phase"] == "roll":
            parent_id = identity.rsplit(".roll.", 1)[0]
            parent, _, parent_raw = evidence[parent_id]
            # These are the fixed B19 W3/W5 protocol values used for DIRECT.
            command = roll_command(identity, row, saved, parent, parent_raw, scale, band=2.)
            close(totals["Cltot"], 0., "direct rolling equilibrium", .00002)
        elif row["mode"] == "off":
            command = dict(roll_deg=0., lift_coefficient=condition["mass_kg"] * GRAVITY / scale,
                           pitch_coefficient=0.)
        else:
            # The closed equilibrium comes from the checked raw point. These
            # command checks bind it to the archived fixed-angle attempt.
            command = dict(roll_deg=0., alpha_deg=totals["Alpha"], pitch_deg=totals["pitch"])
        if row["phase"] == "roll" or row["mode"] == "off":
            check_commands(native["commands.txt"], Commands(speed, rho, **command))
        else:
            check_fixed_powered(native["commands.txt"], speed, rho, command)
        checks = Checks()
        balance = native_balance(checks, saved, condition, original, native)
        require(not checks.issues, f"{identity}: {checks.issues}")
        if row["phase"] != "roll":
            check_power_binding(row["state"], row["mode"], original)
            close(balance["normal_n"], 0., "direct normal force balance", .003)
            close(balance["pitch_nm"], 0., "direct pitch balance", .0003)
            if row["mode"] != "off":
                close(balance["axial_n"], 0., "direct axial balance", .01)
        stability = check_cruise_stability(native["stability.txt"], row, quantities,
                                           dynamics=dynamics) if identity == CRUISE else {}
        summaries[identity] = dict(lattice=lattice, capture=summary, balance=balance, stability=stability)
    return summaries, evidence


def check_fixed_powered(raw, speed, density, rounded):
    # AVL prints fixed Alpha and deflections to five decimal places. Verify
    # the actual full-precision commands independently of this round-trip.
    text = raw.decode("ascii")
    actual = {}
    for field in ("a a", "d1 d1"):
        matches = [line.removeprefix(field + " ") for line in text.splitlines() if line.startswith(field + " ")]
        require(len(matches) == 1, "powered case lacks unique fixed commands")
        actual[field] = float(matches[0])
    close(actual["a a"], rounded["alpha_deg"], "fixed AoA printed by native result", 5e-6)
    close(actual["d1 d1"], rounded["pitch_deg"], "fixed pitch printed by native result", 5e-6)
    check_commands(raw, Commands(speed, density, 0., alpha_deg=actual["a a"], pitch_deg=actual["d1 d1"]))


def check_reported_cruise(result, evidence):
    stability = result["mission_result"]["report"]["cruise_stability"]
    w6, w12 = (stability[name]["governing"] for name in ("W6", "W12"))
    require(w6["case_id"] == CRUISE == w12["case_id"], "published cruise governor source differs")
    close(w6["value"], evidence["cn_beta_per_rad"], "published governing yaw stiffness")
    require(w6["assessment"] == evidence["W6"], "published governing W6 outcome differs")
    if "W12_nominal" in evidence:
        close(w12["value"], evidence["damping"], "published governing Dutch roll damping")
        require(w12["assessment"] == evidence["W12_nominal"], "published governing W12 outcome differs")


def flow_point(raw, force_scale, chord):
    """Read the incidence, speed and integrated coefficients from one native Flow5 CSV."""
    rows = list(csv.reader(raw.decode("utf-8").splitlines()))
    incidence = rows[4]
    header = [name.strip() for name in rows[6]]
    coefficients = dict(zip(header, map(float, rows[7]), strict=True))
    require({"CL", "CD_inviscid", "CD_viscous", "Cm_inviscid"} <= coefficients.keys(),
            "native Flow5 force coefficient columns changed")
    close(coefficients["CD_viscous"], 0., "Flow5 inviscid method")
    return dict(alpha_deg=float(incidence[0]), speed_m_s=float(incidence[-1]),
                lift_n=coefficients["CL"] * force_scale, cm=coefficients["Cm_inviscid"],
                induced_drag_n=coefficients["CD_inviscid"] * force_scale,
                pressure_pitch_nm=coefficients["Cm_inviscid"] * force_scale * chord)


def validate_projected(projected, integrated):
    columns = projected["columns"]
    strips = projected["projected_strips"]
    require(columns == ["left_m", "right_m", "lift_n", "induced_drag_n"] and strips,
            "Flow5 projected array lost its physical columns")
    require(all(len(strip) == len(columns) and strip[0] < strip[1] for strip in strips),
            "Flow5 projected array contains an invalid strip")
    require(all(first[1] <= second[0] + 1e-10 for first, second in zip(strips, strips[1:])),
            "Flow5 projected array contains overlapping or out-of-order strips")
    close(fsum(strip[2] for strip in strips), integrated["lift_n"], "Flow5 projected lift closure", 2e-5)
    close(fsum(strip[3] for strip in strips), integrated["induced_drag_n"],
          "Flow5 projected drag closure", 2e-5)


def audit_flow(result, archive, evidence, summaries):
    comparisons = result["flow5"]["comparisons"]
    required = {}
    for phase, item in comparisons.items():
        require(phase in FLOW_CASES and item["case_id"] == FLOW_CASES[phase], "Flow5 source case identity changed")
        for name, expected in item["artifacts"].items():
            if STRIP.fullmatch(name):
                locator = f"{archive.root}/flow5/{phase}/{name}"
                require(archive.index["files"][locator]["sha256"] == expected, "Flow5 raw artifact binding differs")
                required[(phase, name)] = locator
    loaded = archive.read_many(required.values())
    require(comparisons.keys() == FLOW_CASES.keys(), "missing public Flow5 diagnostic")
    check = {}
    for phase, case_id in FLOW_CASES.items():
        item = comparisons[phase]
        row, _, raw = evidence[case_id]
        info, state = item["binding"], row["state"]
        require(info["case_id"] == case_id and info["state_id"] == state["state_id"]
                and info["state_sha256"] == row["observation_hashes"]["full"], "Flow5 observation source differs")
        ref = info["reference_dimensions"]
        scale = row["condition"]["atmosphere"]["density_kg_m3"] * row["condition"]["speed_m_s"]**2 * ref["area_m2"] / 2
        native_drag = assignments(raw["totals.txt"])["CDff"] * scale
        close(info["avl_induced_drag_n"], native_drag, "Flow5 binding must preserve AVL induced drag")
        close(info["lift_n"], summaries[case_id]["balance"]["lift_n"], "Flow5 binding must preserve AVL lift")
        bracket, direct = [], []
        for (kind, name), locator in required.items():
            if kind != phase:
                continue
            point = flow_point(loaded[locator], scale, ref["chord_m"])
            close(point["speed_m_s"], row["condition"]["speed_m_s"], "Flow5 comparison speed")
            (bracket if name.startswith("bracket/") else direct).append(point)
        bracket.sort(key=lambda point: point["alpha_deg"])
        matched, = direct
        require(len(bracket) == 5, "missing Flow5 raw bracket point")
        for a, b in zip([*bracket, matched], [*item["bracket"], item["point"]], strict=True):
            for key, value in a.items():
                close(value, b[key], f"raw Flow5 {key}")
        target = info["lift_n"]
        lower, upper = next((left, right) for left, right in zip(bracket, bracket[1:])
                            if left["lift_n"] <= target <= right["lift_n"])
        fraction = (target - lower["lift_n"]) / (upper["lift_n"] - lower["lift_n"])
        expected_alpha = lower["alpha_deg"] + fraction * (upper["alpha_deg"] - lower["alpha_deg"])
        close(expected_alpha, item["requested_alpha_deg"], "Flow5 matched-lift bracket interpolation", 1e-5)
        close(matched["alpha_deg"], expected_alpha, "Flow5 executed matched incidence", 5e-5)
        close(matched["lift_n"] - target, item["lift_error_n"], "Flow5 lift match residual")
        close(matched["induced_drag_n"] - native_drag, item["induced_drag_delta_n"], "Flow5 induced drag delta")
        close(state["axial_excess_n"] - item["induced_drag_delta_n"], item["axial_residual_with_flow5_n"],
              "Flow5 diagnostic axial sensitivity")
        close(matched["pressure_pitch_nm"] + state["thrust_moment_body_nm"][1],
              item["hypothetical_pitch_residual_nm"], "Flow5 diagnostic pitch sensitivity")
        require(item["pitch_discrepancy"], "Flow5 pitch warning disappeared")
        validate_projected(item["distribution"], matched)
        close(fsum(strip[2] for strip in info["avl_projected_strips"]), target,
              "independent AVL source lift versus projected comparison array", .001)
        check[phase] = dict(case_id=case_id, bracket_points=len(bracket), matched_alpha_deg=matched["alpha_deg"],
                            lift_error_n=item["lift_error_n"], induced_drag_delta_n=item["induced_drag_delta_n"],
                            projected_strips=len(item["distribution"]["projected_strips"]),
                            pitch_discrepancy=item["pitch_discrepancy"])
    return check


def audit_vsm(result, archive):
    public = read_public_mission()
    summary = result["vsm"]
    key = summary["blob"]
    name = archive.root + "/" + object_name(result, key)
    data = archive.read(name)
    require(digest(data) == key, "saved VSM object differs from its source digest")
    capture = json.loads(data)
    require({k: v for k, v in capture.items() if k != "samples"} ==
            {k: v for k, v in summary.items() if k != "blob"}, "saved VSM summary differs from captured curve")
    condition, samples = capture["condition"], capture["samples"]
    close(condition["speed_ms"], public["low_speed"]["speed_m_s"], "VSM declared diagnostic speed")
    close(condition["density_kg_m3"], public["primary"]["atmosphere"]["density_kg_m3"], "VSM declared atmosphere")
    require(condition["fins"] is False and condition["elevon_deg"] == condition["thrust_n"] == 0,
            "VSM raw point has installed propulsion or control deflection")
    require([item["alpha_deg"] for item in samples] == list(range(0, 17, 2)), "VSM declared sweep inventory differs")
    gaps = []
    for sample in samples:
        strips = sample["strips"]
        require(strips and len({row["strip_id"] for row in strips}) == len(strips)
                == sample["coverage"]["panels"], "VSM strip inventory is incomplete")
        close(sample["speed_ms"], condition["speed_ms"], "VSM raw sample speed")
        for metric in ("lift_n", "drag_n"):
            close(fsum(row[metric] for row in strips), sample[metric], f"VSM source strip {metric} closure")
        for metric in ("force_geometry_n", "moment_about_cg_geometry_nm"):
            vector(tuple(fsum(row[metric][axis] for row in strips) for axis in range(3)), sample[metric],
                   f"VSM source strip {metric} closure")
        eligible = [row for row in strips if row["operating_supported"]]
        geometry_area = fsum(row["area_m2"] for row in strips)
        require(geometry_area > 0 and sample["native_area_m2"] > 0, "nonpositive VSM area")
        close(fsum(row["area_m2"] for row in eligible) / geometry_area,
              sample["coverage"]["supported_area_fraction"], "VSM supported area")
        require(len(eligible) == sample["coverage"]["supported_panels"], "VSM supported strip count differs")
        if not sample["operating_supported"]:
            require(sample["failure_reason"] and len(strips) > len(eligible), "VSM operating gap lost its cause")
            gaps.append(sample["alpha_deg"])
    calls = capture["dispatch"]["native_invocations"]
    require(capture["counts"]["supported_states"] == len(samples) - len(gaps)
            and capture["counts"]["native_calls"] == calls, "VSM operating work and coverage differ")
    return dict(attempted=len(samples), supported=len(samples) - len(gaps), unsupported_angles_deg=gaps,
                in_process_calls=calls, status=capture["status"])


def check_reader_bindings(reader, result, archive, evidence, summaries):
    require(reader["schema"] == "fw-routine-public-b19-direct-raw-audit-v1"
            and reader["run_id"] == archive.run_id and reader["result_sha256"] == RESULT_SHA256
            and reader["reader_wheel_sha256"] == archive.index["files"][archive.index["reader_wheel"]]["sha256"]
            and reader["native_dispatches"] == 0, "reader observation belongs to a different run or package")
    forward = "warm-expected.cruise.pack_forward"
    require(sorted(row["case_id"] for row in reader["points"]) == [f"{forward}.level", f"{forward}.off"]
            and sorted(row["case_id"] for row in reader["signed"]) == sorted(
                f"warm-expected.launch.{role}.off.roll.{sign}.low"
                for role in ("initial", "established") for sign in ("minus", "plus"))
            and [row["case_id"] for row in reader["aliases"]] == ["warm-expected.grid.grid-0.off"],
            "pinned reader inventory differs")
    bindings = []
    for kind in ("points", "signed"):
        for observed in reader[kind]:
            identity = observed["case_id"]
            row, state, native = evidence[identity]
            command_key = "command_sha256" if kind == "signed" else "commands_sha256"
            require(observed["attempt_id"] == str(state["state_id"])
                    and digest(native["commands.txt"]) == observed[command_key]
                    and observed["strips"] == summaries[identity]["capture"]["strip_count"],
                    "reader command or strip source differs from the native case")
            if kind == "signed":
                require(observed["parent_case_id"] == row["parent"] and observed["sign"] == row["sign"],
                        "reader signed roll source differs")
            else:
                require(row["observation_hashes"]["full"] == observed["state_sha256"],
                        "reader finalized observation hash differs")
            bindings.append(dict(case_id=identity, attempt_id=observed["attempt_id"], strip_count=observed["strips"]))
    for observed in reader["aliases"]:
        identity, origin = (observed[name] for name in ("case_id", "source_case_id"))
        alias = result["mission_result"]["records"][identity]
        source, _, _ = evidence[origin]
        require(alias["shared_from"] == origin and alias["execution"] == "reused"
                and alias["observation_hashes"]["full"] == source["observation_hashes"]["full"]
                == observed["source_observation_sha256"] and identity not in result["evidence_index"]
                and result["evidence_index"][origin]["case"] == observed["dense_source_sha256"]
                and observed["actual_native_starts"] == 0 and observed["strip_count"] ==
                summaries[origin]["capture"]["strip_count"], "reader alias does not resolve the exact physical source")
        for key in ("speed_m_s", "mass_kg", "cg_xyz_m", "battery_x_m", "atmosphere"):
            require(alias["condition"][key] == source["condition"][key], "reader alias physical inputs differ")
    return dict(native_cases=bindings, aliases=len(reader["aliases"]))


def check_native_event(events, case_id, state_id, command_sha, lattice_sha, *, source_required=True):
    """Find one successful physical attempt without treating local state IDs as global IDs."""
    expected = dict(case_id=case_id, method="avl", operating_point=state_id,
                    command_sha256=command_sha, lattice_sha256=lattice_sha)
    matching = [event for event in events if all(event.get(field) == value for field, value in expected.items())]
    started = [event for event in matching if event["event"] == "native_started"]
    returned = [event for event in matching if event["event"] == "native_finished"]
    require(len(started) == len(returned) == 1 and returned[0].get("status") == "returned"
            and returned[0].get("returncode") == 0
            and returned[0].get("point_returned") is True, "raw native command has no unique returned attempt in its case")
    for key in ("attempt_id", "work_id", "pid", "worker_pid", "start_ticks"):
        require(started[0].get(key) == returned[0].get(key) is not None, "native attempt identity changed on return")
    account = [event for event in events if event["event"] == "case_accounted" and event.get("case_id") == case_id]
    require(len(account) == 1, "native attempt lacks a unique case accounting event")
    if source_required:
        require(returned[0]["attempt_id"] in account[0].get("source_ids", ()),
                "returned native attempt is outside the accounted evidence for its case")
    clock = "sequence" if source_required else "at"
    require(started[0][clock] < returned[0][clock] < account[0][clock], "native event order differs")
    return returned[0]["attempt_id"]


def audit_event_bindings(archive, result, evidence):
    scheduler = archive.read(archive.root + "/scheduler.json")
    require(digest(scheduler) == SCHEDULER_SHA256 == result["scheduler_evidence"]["sha256"],
            "saved scheduler evidence binding differs")
    scheduler_events = json.loads(scheduler)["events"]["native_and_observations"]
    client_archive = git_bytes(DIRECT, "docs/studies/fw-integration/m7/direct/b19-client.tar.gz", archive.git)
    require(digest(client_archive) == CLIENT_ARCHIVE_SHA256, "public client archive mismatch")
    with tarfile.open(fileobj=BytesIO(client_archive)) as packed:
        client_events_raw = packed.extractfile("direct01-b19/events.jsonl").read()
        client_result = json.load(packed.extractfile("direct01-b19/response.json"))
    require(digest(client_events_raw) == EVENTS_SHA256, "public client events mismatch")
    client_events = [json.loads(line) for line in client_events_raw.splitlines()]
    require(client_result["run_id"] == result["run_id"] and
            client_result["plan_fingerprint"] == result["plan_fingerprint"], "client receipt belongs to another plan")
    found = {}
    for case_id, (_, state, native) in evidence.items():
        require(client_result["mission_result"]["records"][case_id] == result["mission_result"]["records"][case_id],
                "client and saved compact case evidence differ")
        identity = (case_id, state["state_id"], digest(native["commands.txt"]), digest(native["airplane.avl"]))
        found[case_id] = check_native_event(client_events, *identity)
        require(found[case_id] == check_native_event(scheduler_events, *identity, source_required=False),
                "client and saved scheduler selected different attempts")
    return found


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--git", default="git")
    parser.add_argument("--dynamics", action="store_true", help="also solve saved W12 mode equations using NumPy")
    options = parser.parse_args()
    archive = Archive(options.git)
    raw = archive.read(archive.root + "/result.json")
    require(digest(raw) == RESULT_SHA256, "published result digest differs")
    result = json.loads(raw)
    require(result["run_id"] == archive.run_id and result["configuration"]["id"] == "stock-direct-v1",
            "unexpected direct evidence identity")
    reader = json.loads(git_bytes(READER, READER_REPORT, options.git))
    summaries, evidence = audit_cases(result, archive, dynamics=options.dynamics, reader=reader)
    check_reported_cruise(result, summaries[CRUISE]["stability"])
    flow = audit_flow(result, archive, evidence, summaries)
    vsm = audit_vsm(result, archive)
    observations = check_reader_bindings(reader, result, archive, evidence, summaries)
    events = audit_event_bindings(archive, result, evidence)
    print(json.dumps(dict(archive_sha256=ARCHIVE_SHA256, result_sha256=RESULT_SHA256, cases=summaries,
                          flow5=flow, vsm=vsm, reader=observations, returned_native_attempts=events,
                          verified_parts=sorted(archive.verified_parts)),
                     indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
