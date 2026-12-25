"""Run one study-server request under one CLAF setting and keep the server's saved run.

    .venv/bin/python docs/studies/claf-default/run.py {1,thickness} DESIGNS CATALOG AVL REQUEST.json OUT.json

DESIGNS holds the staged flying-wing-1 folder, which receives the run. AVL is the pinned stock executable from
docs/studies/fw-integration/m2/avl-evidence.tar.gz. OUT.json receives the reply, with the run id.
"""
import asyncio
from datetime import timedelta
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from planeopt.mvp_candidate import content_hash
from planeopt.fw_successor_routine_bindings import STOCK_AVL_SHA256
from planeopt.mvp_controls import AVL_CLAF_ENV, avl_claf

SETTING, DESIGNS, CATALOG, AVL, REQUEST, OUT = sys.argv[1:]


async def main():
    avl = Path(AVL).resolve(strict=True)
    assert avl.name == "avl" and content_hash(avl.read_bytes()) == STOCK_AVL_SHA256
    request = json.loads(Path(REQUEST).read_text())
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "planeopt.mvp_server", "--designs-root", DESIGNS, "--catalog", CATALOG, "--routine-avl", str(avl)],
        env={**os.environ, AVL_CLAF_ENV: avl_claf(SETTING), "PATH": f"{avl.parent}{os.pathsep}{os.environ['PATH']}"},
    )
    async with stdio_client(server) as streams, ClientSession(*streams) as session:
        await session.initialize()
        reply = await session.call_tool(request["name"], request["arguments"], read_timeout_seconds=timedelta(hours=6))
    text = reply.content[0].text
    if reply.isError:
        raise SystemExit(text)
    with open(OUT, "x") as stream:
        stream.write(text)
    print(json.loads(text)["run_id"])


asyncio.run(main())
