"""Fault controls based on pinned public B06 records and disposable copies."""

from copy import deepcopy
import json
from unittest import TestCase

from setup_check import check_arm, check_browser, check_editable_definition, check_setup, load_public


class SetupTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arms, cls.parameters, cls.rebind, cls.browser = load_public()
        cls.audit = cls.rebind["source_geometry_audit"]

    def test_historical_pair_and_coordinate_capture_limit(self):
        summary = check_setup(self.arms, self.parameters, self.rebind, self.browser)
        self.assertEqual(summary["mass_placement_checks"]["b06m7"]["unique_level_placements"], 57)
        self.assertTrue(summary["historical_parent_ui_coordinate_assertion_passed"])
        self.assertFalse(summary["historical_parent_ui_station_strings_captured"])
        self.assertEqual(summary["installation"]["interference"]["motor"], "possible_overlap")
        self.assertEqual(summary["installation"]["W9"], "open")

    def test_parallel_installation_copies_cannot_mask_bad_station_or_interference(self):
        source, request, original = self.arms[1]
        for component, key, value, error in (
            ("motor", "station_xyz_m", [0.401, 0, 0.016], "motor station"),
            ("motor", "thrust_point_xyz_m", [0.3687, 0, 0.016], "thrust point"),
            ("propeller_disc", "station_xyz_m", [0.3687, 0, 0.016], "prop station"),
            ("interference", "disc", "possible_overlap", "disc interference"),
            ("cutout", "required_disc_clearance_mm", 0, "uncut installation contract"),
        ):
            with self.subTest(component=component, key=key):
                result, record = deepcopy(original), deepcopy(self.rebind["variant"])
                for copy in (result["mission"]["installation"], result["geometry"]["installation"],
                             record["uncut_installation"]):
                    copy[component][key] = value
                with self.assertRaisesRegex(ValueError, error):
                    check_arm(source, request, result, record, self.audit)

    def test_common_relabeling_cannot_change_the_geometry_frame(self):
        source, request, original = self.arms[0]
        result, record, browser = deepcopy(original), deepcopy(self.rebind["parent"]), deepcopy(self.browser)
        wrong_frame = "geometry: x forward, y right, z up"
        for copy in (result["mission"]["installation"], result["geometry"]["installation"],
                     record["uncut_installation"], browser["installation"]):
            copy["frame"] = wrong_frame
        result["mission"]["reference"]["coordinates"] = record["reference"]["coordinates"] = wrong_frame
        rebind = {**self.rebind, "parent": record}
        arms = [(source, request, result), self.arms[1]]
        with self.assertRaisesRegex(ValueError, "declared geometry frame"):
            check_setup(arms, self.parameters, rebind, browser)

    def test_inputs_are_bound_to_bytes_and_duplicate_bindings(self):
        source, request, original = self.arms[0]
        for key in ("workbook.xlsx", "catalog", "intent.yaml", "candidate.json"):
            with self.subTest(key=key):
                result = deepcopy(original)
                result["bindings"]["input_hashes"][key] = "0" * 64
                with self.assertRaisesRegex(ValueError, f"saved bindings input digest differs for {key}"):
                    check_arm(source, request, result, self.rebind["parent"], self.audit)
                result["input_hashes"][key] = "0" * 64
                with self.assertRaisesRegex(ValueError, f"saved input digest differs for {key}"):
                    check_arm(source, request, result, self.rebind["parent"], self.audit)

    def test_plan_fingerprint_requires_a_sha256_digest(self):
        source, request, original = self.arms[1]
        for value in (None, "0" * 63, "g" * 64):
            with self.subTest(value=value):
                result = {**original, "plan_fingerprint": value}
                with self.assertRaisesRegex(ValueError, "saved plan fingerprint"):
                    check_arm(source, request, result, self.rebind["variant"], self.audit)

    def test_closed_w9_and_lost_warning_fail_separately(self):
        source, request, original = self.arms[0]
        result, record = deepcopy(original), deepcopy(self.rebind["parent"])
        for copy in (result["mission"]["installation"], result["geometry"]["installation"],
                     record["uncut_installation"]):
            copy["W9"] = "closed"
        with self.assertRaisesRegex(ValueError, "uncut installation contract"):
            check_arm(source, request, result, record, self.audit)
        result = deepcopy(original)
        result["warnings"] = [row for row in result["warnings"] if row["id"] != "final_cad_clearance_pending"]
        with self.assertRaisesRegex(ValueError, "saved W9 warnings"):
            check_arm(source, request, result, self.rebind["parent"], self.audit)

    def test_edit_rejects_stale_parent_sections_and_mass_state(self):
        source, request, original = self.arms[1]
        parent = self.arms[0][2]
        result = deepcopy(original)
        result["input_hashes"]["sections.json"] = parent["input_hashes"]["sections.json"]
        with self.assertRaisesRegex(ValueError, r"saved input digest differs for sections[.]json"):
            check_arm(source, request, result, self.rebind["variant"], self.audit)
        result = deepcopy(original)
        edit_row = next(row for row in result["mission"]["primary"]["placements"] if row["id"] == "grid-0")
        edit_row["inertia_kg_m2"] = next(row["inertia_kg_m2"] for row in parent["mission"]["primary"]["placements"]
                                         if row["id"] == "grid-0")
        with self.assertRaisesRegex(ValueError, "grid-0 inertia"):
            check_arm(source, request, result, self.rebind["variant"], self.audit)

    def test_a_second_independent_source_edit_fails(self):
        edited_definition = json.loads(self.arms[1][0].geometry["definition.json"])
        edited_definition["wing"]["sweep_mm"] += 1
        with self.assertRaisesRegex(ValueError, "beyond the prescribed washout"):
            check_editable_definition(self.parameters, edited_definition, 3.5)

    def test_targeted_recheck_cannot_substitute_for_washout_or_parent_selection(self):
        source, request, original = self.arms[1]
        child = self.browser["views"]["child-powered"]
        result = deepcopy(original)
        result["run_id"], result["parent_run_id"] = child["run_id"], child["parent_run_id"]
        with self.assertRaisesRegex(ValueError, "targeted recheck substituted"):
            check_arm(source, request, result, self.rebind["variant"], self.audit)
        browser = deepcopy(self.browser)
        browser["views"]["parent-powered"] = child
        with self.assertRaisesRegex(ValueError, "Plane UI selection"):
            check_browser(browser, self.arms[0][2])
