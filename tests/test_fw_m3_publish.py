"""Solver-free round-trip and reporting checks for M3 publication."""

import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tarfile import TarInfo, open as tar_open

import pytest

from planeopt.fw_successor_mission import build_roster, run_mission
from test_fw_successor_mission import Direct, FIXTURE
from tools.fw_m3_benchmark import SOURCE_AVL_SHA256, benchmark_inventory, flow5_candidates, sparse
from tools.fw_m3_benchmark_evidence import BlobWriter, encoded, pack
from tools.fw_m3_publish import extract_request, validate_request
from tools.fw_m3_publish_archive import (
    archive_request, copy_frozen_inputs, labels, read_json, read_result, replay_request, salvage, write_json,
)
from tools.fw_m3_publish_report import state_fields, timing_report


ROOT = Path(__file__).resolve().parents[1]
LOCAL_AVL = "/home/local-only/.local/bin/avl"


class BoundDirect(Direct):
    def state(self, condition, pitch, roll):
        state = super().state(condition, pitch, roll)
        state["avl"]["solver"] = {"executable": LOCAL_AVL}
        return state


@pytest.fixture
def request_capture(tmp_path):
    source = tmp_path / "native"
    source.mkdir()
    mission = json.loads(FIXTURE.read_bytes())
    launch = "warm-expected.launch.initial.level"
    roll = launch + ".roll.plus.high"
    evaluator = BoundDirect()
    report = run_mission(mission, evaluator, scope=(launch, roll), bindings={"executable": LOCAL_AVL})
    blobs = source / "blobs"
    blobs.mkdir()
    writer = BlobWriter(blobs)
    native = b"raw aircraft commands\n"
    native_key = writer.put(native)
    evidence = {}
    for row in report["records"].values():
        attempts = {str(i): {"native": {"commands.txt": native_key}}
                    for i in range(1, row["counts"].get("operating_points", 0) + 1)}
        evidence[row["id"]] = dict(worker="test-worker", case=writer.put(encoded(row)), attempts=attempts,
                                   missing_native=[])
    report = sparse(report)
    result = dict(mission=mission, mission_result=report, evidence=evidence, blob_index=pack(blobs, source),
                  scope=[launch, roll], counts=benchmark_inventory(mission, {launch, roll}, report, evidence),
                  flow5_candidates=flow5_candidates(report["records"]), vsm=None,
                  note="/home/local-only/metadata/result")
    compressed = gzip.compress(encoded(result))
    (source / "result.json.gz").write_bytes(compressed)
    result_sha = sha256(compressed).hexdigest()
    write_json(source / "client.json", dict(result_sha256=result_sha, receipt_s=55.,
                                             note="/home/local-only/metadata/client"))
    write_json(source / "client-events.jsonl", dict(event="result", sha256=result_sha,
                                                   note="/home/local-only/metadata/event"))
    with tar_open(source / "source.tar.gz", "w:gz") as archive:
        paths = [*(ROOT / "src/planeopt").rglob("*.py"), ROOT / "tools/fw_successor_benchmark.py",
                 *sorted((ROOT / "tools").glob("fw_m3_benchmark*.py"))]
        hashes = {}
        for path in paths:
            raw = path.read_bytes()
            name = path.relative_to(ROOT).as_posix()
            entry = TarInfo(name)
            entry.size = len(raw)
            archive.addfile(entry, BytesIO(raw))
            hashes[name] = sha256(raw).hexdigest()
    (source / "tracked.patch.gz").write_bytes(gzip.compress(b""))
    write_json(source / "provenance.json", {
        "command": ["/home/local-only/frozen/tools/fw_m3_benchmark.py", "run", "--avl", LOCAL_AVL,
                    "--output", "/home/local-only/live"],
        "source_sha256": hashes, "tracked_patch_sha256": sha256(b"").hexdigest(),
    })
    return source, launch, roll, native_key, native


def test_publish_labels_windows_frozen_source():
    provenance = {"command": [r"C:\Users\local-only\frozen\tools\fw_m3_benchmark.py", "run"]}
    replacements = labels(provenance)
    assert replacements[r"C:\Users\local-only\frozen"] == "<frozen-source>"
    assert replacements["C:/Users/local-only/frozen"] == "<frozen-source>"


def test_publish_rehashes_redacted_observations_and_preserves_raw_artifacts(request_capture, tmp_path):
    source, launch, roll, native_key, native = request_capture
    release = tmp_path / "release"
    original = read_result(source)
    result, client, events, _ = archive_request(source, release, python=sys.executable)
    assert result["note"] == "<operator-home>/metadata/result"
    assert client["note"] == "<operator-home>/metadata/client"
    assert events[-1]["note"] == "<operator-home>/metadata/event"
    records = result["mission_result"]["records"]
    assert records[roll]["state"]["parent_state_sha256"] == records[launch]["observation_hashes"]["full"]
    assert original["mission_result"]["records"][launch]["observation_hashes"] != records[launch]["observation_hashes"]
    assert records[launch]["state"]["avl"]["solver"]["executable"] == "<stock-avl-3.52>"
    assert native_key in result["blob_index"]
    assert replay_request(release)["cases"] == 2
    assert state_fields(records[launch])["allowance"] == 12
    extracted = tmp_path / "extracted"
    extract_request(release, roll, extracted)
    assert (extracted / "attempt-0001/commands.txt").read_bytes() == native
    with (release / "client.json").open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="Release file hash differs"):
        replay_request(release)


def test_salvage_recovers_case_and_raw_indexes(request_capture, tmp_path):
    source, launch, roll, native_key, _ = request_capture
    output = tmp_path / "partial"
    salvage(source, output)
    inventory = json.loads((output / "salvage.json").read_bytes())
    assert inventory["status"] == "incomplete"
    assert set(inventory["case_blobs"]) == {launch, roll}
    assert native_key in inventory["blob_index"]


def test_timing_uses_wave_gate_and_client_clock():
    result = dict(server_started=1001., jobs=[
        dict(worker="a", started=1003., finished=1014., scope=["a"], reduction_s=.2),
        dict(worker="b", started=1002., finished=1009., scope=["b"], reduction_s=.1),
    ], scope_intervals={"warm_expected": {"started_s": 1., "finished_s": 14.}},
        vsm=dict(worker="a", started=1001., finished=1002., writes_s=.7), phase_intervals={},
        cleanup_s=.1, verification_s=.2, partition_s=.3,
        mission_result={"reduction_s": .1})
    client = dict(submitted_monotonic=1000., startup_s=.1, lock_wait_s=.2, receipt_s=20.,
                  first_case_s=8.1, first_aerodynamic_s=8.1, resources={}, after_load={})
    events = [
        dict(event="geometry", at=1001.5, received_s=1.6),
        dict(event="case", case_id="b", started=1002., at=1008., writes_s=.3, received_s=8.1,
             status="supported", values={"lift_n": 8.}),
        dict(event="case", case_id="a", started=1003., at=1013., writes_s=.4, received_s=13.1,
             status="supported", values={"lift_n": 7.}),
        dict(event="result", publication_s=.4),
    ]
    report = timing_report(result, client, events, {"workers": 2, "before_load": {}})
    gate = report["serial_waves"]["warm_expected"]
    assert gate["gate_worker"] == "a"
    assert gate["wall_s"] == 13.
    assert gate["gate_queue_and_preparation_s"] == gate["gate_collect_s"] == 1.
    assert gate["gate_same_worker_prior_jobs_s"] == pytest.approx(.7)
    assert report["vsm_work_s"] == 1.
    assert report["vsm_evidence_write_s"] == .7
    assert report["vsm_job_s"] == pytest.approx(1.7)
    assert report["occupied_worker_s"] == pytest.approx({"a": 12.7, "b": 7.})
    assert report["available_worker_s"] == 40.
    assert report["max_case_receipt_delay_s"] == pytest.approx(.1)
    assert report["post_direct_wave_to_receipt_s"] == 5.


@pytest.mark.parametrize(("label", "panels", "alpha", "full"), [
    ("expanded-cold", 12, 8, True), ("mesh-six", 6, 8, True), ("sensitivity-plus9", 12, 9, False),
])
def test_validate_request_binds_expected_mesh_lookup_and_coverage(label, panels, alpha, full):
    mission = read_json(FIXTURE)
    roster = build_roster(mission)
    parent = "warm-expected.launch.initial.level"
    scope = [row["id"] for row in roster if full or row["id"] == parent or row.get("parent") == parent]
    solver = dict(solver=dict(method="stock AVL direct trim", executable_sha256=SOURCE_AVL_SHA256),
                  native_session_policy="fresh per state", chordwise_panels=panels, fins=True,
                  profile=dict(engine="NeuralFoil", local_alpha_window_deg=[-7, alpha],
                               hinge_mapping="straight hinge in local strip chord"))
    stamp = {"avl_sha256": SOURCE_AVL_SHA256}
    report = dict(identity_data={"run_id": label, "solver": solver}, records=dict.fromkeys(scope),
                  omitted=[row["id"] for row in roster if row["id"] not in scope])
    result = dict(mission=mission, scope=scope, mission_result=report, vsm={"blob": "x"} if full else None)
    validate_request(label, result, stamp, mission)
    solver["chordwise_panels"] = 7
    with pytest.raises(ValueError, match="mesh bindings"):
        validate_request(label, result, stamp, mission)
    solver["chordwise_panels"] = panels
    solver["profile"]["local_alpha_window_deg"] = [-7, 10]
    with pytest.raises(ValueError, match="section lookup"):
        validate_request(label, result, stamp, mission)
    solver["profile"]["local_alpha_window_deg"] = [-7, alpha]
    with pytest.raises(ValueError, match="VSM scope"):
        validate_request(label, result | {"vsm": None if full else {"blob": "x"}}, stamp, mission)
    with pytest.raises(ValueError, match="VSM scope"):
        validate_request(label, result | {"scope": scope[:-1]}, stamp, mission)


def test_guard_paths_in_frozen_patch_and_source(tmp_path):
    source = tmp_path / "input"
    source.mkdir()
    target = tmp_path / "output"
    target.mkdir()
    path = "docs/studies/fw-integration/m3/expanded-protocol.md"
    provenance = {
        "command": ["/home/local-only/frozen/tools/fw_m3_benchmark.py", "run", "--inputs", "/tmp/fw-m0-b19/inputs",
                    "--avl", LOCAL_AVL, "--git-root", "/mnt/c/Users/Owner/private"],
        "source_sha256": {},
    }
    replacements = labels(provenance)
    patch = source / "tracked.patch.gz"
    patch.write_bytes(gzip.compress(b"prefix C:" + bytes([92]) + b"Users" + bytes([92]) + b"Owner/private"))
    with pytest.raises(ValueError, match="tracked patch"):
        copy_frozen_inputs(source, target, provenance, replacements)
    patch.write_bytes(gzip.compress(b""))
    for name, payload, error in [("src/planeopt/test.py", b"/tmp/fw-m0-b19/inputs/evidence", True),
                                 (path, b"example /tmp/fw-m0-b19/inputs", False)]:
        item = TarInfo(name)
        item.size = len(payload)
        with tar_open(source / "source.tar.gz", "w:gz") as archive:
            archive.addfile(item, BytesIO(payload))
        if error:
            with pytest.raises(ValueError, match="frozen source member"):
                copy_frozen_inputs(source, target, provenance, replacements)
        else:
            updated = copy_frozen_inputs(source, target, provenance, replacements)
            with tar_open(target / "source.tar.gz") as archive:
                assert archive.extractfile(path).read() == b"example /path/to/m0-inputs"
            assert updated[path]["portable"] == provenance["source_sha256"][path]
