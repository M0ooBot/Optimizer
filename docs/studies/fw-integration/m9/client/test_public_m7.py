"""Regression controls on the exact public requests, previews and cutoff stream."""

from copy import deepcopy
import unittest

from measure import attempt_report, validate_events
from public_m7 import (
    ARCHIVED_CUTOFF, ARCHIVED_PREVIEW, B06_DIRECT_SCREEN, DIRECT_PREVIEW, DIRECT_SCREEN, b06_corrected_reason_fields,
    b06_direct_members, b06_direct_report, cutoff_members, direct_cg_retraction, direct_flow5, direct_gaps,
    direct_members, direct_reason_discrepancy, direct_report, exchange, preview_pair, public_report,
    verify_direct_members,
)


class PublishedM7Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.members = cutoff_members()
        _, cls.preview, _, _ = exchange(cls.members, ARCHIVED_PREVIEW)

    def setUp(self):
        self.request, self.result, self.events, self.receipt = exchange(self.members, ARCHIVED_CUTOFF)

    def audit(self):
        return attempt_report(self.events, self.request, self.preview, self.result, client_receipt=self.receipt)

    def test_all_actual_public_previews_bind_distinct_roles_and_diagnostics(self):
        report = public_report()
        cases = {"b19": 151, "b06": 159, "b06m7": 159}
        for design, expected in cases.items():
            request, preview = preview_pair(design)
            audit = validate_events([], request, preview, None)
            counts = report["previews"][design]["case_counts"]
            self.assertEqual(sum(counts.values()), expected)
            self.assertEqual(counts["vsm"], 1)
            self.assertEqual({role: len(rows) for role, rows in audit["declared_launch_cases"].items()},
                             {"initial": 24, "established": 24})
        self.assertEqual(report["previews"]["b06"]["diagnostic_gaps"], ["flow5.cruise", "flow5.climb"])

    def test_partial_receipt_retains_observed_clock_and_unsupported_vsm(self):
        observed = self.audit()
        self.assertEqual(observed["status"], "partial")
        self.assertEqual(observed["pending_attempts"], [])
        self.assertEqual(observed["work"]["logical_cases_accounted"], 159)
        self.assertEqual(observed["external_work_by_method"], {
            "avl": {"process_starts": 34, "process_reaps": 34, "attempted_points": 34, "completed_points": 29}
        })
        self.assertAlmostEqual(observed["final_response_s"], 89.06447295000544)
        self.assertAlmostEqual(observed["observations_s"]["aerodynamic"], 16.4824744980142)
        self.assertIsNone(observed["observations_s"]["complete_cg"])
        self.assertIsNone(observed["observations_s"]["low_speed"])
        self.assertIsNone(observed["target_miss_s"]["committed_receipt"])
        low, = [row for row in observed["observation_history"] if row["milestone"] == "low_speed"]
        self.assertEqual(low["received_s"], 12.492807760019787)
        self.assertEqual(low["source_support"], {"low-speed.vsm": "unresolved"})
        self.assertFalse(low["qualified_for_milestone"])
        self.assertIn("no_completed_client_receipt", observed["exclusion_reasons"])
        self.assertIsNone(observed["client_clock_id"])
        self.assertIsNone(observed["submission_ns"])

    def test_receipt_and_progress_are_bound_without_fabricated_clock(self):
        bad = self.members | {f"{ARCHIVED_CUTOFF}/request.json": b"{}"}
        with self.assertRaisesRegex(ValueError, "receipt hashes differ"):
            exchange(bad, ARCHIVED_CUTOFF)
        self.receipt["progress_received_s"]["low_speed_s"] += .5
        with self.assertRaisesRegex(ValueError, "progress does not rebind"):
            self.audit()

    def test_committed_plan_preimage_and_work_ceiling_are_bound(self):
        self.result["plan_fingerprint_input"]["mission_sha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "Committed plan fingerprint preimage"):
            self.audit()
        request, preview = preview_pair("b06")
        preview["work_bounds"]["max_native_operating_points"] += 1
        with self.assertRaisesRegex(ValueError, "Plan fingerprint preimage differs"):
            validate_events([], request, preview, None)

    def test_lowercase_avl_duplicate_point_and_wrong_return_are_rejected(self):
        clean = deepcopy(self.events)
        seen = {}
        for event in self.events:
            if event["event"] != "native_started":
                continue
            first = seen.setdefault(event["work_id"], event)
            if first is not event:
                event["operating_point"] = first["operating_point"]
                break
        with self.assertRaisesRegex(ValueError, "Duplicate physical work"):
            self.audit()
        self.events = clean
        finish = next(x for x in self.events if x["event"] == "native_finished" and x["status"] == "returned")
        finish["operating_points_completed"] = 0
        with self.assertRaisesRegex(ValueError, "valid returned point count"):
            self.audit()

    def test_vsm_library_and_avl_process_ledgers_stay_distinct(self):
        avl = self.result["work"]["method_counts"]["avl"]
        avl["native_attempts_started"] = avl["native_invocations"]
        with self.assertRaisesRegex(ValueError, "avl native_attempts_started differs"):
            self.audit()
        avl["native_attempts_started"] = 34
        self.result["work"]["method_counts"]["vsm"]["native_invocations"] = 105
        with self.assertRaisesRegex(ValueError, "VSM library calls exceed"):
            self.audit()


class PublishedDirectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.members = direct_members()
        _, cls.preview, _, _ = exchange(cls.members, DIRECT_PREVIEW)

    def setUp(self):
        self.request, self.result, self.events, self.receipt = exchange(self.members, DIRECT_SCREEN)

    def audit(self):
        return attempt_report(self.events, self.request, self.preview, self.result, client_receipt=self.receipt)

    def test_genuine_direct_receipt_work_and_open_evidence(self):
        report = direct_report()
        screen = report["screen"]
        self.assertEqual(report["event_count"], 854)
        self.assertEqual(screen["status"], "completed")
        self.assertEqual(screen["work"]["native_processes_started"], 279)
        self.assertEqual(screen["work"]["native_processes_reaped"], 279)
        self.assertEqual(screen["work"]["native_operating_points_completed"], 287)
        self.assertEqual(report["source_method_counts"]["vsm"]["native_invocations"], 17)
        self.assertEqual(report["support_counts"], {"direct": 130, "unresolved": 5, "excluded": 16})
        self.assertEqual(len(report["case_gaps"]), 21)
        self.assertEqual(len(report["requirement_gaps"]), 9)
        self.assertEqual(report["original_wire_case_schema"]["invalid_row_count"], 130)
        self.assertIsNone(screen["observations_s"]["low_speed"])
        self.assertEqual(report["vsm"]["counts"]["supported_states"], 4)
        self.assertEqual(screen["observations_s"]["provisional_cg"], 43.821958605985856)
        self.assertEqual(report["provisional_cg_retraction_s"], 1706.6680328559887)
        self.assertEqual(screen["observations_s"]["complete_cg"], 1706.6682224269898)
        self.assertEqual(screen["commit_event_s"], 1837.0404708249844)
        self.assertEqual(screen["final_response_s"], 1843.8694417180086)
        self.assertAlmostEqual(report["response_minus_commit_event_s"], 6.828970893024234)
        self.assertIn("published_receipt_outside_reviewed_timing_campaign", screen["exclusion_reasons"])
        self.assertEqual(report["eligible_service_timing_pairs"], 0)

    def test_all_wire_members_are_pinned_including_receipts(self):
        altered = dict(self.members)
        name = f"{DIRECT_PREVIEW}/receipt.json"
        altered[name] += b"\n"
        with self.assertRaisesRegex(ValueError, "member bytes differ"):
            verify_direct_members(altered)
        del altered[name]
        with self.assertRaisesRegex(ValueError, "member bytes differ"):
            verify_direct_members(altered)

    def test_same_total_cannot_replace_real_flow5_grouping(self):
        real_groups = direct_flow5(self.result, self.preview, self.events)
        self.assertEqual({phase: [row["returned_points"] for row in group["attempts"]]
                          for phase, group in real_groups.items()}, {"climb": [5, 1], "cruise": [5, 1]})
        for event in self.events:
            if event.get("work_id") not in {"flow5.cruise.bracket", "flow5.cruise.direct"}:
                continue
            count = 4 if event["work_id"].endswith("bracket") else 2
            event["operating_points"] = count
            if event["event"] == "native_finished":
                event["operating_points_completed"] = count
        with self.assertRaisesRegex(ValueError, "grouped points"):
            direct_flow5(self.result, self.preview, self.events)

    def test_flow5_events_bind_the_selected_physical_case(self):
        for event in self.events:
            if event.get("work_id") == "flow5.cruise.bracket":
                event["source_case_id"] = "warm-expected.cruise.pack_forward.level"
        with self.assertRaisesRegex(ValueError, "grouped points or source order"):
            direct_flow5(self.result, self.preview, self.events)

    def test_dropping_null_success_fields_is_not_the_original_wire_result(self):
        discrepancy = direct_reason_discrepancy(self.result)
        self.assertFalse(discrepancy["strict_case_reason_code_check_passed"])
        self.assertTrue(all(row["reason_code"] is None and row["reason"] is None
                            for row in discrepancy["retained_null_fields"]))
        for row in self.result["cases"]:
            if row.get("reason_code") is None:
                row.pop("reason_code", None)
        with self.assertRaisesRegex(ValueError, "130 null success rows"):
            direct_reason_discrepancy(self.result)

    def test_unresolved_case_gaps_and_retraction_require_original_evidence(self):
        self.result["gaps"] = [gap for gap in self.result["gaps"] if gap["case_id"] != "low-speed.vsm"]
        with self.assertRaisesRegex(ValueError, "genuine gaps"):
            direct_gaps(self.result, self.preview)
        _, self.result, _, _ = exchange(self.members, DIRECT_SCREEN)
        retraction = next(event for event in self.events if event["event"] == "retraction")
        retraction["replacement_id"] = "absent-complete-cg"
        with self.assertRaisesRegex(ValueError, "promised observation replacement"):
            self.audit()

    def test_complete_cg_source_list_cannot_replace_a_grid_case(self):
        complete = next(event for event in self.events if event.get("milestone") == "complete_cg")
        complete["source_ids"][0] = "warm-expected.fast.off"
        with self.assertRaisesRegex(ValueError, "complete 9-grid/24-cruise evidence"):
            direct_cg_retraction(self.audit(), self.preview, self.events)


class PublishedCorrectedB06Tests(unittest.TestCase):
    def test_corrected_b06_uninterrupted_capture_stays_separate(self):
        report = b06_direct_report()
        screen = report["screen"]
        self.assertEqual(report["event_count"], 782)
        self.assertEqual(screen["status"], "completed")
        self.assertTrue(report["same_preview_request_and_response_as_cutoff"])
        self.assertEqual(screen["work"]["native_processes_started"], 236)
        self.assertEqual(screen["work"]["native_processes_reaped"], 236)
        self.assertEqual(screen["work"]["native_operating_points_completed"], 236)
        self.assertEqual(set(screen["external_work_by_method"]), {"avl"})
        self.assertEqual(report["vsm"]["counts"]["native_calls"], 15)
        self.assertEqual(report["vsm"]["counts"]["supported_states"], 7)
        self.assertEqual(report["support_counts"], {"direct": 136, "unresolved": 5, "excluded": 18})
        self.assertEqual({gap["case_id"] for gap in report["flow5_gaps"]}, {"flow5.cruise", "flow5.climb"})
        self.assertEqual(screen["observations_s"]["complete_cg"], 688.6899715669861)
        self.assertEqual(screen["final_response_s"], 754.9572493879823)
        self.assertAlmostEqual(report["response_minus_commit_event_s"], 3.2877202100062277)
        self.assertEqual(report["eligible_service_timing_pairs"], 0)

    def test_corrected_omission_does_not_erase_old_cutoff_discrepancy(self):
        request, corrected, _, _ = exchange(b06_direct_members(), B06_DIRECT_SCREEN)
        original_request, original, _, _ = exchange(cutoff_members(), ARCHIVED_CUTOFF)
        self.assertNotIn("time_limit_s", request["arguments"])
        self.assertEqual(original_request["arguments"]["time_limit_s"], 90)
        self.assertEqual(original["status"], "partial")
        self.assertEqual(sum(row.get("reason_code", False) is None for row in original["cases"]), 11)
        fields = b06_corrected_reason_fields(corrected)
        self.assertTrue(fields["strict_case_reason_code_check_passed"])
        self.assertEqual(fields["direct_rows_with_reason_code_omitted"], 136)
        self.assertTrue(all(row["reason"] is None for row in fields["retained_null_reason_fields"]))
        success = next(row for row in corrected["cases"] if row["support"] == "direct")
        success["reason_code"] = None
        with self.assertRaisesRegex(ValueError, "documented omission"):
            b06_corrected_reason_fields(corrected)


if __name__ == "__main__":
    unittest.main()
