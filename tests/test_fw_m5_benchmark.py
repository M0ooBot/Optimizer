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


def test_followup_fixes_all_non_scheduler_inputs_and_preserves_original_matrix():
    from tools import fw_m5_benchmark as m5
    from tools.fw_m4_public import audit_pairs

    original = m5.arm_declarations()
    assert original["queue-direct"] == {"mode": "queue", "switches": []}
    manifest = {"schema": "fw-m5-comparison-v1", "experiment": m5.FOLLOWUP,
                "arms": m5.arm_declarations(True)}
    rounds = list(m5.comparison_order(manifest))
    manifest["schedule"] = rounds
    assert len(rounds) == 4
    assert rounds[0][1] == rounds[2][1] == tuple(reversed(rounds[1][1]))
    assert rounds[1][1] == rounds[3][1]
    assert sum(len(row[1]) for row in rounds) == 16
    modes = {name: m5.scheduler_settings(arm, cpu_slots=8, memory_mib=12288, retained=True)
             for name, arm in manifest["arms"].items()}
    assert all(arm["switches"] == ["powered", "roll"] for arm in manifest["arms"].values())
    assert [mode["immediate_alias"] for mode in modes.values() if mode["mode"] == "queue"] == [False, True, True]
    assert [mode["prioritize_cg"] for mode in modes.values() if mode["mode"] == "queue"] == [False, False, True]
    assert {mode["available_power_cache"] for mode in modes.values()} == {m5.REQUEST_POWER_CACHE}
    assert list(audit_pairs(manifest))[:4] == [
        ("audit-cold-scheduler-recheck.json", "cold-worker-alias", "cold-phase-powered-roll"),
        ("audit-cold-alias-delivery.json", "cold-immediate-alias", "cold-worker-alias"),
        ("audit-cold-cg-priority.json", "cold-immediate-alias-promoted-cg", "cold-immediate-alias"),
        ("audit-cold-combined-follow-up.json", "cold-immediate-alias-promoted-cg", "cold-worker-alias"),
    ]


def test_historical_followup_manifest_keeps_the_three_arm_audits():
    from tools import fw_m5_benchmark as m5
    from tools.fw_m4_public import audit_pairs

    manifest = {"schema": "fw-m5-comparison-v1", "experiment": m5.THREE_ARM_FOLLOWUP}
    manifest["schedule"] = list(m5.comparison_order(manifest))
    assert sum(len(arms) for _, arms in manifest["schedule"]) == 12
    assert "phase-powered-roll" not in manifest["schedule"][0][1]
    assert all("scheduler-recheck" not in name for name, _, _ in audit_pairs(manifest))


def test_new_followup_has_one_change_per_paired_arm():
    from tools import fw_m5_benchmark as m5

    arms = m5.followup_arms("candidate-pin")
    manifest = {"experiment": m5.M5_FOLLOWUP, "arms": dict(reversed(list(arms.items())))}
    rounds = dict(m5.comparison_order(manifest))
    assert rounds["cold"] == ("promoted-stock", "earlier-cruise", "fresh-workers", "native-avl")
    assert rounds["warm-1"] == rounds["warm-3"] == rounds["cold"][::-1]
    assert rounds["warm-2"] == rounds["cold"]
    assert list(m5.comparison_pairs(manifest).values()) == [("promoted-stock", candidate)
                                                            for candidate in rounds["cold"][1:]]
    settings = {name: m5.scheduler_settings(arm, cpu_slots=8, memory_mib=12288, retained=True)
                for name, arm in arms.items()}
    promoted = settings["promoted-stock"]
    assert settings["earlier-cruise"] == promoted | {"earlier_cruise_parents": True}
    assert settings["fresh-workers"] == promoted | {"retained": False}
    assert settings["native-avl"] == promoted
    assert arms["native-avl"]["avl_sha256"] == "candidate-pin"
    assert "native-avl" not in m5.followup_arms()


def test_run_promoted_stock_uses_selected_resources_and_arm_validation(tmp_path, monkeypatch):
    from contextlib import contextmanager
    import sys
    from tools import fw_m5_benchmark as m5

    cpu_set = {16, 17, 18, 19}
    output = tmp_path / "promoted"
    configured, requested, validated = [], [], []
    monkeypatch.setattr(m5.os, "sched_getaffinity", lambda pid: cpu_set, raising=False)
    monkeypatch.setattr(m5.m4, "configure", configured.append)

    @contextmanager
    def service(options):
        assert options is configured[0]
        yield "client", 0.25

    monkeypatch.setattr(m5, "service", service)
    monkeypatch.setattr(m5.m4, "request", lambda options, *transport: requested.append((options, transport)))
    monkeypatch.setattr(m5, "validate_sample", lambda folder, *, expected: validated.append((folder, expected)))
    monkeypatch.setattr(sys, "argv", [
        "benchmark", "run", "--inputs", str(tmp_path), "--avl", str(tmp_path / "avl"),
        "--flow5-worker", str(tmp_path / "flow5"), "--output", str(output), "--arm", "promoted-stock",
        "--cpus", "16,17,18,19", "--workers", "2", "--memory-mib", "4096",
    ])

    m5.main()
    (options, transport), = requested
    assert transport == ("client", 0.25)
    assert options.workers == 2
    assert options.m5_follow_up is True and options.native_avl_sha256 is None
    assert options.avl_sha256 == m5.m4.SOURCE_AVL_SHA256
    assert options.switches == ["powered", "roll"]
    assert options.scheduler == dict(mode="queue", cpu_slots=4, memory_mib=4096, retained=True,
                                     immediate_alias=True, prioritize_cg=True,
                                     available_power_cache=m5.REQUEST_POWER_CACHE)
    assert validated == [(output, options)]
