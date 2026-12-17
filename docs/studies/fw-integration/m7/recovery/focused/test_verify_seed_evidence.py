"""Independent scratch-only controls for the B06 focused evidence reader."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verify_seed_evidence as verifier

from verify_seed_evidence import (
    ARMS, FLOW5, EvidenceError, Objects, SEEDS, audit_case, audit_configuration,
    audit_force, audit_power, audit_w3, configuration_pins, paired_native, requested_setpoint, selected_power,
)
from fw_m7_evidence_audit import _summary, fingerprint


CONDITION = dict(power_mode="level", speed_m_s=8., mass_kg=1., cg_xyz_m=[.25, 0., .02],
                 reference=dict(area_m2=.5, span_m=2., chord_m=.3), atmosphere=dict(density_kg_m3=1.25, pressure_pa=101325., temperature_k=280.))
MOTOR = dict(thrust_axis_xyz=[-.8, 0., .6], thrust_point_xyz_m=[.40, 0., .07],
             station_xyz_m=[.36, 0., .07])
W3 = dict(elevon_throw=20., trim_throw_max=1/3, pitch_trim_band=2.)
NATIVE = (
    b"Alpha=0 Beta=0 pb/2V=0 pitch=19.77 roll=0 CLtot=.5 CDtot=.01 "
    b"CXtot=-.01 CYtot=0 CZtot=-.5 Cltot=0 Cmtot=.001 Cntot=0 CDff=.01 "
    b"Sref=.5 Bref=2 Cref=.3 Xref=.26 Yref=0 Zref=.02"
)
BALANCED_NATIVE = NATIVE.replace(b"CLtot=.5", b"CLtot=.44535").replace(b"CZtot=-.5", b"CZtot=-.44535").replace(
    b"Cmtot=.001", b"Cmtot=.04734"
)
LATTICE = b"Example\n#Xref    Yref    Zref\n.26  0  .02\n"


def power(request=1.505, delivered=1.5):
    values = dict(thrust_n=delivered, motor_thrusts_n=[delivered], speed_ms=8., violations=[], duty_fraction=.5,
                  electrical_power_w=11., pack_voltage_v=11., pack_current_a=1., auxiliary_power_w=2.,
                  open_circuit_v=12., chemical_power_w=12., pack_loss_w=1.,
                  motor_operating_points=[dict(thrust_n=delivered, motor_current_a=18/11, electrical_power_w=9.)])
    if request is not None:
        values["requested_thrust_n"] = request
    return values


def flat_power(request=1.505, delivered=1.5):
    # Mirrors the production uniform single-motor record seen in B06.
    point = power(request=request, delivered=delivered)
    channel, = point.pop("motor_operating_points")
    return dict(point, motor_current_a=channel["motor_current_a"], rpm=3600., j=.524, re_75=43700.)


def state_of(power_value=None, request=1.505, *, balanced=False):
    power_value = power() if power_value is None else power_value
    thrust, torque = [1.2, 0., -.9], [0., -.195, 0.]
    axes = dict(body=["forward", "right", "down"], geometry=["aft", "right", "up"])
    native_condition = dict(CONDITION["atmosphere"], speed_ms=8.)
    native_state = dict(cg_xyz_m=CONDITION["cg_xyz_m"], alpha_deg=0., pitch_deg=19.77)
    state = dict(thrust_n=1.5, thrust_body_n=thrust, thrust_moment_body_nm=torque, power=power_value,
                 installed_propulsion=dict(mode="level", status="attempted", thrust_n=1.5,
                                           requested_thrust_n=request, electrical_equilibrium_supported=False,
                                           power=deepcopy(power_value), electrical_power_w=11., duty_fraction=.5,
                                           thrust_axis_geometry=MOTOR["thrust_axis_xyz"],
                                           thrust_point_geometry_m=MOTOR["thrust_point_xyz_m"],
                                           thrust_body_n=thrust, thrust_moment_body_nm=torque, forward_n=1.2, up_n=.9),
                 requested_thrust_n=request, state_id=1, alpha_deg=0., gamma_deg=0., elevator_deg=19.77,
                 status="unresolved", aero_status="unresolved", modeled_drag_n=.5, lift_n=10.,
                 normal_residual_n=1.09335, pitch_residual_nm=-.289, axial_excess_n=.7,
                 aerodynamic_input=native_condition, force_body_n=[1., 0., -10.9], moment_body_nm=[0., -.289, 0.],
                 avl=dict(axes=axes, state=deepcopy(native_state), reference=dict(dimensions=dict(area_m2=.5, span_m=2., chord_m=.3),
                                                    actual_cg_geometry_m=CONDITION["cg_xyz_m"],
                                                    point_geometry_m=[.26, 0., .02]),
                          moment=dict(body_about_cg_nm=[0., -.094, 0.], body_about_reference_nm=[0., .006, 0.])),
                 loads=dict(axes=axes, state=native_state, condition=native_condition,
                            totals=dict(force_body_n=[-.2, 0., -10.], lift_n=10.), strips=[{"strip_id": 1}]))
    if balanced:
        state.update(aero_status="supported", lift_n=8.907, normal_residual_n=.00035, pitch_residual_nm=-.00003,
                     force_body_n=[1., 0., -9.807], moment_body_nm=[0., -.00003, 0.], modeled_drag_n=None,
                     axial_excess_n=None)
        state["loads"]["totals"].update(force_body_n=[-.2, 0., -8.907], lift_n=8.907)
        state["avl"]["moment"].update(body_about_cg_nm=[0., .19497, 0.], body_about_reference_nm=[0., .28404, 0.])
    return deepcopy(state)


def event_pair():
    start = dict(event="native_started", attempt_id="avl:111:222", case_id=SEEDS[0], method="avl", pid=111,
                 start_ticks=222, operating_point=1, command_sha256="a" * 64, lattice_sha256="b" * 64, at=1.)
    finish = dict(start, event="native_finished", at=2., point_returned=True)
    return start, finish


def store(root, payload):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload, sort_keys=True).encode()
    digest = hashlib.sha256(raw).hexdigest()
    (root / "objects" / digest).write_bytes(raw)
    return dict(file=f"objects/{digest}", sha256=digest, length=len(raw))


def native_files(totals):
    return dict.fromkeys(("body.txt", "strips.txt", "cpoml.dat", "stdout.txt"), b"retained example") | {
        "commands.txt": b"oper\n", "airplane.avl": LATTICE, "totals.txt": totals, "stability.txt": totals,
    }


def w3_failure(pitch):
    cap = W3["elevon_throw"] * W3["trim_throw_max"]
    return dict(assessment="fail", conditional=True, evidence_resolved=True, required_range_deg=[-cap, cap],
                deflection_deg=pitch, model_band_deg=2., worst_margin=cap-pitch-2., best_margin=cap-pitch+2.)


def saved_case(root, snapshot, totals, *, assert_w3=True):
    indexed = {name: store(root, contents) for name, contents in native_files(totals).items()}
    snapshot = deepcopy(snapshot)
    snapshot["avl"].update(
        source_sha256={name: indexed[name]["sha256"] for name in ("commands.txt", "totals.txt", "stability.txt",
                                                                 "body.txt", "strips.txt", "cpoml.dat")},
        mesh={"lattice_sha256": {"airplane.avl": indexed["airplane.avl"]["sha256"]}},
    )
    state = dict(deepcopy(snapshot), attempts=[{field: snapshot[field] for field in (
        "state_id", "alpha_deg", "elevator_deg", "gamma_deg", "thrust_n", "pitch_residual_nm",
        "normal_residual_n", "axial_excess_n", "requested_thrust_n") if field in snapshot}])
    w3 = w3_failure(state["elevator_deg"]) if assert_w3 else dict(assessment="unresolved", evidence_resolved=False)
    case = dict(id=SEEDS[0], mode="level", phase="launch", shared_from=None, state=state,
                checks={"W3": w3}, condition=CONDITION, counts={"process_starts": 1, "operating_points": 1},
                observation_hashes={"full": fingerprint(state), "summary": fingerprint(_summary(state))})
    entry = dict(case=store(root, case), missing_native=[],
                 attempts={"1": {"native": indexed, "states": [store(root, snapshot)]}})
    events = [row | {"command_sha256": indexed["commands.txt"]["sha256"],
                     "lattice_sha256": indexed["airplane.avl"]["sha256"]} for row in event_pair()]
    return _summary(case), entry, paired_native(events)


def verify_saved(root, record, index, ledger, *, arm=ARMS[1]):
    return audit_case(arm, SEEDS[0], record, index, dict(condition=CONDITION, mode="level"),
                      Objects(root), ledger, MOTOR, W3)


class ReaderTests(unittest.TestCase):
    def check_fault(self, code, operation):
        with self.assertRaisesRegex(EvidenceError, f"^{code}$"):
            operation()

    def test_digest_descriptor_traversal_and_rehashed_wrong_role(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "objects").mkdir()
            state = {"status": "unresolved", "aero_status": "unresolved"}
            case = dict(id=SEEDS[0], mode="level", phase="launch", shared_from=None, state=state,
                        checks={"W3": {"assessment": "unresolved", "evidence_resolved": False}},
                        observation_hashes={"full": fingerprint(state), "summary": fingerprint(state)},
                        condition=CONDITION, counts={})
            descriptor = store(root, case)
            objects = Objects(root)
            entry = dict(case=descriptor, attempts={}, missing_native=[])
            planned = dict(condition=CONDITION, mode="level")
            valid = audit_case(ARMS[0], SEEDS[0], _summary(case), entry, planned, objects, {}, MOTOR, W3)
            self.assertEqual(valid["native_attempts"], 0)
            self.assertIsNone(valid["selected"])
            changed_case = dict(case, id=SEEDS[1])
            wrong = dict(entry, case=store(root, changed_case))
            self.check_fault("dense_role_or_condition_mismatch", lambda:
                             audit_case(ARMS[0], SEEDS[0], _summary(case), wrong, planned, objects, {}, MOTOR, W3))
            self.check_fault("invalid_object_descriptor", lambda:
                             objects.read(dict(descriptor, file="../" + descriptor["sha256"])))
            self.check_fault("object_length_mismatch", lambda:
                             objects.read(dict(descriptor, length=descriptor["length"] + 1)))
            (root / descriptor["file"]).write_bytes(b"tampered original")
            self.check_fault("object_digest_mismatch", lambda: objects.read(descriptor))

    def test_ledger_rejects_missing_reap_and_substituted_or_duplicate_process(self):
        start, finish = event_pair()
        self.assertEqual(set(paired_native((start, finish))), {(SEEDS[0], 1)})
        self.check_fault("native_start_reap_mismatch", lambda: paired_native((start,)))
        self.check_fault("unexpected_or_duplicate_native_event", lambda: paired_native((start, start, finish)))
        self.check_fault("native_reap_identity", lambda:
                         paired_native((start, dict(finish, command_sha256="c" * 64))))
        self.check_fault("native_process_identity", lambda: paired_native((dict(start, start_ticks=444), finish)))

    def test_rebuild_thrust_and_transfer_aero_moment_between_distinct_references(self):
        state = state_of()
        raw = native_files(NATIVE)
        found = audit_force(state, CONDITION, MOTOR, raw, 1.5)
        self.assertAlmostEqual(found["raw_pitch_moment_nm"], .006)
        self.assertAlmostEqual(found["applied_moment_about_cg_nm"][1], -.195)
        self.assertNotEqual(found["cg_m"], found["native_reference_m"])
        self.assertAlmostEqual(found["pitch_residual_nm"], -.289)
        for field, value, fault in (
            ("thrust_point_geometry_m", MOTOR["station_xyz_m"], "installed_thrust_application_point"),
            ("thrust_body_n", [1.2, 0., .9], "applied_thrust_body_vector"),
        ):
            changed = deepcopy(state)
            changed["installed_propulsion"][field] = value
            self.check_fault(fault, lambda: audit_force(changed, CONDITION, MOTOR, raw, 1.5))
        changed = deepcopy(state)
        changed["avl"]["moment"]["body_about_cg_nm"] = [0., .006, 0.]
        self.check_fault("aero_moment_transfer_to_actual_cg", lambda:
                         audit_force(changed, CONDITION, MOTOR, raw, 1.5))
        shifted = NATIVE.replace(b"Xref=.26", b"Xref=.29")
        self.check_fault("raw_native_reference", lambda:
                         audit_force(state, CONDITION, MOTOR, raw | {"totals.txt": shifted, "stability.txt": shifted}, 1.5))
        changed = deepcopy(state)
        changed["alpha_deg"] = changed["avl"]["state"]["alpha_deg"] = changed["loads"]["state"]["alpha_deg"] = 1.
        self.check_fault("native_trim_angle_mismatch", lambda: audit_force(changed, CONDITION, MOTOR, raw, 1.5))
        self.check_fault("raw_lattice_reference", lambda:
                         audit_force(state, CONDITION, MOTOR,
                                     raw | {"airplane.avl": raw["airplane.avl"].replace(b".26", b".30")}, 1.5))

    def test_exact_delivered_scalar_distinct_from_request_and_channel_power(self):
        state = state_of()
        selected = {"requested_thrust_n": 1.505}
        def verify(row, attempt=selected):
            return selected_power(row, row["installed_propulsion"], CONDITION, ARMS[1], attempt)
        self.assertEqual(verify(state)["requested_n"], 1.505)
        self.assertEqual(verify(state)["delivered_n"], 1.5)
        self.check_fault("selected_request_mismatch", lambda:
                         verify(state, {"requested_thrust_n": 1.5049999999999}))
        changed = deepcopy(state)
        changed["thrust_n"] = changed["installed_propulsion"]["thrust_n"] = 1.5000000000000002
        self.check_fault("corrected_delivered_scalar_mismatch", lambda: verify(changed))
        changed = deepcopy(state)
        changed["power"]["motor_operating_points"][0]["electrical_power_w"] = 8.
        changed["installed_propulsion"]["power"] = deepcopy(changed["power"])
        self.check_fault("channel_total_power", lambda: verify(changed))

    def test_reconstructs_flat_single_motor_power_and_preserves_missing_reported_watts(self):
        source = flat_power()
        audited = audit_power(source, CONDITION)
        self.assertEqual(audited["delivered_n"], 1.5)
        self.assertEqual(audited["channel_current_a"], 18 / 11)
        self.assertEqual(audited["channel_power_record"], "flat_single_motor")
        self.assertIsNone(audited["reported_channel_electrical_w"])
        self.assertAlmostEqual(audited["reconstructed_channel_electrical_w"], 9.)
        self.check_fault("channel_total_power", lambda:
                         audit_power(dict(source, motor_current_a=1.5), CONDITION))
        self.check_fault("delivered_channel_scalar_mismatch", lambda:
                         audit_power(dict(source, motor_thrusts_n=[1.505]), CONDITION))
        self.check_fault("single_motor_channel_evidence", lambda:
                         audit_power(dict(source, motor_operating_points=None), CONDITION))
        missing_current = {key: value for key, value in source.items() if key != "motor_current_a"}
        self.check_fault("missing_flat_motor_evidence", lambda: audit_power(missing_current, CONDITION))

    def test_reads_flat_power_in_historical_and_corrected_attempts(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "objects").mkdir()
            for arm in ARMS[:2]:
                with self.subTest(arm=arm):
                    if arm == ARMS[0]:
                        snapshot = state_of(flat_power(request=None), balanced=True)
                        snapshot.pop("requested_thrust_n")
                        snapshot["installed_propulsion"].pop("requested_thrust_n")
                        snapshot["thrust_n"] = snapshot["installed_propulsion"]["thrust_n"] = 1.505
                    else:
                        snapshot = state_of(flat_power(), balanced=True)
                    record, entry, ledger = saved_case(root, snapshot, BALANCED_NATIVE)
                    result = verify_saved(root, record, entry, ledger, arm=arm)
                    self.assertEqual(result["selected"]["channel_power_record"], "flat_single_motor")
                    self.assertEqual(result["selected"]["delivered_n"], 1.5)
                    self.assertIsNone(result["selected"]["reported_channel_electrical_w"])
                    self.assertAlmostEqual(result["selected"]["reconstructed_channel_electrical_w"], 9.)
                    self.assertEqual("requested_n" in result["selected"], arm.endswith("-v2"))
                    self.assertEqual(result["attempt_objects"][0]["state_objects"][0]["channel_current_a"], 18 / 11)

    def test_attempted_only_and_gated_maximum_are_distinct(self):
        state = state_of()
        state["attempted_power"] = state.pop("power")
        state["available_power"] = power(None, delivered=1.6)
        state["insufficient_thrust"] = True
        found = selected_power(state, state["installed_propulsion"], CONDITION, ARMS[1], {"requested_thrust_n": 1.505})
        self.assertEqual(found["source"], "attempted_power")
        swapped = deepcopy(state)
        swapped["installed_propulsion"]["power"] = swapped["available_power"]
        self.check_fault("applied_power_precedence", lambda:
                         selected_power(swapped, swapped["installed_propulsion"], CONDITION, ARMS[1], {"requested_thrust_n": 1.505}))
        fallback = state_of(power(None), request=1.5)
        fallback["available_power"] = fallback.pop("power")
        fallback["insufficient_thrust"] = True
        result = selected_power(fallback, fallback["installed_propulsion"], CONDITION, ARMS[1], {"requested_thrust_n": 1.5})
        self.assertEqual(result["source"], "available_power")
        fallback.pop("insufficient_thrust")
        self.check_fault("applied_power_precedence", lambda:
                         selected_power(fallback, fallback["installed_propulsion"], CONDITION, ARMS[1], {"requested_thrust_n": 1.5}))

    def test_reads_captured_attempt_and_rejects_swapped_command(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "objects").mkdir()
            record, entry, ledger = saved_case(root, state_of(balanced=True), BALANCED_NATIVE)
            result = verify_saved(root, record, entry, ledger)
            self.assertEqual(result["selected"]["operating_point"], 1)
            self.assertEqual(result["selected"]["requested_n"], 1.505)
            self.assertEqual(result["selected"]["delivered_n"], 1.5)
            self.assertTrue(result["conditional_w3"]["conditional"])
            self.assertEqual(len(result["attempt_objects"][0]["state_objects"]), 1)
            tampered = deepcopy(entry)
            tampered["attempts"]["1"]["native"]["commands.txt"] = store(root, b"oper\nchanged\n")
            self.check_fault("deck_process_digest_mismatch", lambda: verify_saved(root, record, tampered, ledger))

    def test_rehashed_path_bearing_requests_fail_without_stdout(self):
        secret = "/private/recovery/run.json"
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "objects").mkdir()
            record, index, ledger = saved_case(root, state_of(balanced=True), BALANCED_NATIVE)
            plan = dict(condition=CONDITION, mode="level")
            for arm, powered, error_code in (
                (ARMS[0], True, "unexpected_native_snapshot_request"),
                (ARMS[1], False, "unexpected_native_snapshot_request"),
                (ARMS[1], True, "invalid_native_snapshot_request"),
            ):
                with self.subTest(arm=arm, powered=powered):
                    tampered = deepcopy(index)
                    snapshots = tampered["attempts"]["1"]["states"]
                    state = json.loads((root / snapshots[0]["file"]).read_bytes())
                    state["requested_thrust_n"] = secret
                    if powered:
                        state["installed_propulsion"]["requested_thrust_n"] = secret
                        state["power"]["requested_thrust_n"] = secret
                    else:
                        state.update(power=None, thrust_n=0.)
                        state["installed_propulsion"].pop("requested_thrust_n")
                    snapshots[0] = store(root, state)

                    def audit_candidate(*_args):
                        return audit_case(arm, SEEDS[0], record, tampered, plan, Objects(root), ledger, MOTOR, W3)

                    self.check_cli_failure(root, audit_candidate, error_code)
            self.check_cli_failure(root, lambda *_args: {"unexpected_string": secret}, "ValueError")

    def check_cli_failure(self, root, audit_candidate, error_code):
        stdout, stderr = StringIO(), StringIO()
        with patch("sys.argv", ["verify_seed_evidence.py", str(root)]), patch.object(
            verifier, "read_seals", return_value=({}, {})
        ), patch.object(verifier, "audit", side_effect=audit_candidate), redirect_stdout(stdout), redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as failure:
                verifier.main()
        self.assertEqual(failure.exception.code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), f"Focused evidence verification failed ({error_code}).\n")

    def test_malformed_container_and_numeric_overflow_fail_without_stdout(self):
        root = Path.cwd()
        malformed = {"native": {"flow5": {"worker": {"sha256": "unused"}, "libraries": []}}}
        self.check_cli_failure(root, lambda *_args: configuration_pins(malformed, {}), "AttributeError")
        self.check_cli_failure(root, lambda *_args:
                               requested_setpoint("level", ({"requested_thrust_n": 10**400},), "request"),
                               "OverflowError")

    def test_setpoint_requires_finite_positive_request_or_full_power_null(self):
        field = "requested_thrust_n"
        self.assertEqual(requested_setpoint("level", ({field: 1.5}, {field: 1.5}), "request"), 1.5)
        self.assertIsNone(requested_setpoint("full", ({field: None}, {field: None}), "request"))
        for value in (None, True, 0., float("inf"), float("nan"), "1.5"):
            with self.subTest(value=value):
                self.check_fault("request", lambda: requested_setpoint("level", ({field: value},), "request"))
        self.check_fault("request", lambda: requested_setpoint("full", ({field: 1.5},), "request"))

    def test_rehashed_false_support_and_forged_pitch_fail(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "objects").mkdir()
            for normal_failed in (True, False):
                # Each case has exactly one residual outside the registered limit.
                # Every object and observation hash covers the manufactured false claim.
                with self.subTest(normal_failed=normal_failed):
                    false = state_of(balanced=True)
                    if normal_failed:
                        totals = BALANCED_NATIVE.replace(b"CLtot=.44535", b"CLtot=.5")
                        false.update(lift_n=10., normal_residual_n=1.09335)
                        false["loads"]["totals"]["lift_n"] = 10.
                    else:
                        totals = BALANCED_NATIVE.replace(b"Cmtot=.04734", b"Cmtot=.001")
                        false.update(pitch_residual_nm=-.27807, moment_body_nm=[0., -.27807, 0.])
                        false["avl"]["moment"].update(body_about_cg_nm=[0., -.08307, 0.],
                                                     body_about_reference_nm=[0., .006, 0.])
                    record, entry, ledger = saved_case(root, false, totals)
                    self.check_fault("w3_aerodynamic_balance_not_supported", lambda:
                                     verify_saved(root, record, entry, ledger))
            forged = state_of(balanced=True)
            forged["elevator_deg"] = forged["avl"]["state"]["pitch_deg"] = forged["loads"]["state"]["pitch_deg"] = 20.
            record, entry, ledger = saved_case(root, forged, BALANCED_NATIVE)
            self.check_fault("native_trim_angle_mismatch", lambda: verify_saved(root, record, entry, ledger))

    def test_conditional_w3_survives_unresolved_powered_case(self):
        state = state_of(balanced=True)
        row = dict(state=state, checks={"W3": w3_failure(state["elevator_deg"])})
        raw_check = audit_force(state, CONDITION, MOTOR, native_files(BALANCED_NATIVE), 1.5)
        self.assertEqual(audit_w3(row, W3, raw_check)["assessment"], "fail")
        self.assertTrue(audit_w3(row, W3, raw_check)["conditional"])
        self.check_fault("w3_without_selected_native_state", lambda: audit_w3(row, W3))
        wrong = deepcopy(row)
        wrong["checks"]["W3"]["conditional"] = False
        self.check_fault("w3_conditional_authority", lambda: audit_w3(wrong, W3, raw_check))
        wrong = deepcopy(row)
        wrong["checks"]["W3"]["assessment"] = "unresolved"
        self.check_fault("w3_recomputed_verdict", lambda: audit_w3(wrong, W3, raw_check))

    def test_requires_exact_arm_fingerprint_worker_policy_and_projection_agreement(self):
        profile = {"profile_version": "synthetic-reference"}
        bound = dict(models={"profile": profile}, native={"flow5": {
            "worker": {"sha256": FLOW5["worker_sha256"]},
            "libraries": {name: {"sha256": digest} for name, digest in FLOW5["libraries"].items()},
        }})
        expected_fingerprints = (
            "9b0d93a67d7cd7aefd88a50c2d576a884a001d23ff72c027fb91d880a2aefac1",
            "671dbdabf75daaff304caf506b5f7cb22e87713da94f45b5be63ca9e50abdab6",
            "0d45fb535a1a36a0011bdafccf06890a12c25a0abbf99f8aca737223e874e04b",
            "410126558e2302f0f25dd785ab6037341e437ee472c07cdfbd50bbf8739c22d6",
            "edde457414cbee03054ec330e65ec8e864e81fbed300c971ac2f0de2bfc388ce",
        )
        v1 = dict(id=ARMS[0], fingerprint=expected_fingerprints[0])
        configurations, options = configuration_pins(bound, {"configuration": v1})
        self.assertEqual(tuple(configuration["fingerprint"] for configuration in configurations.values()),
                         expected_fingerprints)
        arm = ARMS[2]
        worker = dict(routine_policy=arm, optional_policy=options[arm])
        compact = dict(binding=configurations[arm], work={}, avl_start_ceiling=30, peak_worker_rss_bytes=12,
                       coordinator_peak_rss_bytes=10, case_window_wall_s=1.)
        measured = dict(binding=configurations[arm], counts={}, starts_bound=30, peak_rss_bytes=12,
                        coordinator_rss_bytes=10, wall_s=1.)

        def verify(worker=worker, measured=measured, compact=compact, projection=compact):
            return audit_configuration(arm, worker, measured, compact, projection, configurations, options)

        self.assertEqual(verify(), configurations[arm])
        for digest in ("e" * 64, configurations[ARMS[4]]["fingerprint"]):
            forged = dict(id=arm, fingerprint=digest)
            self.check_fault("arm_configuration_binding", lambda:
                             verify(measured=dict(measured, binding=forged), compact=dict(compact, binding=forged),
                                    projection=dict(compact, binding=forged)))
        worker_substitution = deepcopy(worker)
        worker_substitution["optional_policy"]["powered"]["direct_points"] = 12
        self.check_fault("worker_optional_policy", lambda: verify(worker=worker_substitution))
        self.check_fault("arm_configuration_binding", lambda:
                         verify(compact=dict(compact, binding=configurations[ARMS[1]])))
        self.check_fault("compact_projection_disagreement", lambda: verify(projection=dict(compact, work={"avl": 1})))
        self.check_fault("compact_measurement_disagreement", lambda: verify(measured=dict(measured, starts_bound=48)))
        bound["models"]["profile"] = {"profile_version": "substitution"}
        self.check_fault("sealed_v1_configuration_anchor", lambda: configuration_pins(bound, {"configuration": v1}))


if __name__ == "__main__":
    unittest.main()
