"""Synthetic WSL checks for storage replay admission and cleanup."""

import json
import os
from pathlib import Path
import pty
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import operate


class GuardTests(unittest.TestCase):
    def test_binding_matches_live_holder_and_rejects_changed_identity(self):
        tool = Path(__file__).resolve().parents[5] / "tools/fw_m7_reserve.py"
        with TemporaryDirectory() as root:
            common = Path(root).resolve()
            master, slave = pty.openpty()
            with subprocess.Popen([sys.executable, "-I", "-B", str(tool), str(common), "synthetic"],
                                  stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as holder:
                os.close(slave)
                try:
                    marker = json.loads(holder.stdout.readline())
                    self.assertEqual(marker["state"], "reserved")
                    binding = operate.live_holder(common, "synthetic", holder.pid, marker["start_utc"])
                    operate.verify_holder(common, binding)
                    with self.assertRaisesRegex(ValueError, "identity changed"):
                        operate.verify_holder(common, binding | {"start_ticks": binding["start_ticks"] + 1})
                finally:
                    os.write(master, b"release\n")
                    holder.wait(timeout=5)
                    os.close(master)
            self.assertFalse((common / "fw-solver-native.lock").exists())

    def test_scratch_requires_exact_regular_marker(self):
        with TemporaryDirectory() as root:
            scratch = Path(root)
            sentinel = scratch / operate.SCRATCH_SENTINEL
            with self.assertRaisesRegex(ValueError, "scratch marker"):
                operate.check_scratch(scratch)
            sentinel.write_bytes(operate.SCRATCH_TOKEN)
            operate.check_scratch(scratch)
            sentinel.write_bytes(operate.SCRATCH_TOKEN + b" ")
            with self.assertRaisesRegex(ValueError, "scratch marker"):
                operate.check_scratch(scratch)

    def test_replay_requires_payload_room_on_each_volume(self):
        free = operate.DISK_FLOOR + operate.REPLAY_SPACE
        with patch.object(operate.os, "sched_getaffinity", return_value=operate.CPUS), \
                patch.object(operate, "available_memory", return_value=12288 * operate.MIB), \
                patch.object(operate.shutil, "disk_usage") as usage:
            usage.return_value.free = free
            operate.check_resources([Path("guest"), Path("backing"), Path("public")], 12288, operate.REPLAY_SPACE)
            self.assertEqual(usage.call_count, 3)
            usage.return_value.free = free - 1
            with self.assertRaisesRegex(ValueError, "reserve"):
                operate.check_resources([Path("public")], 12288, operate.REPLAY_SPACE)

    def test_cleanup_terminates_subprocess_group(self):
        with subprocess.Popen([sys.executable, "-I", "-B", "-c", "import signal; signal.pause()"],
                              start_new_session=True) as child:
            ticks = operate.process_stat(child.pid)["start_ticks"]
            operate.stop_group(child, ticks)
            self.assertEqual(child.returncode, -signal.SIGTERM)
            self.assertFalse(operate.group_exists(child.pid))

    def test_block_orders_gate_and_verified_input_before_independent_arms(self):
        with TemporaryDirectory() as root:
            base = Path(root)
            old, prepare, scratch, backing, logs = (base / name for name in ("old", "prep", "new", "backing", "logs"))
            for path in (old, prepare, scratch, backing, logs):
                path.mkdir()
            source = old / operate.DESTINATION / "wing" / "runs" / "run"
            calls = []

            def launch(label, tail, expected, *, native=False):
                calls.append((label, tail, native))
                return {"status": expected, "method": label}

            self.assertEqual(operate.dispatch_block(source, old, prepare, scratch, backing, logs, launch), 0)
            self.assertEqual([label for label, _, _ in calls], ["gate", "prepare", *operate.METHODS])
            self.assertTrue(calls[0][2])
            self.assertFalse(calls[1][2])
            for method, tail, native in calls[2:]:
                self.assertTrue(native)
                self.assertEqual(tail[tail.index("--source") + 1], str(prepare / "block-input" / "wing" / "runs" / "run"))
                self.assertEqual(tail[tail.index("--prepare-root") + 1], str(prepare / method))
                self.assertEqual(tail[tail.index("--scratch-root") + 1], str(scratch / method))

    def test_gate_and_prior_seal_faults_dispatch_no_methods(self):
        for failure in ("gate", "prepare"):
            with self.subTest(failure=failure), TemporaryDirectory() as root:
                base = Path(root)
                scratch = base / "new"
                scratch.mkdir()
                calls = []

                def launch(label, _tail, expected, **_options):
                    calls.append(label)
                    return {"status": "failed" if label == failure else expected}

                with self.assertRaises(ValueError):
                    operate.dispatch_block(base / "old" / "wing" / "runs" / "run", base / "old", base / "prep",
                                           scratch, base / "backing", base / "logs", launch)
                self.assertEqual(calls, ["gate"] if failure == "gate" else ["gate", "prepare"])

    def test_ambiguous_windows_outcome_blocks_dispatch(self):
        with TemporaryDirectory() as root:
            logs = Path(root)
            (logs / "stdout.json").write_text(json.dumps({
                "schema": "fw-m9-public-storage-variants-v1", "attempt": "b19-warm-1-d",
                "status": "failed", "operator_reconciliation_required": True,
            }))
            with self.assertRaisesRegex(ValueError, "reconcile before releasing"):
                operate.child_report(logs, "verified_offline", 1)


if __name__ == "__main__":
    unittest.main()
