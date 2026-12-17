"""Synthetic observer checks with no systemd, real cgroup, or live process queries."""

from copy import deepcopy
from contextlib import ExitStack, redirect_stdout
import errno
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import observer


PIN = "a" * 64
UNIT = "fw-m7-stock-" + "a" * 32 + ".service"


class ObserverControls(TestCase):
    def test_only_exact_transient_unit_with_individual_main_pid_policy(self):
        props = {"Id": UNIT, "InvocationID": PIN[:32], "ControlGroup": "/user.slice/" + UNIT, "MainPID": "99",
                 "Delegate": "no", "KillMode": "process", "ActiveState": "active", "Transient": "yes", "Restart": "no"}

        def text(value):
            return "".join(f"{name}={item}\n" for name, item in value.items())

        with patch.object(observer.subprocess, "check_output", return_value=text(props)) as query:
            self.assertEqual(observer.unit_state(UNIT), props)
            self.assertEqual(query.call_args.args[0][-2:], ("--", UNIT))
            for key, wrong in (("KillMode", "control-group"), ("Transient", "no"), ("Delegate", "yes"), ("Restart", "always")):
                query.return_value = text(props | {key: wrong})
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "transient service policy"):
                    observer.unit_state(UNIT)

    def test_inactive_unit_requires_zero_main_pid(self):
        props = {"Id": UNIT, "InvocationID": PIN[:32], "ControlGroup": "", "MainPID": "0",
                 "Delegate": "no", "KillMode": "process", "ActiveState": "inactive", "Transient": "yes", "Restart": "no"}
        with patch.object(observer.subprocess, "check_output") as query:
            query.return_value = "".join(f"{name}={item}\n" for name, item in props.items())
            with self.assertRaises(observer.InactiveUnit):
                observer.unit_state(UNIT)
            props["MainPID"] = "99"
            query.return_value = "".join(f"{name}={item}\n" for name, item in props.items())
            with self.assertRaises(observer.stock.SupervisorError) as caught:
                observer.unit_state(UNIT)
            self.assertNotIsInstance(caught.exception, observer.InactiveUnit)

    def test_observer_kernel_identity_affinity_and_ceiling(self):
        with TemporaryDirectory() as directory:
            scope = Path(directory)
            (scope / "memory.max").write_text(str(observer.stock.MEMORY))
            (scope / "memory.swap.max").write_text("0")
            (scope / "cpuset.cpus.effective").write_text("0-7")
            info = scope.stat()
            observer.scope_limits(scope, info.st_dev, info.st_ino)
            with self.assertRaisesRegex(ValueError, "cgroup identity"):
                observer.scope_limits(scope, info.st_dev, info.st_ino + 1)
            (scope / "memory.swap.max").write_text("4096")
            with self.assertRaisesRegex(ValueError, "memory limits changed"):
                observer.scope_limits(scope, info.st_dev, info.st_ino)

    def test_independent_membership_detects_unknown_and_escape(self):
        known = {(101, 77), (102, 78)}
        binding = {"group": "/job", "supervisor": {"pid": 101, "start_ticks": 77}}
        rows = {101: {"ppid": 1, "start_ticks": 77}, 103: {"ppid": 1, "start_ticks": 79}}
        with (patch.object(observer, "read_members", return_value={101, 103}),
              patch.object(observer, "record_member", side_effect=lambda pid, _: rows[pid]),
              patch.object(observer.stock, "identity_live", return_value=True),
              patch.object(observer.stock, "member_group", return_value="/external")):
            unknown, moved, affinity, census = observer.watch_members(Path("/synthetic"), binding, known)
            self.assertEqual(unknown, [{"pid": 103, "start_ticks": 79}])
            self.assertEqual(moved, [{"pid": 102, "start_ticks": 78}])
            self.assertEqual(affinity, {})
            self.assertIsNone(census)

    def test_waiting_launcher_needs_exact_source_command_and_process_identity(self):
        with TemporaryDirectory() as directory:
            launcher = Path(directory) / "bootstrap.py"
            launcher.write_bytes(b"synthetic guarded bootstrap")
            binding = {"path": str(launcher), "sha256": observer.stock.preflight.checksum(launcher)}
            identity = {"pid": 101, "start_ticks": 77}
            command = [b"/usr/bin/python3", b"-I", b"-B", b"-S", os.fsencode(launcher), b"_waiting-bootstrap"]
            original_read = Path.read_bytes
            original_resolve = Path.resolve

            def read(path):
                if path == Path("/proc/101/cmdline"):
                    return b"\0".join(command) + b"\0"
                return original_read(path)

            def resolve(path, *args, **kwargs):
                if path in (Path("/proc/101/exe"), Path("/usr/bin/python3")):
                    return Path("/synthetic/python3")
                return original_resolve(path, *args, **kwargs)

            with (patch.object(Path, "read_bytes", read), patch.object(Path, "resolve", resolve),
                  patch.object(observer.stock, "identity_live", return_value=True) as live):
                observer.authenticated_waiting_launcher(identity, binding)
                command[-1] = b"_other-mode"
                with self.assertRaisesRegex(ValueError, "waiting|Waiting"):
                    observer.authenticated_waiting_launcher(identity, binding)
                command[-1] = b"_waiting-bootstrap"
                live.return_value = False
                with self.assertRaisesRegex(ValueError, "waiting|Waiting"):
                    observer.authenticated_waiting_launcher(identity, binding)
                with self.assertRaisesRegex(ValueError, "bytes changed"):
                    observer.authenticated_waiting_launcher(identity, binding | {"sha256": PIN})

    def test_thread_census_reconciles_zombie_leader_to_live_sibling(self):
        known, known_threads = {(101, 77), (103, 79)}, set()
        pending = observer.PendingMembers()
        binding = {"group": "/job", "supervisor": {"pid": 101, "start_ticks": 77},
                   "affinity_policy": observer.stock.TASKSET_POLICY, "supervisor_affinity_filters": 2}
        procs = {101: {"ppid": 1, "start_ticks": 77}, 103: {"ppid": 101, "start_ticks": 79}}
        threads = {101: {"tid": 101, "tgid": 101, "start_ticks": 77, "leader_start_ticks": 77},
                   104: {"tid": 104, "tgid": 103, "start_ticks": 80, "leader_start_ticks": 79}}
        with (patch.object(observer, "read_members", return_value={101}),
              patch.object(observer, "read_threads", return_value={101, 104}),
              patch.object(observer, "record_member", side_effect=lambda pid, _, _pending: procs[pid]),
              patch.object(observer, "record_thread", side_effect=lambda tid, _, _pending: threads[tid] |
                           {"cpu_affinity": observer.stock.CPUS, "seccomp_filters": 3})):
            unknown, escaped, seen, census = observer.watch_members(Path("/synthetic"), binding, known, known_threads, pending)
            self.assertEqual((unknown, escaped, set(seen)), ([], [], {"101", "103"}))
            self.assertEqual(census["observed_pids"], [101])
            self.assertEqual(census["retired_processes"], [])
            self.assertEqual({item["tid"] for item in census["members"]}, {101, 104})
            self.assertEqual(known_threads, {(101, 77), (104, 80)})
            self.assertEqual((pending.tids, pending.pids), (set(), set()))

    def test_fallback_census_retries_thread_churn_and_rejects_unidentified_survivors(self):
        root = {"pid": 101, "start_ticks": 77}
        binding = {"supervisor": root, "group": "/job", "affinity_policy": observer.stock.TASKSET_POLICY,
                   "supervisor_affinity_filters": 2}
        row = {"ppid": 1, "start_ticks": 77}

        def thread(tid, _):
            return {"tid": tid, "tgid": 101, "start_ticks": 77 if tid == 101 else 80, "leader_start_ticks": 77,
                    "cpu_affinity": observer.stock.CPUS, "seccomp_filters": 3}

        with (patch.object(observer, "read_members", return_value={101}),
              patch.object(observer, "read_threads", side_effect=[{101, 102}, {101, 103}, {101, 103}, {101, 103}]),
              patch.object(observer, "record_member", return_value=row),
              patch.object(observer, "record_thread", side_effect=lambda tid, b, _: thread(tid, b) if tid != 102 else None),
              patch.object(observer.stock, "live_process", return_value=None)):
            unknown, escaped, affinity, census = observer.watch_members(Path("/synthetic"), binding, {(101, 77)}, set())
            self.assertEqual((unknown, escaped, set(affinity)), ([], [], {"101"}))
            self.assertEqual(census["attempts"], 2)
            self.assertEqual(census["retired_tids"], [102])
        with (patch.object(observer, "read_members", return_value={101}),
              patch.object(observer, "read_threads", return_value={101, 103}),
              patch.object(observer, "record_member", return_value=row),
              patch.object(observer.stock, "live_process", return_value=None),
              patch.object(observer, "record_thread", side_effect=lambda tid, b, _: thread(tid, b) if tid == 101 else None)):
            with self.assertRaisesRegex(ValueError, "could not be reconciled"):
                observer.watch_members(Path("/synthetic"), binding, {(101, 77)}, set())

    def test_direct_tid_check_does_not_depend_on_the_leader_task_directory(self):
        import_status = "Tgid: 103\nNoNewPrivs: 1\nSeccomp: 2\nSeccomp_filters: 3\n"
        binding = {"group": "/job", "supervisor_affinity_filters": 2}
        with (patch.object(Path, "read_text", autospec=True, return_value=import_status) as read,
              patch.object(observer.stock, "live_process", side_effect=lambda pid: (79, "Z") if pid == 103 else (80, "S")),
              patch.object(observer.stock, "member_group", return_value="/job"),
              patch.object(observer.os, "sched_getaffinity", return_value=set(observer.stock.CPUS), create=True) as get):
            row = observer.record_thread(104, binding)
            self.assertEqual(row["tgid"], 103)
            self.assertEqual(row["leader_start_ticks"], 79)
            read.assert_called_once_with(Path("/proc/104/status"))
            get.assert_called_once_with(104)
            get.return_value = set(observer.stock.CPUS) | {8}
            with self.assertRaisesRegex(ValueError, "invalid affinity"):
                observer.record_thread(104, binding)

    def test_shutdown_waives_only_bound_leaf_disappearance_with_no_known_survivors(self):
        path = Path("/synthetic-retired-cgroup")
        binding = {"supervisor": {"pid": 101, "start_ticks": 77}, "affinity_policy": observer.stock.TASKSET_POLICY}
        def missing(file):
            return FileNotFoundError(errno.ENOENT, "synthetic missing read", str(file))
        with (patch.object(observer.stock, "identity_live", return_value=False) as alive,
              patch.object(observer, "watch_sample", side_effect=missing(path / "memory.current")) as sample):
            with self.assertRaises(observer.VerifiedShutdown):
                observer.supervised_watch(UNIT, path, binding, {}, {(101, 77)}, {(104, 80)})
            sample.side_effect = missing(Path("/proc/self/status"))
            with self.assertRaises(FileNotFoundError):
                observer.supervised_watch(UNIT, path, binding, {}, {(101, 77)}, {(104, 80)})
            sample.side_effect = missing(path / "memory.current")
            alive.side_effect = lambda record: record["pid"] == 104
            with self.assertRaises(FileNotFoundError):
                observer.supervised_watch(UNIT, path, binding, {}, {(101, 77)}, {(104, 80)})

    def test_census_holds_a_live_pid_observed_only_in_the_first_membership_read(self):
        path = Path("/synthetic")
        stock = observer.stock
        binding = {"supervisor": {"pid": 101, "start_ticks": 77}, "group": "/job",
                   "affinity_policy": stock.TASKSET_POLICY, "supervisor_affinity_filters": 2}
        thread = {"tid": 101, "start_ticks": 77, "tgid": 101, "leader_start_ticks": 77,
                  "cpu_affinity": stock.CPUS, "seccomp_filters": 2}
        for live_state in ("S", "Z", None):
            pending = observer.PendingMembers()
            with (patch.object(observer, "read_threads", return_value={101}),
                  patch.object(observer, "read_members", side_effect=[{101, 103}, {101}] * observer.CENSUS_ATTEMPTS),
                  patch.object(observer, "record_thread", return_value=thread),
                  patch.object(observer, "record_member", side_effect=lambda pid, _, _pending: {"start_ticks": 77, "ppid": 1}
                               if pid == 101 else None),
                  patch.object(stock, "live_process", side_effect=lambda pid: (80, live_state) if live_state and pid == 103 else None)):
                with self.subTest(live_state=live_state):
                    if live_state:
                        with self.assertRaisesRegex(ValueError, "could not be reconciled|could not be attributed|Unknown process"):
                            observer.thread_census(path, binding, set(), pending)
                        self.assertIn(103, pending.pids)
                        self.assertEqual(pending.failure["members"][0]["id"], 103)
                    else:
                        owners, _, census = observer.thread_census(path, binding, set(), pending)
                        self.assertEqual(set(owners), {101})
                        self.assertEqual(pending.pids, set())
                        self.assertEqual(census["retired_processes"], [{"pid": 103, "start_ticks": None, "proof": "absent"}])

    def test_whole_group_pidfd_requires_readiness_and_stable_zombie_generation(self):
        with (patch.object(observer.stock, "live_process", side_effect=[(80, "Z"), (80, "Z")]) as proc,
              patch.object(observer.os, "pidfd_open", return_value=9, create=True) as opened,
              patch.object(observer.os, "close") as closed,
              patch.object(observer.select, "poll") as poll):
            result = poll.return_value.poll
            result.return_value = [(9, observer.select.POLLIN)]
            self.assertTrue(observer.group_pidfd_exited(103, 80))
            opened.assert_called_once_with(103, 0)
            result.assert_called_once_with(0)
            closed.assert_called_once_with(9)
            for signals, last in (([], (80, "Z")), ([(9, observer.select.POLLIN)], (81, "Z")),
                                  ([(9, observer.select.POLLIN | observer.select.POLLERR)], (80, "Z"))):
                with self.subTest(signals=signals, last=last):
                    proc.side_effect = [(80, "Z"), last]
                    result.return_value = signals
                    self.assertFalse(observer.group_pidfd_exited(103, 80))
            pending = observer.PendingMembers()
            pending.identity("process", 103, 80, "Z")
            proc.side_effect = [(80, "Z"), (81, "Z")]
            result.return_value = [(9, observer.select.POLLIN)]
            with self.assertRaisesRegex(ValueError, "changed generation"):
                observer.group_pidfd_exited(103, 80, pending)

    def test_census_retires_bound_whole_group_but_never_zombie_state_alone(self):
        stock = observer.stock
        root = {"pid": 101, "start_ticks": 77}
        binding = {"supervisor": root, "group": "/job"}
        leader = {"tid": 101, "start_ticks": 77, "tgid": 101, "leader_start_ticks": 77,
                  "cpu_affinity": stock.CPUS, "seccomp_filters": 2}

        def member(pid, _group, pending):
            ticks, state = (77, "S") if pid == 101 else (80, "Z")
            pending.identity("process", pid, ticks, state)
            return {"start_ticks": ticks, "ppid": 101 if pid == 103 else 1}

        for ready in (True, False):
            with (patch.object(observer, "read_members", return_value={101, 103}),
                  patch.object(observer, "read_threads", return_value={101}),
                  patch.object(observer, "record_member", side_effect=member),
                  patch.object(observer, "record_thread", return_value=leader),
                  patch.object(stock, "live_process", side_effect=lambda pid: (80, "Z") if pid == 103 else None),
                  patch.object(stock, "member_group", return_value="/job"),
                  patch.object(observer, "group_pidfd_exited", return_value=ready)):
                pending = observer.PendingMembers()
                if ready:
                    _, _, census = observer.thread_census(Path("/synthetic"), binding, set(), pending)
                    self.assertEqual(census["schema"], observer.CENSUS_SCHEMA)
                    self.assertEqual(census["observed_pids"], [101])
                    self.assertEqual(census["process_sightings"], [101, 103])
                    self.assertEqual(census["retired_processes"],
                                     [{"pid": 103, "start_ticks": 80, "proof": "group-pidfd-exited"}])
                else:
                    with self.assertRaisesRegex(ValueError, "could not be reconciled"):
                        observer.thread_census(Path("/synthetic"), binding, set(), pending)
                    self.assertEqual(pending.failure["attempt"], observer.CENSUS_ATTEMPTS)
                    self.assertEqual(pending.failure["members"][0]["state"], "Z")

    def test_live_unknown_is_held_in_first_roster_even_if_final_roster_would_drop_it(self):
        stock = observer.stock
        binding = {"group": "/job", "supervisor": {"pid": 101, "start_ticks": 77}}
        pending = observer.PendingMembers()
        rows = {101: {"start_ticks": 77, "ppid": 1}, 103: {"start_ticks": 80, "ppid": 1}}
        with (patch.object(observer, "read_members", side_effect=[{101, 103}, {101}]) as reads,
              patch.object(observer, "read_threads", return_value={101}),
              patch.object(observer, "record_member", side_effect=lambda pid, *_: rows[pid]),
              patch.object(observer, "record_thread", return_value=None),
              patch.object(stock, "live_process", return_value=None)):
            with self.assertRaisesRegex(ValueError, "Unknown process"):
                observer.thread_census(Path("/synthetic"), binding, set(), pending)
        self.assertEqual(reads.call_count, 1)
        self.assertEqual(pending.failure["members"][0]["id"], 103)
        self.assertEqual(pending.failure["members"][0]["start_ticks"], 80)
        first_failure = pending.failure.copy()
        with patch.object(stock, "live_process", return_value=None):
            self.assertEqual(pending.unresolved(), {"unresolved_tids": [], "unresolved_pids": []})
        pending.diagnose("later reason")
        self.assertEqual(pending.failure, first_failure)

    def test_foreign_zombie_cannot_gain_admission_from_a_ready_group_pidfd(self):
        stock = observer.stock
        binding = {"group": "/job", "supervisor": {"pid": 101, "start_ticks": 77}}
        pending = observer.PendingMembers()

        def member(pid, _, tracking):
            ticks, state = (77, "S") if pid == 101 else (80, "Z")
            tracking.identity("process", pid, ticks, state)
            return {"start_ticks": ticks, "ppid": 1}

        with (patch.object(observer, "read_members", return_value={101, 103}),
              patch.object(observer, "read_threads", return_value={101}),
              patch.object(observer, "record_member", side_effect=member),
              patch.object(observer, "record_thread", return_value=None),
              patch.object(observer, "group_pidfd_exited", return_value=True) as ready):
            with self.assertRaisesRegex(ValueError, "Unknown process"):
                observer.thread_census(Path("/synthetic"), binding, set(), pending)
        ready.assert_not_called()
        self.assertEqual(pending.failure["members"][0]["state"], "Z")
        self.assertEqual(pending.failure["members"][0]["id"], 103)

    def test_thread_violation_latches_before_trailing_disappearance(self):
        stock = observer.stock
        binding = {"group": "/job", "supervisor_affinity_filters": 2}
        for scenario, reason in (("affinity", "invalid affinity"), ("scope", "left the bound scope"),
                                 ("filter", "invalid inherited filter"), ("owner", "changed ownership"),
                                 ("valid", None)):
            pending = observer.PendingMembers()
            pending.active_owners[(103, 80)] = (101, 77)
            tgid = 104 if scenario == "owner" else 101
            filters = 1 if scenario == "filter" else 2
            status = f"Tgid: {tgid}\nNoNewPrivs: 1\nSeccomp: 2\nSeccomp_filters: {filters}\n"
            samples = iter(((80, "S"), (80, "S"), None))
            with (self.subTest(scenario=scenario),
                  patch.object(Path, "read_text", return_value=status),
                  patch.object(stock, "live_process", side_effect=lambda pid: next(samples) if pid == 103 else (77, "S")),
                  patch.object(stock, "member_group", return_value="/foreign" if scenario == "scope" else "/job"),
                  patch.object(observer.os, "sched_getaffinity", return_value={0} if scenario == "affinity" else set(stock.CPUS),
                               create=True)):
                if reason is None:
                    self.assertIsNone(observer.record_thread(103, binding, pending))
                    self.assertIsNone(pending.failure)
                else:
                    with self.assertRaisesRegex(ValueError, reason):
                        observer.record_thread(103, binding, pending)
                    self.assertEqual(pending.failure["members"][0]["id"], 103)
                    self.assertEqual(pending.failure["members"][0]["start_ticks"], 80)

    def test_process_scope_violation_latches_before_trailing_disappearance(self):
        pending = observer.PendingMembers()
        stat = "103 (synthetic) S 101 " + "0 " * 17 + "80"
        missing = FileNotFoundError(errno.ENOENT, "simulated exit")
        with (patch.object(Path, "read_text", side_effect=[stat, missing]) as process_stat,
              patch.object(observer.stock, "member_group", return_value="/foreign")):
            with self.assertRaisesRegex(ValueError, "left the bound scope"):
                observer.record_member(103, "/job", pending)
        process_stat.assert_called_once()
        self.assertEqual(pending.failure["members"][0]["start_ticks"], 80)

    def test_retirement_holds_reuse_of_a_captured_generation(self):
        pending = observer.PendingMembers()
        pending.identity("process", 103, 80, "Z")
        pending.owned_processes.add((103, 80))
        with (patch.object(observer.stock, "live_process", return_value=(81, "Z")),
              patch.object(observer, "group_pidfd_exited") as exited):
            with self.assertRaisesRegex(ValueError, "changed generation"):
                observer.retirement(pending, "process", 103)
        exited.assert_not_called()

    def test_retirement_latches_an_escape_before_trailing_disappearance(self):
        pending = observer.PendingMembers()
        pending.identity("thread", 104, 80, "S")
        with (patch.object(observer.stock, "live_process", side_effect=[(80, "S"), None]) as proc,
              patch.object(observer.stock, "member_group", return_value="/foreign")):
            with self.assertRaisesRegex(ValueError, "left the bound scope"):
                observer.retirement(pending, "thread", 104, group="/job")
        proc.assert_called_once_with(104)
        self.assertEqual(pending.failure["members"][0]["start_ticks"], 80)
        self.assertEqual(pending.failure["members"][0]["id"], 104)

    def test_prior_retirements_match_previous_census_and_require_group_proof(self):
        stock = observer.stock
        binding = {"group": "/job", "supervisor": {"pid": 101, "start_ticks": 77}}
        rows = {101: {"ppid": 1, "start_ticks": 77}, 103: {"ppid": 101, "start_ticks": 80}}

        def thread(tid, *_):
            return {"tid": tid, "tgid": tid, "start_ticks": rows[tid]["start_ticks"],
                    "leader_start_ticks": rows[tid]["start_ticks"], "cpu_affinity": stock.CPUS, "seccomp_filters": 2}

        for group_exited in (True, False):
            pending, known, known_threads = observer.PendingMembers(), set(), set()
            with (patch.object(observer, "read_members", return_value={101, 103}) as pids,
                  patch.object(observer, "read_threads", return_value={101, 103}) as tids,
                  patch.object(observer, "record_member", side_effect=lambda pid, *_: rows[pid]),
                  patch.object(observer, "record_thread", side_effect=thread) as record,
                  patch.object(stock, "live_process", side_effect=lambda pid: (80, "Z") if pid == 103 else None),
                  patch.object(stock, "member_group", return_value="/job"),
                  patch.object(observer, "group_pidfd_exited", return_value=group_exited)):
                _, _, before = observer.thread_census(Path("/synthetic"), binding, known_threads, pending, known)
                self.assertEqual(before["prior_retirements"], {"processes": [], "threads": []})
                self.assertEqual(before["new_process_owners"],
                                 [{"pid": 103, "start_ticks": 80, "parent_pid": 101, "parent_start_ticks": 77}])
                pids.return_value = tids.return_value = {101}
                if not group_exited:
                    with self.assertRaisesRegex(ValueError, "could not be reconciled"):
                        observer.thread_census(Path("/synthetic"), binding, known_threads, pending, known)
                    continue
                _, _, after = observer.thread_census(Path("/synthetic"), binding, known_threads, pending, known)
                tids.return_value = {101, 103}

                def unreaped(tid, _binding, tracking):
                    if tid == 103:
                        tracking.identity("thread", tid, 80, "Z")
                        return None
                    return thread(tid)

                record.side_effect = unreaped
                _, _, again = observer.thread_census(Path("/synthetic"), binding, known_threads, pending, known)
            self.assertEqual(after, {
                "schema": "fw-m7-stock-thread-census-v2",
                "attempts": 1, "observed_tids": [101], "retired_tids": [], "members": [thread(101)],
                "observed_pids": [101], "process_sightings": [101], "new_process_owners": [],
                "retired_processes": [], "thread_retirements": [],
                "prior_retirements": {"processes": [{"pid": 103, "start_ticks": 80, "proof": "group-pidfd-exited"}],
                                      "threads": [{"tid": 103, "start_ticks": 80, "proof": "zombie",
                                                   "thread_owner": {"tgid": 103, "leader_start_ticks": 80}}]},
            })
            self.assertEqual(again["prior_retirements"], {"processes": [], "threads": []})
            self.assertEqual(again["thread_retirements"], after["prior_retirements"]["threads"])

    def test_same_sample_lineage_and_distinct_thread_exit_proofs(self):
        stock = observer.stock
        binding = {"group": "/job", "supervisor": {"pid": 101, "start_ticks": 77}}
        rows = {101: {"ppid": 1, "start_ticks": 77}, 103: {"ppid": 101, "start_ticks": 80},
                104: {"ppid": 103, "start_ticks": 81}}

        def thread(tid, _binding, pending):
            if tid == 107:
                pending.identity("thread", 107, 99, "Z")
            if tid not in rows:
                return None
            ticks = rows[tid]["start_ticks"]
            return {"tid": tid, "tgid": tid, "start_ticks": ticks, "leader_start_ticks": ticks,
                    "cpu_affinity": stock.CPUS, "seccomp_filters": 2}

        with (patch.object(observer, "read_members", return_value={101}),
              patch.object(observer, "read_threads", side_effect=[{101, 103, 104, 106, 107}, {101}]),
              patch.object(observer, "record_member", side_effect=lambda pid, *_: rows[pid]),
              patch.object(observer, "record_thread", side_effect=thread),
              patch.object(stock, "live_process", return_value=None)):
            _, _, census = observer.thread_census(Path("/synthetic"), binding, set(), observer.PendingMembers())
        self.assertEqual(census["process_sightings"], [101])
        self.assertEqual(census["new_process_owners"], [
            {"pid": 103, "start_ticks": 80, "parent_pid": 101, "parent_start_ticks": 77},
            {"pid": 104, "start_ticks": 81, "parent_pid": 103, "parent_start_ticks": 80},
        ])
        self.assertEqual(census["retired_processes"], [
            {"pid": 103, "start_ticks": 80, "proof": "absent"},
            {"pid": 104, "start_ticks": 81, "proof": "absent"},
        ])
        self.assertEqual(census["thread_retirements"], [
            {"tid": 103, "start_ticks": 80, "proof": "absent", "thread_owner": {"tgid": 103, "leader_start_ticks": 80}},
            {"tid": 104, "start_ticks": 81, "proof": "absent", "thread_owner": {"tgid": 104, "leader_start_ticks": 81}},
            {"tid": 106, "start_ticks": None, "proof": "absent", "thread_owner": None},
            {"tid": 107, "start_ticks": 99, "proof": "zombie", "thread_owner": None},
        ])

    def test_same_numeric_tid_and_pid_cannot_retire_different_generations(self):
        stock = observer.stock
        binding = {"group": "/job", "supervisor": {"pid": 101, "start_ticks": 77}}
        pending = observer.PendingMembers()
        rows = {101: {"ppid": 1, "start_ticks": 77}, 103: {"ppid": 101, "start_ticks": 92}}

        def thread(tid, _binding, tracking):
            if tid == 103:
                tracking.identity("thread", tid, 80, "Z")
                return None
            return {"tid": 101, "tgid": 101, "start_ticks": 77, "leader_start_ticks": 77,
                    "cpu_affinity": stock.CPUS, "seccomp_filters": 2}

        with (patch.object(observer, "read_members", side_effect=[{101}, {101, 103}, {101}, {101}]),
              patch.object(observer, "read_threads", side_effect=[{101, 103}, {101}, {101}, {101}]),
              patch.object(observer, "record_member", side_effect=lambda pid, *_: rows[pid]),
              patch.object(observer, "record_thread", side_effect=thread),
              patch.object(stock, "live_process", return_value=None)):
            with self.assertRaisesRegex(ValueError, "changed generation"):
                observer.thread_census(Path("/synthetic"), binding, set(), pending)
        failure = pending.failure["members"][0]
        self.assertEqual((failure["kind"], failure["id"], failure["start_ticks"], failure["state"]), ("thread", 103, 80, "Z"))
        self.assertEqual(failure["conflicting_reading"],
                         {"kind": "process", "start_ticks": 92, "state": None, "source": "membership identity",
                          "attempt": 1, "phase": "reconcile"})
        self.assertEqual(failure["sightings"], [{"attempt": 1, "phase": "initial"}])
        self.assertNotIn((103, 92), pending.process_owners)

    def test_owner_reference_conflict_preserves_offending_origin_beyond_sighting_cap(self):
        pending = observer.PendingMembers()
        pending.attempt = 1
        pending.phase = "initial"
        pending.mark("thread", range(100, 140))
        pending.generation("process", 139, 80, source="sampled thread owner")
        pending.attempt = 2
        pending.phase = "reconcile"
        with self.assertRaisesRegex(ValueError, "changed generation"):
            pending.identity("thread", 139, 92, "S")
        failure = pending.failure["members"][0]
        self.assertEqual(len(pending.failure["members"]), observer.DIAGNOSTIC_IDS)
        self.assertEqual((failure["kind"], failure["id"], failure["start_ticks"]), ("process", 139, 80))
        self.assertEqual(failure["generation_reading"], {"source": "sampled thread owner", "attempt": 1, "phase": "initial"})
        self.assertEqual(failure["sightings"], [{"attempt": 1, "phase": "initial"}])
        self.assertEqual(failure["conflicting_reading"]["start_ticks"], 92)
        self.assertEqual(failure["conflicting_reading"]["phase"], "reconcile")

    def test_bootstrap_hold_retains_offending_identity_through_closure(self):
        stock = observer.stock
        group = "/" + UNIT
        holder = {"pid": 110, "start_ticks": 90}
        supervisor = {"pid": 101, "start_ticks": 77}
        for scenario in ("precheck", "current", "retired"):
            invalid_precheck = scenario == "precheck"
            census = {"attempts": 2, "observed_tids": [101, 103], "observed_pids": [101, 103], "process_sightings": [101, 103],
                      "members": [{"tid": 103, "start_ticks": 80, "tgid": 103, "leader_start_ticks": 80}],
                      "new_process_owners": [{"pid": 103, "start_ticks": 80, "parent_pid": 101, "parent_start_ticks": 77}],
                      "retired_processes": [], "thread_retirements": []}
            if scenario == "retired":
                census.update(observed_pids=[101], process_sightings=[101], members=[], new_process_owners=[],
                              thread_retirements=[{"tid": 103, "start_ticks": 80, "proof": "zombie", "thread_owner": None}])
            running = True

            def stop(_):
                nonlocal running
                running = False

            def live(identity):
                return identity == holder or (identity == supervisor and running)

            with self.subTest(scenario=scenario), TemporaryDirectory() as directory:
                root = Path(directory)
                (root / UNIT).mkdir()
                evidence = root / "outside-evidence"
                stdout = StringIO()
                watch_patch = patch.object(observer, "supervised_watch",
                                           return_value={"thread_census": census, "unknown": [], "escaped": []})
                wait_patch = patch.object(observer, "sleep", side_effect=stop)
                with ExitStack() as stack:
                    watch = stack.enter_context(watch_patch)
                    wait = stack.enter_context(wait_patch)
                    for context in (patch.object(observer, "CGROUP", root),
                      patch.object(observer.os, "geteuid", return_value=1000, create=True),
                      patch.object(observer.os, "sched_getaffinity", return_value={7}, create=True),
                      patch.object(observer, "unit_state", return_value={"ControlGroup": group, "InvocationID": PIN[:32],
                                                                          "MainPID": "101"}),
                      patch.object(observer, "scope_limits"),
                      patch.object(observer, "process_identity", side_effect=lambda pid: supervisor if pid == 101
                                   else {"pid": 105, "start_ticks": 78}),
                      patch.object(observer, "read_members", side_effect=lambda _: ({101, 103} if invalid_precheck
                                                                                   else {101}) if running else set()),
                      patch.object(observer, "read_threads", side_effect=lambda _: {101} if running else set()),
                      patch.object(observer, "authenticated_waiting_launcher"),
                      patch.object(stock, "identity_live", side_effect=live),
                      patch.object(stock, "member_group", side_effect=lambda pid: group if pid == 101 else "/external"),
                      patch.object(stock, "live_process", return_value=None),
                      patch.object(stock, "cgroup_events", return_value={}),
                      patch.object(stock, "cpu_bandwidth", return_value=[]),
                      patch.object(stock, "integer", return_value=0),
                      patch.object(stock, "lock_taskset", return_value={"minimum_seccomp_filters": 2}),
                      patch.object(stock, "locked_threads", return_value={"sampled_threads": 1, "vanished_threads": 0,
                                                                          "minimum_seccomp_filters": 2}),
                      patch.object(stock.preflight, "private_path"),
                      patch.object(stock.preflight, "filesystem", return_value="ext4"),
                      redirect_stdout(stdout)):
                        stack.enter_context(context)
                    seal, clean = observer.observe(evidence, UNIT, root / "output", holder, 10,
                                                    affinity_policy=stock.TASKSET_POLICY,
                                                    affinity_launcher={"sha256": PIN})
                self.assertFalse(clean)
                self.assertEqual(watch.call_count, 0 if invalid_precheck else 1)
                wait.assert_called_once()
                self.assertEqual(stdout.getvalue(), "")
                self.assertFalse((evidence / "admission.json").exists())
                held = stock.preflight.read_json(evidence / "closure.json", seal)
                watch_row = stock.preflight.read_json(evidence / "watch.json",
                                                       held["evidence"]["watch.json"]["sha256"])
                self.assertEqual(held["status"], "held")
                self.assertEqual(held["issue"], watch_row["issue"])
                self.assertEqual(held["membership_failure"], watch_row["membership_failure"])
                self.assertEqual(held["membership_failure"]["members"][0]["id"], 103)
                if scenario == "retired":
                    detail = held["membership_failure"]
                    self.assertEqual(detail["attempt"], 2)
                    self.assertEqual(detail["members"][0]["start_ticks"], 80)
                    self.assertEqual(detail["members"][0]["state"], "Z")
                    self.assertEqual(detail["members"][0]["retirement_proof"], "zombie")
                self.assertEqual(watch_row["status"], "held")
                self.assertEqual(held["thread_closure"]["unresolved_pids"], [])
                self.assertEqual(held["processes_remaining"], [])

    def test_leaf_disappearance_preserves_raw_members_until_resolved(self):
        stock = observer.stock
        path = Path("/synthetic-retired-cgroup")
        binding = {"supervisor": {"pid": 101, "start_ticks": 77}, "affinity_policy": stock.TASKSET_POLICY,
                   "unit": UNIT, "invocation_id": PIN[:32], "group": "/job", "cgroup_device": 1, "cgroup_inode": 2,
                   "output": "/synthetic-output", "observer": {"pid": 105, "start_ticks": 92}, "cpu_bandwidth": [],
                   "affinity_launcher_sha256": PIN, "affinity_guard_sha256": PIN}

        def watch(_unit, scope, admitted, _baseline, _known, threads, pending):
            return observer.thread_census(scope, admitted, threads, pending)

        for survivor, state, waived in ((104, "S", False), (103, "Z", False), (None, None, True)):
            pending = observer.PendingMembers()
            error = FileNotFoundError(errno.ENOENT, "simulated shutdown", str(path / "cgroup.threads"))
            with (patch.object(observer, "read_threads", side_effect=[{104}, error]),
                  patch.object(observer, "read_members", return_value={103}),
                  patch.object(observer, "record_thread", return_value=None),
                  patch.object(observer, "record_member", return_value=None),
                  patch.object(observer, "watch_sample", side_effect=watch),
                  patch.object(stock, "live_process", side_effect=lambda pid: (80, state) if pid == survivor else None)):
                with self.subTest(survivor=survivor):
                    expected_error = observer.VerifiedShutdown if waived else FileNotFoundError
                    with self.assertRaises(expected_error):
                        observer.supervised_watch(UNIT, path, binding, {}, set(), set(), pending)
                    self.assertEqual(pending.tids, {104})
                    self.assertEqual(pending.pids, {103})
                    if not waived:
                        with TemporaryDirectory() as directory:
                            root = Path(directory)
                            digest, clean = observer.closure(root, path, binding, PIN, set(), {}, None, pending=pending)
                            self.assertFalse(clean)
                            proof = stock.preflight.read_json(root / "closure.json", digest)["thread_closure"]
                            self.assertEqual(proof["unresolved_tids"], [104] if survivor == 104 else [])
                            self.assertEqual(proof["unresolved_pids"], [103] if survivor == 103 else [])

    def test_first_raw_thread_read_is_retained_before_process_membership_io(self):
        path = Path("/synthetic-retired-cgroup")
        binding = {"supervisor": {"pid": 101, "start_ticks": 77}, "affinity_policy": observer.stock.TASKSET_POLICY}
        pending = observer.PendingMembers()
        error = FileNotFoundError(errno.ENOENT, "simulated shutdown", str(path / "cgroup.procs"))
        with (patch.object(observer, "read_threads", return_value={104}),
              patch.object(observer, "read_members", side_effect=error)):
            with self.assertRaises(FileNotFoundError):
                observer.thread_census(path, binding, set(), pending)
            self.assertEqual(pending.tids, {104})

    def test_membership_violation_preempts_a_later_verified_shutdown(self):
        path = Path("/synthetic-retired-cgroup")
        stock = observer.stock
        binding = {"supervisor": {"pid": 101, "start_ticks": 77}, "observer": {"pid": 105, "start_ticks": 91},
                   "holder": {"pid": 109}, "observer_cpu": 7, "group": "/job", "invocation_id": PIN[:32],
                   "affinity_policy": stock.TASKSET_POLICY, "cgroup_device": 1, "cgroup_inode": 2}
        unit = {"InvocationID": PIN[:32], "ControlGroup": "/job", "MainPID": "101"}
        census = {"observed_tids": [101, 103]}
        member = {"pid": 103, "start_ticks": 80}
        missing = FileNotFoundError(errno.ENOENT, "scope disappeared", str(path / "memory.current"))
        with (patch.object(observer, "unit_state", return_value=unit),
              patch.object(observer, "scope_limits"),
              patch.object(stock, "member_group", return_value="/external"),
              patch.object(stock, "identity_live", return_value=True),
              patch.object(observer.os, "sched_getaffinity", return_value={7}, create=True),
              patch.object(stock, "cgroup_events", return_value={}), patch.object(stock, "integer", return_value=0),
              patch.object(observer, "watch_members") as members,
              patch.object(observer, "monitor_memory", side_effect=missing) as memory,
              patch.object(observer, "verified_shutdown", return_value=True) as shutdown):
            for unknown, escaped in (([member], []), ([], [member])):
                with self.subTest(unknown=unknown, escaped=escaped):
                    members.return_value = (unknown, escaped, {}, census)
                    with self.assertRaises(observer.ObservedMembershipViolation) as seen:
                        observer.supervised_watch(UNIT, path, binding, {}, set(), set())
                    self.assertEqual(seen.exception.details, {"unknown": unknown, "escaped": escaped, "memory_events": {},
                                                              "thread_census": census})
            memory.assert_not_called()
            shutdown.assert_not_called()
            members.return_value = ([], [], {}, census)
            with self.assertRaises(observer.VerifiedShutdown):
                observer.supervised_watch(UNIT, path, binding, {}, set(), set())

    def test_fallback_unit_query_exit_is_a_race_only_after_exact_main_identity_is_gone(self):
        binding = {"supervisor": {"pid": 101, "start_ticks": 77}, "affinity_policy": observer.stock.TASKSET_POLICY}
        with (patch.object(observer, "unit_state", side_effect=observer.InactiveUnit("inactive unit")),
              patch.object(observer.stock, "identity_live", return_value=False) as live):
            with self.assertRaises(ProcessLookupError):
                observer.watch_sample(UNIT, Path("/synthetic"), binding, {}, set())
            live.return_value = True
            with self.assertRaisesRegex(ValueError, "inactive unit"):
                observer.watch_sample(UNIT, Path("/synthetic"), binding, {}, set())

    def test_active_replacement_holds_even_if_original_pid_exited(self):
        group = "/user.slice/" + UNIT
        binding = {"supervisor": {"pid": 101, "start_ticks": 77}, "affinity_policy": observer.stock.TASKSET_POLICY,
                   "invocation_id": PIN[:32], "group": group}
        live = {"InvocationID": PIN[:32], "ControlGroup": group, "MainPID": "101"}
        changes = {"InvocationID": "b" * 32, "ControlGroup": "/different", "MainPID": "104"}
        with (patch.object(observer, "unit_state") as state,
              patch.object(observer.stock, "identity_live", return_value=False)):
            for field, value in changes.items():
                state.return_value = live | {field: value}
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "invocation, cgroup or main PID changed"):
                    observer.watch_sample(UNIT, Path("/synthetic"), binding, {}, set())

    def test_fallback_closure_rejects_drift_and_stale_quota_with_valid_receipt_digests(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            obs, output = root / "observer", root / "output"
            obs.mkdir(mode=0o700)
            output.mkdir(mode=0o700)
            stock = observer.stock
            terminal = output / "supervisor-receipt.json"
            profile = {"unit": UNIT, "invocation_id": PIN[:32], "cgroup_device": 12, "cgroup_inode": 20,
                       "observer_dir": str(obs), "affinity_policy": stock.TASKSET_POLICY,
                       "affinity_launcher_sha256": PIN, "affinity_guard_sha256": stock.preflight.checksum(Path(stock.__file__))}
            group = "/" + UNIT
            chain = [{"cpu_max": None, "delegates_cpu": False}] * 2
            admitted = {key: value for key, value in profile.items() if key != "observer_dir"}
            admitted.update(schema=stock.OBSERVER_ADMISSION, group=group, output=str(output),
                            supervisor={"pid": 101, "start_ticks": 77}, observer={"pid": 103, "start_ticks": 79},
                            holder={"pid": 110}, observer_cpu=7, cpu_bandwidth=chain, at_ns=1,
                            supervisor_affinity_filters=2, observer_affinity_filters=1)
            profile["admission_sha256"] = stock.preflight.write_json(obs / "admission.json", admitted)
            task = {"sampled_threads": 2, "vanished_threads": 1, "minimum_seccomp_filters": 3}
            row = {"schema": stock.OBSERVER_WATCH, "admission_sha256": profile["admission_sha256"],
                   "at_ns": 2, "status": "observed", "issue": None, "unknown": [], "escaped": [],
                   "affinity_policy": stock.TASKSET_POLICY, "cpu_bandwidth": chain,
                   "thread_affinity": {"observer": task | {"cpu_affinity": [7]},
                                       "scope_members": {"101": task | {"cpu_affinity": stock.CPUS}}}}
            log = output / "supervision.jsonl"
            log.write_bytes(b"synthetic observation")
            log_entry = {"sha256": stock.preflight.checksum(log), "bytes": log.stat().st_size}
            sealed = {"schema": stock.REPORT, "resource_profile": stock.TRUSTED_PROFILE, "observer": profile,
                      "timing_eligible": False, "independent_closure_required": True, "scope": {"path": group}, "at_ns": 3,
                      "result": {"status": "completed", "cleanup_verified": True},
                      "files": {"supervision.jsonl": log_entry}}
            with (patch.object(stock, "identity_live", side_effect=lambda record: record["pid"] == 110),
                  patch.object(stock, "member_group", return_value="/external")):
                for failure in (None, "mask", "filter", "quota"):
                    changed = deepcopy(row)
                    member = changed["thread_affinity"]["scope_members"]["101"]
                    if failure == "mask":
                        member["cpu_affinity"] = stock.CPUS + [8]
                    elif failure == "filter":
                        member["minimum_seccomp_filters"] = 1
                    elif failure == "quota":
                        changed["cpu_bandwidth"] = []
                    for name in ("watch.json", "observations.jsonl"):
                        (obs / name).write_bytes(stock.preflight.canonical(changed))
                    sealed["result"]["final_resource_sample"] = {"independent_observer": changed}
                    terminal.write_bytes(stock.preflight.canonical(sealed))
                    terminal_sha = stock.preflight.checksum(terminal)
                    close_sha, clean = observer.closure(
                        obs, root / "removed-scope", admitted, profile["admission_sha256"], set(), {}, None)
                    self.assertTrue(clean)
                    with self.subTest(failure=failure):
                        if failure is None:
                            self.assertEqual(stock.review_observer_closure(profile, terminal, terminal_sha, close_sha)
                                             ["affinity_policy"], stock.TASKSET_POLICY)
                        else:
                            with self.assertRaisesRegex(ValueError, "affinity|Thread"):
                                stock.review_observer_closure(profile, terminal, terminal_sha, close_sha)
                    (obs / "closure.json").unlink()

    def test_terminal_cgroup_thread_and_previously_observed_sibling_each_hold(self):
        stock = observer.stock
        binding = {"supervisor": {"pid": 101, "start_ticks": 77}, "affinity_policy": stock.TASKSET_POLICY,
                   "unit": UNIT, "invocation_id": PIN[:32], "group": "/job", "cgroup_device": 1, "cgroup_inode": 2,
                   "output": "/synthetic-output", "observer": {"pid": 105, "start_ticks": 92}, "cpu_bandwidth": [],
                   "affinity_launcher_sha256": PIN, "affinity_guard_sha256": PIN}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "retiring-leaf"
            with (patch.object(stock, "identity_live", side_effect=lambda record: record["pid"] == 104),
                  patch.object(observer, "bound_scope_present", return_value=False)):
                digest, clean = observer.closure(root, path, binding, PIN, {(101, 77)}, {}, None, {(104, 80)})
            self.assertFalse(clean)
            proof = stock.preflight.read_json(root / "closure.json", digest)
            self.assertEqual(proof["thread_closure"]["known_remaining"], [104])
            (root / "closure.json").unlink()
            with (patch.object(stock, "identity_live", return_value=False), patch.object(observer, "scope_limits"),
                  patch.object(observer, "bound_scope_present", return_value=True),
                  patch.object(observer, "read_threads", return_value={104}), patch.object(observer, "read_members", return_value=set()),
                  patch.object(stock, "cpu_bandwidth", return_value=[]), patch.object(stock, "cgroup_events", return_value={}),
                  patch.object(stock, "integer", return_value=0)):
                digest, clean = observer.closure(root, path, binding, PIN, {(101, 77)}, {}, None)
            self.assertFalse(clean)
            proof = stock.preflight.read_json(root / "closure.json", digest)
            self.assertEqual(proof["thread_closure"]["scope_remaining"], [104])

    def test_completed_supervisor_needs_exact_independent_closure(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            arm = root / "observer"
            arm.mkdir(mode=0o700)
            output = root / "output"
            output.mkdir(mode=0o700)
            group = "/user.slice/" + UNIT
            identity = {"unit": UNIT, "invocation_id": PIN[:32], "group": group, "cgroup_device": 29,
                        "cgroup_inode": 55, "observer": {"pid": 87, "start_ticks": 54},
                        "supervisor": {"pid": 89, "start_ticks": 56}}
            binding = {"schema": observer.stock.OBSERVER_ADMISSION, **identity,
                       "output": str(output), "holder": {"pid": 88}, "at_ns": 1}
            pin = observer.stock.preflight.write_json(arm / "admission.json", binding)
            row = {"schema": observer.stock.OBSERVER_WATCH, "admission_sha256": pin, "at_ns": 2,
                   "status": "observed", "issue": None, "unknown": [], "escaped": []}
            for name in ("observations.jsonl", "watch.json"):
                observer.stock.preflight.write_json(arm / name, row)
            terminal = output / "supervisor-receipt.json"
            log = output / "supervision.jsonl"
            log.write_bytes(b"synthetic observation")
            log_entry = {"sha256": observer.stock.preflight.checksum(log), "bytes": log.stat().st_size}
            profile = {key: identity[key] for key in ("unit", "invocation_id", "cgroup_device", "cgroup_inode")}
            profile.update(observer_dir=str(arm), admission_sha256=pin)
            terminal_sha = observer.stock.preflight.write_json(terminal, {
                "schema": observer.stock.REPORT, "resource_profile": observer.stock.TRUSTED_PROFILE,
                "observer": profile, "independent_closure_required": True, "scope": {"path": group}, "at_ns": 3,
                "result": {"status": "completed", "cleanup_verified": True,
                           "final_resource_sample": {"independent_observer": row}},
                "files": {"supervision.jsonl": log_entry},
            })
            scope = root / "already-removed-scope"
            verify = observer.stock.review_observer_closure
            with (patch.object(observer.stock, "identity_live", side_effect=lambda record: record["pid"] == 88),
                  patch.object(observer.stock, "member_group", return_value="/external")):
                close_sha, clean = observer.closure(arm, scope, binding, pin, set(), {}, None)
                self.assertTrue(clean)
                self.assertEqual(verify(profile, terminal, terminal_sha, close_sha)["status"], "observed_clear")
                with self.assertRaisesRegex(ValueError, "digest differs"):
                    verify(profile, terminal, terminal_sha, PIN)
                ledger = arm / "observations.jsonl"
                ledger.write_bytes(b"substituted ledger")
                with self.assertRaisesRegex(ValueError, "observer evidence changed"):
                    verify(profile, terminal, terminal_sha, close_sha)
                (arm / "closure.json").unlink()
                close_sha, clean = observer.closure(arm, scope, binding, pin, set(), {}, "unknown previously observed")
                self.assertFalse(clean)
                with self.assertRaisesRegex(ValueError, "independent observer closure"):
                    verify(profile, terminal, terminal_sha, close_sha)
