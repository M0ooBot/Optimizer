"""Fault controls for the public saved pitch-moment duplicate check."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest

from installed_moment import PITCH, audit, load_public


def reissue(manifest, rows):
    raw = b"".join(json.dumps(row, separators=(",", ":")).encode() + b"\n" for row in rows)
    manifest["rows"]["sha256"] = sha256(raw).hexdigest()
    return raw


class InstalledMomentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = load_public()

    def setUp(self):
        self.moment, raw, self.signed, self.signed_raw = deepcopy(self.inputs)
        self.rows = [json.loads(line) for line in raw.splitlines()]

    def audit_modified(self):
        return audit(self.moment, reissue(self.moment, self.rows), self.signed, self.signed_raw)

    def test_public(self):
        result = audit(*self.inputs)
        bridge = result["parent_v1_to_v2_moment_y"]
        self.assertEqual(result["rows"], 613)
        self.assertEqual(bridge["final"]["paired"], 83)
        self.assertEqual(bridge["final"]["maximum_absolute_difference_nm"], 1.0182826803983858e-15)
        self.assertEqual(bridge["roll_probe"]["paired"], 46)
        self.assertEqual(bridge["roll_probe"]["maximum_absolute_difference_nm"], 0)
        self.assertEqual(result["parent_signed_zero_changes"], {"final": 0, "roll_probe": 0})

    def test_conflicting_units(self):
        self.signed["units"][PITCH] = "N"
        with self.assertRaisesRegex(ValueError, "units"):
            self.audit_modified()

    def test_shared_wrong_saved_identity(self):
        arm = "parent-v2"
        for run in (self.moment["runs"][arm]["identity"], self.signed["runs"][arm]):
            run["run_id"] = self.signed["runs"]["edit-v2"]["run_id"]
        with self.assertRaisesRegex(ValueError, "saved identity"):
            self.audit_modified()

    def test_duplicate_displaces_a_final(self):
        self.rows[0] = self.rows[1]
        with self.assertRaisesRegex(ValueError, "duplicate or unmatched moment row"):
            self.audit_modified()

    def test_probe_ordinal_displacement(self):
        probe = next(row for row in self.rows if row["kind"] == "roll_probe")
        probe["roll_probe_ordinal"] = 1
        probe["source_pointer"] = probe["source_pointer"][:-1] + "1"
        with self.assertRaisesRegex(ValueError, "duplicate or unmatched moment row"):
            self.audit_modified()

    def test_probe_summary_must_match_own_final(self):
        probe = next(row for row in self.rows if row["kind"] == "roll_probe")
        probe["observation_summary_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "probe summary digest"):
            self.audit_modified()

    def test_pair_agrees_with_signed_extract(self):
        pair = next(row for row in self.rows if row[PITCH])
        pair[PITCH] *= -1
        pair["moment_body_y_nm"] *= -1
        with self.assertRaisesRegex(ValueError, "signed scalar mismatch"):
            self.audit_modified()

    def test_signed_zero_bit_differs_within_pair(self):
        pair = next(row for row in self.rows if row[PITCH] == 0)
        pair["moment_body_y_nm"] = -0.0
        with self.assertRaisesRegex(ValueError, "duplicate mismatch"):
            self.audit_modified()

    def test_signed_zero_bit_differs_from_signed_extract(self):
        pair = next(row for row in self.rows if row[PITCH] == 0)
        pair[PITCH] = pair["moment_body_y_nm"] = -0.0
        with self.assertRaisesRegex(ValueError, "signed scalar mismatch"):
            self.audit_modified()

    def test_unsupported_coverage_cannot_supply_one_sided_value(self):
        absent = next(row for row in self.rows if row["coverage"] == "neither")
        absent["moment_body_y_nm"] = 0.0
        with self.assertRaisesRegex(ValueError, "absent pair"):
            self.audit_modified()

    def test_present_scalar_requires_finite_numeric_vector_component(self):
        pair = next(row for row in self.rows if row["coverage"] == "both")
        for bad in (None, True, float("nan"), float("inf")):
            with self.subTest(bad=bad):
                pair["moment_body_y_nm"] = bad
                with self.assertRaisesRegex(ValueError, "malformed moment"):
                    self.audit_modified()

    def test_parent_bridge_recomputed(self):
        self.moment["parent_v1_to_v2_moment_y"]["final"]["maximum_absolute_difference_nm"] = 0
        with self.assertRaisesRegex(ValueError, "parent moment bridge summary"):
            self.audit_modified()
