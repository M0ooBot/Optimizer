from argparse import Namespace
import gzip
import json

from tools import fw_m4_benchmark as benchmark
from tools.fw_m4_benchmark_comparison import HELD_OUT, audit


ARCHIVE = benchmark.LEDGER.parent / "requests/expanded-cold"


def archived_result():
    with gzip.open(ARCHIVE / "result.json.gz") as stream:
        return json.load(stream)


def test_full_direct_archive_limits_and_offline_comparison():
    result = archived_result()
    roster = benchmark.frozen_roster(result["mission"])
    assert len(roster) == 147
    phases = (
        ("warm", [row for row in roster if row["primary"] and row["phase"] in benchmark.PHASES]),
        ("variations", [row for row in roster if not row["primary"] and row["phase"] in benchmark.PHASES]),
        ("grid", [row for row in roster if row["phase"] == "grid"]),
        ("roll", [row for row in roster if row["phase"] == "roll"]),
    )
    reservations = {name: benchmark.reserve_wave(name, roster, rows, result["mission"], None, ())
                    for name, rows in phases}
    benchmark.verify_limits(result["mission_result"], result["vsm"], reservations)
    diff = audit(result, result)
    assert len(diff["cases"]) == 147
    assert {key for key, row in diff["cases"].items() if row["held_out"]} == HELD_OUT
    assert not any(diff["disagreements"].values())
    assert diff["roll"]["direct_governing_case_measured"]


def test_pair_reuses_one_disabled_per_round_and_alternates():
    args = Namespace(flow5_control=False, flow5=True, arm=["roll", "grid,powered"], switches=frozenset())
    arms = benchmark.candidate_arms(args)
    assert list(benchmark.schedule(arms)) == [
        ("cold", ("disabled", "roll", "grid+powered")),
        ("warm-1", ("disabled", "roll", "grid+powered")),
        ("warm-2", ("roll", "grid+powered", "disabled")),
        ("warm-3", ("disabled", "roll", "grid+powered")),
    ]


def test_disabled_flow5_derives_both_selections_from_frozen_ledger(tmp_path):
    result = archived_result()
    args = Namespace(flow5=False, flow5_worker=None, output=tmp_path)
    flow5 = benchmark.flow_check(args, result["mission"], result["mission_result"], result["evidence"],
                                 lambda _: (_ for _ in ()).throw(AssertionError("unexpected dense read")))
    assert flow5["selection"]["cruise"]["selected"]["case_id"] == "warm-expected.cruise.pack_aft.level"
    assert flow5["selection"]["climb"]["selected"]["case_id"] == "warm-expected.launch.initial.steady"
    assert flow5["counts"]["native_invocations"] == 0
    benchmark.verify_flow5(flow5, tmp_path)
    assert not (tmp_path / "flow5").exists()


def test_dense_reuse_keeps_destination_binding():
    rows = {"source": {"id": "source", "condition": {"case": 1}},
            "shared": {"id": "shared", "condition": {"case": 2}, "shared_from": "source", "state": {}}}
    source = dict(rows["source"], state={"strips": [1, 2]})
    def fetch(key):
        assert key == "blob"
        return json.dumps(source).encode()
    keys = {"source": "blob", "shared": None}
    assert benchmark.dense_case(rows, keys, fetch, "absent") is None
    assert benchmark.dense_case(rows, keys, fetch, "shared") == dict(rows["shared"], state=source["state"])


def test_archived_flow5_reconstructs_and_rejects_changed_saved_value(tmp_path):
    import tarfile

    import pytest

    folder = benchmark.STUDY / "m4/flow5/correctness"
    saved = benchmark.read_json(folder / "result.json")
    with tarfile.open(folder / "native.tar.gz") as archive:
        archive.extractall(tmp_path, filter="data")
    for phase, observation in saved["comparisons"].items():
        native = tmp_path / "native" / phase
        pin = saved["worker_sha256"]
        assert benchmark.replay_flow5_observation(native, observation=observation, worker_sha256=pin) == "compared"
        with pytest.raises(ValueError, match="Replayed flow5 result differs"):
            benchmark.replay_flow5_observation(native, observation=dict(observation, lift_error_n=5),
                                               worker_sha256=pin)


def test_qualification_and_absolute_receipt_misses_are_separate():
    first = {"geometry": .01, "grid": 3, "aerodynamic": 61, "launch": 4}
    targets = benchmark.observation_targets(first, 301, True)
    assert targets["bound_geometry"]["status"] == "unmeasured"
    assert targets["preliminary_cg_stability"]["status"] == "unmeasured"
    assert targets["first_aerodynamic"]["status"] == targets["complete_routine"]["status"] == "missed"
    assert benchmark.observation_targets(first, 301, False)["complete_routine"]["status"] == "unmeasured"


def test_comparison_reports_cruise_outcomes_bands_and_vsm_evidence():
    result = archived_result()
    native = json.loads(benchmark.read_blob(ARCHIVE, result["blob_index"], result["vsm"]["blob"]))
    comparison = audit(result, result, native_vsm=[native, native])
    assert comparison["vsm"]["outcomes_agree"]
    assert comparison["vsm"]["direct"]["samples"]
    stability = comparison["cruise_stability"]
    assert set(stability) == {"W6", "W12"}
    for requirement, evidence in stability.items():
        assert len(evidence["cases"]) == 24
        assert not evidence["disqualifiers"]
        case = next(iter(evidence["cases"].values()))
        assert case["direct_assessment"] == "fail"
        assert case["metrics"]
