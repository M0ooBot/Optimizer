from tools.fw_m5_benchmark import cg_timings, schedule


def test_balanced_order_keeps_the_shared_arm_in_the_middle():
    rounds = dict(schedule())
    assert len(rounds) == 4
    assert rounds["cold"] == rounds["warm-2"] == tuple(reversed(rounds["warm-1"]))
    assert rounds["warm-1"] == rounds["warm-3"]
    assert all(order[1] == "queue-powered-roll" for order in rounds.values())


def test_pending_grid_cannot_count_as_complete_cg():
    first, last, cruise = "warm.grid.grid-0.off", "warm.grid.grid-8.off", "warm.cruise.off"
    records = {first: {"phase": "grid"}, last: {"phase": "grid"}, cruise: {"phase": "cruise"}}
    grid = {key: {"status": "supported", "W2": {"assessment": "marginal"}} for key in (first, last)}
    assessments = {cruise: {"W6": "fail", "W12": "unresolved"}}
    events = [
        dict(event="provisional_cg_stability", grid=grid, cruise=assessments, received_s=30),
        dict(event="preliminary_cg_stability", grid=grid | {last: {"status": "pending"}},
             cruise=assessments, received_s=31),
        dict(event="preliminary_cg_stability", grid=grid, cruise=assessments, received_s=120),
    ]
    assert cg_timings(events, records) == {
        "provisional_cg_stability": 30, "preliminary_cg_stability": 120,
    }


def test_rejects_committed_receipt_labeled_as_the_wrong_arm(tmp_path, monkeypatch):
    from argparse import Namespace
    import pytest
    from tools import fw_m5_benchmark as benchmark

    monkeypatch.setattr(benchmark.m4, "read_json", lambda _: {"label": "cold-queue-direct"})
    monkeypatch.setattr(benchmark.m4, "read_result", lambda *_: {
        "full_routine_measured": True, "scheduler": {"mode": "phase"}, "switches": [],
    })
    expected = Namespace(label="cold-queue-direct", scheduler={"mode": "queue"}, switches=[])
    with pytest.raises(ValueError, match="frozen comparison arm"):
        benchmark.validate_sample(tmp_path, expected=expected)


def test_rejects_tampered_worker_trace_before_accepting_committed_sample(tmp_path, monkeypatch):
    import pytest
    from tools import fw_m5_benchmark as benchmark

    (tmp_path / "worker-trace.json").write_text("{}")
    monkeypatch.setattr(benchmark.m4, "read_json", lambda _: {"label": "cold-queue-direct"})
    monkeypatch.setattr(benchmark.m4, "read_result", lambda *_: {
        "full_routine_measured": True, "scheduler": {"mode": "queue"}, "worker_trace_sha256": "0" * 64,
    })
    with pytest.raises(ValueError, match="Worker trace differs"):
        benchmark.validate_sample(tmp_path)
