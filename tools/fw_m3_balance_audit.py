"""Offline force and moment audit for the expanded M3 B19 evidence."""

import argparse
from collections import Counter
from contextlib import ExitStack
import gzip
from hashlib import sha256
import json
from math import cos, fsum, isfinite, radians, sin, sqrt
from pathlib import Path
import re
from zipfile import ZipFile


GRAVITY = 9.80665
NORMAL_N = .003
PITCH_NM = .0003
AXIAL_N = .01
THRUST_N = .015
ROLL_LIFT_N = .002
ROLL_COEFFICIENT = .00002
STRIP_COUNT = 380
ROUNDTRIP = 1e-8
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?"
ASSIGNMENT = re.compile(r"(?<![\w'])((?:[\w]+(?:/2V)?))\s*=\s*(" + NUMBER + ")")


def assignments(data):
    return {key: float(value) for key, value in ASSIGNMENT.findall(data.decode())}


def table(data, width):
    rows = {}
    for line in data.decode().splitlines():
        entries = line.split()
        if len(entries) == width and entries[0].isdigit():
            index = int(entries[0])
            if index in rows:
                raise ValueError(f"duplicate native strip {index}")
            rows[index] = [float(value) for value in entries[1:]]
    return rows


def strip_header(data, label):
    return tuple(map(float, next(line for line in data.decode().splitlines()
                                if line.endswith(label)).split("|")[0].split()))


def body(geometry):
    aft, right, up = geometry
    return -aft, right, -up


def delta(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def add(a, b):
    return tuple(x + y for x, y in zip(a, b, strict=True))


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return y*w-z*v, z*u-x*w, x*v-y*u


class Checks:
    def __init__(self):
        self.issues = []
        self.maxima = {}

    def require(self, label, condition):
        if not condition:
            self.issues.append(label)

    def near(self, label, observed, expected=0., limit=ROUNDTRIP):
        if observed is None or expected is None:
            self.require(label, observed is expected)
            return
        error = abs(observed - expected)
        if isfinite(error):
            self.maxima[label] = max(error, self.maxima.get(label, 0.))
        self.require(label, error <= limit)

    def vector(self, label, observed, expected, limit=ROUNDTRIP):
        for axis, (x, y) in enumerate(zip(observed, expected, strict=True)):
            self.near(f"{label}[{axis}]", x, y, limit)


def power_load(check, state, installation, cg, speed):
    power = state.get("power") or state.get("attempted_power")
    thrust = state["thrust_n"]
    if power:
        reported = power["thrust_n"]
        check.near("requested minus available thrust", thrust, reported, THRUST_N)
        check.near("per-motor thrust sum", fsum(power["motor_thrusts_n"]), reported)
        check.near("propeller operating speed", power["speed_ms"], speed)
        terminal = power["pack_current_a"] * power["pack_voltage_v"]
        chemical = power["pack_current_a"] * power["open_circuit_v"]
        check.near("terminal watts", power["electrical_power_w"], terminal)
        check.near("chemical watts", power["chemical_power_w"], chemical)
        check.near("pack loss watts", power["pack_loss_w"], chemical-terminal)
        check.require("positive electrical demand", chemical >= terminal >= power["auxiliary_power_w"] >= 0)
        check.require("electrical margins", bool(power["violations"]) or min(power["margins"].values()) >= -ROUNDTRIP)
        if state.get("power"):
            check.near("case electrical watts", state["electrical_power_w"], terminal)
    if thrust:
        motor = installation
        axis = body(motor["thrust_axis"])
        norm = sqrt(fsum(x*x for x in axis))
        delivered = power["motor_thrusts_n"][0] if power else thrust
        check.require("nonnegative thrust", thrust >= 0 and delivered >= 0)
        if power:
            check.require("B19 has one thrust channel", len(power["motor_thrusts_n"]) == 1)
        force = tuple(delivered*x/norm for x in axis)
        moment = cross(body(delta(motor["thrust_point_xyz_m"], cg)), force)
    else:
        force = moment = (0., 0., 0.)
    check.vector("thrust body force N", state["thrust_body_n"], force)
    check.vector("thrust about CG Nm", state["thrust_moment_body_nm"], moment)
    return force, moment


def profile_drag(check, state, native, q, induced, viscous):
    profile = state.get("profile")
    if profile is None:
        return None, None
    supported = []
    missing = []
    blend_fin = []
    profile_rows = profile["strips"]
    check.require("profile strip identity", sorted(row["strip_id"] for row in profile_rows) == sorted(native))
    policy = profile["policy"]
    for row in profile_rows:
        strip_id = row["strip_id"]
        area, target = (native[strip_id][i] for i in (4, 8))
        check.near("profile/native strip area m²", row["area_m2"], area)
        check.near("profile/native strip Cl", row["target_cl"], target)
        cd = row["section_cd"]
        if cd is None:
            check.require("unsupported strip has no drag", row["profile_drag_n"] is None)
            missing.append(strip_id)
            continue
        check.require("nonnegative strip Cd", isfinite(cd) and cd >= 0)
        check.near("matched strip Cl", row["matched_cl"], target)
        check.near("matched strip Cl error", row["matched_cl_error"], row["matched_cl"]-target)
        low, high = policy["local_alpha_window_deg"]
        check.require("matched local alpha in lookup", low <= row["local_alpha_deg"] <= high)
        check.require("matched confidence", row["bracket_confidence"] >= policy["confidence_floor"])
        strip_drag = q*area*cd
        check.near("strip profile drag N", row["profile_drag_n"], strip_drag)
        supported.append((area, strip_drag))
        if row["region"] == "tip_blend_or_fin":
            blend_fin.append(strip_drag)
    area = fsum(values[4] for values in native.values())
    supported_area = fsum(x for x, _ in supported)
    known_drag = fsum(x for _, x in supported)
    coverage, budget = profile["coverage"], profile["drag_budget"]
    check.near("reported strip area m²", coverage["total_area_m2"], area)
    check.near("supported area m²", coverage["supported_area_m2"], supported_area)
    check.near("area fraction", coverage["area_fraction"], supported_area/area)
    check.require("coverage counts and missing IDs", coverage["total_strips"] == len(native)
                  and coverage["supported_strips"] == len(supported)
                  and sorted(coverage["missing_strip_ids"]) == sorted(missing))
    complete = not missing and len(supported) == STRIP_COUNT
    check.require("complete strip coverage flag", coverage["complete"] == complete)
    drag = known_drag + induced if complete and induced >= 0 and viscous == 0 else None
    check.require("dependent-power support flag", budget["supports_dependent_power"] == (drag is not None))
    check.near("known profile drag N", budget["known_profile_drag_n"], known_drag)
    check.near("complete profile drag N", budget["profile_drag_n"], known_drag if complete else None)
    check.near("profile Trefftz drag N", budget["trefftz_induced_drag_n"], induced if induced >= 0 else None)
    check.near("tip blend and fin profile drag N", budget["tip_blend_and_fin_profile_drag_n"], fsum(blend_fin) if complete else None)
    check.near("total dependent drag N", budget["total_drag_n"], drag)
    return drag, supported_area/area


def native_balance(check, state, condition, installation, artifacts):
    ft = assignments(artifacts["totals.txt"])
    speed, cg = condition["speed_m_s"], condition["cg_xyz_m"]
    q = condition["atmosphere"]["density_kg_m3"] * speed**2 / 2
    weight = GRAVITY * condition["mass_kg"]
    loads = state["loads"]
    check.near("dynamic pressure Pa", loads["state"]["q_pa"], q)
    check.near("weight N", loads["state"]["weight_n"], weight)
    check.vector("condition CG m", loads["state"]["cg_xyz_m"], cg)

    strips_raw = artifacts["strips.txt"]
    area, chord, span = strip_header(strips_raw, "| Sref, Cref, Bref")
    ref = strip_header(strips_raw, "| Xref, Yref, Zref")
    check.vector("native reference point", state["avl"]["reference"]["point_geometry_m"], ref)
    check.vector("condition reference point", condition.get("native_reference_xyz_m", cg), ref)
    scale = q*area
    lift = scale*ft["CLtot"]
    aero = tuple(scale*ft[name] for name in ("CXtot", "CYtot", "CZtot"))
    aero_moment = (scale*span*ft["Cltot"], scale*chord*ft["Cmtot"], scale*span*ft["Cntot"])
    aero_cg = add(aero_moment, cross(body(delta(ref, cg)), aero))
    check.vector("native force N", loads["totals"]["force_body_n"], aero)
    check.vector("native moment Nm", loads["totals"]["moment_body_about_reference_nm"], aero_moment)
    check.vector("native CG moment Nm", state["avl"]["moment"]["body_about_cg_nm"], aero_cg)
    check.near("native lift N", state["lift_n"], lift)
    check.near("native drag N", loads["totals"]["drag_n"], scale*ft["CDtot"])
    for public, native in (("alpha_deg", "Alpha"), ("elevator_deg", "pitch"), ("aileron_deg", "roll")):
        check.near(f"signed {public}", state[public], ft[native], .0001)
    check.require("attached-flow command bounds",
                  max(abs(ft["Alpha"]), abs(ft["Beta"]), abs(ft["pitch"])+abs(ft["roll"])) <= 20)
    check.near("B19 zero sideslip", ft["Beta"], limit=.0001)
    command_text = artifacts["commands.txt"].decode()
    for command, field in (("d2 d2", "roll"), ("r r", "pb/2V")):
        printed = re.findall(rf"(?m)^{command} ({NUMBER})$", command_text)
        check.require(f"one native {command} input", len(printed) == 1)
        if printed:
            check.near(f"signed native {field} input", ft[field], float(printed[0]), .0001)

    strips, body_strips = table(strips_raw, 15), table(artifacts["body.txt"], 16)
    check.require("native strip ID/count", set(strips) == set(body_strips) == set(range(1, STRIP_COUNT+1)))
    rows = {row["strip_id"]: row for row in loads["strips"]}
    check.require("captured strip identity", len(loads["strips"]) == STRIP_COUNT and set(rows) == set(strips))
    strip_forces, strip_moments = [], []
    for index, strip in strips.items():
        fsb = body_strips[index]
        strip_q_area = q*strip[4]
        strip_f = tuple(strip_q_area*x for x in fsb[7:10])
        strip_m = add(tuple(strip_q_area*strip[3]*x for x in fsb[10:13]),
                      cross(body(delta(fsb[:3], ref)), strip_f))
        strip_forces.append(strip_f)
        strip_moments.append(strip_m)
        for name, offset in (("area_m2", 4), ("cl_normal", 7), ("cl_local", 8), ("cd_local", 9)):
            check.near(f"archived strip {name}", rows[index][name], strip[offset])
    check.vector("native FSB force closure N", tuple(map(fsum, zip(*strip_forces))), aero, .001)
    check.vector("native FSB moment closure Nm", tuple(map(fsum, zip(*strip_moments))), aero_moment, .0001)
    angle = radians(ft["Alpha"])
    forward_axis, up_axis = (cos(angle), 0., sin(angle)), (sin(angle), 0., -cos(angle))
    check.near("wind/body lift closure N", fsum(x*y for x, y in zip(aero, up_axis)), lift, .001)
    check.near("wind/body drag closure N", fsum(x*y for x, y in zip(aero, forward_axis)), -scale*ft["CDtot"], .001)

    thrust, motor_moment = power_load(check, state, installation, cg, speed)
    motor_forward = fsum(x*y for x, y in zip(thrust, forward_axis))
    motor_up = fsum(x*y for x, y in zip(thrust, up_axis))
    moment = add(aero_cg, motor_moment)
    check.vector("installed body force N", state["force_body_n"], add(aero, thrust))
    check.vector("installed body moment Nm", state["moment_body_nm"], moment)
    check.near("thrust axial N", state["motor_forward_n"], motor_forward)
    check.near("thrust normal N", state["motor_up_n"], motor_up)
    induced = scale*ft["CDff"]
    check.near("native Trefftz drag N", loads["totals"]["trefftz_induced_drag_n"], induced)
    drag, coverage = profile_drag(check, state, strips, q, induced, ft["CDvis"])
    path = radians(state["gamma_deg"])
    normal = lift + motor_up - weight*cos(path)
    axial = None if drag is None else motor_forward-drag-weight*sin(path)
    check.near("case drag N", state["modeled_drag_n"], drag)
    check.near("case normal residual N", state["normal_residual_n"], normal)
    check.near("case pitch residual Nm", state["pitch_residual_nm"], moment[1])
    check.near("case axial residual N", state["axial_excess_n"], axial)
    climb = speed*sin(path)
    slopes = assignments(artifacts["stability.txt"]) if "stability.txt" in artifacts else {}
    roll_control = None
    if "Cld02" in slopes and "Cnd02" in slopes:
        roll_control = cos(angle)*slopes["Cld02"]-sin(angle)*slopes["Cnd02"]
    if axial is not None and state.get("power"):
        check.require("useful propulsive power within electrical demand",
                      0 <= motor_forward*speed <= state["power"]["electrical_power_w"])
    return dict(lift_n=lift, normal_n=normal, pitch_nm=moment[1], axial_n=axial, drag_n=drag,
                supported_area_fraction=coverage, roll_coefficient=aero_cg[0]/(scale*span),
                roll_control_per_deg=roll_control, helix=ft["pb/2V"], roll_command_deg=ft["roll"], pitch_command_deg=ft["pitch"],
                climb_from_path_m_s=climb)



def run_roll_basis(check, report, quantities, records, stops):
    band = quantities.get("pitch_trim_throw", {}).get("pitch_trim_band")
    helix = quantities.get("helix_angle", {}).get("wingtip_helix_min")
    common = report["requirements"]["W4"]
    local = {}
    if band is not None:
        check.require("nonnegative mission pitch band", isfinite(band) and band >= 0)
        for case_id, row in records.items():
            state = row["state"]
            pitch = state.get("elevator_deg")
            eligible = row["w4_nominal"] or (row["phase"] == "launch" and row["primary"])
            if eligible and pitch is not None and state.get("aero_status", state["status"]) == "supported":
                local[case_id] = min(min(pitch-low, high-pitch) for low, high in stops.values())-band
    published_local = common["local_travel_deg"]
    check.require("W4 diagnostic local travel contributors", local.keys() == published_local.keys())
    for case_id in local.keys() & published_local.keys():
        check.near(f"W4 local travel degrees for {case_id}", published_local[case_id], local[case_id])
    nominal = {case_id: value for case_id, value in local.items() if records[case_id]["w4_nominal"]}
    resolved = common["common_roll_deg"] is not None
    check.require("W4 resolved assessment agrees with cap",
                  resolved == (common.get("assessment") in ("pass", "marginal", "fail")))
    if resolved:
        check.require("resolved W4 report has no prerequisite gaps",
                      not any(common.get(key) for key in ("blocked_days", "missing_cases", "stall_ineligible_cases")))
        check.require("resolved W4 has nominal trim observations",
                      bool(nominal) and set(nominal) == {key for key, row in records.items() if row["w4_nominal"]})
        for case_id in nominal:
            row = records[case_id]
            condition = row["condition"]
            day = report.get("day_guards", {}).get(condition["day"], {})
            levels = day.get("levels", {})
            check.require(f"W4 supported day and mass roster for {case_id}", day.get("status") == "supported"
                          and all(levels.get(level, {}).get("status") == "supported"
                                  for level in ("low", "expected", "high")))
            sample = levels.get(condition["mass_case"], {}).get("sample") or {}
            stall = sample.get("stall_speed_m_s")
            check.require(f"W4 nominal row eligible for {case_id}", row["state"]["status"] == "supported"
                          and stall is not None and isfinite(stall) and 0 < stall < condition["speed_m_s"])
    basis = nominal if resolved else local
    cap = max(0., min(basis.values())) if basis else None
    check.near("W4 run diagnostic cap degrees", common["diagnostic_roll_deg"], cap)
    if resolved:
        check.near("W4 run common cap degrees", common["common_roll_deg"], cap)
    return band, helix, cap


def bind_roll_basis(check, full, sparse, basis):
    state = full["state"]
    band, helix, cap = basis
    edge, sign = sparse["edge"], sparse["sign"]
    tag = {-1: "minus", 1: "plus"}[sign]
    check.require("roll roster case identity", sparse["id"] == f"{sparse['parent']}.roll.{tag}.{edge}")
    check.require("full roll row matches roster identity",
                  all(full[key] == sparse[key] for key in ("id", "edge", "parent", "sign")))
    if sparse["execution"] != "dispatched":
        return
    check.require("roll setting sign matches roster", state.get("sign") == sign)
    offset = {"low": -band, "nominal": 0., "high": band}[edge]
    check.near("roll setting pitch offset matches mission band", state.get("band_offset_deg"), offset)
    check.near("roll setting cap matches mission run", state.get("diagnostic_common_roll_deg"), cap)
    if "available_roll_range_deg" in state or "helix" in state:
        check.require("mission helix target in supported range", helix is not None and 0 < helix < .10)
        if helix is not None:
            check.near("roll setting helix matches signed mission target", state.get("helix"), sign*helix)
            return dict(state, band_offset_deg=offset, diagnostic_common_roll_deg=cap, helix=sign*helix)
    return state


def audit_roll(check, state, observations, parent, stop_limits):
    check.require("roll allowance", len(observations) <= 9)
    if "available_roll_range_deg" not in state:
        check.require("roll evidence requires a signed interval", not observations
                      and state["status"] != "supported"
                      and all(state.get(field) is None for field in (
                          "required_roll_deg", "endpoint_residuals", "roll_residual", "travel_margin_deg")))
        return

    check.require("roll parent aerodynamic measurements available", parent is not None)
    lift, pitch = state["parent_lift_n"], state["pitch_deg"]
    if parent:
        lift = parent["lift_n"]
        pitch = parent["pitch_command_deg"]+state["band_offset_deg"]
        check.near("roll parent lift N", state["parent_lift_n"], lift)
        check.near("roll parent pitch offset degrees", state["pitch_deg"], pitch, .0001)
    check.require("signed helix target", state["helix"]*state["sign"] > 0)
    left, right = stop_limits["left"], stop_limits["right"]
    cap = state["diagnostic_common_roll_deg"]
    check.require("nonnegative common roll cap", cap >= 0 and isfinite(cap))
    lower = max(right[0]-pitch, pitch-left[1], -cap)
    upper = min(right[1]-pitch, pitch-left[0], cap)
    check.vector("signed roll range degrees", state["available_roll_range_deg"], (lower, upper), .0001)
    if lower > upper:
        check.require("empty signed roll interval cannot have probes or a solution",
                      not observations and all(state.get(field) is None for field in (
                          "required_roll_deg", "endpoint_residuals", "roll_residual")))
        parent_supported = parent is not None and parent["status"] == "supported"
        check.require("empty signed roll interval assessment follows parent support",
                      state["status"] == "supported" and state.get("parent_supported") == parent_supported
                      and state.get("assessment") == ("fail" if parent_supported else "unresolved"))
        check.near("empty signed roll interval margin degrees", state.get("travel_margin_deg"), upper-lower)
        return

    for observation in observations:
        check.near("native signed helix", observation["helix"], state["helix"], .0001)
        check.near("roll probe pitch degrees", observation["pitch_command_deg"], pitch, .0001)
        # A probe that misses lift can legitimately terminate an unresolved setting.
        if state["status"] == "supported":
            check.near("matched roll lift residual N", observation["lift_n"], lift, ROLL_LIFT_N)
    command = state.get("required_roll_deg")
    endpoints = state.get("endpoint_residuals")
    if command is None and endpoints is None:
        check.require("signed interval without a roll decision is unresolved", state["status"] != "supported")
        check.require("roll without a decision has no margin or residual",
                      state.get("travel_margin_deg") is None and state.get("roll_residual") is None)
        return
    check.require("roll claim has one decision basis",
                  state.get("roll_residual") is None if command is None else endpoints is None)
    check.require("resolved roll attempt has native probes", bool(observations))
    if not observations:
        return
    neutral = next((probe for probe in observations if probe["roll_command_deg"] == 0), None)
    check.require("signed restoring neutral roll moment", neutral is not None
                  and neutral["roll_coefficient"]*state["helix"] < 0)
    if command is None:
        bracket = [min(observations, key=lambda probe: abs(probe["roll_command_deg"]-stop))
                   for stop in (lower, upper)]
        for stop, probe in zip((lower, upper), bracket, strict=True):
            check.near("no-bracket endpoint command degrees", probe["roll_command_deg"], stop, .0001)
        residuals = [probe["roll_coefficient"] for probe in bracket]
        check.vector("no-bracket endpoint coefficients", endpoints, residuals)
        lo, hi = residuals
        check.require("no-bracket endpoint moments have the same nonzero sign",
                      lo*hi > 0 and min(abs(lo), abs(hi)) > ROLL_COEFFICIENT)
        control = neutral.get("roll_control_per_deg") if neutral else None
        check.require("no-bracket control effectiveness available", control is not None and abs(control) >= 1e-8)
        if control is not None and abs(control) >= 1e-8:
            check.near("no-bracket extrapolated travel margin degrees", state["travel_margin_deg"],
                       -min(abs(lo), abs(hi))/abs(control))
        return

    balanced = min(observations, key=lambda probe: abs(probe["roll_command_deg"]-command))
    check.near("balanced signed roll command degrees", balanced["roll_command_deg"], command, .0001)
    check.near("roll coefficient closure", balanced["roll_coefficient"], limit=ROLL_COEFFICIENT)
    check.near("reported roll coefficient", state["roll_residual"], balanced["roll_coefficient"])
    check.require("balanced command in available interval", lower-ROUNDTRIP <= command <= upper+ROUNDTRIP)
    check.near("roll interval margin degrees", state["travel_margin_deg"], min(command-lower, upper-command))
    for side, combined in (("right", pitch+command), ("left", pitch-command)):
        low, high = stop_limits[side]
        check.require(f"{side} combined command in signed stops", low-ROUNDTRIP <= combined <= high+ROUNDTRIP)


def audit_claim(check, row, observation):
    state, mode = row["state"], row["mode"]
    if state["status"] != "supported":
        check.require("unresolved climb must be withheld", state.get("climb_rate_m_s") is None)
        return "unresolved"
    check.near("accepted normal residual N", observation["normal_n"], limit=NORMAL_N)
    check.near("accepted pitch residual Nm", observation["pitch_nm"], limit=PITCH_NM)
    if mode == "off":
        check.near("power-off thrust N", state["thrust_n"])
        check.require("power-off climb must be withheld", state["climb_rate_m_s"] is None)
        return "power-off normal and pitch"
    check.require("supported power without recorded electrical violations",
                  state.get("power") is not None and not state["power"]["violations"])
    if mode == "full":
        check.near("full thrust along fixed path degrees", state["gamma_deg"],
                   row["condition"]["climb_path_limit_deg"])
        check.require("held-path climb must be withheld", state["climb_rate_m_s"] is None)
        return "held path with axial excess" if observation["axial_n"] is not None else "held path normal and pitch"
    check.require("powered equilibrium has complete drag support", observation["axial_n"] is not None)
    if observation["axial_n"] is not None:
        check.near("accepted axial residual N", observation["axial_n"], limit=AXIAL_N)
    if mode == "steady":
        check.near("steady climb from path m/s", state["climb_rate_m_s"], observation["climb_from_path_m_s"])
        target = row["condition"]["climb_target_m_s"]
        actual_margin = observation["climb_from_path_m_s"]-target
        observation["climb_target_margin_m_s"] = actual_margin
        margin = row["checks"].get("climb", {}).get("margin")
        if margin is not None:
            check.near("reported climb target margin m/s", margin, actual_margin)
        return "steady powered equilibrium"
    check.near("powered level path degrees", state["gamma_deg"])
    return "level powered equilibrium"


def audit_run(directory):
    with gzip.open(directory/"result.json.gz", "rt", encoding="utf-8") as stream:
        result = json.load(stream)
    index = result["blob_index"]
    evidence, records = result["evidence"], result["mission_result"]["records"]
    mission = result["mission"]
    installation = mission["installation"]
    issues, maxima, outcomes = {}, {}, {}
    classes, native_counts = Counter(), Counter()
    basis = None
    if any(row["phase"] == "roll" for row in records.values()):
        check = Checks()
        mission_result = result["mission_result"]
        basis = run_roll_basis(check, mission_result["report"], mission_result["identity_data"]["quantities"],
                               records, mission["signed_control_stops_deg"])
        if check.issues:
            issues["run roll basis"] = dict(Counter(check.issues))

    with ExitStack() as stack:
        parts = {}
        def blob(key):
            part = index[key]
            if part not in parts:
                parts[part] = stack.enter_context(ZipFile(directory/part))
            value = gzip.decompress(parts[part].read(key))
            if sha256(value).hexdigest() != key:
                raise ValueError(f"evidence hash mismatch for {key}")
            return value

        def read_case(case_id):
            key = evidence[case_id]["case"]
            if key is None:
                key = evidence[records[case_id]["shared_from"]]["case"]
            return json.loads(blob(key))

        # Parent outcomes must exist before their signed roll children are inspected.
        for case_id, sparse in sorted(records.items(), key=lambda item: (item[1]["phase"] == "roll",
                                                                  item[1]["execution"] == "reused")):
            check = Checks()
            try:
                full = read_case(case_id)
                row = dict(full, id=case_id, condition=sparse["condition"], phase=sparse["phase"], mode=sparse["mode"])
                condition, state = row["condition"], row["state"]
                check.require("case and summary status agree", state["status"] == sparse["state"]["status"])
                case_evidence = evidence[case_id]
                classification = "unresolved with no native state"
                observations = {}
                check.require("no missing native attempts", not case_evidence["missing_native"])
                for state_id, capture in case_evidence["attempts"].items():
                    if "state" not in capture:
                        native_counts["native attempts without derived state"] += 1
                        for name in ("totals.txt", "body.txt", "strips.txt"):
                            if name in capture["native"]:
                                blob(capture["native"][name])
                        continue
                    artifacts = {name: blob(capture["native"][name])
                                 for name in ("totals.txt", "body.txt", "strips.txt", "commands.txt", "stability.txt")}
                    for key in [*capture.get("intermediate_states", []), capture["state"]]:
                        attempt = json.loads(blob(key))
                        check.require("native identity", int(state_id) == attempt["state_id"]
                                      and all(capture["native"].get(name) == attempt["avl"]["source_sha256"][name]
                                              for name in artifacts if name != "commands.txt"))
                        observations[int(state_id)] = native_balance(check, attempt, condition, installation, artifacts)
                        native_counts["derived state captures"] += 1
                observation = None
                if row["phase"] == "roll":
                    probes = [observations[attempt["state_id"]] for attempt in state.get("attempts", [])
                              if attempt.get("state_id") in observations]
                    parent_case = outcomes.get(row["parent"], {})
                    parent = parent_case.get("balance")
                    if parent is not None:
                        parent = dict(parent, status=parent_case["status"])
                    bound = bind_roll_basis(check, full, sparse, basis)
                    if bound is not None:
                        audit_roll(check, bound, probes, parent, mission["signed_control_stops_deg"])
                    classification = "matched-lift roll"
                    if state.get("required_roll_deg") is not None and probes:
                        observation = min(probes, key=lambda probe: abs(probe["roll_command_deg"]
                                                                         -state["required_roll_deg"]))
                    elif probes:
                        observation = min(probes, key=lambda probe: abs(probe["roll_coefficient"]))
                elif row["phase"] == "static" and state.get("power"):
                    force, moment = power_load(check, state, installation, condition["cg_xyz_m"], 0)
                    check.near("static axial thrust N", state["forward_thrust_n"], force[0])
                    check.near("static thrust-to-weight", state["thrust_to_weight"],
                               force[0]/(condition["mass_kg"]*GRAVITY))
                    classification = "static propulsion"
                    observation = dict(thrust_n=force[0], pitch_nm=moment[1])
                elif state.get("state_id") is not None:
                    serial = state["state_id"]
                    if sparse["execution"] == "reused":
                        observation = outcomes[sparse["shared_from"]]["balance"]
                    else:
                        observation = observations[serial]
                    for name, reconstructed in (("lift_n", "lift_n"), ("normal_residual_n", "normal_n"),
                                                ("pitch_residual_nm", "pitch_nm"), ("axial_excess_n", "axial_n"),
                                                ("modeled_drag_n", "drag_n")):
                        check.near(f"final archive {name}", state[name], observation[reconstructed])
                    classification = audit_claim(check, row, observation)
                outcomes[case_id] = dict(classification=classification, status=state["status"],
                                         assessment=state.get("assessment"), gap=state.get("gap"),
                                         balance=observation)
                classes[classification] += 1
            except (KeyError, IndexError, TypeError, ValueError, StopIteration, OSError) as error:
                check.issues.append(f"incomplete or invalid evidence: {error}")
            if check.issues:
                issues[case_id] = dict(Counter(check.issues))
            for label, error in check.maxima.items():
                record = maxima.get(label)
                if record is None or error > record["abs_error"]:
                    maxima[label] = dict(abs_error=error, case=case_id)
    return dict(directory=str(directory), cases=len(records), classes=dict(classes), native_counts=dict(native_counts),
                issues=issues, maxima=maxima, outcomes=outcomes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", metavar="BENCHMARK", nargs="+", type=Path)
    parser.add_argument("--json", type=Path, metavar="OUTPUT", help="write per-case audit details")
    args = parser.parse_args()
    reports = [audit_run(directory) for directory in args.directories]
    for report in reports:
        print(f"{report['directory']} | {report['cases']} cases | {len(report['issues'])} cases with discrepancies")
        print(f"  {report['native_counts']}")
        for classification, count in sorted(report["classes"].items()):
            print(f"  {count:3}  {classification}")
        for key in ("accepted normal residual N", "accepted pitch residual Nm", "accepted axial residual N",
                    "matched roll lift residual N", "roll coefficient closure"):
            if key in report["maxima"]:
                value = report["maxima"][key]
                print(f"  max {key} = {value['abs_error']:.7g} ({value['case']})")
        for case, issues in report["issues"].items():
            print(f"  {case} | " + ", ".join(f"{issue} ({count})" for issue, count in issues.items()))
    if args.json:
        args.json.write_text(json.dumps(reports, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    return int(any(report["issues"] for report in reports))


if __name__ == "__main__":
    raise SystemExit(main())
