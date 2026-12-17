"""In-memory faults against B06 exact comparison and launch diagnosis."""

from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from b06_physics import (ANCESTOR, DIRECT, KEY, attach_signs, checked_blob, diagnose_critical,
                         evidence, fields, metric_result, source, WARM_LEVEL, WARM_OFF)


class B06Physics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tarfile.open(fileobj=BytesIO(checked_blob(DIRECT, "5462ba8f03e6afc0deb65c2a5bc0bc22f36b943b107d675b3871816d8b2dcb0c"))) as tar:
            cls.capture = json.load(tar.extractfile("direct02-b06/response.json"))
        cls.records = cls.capture["mission_result"]["records"]
        _, _, mission, _, limits = source()
        cls.stops = mission["signed_control_stops_deg"]
        cls.limits = limits["pitch_trim_throw"]
        cls.timing, cls.attempts, _ = evidence()

    def direct_result(self, row):
        return diagnose_critical(row, self.records[ANCESTOR], "d", self.limits, self.stops)

    def test_direct_loads_and_physical_vs_requirement_stop(self):
        result = self.direct_result(self.records[KEY])
        self.assertEqual(result["cause"], "incomplete matched strip profile drag")
        self.assertEqual(result["profile_strips"], [280, 284])
        self.assertAlmostEqual(result["pitch_deg"], 19.77053)
        self.assertAlmostEqual(result["physical_stop_reserve_deg"], .22947)
        self.assertAlmostEqual(result["physical_stop_reserve_with_band_deg"], -1.77053)
        self.assertAlmostEqual(result["W3_worst_margin_deg"], -15.103863333333335)

    def test_warm_high_initial_direct_trial_is_not_strip_drag_failure(self):
        record = self.records[WARM_LEVEL]
        result = diagnose_critical(record, self.records[WARM_OFF], "d", self.limits, self.stops)
        self.assertEqual(result["cause"], "attached-flow angle or combined command bounds")
        self.assertEqual(result["direct_native_checks"], 1)
        self.assertAlmostEqual(result["normal_residual_n"], -1.66401724828853)
        altered = deepcopy(record)
        altered["state"]["gap"] = "Incomplete matched strip profile drag"
        with self.assertRaisesRegex(ValueError, "not a closed trim"):
            diagnose_critical(altered, self.records[WARM_OFF], "d", self.limits, self.stops)

    def test_incomplete_drag_cannot_supply_power_or_axial_balance(self):
        row = deepcopy(self.records[KEY])
        row["state"]["axial_excess_n"] = 0
        with self.assertRaisesRegex(ValueError, "coverage or power suppression"):
            self.direct_result(row)

    def test_coherently_negative_supported_area(self):
        row = deepcopy(self.records[KEY])
        coverage = row["state"]["profile"]["coverage"]
        coverage["supported_area_m2"] *= -1
        coverage["area_fraction"] = coverage["supported_area_m2"] / coverage["total_area_m2"]
        with self.assertRaisesRegex(ValueError, "coverage or power suppression"):
            self.direct_result(row)

    def test_fabricated_mechanical_or_model_stop(self):
        stops = {"left": [-21, 21], "right": [-21, 21]}
        with self.assertRaisesRegex(ValueError, "physical stop"):
            diagnose_critical(self.records[KEY], self.records[ANCESTOR], "d", self.limits, stops)
        changed = deepcopy(self.records[KEY])
        changed["checks"]["W3"]["worst_margin"] = -.22947
        with self.assertRaisesRegex(ValueError, "critical W3 worst_margin"):
            self.direct_result(changed)

    def test_r_gap_cannot_include_unobserved_commands(self):
        row = {"seed": ANCESTOR, "state": {"status": "unresolved", "attempts": [], "direct_evaluations": 0,
               "gap": "Compatible mission seed with supported aerodynamic loads unavailable",
               "powered_prediction": {"outcome": "initialization-gap", "initialization": "mission parent",
                                      "power_lookups": 1, "local_iterations": 0, "predictions": [], "prediction_solves": []}},
               "checks": {"W3": {"assessment": "unresolved", "evidence_resolved": False}}}
        self.assertEqual(diagnose_critical(row, self.records[ANCESTOR], "r", self.limits, self.stops)["direct_checks"], 0)
        row["state"]["elevator_deg"] = 20.01
        with self.assertRaisesRegex(ValueError, "unsupported numerical evidence"):
            diagnose_critical(row, self.records[ANCESTOR], "r", self.limits, self.stops)

    def test_metric_missing_is_not_equivalence_or_zero(self):
        row = {"first": .002, "second": None, "status": "missing", "units": "N m", "tolerance": None}
        self.assertEqual(metric_result(KEY, "pitch_residual_nm", row)[0], "missing")
        row["status"] = "within"
        with self.assertRaisesRegex(ValueError, "missing pitch_residual_nm was credited"):
            metric_result(KEY, "pitch_residual_nm", row)

    def test_signed_angular_unit_and_magnitude(self):
        row = {"first": -2, "second": -2.3, "status": "within", "units": "deg", "tolerance": .25, "difference": -2.3+2}
        with self.assertRaisesRegex(ValueError, "exceeds registered magnitude ceiling"):
            metric_result(KEY, "elevator_deg", row)
        row["units"] = "rad"
        with self.assertRaisesRegex(ValueError, "paired units"):
            metric_result(KEY, "elevator_deg", row)

    def sign_inputs(self):
        records = self.timing["pairs"][0]["saved_comparison"]["signed_pitch_load_changes"]
        observations = {row["d_case_id"]: (row["d"], row["r"]) for row in records if row["field"] == "pitch_residual_nm"}
        attempts = {arm: self.attempts[f"b06-cold-{arm}"] for arm in "dr"}
        return deepcopy(records), attempts, observations

    def test_original_pitch_rows_link_and_are_duplicated_once(self):
        records, attempts, signature = self.sign_inputs()
        self.assertEqual(len(signature), 17)
        attach_signs(records, attempts, signature)
        records.append(records[0])
        with self.assertRaisesRegex(ValueError, "duplicated or unknown signed evidence row"):
            attach_signs(records, attempts, signature)

    def test_wrong_original_pitch_pointer(self):
        original, attempts, signature = self.sign_inputs()
        original[0]["d_source"]["json_pointer"] += "/extra"
        with self.assertRaisesRegex(ValueError, "signed original pointer"):
            attach_signs(original, attempts, signature)

    def test_estimate_remains_only_its_available_fields(self):
        fake = {"phase": "roll", "execution": "estimate-only", "checks": {},
                "state": {"status": "estimated", "reduction_estimate": {"pitch_deg": 4}}}
        aux, required = fields(fake)
        self.assertEqual(required, {"pitch_deg"})
        self.assertIsNone(aux["required_roll_deg"])


if __name__ == "__main__":
    from saved import configure_git

    configure_git()
    unittest.main()
