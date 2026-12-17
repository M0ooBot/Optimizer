"""Synthetic controls for the installed MCP readback worker."""

from base64 import b64encode
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import mcp_readback as mcp


RUN = "fw_routine-" + "a" * 32
IDENTITY = {"run_id": RUN, "revision": "b19"}
RUN_REF = {"run_id": RUN, "revision": "b19", "design_folder": mcp.DESIGN}
ROLE = "warm-expected.cruise.pack_forward.level"
EVIDENCE = ROLE + ":native-strips"


def inventory_page(rows, total, cursor):
    return {"run": RUN_REF, "summary": {}, "cases": rows,
            "counts": {"cases": total}, "next_cursor": {"cases": cursor}}


def raw_reply(blob, offset, key):
    return {"run_id": RUN, "case_id": ROLE, "artifact_id": key, "stored_bytes": len(blob),
            "offset": offset, "next_offset": offset + mcp.CHUNK if offset + mcp.CHUNK < len(blob) else None,
            "data": b64encode(blob[offset:offset + mcp.CHUNK]).decode(), "sha256": mcp.digest(blob),
            "encoding": "base64"}


class ProtocolTests(unittest.TestCase):
    def test_solver_tools_and_cross_run_options_are_rejected(self):
        for method, args in (
            ("screen_design", {}), ("investigate", {}), ("evaluate_candidate", {}),
            ("get_operating_point", {"case_id": ROLE, "other_run_id": RUN}),
            ("get_spanwise_data", {"case_id": ROLE, "evidence_id": "../foreign", "limit": mcp.PAGE}),
            ("get_solver_diagnostics", {"case_id": ROLE, "limit": 257}),
            ("get_raw_solver_output", {"case_id": ROLE, "artifact_id": "2:commands.txt",
                                       "offset": 0, "length": mcp.CHUNK + 1}),
            ("list_results", {"section": "cases"}),
        ):
            with self.subTest(method=method, args=args), self.assertRaises(mcp.Invalid):
                mcp.bounded_arguments(mcp.DESIGN, RUN, method, args)
        self.assertEqual(mcp.bounded_arguments(mcp.DESIGN, RUN, "get_operating_point", {"case_id": ROLE}),
                         {"design_folder": mcp.DESIGN, "run_id": RUN, "case_id": ROLE})

    def test_unmodified_server_argv_and_private_environment(self):
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            dirs, env = mcp.server_environment(output)
            argv = mcp.server_command(Path("/venv/bin/python"), Path("/arm"), dirs["server-bytecode"])
            self.assertEqual(argv[1:3], ["-I", "-B"])
            self.assertEqual(argv[5:7], ["-m", "planeopt.mvp_server"])
            self.assertEqual(set(arg for arg in argv if arg.startswith("--")),
                             {"--designs-root", "--catalog", "--compute-mode", "--cpu-limit", "--no-accelerators"})
            self.assertEqual(list(Path(env["PATH"]).iterdir()), [])
            self.assertEqual(list(dirs["server-bytecode"].iterdir()), [])
            self.assertNotEqual(env["HOME"], env["TMPDIR"])
            self.assertNotIn("LD_LIBRARY_PATH", env)

    def test_handshake_preserves_full_installed_roster_and_requires_exact_schema(self):
        tools = {"tools": [{"name": name, "inputSchema": {
            "required": ["design_folder", "run_id"],
            "properties": {key: {} for key in ("design_folder", "run_id", *options)},
        }} for name, options in mcp.METHODS.items()] + [{"name": "investigate"}], "nextCursor": None}
        startup = {"protocolVersion": "2025-11-25", "serverInfo": {"name": "Aircraft design studies"}}
        mcp.handshake(startup, tools, startup, tools)
        modified = deepcopy(tools)
        modified["tools"].pop()
        with self.assertRaisesRegex(mcp.Invalid, "advertised schema"):
            mcp.handshake(startup, modified, startup, tools)
        with self.assertRaisesRegex(mcp.Invalid, "advertised schema"):
            mcp.handshake(startup | {"protocolVersion": "different"}, tools, startup, tools)

    def test_structured_reply_checks_text_and_plot_checks_image(self):
        answer = {"run_id": RUN}
        result = {"structuredContent": answer, "content": [{"type": "text", "text": mcp.encode(answer).decode()}],
                  "isError": False}
        self.assertEqual(mcp.tool_reply("get_evaluation", result), answer)
        result["content"][0]["text"] = "{}"
        with self.assertRaisesRegex(mcp.Invalid, "structured and textual"):
            mcp.tool_reply("get_evaluation", result)
        image = b64encode(mcp.PNG).decode()
        plot = {"content": [{"type": "text", "text": '{"format":"image/png"}'},
                            {"type": "image", "mimeType": "image/png", "data": image}],
                "isError": False, "structuredContent": None}
        self.assertEqual(mcp.tool_reply("get_plot", plot)["image_base64"], image)
        plot["content"][1]["data"] = b64encode(b"not PNG").decode()
        with self.assertRaisesRegex(mcp.Invalid, "plot image"):
            mcp.tool_reply("get_plot", plot)

    def test_partial_wire_chunk_rejoins_exact_input_bytes(self):
        wire = mcp.Wire(None)
        buffer = bytearray()
        self.assertEqual(list(wire.messages(buffer, b'{"jsonrpc":')), [])
        self.assertEqual(list(wire.messages(buffer, b'"2.0"}\n{"id":')),
                         [b'{"jsonrpc":"2.0"}\n'])
        self.assertEqual(list(wire.messages(buffer, b'7}\n')), [b'{"id":7}\n'])
        self.assertFalse(buffer)
        with self.assertRaisesRegex(mcp.Invalid, "empty or oversized"):
            list(wire.messages(buffer, b"\n"))


class EvidenceTests(unittest.TestCase):
    def test_inventory_scope_offset_and_eof(self):
        original = [{"case_id": f"role-{i}"} for i in range(mcp.PAGE + 2)]
        cursor = mcp.cursor_token(IDENTITY, ("cases", None, None, None), mcp.PAGE)

        def receive(_, **options):
            if "cursor" not in options:
                return inventory_page(original[:mcp.PAGE], len(original), cursor)
            return inventory_page(original[mcp.PAGE:], len(original), None)

        self.assertEqual(mcp.pages(receive, IDENTITY, "list_results", "cases", section="cases")[1], original)
        for bad in (cursor.replace(f".{mcp.PAGE}", f".{mcp.PAGE + 1}"), None, "a" * 24 + f".{mcp.PAGE}"):
            with self.subTest(cursor=bad), self.assertRaisesRegex(mcp.Invalid, "continuation"):
                mcp.pages(lambda *_args, **_options: inventory_page(original[:mcp.PAGE], len(original), bad),
                          IDENTITY, "list_results", "cases", section="cases")

    def test_spanwise_top_level_identity_and_zero_attempts(self):
        span = {"run_id": RUN, "case_id": ROLE, "evidence_id": EVIDENCE, "total_rows": 1,
                "first_row": 0, "rows": [{"y_m": 0}], "next_cursor": None, "columns": {"y_m": "m"}}
        read = lambda *_args, **_options: span
        self.assertEqual(mcp.pages(read, IDENTITY, "get_spanwise_data", "rows", case_id=ROLE,
                                   evidence_id=EVIDENCE)[1], [{"y_m": 0}])
        span["run"] = {"run_id": span.pop("run_id")}
        with self.assertRaisesRegex(mcp.Invalid, "different run"):
            mcp.pages(read, IDENTITY, "get_spanwise_data", "rows", case_id=ROLE, evidence_id=EVIDENCE)
        diagnostic = {"run": RUN_REF, "case_id": ROLE, "total_attempts": 0, "attempts": [], "next_cursor": None,
                      "warnings": [], "gaps": [], "diagnostics": {}, "catalog_counts": {}}
        self.assertEqual(mcp.pages(lambda *_a, **_kw: diagnostic, IDENTITY,
                                   "get_solver_diagnostics", "attempts", case_id=ROLE)[1], [])

    def test_diagnostic_attempt_joins_keep_raw_only_and_zero_state_distinct(self):
        book = {"1": {"native": {"commands.txt": "a"}}, "2": {"state": "b", "native": {"commands.txt": "c"}}}
        attempts = [{"case_id": ROLE, "task_id": "1", "state_sha256": None, "native_output_count": 1},
                    {"case_id": ROLE, "task_id": "2", "state_sha256": "b", "native_output_count": 1}]
        mcp.check_attempts(ROLE, book, attempts)
        mcp.check_attempts(ROLE, {}, [])
        for change in ({"case_id": "foreign"}, {"state_sha256": "b"}, {"native_output_count": 2}):
            with self.subTest(change=change), self.assertRaisesRegex(mcp.Invalid, "owning saved capture"):
                mcp.check_attempts(ROLE, book, [attempts[0] | change, attempts[1]])
        with self.assertRaisesRegex(mcp.Invalid, "owning saved capture"):
            mcp.check_attempts(ROLE, book, [])

    def test_mission_blob_spanwise_total_matches_plot_without_advertised_count(self):
        key = "low-speed.vsm:vsm-lift-curve"
        role = "low-speed.vsm"
        rows = [{"alpha_deg": 0, "cl": 0.05}]
        columns = {"alpha_deg": "deg", "cl": "1"}
        descriptor = {"case_id": role, "evidence_id": key, "row_count": None,
                      "plot": {"x": "alpha_deg", "y": "cl"}}
        span = descriptor | {"run_id": RUN, "rows": rows, "total_rows": len(rows), "first_row": 0,
                             "next_cursor": None, "columns": columns}
        plot = {"case_id": role, "plot_id": key, "series_ids": [key], "run_id": RUN, "source_rows": len(rows),
                "rows_plotted": 1, "excluded_rows": 0, "x": "alpha_deg", "y": "cl", "units": columns,
                "image_base64": b64encode(mcp.PNG).decode()}

        def read(action, **_options):
            return dict(plot if action == "get_plot" else span)

        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self.assertEqual(mcp.sampled_plot(read, read, IDENTITY, descriptor, folder / "ok")["source_rows"], 1)
            wrong = descriptor | {"row_count": 2}
            with self.assertRaisesRegex(mcp.Invalid, "counts"):
                mcp.sampled_plot(read, read, IDENTITY, wrong, folder / "wrong-index-count")
            plot.update(source_rows=2, excluded_rows=1)
            with self.assertRaisesRegex(mcp.Invalid, "counts"):
                mcp.sampled_plot(read, read, IDENTITY, descriptor, folder / "wrong-plot-count")
            span["total_rows"] = 2
            with self.assertRaisesRegex(mcp.Invalid, "page length"):
                mcp.sampled_plot(read, read, IDENTITY, descriptor, folder / "wrong-page-count")

    def test_raw_hash_scope_continuation_and_eof(self):
        blob = b"x" * mcp.CHUNK + b"last 10!"
        key = "2:commands.txt"

        def read(_, **options):
            return raw_reply(blob, options["offset"], key)

        output = BytesIO()
        self.assertEqual(mcp.raw_sample(read, IDENTITY, ROLE, key, mcp.digest(blob), len(blob), output)["bytes"], len(blob))
        self.assertEqual(output.getvalue(), blob)
        for change in ({"next_offset": None}, {"offset": 1}, {"case_id": "foreign"}, {"sha256": "f" * 64}):
            with self.subTest(change=change), self.assertRaises(mcp.Invalid):
                mcp.raw_sample(lambda _action, **options: read(_action, **options) | change,
                               IDENTITY, ROLE, key, mcp.digest(blob), len(blob), BytesIO())
        bad_data = b64encode(b"y" * mcp.CHUNK).decode()

        def tampered(action, **options):
            result = read(action, **options)
            if options["offset"] == 0:
                result["data"] = bad_data
            return result

        with self.assertRaisesRegex(mcp.Invalid, "reconstructed"):
            mcp.raw_sample(tampered, IDENTITY, ROLE, key, mcp.digest(blob), len(blob), BytesIO())


class FlowCoverageTests(unittest.TestCase):
    def fixture(self, wing):
        enabled = wing == "b19"
        diagnostic = {"enabled": enabled, "mission_identity": "model", "selection": {}, "comparisons": {}}
        saved = {"revision": wing, "mission_result": {"identity": "model"}, "flow5": diagnostic}
        flow = {"diagnostic_only": True, "enabled": enabled, "mission_identity": "model", "phases": {}}
        planned, cases, catalog = {}, {}, {"gaps": [], "warnings": []}
        for phase, (metric, direction) in mcp.FLOW5_PHASES.items():
            key = f"flow5.{phase}"
            scope = [f"primary.{phase}.one", f"primary.{phase}.two"]
            reason = mcp.NO_FLOW5_CANDIDATE if enabled else mcp.CONTOUR_EXCLUSION
            status = "unresolved" if enabled else "excluded"
            planned[key] = {"category": "flow5", "depends_on": scope, "gap": None if enabled else reason,
                            "condition": {"scope": "supported primary direct observations", "selection": direction,
                                          "selection_metric": metric}, "reason": reason, "support": status,
                            "reason_code": "case_unresolved" if enabled else "flow5_geometry_unqualified"}
            cases[key] = {"status": status, "reason": reason}
            diagnostic["selection"][phase] = {"considered_cases": scope, "eligible": [], "selected": None,
                                               "coverage": "partial", "status": "unresolved",
                                               "metric": metric, "reason": reason}
            links = {"Selection evidence": f"/flow5/selection/{phase}"}
            flow["phases"][phase] = {"considered_count": len(scope), "eligible_count": 0, "selected": None,
                                     "coverage_gaps": scope, "coverage": "partial", "metric": metric,
                                     "selection_status": "unresolved", "status": "unresolved",
                                     "warnings": ["No supported point was selected."], "evidence_links": links}
            if enabled:
                catalog["gaps"].append({"case_id": None, "quantity": f"flow5 {phase} comparison",
                                        "status": "unresolved", "missing_case_ids": scope, "evidence_links": links,
                                        "reason": "No supported point was selected."})
            else:
                catalog["gaps"].append({"case_id": key, "reason_code": "flow5_geometry_unqualified", "reason": reason})
                catalog["warnings"].append({"id": f"{key}-coverage", "source_ids": [key], "reason": reason})
        return saved, planned, cases, catalog, flow, {}

    def test_b06_requires_both_contour_exclusions_and_coverage_links(self):
        inputs = self.fixture("b06")
        self.assertEqual(mcp.flow5_plots(*inputs), {})
        for target, change in (
            (1, {"reason": "generic exclusion"}),
            (2, {"status": "unavailable"}),
        ):
            with self.subTest(target=target):
                edited = deepcopy(inputs)
                edited[target]["flow5.climb"].update(change)
                with self.assertRaisesRegex(mcp.Invalid, "B06 Flow5 contour exclusion"):
                    mcp.flow5_plots(*edited)
        inputs[3]["warnings"].pop()
        with self.assertRaisesRegex(mcp.Invalid, "B06 Flow5 contour exclusion"):
            mcp.flow5_plots(*inputs)

    def test_b19_empty_selection_requires_reviewed_scope_and_specific_warnings(self):
        inputs = self.fixture("b19")
        self.assertEqual(mcp.flow5_plots(*inputs), {})
        wrong_scope = deepcopy(inputs)
        wrong_scope[1]["flow5.cruise"]["depends_on"] = ["foreign"]
        with self.assertRaisesRegex(mcp.Invalid, "reviewed selection scope"):
            mcp.flow5_plots(*wrong_scope)
        generic = deepcopy(inputs)
        generic[4]["phases"]["cruise"]["warnings"] = ["Unresolved"]
        generic[3]["gaps"][0]["reason"] = "Unresolved"
        with self.assertRaisesRegex(mcp.Invalid, "saved powered-case reason"):
            mcp.flow5_plots(*generic)
        inputs[3]["gaps"].pop()
        with self.assertRaisesRegex(mcp.Invalid, "scoped saved diagnostics"):
            mcp.flow5_plots(*inputs)

    def test_b19_unresolved_selected_case_requires_saved_comparison_cause(self):
        inputs = self.fixture("b19")
        saved, planned, cases, catalog, flow, _series = inputs
        phase = "cruise"
        key = "flow5.cruise"
        reason = "Monotone lift bracket does not contain the AVL lift"
        case_id = "primary.cruise.one"
        source = {"case_id": case_id, "state_id": 2, "value": 1}
        selection = saved["flow5"]["selection"][phase]
        selection.update(eligible=[source], selected=source, status="selected", reason=None)
        saved["flow5"]["comparisons"][phase] = {"case_id": case_id, "status": "unresolved", "reason": reason}
        planned[key]["reason"] = cases[key]["reason"] = reason
        view = flow["phases"][phase]
        view.update(eligible_count=1, coverage_gaps=["primary.cruise.two"], selected=source,
                    selection_status="selected", warnings=[reason])
        view["evidence_links"]["Comparison evidence"] = "/flow5/comparisons/cruise"
        catalog["gaps"][0].update(case_id=case_id, missing_case_ids=view["coverage_gaps"], reason=reason)
        self.assertEqual(mcp.flow5_plots(*inputs), {})
        saved["flow5"]["comparisons"][phase]["reason"] = None
        with self.assertRaisesRegex(mcp.Invalid, "recorded cause"):
            mcp.flow5_plots(*inputs)


if __name__ == "__main__":
    unittest.main()
