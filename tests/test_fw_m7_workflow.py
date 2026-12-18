from pathlib import PurePosixPath
from types import SimpleNamespace

import pytest

from tools import fw_m7_workflow as workflow


def test_b06_input_verification_uses_git_bytes_not_an_editable_intake(monkeypatch, tmp_path):
    files = [("b06.parameters.json", b"parameters"), ("catalog/part.json", b"part"),
             ("designs/flying-wing-1/intent.yaml", b"intent"), ("designs/flying-wing-1/workbook.xlsx", b"book"),
             ("designs/flying-wing-1/geometry/b06/sections.json", b"sections")]
    files = [(PurePosixPath(path), content) for path, content in files]
    monkeypatch.setattr(workflow, "b06_files", lambda git: iter(files))
    workflow.stage_b06("git", tmp_path)
    workflow.verify_staged_b06("git", tmp_path)
    changed = tmp_path / "b06.parameters.json"
    changed.write_bytes(b"edited before planning")
    (tmp_path / "intake.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        workflow.verify_staged_b06("git", tmp_path)
    changed.write_bytes(b"parameters")
    (tmp_path / "catalog/added.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="Unexpected staged B06 input"):
        workflow.verify_staged_b06("git", tmp_path)


def test_b06m7_requires_exact_saved_proposal(monkeypatch):
    args = SimpleNamespace(
        revision="b06m7", parameter="wing.washout_deg", expected=2.5, value=3.5, git="git",
        proposal_commit=workflow.PROPOSAL_COMMIT, proposal=workflow.PROPOSAL,
    )
    monkeypatch.setattr(workflow, "git_bytes", lambda git, *args: b"frozen proposal")
    assert workflow.verify_proposal(args) == b"frozen proposal"
    args.value = 4.5
    with pytest.raises(ValueError, match="exact committed B06 proposal"):
        workflow.verify_proposal(args)


def test_generic_declared_edit_preserves_untouched_parameters():
    parent = {"wing": {"washout_deg": 2.5, "span": 452}, "fin": {"height": 88}}
    edited = workflow.edit_parameters(parent, "wing.washout_deg", 2.5, 3.5)
    assert edited == {"wing": {"washout_deg": 3.5, "span": 452}, "fin": {"height": 88}}
    assert parent["wing"]["washout_deg"] == 2.5
    with pytest.raises(ValueError, match="parent declaration"):
        workflow.edit_parameters(parent, "wing.washout_deg", 2.4, 3.5)


def test_parent_audit_checks_geometry_and_profiles():
    original = {"wing": [[0., {"le_mm": [0., 0., 0.], "profile": [[1., 0.], [0., 0.]]}]]}
    assert workflow.compare_parent_sections(original, original) == {"millimetres": 0., "unitless": 0.}
    changed = {"wing": [[0., {"le_mm": [.1, 0., 0.], "profile": [[1., 0.], [0., 0.]]}]]}
    with pytest.raises(ValueError, match="archived section tolerances"):
        workflow.compare_parent_sections(original, changed)
    flat = {"wing": [[0., {"le_mm": [0., 0., 0.], "profile": [1., 0., 0., 0.]}]]}
    with pytest.raises(ValueError, match="different shapes"):
        workflow.compare_parent_sections(original, flat)
