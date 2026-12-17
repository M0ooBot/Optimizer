import json
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import destination_readback as readback
import readback_guard as guard


RUN = "fw_routine-" + "a" * 32


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(readback.canonical(value) + b"\n")


def page():
    return {
        "run_id": RUN, "case_id": readback.CASE, "evidence_id": readback.EVIDENCE,
        "first_row": 0, "total_rows": 32, "reduced_display": False,
        "columns": {"y_m": "m"}, "rows": [{"y_m": i / 10} for i in range(readback.LIMIT)],
    }


class ReadbackTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.logs, self.scratch = self.root / "logs", self.root / "scratch"
        self.scratch.mkdir()
        (self.scratch / readback.storage.SCRATCH_MARKER).write_bytes(readback.storage.SCRATCH_CONTENT)
        self.seal = {"original_file_count": 2795, "saved_result_sha256": "a" * 64, "scheduler_sha256": "b" * 64}
        self.attempt = {"publication": {"run_id": RUN, **self.seal}}

    def selections(self, first, invalid=False):
        outcomes = [{"method": name, "status": ("verified_offline" if i >= first else "failed")}
                    for i, name in enumerate(readback.METHODS)]
        save(self.logs / "block.json", {"block": "C-STORAGE-02", "outcomes": outcomes})
        for i in range(first, len(readback.METHODS)):
            method = readback.METHODS[i]
            method_root = self.scratch / method
            method_root.mkdir()
            (method_root / readback.storage.SCRATCH_MARKER).write_bytes(readback.storage.SCRATCH_CONTENT)
            (method_root / f"variant-{readback.storage.ATTEMPT}-{method}" / readback.DESIGN / "runs" / RUN
             ).mkdir(parents=True)
            sync = {"status": "syscalls_succeeded"}
            save(self.logs / method / "stdout.json", {
                "schema": "fw-m9-public-storage-variants-v1", "status": "verified_offline", "visibility": "renamed",
                "method": method, "attempt": readback.storage.ATTEMPT, "original_seal": self.seal, "fault": None,
                "windows_rename": {"receipt": "windows_process_exited_with_verified_lifecycle"},
                "durability": {"pre_rename": {"files": sync, "directories": sync}, "post_rename": sync},
                "reopen": {"status": "byte_inventory_verified", "files": 2795 if not invalid or i != first else 1},
            })
        selected = self.logs / readback.METHODS[first] / "stdout.json"
        pins = patch.multiple(readback, BLOCK_SHA=sha256((self.logs / "block.json").read_bytes()).hexdigest(),
                              ARM_SHA=sha256(selected.read_bytes()).hexdigest())
        pins.start()
        self.addCleanup(pins.stop)

    def test_first_verified_method_wins(self):
        self.selections(1)
        with patch.object(readback.storage, "bound_json", return_value=self.attempt):
            method, designs, route = readback.select_destination(self.logs, self.scratch, self.root / "a", self.seal)
        self.assertEqual(method, "chunked")
        self.assertEqual(route, designs / readback.DESIGN / "runs" / RUN)

    def test_invalid_first_receipt_does_not_fall_through(self):
        self.selections(1, invalid=True)
        with self.assertRaisesRegex(ValueError, "durable verified reopening"):
            readback.select_destination(self.logs, self.scratch, self.root / "a", self.seal)

    def test_changed_closed_receipt_fails_even_with_valid_shape(self):
        self.selections(1)
        arm = self.logs / "chunked" / "stdout.json"
        arm.write_bytes(arm.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "differs from review"):
            readback.select_destination(self.logs, self.scratch, self.root / "a", self.seal)

    def test_index_bytes_and_owner_are_bound(self):
        route = self.root / readback.DESIGN / "runs" / RUN
        scheduler = b'{"events":[]}\n'
        scheduler_sha = sha256(scheduler).hexdigest()
        save(route / "result.json", {
            "run_id": RUN, "design_folder": readback.DESIGN, "status": "completed", "schema": "fw-routine-result-v1",
            "scheduler_evidence": {"file": "scheduler.json", "sha256": scheduler_sha},
            "evidence_index": {readback.CASE: {}},
        })
        (route / "scheduler.json").write_bytes(scheduler)
        seal = {"saved_result_sha256": sha256((route / "result.json").read_bytes()).hexdigest(),
                "scheduler_sha256": scheduler_sha}
        self.assertEqual(readback.index_hashes(route, seal), seal)
        (route / "scheduler.json").write_bytes(b'{"events":{}}\n')
        with self.assertRaisesRegex(ValueError, "differ from seal"):
            readback.index_hashes(route, seal)

    def test_page_matches_exact_case_identity_and_bytes(self):
        self.assertEqual(readback.check_page(page(), page(), RUN)["rows"], readback.LIMIT)
        wrong = page() | {"case_id": "other"}
        with self.assertRaisesRegex(ValueError, "predeclared"):
            readback.check_page(wrong, wrong, RUN)
        with self.assertRaisesRegex(ValueError, "different saved pages"):
            readback.check_page(page(), wrong, RUN)

    def test_receipt_hash_binds_retained_response(self):
        request = b'{"request":"fixture"}\n'
        (self.logs).mkdir()
        (self.logs / "request.json").write_bytes(request)
        (self.logs / "events.jsonl").write_bytes(b"")
        save(self.logs / "response.json", page())
        raw = (self.logs / "response.json").read_bytes()
        save(self.logs / "receipt.json", {
            "schema": "fw-routine-client-receipt-v1", "tool": readback.REQUEST, "is_error": False,
            "progress_received_s": {}, "request_sha256": sha256(request).hexdigest(),
            "response_sha256": sha256(raw).hexdigest(),
        })
        self.assertEqual(readback.verify_client(self.logs, request), page())
        save(self.logs / "response.json", {"different": True})
        with self.assertRaisesRegex(ValueError, "differ from receipt"):
            readback.verify_client(self.logs, request)

    def test_bridge_receives_only_one_scoped_in_place_request(self):
        calls = []

        def see(folder, study, run, action, query):
            calls.append((folder, study, run, action, query))
            return page()

        with patch.dict(sys.modules, {"plane_ui.optimizer_results": SimpleNamespace(read_result=see)}), \
                patch.object(sys, "path", list(sys.path)):
            output = self.root / "raw.json"
            readback.ui_child(self.root, self.root, RUN, output)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:4], (self.root, {"design": readback.DESIGN, "runs": [{"id": RUN}]},
                                       {"id": RUN}, readback.REQUEST))
        self.assertEqual(readback.read_json(output), page())

    @unittest.skipUnless(sys.platform == "linux" and hasattr(os, "pidfd_open"), "Linux process guard")
    def test_timeout_reaps_server_in_separate_session(self):
        program = (
            "import subprocess, sys, time; from pathlib import Path; "
            "server = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], "
            "start_new_session=True); Path('server-pid').write_text(str(server.pid)); time.sleep(60)"
        )
        with self.assertRaises(subprocess.TimeoutExpired):
            guard.run_child([sys.executable, "-B", "-c", program], "tiny", self.root,
                            dict(os.environ), lambda: None, timeout=0.5)
        pid = int((self.root / "server-pid").read_text())
        self.assertFalse(Path(f"/proc/{pid}").exists())
        self.assertFalse(guard.children())
        self.assertIn("adopted_reaped", (self.root / "tiny-process.jsonl").read_text())


if __name__ == "__main__":
    unittest.main()
