"""Offline invariants for the published DIRECT audit and frozen comparison."""

import unittest

import audit
import scheduler


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.analysis = audit.build()

    def test_published_comparison_and_work_counters_reproduce(self):
        result = self.analysis
        self.assertTrue(result["original_comparator_reproduced"])
        matched = result["comparison"]["m7_to_m5_direct"]
        self.assertEqual(matched["matching_logical_roles"], 147)
        self.assertEqual(matched["compatible_physical_inputs"], 147)
        self.assertEqual(matched["metric_status_counts"], {"compared": 1095, "within": 821})
        self.assertEqual(matched["support_changes"], 0)
        self.assertEqual(result["comparison"]["m7_to_m5_reduced"]["support_changes"], 36)
        self.assertEqual(set(result["work"]["changed_dependencies"]),
                         {f"{day}.launch.{point}.full" for day in ("warm-expected", "design-expected")
                          for point in ("initial", "established")})
        extra = {key: row["process_starts"] for key, row in result["work"]["matched_case_changes"].items()
                 if "process_starts" in row}
        self.assertEqual(extra, {"warm-expected.launch.established.full": 1, "design-expected.launch.established.full": 1})
        self.assertEqual(result["work"]["m7"]["actual"]["native_operating_points_attempted"], 287)
        self.assertEqual(result["work"]["m7"]["actual"]["native_processes_started"], 279)
        self.assertEqual(result["scheduler"]["m7_pool"]["dispatches"], 133)
        self.assertEqual(result["scheduler"]["m5_pool"]["dispatches"], 150)
        self.assertEqual(result["new_solver_calls"], 0)

    def test_precise_cg_settlement_and_transport_clock(self):
        current = self.analysis["outcomes"]["m7"]
        self.assertAlmostEqual(current["complete_cg_s"], 1706.668, places=3)
        self.assertLess(current["last_grid_s"], 279)
        self.assertLess(current["source_settlement_to_cg_occurrence_s"], .001)
        self.assertLess(current["complete_cg_after_final_required_case_s"], .001)
        self.assertEqual(current["last_cruise"], "design-high.cruise.pack_aft.level")
        self.assertEqual(current["last_accounted"], "design-high.fast.level")
        self.assertAlmostEqual(current["commit_to_receipt_s"], 6.829, places=3)
        tail = self.analysis["scheduler"]["case_timelines"]["design-high.cruise.pack_aft.off"]["m7"]
        self.assertEqual(tail["dependencies"], [])
        self.assertEqual(tail["priority"], 12)
        self.assertEqual(tail["pool_dispatch_rank"], 122)
        self.assertGreater(tail["ready_wait_s"], 1551)
        self.assertGreater(self.analysis["charged_bounds"]["m7_cg"]["lower_bound_s"], 400)

    def test_archived_binding_rejects_mutation(self):
        with self.assertRaisesRegex(ValueError, "pinned SHA-256"):
            audit.pinned(b"changed bytes", audit.PINS["scheduler"])


class DirectSchedulerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.replay = scheduler.build()

    def test_static_control_is_exact_in_order_and_subthreshold_in_time(self):
        result = self.replay
        self.assertTrue(result["static_reference_passed"])
        self.assertTrue(result["static_causal_governors_match"])
        self.assertEqual(result["static_order_divergences"], [])
        self.assertLess(max(map(abs, result["static_residual_vs_actual_s"].values())), .01)
        self.assertEqual(result["job_counts"], {"case": 130, "gap": 16, "alias": 1, "sweep": 1, "flow": 2})

    def test_promoted_arm_preserves_work_and_passes_frozen_screen(self):
        result = self.replay
        self.assertTrue(result["protected_opening_passed"])
        self.assertEqual(result["decision"], "nominate_for_separate_live_review")
        self.assertTrue(all(gate["passed"] for gate in result["gates"].values()))
        static, promoted = (result[name] for name in ("static", "promoted_cg"))
        self.assertEqual(static["schedule"].keys(), promoted["schedule"].keys())
        self.assertEqual(static["occupied_dispatch_spans_s"], promoted["occupied_dispatch_spans_s"])
        for arm in (static, promoted):
            self.assertEqual(len(arm["pool_dispatches"]), 133)
            self.assertEqual(arm["avl_process_starts"], 275)
            self.assertLessEqual(arm["peak_reserved_worker_mib"], 11904)
            self.assertGreater(arm["metrics"]["misses_s"]["complete_cg"], 0)
            self.assertGreater(arm["metrics"]["misses_s"]["settlement"], 0)


if __name__ == "__main__":
    unittest.main()
