import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import replay_storage as replay


def fixture(parent):
    source = parent / "design" / "runs" / ("fw_routine-" + "a" * 32)
    native = b"native\n"
    blob = sha256(native).hexdigest()
    scheduler = b'{"events":[]}\n'
    scheduler_sha = sha256(scheduler).hexdigest()
    flow = b"diagnostics\r\n"
    index = {
        "schema": "fw-routine-result-v1", "kind": "mission", "status": "completed",
        "design_folder": "design", "run_id": source.name,
        "blob_index": {blob: f"objects/{blob}"},
        "evidence_index": {"case": {"case": blob, "attempts": {}}},
        "vsm": {},
        "flow5": {"comparisons": {"climb": {"artifacts": {"worker.log": sha256(flow).hexdigest()}}}},
        "scheduler_evidence": {"file": "scheduler.json", "sha256": scheduler_sha},
    }
    data = {
        "result.json": (json.dumps(index, indent=2) + "\r\n").encode(),
        "scheduler.json": scheduler,
        f"objects/{blob}": native,
        "flow5/climb/worker.log": flow,
        "inputs/geometry": b"\x00\xfe",
    }
    for name, content in data.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    digests = {name: sha256(content).hexdigest() for name, content in data.items()}
    binding = {
        "original_inventory_sha256": replay.inventory_sha(digests),
        "original_file_count": len(data),
        "saved_result_sha256": digests["result.json"],
        "scheduler_sha256": scheduler_sha,
    }
    return source, data, binding


class ReplayTests(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        base = Path(private.name)
        self.source, self.data, self.binding = fixture(base)
        self.prepare = base / "prepare"
        self.prepare.mkdir()
        self.scratch = base / "scratch"
        self.scratch.mkdir()
        self.fresh = self.scratch / f"replay-{replay.ATTEMPT}"
        self.target = self.fresh / "design" / "runs" / self.source.name

    def run_replay(self):
        return replay.replay(self.source, self.prepare, self.scratch, self.binding, capacity=lambda *_: None)

    def test_exact_replay_and_reopen_without_overwrite(self):
        report = self.run_replay()
        logical_bytes = sum(map(len, self.data.values()))
        self.assertEqual(report["source"]["logical_bytes"], logical_bytes)
        self.assertEqual(report["prepared_linux"]["logical_bytes"], logical_bytes)
        self.assertEqual(report["reopen"]["logical_bytes"], logical_bytes)
        self.assertEqual(report["baseline"]["fsync"], "absent")
        self.assertEqual(report["baseline"]["compression"], "absent")
        self.assertEqual(report["baseline"]["bytes"]["input_copy_bytes"], len(self.data["inputs/geometry"]))
        for name, content in self.data.items():
            self.assertEqual((self.target / name).read_bytes(), content)
            self.assertEqual((self.source / name).read_bytes(), content)
        self.assertFalse(list(self.prepare.iterdir()))
        self.assertNotIn(str(self.source), json.dumps(report))
        with self.assertRaises(FileExistsError):
            self.run_replay()
        self.assertEqual((self.target / "scheduler.json").read_bytes(), self.data["scheduler.json"])

    def test_changed_or_renamed_evidence_cannot_publish(self):
        victim = self.source / "inputs" / "geometry"
        victim.rename(victim.with_name("moved"))
        with self.assertRaisesRegex(ValueError, "inventory"):
            self.run_replay()
        self.assertFalse(self.fresh.exists())

    def test_readback_detects_equal_size_corruption(self):
        self.run_replay()
        (self.target / "inputs" / "geometry").write_bytes(b"\x00\x00")
        with self.assertRaisesRegex(ValueError, "inventory"):
            replay.reopen_report(self.target, self.binding)

    def test_original_design_rejects_sibling_scratch(self):
        scratch = self.source.parent.parent / "old-scratch"
        scratch.mkdir()
        with self.assertRaisesRegex(ValueError, "owning design"):
            replay.replay(self.source, self.prepare, scratch, self.binding, capacity=lambda *_: None)
        self.assertFalse(list(scratch.iterdir()))

    def test_dedicated_root_requires_exact_marker(self):
        marker = self.scratch / replay.SCRATCH_MARKER
        marker.write_bytes(b"wrong\n")
        with self.assertRaisesRegex(ValueError, "marker"):
            replay.require_scratch(self.scratch)
        marker.write_bytes(replay.SCRATCH_CONTENT)
        replay.require_scratch(self.scratch)

    def test_linked_source_cannot_publish(self):
        victim = self.source / "inputs" / "geometry"
        saved = victim.rename(victim.with_name("moved"))
        try:
            victim.symlink_to(saved)
        except OSError as error:
            self.skipTest(f"Test filesystem cannot create links ({type(error).__name__})")
        with self.assertRaisesRegex(ValueError, "nonregular"):
            self.run_replay()
        self.assertFalse(self.fresh.exists())

    def test_fixed_public_audit_binding(self):
        binding = replay.seal()
        self.assertEqual(binding["original_file_count"], 2795)
        self.assertEqual(binding["original_inventory_sha256"],
                         "c33f02eb3d62c37720e8e2fb1a97d4e3b4519949dbf863b5c74057d2f380f0eb")
        self.assertEqual(binding["historic"]["client_structured_response_s"], 4026.402344847)


if __name__ == "__main__":
    unittest.main()
