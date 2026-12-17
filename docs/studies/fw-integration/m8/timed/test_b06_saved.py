"""In-memory controls for B06 authentication and public receipt reconciliation."""

from copy import deepcopy
from gzip import decompress
import unittest

import b06_saved as replay


def estimation():
    parent, other = "launch.initial.level", "launch.initial.off"
    key = parent + ".roll.plus.high"
    plan = dict(case_id=key, category="roll", mode="off", condition={"speed_m_s": 8}, depends_on=[parent, other],
                method_bounds={"estimate_possible": True})
    public = plan | dict(support="estimated", source_ids=[parent])
    state = dict(status="estimate-only", reduction_estimate={"status": "estimated"}, parent_state_sha256="a" * 64)
    hashes = {"full": "b" * 64, "summary": replay.candidate.digest(replay.candidate.canonical(state))}
    record = dict(id=key, phase="roll", mode="off", condition=plan["condition"], dispatch_gap=None,
                  parent=parent, shared_from=None, counts={}, state=state, observation_hashes=hashes)
    observation = dict(category="roll", support="estimated", public_case_sha256=replay.identity.compact_sha(public),
                       observation_hashes=hashes, dense_case_object_sha256="c" * 64, native_evidence_pointer=f"/evidence_index/{key}")
    records = {key: record, parent: {"observation_hashes": {"full": "a" * 64}}, other: {"observation_hashes": {"full": "d" * 64}}}
    evidence = {key: {"attempts": {}, "case": "c" * 64}}
    return key, public, plan, observation, records, evidence


def native_only():
    inventory = {"result.json": "a" * 64, "scheduler.json": "b" * 64} | {f"objects/{letter * 64}": letter * 64 for letter in "cdef"}
    obj = {value: key for key, value in inventory.items() if key.startswith("objects/")}
    observed = dict(original_files=inventory, saved_result_sha256="a" * 64, scheduler_sha256="b" * 64)
    reported = dict(original_file_count=len(inventory), original_inventory_sha256=replay.identity.compact_sha(inventory),
                    evidence_object_count=len(obj), saved_result_sha256="a" * 64, scheduler_sha256="b" * 64)
    attempt = dict(saved=reported, external_work_by_method={"avl": {"process_starts": 2}}, diagnostics={"flow5": None})
    parent = dict(phase="launch", mode="off", state={"status": "unresolved", "state_id": None})
    saved = dict(bindings={"snapshot_hashes": {}}, blob_index=obj, flow5={"enabled": False, "comparisons": {}},
                 work={"method_counts": {"avl": {"native_attempts_started": 2, "native_attempts_reaped": 2}}},
                 vsm={"blob": "c" * 64}, mission_result={"records": {"first": parent, "second": deepcopy(parent)}},
                 evidence_index={"first": dict(case="d" * 64, attempts={"1": {"native": {"deck": "e" * 64}}}),
                                 "second": dict(case="f" * 64, attempts={"2": {"native": {"deck": "e" * 64}}})})
    return saved, observed, attempt


class B06SavedReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.anchors = replay.anchors()
        cls.attribution = replay.candidate.decode(replay.bound_file("attribution.json"))
        cls.disk = [replay.candidate.decode(raw) for raw in decompress(replay.bound_file("disk.jsonl.gz")).splitlines()]
        cls.tree = replay.candidate.decode(replay.bound_file("tree-end.json"))

    def test_public_campaign_and_receipt_storage_replay(self):
        outcome = replay.audit_receipts(self.anchors, self.attribution, self.disk, self.tree)
        self.assertEqual(len(outcome["attempts"]), 8)
        self.assertEqual(outcome["disk"]["samples"], 462)
        self.assertEqual(outcome["disk"]["peaks"]["combined"]["allocated_bytes"], 5356441600)
        self.assertEqual(len(outcome["sampled_public_increases"]), 8)
        self.assertFalse(outcome["timing_qualified"])

    def test_estimate_must_bind_its_immediate_physical_parent(self):
        data = estimation()
        replay.check_estimate(*data)
        key, row, plan, observation, records, _ = data
        other = plan["depends_on"][1]
        records[key]["parent"] = other
        row["source_ids"] = [other]
        observation["public_case_sha256"] = replay.identity.compact_sha(row)
        records[key]["state"]["parent_state_sha256"] = records[other]["observation_hashes"]["full"]
        with self.assertRaisesRegex(ValueError, "different parent observation"):
            replay.check_estimate(*data)

    def test_active_native_evidence_cannot_credit_terminal_estimate(self):
        data = estimation()
        data[-1][data[0]]["attempts"]["1"] = {"state": "f" * 64}
        with self.assertRaisesRegex(ValueError, "claims direct evidence"):
            replay.check_estimate(*data)

    def test_native_only_evidence_cannot_credit_supported_return(self):
        data = native_only()
        self.assertEqual(replay.b06_objects(*data), 2)
        data[0]["mission_result"]["records"]["first"]["state"]["status"] = "supported"
        with self.assertRaisesRegex(ValueError, "native-only attempt claims resolved"):
            replay.b06_objects(*data)

    def test_cg_denominator_and_nonempty_milestone_identity(self):
        attempt = self.anchors["report"]["attempts"][0]
        baseline = self.anchors["details"][attempt["id"]]
        detail = deepcopy(baseline)
        aero = next(row for row in detail["observation_history"] if row["milestone"] == "aerodynamic")
        aero["id"] = ""
        with self.assertRaisesRegex(ValueError, "milestone identities"):
            replay.client_clocks(attempt, detail)
        detail = deepcopy(baseline)
        complete = next(row for row in detail["observation_history"] if row["milestone"] == "complete_cg")
        omitted = complete["sources"].pop()
        complete["source_support"].pop(omitted)
        with self.assertRaisesRegex(ValueError, "complete CG denominator"):
            replay.client_clocks(attempt, detail)

    def test_displaced_attribution_and_storage_fail(self):
        altered = deepcopy(self.attribution)
        altered["attempts"][0]["timeline"]["client_commit_event_receipt_s"] += 1
        with self.assertRaisesRegex(ValueError, "client commit clock"):
            replay.audit_receipts(self.anchors, altered, self.disk, self.tree)
        altered = deepcopy(self.attribution)
        altered["attempts"][0]["saved"]["sampled_retained_public_increment"]["allocated_bytes"] += 4096
        with self.assertRaisesRegex(ValueError, "sampled retained public increment"):
            replay.audit_receipts(self.anchors, altered, self.disk, self.tree)

    def test_encoded_request_must_have_original_reported_length(self):
        altered = deepcopy(self.attribution)
        attr = altered["attempts"][0]
        attr["artifacts"]["request"]["exact_bytes"] += 1
        attr["exact_private_bytes"] += 1
        with self.assertRaisesRegex(ValueError, "capture lengths differ"):
            replay.audit_receipts(self.anchors, altered, self.disk, self.tree)

    def test_pair_order_cannot_hide_overlapping_submissions(self):
        report = deepcopy(self.anchors["report"])
        earlier, later = report["attempts"][:2]
        later["submission_ns"] = earlier["endpoint_ns"] - 1
        with self.assertRaisesRegex(ValueError, "attempts overlap"):
            replay.audit_campaign(report, self.anchors["details"])


if __name__ == "__main__":
    unittest.main()
