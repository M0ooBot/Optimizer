"""Check immutable replay decisions, archived calibration, work and gates."""

from dataclasses import FrozenInstanceError
from functools import partial
import unittest

from policy import decide
from replay import ARMS, JobView, Work, build, estimates, simulate


def job(key, phase, priority, cost, *, mode="off", memory=3, parents=(), children=(), local=False):
    return Work(key, phase, mode, priority, 0 if local else memory, parents, children, False,
                False, "reused" if local else "dispatched", 0 if local else 1, cost, local)


class ReplayTests(unittest.TestCase):
    def test_alias_only_charges_coordinator_and_releases_its_dependant(self):
        work = {
            "a": job("a", "cruise", 0, 2),
            "b": job("b", "grid", 2, .25, parents=("a",), local=True),
            "c": job("c", "grid", 3, 3, parents=("b",)),
            "d": job("d", "fast", 6, 3),
        }
        out = simulate(work, 2, dict.fromkeys(work, 99), budget=6)
        self.assertEqual(out["work"], dict(aliases=1, pool_jobs=3, native_attempts=3, fixed_pool_slot_s=8))
        self.assertEqual(out["trace"]["b"], dict(ready_s=2, dispatch_s=2, finish_s=2.25))
        self.assertEqual(out["trace"]["c"], dict(ready_s=2.25, dispatch_s=2.25, finish_s=5.25))
        self.assertEqual(out["resources"], dict(peak_reserved_mib=6, peak_workers=2))

    def test_fitter_ready_work_bypasses_reservation_and_policy_cannot_force_it(self):
        work = {"a": job("a", "cruise", 0, 2, memory=6), "b": job("b", "launch", 1, 3, memory=6),
                "c": job("c", "flow5", 20, 1, memory=2)}
        view_samples = []

        def inspect(ready, **options):
            view_samples.append((ready, options))
            return options["baseline_key"], "synthetic"

        out = simulate(work, 3, dict.fromkeys(work, 100), inspect, budget=8)
        self.assertEqual([d["job"] for d in out["dispatch_decisions"]], ["a", "c", "b"])
        self.assertEqual([j.key for j in view_samples[1][0]], ["c"])
        self.assertEqual(view_samples[1][0][0].duration_s, 100)
        self.assertIsInstance(view_samples[1][0][0], JobView)
        with self.assertRaises(FrozenInstanceError):
            view_samples[1][0][0].duration_s = 1
        with self.assertRaisesRegex(ValueError, "fitting ready job"):
            simulate(work, 3, dict.fromkeys(work, 100), lambda _, **__: ("never-ready", "synthetic"), budget=8)

    def test_policy_estimates_use_other_samples_and_sparse_phase_fallback(self):
        held_out = dict(label="withheld", jobs={"a": job("a", "cruise", 0, 1e7),
                                                  "b": job("b", "cruise", 12, 8e7, mode="full"),
                                                  "c": job("c", "vsm", 2, 4e7)})
        a = dict(label="a", jobs={"x": job("x", "cruise", 12, 9), "s": job("s", "launch", 4, 100)})
        b = dict(label="b", jobs={"y": job("y", "cruise", 12, 11)})
        self.assertEqual(estimates([held_out, a, b], held_out), {"a": 10., "b": 10., "c": 11})

    def test_baseline_oldest_relief_is_exposed(self):
        work = {f"a{i}": job(f"a{i}", "cruise", 12, 3) for i in range(4)}
        work["other"] = job("other", "fast", 12, 2)
        out = simulate(work, 1, dict.fromkeys(work, 10))
        self.assertEqual([item["job"] for item in out["dispatch_decisions"]], ["a0", "a1", "a2", "other", "a3"])
        self.assertEqual([item["job"] for item in out["dispatch_decisions"] if item["baseline_relief_due"]], ["other"])


class PublicReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = build({mode: partial(decide, mode=mode) for mode in ARMS})

    def test_complete_frozen_matrix_keeps_work_and_protections(self):
        for count, run in self.report["worker_scenarios"].items():
            self.assertEqual(run["conditional"], count == "6")
            self.assertEqual(len(run["rounds"]), 4)
            self.assertEqual(run["selection"]["decision"], "retain-baseline")
            for sample in run["rounds"]:
                baseline = sample["arms"]["baseline"]
                self.assertEqual(set(sample["arms"]), {"baseline", *ARMS})
                for name, trial in sample["arms"].items():
                    with self.subTest(workers=count, sample=sample["label"], arm=name):
                        self.assertEqual(trial["work"], baseline["work"])
                        self.assertEqual((trial["work"]["pool_jobs"], trial["work"]["native_attempts"],
                                          trial["work"]["aliases"]), (149, 106, 1))
                        self.assertEqual(trial["trace"].keys(), sample["jobs"].keys())
                        self.assertTrue(all(not keys for keys in trial["protections"].values()))
                        self.assertLessEqual(trial["resources"]["peak_reserved_mib"], 12288)
                        self.assertLessEqual(trial["resources"]["peak_workers"], int(count))
                if count == "5":
                    self.assertLess(max(map(abs, baseline["residual_vs_measured_five_s"].values())), .1)
                self.assertEqual(sample["arms"]["cruise-only"]["metrics"], baseline["metrics"])
        self.assertEqual(self.report["new_solver_calls"], 0)


if __name__ == "__main__":
    unittest.main()
