"""Check the startup gate using synthetic resource rows and process handles."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import launch_pilot as launch


class GateTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "samples.jsonl"
        self.root = dict(pid=111, start_ticks=1234)
        self.header = dict(record="header", schema=launch.SCHEMA, budget_mib=12288, roots=[self.root],
                           observer_affinity_cpus=[19], monotonic_origin_ns=1)
        self.sample = dict(record="sample", started_monotonic_ns=2, finished_monotonic_ns=3,
                           observer_in_sampled_tree=False, roots=[self.root | {"state": "present"}],
                           complete_sample=True, scan_complete=True, host={"available_mib": 14000},
                           processes=[self.root | dict(relation="root", identity_verified=True,
                                                     affinity_cpu_ranges=[[0, 7]])])

    def retain(self, *rows):
        self.path.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in rows))

    def test_first_complete_matching_sample_releases(self):
        self.assertTrue(launch.initial_sample([self.header, self.sample], 111, 19))
        for field in ("complete_sample", "scan_complete"):
            self.assertFalse(launch.initial_sample([self.header, self.sample | {field: False}], 111, 19))
        candidate = deepcopy(self.sample)
        candidate["processes"][0]["affinity_cpu_ranges"] = [[19, 19]]
        self.assertFalse(launch.initial_sample([self.header, candidate], 111, 19))

    def test_wrong_binding_clock_and_early_terminal_abort(self):
        with self.assertRaisesRegex(ValueError, "schema, root, budget or affinity"):
            launch.initial_sample([self.header, self.sample], 222, 19)
        with self.assertRaisesRegex(ValueError, "sample clock"):
            launch.initial_sample([self.header, self.sample | {"started_monotonic_ns": 0}], 111, 19)
        with self.assertRaisesRegex(ValueError, "ended before"):
            launch.initial_sample([self.header, {"record": "end"}], 111, 19)

    def test_observer_exit_after_sample_is_still_an_abort(self):
        self.retain(self.header, self.sample)
        pilot = SimpleNamespace(pid=111, poll=Mock(return_value=None))
        observer = SimpleNamespace(poll=Mock(side_effect=[None, 1]))
        with self.assertRaisesRegex(ValueError, "observer exited before release"):
            launch.await_sample(pilot, observer, self.path, 19)

    def test_partial_line_cannot_release_and_eventually_times_out(self):
        self.retain(self.header)
        with self.path.open("ab") as stream:
            stream.write(json.dumps(self.sample).encode())
        pilot = SimpleNamespace(pid=111, poll=Mock(return_value=None))
        observer = SimpleNamespace(poll=Mock(return_value=None))
        times = iter([0., 1., 2.])
        with self.assertRaisesRegex(ValueError, "No validated initial resource sample"):
            launch.await_sample(pilot, observer, self.path, 19, timeout=2, clock=lambda: next(times), pause=Mock())

    def test_emergency_candidates_exclude_root_and_unverified_processes(self):
        candidates = [dict(pid=222, start_ticks=1, identity_verified=True, relation="descendant"),
                      dict(pid=444, start_ticks=2, identity_verified=False, relation="descendant")]
        self.retain(self.header, self.sample | {"processes": self.sample["processes"] + candidates})
        self.assertEqual(launch.tracked_descendants(self.path, 111), {(222, 1)})
        with self.assertRaisesRegex(ValueError, "unrelated resource stream"):
            launch.tracked_descendants(self.path, 201)
        with self.assertRaisesRegex(ValueError, "did not confirm"):
            launch.observed_cleanup(self.path)
        self.retain(self.header, self.sample, dict(record="end", state="tracked_processes_absent"))
        launch.observed_cleanup(self.path)


if __name__ == "__main__":
    unittest.main()
