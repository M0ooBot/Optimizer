"""Synthetic controls for the trial guard. No transient unit or workload is launched."""

from pathlib import Path
import signal
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

import guard


class ResourceControls(TestCase):
    def test_exact_floors_and_independent_regressions(self):
        row = dict(ext4_available_bytes=guard.SPACE, ext4_available_inodes=guard.INODES,
                   backing_available_bytes=guard.SPACE, host_available_bytes=1025 * guard.MIB,
                   unused_claim_bytes=guard.MIB, memory_full_avg10=0.5)
        guard.validate_capacity(row)
        for name, bad in (("ext4_available_bytes", guard.SPACE - 1), ("ext4_available_inodes", guard.INODES - 1),
                          ("backing_available_bytes", guard.SPACE - 1), ("host_available_bytes", 1025 * guard.MIB - 1),
                          ("memory_full_avg10", 0.5001)):
            with self.subTest(name=name), self.assertRaises(ValueError):
                guard.validate_capacity(row | {name: bad})

    def test_stock_sources_match_reviewed_pins(self):
        self.assertEqual(guard.stock_module().MEMORY, guard.MEMORY)

    def test_explicit_build_quota_and_default_trial_quota_must_match_leaf(self):
        with TemporaryDirectory() as temporary:
            leaf = Path(temporary)
            (leaf / "cgroup.subtree_control").write_text("")
            stock = SimpleNamespace(cpu_bandwidth=MagicMock(return_value=[{"ancestor": "reviewed"}]))
            cpu = leaf / "cpu.max"
            cpu.write_text("100000 100000\n")
            self.assertEqual(guard.quota_chain(stock, leaf, 1)[-1]["cpu_max"],
                             {"quota_us": 100000, "period_us": 100000})
            stock.cpu_bandwidth.assert_called_once_with(leaf.parent)
            with self.assertRaisesRegex(ValueError, "800%"):
                guard.quota_chain(stock, leaf, 8)
            cpu.write_text("800000 100000\n")
            guard.quota_chain(stock, leaf, 8)
            with self.assertRaisesRegex(ValueError, "100%"):
                guard.quota_chain(stock, leaf, 1)
            cpu.write_text("max 100000\n")
            with self.assertRaises(ValueError):
                guard.quota_chain(stock, leaf, 1)


class CancellationControls(TestCase):
    def test_only_the_original_live_pidfd_can_be_signalled(self):
        child = MagicMock(pid=700, fd=9)
        child.exited.return_value = False
        child.matches.return_value = True
        stock = SimpleNamespace(member_group=MagicMock(return_value="/owned"))
        with patch.object(guard.signal, "pidfd_send_signal", create=True) as send:
            self.assertTrue(guard.signal_original(child, "/owned", stock))
            send.assert_called_once_with(9, signal.SIGINT)

    def test_migrated_original_is_not_signalled(self):
        child = MagicMock(pid=700, fd=9)
        child.exited.return_value = False
        child.matches.return_value = True
        stock = SimpleNamespace(member_group=MagicMock(return_value="/different"))
        with patch.object(guard.signal, "pidfd_send_signal", create=True) as send, self.assertRaises(ValueError):
            guard.signal_original(child, "/owned", stock)
        send.assert_not_called()


class ClosureControls(TestCase):
    def test_wrong_wait_or_survivor_blocks_closure(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            boot = root / "boot"
            boot.write_text("synthetic-boot\n")
            observations = b'{"event":"original_wait"}\n'
            (root / "observations.jsonl").write_bytes(observations)
            guard.record(root / "terminal.json", dict(boot_id="synthetic-boot", holder_pid=100, holder_start_ticks=3,
                         hold=None, original_wait=0, cgroup="/unit", process_generations=[[111, 4]],
                         observations_sha256=guard.sha256(observations).hexdigest()))
            args = SimpleNamespace(common=root, owner="example", output=root, unit_wait=7)
            with patch.object(guard, "BOOT", boot), patch.object(guard, "CGROUP", root), patch.object(guard, "Holder"):
                with self.assertRaisesRegex(ValueError, "systemd-run wait"):
                    guard.verify_closure(args)
                args.unit_wait = 0
                with patch.object(guard, "identity", return_value=(4, 100, "R")), self.assertRaisesRegex(ValueError, "exists"):
                    guard.verify_closure(args)
                with patch.object(guard, "identity", return_value=(8, 50, "R")):
                    guard.verify_closure(args)
            self.assertTrue((root / "closure.json").is_file())
