"""Audit public routine evidence from saved AVL output without dispatching a solver."""

from argparse import ArgumentParser
from base64 import b64decode
from hashlib import sha256
import json
from math import cos, fsum, isclose, isfinite, radians, sin
from pathlib import Path
import re


_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_RUN = re.compile(r"fw_routine-[a-f0-9]{32}\Z")
_NATIVE_FIELDS = ("Alpha", "Beta", "pb/2V", "pitch", "roll", "CLtot", "CDtot", "CXtot", "CYtot",
                  "CZtot", "Cltot", "Cmtot", "Cntot", "CDff", "Sref", "Bref", "Cref", "Xref", "Yref", "Zref")


def require(value, label):
    if not value:
        raise ValueError(label)


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(value):
    return digest(json.dumps(value, allow_nan=False, sort_keys=True).encode())


def read_object(route, key):
    require(isinstance(key, str) and _DIGEST.fullmatch(key), "Invalid evidence digest")
    path = route / "objects" / key
    require(path.resolve() == path, "Evidence object leaves owning run")
    data = path.read_bytes()
    require(digest(data) == key, f"Evidence object hash differs: {key}")
    return data


def number(actual, expected, name, tolerance=1e-8):
    require(type(actual) in (int, float) and type(expected) in (int, float) and isfinite(actual)
            and isfinite(expected) and isclose(actual, expected, abs_tol=tolerance, rel_tol=1e-8),
            f"{name} differs: measured {actual!r}, reconstructed {expected!r}")


def vector(actual, expected, name, tolerance=1e-8):
    require(len(actual) == len(expected) == 3, f"{name} must have three components")
    for index, (observed, recomputed) in enumerate(zip(actual, expected, strict=True)):
        number(observed, recomputed, f"{name}[{index}]", tolerance)


def plus(a, b):
    return tuple(x + y for x, y in zip(a, b, strict=True))


def minus(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def scale(multiplier, v):
    return tuple(multiplier * value for value in v)


def cross(a, b):
    ax, ay, az = a
    bx, by, bz = b
    return ay*bz - az*by, az*bx - ax*bz, ax*by - ay*bx


def body_axes(v):
    x, y, z = v
    return -x, y, -z


def wind_axes(v, alpha):
    x, y, z = v
    return x*cos(alpha) + z*sin(alpha), y, -x*sin(alpha) + z*cos(alpha)


def component_sum(vectors):
    return tuple(fsum(values) for values in zip(*vectors, strict=True))


def _native_totals(raw):
    fields = dict(re.findall(r"(\S+)\s*=\s*([-+0-9.eEdD]+)(?=\s|$)", raw.decode("ascii")))
    require(all(field in fields for field in _NATIVE_FIELDS), "Raw AVL force and reference fields are incomplete")
    return {field: float(fields[field].upper().replace("D", "E")) for field in _NATIVE_FIELDS}


def _body_strips(raw):
    text = raw.decode("ascii")
    require("Standard axis orientation" in text, "Raw AVL strip axes are unsupported")
    rows = {}
    for line in text.splitlines():
        fields = line.partition("|")[0].split()
        if not fields or not fields[0].isdigit():
            continue
        require(len(fields) == 16, "AVL body strip row is malformed")
        row = tuple(map(float, fields))
        key = int(row[0])
        require(key not in rows and all(map(isfinite, row)), "Invalid or repeated raw strip")
        rows[key] = row
    return rows


def _strip_geometry(raw):
    lines = raw.decode("ascii").splitlines()
    require(lines[:2] == ["STRP", "VERSION 1.0"], "Unknown native AVL strip geometry format")
    fields = "j, Xle, Yle, Zle, Chord, Area, c_cl, ai, cl_perp, cl, cd, cdv, cm_c/4, cm_LE, C.P.x/c"
    rows = {}
    for index, header in enumerate(lines):
        if header.strip() != fields:
            continue
        for line in lines[index + 1:]:
            values = line.partition("|")[0].split()
            if not values or not values[0].isdigit():
                break
            require(len(values) == 15, "Raw AVL strip geometry row is malformed")
            key = int(values[0])
            require(key not in rows, "Repeated strip geometry in AVL output")
            rows[key] = (float(values[4]), float(values[5]))
    return rows


def _audit_profile_trim(profile, rows, sections, alpha, q, cg):
    """Independently reconstruct quarter-chord forces for straight trim only."""
    vector(profile["reference_xyz_m"], cg, "Profile moment CG")
    vector(profile["condition"]["omega_body_rad_s"], (0., 0., 0.), "Zero-rate trim")
    strips = profile["strips"]
    require(len(strips) == len(rows) and {strip["strip_id"] for strip in strips} == rows.keys(),
            "Profile and FSB strip IDs differ")
    forces, moments = [], []
    for strip in strips:
        key = strip["strip_id"]
        point = rows[key][1:4]
        vector(strip["quarter_chord_xyz_m"], point, f"Profile strip {key} quarter chord")
        drag = q * sections[key][1] * strip["section_cd"]
        number(strip["profile_drag_n"], drag, f"Profile strip {key} drag")
        force = scale(-drag, (cos(alpha), 0., sin(alpha)))
        moment = cross(body_axes(minus(point, cg)), force)
        vector(strip["force_body_n"], force, f"Profile strip {key} force")
        vector(strip["moment_body_about_cg_nm"], moment, f"Profile strip {key} moment")
        forces.append(force)
        moments.append(moment)
    vector(profile["force_body_n"], component_sum(forces), "Integrated profile force")
    moment = component_sum(moments)
    vector(profile["moment_body_about_cg_nm"], moment, "Integrated profile moment")
    return moment


def audit_forces(state, logical, motor, raw):
    """Reconstruct aero and installed loads using raw AVL cards and the accepted installation."""
    loads = state["loads"]
    native = _native_totals(raw["totals.txt"])
    require(_native_totals(raw["stability.txt"]) == native, "Raw AVL stability and total files describe different points")
    aerodynamic = state["aerodynamic_input"]
    require(aerodynamic == loads["condition"] and not {"power_mode", "thrust_n"}.intersection(aerodynamic),
            "Native inviscid condition claims installed propulsion or disagrees with saved loads")
    atmosphere = logical["atmosphere"]
    for field in ("pressure_pa", "temperature_k", "density_kg_m3"):
        number(aerodynamic[field], atmosphere[field], f"Native {field}")
    speed = logical["speed_m_s"]
    number(aerodynamic["speed_ms"], speed, "Native airspeed")
    q = .5 * atmosphere["density_kg_m3"] * speed**2
    mass = logical["mass_kg"]
    cg = logical["cg_xyz_m"]
    vector(cg, loads["state"]["cg_xyz_m"], "Loaded CG")
    ref = tuple(native[key] for key in ("Xref", "Yref", "Zref"))
    vector(ref, cg, "Native reference and actual CG", 5e-5)
    dims = state["avl"]["reference"]["dimensions"]
    for native_name, key in (("Sref", "area_m2"), ("Bref", "span_m"), ("Cref", "chord_m")):
        number(native[native_name], dims[key], f"Native {key}", 5e-5)
    number(loads["state"]["q_pa"], q, "Dynamic pressure")
    weight = mass * 9.80665
    number(loads["state"]["weight_n"], weight, "Installed weight")
    q_area = q * dims["area_m2"]
    number(native["Beta"], 0., "Zero-sideslip force transform", .0001)
    alpha = radians(native["Alpha"])
    total_body = scale(q_area, (native["CXtot"], native["CYtot"], native["CZtot"]))
    total_wind = scale(q_area, (-native["CDtot"], native["CYtot"], -native["CLtot"]))
    moment = scale(q_area, (dims["span_m"]*native["Cltot"], dims["chord_m"]*native["Cmtot"],
                            dims["span_m"]*native["Cntot"]))
    force_tol = q_area * 5e-5
    moment_tol = force_tol * max(dims["span_m"], dims["chord_m"])
    vector(loads["totals"]["force_body_n"], total_body, "Body force and raw total", force_tol)
    vector(loads["totals"]["force_wind_n"], total_wind, "Wind force and raw total", force_tol)
    vector(wind_axes(total_body, alpha), total_wind, "AVL body-to-wind force", force_tol)
    vector(state["avl"]["moment"]["body_about_cg_nm"], moment, "Raw AVL body moment about CG", moment_tol)

    rows = _body_strips(raw["body.txt"])
    sections = _strip_geometry(raw["strips.txt"])
    saved = loads["strips"]
    require(len(saved) == len(rows) and {row["strip_id"] for row in saved} == rows.keys() == sections.keys(),
            "Raw and saved strip IDs do not enumerate the same stations")
    forces, moments = [], []
    for strip in saved:
        key = strip["strip_id"]
        row = rows[key]
        chord, area = sections[key]
        # The FSB table rounds geometry more heavily than the native STRP table.
        number(chord, row[4], f"Strip {key} chord shared by native files", 2e-5)
        number(area, row[5], f"Strip {key} area shared by native files", 2e-5)
        number(chord, strip["chord_m"], f"Strip {key} saved chord")
        number(area, strip["area_m2"], f"Strip {key} saved area")
        force = scale(q * area, row[8:11])
        local = scale(q * area * chord, row[11:14])
        exact_ref = state["avl"]["reference"]["point_geometry_m"]
        arm = body_axes(minus(row[1:4], exact_ref))
        forces.append(force)
        moments.append(plus(local, cross(arm, force)))
        vector(strip["force_body_n"], force, f"Strip {key} body force", force_tol)
        vector(strip["force_wind_n"], wind_axes(force, alpha), f"Strip {key} wind force", force_tol)
    force_sum = component_sum(forces)
    moment_sum = component_sum(moments)
    vector(force_sum, total_body, "Raw strip sum versus native force total", force_tol)
    vector(moment_sum, moment, "Raw strip sum versus native moment total", moment_tol)
    modeled_moment = moment
    profile_data = state.get("profile") or {}
    if profile_data.get("schema") == "fw-successor-profile-v2":
        if profile_data["status"] == "complete":
            require(state.get("modeled_drag_n") is not None, "Complete profile omitted from drag")
            modeled_moment = plus(moment, _audit_profile_trim(profile_data, rows, sections, alpha, q, cg))
        else:
            require(state.get("aero_status") != "supported" and state["status"] != "supported"
                    and all(state.get(name) is None for name in (
                        "modeled_drag_n", "modeled_force_body_n", "moment_body_nm", "normal_residual_n",
                        "pitch_residual_nm", "axial_excess_n")), "Incomplete profile used in longitudinal balance")
            modeled_moment = None
    if modeled_moment is not None:
        number(state["lift_n"], -total_wind[2], "Reported lift and raw AVL total", force_tol)
    if state.get("modeled_drag_n") is not None:
        drag = state["profile"]["drag_budget"]
        induced = q_area * native["CDff"]
        profile = fsum(strip["profile_drag_n"] for strip in state["profile"]["strips"])
        number(drag["trefftz_induced_drag_n"], induced, "Trefftz drag and raw AVL coefficient", force_tol)
        number(drag["profile_drag_n"], profile, "Model profile drag and strip sum", force_tol)
        number(state["modeled_drag_n"], induced + profile, "Modeled total drag", force_tol)
        drag_correction = (loads["totals"]["drag_n"] - state["modeled_drag_n"])
        modeled = plus(state["force_body_n"], scale(drag_correction, (cos(alpha), 0., sin(alpha))))
        vector(state["modeled_force_body_n"], modeled, "Applied body force with matched modeled drag", force_tol)
    installed = audit_propulsion(state, logical, motor, total_body, modeled_moment, force_tol, moment_tol)
    return dict(**installed, strips=len(saved), max_strip_force_error_n=max(map(abs, minus(force_sum, total_body))),
                max_strip_moment_error_nm=max(map(abs, minus(moment_sum, moment))))


def audit_propulsion(state, logical, motor, aero_force, aero_moment, force_tol, moment_tol):
    installed = state["installed_propulsion"]
    mode, thrust = installed["mode"], installed["thrust_n"]
    require(logical["power_mode"] == mode, "Logical mode differs from applied propulsion mode")
    require(type(thrust) in (int, float) and isfinite(thrust) and thrust >= 0., "Installed thrust is invalid")
    number(state["thrust_n"], thrust, "Integrated thrust")
    power = installed["power"]
    if mode == "off":
        require(thrust == 0. and power is None and installed["electrical_power_w"] is None,
                "Power-off point claims thrust or an electrical operating point")
    else:
        require(thrust > 0. and power is not None, "Powered case lacks an observed electrical operating point")
        means = power["motor_thrusts_n"]
        require(len(means) == 1, "Audit supports the declared single installed motor")
        number(means[0], thrust, "Thrust used by the motor and equilibrium", .015)
        terminal = power["pack_voltage_v"] * power["pack_current_a"]
        number(power["electrical_power_w"], terminal, "Battery terminal power")
        number(installed["electrical_power_w"], terminal, "Published electrical power")
        number(power["chemical_power_w"], terminal + power["pack_loss_w"], "Battery power plus internal loss")
    axes = motor["thrust_axis_xyz"]
    point = motor["thrust_point_xyz_m"]
    vector(installed["thrust_axis_geometry"], axes, "Installed thrust axis and bound motor axis")
    vector(installed["thrust_point_geometry_m"], point, "Installed thrust point and bound motor station")
    direction = scale(1. / fsum(value**2 for value in axes)**.5, axes)
    applied = scale(power["motor_thrusts_n"][0] if power is not None else thrust, direction)
    torque = cross(minus(point, logical["cg_xyz_m"]), applied)
    vector(installed["thrust_body_n"], body_axes(applied), "Installed thrust body vector")
    vector(installed["thrust_moment_body_nm"], body_axes(torque), "Installed thrust moment")
    vector(state["thrust_body_n"], body_axes(applied), "Integrated thrust body vector")
    vector(state["thrust_moment_body_nm"], body_axes(torque), "Integrated thrust moment")
    vector(state["force_body_n"], plus(aero_force, body_axes(applied)), "Applied aerodynamic and thrust force", force_tol)
    if aero_moment is None:
        return dict(mode=mode, thrust_n=thrust, electrical_power_w=installed["electrical_power_w"],
                    normal_residual_n=None, pitch_residual_nm=None)
    total_moment = plus(aero_moment, body_axes(torque))
    vector(state["moment_body_nm"], total_moment, "Applied aerodynamic and thrust moment", moment_tol)
    number(state["pitch_residual_nm"], total_moment[1], "Pitch balance and applied moments", moment_tol)
    alpha, gamma = radians(state["alpha_deg"]), radians(state["gamma_deg"])
    thrust_wind = wind_axes(body_axes(applied), alpha)
    weight = logical["mass_kg"] * 9.80665
    expected_normal = state["lift_n"] - thrust_wind[2] - weight*cos(gamma)
    number(state["normal_residual_n"], expected_normal, "Weight and normal force balance", force_tol)
    if state.get("modeled_drag_n") is not None:
        expected_axial = thrust_wind[0] - state["modeled_drag_n"] - weight*sin(gamma)
        number(state["axial_excess_n"], expected_axial, "Drag, path weight and axial force balance", force_tol)
    return dict(mode=mode, thrust_n=thrust, electrical_power_w=installed["electrical_power_w"],
                normal_residual_n=expected_normal, pitch_residual_nm=total_moment[1])


def _saved(design, run_id):
    require(_RUN.fullmatch(run_id), "Invalid routine run ID")
    route = design / "runs" / run_id
    require(route.resolve() == route, "Saved run directory leaves the design")
    path = route / "result.json"
    require(path.resolve() == path, "Saved index leaves the owning run")
    raw = path.read_bytes()
    index = json.loads(raw)
    require(index["run_id"] == run_id and index["schema"] == "fw-routine-result-v1"
            and index["design_folder"] == design.name, "Wrong saved result identity")
    return route, index, digest(raw)


def _summary(value):
    if isinstance(value, dict):
        return {key: _summary(item) for key, item in value.items() if key not in {"strip_rows", "strip_profile", "strips"}}
    if isinstance(value, list):
        return [_summary(item) for item in value]
    return value


def _dense(route, index, key):
    records = index["mission_result"]["records"]
    logical = records[key]
    source_key = logical["shared_from"] or key
    source = records[source_key]
    evidence = index["evidence_index"][source_key]
    dense = json.loads(read_object(route, evidence["case"]))
    require(dense["id"] == source_key and dense["condition"] == source["condition"]
            and dense["execution"] == source["execution"], "Dense case differs from the logical observation")
    expected = logical["observation_hashes"]["full"]
    require(fingerprint(dense["state"]) == expected, "Dense case differs from its indexed state hash")
    summary = _summary(dense["state"])
    require(summary == logical["state"] and fingerprint(summary) == logical["observation_hashes"]["summary"],
            "Sparse observation differs from its dense bounds")
    if source_key != key:
        require(logical["mode"] == source["mode"] == "off" and source["execution"] == "dispatched",
                "Saved reuse is not linked to dispatched power-off evidence")
        for field in ("speed_m_s", "mass_kg", "mass_case", "cg_xyz_m"):
            require(logical["condition"][field] == source["condition"][field], f"Reused case changed {field}")
        for field in ("pressure_pa", "temperature_k", "density_kg_m3"):
            require(logical["condition"]["atmosphere"][field] == source["condition"]["atmosphere"][field],
                    f"Reused case changed {field}")
        dense = dict(logical, state=dense["state"])
    return dense, evidence


def _attempt(route, capture, state):
    raw = {name: read_object(route, key) for name, key in capture["native"].items()}
    for name, expected in state["avl"]["source_sha256"].items():
        require(digest(raw[name]) == expected, "Native output is not bound to the state: " + name)
    for name, expected in state["avl"]["mesh"]["lattice_sha256"].items():
        require(digest(raw[name]) == expected, "Native lattice is not bound to the state: " + name)
    captured = json.loads(read_object(route, capture["state"]))
    require(captured["state_id"] == state["state_id"] and captured["loads"] == state["loads"]
            and captured["avl"] == state["avl"], "Per-attempt state is misbound to the case")
    for field in ("aerodynamic_input", "thrust_n", "thrust_body_n", "thrust_moment_body_nm"):
        require(captured[field] == state[field], f"Per-attempt state disagrees on {field}")
    return raw


def _reader_bytes(read, key, name):
    data = bytearray()
    offset = 0
    while offset is not None:
        page = read("get_raw_solver_output", case_id=key, artifact_id=name, offset=offset)
        require(page["offset"] == offset, "Raw reader returned the wrong evidence offset")
        data.extend(b64decode(page["data"], validate=True))
        following = page["next_offset"]
        require(following is None or following > offset, "Raw evidence cursor did not advance")
        offset = following
    return bytes(data)


def _reader_rows(read, key, expected, source):
    received = []
    cursor = None
    while True:
        page = read("get_spanwise_data", case_id=key, evidence_id=f"{key}:native-strips", cursor=cursor)
        require(page["source_case_id"] == source and page["first_row"] == len(received),
                "Spanwise evidence points at a different case or offset")
        require(page["total_rows"] == len(expected) and page["columns"]["force_wind_n"] == "N",
                "Spanwise reader strip roster or units differ from the native state")
        received.extend(page["rows"])
        following = page["next_cursor"]
        if following is None:
            break
        require(following != cursor and page["rows"], "Spanwise evidence cursor did not advance")
        cursor = following
    require(len(expected) == len(received), "Spanwise reader dropped a native strip")
    for stored, exposed in zip(expected, received, strict=True):
        require(all(exposed.get(field) == value for field, value in stored.items()), "Spanwise reader changed a native value")
        number(exposed["lift_n"], -stored["force_wind_n"][2], "Reader lift and native wind force")


def _command(deck, prefix):
    matches = [line.removeprefix(prefix) for line in deck.splitlines() if line.startswith(prefix)]
    require(len(matches) == 1, f"Native deck does not specify {prefix.strip()} once")
    return float(matches[0])


def _roll_probe(state, *, command_for=None):
    required = state.get("required_roll_deg")
    if required is None:
        return state["attempts"][-1]
    probes = [probe for probe in state["attempts"] if isclose(probe["aileron_deg"], required, abs_tol=.0001)]
    require(probes, "Reported required roll does not identify a direct native attempt")
    if command_for is not None:
        exact = [probe for probe in probes if isclose(command_for(probe), required, rel_tol=0., abs_tol=1e-9)]
        require(len(exact) == 1, "Reported required roll does not bind to a unique exact native deck command")
        return exact[0]
    return probes[-1]


def audit_signed(state, parent, logical, native, *, probe=None):
    """Verify the exact roll setting and its matched-lift parent without a decision helper."""
    if probe is None:
        probe = _roll_probe(state)
    parent_state = parent["state"]
    require(state["parent_state_sha256"] == fingerprint(parent_state), "Roll probe cites a different parent observation")
    helix = logical["signed_helix_target"]
    require(helix * state["sign"] > 0., "Roll probe reversed the declared helix sign")
    number(state["helix"], helix, "Signed helix")
    number(state["pitch_deg"], parent_state["elevator_deg"] + logical["pitch_offset_deg"], "Parent pitch and band offset")
    number(state["target_cl"], parent_state["loads"]["totals"]["coefficients"]["CLtot"], "Parent matched lift coefficient")
    native_lift = parent_state["loads"]["totals"].get("lift_n", parent_state["lift_n"])
    number(state["parent_lift_n"], native_lift, "Parent matched lift")
    totals = _native_totals(native["totals.txt"])
    deck = native["commands.txt"].decode("ascii")
    number(totals["pb/2V"], helix, "Native signed roll rate", .0001)
    number(totals["CLtot"], state["target_cl"], "Native matched lift coefficient", .0001)
    number(_command(deck, "a c "), state["target_cl"], "Commanded matched lift coefficient")
    number(_command(deck, "d1 d1 "), state["pitch_deg"], "Commanded pitch setting")
    command = _command(deck, "d2 d2 ")
    number(command, probe["aileron_deg"], "Commanded signed roll setting and printed angle", .0001)
    number(totals["roll"], probe["aileron_deg"], "Solved signed roll setting", .0001)
    if (required := state.get("required_roll_deg")) is not None:
        number(command, required, "Exact raw command and reported required roll")
        number(required, totals["roll"], "Reported required roll and solved setting", .0001)
        number(state["roll_residual"], totals["Cltot"], "Reported roll residual and normalized moment", 1e-7)
        low, high = state["available_roll_range_deg"]
        number(state["travel_margin_deg"], min(required - low, high - required), "Signed roll travel margin")
    require(probe["installed_propulsion"]["mode"] == "off" and probe["installed_propulsion"]["thrust_n"] == 0.,
            "Signed aerodynamic roll probe includes installed thrust")
    return probe


def _point_audit(read, route, index, key, motor):
    dense, evidence = _dense(route, index, key)
    state = dense["state"]
    number_id = str(state["state_id"])
    native = _attempt(route, evidence["attempts"][number_id], state)
    audit = audit_forces(state, dense["condition"], motor, native)
    if state.get("aero_status") == "supported":
        require(abs(audit["normal_residual_n"]) <= .0031 and abs(audit["pitch_residual_nm"]) <= .00031,
                "Reported longitudinal support exceeds force or pitch residual allowances")
    point = read("get_operating_point", case_id=key)["case"]["point"]["state"]
    for field in ("aerodynamic_input", "installed_propulsion", "thrust_body_n", "thrust_moment_body_nm"):
        require(point[field] == state[field], f"Operating point reader changed {field}")
    _reader_rows(read, key, state["loads"]["strips"], key)
    require(_reader_bytes(read, key, f"{number_id}:commands.txt") == native["commands.txt"],
            "Raw deck reader changed the native commands")
    return dict(case_id=key, attempt_id=number_id, state_sha256=fingerprint(state),
                commands_sha256=digest(native["commands.txt"]), support=state["status"], **audit)


def _roll_audit(read, route, index, key, motor):
    dense, evidence = _dense(route, index, key)
    row = dense["state"]
    parent, _ = _dense(route, index, dense["parent"])
    def commanded_roll(candidate):
        native = evidence["attempts"][str(candidate["state_id"])]["native"]
        deck = read_object(route, native["commands.txt"]).decode("ascii")
        return _command(deck, "d2 d2 ")

    probe = _roll_probe(row, command_for=commanded_roll)
    number_id = str(probe["state_id"])
    native = _attempt(route, evidence["attempts"][number_id], probe)
    state = audit_signed(row, parent, dense["condition"], native, probe=probe)
    audit = audit_forces(state, dense["condition"], motor, native)
    require(_reader_bytes(read, key, f"{number_id}:commands.txt") == native["commands.txt"],
            "Raw roll deck reader changed the native commands")
    return dict(case_id=key, parent_case_id=parent["id"], sign=dense["sign"], speed_m_s=dense["condition"]["speed_m_s"],
                attempt_id=number_id, command_sha256=digest(native["commands.txt"]), **audit)


def _parent_examples(index):
    candidates = [row for key, row in index["mission_result"]["records"].items()
                  if row["phase"] == "cruise" and index["evidence_index"].get(key, {}).get("attempts")
                  and row["state"].get("loads") and row["state"]["installed_propulsion"]["thrust_n"] is not None]
    off = next((row["id"] for row in candidates if row["mode"] == "off"
                and row["state"]["installed_propulsion"]["thrust_n"] == 0.), None)
    powered = next((row["id"] for row in candidates if row["mode"] == "level"
                    and row["state"]["installed_propulsion"]["thrust_n"] > 0.), None)
    require(off and powered, "Public parent lacks a dense power-off or positive-thrust cruise case")
    return off, powered


def audit_saved(design, parent_id, child_id):
    from planeopt.fw_results import inspect_saved

    parent_route, parent, parent_hash = _saved(design, parent_id)
    child_route, child, child_hash = _saved(design, child_id)
    require(parent["revision"] == child["revision"] and re.fullmatch(r"[A-Za-z0-9_-]+", parent["revision"]),
            "Selected child does not retain the parent revision")
    section_hash = parent["input_hashes"].get("sections.json")
    require(child["parent_run_id"] == parent_id and child["input_hashes"]["parent_result_sha256"] == parent_hash
            and isinstance(section_hash, str) and _DIGEST.fullmatch(section_hash)
            and child["input_hashes"].get("sections.json") == section_hash,
            "Child is not anchored to these immutable parent inputs and bytes")
    for route in (parent_route, child_route):
        sections = route / "inputs" / "designs" / design.name / "geometry" / parent["revision"] / "sections.json"
        require(sections.resolve() == sections and digest(sections.read_bytes()) == section_hash,
                "Saved section snapshot differs from the bound export")
    installation = parent["mission"]["installation"]
    require(child["mission"]["installation"] == installation and installation["model"] == "uncut"
            and installation["W9"] == "open", "Child installation changed or was marked clear without CAD evidence")
    motor = installation["motor"]

    def parent_read(action, **options):
        return inspect_saved(design, parent_id, action, **options)

    def child_read(action, **options):
        return inspect_saved(design, child_id, action, **options)

    parent_cases = [_point_audit(parent_read, parent_route, parent, key, motor) for key in _parent_examples(parent)]
    selected = child["investigation"]["selected"]
    require(selected, "Child has no selected cases")
    child_cases = []
    for key in selected:
        require(child["mission_result"]["records"][key]["execution"] == "dispatched",
                "Requested child check was not directly dispatched")
        row = child["mission_result"]["records"][key]
        check = _roll_audit if row["phase"] == "roll" else _point_audit
        child_cases.append(check(child_read, child_route, child, key, motor))
    roll_rows = {}
    for key, row in parent["mission_result"]["records"].items():
        if row["phase"] == "roll" and row["state"].get("attempts"):
            roll_rows.setdefault((row["condition"]["speed_m_s"], row["sign"]), key)
    roll = [_roll_audit(parent_read, parent_route, parent, key, motor) for key in roll_rows.values()]
    signs_by_speed = {(row["speed_m_s"], row["sign"]) for row in roll}
    expected_signs = {(row["condition"]["speed_m_s"], row["condition"]["signed_helix_target"] > 0)
                      for row in parent["cases"] if row["category"] == "roll" and not row.get("gap")}
    missing = sorted((speed, 1 if positive else -1) for speed, positive in expected_signs
                     if (speed, 1 if positive else -1) not in signs_by_speed)
    require(_saved(design, parent_id)[2] == parent_hash and _saved(design, child_id)[2] == child_hash,
            "Parent or child bytes changed during the audit")
    return dict(schema="fw-routine-public-raw-audit-v1", status="partial" if missing else "completed",
                parent=dict(run_id=parent_id, sha256=parent_hash, cases=parent_cases),
                child=dict(run_id=child_id, sha256=child_hash, cases=child_cases), roll=roll,
                unobserved_roll_signs_and_speeds=missing)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    parser.add_argument("parent")
    parser.add_argument("child")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = audit_saved(args.design.resolve(strict=True), args.parent, args.child)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(args.output)


if __name__ == "__main__":
    main()
