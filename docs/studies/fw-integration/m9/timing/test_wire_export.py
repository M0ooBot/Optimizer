"""Exercise public wire projection with synthetic process identities and receipts."""

import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import wire_export as wire


def event(kind, sequence, **fields):
    return dict(schema=wire.EVENT_SCHEMA, event=kind, sequence=sequence, elapsed_s=sequence / 10,
                counters={"native_processes_started": int(sequence >= 2), "native_processes_reaped": int(sequence >= 3)},
                **fields)


def progress(payloads):
    return [dict(record="progress", at_ns=100_000_000 * (index + 1), event=row)
            for index, row in enumerate(payloads)]


def records(rows):
    return b"".join(wire.canonical(row) + b"\n" for row in rows)


class PublicWireTests(unittest.TestCase):
    def setUp(self):
        self.cases = {"wing-case", "flow5.cruise"}
        self.run = "fw_routine-" + "b" * 32
        self.geometry = self.run + ":geometry"
        self.observations = {self.geometry: .8}
        self.pid, self.tick, self.worker = 53109, 816485, 53115
        self.attempt_id = f"avl:{self.pid}:{self.tick}"
        self.native = dict(method="avl", attempt_id=self.attempt_id, work_id="wing-case", case_id="wing-case",
                           pid=self.pid, start_ticks=self.tick, worker_pid=self.worker)
        self.events = [event("submitted", 1, engine="fw-successor-routine-v1"),
                       event("plan_ready", 2, work_bounds={"logical_cases": 2}),
                       event("case_dispatched", 3, case_id="wing-case"),
                       event("native_started", 4, **self.native), event("native_finished", 5, status="returned", **self.native),
                       event("case_accounted", 6, case_id="wing-case"), event("case_accounted", 7, case_id="flow5.cruise"),
                       event("observation", 8, observation_id=self.geometry, milestone="geometry", source_ids=[self.attempt_id]),
                       event("committed", 9, run_id=self.run, status="completed",
                             result=f"/private-stage/runs/{self.run}/result.json")]
        counters = dict.fromkeys(wire.WORK_KEYS, 0)
        updates = ({}, {"logical_cases_planned": 2}, {"logical_cases_dispatched": 1},
                   {"native_operating_points_attempted": 1, "native_processes_started": 1},
                   {"native_operating_points_completed": 1, "native_processes_reaped": 1},
                   {"logical_cases_accounted": 1}, {"logical_cases_accounted": 1}, {}, {})
        for row, update in zip(self.events, updates):
            for key, count in update.items():
                counters[key] += count
            row["counters"] = dict(counters)

    def projector(self):
        return wire.Projector(self.cases, set(self.observations))

    def spec(self, artifacts=None):
        meta = dict(record="attempt", id="b19-cold-d", arm="d", round="cold", submission_ns=0, structured_response_ns=1_000_000_000)
        measured = dict(work=self.events[-1]["counters"], client={"commit_event_s": .9})
        return meta, measured, artifacts, self.cases, self.observations

    def test_avl_links_and_flow5_pid_branch_are_preserved_without_original_ids(self):
        transform = self.projector()
        public = [transform.event(row) for row in self.events]
        started, finished, cited = (public[index] for index in (3, 4, 7))
        self.assertEqual(started["attempt_id"], finished["attempt_id"])
        self.assertEqual(cited["source_ids"], [started["attempt_id"]])
        self.assertEqual(started["attempt_id"], f"avl:{started['pid']}:{started['start_ticks']}")
        self.assertNotEqual(started["worker_pid"], started["pid"])
        self.assertEqual(self.projector().event(self.events[3]), started)
        flow = transform.event(event("native_started", 6, method="flow5", work_id="flow5.cruise.bracket", case_id="flow5.cruise",
                                     attempt_id=f"flow5:cruise:bracket:{self.pid}", pid=self.pid, worker_pid=self.worker))
        self.assertEqual(flow["attempt_id"], f"flow5:cruise:bracket:{started['pid']}")
        self.assertEqual(public[-1]["run_id"], "run-0001")
        self.assertEqual(cited["observation_id"], "run-0001:geometry")
        self.assertNotIn("result", public[-1])
        raw = records(public)
        for original in (str(self.pid), str(self.tick), str(self.worker), self.run, "/private-stage"):
            self.assertNotIn(original.encode(), raw)
        wire.verify_progress(self.spec(), progress(public))

    def test_unreviewed_text_keys_reasons_and_id_shapes_fail_closed(self):
        original = self.events[7]
        for altered in (original | {"data": {"credential": "hidden"}},
                        original | {"data": {"installation": {"frame": "/opaque/local"}}},
                        original | {"source_ids": ["avl:unreviewed:19"]},
                        original | {"source_ids": ["Bearer opaque-token"]},
                        event("retraction", 7, observation_id="geometry", reason="arbitrary safe-looking text")):
            with self.subTest(event=altered["event"]), self.assertRaises(ValueError):
                self.projector().event(altered)
        with self.assertRaisesRegex(ValueError, "Repeated"):
            wire.parse('{"at_ns": 1, "at_ns": 2}')

    def test_derived_observation_ids_cannot_hide_a_second_run(self):
        foreign = "fw_routine-" + "c" * 32 + ":geometry"
        transform = wire.Projector(self.cases, {self.geometry, foreign})
        retained = transform.event(self.events[7])
        self.assertEqual(retained["observation_id"], "run-0001:geometry")
        with self.assertRaisesRegex(ValueError, "different original run"):
            transform.event(self.events[7] | {"observation_id": foreign})

    def test_public_verifier_rejects_mismatched_joins_and_milestone_clock(self):
        projector = self.projector()
        original = progress([projector.event(row) for row in self.events])
        shifted = [*original[:7], original[7] | {"at_ns": original[7]["at_ns"] + 1}, original[8]]
        with self.assertRaisesRegex(ValueError, "ledger differs"):
            wire.verify_progress(self.spec(), shifted)
        missing_dispatch = [*original[:2], *original[3:]]
        for ordinal, row in enumerate(missing_dispatch, 1):
            row["event"] = row["event"] | {"sequence": ordinal}
        with self.assertRaisesRegex(ValueError, "Intermediate"):
            wire.verify_progress(self.spec(), missing_dispatch)
        projector = self.projector()
        original = progress([projector.event(row) for row in self.events])
        original[7]["event"]["source_ids"] = ["avl:process-9999:start-0001"]
        with self.assertRaisesRegex(ValueError, "earlier returned"):
            wire.verify_progress(self.spec(), original)

    def test_sealed_source_binding_and_reproducible_public_container(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            target = root / "b19" / "cold-d"
            target.mkdir(parents=True)
            arrivals = [{"at_ns": row["at_ns"], "raw_message": wire.canonical(row["event"]).decode()}
                        for row in progress(self.events)]
            normalized = [dict(record="submission", at_ns=0),
                          *[dict(record="event", event=payload, **arrival) for arrival, payload in zip(arrivals, self.events)],
                          dict(record="response", at_ns=1_000_000_000)]
            artifacts = {}
            for name, data in (("wire", arrivals), ("capture", normalized)):
                payload = records(data)
                (target / f"{name}.jsonl").write_bytes(payload)
                artifacts[name] = dict(sha256=wire.digest(payload), exact_bytes=len(payload))
            spec = self.spec(artifacts)
            reference = {"record": "campaign", "schema": wire.SCHEMA, "workload": "b19"}, [spec]
            with patch.object(wire, "reference", return_value=reference):
                first = wire.write(root, root)
                self.assertEqual(first, wire.write(root, root))
                self.assertEqual(wire.verify(first, root)["progress_records"], 9)
                self.assertEqual(first[4:8], b"\0" * 4)
                with self.assertRaisesRegex(ValueError, "Deterministic"):
                    wire.verify(gzip.compress(gzip.decompress(first), mtime=1), root)
                (target / "wire.jsonl").write_bytes(records(arrivals[:-1]))
                with self.assertRaisesRegex(ValueError, "digest differs"):
                    wire.write(root, root)


if __name__ == "__main__":
    unittest.main()
