"""Exercise the installed client's receipt and MCP control flow without a solver."""

import asyncio
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import signal
import sys
from types import SimpleNamespace

import pytest


# Import only the installed entry module so these protocol tests need no solver packages.
spec = importlib.util.spec_from_file_location(
    "fw_trial_client", Path(__file__).parents[1] / "src" / "planeopt" / "fw_trial_client.py",
)
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)


FAKE_SERVER = """
import json
import sys

def send(**fields):
    print(json.dumps({"jsonrpc": "2.0", **fields}), flush=True)

init = json.loads(input())
assert init["method"] == "initialize"
send(id=init["id"], result={"protocolVersion": "2025-11-25"})
assert json.loads(input())["method"] == "notifications/initialized"
request = json.loads(input())
assert request["method"] == "tools/call"
request_id = request["id"]
token = request["params"]["_meta"]["progressToken"]
send(method="notifications/progress", params={"progressToken": token, "message": '{"event":"submitted"}'})
mode = sys.argv[1]
if mode == "commit":
    plan = json.loads(sys.argv[2])
    assert request["params"]["arguments"]["preview"] is True
    send(id=request_id, result={"structuredContent": plan["preview"]})
    line = sys.stdin.readline()
    assert bool(line) == plan["dispatch"]
    if not line:
        sys.exit(0)
    request = json.loads(line)
    request_id = request["id"]
    assert request_id == 2 and request["params"]["arguments"]["preview"] is False
    token = request["params"]["_meta"]["progressToken"]
if mode in ("cancel", "late"):
    cancel = json.loads(input())
    assert cancel["method"] == "notifications/cancelled"
    assert cancel["params"]["requestId"] == request_id
    assert cancel["params"]["reason"] == ("cancelled" if mode == "late" else sys.argv[2])
    print("matched cancellation", file=sys.stderr, flush=True)
if mode != "cancel":
    result = json.loads(sys.argv[2])
    if mode in ("commit", "late"):
        if mode == "commit":
            result = result["result"]
        event = {key: result[key] for key in ("run_id", "status", "result")}
        send(method="notifications/progress", params={"progressToken": token,
             "message": json.dumps({"event": "committed", **event})})
    send(id=request_id, result={"structuredContent": result})
assert not sys.stdin.read()
"""


def arguments(tmp_path, action, **values):
    result = dict(action=action, design_folder="wing", revision="b06", configuration="stock-direct-v2",
                  work_timeout_s=1, receipt_timeout_s=3, startup_timeout_s=4, cpu_limit=8,
                  output=tmp_path / action, designs_root=tmp_path, mission=tmp_path / "mission.json")
    result.update(values)
    result["mission"].write_text(json.dumps({"schema": "fw-routine-declaration-v1", "revision": "b06"}),
                                 encoding="utf8")
    return SimpleNamespace(**result)


def protocol_process(monkeypatch, mode, payload, *, interrupt=False):
    command = [sys.executable, "-B", "-c", FAKE_SERVER, mode, payload]
    monkeypatch.setattr(client, "server_command", lambda args: command)
    if sys.platform != "linux":
        monkeypatch.setattr(client, "sync_directory", lambda path: None)

    callback = None

    def add_signal_handler(loop, sig, on_signal):
        nonlocal callback
        if sig == signal.SIGINT:
            callback = on_signal

    original_send = client.send

    async def send(process, method, params, **kwargs):
        await original_send(process, method, params, **kwargs)
        if interrupt and method == "tools/call":
            asyncio.get_running_loop().call_soon(callback)

    # Inject the signal callback after the exact MCP request has been sent.
    monkeypatch.setattr(client, "send", send)
    monkeypatch.setattr(asyncio.get_event_loop_policy()._loop_factory, "add_signal_handler", add_signal_handler)
    monkeypatch.setattr(asyncio.get_event_loop_policy()._loop_factory, "remove_signal_handler", lambda *args: None)
    return command


def read(path):
    return json.loads(path.read_bytes())


def test_preview_and_committed_run(tmp_path, monkeypatch):
    args = arguments(tmp_path, "preview")
    preview = {"schema": "fw-routine-preview-v1", "engine": client.ENGINE, "revision": args.revision,
               "configuration": {"id": args.configuration}, "native_host": "linux", "plan_fingerprint": "plan"}
    command = protocol_process(monkeypatch, "preview", json.dumps(preview))
    assert client.run(args) == 0
    assert read(args.output / "receipt.json")["status"] == "preview_ready"
    actual = arguments(tmp_path, "run", preview_receipt=args.output)
    assert client.require_preview(args.output, client.make_request(actual), command) == preview

    # Real installations use identical argv for both calls. Keep fixture mode as out-of-band test data.
    saved = tmp_path / "wing" / "runs" / "run-id" / "result.json"
    saved.parent.mkdir(parents=True)
    response = {"engine": client.ENGINE, "configuration": {"id": actual.configuration},
                "revision": actual.revision, "run_id": "run-id", "plan_fingerprint": "plan",
                "parent_run_id": None, "status": "partial", "result": str(saved)}
    saved.write_bytes(client.json_bytes(response))
    protocol_process(monkeypatch, "commit", json.dumps({"preview": preview, "result": response, "dispatch": True}))

    original = client.require_preview
    monkeypatch.setattr(client, "require_preview", lambda path, request, argv: original(path, request, command))
    assert client.run(actual) == 0
    receipt_file = actual.output / "receipt.json"
    receipt = read(receipt_file)
    delivery = read(actual.output / "delivery.json")
    assert receipt["status"] == "committed"
    assert receipt["server_cleanup_ok"] and receipt["server_returncode"] == 0
    assert receipt["saved_result_sha256"] == sha256(saved.read_bytes()).hexdigest()
    assert delivery["receipt_sha256"] == sha256(receipt_file.read_bytes()).hexdigest()
    assert 0 < receipt["commit_notice_received_s"] <= receipt["elapsed_before_receipt_commit_s"]
    assert receipt["elapsed_before_receipt_commit_s"] <= delivery["submission_through_committed_receipt_s"]

    saved.write_bytes(client.json_bytes({**response, "revision": "different"}))
    assert client.classify(actual, {**receipt, "status": "failed"}, {"structuredContent": response},
                           preview) == "binding_mismatch"

    mismatch = client.make_request(actual)
    mismatch["arguments"]["candidate_revision"] = "different"
    with pytest.raises(ValueError, match="limits differ"):
        original(args.output, mismatch, command)

    # The server-side fresh preview now has a different plan despite the same revision and argv.
    actual.output = tmp_path / "stale"
    protocol_process(monkeypatch, "commit", json.dumps({
        "preview": {**preview, "plan_fingerprint": "changed"}, "result": response, "dispatch": False,
    }))
    assert client.run(actual) == 1
    stale = read(actual.output / "receipt.json")
    assert stale["status"] == "preview_mismatch"
    assert stale["server_cleanup_ok"] and stale["server_returncode"] == 0
    assert "ordinary_request_started_ns" not in stale


@pytest.mark.parametrize(("reason", "interrupt"), (("cancelled", True), ("timed_out", False)))
def test_cancel_sends_exact_request_and_waits_for_original_child(tmp_path, monkeypatch, reason, interrupt):
    args = arguments(tmp_path, "recheck", run_id="parent", investigation="direct_case",
                     case=["warm-expected.cruise.pack_forward.level"], receipt_timeout_s=.5)
    protocol_process(monkeypatch, "cancel", reason, interrupt=interrupt)
    assert client.run(args) == 1
    receipt = read(args.output / "receipt.json")
    assert receipt["status"] == reason and receipt["cancellation_sent"]
    assert receipt["server_returncode"] == 0 and receipt["server_cleanup_ok"]
    assert "matched cancellation" in (args.output / "server.log").read_text()
    request = read(args.output / "request.json")
    assert request["name"] == "investigate"
    assert request["arguments"]["run_id"] == args.run_id
    assert request["arguments"]["requests"] == [{"id": args.investigation, "cases": args.case}]



def test_late_verified_commit_is_retained_with_cancelled_attempt(tmp_path, monkeypatch):
    args = arguments(tmp_path, "recheck", run_id="parent", investigation="direct_case", case=["selected"])
    saved = tmp_path / "wing" / "runs" / "child" / "result.json"
    saved.parent.mkdir(parents=True)
    result = {"engine": client.ENGINE, "configuration": {"id": args.configuration}, "revision": "b06",
              "run_id": "child", "parent_run_id": "parent", "status": "completed", "result": str(saved)}
    saved.write_bytes(client.json_bytes(result))
    protocol_process(monkeypatch, "late", json.dumps(result), interrupt=True)
    assert client.run(args) == 1
    receipt = read(args.output / "receipt.json")
    assert receipt["status"] == "cancelled" and receipt["interruption_observed"]
    assert receipt["cancelled_request_id"] == 1
    assert receipt["late_reply"] and receipt["late_result_status"] == "committed"
    assert receipt["saved_result_sha256"] == sha256(saved.read_bytes()).hexdigest()
