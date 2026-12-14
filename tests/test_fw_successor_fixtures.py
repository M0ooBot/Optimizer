import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.fw_successor_fixtures import (
    FIXTURE_IDS, MANIFEST, read_json, sha256, verify_fixture_roster, verify_pin,
)


class SuccessorFixtureTests(unittest.TestCase):
    def test_fixture_roster_and_mission_variants(self):
        fixtures = verify_fixture_roster(read_json(MANIFEST))
        self.assertEqual(set(fixtures), FIXTURE_IDS)
        self.assertEqual(fixtures["changed-speed"]["overrides"]["launch_speeds_ms"], [9.0])
        self.assertEqual(fixtures["no-airborne-launch"]["overrides"]["launch_speeds_ms"], [])

    def test_duplicate_fixture_is_rejected(self):
        manifest = read_json(MANIFEST)
        manifest["fixtures"][-1] = manifest["fixtures"][0]
        with self.assertRaisesRegex(ValueError, "fixture roster"):
            verify_fixture_roster(manifest)

    def test_mixed_newline_policy_and_hash_mismatch(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            document, artifact = root / "document", root / "artifact"
            document.write_bytes(b"a\nb\n")
            artifact.write_bytes(b"\x00\r\n")
            pin = {
                "id": "test",
                "sha256": {
                    "document": {"lf": True, "sha256": sha256(document)},
                    "artifact": {"lf": False, "sha256": sha256(artifact)},
                },
            }
            document.write_bytes(b"a\r\nb\r\n")
            verify_pin(pin, root)
            artifact.write_bytes(b"\x00\n")
            with self.assertRaisesRegex(ValueError, "artifact"):
                verify_pin(pin, root)
