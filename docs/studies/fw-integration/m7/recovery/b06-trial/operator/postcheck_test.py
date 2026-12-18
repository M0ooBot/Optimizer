"""Offline contract checks for the compact public B06 postchecks."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import postcheck as check


class ClientProjection(unittest.TestCase):
    def fixture(self, root, *, wrong_wait=False, wrong_replacement=False, wrong_commit_clock=False):
        def write(file, value):
            raw = check.tree.encode(value)
            (root / file).write_bytes(raw)
            return check.tree.digest(raw)

        request = {"name": "screen_design", "arguments": {"engine": check.ENGINE, "configuration": "stock-direct-v2",
                    "candidate_revision": "b06", "design_folder": "flying-wing-1", "preview": False}}
        response = {"run_id": "fw_routine-" + "f" * 32, "status": "completed", "result": "/home/example/private/result.json"}
        commit = {"event": "committed", "counters": {"native_processes_started": 1}, **response}
        events = [(1, 0.5, {"event": "observation", "milestone": "complete_cg", "provisional": False}),
                  (2, 1.0, {"event": "native_started", "attempt_id": "A", "method": "AVL"}),
                  (2, 1.2, {"event": "native_finished", "attempt_id": "B" if wrong_wait else "A", "method": "AVL"}),
                  (2, 39.0, {"event": "observation", "milestone": "provisional_cg", "provisional": True,
                             "observation_id": "cg", "source_ids": ["forward"]}),
                  (2, 562.0, {"event": "retraction", "observation_id": "cg",
                              "replacement_id": "wrong" if wrong_replacement else "complete"}),
                  (2, 562.5, {"event": "observation", "milestone": "complete_cg", "provisional": False,
                              "observation_id": "complete", "source_ids": ["forward", "aft"]}),
                  (2, 650.0, commit)]
        event_bytes = b"".join(check.tree.encode(dict(request_id=rid, received_s=t, event=event)) for rid, t, event in events)
        (root / "events.jsonl").write_bytes(event_bytes)
        receipt = {"request_sha256": write("request.json", request), "response_sha256": write("response.json", response),
                   "status": "committed", "server_cleanup_ok": True, "pre_submit_preview_sha256": "f" * 64,
                   "events_sha256": check.tree.digest(event_bytes), "commit_notice": commit,
                   "commit_notice_received_s": 640.0 if wrong_commit_clock else 650.0}
        receipt_sha = write("receipt.json", receipt)
        delivery_sha = write("delivery.json", {"receipt_sha256": receipt_sha, "receipt_deadline_missed": False,
                                              "submission_through_committed_receipt_s": 652.0})
        return dict(receipt_sha256=receipt_sha, delivery_sha256=delivery_sha)

    def test_clock_uses_ordinary_request_and_complete_observation(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            pins = self.fixture(root)
            _, _, public = check.client("b06-v2", root, **pins)
            self.assertEqual(public["clocks"]["complete_cg_received_s"], 562.5)
            self.assertEqual(public["clocks"]["receipt_excess_over_300_s"], 352.0)
            self.assertEqual(public["work"]["by_method"]["AVL"], {"starts": 1, "reaps": 1})
            self.assertEqual(public["retractions"][0]["event_line"], 5)
            self.assertNotIn("/home/example", check.tree.encode(public).decode())

    def test_mismatched_native_wait_is_rejected(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            pins = self.fixture(root, wrong_wait=True)
            with self.assertRaisesRegex(ValueError, "Native event ownership"):
                check.client("b06-v2", root, **pins)

    def test_changed_event_stream_is_rejected_before_clocks_are_used(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            pins = self.fixture(root)
            with (root / "events.jsonl").open("ab") as stream:
                stream.write(b"not JSON\n")
            with self.assertRaisesRegex(ValueError, "event stream differs"):
                check.client("b06-v2", root, **pins)

    def test_rehashed_receipt_and_delivery_cannot_replace_outside_pins(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            pins = self.fixture(root)
            receipt = root / "receipt.json"
            delivery = root / "delivery.json"
            original_receipt = receipt.read_bytes()
            forged = check.tree.document(original_receipt) | {"ordinary_request_roundtrip_s": 0.01}
            receipt.write_bytes(check.tree.encode(forged))
            new_delivery = check.tree.document(delivery.read_bytes()) | {
                "receipt_sha256": check.tree.digest(receipt.read_bytes()), "submission_through_committed_receipt_s": 0.02}
            delivery.write_bytes(check.tree.encode(new_delivery))
            with self.assertRaisesRegex(ValueError, "receipt differs from the independently recorded digest"):
                check.client("b06-v2", root, **pins)
            receipt.write_bytes(original_receipt)
            with self.assertRaisesRegex(ValueError, "delivery differs from the independently recorded digest"):
                check.client("b06-v2", root, **pins)

    def test_wrong_retraction_and_commit_clock_are_rejected(self):
        controls = (("wrong_replacement", "complete replacement"), ("wrong_commit_clock", "commit event or clock"))
        for key, expected in controls:
            with self.subTest(key=key), TemporaryDirectory() as temp:
                root = Path(temp)
                pins = self.fixture(root, **{key: True})
                with self.assertRaisesRegex(ValueError, expected):
                    check.client("b06-v2", root, **pins)


class PublicEvidence(unittest.TestCase):
    def test_relative_saved_pointer_survives_path_scrubbing(self):
        value = {"reference": check.source("result.json", "/mission/installation"),
                 "reason": "Missing /home/example/private folder/run.dat", "host": "private",
                 "foreign": {"pointer": "C:\\Users\\example\\Private Folder\\run.dat"}}
        public = check.sanitize(value)
        self.assertEqual(public["reference"], value["reference"])
        self.assertEqual(public["reason"], "Missing [local path removed]")
        self.assertEqual(public["foreign"]["pointer"], "[local path removed]")
        self.assertNotIn("host", public)

    def test_roll_failure_bases_are_ranked_separately(self):
        def roll(state):
            return {"checks": {}, "state": {"parent_supported": True, "assessment": "fail", **state},
                    "reader": {"observation_verified": True, "execution": "dispatched"},
                    "planned": {"category": "roll", "condition": {"speed_m_s": 8}}}

        rows = {
            "empty": roll({"sign": 1, "travel_margin_deg": -0.2, "available_roll_range_deg": [1, .8]}),
            "shortfall": roll({"sign": 1, "travel_margin_deg": -7, "endpoint_residuals": [1, 2]}),
            "opposite": roll({"sign": -1, "travel_margin_deg": -.5, "endpoint_residuals": [2, 3]}),
            "unsupported": roll({"sign": -1, "travel_margin_deg": -12, "endpoint_residuals": [2, 3],
                                 "parent_supported": False}),
        }
        ranking = check.ranks(rows)
        found = ranking["signed_roll"]
        self.assertEqual(len(found), 3)
        self.assertEqual({row["lowest"][0]["case_id"] for row in found}, set(rows) - {"unsupported"})
        self.assertEqual(ranking["unranked_signed_roll"][0]["case_id"], "unsupported")

    def test_comparison_rejects_missing_or_extra_unmatched_side(self):
        for groups in ({"baseline": []}, {"baseline": [], "edited": [], "other": []}):
            with self.subTest(groups=groups), TemporaryDirectory() as temp:
                path = Path(temp) / "comparison.json"
                path.write_bytes(check.tree.encode({"unmatched": groups}))
                with self.assertRaisesRegex(ValueError, "exact baseline and edited unmatched groups"):
                    check.comparison(SimpleNamespace(comparison=path))

    def test_reader_publishes_raw_saved_requirement_governor(self):
        requirement = {"W3": {"assessment": "fail", "governing_case": "saved-case"}}
        installation = {"W9": "open"}
        identity = {"run_id": "run", "revision": "b06", "owner_verified": True, "run_id_verified": True}
        saved = {"run_id": "run", "revision": "b06", "mission": {"installation": installation}, "cases": [],
                 "mission_result": {"report": {"requirements": requirement}, "records": {}}, "margins": []}
        catalog = {"run": identity, "summary": {"requirements": {"W3": {"governing_case": "incorrect"}}}, "warnings": []}
        reader = SimpleNamespace(_load=lambda *args: (catalog, Path("."), saved),
                                 inspect_saved=lambda *args: {"geometry": {"installation": installation}},
                                 saved_mission_overview=lambda *args: {}, _low_speed_detail=lambda *args: None)
        with patch.dict(sys.modules, {"planeopt": SimpleNamespace(fw_results=reader)}):
            report = check.read_saved(Path("."), saved, "a" * 64)
        self.assertEqual(report["requirements"], requirement)


if __name__ == "__main__":
    unittest.main()
