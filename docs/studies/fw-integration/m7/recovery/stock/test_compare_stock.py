"""Small synthetic checks for the independent complete-stock comparison."""
from copy import deepcopy
from importlib._bootstrap_external import _code_to_timestamp_pyc
from importlib.util import cache_from_source
from io import BytesIO
import itertools
import json
import os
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
        manifest = dict(schema=compare.COMPARE_INPUT, wing="b19", d1={}, d2={},
                        registration_cohort_sha256=COMMAND, observer_census_schema=compare.CENSUS_SCHEMA,
                        ui_environment_sha256=COMMAND, ui_runtime_sha256=DECK)
        tree = SimpleNamespace(bound=lambda *_: manifest)
        ui = SimpleNamespace(decode=lambda _: {"wings": {"b19": {"roles": {}}}})
        report = {"roles": {ROLE: {"metrics": {"climb_rate_m_s": {"unit": "m/s"}}}}}
        with patch.object(compare.sys, "argv", ["compare_stock.py", "synthetic", "--manifest-sha256", COMMAND]), \
                patch.object(compare.sys, "stdout", SimpleNamespace(buffer=output)), \
                patch.object(compare, "absolute"), patch.object(compare, "helper", side_effect=(tree, ui)), \
                patch.object(compare, "blob"), patch.object(compare, "pinned_arm"), \
                patch.object(compare, "reviewed_replay_sources"), \
                patch.object(compare, "REGISTRATIONS", ("3" * 40, "stock/renewal.json", COMMAND)), \
                patch.object(compare, "reviewed_registration_cohort", return_value={"b19-d1": {}, "b19-d2": {}}), \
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

    def test_closure_verifier_rejects_observer_source_outside_reviewed_deployment(self):
        with patch.object(compare, "OBSERVER_SHA", DECK):
            with self.assertRaisesRegex(compare.ComparisonError, "observer or preflight source"):
                compare.closure_reader.__wrapped__()

    def test_closure_verifier_ignores_existing_preflight_bytecode(self):
        with TemporaryDirectory() as directory, patch.object(sys, "pycache_prefix", None):
            root = Path(directory)
            original = compare.ROOT / compare.STUDY / "stock"
            local = root / compare.STUDY / "stock"
            local.mkdir(parents=True)
            for name in ("supervisor.py", "observer.py", "preflight.py"):
                (local / name).write_bytes((original / name).read_bytes())
            preflight = local / "preflight.py"
            cache = Path(cache_from_source(str(preflight)))
            cache.parent.mkdir()
            code = compile('raise AssertionError("external cached code ran")', str(preflight), "exec")
            info = preflight.stat()
            cached = _code_to_timestamp_pyc(code, int(info.st_mtime), info.st_size)
            cache.write_bytes(cached)
            old_write_policy = sys.dont_write_bytecode
            with patch.object(compare, "ROOT", root):
                self.assertTrue(callable(compare.closure_reader.__wrapped__()))
            self.assertIsNone(sys.pycache_prefix)
            self.assertEqual(sys.dont_write_bytecode, old_write_policy)
            self.assertEqual(cache.read_bytes(), cached)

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

    @unittest.skipUnless(sys.platform == "linux", "The reviewed observer ledger requires Linux ownership.")
    def test_pinned_process_affinity_checks_each_census_and_terminal_survivors(self):
        with TemporaryDirectory() as folder:
            parent = Path(folder)
            root = parent / "observer"
            root.mkdir(mode=0o700)
            path = parent / "supervisor-receipt.json"
            cpus = list(range(8))
            policy = dict(affinity_policy=compare.PROCESS_AFFINITY,
                          affinity_launcher_sha256=COMMAND, affinity_guard_sha256=compare.CLOSURE_HELPER_SHA)
            identity = dict(unit="synthetic.service", invocation_id="1" * 32, cgroup_device=10, cgroup_inode=20,
                            group="/synthetic", supervisor={"pid": 101, "start_ticks": 70},
                            observer={"pid": 105, "start_ticks": 90})
            bandwidth = [{"cpu_max": None, "delegates_cpu": False}] * 2

            def seal(file, raw):
                (root / file).write_bytes(raw)
                return {"sha256": compare.digest(raw), "bytes": len(raw)}

            admission = seal("admission.json", compare.encode(dict(
                schema="fw-m7-stock-observer-admission-v1", output=str(path.parent), observer_cpu=7,
                supervisor_affinity_filters=2, observer_affinity_filters=1, cpu_bandwidth=bandwidth,
                at_ns=1, **identity, **policy)))
            admission_sha = admission["sha256"]
            profile = compare.pick(identity, ("unit", "invocation_id", "cgroup_device", "cgroup_inode"))
            profile.update(policy, observer_dir=str(root), admission_sha256=admission_sha)
            cpu_row = dict(sampled_threads=1, vanished_threads=0, minimum_seccomp_filters=3, cpu_affinity=cpus)
            supervisor = dict(tid=101, tgid=101, start_ticks=70, leader_start_ticks=70,
                              seccomp_filters=3, cpu_affinity=cpus)
            sibling = dict(tid=104, tgid=103, start_ticks=82, leader_start_ticks=81,
                           seccomp_filters=3, cpu_affinity=cpus)
            census = dict(schema=compare.CENSUS_SCHEMA, attempts=1, observed_tids=[101, 102, 104],
                          retired_tids=[102], members=[supervisor, sibling], observed_pids=[101, 103],
                          process_sightings=[101, 103, 107],
                          retired_processes=[dict(pid=107, start_ticks=None, proof="absent")],
                          thread_retirements=[dict(tid=102, start_ticks=None, proof="absent", thread_owner=None)],
                          new_process_owners=[dict(pid=103, start_ticks=81, parent_pid=101, parent_start_ticks=70)],
                          prior_retirements=dict(processes=[], threads=[]))
            sample = dict(schema="fw-m7-stock-observer-watch-v1", admission_sha256=admission_sha,
                          at_ns=2, status="observed", issue=None, unknown=[], escaped=[],
                          affinity_policy=compare.PROCESS_AFFINITY, cpu_bandwidth=bandwidth,
                          thread_affinity={"observer": cpu_row | {"cpu_affinity": [7]},
                                           "scope_members": {"101": cpu_row, "103": cpu_row}},
                          thread_census=census, memory_events={k: 0 for k in compare.MEMORY_LIMIT_EVENTS})
            first = dict(sample, at_ns=2, thread_census=dict(census, observed_tids=[101], retired_tids=[],
                         members=[supervisor], observed_pids=[101], process_sightings=[101],
                         retired_processes=[], thread_retirements=[], new_process_owners=[]),
                         thread_affinity={"observer": sample["thread_affinity"]["observer"],
                                          "scope_members": {"101": cpu_row}})
            sample["at_ns"] = 3
            gate = dict(sample, at_ns=6, thread_census=dict(census, new_process_owners=[]))
            receipt = dict(schema="fw-m7-stock-supervisor-result-v1", resource_profile=compare.TRUSTED,
                           observer=profile, independent_closure_required=True, timing_eligible=False,
                           scope={"path": identity["group"], "cpu_affinity": cpus}, at_ns=7, utc_ns=107,
                           result=dict(status="completed", cleanup_verified=True,
                                       final_resource_sample={"independent_observer": gate}))
            cleared = dict(scope_present=False, known_remaining=[], scope_remaining=[],
                           unresolved_tids=[], unresolved_pids=[])

            def review(samples, closing, closing_gate=gate, *, closure_extras=None):
                watched = seal("watch.json", compare.encode(closing_gate))
                result = dict(receipt["result"], final_resource_sample={"independent_observer": closing_gate})
                terminal = dict(receipt, result=result)
                bound_terminal = seal(path, compare.encode(terminal))["sha256"]
                ledger = seal("observations.jsonl", b"".join(compare.encode(row) for row in (*samples, closing_gate)))
                closed = dict(schema="fw-m7-stock-observer-closure-v1", status="observed_clear", issue=None,
                              processes_remaining=[], admission_sha256=admission_sha, terminal_path=str(path),
                              terminal_sha256=bound_terminal, evidence={"admission.json": admission, "watch.json": watched,
                                                                      "observations.jsonl": ledger},
                              thread_closure=closing, at_ns=8, utc_ns=108, **identity, **policy)
                pin = seal("closure.json", compare.encode(closed | (closure_extras or {})))["sha256"]
                return compare.reviewed_phase_terminal(terminal, dict(sha256=bound_terminal, closure_sha256=pin),
                                                       path, compare.review_closure)

            expected = (compare.TRUSTED, {"at_ns": 8, "utc_ns": 108})
            self.assertEqual(review([first, sample], cleared), expected)
            ephemeral = dict(first, at_ns=3, thread_census=dict(first["thread_census"],
                observed_tids=[101, 106, 108], retired_tids=[106, 108],
                retired_processes=[dict(pid=106, start_ticks=76, proof="group-pidfd-exited")],
                thread_retirements=[
                    dict(tid=106, start_ticks=76, proof="zombie", thread_owner={"tgid": 106, "leader_start_ticks": 76}),
                    dict(tid=108, start_ticks=78, proof="zombie", thread_owner=None)],
                new_process_owners=[dict(pid=106, start_ticks=76, parent_pid=101, parent_start_ticks=70)]))
            self.assertEqual(review([first, ephemeral, dict(sample, at_ns=4)], cleared), expected)
            for diagnostic in (None, {"reason": "synthetic held membership"}):
                with self.subTest(diagnostic=diagnostic), self.assertRaisesRegex(
                        compare.ComparisonError, "closure carries a membership failure"):
                    review([first, sample], cleared, closure_extras={"membership_failure": diagnostic})
            wrong = deepcopy(ephemeral)
            wrong["thread_census"]["thread_retirements"][0]["thread_owner"] = {
                "tgid": 101, "leader_start_ticks": 70}
            with self.assertRaisesRegex(compare.ComparisonError, "exact thread witness"):
                review([first, wrong, dict(sample, at_ns=4)], cleared)
            wrong["thread_census"]["process_sightings"].append(106)
            with self.assertRaisesRegex(compare.ComparisonError, "contradictory retired thread ownership"):
                review([first, wrong, dict(sample, at_ns=4)], cleared)
            missing = deepcopy(ephemeral)
            missing["thread_census"].update(observed_tids=[101, 108], retired_tids=[108],
                                            thread_retirements=missing["thread_census"]["thread_retirements"][1:])
            with self.assertRaisesRegex(compare.ComparisonError, "exact thread witness"):
                review([first, missing, dict(sample, at_ns=4)], cleared)
            missing["thread_census"]["process_sightings"].append(106)
            self.assertEqual(review([first, missing, dict(sample, at_ns=4)], cleared), expected)
            through_live_thread = dict(sample, thread_census=dict(census, observed_pids=[101],
                                                                 process_sightings=[101, 107]))
            self.assertEqual(review([first, through_live_thread], cleared), expected)
            for altered in (
                    {key: value for key, value in sample.items() if key != "thread_census"},
                    dict(sample, thread_census=dict(census, retired_tids=[])),
                    dict(sample, thread_census=dict(census, schema="fw-m7-stock-thread-census-v1")),
                    dict(sample, thread_census=dict(census, process_sightings=[101, 103])),
                    dict(sample, thread_census=dict(census, thread_retirements=[])),
                    dict(sample, thread_census=dict(census, new_process_owners=[])),
                    dict(sample, thread_census=dict(census, new_process_owners=[
                        dict(pid=103, start_ticks=81, parent_pid=99, parent_start_ticks=70)])),

                    dict(sample, thread_census=dict(census, retired_processes=[dict(pid=107, start_ticks=None,
                                                                                  proof="group-pidfd-exited")])),
                    dict(sample, thread_census=dict(census, thread_retirements=[dict(tid=102, start_ticks=1,
                                                                                  proof="group-pidfd-exited",
                                                                                  thread_owner=None)])),
                    dict(sample, thread_census=dict(census, observed_pids=[101, 106])),
                    dict(sample, thread_census=dict(census, members=[supervisor, supervisor, sibling])),
                    dict(sample, thread_census=dict(census, members=[supervisor, dict(sibling, seccomp_filters=2)])),
                    dict(sample, thread_census=dict(census, members=[dict(supervisor, start_ticks=71, leader_start_ticks=71),
                                                                     sibling]))):
                with self.subTest(altered=altered), self.assertRaisesRegex(compare.ComparisonError, "census"):
                    review([first, altered], cleared)
            with self.assertRaisesRegex(compare.ComparisonError, "only the admitted waiting bootstrap"):
                review([sample], cleared)
            with self.assertRaisesRegex(compare.ComparisonError, "admitted supervisor"):
                review([first, dict(sample, thread_census=dict(census, observed_pids=[103]))], cleared)
            conflicting = dict(sibling, tid=103, tgid=101, leader_start_ticks=70)
            conflict = dict(census, members=[supervisor, conflicting, sibling], observed_tids=[101, 102, 103, 104])
            with self.assertRaisesRegex(compare.ComparisonError, "nonleader"):
                review([first, dict(sample, thread_census=conflict)], cleared)
            changed_owner = dict(sibling, tgid=106)
            moving = dict(sample, at_ns=4, thread_census=dict(census, members=[supervisor, changed_owner],
                                                             observed_pids=[101, 106],
                                                             process_sightings=[101, 106, 107],
                                                             new_process_owners=[dict(pid=106, start_ticks=81,
                                                                                      parent_pid=101,
                                                                                      parent_start_ticks=70)]),
                          thread_affinity={"observer": sample["thread_affinity"]["observer"],
                                           "scope_members": {"101": cpu_row, "106": cpu_row}})
            with self.assertRaisesRegex(compare.ComparisonError, "persistent thread identity|prior retirements"):
                review([first, sample, moving], cleared)

            def retire(pid_ticks, tid_ticks):
                return dict(first, at_ns=4, thread_census=dict(first["thread_census"], prior_retirements={
                    "threads": [dict(tid=104, start_ticks=tid_ticks, proof="zombie",
                                     thread_owner={"tgid": 103, "leader_start_ticks": pid_ticks})],
                    "processes": [dict(pid=103, start_ticks=pid_ticks, proof="group-pidfd-exited")]}))

            retired = retire(81, 82)
            with self.assertRaisesRegex(compare.ComparisonError, "retired process or thread identity"):
                review([first, sample, retired], cleared)
            with self.assertRaisesRegex(compare.ComparisonError, "prior retirements"):
                review([first, sample, dict(first, at_ns=4)], cleared)
            with self.assertRaisesRegex(compare.ComparisonError, "prior retirements"):
                review([first, sample, retire(81, 83)], cleared)

            old_incarnation = dict(sibling, start_ticks=80, leader_start_ticks=79)
            before_reuse = dict(sample, thread_census=dict(census, members=[supervisor, old_incarnation],
                                new_process_owners=[dict(pid=103, start_ticks=79, parent_pid=101,
                                                         parent_start_ticks=70)]))
            # Recycled numeric identities with greater start ticks are allowed after explicit retirement.
            self.assertEqual(review([first, before_reuse, retire(79, 80)], cleared, dict(sample, at_ns=6)), expected)
            with self.assertRaisesRegex(compare.ComparisonError, "prior retirements"):
                review([first, before_reuse], cleared)

            for invalid in (dict(sample, status="held"), dict(sample, unknown=[{}]),
                            dict(sample, admission_sha256=COMMAND)):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    review([first, invalid], cleared)
            with self.assertRaisesRegex(compare.ComparisonError, "memory event counters"):
                review([first, dict(sample, memory_events={"max": 0, "oom": 1, "oom_kill": 0})], cleared)
            for key in ("known_remaining", "scope_remaining", "unresolved_tids", "unresolved_pids"):
                with self.subTest(key=key), self.assertRaisesRegex(compare.ComparisonError, "unresolved survivors"):
                    review([first, sample], cleared | {key: [104]})
            with self.assertRaisesRegex(compare.ComparisonError, "unresolved survivors"):
                review([first, sample], {key: value for key, value in cleared.items() if key != "unresolved_pids"})

    def test_terminal_resource_replay_checks_freshness_and_memory_limit_counters(self):
        memory = {k: 0 for k in compare.MEMORY_LIMIT_EVENTS}
        gate = dict(at_ns=1_000_000_000, memory_events=memory | {"high": 4})
        final = dict(at_ns=7_000_000_000, utc_ns=80, independent_observer=gate, memory_event_deltas=memory,
                     swap_current_bytes=0)
        receipt = dict(at_ns=8_000_000_000, utc_ns=90)

        def verify(sample):
            return compare.verify_terminal_resources(receipt | {"result": {"final_resource_sample": sample}})

        self.assertEqual(verify(final), dict(observer_gate_age_ns=6_000_000_000, memory_event_deltas=memory,
                                             observed_memory_events=gate["memory_events"], swap_current_bytes=0))
        for sample, reason in (
                (dict(final, at_ns=7_000_000_001), "fresh independent observation"),
                (dict(final, utc_ns=91), "fresh independent observation"),
                (dict(final, memory_event_deltas=memory | {"oom": 1}), "memory event and swap evidence"),
                (dict(final, swap_current_bytes=3), "memory event and swap evidence"),
                (dict(final, independent_observer=gate | {"memory_events": {"max": 0, "oom": 0}}), "memory event counters")):
            with self.subTest(reason=reason), self.assertRaisesRegex(compare.ComparisonError, reason):
                verify(sample)

    def test_v2_replay_guards_group_ownership_and_generation(self):
        first = {(101, 70): (101, 70), (104, 84): (103, 81)}
        start = {(101, 70), (103, 81)}
        empty = dict(threads={}, processes={})
        root = {(101, 70): (101, 70)}
        parents = {(103, 81): (101, 70)}
        supervisor = {"pid": 101, "start_ticks": 70}

        def initial():
            replay = compare.CensusReplay(supervisor)
            replay.join(first, start, empty, empty, parents)
            return replay

        # A leader TID can retire while a sibling keeps the group live.
        leader = {(103, 81): (103, 81)}
        replay = compare.CensusReplay(supervisor)
        replay.join(first | leader, start, empty, empty, parents)
        replay.join(first, start, empty, dict(threads={103: (81, (103, 81), "zombie")}, processes={}), {})
        with self.assertRaisesRegex(compare.ComparisonError, "restores a retired"):
            replay.join(first | leader, start, empty, empty, {})

        shutdown = dict(threads={104: (84, (103, 81), "zombie")}, processes={103: (81, None, "group-pidfd-exited")})
        for prior, intra, current, groups, owner_rows, expected in (
                (shutdown, empty, root | {(104, 89): (104, 89)}, {(101, 70), (104, 89)},
                 {(104, 89): (101, 70)}, "contradictory task ID"),
                (empty, dict(threads={}, processes={104: (84, None, "group-pidfd-exited")}), first, start, {(104, 84): (101, 70)},
                 "contradictory process and thread"),
                (empty, dict(threads={103: (79, None, "zombie")}, processes={}), first, start, {}, "contradictory task ID"),
                (empty, empty, root | {(104, 84): (101, 70)}, start, {}, "changes the owner"),
                (dict(threads={104: (84, (101, 70), "zombie")}, processes={103: (81, None, "group-pidfd-exited")}), empty, root, set(root), {},
                 "prior retirements"),
                (shutdown, dict(threads={104: (84, (101, 70), "zombie")}, processes={}), root, set(root), {},
                 "conflicting same-sample and prior thread ownership")):
            with self.subTest(prior=prior, intra=intra), self.assertRaisesRegex(compare.ComparisonError, expected):
                initial().join(current, groups, intra, prior, owner_rows)

        replay = initial()
        replay.join(root, set(root), empty, shutdown, {})
        with self.assertRaisesRegex(compare.ComparisonError, "restores a retired"):
            replay.join(root | {(103, 81): (101, 70)}, set(root), empty, empty, {})
        with self.assertRaisesRegex(compare.ComparisonError, "contradictory task ID"):
            replay.join(root | {(104, 82): (101, 70)}, set(root), empty, empty, {})
        replay.join(root | {(104, 87): (101, 70)}, set(root), empty, empty, {})

    def test_v2_replay_demands_rooted_witness_for_owned_same_sample_exit(self):
        origin = (101, 70)
        parent, child = (107, 72), (109, 74)
        live = {origin: origin}
        empty = dict(threads={}, processes={})
        exited = dict(processes={107: (72, None, "group-pidfd-exited"),
                                 109: (74, None, "group-pidfd-exited")},
                      threads={109: (74, child, "zombie"), 111: (80, None, "zombie")})

        def initial():
            replay = compare.CensusReplay({"pid": origin[0], "start_ticks": origin[1]})
            replay.join(live, {origin}, empty, empty, {})
            return replay

        valid = {parent: origin, child: parent}
        replay = initial()
        replay.join(live, {origin}, exited, empty, valid)
        replay.join(live, {origin}, exited, empty, {})
        for forged in ({}, {parent: (101, 68), child: parent}, {parent: child, child: parent}):
            with self.subTest(forged=forged), self.assertRaisesRegex(compare.ComparisonError, "process lineage"):
                initial().join(live, {origin}, exited, empty, forged)
        with self.assertRaisesRegex(compare.ComparisonError, "retired thread ownership"):
            initial().join(live, {origin}, exited | {"threads": {111: (80, (104, 72), "zombie")}}, empty, valid)

    def test_v2_replay_keeps_absence_after_repeated_unreaped_observations(self):
        root, task = (101, 70), (105, 80)
        empty = dict(threads={}, processes={})
        for role, owner, exited_proof in (("threads", root, "zombie"),
                                          ("processes", None, "group-pidfd-exited")):
            with self.subTest(role=role):
                replay = compare.CensusReplay({"pid": root[0], "start_ticks": root[1]})
                live = {root: root}
                groups = {root}
                witness = {task: root} if role == "processes" else {}
                unreaped = empty | {role: {105: (80, owner, exited_proof)}}
                absent = empty | {role: {105: (80, owner, "absent")}}
                replay.join(live, groups, unreaped, empty, witness)
                replay.join(live, groups, unreaped, empty, {})
                replay.join(live, groups, absent, empty, {})
                with self.assertRaisesRegex(compare.ComparisonError, "absent task generation"):
                    replay.join(live, groups, unreaped, empty, {})
                reused = (105, 85)
                new_live = live | {reused: reused if role == "processes" else root}
                if role == "processes":
                    groups = groups | {reused}
                    witness = {reused: root}
                replay.join(new_live, groups, empty, empty, witness)

    def test_v2_replay_includes_retired_thread_owner_in_generation_conflicts(self):
        root, prior_group, new_group = (101, 70), (106, 76), (106, 86)
        live = {root: root}
        empty = dict(threads={}, processes={})
        retired = dict(processes={106: (76, None, "group-pidfd-exited")},
                       threads={107: (77, prior_group, "zombie")})
        replay = compare.CensusReplay({"pid": root[0], "start_ticks": root[1]})
        replay.join(live, {root}, retired, empty, {prior_group: root})
        repeated_thread = empty | {"threads": retired["threads"]}
        replay.join(live, {root}, repeated_thread, empty, {})
        with self.assertRaisesRegex(compare.ComparisonError, "contradictory task ID generations"):
            replay.join(live | {new_group: new_group}, {root, new_group}, repeated_thread, empty, {new_group: root})
        replay.join(live | {new_group: new_group}, {root, new_group}, empty, empty, {new_group: root})

    def test_reviewed_registrations_bind_the_exact_renewal_and_lineage(self):
        original_pin = compare.ORIGINAL_REGISTRATIONS
        raw = (compare.ROOT / compare.STUDY / original_pin[1]).read_bytes()
        self.assertEqual(compare.digest(raw), original_pin[2])
        original = json.loads(raw)
        arms = {arm: {key: row[key] for key in compare.REGISTRATION_FIELDS[:-1]}
                | {"deployment_sha256": original["deployment_sha256"]} for arm, row in original["arms"].items()}
        renewal_pin = ("3" * 40, "stock/renewal.json", COMMAND)
        renewal = dict(schema=compare.RENEWAL_SCHEMA, prior_cohort_sha256=original_pin[2], arms=deepcopy(arms))
        renewal["arms"]["b06-d1"].update(registration_sha256=TOTALS, prepared_sha256=DENSE,
                                        preview_receipt_sha256=STABILITY)

        history = [(compare.ROOT / compare.STUDY / pin[1]).read_bytes()
                   for pin in compare.SUPERSEDED_REGISTRATIONS]

        def verify(value):
            with patch.object(compare, "REGISTRATIONS", renewal_pin), \
                    patch.object(compare, "blob", side_effect=[raw, *history, compare.encode(value)]) as load:
                registrations = compare.reviewed_registration_cohort("pinned-git", json.loads)
            self.assertEqual([call.args for call in load.call_args_list],
                             [("pinned-git", pin) for pin in
                              (original_pin, *compare.SUPERSEDED_REGISTRATIONS, renewal_pin)])
            return registrations

        registrations = verify(renewal)
        self.assertEqual(registrations, renewal["arms"])
        for wing in ("b06", "b19"):
            direct, corrected = (registrations[f"{wing}-{mode}"] for mode in ("d1", "d2"))
            compare.verify_registration(direct, direct)
            with self.assertRaisesRegex(compare.ComparisonError, "reviewed registration"):
                compare.verify_registration(corrected, direct)
            for field in compare.REGISTRATION_FIELDS:
                with self.subTest(wing=wing, field=field), self.assertRaisesRegex(compare.ComparisonError,
                                                                                  "reviewed registration"):
                    compare.verify_registration(direct | {field: DECK}, direct)
        for value in (dict(renewal, prior_cohort_sha256=DECK), dict(renewal, arms=arms),
                      dict(renewal, arms=renewal["arms"] | {"b06-d2": arms["b06-d2"] | {"prepared_sha256": DECK}}),
                      dict(renewal, arms=renewal["arms"] | {"b06-d1": renewal["arms"]["b06-d1"]
                                                                        | {"deployment_sha256": DECK}})):
            with self.subTest(value=value), self.assertRaises(compare.ComparisonError):
                verify(value)

    def test_pinned_renewal_reconciles_all_four_published_registrations(self):
        pins = (compare.ORIGINAL_REGISTRATIONS, *compare.SUPERSEDED_REGISTRATIONS, compare.REGISTRATIONS)
        blobs = [(compare.ROOT / compare.STUDY / pin[1]).read_bytes() for pin in pins]
        self.assertEqual([compare.digest(raw) for raw in blobs], [pin[2] for pin in pins])
        with patch.object(compare, "blob", side_effect=blobs):
            registrations = compare.reviewed_registration_cohort("pinned-git", json.loads)
        self.assertEqual({arm: row["registration_sha256"] for arm, row in registrations.items()}, {
            "b06-d1": "8d788a53391aff1123d88d470b319117a708c1c5aba30aa0109485f4fb861369",
            "b06-d2": "7cb07d10b9b4ad2a5c77ffd3beac2b81e8ed77e0edb9cb390568120b6e4819c6",
            "b19-d1": "5e60c9251477291def0dd87b1c22e49e727696a91922f6747c72a2774f9f6aa4",
            "b19-d2": "b00d65b2a3185495c88833678055feb1fa1717e408d1ea9dfe050a208e4e3bf9",
        })
        for raw in blobs[:-1]:
            retired = json.loads(raw)["arms"]["b06-d1"]
            for key in compare.REGISTRATION_FIELDS[:-1]:
                with self.subTest(key=key, old=retired[key]), self.assertRaisesRegex(
                        compare.ComparisonError, "differs from its reviewed registration"):
                    compare.verify_registration(registrations["b06-d1"] | {key: retired[key]}, registrations["b06-d1"])

            substituted = json.loads(blobs[-1])
            substituted["arms"]["b06-d1"].update({key: retired[key] for key in compare.REGISTRATION_FIELDS[:-1]})
            with patch.object(compare, "blob", side_effect=[*blobs[:-1], compare.encode(substituted)]), \
                    self.assertRaisesRegex(compare.ComparisonError, "exclude consumed inputs"):
                compare.reviewed_registration_cohort("pinned-git", json.loads)

    def test_cli_holds_incomplete_revised_pins_before_any_read(self):
        with patch.object(compare, "REGISTRATIONS", None), patch.object(compare, "blob") as read:
            with self.assertRaisesRegex(compare.ComparisonError, "requires reviewed launcher and renewed"):
                compare.reviewed_replay_sources("pinned-git")
        read.assert_not_called()
        with patch.object(compare, "REGISTRATIONS", ("3" * 40, "stock/renewal.json", COMMAND)), \
                patch.object(compare, "LAUNCHER_SHA256", {"submit": TOTALS, "postcheck": DENSE}), \
                patch.object(compare, "WAITING_LAUNCHER_SHA256", {"submit": TOTALS, "postcheck": DENSE}), \
                patch.object(compare, "blob") as read:
            compare.reviewed_replay_sources("pinned-git")
        self.assertEqual([call.args[1] for call in read.call_args_list], [
            (compare.SUPERVISOR, f"stock/{name}", pin)
            for name, pin in (("supervisor.py", compare.CLOSURE_HELPER_SHA), ("preflight.py", compare.PREFLIGHT_SHA),
                              ("observer.py", compare.OBSERVER_SHA))])

    def test_comparison_rejects_legacy_manifest_before_output(self):
        tree = SimpleNamespace(bound=lambda *_: {"schema": "fw-m7-stock-compare-input-v1", "wing": "b19",
                                                  "d1": {}, "d2": {}})
        with patch.object(compare.sys, "argv", ["compare_stock.py", "synthetic", "--manifest-sha256", COMMAND]), \
                patch.object(compare, "absolute"), patch.object(compare, "helper", return_value=tree), \
                patch.object(compare, "reviewed_replay_sources"), \
                patch.object(compare, "pinned_arm") as read, patch.object(compare.argparse.ArgumentParser, "exit",
                                                                        side_effect=SystemExit(1)) as stop:
            with self.assertRaises(SystemExit):
                compare.main()
        read.assert_not_called()
        self.assertIn("Invalid stock comparison input manifest", stop.call_args.args[1])

    def test_reader_null_device_grant_and_controls_must_match_the_terminal_seal(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            artifact = root / "restriction-proof.json"
            general = dict(schema="fw-m7-stock-postcheck-restriction-v1", landlock_abi=7, prohibited_exec=True,
                           prohibited_write=True, permitted_scratch_write=True)
            device = dict(major=1, minor=3, write_rule_mask=2, read_write_reopen=True,
                          write_discard_and_eof=True, unrelated_device_write_open_denied=True)
            restricted = dict(general, null_device_write=device)

            def read(path, sha):
                raw = path.read_bytes()
                compare.require(compare.digest(raw) == sha, "Restriction proof changed after sealing")
                return json.loads(raw)

            tree = SimpleNamespace(bound=read)

            def check(phase, post, proof, *, bound=True, terminal_match=True):
                raw = compare.encode(proof)
                artifact.write_bytes(raw)
                sha = compare.digest(raw) if bound else COMMAND
                receipt = {"files": {"restriction-proof.json": {"sha256": sha, "bytes": len(raw)}},
                           "result": {"restriction_proof_sha256": sha if terminal_match else TOTALS}}
                return compare.reviewed_restriction(tree, root, receipt, post, phase)

            for phase in ("mcp-reader", "plane-ui"):
                self.assertEqual(check(phase, {"allow_null_device": True}, restricted),
                                 (restricted, compare.digest(compare.encode(restricted))))
                for post in ({}, {"allow_null_device": False}, {"allow_null_device": 1}):
                    with self.subTest(phase=phase, post=post), self.assertRaisesRegex(compare.ComparisonError,
                                                                                  "explicit null-device"):
                        check(phase, post, restricted)
                for bad in (
                        general, dict(general, null_device_write=None),
                        dict(general, null_device_write=dict(device, major=True)),
                        dict(general, null_device_write=dict(device, minor=5)),
                        dict(general, null_device_write=dict(device, write_rule_mask=3)),
                        dict(general, null_device_write=dict(device, read_write_reopen=1)),
                        dict(general, null_device_write=dict(device, write_discard_and_eof=False)),
                        dict(general, null_device_write=dict(device, unrelated_device_write_open_denied=False)),
                        dict(general, null_device_write=dict(device, extra=True))):
                    with self.subTest(phase=phase, proof=bad), self.assertRaisesRegex(compare.ComparisonError,
                                                                                   "exact null-device"):
                        check(phase, {"allow_null_device": True}, bad)
                with self.assertRaisesRegex(compare.ComparisonError, "changed after sealing"):
                    check(phase, {"allow_null_device": True}, restricted, bound=False)
                with self.assertRaisesRegex(compare.ComparisonError, "disagrees with its supervisor"):
                    check(phase, {"allow_null_device": True}, restricted, terminal_match=False)

            for phase in ("tree-capture", "tree-recheck"):
                self.assertEqual(check(phase, {}, general), (general, compare.digest(compare.encode(general))))
                for post, proof in (({"allow_null_device": True}, general), ({"allow_null_device": False}, general),
                                    ({}, restricted), ({}, dict(general, null_device_write=None))):
                    with self.subTest(phase=phase), self.assertRaisesRegex(compare.ComparisonError, "must omit"):
                        check(phase, post, proof)

    @unittest.skipUnless(sys.platform == "linux", "The reviewed UI environment uses Linux lexical paths.")
    def test_reviewed_ui_runtime_checks_environment_isolation_and_observed_origins(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            lexical = root / "reader-venv" / "bin" / "python"
            site = lexical.parent.parent / "lib" / "python3.12" / "site-packages"
            browser = root / "browser" / "chrome"
            python = {"path": str(lexical), "sha256": STABILITY}
            driver = {"path": str(root / "ui_readback.py"), "sha256": OBSERVATION}
            git = {"path": str(root / "git"), "sha256": COMMAND}
            deployment = dict(python=dict(python, path=str(root / "service-venv" / "bin" / "python")),
                              plane_ui_driver=driver)
            origins = {name: str(site / name / "__init__.py") for name in ("cfd", "playwright")}
            environment = dict(schema="fw-m7-stock-ui-environment-v1", python=python,
                               site_inventory_sha256=DENSE, browser_inventory_sha256=TOTALS)
            runtime = dict(schema="fw-m7-stock-ui-runtime-v1", python_sha256=STABILITY, playwright_version="1",
                           playwright_package_sha256=TOTALS, cfd_package_sha256=OBSERVATION,
                           chromium=str(browser), chromium_sha256=COMMAND,
                           **{name + "_origin": value for name, value in origins.items()})

            def seal(name, value):
                raw = compare.encode(value)
                file = root / name
                file.write_bytes(raw)
                return {"path": str(file), "sha256": compare.digest(raw)}

            env_ref, runtime_ref = seal("environment.json", environment), seal("runtime.json", runtime)
            pins = dict(ui_environment_sha256=env_ref["sha256"], ui_runtime_sha256=runtime_ref["sha256"])
            binding = dict(script=driver, linux_git=git,
                           inputs=dict(prior_tree_supervisor={}, ui_source=str(root), runtime=runtime_ref,
                                       ui_environment=env_ref),
                           exec_files=dict(python=python, linux_git=git,
                                           chromium={"path": str(browser), "sha256": COMMAND},
                                           chromium_crashpad={"path": str(browser.with_name("chrome_crashpad_handler"))},
                                           playwright_node={"path": str(site / "playwright" / "driver" / "node")}))
            proof = dict(ui_isolated_startup_verified=True, ui_environment_sha256=env_ref["sha256"])
            ui = dict(runtime_sha256=runtime_ref["sha256"], verified_runtime_origins=origins)
            tree = SimpleNamespace(bound=lambda file, *_: json.loads(file.read_bytes()))
            verified = compare.reviewed_ui_runtime(tree, binding, proof, ui, deployment, pins)
            self.assertEqual(verified, dict(pins, verified_runtime_origins_sha256=compare.digest(compare.encode(origins))))
            compare.public_bytes({"ui_runtime": verified})
            negatives = [
                (binding | {"inputs": {k: v for k, v in binding["inputs"].items() if k != "ui_environment"}},
                 proof, ui, deployment, pins, "separate reviewed environment"),
                (binding, proof, ui, deployment, pins | {"ui_runtime_sha256": DECK}, "independently pinned input"),
                (binding, {"prohibited_exec": True}, ui, deployment, pins, "isolated startup"),
                (binding, proof, ui | {"runtime_sha256": DECK}, deployment, pins, "observed origins"),
                (binding, proof, ui | {"verified_runtime_origins": origins | {"cfd": "/wrong/cfd"}},
                 deployment, pins, "observed origins"),
                (binding, proof, ui, deployment | {"python": python}, pins, "distinct lexical reader"),
            ]
            for args in negatives:
                with self.subTest(reason=args[-1]), self.assertRaisesRegex(compare.ComparisonError, args[-1]):
                    compare.reviewed_ui_runtime(tree, *args[:-1])

    @unittest.skipUnless(sys.platform == "linux", "The compact reader uses Linux path and device evidence.")
    def test_compact_ui_socket_budget_uses_actual_attempt_and_filesystem_byte_count(self):
        with TemporaryDirectory(dir="/tmp", prefix="") as directory:
            root = Path(directory)
            arm = root / "arm"
            arm.mkdir()
            token = "a" * 32
            unit = f"fw-m7-stock-{token}.service"
            suffix = Path(token[:16]) / "supervisor" / "tmp" / compare.CHROMIUM_SOCKET_SUFFIX
            allowance = compare.CHROMIUM_SOCKET_PATH_LIMIT - len(os.fsencode(root / "x" / suffix)) + 1
            self.assertGreater(allowance, 0)

            def fixture(name):
                parent = root / name
                parent.mkdir(mode=0o700)
                output = parent / token[:16] / "supervisor"
                (output / "tmp").mkdir(mode=0o700, parents=True)
                info = parent.stat()
                return output, {"arm_attempt_parent": str(parent), "ui_attempt_parent_identity": {
                    "device": info.st_dev, "inode": info.st_ino}}

            output, request = fixture("x" * allowance)
            budget = compare.reviewed_ui_socket_budget(output, arm, request, unit)
            self.assertEqual(budget, {"predicted_socket_path_bytes": 95, "socket_path_limit_bytes": 95})
            compare.public_bytes(budget)
            with self.assertRaisesRegex(compare.ComparisonError, "approved compact attempt"):
                compare.reviewed_ui_socket_budget(output, arm, request, f"fw-m7-stock-{'b' * 32}.service")
            wrong_id = request["ui_attempt_parent_identity"] | {"inode": request["ui_attempt_parent_identity"]["inode"] + 1}
            with self.assertRaisesRegex(compare.ComparisonError, "parent differs"):
                compare.reviewed_ui_socket_budget(output, arm, request | {"ui_attempt_parent_identity": wrong_id}, unit)
            # One more encoded byte for the same number of characters.
            output, request = fixture("x" * (allowance - 1) + "\u00e9")
            with self.assertRaisesRegex(compare.ComparisonError, "exceeds 95 bytes"):
                compare.reviewed_ui_socket_budget(output, arm, request, unit)

    @unittest.skipUnless(sys.platform == "linux", "The reviewed operator output uses Linux lexical paths.")
    def test_independent_launch_approval_and_outside_terminal_join(self):
        for phase in ("submit", "plane-ui"):
            with self.subTest(phase=phase):
                self.check_independent_launch_approval(phase)

    def check_independent_launch_approval(self, phase):
        submit = phase == "submit"
        mode = "submit" if submit else "postcheck"
        postcheck = None if submit else {"kind": phase, "allow_null_device": True,
                                         "inputs": {"runtime": [{"isolated": True}]}}
        with TemporaryDirectory(dir="/tmp", prefix="") as folder:
            root = Path(folder)
            parent = root if submit else root / "a"
            if not submit:
                parent.mkdir(mode=0o700)
            token = "2" * 32
            attempt = parent / ("attempt" if submit else token[:16])
            output, observer = attempt / "supervisor", attempt / "observer"
            output.mkdir(parents=True)
            observer.mkdir()
            arm = root / "arm"
            terminal = output / "supervisor-receipt.json"
            process = {"pid": 41, "start_ticks": 310}
            holder = {"pid": 31, "start_ticks": 160}
            unit, invocation = f"fw-m7-stock-{token}.service", "1" * 32
            cgroup = {"path": "/synthetic", "cpu_affinity": list(range(8))}

            def seal(path, value):
                raw = compare.encode(value)
                path.write_bytes(raw)
                return compare.digest(raw)

            def bound(path, pin, length=None):
                raw = path.read_bytes()
                if compare.digest(raw) != pin or (length is not None and length != len(raw)):
                    raise compare.ComparisonError("Synthetic sealed bytes changed")
                return raw

            tree = SimpleNamespace(bound=lambda path, pin: json.loads(bound(path, pin)))
            ui = SimpleNamespace(bound_file=bound)
            launcher = root / ("launch_direct.py" if submit else "launch_postcheck.py")
            launcher.write_bytes(b"synthetic launcher")
            launcher_sha = compare.digest(launcher.read_bytes())
            affinity = dict(affinity_launcher_sha256=launcher_sha, affinity_guard_sha256=compare.CLOSURE_HELPER_SHA)
            admission = dict(schema="fw-m7-stock-observer-admission-v1", unit=unit, invocation_id=invocation,
                             cgroup_device=4, cgroup_inode=5, group=cgroup["path"], output=str(output),
                             supervisor=process, holder=holder, at_ns=1_000_000_000,
                             affinity_policy=compare.PROCESS_AFFINITY, **affinity)
            admission_sha = seal(observer / "admission.json", admission)
            profile = compare.pick(admission, ("unit", "invocation_id", "cgroup_device", "cgroup_inode"))
            profile.update(observer_dir=str(observer), admission_sha256=admission_sha,
                           affinity_policy=compare.PROCESS_AFFINITY, **affinity)
            plan = dict(schema="fw-m7-stock-supervisor-plan-v1", mode=mode, arm_root=str(arm),
                        registration_sha256=COMMAND, holder=holder, limits={}, cgroup=cgroup,
                        trusted_development=profile, postcheck=postcheck)
            plan_sha = seal(attempt / "plan.json", plan)
            self.assertEqual(seal(output / "operator-plan.json", plan), plan_sha)
            schema = f"fw-m7-private-stock-{'' if submit else 'postcheck-'}operator-v1"
            req = dict(schema=schema, arm_root=str(arm), arm_attempt_parent=str(parent),
                       wing="b19", configuration="stock-direct-v2", registration_sha256=COMMAND, holder=holder,
                       limits={}, stock_revision=compare.SUPERVISOR, preflight_sha256=compare.PREFLIGHT_SHA,
                       supervisor_sha256=compare.CLOSURE_HELPER_SHA, observer_sha256=compare.OBSERVER_SHA)
            if not submit:
                arm.mkdir()
                (output / "tmp").mkdir(mode=0o700)
                info = parent.stat()
                req.update(phase=phase, postcheck=postcheck,
                           ui_attempt_parent_identity={"device": info.st_dev, "inode": info.st_ino})
            req_sha = seal(attempt / "operator-request.json", req)
            approval = dict(schema=compare.APPROVAL, phase=phase, wing="b19", configuration="stock-direct-v2",
                            registration_sha256=COMMAND, operator_request_sha256=req_sha,
                            launcher={"path": str(launcher), "sha256": launcher_sha},
                            supervisor_revision=compare.SUPERVISOR, supervisor_sha256=compare.CLOSURE_HELPER_SHA,
                            observer_sha256=compare.OBSERVER_SHA, plan_sha256=plan_sha,
                            observer_admission_sha256=admission_sha, unit=unit,
                            invocation_id=invocation, supervisor=process, **affinity)
            approval_path = root / "independent-approval.json"
            approved_sha = seal(approval_path, approval)
            receipt = dict(mode=mode, registration_sha256=COMMAND, plan_sha256=plan_sha, observer=profile,
                           scope=cgroup, resource_profile=compare.TRUSTED, at_ns=2_000_000_000, timing_eligible=False,
                           files={"operator-plan.json": {"sha256": plan_sha, "bytes": len(compare.encode(plan))}})
            outside = dict(status="observed_clear", supervisor_receipt_sha256=DENSE, closure_sha256=TOTALS,
                           registration_sha256=COMMAND, plan_sha256=plan_sha, observer_admission_sha256=admission_sha,
                           unit=unit, operator_request_sha256=req_sha, verified_at_monotonic_s=3.)
            if not submit:
                outside["phase"] = phase
            outside_path = attempt / "operator-closure-check.json"
            outside_sha = seal(outside_path, outside)
            (attempt / "supervisor.stdout").write_bytes((DENSE + "\n").encode())
            (attempt / "observer.stdout").write_bytes(f"{admission_sha}\n{TOTALS}\n".encode())
            binding = dict(path=str(terminal), sha256=DENSE, closure_sha256=TOTALS,
                           approval={"path": str(approval_path), "sha256": approved_sha},
                           operator_closure_sha256=outside_sha)

            other_mode = "postcheck" if submit else "submit"
            wrong_mode_pin = compare.WAITING_LAUNCHER_SHA256[other_mode]

            def review(reference=binding, terminal_receipt=receipt, *, waiting=launcher_sha):
                with patch.dict(compare.LAUNCHER_SHA256, {mode: launcher_sha}), \
                        patch.dict(compare.WAITING_LAUNCHER_SHA256, {mode: waiting}):
                    return compare.reviewed_launch(tree, ui, terminal, terminal_receipt, reference, phase, arm,
                                                   "b19", "stock-direct-v2")

            self.assertEqual(review()[:3], (postcheck, req, 3.))
            public = review()[3]
            self.assertEqual(public["operator_closure_sha256"], outside_sha)
            self.assertEqual(public["affinity_launcher_sha256"], launcher_sha)
            with self.assertRaisesRegex(compare.ComparisonError, "exact revised waiting launcher binding"):
                review(waiting=wrong_mode_pin)
            compare.public_bytes({"launch_proofs": {phase: public}})
            for changes, reason in ((dict(supervisor_revision="0" * 40), "identify this launch"),
                                    (dict(phase="tree-recheck"), "identify this launch"),
                                    (dict(observer_sha256=DECK), "exact supervisor and observer"),
                                    (dict(supervisor_sha256=DECK), "exact supervisor and observer"),
                                    (dict(supervisor=dict(process, start_ticks=311)), "differs from observer admission"),
                                    (dict(invocation_id="2" * 32), "differs from observer admission"),
                                    (dict(launcher=dict(approval["launcher"], sha256=DECK)), "exact revised launcher binding")):
                pin = seal(approval_path, approval | changes)
                with self.subTest(changes=changes), self.assertRaisesRegex(compare.ComparisonError, reason):
                    review(binding | {"approval": {"path": str(approval_path), "sha256": pin}})
            for name in ("observer_sha256", "supervisor_sha256"):
                for missing in (True, False):
                    request = dict(req)
                    if missing:
                        request.pop(name)
                    else:
                        request[name] = DECK
                    changed_req = seal(attempt / "operator-request.json", request)
                    pin = seal(approval_path, approval | {"operator_request_sha256": changed_req})
                    reference = binding | {"approval": {"path": str(approval_path), "sha256": pin}}
                    with self.subTest(source=name, missing=missing), self.assertRaisesRegex(
                            compare.ComparisonError, "Operator request does not bind"):
                        review(reference)
            mismatches = [("limits", {"window_s": [1]}, {"window_s": [1.0]})]
            if not submit:
                mismatches.extend([
                    ("postcheck", postcheck, dict(postcheck, allow_null_device=1)),
                    ("postcheck", postcheck, dict(postcheck, inputs={"runtime": [{"isolated": 1}]})),
                ])
            for field, first, second in mismatches:
                for request_value, plan_value in ((first, second), (second, first)):
                    with self.subTest(field=field, request_value=request_value, plan_value=plan_value):
                        changed_request = seal(attempt / "operator-request.json", req | {field: request_value})
                        changed_plan = plan | {field: plan_value}
                        changed_plan_sha = seal(attempt / "plan.json", changed_plan)
                        self.assertEqual(seal(output / "operator-plan.json", changed_plan), changed_plan_sha)
                        changed_receipt = dict(receipt, plan_sha256=changed_plan_sha, files={"operator-plan.json": {
                            "sha256": changed_plan_sha, "bytes": len(compare.encode(changed_plan))}})
                        pin = seal(approval_path, approval | {"operator_request_sha256": changed_request,
                                                              "plan_sha256": changed_plan_sha})
                        reference = binding | {"approval": {"path": str(approval_path), "sha256": pin}}
                        with self.assertRaisesRegex(compare.ComparisonError, "Operator request differs"):
                            review(reference, changed_receipt)
            self.assertEqual(seal(attempt / "plan.json", plan), plan_sha)
            self.assertEqual(seal(output / "operator-plan.json", plan), plan_sha)
            self.assertEqual(seal(attempt / "operator-request.json", req), req_sha)
            self.assertEqual(seal(approval_path, approval), approved_sha)
            bad_outside = seal(outside_path, outside | {"operator_request_sha256": DECK})
            with self.assertRaisesRegex(compare.ComparisonError, "Outside terminal review differs"):
                review(binding | {"operator_closure_sha256": bad_outside})
            self.assertEqual(seal(outside_path, outside), outside_sha)
            (attempt / "observer.stdout").write_bytes(f"{admission_sha}\n{DECK}\n".encode())
            with self.assertRaisesRegex(compare.ComparisonError, "sealed bytes changed"):
                review()

            (attempt / "observer.stdout").write_bytes(f"{admission_sha}\n{TOTALS}\n".encode())
            seal(output / "operator-plan.json", plan | {"arm_root": str(root)})
            with self.assertRaisesRegex(compare.ComparisonError, "sealed inventory|sealed bytes changed"):
                review()

    def test_process_affinity_requires_explicit_matching_approval_and_timing_hold(self):
        pins = dict(affinity_launcher_sha256=COMMAND, affinity_guard_sha256=compare.CLOSURE_HELPER_SHA)
        policy = compare.PROCESS_AFFINITY
        profile = dict(pins, affinity_policy=policy)
        admission = dict(pins, affinity_policy=policy)
        terminal = {"timing_eligible": False}
        self.assertEqual(compare.reviewed_affinity(pins, profile, admission, terminal), pins)
        self.assertEqual(compare.reviewed_affinity({}, {}, {}, {}), {})
        negatives = (
            (dict(pins, affinity_guard_sha256=TOTALS), profile, admission, terminal),
            (pins, dict(profile, affinity_launcher_sha256=TOTALS), admission, terminal),
            (pins, profile, dict(admission, affinity_policy="other"), terminal),
            (pins, profile, admission, {"timing_eligible": True}),
            (pins, {}, {}, {}),
        )
        for args in negatives:
            with self.subTest(args=args), self.assertRaises(compare.ComparisonError):
                compare.reviewed_affinity(*args)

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
        p1, p2 = (
            dict(deployment_sha256=DECK, result_sha256=seal, ui_runtime={"ui_environment_sha256": DECK},
                 launch_proofs={kind: dict(invocation_identity_sha256=f"{seal}-{kind}", affinity_policy=compare.PROCESS_AFFINITY,
                                           affinity_launcher_sha256=COMMAND, launcher_sha256=TOTALS if kind == "submit" else OBSERVATION)
                                for kind in ("submit", *compare.POSTCHECKS)})
            for seal in (TOTALS, STABILITY)
        )
        with self.assertRaisesRegex(compare.ComparisonError, "different approved Plane UI"):
            compare.compare_pair("b19", (fields | {"run_id": "1"}, {}, [], p1),
                                 (fields | {"run_id": "2"}, {}, [], p2 | {"ui_runtime": {"other": COMMAND}}), {})
        with self.assertRaisesRegex(compare.ComparisonError, "distinct launch identities"):
            compare.compare_pair("b19", (fields | {"run_id": "1"}, {}, [], p1),
                                 (fields | {"run_id": "2"}, {}, [], p2 | {"launch_proofs": p1["launch_proofs"]}), {})
        drift = {key: entry | {"affinity_policy": None}
                 for key, entry in p2["launch_proofs"].items()}
        with self.assertRaisesRegex(compare.ComparisonError, "same revised inherited affinity policy"):
            compare.compare_pair("b19", (fields | {"run_id": "1"}, {}, [], p1),
                                 (fields | {"run_id": "2"}, {}, [], p2 | {"launch_proofs": drift}), {})
        for field in ("launcher_sha256", "affinity_launcher_sha256"):
            left_launches, right_launches = (deepcopy(proof["launch_proofs"]) for proof in (p1, p2))
            for phases in (left_launches, right_launches):
                for proof in phases.values():
                    proof.update(affinity_policy=compare.PROCESS_AFFINITY, affinity_launcher_sha256=COMMAND)
            right_launches["plane-ui"][field] = DENSE
            with self.subTest(launcher=field), self.assertRaisesRegex(compare.ComparisonError, "launcher versions differ"):
                compare.compare_pair("b19", (fields | {"run_id": "1"}, {}, [], p1 | {"launch_proofs": left_launches}),
                                     (fields | {"run_id": "2"}, {}, [], p2 | {"launch_proofs": right_launches}), {})
        with patch.object(compare, "compare_roles", return_value=dict(roles={}, findings=[], exact_sign_changes=[])), \
                patch.object(compare, "cg_evidence", return_value=dict(grid_status={}, grid_cases={})), \
                patch.object(compare, "signed_governors", return_value=dict(groups=[])), \
                patch.object(compare, "REGISTRATIONS", ("3" * 40, "stock/renewal.json", COMMAND)):
            value = compare.compare_pair("b19", (fields | {"run_id": "1"}, {}, [], p1),
                                         (fields | {"run_id": "2"}, {}, [], p2), {i: {} for i in range(16)})
        self.assertEqual(value["disposition"], "pending_independent_engineering_review")
        self.assertIn("propulsion_and_electrical_closure", value["required_followups"])
        self.assertEqual(value["supervisor_protocol_revision"], compare.SUPERVISOR)
        self.assertEqual(value["observer_source_sha256"], compare.OBSERVER_SHA)


if __name__ == "__main__":
    unittest.main()
