"""Small in-memory and temporary-file controls for the installed science adapter."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import audit_arm as audit
import verify_tree as tree
from test_verify_seed_evidence import (
    BALANCED_NATIVE, CONDITION, MOTOR, NATIVE, flat_power, native_files, power as nested_power, state_of,
)


ROLE = "launch.design.level"


def fixture(*, configuration="stock-direct-v2", balanced=True):
    condition = deepcopy(CONDITION) | {"native_reference_xyz_m": [.26, 0., .02]}
    mission = dict(reference=condition["reference"], installation={"motor": MOTOR},
                   signed_control_stops_deg={"left": [-20., 19.], "right": [-18., 20.]},
                   quantities={"pitch_trim_throw": {"trim_throw_max": 1 / 3, "pitch_trim_band": 2.}})
    power = flat_power()
    if configuration == "stock-direct-v1":
        del power["requested_thrust_n"]
    snapshot = state_of(power, balanced=balanced)
    snapshot["aileron_deg"] = 0.
    snapshot["loads"]["state"].update(roll_deg=0., q_pa=40., weight_n=9.80665)
    snapshot["avl"]["state"]["roll_deg"] = 0.
    snapshot["loads"]["totals"]["force_wind_n"] = snapshot["loads"]["totals"]["force_body_n"][:]
    if configuration == "stock-direct-v1":
        for row in (snapshot, snapshot["installed_propulsion"]):
            del row["requested_thrust_n"]
            row["thrust_n"] = 1.505
    if not balanced:
        snapshot["profile"] = {"drag_budget": {"profile_drag_n": .3, "trefftz_induced_drag_n": .2,
                                               "total_drag_n": .5},
                               "strips": [{"profile_drag_n": .3}]}
    selected = deepcopy(snapshot)
    selected["attempted_power"], selected["power"] = selected["power"], None
    fields = (*audit.STATE_FIELDS[:3], *audit.STATE_FIELDS[4:])
    selected["attempts"] = [{key: snapshot[key] for key in fields}]
    if configuration != "stock-direct-v1":
        selected["attempts"][0]["requested_thrust_n"] = 1.505
    width = 2.
    low, high = -6., 19 / 3
    expected = high - 19.77
    w3 = dict(assessment="fail", evidence_resolved=True, conditional=True, deflection_deg=19.77,
              required_range_deg=[low, high], model_band_deg=width, expected_margin=expected,
              worst_margin=expected-width, best_margin=expected+width) if balanced else {
                  "assessment": "unresolved", "evidence_resolved": False,
              }
    dense = dict(id=ROLE, phase="launch", mode="level", condition=condition, state=selected,
                 execution="dispatched", shared_from=None, counts={"operating_points": 3}, checks={"W3": w3})
    raw = native_files(BALANCED_NATIVE if balanced else NATIVE)
    return dense, snapshot, mission, raw


class MemoryReader:
    def __init__(self):
        self.values = {}

    def put(self, value):
        raw = value if isinstance(value, bytes) else tree.encode(value)
        key = tree.digest(raw)
        self.values[key] = raw
        return key

    def object(self, digest):
        raw = self.values[digest]
        audit.check(tree.digest(raw) == digest, "fixture_object_digest")
        return raw

    def decoded(self, digest):
        return tree.mapping(tree.document(self.object(digest)))


class ScientificControls(unittest.TestCase):
    def test_delivered_and_requested_are_distinct_for_conditional_w3(self):
        dense, snapshot, mission, raw = fixture()
        result = audit.selected_trim(dense, snapshot, dense["condition"], mission, raw, "stock-direct-v2")
        self.assertEqual(result["power"]["requested_n"], 1.505)
        self.assertEqual(result["power"]["delivered_n"], 1.5)
        self.assertEqual(result["power"]["source"], "attempted_power")
        self.assertFalse(result["electrical_equilibrium_released"])
        self.assertTrue(result["w3"]["conditional"])
        self.assertAlmostEqual(result["balance"]["native_moment_at_cg_nm"][1], .19497)
        self.assertAlmostEqual(result["balance"]["installed_thrust_moment_at_cg_nm"][1], -.195)
        self.assertEqual(result["electrical_traces"]["attempted_power"]["reconstructed_channel_electrical_w"], 9.)

    def test_legacy_scalar_is_retained_with_separate_delivery(self):
        dense, snapshot, mission, raw = fixture(configuration="stock-direct-v1")
        result = audit.selected_trim(dense, snapshot, dense["condition"], mission, raw, "stock-direct-v1")
        self.assertEqual(result["request_form"], "legacy_scalar")
        self.assertEqual(result["power"]["saved_scalar_n"], 1.505)
        self.assertEqual(result["power"]["delivered_n"], 1.5)
        self.assertNotIn("requested_n", result["power"])

    def test_snapshot_absent_request_differs_from_explicit_full_null(self):
        dense, legacy, _, _ = fixture(configuration="stock-direct-v1")
        old = audit.power_snapshot(legacy, dense["condition"], "stock-direct-v1")
        self.assertNotIn("requested_n", old)
        off = dict(thrust_n=0., power=None, installed_propulsion={"mode": "off", "thrust_n": 0., "power": None})
        self.assertNotIn("requested_n", audit.power_snapshot(off, {"power_mode": "off"}, "stock-direct-v2"))
        dense, state, _, _ = fixture()
        state.update(requested_thrust_n=None)
        state["power"].update(requested_thrust_n=None)
        state["installed_propulsion"].update(mode="full", requested_thrust_n=None, power=state["power"])
        full = audit.power_snapshot(state, dense["condition"] | {"power_mode": "full"}, "stock-direct-v2")
        self.assertIn("requested_n", full)
        self.assertIsNone(full["requested_n"])
        self.assertEqual(full["representation"], "full_power")

    def test_nested_current_limits_use_channel_margins_or_report_unassessed(self):
        point = nested_power()
        current = point["motor_operating_points"][0]["motor_current_a"]
        point["motor_operating_points"][0]["current_limits"] = {"motor_current_a": 3., "esc_current_a": 4.}
        point["margins"] = {"motor_1.motor_current_a": 3. - current, "motor_1.esc_current_a": 4. - current,
                            "duty_fraction": .5, "propeller_rpm": 1000.}
        verified = audit.electrical_trace(point, CONDITION)
        self.assertAlmostEqual(verified["limit_checks"]["esc_current_a"]["headroom_a"], 4. - current)
        self.assertEqual(verified["limit_checks"]["duty_fraction"]["status"], "reconstructed")
        self.assertEqual(verified["other_limits"], "unassessed")
        point["margins"]["motor_1.esc_current_a"] += .1
        with self.assertRaisesRegex(ValueError, "stored_current_limit_margin"):
            audit.electrical_trace(point, CONDITION)
        del point["margins"]["motor_1.esc_current_a"]
        point["margins"]["esc_current_a"] = 4. - current
        self.assertEqual(audit.electrical_trace(point, CONDITION)["limit_checks"]["esc_current_a"]["status"], "unassessed")

    def test_maximum_fallback_binds_selected_native_delivery_without_releasing_demand(self):
        dense, snapshot, mission, raw = fixture()
        state = dense["state"]
        available = deepcopy(state.pop("attempted_power"))
        del available["requested_thrust_n"]
        state.update(available_power=available, insufficient_thrust=True, requested_thrust_n=1.5)
        state["attempts"][0]["requested_thrust_n"] = 1.5
        state["installed_propulsion"].update(power=available, requested_thrust_n=1.5)
        snapshot["requested_thrust_n"] = 1.5
        snapshot["power"]["requested_thrust_n"] = 1.5
        snapshot["installed_propulsion"].update(power=snapshot["power"], requested_thrust_n=1.5)
        result = audit.selected_trim(dense, snapshot, dense["condition"], mission, raw, "stock-direct-v2")
        self.assertEqual(result["power"]["source"], "available_power")
        self.assertEqual(result["power"]["requested_n"], 1.5)
        self.assertEqual(result["power"]["max_saved_n"], 1.5)
        self.assertTrue(result["w3"]["conditional"])
        self.assertFalse(result["electrical_equilibrium_released"])
        state["installed_propulsion"]["electrical_equilibrium_supported"] = True
        with self.assertRaisesRegex(ValueError, "electrical_support_mismatch"):
            audit.selected_trim(dense, snapshot, dense["condition"], mission, raw, "stock-direct-v2")

    def test_false_w3_and_rebound_thrust_are_rejected(self):
        dense, snapshot, mission, raw = fixture(balanced=False)
        unresolved = audit.selected_trim(dense, snapshot, dense["condition"], mission, raw, "stock-direct-v2")
        self.assertEqual(unresolved["w3"]["status"], "held")
        dense["state"]["aero_status"] = "supported"
        with self.assertRaisesRegex(ValueError, "w3_equilibrium_outside_limit"):
            audit.selected_trim(dense, snapshot, dense["condition"], mission, raw, "stock-direct-v2")
        dense, snapshot, mission, raw = fixture()
        dense["state"]["installed_propulsion"]["thrust_point_geometry_m"] = [.41, 0., .07]
        with self.assertRaisesRegex(ValueError, "installed_thrust_point"):
            audit.selected_trim(dense, snapshot, dense["condition"], mission, raw, "stock-direct-v2")

    def test_reopened_owned_attempts_and_selected_snapshot(self):
        dense, snapshot, mission, raw = fixture()
        reader = MemoryReader()
        native = {name: reader.put(data) for name, data in raw.items()}
        intermediate = deepcopy(snapshot)
        profile = {"source_sha256": {name: native[name] for name in audit.PROFILE_SOURCES},
                   "drag_budget": {"profile_drag_n": .3, "trefftz_induced_drag_n": .2, "total_drag_n": .5},
                   "strips": [{"profile_drag_n": .3}]}
        for state in (dense["state"], snapshot, intermediate):
            state["avl"].update(source_sha256={"commands.txt": native["commands.txt"], "totals.txt": native["totals.txt"]},
                                mesh={"lattice_sha256": {"airplane.avl": native["airplane.avl"]}})
        for state in (dense["state"], snapshot):
            state.update(profile=deepcopy(profile), modeled_drag_n=.5, axial_excess_n=.7)
        dense["state"]["attempts"][0]["axial_excess_n"] = .7
        dense["observation_hashes"] = {"full": tree.identity(dense["state"]), "summary": tree.identity(tree.summary(dense["state"]))}
        index = {"blob_index": {}, "configuration": {"id": "stock-direct-v2"}, "mission": mission,
                 "mission_result": {"records": {ROLE: tree.summary(dense)}}, "cases": [
                     {"case_id": ROLE, "category": "launch", "condition": dense["condition"],
                      "mode": "level", "support": "unresolved"},
                     {"case_id": "low-speed.vsm", "category": "vsm", "support": "missing"},
                 ], "evidence_index": {ROLE: {"case": reader.put(dense), "attempts": {
                     "1": {"native": native, "state": reader.put(snapshot),
                           "intermediate_states": [reader.put(intermediate)]},
                     "2": {"native": native},
                     "3": {"native": {name: native[name] for name in ("commands.txt", "airplane.avl")}},
                 }}}}
        reference = {(ROLE, point): (native["commands.txt"], native["airplane.avl"], point != 3)
                     for point in (1, 2, 3)}
        trace = [dict(event="native_finished", method="avl", case_id=ROLE, operating_point=point,
                      returncode=0 if point != 3 else 1, attempt_id=f"avl:{point}:99") for point in (1, 2, 3)]
        direct, diagnostic = audit.audit_roles(tree, reader, index, reference, trace)
        self.assertEqual([point["outcome"] for point in direct["attempts"]],
                         ["state_snapshots", "returned_raw_only", "native_unreturned"])
        self.assertEqual(direct["selected"]["state_sha256"], index["evidence_index"][ROLE]["attempts"]["1"]["state"])
        self.assertAlmostEqual(direct["selected"]["balance"]["axial_excess_n"], .7)
        first, earlier = direct["attempts"][0]["states"]
        self.assertEqual(first["snapshot_kind"], "final")
        self.assertEqual(earlier["snapshot_kind"], "intermediate")
        self.assertIsNone(earlier["balance"]["axial_excess_n"])
        self.assertEqual(diagnostic["reason"], "diagnostic_outside_this_audit")
        self.assertEqual(diagnostic["coverage"], "sealed_metadata_only")
        encoded = audit.stock.public_bytes({"roles": [direct, diagnostic]})
        self.assertNotIn(b"avl:1:99", encoded)

        rebound = deepcopy(snapshot)
        rebound["profile"]["source_sha256"]["strips.txt"] = native["commands.txt"]
        index["evidence_index"][ROLE]["attempts"]["1"]["state"] = reader.put(rebound)
        with self.assertRaisesRegex(ValueError, "snapshot_profile_native_source_mismatch"):
            audit.audit_roles(tree, reader, index, reference, trace)

        index["evidence_index"][ROLE]["attempts"]["1"]["state"] = reader.put(snapshot)
        original = deepcopy(index)
        dense["state"]["profile"]["strips"][0]["source_label"] = "re-sealed mismatched strip record"
        dense["observation_hashes"]["full"] = tree.identity(dense["state"])
        dense["observation_hashes"]["summary"] = tree.identity(tree.summary(dense["state"]))
        index["evidence_index"][ROLE]["case"] = reader.put(dense)
        index["mission_result"]["records"][ROLE] = tree.summary(dense)
        with self.assertRaisesRegex(ValueError, "selected_profile_basis_mismatch"):
            audit.audit_roles(tree, reader, index, reference, trace)

        index = original
        bad = deepcopy(snapshot)
        bad["state_id"] = 2
        index["evidence_index"][ROLE]["attempts"]["1"]["state"] = reader.put(bad)
        with self.assertRaisesRegex(ValueError, "snapshot_native_ordinal_mismatch"):
            audit.audit_roles(tree, reader, index, reference, trace)

    def test_digest_and_file_metadata_are_required_and_no_output_on_hold(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "result.json"
            raw = b'{"valid":true}'
            path.write_bytes(raw)
            inventory = {"result.json": {"stat": tree.signature(path.stat()), "bytes": len(raw), "sha256": tree.digest(raw)}}
            with tree.open_absolute_directory(root) as fd:
                bound = audit.SealedRun(tree, fd, inventory)
                self.assertEqual(bound.read("result.json", tree.digest(raw), limit=100), raw)
                with self.assertRaisesRegex(ValueError, "reopened_payload_mismatch"):
                    bound.read("result.json", "0" * 64, limit=100)
                path.write_bytes(b'{"valid":null}')
                with self.assertRaisesRegex(ValueError, "tree entry changed"):
                    bound.read("result.json", tree.digest(raw), limit=100)
        argv = ["audit_arm.py", "approved.json", "--manifest-sha256", "a" * 64, "--arm", "d1"]
        with (patch.object(audit.sys, "argv", argv), patch.object(audit, "eligible_arm", side_effect=KeyError("/private/secret")),
              patch.object(audit.sys.stdout.buffer, "write") as stdout, patch("sys.stderr") as stderr):
            with self.assertRaises(SystemExit):
                audit.main()
            stdout.assert_not_called()
            self.assertNotIn("/private/secret", str(stderr.write.call_args_list))
