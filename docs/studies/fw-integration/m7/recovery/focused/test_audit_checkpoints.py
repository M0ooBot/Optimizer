"""Small sealed-reference and synthetic checkpoint tests without native dispatch."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import audit_checkpoints as reader
import checkpoint_receipts as receipts
from native_check import ARMS, SEEDS, read_seals
from projection import safe_json
from signed_admission import signed_storage_budget
from test_verify_seed_evidence import BALANCED_NATIVE, MOTOR, saved_case, state_of
from verify_seed_evidence import FLOW5, EvidenceError, Objects, configuration_pins, fingerprint


GIT = os.environ.get("FW_FOCUSED_TEST_GIT") or (
    "git.exe" if sys.platform == "linux" and reader.REPO.is_relative_to("/mnt") and shutil.which("git.exe") else "git"
)
GROUP = "b" * 64
MODEL = "a" * 64
ROLE = SEEDS[0]


def put(root, name, value):
    (root / name).write_text(json.dumps(value, sort_keys=True, allow_nan=False), encoding="utf-8")


def descriptor(root, value):
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    digest = hashlib.sha256(raw).hexdigest()
    name = f"objects/{digest}"
    (root / name).write_bytes(raw)
    return dict(file=name, sha256=digest, length=len(raw))


def members(root, chosen):
    outputs = []
    for index, arm in enumerate(chosen):
        path = root / f"test-{index}"
        path.mkdir()
        put(path, "checkpoint.json", dict(arm=arm, attempt_id=f"{index:032x}"))
        outputs.append(path)
    return outputs


def reading(arm, **roles):
    return dict(binding={"id": arm}, roles=roles)


def create_plan(root):
    request, mission = {"arguments": {"candidate_revision": "b06"}}, {"schema": "synthetic"}
    mission_hash = fingerprint(mission)
    preview = dict(revision="b06", plan_fingerprint_input={"mission_sha256": mission_hash},
                   configuration=dict(id=ARMS[0],
                                      fingerprint="9b0d93a67d7cd7aefd88a50c2d576a884a001d23ff72c027fb91d880a2aefac1"))
    caps = {arm: {ROLE: 12} for arm in ARMS}
    scope = dict(requested=[ROLE], cases=[ROLE], ceilings=caps)
    binding = dict(request=request, mission_sha256=mission_hash, model=MODEL, input_hashes={"workbook.xlsx": "c" * 64},
                   snapshot={"one": "d" * 64}, affinity=receipts.AFFINITY, memory_mib=receipts.MEMORY_MIB,
                   resource_policy=receipts.RESOURCE_POLICY, reservation={"owner": "test"},
                   models={"profile": {"profile_version": "synthetic-reference"}},
                   native={"flow5": dict(worker={"sha256": FLOW5["worker_sha256"]},
                                         libraries={name: {"sha256": digest}
                                                    for name, digest in FLOW5["libraries"].items()})})
    configurations, _ = configuration_pins(binding, preview)
    group = dict(wing="b06", stage="signed", timeout_s=100, request_sha256=fingerprint(request),
                 mission_sha256=mission_hash, scope_sha256=fingerprint(scope), configurations=configurations,
                 model_sha256=MODEL, snapshot_sha256=fingerprint(binding["snapshot"]), input_hashes=binding["input_hashes"],
                 model_bindings_sha256=fingerprint(binding["models"]), calibration_sha256="f" * 64,
                 harness_sha256={name: "e" * 64 for name in reader.HARNESS_SOURCES}, baseline_sha256=None,
                 resource_policy=receipts.RESOURCE_POLICY)
    metadata = dict(schema="fw-m7-focused-checkpoint-plan-v1", wing="b06", stage="signed", arm=ARMS[0],
                    attempt_id="1" * 32, configuration=configurations[ARMS[0]], group=group, group_sha256=fingerprint(group),
                    worker_mission_run_id="focused-" + "1" * 32, timeout_s=100,
                    holder_sha256=fingerprint(binding["reservation"]))
    for name, value in (("binding.json", binding), ("bound_mission.json", mission), ("scope.json", scope)):
        put(root, name, value)
    return metadata, (request, preview, None, ({ROLE}, {ROLE}, caps, set()))


class CheckpointTests(unittest.TestCase):
    def test_sealed_sign_anchors_and_caps(self):
        for wing, count, size, caps in (
            ("b06", 17, 33, (396, 396, 234, 396, 234)), ("b19", 16, 29, (348, 348, 204, 348, 204))
        ):
            with self.subTest(wing=wing):
                _, preview = read_seals(GIT, wing)
                roles, closure, limits, _ = reader.sign_scope(
                    wing, reader.cold_baseline(GIT, wing), preview, reader.reduced_preview(GIT, wing),
                )
                self.assertEqual((len(roles), len(closure)), (count, size))
                self.assertEqual(tuple(sum(limits[arm].values()) for arm in ARMS), caps)

    def test_rejects_mismatched_timeout_group_and_selected_configuration(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            metadata, known = create_plan(root)
            pinned = metadata["group_sha256"]
            with patch.object(reader.signed, "verify_input_snapshot"):
                reader.checkpoint_plan(root, metadata, known, pinned, MODEL)
                with self.assertRaisesRegex(EvidenceError, "checkpoint_timeout"):
                    reader.checkpoint_plan(root, dict(metadata, timeout_s=101), known, pinned, MODEL)
                with self.assertRaisesRegex(EvidenceError, "checkpoint_group_pin"):
                    reader.checkpoint_plan(root, metadata, known, GROUP, MODEL)
                with self.assertRaisesRegex(EvidenceError, "checkpoint_configuration_pins"):
                    reader.checkpoint_plan(root, dict(metadata, configuration=metadata["group"]["configurations"][ARMS[1]]),
                                           known, pinned, MODEL)
                put(root, "group-expectation.json", dict(expected_sha256=pinned, actual_sha256=GROUP, matches=False))
                with self.assertRaisesRegex(EvidenceError, "checkpoint_group_expectation"):
                    reader.checkpoint_plan(root, metadata, known, pinned, MODEL)

    def test_preserves_missing_arms_and_rejects_both_duplicate_attempts_before_reading(self):
        known = None, None, None, ({ROLE}, {ROLE}, {}, set())
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            paths = members(root, [ARMS[0], ARMS[0], ARMS[2]])
            with patch.object(reader, "inspect_arm", side_effect=lambda _root, row, *_args: reading(row["arm"])) as verify:
                report = reader.gather(paths, known, GROUP, MODEL, "sign", "b06")
            self.assertFalse(report["complete_group"])
            self.assertEqual(report["comparisons"], [])
            self.assertEqual(report["rejected_arms"], [ARMS[0]])
            self.assertEqual(report["absent_arms"], [ARMS[1], ARMS[3], ARMS[4]])
            self.assertEqual({item["reason"] for item in report["attempts"] if item["arm"] == ARMS[0]},
                             {"duplicate_checkpoint_arm"})
            self.assertEqual([call.args[1]["arm"] for call in verify.call_args_list], [ARMS[2]])

    def test_rejects_duplicate_attempt_ids_between_arms_and_keeps_failed_markers(self):
        known = None, None, None, ({ROLE}, {ROLE}, {}, set())
        with TemporaryDirectory() as directory:
            roots = members(Path(directory).resolve(), ARMS[:3])
            put(roots[1], "checkpoint.json", dict(arm=ARMS[1], attempt_id="0" * 32))
            with patch.object(reader, "inspect_arm", side_effect=EvidenceError("checkpoint_failed_attempt")) as verify:
                report = reader.gather(roots, known, GROUP, MODEL, "sign", "b06")
            self.assertEqual([row["reason"] for row in report["attempts"]],
                             ["duplicate_checkpoint_attempt", "duplicate_checkpoint_attempt", "checkpoint_failed_attempt"])
            self.assertEqual(report["attempts"][2]["status"], "failed")
            self.assertEqual(report["comparisons"], [])
            verify.assert_called_once()

    def test_rehashed_worker_identity_from_another_attempt_cannot_substitute(self):
        actual = "focused-" + "1" * 32
        foreign = "focused-" + "2" * 32
        metadata = dict(attempt_id="1" * 32, worker_mission_run_id=actual)
        identity = dict(run_id=actual, mission=MODEL)
        finish = dict(worker_mission_run_id=actual, worker_mission_identity=fingerprint(identity))
        indexed = dict(identity_data=identity, identity=fingerprint(identity))
        reader.verify_worker_attempt(metadata, finish, indexed)
        foreign_identity = dict(identity, run_id=foreign)
        foreign_hash = fingerprint(foreign_identity)
        substituted = dict(identity_data=foreign_identity, identity=foreign_hash)
        forged_finish = dict(worker_mission_run_id=foreign, worker_mission_identity=foreign_hash)
        with self.assertRaisesRegex(EvidenceError, "checkpoint_worker_attempt_binding"):
            reader.verify_worker_attempt(metadata, forged_finish, substituted)

    def test_signed_accounting_distinguishes_unavailable_margins_and_w5_authority(self):
        def roll(role, basis, margin, parent=True, assessment="fail", **extra):
            return dict(case_id=role, basis=basis, margin_deg=margin, parent_supported=parent,
                        assessment=assessment, outcome="native_balance_failure", unprobed_reason=None) | extra

        roles = {
            "measured": roll("measured", "native_probe", -.15),
            "diagnostic": roll("diagnostic", "native_probe", -.2, parent=False, assessment="unresolved"),
            "analytical": roll("analytical", "analytical_stop", -.3, outcome="empty_interval"),
            "different_basis": roll("different_basis", "native_probe", -.4),
            "unprobed": roll("unprobed", "unprobed", None, assessment="unresolved",
                             outcome="unresolved", unprobed_reason="declared_gap"),
        }
        arms = {arm: dict(binding={"id": arm}, roles=deepcopy(roles), groups=[]) for arm in ARMS}
        arms[ARMS[4]]["roles"]["different_basis"].update(basis="analytical_stop", outcome="empty_interval")
        arms[ARMS[4]]["roles"]["measured"]["margin_deg"] = -.18
        arms[ARMS[3]]["roles"].pop("unprobed")
        paired, unavailable, authority = reader.signed_coverage(arms, roles)
        self.assertEqual(paired, ["analytical", "diagnostic", "measured"])
        self.assertEqual(unavailable["unprobed"]["missing_or_unmeasured"][ARMS[3]], "absent")
        self.assertEqual(unavailable["unprobed"]["missing_or_unmeasured"][ARMS[0]], "declared_gap")
        self.assertEqual(unavailable["different_basis"]["incompatible_margin_bases"][ARMS[4]],
                         dict(basis="analytical_stop", outcome="empty_interval"))
        self.assertEqual(authority["diagnostic"][ARMS[4]], "no_parent_authority")
        comparison = reader.compare_signed(arms[ARMS[0]], arms[ARMS[4]], paired)
        self.assertEqual(comparison["paired_margin_changes"],
                         [dict(role="measured", basis="native_probe", outcome="native_balance_failure",
                               left_margin_deg=-.15, right_margin_deg=-.18)])

    def test_excludes_mixed_native_outcomes_from_numeric_changes_only(self):
        role = "different_native_outcome"
        balanced = dict(case_id=role, basis="native_probe", outcome="balanced", margin_deg=.28, assessment="pass",
                        parent_supported=True, unprobed_reason=None)
        failure = dict(balanced, outcome="native_balance_failure", margin_deg=-.53, assessment="fail")
        arms = {arm: dict(binding={"id": arm}, roles={role: deepcopy(balanced)}, groups=[]) for arm in ARMS}
        arms[ARMS[4]]["roles"][role] = failure
        paired, unavailable, _ = reader.signed_coverage(arms, {role})
        self.assertEqual(paired, [])
        kinds = unavailable[role]["incompatible_margin_bases"]
        self.assertEqual(kinds[ARMS[0]], dict(basis="native_probe", outcome="balanced"))
        self.assertEqual(kinds[ARMS[4]], dict(basis="native_probe", outcome="native_balance_failure"))
        comparison = reader.compare_signed(arms[ARMS[0]], arms[ARMS[4]], paired)
        self.assertEqual(comparison["paired_margin_changes"], [])
        change, = comparison["changed_roles"]
        self.assertEqual(change["case_id"], role)
        self.assertEqual(change["left"]["outcome"], "balanced")
        self.assertEqual(change["right"]["outcome"], "native_balance_failure")

    def test_compares_only_five_arm_measured_roles_and_records_exact_zero(self):
        known = None, None, None, ({"a", "b", "c"}, set(), {}, set())
        signed = lambda value: dict(pitch_nm=value, basis="selected_native")
        with TemporaryDirectory() as directory:
            roots = members(Path(directory).resolve(), ARMS)
            def inspect(_root, row, *_args):
                arm = row["arm"]
                return reading(arm, a=signed(-1e-18 if arm == ARMS[0] else 0.),
                               b=signed(1e-18 if arm == ARMS[0] else -1e-18),
                               c={"pitch_nm": None, "basis": "rejected"} if arm == ARMS[4] else signed(1.0))
            with patch.object(reader, "inspect_arm", side_effect=inspect):
                report = reader.gather(roots, known, GROUP, MODEL, "sign", "b06")
            self.assertTrue(report["complete_group"])
            self.assertEqual(report["accounted_roles"], ["a", "b", "c"])
            self.assertEqual(report["paired_roles"], ["a", "b"])
            first = report["comparisons"][0]
            self.assertEqual(first["matched_roles"], 2)
            self.assertEqual(first["unavailable_roles"], {"c": {ARMS[4]: "rejected"}})
            self.assertEqual([row["kind"] for row in first["changes"]], ["transition_at_zero", "nonzero_crossing"])

    def test_reconciles_raw_only_and_failed_attempts_and_rejects_descriptor_escape(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "objects").mkdir()
            state = dict(status="unresolved")
            record = dict(id=ROLE, phase="launch", mode="off", condition={}, execution="dispatched", shared_from=None,
                          counts=dict(process_starts=1, operating_points=1), state=state,
                          observation_hashes=dict(full=fingerprint(state), summary=fingerprint(state)))
            dense = descriptor(root, record)
            command, mesh = (descriptor(root, raw) for raw in (b"avl command", b"avl mesh"))
            native = {ROLE: {1: dict(command_sha256=command["sha256"], lattice_sha256=mesh["sha256"], point_returned=False)}}
            queue = dict(evidence={ROLE: dict(case=dense, missing_native=[], attempts={"1": dict(
                native={"commands.txt": command, "airplane.avl": mesh},
            )})})
            _, gaps = reader.verify_objects(root, queue, {ROLE: record}, native)
            self.assertEqual(gaps, {ROLE: dict(raw_only=[1], native_failed=[1])})
            tampered = deepcopy(queue)
            tampered["evidence"][ROLE]["attempts"]["1"]["native"]["commands.txt"]["file"] = "../commands.txt"
            with self.assertRaisesRegex(EvidenceError, "invalid_object_descriptor"):
                reader.verify_objects(root, tampered, {ROLE: record}, native)

    def test_approved_worker_profile_matches_spawned_slots_and_native_lineage(self):
        roles = ("a", "b", "c")
        slots = (21, 22, 23)
        workers = (101, 102, 103)
        pool = []
        for index, (role, slot) in enumerate(zip(roles, slots, strict=True), 1):
            job = str((role,))
            pool.append(dict(event="pool_submit", at=2*index-1, job=job, cpus=1, memory_mib=1792))
            pool.append(dict(event="pool_start", at=2*index, job=job, slot_pid=slot, reserved_cpus=index,
                             reserved_memory_mib=1792*index, total_accounted_memory_mib=1792*index,
                             idle_memory_mib=0, outstanding_host_memory_mib=1792*index, available_host_memory_mib=15000))
        for index, (role, slot, worker) in enumerate(zip(roles, slots, workers, strict=True), 1):
            pool.append(dict(event="pool_finish", at=6+index, job=str((role,)), slot_pid=slot, worker_pid=worker))
        pool.append(dict(event="pool_cleanup", at=10, forced=False, interrupted=False))
        native = {role: {1: {"worker_pid": worker}} for role, worker in zip(roles, workers, strict=True)}
        cleanup = dict(declared_workers=3, pool_slot_pids=list(slots))

        def verify(journal=pool, native=native, cleanup=cleanup):
            return receipts.verify_worker_pool(journal, native, dict.fromkeys(roles, 12),
                                               receipts.RESOURCE_POLICY, 400000, 100000, cleanup)
        summary, submit_times = verify()
        self.assertEqual((summary["declared_workers"], summary["spawned_pool_slots"], summary["peak_queue_job_overlap"]),
                         (3, 3, 3))
        self.assertEqual(submit_times, {"a": 1, "b": 3, "c": 5})
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve()
            with self.assertRaisesRegex(EvidenceError, "checkpoint_pool_readback_missing"):
                receipts.verify_pool_readback(path, summary)
            copy = dict(declared_workers=3, used_slots=3, peak_active_jobs=3, peak_reserved_memory_mib=5376,
                        peak_accounted_memory_mib=5376, started_and_finished=3, cleanup_confirmed=True)
            put(path, "pool-readback.json", copy)
            receipts.verify_pool_readback(path, summary)
            put(path, "pool-readback.json", dict(copy, peak_active_jobs=2))
            with self.assertRaisesRegex(EvidenceError, "checkpoint_pool_readback_disagreement"):
                receipts.verify_pool_readback(path, summary)
        with self.assertRaisesRegex(EvidenceError, "checkpoint_spawned_worker_slots"):
            verify(cleanup=dict(declared_workers=3, pool_slot_pids=[21, 21, 23]))
        with self.assertRaisesRegex(EvidenceError, "checkpoint_native_pool_worker"):
            verify(native=dict(native, b={1: {"worker_pid": 101}}))
        bad = deepcopy(pool)
        bad[5]["total_accounted_memory_mib"] = 7000
        with self.assertRaisesRegex(EvidenceError, "checkpoint_pool_capacity"):
            verify(journal=bad)

    def test_checks_calibrated_scope_reserve_and_concurrent_case_charges(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            arm = ARMS[2]
            arm_root = root / arm
            arm_root.mkdir()
            sizes = dict(largest_attempt_bytes=4096, largest_case_bytes=8192, input_bytes=4096)
            direct = {f"role-{i}": (12 if i < 60 else 0) for i in range(72)}
            full = {method: direct for method in ARMS}
            selected = {method: {"a": 12, "b": 3} for method in ARMS}
            fs = dict(device=42, fragment_size_bytes=4096)
            calibration = dict(schema="fw-m7-signed-storage-calibration-v1", wing="b06", chordwise_panels=12,
                               avl_sha256=receipts.STOCK_AVL, source_sha256=["f" * 64], filesystem=fs, **sizes)
            seal = hashlib.sha256((safe_json(calibration) + "\n").encode()).hexdigest()
            metadata = dict(wing="b06", arm=arm, stage="sign", group={"calibration_sha256": seal})
            prestage = signed_storage_budget(full, **sizes, arm=arm)
            scope = dict(signed_storage_budget(selected, **sizes, arm=arm, sign_control=True), filesystem=fs)
            reserve = scope["reserve_bytes"]
            estimate = scope["arms"][arm]["estimated_bytes"]
            allocation = dict(allocated_bytes=4096, charged_bytes=4096, directory_bytes=4096, files=0, directories=1)
            put(root, "signed-admission.json", dict(calibration=calibration, calibration_sha256=seal,
                                                   free_before_staging=prestage["minimum_free_before_staging"],
                                                   conservative_prestage_estimate=prestage, exact_scope_estimate=None))
            put(root, "storage-scope.json", scope)
            put(root, "storage-inputs.json", dict(staged_inputs=allocation, frozen_inputs=allocation, allocated_bytes=8192,
                                                charged_bytes=8192, estimate_bytes=8192, estimate_exceeded=False))
            put(arm_root, "storage-before.json", dict(free_bytes=reserve+estimate, required_bytes=reserve+estimate))
            after = dict(failure=None, reserve_bytes=reserve, free_bytes=reserve, reserve_intact=True, arm=allocation,
                         shared_inputs_allocated_bytes=8192, combined_allocated_bytes=12288, estimate_bytes=estimate,
                         estimate_exceeded=False)
            put(arm_root, "storage-after.json", after)
            events = []
            for role, cap in selected[arm].items():
                required = reserve + 3*scope["estimated_case_bytes"] + (cap+24)*scope["estimated_attempt_bytes"]
                events.append(dict(event="signed_storage_admitted", case_id=role, at=1., maximum_starts=cap,
                                   concurrent_cases=3, other_case_starts=12, required_bytes=required, free_bytes=required))

            def verify(journal=events):
                with patch.object(receipts, "derive_scope", return_value=(set(), set(), full, set())):
                    return receipts.verify_storage(root, arm_root, metadata, {}, selected, journal, {"a": 2., "b": 3.})
            self.assertEqual(verify()["case_admissions"], 2)
            late = deepcopy(events)
            late[0]["at"] = 2.5
            with self.assertRaisesRegex(EvidenceError, "checkpoint_storage_after_pool_submit"):
                verify(late)
            tampered = deepcopy(events)
            tampered[1]["other_case_starts"] = 3
            with self.assertRaisesRegex(EvidenceError, "checkpoint_inflight_storage_binding"):
                verify(tampered)
            tampered = deepcopy(events)
            tampered[1]["free_bytes"] -= 1
            with self.assertRaisesRegex(EvidenceError, "checkpoint_case_admitted_reserve"):
                verify(tampered)
            put(arm_root, "storage-after.json", dict(after, reserve_intact=False, free_bytes=reserve - 1))
            with self.assertRaisesRegex(EvidenceError, "checkpoint_arm_storage_close"):
                verify()

    def test_sign_observation_uses_selected_retained_raw_state(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "objects").mkdir()
            compact, entry, attempts = saved_case(root, state_of(balanced=True), BALANCED_NATIVE)
            compact["execution"] = "dispatched"
            native = {point: dict(start, point_returned=end["point_returned"])
                      for (_, point), (start, end) in attempts.items()}
            self.assertEqual(reader.longitudinal(ROLE, ARMS[1], compact, entry, native, Objects(root), MOTOR),
                             dict(pitch_nm=-.00003, basis="selected_native"))
            with self.assertRaisesRegex(EvidenceError, "sign_selected_native_point"):
                reader.longitudinal(ROLE, ARMS[1], compact, entry, {}, Objects(root), MOTOR)


if __name__ == "__main__":
    unittest.main()
