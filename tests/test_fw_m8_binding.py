from copy import deepcopy
from hashlib import sha256
import json

import pytest
import yaml

from tools.fw_m8.binding import _fresh_roster, audit_binding, public_declarations, public_inputs
from tools.fw_m8.mass import reconstruct_model


@pytest.fixture(scope="module")
def expectation():
    fixture = public_inputs("b19")
    intent = yaml.safe_load(fixture.members[f"{fixture.design}/intent.yaml"])
    model = reconstruct_model(fixture.geometry, fixture.workbook, fixture.catalog)
    return _fresh_roster(fixture, model, public_declarations("b19")["original"], intent)


def simulated_public_surfaces(expectation):
    mission, rows, protocol, clearance = expectation
    mission = deepcopy(mission)
    expected_install = mission["installation"]
    mission["installation"] = {
        "motor": {
            "station_xyz_m": expected_install["motor_xyz_m"],
            "thrust_point_xyz_m": expected_install["thrust_point_xyz_m"],
            "thrust_axis_xyz": expected_install["thrust_axis"],
            "catalog_id": expected_install["motor_catalog_id"],
            "envelope_x_bounds_m": expected_install["motor_x_bounds_m"],
            "part_id": "motor", "rotation_xyz_deg": expected_install["motor_rotation_xyz_deg"],
        },
        "propeller_disc": {
            "station_xyz_m": expected_install["disc_center_xyz_m"],
            "catalog_id": expected_install["propeller_catalog_id"],
            "diameter_mm": expected_install["disc_diameter_mm"],
            "sweep_x_bounds_m": expected_install["disc_x_bounds_m"],
            "part_id": "prop", "rotation_xyz_deg": expected_install["prop_rotation_xyz_deg"],
            "axis_xyz": expected_install["thrust_axis"], "sweep_endpoints_xyz_m": None,
            "geometry_basis": "nominal zero-thickness disc",
        },
        "model": "uncut", "W9": "open", "frame": mission["reference"]["coordinates"],
        "cutout": {"state": "unresolved", "required_disc_clearance_mm": clearance},
        "interference": {
            "root_chord_x_bounds_m": expected_install["root_chord_x_bounds_m"],
            "motor": expected_install["motor_interference"], "disc": expected_install["disc_interference"],
        },
    }
    primary = mission["primary"]["id"]
    contexts = {row["id"]: row for row in [mission["primary"], *mission["variations"]]}
    by_id = {row.case_id: row for row in rows}
    shared_travel = [
        row.case_id for row in rows if (
            row.phase in {"launch", "cruise", "fast"} and row.mode in {"off", "level"}
            and contexts[row.context_id]["mass_case"] == "expected"
        ) or (row.phase == "launch" and row.context_id == primary)
    ]
    pairs = []
    for row in rows:
        placement = next(place for place in contexts[row.context_id]["placements"] if place["id"] == row.placement_id)
        condition = dict(
            speed_m_s=row.speed_m_s, placement=row.placement_id, speed_source="declared static observation" if row.phase == "static" else row.speed_source,
            role=row.role_id if row.phase in {"launch", "roll"} else row.phase,
            climb_target_m_s=mission["climb_target_m_s"], climb_path_limit_deg=mission["climb_path_limit_deg"],
            power_mode=by_id[row.parent_id].mode if row.parent_id else row.mode,
            pitch_offset_deg=row.pitch_offset_deg, signed_helix_target=row.helix_target,
            pitch_setting=row.case_id.rsplit(".", 1)[-1] if row.phase == "roll" else None,
            phase="launch" if row.phase == "roll" else row.phase, mass_case=contexts[row.context_id]["mass_case"],
            day=contexts[row.context_id]["atmosphere"]["day"], atmosphere=deepcopy(contexts[row.context_id]["atmosphere"]),
            reference=deepcopy(mission["reference"]),
            **{key: placement[key] for key in ("mass_kg", "cg_xyz_m", "inertia_kg_m2", "battery_xyz_m", "battery_x_m")},
        )
        dispatch = dict(id=row.case_id, context=row.context_id, phase=row.phase, mode=row.mode,
                        condition=condition, dispatch_gap=row.gap, parent=row.parent_id, sign=row.sign, seed=row.seed_id)
        cap = 0 if row.gap or row.phase == "static" else 9 if row.phase == "roll" else 12
        parent = row.parent_id or row.seed_id
        comparison_seed = parent if row.mode == "full" else None
        dependencies = [parent] if parent and parent != comparison_seed and not row.gap else []
        if row.phase == "roll" and not row.gap:
            dependencies = list(dict.fromkeys([*dependencies, *shared_travel]))
        case = dict(case_id=row.case_id, category=row.phase, mode=row.mode, condition=deepcopy(condition),
                    gap=row.gap, max_native_invocations=cap, max_native_operating_points=cap,
                    reason_code="declared_case_gap" if row.gap else None,
                    comparison_seed=comparison_seed, depends_on=dependencies)
        pairs.append((dispatch, case))
    roster, cases = map(list, zip(*pairs, strict=True))
    cases.append(dict(
        case_id="low-speed.vsm", category="vsm",
        condition={"angles_deg": protocol["vsm_angles_deg"], **mission["low_speed"]},
        limits={"refinements": protocol["limits"]["vsm_refinements"]},
        max_native_invocations=104, max_native_operating_points=13,
    ))
    for name, phase, mode in (("cruise", "cruise", "level"), ("climb", "launch", "steady")):
        cases.append(dict(
            case_id=f"flow5.{name}", category="flow5",
            depends_on=[row.case_id for row in rows if row.phase == phase and row.mode == mode and row.context_id == primary],
            reason_code="flow5_worker_unavailable", max_native_invocations=0, max_native_operating_points=0,
        ))
    gaps = [{"case_id": row["case_id"], "reason_code": row["reason_code"]} for row in cases if row.get("reason_code")]
    native_budget = sum(row["max_native_invocations"] for row in cases if row["category"] != "vsm")
    bounds = dict(logical_cases=len(cases), native_processes_started=native_budget,
                  max_native_operating_points=native_budget+13, vsm_native_invocations=104,
                  vsm_method_retries=13, native_retries_started=0, flow5_selections=0,
                  task_dispatches=len(cases)-len(gaps))
    counts = dict(logical_cases=len(roster), diagnostics=len(cases)-len(roster),
                  estimate_only=0, declared_gaps=len(gaps), aliases=0)
    preview = dict(engine="fw-successor-routine-v1", configuration="stock-direct-v1", revision=mission["revision"],
                   cases=cases, aliases={}, work_bounds=bounds, gaps=gaps, counts=counts,
                   installation=mission["installation"], reference=mission["reference"])
    preview["plan_fingerprint"] = sha256(json.dumps(
        {"mission": mission, "preview": preview}, sort_keys=True, allow_nan=False,
    ).encode()).hexdigest()
    return dict(mission=mission, roster=roster, preview=preview)


def test_independent_b19_public_source_accounts_for_core_and_roll(expectation):
    observed = simulated_public_surfaces(expectation)
    report = audit_binding(expectation, observed)
    assert report["findings"] == []
    assert report["core_cases"] == 147
    assert report["grid_stations"] == 9
    assert report["expected_by_phase"]["roll"] == 48


@pytest.mark.parametrize(("fault", "expected"), (
    ("shared wrong sign", "helix target"),
    ("shared stale thrust", "installation thrust_axis"),
    ("preview-only stale speed", "preview condition"),
    ("missing roster row", "roster case inventory"),
    ("duplicate preview row", "duplicate roster or preview case"),
    ("shared wrong cg", "cg_xyz_m"),
    ("unsupported diagnostic dispatch", "flow5 cruise gap dispatch allowance"),
    ("false alias", "invalid exact-work alias"),
))
def test_disposable_evidence_does_not_supply_its_own_expected_answer(expectation, fault, expected):
    observed = simulated_public_surfaces(expectation)
    roster, preview = observed["roster"], observed["preview"]
    if fault == "shared wrong sign":
        roll = next(row for row in roster if row["phase"] == "roll")
        planned = next(row for row in preview["cases"] if row["case_id"] == roll["id"])
        for row in (roll, planned):
            row["condition"]["signed_helix_target"] *= -1
    elif fault == "shared stale thrust":
        observed["mission"]["installation"]["motor"]["thrust_axis_xyz"] = [1, 0, 0]
    elif fault == "preview-only stale speed":
        next(row for row in preview["cases"] if row["category"] == "cruise")["condition"]["speed_m_s"] = 13
    elif fault == "missing roster row":
        roster.pop()
    elif fault == "duplicate preview row":
        preview["cases"].append(preview["cases"][0])
    elif fault == "shared wrong cg":
        cruise = next(row for row in roster if row["phase"] == "cruise")
        planned = next(row for row in preview["cases"] if row["case_id"] == cruise["id"])
        for row in (cruise, planned):
            row["condition"]["cg_xyz_m"] = (1, 2, 3)
    elif fault == "unsupported diagnostic dispatch":
        next(row for row in preview["cases"] if row["case_id"] == "flow5.cruise")["max_native_invocations"] = 1
    else:
        case = next(row for row in preview["cases"] if row["category"] == "grid")
        case["alias_of"] = next(row["case_id"] for row in preview["cases"] if row["category"] == "static")
        case["max_native_invocations"] = 0
        case["depends_on"] = [case["alias_of"]]
        preview["aliases"] = {case["case_id"]: case["alias_of"]}
    assert any(expected in finding for finding in audit_binding(expectation, observed)["findings"])


@pytest.mark.parametrize(("fault", "finding"), (
    ("reference", "independent reference"),
    ("duplicate prerequisite", "preview dependency count"),
    ("foreign prerequisite", "preview dependency binding"),
    ("operating cap", "preview work bound max_native_operating_points"),
    ("disc axis", "installation nominal disc axis"),
    ("disc clearance", "installation final CAD cutout state"),
    ("atmosphere", "atmosphere density_kg_m3"),
    ("roll pitch label", "signed pitch setting"),
    ("gap ledger", "preview case gap ledger count"),
))
def test_consistently_rehashed_fault_is_rejected(expectation, fault, finding):
    observed = simulated_public_surfaces(expectation)
    mission, preview = observed["mission"], observed["preview"]
    case, logical = next(
        (case, row) for row in observed["roster"] if row["phase"] == "roll"
        for case in preview["cases"] if case["case_id"] == row["id"]
    )
    if fault == "reference":
        mission["reference"].update(area_m2=100, moment_reference="origin")
    elif fault == "duplicate prerequisite":
        case["depends_on"].append(case["depends_on"][0])
    elif fault == "foreign prerequisite":
        case["depends_on"].append("unbound.prerequisite")
    elif fault == "operating cap":
        preview["work_bounds"]["max_native_operating_points"] = 0
    elif fault == "disc axis":
        mission["installation"]["propeller_disc"]["axis_xyz"] = [0, 0, 1]
    elif fault == "disc clearance":
        mission["installation"]["cutout"]["state"] = "resolved_without_cad"
    elif fault == "atmosphere":
        for row in (case, logical):
            row["condition"]["atmosphere"]["density_kg_m3"] = 1.9
    elif fault == "roll pitch label":
        for row in (case, logical):
            row["condition"]["pitch_setting"] = "nominal" if row["condition"]["pitch_setting"] != "nominal" else "low"
    else:
        preview["gaps"].append(preview["gaps"][0])
    preview.pop("plan_fingerprint")
    preview["plan_fingerprint"] = sha256(json.dumps(
        dict(mission=mission, preview=preview), sort_keys=True, allow_nan=False,
    ).encode()).hexdigest()
    issues = audit_binding(expectation, observed)["findings"]
    assert any(finding in issue for issue in issues)
    assert "preview plan fingerprint" not in issues
