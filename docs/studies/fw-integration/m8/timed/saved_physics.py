"""Independent numerical checks on independently authenticated exact-candidate saves."""

from collections import Counter
from functools import lru_cache
import gzip
from io import BytesIO
from itertools import permutations
import json
from math import cos, isfinite, log, radians, sin
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

import yaml

from tools.fw_m8 import binding
from tools.fw_m8.mass import compare_mission, reconstruct_model
from tools.fw_m8.physics import close, digest, moment_at, require, vector
from tools.fw_m8.policy import REGISTERED_BALANCE_LIMITS as BALANCE

M9 = "8c98b81376702ca272269e0f08c739b7de87f012:docs/studies/fw-integration/m9/timing/b19"
D_CLIENT = "27ca95cee0d2f8f5aef95abc481d0092e4b7850f:docs/studies/fw-integration/m7/direct/b19-client.tar.gz"
ROOT_RAW_LIMIT = BALANCE["matched_nominal_root_per_s"]
G = 9.80665
DERIVATIVES = tuple(axis + variable for axis in ("CY", "Cl", "Cn") for variable in "bpr")
SENSITIVITY = ("Cnb", "Clb", "Clp", "Cnr")
PHYSICAL = {
    "static_margin_window": ("static_margin_min", "static_margin_max", "static_margin_band"),
    "lateral_directional": ("cn_beta_min", "avl_band"),
    "lateral_modes": ("dutch_roll_damping_min", "spiral_time_to_double_min", "avl_band"),
}
AXES = {"geometry": ["aft", "right", "up"], "body": ["forward", "right", "down"],
        "wind": ["along velocity", "right at zero sideslip", "down normal to velocity"]}


def checked_blob(locator, expected):
    return digest(binding._git("cat-file", "blob", locator), expected, "public evidence")


@lru_cache(maxsize=1)
def references():
    client = checked_blob(D_CLIENT, "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837")
    with tarfile.open(fileobj=BytesIO(client)) as archive:
        declaration = json.load(archive.extractfile("direct01-b19/request.json"))["arguments"]["mission_declaration"]
    source = binding.public_inputs("b19")
    model = reconstruct_model(source.geometry, source.workbook, source.catalog)
    intent = yaml.safe_load(source.members[f"{source.design}/intent.yaml"])
    mission, rows, _, _ = binding._fresh_roster(source, model, declaration | {"static": True}, intent)
    limits = {}
    for item in intent["requirements"]:
        names = item["check"] if isinstance(item["check"], list) else [item["check"]]
        for name in set(names) & PHYSICAL.keys():
            limits[name] = {field: item["numbers"][field]["value"] for field in PHYSICAL[name]}
    require(limits.keys() == PHYSICAL.keys(), "missing original requirement")
    return declaration, model, mission, {row.case_id: row for row in rows}, limits


@lru_cache(maxsize=1)
def timed_details():
    report = json.loads(checked_blob(M9 + "/report.json", "159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce"))
    packed = checked_blob(M9 + "/details.jsonl.gz", "8bbb82b25f020be94f1e561e91fceba689e2733efadcf84ff72c61fcf73e5d41")
    payload = digest(gzip.decompress(packed), report["detail_sha256"], "public timed details")
    rows = [json.loads(line) for line in payload.splitlines()]
    result = {row["id"]: row["cases"] for row in rows if row["kind"] == "attempt"}
    require(len(result) == 8, "public attempt denominator")
    return result


def matmul(left, right):
    return [[sum(a*b for a, b in zip(row, column, strict=True)) for column in zip(*right, strict=True)] for row in left]


def rotated(transform, tensor):
    return matmul(matmul(transform, tensor), list(zip(*transform, strict=True)))


def lateral_matrix(sample):
    """Held-pitch lateral model with state [side velocity, roll rate, yaw rate, bank]."""
    alpha = radians(sample["alpha_deg"])
    ca, sa = cos(alpha), sin(alpha)
    body_stability = ((ca, 0, sa), (0, 1, 0), (-sa, 0, ca))
    geometry_stability = tuple((-x, y, -z) for x, y, z in body_stability)
    inertia = rotated(geometry_stability, sample["inertia_kg_m2"])
    apparent_i = rotated(body_stability, sample["apparent_inertia_per_density"])
    apparent_m = rotated(body_stability, sample["apparent_mass_per_density"])
    rho, speed, mass = (sample[key] for key in ("density_kg_m3", "speed_m_s", "mass_kg"))
    area, span = (sample[key] for key in ("area_m2", "span_m"))
    ixx, ixz = inertia[0][0] + rho*apparent_i[0][0], inertia[0][2] + rho*apparent_i[0][2]
    izx, izz = inertia[2][0] + rho*apparent_i[2][0], inertia[2][2] + rho*apparent_i[2][2]
    det = ixx*izz-ixz*izx
    require(det > 0, "W12 nonpositive lateral inertia determinant")
    axial_momentum = (mass + rho*apparent_m[0][0])*speed
    vertical_momentum = rho*apparent_m[2][0]*speed
    lateral_mass = mass + rho*apparent_m[1][1]
    require(lateral_mass > 0, "W12 nonpositive effective lateral mass")
    qa = .5*rho*speed**2*area
    derivatives = sample["derivatives"]
    kinematic = (0, vertical_momentum, -axial_momentum)
    columns = []
    for suffix, normalizer, momentum in zip("bpr", (1/speed, span/(2*speed), span/(2*speed)), kinematic, strict=True):
        side_force = qa*derivatives["CY" + suffix]*normalizer
        roll = qa*span*derivatives["Cl" + suffix]*normalizer
        yaw = qa*span*derivatives["Cn" + suffix]*normalizer
        columns.append(((side_force+momentum)/lateral_mass, (izz*roll-ixz*yaw)/det,
                        (ixx*yaw-izx*roll)/det, int(suffix == "p")))
    columns.append((mass*9.81/lateral_mass, 0, 0, 0))
    return list(zip(*columns, strict=True))


def eigenvalues(matrix):
    """Use a scaled characteristic polynomial and simultaneous complex root iteration."""
    require(len(matrix) == 4 and all(len(row) == 4 and all(type(value) in (int, float) and isfinite(value)
                                                       for value in row) for row in matrix),
            "W12 invalid four-state lateral matrix")
    scale = max(sum(map(abs, row)) for row in matrix)
    require(isfinite(scale) and scale > 0, "W12 invalid lateral matrix")
    mat = [[entry/scale for entry in row] for row in matrix]
    order = len(mat)
    basis = [[int(i == j) for j in range(order)] for i in range(order)]
    coefficients = []
    for degree in range(1, order+1):
        basis = matmul(mat, basis)
        coefficient = -sum(basis[i][i] for i in range(order))/degree
        coefficients.append(coefficient)
        for i in range(order):
            basis[i][i] += coefficient

    def polynomial(z):
        value = 1
        for term in coefficients:
            value = value*z + term
        return value

    roots = [complex(.42, .73)**i for i in range(order)]
    for _ in range(160):
        following = []
        for i, value in enumerate(roots):
            divisor = 1
            for j, other in enumerate(roots):
                if i != j:
                    divisor *= value-other
            require(divisor != 0, "W12 repeated mode during root iteration")
            following.append(value-polynomial(value)/divisor)
        if max(abs(a-b) for a, b in zip(roots, following, strict=True)) < 1e-13:
            require(all(abs(polynomial(root)) <= 1e-12 for root in following),
                    "W12 polynomial root failed its normalized residual check")
            return tuple(root*scale for root in following)
        roots = following
    raise ValueError("W12 eigenvalue solver did not converge")


def mode_result(physical, saved, limits):
    roots = eigenvalues(lateral_matrix(physical))
    published = [complex(row["real"], row["imag"]) for row in saved["roots_per_s"]]
    delta = min(max(abs(a-b) for a, b in zip(proposal, published, strict=True)) for proposal in permutations(roots))
    require(delta <= ROOT_RAW_LIMIT, "W12 reconstructed mode roots differ")
    dutch, = [root for root in roots if root.imag > 1e-7]
    roll, spiral = sorted((root.real for root in roots if abs(root.imag) <= 1e-7), key=abs, reverse=True)
    damping = -dutch.real/abs(dutch)
    doublings = log(2)/spiral if spiral > 0 else None
    for key, wanted in (("dutch_roll_damping_ratio", damping), ("roll_eigenvalue_per_s", roll),
                        ("roll_time_constant_s", -1/roll), ("spiral_eigenvalue_per_s", spiral)):
        close(saved[key], wanted, f"W12 reconstructed {key}", 1e-7)
    if doublings is None:
        require(saved["spiral_time_to_double_s"] is None, "W12 stable spiral time-to-double")
    else:
        close(saved["spiral_time_to_double_s"], doublings, "W12 spiral time-to-double", 1e-4)
    status = "pass" if damping >= limits["dutch_roll_damping_min"] and roll < 0 and (
        doublings is None or doublings >= limits["spiral_time_to_double_min"]) else "fail"
    require(saved["status"] == status, "W12 reconstructed mode verdict")
    return (damping, roll, spiral), status, delta


def audit_w2(records, roles, report, limit):
    lower, upper, band = (limit[name] for name in ("static_margin_min", "static_margin_max", "static_margin_band"))
    margins, nominal = {}, {}
    for key, role in roles.items():
        if role.phase not in {"cruise", "grid"}:
            continue
        row = records[key]
        condition = row["condition"]
        state = row["state"]["avl"]["stability"]
        slopes = state["coefficients"]
        value = -slopes["Cma"]/slopes["CLa"]
        coordinate = (state["neutral_point_x_geometry_m"]-condition["cg_xyz_m"][0])/condition["reference"]["chord_m"]
        close(value, coordinate, f"{key} W2 neutral point reference", 3e-6)
        check = row["checks"]["W2"]
        raw_margin = min(value-lower, upper-value)
        margin = raw_margin-band
        assessment = "pass" if raw_margin >= band else "fail" if raw_margin < -band else "marginal"
        close(check["static_margin"], value, f"{key} W2 slope value")
        close(check["expected_margin"], raw_margin, f"{key} W2 nominal margin")
        close(check["worst_margin"], margin, f"{key} W2 band margin")
        best_value = min(max((lower+upper)/2, value-band), value+band)
        close(check["best_margin"], min(best_value-lower, upper-best_value), f"{key} W2 best band margin")
        require(check["units"] == "MAC", f"{key} W2 static margin units")
        require(check["assessment"] == assessment, f"{key} W2 assessed margin")
        label = "unresolved" if check["conditional"] else assessment
        margins[key] = (margin, label)
        if role.phase == "cruise" and role.context_id.endswith("-expected"):
            nominal[key] = label
    actual = report["requirements"]["W2"]
    nominal_governor = min(nominal, key=lambda key: (margins[key][0], key))
    broad_governor = min(margins, key=lambda key: (margins[key][0], key))
    label = next(status for status in ("unresolved", "fail", "marginal", "pass") if status in nominal.values())
    require(actual["cases"] == nominal and actual["governing_case"] == nominal_governor
            and actual["assessment"] == label, "W2 nominal governor or verdict")
    grid = {key: margins[key][1] for key in margins if roles[key].phase == "grid"}
    require(report["grid"]["cases"] == grid and report["grid"]["status"] == "inconclusive"
            and report["grid"]["guard"] == "unavailable" and report["grid"]["proposed_station_m"] is None,
            "W2 grid recommended without a guard")
    nearest = min(margins, key=lambda key: (abs(margins[key][0]), key))
    return dict(rows=len(margins), nominal_governor=nominal_governor, all_rows_minimum=broad_governor,
                nominal_assessment=label, all_rows_worst_margin_mac=margins[broad_governor][0], grid_rows=len(grid),
                nearest_band_limit={"case_id": nearest, "worst_margin_mac": margins[nearest][0]})


def rank_term(name, nominal, observations, threshold, upper=False, strict=False, scale=1):
    low, high = min(observations), max(observations)
    nominal_margin = threshold-nominal if upper else nominal-threshold
    bound_margin = threshold-high if upper else low-threshold
    status = "fail" if nominal_margin < 0 or strict and nominal_margin == 0 else (
        "marginal" if bound_margin < 0 or strict and bound_margin == 0 else "pass")
    return dict(name=name, nominal=nominal, threshold=threshold, band=(low, high), margin=bound_margin,
                assessment=status, rank=(("fail", "marginal", "pass").index(status), bound_margin/scale))


def audit_cruise(records, report, limits):
    computed = {"W6": {}, "W12": {}}
    w6, w12 = (limits[name] for name in ("lateral_directional", "lateral_modes"))
    yaw_min, band = w6["cn_beta_min"], w6["avl_band"]
    spiral_max = log(2)/w12["spiral_time_to_double_min"]
    root_error, samples = 0, 0
    for key, row in records.items():
        if row["phase"] != "cruise":
            continue
        state, condition, checks = (row[name] for name in ("state", "condition", "checks"))
        stability = state["avl"]["stability"]
        require(stability["incidence_units"] == "coefficient per radian of alpha (a) or beta (b)"
                and stability["rate_units"] == "coefficient per p\N{PRIME}b/(2V), q\N{PRIME}c/(2V), or r\N{PRIME}b/(2V)", f"{key} AVL derivative units")
        slopes = stability["coefficients"]
        yaw, roll = slopes["Cnb"], slopes["Clb"]
        directional = checks["W6"]["evidence"]
        close(directional["Cn_beta_min_per_rad"], yaw_min, f"{key} source W6 yaw threshold")
        for stem, value in (("Cn", yaw), ("Cl", roll)):
            close(directional[f"{stem}_beta_per_rad"], value, f"{key} W6 derivative binding")
            vector(directional[f"{stem}_beta_band_per_rad"], sorted((value*(1-band), value*(1+band))), f"{key} W6 derivative band")
        computed["W6"][key] = [
            rank_term("Cn_beta", yaw, [yaw*(1-band), yaw*(1+band)], yaw_min, scale=yaw_min),
            rank_term("Cl_beta", roll, [roll*(1-band), roll*(1+band)], 0, upper=True, strict=True, scale=yaw_min),
        ]
        evidence = checks["W12"]["evidence"]
        derivatives = {name: slopes[name] for name in DERIVATIVES}
        require(evidence["derivatives"] == derivatives, f"{key} W12 AVL derivative binding")
        for name, wanted in (("dutch_roll_damping_min", w12["dutch_roll_damping_min"]),
                             ("spiral_time_to_double_min_s", w12["spiral_time_to_double_min"]),
                             ("avl_band", w12["avl_band"])):
            close(evidence[name], wanted, f"{key} source W12 {name}")
        for name in ("apparent_inertia_per_density", "apparent_mass_per_density"):
            require(evidence[name] == [[0, 0, 0]]*3, f"{key} unexpected stock apparent tensor {name}")
        for actual, wanted in zip(evidence["inertia_kg_m2"], condition["inertia_kg_m2"], strict=True):
            vector(actual, wanted, f"{key} W12 installed inertia")
        inputs = {name: condition["reference"][name] for name in ("area_m2", "chord_m", "span_m")}
        inputs.update(speed_m_s=condition["speed_m_s"], density_kg_m3=condition["atmosphere"]["density_kg_m3"],
                      mass_kg=condition["mass_kg"], alpha_deg=state["alpha_deg"])
        for name, value in inputs.items():
            close(evidence[name], value, f"{key} W12 physical input {name}")
        bound = evidence | inputs | {"derivatives": derivatives, "inertia_kg_m2": condition["inertia_kg_m2"]}
        nominal, expected, error = mode_result(bound, evidence["expected"], w12)
        root_error = max(root_error, error)
        cases, options, statuses = set(), [nominal], {expected}
        spread = w12["avl_band"]
        for sample in evidence["sensitivity"]:
            axis, change = (sample[name] for name in ("derivative", "relative_change"))
            require(axis in SENSITIVITY and change in (-spread, spread) and (axis, change) not in cases,
                    f"{key} W12 sensitivity identity")
            cases.add((axis, change))
            reading = derivatives[axis]*(1+change)
            close(sample["value"], reading, f"{key} W12 derivative perturbation")
            outcome, label, error = mode_result(bound | {"derivatives": derivatives | {axis: reading}}, sample, w12)
            root_error = max(root_error, error)
            options.append(outcome)
            statuses.add(label)
        require(cases == {(axis, direction) for axis in SENSITIVITY for direction in (-spread, spread)},
                f"{key} W12 missing sensitivity sample")
        samples += len(cases)
        label = "fail" if expected == "fail" else "marginal" if "fail" in statuses else "pass"
        require(checks["W12"]["assessment"] == label and evidence["expected_status"] == expected
                and evidence["worst_status"] == ("fail" if "fail" in statuses else "pass"), f"{key} W12 verdict band")
        damping, roll_roots, spiral_roots = zip(*options, strict=True)
        minimum = w12["dutch_roll_damping_min"]
        computed["W12"][key] = [
            rank_term("Dutch roll damping", nominal[0], damping, minimum, scale=minimum),
            rank_term("Roll eigenvalue", nominal[1], roll_roots, 0, upper=True, strict=True),
            rank_term("Spiral eigenvalue", nominal[2], spiral_roots, spiral_max, upper=True, scale=spiral_max),
        ]
    result = {}
    for criterion, fields in computed.items():
        counts = Counter()
        choices = []
        for key, terms in fields.items():
            limiting = min(terms, key=lambda row: row["rank"])
            require(records[key]["checks"][criterion]["assessment"] == limiting["assessment"], f"{key} {criterion} assessed term")
            counts[limiting["assessment"]] += 1
            choices.append((limiting["rank"], key, limiting))
        _, governor, term = min(choices, key=lambda row: (row[0], row[1]))
        published = report["cruise_stability"][criterion]
        summary = published["governing"]
        require(summary["case_id"] == governor and summary["quantity"] == term["name"]
                and summary["assessment"] == term["assessment"]
                and published["assessment"] == next(label for label in ("fail", "marginal", "pass") if counts[label]),
                f"{criterion} governing term")
        for label in ("pass", "marginal", "fail", "unresolved"):
            require(published["counts"][label] == counts[label], f"{criterion} support denominator")
        require(published["counts"]["applicable"] == len(fields), f"{criterion} coverage denominator")
        for name, field in (("limit", "threshold"), ("value", "nominal"), ("worst_margin", "margin")):
            close(summary[name], term[field], f"{criterion} {name}")
        vector(summary["uncertainty_band"], term["band"], f"{criterion} summary band")
        for pointer in summary["evidence_links"].values():
            segments = pointer.strip("/").split("/")
            require(segments[:2] == ["records", governor], f"{criterion} detached evidence")
            value = {"records": records}
            for segment in segments:
                value = value[segment]
            require(value is not None, f"{criterion} missing linked evidence")
        nearest = min(((abs(term["rank"][1]), key, term["name"]) for key, terms in fields.items() for term in terms))
        result[criterion] = dict(cases=len(fields), governor=governor, assessment=term["assessment"],
                                 nominal=term["nominal"], worst_margin=term["margin"],
                                 nearest_normalized_boundary={"case_id": nearest[1], "quantity": nearest[2],
                                                              "normalized_distance": nearest[0]})
    return result | {"sensitivity_samples": samples, "max_root_error_per_s": root_error}


def audit_load(row, detail, mission, key):
    state, condition = row["state"], row["condition"]
    for name, value in detail["values"].items():
        require(state.get(name) == value, f"{key} saved field differs from public original {name}")
    require(row["observation_hashes"] == detail["observation_hashes"], f"{key} observation hash linkage")
    if not state.get("loads"):
        require(detail["load_totals"] is None, f"{key} compact loads were omitted")
        return None
    loads = state["loads"]
    require(loads["totals"] == detail["load_totals"] and loads["axes"] == detail["load_axes"],
            f"{key} original numeric loads or axes linkage")
    require(all(loads["axes"][name] == wanted for name, wanted in AXES.items()), f"{key} force axes")
    totals = loads["totals"]
    cg = condition["cg_xyz_m"]
    vector(totals["reference_xyz_m"], cg, f"{key} aerodynamic moment reference")
    speed, density = condition["speed_m_s"], condition["atmosphere"]["density_kg_m3"]
    area, chord, span = (condition["reference"][name] for name in ("area_m2", "chord_m", "span_m"))
    scale = .5*density*speed**2*area
    c = totals["coefficients"]
    force = [scale*c[name] for name in ("CXtot", "CYtot", "CZtot")]
    aero_moment = [scale*length*c[name] for length, name in zip((span, chord, span), ("Cltot", "Cmtot", "Cntot"), strict=True)]
    vector(force, totals["force_body_n"], f"{key} aerodynamic force")
    vector(aero_moment, totals["moment_body_about_reference_nm"], f"{key} aerodynamic moment")
    vector(aero_moment, detail["avl_moment"], f"{key} original AVL moment")
    vector(aero_moment, state["avl"]["moment"]["body_about_cg_nm"], f"{key} saved AVL actual CG moment")
    close(detail["avl_body_y_about_actual_cg_nm"], aero_moment[1], f"{key} original AVL Y component")
    installation = mission["installation"]
    thrust = [sign*axis*state["thrust_n"] for sign, axis in zip((-1, 1, -1), installation["thrust_axis"], strict=True)]
    moment = moment_at((0, 0, 0), thrust, installation["thrust_point_xyz_m"], cg)
    vector(thrust, state["thrust_body_n"], f"{key} installed thrust")
    vector(moment, state["thrust_moment_body_nm"], f"{key} installed thrust moment")
    vector([a+b for a, b in zip(aero_moment, moment, strict=True)], state["moment_body_nm"], f"{key} assembled moment")
    require(state["pitch_residual_nm"] == state["moment_body_nm"][1] == detail["body_y_moment_nm"],
            f"{key} signed pitch representations disagree")
    alpha, gamma = radians(state["alpha_deg"]), radians(state["gamma_deg"])
    close(state["alpha_deg"], c["Alpha"], f"{key} source incidence")
    lift = scale*c["CLtot"]
    close(state["lift_n"], lift, f"{key} source lift")
    weight = condition["mass_kg"]*G
    normal = lift + sin(alpha)*thrust[0] - cos(alpha)*thrust[2] - weight*cos(gamma)
    close(state["normal_residual_n"], normal, f"{key} normal trim")
    if state["modeled_drag_n"] is not None:
        axial = cos(alpha)*thrust[0] + sin(alpha)*thrust[2] - state["modeled_drag_n"] - weight*sin(gamma)
        close(state["axial_excess_n"], axial, f"{key} axial trim")
        if state["status"] == "supported" and row["mode"] in {"level", "steady"}:
            require(abs(axial) <= BALANCE["axial_force_n"], f"{key} supported axial closure")
    if state["status"] == "supported":
        require(abs(normal) <= BALANCE["normal_force_n"] and abs(state["pitch_residual_nm"]) <= BALANCE["pitch_moment_n_m"],
                f"{key} supported normal or pitch closure")
    return state["pitch_residual_nm"]


def audit_saved(attempt_id, saved):
    declaration, model, mission, roles, limits = references()
    require(saved["mission_declaration"] == declaration, "saved declaration differs from the source plan")
    compare_mission(model, saved["mission"])
    require(saved["mission"]["source_hashes"] == mission["source_hashes"], "saved numerical source binding")
    for group, values in limits.items():
        for name, value in values.items():
            close(saved["mission"]["quantities"][group][name], value, f"independent {group}/{name}")
    rows = saved["mission_result"]["records"]
    original = timed_details()[attempt_id]
    require(rows.keys() == roles.keys() and set(original)-rows.keys() == {"geometry", "flow5.climb", "flow5.cruise", "low-speed.vsm"},
            "saved numerical role denominator")
    contexts = {row["id"]: row for row in (mission["primary"], *mission["variations"])}
    places = {(row["id"], p["id"]): p for row in contexts.values() for p in row["placements"]}
    pitch = {}
    for key, row in rows.items():
        detail, role = original[key], roles[key]
        state, condition = row["state"], row["condition"]
        support = "excluded" if role.gap else "direct" if state["status"] == "supported" else "unresolved"
        require(support == detail["support"] and row["phase"] == role.phase and row["mode"] == role.mode,
                f"{key} saved role or support")
        require(condition["speed_m_s"] == role.speed_m_s and condition["placement"] == role.placement_id,
                f"{key} saved operating condition")
        context = contexts[role.context_id]
        place = places[role.context_id, role.placement_id]
        for attr, tolerance in (("density_kg_m3", 1e-6), ("pressure_pa", .01), ("temperature_k", 1e-8),
                                ("dynamic_viscosity_pa_s", 1e-10)):
            close(condition["atmosphere"][attr], context["atmosphere"][attr], f"{key} source {attr}", tolerance)
        close(condition["mass_kg"], place["mass_kg"], f"{key} source mass")
        vector(condition["cg_xyz_m"], place["cg_xyz_m"], f"{key} source CG")
        for actual, wanted in zip(condition["inertia_kg_m2"], place["inertia_kg_m2"], strict=True):
            vector(actual, wanted, f"{key} source inertia")
        for attr in ("area_m2", "chord_m", "span_m"):
            close(condition["reference"][attr], mission["reference"][attr], f"{key} source reference {attr}")
        basis = saved["evidence_index"].get(key)
        require((basis["case"] if basis else None) == detail["dense_case_object_sha256"],
                f"{key} original native object link")
        if (value := audit_load(row, detail, mission, key)) is not None:
            pitch[key] = value
    require(len(pitch) == 77, "saved aerodynamic load denominator")
    report = saved["mission_result"]["report"]
    return dict(case_count=len(rows), signed_load_states=len(pitch), W2=audit_w2(rows, roles, report, limits["static_margin_window"]),
                cruise_stability=audit_cruise(rows, report, limits))
