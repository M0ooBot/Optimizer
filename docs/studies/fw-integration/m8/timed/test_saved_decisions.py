"""In-memory synthetic controls for the exact saved decision replay."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from saved_decisions import audit_pairs, check_roll, check_w3


class ControlCases(unittest.TestCase):
    def test_w3_checks_exact_band_and_parent_support(self):
        limits = {"elevon_throw": 20.0, "trim_throw_max": 1 / 3, "pitch_trim_band": 2.0}
        throw = limits["elevon_throw"] * limits["trim_throw_max"]
        record = {"phase": "launch", "mode": "off", "condition": {"mass_case": "expected"},
                  "w4_nominal": True, "state": {"status": "unresolved", "elevator_deg": 2.0},
                  "checks": {"W3": {"assessment": "pass", "conditional": True, "evidence_resolved": True, "units": "deg",
                                    "deflection_deg": 2.0, "margin": throw-4, "expected_margin": throw-2,
                                    "worst_margin": throw-4, "best_margin": throw, "model_band_deg": 2.0,
                                    "required_range_deg": [-throw, throw]}}}
        report = {"W3": {"assessment": "unresolved", "cases": {"case": "unresolved"}, "governing_case": "case"}}
        self.assertEqual(check_w3({"case": record}, limits, report)["assessment"], "unresolved")
        record["checks"]["W3"]["conditional"] = False
        with self.assertRaisesRegex(ValueError, "threshold or qualification"):
            check_w3({"case": record}, limits, report)

    def test_48_measured_settings_can_lack_qualified_parents(self):
        values = simulated_signed_grid()
        _, roll = check_roll(*values)
        self.assertEqual(roll["direct_settings"], 48)
        self.assertEqual(roll["without_parent_authority"], 12)
        self.assertEqual(roll["assessment"], "unresolved")

    def test_signed_probe_cannot_promote_unresolved_parent(self):
        records, *other = simulated_signed_grid()
        key = "launch.8.level.roll.minus.low"
        records[key]["state"].update(parent_supported=True, assessment="pass")
        with self.assertRaisesRegex(ValueError, "improper terminal roll or parent authority"):
            check_roll(records, *other)

    def test_saved_parent_hash_matches_the_actual_parent(self):
        records, *other = simulated_signed_grid()
        records["launch.10.level.roll.plus.high"]["state"]["parent_state_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "signed probe source observation"):
            check_roll(records, *other)

    def test_same_incorrect_margin_in_both_arms_rejects_independently(self):
        source = simulated_signed_grid()
        for _ in range(2):
            records, *other = deepcopy(source)
            key = "launch.10.steady.roll.plus.nominal"
            records[key]["state"]["travel_margin_deg"] += 0.2
            with self.assertRaisesRegex(ValueError, "signed probe/authority closure"):
                check_roll(records, *other)

    def test_mixing_cannot_promote_conditional_control_travel(self):
        records, cases, roles, report, quantities, stops = simulated_signed_grid()
        mix = report["requirements"]["W4"]["mixing"]["launch.8.off"]
        mix["conditional"] = False
        with self.assertRaisesRegex(ValueError, "mixing was promoted"):
            check_roll(records, cases, roles, report, quantities, stops)
        mix["conditional"] = True
        mix["surfaces"][0]["margins_deg"][2] += 2
        with self.assertRaisesRegex(ValueError, "best signed margin"):
            check_roll(records, cases, roles, report, quantities, stops)

    def test_duplicate_w5_tie_is_not_extra_evidence(self):
        records, cases, roles, report, quantities, stops = simulated_signed_grid()
        ties = report["requirements"]["W5"]["signed_governors"][0]["ties"]
        ties.append(ties[0])
        with self.assertRaisesRegex(ValueError, "directional coverage, ties or authority"):
            check_roll(records, cases, roles, report, quantities, stops)

    def test_pair_distinguishes_warning_payload_and_disposition(self):
        rounds = ("cold", "warm-1", "warm-2", "warm-3")
        summary = {"W3": {"assessment": "unresolved", "governor": "trim"}, "W4": {"assessment": "unresolved", "governor": "trim"},
                   "W5": {"assessment": "unresolved", "governor": "roll"}, "diagnostics": {"vsm_supported": 4}, "diagnostic_warning_basis": {},
                   "warnings": {"W3-unresolved": {"requirement": "W3", "severity": "warning",
                                                   "source_ids": ["trim"], "reason_signature": "one"}}}
        arms = {f"b19-{rnd}-{arm}": deepcopy(summary) for rnd in rounds for arm in "dr"}
        arms["b19-cold-r"]["warnings"]["W3-unresolved"]["reason_signature"] = "two"
        self.assertEqual(audit_pairs(arms)["cold"]["changed_saved_warning_reason_ids"], ["W3-unresolved"])
        arms["b19-cold-r"]["warnings"]["W3-unresolved"]["source_ids"] = ["other"]
        with self.assertRaisesRegex(ValueError, "paired warning decision or source changed"):
            audit_pairs(arms)


def simulated_signed_grid():
    records, cases, roles, mixing, local = {}, {}, {}, {}, {}
    groups = {}
    quant = {"pitch_trim_throw": {"pitch_trim_band": 2.0}, "helix_angle": {"wingtip_helix_min": 0.07}}
    stops = {"left": [-20, 20], "right": [-20, 20]}
    nominal, missing = set(), set()
    for speed in (8, 10):
        for mode in ("full", "level", "off", "steady"):
            parent = f"launch.{speed}.{mode}"
            supported = mode != "level"
            status = "supported" if supported else "unresolved"
            parent_state = {"status": status, "elevator_deg": 1.0, "lift_n": 10.0, "aero_status": "supported",
                            "alpha_deg": 2.0, "state_id": 1}
            is_nominal = mode in {"level", "off"}
            records[parent] = {"state": parent_state, "w4_nominal": is_nominal, "phase": "launch", "primary": True,
                               "condition": {"day": "warm"}, "observation_hashes": {"full": "a" * 64}}
            local[parent] = 17.0
            if is_nominal:
                nominal.add(parent)
                if not supported:
                    missing.add(parent)
                surfaces = []
                for surface in stops:
                    for sign in (-1, 1):
                        roll = 17.0 * sign * (1 if surface == "right" else -1)
                        delta = roll + 1.0
                        margin = 20.0 - abs(delta)
                        surfaces.append({"surface": f"elevon_{surface}", "roll_direction": sign,
                                         "roll_command_deg": roll, "deflection_deg": delta,
                                         "travel_deg": {"min": -20, "max": 20}, "deflection_band_deg": [delta-2, delta+2],
                                         "margins_deg": [margin, margin-2, margin+2]})
                mixing[parent] = {"surfaces": surfaces, "full_roll_deg": 17.0, "assessment": "pass", "conditional": True,
                                  "evidence_resolved": True, "units": "deg", "expected_margin": 2.0, "worst_margin": 0.0,
                                  "best_margin": 3.0, "margin": 0.0}
            for sign, direction in ((-1, "minus"), (1, "plus")):
                active, inactive = groups.setdefault((speed, sign), ([], []))
                for edge, offset in (("high", 2), ("low", -2), ("nominal", 0)):
                    key = f"{parent}.roll.{direction}.{edge}"
                    pitch = parent_state["elevator_deg"] + offset
                    roles[key] = SimpleNamespace(phase="roll", parent_id=parent, sign=sign, pitch_offset_deg=offset,
                                                 speed_m_s=speed)
                    cases[key] = {"support": "direct", "source_ids": ["returned-process"]}
                    obs = {"state_id": 1, "status": status, "alpha_deg": 2.0, "elevator_deg": 1.0}

                    def probe(command, coefficient):
                        totals = {"pb/2V": .07*sign, "pitch": pitch, "roll": command, "Cltot": coefficient}
                        return {"loads": {"totals": {"coefficients": totals}}, "lift_n": 10.0}

                    state = {"status": "supported", "parent_supported": supported,
                             "assessment": "pass" if supported else "unresolved", "authority_basis": "direct aerodynamic diagnostic",
                             "parent_state_sha256": "a" * 64, "parent_observation": obs, "sign": sign, "helix": .07*sign,
                             "band_offset_deg": offset, "diagnostic_common_roll_deg": 17.0, "parent_lift_n": 10.0,
                             "pitch_deg": pitch, "required_roll_deg": 5.0, "available_roll_range_deg": [-17, 17],
                             "travel_margin_deg": 12.0, "roll_residual": 0.0,
                             "attempts": [probe(0.0, -.01*sign), probe(5.0, 0.0)]}
                    records[key] = {"state": state, "parent": parent, "edge": edge, "sign": sign, "execution": "dispatched",
                                    "w4_nominal": False, "phase": "roll", "primary": True}
                    if supported:
                        active.append({"case_id": key, "parent": parent, "pitch_setting": edge, "margin_deg": 12.0,
                                       "assessment": "pass"})
                    else:
                        inactive.append(key)
    governors = [{"speed_m_s": speed, "sign": sign, "governing": active[0], "ties": active, "coverage": "partial",
                  "unavailable_case_ids": inactive} for (speed, sign), (active, inactive) in groups.items()]
    global_key = min(row["governing"]["case_id"] for row in governors)
    report = {"requirements": {
        "W4": {"assessment": "unresolved", "common_roll_deg": None, "diagnostic_roll_deg": 17.0,
               "scope": "direct aerodynamic diagnostic", "governing_case": next(iter(local)), "local_travel_deg": local,
               "missing_cases": list(missing), "blocked_days": ["warm"],
               "stall_ineligible_cases": {key: {"status": "unresolved"} for key in nominal}, "mixing": mixing},
        "W5": {"assessment": "unresolved", "primary_matrix_assessment": "unresolved", "tested_settings": 48,
               "requested_settings": 48, "governing_direct_setting": [global_key, 12.0], "signed_governors": governors},
    }}
    return records, cases, roles, report, quant, stops


if __name__ == "__main__":
    unittest.main()
