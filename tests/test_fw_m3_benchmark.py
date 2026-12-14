"""Checks for expanded M3 benchmark coverage and replay storage."""

from hashlib import sha256
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from planeopt.fw_successor_mission import build_roster, fingerprint
from tools import fw_m3_benchmark_evidence as evidence
from tools.fw_m3_benchmark import (
    DEFAULT_MISSION, benchmark_inventory, flow5_candidates, read_json, selection, sparse, verify_evidence,
)


def test_archive_deduplicates_and_partitions(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "PART_LIMIT", 600)
    loose = tmp_path / "loose"
    loose.mkdir()
    writer = evidence.BlobWriter(loose)
    payloads = [sha256(bytes([index])).digest() * 12 for index in range(4)]
    keys = [writer.put(payload) for payload in payloads]
    assert writer.put(payloads[0]) == keys[0]
    assert len(list(loose.iterdir())) == len(keys)
    index = evidence.pack(loose, tmp_path)
    assert len(set(index.values())) > 1
    assert all((tmp_path / name).stat().st_size <= 600 for name in index.values())
    assert [evidence.read_blob(tmp_path, index, key) for key in keys] == payloads

    key = keys[0]
    wrong = (loose / keys[1]).read_bytes()
    with ZipFile(tmp_path / index[key], "w") as archive:
        archive.writestr(key, wrong)
    with pytest.raises(ValueError, match="Evidence hash mismatch"):
        evidence.read_blob(tmp_path, index, key)


def test_scoped_work_keeps_trim_seeds_and_requires_roll_parent():
    roster = build_roster(read_json(DEFAULT_MISSION))
    args = SimpleNamespace(case=None, launch8_sensitivity=True)
    cases = selection(args, roster)
    parent, = (row for row in roster if row["id"] in cases and row["phase"] == "launch")
    roll = [row for row in roster if row["id"] in cases and row["phase"] == "roll"]
    assert parent["mode"] == "level"
    assert parent["condition"]["speed_m_s"] == 8
    assert len(roll) == 6
    assert {(row["sign"], row["edge"]) for row in roll} == {
        (sign, edge) for sign in (-1, 1) for edge in ("low", "nominal", "high")
    }
    args.launch8_sensitivity = False
    args.case = [roll[0]["id"]]
    with pytest.raises(ValueError, match="Select roll parent explicitly"):
        selection(args, roster)
    launch = [row for row in roster if row["phase"] == "launch" and row["primary"]]
    assert [len(group) for group in evidence.scoped_wave(launch)] == [4, 4]


def test_flow5_governing_picks_supported_primary_states():
    def row(case_id, phase, mode, status="supported", primary=True, **values):
        return dict(id=case_id, phase=phase, mode=mode, primary=primary,
                    condition={"climb_target_m_s": 1.}, state=dict(status=status, **values))

    rows = [
        row("cruise-a", "cruise", "level", electrical_power_w=25),
        row("cruise-b", "cruise", "level", electrical_power_w=32),
        row("cruise-c", "cruise", "level", primary=False, electrical_power_w=80),
        row("climb-a", "launch", "steady", climb_rate_m_s=1.5),
        row("climb-b", "launch", "steady", climb_rate_m_s=.75),
        row("climb-gap", "launch", "steady", status="unresolved", climb_rate_m_s=0),
    ]
    candidates = flow5_candidates({row["id"]: row for row in rows})
    assert candidates["cruise"]["selected"]["case_id"] == "cruise-b"
    assert candidates["climb"]["selected"]["case_id"] == "climb-b"
    assert candidates["climb"]["selected"]["value"] == -.25


def test_evidence_guards_detect_missing_native_and_changed_dense_strips():
    mission = read_json(DEFAULT_MISSION)
    primary = build_roster(mission)[0]["id"]
    full_state = {"loads": {"strips": [{"cl": .6}]}}
    actual = dict(id=primary, state=full_state, counts={"operating_points": 1},
                  execution="dispatched", observation_hashes={"full": fingerprint(full_state)})
    records = {primary: sparse(actual)}
    report = dict(records=records, omitted=[row["id"] for row in build_roster(mission)[1:]])
    case = dict(case="case", attempts={}, missing_native=[1])
    cases = {primary: case}
    assert benchmark_inventory(mission, [primary], report, cases) == {"operating_points": 1}
    with pytest.raises(ValueError, match="Case inventory differs"):
        benchmark_inventory(mission, [primary], report, {})
    with pytest.raises(ValueError, match="Missing native evidence"):
        verify_evidence(records, cases, None, lambda key: evidence.encoded(actual), {"case"})
    full_state["loads"]["strips"][0]["cl"] = .8
    with pytest.raises(ValueError, match="Archived full state hash differs"):
        verify_evidence(records, cases, None, lambda key: evidence.encoded(actual), {"case"})
