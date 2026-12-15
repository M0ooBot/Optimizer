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
    with pytest.raises(ValueError, match="Committed"):
        critical_path({"late": task([], 0, 0, 0, 3, 4)}, submitted=0, committed=3, received=4)

