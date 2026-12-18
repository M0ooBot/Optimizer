"""Synthetic readback controls. No installed UI, browser or solver is opened."""

from base64 import b64encode
from copy import deepcopy
from hashlib import sha1
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import ui_readback as ui


RUN = "fw_routine-" + "a" * 32
HASH = "b" * 64


def case_roster(wing):
    return ([{"case_id": f"warm-expected.grid.{i}.off", "category": "grid"} for i in range(ui.WINGS[wing])]
            + [{"case_id": f"cruise.role.{i}", "category": "cruise"} for i in range(24)]
            + [{"case_id": ui.VSM, "category": "vsm", "support": "unresolved"}])


def progress_fixture(wing):
    cases = case_roster(wing)
    source_ids = [row["case_id"] for row in cases if row["category"] in {"grid", "cruise"}]
    events = [
        {"event": "submitted"},
        {"event": "observation", "milestone": "low_speed", "source_ids": [ui.VSM]},
        {"event": "observation", "milestone": "provisional_cg", "observation_id": "provisional",
         "provisional": True, "source_ids": source_ids[:2]},
        {"event": "retraction", "observation_id": "provisional", "replacement_id": "complete",
         "reason": "Remaining planned roles are now accounted for"},
        {"event": "observation", "milestone": "complete_cg", "observation_id": "complete",
         "provisional": False, "source_ids": source_ids},
        {"event": "committed", "run_id": RUN, "status": "completed"},
    ]
    wire = [{"at_ns": 100 + i, "message": ui.encode(row | {"sequence": i}).decode()}
            for i, row in enumerate(events, 1)]
    return {"revision": wing, "run_id": RUN, "cases": cases}, wire


class InputControls(unittest.TestCase):
    def test_two_wings_retain_distinct_complete_grid_rosters(self):
        for wing in ("b06", "b19"):
            result = ui.progress_evidence(*progress_fixture(wing))
            self.assertEqual(result["grid"], ui.WINGS[wing])
            self.assertEqual(result["cruise"], 24)
            self.assertEqual(result["low_speed_source_support"], "unresolved")

    def test_retraction_must_bind_its_actual_replacement(self):
        saved, wire = progress_fixture("b06")
        event = ui.decode(wire[3]["message"])
        event["replacement_id"] = "different"
        wire[3]["message"] = ui.encode(event).decode()
        with self.assertRaisesRegex(ui.CheckError, "CG replacement"):
            ui.progress_evidence(saved, wire)

    def test_duplicate_or_foreign_complete_sources_fail(self):
        saved, wire = progress_fixture("b19")
        original = ui.decode(wire[4]["message"])
        for case in ("foreign.role", original["source_ids"][1]):
            event = deepcopy(original)
            event["source_ids"][0] = case
            wire[4]["message"] = ui.encode(event).decode()
            with self.assertRaisesRegex(ui.CheckError, "source coverage"):
                ui.progress_evidence(saved, wire)

    def test_foreign_terminal_run_fails(self):
        saved, wire = progress_fixture("b19")
        event = ui.decode(wire[-1]["message"])
        event["run_id"] = "fw_routine-" + "f" * 32
        wire[-1]["message"] = ui.encode(event).decode()
        with self.assertRaisesRegex(ui.CheckError, "commit does not close"):
            ui.progress_evidence(saved, wire)

    def test_registered_signed_role_and_governor_ids_are_preserved(self):
        records = {}
        for role in ui.SEEDS:
            records[role] = {"phase": "launch", "mode": "level", "condition": {"speed_m_s": 8}}
        for role in ui.SIGNED:
            records[role] = {"phase": "roll", "edge": "high", "condition": {"speed_m_s": 8},
                             "sign": -1 if ".minus." in role else 1}
        records[ui.CRUISE] = {}
        saved = {"mission_result": {"records": records, "report": {
            "requirements": {"W5": {"governing_direct_setting": [ui.SIGNED[0], -1.2],
                                    "signed_governors": [{"speed_m_s": 8, "sign": 1,
                                                          "governing": {"case_id": ui.SIGNED[-1]}}]}},
            "cruise_stability": {"W6": {"governing": {"case_id": ui.CRUISE}}, "W12": {"governing": None}},
        }}}
        selected, governors = ui.tool_slots(saved)
        self.assertEqual(selected, list(ui.SEEDS + ui.SIGNED + (ui.CRUISE,)))
        self.assertEqual(governors["W5.direct"], ui.SIGNED[0])
        self.assertEqual(governors["W5.8.1"], ui.SIGNED[-1])
        records[ui.SIGNED[-1]]["sign"] = -1
        with self.assertRaisesRegex(ui.CheckError, "signed detail differs"):
            ui.tool_slots(saved)

    def test_installation_checks_positions_and_unresolved_w9(self):
        installation = {
            "model": "uncut", "W9": "open", "motor": {"station_xyz_m": [0.4, 0, 0.02],
                                                        "thrust_point_xyz_m": [0.45, 0, 0.02]},
            "propeller_disc": {"station_xyz_m": [0.45, 0, 0.02], "diameter_mm": 254},
            "cutout": {"required_disc_clearance_mm": 15, "state": "unresolved"},
            "interference": {"motor": "overlap", "disc": "verification pending"},
        }
        self.assertEqual(ui.installation_evidence({"geometry": {"installation": installation}},
                                                  {"geometry": {"installation": installation}})["diameter_mm"], 254)
        bad = deepcopy(installation)
        bad["propeller_disc"]["station_xyz_m"][1] = 0.02
        with self.assertRaisesRegex(ui.CheckError, "installation differs"):
            ui.installation_evidence({"geometry": {"installation": bad}}, {"geometry": {"installation": installation}})
        with self.assertRaisesRegex(ui.CheckError, "motor, disc or cutout"):
            ui.installation_evidence({"geometry": {"installation": bad}}, {"geometry": {"installation": bad}})


class SavedReadControls(unittest.TestCase):
    def test_read_only_scope_rejects_compute_foreign_run_and_unbounded_read(self):
        for name, params in (("screen_design", {}), ("investigate", {}),
                             ("get_operating_point", {"run_id": "another"}),
                             ("get_operating_point", {"case_id": "../foreign"}),
                             ("list_results", {"limit": 99999})):
            with self.subTest(name=name), self.assertRaises(ui.CheckError):
                ui.request_args(name, params)

    def test_process_guard_blocks_solver_and_host_font_probe(self):
        with self.assertRaisesRegex(ui.CheckError, "process launch"):
            ui.no_spawn("subprocess.Popen", ("avl", ["avl"], None, None))
        with self.assertRaisesRegex(FileNotFoundError, "font lookup disabled"):
            ui.no_spawn("subprocess.Popen", ("fc-list", ["fc-list", "--help"], None, None))


    def test_adapter_uses_fixed_run_and_exact_reader(self):
        calls = []

        def read(*args, **params):
            calls.append((args, params))
            return {"ok": True}

        self.assertEqual(ui.adapter_action({"read": read}, Path("design"), RUN, "get_operating_point",
                                           {"case_id": ui.CRUISE}), {"ok": True})
        self.assertEqual(calls, [((Path("design"), RUN, "get_operating_point"), {"case_id": ui.CRUISE})])

    def test_pagination_rejects_stale_or_incomplete_pages(self):
        frames = [
            {"run_id": RUN, "case_id": "role", "evidence_id": "role:native-strips",
             "rows": [{"id": 1}], "first_row": 0, "total_rows": 2, "next_cursor": "more"},
            {"run_id": RUN, "case_id": "role", "evidence_id": "role:native-strips",
             "rows": [{"id": 2}], "first_row": 1, "total_rows": 2, "next_cursor": None},
        ]
        def read(_, **args):
            return frames[bool(args.get("cursor"))]

        self.assertEqual(ui.paginate(read, "get_spanwise_data", RUN, "rows", case_id="role",
                                     evidence_id="role:native-strips")[1], [{"id": 1}, {"id": 2}])
        frames[1]["first_row"] = 0
        with self.assertRaisesRegex(ui.CheckError, "out of order"):
            ui.paginate(read, "get_spanwise_data", RUN, "rows", case_id="role", evidence_id="role:native-strips")

        original = frames[1] | {"first_row": 1}
        for changes in ({"run": {"run_id": RUN}}, {"run_id": "foreign", "run": {"run_id": RUN}},
                        {"run_id": RUN, "evidence_id": "foreign"}, {"run_id": RUN, "case_id": "foreign"}):
            with self.subTest(changes=changes):
                frames[1] = {key: value for key, value in original.items() if key != "run_id"} | changes
                with self.assertRaisesRegex(ui.CheckError, "changed run, case or evidence"):
                    ui.paginate(read, "get_spanwise_data", RUN, "rows", case_id="role", evidence_id="role:native-strips")

    def test_inventory_and_diagnostics_keep_nested_run_envelope(self):
        inventory = {"run": {"run_id": RUN}, "cases": [], "counts": {"cases": 0}, "next_cursor": {"cases": None}}
        diagnostics = {"run": {"run_id": RUN}, "case_id": "role", "attempts": [], "total_attempts": 0,
                       "next_cursor": None}
        for action, field, page, options in (
            ("list_results", "cases", inventory, {"cursor_key": "cases"}),
            ("get_solver_diagnostics", "attempts", diagnostics, {"case_id": "role"}),
        ):
            with self.subTest(action=action):
                read = lambda *_args, **_options: page
                self.assertEqual(ui.paginate(read, action, RUN, field, **options)[1], [])
                page["run_id"] = page.pop("run")["run_id"]
                with self.assertRaisesRegex(ui.CheckError, "changed run, case or evidence"):
                    ui.paginate(read, action, RUN, field, **options)

    def test_plot_requires_same_reader_source_and_axes(self):
        item = {"case_id": "role", "evidence_id": "role:strip", "plot": {"x": "y_m", "y": "lift_n"}}
        units = {"y_m": "m", "lift_n": "N"}
        page = {"run_id": RUN, "case_id": "role", "evidence_id": "role:strip", "rows": [{"y_m": 0, "lift_n": 2}],
                "first_row": 0, "total_rows": 1, "next_cursor": None, "columns": units}
        image = {"run_id": RUN, "case_id": "role", "plot_id": "role:strip",
                 "x": "y_m", "y": "lift_n", "source_rows": 1, "units": units,
                 "image_base64": b64encode(b"\x89PNG\r\n\x1a\n").decode(), "format": "image/png"}

        def read(action, **_args):
            return image if action == "get_plot" else page

        self.assertEqual(ui.plotted(read, item, RUN)["rows"], page["rows"])
        image["units"] = {"y_m": "mm", "lift_n": "N"}
        with self.assertRaisesRegex(ui.CheckError, "source series, row count and units"):
            ui.plotted(read, item, RUN)

    def test_browser_export_registers_only_exact_rows_and_units(self):
        descriptor = {"case_id": "role", "evidence_id": "role:strip", "plot": {"x": "y_m", "y": "lift_n"}}
        rows = [{"y_m": 0, "lift_n": 3}]
        chart = {"descriptor": descriptor, "rows": rows, "columns": {"y_m": "m", "lift_n": "N"}}
        export = {"run": {"run_id": RUN}, "series": descriptor, "rows": rows,
                  "chart": {"x": {"field": "y_m", "units": "m"}, "y": {"field": "lift_n", "units": "N"}}}

        class Locator:
            first = None

            def __init__(self):
                self.first = self

            def locator(self, *_args, **_kwargs):
                return self

            filter = locator
            get_by_role = locator

            def to_be_visible(self):
                pass

        panel = Locator()
        with patch.object(ui, "downloaded", return_value=export):
            self.assertEqual(ui.plot_export(None, panel, chart, RUN, lambda x: x)["rows"], 1)
            export["rows"] = [{"y_m": 0, "lift_n": 4}]
            with self.assertRaisesRegex(ui.CheckError, "export differs"):
                ui.plot_export(None, panel, chart, RUN, lambda x: x)


class PinControls(unittest.TestCase):
    def test_raw_git_tree_is_separate_from_deployed_package_and_checkout_bytes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            repo, exported = root / "repo", root / "export"
            content = {"plane_ui/__init__.py": b"", "plane_ui/optimizer_results.py": b"importer\n",
                       "plane_ui/static/optimizer/evidence.js": b"renderer\n"}
            members = []
            for name, raw in content.items():
                source, deployed = repo / name, exported / name
                for path in (source, deployed):
                    path.parent.mkdir(exist_ok=True, parents=True)
                source.write_bytes(raw.replace(b"\n", b"\r\n"))
                deployed.write_bytes(raw)
                object_id = sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
                members.append(f"100644 blob {object_id}\t{name}\0".encode())

            def git(command, **_kwargs):
                self.assertEqual(command[1:4], ["--no-replace-objects", "-C", str(repo)])
                if command[4] == "rev-parse":
                    self.assertEqual(command[5], f"{ui.UI_REV}^{{commit}}")
                    return SimpleNamespace(stdout=ui.UI_REV.encode() + b"\n")
                self.assertEqual(command[4:], ["ls-tree", "-rz", ui.UI_REV, "--", "plane_ui"])
                return SimpleNamespace(stdout=b"".join(members))

            with patch.object(ui.subprocess, "run", side_effect=git):
                identity = ui.ui_source(repo, "git")
            self.assertFalse((exported / ".git").exists())
            self.assertEqual(identity, {name: ui.git_blob(raw) for name, raw in content.items()})
            ui.deployed_members(exported, identity)
            with self.assertRaisesRegex(ui.CheckError, "approved raw Git blob"):
                ui.deployed_members(repo, identity)
            renderer = exported / "plane_ui/static/optimizer/evidence.js"
            renderer.write_bytes(b"renderer\r\n")
            with self.assertRaisesRegex(ui.CheckError, "approved raw Git blob"):
                ui.deployed_members(exported, identity)
            renderer.write_bytes(content["plane_ui/static/optimizer/evidence.js"])
            (exported / "plane_ui/unreviewed.py").write_bytes(b"")
            with self.assertRaisesRegex(ui.CheckError, "unreviewed package file"):
                ui.deployed_members(exported, identity)

    def test_registered_build_importer_and_driver_cover_the_loaded_package(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            checkout = root / "checkout"
            importer = checkout / "plane_ui" / "optimizer_results.py"
            importer.parent.mkdir(parents=True)
            importer.write_bytes(b"real source")
            driver = root / "driver.py"
            driver.write_bytes(b"driver")
            artifact = root / "build.zip"
            relative = "plane_ui/optimizer_results.py"
            members = {relative: ui.git_blob(importer.read_bytes())}
            def build(text):
                with ZipFile(artifact, "w") as archive:
                    archive.writestr(relative, text)
            def pinned(path):
                return {"path": str(path), "sha256": ui.hash_file(path)}

            build(b"real source")
            spec = {"plane_ui_revision": ui.UI_REV, "plane_ui_build": pinned(artifact),
                    "plane_ui_importer": pinned(importer), "plane_ui_driver": pinned(driver)}
            self.assertEqual(ui.deployment_pins(spec, checkout, members, driver)["plane_ui_build"],
                             ui.hash_file(artifact))
            with self.assertRaisesRegex(ui.CheckError, "revision differs"):
                ui.deployment_pins(spec | {"plane_ui_revision": "f" * 40}, checkout, members, driver)

            substitute = root / "lookalike.py"
            substitute.write_bytes(b"other driver")
            with self.assertRaisesRegex(ui.CheckError, "driver differs"):
                ui.deployment_pins(spec, checkout, members, substitute)

            build(b"real source\r\n")
            with self.assertRaisesRegex(ui.CheckError, "bytes changed"):
                ui.deployment_pins(spec, checkout, members, driver)
            spec["plane_ui_build"] = pinned(artifact)
            with self.assertRaisesRegex(ui.CheckError, "payload differs"):
                ui.deployment_pins(spec, checkout, members, driver)
            lookalike = root / "optimizer_results.py"
            lookalike.write_bytes(importer.read_bytes())
            with self.assertRaisesRegex(ui.CheckError, "canonical deployed"):
                ui.deployed_ui_root({"plane_ui_importer": pinned(lookalike)})

    def test_registration_chain_rejects_modified_prepared_and_unlinked_controller_inputs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            arm, capture = root / "arm", root / "capture"
            arm.mkdir()
            capture.mkdir()

            def save(directory, name, body):
                raw = ui.encode(body)
                (directory / name).write_bytes(raw)
                return {"sha256": ui.digest(raw), "bytes": len(raw)}

            configuration = {"id": "stock-direct-v1", "fingerprint": HASH}
            plan = {"plan_fingerprint": HASH, "configuration": configuration, "revision": "b19"}
            expected = {"plan_fingerprint": HASH, "model_sha256": HASH, "avl_sha256": HASH,
                        "configuration": configuration["id"], "configuration_fingerprint": HASH, "revision": "b19",
                        "input_hashes": {"input": HASH}, "snapshot_hashes": {"snapshot": HASH}}
            spec = {"schema": "fw-m7-stock-deployment-v1",
                    "controller": {"sha256": HASH}, "stock_avl": {"sha256": HASH}}
            installed = save(arm, "installed.json", {"plan": plan, "input_hashes": expected["input_hashes"],
                                                      "snapshot_hashes": expected["snapshot_hashes"]})["sha256"]
            screen = save(capture, "screen-request.json", {"method": "tools/call"})
            preview = save(capture, "preview-response.json", plan)
            prepared = {"schema": "fw-m7-stock-prepared-v1", "wing": expected["revision"],
                        "configuration": configuration["id"], "deployment": spec, "installed": installed,
                        "deployment_sha256": ui.digest(ui.encode(spec)), "model_sha256": HASH,
                        "save_policy": ui.SAVE_POLICY,
                        "requests": {"screen-request.json": screen["sha256"], "preview-request.json": HASH}}
            prepared_sha = save(arm, "prepared.json", prepared)["sha256"]
            preview_sha = save(arm, "preview-receipt.json", {"schema": "fw-m7-stock-preview-receipt-v1",
                               "prepared_sha256": prepared_sha, "preview_request_sha256": HASH,
                               "files": {"preview-response.json": preview["sha256"]}})["sha256"]
            registration = {"schema": "fw-m7-stock-registration-v1", "prepared_sha256": prepared_sha,
                            "preview_receipt_sha256": preview_sha, "model_sha256": HASH, "controller_sha256": HASH,
                            "wing": expected["revision"], "configuration": configuration, "save_policy": ui.SAVE_POLICY,
                            "plan_fingerprint": HASH, "screen_request_sha256": screen["sha256"]}
            registered = save(arm, "registration.json", registration)
            save(capture, "registration.json", registration)
            index = {"registration_sha256": registered["sha256"], "artifacts": {"registration.json": registered,
                     "screen-request.json": screen, "preview-response.json": preview}}
            self.assertEqual(ui.registration_sources(arm, capture, index, expected)[1]["prepared_sha256"], prepared_sha)
            save(arm, "prepared.json", prepared | {"wing": "b06"})
            with self.assertRaisesRegex(ui.CheckError, "bytes changed"):
                ui.registration_sources(arm, capture, index, expected)
            save(arm, "prepared.json", prepared)
            with self.assertRaisesRegex(ui.CheckError, "run identities differ"):
                ui.registration_sources(arm, capture, index, expected | {"snapshot_hashes": {}})
            index["artifacts"]["screen-request.json"] = save(capture, "screen-request.json", {"foreign": True})
            with self.assertRaisesRegex(ui.CheckError, "request or preview differs"):
                ui.registration_sources(arm, capture, index, expected)

    def test_explicit_ui_import_leaves_checked_out_siblings_out_of_the_search_path(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            package = root / "plane_ui"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / "optimizer_results.py").write_text("def import_results():\n    return 17\n")
            (root / "cfd.py").write_text("raise AssertionError('foreign sibling loaded')\n")
            (root / "playwright.py").write_text("raise AssertionError('foreign sibling loaded')\n")
            dependencies = root / "runtime"
            origins = {}
            for name, children in {"cfd": ("server", "studies"), "playwright": ("sync_api",)}.items():
                package = dependencies / name
                package.mkdir(parents=True)
                origins[name] = package / "__init__.py"
                origins[name].write_text("")
                for child in children:
                    (package / f"{child}.py").write_text("")
            with patch.object(sys, "path", [str(dependencies), *sys.path]), patch.dict(sys.modules):
                self.assertEqual(ui.load_ui(root, origins)(), 17)
                self.assertNotIn(str(root), sys.path)
                self.assertEqual(Path(sys.modules["cfd.server"].__file__), dependencies / "cfd/server.py")
                self.assertEqual(Path(sys.modules["playwright.sync_api"].__file__), dependencies / "playwright/sync_api.py")
                with self.assertRaisesRegex(ui.CheckError, "imported before source verification"):
                    ui.load_ui(root, origins)
            wrong = SimpleNamespace(origin=str(root / "cfd.py"), submodule_search_locations=None)
            with self.assertRaisesRegex(ui.CheckError, "unexpected cfd package origin"):
                ui.package_origin("cfd", wrong, origins["cfd"])

    def test_output_parent_requires_exact_private_mode_and_separate_sources(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            inbox = root / "inbox"
            inbox.mkdir()
            output_parent = root / "output"
            output_parent.mkdir(mode=0o700)
            output = output_parent / "fresh"
            ui.private_output(output, [inbox])
            output_parent.chmod(0o755)
            with self.assertRaisesRegex(ui.CheckError, "owned 0700"):
                ui.private_output(output, [inbox])
            output_parent.chmod(0o700)
            for protected in (root, output_parent / "runtime"):
                with self.subTest(protected=protected), self.assertRaisesRegex(ui.CheckError, "overlaps"):
                    ui.private_output(output, [protected])

    def test_sealed_byte_source_fails_after_mutation(self):
        with TemporaryDirectory() as directory:
            artifact = Path(directory).resolve() / "small.json"
            resident = b'{"status":"completed"}'
            artifact.write_bytes(resident)
            self.assertEqual(ui.bound_file(artifact, ui.digest(resident), len(resident)), resident)
            artifact.write_bytes(b'{"status":"tampered"}')
            with self.assertRaisesRegex(ui.CheckError, "bytes changed"):
                ui.bound_file(artifact, ui.digest(resident))


if __name__ == "__main__":
    unittest.main()
