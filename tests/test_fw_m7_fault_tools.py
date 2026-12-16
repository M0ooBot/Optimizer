"""Fault-driver isolation checks without invoking MCP or numerical workers."""

import json
from types import SimpleNamespace

import pytest

from tools import fw_m7_faults as faults


def test_rejects_wing_labels_outside_the_public_fault_input(tmp_path):
    args = SimpleNamespace(designs_root=tmp_path, output=tmp_path, parent=None, legacy_run=None, m1_run=None)
    with pytest.raises(ValueError, match="defined for flying-wing-1 revision b06"):
        faults.copy_revision(args, dict(design_folder="../other", candidate_revision="b06"))
    assert not (tmp_path / "isolated").exists()


def test_fails_closed_on_symlinked_artifact(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    outsider = tmp_path / "private.txt"
    outsider.write_text("unrelated")
    try:
        (source / "link").symlink_to(outsider)
    except OSError as error:
        pytest.skip(f"Symbolic links unavailable: {error}")
    with pytest.raises(ValueError, match="leaves its declared root"):
        faults._checked_copy(source, source, tmp_path / "copy", tmp_path)
    assert not (tmp_path / "copy").exists()


@pytest.mark.parametrize("pid,ticks", [(0, None), (1, 9), (3, None), (3, -1), (3, 10)])
def test_never_signals_unsafe_or_replaced_process(tmp_path, monkeypatch, pid, ticks):
    marker = tmp_path / "owner.json"
    marker.write_text(json.dumps({"pid": pid, "start_ticks": ticks}))
    monkeypatch.setattr(faults, "_process_ticks", lambda pid: 9)
    with pytest.raises(RuntimeError, match="no longer matches"):
        faults.owned_pid(marker)


def test_cleanup_needs_actual_start_and_process_identity(monkeypatch):
    monkeypatch.setattr(faults, "_process_ticks", lambda pid: 100)
    assert not faults.no_surviving_attempt([])
    assert not faults.no_surviving_attempt([dict(event="native_started", pid=0)])
    assert not faults.no_surviving_attempt([dict(event="native_started", pid=10, start_ticks=100)])
    assert faults.no_surviving_attempt([dict(event="native_started", pid=10, start_ticks=99)])


def test_exited_native_process_still_requires_positive_observed_start_ticks(monkeypatch):
    monkeypatch.setattr(faults, "_process_ticks", lambda pid: None)
    assert not faults.no_surviving_attempt([dict(event="native_started", pid=10)])
    assert not faults.no_surviving_attempt([dict(event="native_started", pid=10, start_ticks=0)])
    assert faults.no_surviving_attempt([dict(event="native_started", pid=10, start_ticks=1)])



def test_unexpected_cli_failure_keeps_its_summary_and_propagates(tmp_path):
    import asyncio

    output = tmp_path / "fault-evidence"
    args = SimpleNamespace(output=output, request=tmp_path / "missing", parent=None,
                           legacy_run=None, m1_run=None, execute_native=False)
    with pytest.raises(FileNotFoundError):
        asyncio.run(faults.run(args))
    recorded = json.loads((output / "summary.json").read_bytes())
    assert "FileNotFoundError" in recorded["failure"]
    assert recorded["calls"] == {}
    assert recorded["original_runs_unchanged"] is None


def test_invalid_request_persists_failure_and_returns_nonzero(tmp_path):
    import asyncio

    output, request = tmp_path / "fault-evidence", tmp_path / "request.json"
    request.write_text("broken JSON")
    args = SimpleNamespace(output=output, request=request, parent=None,
                           legacy_run=None, m1_run=None, execute_native=False)
    assert asyncio.run(faults.run(args)) == 1
    assert "JSONDecodeError" in json.loads((output / "summary.json").read_bytes())["failure"]
