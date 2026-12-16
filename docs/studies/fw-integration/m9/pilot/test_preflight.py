"""Offline replay tests for the original constrained public preview."""

import json
import unittest

from preflight import CAPTURE, HERE, RAW_SHA, check_portable, hash_bytes, json_bytes, replay, wire_members


class PilotReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = (HERE / f"{CAPTURE}.tar.gz").read_bytes()

    def test_solver_free_resource_and_roster_reconciliation(self):
        observed = replay(self.bundle)
        self.assertEqual(observed["counters"]["logical_cases_planned"], 151)
        self.assertFalse(any(value for key, value in observed["counters"].items() if key != "logical_cases_planned"))
        self.assertEqual(observed["requested_compute"]["cpu_limit"], 8)
        self.assertEqual(observed["pilot_resources"]["cpu_slots"], 1)
        self.assertEqual(observed["pilot_resources"]["workers"], 1)
        self.assertEqual(observed["pilot_resources"]["memory_mib"], 10508)
        self.assertEqual(observed["direct_resources"]["workers"], 5)
        self.assertIn("cases", observed["preview_equals_direct_fields"])
        self.assertNotEqual(observed["pilot_plan_fingerprint"], observed["direct_plan_fingerprint"])
        self.assertEqual(observed["eligible_service_timing_pairs"], 0)

    def test_path_fields_absent_and_three_wire_members_unmodified(self):
        members = wire_members(self.bundle, {*RAW_SHA, "manifest.json"})
        manifest = check_portable(members)
        receipt = json.loads(members["receipt.json"])
        for field in manifest["removed_receipt_location_fields"]:
            self.assertNotIn(field, receipt)
        for name in ("request.json", "events.jsonl", "response.json"):
            self.assertEqual(manifest["portable_sha256"][name], manifest["original_sha256"][name])
        self.assertNotEqual(manifest["portable_sha256"]["receipt.json"], manifest["original_sha256"]["receipt.json"])

    def test_changed_sanitized_receipt_fails_even_with_regenerated_manifest(self):
        members = wire_members(self.bundle, {*RAW_SHA, "manifest.json"})
        manifest, receipt = (json.loads(members[key]) for key in ("manifest.json", "receipt.json"))
        receipt["received_s"] += .5
        members["receipt.json"] = json_bytes(receipt)
        manifest["portable_sha256"]["receipt.json"] = hash_bytes(members["receipt.json"])
        members["manifest.json"] = json_bytes(manifest)
        with self.assertRaisesRegex(ValueError, "Portable pilot receipt differs"):
            check_portable(members)


if __name__ == "__main__":
    unittest.main()
