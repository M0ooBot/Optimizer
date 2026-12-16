"""Focused tests for the fixed-cost analysis and its public archive bindings."""

from dataclasses import replace
import unittest

from analyze import Job, build, closure, longest_chain, observed_chain, occupancy, work_bounds


class WorkBoundsTests(unittest.TestCase):
    def setUp(self):
        self.jobs = {
            "parent": Job((), "cruise", 0, 8, 0, 0, 0, 3, 3, 2, 1),
            "alias": Job(("parent",), "grid", 4, 0, 3, None, 3, 3, 3, 0, 0),
            "child": Job(("parent",), "cruise", 5, 8, 3, 4, 4, 7, 7, 2, 1),
            "launch": Job((), "launch", 2, 8, 0, 0, 0, 5, 5, 3, 1),
        }

    def test_alias_has_one_producer_and_no_worker_cost(self):
        cg = work_bounds(self.jobs, ["alias", "child"], [(2, 16)], 1, 1, 9)
        self.assertEqual((cg["required_nodes"], cg["pool_jobs"], cg["native_attempts"]), (3, 2, 2))
        self.assertEqual(cg["pool_worker_s"], 6)
        self.assertEqual(cg["longest_pool_chain"], ["parent", "child"])
        self.assertEqual(cg["limits"]["2"]["resource_and_chain_floor_s"], 6)
        self.assertEqual(cg["limits"]["2"]["fixed_serial_overhead_floor_s"], 8)

    def test_opening_union_charges_only_new_work_and_memory_can_bind(self):
        cg = work_bounds(self.jobs, ["alias", "child", "parent", "launch"], [(3, 8)], 0, 0, 9)
        self.assertEqual(cg["pool_worker_s"], 11)
        self.assertEqual(cg["limits"]["3"]["static_memory_work_floor_s"], 11)
        self.assertEqual(cg["limits"]["3"]["resource_and_chain_floor_s"], 11)

    def test_measured_queue_wait_is_outside_intrinsic_path(self):
        self.assertEqual(longest_chain(self.jobs, self.jobs, lambda j: j.duration), (6, ("parent", "child")))
        actual = observed_chain(self.jobs, self.jobs, 0, 8)
        self.assertEqual(actual["chain"][1]["ready_to_submit_s"], 1)
        self.assertEqual(actual["trace_complete_to_client_s"], 1)
        self.assertEqual(occupancy(self.jobs), 2)

    def test_cycle_rejected(self):
        self.jobs["parent"] = replace(self.jobs["parent"], parents=("alias",))
        with self.assertRaisesRegex(ValueError, "cycle"):
            closure(self.jobs, ["child"])


class PublicEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = build()
        cls.warm = [cls.report["samples"][f"warm-{i}-native-avl"] for i in (1, 2, 3)]

    def test_private_native_reproduces_anchor_work_and_misses(self):
        for sample, expected in zip(self.warm, (471.03, 454.33, 438.03)):
            cg, opening, full = (sample[k] for k in ("cg", "cg_with_protected_opening", "full"))
            self.assertAlmostEqual(cg["native_worker_s"], expected, places=2)
            self.assertEqual((cg["required_nodes"], cg["pool_jobs"]), (33, 32))
            self.assertEqual((full["required_nodes"], full["pool_jobs"], full["native_attempts"]), (150, 149, 106))
            self.assertLess(cg["limits"]["5"]["remaining_target_budget_s"], 0)
            self.assertGreater(cg["limits"]["6"]["remaining_target_budget_s"], 0)
            self.assertLess(opening["limits"]["6"]["remaining_target_budget_s"], 0)
            self.assertLess(full["limits"]["5"]["remaining_target_budget_s"], 0)
            self.assertGreater(full["limits"]["6"]["remaining_target_budget_s"], 0)
            self.assertGreater(sample["observations_s"]["preliminary_cg_stability"], 90)
            self.assertGreater(sample["observations_s"]["receipt"], 300)
            self.assertEqual(sample["resources"]["peak_pool_slots"], 5)

    def test_pairing_and_constrained_control_remain_distinct(self):
        paired = self.report["paired"]["native-avl"]
        self.assertEqual([r["round"] for r in paired["rounds"]], ["cold", "warm-1", "warm-2", "warm-3"])
        self.assertAlmostEqual(paired["warm"]["receipt"]["percent_change_of_medians"], -55.87, places=2)
        self.assertTrue(all(row["native_case_worse"] == 0 for row in paired["rounds"]))
        constrained = self.report["constrained_control"]
        self.assertEqual(constrained["resources"]["configured_workers"], 2)
        self.assertEqual(constrained["resources"]["scheduler"]["memory_mib"], 4096)
        self.assertEqual(set(constrained["full"]["limits"]), {"2"})
        self.assertGreater(constrained["full"]["limits"]["2"]["resource_and_chain_floor_s"], 1700)
        self.assertEqual(len(self.report["schedule"]), 16)
        self.assertEqual(self.report["new_solver_calls"], 0)


if __name__ == "__main__":
    unittest.main()
