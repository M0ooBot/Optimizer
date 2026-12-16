"""Exercise attribution using inert receipt, disk and saved-inventory fixtures."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import attribution as tool


def jsonl(rows):
    return b"".join(json.dumps(row, sort_keys=True).encode() + b"\n" for row in rows)


def event(at, kind, elapsed, **fields):
    return dict(record="event", at_ns=round(at * tool.NS), event={"event": kind, "elapsed_s": elapsed, **fields})


def group(size, files, *, allocated=None, unreadable=0):
    return dict(file_bytes=size, files=files, allocated_bytes=allocated, unreadable_entries=unreadable,
                disappeared_entries=0, skipped_links_or_special=0)


def sample(start, stop, *, scratch=0, retained=0, files=0, unclean=False):
    groups = {name: group(0, 0, allocated=0) for name in tool.DISK_GROUPS}
    groups["scratch"] = group(scratch, int(scratch != 0), allocated=scratch * 2, unreadable=int(unclean))
    groups["public_retained"] = group(retained, files, allocated=retained * 2)
    groups["combined"] = group(scratch + retained, int(scratch != 0) + files,
                               allocated=(scratch + retained) * 2, unreadable=int(unclean))
    return dict(record="sample", started_monotonic_ns=start * tool.NS, finished_monotonic_ns=stop * tool.NS, groups=groups)


class AttributionTests(unittest.TestCase):
    def test_reap_clock_bridge_uses_actual_occurrence_and_excludes_supervisor_cleanup(self):
        submit, received = 100, 109
        capture = [dict(record="submission", at_ns=submit * tool.NS),
                   event(100.25, "submitted", .05),
                   event(105.3, "native_finished", 5.1, occurred_elapsed_s=5.0, method="avl", case_id="latest"),
                   event(105.5, "native_finished", 5.15, occurred_elapsed_s=4.9, method="flow5", case_id="last-received"),
                   event(105.9, "native_finished", 5.6, occurred_elapsed_s=5.5, method="avl", case_id="supervisor",
                         cleanup="process group reaped by request supervisor"),
                   event(106, "case_accounted", 5.7), event(108, "committed", 7.7),
                   dict(record="response", at_ns=received * tool.NS)]
        result = tool.relative_timeline(capture, submit * tool.NS, received * tool.NS)
        self.assertEqual(result["latest_reap_case"], "latest")
        self.assertEqual(result["server_last_timestamped_process_reap_s"], 5.0)
        self.assertEqual(result["client_last_reap_event_receipt_s"], 5.5)
        self.assertEqual(result["supervisor_cleanup_notifications"], 1)
        self.assertAlmostEqual(result["client_to_actual_last_process_reap_bound_s"][1], 5.200001)
        self.assertEqual(result["client_last_accounted_to_commit_s"], 2)
        self.assertEqual(result["client_commit_to_structured_response_s"], 1)

    def test_finalized_estimates_are_distinct_from_retracted_and_outstanding(self):
        estimate = dict(observation_kind="signed-roll-estimate", case_id="roll-test", sign=-1, role="launch")
        capture = [event(0, "observation", 0, observation_id="a", **estimate),
                   event(1, "observation", 1, observation_id="b", **estimate),
                   event(2, "retraction", 2, observation_id="a", reason="Direct roll evidence superseded a provisional estimate"),
                   event(3, "case_accounted", 3, support="estimated", estimate_observation_id="b")]
        result = tool.estimate_counts(capture, None)
        self.assertEqual((result["signed_roll_published"], result["signed_roll_retracted"],
                          result["signed_roll_finalized"], result["signed_roll_outstanding"]), (2, 1, 1, 0))
        self.assertEqual(result["retraction_reasons"], {"superseded_by_direct_evidence": 1})

    def test_same_scan_combined_peak_and_incomplete_scan_are_separate(self):
        header = dict(record="header", schema="fw-m9-disk-samples-v1", interval_ns=30 * tool.NS,
                      monotonic_origin_ns=0, utc_origin_ns=1000 * tool.NS)
        rows = [sample(5, 7, scratch=20), sample(35, 37, retained=30, files=6),
                sample(65, 67, retained=28, files=6, scratch=10, unclean=True)]
        peaks = {name: {key: value for key, value in row.items() if key != "files"}
                 for name, row in tool.sample_peaks(rows).items()}
        end = dict(record="end", samples=len(rows), finished_monotonic_ns=68 * tool.NS, observed_peaks=peaks)
        read, _, complete = tool.read_disk(jsonl([header, *rows, end]))
        self.assertTrue(complete)
        window = tool.disk_window(read, 6 * tool.NS, 66 * tool.NS)
        self.assertEqual(window["sample_count"], 3)
        self.assertEqual(window["fully_contained_samples"], 1)
        self.assertEqual(window["sampled_peaks"]["combined"]["file_bytes"], 38)
        self.assertEqual(window["sampled_clean_peaks"]["combined"]["file_bytes"], 30)
        begin, finish = [dict(at_ns=seconds * tool.NS, utc_ns=(1000 + seconds) * tool.NS) for seconds in (6, 66)]
        self.assertTrue(tool.disk_clock_link(rows, header, begin, finish)["usable_temporal_join"])
        self.assertFalse(tool.disk_clock_link(rows, header | {"utc_origin_ns": 900 * tool.NS}, begin, finish)["usable_temporal_join"])
        rows[0]["groups"]["combined"]["file_bytes"] += 1
        with self.assertRaisesRegex(ValueError, "same-scan"):
            tool.read_disk(jsonl([header, *rows, end]))

    def test_saved_size_increment_requires_public_file_count_plateau(self):
        saved = dict(exact_original_file_count=2, original_public_bytes_exact=None)
        attempt = dict(saved=saved, timeline={"client_commit_event_receipt_s": 3})
        audit = {"submission_ns": 8 * tool.NS}
        rows = [sample(1, 2), sample(15, 16, retained=10, files=2)]
        tool.sampled_public_deltas(rows, [attempt], [audit])
        self.assertEqual(saved["sampled_retained_public_increment"], {"file_bytes": 10, "allocated_bytes": 20, "files": 2})
        self.assertIsNone(saved["original_public_bytes_exact"])

    def test_audited_failed_attempt_can_have_no_reconciled_client_timeline(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            directory = root / "b19" / "cold-d"
            directory.mkdir(parents=True)
            slot = dict(id="b19-cold-d", workload="b19", round="cold", arm="d")
            blobs = {"request": b"{}", "preview": b"{}", "capture": b"malformed prefix\n", "wire": b"private diagnostic"}
            records = {}
            for key, blob in blobs.items():
                filename = key + (".jsonl" if key in {"wire", "capture"} else ".json")
                dest = directory / filename
                dest.write_bytes(blob)
                records[key] = dict(path=dest.relative_to(root).as_posix(), sha256=tool.digest(blob))
            step = {**slot, "artifacts": {key: records[key] for key in ("request", "preview", "capture")},
                    "wire_capture": records["wire"], "status": "transport_failed"}
            original = json.dumps(step).encode()
            (directory / "attempt.json").write_bytes(original)
            audited = dict(status="transport_failed", artifact_sha256={key: tool.digest(blob) for key, blob in blobs.items()},
                           original_attempt_sha256=tool.digest(original))
            boundaries = [{"id": slot["id"], "at_ns": 1, "event": "submission"},
                          {"id": slot["id"], "at_ns": 2, "event": "transport_failure"}]
            report, _, _ = tool.read_attempt(root, slot, step, audited, None, boundaries, None)
            self.assertEqual(report["timeline_unavailable"], "no_audited_client_prefix")
            self.assertEqual(report["exact_private_file_count"], 5)
            self.assertNotIn("private diagnostic", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
