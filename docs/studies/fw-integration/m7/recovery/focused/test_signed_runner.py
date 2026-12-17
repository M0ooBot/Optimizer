"""Focused signed runner integration with small files and a simulated worker pool."""

from hashlib import sha256
import json
import os
from types import SimpleNamespace

import pytest

from audit_signed import classify_roll
import calibrate_signed_storage as calibration
from native_check import ARMS, invoke_cases, signed_storage_plan
from projection import case_projection
from signed_admission import GiB, measure_private_allocation, record_arm_storage, record_input_allocation
from test_audit_signed import parent, signed_case


def test_signed_admission_checks_calibrated_destination_before_staging(tmp_path, monkeypatch):
    output = tmp_path / "signed"
    output.mkdir()
    reviewed = dict(
        schema="fw-m7-signed-storage-calibration-v1", wing="b06", chordwise_panels=12,
        avl_sha256=calibration.STOCK, source_sha256=["b" * 64],
        largest_attempt_bytes=4096, largest_case_bytes=4096, input_bytes=4096,
        filesystem=calibration.filesystem_binding(output),
    )
    stub = tmp_path / "calibration.json"
    args = SimpleNamespace(wing="b06", output=output, signed_calibration=stub)
    direct = {str(index): 9 if index < 48 else 12 for index in range(72)}
    ceilings = {arm: direct.copy() for arm in ARMS}
    ceilings[ARMS[2]]["48"] = 3

    def admit(data):
        raw = json.dumps(data).encode()
        stub.write_bytes(raw)
        args.signed_calibration_sha256 = sha256(raw).hexdigest()
        return signed_storage_plan(args, ceilings, calibration.STOCK)

    changed = reviewed | {"filesystem": reviewed["filesystem"] | {"device": reviewed["filesystem"]["device"] + 1}}
    with pytest.raises(calibration.CalibrationError, match="filesystem differs from its calibration"):
        admit(changed)
    assert list(output.iterdir()) == []
    monkeypatch.setattr("signed_admission.shutil.disk_usage", lambda _path: SimpleNamespace(free=9 * GiB))
    assert admit(reviewed)["filesystem"] == reviewed["filesystem"]
    receipt = json.loads((output / "signed-admission.json").read_bytes())
    assert receipt["free_before_staging"] == 9 * GiB and receipt["calibration"] == reviewed
    assert receipt["conservative_prestage_estimate"]["arms"][ARMS[2]]["starts_bound"] == 720
    assert receipt["exact_scope_estimate"]["arms"][ARMS[2]]["starts_bound"] == 711


def test_private_allocation_counts_directories_and_does_not_follow_links(tmp_path):
    root = tmp_path / "stage"
    folder = root / "nested"
    folder.mkdir(parents=True)
    output = folder / "out.bin"
    output.write_bytes(b"measured file")
    os.link(output, root / "same-inode.bin")
    plan = {"filesystem": calibration.filesystem_binding(root)}
    usage = measure_private_allocation(root, plan)
    assert (usage["files"], usage["directories"]) == (1, 2)
    assert usage["directory_bytes"] == 512 * (folder.lstat().st_blocks + root.lstat().st_blocks)
    assert usage["allocated_bytes"] == usage["directory_bytes"] + 512 * output.lstat().st_blocks
    assert usage["charged_bytes"] >= usage["allocated_bytes"]

    external = tmp_path / "outside"
    external.mkdir()
    (folder / "linked").symlink_to(external, target_is_directory=True)
    with pytest.raises(ValueError, match="link or special file"):
        measure_private_allocation(root, plan)
    with pytest.raises(ValueError, match="non-linked directory"):
        measure_private_allocation(folder / "linked", plan)


@pytest.mark.parametrize("route", ["signed", "changed_filesystem", "seed"])
def test_case_queue_measures_outputs_and_refuses_changed_filesystem(
    tmp_path, monkeypatch, route,
):
    from planeopt import fw_m5_pool, fw_m5_schedule, fw_successor_mission

    output = tmp_path / "arm"
    staged = tmp_path / "inputs"
    snapshot = tmp_path / "snapshot"
    for folder in (output, staged, snapshot):
        folder.mkdir()
    (staged / "intake.json").write_text("{}")
    (snapshot / "lock").touch()
    code = "example.roll"
    arm = ARMS[0]
    row = dict(id=code, phase="roll", mode="roll", dispatch_gap=None)
    mission = dict(launch=[{"speed_m_s": 8.}])
    preview = dict(aliases={}, opening=[], cases=[{"case_id": code, "max_native_invocations": 9}])
    plan = SimpleNamespace(mission=mission, roster=[row], preview=preview)
    options = dict(budget=4096, diagnostics=dict(vsm=None, flow5=False), design=tmp_path, catalog_dir=tmp_path,
                   avl_command="unused", configuration=arm)
    fs = calibration.filesystem_binding(output)
    storage = dict(filesystem=fs, reserve_bytes=2 * GiB, estimated_case_bytes=4096,
                   estimated_attempt_bytes=4096, input_copies_bytes=65536,
                   arms={arm: {"estimated_bytes": 65536}})
    state = {"filesystem_changed": False, "submits": 0}
    monkeypatch.setattr("signed_admission.shutil.disk_usage", lambda _path: SimpleNamespace(free=6 * GiB))
    monkeypatch.setattr(calibration, "filesystem_binding", lambda _path: (
        fs | {"device": fs["device"] + 1} if state["filesystem_changed"] else fs
    ))

    class Pool:
        def __init__(self, *_args, **_kwargs):
            self.events = []
            self.peak_rss_bytes = self.peak_idle_rss_bytes = 0

        def __enter__(self):
            return self

        def __exit__(self, kind, *_args):
            state["filesystem_changed"] = False
            self.events.append(dict(event="pool_cleanup", interrupted=kind is not None))

        def submit(self, *_args, **_kwargs):
            state["submits"] += 1
            (output / "objects" / "retained").write_bytes(b"fake case evidence")

    def run_queue(_mission, *, submit_case, **_kwargs):
        state["filesystem_changed"] = route == "changed_filesystem"
        submit_case([code], None, {}, memory_mib=1792)
        return dict(stopped=False, evidence={code: {"attempts": {}}}, trace={}, jobs=[], observations={}, batches=[])

    monkeypatch.setattr(fw_m5_pool, "RequestPool", Pool)
    monkeypatch.setattr(fw_m5_schedule, "run_ready_queue", run_queue)
    monkeypatch.setattr(fw_successor_mission, "merge_mission_batches", lambda *args, **kwargs: {
        "records": {code: {"counts": {}}},
    })

    def invoke(signed):
        return invoke_cases(plan, {code}, None, options, output, 5, lambda: True,
                            signed_storage=storage if signed else None, reservation={"holder_pid": 10})

    if route == "seed":
        assert invoke(False).work["avl"]["native_attempts_started"] == 0
        assert state["submits"] == 1 and not (output / "pool-exit.json").exists()
        return

    inputs = record_input_allocation(staged, snapshot, storage, tmp_path / "storage-inputs.json")
    assert inputs["staged_inputs"]["files"] == inputs["frozen_inputs"]["files"] == 1
    if route == "changed_filesystem":
        with pytest.raises(calibration.CalibrationError, match="filesystem differs from its calibration"):
            with record_arm_storage(output, storage, arm, 3 * GiB, inputs):
                invoke(True)
        assert state["submits"] == 0
    else:
        with record_arm_storage(output, storage, arm, 3 * GiB, inputs):
            assert invoke(True).work["avl"]["native_attempts_started"] == 0
            (output / "projection.json").write_text("{}")
        assert state["submits"] == 1

    receipt = json.loads((output / "pool-exit.json").read_bytes())
    assert receipt["cleanup_confirmed"] and receipt["reservation"] == {"holder_pid": 10}
    after = json.loads((output / "storage-after.json").read_bytes())
    assert after["reserve_intact"] and after["shared_inputs_allocated_bytes"] == inputs["allocated_bytes"]
    assert after["combined_allocated_bytes"] == after["arm"]["allocated_bytes"] + inputs["allocated_bytes"]
    assert after["arm"]["directories"] == 4
    events = [json.loads(line) for line in (output / "events.jsonl").read_text().splitlines()]
    if route == "changed_filesystem":
        assert receipt["failure"] == after["failure"] == "CalibrationError"
        assert events == []
    else:
        assert receipt["failure"] is after["failure"] is None
        assert events[0]["event"] == "signed_storage_admitted"
        assert after["arm"]["allocated_bytes"] + 512 * (output / "storage-after.json").lstat().st_blocks <= (
            measure_private_allocation(output, storage)["allocated_bytes"]
        )


def test_signed_projection_reports_native_failure_without_parent_authority():
    source = parent("initial.steady", "steady", 8., supported=False)
    row = signed_case(source, 1, "high")
    row.update(mode="roll", checks={}, shared_from=None)
    baseline = case_projection({"support": "unresolved"}, row, {}, {}, True)
    signed = case_projection({"support": "unresolved"}, row, {}, {}, True, classify_signed=classify_roll)
    assert baseline["roll"]["basis"] == "native_probe"
    assert "outcome" not in baseline["roll"]
    assert signed["roll"]["outcome"] == "native_balance_failure"
    assert signed["roll"]["assessment"] == "unresolved"
