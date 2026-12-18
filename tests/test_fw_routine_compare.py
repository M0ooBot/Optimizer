"""Installed comparison through the routine store and saved evidence readers."""

from hashlib import sha256
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from planeopt.cli import app
from planeopt.fw_results import inspect_saved
from planeopt.fw_results_observation import observation_summary
from planeopt.fw_routine_compare import compare_saved_routines
from planeopt.fw_successor_mission import fingerprint
from planeopt.fw_successor_routine_bindings import ENGINE
from planeopt.fw_successor_routine_store import save_routine_run
from planeopt.fw_successor_runtime_evidence import put_evidence
from planeopt.fw_successor_store import EvidenceError


BASELINE = "fw_routine-parent"
EDITED = "fw_routine-edit"
CASE = "warm.cruise.forward.level"
ROLL = "warm.launch.initial.level.roll.plus.high"


def _condition(edited, *, phase="cruise", mode="level", role=None, speed=12.):
    day = "relabelled" if edited else "warm"
    return dict(phase=phase, role=role or phase, power_mode=mode, placement="forward", mass_case="expected",
                speed_m_s=speed, day=day, mass_kg=.72 if edited else .73, cg_xyz_m=[.15, 0, .01],
                battery_x_m=.2, battery_xyz_m=[.2, 0, 0], reference={"coordinates": "geometry: x aft, y right, z up"},
                atmosphere=dict(day=day, pressure_pa=100200, temperature_k=294, density_kg_m3=1.18,
                                dynamic_viscosity_pa_s=1.8e-5))


def _trim(edited):
    strips = []
    for number, (lo, hi, lift) in enumerate(((-.5, -.3, 1 if edited else 2), (-.3, 0, 3 if edited else 2),
                                             (0, .3, 3 if edited else 2), (.3, .5, 1 if edited else 2)), 1):
        strips.append(dict(strip_id=number, surface="wing", edge_start_xyz_m=[0, lo, 0],
                           edge_end_xyz_m=[0, hi, 0], force_wind_n=[0, 0, -lift]))
    aero = dict(speed_ms=12., fins=False)
    propulsion = dict(mode="level", thrust_n=1., thrust_body_n=[1., 0., 0.])
    power = 19. if edited else 18.
    return dict(status="supported", elevator_deg=9. if edited else 8., electrical_power_w=power,
                **propulsion, installed_propulsion=dict(propulsion, electrical_power_w=power,
                                                        electrical_equilibrium_supported=True), aerodynamic_input=aero,
                avl=dict(mesh={"surfaces": [{"name": "wing"}]}),
                loads=dict(support="direct", condition=aero, closure=dict(wind_strip_residual_n=[0, 0, 0], tolerance_n=.001),
                           axes=dict(wind=["along velocity", "right at zero sideslip", "down normal to velocity"],
                                     geometry=["aft", "right", "up"]), state={},
                           totals=dict(lift_n=8, coefficients=dict(CLtot=.5, Beta=0)), strips=strips))


def _save(folder, run_id, *, edited=False, status="completed", parent=None, config_id="stock-direct-v2"):
    design = folder / "aircraft"
    design.mkdir(parents=True)
    scratch, snapshot = folder / "scratch", folder / "inputs"
    (scratch / "objects").mkdir(parents=True)
    snapshot.mkdir()
    config = dict(id=config_id, fingerprint="a" * 64)
    revision = "r2" if edited else "r1"
    mission = dict(revision=revision, installation={"W9": "open"})
    plan_cases, records, evidence = [], {}, {}

    def add(case_id, phase, mode, condition, state, checks=None):
        planned = dict(case_id=case_id, category=phase, mode=mode, condition=condition)
        dense = dict(id=case_id, phase=phase, mode=mode, condition=condition, execution="dispatched", state=state,
                     checks=checks or {}, observation_hashes={
                         "full": fingerprint(state), "summary": fingerprint(observation_summary(state)),
                     })
        records[case_id] = observation_summary(dense)
        evidence[case_id] = {"case": put_evidence(scratch, dense)}
        plan_cases.append(planned)

    add(CASE, "cruise", "level", _condition(edited), _trim(edited))
    add("warm.grid.station.off", "grid", "off", _condition(edited, phase="grid", mode="off"),
        {"status": "supported", "elevator_deg": 3})
    condition = _condition(edited, phase="launch", role="initial", mode="off", speed=8.)
    condition.update(parent_power_mode="level", pitch_setting="high", pitch_offset_deg=2., signed_helix_target=.03)
    state = dict(status="supported", assessment="fail", parent_supported=True, sign=1, helix=.03, band_offset_deg=2.,
                 available_roll_range_deg=[1, 0] if edited else [0, 1], travel_margin_deg=-1 if edited else -.5)
    if not edited:
        state["endpoint_residuals"] = [.1, .2]
    add(ROLL, "roll", "roll", condition, state)
    condition = _condition(edited, phase="launch", role="initial", speed=8.)
    add("warm.launch.initial.level", "launch", "level", condition,
        dict(status="unresolved", **({} if edited else {"elevator_deg": 13})),
        {} if edited else {"W3": {"assessment": "fail", "conditional": True}})
    plan_cases.append(dict(case_id="geometry", category="geometry", condition={"model": "uncut"}))
    bounds = dict(logical_cases=len(plan_cases))
    plan = dict(configuration=config, mission_sha256=fingerprint(mission), cases=plan_cases, work_bounds=bounds)
    hashes = {"catalog": "b" * 64}
    bindings = dict(configuration=config, revision=revision, mission_sha256=plan["mission_sha256"],
                    model_sha256="c" * 64, input_hashes=hashes)
    record = dict(engine=ENGINE, configuration=config, run_id=run_id, revision=revision, mission=mission,
                  parent_run_id=parent, status=status, plan_fingerprint=fingerprint(plan), plan_fingerprint_input=plan,
                  bindings=bindings, input_hashes=hashes, cases=[dict(row, support="direct") for row in plan_cases],
                  work=dict(bounds=bounds, actual={"logical_cases_accounted": len(plan_cases)}), timing={},
                  warnings=[dict(id="installation_open", source_ids=["geometry"])])
    saved = save_routine_run(design, record, snapshot=snapshot, scratch=scratch, check=lambda: None,
                             commit=lambda rename: rename(), runtime=dict(mission=dict(records=records), evidence=evidence))
    return design, saved


def _paired(report, key):
    return next(row for row in report["matched"] if row["baseline"]["case_id"] == key)


def test_compare_cli_matches_physics_and_preserves_metric_bases(tmp_path):
    design, baseline = _save(tmp_path / "parent", BASELINE)
    edited_design, edited = _save(tmp_path / "edit", EDITED, edited=True)
    result = CliRunner().invoke(app, ["fw-compare", str(design), BASELINE, EDITED, "--edited-design", str(edited_design)])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["matched_count"] == 3
    for arm, saved in (("baseline", baseline), ("edited", edited)):
        assert report[arm]["run"]["revision"] == saved["revision"]
        assert report[arm]["result_sha256"] == sha256(Path(saved["result"]).read_bytes()).hexdigest()
        assert report[arm]["warnings"][0]["warning"] == "installation_open"
        unmatched = {row["case"]["category"]: row for row in report["unmatched"][arm]}
        grid, geometry = unmatched["grid"], unmatched["geometry"]
        assert grid["other_role_candidates"][0]["changed_fields"] == ["mass_kg"]
        assert geometry["reason"] == "non_operating_case"
    cruise = _paired(report, CASE)
    for arm, root, run in (("baseline", design, BASELINE), ("edited", edited_design, EDITED)):
        saved = inspect_saved(root, run, "get_operating_point", case_id=CASE)
        point = saved["case"]["point"]["state"]
        assert cruise[arm]["evidence_ids"] == saved["evidence_ids"]
        assert cruise["metrics"]["pitch_trim_deg"][arm]["value"] == point["elevator_deg"]
        assert cruise["metrics"]["electrical_power_w"][arm]["value"] == point["electrical_power_w"]
    assert cruise["metrics"]["pitch_trim_deg"]["delta"] == cruise["metrics"]["electrical_power_w"]["delta"] == 1
    assert cruise["load_distribution"]["outer_share"]["delta"] == pytest.approx(-25)
    roll = _paired(report, ROLL)["metrics"]["signed_roll_travel_margin_deg"]
    assert roll["baseline"]["value"] == -.5 and roll["edited"]["value"] == -1
    assert roll["status"] == "incompatible" and roll["delta"] is None
    launch = _paired(report, "warm.launch.initial.level")
    assert launch["baseline"]["checks"]["W3"]["conditional"]
    assert launch["edited"]["status"] == "unresolved"
    assert launch["metrics"]["pitch_trim_deg"]["delta"] is None


def test_compare_withholds_values_when_dense_evidence_changes(tmp_path):
    design, baseline = _save(tmp_path / "parent", BASELINE)
    edited_design, _ = _save(tmp_path / "edit", EDITED, edited=True)
    object_dir = Path(baseline["result"]).parent / "objects"
    (object_dir / baseline["evidence_index"][CASE]["case"]).write_bytes(b"{}")
    report = compare_saved_routines(design, BASELINE, EDITED, edited_design=edited_design)
    cruise = _paired(report, CASE)
    assert cruise["baseline"]["observation_verified"] is False
    assert cruise["metrics"]["pitch_trim_deg"]["baseline"]["value"] is None
    assert cruise["metrics"]["electrical_power_w"]["delta"] is None
    assert cruise["load_distribution"]["outer_share"]["delta"] is None


def test_compare_retains_checksum_bound_checks_when_dense_file_is_missing(tmp_path):
    design, baseline = _save(tmp_path / "parent", BASELINE)
    edited_design, _ = _save(tmp_path / "edit", EDITED, edited=True)
    object_dir = Path(baseline["result"]).parent / "objects"
    case_id = "warm.launch.initial.level"
    (object_dir / baseline["evidence_index"][case_id]["case"]).unlink()
    report = compare_saved_routines(design, BASELINE, EDITED, edited_design=edited_design)
    launch = _paired(report, case_id)
    assert launch["baseline"]["observation_verified"] is True
    assert launch["baseline"]["dense_binding"] == "incomplete"
    assert launch["baseline"]["checks"]["W3"]["conditional"]
    assert launch["metrics"]["pitch_trim_deg"]["delta"] is None


@pytest.mark.parametrize("options, error", [({"status": "partial"}, "complete independent"),
                                             ({"parent": BASELINE}, "complete independent"),
                                             ({"config_id": "stock-direct-v1"}, "stock-direct-v2")])
def test_compare_rejects_partial_child_and_other_configuration(tmp_path, options, error):
    design, _ = _save(tmp_path / "parent", BASELINE)
    edited_design, _ = _save(tmp_path / "edit", EDITED, edited=True, **options)
    with pytest.raises(EvidenceError, match=error):
        compare_saved_routines(design, BASELINE, EDITED, edited_design=edited_design)
