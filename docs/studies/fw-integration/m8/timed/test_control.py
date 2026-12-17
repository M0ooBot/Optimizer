"""Git-only and synthetic controls for the separate B19 two-worker replay."""

from copy import deepcopy
from gzip import decompress
import unittest

import control


class ControlReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = control.anchors()
        cls.nominal = control.saved.b19_anchors()
        cls.attribution = control.candidate.decode(control.bound_file("attribution.json"))
        cls.disk = [control.candidate.decode(line) for line in decompress(control.bound_file("disk.jsonl.gz")).splitlines()]
        cls.tree = control.candidate.decode(control.bound_file("tree-end.json"))

    def test_public_control_has_separate_cold_receipts(self):
        result = control.evidence_clocks(self.inputs, self.attribution, self.disk, self.tree)
        self.assertEqual(list(result["attempts"]), list(control.IDS))
        self.assertEqual(result["disk"]["samples"], 369)
        self.assertEqual(result["disk"]["clean_samples"], 368)
        self.assertEqual(result["disk"]["peaks"]["combined"]["allocated_bytes"], 2322886656)
        self.assertFalse(result["timing_qualified"])
        self.assertFalse(result["pooled_with_nominal"])

    def test_same_mission_does_not_permit_nominal_admission(self):
        files = dict(self.inputs["source_files"])
        name = "d/preview.json.gz"
        preview = control.candidate.decode(files[name])
        policy = preview["plan_fingerprint_input"]["resource_policy"]
        policy["workers"] = 5
        preview["resources"]["workers"] = 5
        preview["plan_fingerprint"] = control.candidate.digest(control.candidate.canonical(preview["plan_fingerprint_input"]))
        files[name] = control.candidate.canonical(preview)
        with self.assertRaisesRegex(ValueError, "resource policy"):
            control.check_previews(files, self.nominal["source_files"])

    def test_qualified_or_warm_control_is_rejected(self):
        for field, value in (("eligible_timing_claim", True), ("observed_warm_pairs", 1)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "separate cold pair"):
                control.campaign(self.inputs["report"] | {field: value}, self.inputs["details"], self.inputs["pair"])

    def test_retained_clock_prevents_overlap_and_forged_startup(self):
        report = deepcopy(self.inputs["report"])
        first, second = report["attempts"]
        second["submission_ns"] = first["endpoint_ns"] - 1
        with self.assertRaisesRegex(ValueError, "clocks overlap"):
            control.campaign(report, self.inputs["details"], self.inputs["pair"])
        report = deepcopy(self.inputs["report"])
        report["attempts"][0]["server_startup_s"] += .1
        with self.assertRaisesRegex(ValueError, "cold startup clock"):
            control.campaign(report, self.inputs["details"], self.inputs["pair"])

    def test_other_attempt_cannot_substitute_its_scheduler(self):
        attribution = deepcopy(self.attribution)
        a, b = attribution["attempts"]
        a["saved"]["exact_saved_scheduler_sha256"] = b["saved"]["exact_saved_scheduler_sha256"]
        with self.assertRaisesRegex(ValueError, "does not match original indexes"):
            control.evidence_clocks(self.inputs, attribution, self.disk, self.tree)

    def test_coherent_terminal_resource_substitution_is_rejected(self):
        tree = self.tree | {"peak_sampled_tree_rss_mib": 3000., "peak_known_rss_subtotal_mib": 3000.,
                            "minimum_sampled_headroom_mib": 9288.}
        with self.assertRaisesRegex(ValueError, "terminal and campaign resource summaries differ"):
            control.evidence_clocks(self.inputs, self.attribution, self.disk, tree)

    def test_unqualified_disk_increment_is_rejected(self):
        attribution = deepcopy(self.attribution)
        attribution["attempts"][1]["saved"]["sampled_retained_public_increment"]["allocated_bytes"] += 4096
        with self.assertRaisesRegex(ValueError, "retained storage increment"):
            control.evidence_clocks(self.inputs, attribution, self.disk, self.tree)


if __name__ == "__main__":
    unittest.main()
