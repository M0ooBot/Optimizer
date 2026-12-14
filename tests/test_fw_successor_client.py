import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from planeopt import fw_successor_client


def test_client_delivers_provisional_events_on_calling_loop(monkeypatch):
    from planeopt import fw_successor_service

    async def service(design, revision, catalog, evaluating, *, event, capture, started):
        assert (design, revision, catalog, evaluating, capture) == ("wing", "b19", "catalog", token, False)
        with ThreadPoolExecutor() as thread:
            await asyncio.wrap_future(thread.submit(event, dict(event="geometry", provisional=True)))
        return {"run_id": "run-a"}

    def receive(event):
        assert asyncio.get_running_loop().is_running()
        events.append(event)

    events = []
    token = object()
    monkeypatch.setattr(fw_successor_service, "run_successor_request", service)
    submission = asyncio.run(fw_successor_client.submit_successor(
        "wing", "b19", "catalog", token, on_event=receive, capture=False,
    ))
    assert [event["event"] for event in events] == ["geometry", "result"]
    assert 0 <= submission["receipt_s"]["geometry"] <= submission["receipt_s"]["result"]
    assert submission["result"] == {"run_id": "run-a"}


def test_replay_forwards_page_and_field_selection(monkeypatch, capsys):
    def curve(design, run_id, case_id, curve_id, *, page, fields):
        assert (design, run_id, case_id, curve_id) == (Path("wing"), "run-a", "cruise", "native-strips")
        assert page == 1
        assert fields == ["strip_id"]
        return {"rows": [{"strip_id": 65}]}

    monkeypatch.setattr(fw_successor_client, "read_successor_curve", curve)
    result = fw_successor_client.main([
        "replay", "wing", "run-a", "--case", "cruise", "--page", "1", "--field", "strip_id",
    ])
    assert result == 0
    assert capsys.readouterr().out == '{"rows": [{"strip_id": 65}]}\n'
