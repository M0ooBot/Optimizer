"""Solver-free fixture authentication, scope and projection checks."""

import os
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
import unittest

from native_check import M9_REVISION, OFFS, REPO, SEEDS, read_seals, selected_roles
from projection import compare, propulsion, roll_basis, safe_json


GIT = os.environ.get("FW_FOCUSED_TEST_GIT") or (
    "git.exe" if sys.platform == "linux" and REPO.is_relative_to("/mnt") and shutil.which("git.exe") else "git"
)


def plan_from_preview(preview):
    rows = []
    for case in preview["cases"]:
        phase, key = case["category"], case["case_id"]
        if phase not in ("static", "launch", "cruise", "fast", "grid", "roll"):
            continue
        mode = case["mode"]
        seed = case.get("comparison_seed") or None
        if seed is None and mode in ("level", "steady"):
            seed = next((source for source in case["depends_on"]
                         if source.endswith((".off", ".full")) and source != case.get("alias_of")), None)
        row = dict(id=key, phase=phase, condition=case["condition"], seed=seed)
        if phase == "roll":
            row.update(sign=1 if ".roll.plus." in key else -1, edge=key.rsplit(".", 1)[1])
        rows.append(row)
    return SimpleNamespace(preview=preview, roster=rows)


def view(role, pitch, requested=None, support="direct"):
    data = dict(role=role, phase="launch", mode="level", condition={"speed_m_s": 8},
                metrics={"pitch_residual_nm": pitch}, support=support, execution="dispatched",
                w3={"conditional": support != "direct"})
    if requested is not None:
        data["propulsion"] = {"requested_thrust_n": requested, "thrust_body_n": [0.8, 0., 0.]}
    return data


def arm(name, *rows):
    return dict(binding={"id": name}, cases={row["role"]: row for row in rows}, roll_authority={},
                roll_governors=[], w3={}, w5={})


class ScopeTests(unittest.TestCase):
    def test_exact_seed_and_off_from_sealed_public_preview(self):
        request, preview = read_seals(GIT, "b06")
        self.assertEqual(request["arguments"]["candidate_revision"], "b06")
        self.assertEqual(len(M9_REVISION), 40)
        self.assertTrue((REPO / "tools" / "fw_m7_workflow.py").is_file())
        requested, closure = selected_roles("seed", plan_from_preview(preview))
        self.assertEqual(requested, set(SEEDS))
        self.assertEqual(closure, set(SEEDS + OFFS))

    def test_all_signed_roles_have_prerequisites(self):
        for wing in ("b06", "b19"):
            with self.subTest(wing=wing):
                _, preview = read_seals(GIT, wing)
                requested, closure = selected_roles("signed", plan_from_preview(preview))
                self.assertEqual(len(requested), 48)
                self.assertIn("warm-expected.launch.initial.off", closure - requested)
                self.assertIn("warm-expected.launch.established.steady", closure - requested)
                self.assertGreater(len(closure), 56)

    def test_sign_closure_expands_alias_seed_and_other_arm_dependencies(self):
        cases = [
            {"case_id": "powered", "depends_on": []},
            {"case_id": "off", "depends_on": [], "alias_of": "source"},
            {"case_id": "source", "depends_on": ["origin"]},
            {"case_id": "origin", "depends_on": []},
            {"case_id": "companion", "depends_on": ["extra"]},
            {"case_id": "extra", "depends_on": []},
        ]
        plan = SimpleNamespace(preview={"cases": cases},
                               roster=[{"id": row["case_id"], "seed": "off" if row["case_id"] == "powered" else None}
                                       for row in cases])
        selection, closure = selected_roles("sign", plan, ["powered"], extra=["companion"])
        self.assertEqual(selection, {"powered"})
        self.assertEqual(closure, {row["case_id"] for row in cases})
        with self.assertRaisesRegex(ValueError, "unique"):
            selected_roles("sign", plan, ["powered", "powered"])


class ProjectionTests(unittest.TestCase):
    def test_reconstructs_force_moment_and_electrical_power_from_catalog(self):
        power = dict(thrust_n=2., motor_thrusts_n=[2.], pack_voltage_v=12., pack_current_a=2.,
                     auxiliary_power_w=4., motor_operating_points=[{"electrical_power_w": 20.}])
        state = {"installed_propulsion": dict(status="attempted", thrust_n=1.99, requested_thrust_n=1.99,
                                               thrust_body_n=[2., 0., 0.], thrust_moment_body_nm=[0., -2., 0.],
                                               power=power)}
        row = propulsion(state, {"cg_xyz_m": [0., 0., 0.]},
                         {"thrust_axis_xyz": [-1., 0., 0.], "thrust_point_xyz_m": [0., 0., 1.]})
        self.assertEqual((row["thrust_n"], row["requested_thrust_n"], row["catalog_delivered_n"]), (1.99, 1.99, 2.))
        self.assertEqual((row["force_error_n"], row["moment_error_nm"]), (0., 0.))
        self.assertEqual((row["reconstructed_electrical_w"], row["reconstructed_channel_electrical_w"]), (24., 24.))

    def test_preserves_exact_sign_and_reports_zero_and_unavailable_separately(self):
        a = arm("stock-direct-v1", view("reversal", -1e-12), view("zero", 0.), view("missing", 1.))
        b = arm("stock-direct-v2", view("reversal", 1e-12, 0.8), view("zero", 1e-14),
                view("missing", None, support="unresolved"))
        record = compare(a, b)
        self.assertEqual(record["pitch_crossings"], [dict(role="reversal", left=-1e-12, right=1e-12)])
        self.assertEqual(record["exact_zero_transitions"], [dict(role="zero", left=0., right=1e-14)])
        self.assertIn(dict(role="missing", field="pitch_residual_nm", left=1., right=None), record["availability"])
        self.assertEqual(record["classifications"][0]["right"]["W3"], {"conditional": True})
        self.assertTrue(record["pitch_body_y_counted_once"])
        self.assertIn("pitch_crossings", safe_json(record))

    def test_refuses_unmatched_roles_and_unsafe_strings(self):
        with self.assertRaisesRegex(ValueError, "matched"):
            compare(arm("a", view("one", 0.)), arm("b", view("two", 0.)))
        with self.assertRaisesRegex(ValueError, "physical inputs"):
            left, right = view("one", 0.), view("one", 0.)
            right["condition"]["speed_m_s"] = 10
            compare(arm("a", left), arm("b", right))
        with self.assertRaisesRegex(ValueError, "private identity"):
            safe_json({"detail": str(Path("unsafe/path")).replace("\\", "/")})

    def test_roll_zero_ranged_native_failure_and_analytical_stop_stay_distinct(self):
        self.assertEqual(roll_basis({"available_roll_range_deg": [.2, -.2]}, 0), "analytical_stop")
        row = dict(available_roll_range_deg=[-0., 0.], endpoint_residuals=[-.1, -.1], assessment="fail")
        self.assertEqual(roll_basis(row, 1), "native_balance_failure")
        self.assertEqual(roll_basis({}, 0), "missing_parent_authority")


if __name__ == "__main__":
    unittest.main()
