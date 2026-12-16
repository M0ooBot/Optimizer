"""Synthetic controls for the optional priority overrides."""

from dataclasses import dataclass, replace
import unittest

from policy import MODES, choose, decide


@dataclass(frozen=True)
class Job:
    key: str
    phase: str
    priority: int = 11
    ready_s: float = 10
    duration_s: float | None = 15
    child_keys: tuple[str, ...] = ()
    is_primary: bool = False
    is_cruise_parent: bool = False
    is_fast_parent: bool = False
    is_unrelated_aero: bool = False
    is_promoted: bool = False


BASELINE = Job("reference", "roll", ready_s=20, is_unrelated_aero=True)
CRUISE = Job("opaque-a", "cruise", child_keys=("child-a",), is_cruise_parent=True)
FAST = Job("opaque-b", "fast", ready_s=5, child_keys=("child-b",), is_fast_parent=True)


class PriorityTests(unittest.TestCase):
    def select(self, ready, *, baseline=BASELINE, now=60, running=(), finished=frozenset(), streak=0,
               mode="joint", baseline_relief_due=False):
        return choose(ready, baseline_key=baseline.key, baseline_relief_due=baseline_relief_due,
                      now_s=now, running=running, finished=finished, promoted_streak=streak, mode=mode)

    def test_no_ready_and_no_fitting_baseline(self):
        self.assertIsNone(self.select(()))
        with self.assertRaisesRegex(ValueError, "absent"):
            self.select((FAST,))
        with self.assertRaisesRegex(ValueError, "Unknown"):
            self.select((FAST, BASELINE), mode="other")

    def test_modes_and_joint_oldest_precedence(self):
        self.assertEqual(MODES, ("cruise-only", "fast-only", "joint"))
        for mode, expected in (("cruise-only", CRUISE), ("fast-only", FAST), ("joint", FAST)):
            with self.subTest(mode=mode):
                self.assertEqual(self.select((CRUISE, BASELINE, FAST), mode=mode), expected.key)

    def test_estimate_then_roster_order_break_ties_between_targets(self):
        older_estimate = replace(CRUISE, ready_s=FAST.ready_s, duration_s=20)
        self.assertEqual(self.select((FAST, older_estimate, BASELINE)), older_estimate.key)
        equal = replace(older_estimate, duration_s=FAST.duration_s)
        self.assertEqual(self.select((equal, FAST, BASELINE)), CRUISE.key)
        self.assertEqual(self.select((FAST, equal, BASELINE)), FAST.key)

    def test_parent_uses_graph_metadata_and_twice_the_causal_estimate(self):
        self.assertEqual(self.select((BASELINE, CRUISE), now=39.99), BASELINE.key)
        self.assertEqual(self.select((BASELINE, CRUISE), now=40), CRUISE.key)
        for job in (replace(CRUISE, is_cruise_parent=False), replace(CRUISE, child_keys=()),
                    replace(CRUISE, duration_s=None), replace(CRUISE, duration_s=0),
                    replace(CRUISE, duration_s=float("nan"))):
            with self.subTest(job=job):
                self.assertEqual(self.select((BASELINE, job)), BASELINE.key)
        self.assertEqual(self.select((BASELINE, CRUISE), finished=frozenset(CRUISE.child_keys)), BASELINE.key)

    def test_opening_and_primary_launch_preserve_baseline(self):
        for job in (Job("opening", "vsm", priority=4), Job("launch", "launch", priority=6, is_primary=True)):
            with self.subTest(job=job):
                self.assertEqual(self.select((CRUISE, job, BASELINE), baseline=job), job.key)
                self.assertEqual(self.select((CRUISE, BASELINE), running=(job,)), BASELINE.key)

    def test_one_extra_promotion_in_flight(self):
        self.assertEqual(self.select((CRUISE, BASELINE), running=(FAST,)), BASELINE.key)
        self.assertEqual(self.select((CRUISE, BASELINE), running=(FAST,), mode="cruise-only"), CRUISE.key)
        promoted = replace(FAST, is_promoted=True)
        self.assertEqual(self.select((CRUISE, BASELINE), running=(promoted,), mode="cruise-only"), BASELINE.key)

    def test_grid_progress_is_protected_only_when_an_override_is_available(self):
        grid_oldest = Job("grid-oldest", "grid", ready_s=7)
        grid_newer = Job("grid-newer", "grid", ready_s=9)
        ordered = (grid_newer, FAST, grid_oldest, BASELINE)
        self.assertEqual(self.select(ordered), grid_oldest.key)
        self.assertEqual(self.select((FAST, grid_oldest, BASELINE), running=(grid_newer,)), FAST.key)
        self.assertEqual(self.select((grid_oldest, BASELINE)), BASELINE.key)

    def test_baseline_relief_and_oldest_unrelated_ready(self):
        unrelated = Job("older-unrelated", "fast", ready_s=4, is_unrelated_aero=True)
        ready = (FAST, BASELINE, unrelated)
        self.assertEqual(self.select(ready, baseline_relief_due=True), BASELINE.key)
        self.assertEqual(self.select(ready, streak=1), FAST.key)
        self.assertEqual(self.select(ready, streak=2), unrelated.key)
        non_aero = Job("other", "flow5")
        self.assertEqual(self.select((FAST, non_aero), baseline=non_aero, streak=2), FAST.key)

    def test_exposes_rule_for_each_choice(self):
        ready = (CRUISE, BASELINE)
        baseline = {"baseline_key": BASELINE.key, "baseline_relief_due": False, "now_s": 60,
                    "running": (), "finished": frozenset(), "promoted_streak": 0, "mode": "joint"}
        grid = Job("grid", "grid")
        opening = Job("opening", "vsm", priority=4)
        cases = (
            ((), {}, None, "no_fitting_ready_job"),
            (ready, {"baseline_relief_due": True}, BASELINE.key, "historical_relief"),
            (ready, {"running": (opening,)}, BASELINE.key, "protected_work"),
            (ready, {"running": (FAST,)}, BASELINE.key, "running_target"),
            (ready, {"now_s": 39}, BASELINE.key, "no_wait_qualified_target"),
            (ready, {"baseline_key": CRUISE.key}, CRUISE.key, "baseline_already_target"),
            ((grid, *ready), {}, grid.key, "grid_relief"),
            (ready, {"promoted_streak": 2}, BASELINE.key, "unrelated_relief"),
            (ready, {}, CRUISE.key, "target_override"),
        )
        for jobs, changes, key, reason in cases:
            with self.subTest(reason=reason):
                args = baseline | changes
                self.assertEqual(decide(jobs, **args), (key, reason))
                self.assertEqual(choose(jobs, **args), key)


if __name__ == "__main__":
    unittest.main()
