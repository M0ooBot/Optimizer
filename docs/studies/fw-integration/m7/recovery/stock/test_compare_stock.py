"""Small synthetic checks for the independent complete-stock comparison."""
from copy import deepcopy
from io import BytesIO
import itertools
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import compare_stock as compare


DECK, COMMAND, TOTALS, STABILITY, OBSERVATION, DENSE = (digit * 64 for digit in "abcdef")
ROLE = "warm-expected.launch.initial.level"
ROLE2 = "warm-low.launch.established.steady"


def stock_case(key, pitch, *, configuration="stock-direct-v1", body_y=None, request=None, supported="direct"):
    condition = dict(cg_xyz_m=[.3, 0., 0.], speed_m_s=8, day="warm", mass_case="expected", placement="pack_forward",
                     phase="launch", role="initial", power_mode="level")
    state = dict(status="supported", aero_status="supported", state_id=1, pitch_residual_nm=pitch,
                 moment_body_nm=[.1, pitch if body_y is None else body_y, .2],
                 lift_n=42., normal_residual_n=0., axial_excess_n=-0., thrust_n=2.,
                 avl=dict(axes=dict(body=compare.BODY, geometry=compare.GEOMETRY),
                          reference=dict(actual_cg_geometry_m=condition["cg_xyz_m"]),
                          moment=dict(body_about_cg_nm=[.1, .5, .2])),
                 installed_propulsion=dict(status="observed", thrust_n=2., power=dict(thrust_n=2.),
                                           electrical_equilibrium_supported=True, electrical_power_w=24.))
    if request is not None:
        state["requested_thrust_n"] = state["installed_propulsion"]["requested_thrust_n"] = request
    category, mode = "launch", "level"
    plan = dict(case_id=key, category=category, mode=mode, condition=condition, depends_on=[])
    record = dict(id=key, condition=condition, phase=category, mode=mode, state=state, checks={},
                  observation_hashes=dict(full=OBSERVATION), counts=dict(process_starts=1), execution="dispatched")
    attempt = dict(native={"commands.txt": COMMAND, "airplane.avl": DECK,
                           "totals.txt": TOTALS, "stability.txt": STABILITY})
    case = plan | dict(support=supported, source_ids=["avl:restricted"])
    saved = dict(configuration=dict(id=configuration), plan_fingerprint_input=dict(cases=[plan]), cases=[case],
                 mission_result=dict(records={key: record}),
                 evidence_index={key: dict(case=DENSE, attempts={"1": attempt})})
    native = {(key, 1): (COMMAND, DECK, True)}
    return saved, native


def historical_role(saved):
    condition = saved["cases"][0]["condition"]
    return compare.pick(condition, ("day", "mass_case", "phase", "placement", "power_mode", "role", "speed_m_s"))


def phase_span(first, last, *, utc_start=None):
    utc = first if utc_start is None else utc_start
    closed = dict(at_ns=last, utc_ns=utc + last - first)
    return dict(pre_spawn=dict(at_ns=first, utc_ns=utc),
                child_exit=dict(at_ns=last - 1, utc_ns=utc + last - first - 1),
                terminal=closed, admitted=closed)


class ComparisonTests(unittest.TestCase):
    def test_alias_once_and_thrust_appearance(self):
        left, one = stock_case(ROLE, -.00001)
        right, two = stock_case(ROLE, .00001, configuration="stock-direct-v2", request=2.1)
        historical = {ROLE: dict(physical_role=historical_role(left), historical={})}
        report = compare.compare_roles(left, right, one, two, historical)
        role = report["roles"][ROLE]
        pitch = role["metrics"]["pitch_residual_nm"]
        self.assertEqual(pitch["status"], "comparable")
        self.assertEqual(pitch["sign_change"], "crosses_zero")
        self.assertTrue(report["exact_sign_changes"][0]["historical_pitch_role"])
        self.assertEqual(len(pitch["pointers"]), 2)
        self.assertNotIn("moment_body_nm.y", role["metrics"])
        self.assertEqual(role["metrics"]["avl_body_y_moment_nm"]["d1"]["value"], .5)
        self.assertEqual(role["metrics"]["applied_thrust_n"]["status"], "incompatible_basis")
        self.assertEqual(role["metrics"]["requested_thrust_n"]["d1"]["availability"], "v1_field_absent")
        self.assertEqual(role["propulsion_field_appearance"], {"d1": "absent", "d2": "explicit_setpoint"})
        self.assertEqual(role["d1"]["source"]["selected_point"]["totals_sha256"], TOTALS)
        self.assertEqual(report["historical_pitch"][ROLE]["status"], "comparable")

    def test_zeros_both_transitions_and_encoding(self):
        for before, after, kind in ((-0., +0., "signed_zero_encoding"), (0., -.01, "departs_zero"),
                                    (.01, 0., "reaches_zero")):
            with self.subTest(kind=kind):
                left, one = stock_case(ROLE2, before)
                right, two = stock_case(ROLE2, after, configuration="stock-direct-v2")
                report = compare.compare_roles(left, right, one, two, {})
                self.assertIn(dict(role=ROLE2, metric="pitch_residual_nm", change=kind, historical_pitch_role=False),
                              report["exact_sign_changes"])

    def test_alias_mismatch_missing_measurement_and_lost_support_keep_role(self):
        left, one = stock_case(ROLE, -0.)
        right, two = stock_case(ROLE, -0., configuration="stock-direct-v2", body_y=+0., supported="unresolved")
        right["mission_result"]["records"][ROLE]["state"].pop("lift_n")
        hist = {ROLE: dict(physical_role=historical_role(left), historical={})}
        out = compare.compare_roles(left, right, one, two, hist)
        self.assertEqual(out["historical_pitch"][ROLE]["status"], "unavailable")
        self.assertEqual(out["roles"][ROLE]["metrics"]["pitch_residual_nm"]["d2"]["availability"], "conflicting_alias")
        self.assertEqual(out["metric_counts"]["lift_n"]["d2_missing_field"], 1)
        self.assertIn("lost_direct_support", {entry["kind"] for entry in out["findings"]})
        self.assertFalse(out["exact_sign_changes"])

    def test_archived_case_id_cannot_substitute_different_physical_role(self):
        left, one = stock_case(ROLE, -.00001)
        right, two = stock_case(ROLE, .00001, configuration="stock-direct-v2")
        hist = {ROLE: dict(physical_role=historical_role(left) | {"role": "established"}, historical={})}
        report = compare.compare_roles(left, right, one, two, hist)
        self.assertEqual(report["historical_pitch"][ROLE]["status"], "incompatible_historical_role")
        self.assertFalse(report["exact_sign_changes"][0]["historical_pitch_role"])

    def test_changed_condition_blocks_numerical_comparison(self):
        left, one = stock_case(ROLE, .00001)
        right, two = stock_case(ROLE, -.00001, configuration="stock-direct-v2")
        right["plan_fingerprint_input"]["cases"][0]["condition"]["speed_m_s"] = 9
        out = compare.compare_roles(left, right, one, two, {})
        self.assertFalse(out["roles"][ROLE]["same_planned_basis"])
        self.assertEqual(out["roles"][ROLE]["metrics"]["pitch_residual_nm"]["status"], "incompatible_basis")
        self.assertFalse(out["exact_sign_changes"])

    def test_reuse_uses_the_producer_and_checks_native_ordinal(self):
        saved, native = stock_case(ROLE, .00001)
        record = deepcopy(saved["mission_result"]["records"][ROLE])
        record.update(id=ROLE2, execution="reused", shared_from=ROLE)
        alias = compare.sources(saved, ROLE2, record, native)
        self.assertEqual(alias["owner_role"], ROLE)
        self.assertEqual(alias["selected_point"]["operating_point"], 1)
        with self.assertRaisesRegex(compare.ComparisonError, "settled scheduler point"):
            compare.sources(saved, ROLE2, record, {(ROLE, 1): (DECK, DECK, True)})

    def test_saved_signed_classification_keeps_analytical_native_and_unprobed_separate(self):
        row = dict(execution="dispatched", counts={"process_starts": 0},
                   state=dict(available_roll_range_deg=[.25, -.25], travel_margin_deg=-.5))
        self.assertEqual(compare.roll_basis(row, {}), "analytical_stop")
        row["counts"]["process_starts"] = 1
        self.assertEqual(compare.roll_basis(row, {}), "inconsistent_roll")
        row["state"].update(available_roll_range_deg=[-1., 1.], travel_margin_deg=-.1, endpoint_residuals=[.01, .02])
        self.assertEqual(compare.roll_basis(row, {}), "inconsistent_roll")
        self.assertEqual(compare.roll_basis(row, {"returned_points": [1]}), "native_balance_failure")
        row["state"].update(travel_margin_deg=None, assessment="unresolved", endpoint_residuals=None)
        self.assertEqual(compare.roll_basis(row, {"returned_points": [1]}), "native_probe_unresolved")
        self.assertEqual(compare.roll_basis(row, {}), "native_probe_unresolved")
        row["state"].update(endpoint_residuals=[-.01, .01], travel_margin_deg=-.1)
        self.assertEqual(compare.roll_basis(row, {"returned_points": [1]}), "inconsistent_roll")
        row["counts"]["process_starts"] = 0
        row["state"].update(travel_margin_deg=None, endpoint_residuals=None)
        self.assertEqual(compare.roll_basis(row, {}), "unprobed")

    def test_launch_steady_rate_is_available_in_comparison(self):
        left, one = stock_case(ROLE2, .00001)
        right, two = stock_case(ROLE2, .00001, configuration="stock-direct-v2")
        for save, rate in ((left, .4), (right, .6)):
            save["plan_fingerprint_input"]["cases"][0]["mode"] = "steady"
            record = save["mission_result"]["records"][ROLE2]
            record["mode"] = "steady"
            record["state"]["climb_rate_m_s"] = rate
        report = compare.compare_roles(left, right, one, two, {})
        climb = report["roles"][ROLE2]["metrics"]["climb_rate_m_s"]
        self.assertEqual((climb["unit"], climb["status"], climb["magnitude_assessment"]), ("m/s", "comparable", "outside"))

    def test_power_width_at_zero_and_distinct_full_request(self):
        row = dict(value=0., availability="numeric", basis="released_electrical_equilibrium")
        result = compare.compare_metric(row, row | {"value": 1e-12}, .05, True, comparable_role=True)
        self.assertEqual((result["limit"], result["magnitude_assessment"]), (0., "outside"))
        saved, _ = stock_case(ROLE, .0, configuration="stock-direct-v2")
        record = saved["mission_result"]["records"][ROLE]
        record.update(mode="full")
        record["state"]["requested_thrust_n"] = record["state"]["installed_propulsion"]["requested_thrust_n"] = None
        representation = compare.propulsion_representation(record, "stock-direct-v2")
        self.assertEqual(representation["request_form"], "full_power")
        self.assertEqual(representation["applied_scalar_semantics"], "full_catalog_delivered_load")
        left, _ = stock_case(ROLE, 0.)
        reference = left["mission_result"]["records"][ROLE]
        reference["mode"] = "full"
        self.assertEqual(compare.propulsion_representation(reference, "stock-direct-v1")["applied_scalar_semantics"],
                         representation["applied_scalar_semantics"])

    def test_powered_v2_scalar_requires_catalog_and_installed_delivery_evidence(self):
        for changes, expected, finding in [
            ({}, "v2_delivered_applied_scalar", None),
            ({"power": {}}, "v2_delivery_unverified", "v2_catalog_delivery_missing"),
            ({"power": {"thrust_n": 2.1}}, "v2_delivery_conflict", "v2_applied_differs_from_catalog_delivered"),
            ({"thrust_n": None}, "v2_delivery_unverified", "inconsistent_applied_field"),
        ]:
            with self.subTest(changes=changes):
                left, one = stock_case(ROLE, .0)
                right, two = stock_case(ROLE, .0, configuration="stock-direct-v2", request=2.1)
                right["mission_result"]["records"][ROLE]["state"]["installed_propulsion"].update(changes)
                report = compare.compare_roles(left, right, one, two, {})
                view = report["roles"][ROLE]
                self.assertEqual(view["d2"]["propulsion"]["applied_scalar_semantics"], expected)
                applied = view["metrics"]["applied_thrust_n"]
                self.assertEqual(applied["d2"]["value"], 2.)
                if finding is None:
                    self.assertEqual(applied["status"], "incompatible_basis")
                else:
                    self.assertEqual(applied["status"], "unavailable")
                    self.assertEqual(applied["d2"]["availability"], expected)
                    self.assertIn(finding, {row["kind"] for row in report["findings"]})

    def test_serializer_allows_metric_units_and_rejects_paths_even_when_unit_is_named(self):
        report = {"roles": {ROLE: {"metrics": {
            "climb_rate_m_s": {"unit": "m/s"}, "Cn_beta_per_rad": {"unit": "1/rad"}, "other": {"unit": "1/s"},
        }}}}
        self.assertEqual(json.loads(compare.public_bytes(report)), report)
        for value in ("/mnt/private", "C:\\Users\\private", "avl:28:992", "https://example.test"):
            report["roles"][ROLE]["metrics"]["other"]["unit"] = value
            with self.subTest(value=value), self.assertRaisesRegex(compare.ComparisonError, "private path"):
                compare.public_bytes(report)
        report["roles"][ROLE]["metrics"].pop("other")
        with self.assertRaisesRegex(compare.ComparisonError, "private path"):
            compare.public_bytes(dict(report, reason="m/s"))

    def test_cli_emits_metric_units_in_the_actual_output_path(self):
        output = BytesIO()
        manifest = {"schema": "fw-m7-stock-compare-input-v1", "wing": "b19", "d1": {}, "d2": {}}
        tree = SimpleNamespace(bound=lambda *_: manifest)
        ui = SimpleNamespace(decode=lambda _: {"wings": {"b19": {"roles": {}}}})
        report = {"roles": {ROLE: {"metrics": {"climb_rate_m_s": {"unit": "m/s"}}}}}
        with patch.object(compare.sys, "argv", ["compare_stock.py", "synthetic", "--manifest-sha256", COMMAND]), \
                patch.object(compare.sys, "stdout", SimpleNamespace(buffer=output)), \
                patch.object(compare, "absolute"), patch.object(compare, "helper", side_effect=(tree, ui)), \
                patch.object(compare, "blob"), patch.object(compare, "pinned_arm"), \
                patch.object(compare, "compare_pair", return_value=report):
            compare.main()
        self.assertEqual(json.loads(output.getvalue()), report | {"input_manifest_sha256": COMMAND})

    def test_recheck_must_bind_the_original_capture_even_with_matching_inventory(self):
        tree = dict(schema="fw-m7-stock-tree-receipt-v1", mode="capture", root="private", identity={}, mount={},
                    directories={}, inventory={"result.json": {"sha256": TOTALS}},
                    flushed=dict(run=True, runs_parent=True, design_parent=True))
        recheck = tree | dict(mode="recheck", flushed=None, prior_receipt_sha256=COMMAND)
        self.assertTrue(compare.same_tree_capture(tree, recheck, COMMAND))
        self.assertFalse(compare.same_tree_capture(tree, recheck | {"prior_receipt_sha256": DECK}, COMMAND))

    def test_both_reader_receipts_must_match_and_mcp_cannot_substitute_a_handshake(self):
        common = dict(result_sha256=COMMAND, controller_capture_sha256=DECK, tree_receipt_sha256=TOTALS)
        deployment = dict(plane_ui_revision="reviewed", python={"sha256": STABILITY})
        protocol = {"initialize.json": {"sha256": OBSERVATION}, "server-tools.json": {"sha256": DENSE}}
        ui = common | dict(schema="synthetic-ui", plane_ui_revision="reviewed", independent_cleanup_receipt_required=True)
        mcp = common | dict(schema="fw-m7-stock-mcp-readback-v1", driver_sha256=compare.MCP_DRIVER,
                            model_sha256=compare.MODEL, python_sha256=STABILITY, initialize_sha256=OBSERVATION,
                            server_tools_sha256=DENSE, stdio=dict(eof=True, independent_cleanup_receipt_required=True,
                                                                 server=dict(exit_status=0)))
        check = SimpleNamespace(SCHEMA="synthetic-ui", UI_REV="reviewed")
        compare.check_readback_identities(check, ui, mcp, common, deployment, protocol)
        with self.assertRaisesRegex(compare.ComparisonError, "handshake"):
            compare.check_readback_identities(check, ui, mcp | dict(initialize_sha256=COMMAND),
                                              common, deployment, protocol)
        with self.assertRaisesRegex(compare.ComparisonError, "UI proof"):
            compare.check_readback_identities(check, ui | dict(tree_receipt_sha256=OBSERVATION), mcp,
                                              common, deployment, protocol)

    def test_recheck_starts_after_both_reader_terminals(self):
        periods = {"submit": phase_span(1, 3), "tree-capture": phase_span(4, 6), "mcp-reader": phase_span(7, 9),
                   "plane-ui": phase_span(10, 12), "tree-recheck": phase_span(13, 15)}
        compare.supervised_order(periods)
        with self.assertRaisesRegex(compare.ComparisonError, "Sealed UTC order"):
            compare.supervised_order(periods | {"tree-recheck": phase_span(13, 15, utc_start=11)})
        compare.supervised_order(periods | {"tree-recheck": phase_span(1, 3, utc_start=13)})

    def test_supervisor_uses_the_pre_spawn_sample_and_both_local_clocks(self):
        events = [
            {"event": "resource_sample", "stage": "postcheck_reader_before_child", "initial": True,
             "complete": True, "at_ns": 11, "utc_ns": 111},
            {"event": "child_started", "role": "postcheck_reader", "at_ns": 13, "utc_ns": 113},
            {"event": "child_exited", "role": "postcheck_reader", "at_ns": 14, "utc_ns": 114, "exit_code": 0},
        ]
        log = b"".join(map(compare.encode, events))
        ui = SimpleNamespace(bound_file=lambda *_: log, decode=json.loads)
        end = dict(at_ns=15, utc_ns=115)
        span = compare.supervisor_log_span(ui, None, {"sha256": COMMAND, "bytes": len(log)}, "postcheck_reader", end)
        self.assertEqual(span, dict(pre_spawn=dict(at_ns=11, utc_ns=111), child_exit=dict(at_ns=14, utc_ns=114),
                                    terminal=end))
        periods = {"submit": phase_span(1, 3, utc_start=101), "tree-capture": phase_span(4, 6, utc_start=104),
                   "mcp-reader": phase_span(7, 9, utc_start=107), "plane-ui": phase_span(10, 12, utc_start=110),
                    "tree-recheck": span | {"admitted": span["terminal"]}}
        with self.assertRaisesRegex(compare.ComparisonError, "Sealed UTC order"):
            compare.supervised_order(periods)
        with self.assertRaisesRegex(compare.ComparisonError, "both clocks"):
            compare.supervisor_log_span(ui, None, {"sha256": COMMAND, "bytes": len(log)}, "postcheck_reader",
                                        end | {"utc_ns": 112})

    def test_strict_does_not_accept_closure_or_trusted_markers(self):
        strict = dict(at_ns=6, utc_ns=106, result=dict(final_resource_sample={}))
        path = Path("/synthetic/supervisor-receipt.json")
        binding = dict(path=str(path), sha256=COMMAND)
        with patch.object(compare, "closure_reader") as loader:
            self.assertEqual(compare.reviewed_phase_terminal(strict, binding, path, compare.review_closure),
                             ("strict", dict(at_ns=6, utc_ns=106)))
            with self.assertRaisesRegex(compare.ComparisonError, "Strict supervisor"):
                compare.reviewed_phase_terminal(strict, binding | {"closure_sha256": DECK},
                                               path, compare.review_closure)
            with self.assertRaisesRegex(compare.ComparisonError, "Strict supervisor"):
                compare.reviewed_phase_terminal(strict | {"observer": {}}, binding, path, compare.review_closure)
            with self.assertRaisesRegex(compare.ComparisonError, "Unknown supervisor"):
                compare.reviewed_phase_terminal(strict | {"resource_profile": "unreviewed"}, binding,
                                               path, compare.review_closure)
            loader.assert_not_called()

    def test_trusted_missing_closure_is_provisional_and_does_not_invoke_reader(self):
        receipt = dict(resource_profile=compare.TRUSTED, observer={"admission_sha256": DECK},
                       independent_closure_required=True, at_ns=8, utc_ns=108)
        path = Path("/synthetic/supervisor-receipt.json")
        binding = dict(path=str(path), sha256=COMMAND)
        with patch.object(compare, "closure_reader") as loader:
            for altered in (binding, binding | {"closure_sha256": None}, binding | {"closure_sha256": "wrong"}):
                with self.subTest(binding=altered), self.assertRaisesRegex(compare.ComparisonError, "approved closure"):
                    compare.reviewed_phase_terminal(receipt, altered, path, compare.review_closure)
            loader.assert_not_called()

    def test_downstream_phase_waits_for_observer_closure_even_after_terminal(self):
        periods = {"submit": phase_span(1, 3), "tree-capture": phase_span(4, 6), "mcp-reader": phase_span(7, 9),
                   "plane-ui": phase_span(10, 12), "tree-recheck": phase_span(13, 15)}
        periods["plane-ui"]["admitted"] = dict(at_ns=14, utc_ns=14)
        with self.assertRaisesRegex(compare.ComparisonError, "Sealed UTC order"):
            compare.supervised_order(periods)
        periods["tree-recheck"] = phase_span(15, 17)
        compare.supervised_order(periods)

    @unittest.skipUnless(sys.platform == "linux", "The reviewed closure verifier requires Linux ownership.")
    def test_pinned_shared_verifier_rejects_changed_closure_and_ledger(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            observer = root / "observer"
            output = root / "output"
            observer.mkdir(mode=0o700)
            output.mkdir(mode=0o700)
            path = output / "supervisor-receipt.json"

            def seal(file, value):
                raw = compare.encode(value)
                file.write_bytes(raw)
                return compare.digest(raw)

            identity = dict(unit="synthetic.service", invocation_id="0" * 32, group="/synthetic",
                            cgroup_device=1, cgroup_inode=2, supervisor={"pid": 3}, observer={"pid": 4})
            admission = seal(observer / "admission.json", dict(schema="fw-m7-stock-observer-admission-v1",
                                                              output=str(output), at_ns=1, utc_ns=101, **identity))
            heartbeat = dict(schema="fw-m7-stock-observer-watch-v1", admission_sha256=admission, at_ns=2,
                             utc_ns=102, status="observed", issue=None, unknown=[], escaped=[])
            runtime = compare.pick(identity, ("unit", "invocation_id", "cgroup_device", "cgroup_inode"))
            profile = dict(runtime, observer_dir=str(observer), admission_sha256=admission)
            receipt = dict(schema="fw-m7-stock-supervisor-result-v1", resource_profile=compare.TRUSTED,
                           observer=profile, independent_closure_required=True, scope={"path": "/synthetic"},
                           at_ns=3, utc_ns=103, result=dict(status="completed", cleanup_verified=True,
                                                          final_resource_sample={"independent_observer": heartbeat}))
            terminal_sha = seal(path, receipt)
            for name in ("observations.jsonl", "watch.json"):
                seal(observer / name, heartbeat)
            evidence = {}
            for file in observer.iterdir():
                raw = file.read_bytes()
                evidence[file.name] = {"sha256": compare.digest(raw), "bytes": len(raw)}
            closed = dict(schema="fw-m7-stock-observer-closure-v1", status="observed_clear", issue=None, **identity,
                          terminal_path=str(path), terminal_sha256=terminal_sha, admission_sha256=admission,
                          processes_remaining=[], evidence=evidence, at_ns=4, utc_ns=104)
            closure_path = observer / "closure.json"
            closure_sha = seal(closure_path, closed)
            reference = dict(path=str(path), sha256=terminal_sha, closure_sha256=closure_sha)
            self.assertEqual(compare.reviewed_phase_terminal(receipt, reference, path, compare.review_closure),
                             (compare.TRUSTED, {"at_ns": 4, "utc_ns": 104}))
            with self.assertRaisesRegex(ValueError, "digest differs"):
                compare.reviewed_phase_terminal(receipt, reference | {"closure_sha256": DECK},
                                               path, compare.review_closure)
            held = seal(closure_path, closed | {"status": "held"})
            with self.assertRaisesRegex(ValueError, "independent observer closure"):
                compare.reviewed_phase_terminal(receipt, reference | {"closure_sha256": held},
                                               path, compare.review_closure)
            self.assertEqual(seal(closure_path, closed), closure_sha)
            (observer / "observations.jsonl").write_bytes(b"changed observation")
            with self.assertRaisesRegex(ValueError, "observer evidence changed"):
                compare.reviewed_phase_terminal(receipt, reference, path, compare.review_closure)

    def test_controller_rejects_unbound_commit_clock(self):
        frame = dict(at_ns=12, utc_ns=200, message='{"event":"committed"}')
        clock = dict(at_ns=12, utc_ns=200)
        capture = dict(ordinary_commit=clock, ordinary_commit_observed=clock,
                       submission=dict(at_ns=11, utc_ns=199), ordinary_reply=dict(at_ns=13, utc_ns=201))
        verified = compare.controller_progress([frame], capture, compare.json.loads)
        self.assertEqual(verified, [(12, {"event": "committed"})])
        capture["ordinary_commit_observed"] = dict(at_ns=12, utc_ns=201)
        with self.assertRaisesRegex(compare.ComparisonError, "clocks differ"):
            compare.controller_progress([frame], capture, compare.json.loads)

    def test_cg_coverage_does_not_reclassify_unsupported_roles(self):
        grid = [f"grid-{i}" for i in range(9)]
        cruise = [f"cruise-{i}" for i in range(24)]
        roles = grid + cruise
        saved = dict(run_id="example", cases=[
            dict(case_id=key, category=key.split("-")[0], support="unresolved" if key == grid[0] else "direct")
            for key in roles], mission_result=dict(report=dict(grid=dict(cases={k: "unresolved" for k in grid},
                                                                         status="inconclusive", guard="unavailable"))))
        events = [
            dict(event="observation", milestone="provisional_cg", observation_id="old",
                 provisional=True, source_ids=roles[:3]),
            dict(event="retraction", observation_id="old", replacement_id="new", reason="coverage"),
            dict(event="observation", milestone="complete_cg", observation_id="new",
                 provisional=False, source_ids=roles),
            dict(event="committed", run_id="example", status="completed"),
        ]
        wire = [(i * 10, row | dict(sequence=i, elapsed_s=i)) for i, row in enumerate(events, 1)]
        observed = compare.cg_evidence(saved, wire, "b19")
        self.assertEqual(observed["receipt_offset_ns"], [0, 10, 20])
        self.assertEqual(observed["complete_support"][grid[0]], "unresolved")
        self.assertEqual(observed["grid_status"]["status"], "inconclusive")
        wire[1][1]["replacement_id"] = "foreign"
        with self.assertRaisesRegex(compare.ComparisonError, "replacement chain"):
            compare.cg_evidence(saved, wire, "b19")

    def test_signed_rank_keeps_diagnostic_authority_distinct(self):
        records, roster, published = {}, {}, []
        for speed, sign in itertools.product((8, 10), (-1, 1)):
            by_speed = []
            unavailable = []
            for pitch, pwr in itertools.product(("low", "nominal", "high"), ("off", "level", "full", "steady")):
                parent = f"{speed}.{pwr}"
                key = f"{parent}.{sign}.{pitch}"
                supported = not (speed == 8 and pwr in {"full", "level"})
                margin = {"off": 2., "level": 1., "full": 3., "steady": 4.}[pwr]
                records[parent] = dict(phase="launch", state=dict(status="supported" if supported else "unresolved"),
                                       observation_hashes=dict(full=OBSERVATION))
                records[key] = dict(phase="roll", condition=dict(speed_m_s=speed), sign=sign, edge=pitch, parent=parent,
                                    execution="dispatched", state=dict(parent_state_sha256=OBSERVATION, travel_margin_deg=margin,
                                                                       authority_basis="direct aerodynamic diagnostic",
                                                                       diagnostic_common_roll_deg=1.))
                assessment = "pass" if supported else "unresolved"
                roster[key] = dict(d1=dict(parent_supported=supported, basis="native_balanced", w5_assessment=assessment))
                if supported:
                    by_speed.append((margin, key))
                else:
                    unavailable.append(key)
            ranked = sorted(by_speed)
            order = [dict(case_id=key, margin_deg=margin) for margin, key in ranked if margin == ranked[0][0]]
            published.append(dict(speed_m_s=speed, sign=sign, ties=order, governing=order[0],
                                  unavailable_case_ids=unavailable))
        w4 = dict(scope="direct aerodynamic diagnostic", assessment="unresolved", diagnostic_roll_deg=1.,
                  common_roll_deg=None)
        saved = dict(mission_result=dict(records=records, report=dict(requirements=dict(
            W4=w4, W5=dict(signed_governors=published)))))
        result = compare.signed_governors(saved, roster, "d1")
        self.assertEqual(len(result["groups"]), 12)
        self.assertEqual(result["groups"][0]["diagnostic"]["margin_deg"], 1.)
        self.assertEqual(result["groups"][0]["qualified"]["margin_deg"], 2.)
        signed_row = next(x for x in records.values() if x["phase"] == "roll")
        for field, bad in (("authority_basis", "unrelated scope"), ("diagnostic_common_roll_deg", 2.)):
            with self.subTest(field=field):
                original = signed_row["state"][field]
                signed_row["state"][field] = bad
                with self.assertRaisesRegex(compare.ComparisonError, "W4 common-travel authority"):
                    compare.signed_governors(saved, roster, "d1")
                signed_row["state"][field] = original
        published[0]["ties"] = []
        with self.assertRaisesRegex(compare.ComparisonError, "disagrees with ranked"):
            compare.signed_governors(saved, roster, "d1")

    def test_incompatible_arm_proofs_stop_before_comparison(self):
        with self.assertRaisesRegex(compare.ComparisonError, "one reviewed deployment"):
            compare.compare_pair("b19", ({"run_id": "1"}, None, None, {"deployment_sha256": DECK}),
                                 ({"run_id": "2"}, None, None, {"deployment_sha256": COMMAND}), {})

    def test_no_findings_still_leaves_engineering_review_pending(self):
        fields = dict(input_hashes={}, mission={}, mission_declaration={}, cases=[{}] * 151,
                      bindings=dict(snapshot_hashes={}, mission_sha256=DECK, mission_declaration_sha256=COMMAND, methods={}))
        p1, p2 = (dict(deployment_sha256=DECK, result_sha256=x) for x in (TOTALS, STABILITY))
        with patch.object(compare, "compare_roles", return_value=dict(roles={}, findings=[], exact_sign_changes=[])), \
                patch.object(compare, "cg_evidence", return_value=dict(grid_status={}, grid_cases={})), \
                patch.object(compare, "signed_governors", return_value=dict(groups=[])):
            value = compare.compare_pair("b19", (fields | {"run_id": "1"}, {}, [], p1),
                                         (fields | {"run_id": "2"}, {}, [], p2), {i: {} for i in range(16)})
        self.assertEqual(value["disposition"], "pending_independent_engineering_review")
        self.assertIn("propulsion_and_electrical_closure", value["required_followups"])


if __name__ == "__main__":
    unittest.main()
