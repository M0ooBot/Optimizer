"""Opt-in experimental FW client and solver-free evidence replay."""

import argparse
import asyncio
from collections import deque
import json
from math import isfinite
from pathlib import Path
import sys
from threading import Event, Lock
from time import perf_counter

from .fw_successor_store import M2_CURVES, STRIP_CURVE, read_successor_curve, read_successor_run


CASE_ID = "warm-forward-expected-cruise-off"


async def submit_successor(design, revision, catalog_dir, evaluating, *, capture=True,
                           on_event=None, **service_options):
    """Submit one request and record client-side provisional and final delivery times."""
    started = perf_counter()
    from .fw_successor_service import run_successor_request

    receipt_s = {}
    loop = asyncio.get_running_loop()

    def deliver(message):
        event_type = message["event"]
        received = perf_counter() - started
        receipt_s.setdefault(event_type, received)
        if on_event is not None:
            on_event({**message, "received_s": received})

    pending = deque()
    gate = Lock()

    def deliver_next():
        if pending is not None:
            deliver(pending.popleft())

    def enqueue(message):
        with gate:
            if pending is not None:
                pending.append(message)
                loop.call_soon_threadsafe(deliver_next)

    try:
        result = await run_successor_request(
            design, revision, catalog_dir, evaluating, capture=capture, event=enqueue,
            **{"started": started, **service_options},
        )
    finally:
        with gate:
            remaining, pending = pending, None
    # A fast worker may finish before the loop runs its queued callbacks.
    # Drain on success without introducing a cancellation point after commit.
    for message in remaining:
        try:
            deliver(message)
        except (Exception, asyncio.CancelledError) as error:
            # Preserve the scheduled callback's error handling on this fast path.
            loop.call_exception_handler({"message": "Successor event callback failed", "exception": error})
    deliver(dict(event="result", provisional=False, result=result))
    return dict(result=result, receipt_s=receipt_s)


async def submit_successor_investigation(design, parent_run_id, requests, catalog_dir, evaluating, *,
                                           on_event=None, time_limit_s=None):
    """Run advertised finned M1 selections by saved parent ID, with client-side delivery times."""
    parent = read_successor_run(design, parent_run_id)
    return await submit_successor(
        design, parent["revision"], catalog_dir, evaluating, on_event=on_event,
        parent_run_id=parent_run_id, requests=requests, time_limit_s=time_limit_s,
    )


def _emit(message):
    print(json.dumps(message, ensure_ascii=False, allow_nan=False), flush=True)


def _print_event(message):
    if message.get("event") == "loads":
        loads = dict(message["loads"])
        strips = loads.pop("strips", None)
        loads["native_strip_count"] = len(strips) if strips is not None else None
        message = {**message, "loads": loads}
    _emit(message)


async def _run_cli(args):
    stop = Event()
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(submit_successor(
        args.design, args.revision, args.catalog, asyncio.Lock(),
        capture=not args.no_capture, mission=args.mission, vsm_enabled=not args.no_vsm, on_event=_print_event, time_limit_s=args.time_limit,
        fins=not args.bare, avl_command=args.avl_command, stop_and_save=stop,
    ))

    def command():
        action = sys.stdin.readline().strip().lower()
        if action in {"s", "stop"}:
            stop.set()
        elif action in {"c", "cancel"}:
            task.cancel()
        elif not action:
            loop.remove_reader(sys.stdin)

    reader = sys.stdin.isatty() and hasattr(loop, "add_reader") and sys.platform != "win32"
    if reader:
        print("Enter 's' to stop and save or 'c' to cancel. Ctrl-C also cancels.", file=sys.stderr)
        loop.add_reader(sys.stdin, command)
    timers = []
    if args.stop_after is not None:
        timers.append(loop.call_later(args.stop_after, stop.set))
    if args.cancel_after is not None:
        timers.append(loop.call_later(args.cancel_after, task.cancel))
    try:
        await task
    finally:
        if reader:
            loop.remove_reader(sys.stdin)
        for timer in timers:
            timer.cancel()


def _seconds(text):
    value = float(text)
    if not isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("Expected positive finite seconds")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="Submit M1 cruise or M2 direct references")
    run.add_argument("design", type=Path)
    run.add_argument("revision")
    run.add_argument("catalog", type=Path)
    run.add_argument("--case", choices=(CASE_ID,), help="Experimental cruise case (the default selection)")
    run.add_argument("--mission", type=Path, help="Opt into M2 with a matching M0 mission JSON file")
    run.add_argument("--no-vsm", action="store_true", help="Disable the low-speed sweep for an M2 timing control")
    run.add_argument("--time-limit", type=_seconds)
    controls = run.add_mutually_exclusive_group()
    controls.add_argument("--stop-after", type=_seconds)
    controls.add_argument("--cancel-after", type=_seconds)
    run.add_argument("--bare", action="store_true")
    run.add_argument("--avl-command")
    run.add_argument("--no-capture", action="store_true", help="Measure the numerical control with evidence capture disabled")
    replay = actions.add_parser("replay", help="Read a saved run or an indexed native strip page")
    replay.add_argument("design", type=Path)
    replay.add_argument("run_id")
    replay.add_argument("--case")
    replay.add_argument("--curve", choices=(STRIP_CURVE, *M2_CURVES))
    replay.add_argument("--page", type=int)
    replay.add_argument("--field", action="append")
    args = parser.parse_args(argv)
    if args.action == "replay":
        if args.case is None and any(option is not None for option in (args.curve, args.page, args.field)):
            parser.error("--case is required for curve, page and field selection")
        try:
            if args.case is None:
                result = read_successor_run(args.design, args.run_id)
            else:
                result = read_successor_curve(
                    args.design, args.run_id, args.case, args.curve or STRIP_CURVE,
                    page=0 if args.page is None else args.page, fields=args.field,
                )
            _emit(result)
        except (OSError, ValueError) as error:
            _emit(dict(event="error", message=str(error)))
            return 1
        return 0
    try:
        asyncio.run(_run_cli(args))
    except (asyncio.CancelledError, KeyboardInterrupt):
        _emit(dict(event="cancelled"))
        return 130
    except (OSError, RuntimeError, ValueError) as error:
        _emit(dict(event="error", message=str(error)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
