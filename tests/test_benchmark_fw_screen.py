from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from planeopt.mvp_candidate import read_candidate
from planeopt.mvp_fw_cg import station_grid
from planeopt.mvp_fw_study import installed_cg_at
from planeopt.mvp_inputs import flying_wing_mass_elements
from tools.benchmark_fw_screen import CHECKS, b06_audit, b06_failures, benchmark_completion, report_parity, station_parity
from tools.build_fw_screen_light_fixture import REVISION, add_light_bindings


def paired_records(high=.1505):
    provenance = dict(model_sha256="model", solver_versions={"avl": "3.52"},
                      model_settings={"stall": "stock"}, avl_executable_sha256="a" * 64,
                      avl_execution={"mode": "stock"})
    bound = dict(input_hashes={"workbook.xlsx": "workbook"}, provenance=provenance)
    warm = dict(temperature_k=295.)
    cases = ("forward", "aft")
    evaluation = {**bound, "flight_evidence": {"warm": {}, "cold": {}}, "primary_measure": {"expected": 8.},
                  "comparison_conditions": {"atmospheres": {"design_day": {"temperature_k": 280.}, "warm_day": warm}}}
    tracks = {}
    low = .15
    for level, mass, y in (("low", .7, .002), ("expected", .8, .001), ("high", .9, -.001)):
        tracks[level] = [dict(case=case, mass_kg=mass, cg_xyz_m=[x, y + offset, .002 + offset])
                         for case, x, offset in zip(cases, (low, high), (0., .001), strict=True)]
    positions = station_grid(low, high)
    domain = dict(root_le_x_m=0., root_chord_mm=360., mass_tracks=tracks,
                  common_pack_mm=[1000 * low, 1000 * high], installed_overlap_mm=[1000 * low, 1000 * high])
    evaluation["recommended_cg"] = dict(
        root_chord_domain_mm=[0., 360.], common_pack_domain_mm=domain["common_pack_mm"],
        pack_cg_domain={level: dict(pack_case_cg_mm={row["case"]: row["cg_xyz_m"][0] * 1000 for row in track})
                        for level, track in tracks.items()},
    )
    evaluation["mass_cases"] = {row["case"]: dict(mass_kg=row["mass_kg"], cg_xyz_m=row["cg_xyz_m"])
                                for row in tracks["expected"]}
    checks = {name: dict(status="pass", evidence_resolved=True, margin=.1, reason="Within limit") for name in CHECKS}
    grid, capture = [], []
    for index, x in enumerate(positions):
        masses = {level: installed_cg_at(x, [SimpleNamespace(**point) for point in track])
                  for level, track in tracks.items()}
        states = []
        for day in ("warm", "cold"):
            for phase, aliases, speed in (("launch", cases[:1], 10.), ("cruise", cases, 12.), ("fast", cases[-1:], 18.)):
                for power in ("off", "on"):
                    for level, (mass, cg) in masses.items():
                        rows = deepcopy(checks)
                        if phase == "launch":
                            rows["helix_angle"] = dict(status="pass", evidence_resolved=True, margin=.2)
                        sample = dict(valid=True, deflection_deg=2., speed_ms=speed, mass_kg=mass,
                                      cg_xyz_m=list(cg), static_margin=.1)
                        states.append(dict(key=[day, phase, speed, mass, list(cg), power],
                                           aliases=[(case, level) for case in aliases], sample=sample,
                                           rows=rows, error=None, omission=None))
        capture.append(dict(grid_index=index, cg_x_m=x, states=states))
        mass, cg = masses["expected"]
        grid.append(dict(grid_index=index, station_mm=1000 * x, cg_xyz_m=list(cg), mass_level="expected",
                         mass_kg=mass, day="warm", phase="cruise", power="off", speed_ms=12., workbook_aliases=cases,
                         work="completed", omission=None, error=None, sample=deepcopy(shared(capture[index:])["sample"]),
                         raw_checks=deepcopy(checks), raw_outcome="survivor", admissible=True))
    proposal = {key: grid[0][key] for key in ("grid_index", "station_mm", "cg_xyz_m", "mass_kg")}
    screen = {**bound, "grid": grid, "proposed_station": proposal, "status": "candidate", "installed_domain": domain,
              "grid_counts": dict(planned=len(grid), completed=len(grid), skipped=0, interrupted=0, unstarted=0),
              "stall_guard": dict(state="valid", atmosphere=warm, stall_speed_ms=8., cruise_speed_ms=12.)}
    return screen, evaluation, capture


def shared(capture):
    return next(row for row in capture[0]["states"] if row["key"][:4] == ["warm", "cruise", 12., .8]
                and row["key"][-1] == "off")


def test_parity_compares_tolerant_numbers_on_exact_states_and_counts_full_pass():
    screen, evaluation, capture = paired_records()
    shared(capture)["sample"]["deflection_deg"] += 1e-9
    report = station_parity(screen, evaluation, capture)
    assert report["guarded_matches"] == 3
    assert report["full_pass"] == [0, 1, 2]
    assert report["top_choice_full_outcome"] == "pass"
    assert report["false_discards"] == report["screen_unresolved"] == []

    screen["grid"][0]["raw_outcome"] = "blocked"
    assert station_parity(screen, evaluation, capture)["false_discards"] == [0]


@pytest.mark.parametrize("field", ("status", "reason", "evidence_resolved", "margin"))
def test_parity_detects_raw_check_discrepancies(field):
    screen, evaluation, capture = paired_records()
    shared(capture)["rows"][CHECKS[0]][field] = .2 if field == "margin" else "different"
    station = station_parity(screen, evaluation, capture)["stations"][0]
    assert station["parity"] == "mismatch"
    assert any(field in change for change in station["differences"])


def test_parity_detects_alias_order_and_marks_a_missing_xyz_unverified():
    screen, evaluation, capture = paired_records()
    state = shared(capture)
    state["aliases"].reverse()
    station = station_parity(screen, evaluation, capture)["stations"][0]
    assert station["parity"] == "mismatch"
    assert any("aliases" in change for change in station["differences"])
    state["key"][4][1] += 1e-14
    station = station_parity(screen, evaluation, capture)["stations"][0]
    assert station["parity"] == "unverified"


def test_unchecked_evidence_is_diagnostic_and_different_binary_refuses_comparison():
    screen, evaluation, capture = paired_records()
    screen["stall_guard"].update(state="unchecked", stall_speed_ms=None)
    screen["proposed_station"] = None
    for row in screen["grid"]:
        row["admissible"] = False
    report = station_parity(screen, evaluation, capture)
    assert report["guarded_matches"] == 0
    assert report["stations"][0]["parity"] == "diagnostic"
    evaluation["provenance"] = dict(evaluation["provenance"], avl_executable_sha256="b" * 64)
    report = station_parity(screen, evaluation, capture)
    assert not report["bindings_match"]
    assert report["stations"][0]["parity"] == "unverified"


def test_passing_subset_can_send_an_extra_candidate_to_verification(tmp_path):
    screen, evaluation, capture = paired_records()
    launch = next(row for row in capture[0]["states"] if row["key"][1] == "launch")
    launch["rows"]["helix_angle"].update(status="fail", margin=-.2)
    report = station_parity(screen, evaluation, capture)
    assert report["guarded_matches"] == 3
    assert report["extra_verification_candidates"] == [0]
    assert report["top_choice_full_outcome"] == "blocked"
    assert report_parity(screen, evaluation, capture, tmp_path / "parity.json", "candidate") == 0


def test_incomplete_call_cannot_meet_the_timing_goal():
    record = dict(kind="development_screen", coverage_complete=False)
    result = benchmark_completion("screen_design", record, 8.)
    assert not result["work_complete"] and result["target_missed"] and not result["round_trip_over_60_seconds"]
    record["coverage_complete"] = True
    assert not benchmark_completion("screen_design", record, 8.)["target_missed"]
    assert benchmark_completion("screen_design", record, 61.)["target_missed"]
    assert benchmark_completion("screen_design", None, .1)["target_missed"]


def b06_trial(trial, guarded):
    screen, _, _ = paired_records(high=.1575)
    sequence = 3 * guarded + trial
    run_id = f"cg_screen-{sequence:032x}"
    atmosphere = screen["stall_guard"]["atmosphere"]
    guard = dict(source_run_id=run_id, request_binding=str(sequence), state="valid" if guarded else "unchecked",
                 reason_code="cruise_above_stall" if guarded else "stall_not_requested",
                 stall_speed_ms=8. if guarded else None, cruise_speed_ms=12., day="warm", mass_level="expected",
                 source_task="cg.stall.warm.expected", mass_kg=.8, atmosphere=atmosphere,
                 input_hashes=screen["input_hashes"], model_settings="stock",
                 **{key: screen["provenance"][key] for key in ("model_sha256", "solver_versions", "avl_executable_sha256")})
    scope = dict(day="warm", mass_level="expected", phase="cruise", power="off", speed_ms=12., atmosphere=atmosphere)
    stages = [dict(stage="avl_trim", calls=17, labels={})]
    if guarded:
        stages.append(dict(stage="first_section_stall", calls=1,
                           labels=dict(day="warm", variation="expected", worker_backend="spawned_processes")))
    grid = screen["grid"]
    failures = []
    for row in grid:
        row.update(raw_outcome="blocked", admissible=guarded, guard_reason_code=guard["reason_code"])
        row["sample"].update(static_margin=-.08, deflection_deg=11.)
        first = dict(static_margin=-.08, required_range=[.04, .15], model_band=.03,
                     status="fail", provisional_status="fail", evidence_resolved=True, margin=-.15, expected_margin=-.12,
                     worst_margin=-.15, best_margin=-.09)
        second = dict(deflection_deg=11., required_range_deg=[-7., 7.], model_band_deg=2.,
                      status="fail", provisional_status="fail", evidence_resolved=True, margin=-6., expected_margin=-4.,
                      worst_margin=-6., best_margin=-2.)
        row["raw_checks"] = dict(zip(CHECKS, (first, second), strict=True))
        for name, check in row["raw_checks"].items():
            failures.append(dict(grid_index=row["grid_index"], check=name, **check))
    status = "grid_blocked" if guarded else "inconclusive"
    identity = dict(kind="cg_screen", design_folder="flying-wing-1", revision="b06", status=status, run_id=run_id)
    record = {**screen, **identity}
    record.update(stall_guard=guard, tested_scope=scope, grid=grid, proposed_station_mm=None, proposed_station=None,
                  blockers=failures if guarded else [],
                  conditional=None if guarded else dict(blocked=list(range(17)), failures=failures),
                  grid_counts=dict(screen["grid_counts"], blocked=17 if guarded else 0),
                  runtime=dict(stages=stages, solver_calls={"avl_session": 17}), reason_code="b06",
                  requested=dict(check_stall=guarded), created_at=f"2026-12-13T17:00:{sequence:02d}+00:00",
                  snapshot_hashes={"workbook.xlsx": "snapshot"})
    return dict(tool="screen_candidate_cg", trial=trial, request=dict(design_folder="flying-wing-1",
                candidate_revision="b06", check_stall=guarded), wall_seconds=79. if guarded else 18.,
                reply=dict(identity, stall_guard=guard), record=record)


def test_b06_guard_accepts_backend_metadata_and_checks_the_exact_stall_roster():
    record = b06_trial(1, True)["record"]
    assert b06_failures(record, True, "a" * 64) == []
    stage = record["runtime"]["stages"][-1]
    stage["labels"]["variation"] = "high"
    assert any("fresh warm expected stall" in issue for issue in b06_failures(record, True))
    stage["labels"]["variation"] = "expected"
    stage["calls"] = 2
    assert any("fresh warm expected stall" in issue for issue in b06_failures(record, True))


def test_b06_offline_audit_requires_ordered_fresh_bound_trials():
    records = [b06_trial(trial, guarded) for guarded in (False, True) for trial in range(1, 4)]
    result = b06_audit(records, "a" * 64)
    assert result["passed"]
    assert [row["timing"]["target_missed"] for row in result["trials"]] == [False] * 3 + [True] * 3
    assert not b06_audit(records[::-1], "a" * 64)["passed"]
    assert not b06_audit(records, "b" * 64)["passed"]
    records[-1]["record"]["input_hashes"] = {"workbook.xlsx": "changed"}
    assert not b06_audit(records, "a" * 64)["passed"]
    records[-1] = deepcopy(records[-2])
    records[-1]["trial"] = 3
    assert not b06_audit(records, "a" * 64)["passed"]


@pytest.mark.parametrize("fault", ("sample", "invalid_sample", "omission", "resolved", "provisional_status",
                                    "positive_margin", "stall", "guard_binding", "row_guard", "guard_drift",
                                    "reply_stall", "cold_stall", "cold_admission"))
def test_b06_offline_audit_refuses_contradictory_guard_and_station_evidence(fault):
    records = [b06_trial(trial, guarded) for guarded in (False, True) for trial in range(1, 4)]
    trial = records[0] if fault.startswith("cold_") else records[4]
    record = trial["record"]
    row = record["grid"][0]
    if fault == "sample":
        row["sample"] = None
    elif fault == "invalid_sample":
        row["sample"]["valid"] = None
    elif fault == "omission":
        row["omission"] = "failed_to_solve"
    elif fault == "resolved":
        row["raw_checks"][CHECKS[0]]["evidence_resolved"] = False
    elif fault == "provisional_status":
        row["raw_checks"][CHECKS[0]]["provisional_status"] = "pass"
    elif fault == "positive_margin":
        row["raw_checks"][CHECKS[0]]["best_margin"] = 10.
    elif fault in {"stall", "cold_stall"}:
        record["stall_guard"]["stall_speed_ms"] = 100.
    elif fault == "guard_binding":
        record["stall_guard"]["model_sha256"] = "other-model"
    elif fault == "row_guard":
        row["guard_reason_code"] = "stall_not_requested"
    elif fault == "guard_drift":
        record["stall_guard"]["stall_speed_ms"] = 8.1
    elif fault == "reply_stall":
        trial["reply"]["stall_guard"] = dict(record["stall_guard"], stall_speed_ms=8.1)
    elif fault == "cold_admission":
        row["admissible"] = True
    refuted = b06_audit(records, "a" * 64)
    assert not refuted["passed"]
    assert refuted["trials"][records.index(trial)]["differences"]


@pytest.mark.parametrize("fault", ("empty", "truncated", "missing_reference", "unresolved_reference", "wrong_capture_x",
                                    "wrong_deep_x", "wrong_deep_y", "wrong_deep_z", "wrong_deep_mass"))
def test_parity_gate_rejects_missing_original_points_and_incompatible_full_states(tmp_path, fault):
    screen, evaluation, capture = paired_records()
    station = capture[-1]
    launch = next(row for row in station["states"] if row["key"][1] == "launch")
    if fault in {"empty", "truncated"}:
        stop = 0 if fault == "empty" else -1
        screen["grid"] = screen["grid"][:stop]
        screen["grid_counts"].update(planned=len(screen["grid"]), completed=len(screen["grid"]))
        capture = capture[:stop]
        if fault == "empty":
            screen.update(status="grid_blocked", proposed_station=None)
    elif fault == "missing_reference":
        station["states"].remove(launch)
    elif fault == "unresolved_reference":
        launch["rows"]["helix_angle"]["evidence_resolved"] = False
    elif fault == "wrong_capture_x":
        station["cg_x_m"] += .0001
    elif fault == "wrong_deep_mass":
        launch["key"][3] += .001
        launch["sample"]["mass_kg"] = launch["key"][3]
    else:
        axis = "xyz".index(fault[-1])
        launch["key"][4][axis] += .0001
        launch["sample"]["cg_xyz_m"] = launch["key"][4]
    expected = "grid_blocked" if fault == "empty" else "candidate"
    assert report_parity(screen, evaluation, capture, tmp_path / "parity.json", expected) != 0


def test_light_control_preserves_bound_sections_and_uses_traceable_fixture_mass(tmp_path):
    original = (Path(__file__).resolve().parents[1] / "tools" / "data" / "fw3-runtime" / "compact" /
                "geometry" / "fw-runtime-compact")
    source = read_candidate(original)
    paths = [tmp_path / trial / REVISION for trial in ("first", "second")]
    for target in paths:
        target.mkdir(parents=True)
        add_light_bindings(source, original, target, "a" * 64, "b" * 64)
    light = read_candidate(paths[0])
    assert light.hashes == read_candidate(paths[1]).hashes
    assert light.export_mode == "light"
    assert light.hashes["sections.json"] == source.hashes["sections.json"]
    assert light.fw_geometry.projected_span_m == source.fw_geometry.projected_span_m
    assert light.light_analysis["spar"]["screening"]["status"] == "inconclusive"
    assert "Synthetic numerical control" in light.manifest["fixture_notice"]
    _, spars = flying_wing_mass_elements(light, catalog_sha256="a" * 64, workbook_sha256="b" * 64)
    length = sum(weight for weight, _ in spars["wing_spar"])
    center = [sum(weight * xyz[i] for weight, xyz in spars["wing_spar"]) / length for i in range(3)]
    assert length == pytest.approx(1.02)
    assert center == pytest.approx([.2247601547299732, 0., .004366200560703933])
