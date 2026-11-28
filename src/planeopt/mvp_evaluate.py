"""Evaluate the SAE design's recorded inputs and keep missing evidence visible."""

from __future__ import annotations

import io
import json
import math
from dataclasses import asdict
from pathlib import Path

import yaml

from . import fingerprint
from .mvp_candidate import content_hash, local_bytes, read_candidate, spar_verdict
from .mvp_inputs import Range, evaluate_mass, read_workbook
from .mvp_power import TwinPower, catalog_parts
from .mvp_server import child
from .reference import NEURALFOIL_MODEL_SIZE

LB_KG = 0.45359237
REQ_IDS = tuple(f"R{i}" for i in range(1, 12))
BANDS = {"drag_fraction": .15, "maximum_lift_fraction": .10, "static_margin_mac": .03,
         "pitch_trim_deg": 2., "power_fraction": .10, "avl_authority_fraction": .25}


def number(mapping, key, unit):
    item = mapping[key]
    value = item["value"]
    if item.get("unit") != unit or isinstance(value, bool) or not math.isfinite(value):
        raise ValueError(f"{key} must be a finite value in {unit}")
    return value


def row(status, reason, **fields):
    return {"status": status, "reason": reason, **fields}


def ranges(data):
    return {k: Range(*(v[level] for level in ("low", "expected", "high"))) for k, v in data.items()}


def empty_mass_check(mass, inputs, cap):
    base = mass("empty", 0., "expected", None)
    if base.mass_kg is None:
        return row("cannot assess", ", ".join(base.missing))
    if base.mass_kg > cap:
        return row("fails", f"Empty mass {base.mass_kg:.4f} kg exceeds {cap:.4f} kg",
                   case="empty", units="kg", mass_kg=base.mass_kg, margin=cap-base.mass_kg,
                   expected_margin=cap-base.mass_kg)
    worst_mass = base.mass_kg
    governing = None
    missing = set()
    for component in inputs.cases["empty"].placements:
        for level in ("low", "high"):
            end = mass("empty", 0., level, component)
            if end.mass_kg is None:
                missing.update(end.missing)
            elif end.mass_kg > worst_mass:
                worst_mass = end.mass_kg
                varied_mass = next(p.mass_kg for p in end.components if p.component_id == component)
                governing = dict(input=f"{component} mass", level=level, value=varied_mass, units="kg")
    evidence = dict(case="empty", units="kg", margin=cap-worst_mass,
                    expected_margin=cap-base.mass_kg, mass_kg=worst_mass)
    if governing:
        evidence["variation"] = governing
    if worst_mass > cap:
        return row("passes at expected, fails at an extreme",
                   f"{governing['input']} at {governing['value']:.4f} kg gives empty mass {worst_mass:.4f} kg",
                   extreme_margin=cap-worst_mass, **evidence)
    if missing:
        return row("cannot assess", ", ".join(sorted(missing)), **evidence)
    return row("passes", "Empty mass checked at expected and component extremes. "
               "The loaded P1 mass cap is enforced by construction.", **evidence)



def installation_check(candidate, inputs, catalog, req):
    gaps, failures = [], []
    if candidate is None:
        gaps.append("projected span awaits geometry")
    else:
        span = float(candidate.airplane.b_ref) / .0254
        if span >= number(req, "span_exclusive_max", "in"):
            failures.append(f"{span:.3f} in projected span reaches the exclusive limit")
    for case, entry in inputs.cases.items():
        installed = [inputs.parts[k] for k in entry.placements]
        counts = {}
        for kind in ("motor", "propeller", "battery"):
            counts[kind] = sum(catalog.get(p.catalog_id, {}).get("kind") == kind for p in installed)
        unknown = [p.name for p in installed if p.mass_model == "catalog" and p.catalog_id not in catalog]
        if unknown:
            gaps.append(f"{case} catalog identity missing for {', '.join(unknown)}")
        if not unknown and (
            counts["motor"] != number(req, "installed_motors", "count") or
            counts["motor"] > number(req, "rules_motor_max", "count") or
            counts["propeller"] != number(req, "installed_propellers", "count") or
            counts["propeller"] > number(req, "rules_propeller_max", "count") or
            counts["battery"] != number(req, "flight_packs", "count")
        ):
            failures.append(f"{case} installed part counts {counts}")
    pack = catalog.get(inputs.parts["battery"].catalog_id)
    if pack is None:
        gaps.append("flight pack identity is unknown")
    elif (pack.get("kind") != "battery" or pack.get("chemistry") != "LiPo" or
          pack.get("cells") != number(req, "series_cells", "count") or
          pack["capacity_mah"] > number(req, "capacity_max", "mAh") or
          pack.get("status") == "discontinued"):
        failures.append("flight pack fails the commercial 4S LiPo requirement")
    pitch = inputs.gear.ground_pitch_deg
    endpoint = candidate.manifest.get("study", {}).get("liftoff_pitch_deg") if candidate else None
    if pitch is None or endpoint is None:
        gaps.append("ground or liftoff attitude unavailable for thrust-line envelope")
    for part_id in ("motor_left", "motor_right"):
        axis = inputs.parts[part_id].thrust_axis_xyz
        if axis is None:
            gaps.append(f"{part_id} thrust axis missing")
            continue
        angles = [a for a in (pitch, endpoint) if a is not None]
        if any(not math.isfinite(a) or abs(a) >= 90 for a in angles):
            raise ValueError("Ground and liftoff pitch must be finite and within ±90°")
        if len(angles) == 2:
            # Vertical thrust is sinusoidal; a maximum can lie between endpoints.
            peak = math.degrees(math.atan2(-axis[0], axis[2]))
            angles.extend(a for a in (peak-180, peak, peak+180) if min(pitch, endpoint) < a < max(pitch, endpoint))
        for angle in angles:
            theta = math.radians(angle)
            vertical = -axis[0]*math.sin(theta) + axis[2]*math.cos(theta)
            axis_angle = math.degrees(math.asin(max(-1., min(1., vertical))))
            if abs(axis_angle) > number(req, "thrust_line_max_absolute", "deg"):
                failures.append(f"{part_id} thrust line {axis_angle:.2f}° at pitch {angle}°")
    if failures:
        return row("fails", "; ".join(failures), not_checked=gaps)
    if gaps:
        return row("cannot assess", "; ".join(gaps))
    return row("passes", "Span, installed component counts, pack and thrust-line envelope through the declared liftoff attitude checked")


def evaluate(design: Path, revision: str, cases, predicted_payload_lb, catalog_dir: Path):
    selected = ["empty", "loaded"] if cases is None else sorted(cases)
    if not selected or set(selected) - {"empty", "loaded"} or len(set(selected)) != len(selected):
        raise ValueError("Select distinct empty and/or loaded mass cases")
    if predicted_payload_lb is not None and (
        not math.isfinite(predicted_payload_lb) or predicted_payload_lb < 0
    ):
        raise ValueError("Predicted payload must be a finite, nonnegative weight in pounds")
    geometry = design / "geometry"
    if geometry.resolve().parent != design.resolve():
        raise ValueError("Geometry directory leaves the design")
    directory = child(geometry, revision)
    candidate = read_candidate(directory)
    intent_bytes = local_bytes(design, "intent.yaml")
    workbook_bytes = local_bytes(design, "workbook.xlsx")
    intent = yaml.safe_load(intent_bytes)
    specs = {r["id"]: r for r in intent["requirements"]}
    if (intent.get("schema_version") != 1 or len(specs) != len(intent["requirements"])
        or set(specs) != {*REQ_IDS, "P1"}):
        raise ValueError("Expected a version-1 SAE intent with R1–R11 and P1 exactly once")
    quantities = {k: r["numbers"] for k, r in specs.items()}
    inputs = read_workbook(io.BytesIO(workbook_bytes))
    catalog = catalog_parts(catalog_dir)
    hashes = {"intent.yaml": content_hash(intent_bytes), "workbook.xlsx": content_hash(workbook_bytes),
              "catalog": content_hash(json.dumps(catalog, sort_keys=True).encode())}
    if candidate:
        hashes.update(candidate.hashes)
    versions = fingerprint.solver_versions()
    model_hash = fingerprint._package_digest().hex()
    target = min(number(quantities["R1"], "takeoff_mass_max", "kg"),
                 number(quantities["P1"], "takeoff_mass_cap", "lb") * LB_KG)
    geo_inputs = {}
    if candidate:
        props = candidate.manifest.get("mass_geometry", {})
        geo_inputs = dict(
            surface_areas_m2={w.name: float(w.area()) for w in candidate.airplane.wings},
            geometry_stations_xyz_m=props.get("stations_xyz_m", {}),
            spar_lengths_m=props.get("spar_lengths_m", {}),
            spar_stock_linear_mass_kg_m=ranges(props.get("spar_linear_mass_kg_m", {})),
        )
    cat_masses = ranges({k: v["mass_kg"] for k, v in catalog.items()})
    def mass(case, payload, level="expected", part=None):
        return evaluate_mass(inputs, case, payload_kg=0. if case == "empty" else payload,
                             mass_level=level, varied_component=part,
                             catalog_masses_kg=cat_masses, **geo_inputs)

    unknown = "Awaiting WingBuilder candidate geometry" if candidate is None else "Flight case unavailable"
    requirements = {k: row("cannot assess", unknown) for k in REQ_IDS}
    requirements["R1"] = empty_mass_check(mass, inputs, target)
    requirements["R2"] = installation_check(candidate, inputs, catalog, quantities["R2"])
    passed, reason = spar_verdict(candidate)
    requirements["R8"] = row({True:"passes", False:"fails", None:"cannot assess"}[passed], reason)
    flight_cases = intent["flight_cases"]
    study_opts = candidate.manifest.get("study", {}) if candidate else {}
    comparison = dict(intent_sha256=hashes["intent.yaml"], flight_cases=flight_cases,
                      mass_cases=selected, model_digest=model_hash, solver_versions=versions, catalog_sha256=hashes["catalog"],
                      runway_friction=asdict(inputs.gear.rolling_friction) if inputs.gear.rolling_friction else None,
                      model_bands=BANDS, neuralfoil=NEURALFOIL_MODEL_SIZE,
                      study_speeds={k: study_opts.get(k) for k in (
                          "cruise_speed_ms","fast_speed_ms","climb_speed_ms","approach_s")})
    record = dict(kind="evaluation", revision=revision, input_hashes=hashes,
                  comparison_conditions=comparison, requirements=requirements,
                  payload=dict(expected_lb=None, low_lb=None, high_lb=None, reason=unknown,
                               status="cannot assess"), prediction_lb=predicted_payload_lb,
                  prediction_disagrees_by_factor_of_two=None,
                  mass_cases={k:asdict(mass(k, 0., "expected", None)) for k in selected},
                  geometry_fidelity=candidate.fidelity if candidate else {},
                  mass_case_payload_kg=0., plots={"planform":candidate.planform() if candidate else []},
                  not_checked=[unknown] if candidate is None else [])
    if candidate:
        _run_candidate(record, candidate, inputs, catalog, quantities, flight_cases, target, mass,
                       selected, study_opts)
    estimate = record["payload"].get("expected_lb")
    if predicted_payload_lb is not None and estimate is not None:
        record["prediction_disagrees_by_factor_of_two"] = (
            max(estimate, predicted_payload_lb) > 2 * min(estimate, predicted_payload_lb))
    return record


def _run_candidate(record, candidate, inputs, catalog, quantities, days, target, mass, cases, study):
    from .mvp_controls import ControlEvaluator
    from .mvp_study import StudyConfig, run_study

    ids = tuple(inputs.parts[k].catalog_id for k in ("motor_left", "prop_left", "esc_left", "battery"))
    paired = tuple(inputs.parts[k].catalog_id for k in ("motor_right", "prop_right", "esc_right"))
    def power(variations):
        if ids[:3] != paired:
            raise ValueError("Twin-power model requires matching installed motors, propellers and ESCs")
        return TwinPower.from_catalog(catalog, *ids, variations=variations)
    gap = ""
    try:
        power({})
    except ValueError as exc:
        gap = str(exc)
    parameters = {}
    for key in ids:
        for field in ("resistance_ohm", "no_load_current_a", "efficiency",
                      "usable_energy_wh", "pack_resistance_ohm"):
            if key in catalog and field in catalog[key]:
                parameters[key, field] = ranges({field:catalog[key][field]})[field]

    opts = {k: study[k] for k in ("cruise_speed_ms", "fast_speed_ms", "climb_speed_ms",
                                  "approach_s") if k in study}
    pitch = [inputs.control_travel.get(k) for k in ("ruddervator_left", "ruddervator_right")]
    if candidate.manifest["tail_type"] == "conventional":
        opts["control_name"] = "elevator"
    elif all(pitch):
        opts["pitch_travel_deg"] = (max(p.min_deflection_deg for p in pitch),
                                    min(p.max_deflection_deg for p in pitch))
    opts.update(
        ground_roll_max_m=number(quantities["R3"], "ground_roll_max", "m"),
        stall_max_ms=number(quantities["R11"], "stall_speed_max", "m/s"),
        mission_duration_s=number(quantities["R4"], "mission_duration", "s"),
        climb_height_m=number(days,"climb_height","ft") * .3048,
        static_margin_window=tuple(number(quantities["R5"], "static_margin_"+end, "MAC")
                                   for end in ("min","max")),
        trim_throw_fraction=number(quantities["R6"], "trim_throw_max", "ratio"),
    )
    body = inputs.pod.body_terms()

    def controls(atmosphere):
        return ControlEvaluator(
            candidate.airplane, inputs.control_travel, atmosphere=atmosphere,
            tail_type=candidate.manifest["tail_type"],
            helix_min=number(quantities["R7"], "wingtip_helix_min", "pb/(2V)"),
            sideslip_deg=number(quantities["R10"], "absolute_sideslip", "deg"),
            Vv_min=number(quantities["R9"], "effective_vertical_tail_volume_min", "ratio"),
        )

    settings = StudyConfig(
        airplane=candidate.airplane, inputs=inputs, mass=mass, power=None if gap else power,
        power_ranges=parameters, power_gap=gap, motors=tuple(inputs.parts[k] for k in (
            "motor_left","motor_right")), controls=controls,
        fixed_requirements={k:record["requirements"][k] for k in ("R1","R2","R8")},
        bodies=(body,) if body else (), flight_options=opts, mass_cases=tuple(cases),
        max_mass_kg=target, design_da_ft=number(days["design_day"], "density_altitude","ft"),
        cold_da_ft=number(days["cold_day"], "density_altitude","ft"),
        design_temperature_c=number(days["design_day"], "temperature","degC"),
        cold_temperature_c=number(days["cold_day"], "temperature","degC"),
    )
    result = run_study(settings)
    record["requirements"] = result.requirements
    record["payload"] = result.payload
    record["not_checked"] = list(result.not_checked)
    if candidate.manifest["tail_type"] != "v_tail":
        record["not_checked"].append("Locked SAE V-tail installation: conventional-tail diagnostic fixture")
    record["flight_evidence"] = result.flights
    record["plots"]["density_altitude"] = result.density_altitude
    stall = result.flights.get("loaded", {}).get("stall") or {}
    record["plots"]["section_lift"] = [
        dict(y_m=y, cl=cl, cl_max=maximum)
        for y, cl, maximum in sorted(zip(stall.get("stations_y", []),
            stall.get("stations_cl_at_stall", []), stall.get("stations_cl_max", []), strict=True))
    ]
    record["solver_settings"] = opts
