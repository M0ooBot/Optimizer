"""Small Linux fixtures for post-receipt loose-tree verification."""

from copy import deepcopy
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verify_tree as audit


RUN = "fw_routine-" + "a" * 32
DECK = b"deck\nAFIL 0 1\nairplane.avl.af0\n"


class FormatTests(unittest.TestCase):
    def test_json_duplicate_and_unsafe_path_rejected(self):
        with self.assertRaisesRegex(audit.TreeError, "duplicate JSON"):
            audit.document(b'{"same":1,"same":2}')
        for name in ("../data", "objects/../data", "/outside", "objects\\digest", "a//b", "a\nb"):
            with self.subTest(name=name), self.assertRaises(audit.TreeError):
                audit.relative(name)

    def test_airfoil_companion_spelling_and_external_input_controls(self):
        self.assertEqual(audit.companions(DECK), {"airplane.avl.af0"})
        self.assertEqual(audit.companions(DECK.replace(b"AFIL ", b"AFILE ")), {"airplane.avl.af0"})
        for name in (b"../airplane.avl.af0", b"external.dat"):
            with self.subTest(name=name), self.assertRaisesRegex(audit.TreeError, "unknown AVL airfoil reference"):
                audit.companions(DECK.replace(b"airplane.avl.af0", name))
        with self.assertRaisesRegex(audit.TreeError, "unregistered AVL external input"):
            audit.companions(DECK + b"BFILE\nbody.dat\n")


    def test_nested_mount_and_non_ext4_rejected(self):
        root = Path("/local/design/runs") / RUN
        main = "5 1 8:2 / /local rw - ext4 /dev/sdb rw\n"
        nested = f"6 5 8:2 /cases {root}/objects rw - ext4 /dev/sdb rw\n"
        for data, message in ((main + nested, "nested mount"), (main.replace("ext4", "9p"), "not an ext4")):
            with patch.object(Path, "read_text", return_value=data), self.assertRaisesRegex(audit.TreeError, message):
                audit.mount_binding(root)


@unittest.skipUnless(sys.platform == "linux", "Linux file-descriptor and allocation controls")
class TreeTests(unittest.TestCase):
    def setUp(self):
        local = TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.base = Path(local.name).resolve()
        self.root = self.base / "wing" / "runs" / RUN
        (self.root / "objects").mkdir(parents=True)
        mount = patch.object(audit, "mount_binding", return_value=["123", "8:2", "ext4"])
        mount.start()
        self.addCleanup(mount.stop)
        self.blobs = {}
        self.cases = []
        self.records = {}
        self.evidence = {}
        self.events = []
        self.ordinary("launch.off", "off", (1, 2))
        self.ordinary("launch.full", "full", (3, 4), raw_only=True)
        self.ordinary("launch.no-attempt", "level", ())
        self.ordinary("cruise.level", "level", (5,), phase="cruise")
        source = self.records["launch.off"]
        alias = deepcopy(source) | {"id": "grid.off", "phase": "grid", "execution": "reused",
                                    "shared_from": "launch.off", "counts": {}, "context": {"role": "alias"}}
        self.records["grid.off"] = alias
        self.cases.append(self.case("grid.off", "grid", alias["condition"], ["avl:102:1002"])
                          | {"alias_of": "launch.off", "mode": "off"})
        self.events.append(dict(event="native_reused", case_id="grid.off", work_id="launch.off", source_id="launch.off"))
        self.cases.append(self.case("geometry", "geometry", {}, []))
        self.cases.append(self.case("low-speed.vsm", "vsm", {}, []))
        self.cases.append(self.case("flow5.cruise", "flow5", {}, []))
        declaration = {"revision": "b19", "speed": 8}
        mission = {"wing": "test", "revision": "b19"}
        vsm = {"schema": "fw-successor-vsm-v2", "status": "complete"}
        vsm_blob = self.object(audit.encode(vsm | {"samples": [{"alpha_deg": 0}]}))
        mission_identity = {"mission": audit.identity(mission), "run_id": RUN}
        flow = {"schema": "fw-successor-flow5-v1", "mission_identity": audit.identity(mission_identity),
                "selection": {"cruise": {"considered_cases": ["launch.off"], "selected": None, "eligible": [], "ties": []}},
                "comparisons": {}}
        self.cases[-1]["support"] = "unresolved"
        config = {"id": "stock-direct-v1", "fingerprint": "b" * 64}
        preimage = {"configuration": config, "cases": deepcopy(self.cases), "mission_sha256": audit.identity(mission)}
        input_files = {"intent.yaml": "designs/wing/intent.yaml", "workbook.xlsx": "designs/wing/workbook.xlsx",
                       "candidate.json": "designs/wing/geometry/b19/candidate.json"}
        snapshots = {name: self.file(f"inputs/{name}", kind.encode()) for kind, name in input_files.items()}
        snapshots["catalog/foil.json"] = self.file("inputs/catalog/foil.json", b"polar")
        input_hashes = {kind: snapshots[name] for kind, name in input_files.items()} | {"catalog": "e" * 64}
        mission_identity["solver"] = dict(revision="b19", model_sha256="c" * 64, routine_policy=config["id"],
                                         input_hashes=input_hashes, solver={"executable_sha256": "d" * 64},
                                         chordwise_panels=12, native_session_policy="fresh per state")
        flow["mission_identity"] = audit.identity(mission_identity)
        self.saved = {
            "schema": "fw-routine-result-v1", "kind": "mission", "engine": audit.ENGINE, "status": "completed",
            "run_id": RUN, "revision": "b19", "design_folder": "wing", "parent_run_id": None, "investigation": None,
            "result": str(self.root / "result.json"), "evidence": {"result": str(self.root / "result.json")},
            "configuration": config, "plan_fingerprint": audit.identity(preimage), "plan_fingerprint_input": preimage,
            "bindings": {"revision": "b19", "engine": audit.ENGINE, "configuration": config, "model_sha256": "c" * 64,
                         "solver": {"executable_sha256": "d" * 64}, "snapshot_hashes": snapshots, "input_hashes": input_hashes,
                         "mission_sha256": audit.identity(mission), "mission_declaration_sha256": audit.identity(declaration)},
            "solver_deployment": {"avl": {"sha256": "d" * 64}}, "input_hashes": input_hashes,
            "mission": mission, "mission_declaration": declaration, "cases": self.cases,
            "mission_result": {"records": self.records, "identity": audit.identity(mission_identity),
                               "identity_data": mission_identity},
            "vsm": vsm | {"blob": vsm_blob}, "flow5": flow, "blob_index": self.blobs, "evidence_index": self.evidence,
            "coverage": [{"source_ids": ["launch.off"], "case_support": {"launch.off": "direct"}}],
        }
        self.save_scheduler()
        self.expected = {"schema": audit.EXPECTED, "run_id": RUN, "design_folder": "wing", "revision": "b19",
                         "configuration": config["id"], "configuration_fingerprint": config["fingerprint"],
                         "plan_fingerprint": audit.identity(preimage), "model_sha256": "c" * 64, "avl_sha256": "d" * 64,
                         "snapshot_hashes": snapshots.copy(), "input_hashes": input_hashes.copy()}
        self.seal_result()

    def file(self, name, payload):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(payload)
        return audit.digest(payload)

    def object(self, payload):
        key = audit.digest(payload)
        name = f"objects/{key}"
        self.blobs[key] = name
        return self.file(name, payload)

    def case(self, name, category, condition, sources):
        return dict(case_id=name, category=category, condition=condition, operation=category,
                    depends_on=[], source_ids=sources, support="direct")

    def ordinary(self, name, mode, ordinals, *, raw_only=False, phase="launch"):
        deck = self.object(DECK)
        companion = self.object(b"coordinates")
        condition = dict(atmosphere={"pressure_pa": 1, "temperature_k": 2, "density_kg_m3": 3},
                         mass_kg=1, mass_case="expected", speed_m_s=8, cg_xyz_m=[0, 0, 0])
        state = {"status": "unresolved"}
        attempts, sources = {}, []
        for ordinal in ordinals:
            commands = self.object(f"commands {ordinal}".encode())
            outputs = {field: self.object(field.encode())
                       for field in audit.RETURNED_AVL - {"airplane.avl", "commands.txt"}}
            native = outputs | {"airplane.avl": deck, "commands.txt": commands, "airplane.avl.af0": companion}
            attempt = {"native": native}
            if not raw_only:
                state = {"status": "supported", "state_id": ordinal, "strip_rows": [{"station_m": 0.2}],
                         "avl": {"source_sha256": outputs | {"commands.txt": commands},
                                 "mesh": {"lattice_sha256": {"airplane.avl": deck, "airplane.avl.af0": companion}}}}
                attempt["state"] = self.object(audit.encode(state))
            attempts[str(ordinal)] = attempt
            pid, ticks = 100 + ordinal, 1000 + ordinal
            source_id = f"avl:{pid}:{ticks}"
            sources.append(source_id)
            fields = dict(method="avl", attempt_id=source_id, case_id=name, work_id=name, pid=pid, start_ticks=ticks,
                          worker_pid=50, operating_point=ordinal, command_sha256=commands, lattice_sha256=deck)
            self.events.extend([
                dict(event="native_started", **fields),
                dict(event="native_finished", point_returned=True, status="returned", returncode=0, **fields),
            ])
        observation = {"full": audit.identity(state), "summary": audit.identity(audit.summary(state))}
        row = dict(id=name, condition=condition, state=state, execution="dispatched", shared_from=None, mode=mode,
                   phase=phase, observation_hashes=observation, counts={"operating_points": len(ordinals)},
                   context={"role": name}, checks={"W3": {"assessment": "unresolved" if raw_only else "pass"}})
        self.records[name] = audit.summary(row)
        support = "direct" if state["status"] == "supported" else "unresolved"
        self.cases.append(self.case(name, phase, condition, sources) | {"mode": mode, "support": support})
        self.evidence[name] = {"case": self.object(audit.encode(row)), "attempts": attempts}

    def save_scheduler(self):
        raw = audit.encode({"events": {"native_and_observations": self.events}, "observations": {}})
        self.saved["scheduler_evidence"] = {"file": "scheduler.json", "sha256": self.file("scheduler.json", raw)}

    def seal_result(self):
        self.expected["result_sha256"] = self.file("result.json", audit.encode(self.saved))

    def capture(self):
        return audit.inspect_tree(self.root, self.expected)

    def test_capture_and_prior_recheck_after_read(self):
        captured = self.capture()
        self.assertTrue(captured["flushed"]["runs_parent"])
        self.assertEqual(captured["flushed"]["files"], len(captured["inventory"]))
        (self.root / "result.json").read_bytes()
        with patch.object(audit.os, "fsync", side_effect=AssertionError("recheck flushed")):
            again = audit.inspect_tree(self.root, self.expected, prior=captured)
        self.assertEqual(again["inventory"], captured["inventory"])
        self.assertIsNone(again["flushed"])
        projection = audit.encode(audit.public_projection(captured))
        self.assertNotIn(RUN.encode(), projection)
        self.assertNotIn(self.expected["result_sha256"].encode(), projection)
        self.assertNotIn(str(self.root).encode(), projection)

    def test_native_reference_and_same_length_corruption(self):
        part = self.root / self.blobs[audit.digest(DECK)]
        part.write_bytes(b"x" * len(DECK))
        with self.assertRaisesRegex(audit.TreeError, "saved-file digest differs"):
            self.capture()

    def test_loss_of_native_bytes_or_additional_directories(self):
        part = self.root / self.blobs[audit.digest(DECK)]
        part.unlink()
        with self.assertRaisesRegex(audit.TreeError, "missing file"):
            self.capture()
        part.write_bytes(DECK)
        (self.root / "extra").mkdir()
        with self.assertRaisesRegex(audit.TreeError, "extra evidence directory"):
            self.capture()

    def test_symlink_and_hardlink_aliases(self):
        part = self.root / self.blobs[audit.digest(DECK)]
        part.unlink()
        unrelated = self.base / "external"
        unrelated.write_bytes(DECK)
        part.symlink_to(unrelated)
        with self.assertRaisesRegex(audit.TreeError, "non-regular, aliased"):
            self.capture()
        part.unlink()
        os.link(unrelated, part)
        with self.assertRaisesRegex(audit.TreeError, "non-regular, aliased"):
            self.capture()

    def test_dangling_reference_fails_before_readback(self):
        self.evidence["launch.off"]["case"] = "f" * 64
        self.seal_result()
        with self.assertRaisesRegex(audit.TreeError, "dangling saved object"):
            self.capture()

    def test_logical_alias_can_point_only_to_its_exact_source(self):
        self.records["grid.off"]["shared_from"] = "launch.full"
        self.seal_result()
        with self.assertRaisesRegex(audit.TreeError, "invalid exact work reuse"):
            self.capture()

    def test_raw_only_attempt_requires_settled_pair(self):
        finish = next(event for event in self.events if event["event"] == "native_finished"
                      and event["case_id"] == "launch.full")
        self.events.remove(finish)
        self.save_scheduler()
        self.seal_result()
        with self.assertRaisesRegex(audit.TreeError, "matching start or reap"):
            self.capture()

    def test_swapped_raw_only_ordinals_are_rejected(self):
        capture = self.evidence["launch.full"]["attempts"]
        capture["3"], capture["4"] = capture["4"], capture["3"]
        self.seal_result()
        with self.assertRaisesRegex(audit.TreeError, "settled owning AVL ordinal"):
            self.capture()

    def test_raw_only_native_outputs_and_companions_are_required(self):
        capture = self.evidence["launch.full"]["attempts"]["3"]["native"]
        for field in ("totals.txt", "body.txt", "stability.txt", "strips.txt", "cpoml.dat", "stdout.txt", "airplane.avl.af0"):
            with self.subTest(field=field):
                checksum = capture.pop(field)
                self.seal_result()
                with self.assertRaisesRegex(audit.TreeError, "native output is missing|companions differ"):
                    self.capture()
                capture[field] = checksum

    def test_captured_but_unreferenced_airfoil_companion_is_rejected(self):
        native = self.evidence["launch.full"]["attempts"]["3"]["native"]
        native["airplane.avl.af1"] = native["airplane.avl.af0"]
        self.seal_result()
        with self.assertRaisesRegex(audit.TreeError, "companions differ"):
            self.capture()

    def test_dense_context_and_checks_cannot_disagree_with_owning_sparse_row(self):
        capture = self.evidence["launch.off"]
        original = capture["case"]
        data = (self.root / self.blobs[original]).read_bytes()
        for field, changed in (("context", {"role": "wrong"}), ("checks", {"W3": {"assessment": "fail"}})):
            with self.subTest(field=field):
                dense = audit.document(data)
                dense[field] = changed
                (self.root / self.blobs.pop(original)).unlink()
                capture["case"] = self.object(audit.encode(dense))
                self.seal_result()
                with self.assertRaisesRegex(audit.TreeError, "complete dense case summary"):
                    self.capture()
                (self.root / self.blobs.pop(capture["case"])).unlink()
                capture["case"] = self.object(data)


    def test_native_finish_cannot_be_owned_by_a_foreign_case(self):
        event = next(row for row in self.events if row["event"] == "native_finished" and row["case_id"] == "launch.full")
        event["case_id"] = event["work_id"] = "cruise.level"
        self.save_scheduler()
        self.seal_result()
        with self.assertRaisesRegex(audit.TreeError, "finish differs from its started owner"):
            self.capture()

    def test_native_finish_cannot_change_process_start_ticks(self):
        event = next(row for row in self.events if row["event"] == "native_finished" and row["case_id"] == "launch.full")
        event["start_ticks"] += 100
        self.save_scheduler()
        self.seal_result()
        with self.assertRaisesRegex(audit.TreeError, "identity does not bind"):
            self.capture()

    def test_source_ids_cannot_be_case_names_foreign_attempts_or_old_reuse(self):
        observed = [(next(row for row in self.cases if row["case_id"] == key), new)
                    for key, new in (("launch.off", ["launch.off"]), ("launch.full", ["avl:101:1001"]),
                                     ("grid.off", ["avl:101:1001"]), ("low-speed.vsm", ["avl:101:1001"]),
                                     ("launch.no-attempt", ["avl:101:1001"]))]
        for case, new in observed:
            with self.subTest(case=case["case_id"]):
                original = case["source_ids"]
                case["source_ids"] = new
                self.seal_result()
                with self.assertRaisesRegex(audit.TreeError, "public source IDs differ"):
                    self.capture()
                case["source_ids"] = original


    def test_mutation_after_reopen_and_same_bytes_replacement(self):
        captured = self.capture()
        part = self.root / "inputs/catalog/foil.json"
        read = audit.read_payload

        def mutate(fd, name, *args, **kwargs):
            result = read(fd, name, *args, **kwargs)
            if name == "inputs/catalog/foil.json":
                part.write_bytes(b"polar")
                os.utime(part, ns=(captured["inventory"][name]["stat"][-2], captured["inventory"][name]["stat"][-2] + 1))
            return result

        with patch.object(audit, "read_payload", side_effect=mutate):
            with self.assertRaisesRegex(audit.TreeError, "inventory changed"):
                self.capture()
        with self.assertRaisesRegex(audit.TreeError, "no longer matches"):
            audit.inspect_tree(self.root, self.expected, prior=captured)

    def test_flush_failure_cannot_return_success(self):
        with patch.object(audit.os, "fsync", side_effect=OSError("fault")):
            with self.assertRaises(OSError):
                self.capture()

    def test_flow5_comparison_files_are_bound_and_present(self):
        case = "cruise.level"
        source = self.records[case]
        selected = {"case_id": case, "state_id": 5, "value": 0}
        phase = self.saved["flow5"]["selection"]["cruise"]
        phase.update(considered_cases=[case], selected=selected, eligible=[selected], ties=[case])
        native = "flow5/cruise/direct/loads.json"
        artifact = self.file(native, b'{"lift":4}')
        self.saved["flow5"]["comparisons"]["cruise"] = {
            "case_id": case, "status": "compared", "artifacts": {"direct/loads.json": artifact},
            "binding": {"case_id": case, "state_id": 5, "state_sha256": source["observation_hashes"]["full"]},
        }
        fields = dict(method="flow5", case_id="flow5.cruise", source_case_id=case, work_id="flow5.cruise.direct",
                      attempt_id="flow5:cruise:direct:700", pid=700, operating_points=1)
        self.events.extend([dict(event="native_started", **fields),
                            dict(event="native_finished", operating_points_completed=1, status="returned",
                                 returncode=0, **fields)])
        row = next(row for row in self.cases if row["case_id"] == "flow5.cruise")
        row["source_ids"] = [fields["attempt_id"]]
        self.save_scheduler()
        self.seal_result()
        self.assertEqual(self.capture()["inventory"][native]["sha256"], artifact)
        row["source_ids"] = ["avl:105:1005"]
        self.seal_result()
        with self.assertRaisesRegex(audit.TreeError, "public source IDs differ"):
            self.capture()
        row["source_ids"] = [fields["attempt_id"]]
        self.seal_result()
        (self.root / native).unlink()
        with self.assertRaisesRegex(audit.TreeError, "missing file"):
            self.capture()

    def test_indexed_but_unowned_object_is_rejected(self):
        self.object(b"unowned object")
        self.seal_result()
        with self.assertRaisesRegex(audit.TreeError, "unreferenced object"):
            self.capture()

    def test_command_contract_creates_new_receipts_without_editing_prior(self):
        expected = self.base / "expected.json"
        expected_raw = audit.encode(self.expected)
        expected.write_bytes(expected_raw)
        private = self.base / "capture.json"
        public = self.base / "capture-public.json"
        capture = ["verify_tree", "capture", str(self.root), "--expected", str(expected),
                   "--expected-sha256", audit.digest(expected_raw), "--receipt", str(private), "--public", str(public)]
        with patch.object(sys, "argv", capture):
            audit.main()
        original = private.read_bytes()
        public_original = public.read_bytes()
        result = self.base / "recheck.json"
        public_result = self.base / "recheck-public.json"
        recheck = ["verify_tree", "recheck", str(self.root), "--prior", str(private),
                   "--prior-sha256", audit.digest(original), "--receipt", str(result), "--public", str(public_result)]
        with patch.object(sys, "argv", recheck):
            audit.main()
        self.assertEqual(private.read_bytes(), original)
        self.assertEqual(public.read_bytes(), public_original)
        self.assertEqual(audit.document(result.read_bytes())["prior_receipt_sha256"], audit.digest(original))
        self.assertEqual(audit.document(public_result.read_bytes())["mode"], "recheck")

    def test_self_consistent_but_unapproved_bound_or_snapshot_hash_is_rejected(self):
        for label, field in (("input_hashes", "catalog"), ("snapshot_hashes", "catalog/foil.json")):
            with self.subTest(label=label):
                original = deepcopy(self.saved)
                hashes = self.saved["bindings"][label]
                hashes[field] = "1" * 64
                if label == "input_hashes":
                    self.saved[label] = hashes
                    mission = self.saved["mission_result"]
                    mission["identity_data"]["solver"]["input_hashes"] = hashes
                    mission["identity"] = audit.identity(mission["identity_data"])
                    self.saved["flow5"]["mission_identity"] = mission["identity"]
                self.seal_result()
                with self.assertRaisesRegex(audit.TreeError, "saved plan or installed binding differs"):
                    self.capture()
                self.saved = original

    def test_rehashed_mission_identity_cannot_change_the_bound_model_or_run(self):
        mission = self.saved["mission_result"]
        for target, field, changed in ((mission["identity_data"]["solver"], "model_sha256", "1" * 64),
                                       (mission["identity_data"], "run_id", "fw_routine-" + "f" * 32),
                                       (mission["identity_data"]["solver"], "routine_policy", "stock-direct-v2"),
                                       (mission["identity_data"]["solver"], "routine_policy", dict(self.saved["configuration"]))):
            with self.subTest(field=field):
                original = target[field]
                target[field] = changed
                mission["identity"] = audit.identity(mission["identity_data"])
                self.saved["flow5"]["mission_identity"] = mission["identity"]
                self.seal_result()
                with self.assertRaisesRegex(audit.TreeError, "saved mission identity disagrees"):
                    self.capture()
                target[field] = original

    def test_sparse_mission_case_must_match_planned_phase_mode_and_condition(self):
        row = self.records["cruise.level"]
        for field, value in (("phase", "launch"), ("mode", "off"), ("condition", {})):
            with self.subTest(field=field):
                original = row[field]
                row[field] = value
                self.seal_result()
                with self.assertRaisesRegex(audit.TreeError, "sparse mission case condition, phase, mode"):
                    self.capture()
                row[field] = original


    def test_wrong_expected_plan_identity(self):
        self.expected["plan_fingerprint"] = "3" * 64
        with self.assertRaisesRegex(audit.TreeError, "saved plan or installed binding differs"):
            self.capture()


if __name__ == "__main__":
    unittest.main()
