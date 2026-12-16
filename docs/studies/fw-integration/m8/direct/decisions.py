"""Independent decision replay of the compact public B19 DIRECT client receipt."""

from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
from itertools import permutations
import json
from math import cos, fsum, isclose, log, radians, sin
import os
from pathlib import Path
import sys
import tarfile

for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[variable] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

import yaml

from tools.fw_m3_balance_audit import Checks, audit_roll, run_roll_basis
from tools.fw_m4_cfd_dynamics import linearize, modes
from tools.fw_m8.binding import _fresh_roster, _git, public_inputs
from tools.fw_m8.mass import compare_mission, reconstruct_model
from tools.fw_m8.physics import close, digest, moment_at, require, vector

DIRECT = "27ca95cee0d2f8f5aef95abc481d0092e4b7850f:docs/studies/fw-integration/m7/direct/b19-client.tar.gz"
CLIENT_SHA256 = "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837"
RESPONSE_SHA256 = "3a7c4ad2d733bd80b911d26c53eb48635900b196d0133b4b338063938471bd72"
G = 9.80665
LIMITS = {
    "static_margin_window": ("static_margin_min", "static_margin_max", "static_margin_band"),
    "pitch_trim_throw": ("trim_throw_max", "pitch_trim_band", "elevon_throw"),
    "lateral_directional": ("cn_beta_min", "avl_band"),
    "lateral_modes": ("dutch_roll_damping_min", "spiral_time_to_double_min", "avl_band"),
    "helix_angle": ("wingtip_helix_min",),
    "hand_launch_screen": ("thrust_to_weight_min", "climb_rate_min"),
    "cruise_endurance": ("cruise_duration_min", "usable_energy_multiplier"),
    "envelope_fit": ("propeller_disc_clearance_min",),
}


def load_public():
    raw = digest(_git("cat-file", "blob", DIRECT), CLIENT_SHA256, "B19 DIRECT client archive")
    with tarfile.open(fileobj=BytesIO(raw)) as archive:
        def read(name):
            return archive.extractfile(f"direct01-b19/{name}").read()

        receipt = json.loads(read("receipt.json"))
        request = digest(read("request.json"), receipt["request_sha256"], "B19 DIRECT request")
        response = digest(read("response.json"), RESPONSE_SHA256, "B19 DIRECT response")
        require(receipt["response_sha256"] == RESPONSE_SHA256, "B19 DIRECT client receipt binding")
    return json.loads(request), json.loads(response)


def original_expectation(request):
    source = public_inputs("b19")
    model = reconstruct_model(source.geometry, source.workbook, source.catalog)
    intent = yaml.safe_load(source.members[f"{source.design}/intent.yaml"])
    declaration = request["arguments"]["mission_declaration"] | {"static": True}
    mission, rows, _, clearance = _fresh_roster(source, model, declaration, intent)
    quantities = {key: entry["numbers"] for entry in intent["requirements"]
                  for key in (entry["check"] if isinstance(entry["check"], list) else [entry["check"]])
                  if key in LIMITS}
    limits = {group: {field: quantities[group][field]["value"] for field in fields} for group, fields in LIMITS.items()}
    return model, mission, {row.case_id: row for row in rows}, limits, clearance


def case_bindings(response, expected_mission, expected):
    records = response["mission_result"]["records"]
    cases = {case["case_id"]: case for case in response["cases"]}
    require(records.keys() == expected.keys() and set(cases) - expected.keys()
            == {"geometry", "low-speed.vsm", "flow5.cruise", "flow5.climb"}
            and len(cases) == len(response["cases"]), "misbound or duplicated DIRECT case inventory")
    contexts = {context["id"]: context for context in [expected_mission["primary"], *expected_mission["variations"]]}
    placements = {(c["id"], p["id"]): p for c in contexts.values() for p in c["placements"]}
    for key, row in expected.items():
        saved = records[key]
        condition = saved["condition"]
        require((saved["id"], saved["phase"], saved["context"], saved["mode"], saved.get("parent"), saved.get("sign"))
                == (key, row.phase, row.context_id, row.mode, row.parent_id, row.sign), f"{key} declared role/parent/sign")
        require(condition == cases[key]["condition"], f"{key} case-to-response condition")
        require(bool(saved["dispatch_gap"]) == bool(row.gap), f"{key} dispatch gap changed")
        support = "excluded" if row.gap else "direct" if saved["state"]["status"] == "supported" else "unresolved"
        require(cases[key]["support"] == support, f"{key} published support differs from the case observation")
        require(condition["placement"] == row.placement_id and condition["speed_m_s"] == row.speed_m_s,
                f"{key} declared placement and speed")
        reference = expected_mission["reference"]
        for field in ("area_m2", "chord_m", "span_m"):
            close(condition["reference"][field], reference[field], f"{key} source geometry {field}")
        for field in ("coordinates", "moment_reference"):
            require(condition["reference"][field] == reference[field], f"{key} reference convention {field}")
        context = contexts[row.context_id]
        require(condition["mass_case"] == context["mass_case"] and condition["day"] == context["atmosphere"]["day"],
                f"{key} mass or atmosphere label")
        for field, limit in (("density_kg_m3", 1e-6), ("dynamic_viscosity_pa_s", 1e-10),
                             ("pressure_pa", .01), ("temperature_k", 1e-8)):
            close(condition["atmosphere"][field], context["atmosphere"][field], f"{key} {field}", limit)
        place = placements[row.context_id, row.placement_id]
        close(condition["mass_kg"], place["mass_kg"], f"{key} component mass")
        for field in ("cg_xyz_m", "battery_xyz_m"):
            vector(condition[field], place[field], f"{key} {field}")
        for i, (actual, wanted) in enumerate(zip(condition["inertia_kg_m2"], place["inertia_kg_m2"], strict=True)):
            vector(actual, wanted, f"{key} inertia row {i}")
        if row.parent_id:
            require(condition["power_mode"] == "off" and condition["parent_power_mode"] == expected[row.parent_id].mode,
                    f"{key} parent power versus aerodynamic roll basis")
            close(condition["signed_helix_target"], row.helix_target, f"{key} case helix")
            close(condition["pitch_offset_deg"], row.pitch_offset_deg, f"{key} case pitch edge")
        else:
            require(condition["power_mode"] == row.mode, f"{key} case power mode")
    return records, cases


def check_longitudinal(records, installation, limits, model):
    counts = Counter()
    for key, row in records.items():
        state, condition = row["state"], row["condition"]
        prop = state.get("installed_propulsion")
        if not prop or prop.get("thrust_n") is None:
            require(row["phase"] == "roll" or state["status"] != "supported", f"{key} supported state lost installed context")
            continue
        counts["installed"] += 1
        require(prop["mode"] == row["mode"], f"{key} installed mode mismatch")
        thrust = prop["thrust_n"]
        require(thrust >= 0, f"{key} negative thrust")
        vector(prop["thrust_axis_geometry"], installation["thrust_axis"], f"{key} installation axis")
        vector(prop["thrust_point_geometry_m"], installation["thrust_point_xyz_m"], f"{key} installation station")
        force = tuple(sign * value * thrust for sign, value in zip((-1, 1, -1), installation["thrust_axis"], strict=True))
        moment = moment_at((0, 0, 0), force, installation["thrust_point_xyz_m"], condition["cg_xyz_m"])
        vector(prop["thrust_body_n"], force, f"{key} installed thrust vector")
        vector(prop["thrust_moment_body_nm"], moment, f"{key} installed moment about CG")
        close(state["thrust_n"], thrust, f"{key} reported thrust versus installed context")
        vector(state["thrust_body_n"], force, f"{key} reported thrust vector")
        vector(state["thrust_moment_body_nm"], moment, f"{key} reported thrust moment")
        weight = condition["mass_kg"] * G
        if prop["mode"] == "off":
            require(thrust == 0 and prop["power"] is None, f"{key} off propulsion contradiction")
        elif state["status"] == "supported":
            require(bool(prop.get("power")) and thrust > 0, f"{key} supported powered point lost its operating point")
        profile = state.get("profile") or {}
        unqualified_level = row["mode"] == "level" and state["status"] == "unresolved" and (
            profile.get("drag_budget", {}).get("supports_dependent_power") is False)
        if unqualified_level:
            require(state.get("power") is None and state.get("electrical_power_w") is None,
                    f"{key} unsupported level exposed qualified power")
        else:
            require(state.get("power") == prop.get("power") and state.get("electrical_power_w") == prop.get("electrical_power_w"),
                    f"{key} reported power versus installed context")
        if power := prop["power"]:
            require(len(power["motor_thrusts_n"]) == 1, f"{key} non-centreline channel count")
            close(power["motor_thrusts_n"][0], thrust, f"{key} delivered thrust", .015)
            close(power["pack_current_a"] * power["pack_voltage_v"], power["electrical_power_w"], f"{key} terminal power")
            close(power["pack_current_a"] * power["open_circuit_v"], power["chemical_power_w"], f"{key} chemical power")
        if row["phase"] == "static":
            check = row["checks"]["static"]
            ratio = force[0] / weight
            minimum = limits["hand_launch_screen"]["thrust_to_weight_min"]
            close(check["value"], ratio, f"{key} static thrust/weight")
            close(check["margin"], ratio - minimum, f"{key} static thrust reserve")
            require(check["assessment"] == ("pass" if ratio >= minimum else "fail"), f"{key} static thrust threshold")
            continue
        aero_input = state.get("aerodynamic_input") or {}
        require(aero_input and not {"thrust_n", "power_mode"} & aero_input.keys(), f"{key} propulsion in aerodynamic basis")
        if not state.get("loads"):
            require(state["status"] != "supported", f"{key} supported state lost its compact AVL loads")
            continue
        counts["compact_aero"] += 1
        area, chord, span = (condition["reference"][field] for field in ("area_m2", "chord_m", "span_m"))
        density = condition["atmosphere"]["density_kg_m3"]
        q = .5 * density * condition["speed_m_s"]**2
        loads = state["loads"]
        totals = loads["totals"]
        raw = totals["coefficients"]
        qa = q * area
        aero_force = tuple(qa * raw[field] for field in ("CXtot", "CYtot", "CZtot"))
        aero_moment = tuple(qa * length * raw[field] for length, field in (
            (span, "Cltot"), (chord, "Cmtot"), (span, "Cntot")))
        close(loads["state"]["q_pa"], q, f"{key} dynamic pressure")
        close(state["lift_n"], qa * raw["CLtot"], f"{key} wind lift")
        vector(totals["force_body_n"], aero_force, f"{key} compact body force")
        vector(totals["moment_body_about_reference_nm"], aero_moment, f"{key} compact body moment")
        total_pitch = moment_at(aero_moment, aero_force, totals["reference_xyz_m"], condition["cg_xyz_m"])[1] + moment[1]
        alpha, gamma = map(radians, (state["alpha_deg"], state["gamma_deg"]))
        up = sin(alpha) * force[0] - cos(alpha) * force[2]
        forward = cos(alpha) * force[0] + sin(alpha) * force[2]
        normal = state["lift_n"] + up - weight*cos(gamma)
        close(state["normal_residual_n"], normal, f"{key} flight normal balance")
        close(state["pitch_residual_nm"], total_pitch, f"{key} flight pitch balance")
        if state["modeled_drag_n"] is not None:
            axial = forward - state["modeled_drag_n"] - weight*sin(gamma)
            close(state["axial_excess_n"], axial, f"{key} axial balance")
        if state["status"] == "supported":
            require(abs(normal) <= .003 and abs(total_pitch) <= .0003, f"{key} supported trim violates closure")
            if row["mode"] in {"level", "steady"}:
                require(state["modeled_drag_n"] is not None and abs(axial) <= .01, f"{key} unsupported powered axial balance")
            if row["phase"] == "launch" and row["mode"] == "steady":
                require((row["checks"].get("climb") or {}).get("value") is not None, f"{key} missing required climb check")
            if row["phase"] == "cruise" and row["mode"] == "level":
                require((row["checks"].get("W11") or {}).get("value") is not None, f"{key} missing required W11 check")
        if "climb" in row["checks"] and row["checks"]["climb"].get("value") is not None:
            check = row["checks"]["climb"]
            rate = condition["speed_m_s"] * sin(gamma)
            target = limits["hand_launch_screen"]["climb_rate_min"]
            close(check["value"], rate, f"{key} steady climb rate")
            close(check["margin"], rate - target, f"{key} steady climb margin")
            require(check["assessment"] == ("pass" if rate >= target else "fail"), f"{key} climb threshold")
        if (check := row["checks"].get("W11")) and check.get("value") is not None:
            energy = model.catalog[model.parts["battery"]["catalog_id"]]["usable_energy_wh"]["expected"]
            energy *= limits["cruise_endurance"]["usable_energy_multiplier"]
            demand = prop["power"]["chemical_power_w"]
            duration = 3600 * energy / demand
            limit = limits["cruise_endurance"]["cruise_duration_min"]
            close(check["reserve_energy_wh"], energy, f"{key} endurance reserve")
            close(check["value"], duration, f"{key} cruise endurance")
            close(check["margin"], duration - limit, f"{key} cruise endurance margin")
            require(check["assessment"] == ("pass" if duration >= limit else "fail"), f"{key} endurance threshold")
    return dict(counts)


def _window(value, bounds, spread):
    lo, hi = bounds
    nominal = min(value - lo, hi - value)
    return ("pass" if nominal >= spread else "fail" if nominal < -spread else "marginal"), nominal - spread


def check_windows(records, limits, report):
    static = limits["static_margin_window"]
    pitch = limits["pitch_trim_throw"]
    recomputed = {"W2": {}, "W3": {}}
    scopes = {"W2": [], "W3": []}
    for key, row in records.items():
        state = row["state"]
        condition = row["condition"]
        nominal = condition["mass_case"] == "expected" and row["phase"] in {"cruise", "launch", "fast"} and row["mode"] in {"off", "level"}
        require(row["w4_nominal"] == nominal, f"{key} nominal W4 coverage changed")
        for criterion in scopes:
            if nominal and (criterion == "W3" or row["phase"] == "cruise"):
                scopes[criterion].append(key)
        if row["phase"] in {"cruise", "grid"}:
            require("W2" in row["checks"], f"{key} missing applicable W2 check")
        if state["status"] == "supported" and row["phase"] in {"cruise", "grid", "launch", "fast"}:
            require("W3" in row["checks"], f"{key} missing applicable W3 check")
        for criterion, limits_ in (
            ("W2", ((static["static_margin_min"], static["static_margin_max"]), static["static_margin_band"])),
            ("W3", ((-pitch["elevon_throw"]*pitch["trim_throw_max"], pitch["elevon_throw"]*pitch["trim_throw_max"]),
                    pitch["pitch_trim_band"])),
        ):
            if criterion not in row["checks"]:
                continue
            check = row["checks"][criterion]
            if criterion == "W2":
                stability = (state.get("avl") or {}).get("stability")
                if stability is None:
                    require(check["assessment"] == "unresolved", f"{key} missing stability passed")
                    continue
                slopes = stability["coefficients"]
                value = -slopes["Cma"] / slopes["CLa"]
                derived = (stability["neutral_point_x_geometry_m"] - condition["cg_xyz_m"][0]) / condition["reference"]["chord_m"]
                close(value, derived, f"{key} neutral-point mapping", 3e-6)
                close(check["static_margin"], value, f"{key} W2 derivative calculation")
            else:
                value = state.get("elevator_deg")
                if value is None:
                    require(check["assessment"] == "unresolved", f"{key} missing pitch passed")
                    continue
                close(check["deflection_deg"], value, f"{key} symmetric trim command")
            assessment, worst = _window(value, *limits_)
            require(check["assessment"] == assessment, f"{key} {criterion} threshold classification")
            close(check["worst_margin"], worst, f"{key} {criterion} worst margin")
            recomputed[criterion][key] = ("unresolved" if check["conditional"] else assessment, worst)
    governors = {}
    for criterion, ids in scopes.items():
        measured = recomputed[criterion]
        expected = {key: measured.get(key, ("unresolved", None))[0] for key in ids}
        reference = report["requirements"][criterion]
        require(reference["cases"] == expected, f"{criterion} summary cases diverge")
        tags = set(expected.values())
        aggregate = next(label for label in ("unresolved", "fail", "marginal", "pass") if label in tags)
        require(reference["assessment"] == aggregate, f"{criterion} summary classification")
        governing = min((key for key in ids if key in measured), key=lambda key: measured[key][1])
        require(reference["governing_case"] == governing, f"{criterion} reported governor")
        full = min(measured, key=lambda key: measured[key][1])
        governors[criterion] = {
            "rows": len(measured), "nominal_governor": governing, "all_rows_minimum": full,
            "nominal_assessment": aggregate, "nominal_governor_worst_margin": measured[governing][1],
            "all_rows_minimum_assessment": measured[full][0], "all_rows_minimum_worst_margin": measured[full][1],
        }
    return governors


def _roots(evidence, published, limits):
    result = modes(linearize(evidence))
    observed = [complex(item["real"], item["imag"]) for item in published["roots_per_s"]]
    calculated = [complex(real, imag) for real, imag in result["roots"]]
    delta = min(max(abs(a-b) for a, b in zip(order, observed, strict=True)) for order in permutations(calculated))
    close(delta, 0, "W12 independently reconstructed roots", 1e-5)
    close(published["dutch_roll_damping_ratio"], result["damping"], "W12 independent damping", 1e-7)
    close(published["roll_time_constant_s"], result["roll_tau_s"], "W12 roll time constant", 1e-7)
    close(published["spiral_eigenvalue_per_s"], result["spiral_per_s"], "W12 spiral eigenvalue", 1e-7)
    spiral = result["spiral_double_s"]
    if spiral is None:
        require(published["spiral_time_to_double_s"] is None, "W12 stable spiral time-to-double")
    else:
        close(published["spiral_time_to_double_s"], spiral, "W12 spiral time-to-double", 1e-4)
    stable = result["damping"] >= limits["dutch_roll_damping_min"] and result["roll_tau_s"] > 0 and (
        result["spiral_double_s"] is None or result["spiral_double_s"] >= limits["spiral_time_to_double_min"])
    require(published["status"] == ("pass" if stable else "fail"), "W12 model classification")
    return result


def check_stability(records, report, limits):
    rank = {"W6": {}, "W12": {}}
    directions, dynamics = limits["lateral_directional"], limits["lateral_modes"]
    for key, row in records.items():
        if row["phase"] != "cruise":
            continue
        condition, state = row["condition"], row["state"]
        slopes = state["avl"]["stability"]["coefficients"]
        checks = row["checks"]
        cn_min, band = directions["cn_beta_min"], directions["avl_band"]
        cn, cl = slopes["Cnb"], slopes["Clb"]
        directional = checks["W6"]["evidence"]
        close(directional["Cn_beta_per_rad"], cn, f"{key} Cn beta")
        close(directional["Cl_beta_per_rad"], cl, f"{key} Cl beta")
        cn_band = (cn - abs(cn)*band, cn + abs(cn)*band)
        cl_band = (cl - abs(cl)*band, cl + abs(cl)*band)
        vector(directional["Cn_beta_band_per_rad"], cn_band, f"{key} yaw band")
        vector(directional["Cl_beta_band_per_rad"], cl_band, f"{key} roll band")
        nominal_ok = cn >= cn_min and cl < 0
        yaw_label = ("pass" if cn_band[0] >= cn_min and cl_band[1] < 0 else "marginal") if nominal_ok else "fail"
        require(checks["W6"]["assessment"] == yaw_label, f"{key} W6 threshold classification")
        rank["W6"][key] = (
            ("Cn_beta", cn_min, cn, cn_band, False, cn_min),
            ("Cl_beta", 0, cl, cl_band, True, cn_min),
        )

        evidence = checks["W12"]["evidence"]
        raw_derivatives = {name: slopes[name] for name in ("CYb", "CYp", "CYr", "Clb", "Clp", "Clr", "Cnb", "Cnp", "Cnr")}
        require(evidence["derivatives"] == raw_derivatives, f"{key} W12 derivative binding")
        for i, (observed, known) in enumerate(zip(evidence["inertia_kg_m2"], condition["inertia_kg_m2"], strict=True)):
            vector(observed, known, f"{key} W12 tensor row {i}")
        for name, value in (("speed_m_s", condition["speed_m_s"]), ("mass_kg", condition["mass_kg"]),
                            ("density_kg_m3", condition["atmosphere"]["density_kg_m3"]), ("alpha_deg", state["alpha_deg"])):
            close(evidence[name], value, f"{key} W12 {name} binding")
        for field in ("area_m2", "chord_m", "span_m"):
            close(evidence[field], condition["reference"][field], f"{key} W12 reference {field}")
        nominal = _roots(evidence, evidence["expected"], dynamics)
        tested = set()
        classifications = set()
        mode_results = [nominal]
        for sample in evidence["sensitivity"]:
            derivative, relative = sample["derivative"], sample["relative_change"]
            item = derivative, relative
            require(derivative in raw_derivatives and relative in {-dynamics["avl_band"], dynamics["avl_band"]}
                    and item not in tested, f"{key} W12 sensitivity identity")
            tested.add(item)
            value = raw_derivatives[derivative] * (1 + relative)
            close(sample["value"], value, f"{key} W12 one-term perturbation")
            perturbed = evidence | {"derivatives": raw_derivatives | {derivative: value}}
            mode_results.append(_roots(perturbed, sample, dynamics))
            classifications.add(sample["status"])
        require(tested == {(name, sign*dynamics["avl_band"]) for name in ("Cnb", "Clb", "Clp", "Cnr")
                           for sign in (-1, 1)}, f"{key} missing W12 sensitivity case")
        label = "fail" if evidence["expected"]["status"] == "fail" else ("pass" if classifications == {"pass"} else "marginal")
        require(checks["W12"]["assessment"] == label, f"{key} W12 threshold classification")
        require(evidence["expected_status"] == evidence["expected"]["status"]
                and evidence["worst_status"] == ("fail" if label in {"fail", "marginal"} else "pass"),
                f"{key} W12 status aggregation")
        damping = [item["damping"] for item in mode_results]
        roll = [-1 / item["roll_tau_s"] for item in mode_results]
        spiral = [item["spiral_per_s"] for item in mode_results]
        minimum = dynamics["dutch_roll_damping_min"]
        spiral_max = log(2) / dynamics["spiral_time_to_double_min"]
        rank["W12"][key] = (
            ("Dutch roll damping", minimum, damping[0], (min(damping), max(damping)), False, minimum),
            ("Roll eigenvalue", 0, roll[0], (min(roll), max(roll)), True, 1),
            ("Spiral eigenvalue", spiral_max, spiral[0], (min(spiral), max(spiral)), True, spiral_max),
        )

    result = {}
    for criterion, ranked in rank.items():
        reference = report["cruise_stability"][criterion]
        summary_metrics = []
        counts = Counter()
        for key, metrics in ranked.items():
            counts[records[key]["checks"][criterion]["assessment"]] += 1
            for quantity, threshold, nominal, interval, upper, scale in metrics:
                worst = threshold - interval[1] if upper else interval[0] - threshold
                margin = threshold - nominal if upper else nominal - threshold
                strict = quantity in {"Cl_beta", "Roll eigenvalue"}
                severity = 0 if margin < 0 or (strict and margin == 0) else 1 if worst < 0 or (strict and worst == 0) else 2
                summary_metrics.append((severity, worst / scale, key, quantity, threshold, nominal, interval, worst))
        severity, _, governor, quantity, threshold, nominal, interval, worst = min(summary_metrics)
        verdict = ("fail", "marginal", "pass")[severity]
        saved = reference["governing"]
        require(saved["case_id"] == governor, f"{criterion} reported governor")
        require(saved["quantity"] == quantity, f"{criterion} reported governing quantity")
        close(saved["limit"], threshold, f"{criterion} reported governing threshold")
        close(saved["value"], nominal, f"{criterion} governing value")
        close(saved["worst_margin"], worst, f"{criterion} governing worst margin")
        vector(saved["uncertainty_band"], interval, f"{criterion} governing band")
        require(saved["assessment"] == verdict, f"{criterion} governing verdict")
        require(reference["assessment"] == next(label for label in ("fail", "unresolved", "marginal", "pass") if counts[label]),
                f"{criterion} summary assessment")
        require(reference["counts"]["applicable"] == len(ranked) and all(reference["counts"][key] == counts[key]
                for key in ("pass", "marginal", "fail", "unresolved")), f"{criterion} published counts")
        for pointer in saved["evidence_links"].values():
            value = {"records": records}
            for segment in pointer.strip("/").split("/"):
                value = value[segment]
            require(value is not None and f"/records/{governor}" in pointer, f"{criterion} detached governing evidence pointer")
        result[criterion] = {"governor": governor, "nominal": nominal, "worst_margin": worst, "evaluated": len(ranked)}
    return result


def check_roll(records, expected, report, quantities, stops):
    checker = Checks()
    band, helix, cap = run_roll_basis(checker, report, quantities, records, stops)
    grouped = defaultdict(dict)
    roll_count = 0
    for key, row in expected.items():
        if row.phase != "roll":
            continue
        roll_count += 1
        actual = records[key]
        state = actual["state"]
        parent = records[row.parent_id]["state"]
        close(state["sign"], row.sign, f"{key} roll sign")
        close(state["helix"], helix*row.sign, f"{key} imposed helix")
        close(state["band_offset_deg"], row.pitch_offset_deg, f"{key} pitch edge")
        close(state["diagnostic_common_roll_deg"], cap, f"{key} common diagnostic travel")
        probes = []
        for attempt in state["attempts"]:
            raw = attempt["loads"]["totals"]["coefficients"]
            probes.append(dict(
                helix=raw["pb/2V"], lift_n=attempt["lift_n"], roll_command_deg=raw["roll"], pitch_command_deg=raw["pitch"],
                roll_coefficient=raw["Cltot"], roll_control_per_deg=None,
            ))
        beginning = len(checker.issues)
        audit_roll(checker, state, probes, dict(lift_n=parent["lift_n"], pitch_command_deg=parent["elevator_deg"],
                                               status=parent["status"]), stops)
        require(len(checker.issues) == beginning, f"{key} rolled probe/reserve mismatch {checker.issues[beginning:]}")
        supported = parent["status"] == "supported"
        require(state["parent_supported"] == supported and state["assessment"] == ("pass" if supported else "unresolved"),
                f"{key} parent support leaked into roll assessment")
        grouped[row.speed_m_s, row.sign][key] = (state["travel_margin_deg"], supported)
    require(not checker.issues, f"W4 local diagnostic basis {checker.issues}")
    w4 = report["requirements"]["W4"]
    require(w4["common_roll_deg"] is None and w4["assessment"] == "unresolved", "W4 closed with unavailable day guards")
    w5 = report["requirements"]["W5"]
    require(w5["assessment"] == "unresolved" and w5["requested_settings"] == w5["tested_settings"] == roll_count,
            "W5 applicability or roll coverage")
    reported = {(item["speed_m_s"], item["sign"]): item for item in w5["signed_governors"]}
    require(reported.keys() == grouped.keys() and len(reported) == len(w5["signed_governors"]), "missing or duplicated signed W5 group")
    all_supported = {key: margin for direction in grouped.values() for key, (margin, supported) in direction.items() if supported}
    global_id, global_margin = w5["governing_direct_setting"]
    require(global_id == min(all_supported, key=lambda key: (all_supported[key], key)), "W5 global reported governor")
    close(global_margin, all_supported[global_id], "W5 global reported margin")
    governors = []
    for identity, direction in grouped.items():
        supported = {key: margin for key, (margin, allowed) in direction.items() if allowed}
        check = reported[identity]
        lowest = min(supported.values())
        winner = min(supported, key=supported.get)
        ties = {key for key, margin in supported.items() if isclose(margin, lowest, rel_tol=0, abs_tol=1e-10)}
        require(check["governing"]["case_id"] == winner and {row["case_id"] for row in check["ties"]} == ties,
                f"{identity} W5 signed governor or ties")
        require(check["coverage"] == ("complete" if len(supported) == len(direction) else "partial"),
                f"{identity} W5 signed coverage")
        close(check["governing"]["margin_deg"], lowest, f"{identity} W5 reported governing margin")
        governors.append({"speed_m_s": identity[0], "sign": identity[1], "case_id": winner, "margin_deg": lowest})
    return {"diagnostic_cap_deg": cap, "tested": roll_count, "governors": governors}


def check_diagnostics(response, records, cases, expected, report, original, clearance):
    vsm = response["vsm"]
    require(cases["low-speed.vsm"]["support"] == "unresolved" and vsm["status"] == "operating_support_gap"
            and vsm["counts"]["supported_states"] < vsm["counts"]["attempted_states"]
            and vsm["events"]["local"]["status"] == vsm["events"]["wing"]["status"] == "unresolved",
            "VSM support gap or unresolved peak lost")
    require(all(guard["status"] == "unresolved" for guard in report["day_guards"].values())
            and report["requirements"]["W7"]["assessment"] == "unresolved", "same-run stall guard was falsely supplied")
    contexts = defaultdict(dict)
    for context in (original["primary"], *original["variations"]):
        contexts[context["atmosphere"]["day"]][context["mass_case"]] = context["id"]
    require(report["day_guards"].keys() == contexts.keys(), "day guard inventory")
    for day, ids in contexts.items():
        guard = report["day_guards"][day]
        require(set(guard["required_levels"]) == ids.keys() and len(guard["required_levels"]) == len(ids)
                and guard["levels"] == {level: {"context": key, "status": "unresolved", "sample": None}
                                        for level, key in ids.items()}, f"{day} unsupported day guard sample")
    speed = report["launch_speed_criterion"]
    require(speed.keys() == {key for ids in contexts.values() for key in ids.values()}, "launch-speed criterion inventory")
    for day, ids in contexts.items():
        for level, key in ids.items():
            row = speed[key]
            require((row["day"], row["mass_case"], row["assessment"], row["evidence_resolved"])
                    == (day, level, "unresolved", False), f"{key} unsupported launch-speed criterion")
    trim_change = report["launch_throttle_pitch_change_deg"]
    require(trim_change.keys() == {key for key, row in expected.items() if row.phase == "launch" and row.mode == "full"},
            "launch throttle pitch comparison inventory")
    for key, value in trim_change.items():
        full = records[key]["state"].get("elevator_deg")
        off = records[key.removesuffix(".full") + ".off"]["state"].get("elevator_deg")
        if full is None or off is None:
            require(value is None, f"{key} unsupported throttle pitch comparison")
        else:
            close(value, full - off, f"{key} throttle pitch comparison")
    for criterion in ("P1", "W10"):
        row = report["requirements"][criterion]
        require(row["assessment"] == "unresolved" and row["evidence_resolved"] is False, f"{criterion} unresolved decision")
    grid = report["grid"]
    require(grid["complete"] is True and grid["guard"] == "unavailable" and grid["status"] == "inconclusive"
            and grid["proposed_station_m"] is None and grid["conditional_station_m"] is None, "unsupported CG recommendation")
    require(set(grid["cases"]) == {key for key, row in expected.items() if row.phase == "grid"}, "incomplete grid evidence")
    classifications = {key: records[key]["checks"]["W2"]["assessment"] for key in grid["cases"]}
    require(grid["cases"] == classifications and grid["counts"] == dict(Counter(classifications.values())),
            "grid classifications differ from the checked W2 cases")
    installation = response["geometry"]["installation"]
    require(installation["model"] == "uncut" and installation["W9"] == "open"
            and installation["cutout"]["state"] == "unresolved", "W9 closed without CAD")
    close(installation["cutout"]["required_disc_clearance_mm"], clearance, "required final disc clearance")
    source_install = original["installation"]
    motor, disc = installation["motor"], installation["propeller_disc"]
    for actual, source in ((motor["station_xyz_m"], "motor_xyz_m"), (motor["thrust_point_xyz_m"], "thrust_point_xyz_m"),
                           (motor["thrust_axis_xyz"], "thrust_axis"), (disc["station_xyz_m"], "disc_center_xyz_m"),
                           (disc["axis_xyz"], "thrust_axis"), (motor["rotation_xyz_deg"], "motor_rotation_xyz_deg")):
        vector(actual, source_install[source], f"W9 installed {source}")
    require(motor["catalog_id"] == source_install["motor_catalog_id"]
            and disc["catalog_id"] == source_install["propeller_catalog_id"]
            and disc["rotation_xyz_deg"] == source_install["prop_rotation_xyz_deg"]
            and disc["geometry_basis"] == "nominal zero-thickness disc", "W9 installation catalog or disc basis")
    close(disc["diameter_mm"], source_install["disc_diameter_mm"], "W9 nominal disc diameter")
    warnings = {item["id"]: item for item in response["warnings"]}
    require(len(warnings) == len(response["warnings"]), "duplicate top-level warning")
    warned = ("W2", "W3", "W4", "W5", "W7", "P1", "W9", "W10")
    require(warnings.keys() == {"final_cad_clearance_pending"} | {
        f"{criterion}-{report['requirements'][criterion]['assessment']}" for criterion in warned
    }, "top-level warning inventory")
    for criterion in warned:
        row = report["requirements"][criterion]
        warning = warnings[f"{criterion}-{row['assessment']}"]
        source = row.get("governing_case")
        if criterion == "W5":
            source = row["governing_direct_setting"][0]
        require(warning["requirement"] == criterion and warning["source_ids"] == ([source] if source else []),
                f"{criterion} warning lost its source")
    require(warnings["final_cad_clearance_pending"]["source_ids"] == ["geometry"], "W9 warning lost installation source")

    diagnostics = {}
    for tag, mode, phase in (("climb", "steady", "launch"), ("cruise", "level", "cruise")):
        bound = [key for key, row in expected.items() if row.context_id == "warm-expected" and row.phase == phase and row.mode == mode]
        eligible = {key: (records[key]["state"]["electrical_power_w"] if tag == "cruise" else records[key]["checks"]["climb"]["margin"])
                    for key in bound if records[key]["state"]["status"] == "supported"}
        selected = (min if tag == "climb" else max)(eligible, key=eligible.get)
        flow = response["flow5"]
        summary = flow["selection"][tag]
        comparison = flow["comparisons"][tag]
        require(summary["selected"]["case_id"] == comparison["case_id"] == selected, f"{tag} Flow5 wrong selected parent")
        close(summary["selected"]["value"], eligible[selected], f"{tag} Flow5 selection metric")
        state, point = records[selected]["state"], comparison["point"]
        require(comparison["binding"]["condition"] == records[selected]["condition"]
                and comparison["binding"]["state_id"] == state["state_id"], f"{tag} Flow5 mismatch from source state")
        close(comparison["induced_drag_delta_n"], point["induced_drag_n"] - state["loads"]["totals"]["trefftz_induced_drag_n"],
              f"{tag} Flow5 induced drag difference")
        close(comparison["pitch_difference_nm"], point["pressure_pitch_nm"] - comparison["binding"]["avl_pitch_nm"],
              f"{tag} Flow5 pressure pitch difference")
        after = state["axial_excess_n"] - comparison["induced_drag_delta_n"]
        close(comparison["axial_residual_with_flow5_n"], after, f"{tag} Flow5 hypothetical axial residual")
        require(comparison["axial_tolerance_crossed"] == ((abs(state["axial_excess_n"]) > .015) != (abs(after) > .015)),
                f"{tag} Flow5 axial tolerance status")
        require(comparison["pitch_discrepancy"] == (abs(comparison["pitch_difference_nm"]) > .002),
                f"{tag} Flow5 pitch warning disappeared")
        close(comparison["hypothetical_pitch_residual_nm"], state["pitch_residual_nm"] + comparison["pitch_difference_nm"],
              f"{tag} Flow5 hypothetical pitch residual")
        projected = comparison["distribution"]["projected_strips"]
        require(all(b > a for a, b, _, _ in projected), f"{tag} Flow5 projected strip width")
        close(fsum(item[2] for item in projected), point["lift_n"], f"{tag} Flow5 projected lift", 2e-5)
        close(fsum(item[3] for item in projected), point["induced_drag_n"], f"{tag} Flow5 projected drag", 2e-5)
        diagnostics[tag] = {"parent": selected, "projected_strips": len(projected),
                            "pitch_warning": comparison["pitch_discrepancy"]}
    return {"vsm_supported": vsm["counts"]["supported_states"], "vsm_attempted": vsm["counts"]["attempted_states"],
            "flow5": diagnostics, "grid": grid["status"], "warnings_tied": len(warnings)}


def audit(request, response, expectation=None):
    model, original, expected, limits, clearance = expectation or original_expectation(request)
    mission = response["mission"]
    require(response["status"] == "completed" and response["mission_result"]["omitted"] == [],
            "DIRECT compact receipt does not claim complete accounting")
    require(mission["source_hashes"] == original["source_hashes"], "DIRECT original source hashes")
    for group, values in limits.items():
        for field, value in values.items():
            close(mission["quantities"][group][field], value, f"workbook/intent threshold {group}/{field}")
    compare_mission(model, mission)
    records, cases = case_bindings(response, original, expected)
    report = response["mission_result"]["report"]
    return {
        "source": "pinned B19 DIRECT compact client response",
        "cases_bound": len(records), "case_support": dict(Counter(row["support"] for row in cases.values())),
        "physics": check_longitudinal(records, original["installation"], limits, model),
        "windows": check_windows(records, limits, report), "stability": check_stability(records, report, limits),
        "roll": check_roll(records, expected, report, mission["quantities"], original["signed_control_stops_deg"]),
        "diagnostics": check_diagnostics(response, records, cases, expected, report, original, clearance),
        "raw_avl_and_reader_payloads_in_client_capture": False,
        "solver_dispatches": 0,
    }


if __name__ == "__main__":
    print(json.dumps(audit(*load_public()), indent=2, sort_keys=True, allow_nan=False))
