"""Compact checks for signed values, source mix-ups, gaps and child lineage."""

from copy import deepcopy
import json
import unittest

from installed_signs import (
    INVALIDATED, LEVEL, OFF, UNRESOLVED, audit, blob, check_child, check_field_sources,
    compare, load_signed,
)


class InstalledSignsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads(blob("7e28de1d", "b06-signed-forces.json"))
        cls.raw = blob("7e28de1d", "b06-signed-forces.jsonl")
        cls.rows = load_signed(cls.index, cls.raw)
        cls.summaries = audit()

    def test_missing_probes_and_unresolved_crossing(self):
        stats = self.summaries["parent-v2", "edit-v2", True, "body_y_n"]
        self.assertEqual(stats["left_only"],
                         {(f"{LEVEL}.roll.{s}.high", "/attempts/0") for s in ("plus", "minus")})
        child = self.summaries["parent-v2", "targeted-child", True, "body_y_n"]
        self.assertEqual(child["left_only"], {(key, "/attempts/0") for key in INVALIDATED})
        pitch = self.summaries["parent-v2", "edit-v2", False, "pitch_residual_nm"]["crossings"]
        self.assertEqual(len(pitch), 19)
        self.assertEqual([key for key, pair in pitch.items()
                          if any(status != "supported" for _, status in pair)], [(UNRESOLVED, None)])

    def test_normal_and_axial_crossings(self):
        def count(probes, field):
            return self.summaries["parent-v2", "edit-v2", probes, field]["signs"]

        self.assertEqual(count(False, "normal_residual_n"),
                         {(-1, -1): 13, (-1, 1): 39, (1, -1): 13, (1, 1): 18})
        self.assertEqual(count(True, "normal_residual_n"), {(-1, -1): 34, (-1, 1): 4, (1, 1): 6})
        self.assertEqual(count(False, "axial_excess_n"),
                         {(-1, -1): 75, (-1, 1): 1, (1, -1): 1, (1, 1): 4})
        self.assertEqual(count(True, "axial_excess_n"), {})

    def test_zero_sign_and_missing_are_distinct(self):
        def state(value):
            return {"fields": {"body_y_n": {"value": value}}, "saved_status": "supported"}

        left = {"a": state(-0.0), "b": state(0.0), "c": state(-1.0), "d": state(1.0)}
        right = {"a": state(0.0), "b": state(1.0), "c": state(0.0)}
        stats = compare(left, right, "body_y_n", False)
        self.assertEqual(stats["signs"], {(0, 0): 1, (0, 1): 1, (-1, 0): 1})
        self.assertEqual(stats["signed_zero_changes"], 1)
        self.assertEqual(stats["left_only"], {("d", None)})

    def test_reject_force_moment_source_swap_and_false_off_request(self):
        row = deepcopy(self.rows["parent-v2"][OFF])
        row["fields"]["body_y_n"]["field"] = "/moment_body_nm/1"
        with self.assertRaisesRegex(ValueError, "body_y_n source"):
            check_field_sources(row, OFF)
        row = deepcopy(self.rows["parent-v2"][OFF])
        row["fields"]["requested_thrust_n"] = {"field": "/requested_thrust_n", "value": 0.0}
        with self.assertRaisesRegex(ValueError, "OFF applied zero"):
            check_field_sources(row, OFF)

    def test_reject_wrong_child_inherited_off_observation(self):
        rows = deepcopy(self.rows)
        rows["targeted-child"][OFF]["observation_sha256"] = rows["targeted-child"][LEVEL]["observation_sha256"]
        child_report = blob("91be7259", "b06-parent-v2-targeted-recheck.md").decode()
        requirements = json.loads(blob("91be7259", "b06-parent-postcheck.json"))["arms"]["v2"]["requirements"]
        with self.assertRaisesRegex(ValueError, f"inherited evidence {OFF}"):
            check_child(self.index["runs"], rows, child_report, requirements)

    def test_reject_changed_blob(self):
        with self.assertRaisesRegex(ValueError, "projection digest"):
            load_signed(self.index, self.raw + b"\n")


if __name__ == "__main__":
    unittest.main()
