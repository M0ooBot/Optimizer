from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tarfile
import unittest

import audit
import evidence
import public_replay
from measure import SCHEMA, attempt_report, canonical, object_sha, validate_events


GIT = os.environ.get("FW_M9_TEST_GIT", "git")
LIMIT = 2 * 1024**3


class PublicEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        by_name, _ = public_replay.reference_members(GIT)
        cls.preview = json.loads(by_name["preview03-b19-reduced/response.json"])
        cls.request, cls.result, cls.receipt = [json.loads(by_name[f"reduced03-b19/{name}.json"])
                                                for name in ("request", "response", "receipt")]
        cls.events = [json.loads(line) for line in by_name["reduced03-b19/events.jsonl"].splitlines()]
        cls.saved = json.loads(by_name[next(name for name in by_name if name.endswith("/result.json"))])
        cls.scheduler = json.loads(by_name[next(name for name in by_name if name.endswith("/scheduler.json"))])

    def test_real_reduced_receipt_keeps_signed_roll_out_of_client_milestones(self):
        report = attempt_report(self.events, self.request, self.preview, self.result, client_receipt=self.receipt)
        self.assertEqual(report["observations_s"]["complete_cg"], 1157.817176024022)
        self.assertEqual(report["final_response_s"], 1219.806053360022)
        history = report["signed_roll_history"]
        self.assertEqual(len(history), 168)
        self.assertTrue(all(row["retraction_received_s"] >= row["received_s"] and not row["finalized"] for row in history))
        self.assertEqual(report["external_work_by_method"]["avl"]["process_starts"], 178)
        self.assertEqual(report["external_work_by_method"]["flow5"]["attempted_points"], 12)
        self.assertEqual(evidence.signed_trace(self.saved, self.scheduler, self.events)["retracted"], 168)
        live = evidence.concurrency_summary(self.events, self.scheduler["events"]["pool"])
        self.assertEqual(live["peak_observed_busy_pool_slots"], 5)
        self.assertEqual(live["pool_slots_still_active_at_end"], 0)
        self.assertEqual(live["pool_host_memory_wait_observations"], 0)
        self.assertEqual(live["peak_pool_outstanding_host_claims_mib"], 8704)
        self.assertEqual(live["min_pool_host_available_after_outstanding_claims_mib"], 9584)

    def test_pinned_m7_comparator_recognizes_the_published_case_roster(self):
        m7 = evidence.comparator(GIT)
        records = {"data": self.saved}
        self.assertEqual(len(m7.case_index(records)), 147)
        self.assertEqual(m7.reduction_switches(self.saved), ["powered", "roll"])

    def test_mutated_signed_case_or_source_is_rejected(self):
        event = next(i for i, row in enumerate(self.events) if row.get("observation_kind") == "signed-roll-estimate")
        mutated = list(self.events)
        original = self.events[event]
        mutated[event] = dict(original, sign=-original["sign"])
        with self.assertRaisesRegex(ValueError, "physical plan binding"):
            validate_events(mutated, self.request, self.preview, self.result)
        mutated[event] = dict(original, source_sha256="0" * 64)
        validate_events(mutated, self.request, self.preview, self.result)
        with self.assertRaisesRegex(ValueError, "saved worker observation"):
            evidence.signed_trace(self.saved, self.scheduler, mutated)

    def test_exact_thin_state_and_reuse_bindings_reject_a_value_or_owner_change(self):
        project = public_replay.candidate_observation_summary(GIT)
        self.assertEqual(evidence.verify_mission_observations(self.saved, self.events, project),
                         {"thin_states_verified": 147, "reused_sources_verified": 1})
        mission = self.saved["mission_result"]
        records = mission["records"]
        alias, = [key for key, row in records.items() if row["execution"] == "reused"]
        original = records[alias]
        source = original["shared_from"]
        extraction = evidence.load_values(self.saved)[alias]
        self.assertEqual(extraction["reused_from_case"], source)
        self.assertEqual(extraction["reused_native_evidence_pointer"], f"/evidence_index/{source}")
        self.assertEqual(extraction["reused_dense_case_object_sha256"], self.saved["evidence_index"][source]["case"])

        def replace_alias(row):
            return self.saved | {"mission_result": mission | {"records": records | {alias: row}}}

        edited = replace_alias(original | {"state": original["state"] | {"pitch_residual_nm": 0.12345678901234567}})
        with self.assertRaisesRegex(ValueError, "Thin case state differs"):
            evidence.verify_mission_observations(edited, self.events, project)
        owner = next(key for key, row in records.items()
                     if row["execution"] == "dispatched" and row["observation_hashes"] != original["observation_hashes"])
        wrongly_linked = replace_alias(original | {"shared_from": owner})
        with self.assertRaisesRegex(ValueError, "original dispatched observation"):
            evidence.verify_mission_observations(wrongly_linked, self.events, project)
        changed_receipt = [row | {"source_case_id": owner} if row["event"] == "native_reused" else row for row in self.events]
        with self.assertRaisesRegex(ValueError, "native client receipt"):
            evidence.verify_mission_observations(self.saved, changed_receipt, project)

        reuse, = [row for row in self.events if row["event"] == "native_reused"]
        starts = {row["attempt_id"]: row for row in self.events if row["event"] == "native_started"}
        other = next(starts[row["attempt_id"]] for row in self.events
                     if row["event"] == "native_finished" and row["status"] == "returned"
                     and row["sequence"] < reuse["sequence"]
                     and starts[row["attempt_id"]]["case_id"] not in {alias, source})
        wrong_attempt = [row | {"source_id": other["attempt_id"], "work_id": other["work_id"]}
                         if row is reuse else row | {"source_ids": [other["attempt_id"]]}
                         if row["event"] == "case_accounted" and row["case_id"] == alias else row for row in self.events]
        wrong_result = self.result | {"cases": [row | {"source_ids": [other["attempt_id"]]}
                                                if row["case_id"] == alias else row for row in self.result["cases"]]}
        validate_events(wrong_attempt, self.request, self.preview, wrong_result)
        with self.assertRaisesRegex(ValueError, "returned source work"):
            evidence.verify_mission_observations(self.saved, wrong_attempt, project)

    def test_dense_bytes_must_reproduce_the_thin_summary_as_well_as_the_full_hash(self):
        project = public_replay.candidate_observation_summary(GIT)
        with TemporaryDirectory() as scratch:
            route = Path(scratch).resolve()
            (route / "objects").mkdir()
            state = {"pitch_residual_nm": -0.12345678901234567, "strips": [[1.0]]}
            for thin in (project(state), project(state) | {"pitch_residual_nm": 0.12345678901234567}):
                with self.subTest(thin=thin):
                    hashes = {"full": evidence.observation_sha(state), "summary": evidence.observation_sha(thin)}
                    raw = canonical({"id": "case", "state": state, "observation_hashes": hashes})
                    blob = evidence.sha256(raw).hexdigest()
                    (route / "objects" / blob).write_bytes(raw)
                    saved = {"status": "completed", "bindings": {"snapshot_hashes": {"geometry/a": "a"}},
                             "blob_index": {blob: f"objects/{blob}"},
                             "evidence_index": {"case": {"case": blob, "attempts": {}}},
                             "mission_result": {"records": {"case": {"observation_hashes": hashes}}},
                             "work": {"method_counts": {"avl": {"native_attempts_started": 0}}}}
                    files = {"inputs/geometry/a": "a"}
                    if thin == project(state):
                        evidence.verify_saved_links(saved, files, route=route, observation_summary=project)
                    else:
                        with self.assertRaisesRegex(ValueError, "full and summary observation hashes"):
                            evidence.verify_saved_links(saved, files, route=route, observation_summary=project)

    def test_full_precision_retains_required_signed_fields_and_object_links(self):
        rows = evidence.load_values(self.saved)
        records = self.saved["mission_result"]["records"]
        case = next(key for key, row in rows.items() if row["body_y_moment_nm"] is not None
                    and row["values"].get("pitch_residual_nm") is not None)
        actual, extracted = records[case]["state"], rows[case]
        self.assertEqual(extracted["values"]["pitch_residual_nm"].hex(), actual["pitch_residual_nm"].hex())
        self.assertEqual(extracted["body_y_moment_nm"].hex(), actual["moment_body_nm"][1].hex())
        self.assertEqual(extracted["saved_case_pointer"], f"/mission_result/records/{case}")
        self.assertEqual(extracted["native_evidence_pointer"], f"/evidence_index/{case}")
        modified = dict(extracted, body_y_moment_nm=-extracted["body_y_moment_nm"])
        pair = {"d": case, "r": "mapped-case", "physical_inputs_match": True,
                "native_axes_match": True, "native_reference_match": True}
        difference, = evidence.sign_delta({case: extracted}, {"mapped-case": modified}, [pair], ("d-sha", "r-sha"))
        self.assertEqual(difference["field"], "body_y_moment_nm")
        self.assertEqual(difference["d"].hex(), extracted["body_y_moment_nm"].hex())
        self.assertEqual(difference["r_source"]["saved_result_sha256"], "r-sha")
        self.assertTrue(difference["d_source"]["json_pointer"].endswith("/state/moment_body_nm/1"))
        self.assertFalse(evidence.sign_delta({case: extracted}, {"mapped-case": modified},
                                             [dict(pair, physical_inputs_match=False)], ("d-sha", "r-sha")))

    def test_exact_candidate_d_previews_and_b06_excluded_flow5(self):
        original = public_replay.direct_previews(GIT)
        self.assertEqual(original["b06"]["cases"], 159)
        self.assertNotIn(evidence.FLOW, original["b06"]["methods"])
        self.assertIn(evidence.FLOW, original["b19"]["methods"])
        archive_sha, folder, response_sha = audit.preflight.ref.DIRECT_CLIENT["b06"]
        archived = evidence.git_bytes(GIT, "docs/studies/fw-integration/m7/direct/b06-client.tar.gz", archive_sha)
        with tarfile.open(fileobj=BytesIO(archived), mode="r:gz") as bundle:
            response = bundle.extractfile(f"{folder}/response.json").read()
        self.assertEqual(evidence.sha256(response).hexdigest(), response_sha)
        result = json.loads(response)
        preview = {"methods": {"methods_used": original["b06"]["methods"]}}
        self.assertIsNone(evidence.require_diagnostics(result, preview, "b06", {"external_work_by_method": {}})["flow5"])
        with self.assertRaisesRegex(ValueError, "ineligible Flow5"):
            evidence.require_diagnostics(result, preview, "b06", {"external_work_by_method": {"flow5": {"process_starts": 1}}})

    def test_archived_r_events_replay_inside_mocked_transport_envelope(self):
        for failed in (False, True):
            with self.subTest(failed=failed), TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                stage = root / "designs"
                design = stage / self.request["arguments"]["design_folder"]
                design.mkdir(parents=True)
                route = design / "runs" / self.result["run_id"]
                route.mkdir(parents=True)
                side = {"id": "b19-cold-r", "workload": "b19", "arm": "r", "round": "cold"}
                directory = Path("b19/cold-r")
                (root / directory).mkdir(parents=True)
                def store(name, data):
                    relative = (directory / name).as_posix()
                    (root / relative).write_bytes(data)
                    return {"path": relative, "sha256": evidence.sha256(data).hexdigest()}

                request = store("request.json", canonical(self.request))
                preview = store("preview.json", canonical(self.preview))
                begin = 1_000
                trail = [{"schema": SCHEMA, "record": "submission", "clock": "monotonic_ns", "kind": "synthetic",
                          "delivery": "ordinary", "at_ns": begin, "clock_id": "fixture",
                          "request_sha256": object_sha(self.request), "preview_sha256": object_sha(self.preview)}]
                progress = []
                for row in (self.events[:2] if failed else self.events):
                    at = begin + int(row["received_s"] * 1e9)
                    event = {key: value for key, value in row.items() if key != "received_s"}
                    raw_message = json.dumps(event)
                    progress.append({"at_ns": at, "raw_message": raw_message})
                    trail.append({"at_ns": at, "record": "event", "event": event, "raw_message": raw_message})
                end = begin + int(self.receipt["received_s"] * 1e9)
                capacity = {"scratch_free_bytes": LIMIT, "windows_c_free_bytes": LIMIT, "public_free_bytes": LIMIT,
                            "per_attempt_minimum_bytes": LIMIT, "public_reserve_bytes": LIMIT,
                            "host_available_mib": 15000, "service_admission_mib": 12288}
                files = {"request": request, "preview": preview}
                status, failure, poison = "completed", None, []
                publication = {}
                if failed:
                    status, failure, poison = "transport_failed", "recorded malformed progress", ["decode failure"]
                    progress.append({"at_ns": end - 1, "raw_message": "["})
                    trail.append({"at_ns": end, "record": "transport_failed", "reason": failure})
                else:
                    response = files["result"] = store("result.json", canonical(self.result))
                    trail.append({"at_ns": end, "record": "response", "result_sha256": response["sha256"]})
                    publication["publication"] = dict(run_id=self.result["run_id"], commit_received_ns=progress[-1]["at_ns"],
                                                     saved_result_sha256="mock-saved", scheduler_sha256="mock-scheduler")
                files["capture"] = store("capture.jsonl", b"".join(canonical(row) + b"\n" for row in trail))
                wire = store("wire.jsonl", b"".join(canonical(row) + b"\n" for row in progress))
                step = side | {"started_utc_ns": 1001, "status": status, "failure": failure, "wire_errors": poison,
                               "artifacts": files, "wire_capture": wire} | publication
                store("attempt.json", canonical(step))
                workload = {"id": "b19", "input_hashes": self.result["bindings"]["input_hashes"],
                            "arms": {"r": {"request": request, "preview": preview, "designs_root": "designs"}}}
                boundaries = [dict(event="predispatch_check", at_ns=begin - 1, capacity=capacity),
                              dict(event="submission", at_ns=begin, utc_ns=1001),
                              dict(event="transport_failure" if failed else "response", status=status, at_ns=end)]
                if failed:
                    step["interrupted"] = True
                    (root / directory / "attempt.json").write_bytes(canonical(step))
                    boundaries.append(dict(event="campaign_aborted", reason=failure, at_ns=end + 1))
                server = dict(server_ready=100, server_start=10, cleanup_start=end + 1)

                def read_saved(path, response, events):
                    self.assertFalse(failed)
                    self.assertEqual(path, design)
                    self.assertEqual(len(events), 996)
                    self.assertEqual(response, self.result)
                    return (self.saved, route, dict(saved_result_sha256="mock-saved", scheduler_sha256="mock-scheduler"),
                            {"original_files": {"result.json": "mock-saved"}, "cases": {}})

                blob = (self.result["vsm"] or {}).get("blob")
                if blob and not failed:
                    by_name, _ = public_replay.reference_members(GIT)
                    member, = [data for name, data in by_name.items() if name.endswith("/objects/" + blob)]
                    objects = route / "objects"
                    objects.mkdir()
                    (objects / blob).write_bytes(member)
                compact, saved, detail = audit.replay_attempt(root, step, root, workload, "fixture", boundaries,
                                                                server, saved_reader=read_saved)
                self.assertEqual(compact["status"], status)
                if failed:
                    self.assertIsNone(saved)
                    self.assertEqual(compact["undecodable_mcp_progress_rows"], 1)
                    self.assertIn("transport_failed", compact["processing_issues"])
                    self.assertIn("interrupted_in_flight", compact["processing_issues"])
                    self.assertTrue(compact["interrupted"])
                else:
                    self.assertEqual(saved["digest"], "mock-saved")
                    self.assertEqual(len(detail["signed_roll_history"]), 168)
                    self.assertEqual(detail["saved_result_sha256"], "mock-saved")
                    self.assertIn("synthetic_or_server_clock_only", compact["processing_issues"])

    def test_preserves_partial_before_eligible_b19_diagnostic_and_checks_raw_bindings(self):
        pending = dict(self.result, status="partial", flow5=None)
        diagnostics = evidence.require_diagnostics(pending, self.preview, "b19", {"external_work_by_method": {}})
        self.assertIsNone(diagnostics["flow5"])
        self.assertFalse(diagnostics["flow5_result_report_available"])
        saved = {"bindings": {"snapshot_hashes": {"geometry/a": "a"}},
                 "flow5": {"comparisons": {"climb": {"artifacts": {"native/x": "b"}}}},
                 "evidence_index": {"case": {"case": "c", "attempts": {"1": {"native": {"loads": "d"}}}}},
                 "blob_index": {"c": "objects/c", "d": "objects/d"}}
        files = {"inputs/geometry/a": "a", "flow5/climb/native/x": "b"}
        evidence.verify_saved_links(saved, files)
        with self.assertRaisesRegex(ValueError, "Flow5"):
            evidence.verify_saved_links(saved, dict(files, **{"flow5/climb/native/x": "corrupt"}))


class CampaignTests(unittest.TestCase):
    def test_denied_proposed_claim_has_separate_slack_from_current_commitments(self):
        waited = dict(event="pool_wait_host_memory", available_memory_mib=200, outstanding_memory_mib=150,
                      additional_memory_mib=75, job="next")
        result = evidence.concurrency_summary([], [waited], complete=False)
        self.assertEqual(result["pool_host_memory_wait_observations"], 1)
        self.assertEqual(result["min_wait_host_available_after_active_claims_mib"], 50)
        self.assertEqual(result["min_wait_host_available_after_active_and_proposed_claim_mib"], -25)

    def test_registered_arm_order_and_constrained_split(self):
        for wing, start, expected in (("b19", "d", "drrddrrd"), ("b06", "r", "rddrrddr")):
            actual = audit.expected_attempts({"id": wing, "starting_arm": start}, "nominal")
            self.assertEqual("".join(row["arm"] for row in actual), expected)
            self.assertEqual(actual[2]["round"], "warm-1")
        separate = audit.expected_attempts({"id": "b19", "starting_arm": "d"}, "constrained")
        self.assertEqual([(row["round"], row["arm"]) for row in separate], [("cold", "d"), ("cold", "r")])

    def test_incomplete_campaign_entire_suffix_preserved_in_offline_audit(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scope = {"id": "b06", "starting_arm": "r"}
            plan = {"workloads": [scope], "purpose": "nominal", "cpu_affinity": list(range(8))}
            raw = audit.preflight.transport.canonical(plan)
            pin = evidence.sha256(raw).hexdigest()
            expected = audit.expected_attempts(scope, "nominal")
            skipped = [row | {"reason": "synthetic startup block"} for row in expected]
            index = {"schema": audit.INDEX_SCHEMA, "plan_sha256": pin, "clock_id": "fixture", "purpose": "nominal",
                     "attempts": [], "not_run": skipped, "completed": False, "cleanup_failed": False,
                     "eligible_timing_claim": False}
            capacity = dict(scratch_free_bytes=LIMIT, windows_c_free_bytes=LIMIT, public_free_bytes=8 * LIMIT,
                            per_attempt_minimum_bytes=LIMIT, public_reserve_bytes=8 * LIMIT)
            begin = dict(event="campaign_start", at_ns=1, utc_ns=101, clock_id="fixture", client_pid=123,
                         cpu_affinity=list(range(8)), publication_mount="d-9p-exfat", capacity=capacity)
            chronology = [begin, {"event": "campaign_aborted", "at_ns": 2, "utc_ns": 102}]
            chronology.extend(row | {"event": "not_run", "at_ns": idx, "utc_ns": 100 + idx}
                              for idx, row in enumerate(skipped, 3))
            chronology.append(dict(event="campaign_end", at_ns=12, utc_ns=112, clock_id="fixture", client_pid=123))
            (root / "operator-plan.json").write_bytes(raw)
            (root / "capture-index.json").write_text(json.dumps(index), encoding="utf-8")
            (root / "boundaries.jsonl").write_text("".join(json.dumps(row) + "\n" for row in chronology), encoding="utf-8")
            report = audit.audit(root, root / "operator-plan.json", pin, root / "missing-resource.json", 19, GIT,
                                 lambda _: self.fail("No saved detail for an unsubmitted run"),
                                 load_plan=lambda *_: (raw, plan, root, []))
            self.assertEqual([row["status"] for row in report["attempts"]], ["not_run"] * 8)
            self.assertFalse(report["nominal_timing_evidence_complete"])
            self.assertIsNone(report["warm_observed_summary"])
            self.assertIn("resource_capture_invalid_or_unavailable", report["campaign_issues"])
            index["not_run"] = list(reversed(skipped))
            with self.assertRaisesRegex(ValueError, "fixed cold/warm order"):
                audit.validate_index(index, expected, pin, "nominal", chronology)

    def test_real_work_reduction_does_not_end_timing_reconciliation(self):
        offsets = dict.fromkeys(audit.TARGETS, 20.)
        d = {"id": "b19-cold-d", "arm": "d", "status": "completed", "processing_issues": [],
             "client": {"response_s": 20., "milestones_s": offsets}}
        r = {"id": "b19-cold-r", "arm": "r", "status": "completed", "processing_issues": [],
             "client": {"response_s": 14., "milestones_s": dict.fromkeys(audit.TARGETS, 14.)}}
        resident = {"d": object(), "r": object()}

        def comparison(*_):
            return {"review_items": {}, "signed_pitch_load_changes": [], "work_reconciliation": {"avl_delta": -97}}, {}

        paired, _ = audit.pair_report("cold", {"d": d, "r": r}, resident, comparison, [], "nominal")
        self.assertTrue(paired["timing_evidence_ready"])
        self.assertEqual(paired["observed"]["committed_receipt"]["r_minus_d_s"], -6)
        self.assertEqual(paired["saved_comparison"]["work_reconciliation"]["avl_delta"], -97)
        constrained, _ = audit.pair_report("cold", {"d": d, "r": r}, resident, comparison, [], "constrained")
        self.assertFalse(constrained["timing_evidence_ready"])
        self.assertIn("separate_cpu_only_control", constrained["issues"])

    def test_skipped_index_slot_with_original_submit_remains_interrupted(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            slot = {"id": "b19-cold-d", "workload": "b19", "arm": "d", "round": "cold"}
            folder = root / "b19/cold-d"
            folder.mkdir(parents=True)
            (folder / "wire.jsonl").write_bytes(b"partial wire bytes")
            observed = [{"id": slot["id"], "event": "submission", "at_ns": 17}]
            report = audit.skipped_slot(root, slot, observed)
            self.assertEqual(report["status"], "interrupted_unindexed")
            self.assertEqual(report["submission_ns"], 17)
            self.assertEqual(report["retained_partial_artifact_sha256"]["wire.jsonl"],
                             evidence.sha256(b"partial wire bytes").hexdigest())


if __name__ == "__main__":
    unittest.main()
