import copy
import hashlib
import io
import json
import os
import stat
import unittest
from contextlib import redirect_stderr, redirect_stdout
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import continuity_ledger as ledger


CASE_A = "warm-expected.launch.initial.level"
CASE_B = "warm-expected.launch.established.full"
CASES = {CASE_A, CASE_B}
GROUP = ledger.REGISTERED_GROUPS["b06"]


def encoded(value):
    return json.dumps(value, sort_keys=True).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def baseline():
    crossings = []
    for case, speed in ((CASE_A, 8), (CASE_B, 10)):
        _, phase, label, mode = case.split(".")
        role = dict(day="warm", mass_case="expected", phase=phase, placement="pack_forward", power_mode=mode,
                    role=label, speed_m_s=speed)
        arms = {key: dict(case_id=case, pitch_residual_nm=value, dense_case_sha256="f" * 64,
                          observation_sha256="a" * 64)
                for key, value in (("d", 2e-12), ("r", -2e-12))}
        crossings.append(dict(role=role, arms=arms))
    rounds = [dict(round=round_name, arms={key: dict(saved_result_sha256="f" * 64) for key in ("d", "r")},
                   body_y_counted_with_pitch=True, pitch_residual_crossings=copy.deepcopy(crossings))
              for round_name in ledger.ROUNDS]
    return dict(schema="fw-m7-recovery-public-baseline-v1", workload="b06", m9_revision=ledger.M9_REVISION,
                methods={"d": ledger.ARMS[0], "r": "stock-reduced-v1"}, pairs=rounds)


def focus_report():
    d1, d2, powered, roll, reduced = ledger.ARMS
    values_a = (2e-12, -0.0, -1e-12, 3e-12, 0.0)
    values_b = (2e-9, -3e-9, None, 1e-9, 1e-9)
    arms = {}
    for index, (arm, value_a, value_b) in enumerate(zip(ledger.ARMS, values_a, values_b, strict=True), 1):
        available = value_b is not None
        arms[arm] = dict(binding=dict(id=arm, fingerprint=str(index) * 64), starts=2,
                         attempt_gaps={CASE_B: dict(raw_only=[1], native_failed=[1])} if not available else {},
                         roles={CASE_A: dict(basis="selected_native", pitch_nm=value_a),
                                CASE_B: dict(basis="selected_native" if available else "no_selected_state",
                                             pitch_nm=value_b)},
                         unavailable_roles={} if available else {CASE_B: "no_selected_state"}, discrepancies={})
    unavailable = {CASE_B: {powered: "no_selected_state"}}
    transitions = {
        (d1, d2): (2e-12, -0.0),
        (d2, powered): (-0.0, -1e-12),
        (d2, roll): (-0.0, 3e-12),
    }
    comparisons = []
    for left, right in ((d1, d2), (d2, powered), (d2, roll), (d2, reduced)):
        transition = transitions.get((left, right))
        changes = [] if transition is None else [dict(
            role=CASE_A, left_pitch_nm=transition[0], right_pitch_nm=transition[1], kind="transition_at_zero",
        )]
        comparisons.append(dict(left=left, right=right, matched_roles=1, unavailable_roles=unavailable,
                                changes=changes))
    return dict(schema="fw-m7-checkpoint-audit-v1", stage="sign", wing="b06", group_sha256=GROUP,
                complete_group=True, absent_arms=[], rejected_arms=[], arms=arms, authority_limitations={},
                attempts=[dict(arm=arm, input_ordinal=i, status="authenticated") for i, arm in enumerate(arms, 1)],
                accounted_roles=sorted(CASES), requested=sorted(CASES), paired_roles=[CASE_A],
                unavailable_roles=unavailable, comparisons=comparisons)


class ContinuityTest(unittest.TestCase):
    def based_ledger(self, focused=None):
        raw = encoded(baseline())
        with patch.dict(ledger.BASELINES, {"b06": (len(CASES), digest(raw))}):
            return ledger.wing_ledger("b06", raw, focused)

    def test_pending_preserves_history_for_both_roles(self):
        result = self.based_ledger()
        self.assertEqual(set(result["roles"]), CASES)
        self.assertEqual(result["focused_stock"], {"status": "pending_authenticated_group"})
        row = result["roles"][CASE_A]
        self.assertEqual(set(row["historical"]), set(ledger.ROUNDS))
        self.assertEqual(row["historical"]["cold"]["comparison"]["delta_nm"], -4e-12)
        self.assertEqual(row["installed_d_ad"]["status"], "pending_corrected_installed_comparison")
        self.assertEqual(set(result["historical_maximum_by_round"]["cold"]["ties"]), CASES)

    def test_focus_preserves_common_mask_pair_only_values_and_exact_zero(self):
        raw = encoded(focus_report())
        result = self.based_ledger((raw, GROUP, digest(raw)))
        focus = result["focused_stock"]
        self.assertEqual(focus["common_five_arm_roles"], [CASE_A])
        d1_d2, d2_powered, _, d2_reduced = focus["contrasts"]
        self.assertEqual(d1_d2["outside_common_mask"], [CASE_B])
        self.assertEqual(d1_d2["paired_deltas"][CASE_A]["sign_change"], "transition_at_zero")
        self.assertEqual(d1_d2["paired_deltas"][CASE_B]["sign_change"], "nonzero_crossing")
        self.assertEqual(d1_d2["maximum"]["absolute_delta_nm"], 5e-9)
        self.assertEqual(set(d1_d2["maximum"]["ties"]), {CASE_B})
        self.assertEqual(d2_powered["unavailable_roles"], {CASE_B: {ledger.ARMS[2]: "no_selected_state"}})
        self.assertEqual(d2_reduced["paired_deltas"][CASE_A]["sign_change"], "same_sign")
        reads = result["roles"][CASE_B]["focused_stock"]["observations"]
        self.assertEqual(reads[ledger.ARMS[2]]["attempt_gaps"]["native_failed"], [1])
        self.assertIsNone(reads[ledger.ARMS[2]]["sign"])
        self.assertEqual(focus["historical_cold_direct_v1_to_focused_direct_v1"]["paired_deltas"][CASE_A]["delta_nm"], 0)

    def test_historical_rebound_duplicate_condition_and_missing_round_role(self):
        for mutate in (
            lambda value: value["pairs"][0]["pitch_residual_crossings"][0]["arms"]["r"].update(case_id=CASE_B),
            lambda value: value["pairs"][0]["pitch_residual_crossings"].append(
                value["pairs"][0]["pitch_residual_crossings"][0]),
            lambda value: value["pairs"][0]["pitch_residual_crossings"][0]["role"].update(speed_m_s=10),
            lambda value: value["pairs"][1]["pitch_residual_crossings"].pop(),
        ):
            with self.subTest(mutate=mutate):
                item = baseline()
                mutate(item)
                with self.assertRaises(ValueError):
                    ledger.historical_rows("b06", item, len(CASES))

    def test_focused_wrong_wing_group_arm_role_and_swapped_arm(self):
        for mutate in (
            lambda item: item.update(wing="b19"),
            lambda item: item.update(group_sha256="f" * 64),
            lambda item: item["attempts"][1].update(arm=ledger.ARMS[0]),
            lambda item: item["arms"][ledger.ARMS[0]]["roles"].pop(CASE_A),
            lambda item: item["arms"][ledger.ARMS[0]]["roles"].update(wrong={
                "basis": "selected_native", "pitch_nm": -1e-9}),
            lambda item: item["arms"].update(dict(zip(ledger.ARMS[:2],
                                                    [item["arms"][ledger.ARMS[1]], item["arms"][ledger.ARMS[0]]]))),
            lambda item: item["comparisons"][0].update(matched_roles=2),
            lambda item: item["comparisons"][0]["changes"][0].update(right_pitch_nm=2e-12),
            lambda item: item["arms"][ledger.ARMS[0]]["roles"][CASE_A].update(pitch_nm=True),
        ):
            with self.subTest(mutate=mutate):
                item = focus_report()
                mutate(item)
                with self.assertRaises(ValueError):
                    ledger.authenticated_focus("b06", item, GROUP, CASES)

    def test_rejected_role_reason_is_retained_and_constrained(self):
        item = focus_report()
        arm = ledger.ARMS[2]
        summary = item["arms"][arm]
        summary["roles"][CASE_B] = dict(basis="rejected", pitch_nm=None, reason="sign_raw_reference")
        summary["unavailable_roles"][CASE_B] = "rejected"
        summary["discrepancies"][CASE_B] = "sign_raw_reference"
        for row in [item, *item["comparisons"]]:
            row["unavailable_roles"][CASE_B][arm] = "rejected"
        observations, _, _, _ = ledger.authenticated_focus("b06", item, GROUP, CASES)
        self.assertEqual(observations[arm][CASE_B]["reason"], "sign_raw_reference")
        summary["roles"][CASE_B]["reason"] = "/private/disk"
        with self.assertRaisesRegex(ValueError, "focused_rejection_reason"):
            ledger.authenticated_focus("b06", item, GROUP, CASES)

    def test_report_requires_a_regular_file_before_opening(self):
        for mode in (stat.S_IFDIR, stat.S_IFIFO, stat.S_IFCHR, stat.S_IFLNK):
            with self.subTest(mode=mode), patch.object(ledger.Path, "lstat", return_value=SimpleNamespace(st_mode=mode)), \
                    patch("builtins.open") as open_report:
                with self.assertRaisesRegex(ValueError, "focused_report_regular_file"):
                    ledger.report_bytes("summary.json")
                open_report.assert_not_called()

    @unittest.skipUnless(all(hasattr(os, name) for name in ("mkfifo", "O_NONBLOCK", "O_NOFOLLOW")),
                         "POSIX descriptor flags are unavailable")
    def test_report_replaced_by_fifo_before_open_is_rejected_without_waiting(self):
        original_open = os.open
        with TemporaryDirectory() as root:
            report = ledger.Path(root) / "summary.json"
            report.write_bytes(b"{}")

            def open_replacement(name, flags):
                self.assertEqual(flags & os.O_NONBLOCK, os.O_NONBLOCK)
                self.assertEqual(flags & os.O_NOFOLLOW, os.O_NOFOLLOW)
                report.unlink()
                os.mkfifo(report)
                return original_open(name, flags)

            with patch.object(os, "open", side_effect=open_replacement):
                with self.assertRaisesRegex(ValueError, "focused_report_regular_file"):
                    ledger.report_bytes(report)

    def test_incomplete_reports_and_source_tampering_fail_closed(self):
        raw = encoded(focus_report())
        with self.assertRaisesRegex(ValueError, "source_digest_mismatch"):
            self.based_ledger((raw + b"\n", GROUP, digest(raw)))
        duplicate = b'{"status":"first","status":"second"}'
        with self.assertRaisesRegex(ValueError, "duplicate_json_key"):
            ledger.read_pinned(duplicate, digest(duplicate))
        item = focus_report()
        item["complete_group"] = False
        malformed = encoded(item)
        hist = encoded(baseline())
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch("sys.argv", ["continuity_ledger.py", "--b06", "summary.json", GROUP, digest(malformed)]), \
                patch.object(ledger, "baseline_bytes", return_value=hist), \
                patch.object(ledger, "report_bytes", return_value=malformed), \
                patch.dict(ledger.BASELINES, {"b06": (len(CASES), digest(hist))}), \
                redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as outcome:
            ledger.main()
        self.assertEqual(outcome.exception.code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("focused_group_incomplete", stderr.getvalue())
        self.assertNotIn("summary.json", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
