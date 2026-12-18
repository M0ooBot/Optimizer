"""Small allocation controls. No archive, solver or live evidence needed."""

from pathlib import Path
from types import SimpleNamespace
import stat
import unittest
from unittest.mock import patch

from calibrate_signed_storage import (
    B19_INPUT_ARCHIVE, PINS, CalibrationError, allocated, authenticated_staged_files, confirm_mesh, measure_attempts,
    require_calibrated_filesystem,
)


class AllocationTest(unittest.TestCase):
    def test_allocation_uses_observed_blocks_and_logical_floor(self):
        file = SimpleNamespace(st_mode=stat.S_IFREG, st_size=4097, st_blocks=8)
        self.assertEqual(allocated(file, 4096), 8192)
        file.st_blocks = 24
        self.assertEqual(allocated(file, 4096), 12288)
        empty_directory = SimpleNamespace(st_mode=stat.S_IFDIR, st_size=30, st_blocks=0)
        self.assertEqual(allocated(empty_directory, 4096), 4096)

    def test_mesh_verifies_every_surface(self):
        deck = b"Test\nSURFACE\nMain ! ignored\n# Nchord\n12 1.0\nSURFACE\nFin\n12 1.0\n"
        confirm_mesh(deck)
        with self.assertRaisesRegex(CalibrationError, "12-panel mesh"):
            confirm_mesh(deck.replace(b"Fin\n12", b"Fin\n8"))
        with self.assertRaisesRegex(CalibrationError, "12-panel mesh"):
            confirm_mesh(b"No surfaces\n")


class IdentityTest(unittest.TestCase):
    def test_rechecks_both_device_and_fragment_size(self):
        binding = {"device": 101, "fragment_size_bytes": 4096}
        destination = Path("signed-parent")
        with patch("calibrate_signed_storage.filesystem_binding", return_value=binding) as read:
            require_calibrated_filesystem({"filesystem": binding}, destination)
            read.assert_called_once_with(destination)
        for changed in (binding | {"device": 102}, binding | {"fragment_size_bytes": 8192}):
            with self.subTest(changed=changed), patch("calibrate_signed_storage.filesystem_binding", return_value=changed):
                with self.assertRaisesRegex(CalibrationError, "filesystem differs"):
                    require_calibrated_filesystem({"filesystem": binding}, destination)

    def test_rejects_calibration_without_filesystem_binding(self):
        with self.assertRaisesRegex(CalibrationError, "no usable Linux filesystem binding"):
            require_calibrated_filesystem({}, Path("signed-parent"))

    def test_stage_only_file_must_match_its_authenticated_digest(self):
        expected = {"designs/flying-wing-1/workbook.xlsx": "workbook", "b06.parameters.json": "original"}
        intake = {"revision": "b06", "source_commit": PINS["b06"][3], "file_sha256": expected.copy()}
        self.assertEqual(authenticated_staged_files("b06", intake, expected), expected)
        intake["file_sha256"]["b06.parameters.json"] = "changed"
        with self.assertRaisesRegex(CalibrationError, "independently authenticated"):
            authenticated_staged_files("b06", intake, expected)

    def test_intake_cannot_approve_extra_stage_only_file(self):
        expected = {"designs/flying-wing-1/workbook.xlsx": "workbook"}
        intake = {"revision": "b06", "source_commit": PINS["b06"][3], "file_sha256": expected | {"extra.json": "other"}}
        with self.assertRaisesRegex(CalibrationError, "independently authenticated"):
            authenticated_staged_files("b06", intake, expected)

    def test_b19_prices_only_the_input_subset_of_the_sealed_roster(self):
        expected = {"inputs/catalog/item.json": "catalog", "notes.json": "notes"}
        intake = {"revision": "b19", "source_commit": PINS["b19"][3], "source_archive_sha256": B19_INPUT_ARCHIVE,
                  "file_sha256": expected.copy()}
        self.assertEqual(authenticated_staged_files("b19", intake, expected), {"catalog/item.json": "catalog"})
        intake["source_archive_sha256"] = "changed"
        with self.assertRaisesRegex(CalibrationError, "Wrong frozen B19"):
            authenticated_staged_files("b19", intake, expected)


class AttemptTest(unittest.TestCase):
    def setUp(self):
        self.records = {f"roll.{i}": {"phase": "roll", "mode": "off", "counts": {"process_starts": 0}} for i in range(48)}
        self.records["roll.0"]["counts"]["process_starts"] = 1
        self.records["launch.level"] = {"phase": "launch", "mode": "level", "counts": {"process_starts": 1}}
        common = dict(native={"airplane.avl": "deck", "commands.txt": "command", "stdout.txt": "command",
                              "cpoml.dat": "cpoml"})
        self.cases = {
            "roll.0": {"case": "roll-dense", "attempts": {"1": {**common, "state": "roll-state"}}},
            "launch.level": {"case": "launch-dense", "attempts": {"2": {
                **common, "state": "powered-state", "intermediate_states": ["previous-state", "powered-state"]}}},
        }
        self.sizes = {"deck": 10, "command": 20, "cpoml": 30, "roll-state": 15,
                      "powered-state": 160, "previous-state": 90, "roll-dense": 85, "launch-dense": 40}

    def measure(self):
        self.meshes = []
        return measure_attempts(self.cases, self.records, self.sizes.__getitem__, self.meshes.append, overhead=12)

    def test_duplicate_references_and_distinct_attempts(self):
        attempt_bytes, case_bytes, counts = self.measure()
        self.assertEqual(counts["roll"], {"state_bearing": 1, "raw_only": 0})
        self.assertEqual(counts["powered"], {"state_bearing": 1, "raw_only": 0})
        self.assertEqual(attempt_bytes, 310)
        self.assertEqual(case_bytes, 97)
        self.assertEqual(self.meshes, ["deck", "deck"])

    def test_raw_only_attempt_is_counted_and_can_set_the_allocation_max(self):
        self.records["launch.off"] = {"phase": "launch", "mode": "off", "counts": {"process_starts": 1}}
        self.cases["launch.off"] = {"attempts": {"3": {
            "native": {"airplane.avl": "deck", "commands.txt": "command", "cpoml.dat": "large-cpoml"}}}}
        self.sizes["large-cpoml"] = 500
        attempt_bytes, case_bytes, counts = self.measure()
        self.assertEqual(attempt_bytes, 530)
        self.assertEqual(case_bytes, 97)
        self.assertEqual(counts["off"], {"state_bearing": 0, "raw_only": 1})

    def test_only_raw_roll_evidence_does_not_satisfy_sampling(self):
        del self.cases["roll.0"]["attempts"]["1"]["state"]
        with self.assertRaisesRegex(CalibrationError, "State-bearing signed and powered"):
            self.measure()

    def test_only_raw_powered_evidence_does_not_satisfy_sampling(self):
        sample = self.cases["launch.level"]["attempts"]["2"]
        del sample["state"]
        del sample["intermediate_states"]
        with self.assertRaisesRegex(CalibrationError, "State-bearing signed and powered"):
            self.measure()

    def test_intermediate_state_can_satisfy_sampling(self):
        sample = self.cases["launch.level"]["attempts"]["2"]
        del sample["state"]
        attempt_bytes, _, counts = self.measure()
        self.assertEqual(attempt_bytes, 310)
        self.assertEqual(counts["powered"]["state_bearing"], 1)

    def test_incomplete_raw_artifacts_are_rejected(self):
        del self.cases["roll.0"]["attempts"]["1"]["native"]["cpoml.dat"]
        with self.assertRaisesRegex(CalibrationError, "Missing AVL deck, command or native output"):
            self.measure()

    def test_unreconciled_or_missing_powered_sample_is_rejected(self):
        self.records["launch.level"]["counts"]["process_starts"] = 0
        with self.assertRaisesRegex(CalibrationError, "differ from referenced attempt"):
            self.measure()
        del self.cases["launch.level"]["attempts"]["2"]
        with self.assertRaisesRegex(CalibrationError, "samples are both required"):
            self.measure()


if __name__ == "__main__":
    unittest.main()
