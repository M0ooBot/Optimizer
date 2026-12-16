"""Disposable faults applied to the pinned public DIRECT observation."""

from copy import deepcopy
from pathlib import Path
import runpy

import pytest


TRACE = runpy.run_path(str(Path(__file__).with_name("trace.py")))


@pytest.fixture(scope="module")
def original():
    return TRACE["load_capture"]()


def test_pinned_b19_keeps_all_receipts_and_unresolved_cases(original):
    result = TRACE["audit"](original)
    assert result["wire_events"] == 854
    assert result["core_cases"] == 147 and result["public_cases"] == 151
    assert result["contract"]["case_support"] == {"direct": 130, "excluded": 16, "unresolved": 5}
    assert result["contract"]["counters"]["native_processes_reaped"] == 279
    assert result["contract"]["counters"]["native_operating_points_completed"] == 287
    assert result["null_success_reason_codes"] == 130


@pytest.mark.parametrize(("fault", "message"), [
    ("lost preview row", "preimage|inventory"),
    ("retained support change", "support differs"),
    ("altered requirement coverage", "W6 lateral_directional coverage"),
    ("second flow5 point removed", "Flow5 process/point count"),
    ("wrong flow5 selection", "independent governor"),
    ("alias source swap", "alias"),
    ("attempt command changed", "native point"),
    ("finished counter changed", "counters disagree"),
    ("missing complete CG evidence", "complete CG coverage"),
    ("client clock changed", "wire/client receipt time"),
])
def test_published_records_cannot_certify_their_own_corruptions(original, fault, message):
    capture = deepcopy(original)
    if fault == "lost preview row":
        capture.preview["cases"].pop()
    elif fault == "retained support change":
        row = next(item for item in capture.result["cases"] if item["case_id"] == "warm-high.launch.initial.level")
        row["support"] = "direct"
        accounted = next(item for item in capture.events if item["event"] == "case_accounted" and item["case_id"] == row["case_id"])
        accounted["support"] = "direct"
    elif fault == "altered requirement coverage":
        for envelope in (capture.preview, capture.result):
            next(row for row in envelope["coverage"] if row["requirement"] == "W6")["checks"]["lateral_directional"]["case_ids"].pop()
    elif fault == "second flow5 point removed":
        row = next(item for item in capture.events if item["event"] == "native_finished" and item.get("method") == "flow5")
        row["operating_points_completed"] -= 1
    elif fault == "wrong flow5 selection":
        report = capture.result["flow5"]["selection"]["cruise"]
        report["selected"] = report["eligible"][0]
    elif fault == "alias source swap":
        alias = next(item for item in capture.events if item["event"] == "native_reused")
        alias["source_case_id"] = "warm-expected.cruise.pack_aft.off"
        capture.preview["aliases"][alias["case_id"]] = alias["source_case_id"]
    elif fault == "attempt command changed":
        next(row for row in capture.events if row["event"] == "native_finished" and row.get("method") == "avl")["command_sha256"] = "0" * 64
    elif fault == "finished counter changed":
        capture.events[-1]["counters"]["native_processes_reaped"] -= 1
    elif fault == "missing complete CG evidence":
        next(row for row in capture.events if row.get("milestone") == "complete_cg")["source_ids"].pop()
    else:
        capture.receipt["progress_received_s"]["launch_s"] += 1
    with pytest.raises(ValueError, match=message):
        TRACE["audit"](capture)


def test_alias_raw_work_id_cannot_be_replaced_by_the_projection(original):
    capture = deepcopy(original)
    alias = next(row for row in capture.events if row["event"] == "native_reused")
    alias["work_id"] = "unbound.raw.work"
    with pytest.raises(ValueError, match="alias changes physical work"):
        TRACE["audit"](capture)


def test_retry_counter_cannot_disagree_with_zero_observed_retries(original):
    capture = deepcopy(original)
    for counters in (capture.result["counts"], capture.result["work"]["method_counts"]):
        counters["avl"]["retries"] = 1
    with pytest.raises(ValueError, match="retry, alias or method count"):
        TRACE["audit"](capture)


def test_returned_point_cannot_be_relabelled_as_retryable(original):
    capture = deepcopy(original)
    starts = [row for row in capture.events if row["event"] == "native_started" and row["method"] == "avl"]
    second = next(row for row in starts if row["work_id"] == "warm-expected.launch.initial.full" and row["operating_point"] == 2)
    first = next(row for row in starts if row["work_id"] == second["work_id"] and row["operating_point"] == 1)
    second["retry_of"] = first["attempt_id"]
    with pytest.raises(ValueError, match="retry must follow one reaped retryable failure"):
        TRACE["audit"](capture)


@pytest.fixture(scope="module")
def b06():
    return TRACE["load_capture"]("b06")


def test_corrected_b06_complete_trace_keeps_both_analytical_failures(b06):
    result = TRACE["audit"](b06)
    assert result["wire_events"] == 782 and result["core_cases"] == 155 and result["public_cases"] == 159
    assert result["contract"]["case_support"] == {"direct": 136, "excluded": 18, "unresolved": 5}
    assert result["contract"]["counters"]["native_processes_reaped"] == 236
    assert result["contract"]["counters"]["native_operating_points_completed"] == 236
    assert not result["flow5_dispatched"] and result["null_success_reason_codes"] == 0
    failures = result["analytical_roll_failures"]
    assert set(failures) == {f"warm-expected.launch.initial.off.roll.{sign}.high" for sign in ("minus", "plus")}
    for result in failures.values():
        assert result["pitch_deg"] == pytest.approx(20.2851)
        assert result["margin_deg"] == pytest.approx(-0.5702)


def test_feasible_b06_roll_cannot_use_analytical_failure_exception(b06):
    capture = deepcopy(b06)
    case = "warm-expected.launch.initial.off.roll.minus.low"
    event = next(row for row in capture.events if row["event"] == "case_accounted" and row["case_id"] == case)
    assert event["source_ids"]
    event["source_ids"] = []
    capture.events[:] = [row for row in capture.events if not (
        row["event"] in {"native_started", "native_finished"} and row["case_id"] == case
    )]
    with pytest.raises(ValueError, match="feasible roll is missing"):
        TRACE["audit"](capture)


def test_b06_analytical_failure_cannot_be_published_as_a_pass(b06):
    capture = deepcopy(b06)
    case = "warm-expected.launch.initial.off.roll.minus.high"
    capture.result["mission_result"]["records"][case]["state"]["assessment"] = "pass"
    with pytest.raises(ValueError, match="analytical roll failure evidence or verdict"):
        TRACE["audit"](capture)


def test_corrected_b06_direct_success_must_omit_null_reason(b06):
    capture = deepcopy(b06)
    next(row for row in capture.result["cases"] if row["case_id"] == "geometry")["reason_code"] = None
    with pytest.raises(ValueError, match="corrected B06 successful row"):
        TRACE["audit"](capture)


def test_b06_analytical_failure_must_preserve_the_command_sign(b06):
    capture = deepcopy(b06)
    case = "warm-expected.launch.initial.off.roll.minus.high"
    state = capture.result["mission_result"]["records"][case]["state"]
    state["sign"] = 1
    state["helix"] = abs(state["helix"])
    with pytest.raises(ValueError, match="analytical roll failure evidence or verdict"):
        TRACE["audit"](capture)
