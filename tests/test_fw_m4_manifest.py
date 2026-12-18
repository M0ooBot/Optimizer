from contextlib import ExitStack
import gzip
import hashlib
import json

import pytest

from tools import fw_m4_manifest as manifest
from tools.fw_m3_benchmark_evidence import encoded
from tools.fw_m4_public import SCHEMA as PUBLIC_SCHEMA
from tools.fw_m4_public_store import Store


REVISION = "a" * 40
RESULT = "b" * 64
MISSION = "c" * 64


def write(root, name, data):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def write_json(root, name, value):
    return write(root, name, encoded(value) + b"\n")


def campaign(name, store):
    if name == "single":
        arms = {"disabled": dict(switches=[], flow5=True)}
        arms.update({arm: dict(switches=[arm], flow5=True) for arm in manifest.SWITCHES})
    else:
        arms = {"disabled": dict(switches=[], flow5=False), "flow5": dict(switches=[], flow5=True)}
    normal = list(arms)
    alternate = normal[1:] + normal[:1]
    configuration = dict(schema="fw-m4-native-comparison-v2", arms=arms,
                         schedule=[[phase, alternate if phase == "warm-2" else normal]
                                   for phase in manifest.ROUNDS],
                         cpus="0,1", workers=1, mission_sha256=MISSION, avl_sha256=RESULT,
                         flow5_sha256=RESULT, binding=dict(
                             source_revision=REVISION, memory_total_bytes=1, source_protocol_sha256={},
                             dependency_records=[], fixture_sha256={}, executable_sha256=RESULT,
                             python="3.12", kernel="test", threads={}, flow5_runtime_sha256={"test": RESULT}))
    labels = manifest.schedule_labels(name, configuration)
    public = store.put(encoded(configuration))
    metadata = {"comparison.json": dict(original=public, public=public)}
    samples, table_samples, comparisons = {}, {}, {}
    for phase, names in configuration["schedule"]:
        for arm in names:
            label = f"{phase}-{arm}"
            samples[label] = dict(original={"result.json.gz": RESULT}, mission_identities=[MISSION, MISSION],
                                  files={key: public for key in manifest.PUBLIC_FILES})
            table_samples[label] = dict(result_sha256=RESULT, mission_identity=MISSION, arm=arm, round=phase)
            comparisons[label] = {}
            if arm != "disabled":
                filename = f"audit-{label}.json"
                metadata[filename] = dict(original=public, public=public)
    receipts = store.put(encoded({label: dict(label=label, result_sha256=public) for label in labels}))
    metadata["samples.json"] = dict(original=receipts, public=receipts)
    metadata["comparison-timing.json"] = dict(original=public, public=public)
    return (dict(original=public, schedule=labels, samples=samples, metadata=metadata),
            dict(configuration=manifest.campaign_configuration(configuration), samples=table_samples, comparisons=comparisons,
                 pending=[], arms=arms))


@pytest.fixture
def evidence(tmp_path):
    study = tmp_path / manifest.STUDY
    for name in manifest.REQUIRED:
        write(study, name, b"fixture\n")
    write_json(study, "cfd/span-results.json", dict(source_revision=REVISION))
    write(study, "flow5/manifest.sha256", b"")
    write_json(study, "flow5/provenance.json", {key: REVISION for key in manifest.FLOW_SOURCE_KEYS})
    m3_release = manifest.REFERENCE / "release.json"
    write_json(tmp_path, m3_release, dict(original_sha256={"result.json.gz": RESULT},
                                         original_mission_identity=MISSION, portable_mission_identity=MISSION,
                                         files_sha256={"result.json.gz": RESULT}))
    m3_result = manifest.REFERENCE / "result.json.gz"
    write(tmp_path, m3_result, b"fixture\n")
    portable = manifest.fingerprint(tmp_path, m3_result.as_posix())["sha256"]
    contract = json.loads((tmp_path / m3_release).read_bytes())
    contract["files_sha256"]["result.json.gz"] = portable
    write_json(tmp_path, m3_release, contract)
    write_json(tmp_path, manifest.M3_MANIFEST, dict(artifacts=[
        manifest.fingerprint(tmp_path, path.as_posix()) for path in (m3_release, m3_result)
    ]))

    release_dir = study / "release"
    (release_dir / "chunks").mkdir()
    release = dict(schema=PUBLIC_SCHEMA, reference=None, campaigns={}, chunks={}, objects={})
    tables = dict(schema="fw-m4-release-evidence-v1", campaigns={}, standalone_controls={},
                  m3=dict(result_sha256=RESULT, mission_identity=MISSION))
    with ExitStack() as stack:
        store = Store(release_dir, None, release, stack)
        for name in sorted(manifest.REQUIRED_CAMPAIGNS):
            release["campaigns"][name], tables["campaigns"][name] = campaign(name, store)
        store.commit()
    for name, table in tables["campaigns"].items():
        for label, comparisons in table["comparisons"].items():
            sample = table["samples"][label]
            baselines = {"m3": "M3 expanded cold"}
            if sample["arm"] != "disabled":
                baselines["disabled"] = f"{sample['round']}-disabled"
            for reference, baseline in baselines.items():
                filename = f"{name}-{label}-vs-{reference}.json.gz"
                dense = gzip.compress(encoded(dict(results=[baseline, label])), mtime=0)
                write(study, f"results/{filename}", dense)
                comparisons[reference] = dict(file=filename, sha256=hashlib.sha256(dense).hexdigest())
    write_json(study, manifest.TABLES, tables)
    return tmp_path, study, release, tables


def test_streaming_normalizes_cross_block_crlf_and_preserves_binary(tmp_path, monkeypatch):
    monkeypatch.setattr(manifest, "BLOCK_SIZE", 4)
    raw = b"abc\r\ndef\rgh\r"
    normalized = b"abc\ndef\rgh\r"
    for name, expected in (("a.json", normalized), (".gitattributes", normalized),
                           ("upstream.patch", raw), ("file.zip", raw)):
        write(tmp_path, name, raw)
        stamp = manifest.fingerprint(tmp_path, name)
        assert stamp["bytes"] == len(expected)
        assert stamp["sha256"] == hashlib.sha256(expected).hexdigest()


def test_complete_inventory_and_added_file(evidence):
    root, study, _, _ = evidence
    record = manifest.build(root)
    assert record["status"] == "complete"
    assert record["campaigns"] == {"flow-control": {"scheduled": 8, "published": 8},
                                   "single": {"scheduled": 20, "published": 20}}
    paths = [entry["path"] for entry in record["artifacts"]]
    assert paths == sorted(paths)
    assert manifest.verify(root, record) == len(paths)
    write(study, "new.md", b"addition\n")
    with pytest.raises(ValueError, match="/new.md"):
        manifest.verify(root, record)


def test_partial_requires_explicit_mode_and_records_unpublished_campaign(evidence):
    root, study, release, _ = evidence
    release["campaigns"].pop("flow-control")
    with ExitStack() as stack:
        Store(study / "release", None, release, stack).commit()
    draft = manifest.build(root, partial=True)
    assert "published campaign flow-control" in draft["missing"]
    assert manifest.verify(root, draft, partial=True) == len(draft["artifacts"])
    with pytest.raises(ValueError, match="completion status"):
        manifest.verify(root, draft)
    with pytest.raises(ValueError, match="published campaign flow-control"):
        manifest.build(root)


def test_detects_chunk_mutation_and_untracked_chunks(evidence):
    root, study, _, _ = evidence
    chunk = study / "release" / "chunks" / "00000.zip"
    original = chunk.read_bytes()
    chunk.write_bytes(original + b"x")
    with pytest.raises(ValueError, match="chunk digest"):
        manifest.build(root, partial=True)
    chunk.write_bytes(original)
    write(study, "release/chunks/99999.zip", b"stray")
    with pytest.raises(ValueError, match="chunk inventory"):
        manifest.build(root)


def test_checks_original_results_and_source(evidence):
    root, study, _, tables = evidence
    table = tables["campaigns"]["single"]
    sample = table["samples"]["cold-grid"]
    sample["result_sha256"] = "d" * 64
    write_json(study, manifest.TABLES, tables)
    with pytest.raises(ValueError, match="Summary sample identity differs for single/cold-grid"):
        manifest.build(root)
    sample["result_sha256"] = RESULT
    table["configuration"]["binding"]["source_revision"] = "b" * 40
    write_json(study, manifest.TABLES, tables)
    with pytest.raises(ValueError, match="Summary campaign configuration differs"):
        manifest.build(root)


@pytest.mark.parametrize("keep_index", [False, True])
def test_partial_accepts_missing_or_subset_of_receipt_index(evidence, keep_index):
    root, study, release, _ = evidence
    release_dir = study / "release"
    metadata = release["campaigns"]["single"]["metadata"]
    with ExitStack() as stack:
        store = Store(release_dir, None, release, stack)
        if keep_index:
            entry = metadata["samples.json"]
            receipts = json.loads(store.fetch(entry["public"]))
            receipts.pop("cold-grid")
            entry["public"] = store.put(encoded(receipts))
        else:
            metadata.pop("samples.json")
        store.commit()
    draft = manifest.build(root, partial=True)
    assert "indexed receipt single/cold-grid" in draft["missing"]
    with pytest.raises(ValueError, match="indexed receipt single/cold-grid"):
        manifest.build(root)


@pytest.mark.parametrize("phase", manifest.ROUNDS)
def test_schedule_enforces_control_order(evidence, phase):
    _, _, _, tables = evidence
    configuration = tables["campaigns"]["flow-control"]["configuration"]
    order = next(order for round_name, order in configuration["schedule"] if round_name == phase)
    order.reverse()
    with pytest.raises(ValueError, match="place the disabled control"):
        manifest.schedule_labels("flow-control", configuration)


@pytest.mark.parametrize(("key", "value"), [("cpus", "0"), ("workers", 2), ("mission_sha256", "e" * 64)])
def test_summary_requires_public_comparison_configuration(evidence, key, value):
    root, study, _, tables = evidence
    tables["campaigns"]["single"]["configuration"][key] = value
    write_json(study, manifest.TABLES, tables)
    with pytest.raises(ValueError, match="Summary campaign configuration differs"):
        manifest.build(root, partial=True)


@pytest.mark.parametrize(("key", "value"), [("arm", "disabled"), ("round", "warm-2")])
def test_summary_validates_sample_arm_and_round(evidence, key, value):
    root, study, _, tables = evidence
    cold = tables["campaigns"]["single"]["samples"]["cold-grid"]
    cold[key] = value
    write_json(study, manifest.TABLES, tables)
    with pytest.raises(ValueError, match="Summary sample arm or round differs for single/cold-grid"):
        manifest.build(root, partial=True)


def test_summary_requires_disabled_pair_from_schedule(evidence):
    root, study, _, tables = evidence
    tables["campaigns"]["single"]["comparisons"]["cold-grid"].pop("disabled")
    write_json(study, manifest.TABLES, tables)
    draft = manifest.build(root, partial=True)
    assert "summary comparison single/cold-grid/disabled" in draft["missing"]


def test_partial_rejects_wrong_indexed_receipt(evidence):
    root, study, release, _ = evidence
    release_dir = study / "release"
    entry = release["campaigns"]["single"]["metadata"]["samples.json"]
    with ExitStack() as stack:
        store = Store(release_dir, None, release, stack)
        receipts = json.loads(store.fetch(entry["public"]))
        receipts["cold-grid"]["result_sha256"] = "f" * 64
        entry["public"] = store.put(encoded(receipts))
        store.commit()
    with pytest.raises(ValueError, match="Public receipt identity differs for single/cold-grid"):
        manifest.build(root, partial=True)


@pytest.mark.parametrize("replace_fails", [False, True])
def test_atomic_closes_temporary_file_before_replacing(tmp_path, monkeypatch, replace_fails):
    from tools import fw_m3_benchmark_evidence

    destination = write(tmp_path, "manifest.json", b"old")
    open_temp = fw_m3_benchmark_evidence.NamedTemporaryFile
    replace_path = type(destination).replace
    streams = []

    def record_open(*args, **kwargs):
        stream = open_temp(*args, **kwargs)
        streams.append(stream)
        return stream

    def replace(source, target):
        assert streams[0].closed
        if replace_fails:
            raise PermissionError("simulated rename failure")
        return replace_path(source, target)

    monkeypatch.setattr(fw_m3_benchmark_evidence, "NamedTemporaryFile", record_open)
    monkeypatch.setattr(type(destination), "replace", replace)
    if replace_fails:
        with pytest.raises(PermissionError, match="simulated rename failure"):
            fw_m3_benchmark_evidence.atomic(destination, b"new")
    else:
        fw_m3_benchmark_evidence.atomic(destination, b"new")
    assert destination.read_bytes() == (b"old" if replace_fails else b"new")
    assert list(tmp_path.iterdir()) == [destination]


def test_rejects_swapped_pair_records_with_valid_digests(evidence):
    root, study, _, tables = evidence
    comparisons = tables["campaigns"]["single"]["comparisons"]
    cold = comparisons["cold-grid"]
    warm = comparisons["warm-1-grid"]
    cold["disabled"], warm["disabled"] = warm["disabled"], cold["disabled"]
    write_json(study, manifest.TABLES, tables)
    with pytest.raises(ValueError, match="Results comparison filename differs"):
        manifest.build(root, partial=True)


@pytest.mark.parametrize("results", [["warm-1-disabled", "cold-grid"], ["cold-disabled", "cold-roll"]])
def test_rejects_wrong_pair_labels_in_correct_filename(evidence, results):
    root, study, _, tables = evidence
    pair = tables["campaigns"]["single"]["comparisons"]["cold-grid"]["disabled"]
    dense = gzip.compress(encoded(dict(results=results)), mtime=0)
    write(study, f"results/{pair['file']}", dense)
    pair["sha256"] = hashlib.sha256(dense).hexdigest()
    write_json(study, manifest.TABLES, tables)
    with pytest.raises(ValueError, match="Results comparison labels differ"):
        manifest.build(root, partial=True)


def test_checks_standalone_pair_sample_alias(evidence):
    root, study, _, tables = evidence
    filename = "control-component-vs-m3.json.gz"
    control = {"comparisons": {"m3": {"file": filename}}}
    tables["standalone_controls"]["component"] = control
    for label in ("component", "other"):
        dense = gzip.compress(encoded(dict(results=["M3 expanded cold", label])), mtime=0)
        write(study, f"results/{filename}", dense)
        control["comparisons"]["m3"]["sha256"] = hashlib.sha256(dense).hexdigest()
        write_json(study, manifest.TABLES, tables)
        if label == "component":
            assert manifest.build(root)["status"] == "complete"
        else:
            with pytest.raises(ValueError, match="Results comparison labels differ"):
                manifest.build(root)
