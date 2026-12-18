import pytest

from tools.fw_m5_report import critical_path, pool_intervals, queued_nodes


def task(dependencies, ready, submit, start, finish, settled, kind="case"):
    return dict(dependencies=dependencies, ready_at=ready, submitted_at=submit,
                started_at=start, worker_finished_at=finish, completed_at=settled, kind=kind)


def test_queue_path_includes_work_wait_and_diagnostic_tail_without_overlap():
    main = task([], 103, 104, 105, 110, 112)
    independent = task([], 103, 103, 104, 106, 107)
    follow = task(["main", "independent"], 113, 114, 116, 118, 119)
    flow = task(["follow"], 120, 121, 122, 125, 126, "flow")
    nodes = {"main": main, "independent": independent, "follow": follow, "flow": flow}
    result = critical_path(nodes, submitted=100, committed=128, received=130)
    assert [stage["job"] for stage in result["stages"]] == ["main", "follow", "flow"]
    assert result["stages"][1]["slot_wait_s"] == 2
    assert result["stages"][-1]["work_s"] == 3
    explained = sum(value for stage in result["stages"] for key, value in stage.items()
                    if key.endswith("_s") and key != "completed_s")
    assert explained + result["post_work_to_commit_s"] + result["delivery_s"] == 30


def test_matching_pool_slots_across_eviction_uses_numerical_worker_identity():
    events = [
        dict(event="pool_start", slot_pid=11, job="('flow5', 'cruise')", at=10),
        dict(event="pool_finish", slot_pid=11, worker_pid=15, job="('flow5', 'cruise')", at=20),
        dict(event="pool_reset", slot_pid=11, at=21),
        dict(event="pool_start", slot_pid=11, job="('flow5', 'climb')", at=30),
        dict(event="pool_finish", slot_pid=11, worker_pid=18, job="('flow5', 'climb')", at=40),
    ]
    pool = pool_intervals(events)
    trace = {"dependency_trace": {
        "flow5.cruise": dict(kind="flow"),
        "flow5.climb": dict(kind="flow"),
    }}
    nodes = queued_nodes(trace, pool)
    assert nodes["flow5.cruise"]["worker_pid"] == 15
    assert nodes["flow5.climb"]["worker_pid"] == 18
    assert nodes["flow5.climb"]["worker_finished_at"] == 40


def test_critical_path_rejects_missing_or_inconsistent_commit():
    with pytest.raises(ValueError, match="timestamps"):
        critical_path({"late": task([], 0, 0, 0, 3, 4)}, submitted=0, committed=3, received=4)



def test_invalid_timestamp_in_noncritical_task_is_detected():
    tasks = {"late": task([], 0, 0, 1, 2, 4), "bad": task([], 0, 2, 1, 2, 3)}
    with pytest.raises(ValueError, match="timestamps at bad"):
        critical_path(tasks, submitted=0, committed=5, received=6)


def test_scheduler_wait_includes_noncritical_work_and_contention():
    from tools.fw_m5_report import scheduler_wait

    tasks = {
        "main": dict(task([], 1, 2, 2, 15, 15), priority=1),
        "waiting": dict(task([], 1, 8, 8, 9, 9), priority=5, first_contention_at=1),
    }
    records = {key: {"phase": "cruise"} for key in tasks}
    assert critical_path(tasks, submitted=0, committed=16, received=17)["stages"][0]["job"] == "main"
    waits = scheduler_wait(tasks, records)
    assert waits[1]["max_wait_job"] == "waiting"
    assert waits[1]["max_wait_s"] == 7
    assert waits[1]["observed_contention_jobs"] == 1


def test_pair_audit_rejects_stale_decision_even_with_same_receipt_targets(tmp_path, monkeypatch):
    from tools import fw_m4_benchmark_comparison, fw_m5_gates
    from tools.fw_m3_benchmark_evidence import encoded
    from tools.fw_m5_report import verified_pair

    monkeypatch.setattr(fw_m4_benchmark_comparison, "audit", lambda *_, **__: dict(decision="fail"))
    monkeypatch.setattr(fw_m5_gates, "review", lambda *_, **__: dict(qualifies=False))
    stale = tmp_path / "audit.json"
    stale.write_bytes(encoded(dict(decision="pass", review={"qualifies": True}, timing_targets=[{}, {}])))
    inputs = [({"flow5": {"comparisons": {}}}, {}, {"targets": {}, "result_sha256": str(index)})
              for index in range(2)]
    with pytest.raises(ValueError, match="Saved pair audit differs"):
        verified_pair(stale, inputs, scheduling=False)


def test_diagnostic_gate_detects_changed_warning_and_vsm_support():
    from tools.fw_m5_report import diagnostic_changes

    before = {"case_id": "cruise", "pitch_discrepancy": True}
    after = {"case_id": "cruise", "pitch_discrepancy": False}
    expected = {"samples": [{"id": "sweep:8", "operating_supported": True}]}
    actual = {"samples": [{"id": "sweep:8", "operating_supported": False}]}
    paired = {
        "flow5": {"direct": {"comparisons": {"cruise": before}},
                  "candidate": {"comparisons": {"cruise": after}}},
        "vsm": {"direct": expected, "candidate": actual},
    }
    assert diagnostic_changes(paired) == {"flow5.cruise": [before, after], "vsm": [expected, actual]}


def test_provenance_rejects_a_sample_with_stale_worker_settings(tmp_path):
    import gzip
    from hashlib import sha256
    from tools.fw_m3_benchmark_evidence import encoded
    from tools.fw_m5_report import verify_provenance

    manifest = {
        "source": dict(source_revision="pinned", threads={"OMP_NUM_THREADS": "1"}, fixture_sha256={},
                       flow5_runtime_sha256={}, python="pinned", kernel="pinned", source_protocol_sha256={}),
        "cpus": [0, 1], "workers": 2, "mission_sha256": "mission", "avl_sha256": "avl",
        "flow5_sha256": "flow",
    }
    stamp = dict(manifest["source"], affinity=[0, 1], workers=1, inputs_sha256={},
                 mission_sha256="mission", avl_sha256="avl", flow5_sha256="flow",
                 source_sha256={}, scheduler={"mode": "queue"}, switches=[],
                 source_status=[], tracked_patch_sha256=sha256(b"").hexdigest())
    (tmp_path / "provenance.json").write_bytes(encoded(stamp))
    (tmp_path / "tracked.patch.gz").write_bytes(gzip.compress(b""))
    with pytest.raises(ValueError, match="workers"):
        verify_provenance(tmp_path, manifest, dict(scheduler={"mode": "queue"}, switches=[]))


def test_missing_pitch_uses_gate_finding_without_requiring_a_saved_audit(tmp_path, monkeypatch):
    from tools import fw_m4_benchmark_comparison, fw_m5_gates, fw_m5_report

    monkeypatch.setattr(fw_m4_benchmark_comparison, "audit", lambda *_, **__: {})

    def fake_review(_, inputs, __, **_opts):
        assert inputs[0]["flow5"]["comparisons"]["climb"]["pitch_discrepancy"] is False
        return {"disqualifiers": [], "qualifies": True}

    monkeypatch.setattr(fw_m5_gates, "review", fake_review)
    monkeypatch.setattr(fw_m5_report, "pair_summary", lambda pair: pair["review"])
    unresolved = dict(case_id="climb-case", status="unresolved")
    raw = {"flow5": {"comparisons": {"climb": unresolved}}}
    result = fw_m5_report.verified_pair(tmp_path / "missing-audit.json", [
        (raw, {}, {"targets": {}, "result_sha256": str(index)}) for index in range(2)
    ], scheduling=False)
    assert result["qualifies"] is False
    assert result["audit_sha256"] is None
    assert result["disqualifiers"][0]["case_id"] == "climb-case"
    assert "pitch_discrepancy" not in unresolved


def test_followup_detects_changed_repeat_diagnostic_measurements():
    from tools.fw_m5_gates import diagnostic_numerical_changes

    diagnostic = {
        "flow5": {
            "direct": {"comparisons": {"cruise": {"pitch_difference_nm": -0.2}}},
            "candidate": {"comparisons": {"cruise": {"pitch_difference_nm": -0.21}}},
        },
        "vsm": {
            "direct": {"samples": [{"id": "point", "cl": 0.5}]},
            "candidate": {"samples": [{"id": "point", "cl": 0.5}]},
        },
    }
    assert diagnostic_numerical_changes(diagnostic) == {
        "flow5.cruise": {"pitch_difference_nm": [-0.2, -0.21]},
    }


def test_flow5_parity_validates_source_identity_and_only_normalizes_capture_local_fields(monkeypatch):
    from planeopt import fw_successor_flow
    from tools.fw_m5_gates import flow5_physical_parity

    def result(state, digest):
        selection = {"cruise": {"selected": {"case_id": "cruise", "state_id": state},
                                "eligible": [{"case_id": "cruise", "state_id": state}, {"case_id": "other"}]}}
        binding = dict(case_id="cruise", state_id=state, state_sha256=digest, speed_m_s=12.0)
        flow = dict(selection=selection, comparisons={"cruise": dict(
            binding=binding, case_id="cruise", pitch_discrepancy=True,
            artifacts={"direct/worker.log": digest, "direct/native/result.csv": "same"})})
        row = dict(state={"state_id": state}, observation_hashes={"full": digest})
        return dict(flow5=flow, mission={}, mission_result={"records": {"cruise": row}, "selection": selection})

    monkeypatch.setattr(fw_successor_flow, "select_flow5", lambda report, **_: report["selection"])
    first, second = result(1, "original"), result(2, "public")
    assert flow5_physical_parity([first, second]) == []
    second["flow5"]["comparisons"]["cruise"]["binding"]["state_sha256"] = "unbound"
    second["flow5"]["comparisons"]["cruise"]["artifacts"]["direct/native/result.csv"] = "different"
    second["flow5"]["selection"]["cruise"]["eligible"].reverse()
    issues = flow5_physical_parity([first, second])
    assert len(issues) == 3
    assert issues[-1]["changed_fields"] == ["artifacts"]
