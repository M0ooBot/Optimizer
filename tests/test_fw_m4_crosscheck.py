"""Replay receipt checks on the actual frozen roster and small M4-format archives."""
from copy import deepcopy
import gzip
import io
import json
import tarfile

import pytest

from tools import fw_m4_crosscheck as review
from tools.fw_m4_benchmark import observation_targets


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf8")


def make_tar(path, members):
    with tarfile.open(path, "w:gz") as archive:
        for name, body in members.items():
            member = tarfile.TarInfo(name)
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
    return {key: review.digest(body) for key, body in members.items()}


@pytest.fixture
def campaign(tmp_path):
    run, m3_provenance, _ = review.load_m3(tmp_path)
    source_revision = review.REVIEWED_BARE_REVISION
    threads = {"OPENBLAS_NUM_THREADS": "1"}
    fixture = m3_provenance["inputs_sha256"]
    manifest = dict(
        schema="fw-m4-native-comparison-v2",
        arms={"disabled": {"switches": [], "flow5": True},
              "roll": {"switches": ["roll"], "flow5": True},
              "grid": {"switches": ["grid"], "flow5": True}},
        schedule=[["cold", ["disabled", "roll", "grid"]]],
        workers=5, cpus="18,19,20,21,22,23", mission_sha256=m3_provenance["mission_sha256"],
        avl_sha256=m3_provenance["avl_sha256"], flow5_sha256="b" * 64,
    )
    key = "warm-expected.launch.initial.off.roll.minus.low"
    for arm in ("disabled", "roll"):
        folder = tmp_path / f"cold-{arm}"
        folder.mkdir()
        sources = make_tar(folder / "source.tar.gz", {"src/planeopt/fw_successor_avl.py": b"test source"})
        sources |= make_tar(folder / "m4-source.tar.gz", {"tools/fw_m4_benchmark.py": b"test harness"})
        manifest["binding"] = dict(
            source_revision=source_revision, fixture_sha256=fixture,
            flow5_runtime_sha256={}, threads=threads, dependency_records=[], python="test", kernel="test",
            source_protocol_sha256=sources | {"pyproject.toml": review.digest(
                (review.ROOT / "pyproject.toml").read_bytes())},
        )
        switches = manifest["arms"][arm]["switches"]
        stamp = dict(
            schema="fw-m4-expanded-provenance-v1", source_revision=source_revision,
            inputs_sha256=fixture, mission_sha256=manifest["mission_sha256"],
            avl_sha256=manifest["avl_sha256"], workers=5, affinity=[18, 19, 20, 21, 22, 23],
            flow5_enabled=True, flow5_sha256=manifest["flow5_sha256"], flow5_runtime_sha256={},
            switches=switches, threads=threads,
            source_status=[], dependencies=[], python="test", kernel="test", tracked_patch_sha256=review.digest(b""), source_sha256=sources,
        )
        write_json(folder / "provenance.json", stamp)
        (folder / "tracked.patch.gz").write_bytes(gzip.compress(b""))
        result = deepcopy(run)
        mission = result["mission_result"]
        mission["identity_data"]["solver"]["model_sha256"] = "d" * 64
        mission["identity"] = review.fingerprint(mission["identity_data"])
        result.update(schema="fw-m4-expanded-benchmark-v1", switches=switches,
                      flow5=dict(enabled=True, selection={}, counts={}, comparisons={},
                                 mission_identity=mission["identity"]),
                      full_routine_measured=True, reservations={})
        if arm == "roll":
            changed = result["mission_result"]["records"][key]
            changed["state"]["pitch_deg"] += .3
            changed["state"]["required_roll_deg"] += .3
            changed["state"]["travel_margin_deg"] -= .3
            changed["state"]["status"] = "unresolved"
            hash_value = review.fingerprint(changed["state"])
            changed["observation_hashes"] = dict(full=hash_value, summary=hash_value)
        body = gzip.compress(json.dumps(result).encode())
        (folder / "result.json.gz").write_bytes(body)
        receipt = review.digest(body)
        event = dict(event="result", sha256=receipt, received_s=42., at=41., publication_s=.1,
                     server_tree_cpu_s=16., worker_occupied_s={})
        write_json(folder / "client-events.jsonl", event)
        write_json(folder / "work-reservations.json", {})
        write_json(folder / "client.json", dict(
            result_sha256=receipt, receipt_s=42., label=folder.name, first_s={"result": 42.},
            targets=observation_targets({"result": 42.}, 42., True),
            committed_s=41., submitted_monotonic=0., committed_reply_delivery_s=1.,
            publication_s=.1, max_case_delivery_s=None,
            resources={"server_tree_cpu_s": 16., "worker_occupied_s": {}}))
    write_json(tmp_path / "comparison.json", manifest)
    return tmp_path, key


def test_receipts_distinguish_direct_and_approximation_from_missing_cfd(campaign):
    path, signed_case = campaign
    summary = review.build_review(path, "cold", "separate", path / "review", "2026-12-14")
    assert not summary["reviewed_unique_bare_cases"]
    assert summary["pending"] == {"grid": "No committed sample receipt"}
    direct, arm = (summary["arms"][name] for name in ("disabled", "roll"))
    assert direct["model_sha256"] == "d" * 64
    assert direct["model_sha256"] != summary["mission_method"]["model_sha256"]
    assert direct["stability"]["W6"]["counts"]["fail"] == 24
    assert direct["stability"]["W12"]["counts"]["fail"] == 24
    assert direct["counts"]["finned_cfd_missing"] == 125
    assert direct["counts"]["held_out_reviewed"] == 7
    assert direct["current_direct_vs_m3"]["cases"][signed_case]["state_status"] == "unchanged"
    comparison = arm["approximation_vs_current_direct"]
    row = comparison["cases"][signed_case]
    assert row["bands"]["required_roll_deg"]["status"] == "outside"
    assert row["roll_margin_delta_deg"] == pytest.approx(-.3)
    assert row["decision_changed"]
    assert arm["source"]["path"] == "../cold-roll/result.json.gz"
    assert arm["flow5_separate"]["candidate"]["enabled"]
    assert all(result["dynamic_match"] == "missing" for result in direct["independent_dynamics"].values())
    assert "grid**. No committed sample receipt" in review.markdown(summary, "recurring.json")


def test_mutated_source_or_result_is_refused(campaign):
    path, _ = campaign
    direct = path / "cold-disabled"
    results = direct / "result.json.gz"
    original = results.read_bytes()
    results.write_bytes(original + b"x")
    with pytest.raises(ValueError, match="Hash mismatch for result"):
        review.build_review(path, "cold", "separate", path / "review", "2026-12-14")
    results.write_bytes(original)
    make_tar(direct / "source.tar.gz", {"src/planeopt/fw_successor_avl.py": b"changed source"})
    with pytest.raises(ValueError, match="Conflicting archived source hashes"):
        review.build_review(path, "cold", "separate", path / "review", "2026-12-14")


def test_entry_bare_reference_is_one_point_two_grids(tmp_path):
    bare = review.build_entry(tmp_path)["bare"]
    assert (bare["state"]["alpha_deg"], bare["state"]["pitch_deg"], bare["state"]["roll_deg"]) == (4., 0., 0.)
    assert bare["condition"]["fins"] is False
    assert list(bare["grids"]) == ["OpenFOAM, 438k", "OpenFOAM, 719k"]
    assert bare["difference_from_cfd"]["OpenFOAM, 719k"]["total_n"] == pytest.approx(-.45786124)
    assert bare["fine_minus_coarse"]["lift_pct"] == pytest.approx(9.38154423)


def test_public_store_uses_verified_receipts(campaign):
    from contextlib import ExitStack

    from tools.fw_m4_public import SCHEMA
    from tools.fw_m4_public_store import Store, commit

    path, _ = campaign
    root = path / "public"
    (root / "chunks").mkdir(parents=True)
    offers = review.read_json(path / "comparison.json")
    release = dict(schema=SCHEMA, reference=None, chunks={}, objects={}, campaigns={})
    with ExitStack() as stack:
        store = Store(root, None, release, stack)
        comparison_key = store.put((path / "comparison.json").read_bytes())
        public = dict(
            metadata={"comparison.json": {"public": comparison_key, "original": comparison_key}},
            source={"pyproject.toml": {
                "original": offers["binding"]["source_protocol_sha256"]["pyproject.toml"],
                "public": store.put((review.ROOT / "pyproject.toml").read_bytes())}},
            samples={},
        )
        for label in ("cold-disabled", "cold-roll"):
            files = {file.name: store.put(file.read_bytes()) for file in (path / label).iterdir()}
            result = json.loads(gzip.decompress((path / label / "result.json.gz").read_bytes()))
            identity = result["mission_result"]["identity"]
            original = files | {name: review.read_json(review.M3 / "release.json")["files_sha256"][name]
                                for name in set(result["blob_index"].values())}
            public["samples"][label] = dict(
                files=files, original=original, source_changes={}, mission_identities=[identity, identity],
                original_blobs=result["blob_index"], changed_blobs={})
        release["campaigns"]["separate"] = public
        store.flush()
        commit(root, release)
    result = review.build_review(root, "cold", "separate", path / "review", "2026-12-14",
                                 public_campaign="separate")
    arm = result["arms"]["roll"]
    assert result["campaign"] == "../public/release.json"
    assert arm["source"]["sample"] == "cold-roll"
    assert arm["source"]["result_sha256"] == public["samples"]["cold-roll"]["files"]["result.json.gz"]


def test_reuse_requires_reviewed_revision_and_method_hash(tmp_path, monkeypatch):
    frozen, _, _ = review.load_m3(tmp_path)
    entry = review.build_entry(tmp_path)
    method = {"src/planeopt/fw_successor_avl.py": review.digest(b"fixed-state method")}
    monkeypatch.setattr(review, "BARE_METHOD_SHA", review.fingerprint(method))
    source = dict(source_revision=review.REVIEWED_BARE_REVISION, source_hashes=method)
    assert review.bare_reuse(frozen, source, entry)["status"] == "reused unchanged"
    assert review.bare_reuse(frozen, source | {"source_revision": "unreviewed"}, entry)["status"] == "unresolved binding"
    assert review.bare_reuse(frozen, source | {"source_hashes": {}}, entry)["status"] == "unresolved binding"


def test_diagnostic_seed_does_not_change_verified_physical_state(campaign):
    path, signed_case = campaign
    frozen, _, _ = review.load_m3(path)
    row = frozen["mission_result"]["records"][signed_case]
    prior = review.case_values(frozen, row)
    variant = deepcopy(row)
    variant["state"]["diagnostic_common_roll_deg"] = .75
    variant["state"]["reduction_estimate"] = {"required_roll_deg": 3.4}
    now = review.case_values(frozen, variant)
    assert review.compare_values(prior, now)["state_status"] == "unchanged"
    variant["state"]["pitch_deg"] += .1
    assert review.compare_values(prior, review.case_values(frozen, variant))["state_status"] == "changed"


def test_project_hash_fallback_only_normalizes_line_endings():
    frozen = b"[build-system]\nrequires = []\n"
    expected = review.digest(frozen)
    assert review.matches_project_metadata(frozen, expected)
    assert review.matches_project_metadata(frozen.replace(b"\n", b"\r\n"), expected)
    assert not review.matches_project_metadata(frozen.replace(b" = ", b"=\r\n"), expected)
