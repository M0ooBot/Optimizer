"""Unit checks for evidence verification at physical strip and byte boundaries."""

from hashlib import sha256
from io import BytesIO
import unittest

from tools.aero29.verify_evidence import check_digest, strip_sum


class VerifyEvidenceTest(unittest.TestCase):
    def test_integrates_signed_dimensional_load_over_partial_strips(self):
        strips = [
            {"left_mm": "-25", "right_mm": "-5", "lift": "2.0"},
            {"left_mm": "-5", "right_mm": "15", "lift": "-1.0"},
            {"left_mm": "15", "right_mm": "19", "lift": "3.0"},
        ]
        self.assertAlmostEqual(strip_sum(strips, "lift"), 4.0)
        self.assertAlmostEqual(strip_sum(strips, "lift", 10.0), -0.25)
        self.assertAlmostEqual(strip_sum(strips, "lift", 16.0), 0.85)

    def test_raw_source_hash_detects_line_ending_translation(self):
        original = b"airfoil\r\n0.5 0.01\r\n"
        expected = sha256(original).hexdigest()
        check_digest(BytesIO(original), expected, "upstream.dat")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch: upstream.dat"):
            check_digest(BytesIO(original.replace(b"\r\n", b"\n")), expected, "upstream.dat")


if __name__ == "__main__":
    unittest.main()
