import json
import unittest
from unittest.mock import patch

import receipt_forensics as forensic


class ReceiptForensicTests(unittest.TestCase):
    def test_exact_json_distinguishes_sign_types_missing_and_unknown_paths(self):
        left = {"a": -0.0, "b": 1, "c": None}
        right = {"a": 0.0, "b": 1.0}
        paths = {path for path, _, _ in forensic.differences(left, right)}
        self.assertEqual(paths, {("a",), ("b",), ("c",)})
        self.assertEqual(forensic.scalar(forensic.MISSING), {"present": False})
        for value in ("/var/private/run", "/dev/shm/private", "warning at /run/private", "C:\\Users\\Private"):
            self.assertEqual(set(forensic.scalar(value)), {"value_sha256"})
        self.assertEqual(forensic.scalar("unsupported_control_state"), "unsupported_control_state")

    def test_flow_log_allows_only_known_exact_duration_token(self):
        log = (b"Connecting triangular panels...   done in 0.044 s\n"
               b"   LAPACK - LU factorization...         done in 0.321 s\n"
               b"physical result: 12.000\n"
               b"unlisted duration...   done in 0.318 s\n")
        changed = log.replace(b"0.044", b"0.045").replace(b"0.321", b"1.100").replace(b"12.000", b"12.001")
        changed = changed.replace(b"0.318", b"0.319")
        detail = {"timing_differences": [], "other_differences": []}
        forensic.explain_log([log, changed], [{"mesh_seconds": .049, "solve_seconds": 1.0}] * 2, detail)
        self.assertEqual(detail["timing_differences"], [
            {"line": 1, "stage": "Connecting triangular panels", "mcp_seconds": "0.044", "api_seconds": "0.045"},
        ])
        self.assertEqual([row["line"] for row in detail["other_differences"]], [2, 3, 4])

    def test_case_identity_requires_matching_returned_work_and_history(self):
        returned = dict(signature={"owning_case": "producer", "work_id": "producer", "case_attempt": 1},
                        receipt={"attempt_id": "a", "finish_sequence": 4})
        first = ({"a": returned}, {"alias": {"source_ids": ["a"], "sequence": 8}},
                 {"alias": {"source_id": "a", "source_case_id": "producer", "work_id": "producer", "sequence": 6}})
        second = ({"b": returned | {"receipt": {"attempt_id": "b", "finish_sequence": 5}}},
                  {"alias": {"source_ids": ["b"], "sequence": 9}},
                  {"alias": {"source_id": "b", "source_case_id": "producer", "work_id": "producer", "sequence": 6}})
        runs = [{"wire": {"cases": [{"case_id": "alias", "support": "direct", "source_ids": [name]}]}}
                for name in ("a", "b")]
        solved, other = forensic.explain_cases(runs, [first, second])
        self.assertEqual(other, [])
        self.assertEqual(solved[0]["same_returned_work"]["case_attempt"], 1)
        self.assertEqual(solved[0]["api"]["reuse_sequence"], 6)
        wrong_work = ({"b": second[0]["b"] | {"signature": returned["signature"] | {"case_attempt": 2}}}, *second[1:])
        wrong_order = (second[0], second[1], {"alias": second[2]["alias"] | {"sequence": 3}})
        for bad in (wrong_work, wrong_order):
            passed, unidentified = forensic.explain_cases(runs, [first, bad])
            self.assertEqual(passed, [])
            self.assertEqual(unidentified, [{"path": "/alias/source_ids/0", "mcp": "a", "api": "b"}])

    def test_vsm_clock_fields_do_not_hide_a_physical_change(self):
        common = {"started": 0.0, "finished": 4.0, "counts": {"native_calls": 1},
                  "timing_s": {"preparation": 1.0, "polar_preparation": .5, "sweep": 2.0, "total": 3.0}}
        values = [
            common | {"samples": [{"id": "polar:0", "alpha_deg": 0.0, "force_n": 1.0, "wall_seconds": .5}]},
            common | {"samples": [{"id": "polar:0", "alpha_deg": 0.0, "force_n": 1.1, "wall_seconds": .6}]},
        ]
        events = [{"event": "vsm_progress", "case_id": "low-speed.vsm", "count": 1, "at": 2.0},
                  {"event": "case_accounted", "case_id": "low-speed.vsm", "at": 4.0}]
        scheduler = json.dumps({"events": {"native_and_observations": events}}).encode()
        runs = [{"saved": {"vsm": {"blob": "blob"}}, "proof": {"scheduler_sha256": "scheduler"}, "route": None}] * 2
        with (patch.object(forensic.comparison, "read_object", side_effect=values),
              patch.object(forensic.comparison, "raw_file", return_value=scheduler)):
            result = forensic.vsm_changes(runs)
        self.assertEqual(result["explained"][0]["path"], "/samples/0/wall_seconds")
        self.assertEqual(result["other_differences"], [{"path": "/samples/0/force_n", "mcp": 1.0, "api": 1.1}])
        broken = common | {"timing_s": common["timing_s"] | {"total": 3.1},
                           "samples": values[0]["samples"]}
        with (patch.object(forensic.comparison, "read_object", return_value=broken),
              patch.object(forensic.comparison, "raw_file", return_value=scheduler),
              self.assertRaisesRegex(ValueError, "saved worker clock")):
            forensic.vsm_changes(runs)


if __name__ == "__main__":
    unittest.main()
