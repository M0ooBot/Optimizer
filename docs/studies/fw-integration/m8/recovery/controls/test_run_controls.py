"""Regression tests for the public recovery controls."""

from copy import deepcopy
import unittest

from run_controls import (
    INITIAL_MINUS, KEY, MOMENT, NEAR_TIE, ROLL_RULES, W5, asymmetric_negative_control,
    compare_roll_controls, load_b06, moment_observation, reconstruct_b06_roll, run, source,
)


class PublicControlsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.response = load_b06()
        cls.original = deepcopy(cls.response)
        cls.results = run()

    def test_baseline_checks_are_bound_and_in_memory(self):
        self.assertEqual(self.response, self.original)
        self.assertEqual(self.results["solver_dispatches"], 0)
        baseline = self.results["b19_compact_baseline"]
        self.assertEqual(baseline["cases_bound"], 147)
        self.assertEqual(baseline["physics"], {"installed": 83, "compact_aero": 77})
        self.assertEqual(baseline["W6"], "warm-high.cruise.pack_aft.off")
        self.assertEqual(baseline["W12"], baseline["W6"])

    def test_shared_wrong_governor_fails_with_intact_close_competitor(self):
        result = self.results["b06_roll"]
        self.assertEqual((result["roll_rows"], result["signed_speed_groups"]), (48, 4))
        self.assertEqual(result["winner"], "warm-expected.launch.initial.off.roll.minus.low")
        self.assertEqual(result["near_tie"], NEAR_TIE.case_id)
        gap = result["near_tie_margin_deg"] - result["winner_margin_deg"]
        self.assertGreater(gap, 0)
        self.assertLess(gap, result["investigation_band_deg"])
        self.assertTrue(ROLL_RULES[W5].exact_governor)
        self.assertIn("direct.wrong_governor", result["shared_wrong_winner_findings"])
        self.assertIn("candidate.wrong_governor", result["shared_wrong_winner_findings"])

    def test_near_tie_with_dropped_row_loses_support(self):
        findings = self.results["b06_roll"]["omitted_support_findings"]
        self.assertIn("candidate.missing_decision", findings)
        self.assertIn("lost_direct_support", findings)
        self.assertIn("unchecked_direct_critical_case", findings)

    def test_b06_adapter_rejects_reported_group_substitution(self):
        changed = deepcopy(self.response)
        result = changed["mission_result"]
        w5 = result["report"]["requirements"]["W5"]
        speed, sign = (value for _, value in INITIAL_MINUS.coordinates)
        row, = [row for row in w5["signed_governors"]
                if row["speed_m_s"] == speed[1] and row["sign"] == sign]
        observed = result["records"][NEAR_TIE.case_id]
        row["governing"].update(case_id=NEAR_TIE.case_id, parent=observed["parent"],
                                pitch_setting=observed["edge"], margin_deg=observed["state"]["travel_margin_deg"])
        _, _, mission, roles, _ = source()
        with self.assertRaisesRegex(ValueError, "unmodified roll replay.*wrong_governor"):
            compare_roll_controls(changed, mission, roles)

    def test_b06_adapter_rejects_forged_governor_fields(self):
        _, _, mission, roles, _ = source()
        for field, value, error in (
            ("margin_deg", 4.0, "B06 signed governor margin"),
            ("assessment", "pass", "B06 signed governor assessment"),
        ):
            with self.subTest(field=field):
                changed = deepcopy(self.response)
                summary = changed["mission_result"]["report"]["requirements"]["W5"]
                summary["signed_governors"][0]["governing"][field] = value
                with self.assertRaisesRegex(ValueError, error):
                    compare_roll_controls(changed, mission, roles)

    def test_b06_adapter_rejects_forged_controlling_direct_setting(self):
        _, _, mission, roles, _ = source()
        for index, value, error in (
            (0, NEAR_TIE.case_id, "B06 controlling direct setting"),
            (1, 4.0, "B06 controlling direct margin"),
        ):
            with self.subTest(index=index):
                changed = deepcopy(self.response)
                summary = changed["mission_result"]["report"]["requirements"]["W5"]
                summary["governing_direct_setting"][index] = value
                with self.assertRaisesRegex(ValueError, error):
                    compare_roll_controls(changed, mission, roles)

    def test_b06_adapter_rejects_changed_helix_and_pitch_declarations(self):
        _, _, mission, roles, _ = source()
        for group, field, value, error in (
            ("helix_angle", "wingtip_helix_min", 999, "B06 declared helix target"),
            ("pitch_trim_throw", "pitch_trim_band", 999, "B06 declared pitch band"),
        ):
            with self.subTest(field=field):
                changed = deepcopy(self.response)
                changed["mission"]["quantities"][group][field] = value
                with self.assertRaisesRegex(ValueError, error):
                    compare_roll_controls(changed, mission, roles)

    def test_b06_rank_uses_recomputed_measurement_after_round_trip_check(self):
        changed = deepcopy(self.response)
        row = changed["mission_result"]["records"][NEAR_TIE.case_id]
        row["state"]["travel_margin_deg"] -= 5e-9
        _, _, mission, roles, _ = source()
        _, raw, _ = reconstruct_b06_roll(changed, mission, roles)
        self.assertNotEqual(row["state"]["travel_margin_deg"], raw[NEAR_TIE].measurement.nominal)
        self.assertEqual(raw[NEAR_TIE].measurement.nominal, self.results["b06_roll"]["near_tie_margin_deg"])

    def test_b06_adapter_rejects_limiter_with_detached_probe_arithmetic(self):
        changed = deepcopy(self.response)
        row = changed["mission_result"]["records"][NEAR_TIE.case_id]
        row["state"]["travel_margin_deg"] -= 0.01
        _, _, mission, roles, _ = source()
        with self.assertRaisesRegex(ValueError, "changed direct failure or signed evidence"):
            compare_roll_controls(changed, mission, roles)

    def test_profile_gap_does_not_erase_conditional_w3(self):
        result = self.results["b06_pitch"]
        self.assertEqual(result["W3"], "conditional model fail")
        self.assertEqual(result["supported_strips"], [280, 284])
        self.assertAlmostEqual(result["worst_margin_deg"], -15.103863333333335)
        self.assertEqual(result["lost_conditional_failure"], "critical conditional W3 failure")

    def test_same_size_deck_and_swapped_strips_fail_at_physical_mapping(self):
        result = self.results["b19_native"]
        self.assertEqual(result["native_strips"], 308)
        self.assertEqual(result["swapped_strip_ids"], [131, 132])
        self.assertEqual(result["swapped_loads"], "saved body force")
        self.assertEqual(result["same_size_stale_geometry"], "deck section")
        self.assertTrue(result["intact_reordering_accepted"])

    def test_missing_vector_and_small_sign_reversal_are_distinct(self):
        result = self.results["b06_moment"]
        self.assertEqual(result["missing_vector_status"], "missing")
        self.assertEqual(result["magnitude_only_status"], "within")
        self.assertLess(abs(result["difference_nm"]), result["magnitude_ceiling_nm"])
        self.assertAlmostEqual(result["body_y_before_nm"], -result["body_y_after_nm"])
        self.assertLess(result["body_y_before_nm"], 0)
        self.assertEqual(result["sign_reversal_status"], "outside")
        self.assertEqual(result["distinct_injected_sign_crossings"], 1)

    def test_pitch_representation_cannot_drift_from_body_y(self):
        state = self.response["mission_result"]["records"][KEY]["state"]
        self.assertEqual(moment_observation(state)[MOMENT].value[1], state["pitch_residual_nm"])
        inconsistent = dict(state, pitch_residual_nm=-state["pitch_residual_nm"])
        with self.assertRaisesRegex(ValueError, "one signed observation"):
            moment_observation(inconsistent)

    def test_asymmetric_negative_control_accepts_opposing_outcomes(self):
        result = asymmetric_negative_control()
        self.assertTrue(result["accepted"])
        negative, positive = (result["signed_results"][direction] for direction in ("negative", "positive"))
        self.assertEqual((negative["binding_surface"], negative["margin_deg"], negative["verdict"]),
                         ("left", 0.5, "pass"))
        self.assertEqual((positive["binding_surface"], positive["margin_deg"], positive["verdict"]),
                         ("right", -0.5, "fail"))
        self.assertEqual(result["forced_mirror_findings"], ["missed_failure", "unsupported_pass"])


if __name__ == "__main__":
    unittest.main()
