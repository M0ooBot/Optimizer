"""Focused B06 projection controls. All mutations are in memory."""

from copy import deepcopy
import unittest

from check_seed import DESIGN, DIRECT_V2, OFF, WARM, EvidenceError, load, parse_pinned, replay


POWERED = "stock-powered-v2"


class FocusedSeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documents = load()

    def setUp(self):
        self.result, self.verified, self.preview = deepcopy(self.documents)
        self.case = self.result["arms"][POWERED]["cases"][DESIGN]
        self.arm = next(arm for arm in self.verified["arms"] if arm["configuration"] == POWERED)
        self.row = next(row for row in self.arm["rows"] if row["role"] == DESIGN)
        self.selected = self.row["selected"]

    def replay(self):
        return replay(self.result, self.verified, self.preview)

    def test_public_projection(self):
        report = self.replay()
        self.assertEqual(report["native_attempts"], 30)
        self.assertEqual(report["objects_verified_by_m7"], 895)
        self.assertEqual(len(report["arms"]), 5)
        self.assertEqual(len(report["paired"]), 4)
        for arm in report["arms"].values():
            with self.subTest():
                self.assertTrue(arm[DESIGN]["normal_closed"] and arm[DESIGN]["pitch_closed"])
                self.assertAlmostEqual(arm[DESIGN]["w3_margins_deg"]["worst"], -15.1038633333)
                self.assertFalse(arm[WARM]["normal_closed"] or arm[WARM]["pitch_closed"])
                self.assertIsNone(arm[WARM]["w3_margins_deg"])
                self.assertTrue(all(arm[role] is None for role in OFF))
        for pair in report["paired"].values():
            self.assertEqual(pair["pitch_unavailable_roles"], sorted(OFF))
            self.assertEqual(pair["pitch_sign_crossings"], [])
            self.assertEqual(pair["pitch_zero_transitions"], [])

    def test_pins_reject_changed_bytes_and_binding(self):
        with self.assertRaisesRegex(EvidenceError, "published summary digest"):
            parse_pinned(b"{}",
                          "8d4647c130873d734ff4d32e35f18b7f39788f3b8a5833a660d2c87ca1232b2b",
                          "published summary")
        self.arm["configuration_sha256"] = "0" * 64
        with self.assertRaisesRegex(EvidenceError, "configuration binding"):
            self.replay()

    def test_missing_and_duplicate_roles(self):
        warm_off = next(row for row in self.arm["rows"] if row["role"] == OFF[-1])
        self.arm["rows"].remove(warm_off)
        with self.assertRaisesRegex(EvidenceError, "joined role roster"):
            self.replay()
        self.arm["rows"].append(deepcopy(self.row))
        with self.assertRaisesRegex(EvidenceError, "duplicate role"):
            self.replay()

    def test_missing_selected_attempt_snapshot(self):
        attempt = next(record for record in self.row["attempt_objects"]
                       if record["operating_point"] == self.selected["operating_point"])
        attempt["state_objects"] = [
            state for state in attempt["state_objects"] if state["state_sha256"] != self.selected["state_sha256"]
        ]
        with self.assertRaisesRegex(EvidenceError, "missing selected attempt snapshot"):
            self.replay()

    def test_misbound_selected_command(self):
        self.selected["command_sha256"] = self.row["attempt_objects"][0]["command_sha256"]
        with self.assertRaisesRegex(EvidenceError, "selected attempt join"):
            self.replay()

    def test_requested_value_cannot_replace_delivery(self):
        self.case["propulsion"]["thrust_n"] = self.selected["saved_scalar_n"] = 0.8
        snapshot = next(state for attempt in self.row["attempt_objects"] for state in attempt["state_objects"]
                        if state["state_sha256"] == self.selected["state_sha256"])
        snapshot["applied_scalar_n"] = 0.8
        with self.assertRaisesRegex(EvidenceError, "v2 snapshot delivered scalar"):
            self.replay()

    def test_synchronized_request_change_within_delivery_tolerance(self):
        for arm in self.verified["arms"]:
            name = arm["configuration"]
            if name == "stock-direct-v1":
                continue
            row = next(row for row in arm["rows"] if row["role"] == DESIGN)
            self.result["arms"][name]["cases"][DESIGN]["propulsion"]["requested_thrust_n"] = 0.81
            row["selected"]["requested_n"] = 0.81
            for attempt in row["attempt_objects"]:
                for state in attempt["state_objects"]:
                    state["requested_n"] = 0.81
        self.result["comparisons"][0]["availability"][0]["right"] = 0.81
        with self.assertRaisesRegex(EvidenceError, "unchanged lookup setpoint"):
            self.replay()

    def test_missing_requested_value(self):
        del self.case["propulsion"]["requested_thrust_n"]
        with self.assertRaisesRegex(KeyError, "requested_thrust_n"):
            self.replay()

    def test_attempted_electrical_value_cannot_be_promoted(self):
        self.selected["source"] = "power"
        with self.assertRaisesRegex(EvidenceError, "attempted versus released"):
            self.replay()

    def test_missing_body_vector(self):
        self.case["propulsion"]["thrust_body_n"] = None
        with self.assertRaises(TypeError):
            self.replay()

    def test_wrong_native_reference(self):
        self.selected["native_reference_m"][0] += 0.013
        with self.assertRaisesRegex(EvidenceError, "native reference and CG"):
            self.replay()

    def test_normal_balance_recomputed_from_bound_mass(self):
        self.case["metrics"]["lift_n"] += 0.005
        with self.assertRaisesRegex(EvidenceError, "reconstructed normal residual"):
            self.replay()

    def test_unsupported_axial_closure(self):
        self.case["metrics"]["axial_excess_n"] = 0.0
        with self.assertRaisesRegex(EvidenceError, "unsupported axial equilibrium"):
            self.replay()

    def test_lost_conditional_failure_in_both_projections(self):
        self.case["w3"] = {"assessment": "unresolved", "evidence_resolved": False}
        self.row["conditional_w3"] = {"assessment": "unresolved", "conditional": None,
                                      "worst_margin_deg": None}
        with self.assertRaisesRegex(EvidenceError, "lost conditional W3 failure"):
            self.replay()

    def test_positive_warm_trial_cannot_supply_w3(self):
        self.result["arms"][POWERED]["cases"][WARM]["w3"] = deepcopy(self.case["w3"])
        with self.assertRaisesRegex(EvidenceError, "unresolved W3"):
            self.replay()

    def test_consistent_residual_reversal_and_exact_zero_transition(self):
        original_raw_moment = self.selected["raw_pitch_moment_nm"]
        thrust_moment = self.selected["applied_moment_about_cg_nm"][1]
        for raw_moment in (-(original_raw_moment + thrust_moment) - thrust_moment, -thrust_moment):
            with self.subTest(raw_moment=raw_moment):
                self.selected["raw_pitch_moment_nm"] = raw_moment
                residual = raw_moment + thrust_moment
                self.case["metrics"]["pitch_residual_nm"] = residual
                self.selected["pitch_residual_nm"] = residual
                self.selected["reconstructed_pitch_residual_nm"] = residual
                with self.assertRaisesRegex(EvidenceError, f"{DIRECT_V2} to {POWERED} exact pitch signs"):
                    self.replay()


if __name__ == "__main__":
    unittest.main()
