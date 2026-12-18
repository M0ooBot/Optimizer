"""Disposable faults against the compact public B06 comparison replay."""

from collections import Counter
from copy import deepcopy
import unittest

from installed_pair import EMPTY, SHORTFALL, compare, endpoint, load_evidence, replay


class InstalledPairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = load_evidence()

    def setUp(self):
        self.raw, self.verified, self.scope, self.arms, self.points = deepcopy(self.evidence)

    def run_replay(self):
        return replay(self.raw, self.verified, self.scope, self.arms, self.points)

    def rows(self, case_id):
        raw = next(row for row in self.raw["matched"] if row["baseline"]["case_id"] == case_id)
        verified = next(row for row in self.verified["matched"] if row["cases"]["baseline"] == case_id)
        return raw, verified

    def test_public_replay(self):
        result = self.run_replay()
        self.assertEqual(result["matched"], 138)
        for unmatched in result["unmatched"].values():
            self.assertEqual(Counter(unmatched.values()), {"non_operating_case": 4, "no_matching_condition": 17})
        deltas = result["deltas"]
        self.assertAlmostEqual(min(deltas["outer_share"].values()), -0.7047785925387515)
        self.assertAlmostEqual(max(deltas["electrical_power_w"].values()), 0.7516916898221204)
        self.assertAlmostEqual(min(deltas[EMPTY].values()), -1.1115)
        self.assertEqual(len(result["changed_basis"]), 2)
        self.assertEqual(len(deltas[SHORTFALL]), 44)

    def test_copied_cg(self):
        raw, proof = self.rows("warm-expected.cruise.pack_forward.level")
        raw["edited"]["condition"]["cg_xyz_m"] = raw["baseline"]["condition"]["cg_xyz_m"]
        for row in (raw, proof):
            changes = row["installed_input_changes"]["cg_xyz_m"]
            changes["edited"] = changes["baseline"]
        with self.assertRaisesRegex(ValueError, "saved physical input"):
            self.run_replay()

    def test_same_count_wrong_grid_matching(self):
        unmatched = self.raw["unmatched"]["edited"]
        first, second = [entry["case"] for entry in unmatched if entry["reason"] == "no_matching_condition"][:2]
        first["condition"]["battery_xyz_m"], second["condition"]["battery_xyz_m"] = (
            second["condition"]["battery_xyz_m"], first["condition"]["battery_xyz_m"],
        )
        with self.assertRaisesRegex(ValueError, "saved physical input"):
            self.run_replay()

    def test_wrong_high_pitch_basis_in_both_reports(self):
        raw, proof = self.rows("warm-expected.launch.initial.level.roll.plus.high")
        for row in (raw, proof):
            observation = row["metrics"]["signed_roll_travel_margin_deg"]
            observation["edited"]["basis"] = SHORTFALL
            observation["status"] = "matched"
            observation["delta"] = observation["edited"]["value"] - observation["baseline"]["value"]
        with self.assertRaisesRegex(ValueError, "edited/basis"):
            self.run_replay()

    def test_unsupported_trim_endpoint_promoted_by_both_reports(self):
        raw, proof = self.rows("design-high.launch.initial.level")
        for row in (raw, proof):
            observation = row["metrics"]["pitch_trim_deg"]
            for side in ("baseline", "edited"):
                observation[side]["supported"] = True
            observation["status"] = "matched"
            observation["delta"] = observation["edited"]["value"] - observation["baseline"]["value"]
        with self.assertRaisesRegex(ValueError, "baseline/supported"):
            self.run_replay()

    def test_swapped_load_endpoints(self):
        _, proof = self.rows("warm-expected.cruise.pack_aft.level")
        load = proof["load_distribution"]
        load["baseline"], load["edited"] = load["edited"], load["baseline"]
        with self.assertRaisesRegex(ValueError, "load share"):
            self.run_replay()

    def test_wrong_raw_load_share(self):
        raw, _ = self.rows("warm-expected.cruise.pack_aft.level")
        raw["load_distribution"]["outer_share"]["delta"] *= -1
        with self.assertRaisesRegex(ValueError, "raw load distribution/outer_share/delta"):
            self.run_replay()

    def test_reversed_signed_endpoint(self):
        case_id = "warm-expected.launch.initial.off.roll.minus.low"
        self.points["edited"][case_id]["state"]["sign"] = 1
        with self.assertRaisesRegex(ValueError, "saved signed endpoints"):
            self.run_replay()

    def test_asymmetric_support_stays_unavailable(self):
        left = endpoint(10.0, "level equilibrium symmetric command")
        right = {"value": 11.0, "basis": left["basis"], "supported": False}
        result = compare(left, right, "deg")
        self.assertEqual((result["status"], result["delta"]), ("unavailable", None))
        self.assertTrue(result["baseline"]["supported"])
        self.assertEqual(result["edited"], right)


if __name__ == "__main__":
    unittest.main()
