"""Synthetic observer checks with no systemd, real cgroup, or live process queries."""

from copy import deepcopy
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
            unknown, moved, affinity = observer.watch_members(Path("/synthetic"), binding, known)
            self.assertEqual(unknown, [{"pid": 103, "start_ticks": 79}])
            self.assertEqual(moved, [{"pid": 102, "start_ticks": 78}])
            self.assertEqual(affinity, {})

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

    def test_fallback_observer_checks_all_scope_members_and_binds_the_live_thread_sample(self):
        known = {(101, 77)}
        binding = {"group": "/job", "supervisor": {"pid": 101, "start_ticks": 77},
                   "affinity_policy": observer.stock.TASKSET_POLICY, "supervisor_affinity_filters": 2}
        rows = {101: {"ppid": 1, "start_ticks": 77}, 103: {"ppid": 101, "start_ticks": 79}}
        with (patch.object(observer, "read_members", return_value=set(rows)),
              patch.object(observer, "record_member", side_effect=lambda pid, _: rows[pid]),
              patch.object(observer.stock, "locked_threads", return_value={}) as threads):
            unknown, escaped, seen = observer.watch_members(Path("/synthetic"), binding, known)
            self.assertEqual((unknown, escaped, set(seen)), ([], [], {"101", "103"}))
            self.assertEqual({call.args[0] for call in threads.call_args_list}, {101, 103})
            threads.side_effect = observer.stock.SupervisorError("taskset drift")
            with self.assertRaisesRegex(ValueError, "taskset drift"):
                observer.watch_members(Path("/synthetic"), binding, known)

    def test_fallback_census_retries_churn_and_rejects_unidentified_survivors(self):
        root = {"pid": 101, "start_ticks": 77}
        binding = {"supervisor": root, "group": "/job", "affinity_policy": observer.stock.TASKSET_POLICY,
                   "supervisor_affinity_filters": 2}
        rows = {101: {"ppid": 1, "start_ticks": 77}, 103: {"ppid": 101, "start_ticks": 79}}
        with (patch.object(observer, "read_members", side_effect=[{101}, {101, 103}, {101, 103}]),
              patch.object(observer, "record_member", side_effect=lambda pid, _: rows[pid]),
              patch.object(observer.stock, "locked_threads", return_value={})):
            unknown, escaped, affinity = observer.watch_members(Path("/synthetic"), binding, {(101, 77)})
            self.assertEqual((unknown, escaped, set(affinity)), ([], [], {"101", "103"}))
        with (patch.object(observer, "read_members", return_value={101, 103}),
              patch.object(observer, "record_member", side_effect=lambda pid, _: rows.get(pid) if pid == 101 else None)):
            with self.assertRaisesRegex(ValueError, "could not be identified"):
                observer.watch_members(Path("/synthetic"), binding, {(101, 77)})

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
