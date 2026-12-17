"""Small fault controls for the public saved-index and milestone reconstruction."""

from copy import deepcopy
import unittest
from unittest.mock import patch

import replay_baseline as replay


class SignedLoads(unittest.TestCase):
    def setUp(self):
        self.role = "design-expected.cruise.pack_aft.level"
        self.saved = {}
        self.attempts = {}
        for arm, pitch in (("d", -0.00001), ("r", 0.00002)):
            row = {
                "condition": {"role": "cruise", "speed_m_s": 14},
                "phase": "cruise", "mode": "level",
                "state": {"pitch_residual_nm": pitch, "moment_body_nm": [0.1, pitch, 0.2]},
                "checks": {"W3": {"margin": 0.125}},
                "observation_hashes": {"summary": arm * 64},
            }
            self.saved[arm] = {
                "mission_result": {"records": {self.role: row}},
                "evidence_index": {self.role: {"case": arm}},
                "blob_index": {arm: f"objects/{arm}"},
            }
            self.attempts[arm] = {"cases": {self.role: {
                "body_y_moment_nm": pitch,
                "values": {"pitch_residual_nm": pitch},
                "avl_body_y_about_actual_cg_nm": 0.25,
                "load_axes": {"body": ["forward", "right", "down"]},
                "dense_case_object_sha256": arm,
                "observation_hashes": {"summary": arm * 64},
            }}}
        self.comparison = {"matched_cases": [{
            "d": self.role, "r": self.role,
            "physical_inputs_match": True, "native_axes_match": True, "native_reference_match": True,
        }]}
        self.audit = {"saved_comparison": {"signed_pitch_load_changes": [
            {"d_case_id": self.role, "r_case_id": self.role, "d": -0.00001, "r": 0.00002, "units": "N m",
             "includes_zero": False, "native_axes_match": True, "native_reference_match": True, "field": field}
            for field in ("pitch_residual_nm", "body_y_moment_nm")
        ]}}

    def reconstruct(self):
        with patch.dict(replay.PINS, {"test": {"cases": 1, "crossings": 1}}):
            return replay.rebuild_crossings("test", self.saved, self.attempts, self.comparison, self.audit)

    def test_body_y_is_one_physical_crossing(self):
        [row] = self.reconstruct()
        self.assertEqual(row["arms"]["r"]["pitch_residual_nm"], 0.00002)
        self.assertEqual(row["arms"]["r"]["avl_body_y_about_actual_cg_nm"], 0.25)
        self.assertEqual(row["arms"]["r"]["w3_margin_deg"], 0.125)

    def test_disagreeing_saved_body_y_is_rejected(self):
        state = self.saved["r"]["mission_result"]["records"][self.role]["state"]
        state["moment_body_nm"][1] = -0.3
        with self.assertRaisesRegex(ValueError, "does not duplicate pitch"):
            self.reconstruct()

    def test_missing_matching_audit_field_is_rejected(self):
        self.audit["saved_comparison"]["signed_pitch_load_changes"].pop()
        with self.assertRaisesRegex(ValueError, "does not reconcile"):
            self.reconstruct()

    def test_changing_physical_conditions_is_rejected(self):
        self.saved["r"]["mission_result"]["records"][self.role]["condition"]["speed_m_s"] = 17
        with self.assertRaisesRegex(ValueError, "Frozen physical role differs"):
            self.reconstruct()

    def test_signed_zero_is_outside_nonzero_crossing_count(self):
        self.assertTrue(replay.crossing(-1e-12, 1e-12))
        self.assertFalse(replay.crossing(-0.0, 1e-12))
        self.assertFalse(replay.crossing(None, 1e-12))


class Milestones(unittest.TestCase):
    def setUp(self):
        g0, g1, cruise, low_id = "grid.0", "grid.1", "cruise.0", "low-speed.vsm"
        support = {g0: "direct", g1: "direct", cruise: "direct", low_id: "unresolved"}
        self.saved = {
            "cases": [dict(case_id=case, support=state, reason="Bounded modeled support")
                      for case, state in support.items()],
            "mission": {"low_speed": {"speed_m_s": 8}},
            "vsm": {"status": "operating_support_gap", "blob": "diagnostic"},
            "blob_index": {"diagnostic": "objects/diagnostic"},
        }
        retraction = dict(event="retraction", observation_id="p", replacement_id="c", reason="Complete CG superseded")
        self.events = [
            (1, self.event("low_speed", "v", [low_id], {"counts": {"supported_states": 4, "attempted_states": 9}})),
            (2, {"event": "observation", "case_id": "unrelated.signed.estimate"}),
            (3, self.event("provisional_cg", "p", [g0],
                           {"grid": {g0: {"status": "done"}, g1: {"status": "pending"}},
                            "cruise": {cruise: {"status": "pending"}}}, provisional=True)),
            (4, retraction),
            (5, self.event("complete_cg", "c", [g0, g1, cruise], {})),
            (6, {"event": "committed"}),
        ]
        self.detail = {"observation_history": [
            dict(milestone=event["milestone"], received_s=at / 1e9, sources=event["source_ids"],
                 source_support={case: support[case] for case in event["source_ids"]},
                 qualified_for_milestone=event["milestone"] != "low_speed",
                 retraction=deepcopy(retraction) if event["milestone"] == "provisional_cg" else None)
            for at, event in self.events if "milestone" in event
        ]}
        self.attempt = {"client": {"milestones_s": {"low_speed": None}, "commit_event_s": 6 / 1e9, "response_s": 8 / 1e9}}
        self.header = {"submission_ns": 10, "structured_response_ns": 18}

    @staticmethod
    def event(label, observation_id, sources, data, provisional=False):
        return dict(event="observation", milestone=label, observation_id=observation_id,
                    source_ids=sources, provisional=provisional, data=data)

    def reconstruct(self):
        return replay.observations(self.saved, self.detail, self.attempt, (self.header, self.events))

    def test_nonmilestone_estimate_and_unqualified_diagnostic(self):
        result = self.reconstruct()
        self.assertEqual(result["cg"]["pending_at_provisional"], {"grid": ["grid.1"], "cruise": ["cruise.0"]})
        self.assertEqual(result["cg"]["retraction_received_ns"], 4)
        self.assertEqual(result["low_speed"]["supported_states"], 4)
        self.assertFalse(result["low_speed"]["qualified"])

    def test_wrong_retraction_target_is_rejected(self):
        self.events[3][1]["replacement_id"] = "other.id"
        with self.assertRaisesRegex(ValueError, "not bound to the final direct replacement"):
            self.reconstruct()

    def test_lost_pending_role_is_rejected(self):
        self.events[2][1]["data"]["grid"]["grid.1"]["status"] = "done"
        with self.assertRaisesRegex(ValueError, "pending roles differ"):
            self.reconstruct()

    def test_false_low_speed_qualification_is_rejected(self):
        self.detail["observation_history"][0]["qualified_for_milestone"] = True
        with self.assertRaisesRegex(ValueError, "Low-speed qualification"):
            self.reconstruct()


class B06MissingWork(unittest.TestCase):
    def setUp(self):
        self.saved = {}
        for arm in ("d", "r"):
            records, public, evidence = {}, [], {}
            for case in replay.SEED_CASES | replay.ROLL_CASES | replay.OFF_CASES:
                is_launch = case in replay.SEED_CASES
                if case in replay.OFF_CASES:
                    starts = 0
                    state = dict(status="supported", assessment="fail", available_roll_range_deg=[1, -1])
                    execution = "dispatched"
                elif is_launch:
                    starts = 1 if arm == "d" else 0
                    state = dict(status="unresolved")
                    if arm == "r":
                        state["powered_prediction"] = {"outcome": "initialization-gap"}
                    execution = "dispatched"
                else:
                    starts = 1 if arm == "d" else 0
                    state = dict(status="supported", assessment="fail") if arm == "d" else dict(status="estimate-only")
                    execution = "dispatched" if arm == "d" else "estimate-only"
                checks = {}
                if case == "design-high.launch.initial.level" and arm == "d":
                    checks["W3"] = dict(assessment="fail", conditional=True, evidence_resolved=True, margin=-15.1)
                records[case] = dict(state=state, execution=execution, counts={"process_starts": starts},
                                     phase="launch" if is_launch else "roll", checks=checks,
                                     observation_hashes={"summary": "digest"})
                public.append({"case_id": case, "support": "unresolved"})
                evidence[case] = {"attempts": {str(number): {} for number in range(starts)}}
            self.saved[arm] = dict(mission_result={"records": records}, cases=public, evidence_index=evidence)

    def test_seed_gaps_and_roll_omissions_keep_off_prechecks_separate(self):
        findings = replay.launch_roll(self.saved)
        self.assertEqual(len(findings["seed_gaps"]), 2)
        self.assertEqual(len(findings["omitted_native_roll"]), 6)
        self.assertEqual(len(findings["off_precheck"]), 2)

    def test_lost_conditional_w3_failure_is_rejected(self):
        row = self.saved["d"]["mission_result"]["records"]["design-high.launch.initial.level"]
        row["checks"]["W3"]["evidence_resolved"] = False
        with self.assertRaisesRegex(ValueError, "direct conditional W3 failure is absent"):
            replay.launch_roll(self.saved)

class Integrity(unittest.TestCase):
    def test_modified_bytes_are_rejected_even_when_json_is_valid(self):
        original = b'{"status":"completed"}'
        change = b'{"status":"partial"}'
        self.assertEqual(replay.bound(original, replay.digest(original), "Bad digest"), original)
        with self.assertRaisesRegex(ValueError, "Bad digest"):
            replay.bound(change, replay.digest(original), "Bad digest")


if __name__ == "__main__":
    unittest.main()
