import errno
from pathlib import Path

import pytest

from planeopt.fw_successor_store import (
    EvidenceError, PAGE_ROWS, read_successor_curve, read_successor_raw, read_successor_run, save_successor_run,
)


def _strip(identifier):
    return dict(
        strip_id=identifier, surface="wing", leading_edge_xyz_m=[0, 0, 0],
        edge_start_xyz_m=[0, 0, 0], edge_end_xyz_m=[0, 1, 0],
        area_m2=1, chord_m=1, span_width_m=1, cl_local=0, cl_normal=0, cd_local=0,
        force_body_n=[0, 0, 0], force_wind_n=[0, 0, 0],
    )


def _save(tmp_path, *, check=lambda: None, capture=True):
    design = tmp_path / "test-wing"
    design.mkdir(exist_ok=True)
    inputs = tmp_path / "snapshot"
    inputs.mkdir(exist_ok=True)
    (inputs / "workbook.txt").write_text("bound input")
    record = dict(
        run_id="run-1", kind="fw_successor", revision="b19", status="inconclusive",
        evidence_capture=capture, reason_code="stop_and_save", cases=[
            dict(case_id="omission", status="unstarted", omission="stop_and_save", loads=None),
            dict(case_id="cruise", status="completed", omission=None, loads=dict(
                totals={"lift_n": 0}, strips=[_strip(i + 1) for i in range(PAGE_ROWS + 1)],
            )),
        ],
    )
    result = save_successor_run(
        design, record, inputs=inputs, artifacts={"native.txt": b"whole"} if capture else {},
        check=check, run_id="run-1",
    )
    return design, result


def test_replay_checks_only_selected_page(tmp_path):
    design, saved = _save(tmp_path)
    result_path = Path(saved["result_path"])
    assert (result_path.parent / "inputs" / "workbook.txt").read_text() == "bound input"
    record = read_successor_run(design, "run-1")
    assert record["cases"][0]["omission"] == "stop_and_save"
    assert record["cases"][1]["loads"] == {"totals": {"lift_n": 0}}
    page = read_successor_curve(design, "run-1", "cruise", fields=["strip_id"])
    assert page["rows"] == [{"strip_id": i + 1} for i in range(PAGE_ROWS)]
    assert page["next_page"] == 1
    page = read_successor_curve(design, "run-1", "cruise", page=1)
    assert page["rows"] == [_strip(PAGE_ROWS + 1)]
    assert page["next_page"] is None
    first_page = record["cases"][1]["curves"][0]["pages"][0]
    (result_path.parent / "objects" / first_page["sha256"]).write_bytes(b"bad page")
    with pytest.raises(EvidenceError, match="integrity"):
        read_successor_curve(design, "run-1", "cruise")
    assert read_successor_curve(design, "run-1", "cruise", page=1)["rows"] == [_strip(PAGE_ROWS + 1)]
    assert read_successor_raw(design, "run-1", "cruise", "native.txt", offset=1, length=3)["data"] == b"hol"
    with pytest.raises(EvidenceError, match="Unknown"):
        read_successor_raw(design, "run-1", "omission", "native.txt")
    with pytest.raises(EvidenceError, match="Invalid"):
        read_successor_run(design, "../run-1")
    with pytest.raises(FileExistsError):
        _save(tmp_path)


def test_failed_final_check_does_not_publish(tmp_path):
    def stale():
        raise ValueError("stale revision")

    with pytest.raises(ValueError, match="stale revision"):
        _save(tmp_path, check=stale)
    assert not list((tmp_path / "test-wing" / "runs").iterdir())


def test_disk_exhaustion_does_not_publish(tmp_path, monkeypatch):
    write_bytes = Path.write_bytes

    def writes(path, data):
        if path.parent.name == "objects":
            raise OSError(errno.ENOSPC, "simulated disk full")
        return write_bytes(path, data)

    monkeypatch.setattr(Path, "write_bytes", writes)
    with pytest.raises(OSError) as error:
        _save(tmp_path)
    assert error.value.errno == errno.ENOSPC
    assert not list((tmp_path / "test-wing" / "runs").iterdir())


def test_capture_control_has_no_paged_evidence(tmp_path):
    design, record = _save(tmp_path, capture=False)
    assert not record["raw_artifacts"]
    assert "curves" not in record["cases"][1]
    assert not list((design / "runs" / "run-1" / "objects").iterdir())
