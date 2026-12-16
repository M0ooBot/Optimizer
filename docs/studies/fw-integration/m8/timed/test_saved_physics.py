"""Public in-memory controls for the exact saved-body physics audit."""

from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from saved_physics import D_CLIENT, audit_cruise, audit_load, audit_w2, checked_blob, eigenvalues, references

CRUISE = "warm-high.cruise.pack_aft.off"
POWERED = "warm-expected.launch.established.level"
SOURCE = "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837"


def original_case(row):
    state = row["state"]
    return {
        "values": {name: state[name] for name in ("pitch_residual_nm", "moment_body_nm", "lift_n", "normal_residual_n")},
        "observation_hashes": row["observation_hashes"],
        "load_axes": state["loads"]["axes"],
        "load_totals": state["loads"]["totals"],
        "avl_moment": state["avl"]["moment"]["body_about_cg_nm"],
        "avl_body_y_about_actual_cg_nm": state["avl"]["moment"]["body_about_cg_nm"][1],
        "body_y_moment_nm": state["moment_body_nm"][1],
    }


class SavedPhysics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.mission, cls.roles, cls.limits = references()
        with tarfile.open(fileobj=BytesIO(checked_blob(D_CLIENT, SOURCE))) as archive:
            cls.direct = json.load(archive.extractfile("direct01-b19/response.json"))["mission_result"]

    def test_independent_complex_solver(self):
        matrix = ((-1, -2, 0, 0), (2, -1, 0, 0), (0, 0, -4, 0), (0, 0, 0, .05))
        expected = (-1+2j, -1-2j, -4, .05)
        roots = eigenvalues(matrix)
        for root in expected:
            self.assertLess(min(abs(root-actual) for actual in roots), 1e-11)

    def test_rejects_nonfinite_matrix(self):
        with self.assertRaisesRegex(ValueError, "invalid four-state lateral matrix"):
            eigenvalues(((float("nan"), 0, 0, 0), (0, 1, 0, 0), (0, 0, 2, 0), (0, 0, 0, 3)))

    def test_public_positive(self):
        w2 = audit_w2(self.direct["records"], self.roles, self.direct["report"], self.limits["static_margin_window"])
        self.assertEqual(w2["rows"], 33)
        self.assertEqual(w2["grid_rows"], 9)
        self.assertEqual(w2["nominal_assessment"], "marginal")
        self.assertEqual(w2["nominal_governor"], "design-expected.cruise.pack_aft.level")
        self.assertEqual(w2["all_rows_minimum"], "design-low.cruise.pack_aft.level")
        result = audit_cruise(self.direct["records"], self.direct["report"], self.limits)
        self.assertLess(result["max_root_error_per_s"], 1e-10)
        self.assertEqual(result["sensitivity_samples"], 192)
        for key in ("W6", "W12"):
            self.assertEqual(result[key]["cases"], 24)
            self.assertEqual(result[key]["assessment"], "fail")
            self.assertEqual(result[key]["governor"], CRUISE)

    def test_w2_neutral_point_substitution(self):
        data = deepcopy(self.direct)
        data["records"][CRUISE]["state"]["avl"]["stability"]["neutral_point_x_geometry_m"] += .005
        with self.assertRaisesRegex(ValueError, "neutral point reference"):
            audit_w2(data["records"], self.roles, data["report"], self.limits["static_margin_window"])

    def test_w2_grid_without_guard(self):
        data = deepcopy(self.direct)
        data["report"]["grid"]["proposed_station_m"] = .31
        with self.assertRaisesRegex(ValueError, "grid recommended without a guard"):
            audit_w2(data["records"], self.roles, data["report"], self.limits["static_margin_window"])

    def test_directional_derivative_sign(self):
        data = deepcopy(self.direct)
        data["records"][CRUISE]["state"]["avl"]["stability"]["coefficients"]["Cnb"] *= -1
        with self.assertRaisesRegex(ValueError, "W6 derivative binding"):
            audit_cruise(data["records"], data["report"], self.limits)

    def test_disconnected_mode_derivative(self):
        data = deepcopy(self.direct)
        data["records"][CRUISE]["checks"]["W12"]["evidence"]["derivatives"]["Cnr"] *= -1
        with self.assertRaisesRegex(ValueError, "W12 AVL derivative binding"):
            audit_cruise(data["records"], data["report"], self.limits)

    def test_perturbed_root_substitution(self):
        data = deepcopy(self.direct)
        sample = data["records"][CRUISE]["checks"]["W12"]["evidence"]["sensitivity"][0]
        sample["roots_per_s"][0]["real"] += .001
        with self.assertRaisesRegex(ValueError, "reconstructed mode roots differ"):
            audit_cruise(data["records"], data["report"], self.limits)

    def test_missing_sensitivity_edge(self):
        data = deepcopy(self.direct)
        data["records"][CRUISE]["checks"]["W12"]["evidence"]["sensitivity"].pop()
        with self.assertRaisesRegex(ValueError, "missing sensitivity sample"):
            audit_cruise(data["records"], data["report"], self.limits)

    def test_stale_stability_governor_link(self):
        data = deepcopy(self.direct)
        summary = data["report"]["cruise_stability"]["W12"]["governing"]
        first = next(iter(summary["evidence_links"]))
        summary["evidence_links"][first] = summary["evidence_links"][first].replace(CRUISE, "warm-low.cruise.pack_aft.off")
        with self.assertRaisesRegex(ValueError, "detached evidence"):
            audit_cruise(data["records"], data["report"], self.limits)

    def test_exact_value_and_duplicate_signed_gate(self):
        source = self.direct["records"][POWERED]
        prior = deepcopy(original_case(source))
        self.assertEqual(audit_load(source, prior, self.mission, POWERED), source["state"]["pitch_residual_nm"])
        row = deepcopy(source)
        reading = -row["state"]["pitch_residual_nm"]
        row["state"]["pitch_residual_nm"] = prior["values"]["pitch_residual_nm"] = reading
        with self.assertRaisesRegex(ValueError, "signed pitch representations disagree"):
            audit_load(row, prior, self.mission, POWERED)

    def test_original_compact_moment_reuse_is_rejected(self):
        source = self.direct["records"][POWERED]
        prior = deepcopy(original_case(source))
        prior["values"]["moment_body_nm"][1] *= -1
        with self.assertRaisesRegex(ValueError, "saved field differs from public original"):
            audit_load(source, prior, self.mission, POWERED)


if __name__ == "__main__":
    from saved import configure_git

    configure_git()
    unittest.main()
