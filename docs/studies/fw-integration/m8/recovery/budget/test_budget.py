import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from budget import HOST_S, MISSION_S, corrected, historical, read_public_plan


def public_dummy():
    sha = "a" * 64
    arm = {
        "measurement_sha256": sha,
        "receipt_clock": "submission_to_final_structured_response",
        "archive_scope": "complete",
        "cold_receipt_s": 1800,
        "longest_warm_receipt_s": 1200,
        "cold_requests": 1,
        "contingency_repeat_slots": 1,
        "largest_compressed_archive_bytes": 1000,
    }
    return {
        "evidence": "public-timed-2",
        "candidate_binding_sha256": sha,
        "timed_2_sha256": sha,
        "independent_budget_review_sha256": sha,
        "role_bindings": {"D": "d" * 64, "R": "e" * 64, "F": "f" * 64},
        "arms": {role: arm.copy() for role in "DRF"},
        "registered_designs": 12,
        "extra_review_parents": 0,
        "setup_s": 10,
        "independent_checks_s": 20,
        "verification_s": 30,
        "contingency_s": 40,
        "other_compressed_evidence_bytes": 100,
        "peak_live_scratch_bytes": 500,
        "host_reserve_bytes": 300,
        "storage": {
            "path_kind": "isolated_encrypted",
            "public_dummy_custody_recovery_sha256": sha,
            "verification": "independent_public_dummy_pass",
            "protected_free_bytes": 88_000,
            "physical_backing_free_bytes": 85_000,
        },
    }


class BudgetTests(unittest.TestCase):
    def test_pinned_historical_public_scenarios(self):
        result = historical()
        scenarios = result["b19"]["scenarios"]
        self.assertEqual([row["response_host_hours"] for row in scenarios.values()], [22.34, 24.20, 26.06])
        self.assertEqual([row["requests"] for row in scenarios.values()], [24, 26, 28])
        self.assertEqual(result["b06"]["scenarios"]["with_exact_review_edit"]["response_host_hours"], 12.42)
        self.assertEqual(result["b19"]["saved_index_gzip_bytes_four_per_arm"]["D"], 13_679_916)
        for campaign in result.values():
            self.assertFalse(campaign["budget_evidence"])
            self.assertEqual(campaign["qualifying_warm_pairs"], 0)
        self.assertFalse(result["constrained"]["observed_mission_limit_ok"])
        self.assertNotIn("scenarios", result["constrained"])

    def test_three_distinct_arms_and_exact_review_edit(self):
        output = corrected(public_dummy())
        self.assertEqual(output["total_first_attempts"], 39)
        self.assertEqual(output["exact_review_edits"], 1)
        self.assertEqual(output["total_host_s"], 64_900)
        self.assertEqual(output["compressed_evidence_bytes"], 42_100)
        self.assertEqual(output["required_storage_bytes"], 85_000)
        self.assertTrue(output["storage_capacity_ok"])
        self.assertTrue(output["host_time_limit_ok"])
        self.assertTrue(output["mission_limits_ok"])

    def test_cli_seals_exact_public_plan_bytes_and_labels_result(self):
        plan = public_dummy()
        plan["candidate_binding_sha256"] = "1" * 64
        plan["timed_2_sha256"] = "2" * 64
        plan["independent_budget_review_sha256"] = "3" * 64
        plan["storage"]["public_dummy_custody_recovery_sha256"] = "4" * 64
        raw = (json.dumps(plan, indent=2) + "\n").replace("\n", "\r\n").encode("utf-8")
        calculator = Path(__file__).with_name("budget.py")
        with tempfile.TemporaryDirectory() as directory:
            plan_path = Path(directory, "public-plan.json")
            plan_path.write_bytes(raw)
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(calculator), str(plan_path)],
                capture_output=True,
                check=True,
                text=True,
            )
        output = json.loads(result.stdout)
        self.assertEqual(output.pop("input_sha256"), hashlib.sha256(raw).hexdigest())
        self.assertEqual(output, corrected(plan))
        self.assertEqual(output["result_scope"], "arithmetic_on_supplied_inputs")
        self.assertFalse(output["evidence_authenticated"])
        self.assertFalse(output["readiness_assessed"])
        self.assertEqual(
            output["supplied_evidence_bindings"],
            {
                "candidate_binding_sha256": "1" * 64,
                "timed_2_sha256": "2" * 64,
                "independent_budget_review_sha256": "3" * 64,
                "public_dummy_custody_recovery_sha256": "4" * 64,
            },
        )
        self.assertEqual(
            output["storage_capacity_scope"], "supplied_protected_and_physical_backing_capacity_pair"
        )
        self.assertTrue(output["storage_capacity_ok"])

    def test_collapsed_and_extra_parent_counts(self):
        plan = public_dummy()
        plan["extra_review_parents"] = 1
        plan["role_bindings"]["F"] = plan["role_bindings"]["R"]
        del plan["arms"]["F"]
        with self.assertRaisesRegex(ValueError, "collapse_evidence"):
            corrected(plan)
        plan["collapse_evidence_sha256"] = "c" * 64
        output = corrected(plan)
        self.assertEqual(output["total_first_attempts"], 28)
        self.assertEqual(output["role_to_execution"]["F"], "R")

    def test_budget_limits_are_independent(self):
        plan = public_dummy()
        plan["arms"]["D"]["cold_receipt_s"] = MISSION_S
        plan["storage"]["physical_backing_free_bytes"] -= 1
        output = corrected(plan)
        self.assertTrue(output["mission_limits_ok"])
        self.assertFalse(output["storage_capacity_ok"])
        plan["arms"]["D"]["cold_receipt_s"] += 1
        plan["independent_checks_s"] = HOST_S
        output = corrected(plan)
        self.assertFalse(output["mission_limits_ok"])
        self.assertFalse(output["host_time_limit_ok"])

    def test_ad_is_not_a_registered_budget_role(self):
        plan = public_dummy()
        plan["role_bindings"]["AD"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "bindings for all D/R/F roles"):
            corrected(plan)

        del plan["role_bindings"]["AD"]
        plan["arms"]["AD"] = plan["arms"]["D"].copy()
        with self.assertRaisesRegex(ValueError, "measurements for every distinct execution"):
            corrected(plan)

    def test_public_plan_rejects_duplicate_keys_and_nonfinite_json_numbers(self):
        for raw in (
            '{"evidence": "private", "evidence": "public-timed-2"}',
            '{"arms": {"D": {"cold_receipt_s": 1800, "cold_receipt_s": 1200}}}',
            '{"setup_s": NaN}',
            '{"setup_s": Infinity}',
            '{"setup_s": -Infinity}',
            '{"setup_s": 1e999}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                read_public_plan(raw)
        self.assertEqual(read_public_plan('{"setup_s": 1.25}'), {"setup_s": 1.25})

    def test_malformed_objects_are_rejected(self):
        for value in (None, [], "public-timed-2", True):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "public plan"):
                corrected(value)
        for field, value in (
            ("role_bindings", ["D", "R", "F"]),
            ("arms", ["D", "R", "F"]),
            ("storage", None),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                plan = public_dummy()
                plan[field] = value
                corrected(plan)
        plan = public_dummy()
        plan["arms"]["D"] = []
        with self.assertRaisesRegex(ValueError, "D measurements"):
            corrected(plan)

    def test_boolean_and_nonfinite_measurements_are_rejected(self):
        for value in (True, float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "setup_s"):
                plan = public_dummy()
                plan["setup_s"] = value
                corrected(plan)
        plan = public_dummy()
        plan["arms"]["D"]["cold_requests"] = True
        with self.assertRaisesRegex(ValueError, "cold_requests"):
            corrected(plan)

    def test_missing_or_ineligible_inputs_are_rejected(self):
        for keys, bad in (
            (("evidence",), "historical"),
            (("registered_designs",), 11),
            (("independent_checks_s",), 0),
            (("peak_live_scratch_bytes",), None),
            (("arms", "R", "archive_scope"), "saved-result-index"),
            (("arms", "D", "receipt_clock"), "offline_replay"),
            (("arms", "F"), None),
            (("storage", "path_kind"), "public_exfat"),
            (("storage", "public_dummy_custody_recovery_sha256"), ""),
            (("storage", "verification"), "pending"),
        ):
            with self.subTest(keys=keys):
                plan = copy.deepcopy(public_dummy())
                parent = plan
                for key in keys[:-1]:
                    parent = parent[key]
                if bad is None:
                    del parent[keys[-1]]
                else:
                    parent[keys[-1]] = bad
                with self.assertRaises(ValueError):
                    corrected(plan)


if __name__ == "__main__":
    unittest.main()
