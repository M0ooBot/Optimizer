"""Focused tests for the B06 descriptive projection."""

import unittest

from launch_roll import disposition, missing_side, summarize


class LaunchRollTests(unittest.TestCase):
    def test_disposition_distinguishes_native_estimate_seed_and_precheck(self):
        native = dict(execution="dispatched", counts={"process_starts": 1}, state={"status": "unresolved"})
        self.assertEqual(disposition(native, {"2": {}}), "native_dispatched")
        estimate = dict(execution="estimate-only", counts={}, state={"status": "estimate-only"})
        self.assertEqual(disposition(estimate, {}), "estimate_only")
        seed = dict(execution="dispatched", counts={}, state={"powered_prediction": {"outcome": "initialization-gap"}})
        self.assertEqual(disposition(seed, {}), "blocked_before_native_seed_initialization")
        precheck = dict(execution="dispatched", counts={}, state={"gap": "No signed differential travel interval at this pitch"})
        self.assertEqual(disposition(precheck, {}), "travel_precheck_without_native")
        with self.assertRaises(ValueError):
            disposition(native, {})
        with self.assertRaises(ValueError):
            disposition(estimate | {"counts": native["counts"]}, {"2": {}})

    def test_missing_counts_keep_zero_separate_from_absence(self):
        self.assertEqual(missing_side({"first": 0.0, "second": None}), "r_missing")
        self.assertEqual(missing_side({"first": None, "second": -0.0}), "d_missing")
        self.assertEqual(missing_side({"first": None, "second": None}), "both")
        with self.assertRaises(ValueError):
            missing_side({"first": 0.0, "second": 0.0})

    def test_projection_preserves_distinct_evidence_links_and_signed_value(self):
        case = "example.launch.initial.level"
        observation = {"full": "physical", "summary": "public"}
        saved = {
            "mission_result": {"records": {case: {"phase": "launch", "execution": "dispatched", "counts": {"process_starts": 1},
                                                      "observation_hashes": observation, "checks": {},
                                                      "state": {"status": "unresolved", "pitch_residual_nm": -7.354596149783399e-06,
                                                                "unselected": "/private/data"}}},
                               "report": {"requirements": {key: {} for key in ("W3", "W4", "W5")}}},
            "cases": [{"case_id": case, "support": "unresolved"}],
            "evidence_index": {case: {"case": "dense", "attempts": {"44": {}}}},
            "blob_index": {"dense": "content/object"},
            "counts": {"avl": {"process_starts": 1}},
        }
        role = summarize(saved, {case})["roles"][case]
        self.assertEqual(role["dense_object_sha256"], "dense")
        self.assertEqual(role["observation_sha256"], observation)
        self.assertEqual(role["state"]["pitch_residual_nm"], -7.354596149783399e-06)
        self.assertNotIn("unselected", role["state"])
        with self.assertRaises(ValueError):
            summarize(saved | {"blob_index": {}}, {case})


if __name__ == "__main__":
    unittest.main()
