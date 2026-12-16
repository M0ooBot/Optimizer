"""Check disk sampling with tiny synthetic scratch and publication trees."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from disk_usage import DiskSampler, configure


class DiskSamplingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.capture = self.root / "capture"
        self.scratch = self.capture / "scratch"
        self.runs = self.root / "runs"
        self.scratch.mkdir(parents=True)
        self.runs.mkdir()
        self.stage = self.runs / ".fw-stage-unit"
        self.stage.mkdir()
        self.run = self.runs / ("fw_routine-" + "a" * 32)
        self.run.mkdir()
        (self.capture / "receipts").write_bytes(b"cap")
        (self.scratch / "object").write_bytes(b"x" * 11)
        (self.stage / "bytes").write_bytes(b"x" * 13)
        (self.run / "result.json").write_bytes(b"x" * 17)

    def test_aggregate_separates_peak_components_and_nested_scratch(self):
        sampler = DiskSampler([self.scratch], self.capture, [self.runs])
        values = sampler.sample()
        sizes = {key: row["file_bytes"] for key, row in values.items()}
        self.assertEqual(sizes, dict(scratch=11, private_retained=3, publication_stage=13,
                                     public_retained=17, combined=44))
        self.assertNotIn(str(self.root), json.dumps(values))
        self.assertEqual(values["combined"]["files"], 4)
        self.assertIn("allocated_bytes", values["combined"])

    def test_retained_bytes_survive_staging_transition_and_update_on_index_change(self):
        sampler = DiskSampler([self.scratch], self.capture, [self.runs])
        sampler.sample()
        (self.stage / "bytes").rename(self.run / "native")
        self.stage.rmdir()
        (self.run / "result.json").write_bytes(b"changed-index")
        values = sampler.sample()
        self.assertEqual(values["publication_stage"]["file_bytes"], 0)
        self.assertEqual(values["public_retained"]["file_bytes"], 26)

    def test_output_cannot_be_inside_a_measured_tree(self):
        args = SimpleNamespace(scratch=[self.scratch], capture=self.capture, publication=[self.runs],
                               output=self.capture / "samples.jsonl", interval=30.)
        with self.assertRaisesRegex(ValueError, "outside every measured tree"):
            configure(args)
        args.output = self.root / "samples.jsonl"
        sampler, result = configure(args)
        self.assertEqual(result, args.output)
        self.assertEqual(sampler.sample()["combined"]["file_bytes"], 44)


if __name__ == "__main__":
    unittest.main()
