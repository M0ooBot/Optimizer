"""Lightweight public checks of selected inputs and controls, with no native solver imports."""

from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from math import dist
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZIP_STORED, ZipFile

from build import (B06_REV, B06_TREE, B19_SHA256, bundle, canonical, digest, edit_workbook, generate,
                   inventory, load_parents, make_request, section_point, washout_bundle, workbook_changes)
from preflight import REFERENCE_SCHEMA, REVISION, verify_inputs
from tools.fw_m8.mass import FILES, _workbook, reconstruct_model


def signed_margins(pitch, magnitude, left, right):
    """Check a signed differential command with the M7 right-positive mixer."""
    results = {}
    for sign, d in (("minus", -magnitude), ("plus", magnitude)):
        stops = {"left": left, "right": right}
        position = {"left": pitch - d, "right": pitch + d}
        margins = {side: min(position[side] - low, high - position[side])
                   for side, (low, high) in stops.items()}
        limiting = min(margins, key=margins.get)
        results[sign] = (margins[limiting], limiting)
    return results


class VariantTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parents = load_parents(None)
        cls.base = {name: reconstruct_model(parent.geometry, parent.workbook, parent.catalog)
                    for name, parent in cls.parents.items()}
        cls.selection = inventory()
        cls.recipes = {recipe["id"]: recipe for recipe in cls.selection["challenges"]}
        cls.historical = washout_bundle(None)

    def build(self, name):
        recipe = self.recipes[name]
        parent = self.parents[recipe["parent"]]
        geometry, workbook = generate(recipe, parent, self.historical)
        model = reconstruct_model(geometry, workbook, parent.catalog)
        return parent, geometry, workbook, model, self.base[parent.revision]

    def test_fixed_selection_and_source_pins(self):
        self.assertEqual(len(self.selection["challenges"]), len(self.recipes))
        self.assertEqual(len(self.recipes), 16)
        self.assertEqual(self.selection["full_missions"],
                         ["b19-centre-heavy", "b19-centre-taper", "b06-hinge"])
        self.assertEqual(len(B06_REV), 40)
        for recipe in self.recipes.values():
            with self.subTest(recipe=recipe["id"]):
                if recipe.get("reject"):
                    self.assertEqual(recipe["states"], [])
                else:
                    self.assertEqual(len(set(recipe["states"])), len(recipe["states"]))
                    self.assertGreaterEqual(len(recipe["states"]), 2)

    def test_all_variants_bind_exact_sources(self):
        fingerprints = set()
        for name, recipe in self.recipes.items():
            with self.subTest(name=name):
                parent, geometry, workbook, model, base = self.build(name)
                manifest = json.loads(geometry["candidate.json"])
                self.assertEqual(manifest["m8_public_derivation"]["recipe"], recipe)
                self.assertEqual(model.revision, name)
                self.assertEqual(model.bindings["catalog"], base.bindings["catalog"])
                self.assertEqual(model.bindings["workbook"], digest(workbook))
                self.assertNotIn(model.bindings["candidate_manifest"], fingerprints)
                fingerprints.add(model.bindings["candidate_manifest"])
                for file_name in FILES[1:]:
                    self.assertEqual(digest(geometry[file_name]), manifest[file_name.replace(".json", "_sha256")])
                conv = self.historical if recipe.get("historical") else bundle(parent)
                for name, sha in manifest["converter_files_sha256"].items():
                    self.assertEqual(geometry[name], conv[name])
                    self.assertEqual(digest(geometry[name]), sha)

    def test_source_reproduction_exact(self):
        for name in ("b19-inclined-thrust", "b06-hinge", "b06-washout-replay"):
            recipe = self.recipes[name]
            parent = self.parents[recipe["parent"]]
            self.assertEqual(generate(recipe, parent, self.historical), generate(recipe, parent, self.historical))

    def test_centre_loading_and_battery_changes_recompute_mass_inertia(self):
        for name, direction in (("b19-centre-heavy", 1), ("b06-centre-light", -1)):
            parent, geometry, _, model, old = self.build(name)
            before, after = [x.evaluate("pack_forward", "expected") for x in (old, model)]
            self.assertEqual(parent.geometry["sections.json"], geometry["sections.json"])
            self.assertGreater(direction * (after["mass_kg"] - before["mass_kg"]), 0)
            self.assertNotEqual(before["cg_xyz_m"], after["cg_xyz_m"])
            self.assertNotEqual(before["inertia_kg_m2"], after["inertia_kg_m2"])
        for name, placement, direction in (("b19-forward-cg", "pack_forward", -1), ("b06-aft-cg", "pack_aft", 1)):
            _, _, _, model, old = self.build(name)
            before, after = [x.evaluate(placement, "expected") for x in (old, model)]
            self.assertEqual(model.placements[placement]["battery"][0], self.recipes[name]["x_m"])
            self.assertAlmostEqual(before["mass_kg"], after["mass_kg"])
            self.assertGreater(direction * (after["cg_xyz_m"][0] - before["cg_xyz_m"][0]), 0)
            self.assertNotEqual(before["inertia_kg_m2"], after["inertia_kg_m2"])

    def test_same_size_taper_fin_and_hinge_changes_recompute_region_mass(self):
        for name, region, direction in (
            ("b19-centre-taper", "centre_section", -1), ("b06-centre-taper", "centre_section", 1),
            ("b19-fin-chord", "fin", 1), ("b06-fin-chord", "fin", -1),
            ("b06-hinge", "elevon", 1), ("b19-hinge", "elevon", -1),
        ):
            with self.subTest(name=name):
                parent, geometry, workbook, model, old = self.build(name)
                manifest = json.loads(geometry["candidate.json"])
                first, second = [json.loads(raw) for raw in (parent.geometry["sections.json"], geometry["sections.json"])]
                self.assertEqual({key: [s for s, _ in rows] for key, rows in first.items()},
                                 {key: [s for s, _ in rows] for key, rows in second.items()})
                self.assertNotEqual(digest(geometry["sections.json"]), digest(parent.geometry["sections.json"]))
                self.assertNotEqual(model.shapes[region].quantity, old.shapes[region].quantity)
                if region != "elevon":
                    self.assertGreater(direction * (model.shapes[region].quantity - old.shapes[region].quantity), 0)
                self.assertEqual(model.shapes["wing_spar"], old.shapes["wing_spar"])
                self.assertEqual(workbook, parent.workbook)
                if region == "fin":
                    self.assertEqual(first[manifest["wing_key"]], second[manifest["wing_key"]])
                    name_fin = manifest["tip_fin"]["sections_key"]
                    self.assertEqual(first[name_fin][0], second[name_fin][0])
                if region == "centre_section":
                    self.assertEqual(first[manifest["tip_fin"]["sections_key"]], second[manifest["tip_fin"]["sections_key"]])
                if region == "elevon":
                    main = dict(second[manifest["wing_key"]])
                    right = manifest["elevons"]["elevon_right"]
                    for where, fraction, endpoint in zip(right["guide_interval_mm"], self.recipes[name]["fractions"],
                                                         ("hinge_start_mm", "hinge_end_mm"), strict=True):
                        self.assertLess(dist(section_point(main[where], fraction), right[endpoint]), 1e-8)

    def test_same_count_stale_sections_and_stale_workbook_are_detected(self):
        parent, geometry, workbook, _, _ = self.build("b19-centre-taper")
        geometry["sections.json"] = parent.geometry["sections.json"]
        with self.assertRaisesRegex(ValueError, "stale sections"):
            reconstruct_model(geometry, workbook, parent.catalog)
        parent, geometry, _, _, _ = self.build("b06-forward-pusher")
        with self.assertRaisesRegex(ValueError, "stale workbook"):
            reconstruct_model(geometry, parent.workbook, parent.catalog)

    def test_installed_stations_follow_recipe(self):
        for name in ("b19-inclined-thrust", "b06-forward-pusher", "b19-lateral-pusher"):
            with self.subTest(name=name):
                _, _, _, model, old = self.build(name)
                motor, prop = model.parts["motor"], model.parts["prop"]
                point = tuple(motor[f"thrust_point_{axis}"] for axis in "xyz")
                station = tuple(motor[f"station_{axis}"] for axis in "xyz")
                axis = tuple(motor[f"thrust_axis_{axis}"] for axis in "xyz")
                self.assertEqual(point, tuple(prop[f"station_{axis}"] for axis in "xyz"))
                self.assertAlmostEqual(dist(point, station), 0.0323)
                self.assertAlmostEqual(sum(x*x for x in axis), 1)
                self.assertLess(dist(tuple(p + 0.0323*d for p, d in zip(point, axis, strict=True)), station), 1e-10)
                if name == "b19-inclined-thrust":
                    self.assertEqual(point[1], 0)
                    self.assertGreater(axis[2], 0)
                else:
                    field = f"station_{self.recipes[name]['axis']}"
                    self.assertAlmostEqual(motor[field] - old.parts["motor"][field], self.recipes[name]["delta_m"])

    def test_asymmetric_control_detects_swaps_and_erroneous_mirroring(self):
        control = self.selection["asymmetric_control"]
        _, geometry, workbook, _, _ = self.build(control["fixture"])
        g = json.loads(geometry["controls.json"])
        limits = [tuple(g[f"elevon_{side}"][f"{key}_deg"] for key in ("min", "max")) for side in ("left", "right")]
        workbook_limits = {row["control_id"]: (row["min_deflection"], row["max_deflection"])
                           for row in _workbook(workbook)["Parts"][1] if row.get("control_id")}
        self.assertEqual(limits, [workbook_limits["elevon_left"], workbook_limits["elevon_right"]])
        want = {sign: (margin, control["expected_limiting_side"][sign])
                for sign, margin in control["expected_remaining_deg"].items()}
        inputs = control["pitch_deg"], control["requested_differential_magnitude_deg"]
        self.assertEqual(signed_margins(*inputs, *limits), want)
        self.assertNotEqual(signed_margins(*inputs, *reversed(limits)), want)
        self.assertNotEqual(signed_margins(*inputs, limits[0], limits[0]), want)


    def test_edited_workbook_is_byte_identical_under_different_clocks(self):
        parent = self.parents["b19"]
        tab, edits = workbook_changes(parent, self.recipes["b19-centre-heavy"])
        with patch("zipfile.time.time", return_value=1609459200):
            first = edit_workbook(parent.workbook, tab, edits)
        with patch("zipfile.time.time", return_value=1672531200):
            second = edit_workbook(parent.workbook, tab, edits)
        self.assertEqual(first, second)
        with ZipFile(BytesIO(first)) as book:
            self.assertEqual(book.namelist(), sorted(book.namelist()))
            self.assertTrue(all(row.date_time == (1980, 1, 1, 0, 0, 0) and row.compress_type == ZIP_STORED
                                and row.create_system == 3 and row.external_attr == 0o100644 << 16
                                for row in book.infolist()))


class PreflightTrustTests(TestCase):
    def test_input_manifest_request_and_file_mutations_fail_before_intake(self):
        recipe = {"id": "b19-example", "parent": "b19"}
        registration = {"schema": "test", "challenges": [recipe]}
        revision = recipe["id"]
        with TemporaryDirectory() as tmp:
            destination = Path(tmp)
            root = destination / revision
            design = root / "designs" / "flying-wing-1"
            geometry = design / "geometry" / revision
            geometry.mkdir(parents=True)
            catalog = root / "catalog"
            catalog.mkdir()
            catalog_file = catalog / "x.json"
            catalog_file.write_bytes(b"catalog")
            files = {k: k.encode() for k in FILES}
            files["candidate.json"] = b'{"converter_files_sha256":{}}'
            request = root / "preview-request.json"
            request.write_bytes(canonical(make_request(revision)))
            (design / "workbook.xlsx").write_bytes(b"workbook")
            (design / "intent.yaml").write_bytes(b"intent")
            for name, raw in files.items():
                (geometry / name).write_bytes(raw)
            binding = {name.replace(".json", "_sha256"): digest(raw) for name, raw in files.items()}
            binding |= dict(workbook_sha256=digest(b"workbook"), intent_sha256=digest(b"intent"),
                            request_sha256=digest(request.read_bytes()))
            record = destination / "bindings.json"
            metadata = dict(schema="test", inventory_sha256=digest(canonical(registration)),
                            b06_parent_geometry_tree=B06_TREE, b19_parent_archive_sha256=B19_SHA256,
                            catalog_members={"b19": {"x.json": digest(b"catalog")}}, bindings={revision: binding})
            reference = {k: deepcopy(v) for k, v in metadata.items() if k != "bindings"}
            reference.update(schema=REFERENCE_SCHEMA, subject_commit=REVISION,
                             records={revision: {"input_bindings": deepcopy(binding)}})
            record.write_bytes(canonical(metadata))
            self.assertEqual(verify_inputs(destination, registration, reference), [root])

            for file in (request, geometry / "sections.json", catalog_file):
                with self.subTest(file=file.name):
                    original = file.read_bytes()
                    file.write_bytes(b"changed")
                    with self.assertRaisesRegex(ValueError, "input digest differs"):
                        verify_inputs(destination, registration, reference)
                    file.write_bytes(original)

            changed = deepcopy(metadata)
            changed["inventory_sha256"] = "f"*64
            record.write_bytes(canonical(changed))
            with self.assertRaisesRegex(ValueError, "generated registration hash differs"):
                verify_inputs(destination, registration, reference)

            edited_request = make_request(revision)
            edited_request["arguments"]["preview"] = False
            request.write_bytes(canonical(edited_request))
            changed = deepcopy(metadata)
            changed["bindings"][revision]["request_sha256"] = digest(request.read_bytes())
            record.write_bytes(canonical(changed))
            with self.assertRaisesRegex(ValueError, "trusted input bindings differ"):
                verify_inputs(destination, registration, reference)

            # Changing both manifests still cannot change the registered request fields.
            edited_reference = deepcopy(reference)
            edited_reference["records"][revision]["input_bindings"] = changed["bindings"][revision]
            with self.assertRaisesRegex(ValueError, "exact registered request differs"):
                verify_inputs(destination, registration, edited_reference)
