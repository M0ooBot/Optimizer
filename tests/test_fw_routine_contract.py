import json
from pathlib import Path
import subprocess
import sys

import pytest


CONTRACT = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m7/contract"
TOOL = CONTRACT / "test_double.py"


def replay(request_file, mode):
    return subprocess.run(
        [sys.executable, str(TOOL), "--mode", mode],
        input=(CONTRACT / request_file).read_bytes(),
        capture_output=True,
        check=True,
    ).stdout


def fixture(name):
    return json.loads((CONTRACT / name).read_bytes())


def trace():
    return [json.loads(line) for line in (CONTRACT / "events.jsonl").read_bytes().splitlines()]


@pytest.mark.parametrize(("request_file", "mode", "response"), [
    ("preview-request.json", "preview", "preview.json"),
    ("request.json", "events", "events.jsonl"),
    ("request.json", "result", "response.json"),
])
def test_observed_contract_example(request_file, mode, response):
    expected = (CONTRACT / response).read_bytes().splitlines()
    assert replay(request_file, mode).splitlines() == expected


def test_versioned_example_shapes():
    Draft202012Validator = pytest.importorskip("jsonschema").Draft202012Validator
    schema = fixture("schema-v1.json")
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    for name in ("request.json", "preview-request.json", "preview.json", "response.json"):
        validator.validate(fixture(name))
    for event in trace():
        validator.validate(event)


def test_scheduler_events_reconcile_with_result_and_preview():
    events = trace()
    preview, result = fixture("preview.json"), fixture("response.json")
    assert events[0]["event"] == "submitted"
    assert events[-1]["event"] == "committed"
    assert events[-1]["run_id"] == result["run_id"]
    assert preview["plan_fingerprint"] == events[1]["plan_fingerprint"] == result["plan_fingerprint"]
    assert [event["sequence"] for event in events] == list(range(1, len(events) + 1))
    assert [e["elapsed_s"] for e in events] == sorted(e["elapsed_s"] for e in events)

    starts = {}
    reaped = set()
    observed = set()
    accounted = set()
    previous = dict.fromkeys(result["work"]["actual"], 0)
    for event in events:
        counters = event["counters"]
        assert counters.keys() == previous.keys()
        assert all(value >= previous[name] for name, value in counters.items())
        changed = {name for name in counters if counters[name] != previous[name]}
        kind = event["event"]
        if kind == "native_started":
            attempt = event["attempt_id"]
            assert attempt not in starts
            starts[attempt] = event["work_id"]
            expected = {"native_processes_started", "native_operating_points_attempted"}
            if parent := event.get("retry_of"):
                assert parent in reaped and starts[parent] == event["work_id"]
                expected.add("native_retries_started")
            assert changed == expected
        elif kind == "native_finished":
            attempt = event["attempt_id"]
            assert starts[attempt] == event["work_id"] and attempt not in reaped
            reaped.add(attempt)
            expected = {"native_processes_reaped"}
            if event["status"] == "returned":
                expected.add("native_operating_points_completed")
            assert changed == expected
        elif kind == "native_reused":
            assert starts[event["source_id"]] == event["work_id"]
            assert changed == {"native_reuses"}
        elif kind == "case_accounted":
            assert event["case_id"] not in accounted
            accounted.add(event["case_id"])
            assert changed == {"logical_cases_accounted"}
        elif kind == "observation":
            observed.add(event["observation_id"])
            if event["milestone"] == "complete_cg":
                assert set(event["source_ids"]) <= accounted
                assert event["provisional"] is False
        elif kind == "retraction":
            assert event["observation_id"] in observed
            assert changed == set()
        previous = counters

    assert set(starts) == reaped
    assert accounted == {row["case_id"] for row in preview["cases"]}
    assert accounted == {row["case_id"] for row in result["cases"]}
    assert previous == result["work"]["actual"]
    assert previous["logical_cases_accounted"] == previous["logical_cases_planned"] == len(accounted)
    for key in ("native_processes_started", "native_retries_started"):
        assert previous[key] <= preview["work_bounds"][key]


def test_double_rejects_a_reserved_configuration():
    request = fixture("request.json")
    request["arguments"]["configuration"] = "stock-powered-v1"
    rejected = subprocess.run(
        [sys.executable, str(TOOL)],
        input=json.dumps(request).encode(),
        capture_output=True,
        check=False,
    )
    assert rejected.returncode != 0
    assert not rejected.stdout
