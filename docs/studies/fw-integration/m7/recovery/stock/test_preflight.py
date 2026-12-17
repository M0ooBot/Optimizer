"""Small synthetic controls for the stock preflight. No installed service or Git inputs."""

from copy import deepcopy
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from venv import EnvBuilder

import preflight as operator


HASH = "1" * 64


def original_request():
    return dict(name="screen_design", arguments=dict(
        design_folder="flying-wing-1", candidate_revision="b06", engine=operator.ENGINE,
        configuration=operator.D1, compute=operator.COMPUTE.copy(), mission_declaration={"test_only": True},
    ))


def reseal(value):
    for name in ("configuration", "cases", "work_bounds"):
        value["plan_fingerprint_input"][name] = value[name]
    value["plan_fingerprint"] = operator.identity(value["plan_fingerprint_input"])
    return value


def plans(configuration):
    bounds = dict(logical_cases=2, task_dispatches=2, native_processes_started=9, native_retries_started=0,
                  vsm_native_invocations=0, vsm_method_retries=0, max_native_operating_points=9,
                  trim_states_per_case=12, direct_evaluations_per_roll=9, flow5_selections=0, vsm_operating_points=0)
    base = dict.fromkeys(operator.COMMON_FIELDS)
    base.update(schema="fw-routine-preview-v1", engine=operator.ENGINE, revision="b06", native_host="linux",
                native_availability=[], installation={"model": "uncut"}, opening=["roll"],
                configuration={"id": operator.D1, "fingerprint": HASH}, work_bounds=bounds,
                resources=operator.RESOURCES.copy(), cases=[
                    dict(case_id="geometry", category="geometry", condition={"model": "uncut"},
                         depends_on=[], max_native_invocations=0),
                    dict(case_id="roll", category="roll", condition={"sign": -1, "speed_m_s": 8},
                         depends_on=["geometry"], max_native_invocations=9, max_native_operating_points=9),
                ],
                methods=dict(avl="stock direct", lifting_line=False, process_reuse=False, approximation_switches=[]),
                plan_fingerprint_input=dict(mission_sha256=HASH, planner_sha256=HASH, resource_policy=operator.RESOURCES))
    reseal(base)
    current = deepcopy(base)
    if configuration != operator.D1:
        switches = [] if configuration == operator.D2 else ["roll"]
        current.update(configuration={"id": configuration, "fingerprint": "2" * 64},
                       policy=dict(configuration=configuration, powered=None, reductions=switches,
                                   roll=None if not switches else {"direct_points_per_setting": 9, "command_band_deg": .25},
                                   direct_powered_method="stock-avl-direct-delivered-thrust-v2"))
        current["work_bounds"] |= {"powered_prediction": None, "possible_roll_estimates": 0}
        current["methods"]["approximation_switches"] = switches
    return base, reseal(current)


def progress(value, configuration):
    names = ("submitted", "plan_ready")
    events = []
    for i, name in enumerate(names, 1):
        event = dict(event=name, sequence=i, elapsed_s=float(i), schema="fw-routine-event-v1",
                     counters=dict.fromkeys(operator.COUNTERS, 0))
        if i == 1:
            event.update(engine=operator.ENGINE, configuration=configuration)
        else:
            event.update(plan_fingerprint=value["plan_fingerprint"], work_bounds=value["work_bounds"])
            event["counters"]["logical_cases_planned"] = value["work_bounds"]["logical_cases"]
            if configuration != operator.D1:
                event["configuration"] = configuration
        events.append(dict(message=json.dumps(event), received_ns=10 + i, progress=float(i), total=None))
    return events


def artifact(label):
    return dict(path="/operating-fixture/" + label, sha256=HASH)


def operator_spec():
    return dict(schema=operator.DEPLOYMENT, **{name: artifact(name) for name in operator.FILES},
                flow5_libraries={name: artifact(name) for name in operator.LIBRARIES},
                plane_ui_revision="ab" * 20, runtime_sha256=HASH, loader_sha256=HASH,
                client_bytecode_root="/private/client-cache")


class StockPreflight(TestCase):
    def test_request_keeps_declaration_and_correct_configuration(self):
        original = original_request()
        bound = operator.requests(original, "b06", operator.D2, 5100.0)
        first, preview = (bound[name]["arguments"] for name in operator.REQUESTS)
        self.assertIs(first["preview"], False)
        self.assertIs(preview["preview"], True)
        self.assertEqual(first, preview | {"preview": False})
        self.assertEqual(first["configuration"], operator.D2)
        self.assertEqual(first["mission_declaration"], original["arguments"]["mission_declaration"])
        self.assertEqual(original["arguments"]["configuration"], operator.D1)
        for configuration in ("stock-powered-v2", "stock-reduced-v2", "legacy"):
            with self.assertRaises(operator.PreflightError):
                operator.requests(original, "b06", configuration, 100)

    def test_service_launch_binds_static_and_exact_opt_in(self):
        for configuration, opts in ((operator.D1, []), (operator.D2, [operator.D2]), (operator.R2, [operator.R2])):
            command = operator.server_spec(Path("/private/test"), operator_spec(), configuration)
            argv = command["argv"]
            self.assertEqual(argv[1:7], ["-I", "-B", "-X", "pycache_prefix=/private/test/server-bytecode",
                                                "-m", "planeopt.mvp_server"])
            self.assertEqual(argv[argv.index("--routine-scheduler") + 1], "static-v1")
            self.assertEqual(argv[argv.index("--cpu-limit") + 1], "8")
            self.assertEqual([argv[i+1] for i, flag in enumerate(argv) if flag == "--routine-experiment"], opts)
            self.assertEqual(argv.count("--routine-flow5-lib"), 3)
            self.assertEqual(command["environment"]["PYTHONPATH"], "")
            self.assertEqual(command["environment"]["HOME"], "/private/test/home")
            self.assertEqual(command["environment"]["PYTHONPYCACHEPREFIX"], "/private/test/server-bytecode")
            self.assertEqual(command["environment"]["PYTHONSAFEPATH"], "1")
            self.assertEqual(command["environment"]["PYTHONNOUSERSITE"], "1")

    def test_accept_synthetic_d1_d2_and_isolated_roll(self):
        for configuration in operator.CONFIGURATIONS:
            base, value = plans(configuration)
            operator.validate_plan(value, base, "b06", configuration)
            operator.validate_events(progress(value, configuration), value, configuration)

    def test_reject_changed_physics_even_when_fingerprint_is_consistent(self):
        for name, bad in (("condition", {"sign": 1, "speed_m_s": 8}), ("depends_on", []),
                          ("alias_of", "geometry"), ("max_native_invocations", 7)):
            base, value = plans(operator.D2)
            value["cases"][1][name] = bad
            with self.assertRaisesRegex(operator.PreflightError, "Physical case"):
                operator.validate_plan(reseal(value), base, "b06", operator.D2)

    def test_reject_malformed_preview_policy_and_caps(self):
        base, value = plans(operator.R2)
        value["policy"]["powered"] = {"enabled": True}
        with self.assertRaisesRegex(operator.PreflightError, "switch"):
            operator.validate_plan(value, base, "b06", operator.R2)
        base, value = plans(operator.D2)
        value["work_bounds"]["native_processes_started"] += 1
        with self.assertRaisesRegex(operator.PreflightError, "ceiling"):
            operator.validate_plan(reseal(value), base, "b06", operator.D2)

    def test_reject_native_progress_or_event_for_wrong_arm(self):
        _, value = plans(operator.D2)
        events = progress(value, operator.D2)
        bad = json.loads(events[1]["message"])
        bad["counters"]["native_processes_started"] = 1
        events[1]["message"] = json.dumps(bad)
        with self.assertRaisesRegex(operator.PreflightError, "native or task work"):
            operator.validate_events(events, value, operator.D2)
        with self.assertRaisesRegex(operator.PreflightError, "another request"):
            operator.validate_events(progress(value, operator.D1), value, operator.D2)

    def test_sealed_registration_revalidates_real_request_and_runtime(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            wing, configuration = "b06", operator.D2
            spec, original = operator_spec(), original_request()
            base, value = plans(configuration)
            planned = operator.requests(original, wing, configuration, 5100.0)
            installed = dict(plan=value, input_hashes={"model": HASH}, snapshot_hashes={"geometry": HASH})
            lineage = dict(mission_sha256=HASH, source_roster_sha256=HASH)
            env = operator.server_spec(root, spec, configuration)
            prepared = dict(schema=operator.PREPARED, wing=wing, configuration=configuration, git="synthetic",
                            source=operator.SOURCE, model_sha256=operator.MODEL, save_policy=operator.SAVE_POLICY,
                            deployment=spec, deployment_sha256=operator.digest(operator.canonical(spec)),
                            resources=operator.RESOURCES, cpu_affinity=operator.CPUS,
                            storage={"budget_sha256": HASH, "backing_receipt_sha256": HASH}, bytecode_prefixes={},
                            requests={name: operator.write_json(root / name, data) for name, data in planned.items()},
                            preflight_sha256=operator.checksum(Path(operator.__file__)), operator_inputs={},
                            lineage=lineage, input_tree={}, server=env, server_cwd={}, time_limit_s=5100.0,
                            client_timeout_s=5500.0,
                            preview_arguments=planned["preview-request.json"]["arguments"],
                            installed=operator.write_json(root / "installed.json", installed))
            prepared_sha = operator.write_json(root / "prepared.json", prepared)
            (root / "preview-server.log").touch()
            files = {
                "preview-server.log": operator.checksum(root / "preview-server.log"),
                "preview-response.json": operator.write_json(root / "preview-response.json", value),
                "preview-events.json": operator.write_json(root / "preview-events.json", progress(value, configuration)),
                "tool-schema.json": operator.write_json(root / "tool-schema.json", dict(
                    name="screen_design", inputSchema={"properties": prepared["preview_arguments"]})),
            }
            preview_sha = operator.write_json(root / "preview-receipt.json", dict(
                schema=operator.PREVIEW, prepared_sha256=prepared_sha, files=files,
                preview_request_sha256=prepared["requests"]["preview-request.json"],
                submitted_ns=10, received_ns=13, protocol_version="fixture", tool="screen_design"))
            with (patch.multiple(operator, private_path=lambda *a: None, check_compute=lambda: None,
                                 verify_storage=lambda *a, **k: None, verify_inputs=lambda *a: {},
                                 verify_deployment=lambda *a: None, operator_inputs=lambda: {},
                                 check_bytecode_roots=lambda *a, **k: None, verify_python_context=lambda *a: None,
                                 check_server_cwd=lambda *a: None,
                                 verify_budget=lambda *a: None,
                                 public_reference=lambda *a: ({}, original, base, lineage)),
                  patch.object(operator, "verify_installed", return_value=installed) as runtime):
                registration_sha = operator.register(root, prepared_sha, preview_sha)
                loaded = operator.load_registration(root, registration_sha)
                self.assertEqual(loaded["request"], planned["screen-request.json"])
                self.assertEqual(loaded["preview"], value)
                self.assertEqual(loaded["server"], env)
                self.assertEqual(runtime.call_count, 2)
                self.assertNotIn("/operating-fixture", (root / "public.json").read_text())
                with self.assertRaisesRegex(operator.PreflightError, "JSON digest differs"):
                    operator.load_registration(root, HASH)
                runtime.return_value = installed | {"input_hashes": {"model": "drift"}}
                with self.assertRaisesRegex(operator.PreflightError, "recomputed plan changed"):
                    operator.load_registration(root, registration_sha)
                runtime.return_value = installed
                request = root / "screen-request.json"
                request.write_bytes(operator.canonical(planned["preview-request.json"]))
                with self.assertRaisesRegex(operator.PreflightError, "JSON digest differs"):
                    operator.load_registration(root, registration_sha)

    def test_file_inventory_fails_closed_on_symlink(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "a.txt").write_text("source")
            self.assertEqual(operator.folder_inventory(folder), {"a.txt": operator.checksum(folder / "a.txt")})
            (folder / "alias.txt").symlink_to(folder / "a.txt")
            with self.assertRaisesRegex(operator.PreflightError, "symlink"):
                operator.folder_inventory(folder)


def sample_budget(bounds):
    return dict(schema=operator.STORAGE_BUDGET, wing="b06", configuration=operator.D2,
                resources=operator.RESOURCES, work_bounds=deepcopy(bounds),
                components={name: {"bytes": 4 * operator.GIB, "inodes": 5000, "measurement_sha256": HASH}
                            for name in operator.BUDGET_COMPONENTS},
                compressed_evidence=[dict(wing="b06", configuration=arm, bytes=256 * 1024**2, measurement_sha256=HASH)
                                     for arm in (operator.D1, operator.D2)])


def sample_backing():
    slash = chr(92)
    return dict(schema=operator.BACKING_RECEIPT, distribution="WSL test",
                distribution_id="{12345678-abcd-abcd-abcd-123456789abc}",
                vhdx_windows_path="D:" + slash + "wsl" + slash + "ext4.vhdx",
                windows_volume_path=slash * 2 + "?" + slash + "Volume{12345678-abcd-abcd-abcd-123456789abc}" + slash,
                windows_drive="D", guest_mount="/mnt/d", guest_source="D:" + slash, guest_filesystem="9p")


class TightenedBindings(TestCase):
    def test_accounted_budget_prices_caps_and_cannot_replace_floor(self):
        _, plan = plans(operator.D2)
        bounds = plan["work_bounds"] | {"vsm_operating_points": 13}
        budget = sample_budget(bounds)
        floors = operator.storage_floors(budget, "b06", operator.D2, bounds, 4096)
        self.assertEqual(floors["min_free_bytes"], sum(c["bytes"] for c in budget["components"].values()))
        self.assertEqual(floors["min_backing_free_bytes"], floors["min_free_bytes"])
        with self.assertRaisesRegex(operator.PreflightError, "registered arm or caps"):
            operator.storage_floors(budget, "b06", operator.D2, bounds | {"native_processes_started": 10}, 4096)
        for component, field in (("scratch", "bytes"), ("archive", "bytes"), ("stage", "inodes"),
                                 ("host_reserve", "bytes"), ("diagnostics", "bytes")):
            bad = deepcopy(budget)
            bad["components"][component][field] = 1
            with self.assertRaisesRegex(operator.PreflightError, "below"):
                operator.storage_floors(bad, "b06", operator.D2, bounds, 4096)
        smaller = deepcopy(budget)
        smaller["compressed_evidence"].pop()
        with self.assertRaisesRegex(operator.PreflightError, "paired"):
            operator.storage_floors(smaller, "b06", operator.D2, bounds, 4096)

    def test_backing_rejects_root_or_different_live_volume_or_small_free_space(self):
        receipt = sample_backing()
        self.assertEqual(operator.validate_backing(receipt), Path("/mnt/d"))
        with self.assertRaisesRegex(operator.PreflightError, "actual WSL"):
            operator.validate_backing(receipt | {"guest_mount": "/"})
        live = {name: receipt[name] for name in ("distribution", "vhdx_windows_path", "windows_volume_path", "windows_drive")}
        live["free_bytes"] = 25 * operator.GIB
        mount = dict(target="/mnt/d", source=receipt["guest_source"], fstype="9p")
        fake_space = SimpleNamespace(f_bavail=10_000_000, f_frsize=4096)
        with (patch.dict(operator.os.environ, {"WSL_DISTRO_NAME": receipt["distribution"]}),
              patch.object(Path, "resolve", autospec=True, side_effect=lambda self, **k: self),
              patch.object(Path, "is_mount", return_value=True),
              patch.object(operator.os, "statvfs", return_value=fake_space),
              patch.object(operator.subprocess, "check_output", return_value=json.dumps({"filesystems": [mount]}).encode()),
              patch.object(operator, "read_windows_backing", return_value=live) as query):
            operator.verify_backing(receipt, 20 * operator.GIB)
            query.return_value = live | {"windows_volume_path": "foreign"}
            with self.assertRaisesRegex(operator.PreflightError, "volume differs"):
                operator.verify_backing(receipt, 20 * operator.GIB)
            query.return_value = live | {"free_bytes": 1}
            with self.assertRaisesRegex(operator.PreflightError, "whole-mission floor"):
                operator.verify_backing(receipt, 20 * operator.GIB)

    def test_loader_keeps_interpreter_and_vdso_and_rejects_bad_records(self):
        text = ("linux-vdso.so.1 (0xabc)\n"
                "libfoo.so.1 => /home/me/Pinned Build/libfoo.so.1 (0x123)\n"
                "/lib64/ld-linux-x86-64.so.2 (0xfff)\n")
        parsed = operator.parse_loader(text)
        self.assertEqual(parsed["linux-vdso.so.1"], {"kind": "vdso", "path": None})
        self.assertEqual(parsed["ld-linux-x86-64.so.2"]["kind"], "interpreter")
        self.assertEqual(parsed["libfoo.so.1"]["path"], "/home/me/Pinned Build/libfoo.so.1")
        for bad in (text + "libfoo.so.1 => /else/libfoo.so.1 (0xfff)\n", text.splitlines()[0],
                    text.replace("/home/me/Pinned Build/libfoo.so.1 (0x123)", "not found"),
                    text + "/another/interpreter (0xaaa)\n", text + "unsigned noise (0xaaa)\n"):
            with self.assertRaises(operator.PreflightError):
                operator.parse_loader(bad)

    def test_client_interpreter_mcp_and_empty_bytecode_prefix_are_all_required(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "cache"
            cache.mkdir(mode=0o700)
            prefix = root / "venv"
            python = prefix / "bin/python"
            origin = prefix / "lib/python3.12/site-packages/mcp/__init__.py"
            origin.parent.mkdir(parents=True)
            origin.write_text("# synthetic client")
            spec = dict(python={"path": str(python)},
                        client_mcp={"path": str(origin), "sha256": operator.checksum(origin)})
            context = SimpleNamespace(platform="linux", implementation=SimpleNamespace(name="cpython"),
                                      version_info=(3, 12, 14, "final", 0), flags=SimpleNamespace(isolated=1, safe_path=True),
                                      dont_write_bytecode=True, pycache_prefix=str(cache), executable=str(python),
                                      prefix=str(prefix), base_prefix=str(root / "base"),
                                      base_exec_prefix=str(root / "base"), path=[str(origin.parent.parent)])
            with (patch.object(operator, "sys", context),
                  patch.object(operator, "find_spec", return_value=SimpleNamespace(origin=str(origin))) as import_origin):
                operator.verify_python_context(spec, cache)
                context.implementation.name = "pypy"
                with self.assertRaisesRegex(operator.PreflightError, "pinned isolated"):
                    operator.verify_python_context(spec, cache)
                context.implementation.name = "cpython"
                for version in ((3, 12, 13, "final", 0), (3, 12, 14, "candidate", 1)):
                    context.version_info = version
                    with self.subTest(version=version), self.assertRaisesRegex(operator.PreflightError, "pinned isolated"):
                        operator.verify_python_context(spec, cache)
                context.version_info = (3, 12, 14, "final", 0)
                context.executable = str(root / "foreign")
                with self.assertRaisesRegex(operator.PreflightError, "pinned isolated"):
                    operator.verify_python_context(spec, cache)
                context.executable = str(python)
                context.pycache_prefix = None
                with self.assertRaisesRegex(operator.PreflightError, "empty bytecode prefix"):
                    operator.verify_python_context(spec, cache)
                context.pycache_prefix = str(cache)
                import_origin.return_value = SimpleNamespace(origin="/foreign/mcp/__init__.py")
                with self.assertRaisesRegex(operator.PreflightError, "MCP origin"):
                    operator.verify_python_context(spec, cache)
                (cache / "injected.pyc").write_bytes(b"test")
                with self.assertRaisesRegex(operator.PreflightError, "not empty"):
                    operator.verify_python_context(spec, cache)

    def test_uv_base_exec_alias_admits_only_exact_bound_lib_dynload(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            prefix, base, alias = root / "venv", root / "cpython-3.12.14", root / "cpython-3.12"
            target = base / "lib/python3.12/lib-dynload"
            target.mkdir(parents=True)
            prefix.mkdir()
            alias.symlink_to(base, target_is_directory=True)
            check = operator.python_import_path
            self.assertTrue(check(str(alias / "lib/python3.12/lib-dynload"), prefix, base, alias))
            self.assertTrue(check(str(prefix / "lib/python3.12/site-packages"), prefix, base, alias))
            self.assertTrue(check(str(base / "lib/python312.zip"), prefix, base, alias))
            self.assertFalse(check(str(alias / "lib/python3.12/site-packages"), prefix, base, alias))
            self.assertFalse(check(str(root / "unexpected/lib/python3.12/lib-dynload"), prefix, base, alias))
            self.assertFalse(check(str(prefix / "../unexpected"), prefix, base, alias))
            foreign = root / "foreign"
            (foreign / "lib/python3.12/lib-dynload").mkdir(parents=True)
            (prefix / "foreign").symlink_to(foreign, target_is_directory=True)
            self.assertFalse(check(str(prefix / "foreign"), prefix, base, alias))
            alias.unlink()
            alias.symlink_to(foreign, target_is_directory=True)
            self.assertFalse(check(str(alias / "lib/python3.12/lib-dynload"), prefix, base, alias))
            alias.unlink()
            alias.symlink_to(base, target_is_directory=True)
            target.rmdir()
            target.symlink_to(foreign / "lib/python3.12/lib-dynload", target_is_directory=True)
            self.assertFalse(check(str(alias / "lib/python3.12/lib-dynload"), prefix, base, alias))

    def test_uv_venv_allows_only_exact_reviewed_startup_pair(self):
        with TemporaryDirectory() as directory:
            prefix = Path(directory)
            site = prefix / "lib/python3.12/site-packages"
            site.mkdir(parents=True)
            config = prefix / "pyvenv.cfg"
            config.write_text("include-system-site-packages = false\n")
            (site / "package.py").write_bytes(b"synthetic dependency")
            spec = {"python": {"path": str(prefix / "bin/python")}}
            hook_free = operator.isolated_inventory(spec)

            metadata = ("include-system-site-packages = false\nuv = 0.12.17\n"
                        "implementation = CPython\nversion_info = 3.12\n")
            config.write_text(metadata)
            pth = site / "_virtualenv.pth"
            module = site / "_virtualenv.py"
            pth.write_bytes(b"import _virtualenv")
            payload = b"#" * 5246
            module.write_bytes(payload)
            test_files = operator.UV_STARTUP_FILES | {"_virtualenv.py": (len(payload), operator.digest(payload))}
            with patch.object(operator, "UV_STARTUP_FILES", test_files):
                reviewed = operator.isolated_inventory(spec)
                self.assertEqual(reviewed["file_count"], hook_free["file_count"] + 2)
                self.assertNotEqual(reviewed["files_sha256"], hook_free["files_sha256"])
                pth.write_bytes(b"import _virtualenv\n")
                with self.assertRaisesRegex(operator.PreflightError, "startup file length or SHA"):
                    operator.isolated_inventory(spec)
                pth.write_bytes(b"import _virtualenv")
                module.write_bytes(b"!" * 5246)
                with self.assertRaisesRegex(operator.PreflightError, "startup file length or SHA"):
                    operator.isolated_inventory(spec)
                module.write_bytes(payload)
                for key, wrong in (("0.12.17", "0.12.18"), ("CPython", "PyPy"), ("3.12", "3.13")):
                    config.write_text(metadata.replace(key, wrong))
                    with self.subTest(metadata=key), self.assertRaisesRegex(operator.PreflightError, "startup files or uv"):
                        operator.isolated_inventory(spec)
                config.write_text(metadata)
                for extra, message in (("third.pth", "startup files or uv"), ("_virtualenv.so", "startup files or uv"),
                                       ("sitecustomize.py", "site customization"), ("usercustomize.py", "site customization")):
                    unexpected = site / extra
                    unexpected.touch()
                    with self.subTest(extra=extra), self.assertRaisesRegex(operator.PreflightError, message):
                        operator.isolated_inventory(spec)
                    unexpected.unlink()
                (site / "sitecustomize").mkdir()
                with self.assertRaisesRegex(operator.PreflightError, "site customization"):
                    operator.isolated_inventory(spec)
                (site / "sitecustomize").rmdir()
                pth.unlink()
                with self.assertRaisesRegex(operator.PreflightError, "startup files or uv"):
                    operator.isolated_inventory(spec)
                pth.write_bytes(b"import _virtualenv")
                module.rename(prefix / "unowned.py")
                module.symlink_to(prefix / "unowned.py")
                with self.assertRaisesRegex(operator.PreflightError, "symlink or non-regular"):
                    operator.isolated_inventory(spec)

    def test_backing_rejects_a_separate_guest_ext4_device(self):
        expected = dict(type="ext4", device=12, fragment_size_bytes=4096)
        with patch.object(operator, "filesystem", side_effect=[expected, expected | {"device": 13}]):
            with self.assertRaisesRegex(operator.PreflightError, "distribution root VHDX"):
                operator.verify_storage(Path("/private/arm"), {"filesystem": expected}, created=True)

    def test_replacing_empty_bytecode_prefix_invalidates_the_seal(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "arm"
            root.mkdir(mode=0o700)
            client = base / "client"
            for folder in (client, root / "probe-bytecode", root / "server-bytecode"):
                folder.mkdir(mode=0o700)
            spec = {"client_bytecode_root": str(client)}
            bound = operator.check_bytecode_roots(root, spec, created=True)
            (root / "server-bytecode").rename(root / "old-server-bytecode")
            (root / "server-bytecode").mkdir(mode=0o700)
            with self.assertRaisesRegex(operator.PreflightError, "directory was replaced"):
                operator.check_bytecode_roots(root, spec, created=True, expected=bound)

    def test_private_server_cwd_and_bare_module_child_resist_shadowing(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "arm"
            root.mkdir(mode=0o700)
            cwd = root / "server"
            cwd.mkdir(mode=0o700)
            cache = root / "server-bytecode"
            cache.mkdir(mode=0o700)
            prefix = root / "venv"
            EnvBuilder(symlinks=True, with_pip=False).create(prefix)
            python = prefix / "bin/python"
            spec = operator_spec() | {"python": {"path": str(python), "sha256": HASH}}
            server = operator.server_spec(root, spec, operator.D1)
            binding = operator.check_server_cwd(root, server)
            site = prefix / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
            installed = site / "planeopt.py"
            installed.write_text(
                "import json, sys\n"
                "print(json.dumps(dict(origin=__file__, prefix=sys.prefix, cache=sys.pycache_prefix, "
                "safe_path=sys.flags.safe_path, no_user_site=sys.flags.no_user_site, "
                "no_bytecode=sys.dont_write_bytecode)))\n"
            )
            (cwd / "planeopt.py").write_text("print('cwd shadow')\n")
            with self.assertRaisesRegex(operator.PreflightError, "not empty"):
                operator.check_server_cwd(root, server, binding)

            command = [str(python), "-m", "planeopt"]
            effective = server["environment"]
            unsafe = {name: value for name, value in effective.items() if name != "PYTHONSAFEPATH"}
            self.assertEqual(subprocess.check_output(command, cwd=cwd, env=unsafe, text=True).strip(), "cwd shadow")
            child = json.loads(subprocess.check_output(command, cwd=cwd, env=effective))
            self.assertEqual(child["origin"], str(installed))
            self.assertEqual(child["prefix"], str(prefix))
            self.assertEqual(child["cache"], str(cache))
            self.assertTrue(child["safe_path"] and child["no_user_site"] and child["no_bytecode"])
            self.assertEqual(list(cache.iterdir()), [])

    def test_public_helpers_leave_no_worktree_paths_in_isolated_import_context(self):
        original = sys.path.copy()
        for _ in range(2):
            calibration, intake, native = operator.helpers()
            self.assertEqual(Path(intake.__file__).resolve(), operator.REPO / "tools/fw_m7_workflow.py")
            self.assertEqual(Path(calibration.__file__).resolve(), operator.HERE.parent / "focused/calibrate_signed_storage.py")
            self.assertEqual(Path(native.__file__).resolve(), operator.HERE.parent / "focused/native_check.py")
            self.assertEqual(sys.path, original)
        foreign = SimpleNamespace(__file__="/foreign/fw_m7_workflow.py", __name__="fw_m7_workflow")
        with patch.dict(sys.modules, {"fw_m7_workflow": foreign}):
            with self.assertRaisesRegex(operator.PreflightError, "approved location"):
                operator.helpers()
            self.assertEqual(sys.path, original)
