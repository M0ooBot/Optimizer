"""Synthetic supervisors and live-admission controls. No host scope, solver or reader starts."""

from copy import deepcopy
from datetime import datetime, timezone
import sys
from tempfile import TemporaryDirectory
from threading import Event
import os
from pathlib import Path
import socket
import stat
import subprocess
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from zipfile import ZipFile

import supervisor as outer


PIN = "a" * 64


def plan(mode="submit"):
    post = None if mode == "submit" else dict(kind="plane-ui", controller_capture="/own/capture",
        controller_capture_sha256=PIN, script={}, linux_git={}, submission_supervisor={},
        inputs={"prior_tree_supervisor": {}, "ui_source": "/reviewed/UI", "runtime": {"path": "/reviewed/runtime", "sha256": PIN}},
        exec_files=dict.fromkeys(("python", "elf_interpreter", "linux_git", "playwright_node",
                                  "chromium", "chromium_crashpad"), {}),
        storage_bytes=200000, storage_inodes=20)
    return dict(schema=outer.PLAN, mode=mode, arm_root="/own/arm", registration_sha256=PIN,
                holder=dict(path="/own/lock", owner="study", host=socket.gethostname(), pid=123, start_ticks=45,
                            start_utc="2026-12-17T04:00:00+00:00"),
                cgroup=dict(path="/isolated.scope", memory_max_bytes=outer.MEMORY, swap_max_bytes=0, cpu_affinity=list(range(8))),
                limits=dict(startup_s=30, hard_receipt_s=5400, cleanup_s=30, escalation_s=10, window_s=5600, sample_s=.2,
                            host_reserve_bytes=768 * outer.MIB, scope_reserve_bytes=64 * outer.MIB,
                            memory_full_avg10_max=3), postcheck=post)


def mcp_plan():
    value = plan("postcheck")
    value["postcheck"].update(kind="mcp-reader", exec_files={"python": {}, "elf_interpreter": {}},
                              inputs={"prior_tree_supervisor": {},
                                      "read_protocol": {"path": "/reviewed/protocol", "sha256": PIN}})
    return value


def pool_rows():
    return [
        dict(event="pool_submit", job="A", memory_mib=1792, cpus=1),
        dict(event="pool_submit", job="B", memory_mib=1920, cpus=1),
        dict(event="pool_start", job="A", slot_pid=100, reserved_cpus=1, reserved_memory_mib=1800,
             total_accounted_memory_mib=1850, available_host_memory_mib=6000, outstanding_host_memory_mib=1790, at=12.0),
        dict(event="pool_start", job="B", slot_pid=101, reserved_cpus=2, reserved_memory_mib=3800,
             total_accounted_memory_mib=4000, available_host_memory_mib=5900, outstanding_host_memory_mib=3000, at=13.0),
        dict(event="pool_finish", job="A"),
        dict(event="pool_finish", job="B"),
    ]


def trusted_plan():
    value = plan()
    unit = "fw-m7-stock-" + "b" * 32 + ".service"
    value["cgroup"]["path"] = f"/user.slice/{unit}"
    value["trusted_development"] = {
        "unit": unit, "invocation_id": "1" * 32, "cgroup_device": 29, "cgroup_inode": 106,
        "observer_dir": "/private/observer", "admission_sha256": PIN,
    }
    return value


class SupervisorControls(TestCase):
    def test_trusted_plan_requires_both_opt_ins_and_exact_identity(self):
        value = trusted_plan()
        outer.validate_plan(value, trusted_development=True)
        for wrong, enabled in ((value, False), (plan(), True)):
            with self.assertRaisesRegex(ValueError, "sealed profile and explicit CLI opt-in"):
                outer.validate_plan(wrong, trusted_development=enabled)
        for key, invalid in (("unit", "arbitrary.service"), ("invocation_id", "0" * 32), ("cgroup_inode", 0)):
            mutated = deepcopy(value)
            mutated["trusted_development"][key] = invalid
            with self.subTest(field=key), self.assertRaisesRegex(ValueError, "fresh bound systemd user service"):
                outer.validate_plan(mutated, trusted_development=True)

    def test_taskset_policy_is_explicit_and_requires_an_authenticated_launcher(self):
        value = trusted_plan()
        profile = value["trusted_development"]
        profile["affinity_policy"] = outer.TASKSET_POLICY
        with self.assertRaisesRegex(ValueError, "launcher and guard digests"):
            outer.validate_plan(value, trusted_development=True)
        profile["affinity_launcher_sha256"] = PIN
        profile["affinity_guard_sha256"] = PIN
        outer.validate_plan(value, trusted_development=True)
        with self.assertRaisesRegex(ValueError, "explicit CLI opt-in"):
            outer.validate_plan(value)
        profile["affinity_policy"] = None
        with self.assertRaisesRegex(ValueError, "Unknown affinity policy"):
            outer.validate_plan(value, trusted_development=True)

    def test_no_cpuset_fallback_preserves_full_ancestor_quota_chain(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            parent = root / "slice"
            node = parent / "service"
            node.mkdir(parents=True)
            for path in (root, parent, node):
                (path / "cgroup.subtree_control").write_text("")
            with self.assertRaises(FileNotFoundError):
                outer.verify_cpuset(node, None)
            outer.verify_cpuset(node, outer.TASKSET_POLICY)
            effective = node / "cpuset.cpus.effective"
            effective.write_text("0-7")
            outer.verify_cpuset(node, None)
            with self.assertRaisesRegex(ValueError, "unavailable leaf cpuset"):
                outer.verify_cpuset(node, outer.TASKSET_POLICY)
            (root / "cgroup.subtree_control").write_text("cpu memory")
            with self.assertRaisesRegex(ValueError, "Delegated CPU bandwidth"):
                outer.cpu_bandwidth(node, root)
            parent_limit = parent / "cpu.max"
            parent_limit.write_text("800000 100000")
            chain = outer.cpu_bandwidth(node, root)
            self.assertEqual(chain, [{"cpu_max": None, "delegates_cpu": True},
                                     {"cpu_max": {"quota_us": 800000, "period_us": 100000}, "delegates_cpu": False},
                                     {"cpu_max": None, "delegates_cpu": False}])
            outer.valid_cpu_bandwidth(chain, "/slice/service")
            parent_limit.write_text("799999 100000")
            with self.assertRaisesRegex(ValueError, "below the registered eight slots"):
                outer.cpu_bandwidth(node, root)

    def test_each_live_thread_must_keep_affinity_and_filter_floor(self):
        proc_root = Path("/proc/241/task")
        paths = [proc_root / str(tid) for tid in (241, 242)]
        status = {"Tgid": 241, "NoNewPrivs": 1, "Seccomp": 2, "Seccomp_filters": 3}
        cpus = set(outer.CPUS)
        with (patch.object(Path, "iterdir", return_value=paths),
              patch.object(outer, "live_process", return_value=(73, "S")),
              patch.object(outer, "task_state", return_value=status) as state,
              patch.object(outer.os, "sched_getaffinity", return_value=cpus, create=True) as affinity):
            self.assertEqual(outer.locked_threads(241, cpus, 3, start_ticks=73)["sampled_threads"], 2)
            affinity.side_effect = lambda tid: cpus | {8} if tid == 242 else cpus
            with self.assertRaisesRegex(ValueError, "Observed live thread"):
                outer.locked_threads(241, cpus, 3)
            affinity.side_effect = None
            for change in ({"NoNewPrivs": 0}, {"Seccomp_filters": 2}, {"Tgid": 242}):
                state.side_effect = lambda _pid, tid: status | change if tid == 242 else status
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Observed live thread"):
                    outer.locked_threads(241, cpus, 3)
            with self.assertRaises(ProcessLookupError):
                outer.locked_threads(241, cpus, 3, start_ticks=74)

    def test_trusted_missions_require_matching_registered_d1_or_d2(self):
        class RegistrationAccepted(Exception):
            pass

        window = SimpleNamespace(check=Mock())
        for trusted, configuration, preview, permitted in (
            (True, outer.preflight.D1, outer.preflight.D1, True),
            (True, outer.preflight.D2, outer.preflight.D2, True),
            (True, outer.preflight.D2, outer.preflight.D1, False),
            (True, outer.preflight.R2, outer.preflight.R2, False),
            (False, outer.preflight.R2, outer.preflight.R2, True),
        ):
            value = trusted_plan() if trusted else plan()
            registration = (None, {"configuration": configuration}, {"configuration": {"id": preview}}, None)
            with (self.subTest(trusted=trusted, configuration=configuration, preview=preview),
                  patch.object(outer, "original_registration", return_value=registration),
                  patch.object(outer, "load_controller", side_effect=RegistrationAccepted) as load):
                if permitted:
                    with self.assertRaises(RegistrationAccepted):
                        outer.supervise(value, None, None, window, probe_only=False, finalize=None)
                    load.assert_called_once()
                else:
                    with self.assertRaisesRegex(ValueError, "limited to registered D1 and D2"):
                        outer.supervise(value, None, None, window, probe_only=False, finalize=None)
                    load.assert_not_called()

    def test_prior_supervision_profile_refuses_unknown_or_ambiguous_observer_evidence(self):
        terminal = Path("/private/prior/supervisor-receipt.json")
        binding = {"path": str(terminal), "sha256": PIN}
        current = plan("postcheck")
        successful = {"status": "completed", "cleanup_verified": True, "controller_capture_sha256": PIN}
        prior = {"schema": outer.REPORT, "mode": "submit", "registration_sha256": PIN, "result": successful}
        with patch.object(outer, "reviewed_document") as review, patch.object(outer, "review_observer_closure") as closure:
            for fields in ({}, {"resource_profile": "strict"}):
                review.return_value = terminal, prior | fields
                self.assertEqual(outer.previous_supervision(binding, current, "controller"), (terminal.parent, successful))
            for marker in ("unknown-profile", None):
                review.return_value = terminal, prior | {"resource_profile": marker}
                with self.subTest(marker=marker), self.assertRaisesRegex(ValueError, "Unknown prior supervisor resource profile"):
                    outer.previous_supervision(binding, current, "controller")
            for fields in ({"observer": None}, {"independent_closure_required": False},
                           {"result": successful | {"final_resource_sample": {"independent_observer": None}}}):
                review.return_value = terminal, prior | {"resource_profile": "strict"} | fields
                with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "Strict prior supervisor receipt"):
                    outer.previous_supervision(binding, current, "controller")
            closure.assert_not_called()
            trusted = {"resource_profile": outer.TRUSTED_PROFILE, "observer": {"admission_sha256": PIN}}
            review.return_value = terminal, prior | trusted
            outer.previous_supervision(binding | {"closure_sha256": PIN}, current, "controller")
            closure.assert_called_once_with(trusted["observer"], terminal, PIN, PIN)

    def test_trusted_drain_does_not_signal_or_accept_a_survivor(self):
        scope = SimpleNamespace(trusted=object(), supervisor=SimpleNamespace(pid=101), reap=Mock(), signal_owned=Mock())
        scope.sample = Mock(return_value={"members": [101, 202], "escaped_pids": [], "unknown_pids": [],
                                         "observed": [{"pid": 202, "start_ticks": 5, "owned": True}], "complete": True})
        with (TemporaryDirectory() as directory, (Path(directory) / "events.jsonl").open("wb") as stream,
              patch.object(outer, "monotonic_ns", side_effect=[0, 35 * outer.NS]),
              patch.object(outer, "event"), patch.object(outer, "send_frame", return_value=True) as send):
            result = outer.drain_scope(scope, None, object(), limits=plan()["limits"], stream=stream,
                                       reason="operator_stop", window=SimpleNamespace(observe=lambda: None))
            self.assertFalse(result)
            self.assertEqual(send.call_args.args[1], b"STOP\n")
            scope.signal_owned.assert_not_called()
        trusted = outer.Scope.__new__(outer.Scope)
        trusted.trusted = object()
        trusted.validate_identity = Mock()
        self.assertFalse(trusted.signal_owned(202, outer.signal.SIGKILL))
        trusted.validate_identity.assert_not_called()

    def test_trusted_empty_scope_does_not_count_as_observed_live_leader_exit(self):
        scope = SimpleNamespace(trusted=object(), supervisor=SimpleNamespace(pid=101), reap=Mock(), signal_owned=Mock())
        scope.sample = Mock(return_value={"members": [101], "escaped_pids": [], "unknown_pids": [],
                                         "observed": [], "complete": True})
        leader = SimpleNamespace(poll=Mock(return_value=None))
        with patch.object(outer, "event"), patch.object(outer, "monotonic_ns", return_value=0):
            self.assertFalse(outer.drain_scope(scope, leader, None, limits=plan()["limits"], stream=None,
                                              reason=None, window=SimpleNamespace(observe=lambda: None)))
        scope.signal_owned.assert_not_called()

    def test_early_direct_child_migration_is_preserved_before_drain(self):
        scope = SimpleNamespace(trusted=object(), supervisor=SimpleNamespace(pid=101), group={"path": "/own"},
                                known={(101, 77)}, migrated={})
        actor = SimpleNamespace(identity=SimpleNamespace(pid=102, start_ticks=88), parent_pid=101)
        monitor = SimpleNamespace(process_stat=Mock(return_value=actor))
        window = SimpleNamespace(check=Mock(), observe=lambda: None)
        with (patch.object(outer, "admission_sample", return_value={"complete": True, "members": [101]}),
              patch.object(outer, "member_group", return_value="/other"), patch.object(outer, "event"),
              patch.object(outer, "drain_scope", return_value=False)):
            result = outer.run_leader(lambda: SimpleNamespace(pid=102, poll=lambda: None), name="test", channel=None,
                                      scope=scope, disk=None, monitor=monitor, lease=SimpleNamespace(check=Mock()),
                                      plan=plan(), stream=None, window=window, ceiling=0)
        self.assertEqual(result["status"], "held")
        self.assertEqual(scope.migrated[(102, 88)], {"pid": 102, "start_ticks": 88, "observed_group": "/other"})

    def test_trusted_live_unknown_is_latched_through_later_empty_sample(self):
        scope = outer.Scope.__new__(outer.Scope)
        scope.trusted, scope.unknown, scope.known = object(), {}, {(101, 5)}
        scope.validate = Mock()
        scope.validate_identity = Mock()
        scope.validate_limits = Mock(side_effect=[outer.SupervisorError("changed cap"), None])
        scope.limit_fault = None
        scope.supervisor, scope.holder = SimpleNamespace(pid=101, start_ticks=5), 100
        scope.path = Path("/synthetic")
        scope.baseline = {}
        scope.monitor = SimpleNamespace(number=lambda _: None)
        scope.escaped = Mock(return_value=[])
        scope.list_pids = Mock(side_effect=[{101, 202}, {101, 202}, {101}, {101}, {101}, {101}])
        scope.process = lambda pid, cleanup: {"start_ticks": 5 if pid == 101 else 11, "ppid": 1,
                                             "rss_bytes": 24}
        with patch.object(outer, "integer", return_value=0), patch.object(outer, "cgroup_events", return_value={}):
            self.assertEqual(scope.sample()["unknown_pids"], [202])
            during_cleanup = scope.sample(cleanup=True)
            self.assertEqual(during_cleanup["unknown_pids"], [202])
            self.assertEqual(during_cleanup["limit_fault"], "changed cap")
            self.assertEqual(scope.sample(cleanup=True)["limit_fault"], "changed cap")

    def test_trusted_observer_heartbeat_refuses_wrong_clock_and_identity(self):
        watched = outer.TrustedObserver.__new__(outer.TrustedObserver)
        watched.observer, watched.group, watched.root = {"pid": 66, "start_ticks": 55}, "/job", Path("/synthetic")
        watched.pin, watched.cpu = PIN, 7
        watch = {"schema": outer.OBSERVER_WATCH, "admission_sha256": PIN, "at_ns": 100, "status": "observed"}
        with (patch.object(outer, "identity_live", return_value=True) as live,
              patch.object(outer, "member_group", return_value="/external") as group,
              patch.object(outer.os, "sched_getaffinity", return_value={7}),
              patch.object(outer.preflight, "owned_json", return_value=watch) as read,
              patch.object(outer, "monotonic_ns", return_value=101) as clock):
            self.assertEqual(watched.check(), watch)
            clock.return_value = 101 + outer.WATCH_MAX_AGE_NS
            with self.assertRaisesRegex(ValueError, "stale"):
                watched.check()
            clock.return_value = 101
            read.return_value = watch | {"status": "held"}
            with self.assertRaisesRegex(ValueError, "stale"):
                watched.check()
            group.return_value = "/job"
            with self.assertRaisesRegex(ValueError, "entered the scope"):
                watched.check()
            group.return_value = "/external"
            live.return_value = False
            with self.assertRaisesRegex(ValueError, "exited"):
                watched.check()

    def test_trusted_observer_reserve_adds_to_initial_and_live_host_floors(self):
        limits = plan()["limits"]
        scope = SimpleNamespace(trusted=object(), sample=Mock(return_value={
            "unknown_pids": [], "escaped_pids": [], "swap_current_bytes": 0, "memory_event_deltas": {},
            "memory_current_bytes": 0,
        }))
        disk = SimpleNamespace(sample=Mock(return_value={"passes": True}))
        host = {"host_available_bytes": limits["host_reserve_bytes"] + outer.OBSERVER_HOST_RESERVE,
                "pressure": {"memory": {"full": {"avg10": 0}}}}
        with patch.object(outer, "host_sample", return_value=host):
            row = outer.admission_sample(scope, disk, None, limits, initial=False, expected_claim_ceiling=1,
                                         stream=None, stage="test")
            self.assertEqual(row["observer_host_reserve_bytes"], outer.OBSERVER_HOST_RESERVE)
            with self.assertRaisesRegex(ValueError, "headroom floor crossed"):
                outer.admission_sample(scope, disk, None, limits, initial=True, expected_claim_ceiling=1,
                                       stream=None, stage="test")
            host["host_available_bytes"] -= 1
            with self.assertRaisesRegex(ValueError, "headroom floor crossed"):
                outer.admission_sample(scope, disk, None, limits, initial=False, expected_claim_ceiling=0,
                                       stream=None, stage="test")

    def test_mode_policy_rejects_root_swap_foreign_affinity_and_missing_post_storage(self):
        submit = plan()
        post = plan("postcheck")
        outer.validate_plan(submit)
        outer.validate_plan(post, probe_only=True)
        changes = ({"path": "/"}, {"swap_max_bytes": 4096}, {"cpu_affinity": list(range(1, 9))})
        for change in changes:
            bad = deepcopy(submit)
            bad["cgroup"].update(change)
            with self.assertRaisesRegex(outer.SupervisorError, "private reviewed non-root"):
                outer.validate_plan(bad)
        with self.assertRaisesRegex(outer.SupervisorError, "postcheck plan only"):
            outer.validate_plan(submit, probe_only=True)
        post["postcheck"]["storage_bytes"] = 0
        with self.assertRaisesRegex(outer.SupervisorError, "saved-reader command"):
            outer.validate_plan(post)

    def test_ownership_excludes_unknowns_but_retains_known_detached_descendants(self):
        rows = {
            20: {"ppid": 2, "start_ticks": 10},
            21: {"ppid": 20, "start_ticks": 11},
            22: {"ppid": 21, "start_ticks": 12},
            23: {"ppid": 1, "start_ticks": 12},
            24: {"ppid": 1, "start_ticks": 13},
            25: {"ppid": 21, "start_ticks": 5},
        }
        self.assertEqual(outer.own_lineage(rows, {(23, 12), (24, 1)}, (20, 10)), {20, 21, 22, 23})

    def test_only_owned_live_pidfd_can_receive_escalation(self):
        scope = outer.Scope.__new__(outer.Scope)
        scope.validate_identity = lambda: None
        scope.group = {"path": "/scope"}
        scope.holder = 100
        scope.supervisor = SimpleNamespace(pid=101)
        scope.known = {(100, 10), (101, 11), (102, 12)}
        scope.migrated = {}
        scope.list_pids = lambda: {100, 101, 102, 103}
        by_pid = lambda pid, tick: SimpleNamespace(identity=SimpleNamespace(pid=pid, start_ticks=tick))
        scope.monitor = SimpleNamespace(process_stat=Mock())
        with (patch.object(outer, "member_group", return_value="/scope"),
              patch.object(outer.os, "pidfd_open", return_value=52) as opened,
              patch.object(outer.os, "close") as closed,
              patch.object(outer.signal, "pidfd_send_signal") as sent):
            self.assertFalse(scope.signal_owned(100, outer.signal.SIGTERM))
            self.assertFalse(scope.signal_owned(101, outer.signal.SIGTERM))
            scope.monitor.process_stat.return_value = by_pid(103, 13)
            self.assertFalse(scope.signal_owned(103, outer.signal.SIGTERM))
            opened.assert_not_called()
            scope.monitor.process_stat.side_effect = [by_pid(102, 12), by_pid(102, 32)]
            self.assertFalse(scope.signal_owned(102, outer.signal.SIGTERM))
            sent.assert_not_called()
            scope.monitor.process_stat.side_effect = [by_pid(102, 12), by_pid(102, 12)]
            self.assertTrue(scope.signal_owned(102, outer.signal.SIGTERM))
            sent.assert_called_once_with(52, outer.signal.SIGTERM)
            self.assertEqual(closed.call_count, 2)

    def test_authoritative_admission_rows_close_and_detect_overclaim(self):
        rows = pool_rows()
        claims = outer.pool_claims({"status": "completed"}, rows)
        self.assertEqual(list(claims[1]["active_claims"]), ["A", "B"])
        self.assertEqual(claims[1]["effective_headroom_after_unused_mib"], 2900)
        bad = deepcopy(rows)
        bad[3]["outstanding_host_memory_mib"] = 6000
        with self.assertRaisesRegex(outer.SupervisorError, "unused guest claim"):
            outer.pool_claims({"status": "completed"}, bad)
        with self.assertRaisesRegex(outer.SupervisorError, "did not close"):
            outer.pool_claims({"status": "completed"}, rows[:-1])

    def test_rejects_accounting_problem_without_relabeling_live_claims(self):
        scope = SimpleNamespace(sample=lambda: {"unknown_pids": [], "escaped_pids": [], "swap_current_bytes": 0,
                                                "memory_event_deltas": {"oom": 0}, "memory_current_bytes": 100})
        disk = SimpleNamespace(sample=lambda **_: {"passes": True})
        host = dict(host_available_bytes=700 * outer.MIB, pressure={"memory": {"full": {"avg10": 0}}})
        stream = Mock()
        limits = plan()["limits"]
        with (patch.object(outer, "host_sample", return_value=host), patch.object(outer, "event") as seen,
              self.assertRaisesRegex(outer.SupervisorError, "headroom floor")):
            outer.admission_sample(scope, disk, None, limits, initial=True, expected_claim_ceiling=8 * outer.MIB,
                                   stream=stream, stage="before_go")
        self.assertIsNone(seen.call_args.kwargs["live_unused_claims_bytes"])
        self.assertIsNone(seen.call_args.kwargs["live_claim_adjusted_headroom_bytes"])

    def test_unsupported_landlock_is_a_hard_rejection_before_a_reader(self):
        libc = SimpleNamespace(syscall=Mock(return_value=2))
        with (patch.object(outer.platform, "machine", return_value="x86_64"),
              self.assertRaisesRegex(outer.SupervisorError, "ABI 3")):
            outer.landlock_abi(libc)
        libc.syscall.assert_called_once_with(outer.LANDLOCK_CREATE, None, 0, outer.LANDLOCK_RULESET_VERSION)
        self.assertEqual(outer.ctypes.sizeof(outer.PathBeneath), 12)

    def test_null_device_is_an_explicit_reader_only_plan_opt_in(self):
        for entry in (plan("postcheck"), mcp_plan()):
            entry["postcheck"]["allow_null_device"] = True
            outer.validate_plan(entry)
            entry["postcheck"]["allow_null_device"] = "/dev/null"
            with self.assertRaisesRegex(outer.SupervisorError, "explicit Plane UI or MCP"):
                outer.validate_plan(entry)
        entry = plan("postcheck")
        entry["postcheck"].update(kind="tree-capture", allow_null_device=True)
        with self.assertRaisesRegex(outer.SupervisorError, "explicit Plane UI or MCP"):
            outer.validate_plan(entry)

    def test_landlock_null_device_grants_only_one_write_bit_on_the_verified_fd(self):
        for opt_in, dev_type in ((False, stat.S_IFCHR), (True, stat.S_IFCHR), (True, stat.S_IFREG)):
            with self.subTest(opt_in=opt_in, dev_type=dev_type):
                rules = []

                def syscall(code, *args):
                    if code == outer.LANDLOCK_CREATE:
                        return 31
                    if code == outer.LANDLOCK_ADD:
                        self.assertEqual((args[0], args[1], args[3]), (31, outer.LANDLOCK_PATH_BENEATH, 0))
                        record = args[2]._obj
                        rules.append((record.parent_fd, record.allowed_access))
                    return 0

                libc = SimpleNamespace(syscall=syscall, prctl=lambda *_: 0)
                null = SimpleNamespace(st_uid=0, st_mode=dev_type, st_rdev=os.makedev(1, 3))
                with (patch.object(outer.ctypes, "CDLL", return_value=libc),
                      patch.object(outer, "landlock_abi", return_value=7),
                      patch.object(outer.os, "open", side_effect=[4, 5, 6, 7]) as opened,
                      patch.object(outer.os, "fstat", return_value=null), patch.object(outer.os, "close")):
                    args = ([Path("/checked/python")], [Path("/private/scratch")])
                    if dev_type != stat.S_IFCHR:
                        with self.assertRaisesRegex(outer.SupervisorError, "character device 1:3"):
                            outer.landlock_setup(*args, allow_null_device=opt_in)
                    else:
                        outer.landlock_setup(*args, allow_null_device=opt_in)
                    if opt_in:
                        self.assertEqual(opened.call_args.args[0], "null")
                        self.assertEqual(opened.call_args.kwargs, {"dir_fd": 6})
                    expected = [(4, outer.EXECUTE), (5, outer.WRITE_GUARD)]
                    if opt_in and dev_type == stat.S_IFCHR:
                        expected.append((7, 1 << 1))
                    self.assertEqual(rules, expected)

    def test_go_frame_uses_the_single_packet_contract(self):
        channel = SimpleNamespace(send=Mock(return_value=3))
        self.assertTrue(outer.send_frame(channel, b"GO\n"))
        channel.send.assert_called_once_with(b"GO\n")
        channel.send.side_effect = BrokenPipeError
        self.assertFalse(outer.send_frame(channel, b"STOP\n"))

    def test_m9_monitor_source_rejects_modified_bytes_before_execution(self):
        with (patch.object(outer.subprocess, "check_output", return_value=b"raise AssertionError('bad source')") as git,
              self.assertRaisesRegex(outer.SupervisorError, "helper digest differs")):
            outer.load_monitor("synthetic-git")
        self.assertEqual(git.call_args.args[0], ("synthetic-git", "show", f"{outer.M9_REV}:{outer.MONITOR_PATH}"))

    def test_unknown_survivor_holds_cleanup_without_any_signal(self):
        rows = [{"pid": 101, "start_ticks": 20, "owned": True}, {"pid": 102, "start_ticks": 21, "owned": False}]
        snapshot = {"members": [101, 102], "observed": rows, "unknown_pids": [102], "escaped_pids": []}
        scope = SimpleNamespace(supervisor=SimpleNamespace(pid=101), sample=Mock(return_value=snapshot), reap=Mock(),
                                signal_owned=Mock())
        report = Mock()
        ticks = iter((0, 2 * outer.NS, 2 * outer.NS, 3 * outer.NS))
        with (patch.object(outer, "event", report), patch.object(outer, "sleep"),
              patch.object(outer, "monotonic_ns", side_effect=lambda: next(ticks))):
            clean = outer.drain_scope(scope, None, None, limits={"cleanup_s": 1, "escalation_s": 2, "sample_s": .5},
                                      stream=Mock(), reason="test stop", window=SimpleNamespace(observe=lambda: None))
        self.assertFalse(clean)
        scope.signal_owned.assert_not_called()
        self.assertEqual(report.call_args.kwargs["unknown_pids"], [102])

    def test_reader_arguments_are_generated_from_typed_fields_only(self):
        value = plan("postcheck")
        value["postcheck"]["argv"] = ["--arm-root", "/substituted"]
        with self.assertRaisesRegex(ValueError, "read-only command fields"):
            outer.validate_plan(value)
        post = plan("postcheck")["postcheck"]
        capture = {"run": Path("/verified/run"), "directory": Path("/verified/capture"),
                   "expected_path": Path("/verified/expected.json"), "expected_sha": PIN}
        argv = outer.reader_argv("plane-ui", Path("/private/reader"), capture, Path("/verified/arm"), post,
                                 prior=(Path("/reviewed/tree.json"), PIN, {}),
                                 runtime=Path("/reviewed/runtime.json"), linux_git=Path("/usr/bin/git"))
        self.assertEqual(argv[:3], ["/verified/run", "/verified/capture", "/private/reader/ui"])
        flags = argv[3::2]
        self.assertEqual(len(set(flags)), len(flags))
        self.assertEqual(dict(zip(flags, argv[4::2]))["--arm-root"], "/verified/arm")
        self.assertEqual(dict(zip(flags, argv[4::2]))["--tree-receipt"], "/reviewed/tree.json")
        self.assertEqual(dict(zip(flags, argv[4::2]))["--git"], "/usr/bin/git")
        capture_args = outer.reader_argv("tree-capture", Path("/private/reader"), capture, Path("/arm"), post)
        self.assertEqual(capture_args[2:6], ["--expected", "/verified/expected.json", "--expected-sha256", PIN])

    def test_migrated_live_identity_is_latched_even_if_it_returns(self):
        scope = outer.Scope.__new__(outer.Scope)
        scope.known = {(101, 20), (102, 21)}
        scope.migrated = {}
        scope.supervisor = SimpleNamespace(pid=101)
        scope.group = {"path": "/own.scope"}
        scope.monitor = SimpleNamespace(process_stat=Mock(return_value=SimpleNamespace(
            identity=SimpleNamespace(pid=102, start_ticks=21), state="S")))
        with patch.object(outer, "member_group", return_value="/unrelated.scope"):
            self.assertEqual(scope.escaped({101}), [{"pid": 102, "start_ticks": 21, "observed_group": "/unrelated.scope"}])
        self.assertTrue(scope.escaped({101, 102}))

    def test_terminal_promotion_demotes_stop_during_atomic_link(self):
        with TemporaryDirectory() as private:
            output = Path(private)
            stop = Event()
            window = outer.Window(stop, 60)
            original_link = outer.os.link

            def stopped_after_link(source, target):
                original_link(source, target)
                stop.set()

            with patch.object(outer.os, "link", side_effect=stopped_after_link):
                status, sha = outer.seal_terminal(output, plan(), PIN, {"status": "completed"}, window,
                                                  final_gate=lambda: {"synthetic_resource_sample": True})
            self.assertEqual(status, "held")
            sealed = outer.preflight.owned_json(output, "supervisor-receipt.json", sha)
            self.assertEqual(sealed["result"], {
                "status": "held", "failure": "operator_stop",
                "final_resource_sample": {"synthetic_resource_sample": True},
            })

    def test_deadline_remains_latched_across_postflight(self):
        stopped = Event()
        with patch.object(outer, "monotonic_ns", return_value=100):
            window = outer.Window(stopped, 1)
        with patch.object(outer, "monotonic_ns", return_value=window.deadline + 1):
            self.assertEqual(window.observe(), "approved_window_expired")
        with patch.object(outer, "monotonic_ns", return_value=101), self.assertRaisesRegex(
                outer.SupervisorError, "approved_window_expired"):
            window.check()

    def test_tree_receipt_is_sealed_and_must_match_the_reviewed_capture(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            reader = root / "reader"
            reader.mkdir()
            original = {"result_sha256": PIN}
            run = root / "saved-run"
            body = {"schema": "fw-m7-stock-tree-receipt-v1", "mode": "capture", "identity": original,
                    "root": str(run), "inventory": {"result.json": {"sha256": PIN}},
                    "flushed": {"files": 1, "run": True, "runs_parent": True, "design_parent": True}}
            public = {"schema": "fw-m7-stock-tree-public-v1", "mode": "capture", "status": "verified",
                      "post_receipt_flush": body["flushed"]}
            seal = outer.preflight.write_json(reader / "tree-receipt.json", body)
            outer.preflight.write_json(reader / "public.json", public)
            current = plan("postcheck")
            current["postcheck"]["kind"] = "tree-capture"
            captured = {"run": run, "expected": original}
            files = outer.reader_receipts(root, current, captured, None, {})
            self.assertEqual(files["reader/tree-receipt.json"]["sha256"], seal)
            captured["expected"] = {"result_sha256": "b" * 64}
            with self.assertRaisesRegex(outer.SupervisorError, "reviewed run"):
                outer.reader_receipts(root, current, captured, None, {})

    def test_linux_resolution_of_linked_repo_common_git(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            arm = root / "linked"
            metadata = root / "origin/.git/worktrees/wing"
            arm.mkdir()
            metadata.mkdir(parents=True)
            (arm / ".git").write_text(f"gitdir: {metadata}\n")
            (metadata / "commondir").write_text("../..\n")
            self.assertEqual(outer.linked_git_common(arm), root / "origin/.git")
            (metadata / "commondir").write_text("..\n")
            with self.assertRaisesRegex(outer.SupervisorError, "common Git directory"):
                outer.linked_git_common(arm)

    def test_writable_ancestor_migration_control_rejects_scope(self):
        scope = outer.Scope.__new__(outer.Scope)
        scope.path = Path("/sys/fs/cgroup/private.scope")
        accessible = Path("/sys/fs/cgroup/cgroup.procs")
        with (patch.object(outer.os, "geteuid", return_value=1000), patch.object(Path, "exists", return_value=True),
              patch.object(outer.os, "access", side_effect=lambda path, *_args, **_kw: path == accessible),
              self.assertRaisesRegex(outer.SupervisorError, "undelegated scope")):
            scope.check_undelegated()

    def test_actual_tree_reader_path_matches_reviewed_raw_pin(self):
        actual = outer.HERE / "verify_tree.py"
        post = {"kind": "tree-capture", "script": {"path": str(actual), "sha256": outer.TREE_READER_SHA}}
        self.assertEqual(outer.reviewed_reader_script(post), actual)
        with TemporaryDirectory() as directory:
            alias = Path(directory) / actual.name
            raw = actual.read_bytes()
            self.assertNotIn(b"\r", raw)
            alias.write_bytes(raw)
            with self.assertRaisesRegex(outer.SupervisorError, "path differs"):
                outer.reviewed_reader_script(post | {"script": post["script"] | {"path": str(alias)}})
            alias.write_bytes(raw.replace(b"\n", b"\r\n"))
            with patch.object(outer, "HERE", alias.parent), self.assertRaisesRegex(ValueError, "artifact bytes changed"):
                outer.reviewed_reader_script(post | {"script": post["script"] | {"path": str(alias)}})

    def test_final_live_resource_failures_hold_terminal_promotion(self):
        cases = ("memory_max", "oom", "swap", "ext4_backing_floor", "host_pressure", "host_headroom")
        for case in (*cases, "ok"):
            with self.subTest(case=case), TemporaryDirectory() as directory:
                output = Path(directory)
                limits = plan()["limits"]
                sample = {"members": [101], "unknown_pids": [], "escaped_pids": [], "complete": True,
                          "swap_current_bytes": int(case == "swap"), "memory_current_bytes": 100,
                          "memory_event_deltas": {"max": int(case == "memory_max"), "oom": int(case == "oom")}}
                scope = SimpleNamespace(sample=lambda: sample, supervisor=SimpleNamespace(pid=101))
                disk = SimpleNamespace(sample=Mock(return_value={"passes": case != "ext4_backing_floor"}))
                monitor = SimpleNamespace()
                lease = SimpleNamespace(check=Mock())
                window = outer.Window(Event(), 30)
                host = dict(host_available_bytes=1 if case == "host_headroom" else outer.MEMORY,
                            pressure={"memory": {"full": {"avg10": 90 if case == "host_pressure" else 0}}})
                gate = lambda: outer.verify_final_admission(scope, disk, monitor, limits, lease, window)
                with patch.object(outer, "host_sample", return_value=host):
                    status, sha = outer.seal_terminal(output, plan(), PIN, {"status": "completed", "cleanup_verified": True},
                                                      window, final_gate=gate)
                receipt = outer.preflight.owned_json(output, "supervisor-receipt.json", sha)
                disk.sample.assert_called_once_with(initial=False)
                if case == "ok":
                    self.assertEqual(status, "completed")
                    self.assertEqual(receipt["result"]["final_resource_sample"]["stage"], "terminal_promotion")
                else:
                    self.assertEqual(status, "held")
                    self.assertIn("final_admission_failure", receipt["result"])
                    self.assertTrue(receipt["result"]["cleanup_verified"])

    def test_nonregular_reservation_marker_is_rejected_before_helper_read(self):
        with TemporaryDirectory() as directory:
            lock = Path(directory)
            outer.os.mkfifo(lock / "owner.json")
            with patch.object(outer, "load_linux_holder") as load:
                with self.assertRaisesRegex(outer.SupervisorError, "not a regular file"):
                    outer.Lease({"path": str(lock)}, object(), "/usr/bin/git", common=lock)
                load.assert_not_called()

    def test_mcp_plan_and_command_admit_only_exact_reader_roles(self):
        value = mcp_plan()
        outer.validate_plan(value, probe_only=True)
        post = value["postcheck"]
        argv = outer.reader_argv(
            "mcp-reader", Path("/private/reader"), {"run": Path("/verified/run"), "directory": Path("/verified/capture")},
            Path("/verified/arm"), post, prior=(Path("/verified/tree"), PIN), protocol=Path("/reviewed/protocol"),
        )
        self.assertEqual(argv, [
            "/verified/run", "/verified/capture", "/private/reader/mcp",
            "--arm-root", "/verified/arm", "--capture-sha256", PIN, "--tree-receipt", "/verified/tree",
            "--tree-sha256", PIN, "--read-protocol", "/reviewed/protocol", "--read-protocol-sha256", PIN,
        ])
        for role in ("linux_git", "chromium", "avl"):
            extra = deepcopy(value)
            extra["postcheck"]["exec_files"][role] = {}
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "reviewed reader roles"):
                outer.validate_plan(extra)
        post["inputs"]["argv"] = ["--tree-sha256", "extra"]
        with self.assertRaisesRegex(ValueError, "typed reader inputs"):
            outer.validate_plan(value)

    def test_separate_ui_only_and_pre_submission_requires_explicit_probe(self):
        value = plan("postcheck")
        post = value["postcheck"]
        ui_environment = {"path": "/reviewed/ui-environment.json", "sha256": PIN}
        post["inputs"]["ui_environment"] = ui_environment
        outer.validate_plan(value)
        post.update(controller_capture=None, controller_capture_sha256=None, submission_supervisor=None)
        post["inputs"]["prior_tree_supervisor"] = None
        outer.validate_plan(value, probe_only=True)
        with self.assertRaisesRegex(ValueError, "separate UI confinement probe"):
            outer.validate_plan(value)
        for key in ("controller_capture", "controller_capture_sha256", "submission_supervisor"):
            changed = deepcopy(value)
            changed["postcheck"][key] = PIN
            with self.assertRaises(ValueError):
                outer.validate_plan(changed, probe_only=True)
        changed = deepcopy(value)
        changed["postcheck"]["inputs"]["prior_tree_supervisor"] = {}
        with self.assertRaisesRegex(ValueError, "separate UI confinement probe"):
            outer.validate_plan(changed, probe_only=True)
        changed = mcp_plan()
        changed["postcheck"]["inputs"]["ui_environment"] = ui_environment
        with self.assertRaisesRegex(ValueError, "typed reader inputs"):
            outer.validate_plan(changed, probe_only=True)

    @skipUnless(sys.platform == "linux", "Synthetic links and private Linux venv")
    def test_separate_ui_requires_same_real_python_and_exact_inventories(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            service = root / "service"
            ui = root / "ui"
            browser = root / "browser"
            base = root / "cpython/bin"
            browser.mkdir()
            base.mkdir(parents=True)
            (base / "python3.12").write_bytes(b"synthetic interpreter")
            (base / "python3.12").chmod(0o700)
            for venv in (service, ui):
                venv.mkdir(mode=0o700)
                (venv / "bin").mkdir()
                (venv / "bin/python").symlink_to(base / "python3.12")
            config = ui / "pyvenv.cfg"
            config.write_text(f"home = {base}\ninclude-system-site-packages = false\n")
            site = ui / "lib/python3.12/site-packages"
            for pkg in ("mcp", "planeopt", "playwright", "cfd"):
                (site / pkg).mkdir(parents=True)
                (site / pkg / "__init__.py").write_bytes(pkg.encode())
            chromium = browser / "chrome"
            chromium.write_bytes(b"synthetic browser")
            wheel = root / "optimizer.whl"
            with ZipFile(wheel, "w") as archive:
                archive.writestr("planeopt/__init__.py", b"planeopt")

            def pin(path):
                return {"path": str(path), "sha256": outer.preflight.checksum(path)}

            deployment = {"python": pin(service / "bin/python"), "wheel": pin(wheel),
                          "client_mcp": pin(site / "mcp/__init__.py")}
            python = pin(ui / "bin/python")
            settings = dict.fromkeys(outer.UI_RUNTIME_FIELDS, PIN)
            settings.update(chromium=str(chromium), cfd_origin=str(site / "cfd/__init__.py"),
                            playwright_origin=str(site / "playwright/__init__.py"))
            binding = root / "environment.json"
            environment = {"schema": outer.UI_ENVIRONMENT, "python": python,
                           "site_inventory_sha256": outer.preflight.digest(outer.preflight.canonical(
                               outer.preflight.isolated_inventory({"python": python}))),
                           "browser_inventory_sha256": outer.preflight.digest(outer.preflight.canonical(
                               outer.preflight.folder_inventory(browser)))}
            outer.preflight.write_json(binding, environment)
            post = {"inputs": {"ui_environment": pin(binding)}, "exec_files": {"python": python}}

            def check():
                return outer.separate_ui_environment(post, deployment, service / "bin/python", settings,
                                                     root / "arm", root / "out")

            with patch.object(outer.preflight, "WHEEL", deployment["wheel"]["sha256"]):
                self.assertEqual(check()[0], ui / "bin/python")
                shadows = ("bin/pyvenv.cfg", "pybuilddir.txt", "bin/pybuilddir.txt", "lib/python312.zip",
                           "lib/python3.12/site.py", "lib/python3.12/encodings/__init__.py",
                           "lib/python3.12/lib-dynload/_example.so", "bin/python3")
                for name in shadows:
                    with self.subTest(startup_shadow=name):
                        shadow = ui / name
                        shadow.parent.mkdir(parents=True, exist_ok=True)
                        shadow.write_bytes(b"unsealed startup shadow")
                        try:
                            with self.assertRaisesRegex(ValueError, "startup layout"):
                                check()
                        finally:
                            shadow.unlink()
                            if shadow.parent not in (ui, ui / "bin", ui / "lib", site.parent):
                                shadow.parent.rmdir()
                lib64 = ui / "lib64"
                lib64.symlink_to(ui / "lib")
                with self.assertRaisesRegex(ValueError, "startup layout"):
                    check()
                lib64.unlink()
                other = base / "other-python"
                other.write_bytes((base / "python3.12").read_bytes())
                other.chmod(0o700)
                (ui / "bin/python").unlink()
                (ui / "bin/python").symlink_to(other)
                with self.assertRaisesRegex(ValueError, "link directly"):
                    check()
                (ui / "bin/python").unlink()
                (ui / "bin/python").symlink_to(service / "bin/python")
                with self.assertRaisesRegex(ValueError, "link directly"):
                    check()
                (ui / "bin/python").unlink()
                (ui / "bin/python").symlink_to(base / "python3.12")
                approved_config = config.read_text()
                for changed in (approved_config.replace("false", "true"),
                                approved_config + "Include-System-Site-Packages = true\n",
                                approved_config + "HOME = /unreviewed\n",
                                approved_config + "unknown = value\n"):
                    with self.subTest(startup_configuration=changed):
                        config.write_text(changed)
                        with self.assertRaisesRegex(ValueError, "unique approved keys with system packages disabled"):
                            check()
                config.write_text(approved_config)
                library = site / "cfd/__init__.py"
                library.write_bytes(b"changed cfd payload")
                with self.assertRaisesRegex(ValueError, "reviewed inventory"):
                    check()
                library.write_bytes(b"cfd")
                chromium.write_bytes(b"changed browser payload")
                with self.assertRaisesRegex(ValueError, "reviewed inventory"):
                    check()

    def test_early_ui_probe_reuses_registered_guest_backing_without_windows(self):
        value = plan("postcheck")
        post = value["postcheck"]
        post.update(controller_capture=None, controller_capture_sha256=None, submission_supervisor=None)
        post["inputs"].update(prior_tree_supervisor=None, ui_environment={"path": "/reviewed/ui-env", "sha256": PIN})
        prepared = {"deployment": {"client_bytecode_root": "/reviewed/service-cache"}}
        scope = Mock(trusted=None, inode=(2, 3))
        scope.supervisor.pid = 42
        scope.sample.return_value = {"complete": True, "escaped_pids": [], "members": [42]}
        disk = Mock()
        disk.review_probe_backing.return_value = {"binding_sha256": PIN, "mount_device": 2, "mount_inode": 3}
        finalize = Mock(return_value="probe terminal")
        with (patch.object(outer, "original_registration", return_value=(None, prepared, {}, {})),
              patch.object(outer, "load_controller"), patch.object(outer, "load_monitor"),
              patch.object(outer.preflight, "verify_python_context"), patch.object(outer.preflight, "artifact",
                           return_value=Path("/usr/bin/git")), patch.object(outer, "linux_elf", return_value=True),
              patch.object(outer, "linked_git_common"), patch.object(outer, "Scope", return_value=scope),
              patch.object(outer, "Lease"), patch.object(outer, "Disk", return_value=disk),
              patch.object(outer, "previous_supervision") as previous, patch.object(outer, "event"),
              patch.object(outer, "become_subreaper"), patch.object(outer, "postcheck_mode",
                           return_value={"status": "completed", "cleanup_verified": True, "mode": "probe-only"})):
            self.assertEqual(outer.supervise(value, None, None, Mock(), probe_only=True, finalize=finalize),
                             "probe terminal")
        self.assertEqual(disk.review_probe_backing.call_count, 2)
        previous.assert_not_called()
        disk.windows.assert_not_called()
        self.assertNotIn("backing_after_children", finalize.call_args.args[0])

    def test_early_ui_restriction_probe_emits_no_reader_evidence(self):
        value = plan("postcheck")
        post = value["postcheck"]
        post.update(controller_capture=None, controller_capture_sha256=None, submission_supervisor=None)
        post["inputs"].update(prior_tree_supervisor=None, ui_environment={"path": "/reviewed/ui-env", "sha256": PIN})
        with TemporaryDirectory() as directory:
            output = Path(directory)
            permitted = output / "tmp/probe-write-control"

            def mock_run(_launch, **binding):
                self.assertEqual(binding["name"], "postcheck_restriction_probe")
                permitted.write_bytes(b"permitted")
                return {"status": "completed", "cleanup_verified": True}

            with (patch.object(outer, "landlock_abi", return_value=3),
                  patch.object(outer, "capture_reader",
                               return_value=(Path("/venv/bin/python"), None, [], None, None, None, {"spec": {}})),
                  patch.object(outer, "probe_arguments", return_value=([], output / "denied", permitted)),
                  patch.object(outer, "run_leader", side_effect=mock_run) as run,
                  patch.object(outer, "reader_receipts") as receipts):
                result = outer.postcheck_mode(value, {}, {}, {}, None, output, None, None, None,
                                              None, None, Mock(), None, probe_only=True)
                self.assertEqual(result["mode"], "probe-only")
                self.assertNotIn("reader_kind", result)
                self.assertNotIn("controller_capture_sha256", result)
                self.assertEqual(run.call_count, 1)
                receipts.assert_not_called()
                proof = outer.preflight.read_json(output / "restriction-proof.json", result["restriction_proof_sha256"])
                self.assertTrue(proof["ui_isolated_startup_verified"])
                self.assertEqual(proof["ui_environment_sha256"], PIN)

    def test_ui_and_mcp_reject_substituted_mount_helper_before_reader_admission(self):
        raw = (outer.HERE / "verify_tree.py").read_bytes()
        for kind in ("plane-ui", "mcp-reader"):
            self.assertEqual(outer.reviewed_mount_helper(kind), outer.HERE / "verify_tree.py")
            with self.subTest(kind=kind), TemporaryDirectory() as directory:
                here = Path(directory)
                helper = here / "verify_tree.py"
                value = mcp_plan() if kind == "mcp-reader" else plan("postcheck")
                with patch.object(outer, "HERE", here), patch.object(outer, "checked_capture") as capture:
                    helper.write_bytes(raw + b"# substituted\n")
                    with self.assertRaisesRegex(ValueError, "artifact bytes changed"):
                        outer.capture_reader(value, None, {"deployment": {}}, None, None, None, None)
                    helper.unlink()
                    replacement = here / "replacement.py"
                    replacement.write_bytes(raw)
                    helper.symlink_to(replacement)
                    with self.assertRaisesRegex(ValueError, "script path differs"):
                        outer.capture_reader(value, None, {"deployment": {}}, None, None, None, None)
                    capture.assert_not_called()

    def test_reviewed_mcp_reader_requires_exact_git_blob(self):
        driver = outer.HERE / "mcp_readback.py"
        self.assertEqual(outer.reviewed_reader_script({"kind": "mcp-reader", "script": {
            "path": str(driver), "sha256": outer.MCP_READER_SHA,
        }}), driver)
        with TemporaryDirectory() as directory, patch.object(outer, "HERE", Path(directory)):
            substitute = outer.HERE / driver.name
            substitute.write_bytes(driver.read_bytes() + b"# substituted\n")
            with self.assertRaisesRegex(ValueError, "MCP reader differs"):
                outer.reviewed_reader_script({"kind": "mcp-reader", "script": {
                    "path": str(substitute), "sha256": outer.preflight.checksum(substitute),
                }})

    def test_registered_ui_importer_uses_its_canonical_export_file(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            importer = root / "export/plane_ui/optimizer_results.py"
            importer.parent.mkdir(parents=True)
            importer.write_bytes(b"raw canonical importer\n")
            pin = {"path": str(importer), "sha256": outer.preflight.checksum(importer)}
            self.assertEqual(outer.reviewed_ui_importer(pin), importer)

            alias = root / "alias/plane_ui/optimizer_results.py"
            alias.parent.mkdir(parents=True)
            alias.symlink_to(importer)
            with self.assertRaisesRegex(ValueError, "canonical file"):
                outer.reviewed_ui_importer(pin | {"path": str(alias)})
            bad_owner = root / "optimizer_results.py"
            bad_owner.write_bytes(importer.read_bytes())
            with self.assertRaisesRegex(ValueError, "canonical file"):
                outer.reviewed_ui_importer(pin | {"path": str(bad_owner)})
            importer.write_bytes(b"raw canonical importer\r\n")
            with self.assertRaisesRegex(ValueError, "artifact bytes changed"):
                outer.reviewed_ui_importer(pin)

    def test_mcp_admission_binds_reviewed_protocol_to_original_startup_bytes(self):
        with TemporaryDirectory() as directory:
            arm = Path(directory)
            capture = arm / "capture"
            capture.mkdir()
            value = mcp_plan()
            prepared = {"deployment": {"plane_ui_driver": {
                "path": str(outer.HERE / "ui_readback.py"), "sha256": "a98ae85318a10f52b899374064f064e090afb3cacaf1828f941af39a33484113",
            }}, "deployment_sha256": PIN}
            value["registration_sha256"] = outer.preflight.write_json(
                arm / "registration.json", {"prepared_sha256": PIN, "preview_receipt_sha256": PIN},
            )
            protocol = dict(schema=outer.MCP_PROTOCOL, methods=["get_evaluation"], page_rows=17, raw_chunk_bytes=16384,
                            max_frame_bytes=128 * outer.MIB, max_requests=2048, rpc_timeout_s=120)
            captured = {"directory": capture, "artifacts": {}}
            for name, field in outer.MCP_HANDSHAKE.items():
                path = capture / name
                sha = outer.preflight.write_json(path, {"test": name})
                protocol[field] = sha
                captured["artifacts"][name] = {"sha256": sha, "bytes": path.stat().st_size}
            path = arm / "protocol.json"

            def bind(document):
                path.unlink(missing_ok=True)
                value["postcheck"]["inputs"]["read_protocol"] = {
                    "path": str(path), "sha256": outer.preflight.write_json(path, document),
                }

            bind(protocol | {"initialize_sha256": PIN})
            with self.assertRaisesRegex(ValueError, "original initialize and tools/list"):
                outer.mcp_reader_inputs(value, arm, prepared, captured)
            bind(protocol)
            self.assertEqual(outer.mcp_reader_inputs(value, arm, prepared, captured), path)
            self.assertEqual(captured["mcp_pins"]["server_tools_sha256"], protocol["server_tools_sha256"])
            (capture / "server-tools.json").write_bytes(b"substituted bytes")
            with self.assertRaisesRegex(ValueError, "handshake evidence changed"):
                outer.mcp_reader_inputs(value, arm, prepared, captured)

    def test_mcp_receipt_binds_exact_session_and_all_artifacts(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            base = output / "reader/mcp"
            exports = base / "exports"
            exports.mkdir(parents=True)
            pin = outer.preflight.write_json
            value = mcp_plan()
            source = {"pid": 123, "start_ticks": 5321, "started": {"monotonic_ns": 421}, "exit_status": 0}
            configuration = {"id": "stock-direct-v2", "fingerprint": PIN}
            expected = {"run_id": "fw_routine-" + "0" * 32, "revision": "b19", "configuration": configuration["id"],
                        "configuration_fingerprint": PIN, "result_sha256": PIN, "model_sha256": PIN}
            captured = {"run": output / "run", "expected": expected}
            body = {"schema": "fw-m7-stock-mcp-readback-v1", "run_id": expected["run_id"], "wing": "b19",
                    "configuration": configuration, "result_sha256": PIN, "model_sha256": PIN,
                    "controller_capture_sha256": PIN, "tree_receipt_sha256": PIN, "read_protocol_sha256": PIN,
                    "driver_sha256": outer.MCP_READER_SHA, "python_sha256": PIN,
                    "claims": {"sampled_roles": 28}, "started": {}, "sealed": {},
                    "stdio": {"eof": True, "server": source, "calls": 1, "frames_from_client": 4,
                              "frames_from_server": 3, "independent_cleanup_receipt_required": True}}
            seals = dict.fromkeys(("registration_sha256", "prepared_sha256", "deployment_sha256",
                                  "preview_receipt_sha256"), PIN)
            seals["initialize_sha256"] = pin(base / "initialize.json", {"protocolVersion": "test"})
            seals["server_tools_sha256"] = pin(base / "server-tools.json", {"tools": []})
            captured["mcp_pins"] = seals
            body.update(seals)
            pin(base / "server-start.json", source)
            pin(base / "public.json", {"schema": "fw-m7-stock-mcp-public-v1", "wing": "b19",
                                       "configuration": configuration["id"], "independent_cleanup_receipt_required": True,
                                       **body["claims"]})
            for name in ("server.stderr", "client.jsonl", "server.jsonl", "wire-clocks.jsonl"):
                (base / name).write_bytes(b"synthetic evidence")
            pin(exports / "joins.json", {"joins": []})
            artifacts = {*outer.MCP_TRANSCRIPT, *outer.MCP_HANDSHAKE, "exports/joins.json"}
            body["artifacts_sha256"] = {name: outer.preflight.checksum(base / name) for name in artifacts}
            path = base / "mcp-readback.json"

            def receipts():
                return outer.reader_receipts(output, value, captured, (None, PIN, None),
                                             {"deployment": {"python": {"sha256": PIN}}})

            def publish(receipt):
                path.unlink(missing_ok=True)
                pin(path, receipt)

            publish(body)
            self.assertEqual(set(receipts()), {f"reader/mcp/{name}" for name in artifacts | {path.name}})
            for field in ("tree_receipt_sha256", "read_protocol_sha256", "initialize_sha256", "driver_sha256"):
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Produced MCP receipt"):
                    publish(body | {field: "b" * 64})
                    receipts()
            publish(body | {"stdio": body["stdio"] | {"eof": False}})
            with self.assertRaisesRegex(ValueError, "orderly local stdio"):
                receipts()
            publish(body | {"stdio": body["stdio"] | {"server": source | {"exit_status": False}}})
            with self.assertRaisesRegex(ValueError, "orderly local stdio"):
                receipts()
            publish(body)
            (base / "server.jsonl").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "manifest"):
                receipts()

    def test_linux_holder_reuses_reviewed_utc_staleness_checks(self):
        source = "tools/fw_m7_faults.py"
        raw = (outer.REPO / source).read_bytes()
        digest = "04c50cab8d8d61fcacf3c755dc9ddb7a79a44318e0f22803b80ce688ea576c0c"
        controller = SimpleNamespace(HOLDER_PATH=source, HOLDER_REVISION="9e1d988a13f615187c75c8c95f19e3a7945024f8",
                                     HOLDER_SHA256=digest)
        with TemporaryDirectory() as directory:
            common = Path(directory)
            lock = common / "fw-solver-native.lock"
            lock.mkdir()
            marker = lock / "owner.json"
            marker.write_bytes(outer.preflight.canonical({"owner": "example", "host": socket.gethostname(),
                                                         "pid": 123, "start_utc": "2000-01-01T00:00:00+00:00"}))
            now = datetime.now(timezone.utc)
            psutil = SimpleNamespace(Process=lambda pid: SimpleNamespace(create_time=lambda: now.timestamp() - 1))
            calls = []

            def git_run(argv, **_):
                calls.append(argv)
                if argv[2] == "show":
                    return raw
                return str(common) + "\n"

            with (patch.object(outer.subprocess, "check_output", side_effect=git_run),
                  patch.dict(sys.modules, {"psutil": psutil})):
                helper = outer.load_linux_holder(controller, Path("/usr/bin/git"), common)
                helper._process_ticks = lambda _: 993
                with self.assertRaisesRegex(ValueError, "inconsistent"):
                    helper.require_reservation(lock, "example", "/usr/bin/git")
                marker.write_bytes(outer.preflight.canonical({"owner": "example", "host": socket.gethostname(),
                                                             "pid": 123, "start_utc": now.isoformat()}))
                self.assertEqual(helper.require_reservation(lock, "example", "/usr/bin/git")[-2:], (123, 993))
                target = common / "foreign.json"
                marker.rename(target)
                marker.symlink_to(target)
                with self.assertRaises(ValueError):
                    helper.require_reservation(lock, "example", "/usr/bin/git")
            self.assertTrue(all(argv[:2] == ("/usr/bin/git", f"--git-dir={common}") for argv in calls))


@skipUnless(sys.platform == "linux" and os.environ.get("FW_M7_TEST_KERNEL_AFFINITY") == "1",
            "Run separately under the reviewed 0-7 taskset without a workload")
class KernelAffinityControls(TestCase):
    def test_valid_setter_before_guard_and_denied_in_fork_exec_and_threads(self):
        cpus = set(outer.CPUS)
        self.assertEqual(os.sched_getaffinity(0), cpus)
        script = r"""
import errno, importlib.util, os, subprocess, sys
from pathlib import Path
from threading import Event, Thread

cpus = set(range(8))
def denied():
    if os.sched_getaffinity(0) != cpus:
        raise RuntimeError("initial thread or process affinity changed")
    for mask in (cpus, cpus | {8}):
        try:
            os.sched_setaffinity(0, mask)
        except OSError as error:
            if error.errno != errno.EPERM:
                raise
        else:
            raise RuntimeError("affinity setter unexpectedly succeeded")

# Baseline setter is a normally valid operation on a copy of the task's current mask.
os.sched_setaffinity(0, cpus)
spec = importlib.util.spec_from_file_location("stock_affinity_control", Path(sys.argv[1]))
supervisor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(supervisor)
guard = supervisor.lock_taskset(cpus)
denied()

child_check = "import errno,os\n" + sys.argv[2]
subprocess.run([sys.executable, "-I", "-B", "-S", "-c", child_check], check=True, timeout=10)
pid = os.fork()
if pid == 0:
    try:
        denied()
    except Exception:
        os._exit(1)
    os._exit(0)
_, status = os.waitpid(pid, 0)
if os.waitstatus_to_exitcode(status) != 0:
    raise RuntimeError("fork-only child did not inherit the guard")

entered = Event()
leave = Event()
errors = []
def check_thread():
    try:
        denied()
    except Exception as error:
        errors.append(error)
    finally:
        entered.set()
        leave.wait(4)

thread = Thread(target=check_thread)
thread.start()
try:
    if not entered.wait(4) or errors:
        raise RuntimeError("new thread did not inherit the guard")
    sample = supervisor.locked_threads(os.getpid(), cpus, guard["minimum_seccomp_filters"])
    if sample["sampled_threads"] != 2:
        raise RuntimeError("thread observation omitted a live thread")
finally:
    leave.set()
    thread.join()
"""
        child = """
cpus = set(range(8))
assert os.sched_getaffinity(0) == cpus
try:
    os.sched_setaffinity(0, cpus | {8})
except OSError as error:
    assert error.errno == errno.EPERM
else:
    raise RuntimeError('exec child affinity setter unexpectedly succeeded')
"""
        subprocess.run([sys.executable, "-I", "-B", "-S", "-c", script, str(Path(outer.__file__)), child],
                       check=True, timeout=20)
