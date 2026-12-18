"""Read-only transport regression against the original saved B06 index."""

import argparse
import asyncio
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import stat
import sys


INDEX_SHA256 = "5dbed218653b8791fb7997292e2c2285f7cbedb8f6a5e285b2fc4ce6403c0088"
EVENTS_SHA256 = "c22232a0a9b6e62784a244d5fe92dd7dc786e81a80c5be7bf895d7c6d764ae8d"
OLD_LIMIT = 8 * 1024**2
NEW_LIMIT = 128 * 1024**2
ECHO = "import shutil,sys; shutil.copyfileobj(sys.stdin.buffer,sys.stdout.buffer)"
COMMIT = {"event": "committed", "run_id": "disposable-frame-test"}


def encode(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def publish_then_emit(size, directory):
    if size not in (NEW_LIMIT, NEW_LIMIT + 1):
        raise ValueError("Only the two reviewed boundary lengths are permitted")
    tree = directory / "disposable"
    (tree / "objects").mkdir(parents=True)
    (tree / "result.json").write_text("{}\n", encoding="utf-8")
    (tree / "objects" / "disposable").write_bytes(b"no native work\n")
    output = sys.stdout.buffer
    output.write(encode({"jsonrpc": "2.0", "method": "notifications/progress", "params": {
        "progressToken": 2, "message": json.dumps(COMMIT)
    }}))
    template = encode({"jsonrpc": "2.0", "id": 2, "result": {
        "structuredContent": {"run_id": "disposable-frame-test"},
        "content": [{"type": "text", "text": "MARK_FRAME_PAD"}],
    }})
    prefix, suffix = template.split(b"MARK_FRAME_PAD")
    left = size - len(prefix) - len(suffix)
    pad = b"x" * (1024 * 1024)
    output.write(prefix)
    while left:
        chunk = min(left, len(pad))
        output.write(pad[:chunk])
        left -= chunk
    output.write(suffix)
    output.flush()


def representative_frame(saved, events):
    from mcp.server.fastmcp.utilities.func_metadata import _convert_to_content
    from mcp.types import CallToolResult, JSONRPCResponse
    from planeopt.fw_successor_routine_report import public_record

    raw = saved.read_bytes()
    assert sha256(raw).hexdigest() == INDEX_SHA256 and len(raw) == 12_297_903
    event_bytes = events.read_bytes()
    assert sha256(event_bytes).hexdigest() == EVENTS_SHA256
    commit, = [row["event"] for row in map(json.loads, event_bytes.splitlines())
               if row["request_id"] == 2 and row["event"]["event"] == "committed"]
    view = public_record({**json.loads(raw), "result_path": str(saved)})
    view["timing"] = dict(view["timing"], committed_receipt_s=commit["elapsed_s"])
    envelope = CallToolResult(content=_convert_to_content(view), structuredContent=view).model_dump(
        mode="json", by_alias=True, exclude_none=True)
    frame = JSONRPCResponse(jsonrpc="2.0", id=2, result=envelope)
    wire = (frame.model_dump_json(by_alias=True, exclude_none=True) + "\n").encode("utf-8")
    assert 8_388_608 < len(wire) <= NEW_LIMIT and wire.count(b"\n") == 1
    return wire, envelope


async def pipe(decoder, limit, command, raw=None):
    process = await asyncio.create_subprocess_exec(sys.executable, "-I", "-B", *command,
                                                   stdin=asyncio.subprocess.PIPE if raw else asyncio.subprocess.DEVNULL,
                                                   stdout=asyncio.subprocess.PIPE, limit=limit)

    async def feed():
        process.stdin.write(raw)
        await process.stdin.drain()
        process.stdin.close()

    writer = asyncio.create_task(feed()) if raw else None
    progress = []
    error = None
    reply = None
    try:
        reply = await decoder(process, 2, progress.append)
    except ValueError as exc:
        error = str(exc)
    finally:
        while await process.stdout.read(65536):
            pass
        if writer:
            await writer
        assert await process.wait() == 0
    return reply, error, progress


async def test(args):
    from planeopt import fw_trial_client as legacy

    assert "Umask:\t0077" in Path("/proc/self/status").read_text().splitlines()
    spec = spec_from_file_location("frame_fixed_client", args.client_source)
    corrected = module_from_spec(spec)
    spec.loader.exec_module(corrected)
    assert corrected.MAX_MCP_FRAME_BYTES == NEW_LIMIT
    args.output.mkdir(mode=0o700)
    wire, expected = representative_frame(args.saved, args.events)
    echo = ("-S", "-c", ECHO)
    _, legacy_failure, _ = await pipe(legacy.receive, OLD_LIMIT, echo, wire)
    assert legacy_failure is not None and "exceed the limit" in legacy_failure
    received, failure, progress = await pipe(corrected.receive, NEW_LIMIT - 1, echo, wire)
    assert failure is None and not progress and received == expected
    assert json.loads(received["content"][0]["text"]) == received["structuredContent"]
    evidence = dict(legacy_frame_failure=legacy_failure, saved_index_sha256=INDEX_SHA256,
                    encoded_wire_bytes=len(wire), encoded_wire_sha256=sha256(wire).hexdigest(),
                    both_representations_preserved=True, inherited_umask="0077", boundary_frame_bytes=NEW_LIMIT,
                    overflow_frame_bytes=NEW_LIMIT + 1)
    del wire, expected, received
    script = str(Path(__file__).resolve())
    for offset in (0, 1):
        target = args.output / f"plus-{offset}"
        target.mkdir()
        reply, error, progress = await pipe(corrected.receive, NEW_LIMIT - 1,
                                            (script, "--emit", str(NEW_LIMIT + offset), str(target)))
        assert progress == [COMMIT], "Commit progress preceding the frame was dropped"
        if offset:
            assert reply is None and error == f"MCP stdio frame exceeds the {NEW_LIMIT}-byte limit"
        else:
            assert error is None and reply["structuredContent"]["run_id"] == COMMIT["run_id"]
            assert len(encode({"jsonrpc": "2.0", "id": 2, "result": reply})) == NEW_LIMIT
        for path in (target / "disposable").rglob("*"):
            assert stat.S_IMODE(path.stat().st_mode) == (0o700 if path.is_dir() else 0o600)
        assert stat.S_IMODE((target / "disposable").stat().st_mode) == 0o700
        del reply
    report = args.output / "result.json"
    report.write_bytes(encode({**evidence, "exact_boundary_accepted":True,"one_byte_overflow_rejected":True,
                               "commit_progress_retained":True,"private_publication_modes_verified":True,
                               "all_original_software_only_child_waits":0}))
    print(report.read_text(), end="", flush=True)


def main():
    if sys.argv[1:2] == ["--emit"]:
        publish_then_emit(int(sys.argv[2]), Path(sys.argv[3]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("client-source", "saved", "events", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    asyncio.run(test(parser.parse_args()))


if __name__ == "__main__":
    main()
