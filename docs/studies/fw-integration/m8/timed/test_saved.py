"""In-memory controls for saved-index authentication and output privacy."""

from copy import deepcopy
from gzip import GzipFile
from io import BytesIO
import unittest

import saved


def compressed(raw):
    target = BytesIO()
    with GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as stream:
        stream.write(raw)
    return target.getvalue()


def fixture():
    sha = saved.candidate.digest
    identifier = "b19-cold-d"
    sources = {"d/request.json.gz": b"request", "d/preview.json.gz": b"preview"}
    raw = b'{"schema":"example"}'
    payload = compressed(raw)
    member = dict(bytes=len(raw), gzip_bytes=len(payload), gzip_sha256=sha(payload), private_disclosure_counts={}, sha256=sha(raw))
    slot = dict(id=identifier, arm="d", round="cold", original_attempt_sha256="a" * 64, status="completed",
                saved=dict(saved_result_sha256=sha(raw), scheduler_sha256="b" * 64),
                artifact_sha256=dict(request=sha(b"request"), preview=sha(b"preview"), result="c" * 64))
    report = dict(workload="b19", purpose="nominal", source="d" * 40, service_wheel_sha256="e" * 64,
                  exact_artifact_sha256=dict(capture_index="f" * 64, plan="1" * 64), attempts=[slot])
    attempt = {key: slot[key] for key in ("id", "arm", "round", "original_attempt_sha256")}
    attempt.update(saved_result_sha256=sha(raw), saved_scheduler_sha256="b" * 64, returned_result_sha256="c" * 64,
                   request_sha256=sha(b"request"), preview_sha256=sha(b"preview"))
    manifest = dict(schema="fw-m9-saved-result-exchange-v1", key="b19", workload="b19", purpose="nominal",
                    scope="private_saved", saved_results_in_bundle=True, audit_sha256="2" * 64, source_revision="d" * 40,
                    wheel_sha256="e" * 64, capture_index_sha256="f" * 64, operator_plan_sha256="1" * 64,
                    attempts=[attempt], files={f"{identifier}/result.json.gz": member})
    anchors = dict(key="b19", report_sha="2" * 64, report=report, source_files=sources)
    return manifest, anchors, payload, member


def pin_manifest(manifest, anchors):
    raw = saved.candidate.canonical(manifest)
    return raw, anchors | {"manifest_sha": saved.candidate.digest(raw)}


def case_fixture():
    source, alias = "source.off", "target.off"
    condition = {"speed_m_s": 12}
    plan = [
        dict(case_id=source, category="cruise", mode="off", condition=condition),
        dict(case_id=alias, category="grid", mode="off", condition=condition, alias_of=source),
        *[dict(case_id=key, category=key.split(".")[0]) for key in sorted(saved.identity.DIAGNOSTICS)],
    ]
    final = [dict(record, support="direct", source_ids=["attempt:1"]) for record in plan]
    state = dict(status="supported", state_id=1)
    digest = saved.candidate.digest(saved.candidate.canonical(state))
    obs = dict(full=digest, summary=digest)
    records = {
        node["case_id"]: dict(
            id=node["case_id"], condition=condition, mode="off", phase=node["category"], state=deepcopy(state),
            observation_hashes=dict(obs), dispatch_gap=None, execution="reused" if node["case_id"] == alias else "dispatched",
            shared_from=source if node["case_id"] == alias else None, counts={"process_starts": 1},
        ) for node in plan[:2]
    }
    detail = {node["case_id"]: dict(category=node["category"], support="direct", public_case_sha256=saved.identity.compact_sha(node))
              for node in final}
    detail[source].update(observation_hashes=obs, dense_case_object_sha256="a" * 64, native_evidence_pointer=f"/evidence_index/{source}")
    detail[alias].update(observation_hashes=obs, reused_from_case=source, reused_dense_case_object_sha256="a" * 64,
                         reused_native_evidence_pointer=f"/evidence_index/{source}")
    run = dict(cases=final, mission_result=dict(records=records, omitted=[]), omissions=[],
               evidence_index={source: dict(case="a" * 64, attempts={"1": {}})}, blob_index={"a" * 64: f"objects/{'a' * 64}"})
    return run, dict(cases=plan), dict(cases=detail), source, alias


class SavedReplayTests(unittest.TestCase):
    def test_manifest_authenticates_original_saved_hash(self):
        manifest, anchors, payload, _ = fixture()
        entries = saved.verify_manifest(*pin_manifest(manifest, anchors))
        self.assertEqual(saved.decode_saved(payload, entries["b19-cold-d"]), {"schema": "example"})

    def test_manifest_rejects_returned_hash_in_place_of_saved_hash(self):
        manifest, anchors, _, _ = fixture()
        row = manifest["attempts"][0]
        row["saved_result_sha256"] = row["returned_result_sha256"]
        with self.assertRaisesRegex(ValueError, "attempt linkage"):
            saved.verify_manifest(*pin_manifest(manifest, anchors))

    def test_manifest_rejects_unlisted_and_traversing_members(self):
        manifest, anchors, _, member = fixture()
        manifest["files"]["../unrelated/result.json.gz"] = member
        with self.assertRaisesRegex(ValueError, "extra or missing"):
            saved.verify_manifest(*pin_manifest(manifest, anchors))

    def test_compressed_and_decoded_hashes_are_independently_bound(self):
        _, _, payload, member = fixture()
        wrong = member | {"gzip_sha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "compressed saved index differs"):
            saved.decode_saved(payload, wrong)
        wrong = member | {"sha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "decoded saved index differs"):
            saved.decode_saved(payload, wrong)

    def test_decode_rejects_ambiguous_json_even_with_valid_digests(self):
        raw = b'{"case":"one","case":"other"}'
        packed = compressed(raw)
        digest = saved.candidate.digest
        spec = dict(bytes=len(raw), gzip_bytes=len(packed), sha256=digest(raw), gzip_sha256=digest(packed))
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            saved.decode_saved(packed, spec)

    def test_recomputes_thin_state_and_signed_case_projection(self):
        run, plan, detail, source, _ = case_fixture()
        self.assertEqual(saved.verify_cases(run, plan, detail)["mission_records"], 2)
        run["mission_result"]["records"][source]["state"]["value"] = 100
        with self.assertRaisesRegex(ValueError, "retained state digest"):
            saved.verify_cases(run, plan, detail)

    def test_wrong_reuse_parent_and_selected_state_rejected(self):
        run, plan, detail, source, alias = case_fixture()
        run["mission_result"]["records"][alias]["shared_from"] = alias
        with self.assertRaisesRegex(ValueError, "authorized source"):
            saved.verify_cases(run, plan, detail)
        run, plan, detail, source, _ = case_fixture()
        run["evidence_index"][source]["attempts"] = {"2": {}}
        with self.assertRaisesRegex(ValueError, "selected point address"):
            saved.verify_cases(run, plan, detail)

    def test_public_candidate_runtime_and_plan_substitution(self):
        anchors = saved.b19_anchors()
        baseline = anchors["reference"]
        slot = next(row for row in anchors["report"]["attempts"] if row["arm"] == "r")
        slot = slot | {"work": baseline["work"]["actual"]}
        historical = deepcopy(baseline)
        historical["scheduler_evidence"]["sha256"] = slot["saved"]["scheduler_sha256"]
        self.assertEqual(saved.verify_plan(historical, slot, anchors)["revision"], "b19")
        historical["solver_deployment"]["flow5"]["libraries"]["libXFoil.so.1"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "deployment keys differ"):
            saved.verify_plan(historical, slot, anchors)
        historical = deepcopy(baseline)
        historical["plan_fingerprint_input"]["cases"].pop()
        with self.assertRaisesRegex(ValueError, "plan, bounds or realized work"):
            saved.verify_plan(historical, slot, anchors)

    def test_path_and_secret_like_summary_content_is_rejected(self):
        saved.safe_summary({"b19-cold-d": {"metric": 1.0, "unit": "m/s"}})
        saved.safe_summary({"8 m/s, -1, low": "pass"})
        for string in ("/example/result.json", "C:\\example\\result.json", "result file:/example", "password=example", "token=example"):
            with self.subTest(value=string), self.assertRaisesRegex(ValueError, "unsafe string"):
                saved.safe_summary({"example": string})


if __name__ == "__main__":
    unittest.main()
