from contextlib import redirect_stdout
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.fw_successor_fixtures import (
    FIXTURE_IDS, MANIFEST, audit_launch, read_json, sha256, verify_fixture_roster, verify_pin,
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

    def test_launch_verifier_distinguishes_primary_from_lookup_sensitivity(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            state = {"id": "full", "profile": {"covered": 189}}
            (folder / "combined.json").write_text(json.dumps({"cases": [
                {"speed_ms": 8, "mode": "full", "status": "unresolved", "state": state}
            ]}))
            (folder / "window-results.json").write_text(json.dumps({"recovered": [
                {"id": "full", "axial_error_n": 4.19}
            ]}))
            output = io.StringIO()
            with redirect_stdout(output):
                report = audit_launch(folder, lambda *args, **kwargs: "8 m/s, excess N 4.19")
            self.assertIn("sensitivity only | 8 m/s", output.getvalue())
            self.assertIn("primary full-thrust axial excess unresolved", output.getvalue())
            self.assertIsNone(report["primary_8_ms_full_thrust"]["axial_excess_n"])
            self.assertEqual(report["lookup_sensitivity_plus_9_deg_8_ms_full_thrust"]["axial_excess_n"], 4.19)
