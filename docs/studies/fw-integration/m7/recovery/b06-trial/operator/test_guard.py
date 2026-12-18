"""Synthetic controls for the trial guard. No transient unit or workload is launched."""

from io import StringIO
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


class KnownExitControls(TestCase):
    def scope(self, *, state=(333, 20, "Z"), target_fd_pid=30, target_ready=True, still_listed=False, foreign=False):
        scope = guard.Scope.__new__(guard.Scope)
        group = scope.group = "/bound"
        scope.filter_count = 1
        scope.pending = set()
        scope.seen = {(10, 111), (20, 222), (30, 333)}
        scope.owned_parents = {(10, 111): None, (20, 222): (10, 111), (30, 333): (20, 222)}
        scope.retired = []
        scope.stock = SimpleNamespace(member_group=lambda pid: "/elsewhere" if foreign and pid == 30 else group,
                                      locked_threads=MagicMock(return_value={}))
        for pid, ticks in sorted(scope.seen):
            process = MagicMock(pid=pid, ticks=ticks)
            process.exited.return_value = target_ready if pid == 30 else False
            process.matches.return_value = True
            process.fd_pid.return_value = target_fd_pid if pid == 30 else pid
            if not hasattr(scope, "known"):
                scope.known = {}
            scope.known[pid] = process
        scope.read_members = MagicMock(side_effect=[{10, 20, 30}, {10, 20, 30} if still_listed else {10, 20}])
        return scope, {10: (111, 1, "S"), 20: (222, 10, "S"), 30: state}

    def sample(self, scope, states):
        with patch.object(guard.os, "getpid", return_value=10), patch.object(guard, "identity", side_effect=states.get):
            return scope.process_rows()

    def test_known_zombie_drops_from_second_census_and_retires_original_handle_once(self):
        scope, states = self.scope()
        process = scope.known[30]
        rows, first, second, pending, departed, exits = self.sample(scope, states)
        self.assertEqual(set(rows), {10, 20})
        self.assertIn(30, first)
        self.assertNotIn(30, second)
        self.assertEqual(pending, [])
        self.assertEqual(departed, [])
        self.assertEqual(exits, [dict(pid=30, start_ticks=333, parent_pid=20, parent_start_ticks=222,
            recorded_fd_pid=30, proof="group-pidfd-exited", proof_before_census="group-pidfd-exited",
            fd_pid_before_census=30, listed_before=True, listed_after=False)])
        self.assertEqual(scope.retired, [[30, 333]])
        process.close.assert_called_once()
        self.assertNotIn(30, scope.known)
        self.assertEqual(scope.owned_parents[(30, 333)], (20, 222))

    def test_old_live_stat_is_refreshed_after_whole_group_pidfd_becomes_ready(self):
        scope, states = self.scope()
        child = iter([(333, 20, "R"), *([(333, 20, "Z")] * 4)])
        with patch.object(guard.os, "getpid", return_value=10), patch.object(
            guard, "identity", side_effect=lambda pid: next(child) if pid == 30 else states[pid]
        ):
            exits = scope.process_rows()[-1]
        self.assertEqual(exits[0]["proof"], "group-pidfd-exited")

    def test_known_reaped_fd_needs_absence_and_no_continuing_numeric_member(self):
        scope, states = self.scope(state=None, target_fd_pid=-1)
        self.assertEqual(self.sample(scope, states)[-1][0]["proof"], "absent-after-group-pidfd-exit")
        scope, states = self.scope(state=None, target_fd_pid=-1, still_listed=True)
        with self.assertRaisesRegex(ValueError, "still listed in second scope census"):
            self.sample(scope, states)

    def test_visible_retirement_rejects_reuse_reparenting_changed_scope_and_unlinked_fd(self):
        cases = (({"state": (444, 20, "Z")}, "PID or parent was already observed to change"),
                 ({"state": (333, 10, "Z")}, "PID or parent was already observed to change"),
                 ({"foreign": True}, "changed scope"), ({"target_fd_pid": -1}, "changed pidfd, parent"),
                 ({"still_listed": True}, "still listed in second"), ({"target_ready": False}, "unready whole-process pidfd"))
        for fields, message in cases:
            with self.subTest(fields=fields):
                scope, states = self.scope(**fields)
                with self.assertRaisesRegex(ValueError, message):
                    self.sample(scope, states)
                self.assertEqual(scope.retired, [])
                scope.known[30].close.assert_not_called()

    def test_unbound_zombie_or_unvalidated_handle_still_holds(self):
        scope, states = self.scope()
        del scope.known[30]
        with self.assertRaisesRegex(ValueError, "Unexpected unbound zombie"):
            self.sample(scope, states)
        scope, states = self.scope()
        del scope.owned_parents[(30, 333)]
        with self.assertRaisesRegex(ValueError, "Unproved owned whole-process exit"):
            self.sample(scope, states)

    def test_pidfd_replacement_during_observation_is_rejected(self):
        scope, states = self.scope()
        scope.known[30].fd_pid.side_effect = [30, -1]
        with self.assertRaisesRegex(ValueError, "changed scope, lineage, generation or exit state"):
            self.sample(scope, states)

    def test_invalid_poll_does_not_prove_exit(self):
        process = guard.Process.__new__(guard.Process)
        process.fd = 42
        process.pid = 30
        watcher = MagicMock()
        watcher.poll.return_value = [(42, 32)]
        simulator = SimpleNamespace(poll=lambda: watcher, POLLIN=1, POLLERR=8, POLLNVAL=32)
        with patch.object(guard, "select", simulator), self.assertRaisesRegex(ValueError, "pidfd state"):
            process.exited()

    def test_nonzero_adopted_wait_is_recorded_and_holds(self):
        stream = StringIO()
        with (patch.object(guard.os, "WNOHANG", 1, create=True),
              patch.object(guard.os, "waitpid", side_effect=[(30, 0), (31, 256), ChildProcessError()])):
            self.assertEqual(guard.record_adopted_waits(stream, None),
                             ("Adopted process 31 did not wait cleanly (exit 1)", True))
        self.assertIn('"returncode": 1', stream.getvalue())
        self.assertIn('"event": "held"', stream.getvalue())
        with (patch.object(guard.os, "WNOHANG", 1, create=True),
              patch.object(guard.os, "waitpid", return_value=(0, 0))):
            self.assertEqual(guard.record_adopted_waits(stream, None), (None, False))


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
