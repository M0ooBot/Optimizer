from hashlib import sha256
import errno
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_replay_storage import fixture
import variants_storage as variants


@unittest.skipUnless(sys.platform == "linux", "Variants use Linux synchronization and rename operations")
class VariantTests(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        base = Path(private.name)
        self.source, self.data, self.binding = fixture(base)
        self.data["inputs/duplicate"] = self.data["inputs/geometry"]
        self.data["inputs/empty"] = b""
        for name in ("inputs/duplicate", "inputs/empty"):
            (self.source / name).write_bytes(self.data[name])
        self.binding["original_file_count"] = len(self.data)
        self.binding["original_inventory_sha256"] = variants.baseline.inventory_sha(
            {name: sha256(data).hexdigest() for name, data in self.data.items()})
        self.prepare = base / "prepare"
        self.scratch = base / "scratch"
        self.prepare.mkdir()
        self.scratch.mkdir()

    def target(self, method):
        return self.scratch / variants.destination_name(method) / "design" / "runs" / self.source.name

    def trial(self, method="incremental", stopped=lambda: False):
        return variants.trial(self.source, self.prepare, self.scratch, self.binding, method, stopped,
                              capacity=lambda *_: None, chunk_bytes=17)

    def test_four_methods_verify_identical_loose_bytes(self):
        for method in variants.METHODS:
            with self.subTest(method=method):
                result = self.trial(method)
                self.assertEqual(result["status"], "verified_offline", result)
                self.assertEqual(result["visibility"], "renamed")
                self.assertIn("atomic_rename_ns", result["phases_ns"])
                self.assertEqual(result["reopen"]["status"], "byte_inventory_verified")
                self.assertEqual(result["durability"]["post_rename"]["status"], "syscalls_succeeded")
                bound = result["live_scratch_bound"]
                self.assertEqual(bound["active_combined_bytes_including_both_package_copies"],
                                 2 * (sum(map(len, self.data.values())) + bound["one_package_logical_upper_bytes"]))
                for name, content in self.data.items():
                    self.assertEqual((self.target(method) / name).read_bytes(), content)
                    self.assertEqual((self.source / name).read_bytes(), content)
                if method == "chunked":
                    self.assertGreater(result["transfer"]["packages"], 1)
                if method == "dedup":
                    self.assertEqual(result["transfer"]["duplicate_files"], 1)
                self.assertFalse(list(self.prepare.iterdir()))
                self.assertFalse(list(self.target(method).parent.glob(".fw-stage-*")))

    def test_chunks_are_bounded_even_for_a_large_file(self):
        file = Path("long")
        batches = list(variants.groups({file: 41, Path("empty"): 0}, "chunked", 17))
        self.assertTrue(all(sum(piece.size for piece in batch) <= 17 for batch in batches))
        self.assertEqual([(piece.offset, piece.size) for batch in batches for piece in batch if piece.name == file],
                         [(0, 17), (17, 17), (34, 7)])

    def test_corrupted_package_stops_before_publication(self):
        original = variants.copy_file

        def corrupt(source, target, stopped, length):
            size = original(source, target, stopped, length)
            if target.name == "package":
                with target.open("r+b") as stream:
                    first = stream.read(1)
                    stream.seek(0)
                    stream.write(bytes([first[0] ^ 1]))
            return size

        with patch.object(variants, "copy_file", side_effect=corrupt):
            result = self.trial("archive")
        self.assertEqual(result["fault"]["phase"], "transfer")
        self.assertEqual(result["visibility"], "not_published")
        self.assertFalse(self.target("archive").exists())

    def test_full_disk_after_partial_write_leaves_no_visible_run(self):
        original = variants.copy_file

        def fill_disk(source, target, stopped, length):
            if ".fw-stage-" in str(target):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"partial")
                raise OSError(errno.ENOSPC, "synthetic")
            return original(source, target, stopped, length)

        with patch.object(variants, "copy_file", side_effect=fill_disk):
            result = self.trial()
        self.assertEqual(result["fault"]["errno"], "ENOSPC")
        self.assertEqual(result["visibility"], "not_published")
        self.assertFalse(self.target("incremental").exists())
        self.assertFalse(list(self.target("incremental").parent.glob(".fw-stage-*")))

    def test_cancellation_wins_before_rename(self):
        requested = False
        original = variants.sync_stage

        def cancel_after_sync(*args):
            nonlocal requested
            result = original(*args)
            requested = True
            return result

        with patch.object(variants, "sync_stage", side_effect=cancel_after_sync):
            result = self.trial(stopped=lambda: requested)
        self.assertEqual(result["fault"], {"phase": "atomic_rename", "kind": "Cancelled", "errno": None})
        self.assertFalse(self.target("incremental").exists())

    def test_cancellation_after_rename_finishes_verification(self):
        requested = False
        original = variants.rename_noreplace

        def cancel_after_rename(*args):
            nonlocal requested
            original(*args)
            requested = True

        with patch.object(variants, "rename_noreplace", side_effect=cancel_after_rename):
            result = self.trial(stopped=lambda: requested)
        self.assertEqual(result["status"], "verified_offline")
        self.assertTrue(result["cancel_requested_after_rename"])

    def test_interruption_after_rename_retains_unverified_destination(self):
        with patch.object(variants.baseline, "reopen_report", side_effect=KeyboardInterrupt):
            result = self.trial()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["visibility"], "renamed")
        self.assertEqual(result["fault"]["phase"], "published_readback")
        self.assertTrue(self.target("incremental").is_dir())

    def test_post_rename_durability_failure_retains_verified_bytes_without_success(self):
        original = variants.sync_paths

        def fail_after_rename(paths, stopped):
            if self.target("incremental").is_dir():
                return {"status": "unsupported", "errors": {"EOPNOTSUPP": 1}}
            return original(paths, stopped)

        with patch.object(variants, "sync_paths", side_effect=fail_after_rename):
            result = self.trial()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["visibility"], "renamed")
        self.assertEqual(result["fault"]["kind"], "durability_unverified")
        self.assertEqual(result["reopen"]["status"], "byte_inventory_verified")

    def test_ambiguous_windows_move_retains_owned_stage(self):
        def uncertain(_stage, _target):
            raise variants.winmove.MoveAmbiguous("synthetic missing receipt")

        result = variants.trial(self.source, self.prepare, self.scratch, self.binding, "incremental",
                                capacity=lambda *_: None, move=uncertain)
        self.assertTrue(result["operator_reconciliation_required"])
        self.assertEqual(result["visibility"], "ambiguous_unverified")
        stages = list(self.target("incremental").parent.glob(".fw-stage-*"))
        self.assertEqual(len(stages), 1)
        self.assertEqual((stages[0] / "run" / "result.json").read_bytes(), self.data["result.json"])

    def test_shared_prepared_linux_input_is_reused_read_only(self):
        paths = [self.source, *self.source.rglob("*")]
        for path in paths:
            path.chmod(0o555 if path.is_dir() else 0o444)
            self.addCleanup(path.chmod, 0o700 if path.is_dir() else 0o600)
        result = variants.trial(self.source, self.prepare, self.scratch, self.binding, "incremental",
                                capacity=lambda *_: None, prepared_input=True)
        self.assertEqual(result["status"], "verified_offline")
        self.assertNotIn("prepare_copy_read_write_ns", result["phases_ns"])
        self.assertEqual((self.source / "result.json").stat().st_mode & 0o777, 0o444)


    def test_unsupported_durability_never_renames(self):
        with patch.object(variants.os, "fsync", side_effect=OSError(errno.EOPNOTSUPP, "synthetic")):
            result = self.trial()
        self.assertEqual(result["fault"]["kind"], "durability_unverified")
        self.assertEqual(result["durability"]["pre_rename"]["files"]["status"], "unsupported")
        self.assertFalse(self.target("incremental").exists())

    def test_existing_destination_is_unchanged(self):
        old = self.target("incremental")
        old.mkdir(parents=True)
        marker = old / "earlier"
        marker.write_bytes(b"previous publication")
        result = self.trial()
        self.assertEqual(result["fault"]["errno"], "EEXIST")
        self.assertEqual(marker.read_bytes(), b"previous publication")
        self.assertFalse(list(self.prepare.iterdir()))

    def test_unsupported_atomic_no_clobber_is_a_failure(self):
        with patch.object(variants, "rename_noreplace", side_effect=OSError(errno.ENOSYS, "synthetic")):
            result = self.trial()
        self.assertEqual(result["fault"]["kind"], "atomic_no_clobber_unsupported")
        self.assertEqual(result["visibility"], "not_published")
        self.assertFalse(self.target("incremental").exists())

    def test_atomic_rename_refuses_concurrently_created_empty_target(self):
        original = variants.rename_noreplace

        def occupy(stage, target):
            target.mkdir()
            return original(stage, target)

        with patch.object(variants, "rename_noreplace", side_effect=occupy):
            result = self.trial()
        self.assertEqual(result["fault"]["errno"], "EEXIST")
        self.assertEqual(result["visibility"], "destination_present_unverified")
        self.assertEqual(list(self.target("incremental").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
