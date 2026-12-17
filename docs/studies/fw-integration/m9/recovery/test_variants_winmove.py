from contextlib import ExitStack
import json
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import variants_winmove as winmove


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name).resolve()
        (self.root / winmove.baseline.SCRATCH_MARKER).write_bytes(winmove.baseline.SCRATCH_CONTENT)
        self.target = self.root / "runs" / "target"
        self.stage = self.target.parent / ".fw-stage-abcdefgh" / "run"
        self.stage.mkdir(parents=True)
        self.nonce = "a" * 32
        self.journal = self.target.parent / f".fw-winmove-{self.nonce}.jsonl"
        self.intent = self.target.parent / f".fw-winmove-intent-{self.nonce}.json"
        self.identity = {"pid": 1, "started_ticks": 2, "nonce": self.nonce}
        scopes = ExitStack()
        self.addCleanup(scopes.close)
        scopes.enter_context(patch.object(winmove, "uuid4", return_value=SimpleNamespace(hex=self.nonce)))
        scopes.enter_context(patch.object(winmove, "windows_path", side_effect=str))

    def test_receipt_disagreement_is_ambiguous(self):
        def spawn(command, **_options):
            intent = json.loads(self.intent.read_bytes())
            self.assertEqual(intent["command"], command)
            started = self.identity | {"phase": "started"}
            returned = self.identity | {"phase": "returned", "frequency": 10**7, "call_ticks": 22, "error": 0}
            self.journal.write_text(json.dumps(started) + "\n" + json.dumps(returned) + "\n")
            return CompletedProcess(command, 0, stdout=json.dumps(returned | {"error": 183}).encode())

        with patch.object(winmove.subprocess, "run", side_effect=spawn):
            with self.assertRaises(winmove.MoveAmbiguous):
                winmove.move(self.root, self.stage, self.target)

    def test_timeout_before_windows_start_row_keeps_exact_private_intent(self):
        def spawn(command, **_options):
            self.assertTrue(self.intent.is_file())
            raise TimeoutExpired(command, 30)

        with patch.object(winmove.subprocess, "run", side_effect=spawn):
            with self.assertRaises(winmove.MoveAmbiguous):
                winmove.move(self.root, self.stage, self.target)
        intent = json.loads(self.intent.read_bytes())
        self.assertEqual(intent["nonce"], self.nonce)
        self.assertIn(self.nonce, intent["command"])
        self.assertFalse(self.journal.exists())


if __name__ == "__main__":
    unittest.main()
