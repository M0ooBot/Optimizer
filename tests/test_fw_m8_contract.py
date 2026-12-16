from copy import deepcopy

import pytest

from tools.fw_m8.contract import ContractError, audit_exchange, audit_public_example, audit_public_exchange, read_example


@pytest.fixture(scope="module")
def pinned_exchange():
    try:
        _, preview, events, result = read_example()
    except FileNotFoundError as error:
        pytest.skip(str(error))
    return preview, events, result


@pytest.fixture
def exchange(pinned_exchange):
    return deepcopy(pinned_exchange)


def event(events, tag, **fields):
    return next(row for row in events if row["event"] == tag
                and all(row.get(key) == value for key, value in fields.items()))


def test_public_contract_exchange(exchange):
    preview, events, result = exchange
    summary = audit_exchange(preview, events, result)
    assert audit_public_example() == summary
    assert summary["case_support"] == {"direct": 4, "missing": 3, "excluded": 1}
    assert summary["terminal"] == "committed"
    assert summary["counters"] == {
        "logical_cases_planned": 8, "logical_cases_dispatched": 3, "logical_cases_accounted": 8,
        "native_processes_started": 3, "native_processes_reaped": 3,
        "native_operating_points_attempted": 3, "native_operating_points_completed": 2,
        "native_retries_started": 1, "native_reuses": 1, "estimates_published": 0,
    }


@pytest.mark.parametrize(("tag", "selector", "field", "change", "match"), [
    ("plan_ready", {}, "plan_fingerprint", "0" * 64, "inconsistent trace plan fingerprint"),
    ("native_started", {"attempt_id": "attempt-1"}, "work_id", "", "invalid work ID"),
    ("native_finished", {"attempt_id": "attempt-2"}, "work_id", "wrong", "finish work or method changed"),
    ("native_finished", {"attempt_id": "attempt-2"}, "attempt_id", "attempt-1", "duplicate native finish"),
    ("native_reused", {}, "source_id", "attempt-2", "unknown source"),
    ("native_reused", {}, "work_id", "work-aft", "alias work mismatch"),
    ("native_started", {"attempt_id": "attempt-3"}, "retry_of", "attempt-1", "reaped retryable failure"),
    ("case_accounted", {"case_id": "grid.aft.off"}, "source_ids", ["attempt-2"], "lacks returned native evidence"),
    ("case_accounted", {"case_id": "grid.forward.off"}, "source_ids", [], "alias did not resolve"),
    ("case_accounted", {"case_id": "cruise.flow5"}, "support", "direct", "declared omission changed"),
    ("case_accounted", {"case_id": "cruise.forward.level"}, "reason_code", "", "declared omission changed"),
    ("case_dispatched", {"case_id": "grid.aft.off"}, "case_id", "cruise.flow5", "declared omission dispatched"),
    ("observation", {"observation_id": "cg.2"}, "source_ids", ["unknown"], "invalid observation"),
    ("retraction", {}, "replacement_id", "never-observed", "missing replacement observation"),
])
def test_contract_trace_faults(exchange, tag, selector, field, change, match):
    preview, events, result = exchange
    event(events, tag, **selector)[field] = change
    with pytest.raises(ContractError, match=match):
        audit_exchange(preview, events, result)


@pytest.mark.parametrize("fault", ["count", "time", "sequence", "cleanup", "receipt-count", "receipt-fingerprint",
                                  "receipt-omission", "case-binding", "receipt-evidence", "no-native"])
def test_contract_rejects_accounting_and_receipt_faults(exchange, fault):
    preview, events, result = exchange
    if fault == "count":
        event(events, "native_reused")["counters"]["logical_cases_dispatched"] += 1
        match = "counters disagree"
    elif fault == "time":
        event(events, "native_reused")["elapsed_s"] = 0
        match = "nonmonotonic"
    elif fault == "sequence":
        event(events, "native_reused")["sequence"] = True
        match = "sequence"
    elif fault == "cleanup":
        index = events.index(event(events, "native_finished", attempt_id="attempt-3"))
        previous = events[index - 1]
        events[index:] = [events[-1] | {"sequence": index + 1, "counters": previous["counters"]}]
        match = "unreaped"
    elif fault == "receipt-count":
        result["work"]["actual"]["native_reuses"] = 2
        match = "work ledger"
    elif fault == "receipt-fingerprint":
        result["plan_fingerprint"] = "9" * 64
        match = "plan_fingerprint mismatch"
    elif fault == "receipt-omission":
        result["gaps"].pop()
        match = "omission ledger"
    elif fault == "case-binding":
        result["cases"][1]["condition"]["speed_m_s"] = 13
        match = "changed case binding"
    elif fault == "receipt-evidence":
        result["evidence"]["result"] += ".other"
        match = "evidence points"
    else:
        index = events.index(event(events, "native_started", attempt_id="attempt-2"))
        account = event(events, "case_accounted", case_id="grid.aft.off")
        previous = events[index - 1]
        events[index:] = [account | {"source_ids": [], "sequence": index + 1, "counters": previous["counters"]}]
        match = "lacks returned native evidence"
    with pytest.raises(ContractError, match=match):
        audit_exchange(preview, events, result)


def test_not_started_cannot_publish_result(exchange):
    preview, events, result = exchange
    stopped = [*events[:2], events[1] | {"sequence": 3, "event": "not_started",
                                        "reason_code": "deadline_before_dispatch"}]
    assert audit_exchange(preview, stopped, None)["terminal"] == "not_started"
    with pytest.raises(ContractError, match="uncommitted terminal"):
        audit_exchange(preview, stopped, result)


def test_partial_receipt_marks_unfinished_case_and_keeps_cleanup(exchange):
    preview, events, result = exchange
    index = events.index(event(events, "native_finished", attempt_id="attempt-2"))
    previous = events[index]
    terminal = events[-1] | {"sequence": index + 2, "status": "partial", "counters": previous["counters"]}
    partial_trace = [*events[:index + 1], terminal]
    result["status"] = "partial"
    result["work"]["actual"] = previous["counters"]
    case = next(row for row in result["cases"] if row["case_id"] == "grid.aft.off")
    case.pop("source_ids")
    case |= {"support": "unresolved", "reason_code": "deadline_cutoff"}
    result["gaps"].append({"case_id": "grid.aft.off", "reason_code": "deadline_cutoff"})
    summary = audit_exchange(preview, partial_trace, result)
    assert summary["case_support"]["unresolved"] == 1
    assert summary["counters"]["native_processes_started"] == summary["counters"]["native_processes_reaped"] == 2
    del case["reason_code"]
    with pytest.raises(ContractError, match="partial receipt omitted cutoff"):
        audit_exchange(preview, partial_trace, result)


def test_consistently_substituted_native_method_is_rejected(exchange):
    preview, events, result = exchange
    for row in events:
        if row.get("attempt_id") == "attempt-1" and "method" in row:
            row["method"] = "unsupported-model"
    with pytest.raises(ContractError, match="unbound stock-direct native method"):
        audit_exchange(preview, events, result)


def test_shared_stale_fingerprint_does_not_authenticate_changed_preview(exchange):
    preview, events, result = exchange
    request, *_ = read_example()
    for payload in (preview, result):
        payload["cases"][3]["condition"]["speed_m_s"] = 13
    with pytest.raises(ContractError, match="fingerprint does not reproduce"):
        audit_public_exchange(request, preview, events, result)

def test_bracket_native_process_and_point_counts_stay_distinct(exchange):
    preview, events, result = exchange
    for surface in (preview, result):
        case = next(row for row in surface["cases"] if row["case_id"] == "grid.aft.off")
        case["operation"] = "flow5"
    for row in events:
        if row.get("attempt_id") in {"attempt-2", "attempt-3"}:
            row["method"] = "flow5"
        if row["sequence"] >= 10:
            row["counters"]["native_operating_points_attempted"] += 2
        if row["sequence"] >= 20:
            row["counters"]["native_operating_points_attempted"] += 1
        if row["sequence"] >= 21:
            row["counters"]["native_operating_points_completed"] += 1
    result["work"]["actual"] = events[-1]["counters"]
    with pytest.raises(ContractError, match="missing independent native point counts"):
        audit_exchange(preview, events, result)
    summary = audit_exchange(preview, events, result, native_point_counts={"attempt-2": (3, 0), "attempt-3": (2, 2)})
    assert summary["counters"]["native_processes_started"] == 3
    assert summary["counters"]["native_operating_points_attempted"] == 6
    assert summary["counters"]["native_operating_points_completed"] == 3
    counts = {"attempt-2": (3, 0), "attempt-3": (2, 2)}
    with pytest.raises(ContractError, match="unbound native operating-point witness"):
        audit_exchange(preview, events, result, native_point_counts=counts | {"extra-attempt": (5, 5)})

    preview["work_bounds"]["max_native_operating_points"] = 1
    result["work"]["bounds"] = preview["work_bounds"]
    with pytest.raises(ContractError, match="native operating-point work bound"):
        audit_exchange(preview, events, result, native_point_counts=counts)
    del preview["work_bounds"]["max_native_operating_points"]

    for row in events:
        if row["sequence"] >= 21:
            row["counters"]["native_operating_points_completed"] -= 2
    result["work"]["actual"] = events[-1]["counters"]
    with pytest.raises(ContractError, match="returned native work has no completed point"):
        audit_exchange(preview, events, result, native_point_counts=counts | {"attempt-3": (2, 0)})
