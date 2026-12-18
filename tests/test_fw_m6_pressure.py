import gzip
import json
import sys

import pytest

from test_fw_m4_public import fake_sample
from tools import fw_m6_pressure as pressure
from tools.fw_m3_benchmark_evidence import encoded


def test_single_sample_publication_and_offline_replay(tmp_path, monkeypatch):
    raw_parent = tmp_path / "raw"
    raw_parent.mkdir()
    source = "tools/fw_m5_benchmark.py"
    module = b'import json\nprint(json.dumps({"event": "replayed", "cases": 0, "receipt_s": 1}))\n'
    fixture = dict(avl_sha256="fixture-avl", mission_sha256="fixture-mission")
    fake_sample(raw_parent, pressure.LABEL, fixture, source, module, switches=[])
    raw = raw_parent / pressure.LABEL
    release = tmp_path / "release"
    output = tmp_path / "replay"

    # The M4 fixture supplies a native object and an executable offline replay entry
    # point. B19 validation and the report are exercised separately from this fixture.
    def load(folder):
        return (pressure.m4.read_result(folder), pressure.public.read_json(folder / "client.json"),
                pressure.public.read_json(folder / "provenance.json"))

    def report(folder, result, client, stamp):
        return {"identity": result["mission_result"]["identity"], "receipt_s": client["receipt_s"]}

    monkeypatch.setattr(pressure, "load", load)
    monkeypatch.setattr(pressure, "report", report)
    monkeypatch.setattr(pressure, "check_source", lambda *_: None)

    expected = pressure.publish(raw, release, None, sys.executable)
    manifest = pressure.read_manifest(release)
    assert "campaigns" not in manifest
    assert manifest["sample"]["original"]["result.json.gz"] != manifest["sample"]["files"]["result.json.gz"]
    assert pressure.verify(release, None, sys.executable, original=raw, output=output) == expected
    assert "/home/operator" not in gzip.decompress((output / "result.json.gz").read_bytes()).decode()
    assert not (output / "comparison.json").exists()

    manifest["report"]["receipt_s"] = 25
    (release / "release.json").write_bytes(encoded(manifest))
    with pytest.raises(ValueError, match="report differs"):
        pressure.verify(release, None, sys.executable)


def test_frozen_source_and_mission_pins(tmp_path, monkeypatch):
    name = pressure.m4.DEFAULT_MISSION.relative_to(pressure.public.ROOT).as_posix()
    original = b'{"point":"frozen"}\n'
    published = b'{"point":"portable"}\n'
    original_digest, published_digest = map(pressure.public.digest, (original, published))
    pin = pressure.public.digest(encoded({name: original_digest}))
    monkeypatch.setattr(pressure, "SOURCE_MEMBERS", pin)
    monkeypatch.setattr(pressure.public, "source_members", lambda *_: {name: published})
    stamp = {"source_revision": pressure.REVISION, "source_sha256": {name: published_digest}}
    sample = {"source_changes": {name: [original_digest, published_digest]}}
    result = {"mission": json.loads(published), "mission_result": {
        "identity_data": {"solver": {"model_sha256": pressure.MODEL_SHA256}},
    }}
    pressure.check_source(tmp_path, result, stamp, sample)
    with pytest.raises(ValueError, match="differs from the frozen LF archive"):
        pressure.check_source(tmp_path, result, stamp, None)
    with pytest.raises(ValueError, match="Committed mission differs"):
        pressure.check_source(tmp_path, result | {"mission": {}}, stamp, sample)
    sample["source_changes"][name][1] = original_digest
    with pytest.raises(ValueError, match="redaction does not match"):
        pressure.check_source(tmp_path, result, stamp, sample)


def test_request_provenance_requires_frozen_affinity_and_binding(tmp_path):
    expected = pressure.expected_request(pressure.LABEL, pressure.CPUS, pressure.MEMORY)
    stamp = dict(
        schema="fw-m4-expanded-provenance-v1", mission_sha256=pressure.MISSION,
        inputs_sha256=pressure.m4.read_json(pressure.m4.FROZEN_PROVENANCE)["inputs_sha256"],
        avl_sha256=pressure.m4.SOURCE_AVL_SHA256, flow5_enabled=True, flow5_sha256=pressure.m4.FLOW5_WORKER_SHA256,
        affinity=pressure.CPUS, workers=pressure.WORKERS, scheduler=expected.scheduler, switches=expected.switches,
        threads=dict.fromkeys(pressure.m4.THREAD_LIMITS, "1"), source_status=[],
    )
    item = dict(case_id="case", binding=dict(case_id="case", state_id=1, state_sha256="case-hash"))
    result = dict(
        mission_result=dict(identity="identity", identity_data={"solver": {"chordwise_panels": 12}},
                            records={"case": {"state": {"state_id": 1}, "observation_hashes": {"full": "case-hash"}}}),
        flow5=dict(enabled=True, mission_identity="identity", comparisons={"cruise": item}),
    )
    (tmp_path / "tracked.patch.gz").write_bytes(gzip.compress(b""))
    pressure.check_provenance(tmp_path, stamp, result, expected, pressure.CPUS, pressure.WORKERS)
    with pytest.raises(ValueError, match="affinity"):
        pressure.check_provenance(tmp_path, stamp | {"affinity": [0]}, result, expected,
                                  pressure.CPUS, pressure.WORKERS)
    item["binding"]["state_sha256"] = "wrong"
    with pytest.raises(ValueError, match="does not bind"):
        pressure.check_provenance(tmp_path, stamp, result, expected, pressure.CPUS, pressure.WORKERS)


def test_nominal_revision_source_and_model_required_before_replay(tmp_path, monkeypatch):
    stamp = {"source_revision": pressure.REVISION, "source_sha256": {}}
    solver = {"model_sha256": pressure.MODEL_SHA256}
    result = {"mission_result": {"identity_data": {"solver": solver}}}
    monkeypatch.setattr(pressure, "load", lambda *args, **kwargs: (result, {}, stamp))

    def unexpected_replay(*_):
        pytest.fail("Replay started with unverified nominal evidence")

    monkeypatch.setattr(pressure.public, "full_replay", unexpected_replay)
    with pytest.raises(ValueError, match="frozen LF archive"):
        pressure.compare(tmp_path / "release", None, sys.executable, tmp_path / "nominal")

    stamp["source_revision"] = pressure.NOMINAL_REVISION
    monkeypatch.setattr(pressure, "NOMINAL_SOURCE_MEMBERS", pressure.public.digest(encoded({})))
    with pytest.raises(ValueError, match="model fingerprint differs"):
        pressure.compare(tmp_path / "release", None, sys.executable, tmp_path / "nominal")


def test_comparison_normalizes_only_bound_source_metadata():
    def declaration(model, executable, fin=True):
        return {"mission_result": {"identity": model, "identity_data": {
            "solver": {"model_sha256": model, "solver": {"executable": executable, "executable_sha256": "stock"},
                       "fins": fin},
        }}}

    nominal = declaration("nominal-model", "/nominal/avl")
    constrained = declaration("pressure-model", "<stock-avl-3.52>")
    first, second = pressure.comparison_inputs(nominal, constrained)
    assert first["mission_result"]["identity"] == "nominal-model"
    assert second["mission_result"]["identity_data"] == first["mission_result"]["identity_data"]
    assert constrained["mission_result"]["identity_data"]["solver"]["model_sha256"] == "pressure-model"
    with pytest.raises(ValueError, match="physical solver or policy bindings"):
        pressure.comparison_inputs(nominal, declaration("pressure-model", "<stock-avl-3.52>", fin=False))


def test_attempt_ids_and_seconds_do_not_mask_case_work_changes():
    def run(execution, shared_from, cases, counts, missing=()):
        row = dict(execution=execution, shared_from=shared_from, counts=counts, state={"status": "unresolved"})
        return dict(mission_result={"records": {"case": row}},
                    evidence={"case": {"attempts": dict.fromkeys(cases), "missing_native": missing}})

    first = run("dispatched", None, ["3"], {"native_s": 2.5, "process_starts": 1, "retries": 0})
    second = run("dispatched", None, ["99"], {"native_s": 9.5, "process_starts": 1})
    assert pressure.case_work_comparison(first, second)["changes"] == {}

    changed = run("reused", "source", [], {}, missing=["100"])
    comparison = pressure.case_work_comparison(first, changed)
    assert comparison == {"case_count": 1, "changed_case_count": 1, "changes": {"case": {
        "execution": {"nominal": "dispatched", "constrained": "reused"},
        "shared_from": {"nominal": None, "constrained": "source"},
        "counts": {"nominal": {"process_starts": 1}, "constrained": {}},
        "archived_attempts": {"nominal": 1, "constrained": 0},
        "missing_native_attempts": {"nominal": 0, "constrained": 1},
    }}}
    assert pressure.unresolved_cases(changed)["case"]["execution"] == "reused"
