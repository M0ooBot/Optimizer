"""Routine snapshot publication checks with synthetic, checksum-bound native artifacts."""

from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path

import pytest

from planeopt.fw_results import inspect_saved
from planeopt.fw_results_adapters import saved_fingerprint
from planeopt.fw_results_observation import observation_summary
from planeopt.fw_successor_routine_store import _flow_files, save_routine_run
from planeopt.fw_successor_runtime_evidence import put_evidence
from planeopt.fw_successor_store import EvidenceError


@pytest.mark.parametrize("grid_first", [False, True])
def test_routine_raw_signed_observations_bound_separately_from_trim(tmp_path, grid_first):
    from planeopt.fw_successor_mission import build_roster, merge_mission_batches
    from test_fw_successor_derivatives import CASE, FIXTURE, Model, run

    design, scratch, snapshot = (tmp_path / name for name in ("design", "scratch", "snapshot"))
    design.mkdir()
    (scratch / "objects").mkdir(parents=True)
    snapshot.mkdir()
    mission = json.loads(FIXTURE.read_text(encoding="utf8"))
    row = next(row for row in build_roster(mission) if row["id"] == CASE)
    row["condition"]["native_reference_xyz_m"] = [.25, 0., 0.]
    grid = dict(row, id="grid", phase="grid")
    roster = [grid, row] if grid_first else [row]
    evidence, batches = {}, []

    class Capture(Model):
        def _state(self, condition, *args):
            state = super()._state(condition, *args)
            raw = put_evidence(scratch, f"{case_id} state {self.calls}".encode())
            state["avl"]["source_sha256"] = {"body.txt": raw["sha256"]}
            attempts[str(self.calls)] = dict(native={"body.txt": raw}, states=[put_evidence(scratch, state)])
            return state

    for case in roster:
        # Worker-local state IDs start at 1, including the grid and the cruise baseline.
        case_id, attempts = case["id"], {}
        batch = run(mission, Capture(), case_id, roster=roster, routine=True,
                    prior=batches[0] if batches else None)
        dense = batch["records"][case_id]
        descriptor = None if dense["shared_from"] else put_evidence(scratch, dense)
        evidence[case_id] = dict(case=descriptor, attempts=attempts)
        batches.append(observation_summary(batch))
    merged = merge_mission_batches(mission, batches, roster=roster, routine=True)
    run_id = "fw_routine-signed"
    saved = save_routine_run(
        design, dict(run_id=run_id, revision="r1", status="completed", timing={}, cases=[]),
        snapshot=snapshot, scratch=scratch, check=lambda: None, commit=lambda rename: rename(),
        runtime=dict(mission=merged, evidence=evidence),
    )

    def read(number):
        raw = inspect_saved(design, run_id, "get_raw_solver_output", case_id=CASE, artifact_id=f"{number}:body.txt")
        return b64decode(raw["data"])

    signs = merged["records"][CASE]["profile_derivatives"]
    for sample in [signs["baseline"], *signs["signs"].values()]:
        number = sample["state_id"]
        assert read(number) == f"{CASE} state {number}".encode()

    index = Path(saved["result"])
    record = json.loads(index.read_text(encoding="utf8"))
    book = record["evidence_index"][CASE]["attempts"]
    plus, minus = (str(signs["signs"][name]["state_id"]) for name in ("r+", "r-"))
    for key in ("W6", "W12"):
        assert record["mission_result"]["records"][CASE]["checks"][key]["profile_derivatives_sha256"]
    index.write_text(json.dumps(record | {"mission_result": record["mission_result"] | {"identity": None}}),
                     encoding="utf8")
    with pytest.raises(EvidenceError, match="cruise trim and checks"):
        read(plus)
    book[plus] = book[minus]
    index.write_text(json.dumps(record), encoding="utf8")
    with pytest.raises(EvidenceError, match="captured AVL state"):
        read(plus)


def test_child_copies_only_the_unchanged_flow5_phase(tmp_path):
    parent, scratch, stage = (tmp_path / name for name in ("parent", "scratch", "stage"))
    comparisons = {}
    for phase, data in (("cruise", b"cruise"), ("climb", b"climb")):
        file = parent / "flow5" / phase / "direct/native.bin"
        file.parent.mkdir(parents=True)
        file.write_bytes(data)
        comparisons[phase] = {"status": "compared", "artifacts": {"direct/native.bin": sha256(data).hexdigest()}}
    previous = {"comparisons": comparisons}
    current = {"comparisons": {"cruise": comparisons["cruise"]}}
    _flow_files(stage, scratch, current, parent, previous)
    assert (stage / "flow5/cruise/direct/native.bin").read_bytes() == b"cruise"
    assert not (stage / "flow5/climb").exists()
    (parent / "flow5/cruise/direct/native.bin").write_bytes(b"replaced")
    with pytest.raises(EvidenceError, match="differs"):
        _flow_files(stage, scratch, current, parent, previous)


@pytest.mark.parametrize("parsed", [True, False])
def test_routine_roll_raw_is_bound_to_state_or_trace(tmp_path, parsed):
    design, scratch, snapshot = (tmp_path / name for name in ("design", "scratch", "snapshot"))
    design.mkdir()
    (scratch / "objects").mkdir(parents=True)
    snapshot.mkdir()
    case_id = "roll.plus"
    data = b"native AVL roll result\n"
    native = {name: put_evidence(scratch, payload) for name, payload in
              {"body.txt": data, "airplane.avl": b"mesh\n", "commands.txt": b"deck\n"}.items()}
    condition = {"power_mode": "off", "speed_m_s": 10.}
    state = dict(state_id=1, thrust_n=0., alpha_deg=2., elevator_deg=3., condition=condition,
                 avl={"source_sha256": {key: item["sha256"] for key, item in native.items()}})
    summary = {"status": "supported", "attempts": [state]} if parsed else {"status": "unresolved"}
    dense = dict(id=case_id, phase="roll", mode="roll", execution="dispatched", state=summary,
                 condition=condition, counts={"operating_points": 1}, observation_hashes={
                     "full": saved_fingerprint(summary), "summary": saved_fingerprint(observation_summary(summary)),
                 })
    attempt = {"native": native, "states": [put_evidence(scratch, state)] if parsed else []}
    native_start = {
        "event": "native_started", "attempt_id": "1", "case_id": case_id, "method": "avl",
        "lattice_sha256": native["airplane.avl"]["sha256"], "command_sha256": native["commands.txt"]["sha256"],
    }
    run_id = "fw_routine-roll"
    saved = save_routine_run(
        design, {"run_id": run_id, "revision": "r1", "status": "completed", "timing": {},
                  "cases": [{"case_id": "flow5.cruise", "support": "excluded", "condition": {},
                            "reason_code": "flow5_geometry_unqualified", "reason": "No matching translation"}],
                 "warnings": [{"id": "final_cad_clearance_pending", "severity": "warning",
                               "requirement": "CAD-clearance", "source_ids": [case_id]}]},
        snapshot=snapshot, scratch=scratch, check=lambda: None, commit=lambda rename: rename(),
        runtime={"mission": {"records": {case_id: dense}}, "evidence": {
            case_id: {"case": put_evidence(scratch, dense), "attempts": {"1": attempt}},
        }, "trace": {"native_and_observations": [native_start, {"event": "native_finished", "attempt_id": "1"}]}},
    )
    view = inspect_saved(design, run_id, "list_results")
    assert any(warning["warning"] == "final_cad_clearance_pending" and warning["criterion"] == "CAD-clearance"
               for warning in view["warnings"])
    diagnostic = inspect_saved(design, run_id, "get_operating_point", case_id="flow5.cruise")
    assert diagnostic["case"]["status"] == "excluded"
    assert diagnostic["case"]["reason_code"] == "flow5_geometry_unqualified"
    assert not diagnostic["evidence_ids"]
    raw = inspect_saved(design, run_id, "get_raw_solver_output", case_id=case_id, artifact_id="1:body.txt")
    assert b64decode(raw["data"]) == data
    assert raw["verification"] == ("on_read" if parsed else "deck_trace_only")
    if not parsed:
        (Path(saved["result"]).parent / "scheduler.json").write_text("{}")
        with pytest.raises(EvidenceError, match="unbound"):
            inspect_saved(design, run_id, "get_raw_solver_output", case_id=case_id, artifact_id="1:body.txt")


@pytest.mark.parametrize("stale", [False, True])
def test_routine_logical_flow5_links_and_top_level_diagnostic_warnings(tmp_path, monkeypatch, stale):
    from planeopt import fw_results
    from planeopt.fw_successor_routine_report import public_record
    from planeopt.mvp_screen_service import screen_record
    from test_fw_successor_store import _strip

    design, scratch, snapshot = (tmp_path / name for name in ("design", "scratch", "snapshot"))
    design.mkdir()
    (scratch / "objects").mkdir(parents=True)
    snapshot.mkdir()
    primary, logical = "warm.cruise.level", "flow5.cruise"
    projected_id = f"{primary}:{logical}.projected_strips"
    native_id = f"{primary}:native-strips"
    state = dict(status="supported", state_id=7, loads=dict(support="direct", strips=[_strip(1)]))
    state_hash = saved_fingerprint(state)
    condition = dict(day="warm", mass_case="expected", placement="forward", speed_m_s=12.)
    dense = dict(id=primary, phase="cruise", mode="level", execution="dispatched", state=state,
                 condition=condition, checks={}, observation_hashes={
                     "full": state_hash, "summary": saved_fingerprint(observation_summary(state)),
                 })
    identity_data = {"run_id": "synthetic-mission"}
    identity = saved_fingerprint(identity_data)
    state_id = state["state_id"]
    selected = dict(case_id=primary, state_id=state_id)
    comparison = dict(
        case_id=primary, status="compared", pitch_discrepancy=True, hypothetical_pitch_residual_nm=-.2,
        axial_tolerance_crossed=True, axial_residual_with_flow5_n=-.1,
        binding=dict(selected, state_sha256="0" * 64 if stale else state_hash),
        distribution=dict(columns=["left_m", "right_m", "lift_n", "induced_drag_n"],
                          projected_strips=[[-.5, .5, 1., .1]]),
    )
    flow = dict(schema="fw-successor-flow5-v1", mission_identity=identity, enabled=True,
                selection=dict(cruise=dict(selected=selected, status="selected", metric="power_w", ties=[],
                                          coverage="complete", considered_cases=[primary],
                                          eligible=[dict(case_id=primary)])), comparisons=dict(cruise=comparison))
    stability = {criterion: dict(assessment=assessment, governing=dict(case_id=primary, quantity=quantity,
                                                                         worst_margin=margin),
                                 counts={}, by_day={}, evidence_level="cruise stability model result")
                 for criterion, assessment, quantity, margin in (("W6", "fail", "Cn_beta", -.02),
                                                               ("W12", "marginal", "Dutch roll damping", -.03))}
    run_id = "fw_routine-flow5"
    saved = save_routine_run(
        design, dict(run_id=run_id, revision="r1", status="completed", timing={},
                     mission=dict(requirement_ids=dict(lateral_directional="W6", lateral_modes="handling")),
                     cases=[dict(case_id=primary, support="direct"), dict(case_id=logical, support="direct")],
                     warnings=[dict(id="final_cad_clearance_pending", source_ids=["geometry"])]),
        snapshot=snapshot, scratch=scratch, check=lambda: None, commit=lambda rename: rename(),
        runtime=dict(mission=dict(records={primary: observation_summary(dense)}, identity=identity,
                                  identity_data=identity_data, report=dict(cruise_stability=stability)),
                     evidence={primary: dict(case=put_evidence(scratch, dense))}, flow5=flow),
    )
    path = Path(saved["result"])
    before = path.read_bytes()
    public = public_record(saved)
    assert public["warnings"] == screen_record(design, run_id)["warnings"]
    warnings = {warning["id"]: warning for warning in public["warnings"]}
    assert warnings["W6-fail"]["source_ids"] == warnings["handling-marginal"]["source_ids"] == [primary]
    assert warnings["handling-marginal"]["criterion"] == "W12"
    assert warnings["handling-marginal"]["severity"] == "high"
    point = inspect_saved(design, run_id, "get_operating_point", case_id=logical)
    if stale:
        assert not any(key.startswith("flow5_") for key in warnings)
        assert point["case"]["status"] == "unavailable" and point["gaps"]
        assert not point["evidence_ids"] and "selected_case_id" not in point["case"]
        with pytest.raises(EvidenceError, match="Unknown or ambiguous evidence_id"):
            inspect_saved(design, run_id, "get_spanwise_data", case_id=logical, evidence_id=projected_id)
    else:
        for key, units in (("flow5_pitch_discrepancy.cruise", "N m"), ("flow5_axial_tolerance_crossed.cruise", "N")):
            assert warnings[key]["source_ids"] == [primary] and warnings[key]["diagnostic_case_id"] == logical
            assert warnings[key]["severity"] == "high" and warnings[key]["units"] == units
            assert warnings[key]["diagnostic_only"] and warnings[key]["evidence_links"]["Comparison evidence"]
        assert point["case"]["status"] == "compared" and point["case"]["selected_case_id"] == primary
        assert point["evidence_ids"] == point["case"]["diagnostic"]["evidence_ids"] == [projected_id]
        assert point["case"]["evidence_refs"] == [dict(case_id=primary, evidence_id=projected_id, plot_id=projected_id)]
        logical_warnings = inspect_saved(design, run_id, "list_results", case_id=logical, section="warnings")
        assert all(warning["plot_ids"] == [projected_id] for warning in logical_warnings["warnings"])
        inventory = inspect_saved(design, run_id, "list_results", case_id=logical,
                                  quantity="flow5 projected strip loads")
        assert {row["case_id"] for row in inventory["cases"]} == {logical}
        assert [row["evidence_id"] for row in inventory["series"]] == [projected_id]
        owner = inspect_saved(design, run_id, "get_operating_point", case_id=primary)
        assert {native_id, projected_id} <= set(owner["evidence_ids"])
        data = inspect_saved(design, run_id, "get_spanwise_data", case_id=logical, evidence_id=projected_id)
        assert data["case_id"] == primary and data["rows"][0]["lift_per_span_n_m"] == 1.
        monkeypatch.setattr(fw_results, "_render", lambda *_: "test image")
        plot = inspect_saved(design, run_id, "get_plot", case_id=logical, plot_id=projected_id)
        assert plot["case_id"] == primary and plot["rows_plotted"] == 1
        with pytest.raises(EvidenceError, match="does not belong"):
            inspect_saved(design, run_id, "get_spanwise_data", case_id=logical, evidence_id=native_id)
    assert path.read_bytes() == before
