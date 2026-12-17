"""Verify an admitted stock run through the untouched installed MCP stdio server."""

import argparse
from base64 import b64decode
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
from subprocess import PIPE
import sys
from time import monotonic_ns


METHODS = {
    "get_evaluation": (), "get_mission_stability": (), "get_design_geometry": (),
    "list_results": ("section", "limit", "cursor"),
    "get_operating_point": ("case_id",),
    "get_solver_diagnostics": ("case_id", "limit", "cursor"),
    "get_spanwise_data": ("case_id", "evidence_id", "limit", "cursor"),
    "get_raw_solver_output": ("case_id", "artifact_id", "offset", "length"),
    "get_plot": ("case_id", "plot_id"),
    "list_investigations": (),
}
REQUIRED = {
    "list_results": {"section", "limit"},
    "get_operating_point": {"case_id"},
    "get_solver_diagnostics": {"case_id", "limit"},
    "get_spanwise_data": {"case_id", "evidence_id", "limit"},
    "get_raw_solver_output": {"case_id", "artifact_id", "offset", "length"},
    "get_plot": {"case_id", "plot_id"},
}
FIELDS = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,299}\Z")
CURSOR = re.compile(r"[0-9a-f]{24}\.[1-9][0-9]{0,9}\Z")
SECTIONS = ("cases", "series", "plots", "warnings", "gaps", "raw_artifacts", "comparisons")
PAGE = 17
CHUNK = 16 * 1024
FRAME = 128 * 1024**2
REQUESTS = 2048
RPC_S = 120
SCHEMA = "fw-m7-stock-mcp-read-protocol-v1"
RECEIPT = "fw-m7-stock-mcp-readback-v1"
PNG = b"\x89PNG\r\n\x1a\n"
SHA = re.compile(r"[0-9a-f]{64}\Z")
DESIGN = "flying-wing-1"
FLOW5_PHASES = {"cruise": ("electrical_power_w", "maximum"), "climb": ("climb_margin_m_s", "minimum")}
CONTOUR_EXCLUSION = "No qualified flow5 contour translation matches the bound geometry"
NO_FLOW5_CANDIDATE = "No directly supported powered case with complete matched drag evidence"


class Invalid(ValueError):
    pass


def check(test, message):
    if not test:
        raise Invalid(message)


def digest(raw):
    return sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def unique_objects(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "duplicate JSON property")
    return result


def reject_constant(_):
    raise Invalid("nonfinite JSON constant")


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique_objects, parse_constant=reject_constant)


def hash_file(path):
    check(path.is_absolute() and path.resolve(strict=True) == path and path.is_file(), "invalid sealed file path")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def sealed(path, expected, canonical=True):
    check(isinstance(expected, str) and SHA.fullmatch(expected) and path.is_absolute()
          and path.resolve(strict=True) == path and path.is_file(), "invalid sealed file binding")
    with path.open("rb") as stream:
        raw = stream.read(FRAME + 1)
    check(len(raw) <= FRAME and digest(raw) == expected, "sealed file bytes differ")
    value = decode(raw)
    check(not canonical or encode(value) == raw, "sealed JSON is not canonical")
    return value


def save(path, value):
    with path.open("xb") as stream:
        stream.write(encode(value))


def clock():
    return {"monotonic_ns": monotonic_ns(), "utc": datetime.now(timezone.utc).isoformat()}


def receipt_reader(arm, capture, capture_sha):
    # Authenticate the helper before loading it under the isolated interpreter.
    index = sealed(capture / "capture-index.json", capture_sha)
    registration = sealed(arm / "registration.json", index["registration_sha256"])
    prepared = sealed(arm / "prepared.json", registration["prepared_sha256"])
    helper = Path(__file__).resolve().with_name("ui_readback.py")
    check(hash_file(helper) == prepared["deployment"]["plane_ui_driver"]["sha256"],
          "shared receipt reader differs from the registered driver")
    spec = importlib.util.spec_from_file_location("_registered_stock_readback", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, index


def protocol_pin(protocol, initialize_sha, tools_sha):
    expected = {"schema": SCHEMA, "methods": sorted(METHODS), "page_rows": PAGE, "raw_chunk_bytes": CHUNK,
                "max_frame_bytes": FRAME, "max_requests": REQUESTS, "rpc_timeout_s": RPC_S,
                "initialize_sha256": initialize_sha, "server_tools_sha256": tools_sha}
    check(encode(protocol) == encode(expected), "unreviewed MCP read protocol or original server schema")


def installed_pins(deployment, model):
    python = Path(deployment["python"]["path"])
    check(Path(sys.executable).absolute() == python and hash_file(python.resolve(strict=True)) ==
          deployment["python"]["sha256"], "registered interpreter differs")
    spec = importlib.util.find_spec("mcp")
    package = Path(deployment["client_mcp"]["path"])
    check(spec is not None and spec.origin == str(package) and package.is_relative_to(Path(sys.prefix))
          and hash_file(package) == deployment["client_mcp"]["sha256"], "registered MCP client differs")
    import mcp
    from planeopt import fingerprint
    check(mcp.__file__ == str(package) and Path(fingerprint.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
          and fingerprint._package_digest().hex() == model, "installed MCP or model binding differs")
    return python


def server_command(python, arm, bytecode):
    return [str(python), "-I", "-B", "-X", f"pycache_prefix={bytecode}",
            "-m", "planeopt.mvp_server", "--designs-root", str(arm / "inputs" / "designs"),
            "--catalog", str(arm / "inputs" / "catalog"), "--compute-mode", "custom", "--cpu-limit", "1",
            "--no-accelerators"]


def server_environment(output):
    private = {}
    for name in ("server-home", "server-temp", "server-bytecode", "server-path", "server-cwd"):
        private[name] = output / name
        private[name].mkdir(mode=0o700)
    env = {"HOME": str(private["server-home"]), "TMPDIR": str(private["server-temp"]),
           "PATH": str(private["server-path"]), "XDG_CACHE_HOME": str(private["server-home"]),
           "MPLCONFIGDIR": str(private["server-home"]), "LC_ALL": "C.UTF-8",
           **dict.fromkeys(("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                            "NUMBA_NUM_THREADS", "BLIS_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                            "VECLIB_MAXIMUM_THREADS"), "1")}
    return private, env


def bounded_arguments(design, run, action, options):
    check(action in METHODS and REQUIRED.get(action, set()) <= set(options) <= set(METHODS[action]),
          "tool or argument outside saved-only contract")
    for key, value in options.items():
        if key in {"case_id", "evidence_id", "plot_id", "artifact_id"}:
            check(isinstance(value, str) and FIELDS.fullmatch(value), "invalid saved evidence identity")
        elif key == "cursor":
            check(isinstance(value, str) and CURSOR.fullmatch(value), "invalid continuation")
        elif key == "section":
            check(value in SECTIONS, "unsupported saved inventory section")
        elif key in {"limit", "length"}:
            check(type(value) is int and 0 < value <= (PAGE if key == "limit" else CHUNK), "unsafe saved query bound")
        elif key == "offset":
            check(type(value) is int and 0 <= value <= 32 * 1024**2, "unsafe saved raw offset")
    return {"design_folder": design, "run_id": run, **options}


def tool_reply(action, envelope):
    check(envelope.get("isError") is False, "installed MCP saved tool returned an error")
    contents = envelope["content"]
    if action == "get_plot":
        check(envelope.get("structuredContent") is None and len(contents) == 2
              and [row["type"] for row in contents] == ["text", "image"]
              and contents[1]["mimeType"] == "image/png", "MCP plot did not return metadata and PNG")
        value = decode(contents[0]["text"])
        image = contents[1]["data"]
        check(value.get("format") == "image/png" and b64decode(image, validate=True).startswith(PNG),
              "MCP plot image or metadata differs")
        return value | {"image_base64": image}
    value = envelope["structuredContent"]
    check(isinstance(value, dict) and len(contents) == 1 and contents[0]["type"] == "text"
          and decode(contents[0]["text"]) == value, "MCP structured and textual saved evidence differ")
    return value


class Wire:
    def __init__(self, output):
        self.output = output
        self.received = 0
        self.sent = 0
        self.eof = False

    def record(self, direction, frame, payload, offset, ledger):
        ledger.write(encode(clock() | {"direction": direction, "offset": offset, "bytes": len(frame),
                                      "sha256": digest(frame), "request_id": payload.get("id"),
                                      "method": payload.get("method")}))
        ledger.flush()

    def messages(self, buffer, chunk):
        buffer.extend(chunk)
        while (stop := buffer.find(b"\n")) >= 0:
            check(0 < stop < FRAME, "empty or oversized MCP frame")
            frame = bytes(buffer[:stop + 1])
            del buffer[:stop + 1]
            yield frame
        check(len(buffer) < FRAME, "oversized unterminated MCP frame")

    async def receive(self, process, channel, frames, ledger):
        from anyio import EndOfStream
        from mcp.shared.message import SessionMessage
        from mcp.types import JSONRPCMessage

        buffer = bytearray()
        async with channel:
            while True:
                try:
                    chunk = await process.stdout.receive(65536)
                except EndOfStream:
                    check(not buffer, "MCP server closed mid-frame")
                    self.eof = True
                    return
                offset = frames.tell() - len(buffer)
                frames.write(chunk)
                frames.flush()
                for frame in self.messages(buffer, chunk):
                    payload = decode(frame)
                    self.received += 1
                    check(isinstance(payload, dict) and self.received <= REQUESTS + 2, "unexpected MCP frame count")
                    self.record("server", frame, payload, offset, ledger)
                    offset += len(frame)
                    await channel.send(SessionMessage(JSONRPCMessage.model_validate(payload)))

    async def send(self, process, channel, frames, ledger):
        async with channel:
            async for item in channel:
                payload = item.message.model_dump(mode="json", by_alias=True, exclude_none=True)
                frame = encode(payload)
                self.sent += 1
                check(self.sent <= REQUESTS + 3 and len(frame) < FRAME, "MCP request exceeds wire bounds")
                offset = frames.tell()
                frames.write(frame)
                frames.flush()
                self.record("client", frame, payload, offset, ledger)
                await process.stdin.send(frame)
        await process.stdin.aclose()


@asynccontextmanager
async def stdio(argv, cwd, env, wire, identity):
    import anyio
    from mcp import ClientSession

    output = wire.output
    with ((output / "server.stderr").open("xb") as log,
          (output / "client.jsonl").open("xb") as outgoing,
          (output / "server.jsonl").open("xb") as incoming,
          (output / "wire-clocks.jsonl").open("xb") as ledger):
        process = await anyio.open_process(argv, stdin=PIPE, stdout=PIPE, stderr=log, cwd=cwd, env=env)
        try:
            stat_tail = Path(f"/proc/{process.pid}/stat").read_text().rsplit(")", 1)[1].split()
            identity.update(pid=process.pid, start_ticks=int(stat_tail[19]), started=clock())
            save(output / "server-start.json", identity | {"argv": argv, "cwd": str(cwd)})
            into_client, client_read = anyio.create_memory_object_stream(8)
            client_write, from_client = anyio.create_memory_object_stream(8)
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(wire.receive, process, into_client, incoming, ledger)
                tasks.start_soon(wire.send, process, from_client, outgoing, ledger)
                async with ClientSession(client_read, client_write) as session:
                    yield session
                await client_write.aclose()
                with anyio.fail_after(15):
                    identity["exit_status"] = await process.wait()
            check(identity["exit_status"] == 0 and wire.eof, "installed MCP server failed to close its clean stdio session")
            identity["reaped"] = clock()
        finally:
            if process.returncode is None:
                with anyio.CancelScope(shield=True):
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    with anyio.move_on_after(15):
                        await process.wait()


def cursor_token(expected, scope, offset):
    ident = (DESIGN, expected["run_id"], expected["revision"], *scope)
    key = json.dumps(ident, ensure_ascii=False, separators=(",", ":")).encode()
    return f"{digest(key)[:24]}.{offset}"


def pages(read, identity, action, field, **options):
    if action == "list_results":
        prefix = (field, None, None, None)
    elif action == "get_solver_diagnostics":
        prefix = ("attempts", options["case_id"])
    else:
        prefix = ("rows", options["evidence_id"], None)

    result, first, cursor, binding = [], None, None, None
    while True:
        page = read(action, **options, limit=PAGE, **({"cursor": cursor} if cursor else {}))
        if action == "list_results":
            total, next_cursor = page["counts"][field], page["next_cursor"][field]
            metadata = page["summary"]
        elif action == "get_solver_diagnostics":
            total, next_cursor = page["total_attempts"], page["next_cursor"]
            metadata = {key: page[key] for key in ("case_id", "diagnostics", "catalog_counts", "gaps", "warnings")}
        else:
            total, next_cursor = page["total_rows"], page["next_cursor"]
            metadata = {key: value for key, value in page.items() if key not in {"rows", "first_row", "next_cursor"}}
            check(page["first_row"] == len(result) and page["case_id"] == options["case_id"]
                  and page["evidence_id"] == options["evidence_id"], "spanwise page source or offset differs")
        run = page if action == "get_spanwise_data" else page.get("run", {})
        check(run.get("run_id") == identity["run_id"] and (action == "get_spanwise_data" or
              run["design_folder"] == DESIGN and run["revision"] == identity["revision"]), "paged evidence belongs to a different run")
        if action == "get_solver_diagnostics":
            check(page["case_id"] == options["case_id"], "diagnostic case changed")
        rows = page[field]
        check(type(total) is int and 0 <= total <= 100_000 and len(result) <= total
              and isinstance(rows, list) and len(rows) == min(PAGE, total - len(result)), "page length or total differs")
        if first is None:
            first, binding = page, (total, metadata)
        else:
            check((total, metadata) == binding, "paged evidence metadata changed")
        result.extend(rows)
        continuation = cursor_token(identity, prefix, len(result)) if len(result) < total else None
        check(next_cursor == continuation, "saved continuation skipped or repeated records or missed EOF")
        if next_cursor is None:
            return first, result
        cursor = next_cursor


def raw_sample(read, identity, case, key, sha, length, output):
    content = sha256()
    offset = 0
    while True:
        part = read("get_raw_solver_output", case_id=case, artifact_id=key, offset=offset, length=CHUNK)
        data = b64decode(part["data"], validate=True)
        check(part["run_id"] == identity["run_id"] and part["case_id"] == case and part["artifact_id"] == key
              and part["offset"] == offset and part["stored_bytes"] == length and part["encoding"] == "base64"
              and part["sha256"] == sha and len(data) == min(CHUNK, length - offset),
              "raw native chunk differs from its owning saved attempt")
        offset += len(data)
        content.update(data)
        output.write(data)
        check(part["next_offset"] == (offset if offset < length else None), "raw continuation skipped bytes or missed EOF")
        if offset == length:
            break
    check(content.hexdigest() == sha, "reconstructed native artifact differs from sealed object")
    return {"sha256": sha, "bytes": length}


def index_rows(rows, field):
    indexed = {row[field]: row for row in rows}
    check(len(indexed) == len(rows), "duplicate saved evidence identities")
    return indexed


def sampled_plot(read, local, identity, descriptor, folder):
    case, evidence = descriptor["case_id"], descriptor["evidence_id"]

    def checked_page(action, **options):
        observed = read(action, **options)
        check(observed == local(action, **options), "MCP source page differs from immutable saved rows")
        return observed

    page, rows = pages(checked_page, identity, "get_spanwise_data", "rows", case_id=case, evidence_id=evidence)
    plot = read("get_plot", case_id=case, plot_id=evidence)
    axes = (descriptor["plot"]["x"], descriptor["plot"]["y"])
    check(plot["run_id"] == identity["run_id"] and plot["case_id"] == case and plot["plot_id"] == evidence
          and plot["series_ids"] == [evidence] and plot["source_rows"] == page["total_rows"] == len(rows)
          and (descriptor.get("row_count") is None or descriptor["row_count"] == len(rows))
          and plot["source_rows"] == plot["rows_plotted"] + plot["excluded_rows"]
          and (plot["x"], plot["y"]) == axes
          and all(plot["units"][axis] == page["columns"][axis] for axis in axes),
          "MCP plot does not bind the saved series, counts or units")
    png = b64decode(plot.pop("image_base64"), validate=True)
    with folder.with_suffix(".png").open("xb") as stream:
        stream.write(png)
    save(folder.with_suffix(".json"), {"plot": plot, "series": descriptor, "rows": rows, "columns": page["columns"]})
    return {"source_rows": len(rows), "rows_plotted": plot["rows_plotted"], "sha256": digest(png)}


def check_attempts(case, book, attempts):
    expected = {key: {"case_id": case, "task_id": key, "state_sha256": item.get("state"),
                      "native_output_count": len(item["native"])} for key, item in book.items()}
    check(index_rows(attempts, "task_id") == expected, "diagnostic attempt does not match the owning saved capture")


def flow5_plots(saved, planned, cases, catalog, flow, series):
    diagnostic = saved["flow5"]
    check(flow["diagnostic_only"] is True and set(flow["phases"]) == set(FLOW5_PHASES)
          and set(diagnostic["selection"]) == set(FLOW5_PHASES)
          and flow["mission_identity"] == diagnostic["mission_identity"] == saved["mission_result"]["identity"],
          "saved Flow5 lacks owning diagnostic-only phase accounting")
    selected_plots = {}
    for phase, (metric, direction) in FLOW5_PHASES.items():
        key = f"flow5.{phase}"
        case, view = planned[key], cases[key]
        item = flow["phases"][phase]
        selection = diagnostic["selection"][phase]
        comparison = diagnostic["comparisons"].get(phase)
        evidence_id = f"{key}.projected_strips"
        if saved["revision"] == "b06":
            check(diagnostic["enabled"] is flow["enabled"] is False
                  and case["support"] == view["status"] == "excluded"
                  and case["reason_code"] == "flow5_geometry_unqualified"
                  and case["gap"] == case["reason"] == view["reason"] == selection["reason"] == CONTOUR_EXCLUSION
                  and item["status"] in {"disabled", "unresolved"} and comparison is None
                  and evidence_id not in series
                  and any(row.get("case_id") == key and row.get("reason") == CONTOUR_EXCLUSION
                          and row.get("reason_code") == case["reason_code"] for row in catalog["gaps"])
                  and any(row.get("id") == f"{key}-coverage" and row.get("source_ids") == [key]
                          and row.get("reason") == CONTOUR_EXCLUSION for row in catalog["warnings"]),
                  "B06 Flow5 contour exclusion or its source-linked coverage changed")
            continue

        scope = selection["considered_cases"]
        eligible = {row["case_id"]: row for row in selection["eligible"]}
        source = selection["selected"]
        missing = [case_id for case_id in scope if case_id not in eligible]
        check(saved["revision"] == "b19" and diagnostic["enabled"] is flow["enabled"] is True
              and case["category"] == "flow5" and case["gap"] is None
              and case["condition"]["scope"] == "supported primary direct observations"
              and case["condition"]["selection"] == direction
              and case["condition"]["selection_metric"] == item["metric"] == selection["metric"] == metric
              and scope and scope == case["depends_on"] and len(set(scope)) == len(scope)
              and len(eligible) == len(selection["eligible"]) and eligible.keys() <= set(scope)
              and item["considered_count"] == len(scope) and item["eligible_count"] == len(eligible)
              and item["coverage_gaps"] == missing and item["coverage"] == selection["coverage"] ==
              ("partial" if missing else "complete") and item["selected"] == source
              and item["selection_status"] == selection["status"]
              and item["evidence_links"].get("Selection evidence") == f"/flow5/selection/{phase}"
              and item.get("binding_verified") is not False
              and (source is None and not eligible or source is not None and source == eligible.get(source["case_id"])),
              "B19 Flow5 lost the reviewed selection scope, candidates or evidence binding")

        if item["status"] == "compared":
            row = series.get(evidence_id)
            check(source and comparison and comparison["status"] == "compared"
                  and comparison["case_id"] == source["case_id"] and item["binding_verified"] is True
                  and row and row["case_id"] == source["case_id"] and row["method"] == "flow5"
                  and row["diagnostic_only"] is True
                  and row["source_id"] == item["evidence_links"].get("Span loads and wake") ==
                  f"/flow5/comparisons/{phase}/distribution",
                  "saved Flow5 phase lost its source-linked comparison")
            selected_plots[f"flow5-{phase}"] = row
            continue

        linked_gap = any(row.get("quantity") == f"flow5 {phase} comparison"
                         and row.get("case_id") == (source["case_id"] if source else None)
                         and row.get("status") == "unresolved" and row.get("missing_case_ids") == missing
                         and row.get("reason") == " ".join(item["warnings"])
                         and row.get("evidence_links") == item["evidence_links"] for row in catalog["gaps"])
        check(item["status"] == case["support"] == view["status"] == "unresolved"
              and item["warnings"] and evidence_id not in series and linked_gap,
              "B19 Flow5 unresolved phase lacks scoped saved diagnostics and warnings")
        if source is None:
            check(comparison is None and selection["status"] == "unresolved" and
                  case["reason"] == view["reason"] == selection["reason"] == NO_FLOW5_CANDIDATE
                  and "No supported point was selected." in item["warnings"],
                  "B19 Flow5 empty eligible scope lacks the saved powered-case reason")
            continue
        reason = (comparison or {}).get("reason")
        check(comparison and comparison["status"] == "unresolved" and comparison["case_id"] == source["case_id"]
              and isinstance(reason, str) and reason.strip()
              and reason not in {"The saved comparison did not complete.", "No comparison outcome was saved."}
              and reason == case["reason"] == view["reason"] and reason in item["warnings"]
              and item["evidence_links"].get("Comparison evidence") == f"/flow5/comparisons/{phase}",
              "B19 Flow5 unresolved comparison lacks its recorded cause and warning")
    return selected_plots


def validate_saved(read, local, helper, identity, saved, wire, tree, export):
    from planeopt.fw_successor_routine_report import public_record

    evaluation = read("get_evaluation")
    saved_view = public_record(saved)
    check(all(evaluation[key] == saved_view[key] for key in
              ("run_id", "revision", "design_folder", "engine", "configuration", "plan_fingerprint", "status", "cases",
               "omissions")), "installed MCP evaluation differs from the sealed saved result")
    followups = read("list_investigations")
    check(followups == {key: evaluation[key] for key in ("run_id", "revision", "engine", "investigations", "result")},
          "installed MCP saved investigation roster differs")

    def checked(action, **options):
        answer = read(action, **options)
        check(answer == local(action, **options), "MCP response differs from direct reads of the sealed saved source")
        return answer

    catalog = {}
    for section in SECTIONS:
        first, catalog[section] = pages(checked, identity, "list_results", section, section=section)
    planned = index_rows(saved["cases"], "case_id")
    cases = index_rows(catalog["cases"], "case_id")
    check(planned.keys() == cases.keys(), "MCP case roster differs from the saved plan")
    omitted = {key for key, case in cases.items() if case.get("state") == "omitted" or case["status"] == "omitted"}
    check(omitted == set(saved["mission_result"].get("omitted", [])),
          "MCP omitted cases differ from the saved omission ledger")
    unsupported = {key: case for key, case in cases.items() if case["support"] != "available" and key not in omitted}

    trace = helper.progress_evidence(saved, wire)
    report = saved["mission_result"]["report"]
    check(first["summary"]["mission"]["grid"] == report["grid"], "MCP CG grid differs from the saved report")
    geometry = checked("get_design_geometry")
    helper.installation_evidence(geometry, saved)
    stability = read("get_mission_stability")
    check(stability["run_id"] == identity["run_id"] and stability["owner_verified"] and stability["run_id_verified"]
          and stability["cruise_stability"] == first["summary"]["cruise_stability"],
          "MCP stability results differ from the verified owning inventory")

    sampled, governors = helper.tool_slots(saved)
    for role in ("W6", "W12"):
        point = stability["cruise_stability"][role].get("governing") or {}
        check(point.get("case_id") == governors[role], "saved W6/W12 governor changed")
    series = index_rows(catalog["series"], "evidence_id")
    raw_items = {
        (row["case_id"], row["artifact_id"]): row for row in catalog["raw_artifacts"]
    }
    check(len(raw_items) == len(catalog["raw_artifacts"]), "duplicate raw attempt artifacts")
    raw, diagnostics = {}, {}
    zero_native = []
    flow = stability["flow5"]
    for case in dict.fromkeys([*sampled, helper.VSM, *helper.FLOWS, *sorted(unsupported), *sorted(omitted)]):
        point = checked("get_operating_point", case_id=case)
        check(point["run"]["run_id"] == identity["run_id"] and point["case"]["case_id"] == case
              and point["case"].get("dense_binding") != "mismatch" and point["case"].get("observation_verified") is not False,
              "MCP operating point lost its owning saved observation")
        if case in unsupported or case in omitted:
            check(point["case"]["support"] != "available" and bool(point["gaps"] or point["case"].get("reason")),
                  "MCP lost an unsupported or omitted case's disposition")
        if case not in sampled and case not in (helper.VSM, *helper.FLOWS):
            continue
        observed, attempts = pages(checked, identity, "get_solver_diagnostics", "attempts", case_id=case)
        book = saved["evidence_index"].get(case, {}).get("attempts", {})
        expected_ordinal = {str(item["artifact_id"]).partition(":")[0] for item in catalog["raw_artifacts"]
                            if item["case_id"] == case}
        check(expected_ordinal == set(book), "catalogued AVL artifacts differ from the owning attempts")
        check_attempts(case, book, attempts)
        check(observed["diagnostics"]["mission"]["work"] == saved["work"], "MCP diagnostic work ledger differs")
        diagnostics[case] = {"native_capture_entries": len(book), "public_attempt_rows": len(attempts)}
        if not book:
            zero_native.append(case)
            continue
        if case not in (*helper.SEEDS, *helper.SIGNED, helper.CRUISE):
            continue
        attempt = max(book, key=int)
        for artifact in ("commands.txt", "strips.txt"):
            key = f"{attempt}:{artifact}"
            sha = book[attempt]["native"][artifact]
            item = raw_items[(case, key)]
            inventory = tree["inventory"][f"objects/{sha}"]
            check(item["sha256"] == sha == inventory["sha256"], "raw listing differs from the tree receipt")
            filename = f"native-{len(raw):03}.bin"
            with (export / filename).open("xb") as stream:
                joined = raw_sample(read, identity, case, key, sha, inventory["bytes"], stream)
            raw[filename] = {"case_id": case, "artifact_id": key, **joined}
    check(helper.VSM in zero_native and any(record["native_capture_entries"] for record in diagnostics.values()),
          "readback did not distinguish zero native captures from real attempts")
    low = pages(checked, identity, "get_solver_diagnostics", "attempts", case_id=helper.VSM)[0]["diagnostics"]["low_speed"]
    check(low["physical_stall"] == "unresolved", "saved low-speed diagnostic assigned physical stall")
    selected = {"cruise": series[f"{helper.CRUISE}:native-strips"],
                "vsm": next(item for item in series.values() if item["case_id"] == helper.VSM
                            and item["quantity"] == "vsm-lift-curve")}
    selected.update(flow5_plots(saved, planned, cases, catalog, flow, series))
    plots = {label: sampled_plot(read, local, identity, row, export / label) for label, row in selected.items()}
    check(plots["cruise"]["rows_plotted"] > 0 and plots["vsm"]["source_rows"] == 9
          and plots["vsm"]["rows_plotted"] == low["counts"]["supported_states"],
          "cruise or VSM plot support differs from the saved evidence")
    save(export / "joins.json", {"native_artifacts": raw, "sampled_diagnostics": diagnostics,
                                "zero_native_capture_cases": zero_native, "governors": governors, "cg": trace,
                                "catalog_counts": {key: len(rows) for key, rows in catalog.items()},
                                "unsupported_roles": sorted(unsupported), "omitted_roles": sorted(omitted),
                                "plots": plots})
    return {"catalog_counts": {key: len(rows) for key, rows in catalog.items()},
            "sampled_roles": len(diagnostics), "zero_native_capture_roles": len(zero_native),
            "unsupported_roles": len(unsupported), "omitted_roles": len(omitted), "cg_retraction_verified": True,
            "complete_cg_grid_roles": trace["grid"], "complete_cg_cruise_roles": trace["cruise"],
            "flow5": {key: value["status"] for key, value in flow["phases"].items()},
            "native_artifacts": len(raw), "plot_source_rows": {key: item["source_rows"] for key, item in plots.items()}}


def handshake(startup, tool_list, original_startup, original_tools):
    check(startup == original_startup and tool_list == original_tools and tool_list.get("nextCursor") is None,
          "ordinary installed MCP startup or advertised schema differs from original controller")
    tools = index_rows(tool_list["tools"], "name")
    check(set(METHODS) <= tools.keys(), "ordinary installed MCP lacks a required saved method")
    for name in METHODS:
        schema = tools[name]["inputSchema"]
        check({"design_folder", "run_id"} <= set(schema["required"]) and
              set(METHODS[name]) <= schema["properties"].keys(), "approved saved case/run binding changed")


def worker_environment(output, protected):
    parent = output.parent
    paths = [Path(os.environ["HOME"]), Path(os.environ["TMPDIR"]), Path(sys.pycache_prefix)]
    check(len(set(paths)) == len(paths) and all(path.is_absolute() and path.resolve(strict=True) == path for path in paths),
          "client HOME, temp and bytecode prefix must be distinct canonical private directories")
    for path in paths:
        info = path.stat()
        check(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700 and info.st_uid == os.getuid()
              and not any(path.is_relative_to(source) or source.is_relative_to(path) for source in [parent, *protected])
              and sum(path.is_relative_to(other) or other.is_relative_to(path) for other in paths) == 1,
              "client scratch overlaps source, output, or another client role")
    check(not any(paths[2].iterdir()), "client bytecode prefix must be empty")


async def exchange(argv, private, env, output, initial, tools, verify):
    import anyio

    wire = Wire(output)
    process = {}
    async with stdio(argv, private["server-cwd"], env, wire, process) as session:
        with anyio.fail_after(RPC_S):
            observed_init = (await session.initialize()).model_dump(mode="json", by_alias=True)
            observed_tools = (await session.list_tools()).model_dump(mode="json", by_alias=True)
        save(output / "initialize.json", observed_init)
        save(output / "server-tools.json", observed_tools)
        handshake(observed_init, observed_tools, initial, tools)
        calls = 0

        async def call(action, parameters):
            nonlocal calls
            calls += 1
            check(calls <= REQUESTS, "saved request count exceeds its reviewed bound")
            with anyio.fail_after(RPC_S):
                reply = await session.call_tool(action, arguments=parameters)
            return tool_reply(action, reply.model_dump(mode="json", by_alias=True))

        summary = await anyio.to_thread.run_sync(verify, call)
    check(wire.eof and wire.sent == calls + 3 and wire.received == calls + 2,
          "MCP stdio contained unexpected frames or did not reach clean EOF")
    return summary, {"calls": calls, "frames_from_client": wire.sent, "frames_from_server": wire.received,
                    "eof": wire.eof, "server": process, "independent_cleanup_receipt_required": True}


def run(args):
    check(sys.platform == "linux" and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.safe_path
          and sys.pycache_prefix, "use the registered isolated Linux interpreter and private bytecode prefix")
    root, arm, capture, output = (path.absolute() for path in (args.run, args.arm_root, args.capture, args.output))
    check(all(path.resolve(strict=True) == path and path.is_dir() for path in (root, arm, capture)),
          "run, registered arm and controller capture must be canonical")
    helper, index = receipt_reader(arm, capture, args.capture_sha256)
    expected, saved, wire, tree, deployment, seals = helper.receipt_sources(
        root, arm, capture, args.capture_sha256, args.tree_receipt, args.tree_sha256)
    check(expected["design_folder"] == saved["design_folder"] == DESIGN, "saved design owner differs")
    protected = [arm, capture, args.tree_receipt.absolute(), args.read_protocol.absolute(), Path(sys.prefix).resolve()]
    helper.private_output(output, protected)
    worker_environment(output, protected)
    helper.mount_check(root, tree, output)
    python = installed_pins(deployment, expected["model_sha256"])
    import anyio

    startup_pin = index["artifacts"]["initialize.json"]["sha256"]
    tools_pin = index["artifacts"]["server-tools.json"]["sha256"]
    protocol_pin(sealed(args.read_protocol.absolute(), args.read_protocol_sha256), startup_pin, tools_pin)
    initial = decode(helper.artifact(capture, index, "initialize.json"))
    tools = decode(helper.artifact(capture, index, "server-tools.json"))
    from planeopt.fw_results import inspect_saved

    output.mkdir(mode=0o700)
    export = output / "exports"
    export.mkdir(mode=0o700)
    private, env = server_environment(output)
    command = server_command(python, arm, private["server-bytecode"])

    def verify(call):
        def read(action, **options):
            parameters = bounded_arguments(DESIGN, expected["run_id"], action, options)
            return anyio.from_thread.run(call, action, parameters)

        def local(action, **options):
            return inspect_saved(root.parent.parent, expected["run_id"], action, **options)

        return validate_saved(read, local, helper, expected, saved, wire, tree, export)

    started = clock()
    summary, cleanup = anyio.run(exchange, command, private, env, output, initial, tools, verify)
    helper.bound_file(root / "result.json", expected["result_sha256"])
    helper.check_model(expected["model_sha256"])
    public = {"schema": "fw-m7-stock-mcp-public-v1", "wing": expected["revision"],
              "configuration": expected["configuration"], "independent_cleanup_receipt_required": True, **summary}
    save(output / "public.json", public)
    artifacts = {path.relative_to(output).as_posix(): hash_file(path) for path in
                 [*(output / name for name in ("public.json", "server.stderr", "server-start.json", "client.jsonl",
                                               "server.jsonl", "wire-clocks.jsonl", "initialize.json", "server-tools.json")),
                  *sorted(export.iterdir())]}
    save(output / "mcp-readback.json", {
        "schema": RECEIPT, "run_id": expected["run_id"], "wing": expected["revision"],
        "configuration": saved["configuration"], "result_sha256": expected["result_sha256"],
        "controller_capture_sha256": args.capture_sha256, "tree_receipt_sha256": args.tree_sha256,
        **seals, "read_protocol_sha256": args.read_protocol_sha256,
        "initialize_sha256": startup_pin, "server_tools_sha256": tools_pin,
        "driver_sha256": hash_file(Path(__file__).resolve()), "python_sha256": deployment["python"]["sha256"],
        "model_sha256": expected["model_sha256"], "claims": summary, "artifacts_sha256": artifacts,
        "stdio": cleanup, "started": started, "sealed": clock(),
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--arm-root", type=Path, required=True)
    parser.add_argument("--capture-sha256", required=True)
    parser.add_argument("--tree-receipt", type=Path, required=True)
    parser.add_argument("--tree-sha256", required=True)
    parser.add_argument("--read-protocol", type=Path, required=True)
    parser.add_argument("--read-protocol-sha256", required=True)
    try:
        run(parser.parse_args(argv))
    except Invalid as error:
        parser.exit(2, f"Stock installed MCP readback failed: {error}.\n")
    except Exception as error:
        parser.exit(2, f"Stock installed MCP readback failed ({type(error).__name__}). Inspect private partial evidence.\n")
    print("Stock installed MCP checks completed. The independent cleanup receipt is required.")


if __name__ == "__main__":
    main()
