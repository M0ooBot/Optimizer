"""Tests for the offline transport. These tests never invoke a solver."""

from contextlib import ExitStack
import gzip
import io
import json
import random
import tarfile
import zipfile

import pytest

from tools.fw_m3_benchmark_evidence import encoded
from tools.fw_m3_publish_archive import digest
from tools.fw_m4_public import receipt_snapshot, source_members
from tools.fw_m4_public_redact import Redaction, clean_source, public_evidence, tar_members
from tools.fw_m4_public_store import Store, safe_name


def archive(name, data):
    result = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=result) as tar:
        item = tarfile.TarInfo(name)
        item.size = len(data)
        tar.addfile(item, io.BytesIO(data))
    return result.getvalue()


def test_paths_are_redacted_without_changing_numeric_telemetry():
    redaction = Redaction({"command": [
        "/home/private/project/tools/fw_m4_benchmark.py", "compare",
        "--flow5-worker", "/tmp/private-worker/worker", "--output", "/home/private/active run",
    ]})
    data = {
        "path": r"C:\Users\private\checkout\src",
        "diagnostic": "a relative/entry and /home/owner/work/native; /tmp/private-worker/worker",
        "runtime": {"/lib/example/libgomp.so": "c" * 64, "/lib/example/libm.so": "d" * 64},
        "number": [12, 0.3, 1.25e-15, -0.0, None, False],
    }
    public = redaction.value(data)
    assert public["number"] == data["number"]
    assert public["path"] == "<local-path>"
    assert redaction.text("file:///home/operator/results") == "<local-path>"
    assert redaction.text("src:.:/tmp/work/source") == "src:.:<local-path>"
    assert redaction.raw(b"\xff\x00 " + "/home/élise/fixture".encode()) == b"\xff\x00 <local-path>"
    assert public["diagnostic"] == "a relative/entry and <local-path>; <local-path>"
    assert sorted(public["runtime"].values()) == sorted(data["runtime"].values())
    assert "private" not in json.dumps(public)
    assert redaction.text("/home/private/active run/file") == "<request-output>/file"


@pytest.mark.parametrize("name", ("../a", "a/../../b", "/a", r"a\b", "C:/a", "AUX", "a//b", "a."))
def test_archive_paths_cannot_escape(name):
    with pytest.raises(ValueError):
        safe_name(name)
    with pytest.raises(ValueError):
        tar_members(archive(name, b"bad"))


def test_source_files_keep_original_and_public_member_identities():
    path = "src/sample.py"
    raw = b"scratch = '/home/owner/path'\n"
    converted, old, new = clean_source(archive(path, raw), Redaction())
    converted_data = tar_members(converted)[path]
    assert converted_data == b"scratch = '<local-path>'\n"
    assert old == {path: digest(raw)}
    assert new == {path: digest(converted_data)}
    patch = gzip.compress(b"", mtime=0)
    second = archive("tools/other.py", b"")
    mapping = {"source.tar.gz": converted, "m4-source.tar.gz": second, "tracked.patch.gz": patch}
    provenance = {"source_sha256": new | {"tools/other.py": digest(b"")}, "tracked_patch_sha256": digest(b"")}
    assert source_members(mapping.__getitem__, provenance)[path] == converted_data


def setup_store(tmp_path, stack):
    manifest = dict(reference=None, objects={}, chunks={})
    (tmp_path / "chunks").mkdir()
    return Store(tmp_path, None, manifest, stack)


def test_store_deduplicates_and_detects_corruption(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.fw_m4_public_store.LIMIT", 8192)
    monkeypatch.setattr("tools.fw_m4_public_store.PART", 4096)
    payload = random.Random(0).randbytes(23000)
    with ExitStack() as stack:
        store = setup_store(tmp_path, stack)
        first = store.put(payload)
        assert store.put(payload) == first
        second = store.put(b"a" * 7000)
        store.flush()
        assert len(store.objects) == 2
        assert len(store.objects[first]) > 1
        assert all(path.stat().st_size < 8192 for path in (tmp_path / "chunks").glob("*.zip"))
        assert store.fetch(first) == payload
        assert store.fetch(second) == b"a" * 7000
        store.verify()
        manifest = store.manifest
    part = tmp_path / "chunks" / "00000.zip"
    part.write_bytes(part.read_bytes() + b"garbage")
    with ExitStack() as stack, pytest.raises(ValueError, match="digest differs"):
        Store(tmp_path, None, manifest, stack).verify()


def test_missing_reference_cannot_pass_verification(tmp_path):
    payload = b"published M3 evidence"
    key = digest(payload)
    with ExitStack() as stack:
        store = setup_store(tmp_path, stack)
        store.objects[key] = None
        with pytest.raises(ValueError, match="M3 reference"):
            store.fetch(key)


def test_store_reuses_a_pinned_reference(tmp_path):
    reference = tmp_path / "m3"
    release = tmp_path / "m4"
    reference.mkdir()
    (release / "chunks").mkdir(parents=True)
    data = b"original AVL evidence"
    key = digest(data)
    index = {key: "evidence-000.zip"}
    result = gzip.compress(encoded({"blob_index": index}), mtime=0)
    (reference / "result.json.gz").write_bytes(result)
    stamp = encoded({"files_sha256": {"result.json.gz": digest(result)}})
    (reference / "release.json").write_bytes(stamp)
    with zipfile.ZipFile(reference / "evidence-000.zip", "w") as z:
        z.writestr(key, gzip.compress(data, mtime=0))
    manifest = dict(reference=digest(stamp), objects={}, chunks={})
    with ExitStack() as stack:
        store = Store(release, reference, manifest, stack)
        assert store.put(data) == key
        store.flush()
        assert manifest["objects"] == {key: None}
        assert list((release / "chunks").iterdir()) == []
        assert store.fetch(key) == data


def test_receipt_snapshot_retains_numbers_and_uses_public_receipt():
    first = {"result_sha256": "a", "receipt_s": 1.23456789, "path": "/data/private space"}
    original = {"a": first, "b": {"result_sha256": "b", "receipt_s": 2}}
    public = {"result_sha256": "c", "receipt_s": first["receipt_s"], "path": "<local-path>"}
    files = {"z": encoded(public)}
    samples = {"a": {"files": {"client.json": "z"},
                     "original": {"result.json.gz": "a", "client.json": digest(encoded(first))}}}
    assert receipt_snapshot(encoded(original), samples, files.__getitem__) == {"a": public}
    first["receipt_s"] += 1
    with pytest.raises(ValueError, match="original receipt disagree"):
        receipt_snapshot(encoded(original), samples, files.__getitem__)


def test_native_hash_roll_parent_and_reuse_are_rebound(tmp_path):
    from planeopt.fw_successor_mission import fingerprint, observation_summary

    blobs = {}

    def add(data):
        key = digest(data)
        blobs[key] = data
        return key

    def case(name, phase, state, *, case_counts=None, execution="dispatched", shared_from=None):
        return dict(id=name, phase=phase, state=state,
                    observation_hashes=dict(full=fingerprint(state), summary=fingerprint(observation_summary(state))),
                    counts=case_counts or {}, execution=execution, shared_from=shared_from)

    native = add(b"AVL diagnostics at /outside/fixture with spaces/native deck\n")
    state = dict(state_id=5, avl={"source_sha256": {"avl.txt": native}}, path="/tmp/private-avl/deck")
    attempt = add(encoded(state))
    dense = {"export_path": "/outside/fixture with spaces/native deck", "coefficient": 1.25}
    parent = case("parent", "cruise", state | {"strips": [dense]})
    roll = case("roll", "roll", {"parent_state_sha256": parent["observation_hashes"]["full"]})
    reused = case("same", "cruise", parent["state"], execution="reused", shared_from="parent")
    parent_key = add(encoded(parent))
    roll_key = add(encoded(roll))
    records = {row["id"]: observation_summary(row) for row in (parent, roll, reused)}
    declaration = {"solver": {"path": "/home/owner/.local/bin/avl"}}
    result = dict(
        mission_result=dict(records=records, identity=fingerprint(declaration), identity_data=declaration),
        evidence={
            "parent": {"case": parent_key, "attempts": {"5": {"native": {"avl.txt": native}, "state": attempt}}},
            "roll": {"case": roll_key, "attempts": {}}, "same": {"case": None, "attempts": {}},
        },
        vsm=None,
    )

    class Evidence:
        index = {key: "evidence-000.zip" for key in blobs}
        fetch = blobs.__getitem__

    with ExitStack() as stack:
        store = setup_store(tmp_path, stack)
        redact = Redaction()
        public = public_evidence(result, Evidence, store, redact)
        store.flush()
        transformed = public["mission_result"]["records"]
        assert transformed["roll"]["state"]["parent_state_sha256"] == transformed["parent"]["observation_hashes"]["full"]
        assert transformed["same"]["observation_hashes"] == transformed["parent"]["observation_hashes"]
        attempt_public = json.loads(store.fetch(redact.blobs[attempt]))
        assert attempt_public["avl"]["source_sha256"]["avl.txt"] == redact.blobs[native]
        assert attempt_public["state_id"] == 5
        assert store.fetch(redact.blobs[native]) == b"AVL diagnostics at <local-path>\n"
        assert json.loads(store.fetch(redact.blobs[parent_key]))["state"]["strips"] == [
            {"export_path": "<local-path>", "coefficient": 1.25}
        ]



def write_json(path, value):
    path.write_bytes(encoded(value))


def fake_comparison(root, checkout):
    root.mkdir()
    policy = b"[project]\nname = 'fixture'\n"
    (checkout / "pyproject.toml").write_bytes(policy)
    module = b'import json\nprint(json.dumps({"event": "replayed", "cases": 0, "receipt_s": 1}))\n'
    source_name = "tools/fw_m4_benchmark.py"
    tracks = {
        "binding": {
            "host": "operator-machine",
            "environment": {"WSL_DISTRO_NAME": "operator-distro"},
            "source_protocol_sha256": {source_name: digest(module), "pyproject.toml": digest(policy)},
            "flow5_runtime_sha256": {}, "dependency_records": [], "source_revision": "test",
            "fixture_sha256": {}, "threads": {}, "python": "frozen", "kernel": "frozen",
        },
        "schema": "fw-m4-native-comparison-v2",
        "avl_sha256": digest(b"executable"), "mission_sha256": digest(b"mission"),
        "flow5_sha256": None, "workers": 1, "cpus": "0",
        "schedule": [["cold", ["disabled", "roll"]]],
        "arms": {"disabled": {"switches": [], "flow5": False}, "roll": {"switches": ["roll"], "flow5": False}},
    }
    write_json(root / "comparison.json", tracks)
    return tracks, source_name, module


def fake_sample(root, label, tracks, source_name, module, *, switches):
    folder = root / label
    folder.mkdir()
    (folder / "source.tar.gz").write_bytes(archive(source_name, module))
    (folder / "m4-source.tar.gz").write_bytes(archive("sample", b"controlled fixture\n"))
    (folder / "tracked.patch.gz").write_bytes(gzip.compress(b"", mtime=0))
    (folder / "request.lock").touch()
    write_json(folder / "work-reservations.json", {})
    key = digest(b"native bytes")
    with zipfile.ZipFile(folder / "evidence-000.zip", "w") as z:
        z.writestr(key, gzip.compress(b"native bytes", mtime=0))
    from planeopt.fw_successor_mission import fingerprint
    from tools.fw_m4_benchmark import observation_targets

    identity = {"solver": {"executable": "/home/operator/avl"}}
    result = {"mission_result": {"identity": fingerprint(identity), "identity_data": identity, "records": {}},
              "evidence": {"case": {"attempts": {"0": {"native": {"avl.txt": key}}}}},
              "vsm": None, "blob_index": {key: "evidence-000.zip"}, "reservations": {},
              "flow5": {"enabled": False, "comparisons": {}, "mission_identity": fingerprint(identity)},
              "switches": switches, "full_routine_measured": False}
    data = gzip.compress(encoded(result), mtime=0)
    (folder / "result.json.gz").write_bytes(data)
    log = {"event": "result", "at": 11, "received_s": 1, "sha256": digest(data),
           "publication_s": 0.1, "server_tree_cpu_s": 0, "worker_occupied_s": {}}
    (folder / "client-events.jsonl").write_bytes(encoded(log) + b"\n")
    client = {"label": label, "result_sha256": digest(data), "submitted_monotonic": 10,
              "receipt_s": 1, "committed_s": 1, "committed_reply_delivery_s": 0,
              "first_s": {"result": 1}, "targets": observation_targets({"result": 1}, 1, False),
              "max_case_delivery_s": None, "resources": {"server_tree_cpu_s": 0, "worker_occupied_s": {}},
              "publication_s": 0.1}
    write_json(folder / "client.json", client)
    provenance = dict(schema="fw-m4-expanded-provenance-v1", command=["benchmark.py", "compare"],
                      tracked_patch_sha256=digest(b""), source_sha256={source_name: digest(module),
                                                                      "sample": digest(b"controlled fixture\n")},
                      avl_sha256=tracks["avl_sha256"], mission_sha256=tracks["mission_sha256"],
                      flow5_sha256=None, source_revision="test", inputs_sha256={}, threads={},
                      workers=1, affinity=[0], flow5_runtime_sha256={}, dependencies=[],
                      python="frozen", kernel="frozen")
    write_json(folder / "provenance.json", provenance)
    return client


def test_incremental_publish_and_replay_pipeline(tmp_path):
    import sys

    from tools.fw_m4_public import publish, read_manifest, replay_sample, verify_original, verify_release

    root = tmp_path / "raw"
    release = tmp_path / "release"
    tracks, source, module = fake_comparison(root, tmp_path)
    initial = publish(root, release, "single", None, sys.executable, tmp_path)
    assert initial["published"] == 0
    receipts = {label: fake_sample(root, label, tracks, source, module, switches=switches)
                for label, switches in (("cold-disabled", []), ("cold-roll", ["roll"]))}
    write_json(root / "samples.json", receipts)
    final = publish(root, release, "single", None, sys.executable, tmp_path)
    assert final["published"] == 2
    assert publish(root, release, "single", None, sys.executable, tmp_path) == final
    with ExitStack() as stack:
        store = Store(release, None, read_manifest(release), stack)
        assert verify_release(store, False, False, sys.executable)["single"]["published"] == 2
        assert verify_original(store, "single", root)["originals_verified"] == 2
        first = store.manifest["campaigns"]["single"]["samples"]["cold-disabled"]
        assert replay_sample(store, first, sys.executable)["receipt_s"] == 1





def test_retained_native_flow5_reconstructs_after_log_redaction(tmp_path):
    from tools.fw_m4_benchmark import STUDY, verify_flow5
    from tools.fw_m4_public import capture_flow
    from tools.fw_m4_public_store import child

    fixture = STUDY / "m4/flow5/correctness"
    raw = tmp_path / "raw"
    raw.mkdir()
    with tarfile.open(fixture / "native.tar.gz") as tar:
        tar.extractall(raw, filter="data")
    (raw / "native").rename(raw / "flow5")
    flow = json.loads((fixture / "result.json").read_bytes())
    result = {"flow5": flow, "mission_result": {"identity": "public"}}
    observed = flow["comparisons"]["climb"]
    raw_log = raw / "flow5/climb/bracket/worker.log"
    data = raw_log.read_bytes() + b"\n/tmp/local-operator/flow5/path\n"
    raw_log.write_bytes(data)
    before = digest(data)
    observed["artifacts"]["bracket/worker.log"] = before
    worker = raw / "flow5/climb/bracket/worker.json"
    status = json.loads(worker.read_bytes())
    status["export_path"] = "/outside/home with spaces/native solver report"
    worker.write_bytes(encoded(status))
    observed["artifacts"]["bracket/worker.json"] = digest(worker.read_bytes())
    expected = {f"flow5/{phase}/{name}": key for phase, item in flow["comparisons"].items()
                for name, key in item["artifacts"].items()}

    with ExitStack() as stack:
        store = setup_store(tmp_path, stack)
        public = capture_flow(raw, result, expected, store, Redaction())
        store.flush()
        materialized = tmp_path / "public"
        for name, key in public.items():
            path = child(materialized, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(store.fetch(key))
        retained = (materialized / "flow5/climb/bracket/worker.log").read_bytes()
        assert b"local-operator" not in retained
        assert digest(retained) != before
        assert result["flow5"]["mission_identity"] == "public"
        retained_status = json.loads((materialized / "flow5/climb/bracket/worker.json").read_bytes())
        assert retained_status["export_path"] == "<local-path>"
        verify_flow5(result["flow5"], materialized, reconstruct=True)


def test_metadata_retains_path_bindings_without_absolute_values():
    redaction = Redaction()
    source = {
        "dependency_paths": ["/srv/private tests/installed package", "/somewhere/another private path"],
        "LD_LIBRARY_PATH": "/data/private libs/local build:/srv/private tests/runtime",
        "flow5_runtime_sha256": {"/vendor/install with spaces/libsolver.so": "abc"},
        "direct_path": "/workspace/private user/run output",
        "path_note": "/srv/generic/dir",
    }
    redaction.observe(source)
    result = redaction.value(source)
    assert result["dependency_paths"] == ["<local-path>", "<local-path>"]
    assert result["LD_LIBRARY_PATH"] == "<local-path>:<local-path>"
    assert list(result["flow5_runtime_sha256"].values()) == ["abc"]
    assert result["direct_path"] == result["path_note"] == "<local-path>"
    assert "with spaces" not in json.dumps(result)
    assert redaction.text("file:///srv/private%20tests/installed%20package") == "file://<local-path>"
    with pytest.raises(ValueError, match="Observed local path remains"):
        redaction.require_no_paths(b"location=/somewhere/another%20private%20path")


def test_completed_audit_backfill_waits_for_both_public_samples(tmp_path, monkeypatch):
    import sys

    from planeopt.fw_successor_mission import fingerprint
    from tools import fw_m4_public as publication

    source = tmp_path / "raw"
    release = tmp_path / "release"
    tracks, filename, module = fake_comparison(source, tmp_path)
    tracks["schedule"] = [["cold", ["disabled", "roll"]], ["warm-1", ["disabled", "roll"]],
                          ["warm-2", ["roll", "disabled"]], ["warm-3", ["disabled", "roll"]]]
    write_json(source / "comparison.json", tracks)
    receipts = {}
    identity = fingerprint({"solver": {"executable": "/home/operator/avl"}})
    for round_name, order in tracks["schedule"]:
        for arm in order:
            label = f"{round_name}-{arm}"
            receipts[label] = fake_sample(source, label, tracks, filename, module,
                                          switches=[] if arm == "disabled" else [arm])
        left, right = (receipts[f"{round_name}-{side}"] for side in ("disabled", "roll"))
        write_json(source / f"audit-{round_name}-roll.json",
                   {"direct_identity": identity, "candidate_identity": identity,
                    "timing_targets": [left["targets"], right["targets"]]})
    write_json(source / "samples.json", receipts)
    elapsed = dict(cold_s=1, warm=dict(median_s=1, min_s=1, max_s=1),
                   change_from_disabled_pct=0, misses_300_s=False)
    write_json(source / "comparison-timing.json", {"disabled": elapsed, "roll": elapsed})
    capture = publication.capture

    def interrupted(raw, store, python):
        if raw.name == "warm-2-disabled":
            raise InterruptedError("simulated publication interruption")
        return capture(raw, store, python)

    with monkeypatch.context() as interruption:
        interruption.setattr(publication, "capture", interrupted)
        with pytest.raises(InterruptedError):
            publication.publish(source, release, "single", None, sys.executable, tmp_path)
    with ExitStack() as stack:
        store = Store(release, None, publication.read_manifest(release), stack)
        campaign = store.manifest["campaigns"]["single"]
        assert "warm-2-roll" in campaign["samples"]
        assert "warm-2-disabled" not in campaign["samples"]
        assert "audit-warm-2-roll.json" not in campaign["metadata"]
        assert publication.verify_release(store, False, False, sys.executable)["single"]["published"] == 5
        campaign["metadata"]["audit-warm-2-roll.json"] = campaign["metadata"]["audit-warm-1-roll.json"]
        with pytest.raises(ValueError, match="audit lacks both public samples"):
            publication.verify_release(store, False, False, sys.executable)
    assert publication.publish(source, release, "single", None, sys.executable, tmp_path)["published"] == 8
    with ExitStack() as stack:
        store = Store(release, None, publication.read_manifest(release), stack)
        assert publication.verify_release(store, True, False, sys.executable)["single"]["published"] == 8


def test_rejected_sample_discards_privately_staged_chunks(tmp_path, monkeypatch):
    import sys

    from tools import fw_m4_public as publication

    source, release = tmp_path / "raw", tmp_path / "release"
    tracks, filename, module = fake_comparison(source, tmp_path)
    publication.publish(source, release, "single", None, sys.executable, tmp_path)
    before = (release / "release.json").read_bytes()
    chunks = {path.name: path.read_bytes() for path in (release / "chunks").iterdir()}
    fake_sample(source, "cold-disabled", tracks, filename, module, switches=[])

    def reject(store, sample, redaction):
        # Sample bytes have already been flushed, and are readable from scratch.
        assert store.fetch(sample["files"]["result.json.gz"])
        assert list(store.staging.glob("*.zip"))
        assert {path.name for path in (release / "chunks").iterdir()} == chunks.keys()
        remote = "/outside/known private/source"
        redaction.remember(remote)
        redaction.require_no_paths(remote)

    with monkeypatch.context() as rejected:
        rejected.setattr(publication, "verify_redactions", reject)
        with pytest.raises(ValueError, match="Observed local path remains"):
            publication.publish(source, release, "single", None, sys.executable, tmp_path)
    assert (release / "release.json").read_bytes() == before
    assert {path.name: path.read_bytes() for path in (release / "chunks").iterdir()} == chunks
    assert not list(tmp_path.glob(".release-staging-*"))
    assert not (tmp_path / "release.publishing").exists()
    assert publication.publish(source, release, "single", None, sys.executable, tmp_path)["published"] == 1


def test_audit_rebinds_candidate_estimate_source_without_ignoring_other_differences(monkeypatch):
    from copy import deepcopy
    from types import SimpleNamespace

    from tools import fw_m4_public as publication

    targets = {"complete": {"observed_s": 10}}
    document = {
        "direct_identity": "direct", "candidate_identity": "candidate",
        "direct_path": "<local-path>", "candidate_path": "<local-path>",
        "timing_targets": [targets, targets],
        "cases": {
            "variation": {
                "direct": {"observation_sha256": "base", "dense_blob": "original-blob"},
                "candidate": {"observation_sha256": "estimate", "dense_blob": None},
                "estimate": {"source_case": "seed-case", "source_observation_sha256": "seed", "margin_n": 0.15},
            },
            "seed-case": {
                "direct": {"observation_sha256": "base", "dense_blob": "original-blob"},
                "candidate": {"observation_sha256": "seed", "dense_blob": None},
                "estimate": None,
            },
        },
    }
    replay = {key: deepcopy(value) for key, value in document.items() if not key.endswith("_path")}
    replay.update(direct_identity="public-direct", candidate_identity="public-candidate")
    for row in replay["cases"].values():
        row["direct"].update(observation_sha256="public-base", dense_blob="public-blob")
        row["candidate"]["observation_sha256"] = "public-estimate"
    replay["cases"]["seed-case"]["candidate"]["observation_sha256"] = "public-seed"
    replay["cases"]["variation"]["estimate"]["source_observation_sha256"] = "public-seed"

    payloads = {
        "direct-result": gzip.compress(encoded({"vsm": {"blob": "vsm"}}), mtime=0),
        "candidate-result": gzip.compress(encoded({"vsm": {"blob": "vsm"}}), mtime=0),
        "vsm": b"{}",
        "provenance": b"{}",
    }
    store = SimpleNamespace(fetch=payloads.__getitem__)
    direct = {"mission_identities": ["direct", "public-direct"],
              "files": {"result.json.gz": "direct-result", "provenance.json": "provenance"},
              "observations": {"base": "public-base", "seed": "other-sample-seed"},
              "changed_blobs": {"original-blob": "public-blob"}}
    candidate = {"mission_identities": ["candidate", "public-candidate"],
                 "files": {"result.json.gz": "candidate-result"},
                 "observations": {"estimate": "public-estimate", "seed": "public-seed"},
                 "changed_blobs": {}}
    monkeypatch.setattr(publication, "source_members", lambda *_: {})
    monkeypatch.setattr(publication, "frozen_python", lambda *_, **__: deepcopy(replay))
    hands = (direct, candidate)
    clients = ({"targets": targets}, {"targets": targets})
    publication.verify_audit(store, deepcopy(document), hands, clients, "python")

    # Older public results may retain the validated original seed digest.
    replay["cases"]["variation"]["estimate"]["source_observation_sha256"] = "seed"
    publication.verify_audit(store, deepcopy(document), hands, clients, "python")

    for field, tampered in (("source_observation_sha256", "incorrect-seed"), ("margin_n", 0.16)):
        altered = deepcopy(document)
        altered["cases"]["variation"]["estimate"][field] = tampered
        with pytest.raises(ValueError, match="Archived .* differs from"):
            publication.verify_audit(store, altered, hands, clients, "python")


def test_m5_schedule_has_two_distinct_published_pairs_and_requires_trace(tmp_path):
    from tools.fw_m4_public import FILES, archive_files, audit_pairs

    comparison = {"schema": "fw-m5-comparison-v1", "schedule": [
        ["cold", ["queue-direct", "queue-powered-roll", "phase-powered-roll"]],
    ]}
    assert list(audit_pairs(comparison)) == [
        ("audit-cold-reductions.json", "cold-queue-powered-roll", "cold-queue-direct"),
        ("audit-cold-scheduling.json", "cold-queue-powered-roll", "cold-phase-powered-roll"),
    ]
    result = {"scheduler": {"mode": "queue"}, "flow5": {"comparisons": {}}, "blob_index": {}}
    for name in FILES:
        (tmp_path / name).touch()
    with pytest.raises(ValueError, match="file inventory differs"):
        archive_files(tmp_path, result)
    (tmp_path / "worker-trace.json").touch()
    (tmp_path / "request-allowances.json").touch()
    assert archive_files(tmp_path, result)[2] == FILES | {"worker-trace.json", "request-allowances.json"}
