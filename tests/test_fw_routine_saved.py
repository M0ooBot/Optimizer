"""Routine snapshot publication checks with synthetic, checksum-bound native artifacts."""

from base64 import b64decode
from hashlib import sha256
from pathlib import Path

import pytest

from planeopt.fw_results import inspect_saved
from planeopt.fw_results_adapters import saved_fingerprint
from planeopt.fw_results_observation import observation_summary
from planeopt.fw_successor_routine_store import _flow_files, save_routine_run
from planeopt.fw_successor_runtime_evidence import put_evidence
from planeopt.fw_successor_store import EvidenceError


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
