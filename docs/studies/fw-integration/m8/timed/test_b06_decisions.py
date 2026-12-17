"""Synthetic regressions for B06 fail, estimate and incomplete comparison authority."""
from copy import deepcopy
import unittest

from b06_decisions import FORECAST, absent_metrics, audit_pairs, roll_case, unqualified_vsm


def forecast_fixture():
    key = "warm-expected.launch.initial.full.roll.minus.high"
    parent = {"id": key.split(".roll.")[0], "state": {"elevator_deg": 9.0, "status": "supported"},
              "observation_hashes": {"full": "a" * 64}}
    roll_plan = {"condition": {"signed_helix_target": -0.07, "pitch_offset_deg": 2.0},
                 "depends_on": [parent["id"]]}
    state = {"status": "estimate-only", "assessment": "unresolved", "attempts": [], "parent_state_sha256": "a" * 64,
             "reduction_estimate": {"status": "estimated", "helix": -0.07, "band_offset_deg": 2.0, "pitch_deg": 11.0,
                                    "diagnostic_common_roll_deg": 0.0, "available_roll_range_deg": [0.0, 0.0],
                                    "required_roll_deg": 6.95, "travel_margin_deg": -6.95}}
    roll = {"state": state, "sign": -1, "parent": parent["id"], "execution": "estimate-only", "counts": {}}
    return key, roll, parent, roll_plan, "estimated", 0, {"left": [-20, 20], "right": [-20, 20]}


class B06Decisions(unittest.TestCase):
    def test_negative_forecast_preserves_no_native_parent_lift(self):
        roll = roll_case(*forecast_fixture())
        self.assertEqual((roll["basis"], roll["assessment"]), ("forecast_only", "unresolved"))
        self.assertEqual(roll["margin_deg"], -6.95)
        self.assertIsNone(roll["parent_lift_n"])

    def test_negative_forecast_cannot_supply_direct_parent_lift(self):
        values = forecast_fixture()
        values[1]["state"]["parent_lift_n"] = 8.2
        with self.assertRaisesRegex(ValueError, "estimate has measured authority"):
            roll_case(*values)

    def test_wrong_forecast_sign_rejects_before_margin(self):
        values = forecast_fixture()
        values[1]["state"]["reduction_estimate"]["helix"] = +0.07
        with self.assertRaisesRegex(ValueError, "helix"):
            roll_case(*values)

    def test_forecast_command_must_follow_signed_helix(self):
        values = forecast_fixture()
        values[1]["state"]["reduction_estimate"]["required_roll_deg"] = -6.95
        with self.assertRaisesRegex(ValueError, "lacks a finite forecast"):
            roll_case(*values)

    def test_missing_numeric_counts_remain_in_denominator(self):
        rows = {"one": {"metrics": {"required_roll_deg": {"status": "missing", "first": None, "second": None},
                                    "parent_lift_n": {"status": "missing", "first": 8.0, "second": None},
                                    "alpha_deg": {"status": "within", "first": 7.0, "second": 7.0},
                                    "gamma_deg": {"status": "compared", "first": 0, "second": 0}}}}
        records = {"one": {"state": {"status": "supported", "parent_lift_n": 8.0}}}
        counts = {"within": 1, "compared": 1, "missing": 2}
        self.assertEqual(absent_metrics(rows, records, "first", counts)["missing_by_arm"], {"both": 1, "r": 1})
        rows["one"]["metrics"]["parent_lift_n"]["first"] = None
        with self.assertRaisesRegex(ValueError, "missing compact value has exact saved evidence"):
            absent_metrics(rows, records, "first", counts)

    def test_vsm_local_peak_cannot_override_unresolved_bare_sweep(self):
        diagnostic = {"status": "operating_support_gap", "counts": {"supported_states": 7, "attempted_states": 9},
                      "condition": {"fins": False, "speed_ms": 8, "thrust_n": 0, "elevon_deg": 0},
                      "events": {"local": {"status": "unresolved"}, "wing": {"status": "unresolved"}}}
        unqualified_vsm(diagnostic)
        diagnostic["events"]["local"]["status"] = "supported"
        with self.assertRaisesRegex(ValueError, "bare VSM diagnostic was promoted"):
            unqualified_vsm(diagnostic)

    def test_pair_keeps_replaced_direct_failures_distinct_from_estimates(self):
        direct = {"W3": {"assessment": "fail"}, "W4": {"assessment": "unresolved", "cap_deg": 0},
                  "W5": {"assessment": "unresolved", "signed_governors": {}, "edge_governors": {}},
                  "missing": {}, "warnings": {}, "roll": {
                      key: {"assessment": "fail", "basis": "failed_native_bracket", "margin_deg": -6.95}
                      for key in FORECAST}}
        reduced = deepcopy(direct)
        for row in reduced["roll"].values():
            row.update(assessment="unresolved", basis="forecast_only", margin_deg=-6.94)
        attempts = {f"b06-{phase}-{arm}": deepcopy(data)
                    for phase in ("cold", "warm-1", "warm-2", "warm-3")
                    for arm, data in (("d",direct),("r",reduced))}
        self.assertEqual(len(audit_pairs(attempts)["warm-3"]["replaced_failed_probes"]), 6)
        attempts["b06-warm-3-r"]["roll"][next(iter(FORECAST))]["assessment"] = "pass"
        with self.assertRaisesRegex(ValueError, "failure replaced by apparent supported pass"):
            audit_pairs(attempts)


if __name__ == "__main__":
    unittest.main()
