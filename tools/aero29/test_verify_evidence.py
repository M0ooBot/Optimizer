"""Unit checks for evidence verification at physical strip and byte boundaries."""

from hashlib import sha256
from io import BytesIO
from math import sqrt
import unittest

from tools.aero29.verify_evidence import check_digest, quarter_chord_datum, strip_sum, translated_pitch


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

    def test_datum_integrates_chord_times_position_exactly(self):
        stations = [(0.0, 0.0, 1.0), (2.0, 1.0, 2.0)]
        self.assertAlmostEqual(quarter_chord_datum(stations), 17 / 18)

    def test_pitch_translation_uses_wind_axis_lift_and_drag(self):
        expected = -0.08 + 0.05 * (0.4 * sqrt(3) / 2 + 0.1 * 0.5)
        self.assertAlmostEqual(translated_pitch(-0.08, 0.4, 0.1, 30, 0.05), expected)

    def test_raw_source_hash_detects_line_ending_translation(self):
        original = b"airfoil\r\n0.5 0.01\r\n"
        expected = sha256(original).hexdigest()
        check_digest(BytesIO(original), expected, "upstream.dat")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch: upstream.dat"):
            check_digest(BytesIO(original.replace(b"\r\n", b"\n")), expected, "upstream.dat")


if __name__ == "__main__":
    unittest.main()
