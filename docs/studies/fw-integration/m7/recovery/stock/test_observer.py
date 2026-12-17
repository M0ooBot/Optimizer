"""Synthetic observer checks with no systemd, real cgroup, or live process queries."""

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
            unknown, moved = observer.watch_members(Path("/synthetic"), binding, known)
            self.assertEqual(unknown, [{"pid": 103, "start_ticks": 79}])
            self.assertEqual(moved, [{"pid": 102, "start_ticks": 78}])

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
