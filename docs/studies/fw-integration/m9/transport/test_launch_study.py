"""Verify the split launch entry points without starting a service."""

from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import DEVNULL, Popen
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import launch_pilot
import launch_study


INERT_CONTROLLER = """
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from launch_pilot import launch_gate
with launch_gate(int(sys.argv[2])) as check:
    check()
    Path(sys.argv[3]).write_text('inert request')
"""

INERT_OBSERVER = """
import json, os, sys, time
root_pid, cpu = map(int, sys.argv[1:3])
root = {'pid': root_pid, 'start_ticks': 1}
start = time.monotonic_ns()
with open(sys.argv[3], 'x', encoding='utf-8') as stream:
    def append(row):
        stream.write(json.dumps(row) + '\\n')
        stream.flush()
    append(dict(record='header', schema='fw-m9-resource-sample-v1', budget_mib=12288,
                roots=[root], monotonic_origin_ns=start, observer_affinity_cpus=[cpu]))
    if sys.argv[4] == 'fail':
        append(dict(record='end', state='observer_stopped'))
        sys.exit(1)
    append(dict(record='sample', started_monotonic_ns=start, finished_monotonic_ns=time.monotonic_ns(),
                observer_in_sampled_tree=False, roots=[root | {'state': 'present'}],
                complete_sample=True, scan_complete=True, host={'available_mib': 14000},
                processes=[root | dict(relation='root', identity_verified=True, affinity_cpu_ranges=[[0, 7]])]))
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(root_pid, 0)
        except ProcessLookupError:
            append(dict(record='end', state='tracked_processes_absent'))
            sys.exit(0)
        time.sleep(.05)
    sys.exit(2)
"""


class StudyLauncherTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()

    def arguments(self, mode):
        plan = self.root / "plan.json"
        contents = json.dumps({"study_mode": mode}).encode()
        plan.write_bytes(contents)
        return SimpleNamespace(plan=plan, output=self.root / "output", expected_plan_sha256=sha256(contents).hexdigest(),
                               mode=mode, study_root=None if mode == "ordinary" else self.root / "study",
                               samples=self.root / "samples.jsonl", observer_cpu=19, disk_tmp=self.root)

    def test_each_single_mode_routes_only_to_the_guarded_study_controller(self):
        for mode in launch_study.MODES:
            with self.subTest(mode=mode), patch.object(launch_study, "supervise") as supervise:
                args = self.arguments(mode)
                launch_study.launch(args)
                command = ["--mode", mode, "--plan", str(args.plan), "--plan-sha256", args.expected_plan_sha256,
                           "--output", str(args.output)]
                if args.study_root is not None:
                    command += ["--study-root", str(args.study_root)]
                supervise.assert_called_once_with(args, launch_study.HERE.parent / "study" / "api_driver.py",
                                                  command, "--study-gate-fd", controller_grace_s=75)

    def test_mismatched_mode_plan_digest_or_root_never_starts_supervisor(self):
        with patch.object(launch_study, "supervise") as supervise:
            args = self.arguments("publication-full")
            args.mode = "publication-sink"
            with self.assertRaisesRegex(ValueError, "digest or mode"):
                launch_study.launch(args)
            args = self.arguments("ordinary")
            args.expected_plan_sha256 = "0" * 64
            with self.assertRaisesRegex(ValueError, "digest or mode"):
                launch_study.launch(args)
            args = self.arguments("publication-full")
            args.study_root = None
            with self.assertRaisesRegex(ValueError, "marked study root"):
                launch_study.launch(args)
            supervise.assert_not_called()

    def test_pilot_preserves_its_original_controller_and_stock_entrypoint(self):
        args = self.arguments("ordinary")
        with patch.object(launch_pilot, "supervise") as supervise:
            launch_pilot.launch(args)
        supervise.assert_called_once_with(args, launch_pilot.HERE / "persistent_mcp.py",
            ["--pilot", str(args.plan), str(args.output), "--expected-plan-sha256", args.expected_plan_sha256],
            "--pilot-gate-fd")

    @unittest.skipUnless(sys.platform == "linux" and hasattr(os, "pidfd_open"), "Needs Linux descriptor passing")
    def test_study_supervisor_transfers_real_observer_pidfd_only_after_valid_sample(self):
        args = self.arguments("publication-sink")
        for failure in (False, True):
            with self.subTest(failure=failure):
                args.samples = self.root / f"stock-{failure}.jsonl"
                mark = self.root / f"released-{failure}"

                def inert_process(argv, **kwargs):
                    if argv[6].endswith("api_driver.py"):
                        self.assertEqual(argv[:3], ["taskset", "-c", "0-7"])
                        self.assertEqual(argv[-2], "--study-gate-fd")
                        script = [INERT_CONTROLLER, str(launch_pilot.HERE), argv[-1], str(mark)]
                    else:
                        self.assertEqual(argv[:3], ["taskset", "-c", str(args.observer_cpu)])
                        self.assertTrue(argv[6].endswith("sample.py"))
                        root = argv[argv.index("--root") + 1]
                        script = [INERT_OBSERVER, root, str(args.observer_cpu), str(args.samples),
                                  "fail" if failure else "success"]
                    return Popen([sys.executable, "-I", "-B", "-c", *script], stderr=DEVNULL, **kwargs)

                with patch.object(launch_pilot, "Popen", side_effect=inert_process):
                    if failure:
                        with self.assertRaisesRegex(ValueError, "observer.*(exited|ended)"):
                            launch_study.launch(args)
                        self.assertFalse(mark.exists())
                    else:
                        launch_study.launch(args)
                        self.assertEqual(mark.read_text(), "inert request")


if __name__ == "__main__":
    unittest.main()
