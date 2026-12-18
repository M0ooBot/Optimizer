"""Check the readback receipt join without starting Plane UI, Chromium or a solver."""

from base64 import urlsafe_b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import signal
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

import ui_readback as readback
import ui_prepare
import ui_launch_check


def write(path, value):
    raw = json.dumps(value).encode()
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


class ReceiptJoin(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.run_id = "fw_routine-" + "a" * 32
        design = root / "flying-wing-1"
        self.run = design / "runs" / self.run_id
        self.run.mkdir(parents=True)
        preview, receipt = root / "preview", root / "receipt"
        preview.mkdir()
        receipt.mkdir()
        self.args = SimpleNamespace(design=design, preview=preview, receipt=receipt)
        self.request = dict(preview=True, design_folder="flying-wing-1", candidate_revision="b06m7")
        self.grid = {"case_id": "warm.grid.01", "category": "grid", "condition": {"battery_x_m": .18}}
        rows = [self.grid]
        self.preview = dict(revision="b06m7", engine="fw-successor-routine-v1", cases=rows,
                            plan_fingerprint="plan", configuration={"id": "stock-direct-v2"})
        self.result = dict(self.preview, status="completed", run_id=self.run_id, result=str(self.run / "result.json"))
        self.saved_hash = write(self.run / "result.json", dict(self.result, schema="fw-routine-result-v1",
                                                               design_folder=design.name))
        self.driver = SimpleNamespace(decode=json.loads, bound_file=self.bound, encode=lambda value: json.dumps(value),
                                      named_catalog=lambda rows: {row["case_id"]: row for row in rows},
                                      RUN_ID=re.compile(r"fw_routine-[0-9a-f]{32}\Z"),
                                      ENGINE="fw-successor-routine-v1", FW1="flying-wing-1", WINGS={},
                                      progress_evidence=self.progress)
        self.args.preview_sha256, self.args.preview_delivery_sha256 = self.capture(
            preview, self.request, self.preview, "preview_ready")

    def bound(self, path, expected):
        self.assertEqual(readback.digest(path), expected)
        return path.read_bytes()

    def progress(self, saved, rows):
        self.assertEqual(self.driver.WINGS[saved["revision"]], 1)
        self.assertEqual([json.loads(row["message"])["sequence"] for row in rows], [1, 2])
        return {"complete_sources": [self.grid["case_id"]]}

    def capture(self, path, arguments, response, status, **other):
        request_sha = write(path / "request.json", {"name": "screen_design", "arguments": arguments})
        response_sha = write(path / "response.json", response)
        receipt = dict(schema="planeopt-fw-receipt-v1", status=status, tool="screen_design", request_sha256=request_sha,
                       response_sha256=response_sha, server_command=["planeopt"], server_cleanup_ok=True, **other)
        pin = write(path / "receipt.json", receipt)
        delivery = write(path / "delivery.json", dict(receipt_sha256=pin, receipt_deadline_missed=False))
        return pin, delivery

    def screen(self, *, ordinary=2, live=None):
        commit = dict(event="committed", sequence=2, run_id=self.run_id, status="completed",
                      result=str(self.run / "result.json"))
        frames = [dict(received_s=0, request_id=1, event={"event": "plan_ready", "sequence": 1}),
                  dict(received_s=1, request_id=ordinary, event={"event": "submitted", "sequence": 1}),
                  dict(received_s=2, request_id=ordinary, event=commit)]
        events = self.args.receipt / "events.jsonl"
        events.write_bytes(b"".join(json.dumps(frame).encode() + b"\n" for frame in frames))
        preview_pin = write(self.args.receipt / "pre_submit_preview.json", {"structuredContent": live or self.preview})
        self.args.receipt_sha256, self.args.delivery_sha256 = self.capture(
            self.args.receipt, dict(self.request, preview=False), self.result, "committed", commit_notice=commit,
            pre_submit_preview_sha256=preview_pin, saved_result_sha256=self.saved_hash,
            events_sha256=readback.digest(events),
        )

    def test_receipts_join_to_exact_run_and_ordinary_request(self):
        self.screen()
        record, root, hash_value, progress, grid, delivery = readback.bind_receipts(self.driver, self.args)
        self.assertEqual((record["run_id"], root, hash_value), (self.run_id, self.run, self.saved_hash))
        trace = readback.check_progress(self.driver, record, progress, grid)
        self.assertEqual(trace["complete_sources"], [self.grid["case_id"]])
        self.assertFalse(delivery["receipt_deadline_missed"])

    def test_unsealed_delivery_change_does_not_pass_unchanged_receipt(self):
        self.screen()
        write(self.args.receipt / "delivery.json", dict(receipt_sha256=self.args.receipt_sha256,
                                                        receipt_deadline_missed=True))
        with self.assertRaises(AssertionError):
            readback.bind_receipts(self.driver, self.args)

    def test_wrong_same_server_preview_is_rejected(self):
        self.screen(live=dict(self.preview, plan_fingerprint="substitute"))
        with self.assertRaisesRegex(ValueError, "same-server preview"):
            readback.bind_receipts(self.driver, self.args)

    def test_different_request_cannot_supply_commit_progress(self):
        self.screen(ordinary=3)
        with self.assertRaisesRegex(ValueError, "ordinary request"):
            readback.bind_receipts(self.driver, self.args)


class RuntimeCopy(TestCase):
    def test_distribution_verification_accounts_for_package_metadata_and_data(self):
        with TemporaryDirectory() as temporary:
            site = Path(temporary).resolve()
            roots = ("example", "example.dist-info", "example.data")
            for name in roots:
                (site / name).mkdir()
            payload = site / "example.data" / "asset.txt"
            payload.write_bytes(b"abc")
            pin = urlsafe_b64encode(sha256(b"abc").digest()).decode().rstrip("=")
            record = site / "example.dist-info" / "RECORD"
            record.write_text(f"example.data/asset.txt,sha256={pin},3\nexample.dist-info/RECORD,,\n")
            digest = readback.digest(record)
            ui_prepare.verify_distribution(readback, site, "example.dist-info", digest, roots)
            payload.write_bytes(b"def")
            with self.assertRaisesRegex(ValueError, "wheel member changed"):
                ui_prepare.verify_distribution(readback, site, "example.dist-info", digest, roots)

    def test_relocated_header_requires_the_original_record_bytes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            site = root / "site"
            metadata = "greenlet-3.5.6.dist-info"
            (site / metadata).mkdir(parents=True)
            (site / "greenlet").mkdir()
            header = root / "greenlet.h"
            header.write_bytes(b"header")
            pin = urlsafe_b64encode(sha256(b"header").digest()).decode().rstrip("=")
            record = site / metadata / "RECORD"
            record.write_text(f"{ui_prepare.GREENLET_HEADER_NAME},sha256={pin},6\n{metadata}/RECORD,,\n")
            inputs = (readback, site, metadata, readback.digest(record), ("greenlet", metadata))
            with self.assertRaisesRegex(ValueError, "Unexpected.*wheel member"):
                ui_prepare.verify_distribution(*inputs)
            relocated = {ui_prepare.GREENLET_HEADER_NAME: header}
            ui_prepare.verify_distribution(*inputs, relocated=relocated)
            header.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "wheel member changed"):
                ui_prepare.verify_distribution(*inputs, relocated=relocated)


class InstalledLaunchControl(TestCase):
    def test_portable_export_path_check_leaves_physical_units(self):
        self.assertFalse(readback.has_local_path({"columns": {"lift_per_span_n_m": "N/m"}, "rows": [12.5]}))
        self.assertTrue(readback.has_local_path({"rows": [{"comment": "Saved at /scratch/instance/point"}]}))
        self.assertTrue(readback.has_local_path({"rows": [{"comment": "Saved at C:\\private\\point"}]}))

    def test_installed_children_keep_the_guard_thread_settings(self):
        settings = dict.fromkeys(ui_launch_check.THREAD_LIMITS, "1")
        with patch.dict(ui_launch_check.os.environ, settings | {"HOME": "/local", "PYTHONPATH": "/other"}, clear=True):
            self.assertEqual(ui_launch_check.guarded_environment(), settings | {"HOME": "/local"})
        with patch.dict(ui_launch_check.os.environ, settings | {"OMP_NUM_THREADS": "4"}, clear=True):
            with self.assertRaisesRegex(ValueError, "math-thread settings"):
                ui_launch_check.guarded_environment()

    def test_both_high_band_power_off_roll_signs_join_browser_points(self):
        saved = {"run_id": "verified-run", "revision": "b06"}
        evidence = {"points": {"existing-case": {}}}

        def point(action, *, case_id):
            self.assertEqual(action, "get_operating_point")
            return {"run": saved, "case": {"case_id": case_id, "observation_verified": True,
                                          "dense_binding": None}}

        readback.add_roll_selections(point, saved, evidence)
        self.assertEqual(evidence["focused_roll_cases"], (
            "warm-expected.launch.initial.off.roll.minus.high", "warm-expected.launch.initial.off.roll.plus.high"))
        self.assertEqual(set(evidence["points"]), {"existing-case", *evidence["focused_roll_cases"]})

    def test_announced_address_must_bind_ipv4_loopback(self):
        self.assertIsNone(ui_launch_check.loopback_port("waiting\n"))
        self.assertEqual(ui_launch_check.loopback_port("Study window: http://127.0.0.1:41892/\n"), 41892)
        for address in ("http://0.0.0.0:41892/", "http://example.com:41892/", "http://127.0.0.1:65536/"):
            with self.subTest(address=address), self.assertRaisesRegex(ValueError, "loopback address"):
                ui_launch_check.loopback_port(f"Study window: {address}\n")

    @skipUnless(sys.platform == "linux", "Linux pidfd signal policy")
    def test_shutdown_records_sigint_only_when_sent_to_original_pidfd(self):
        server = Mock(pid=12)
        server.wait.return_value = 0
        original = dict(pid=12, start_ticks=6)
        with (patch.object(ui_launch_check, "pidfd_ready", side_effect=[False, True]),
              patch.object(ui_launch_check, "generation", return_value=original),
              patch.object(signal, "pidfd_send_signal", create=True) as send):
            cleanup = ui_launch_check.stop_server(server, 42, original)
            send.assert_called_once_with(42, signal.SIGINT)
            self.assertEqual(cleanup, dict(signals_sent=["SIGINT"], pidfd_exit_observed=True, server_returncode=0))
        with (patch.object(ui_launch_check, "pidfd_ready", return_value=True),
              patch.object(signal, "pidfd_send_signal", create=True) as send):
            cleanup = ui_launch_check.stop_server(server, 42, original)
            send.assert_not_called()
            self.assertEqual(cleanup["signals_sent"], [])

    @skipUnless(sys.platform == "linux", "Linux pidfd signal policy")
    def test_changed_server_generation_receives_no_signal(self):
        server = Mock(pid=12)
        with (patch.object(ui_launch_check, "pidfd_ready", return_value=False),
              patch.object(ui_launch_check, "generation", return_value={"pid": 12, "start_ticks": 7}),
              patch.object(signal, "pidfd_send_signal", create=True) as send):
            with self.assertRaisesRegex(ValueError, "generation changed"):
                ui_launch_check.stop_server(server, 42, {"pid": 12, "start_ticks": 6})
            send.assert_not_called()
