import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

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


@pytest.mark.parametrize("cancel", [False, True])
def test_client_closes_worker_event_stream_before_return(monkeypatch, cancel):
    from planeopt import fw_successor_service

    events, callbacks = [], []

    async def service(*args, event, **kwargs):
        callbacks.append(event)
        # The worker finishes before the caller can yield to its event loop.
        with ThreadPoolExecutor() as thread:
            for name in ("geometry", "loads"):
                thread.submit(event, {"event": name}).result()
        if cancel:
            raise asyncio.CancelledError
        return {"run_id": "fast"}

    async def exercise():
        task = fw_successor_client.submit_successor(
            "wing", "b19", "catalog", object(), on_event=lambda message: events.append(message["event"]),
        )
        if cancel:
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            receipt = await task
            assert list(receipt["receipt_s"]) == ["geometry", "loads", "result"]
        expected = [] if cancel else ["geometry", "loads", "result"]
        assert events == expected
        callbacks[0]({"event": "late"})
        await asyncio.sleep(0)
        assert events == expected

    monkeypatch.setattr(fw_successor_service, "run_successor_request", service)
    asyncio.run(exercise())
    callbacks[0]({"event": "after loop shutdown"})


@pytest.mark.parametrize("yield_to_loop", [False, True])
def test_provisional_callback_error_does_not_hide_committed_result(monkeypatch, yield_to_loop):
    from planeopt import fw_successor_service

    async def service(*args, event, **kwargs):
        event({"event": "geometry"})
        if yield_to_loop:
            await asyncio.sleep(0)
        return {"run_id": "committed"}

    events, errors = [], []

    def receive(message):
        events.append(message["event"])
        if message["event"] == "geometry":
            raise ValueError("render failed")

    async def exercise():
        asyncio.get_running_loop().set_exception_handler(lambda _, context: errors.append(context["exception"]))
        return await fw_successor_client.submit_successor("wing", "b19", "catalog", object(), on_event=receive)

    monkeypatch.setattr(fw_successor_service, "run_successor_request", service)
    assert asyncio.run(exercise())["result"] == {"run_id": "committed"}
    assert events == ["geometry", "result"]
    assert len(errors) == 1 and str(errors[0]) == "render failed"
