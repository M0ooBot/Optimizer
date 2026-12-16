"""Regression controls on the exact public requests, previews and cutoff stream."""

from copy import deepcopy
import unittest

from measure import attempt_report, validate_events
from public_m7 import ARCHIVED_CUTOFF, ARCHIVED_PREVIEW, cutoff_members, exchange, preview_pair, public_report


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


if __name__ == "__main__":
    unittest.main()
