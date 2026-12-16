"""Prepare and independently verify one stock CANDIDATE plan without dispatch."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from tarfile import TarError
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "transport"), str(HERE.parent / "client")]
import measure  # noqa: E402
import persistent_mcp as transport  # noqa: E402
import reference as ref  # noqa: E402


PLAN_SCHEMA = "fw-m9-stock-candidate-plan-v1"
HANDOFF, SOURCE, CONFIGURATIONS = ref.HANDOFF, ref.SOURCE, ref.CONFIGURATIONS
AFFINITY = {"nominal": list(range(8)), "constrained": list(range(14, 18))}
CAPTURE_FILES = {"request": "request.json", "preview": "response.json", "events": "events.jsonl", "receipt": "receipt.json"}
RESOURCES = {
    "nominal": dict(workers=5, cpu_slots=8, memory_mib=12288, worker_memory_mib=11904,
                    coordinator_memory_mib=384, math_threads_per_worker=1),
    "constrained": dict(workers=2, cpu_slots=2, memory_mib=12288, worker_memory_mib=11904,
                        coordinator_memory_mib=384, math_threads_per_worker=1),
}
COMMON_PREVIEW = ("schema", "engine", "revision", "installation", "reference", "thresholds", "coverage",
                  "gaps", "requirement_gaps", "native_host", "native_availability")
PHYSICAL_FIELDS = ("schema", "engine", "configuration", "revision", "installation", "reference", "thresholds",
                   "opening", "aliases", "cases", "coverage", "gaps", "counts", "work_bounds", "methods",
                   "requirement_gaps", "native_host", "native_availability")
NOMINAL_PHYSICAL = {
    ("b19", "d"): "b8fd177c90f39cd05be849631e08bbc213db21a8396aa7bb285bd16173616509",
    ("b06", "d"): "b9ecd5d3a7e2a492f4f114690c8a12e760a056f08b6452702aa1e68a0f08b1fd",
    ("b19", "r"): "b639af795ae27b356083187fa4e220e875dd764bdc46c2a5889355cb05b0395a",
}
MODEL_BINDINGS_SHA = "12851acb60715828259a9e9b99255f26e982ba5e421d56bb307887c1f54b5edd"
COMMON_WORK_BOUNDS = {"logical_cases", "task_dispatches", "native_processes_started", "native_retries_started",
                      "vsm_native_invocations", "vsm_method_retries", "max_native_operating_points", "trim_states_per_case",
                      "direct_evaluations_per_roll", "flow5_selections", "vsm_operating_points"}
READ_ERRORS = (OSError, ValueError, KeyError, AttributeError, TypeError, IndexError, OverflowError, RuntimeError,
               BadZipFile, TarError, subprocess.SubprocessError)


class ControlledParser(ArgumentParser):
    def error(self, _message):
        self.exit(2, "Invalid command arguments. See --help.\n")


def sha_text(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def file_binding(path):
    # Preserve the interpreter symlink's lexical location inside the approved venv.
    return dict(path=str(path.absolute()), sha256=transport.digest(path))


def read_bound(root, binding):
    path = transport.pinned_file(root, binding)
    raw = path.read_bytes()
    ref.require(ref.digest(raw) == binding["sha256"], "Candidate artifact changed while reading")
    return raw


def load_slot(root, slot):
    request_raw, preview_raw = (read_bound(root, slot[key]) for key in ("request", "preview"))
    return request_raw, preview_raw, json.loads(request_raw), json.loads(preview_raw)


def validate_deployment_files(root, arm):
    ref.require(set(arm) == {"configuration", "method", "server_python", "wheel", "dependency_paths",
                            "package_model_sha256", "stock_executable", "flow5"}, "Unexpected candidate deployment fields")
    ref.require(arm["method"] == transport.STOCK_METHOD and arm["package_model_sha256"] == ref.MODEL
                and arm["wheel"]["sha256"] == ref.WHEEL and arm["stock_executable"]["sha256"] == ref.STOCK,
                "Deployment differs from the exact public stock candidate")
    flow = arm["flow5"]
    ref.require(flow["worker"]["sha256"] == ref.FLOW5_WORKER and len(flow["libraries"]) == 3
                and {Path(item["path"]).name: item["sha256"] for item in flow["libraries"]} == ref.FLOW5_LIBRARIES,
                "Candidate Flow5 worker or library pins differ")
    binaries = [arm["server_python"], arm["stock_executable"], flow["worker"]]
    for binding in binaries:
        artifact = transport.pinned_file(root, binding)
        ref.require(os.name != "posix" or os.access(artifact, os.X_OK), "An approved candidate executable is not executable")
    for binding in [arm["wheel"], *flow["libraries"]]:
        transport.pinned_file(root, binding)
    return transport.dependency_entries(transport.pinned_file(root, arm["dependency_paths"]))


def validate_preview_capture(root, arm, dependencies, request, preview, slot):
    raw_request, raw_events, raw_receipt = (read_bound(root, slot["preview_capture"][key])
                                            for key in ("request", "events", "receipt"))
    expected = {**request, "arguments": {**request["arguments"], "preview": True}}
    receipt, preview_request = json.loads(raw_receipt), json.loads(raw_request)
    experiments = [] if arm["configuration"] == CONFIGURATIONS["d"] else [CONFIGURATIONS["r"]]
    ref.require(preview_request == expected and receipt["request_sha256"] == ref.digest(raw_request)
                and receipt["response_sha256"] == slot["preview"]["sha256"] and receipt["source_roots"] == []
                and receipt["dependency_roots"] in ([], dependencies)
                and Path(receipt["server_python"]) == transport.pinned_file(root, arm["server_python"])
                and receipt.get("routine_experiments", []) == experiments, "Preview receipt or arm deployment differs")
    ref.require(raw_events.endswith(b"\n"), "Preview event stream was truncated")
    events = measure.decode(raw_events)
    measure.client_envelope(events, receipt, preview_request)
    ref.require([event["event"] for event in events] == ["submitted", "plan_ready"],
                "The bound preview requires only the submitted and plan-ready events")
    audit = measure.validate_events(events, request, preview, None)
    ref.require(not audit["unbound_launch"] and all(value == (len(preview["cases"]) if key == "logical_cases_planned" else 0)
                for key, value in audit["counters"].items()), "Preview work or launch binding differs")


def validate_slot(root, workload, purpose, side, slot, arm, dependencies):
    request_raw, _, request, preview = load_slot(root, slot)
    ref.require(ref.digest(request_raw) == ref.REQUEST_SHA[workload, purpose, side], "Screen request bytes differ from registration")
    preimage = measure.plan_preimage(preview)
    limits = RESOURCES[purpose]
    ref.require(preimage is not None and set(preimage) == {"planner_sha256", "mission_sha256", "configuration", "resource_policy",
                                                         "cases", "work_bounds"}
                and sha_text(preimage["planner_sha256"]) and preimage["mission_sha256"] == ref.MISSION_SHA[workload]
                and preimage["resource_policy"] == limits and all(type(value) is int for value in preimage["resource_policy"].values())
                and preview["schema"] == "fw-routine-preview-v1" and preview["revision"] == workload
                and preview["engine"] == transport.ENGINE and preview["native_host"] == "linux" and preview["native_availability"] == []
                and preview["configuration"] == {"id": CONFIGURATIONS[side], "fingerprint": ref.CONFIGURATION_SHA[side]},
                "Candidate plan fingerprint, resource policy or static configuration differs")
    if purpose == "nominal" and (workload, side) in ref.PLAN_SHA:
        ref.require(preview["plan_fingerprint"] == ref.PLAN_SHA[workload, side], "Nominal published plan fingerprint differs")
    if (workload, side) in NOMINAL_PHYSICAL:
        fields = (*PHYSICAL_FIELDS, "policy") if side == "r" else PHYSICAL_FIELDS
        ref.require(ref.digest(ref.canonical({key: preview[key] for key in fields})) == NOMINAL_PHYSICAL[workload, side],
                    "Published physical preview differs")
    methods = preview["methods"]
    switches = [] if side == "d" else ["powered", "roll"]
    bounds = dict(preview["work_bounds"])
    if side == "r":
        powered = bounds.pop("powered_prediction")
        ref.require(set(powered) == {"direct_points", "electrical_lookups", "local_iterations"}
                    and all(type(value) is int and value >= 0 for value in powered.values())
                    and type(bounds.pop("possible_roll_estimates")) is int, "Reduced preview work cap fields differ")
    ref.require(set(bounds) == COMMON_WORK_BOUNDS and all(type(value) is int and value >= 0 for value in bounds.values()),
                "Candidate work cap fields differ")
    flow_expected = workload == "b19"
    ref.require(methods["avl"] == "stock direct" and methods["lifting_line"] is False and methods["process_reuse"] is False
                and methods["approximation_switches"] == switches and "bare neutral VSM" in methods["methods_used"]
                and ("flow5 thick panel comparison" in methods["methods_used"]) == flow_expected,
                "Candidate method or diagnostic eligibility differs")
    flow = [row for row in preview["cases"] if row["category"] == "flow5"]
    ref.require({row["case_id"] for row in flow} == {"flow5.cruise", "flow5.climb"} and len(flow) == 2
                and all((row["gap"] is None and row["max_native_invocations"] > 0) if flow_expected else
                        (row["reason_code"] == "flow5_geometry_unqualified" and row["max_native_invocations"] == 0)
                        for row in flow), "Flow5 contour eligibility or exclusion differs")
    validate_preview_capture(root, arm, dependencies, request, preview, slot)
    return request, preview


def validate_pair(loaded):
    left, right = loaded["d"][1], loaded["r"][1]
    def physical_rows(preview):
        return [(row["case_id"], row["category"], row["condition"]) for row in preview["cases"]]

    ref.require(all(left[key] == right[key] for key in COMMON_PREVIEW)
                and physical_rows(left) == physical_rows(right)
                and right["work_bounds"]["native_processes_started"] < left["work_bounds"]["native_processes_started"],
                "Candidate pair changed physical roles or lacks the bounded stock reductions")


def validate_plan(path, expected_sha256):
    """Bind one reviewed plan and its exact raw artifacts. No processes start here."""
    raw = path.read_bytes()
    ref.require(sha_text(expected_sha256) and ref.digest(raw) == expected_sha256, "Candidate plan differs from the reviewed digest")
    plan, root = json.loads(raw), path.resolve().parent
    purpose = plan["purpose"]
    ref.require(plan["schema"] == PLAN_SCHEMA and purpose in AFFINITY and plan["cpu_affinity"] == AFFINITY[purpose]
                and all(type(cpu) is int for cpu in plan["cpu_affinity"])
                and plan["handoff"] == dict(name="CANDIDATE", commit=HANDOFF, service_revision=SOURCE)
                and type(plan["transport_timeout_s"]) is int and plan["transport_timeout_s"] == 14_400
                and len(plan["workloads"]) == 1
                and set(plan["arms"]) == set(CONFIGURATIONS), "Candidate plan schema, handoff, scope, affinity or timeout differs")
    workload, = plan["workloads"]
    name = workload["id"]
    ref.require((name, purpose, "d") in ref.REQUEST_SHA and set(workload["arms"]) == set(CONFIGURATIONS)
                and workload["starting_arm"] == ("r" if name == "b06" else "d")
                and ref.digest(ref.canonical(workload["input_hashes"])) == ref.INPUT_MAP_SHA[name],
                "Candidate workload, starting arm or DIRECT input map differs")
    arms = plan["arms"]
    ref.require(all(arms[side]["configuration"] == config for side, config in CONFIGURATIONS.items())
                and {k: v for k, v in arms["d"].items() if k != "configuration"} ==
                    {k: v for k, v in arms["r"].items() if k != "configuration"}, "D and R require an identical deployment")
    dependencies = validate_deployment_files(root, arms["d"])
    loaded = {}
    design_roots, staged = [], []
    for side, slot in workload["arms"].items():
        loaded[side] = validate_slot(root, name, purpose, side, slot, arms[side], dependencies)
        designs, catalog = (transport.resolved_dir(root, slot[key]) for key in ("designs_root", "catalog"))
        design = (designs / loaded[side][0]["arguments"]["design_folder"]).resolve(strict=True)
        ref.require(design.is_dir() and design.parent == designs, "Candidate design folder leaves its stage")
        design_roots.append(designs)
        staged.extend((designs, catalog))
    ref.require(all(not left.is_relative_to(right) and not right.is_relative_to(left)
                    for offset, left in enumerate(staged) for right in staged[offset + 1:])
                and len({path.stat().st_dev for path in staged}) == 1,
                "Candidate arms require disjoint design/catalog stages on the same filesystem")
    validate_pair(loaded)
    return raw, plan, root, design_roots


def wheel_model_sha(wheel):
    value = sha256()
    with ZipFile(wheel) as archive:
        for member in sorted(archive.namelist()):
            path = PurePosixPath(member)
            if (member.endswith("/") or len(path.parts) < 2 or path.parts[0] != "planeopt"
                    or path.parts[1] in {"gui", "report", "cli.py", "__main__.py"} or path.suffix in {".pyc", ".pyo"}
                    or "__pycache__" in path.parts):
                continue
            value.update(path.relative_to("planeopt").as_posix().encode() + b"\0" + archive.read(member) + b"\0")
    return value.hexdigest()


def verify_deployment(plan_path, expected_sha256):
    """Read installed assets and recompute both frozen plans under the installed candidate."""
    _, plan, root, _ = validate_plan(plan_path, expected_sha256)
    arm = plan["arms"]["d"]
    python, wheel, pth = (transport.pinned_file(root, arm[key]) for key in ("server_python", "wheel", "dependency_paths"))
    ref.require(wheel_model_sha(wheel) == ref.MODEL, "Candidate wheel payload does not match the published model identity")
    transport.verify_installed_package(python, wheel, pth)
    env = {**os.environ, **transport.THREADS}
    completed = subprocess.run([str(python), "-I", "-B", str(HERE / "probe.py"), str(plan_path), expected_sha256],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, timeout=90, check=True)
    observed = json.loads(completed.stdout)
    ref.require(observed["model_sha256"] == ref.MODEL and observed["models_sha256"] == MODEL_BINDINGS_SHA
                and observed["vsm_sha256"] == ref.VSM_SHA and observed["vsm_source"] == ref.VSM_SOURCE,
                "Installed profile, model, version or VSM source differs from published CANDIDATE")
    ref.require(observed["input_matches"] == {side: True for side in CONFIGURATIONS}
                and observed["plan_matches"] == {side: True for side in CONFIGURATIONS},
                "Actual staged input hashes or independently recomputed plans differ")
    return {key: observed[key] for key in ("model_sha256", "models_sha256", "vsm_sha256", "vsm_source", "input_matches", "plan_matches")}


def prepared_plan(args):
    common = dict(method=transport.STOCK_METHOD, package_model_sha256=ref.MODEL,
                  server_python=file_binding(args.server_python), wheel=file_binding(args.wheel),
                  dependency_paths=file_binding(args.dependency_paths), stock_executable=file_binding(args.stock_avl),
                  flow5=dict(worker=file_binding(args.flow5_worker), libraries=list(map(file_binding, args.flow5_lib))))
    arms, slots = {}, {}
    for side, config in CONFIGURATIONS.items():
        arms[side] = dict(configuration=config, **common)
        capture = getattr(args, f"{side}_preview")
        bindings = {key: file_binding(capture / filename) for key, filename in CAPTURE_FILES.items()}
        slots[side] = dict(request=file_binding(args.requests / f"{side}-screen.json"), preview=bindings.pop("preview"),
                           preview_capture=bindings, designs_root=str(getattr(args, f"{side}_designs").resolve(strict=True)),
                           catalog=str(getattr(args, f"{side}_catalog").resolve(strict=True)))
    return dict(schema=PLAN_SCHEMA, purpose=args.purpose, handoff=dict(name="CANDIDATE", commit=HANDOFF, service_revision=SOURCE),
                cpu_affinity=AFFINITY[args.purpose], arms=arms, transport_timeout_s=14_400,
                workloads=[dict(id=args.workload, starting_arm="r" if args.workload == "b06" else "d",
                                input_hashes=ref.direct_inputs(args.git, args.workload), arms=slots)])


def write_plan(args):
    ref.require((args.workload, args.purpose, "d") in ref.REQUEST_SHA, "Unsupported workload and purpose")
    ref.require(not args.output.exists(), "Candidate plan output already exists")
    raw = ref.canonical(prepared_plan(args)) + b"\n"
    pin = ref.digest(raw)
    file = NamedTemporaryFile(dir=args.output.resolve().parent, suffix=".json", delete=False)
    candidate = Path(file.name)
    try:
        with file:
            file.write(raw)
        validate_plan(candidate, pin)
        transport.save(args.output, raw)
    finally:
        candidate.unlink()
    return pin


def summary(path, expected_sha256, deployment_probe):
    _, plan, root, _ = validate_plan(path, expected_sha256)
    workload, = plan["workloads"]
    previews = {side: load_slot(root, slot)[3] for side, slot in workload["arms"].items()}
    values = dict(schema="fw-m9-stock-candidate-preflight-v1", passed=True, operator_plan_sha256=expected_sha256,
                  handoff=HANDOFF, source=SOURCE, contract_commit=ref.CONTRACT, model=ref.MODEL,
                  wheel=ref.WHEEL, workload=workload["id"],
                  purpose=plan["purpose"], cpu_affinity=plan["cpu_affinity"], resources=RESOURCES[plan["purpose"]],
                  starting_arm=workload["starting_arm"], eligible_service_timing_pairs=0,
                  arms={side: dict(configuration=preview["configuration"], plan_fingerprint=preview["plan_fingerprint"],
                                   work_bounds=preview["work_bounds"]) for side, preview in previews.items()})
    if deployment_probe:
        values["deployment_probe"] = verify_deployment(path, expected_sha256)
    return values


def main():
    parser = ControlledParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    requests = modes.add_parser("requests", help="Write frozen ordinary screen and preview requests")
    prepare = modes.add_parser("plan", help="Write a new candidate plan binding supplied raw preview captures")
    verify = modes.add_parser("verify", help="Verify a specific plan digest and optionally its installed deployment and stages")
    for command in (requests, prepare):
        command.add_argument("workload", choices=("b19", "b06"))
        command.add_argument("--purpose", choices=AFFINITY, required=True)
        command.add_argument("--output", type=Path, required=True)
        command.add_argument("--git", default="git")
    for option in ("requests", "d-preview", "r-preview", "d-designs", "d-catalog", "r-designs", "r-catalog", "server-python",
                   "dependency-paths", "wheel", "stock-avl", "flow5-worker"):
        prepare.add_argument("--" + option, type=Path, required=True)
    prepare.add_argument("--flow5-lib", type=Path, action="append", required=True)
    verify.add_argument("plan", type=Path)
    verify.add_argument("--expected-plan-sha256", required=True)
    verify.add_argument("--verify-deployment", action="store_true")
    args = parser.parse_args()
    try:
        if args.mode == "requests":
            request_files = ref.requests(args.git, args.workload, args.purpose)
            args.output.mkdir(mode=0o700)
            for name, raw in request_files.items():
                transport.save(args.output / name, raw)
            result = dict(passed=True, request_sha256={name: ref.digest(raw) for name, raw in request_files.items()})
        elif args.mode == "plan":
            pin = write_plan(args)
            result = summary(args.output, pin, deployment_probe=False)
        else:
            result = summary(args.plan, args.expected_plan_sha256, deployment_probe=args.verify_deployment)
    except ref.CandidateMismatch as error:
        result = dict(schema="fw-m9-stock-candidate-preflight-v1", passed=False, issue=str(error))
    except READ_ERRORS:
        result = dict(schema="fw-m9-stock-candidate-preflight-v1", passed=False,
                      issue={"requests": "public_request_binding_failed", "plan": "candidate_plan_construction_failed",
                             "verify": "candidate_plan_or_deployment_preflight_failed"}[args.mode])
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
