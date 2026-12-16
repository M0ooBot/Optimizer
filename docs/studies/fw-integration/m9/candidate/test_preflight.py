"""Exercise the read-only builder with pinned public artifacts and inert deployment files."""

from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import preflight as tool
import probe
import reference as ref


GIT = os.environ.get("FW_M9_TEST_GIT", "git")


class CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.direct, cls.reduced = {}, {}
        names = tool.CAPTURE_FILES.values()
        with tarfile.open(fileobj=BytesIO(ref.stock_preview_archive(GIT)), mode="r:gz") as archive:
            for workload in ("b19", "b06"):
                cls.direct[workload] = {name: archive.extractfile(f"candidate-{workload}/{name}").read() for name in names}
        with ZipFile(BytesIO(ref.reduced_archive(GIT))) as archive:
            cls.reduced = {name: archive.read(f"preview03-b19-reduced/{name}") for name in names}
        cls.wheel = ref.public_blob(GIT, "candidate/planeopt-0.1.0-py3-none-any.whl", ref.WHEEL)
        cls.inputs = {name: ref.direct_inputs(GIT, name) for name in ("b19", "b06")}

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        argv = dict(workload="b19", purpose="nominal", output=self.root / "plan.json", git=GIT,
                    requests=self.root / "requests", d_preview=self.root / "d-preview", r_preview=self.root / "r-preview",
                    server_python=self.root / "dummy-python", wheel=self.root / "candidate.whl",
                    dependency_paths=self.root / "deps.pth", stock_avl=self.root / "dummy-stock",
                    flow5_worker=self.root / "dummy-flow5", flow5_lib=[self.root / name for name in ref.FLOW5_LIBRARIES])
        for side in ref.CONFIGURATIONS:
            for suffix in ("designs", "catalog"):
                name = f"{side}_{suffix}"
                argv[name] = self.root / name
                argv[name].mkdir()
            (argv[f"{side}_designs"] / "flying-wing-1").mkdir()
        self.args = SimpleNamespace(**argv)
        for executable in (self.args.server_python, self.args.stock_avl, self.args.flow5_worker):
            executable.write_bytes(executable.name.encode())
            executable.chmod(0o700)
        self.args.wheel.write_bytes(self.wheel)
        for lib in self.args.flow5_lib:
            lib.write_bytes(lib.name.encode())
        self.dependencies = [str(self.root / name) for name in ("private-site", "private-vsm")]
        for name in self.dependencies:
            Path(name).mkdir()
        self.args.dependency_paths.write_text("\n".join(self.dependencies) + "\n", encoding="utf-8")
        self.enterContext(patch.multiple(ref, STOCK=tool.transport.digest(self.args.stock_avl),
                                         FLOW5_WORKER=tool.transport.digest(self.args.flow5_worker),
                                         FLOW5_LIBRARIES={lib.name: tool.transport.digest(lib) for lib in self.args.flow5_lib}))
        self.enterContext(patch.object(ref, "direct_inputs", side_effect=lambda _git, name: self.inputs[name]))

    def materialize(self, name="b19", purpose="nominal"):
        self.args.workload, self.args.purpose = name, purpose
        requests = ref.requests(GIT, name, purpose)
        self.args.requests.mkdir(exist_ok=True)
        for key, data in requests.items():
            (self.args.requests / key).write_bytes(data)
        for side in ref.CONFIGURATIONS:
            source = self.direct[name] if side == "d" or name == "b06" else self.reduced
            preview = json.loads(source["response.json"])
            events = tool.measure.decode(source["events.jsonl"])
            if name == "b06" and side == "r":
                reduced = json.loads(self.reduced["response.json"])
                preview["configuration"] = deepcopy(reduced["configuration"])
                preview["policy"] = deepcopy(reduced["policy"])
                preview["methods"] = deepcopy(reduced["methods"])
                preview["methods"]["methods_used"].remove("flow5 thick panel comparison")
                bounds = preview["work_bounds"]
                bounds.update(native_processes_started=1100, possible_roll_estimates=48,
                              powered_prediction=dict(direct_points=1, electrical_lookups=1, local_iterations=1))
                preview["plan_fingerprint_input"].update(configuration=preview["configuration"], work_bounds=bounds)
                for event in events:
                    event["configuration"] = ref.CONFIGURATIONS[side]
            if purpose == "constrained":
                preview["resources"].update(tool.RESOURCES[purpose])
                preview["plan_fingerprint_input"]["resource_policy"] = tool.RESOURCES[purpose]
            fingerprint = ref.digest(json.dumps(preview["plan_fingerprint_input"], sort_keys=True, allow_nan=False).encode())
            preview["plan_fingerprint"] = fingerprint
            events[1].update(plan_fingerprint=fingerprint, work_bounds=preview["work_bounds"])
            raw_preview = ref.canonical(preview) + b"\n"
            raw_request = requests[f"{side}-preview.json"]
            receipt = json.loads(source["receipt.json"])
            receipt.update(request_sha256=ref.digest(raw_request), response_sha256=ref.digest(raw_preview),
                           server_python=str(self.args.server_python), source_roots=[], dependency_roots=self.dependencies,
                           routine_experiments=[ref.CONFIGURATIONS[side]] if side == "r" else [])
            directory = getattr(self.args, f"{side}_preview")
            directory.mkdir(exist_ok=True)
            for filename, raw in (("request.json", raw_request), ("response.json", raw_preview),
                                  ("receipt.json", ref.canonical(receipt) + b"\n"),
                                  ("events.jsonl", b"".join(ref.canonical(event) + b"\n" for event in events))):
                (directory / filename).write_bytes(raw)

    def rebind(self, plan):
        raw = ref.canonical(plan) + b"\n"
        self.args.output.write_bytes(raw)
        return ref.digest(raw)

    def test_public_wheel_and_archived_stock_models(self):
        self.assertEqual(tool.wheel_model_sha(self.args.wheel), ref.MODEL)
        self.assertEqual(ref.digest(ref.canonical(ref.reduced_bindings(GIT))), tool.MODEL_BINDINGS_SHA)

    def test_nominal_b19_binds_authentic_archival_d_and_r_plan(self):
        self.materialize()
        pin = tool.write_plan(self.args)
        result = tool.summary(self.args.output, pin, deployment_probe=False)
        self.assertTrue(result["passed"])
        self.assertEqual(result["starting_arm"], "d")
        self.assertEqual(result["cpu_affinity"], list(range(8)))
        self.assertEqual(result["arms"]["d"]["plan_fingerprint"], ref.PLAN_SHA["b19", "d"])
        self.assertEqual(result["arms"]["r"]["plan_fingerprint"], ref.PLAN_SHA["b19", "r"])
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_b06_requires_r_first_and_preserves_flow5_exclusions(self):
        self.materialize(name="b06")
        pin = tool.write_plan(self.args)
        result = tool.summary(self.args.output, pin, deployment_probe=False)
        self.assertEqual(result["starting_arm"], "r")
        self.assertEqual(result["arms"]["r"]["work_bounds"]["flow5_selections"], 0)
        self.assertEqual(result["eligible_service_timing_pairs"], 0)

    def test_cpu_only_constraint_is_separate_and_does_not_claim_4096(self):
        self.materialize(purpose="constrained")
        pin = tool.write_plan(self.args)
        result = tool.summary(self.args.output, pin, deployment_probe=False)
        self.assertEqual(result["cpu_affinity"], [14, 15, 16, 17])
        self.assertEqual(result["resources"]["cpu_slots"], 2)
        self.assertEqual(result["resources"]["workers"], 2)
        self.assertEqual(result["resources"]["memory_mib"], 12288)

    def test_mutated_slot_and_rehashed_staging_overlap_are_refused(self):
        self.materialize()
        pin = tool.write_plan(self.args)
        plan = json.loads(self.args.output.read_bytes())
        slots = plan["workloads"][0]["arms"]
        frozen = self.args.d_preview / "events.jsonl"
        raw = frozen.read_bytes()
        frozen.write_bytes(raw + b" \n")
        with self.assertRaises(ValueError):
            tool.validate_plan(self.args.output, pin)
        frozen.write_bytes(raw)
        slots["r"]["designs_root"] = slots["d"]["designs_root"]
        with self.assertRaisesRegex(ValueError, "disjoint"):
            tool.validate_plan(self.args.output, self.rebind(plan))

    def test_rehashed_wrong_order_and_receipt_interpreter_are_refused(self):
        self.materialize()
        plan = tool.prepared_plan(self.args)
        plan["workloads"][0]["starting_arm"] = "r"
        with self.assertRaisesRegex(ValueError, "starting arm"):
            tool.validate_plan(self.args.output, self.rebind(plan))
        plan["workloads"][0]["starting_arm"] = "d"
        slot = plan["workloads"][0]["arms"]["r"]
        source = self.args.r_preview / "receipt.json"
        receipt = json.loads(source.read_bytes())
        receipt["server_python"] = str(self.root / "other-venv" / "bin" / "python")
        source.write_bytes(ref.canonical(receipt))
        slot["preview_capture"]["receipt"] = tool.file_binding(source)
        with self.assertRaisesRegex(ValueError, "receipt or arm deployment"):
            tool.validate_plan(self.args.output, self.rebind(plan))

    def test_installed_probe_must_match_both_full_recomputations(self):
        self.materialize()
        pin = tool.write_plan(self.args)
        observed = {"model_sha256": ref.MODEL, "models_sha256": tool.MODEL_BINDINGS_SHA,
                    "vsm_sha256": ref.VSM_SHA, "vsm_source": ref.VSM_SOURCE,
                    "input_matches": {"d": True, "r": True}, "plan_matches": {"d": True, "r": False}}
        completed = SimpleNamespace(stdout=ref.canonical(observed))
        with (patch.object(tool.transport, "verify_installed_package") as installed,
              patch.object(tool.subprocess, "run", return_value=completed) as run):
            with self.assertRaisesRegex(ValueError, "recomputed plans differ"):
                tool.verify_deployment(self.args.output, pin)
            installed.assert_called_once()
            self.assertEqual(run.call_args.args[0][1:3], ["-I", "-B"])

    def test_planner_tuple_is_compared_as_public_wire_array(self):
        captured = {"installation": {"station_xyz_m": [0.165, 0.0, 0.0]},
                    "cases": [{"condition": {"cg_xyz_m": [0.245, 0.0, 0.0]}}]}
        recomputed = {"installation": {"station_xyz_m": (0.165, 0.0, 0.0)},
                      "cases": [{"condition": {"cg_xyz_m": (0.245, 0.0, 0.0)}}]}
        self.assertNotEqual(recomputed, captured)
        self.assertTrue(probe.same_wire_preview(recomputed, captured))
        captured["cases"][0]["condition"]["cg_xyz_m"][0] = 0.246
        self.assertFalse(probe.same_wire_preview(recomputed, captured))


if __name__ == "__main__":
    unittest.main()
