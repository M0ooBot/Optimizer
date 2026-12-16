"""Offline controls for native evidence capture, integrity and ordered replays."""

import io
import json
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import repeat_pairs as replacement
from pack_evidence import check_replacement_binding, check_screen_source, verify_attempt_count
import verify


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.original = {"cpu": 16, "executable_sha256": {"stock": "one", "private": "two"}}

    def captured_pair(self, round_number=0, case="roll-positive"):
        verify.put(self.root / "run.json", dict(original=self.original, ordered=[[round_number, case]]))

    def test_replay_requires_both_arms(self):
        self.captured_pair()
        with patch.object(replacement, "check_references"), (
            patch.object(replacement, "check_case", side_effect=[{"end": "2"}, FileNotFoundError("missing stock")])
        ) as check:
            with self.assertRaisesRegex(FileNotFoundError, "missing stock"):
                replacement.repeat_report(self.root)
        self.assertEqual([call.args[0].name for call in check.call_args_list],
                         ["roll-positive-0-private", "roll-positive-0-stock"])

    def test_replay_rejects_out_of_order_arms(self):
        self.captured_pair()
        with patch.object(replacement, "check_references"), patch.object(
            replacement, "check_case", side_effect=[{"start": "2", "end": "3"}, {"start": "1", "end": "2"}]
        ):
            with self.assertRaisesRegex(ValueError, "overlap or appear out of order"):
                replacement.repeat_report(self.root)

    def test_nonzero_native_exit_is_retained_and_fails(self):
        verify.put(self.root / "native.json", dict(exit=3, timeout=False, seconds=1))
        verify.put(self.root / "attempt.json", dict(cpu=16, native_invocations=1))
        with self.assertRaisesRegex(ValueError, "failed process evidence"):
            verify.check_case(self.root, self.root, "stock", 16, "trim-repeat")

    def test_repeat_rejects_changed_original_report_before_launch(self):
        screen = self.root / "screen"
        screen.mkdir()
        verify.put(screen / "report.json", {"historical": "changed"})
        args = SimpleNamespace(raw=self.root, cpu=16)
        with patch.object(replacement, "setup_paths", return_value=({}, self.original["executable_sha256"], None, None)), (
            patch.object(replacement, "screen_report", return_value={"historical": "verified"})
        ), patch.object(replacement, "invoke") as invoke:
            with self.assertRaisesRegex(ValueError, "Full original screen must replay"):
                replacement.repeat(args, self.original)
            invoke.assert_not_called()

    def test_package_manifest_detects_altered_file_and_keeps_duplicates(self):
        raw = self.root / "raw"
        raw.mkdir()
        (raw / "arm1").write_bytes(b"exact numerical output")
        (raw / "arm2").write_bytes(b"exact numerical output")
        archive = self.root / "test.tar.gz"
        verify.pack(raw, archive)
        with tarfile.open(archive, "r:gz") as captured:
            self.assertTrue(captured.getmember("arm2").islnk())
            self.assertEqual(captured.extractfile("arm2").read(), (raw / "arm2").read_bytes())
            manifest = json.load(io.BytesIO(captured.extractfile("manifest.json").read()))
        self.assertEqual(verify.inventory(raw), manifest)
        (raw / "arm2").write_bytes(b"edited numerical output")
        self.assertNotEqual(verify.inventory(raw), manifest)

    def test_source_binding_detects_changed_runner_bytes(self):
        runner = self.root / "executed.py"
        runner.write_bytes(b"print('frozen source')\n")
        expected = verify.digest(runner)
        check_screen_source(runner, expected)
        runner.write_bytes(b"print('different source')\n")
        with self.assertRaisesRegex(ValueError, "Source differs from the harness bytes"):
            check_screen_source(runner, expected)

    def test_portable_attempt_roster_rejects_missing_and_extra_attempts(self):
        expected = ("reference", "roll-positive-0-private", "roll-positive-0-stock")
        for name in expected[:2]:
            (self.root / name).mkdir()
        with self.assertRaisesRegex(ValueError, "Unexpected or incomplete"):
            verify_attempt_count(self.root, expected)
        (self.root / expected[2]).mkdir()
        verify_attempt_count(self.root, expected)
        (self.root / "unreported-attempt").mkdir()
        with self.assertRaisesRegex(ValueError, "Unexpected or incomplete"):
            verify_attempt_count(self.root, expected)

    def test_package_rejects_replacement_from_different_original(self):
        original = self.root / "original"
        screen = original / "screen"
        screen.mkdir(parents=True)
        verify.put(original / "run.json", self.original)
        verify.put(screen / "report.json", {"identity": "original run"})
        supplemental = self.root / "supplemental"
        supplemental.mkdir()
        verify.put(supplemental / "run.json", dict(original=self.original, original_screen_report_sha256="wrong"))
        with self.assertRaisesRegex(ValueError, "different original screen"):
            check_replacement_binding(original, supplemental)


if __name__ == "__main__":
    unittest.main()
