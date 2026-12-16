from gzip import decompress
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import saved_result_exchange as exchange


def write_json(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode()
    path.write_bytes(raw)
    return exchange.digest(raw)


def fixture(root, wing="b19", purpose="nominal", preview_text=None):
    capture = root / "capture"
    designs = {side: root / f"design-{side}" for side in ("d", "r")}
    workload = {"id": wing, "starting_arm": "r" if wing == "b06" else "d", "input_hashes": {"geometry": "verified"},
                "arms": {}}
    audited, indexed, originals = [], [], {}
    for number, step in enumerate(exchange.expected_attempts(workload, purpose), 1):
        side = step["arm"]
        base = Path(wing) / f"{step['round']}-{side}"
        configuration = dict(zip(("id", "fingerprint"), exchange.METHODS[side]))
        run_id = f"fw_routine-{number:032x}"
        commit = {"run_id": run_id, "commit_received_ns": number,
                  "scheduler_sha256": exchange.digest(b"sealed scheduler")}
        saved = {"schema": "fw-routine-result-v1", "kind": "mission", "status": "completed", "revision": wing,
                 "configuration": configuration, "run_id": run_id, "scheduler_evidence": {"sha256": commit["scheduler_sha256"]},
                 "bindings": {"model_sha256": exchange.MODEL, "input_hashes": workload["input_hashes"],
                              "solver": {"executable_sha256": exchange.STOCK}},
                 "mission": {"solver": {"executable": "/home/private/operator/avl"}, "pitch_residual_nm": -0.0}}
        original = designs[side] / "runs" / run_id / "result.json"
        commit["saved_result_sha256"] = write_json(original, saved)
        originals[step["id"]] = original
        docs = {"request": {"mission_declaration": {"revision": wing}, "configuration": configuration},
                "preview": {"plan_fingerprint": f"frozen-{side}", "configuration": configuration, "notice": preview_text},
                "result": {"run_id": run_id, "status": "completed", "result_path": f"/mnt/d/private/{run_id}/result.json"}}
        files = {}
        for role, doc in docs.items():
            name = (base / f"{role}.json").as_posix()
            files[role] = dict(path=name, sha256=write_json(capture / name, doc))
        workload["arms"][side] = {role: files[role] for role in ("request", "preview")}
        attempt = step | dict(status="completed", artifacts=files, publication=commit, failure=None, wire_errors=[])
        attempt_sha = write_json(capture / base / "attempt.json", attempt)
        indexed.append(attempt)
        audited.append(step | dict(status="completed", original_attempt_sha256=attempt_sha,
                                   saved={name: commit[name] for name in ("saved_result_sha256", "scheduler_sha256")},
                                   artifact_sha256={name: pin["sha256"] for name, pin in files.items()}))
    plan_sha = write_json(capture / "operator-plan.json", {"purpose": purpose, "workloads": [workload]})
    index = {"schema": exchange.CAPTURE_SCHEMA, "plan_sha256": plan_sha, "clock_id": "sealed", "purpose": purpose,
             "completed": True, "cleanup_failed": False, "not_run": [], "attempts": indexed}
    index_sha = write_json(capture / "capture-index.json", index)
    audit = {"schema": exchange.AUDIT_SCHEMA, "candidate": exchange.CANDIDATE, "source": exchange.SOURCE,
             "service_wheel_sha256": exchange.WHEEL, "model_sha256": exchange.MODEL, "stock_avl_sha256": exchange.STOCK,
             "campaign_completed": True, "workload": wing, "purpose": purpose, "attempts": audited, "clock_id": "sealed",
             "exact_artifact_sha256": {"plan": plan_sha, "capture_index": index_sha}}
    audit_path = root / "audit.json"
    audit_sha = write_json(audit_path, audit)
    args = SimpleNamespace(audit=audit_path, audit_sha256=audit_sha, capture=capture, output=root / "bundle",
                           d_design=designs["d"], r_design=designs["r"])
    return args, originals


def verify(args, result):
    audit, key = exchange.read_audit(args.audit, args.audit_sha256)
    return exchange.verify(SimpleNamespace(bundle=args.output, audit_sha256=args.audit_sha256,
                                            manifest_sha256=result["manifest_sha256"]), audit, key)


class SavedResultExchangeTests(unittest.TestCase):
    def test_portable_handoff_never_needs_saved_files_and_is_reproducible(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            args, _ = fixture(root, wing="b06")
            args.d_design = args.r_design = root / "unavailable"
            audited, key = exchange.read_audit(args.audit, args.audit_sha256)
            result = exchange.pack(args, audited, key, private=False)
            path = args.output / "manifest.json"
            manifest = json.loads(path.read_bytes())
            self.assertFalse(manifest["saved_results_in_bundle"])
            self.assertEqual(len(manifest["attempts"]), 8)
            self.assertEqual(manifest["attempts"][0]["id"], "b06-cold-r")
            self.assertEqual(set(manifest["files"]), {"d/request.json.gz", "d/preview.json.gz",
                                                      "r/request.json.gz", "r/preview.json.gz"})
            original = path.read_bytes()
            blob = (args.output / "r" / "preview.json.gz").read_bytes()
            self.assertTrue(blob.startswith(exchange.GZIP_HEADER))
            self.assertEqual(decompress(blob), (args.capture / "b06/cold-r/preview.json").read_bytes())
            self.assertTrue(verify(args, result)["verified"])
            args.output = root / "second"
            second = exchange.pack(args, audited, key, private=False)
            self.assertEqual(second["manifest_sha256"], result["manifest_sha256"])
            self.assertEqual((args.output / "manifest.json").read_bytes(), original)
            self.assertEqual((args.output / "r" / "preview.json.gz").read_bytes(), blob)

    def test_private_constrained_bundle_keeps_exact_saved_bytes_and_scope(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            args, originals = fixture(root, purpose="constrained")
            audit, key = exchange.read_audit(args.audit, args.audit_sha256)
            self.assertEqual(key, "constrained")
            result = exchange.pack(args, audit, key, private=True)
            self.assertEqual(result["artifacts"], 2)
            manifest = json.loads((args.output / "manifest.json").read_bytes())
            self.assertTrue(manifest["saved_results_in_bundle"])
            self.assertNotIn("/home/private", json.dumps(manifest))
            for attempt, original in originals.items():
                name = f"{attempt}/result.json.gz"
                self.assertEqual(decompress((args.output / name).read_bytes()), original.read_bytes())
                self.assertEqual(manifest["files"][name]["private_disclosure_counts"], {"absolute_path_like_value": 1})
            self.assertTrue(verify(args, result)["verified"])
            repository = root / "repo"
            (repository / ".git").mkdir(parents=True)
            args.output = repository / "unsafe"
            with self.assertRaisesRegex(ValueError, "outside Git"):
                exchange.pack(args, audit, key, private=True)

    def test_mismatched_saved_bytes_and_attempt_record_cannot_be_packaged(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            args, originals = fixture(root)
            audit, key = exchange.read_audit(args.audit, args.audit_sha256)
            child = originals["b19-warm-3-d"]
            first = child.read_bytes()
            child.write_bytes(first + b"\n")
            with self.assertRaisesRegex(ValueError, "SHA-256 differs"):
                exchange.pack(args, audit, key, private=True)
            self.assertFalse(args.output.exists())
            child.write_bytes(first)
            index = args.capture / "b19" / "cold-d" / "attempt.json"
            index.write_bytes(index.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "SHA-256 differs"):
                exchange.pack(args, audit, key, private=False)
            self.assertFalse(args.output.exists())

    def test_public_scanner_blocks_even_digest_bound_operational_paths(self):
        with TemporaryDirectory() as folder:
            args, _ = fixture(Path(folder), preview_text="Opened /équipe/private-stage/workbook.xlsx")
            audit, key = exchange.read_audit(args.audit, args.audit_sha256)
            with self.assertRaisesRegex(ValueError, "Path or credential pattern"):
                exchange.pack(args, audit, key, private=False)
            self.assertFalse(args.output.exists())
            self.assertEqual(exchange.disclosure_findings({"credentials": "value", "other": "C:/private/stage"}),
                             {"credential_named_field": 1, "absolute_path_like_value": 1})

    def test_verify_detects_corruption_and_accidentally_added_files_or_directories(self):
        with TemporaryDirectory() as folder:
            args, _ = fixture(Path(folder))
            audit, key = exchange.read_audit(args.audit, args.audit_sha256)
            result = exchange.pack(args, audit, key, private=False)
            extra = args.output / "unlisted-directory"
            extra.mkdir()
            with self.assertRaisesRegex(ValueError, "unlisted or missing"):
                verify(args, result)
            extra.rmdir()
            extra = args.output / "private.json"
            extra.write_text("/home/private/solver")
            with self.assertRaisesRegex(ValueError, "unlisted or missing"):
                verify(args, result)
            extra.unlink()
            chunk = args.output / "d" / "preview.json.gz"
            chunk.write_bytes(chunk.read_bytes() + b"extra")
            with self.assertRaisesRegex(ValueError, "SHA-256 differs"):
                verify(args, result)


if __name__ == "__main__":
    unittest.main()
