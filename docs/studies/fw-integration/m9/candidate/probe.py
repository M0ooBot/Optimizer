"""Use the exact installed candidate's read-only input and planning APIs."""

import json
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parent))
import preflight  # noqa: E402


def same_wire_preview(recomputed, captured):
    """Compare the wire representation, which encodes planner tuples as JSON arrays."""
    return preflight.ref.canonical(recomputed) == preflight.ref.canonical(captured)


def recompute(bound, args, resources, operator, models, native, experiment):
    from planeopt.fw_successor_mission import fingerprint
    from planeopt.fw_successor_optional import plan_optional
    from planeopt.fw_successor_routine_plan import plan_routine
    from planeopt.fw_successor_routine_service import _configuration

    method = _configuration(args["configuration"], operator, native, models, experiment)
    draft = plan_routine(bound, args["candidate_revision"], declaration=args["mission_declaration"],
                         workers=resources["workers"], memory_mib=resources["worker_memory_mib"],
                         flow5_available=native["flow5"] is not None,
                         vsm_available=models["vsm"]["status"] == "available")
    if experiment is not None:
        draft = plan_optional(draft, experiment)
    preview = draft.preview
    geometry = dict(case_id="geometry", category="geometry", operation="geometry", depends_on=[],
                    condition={"model": "uncut", "reference": draft.mission["reference"]}, max_native_invocations=0)
    cases = [geometry, *[row | {"support": "excluded"} if row.get("gap") else row for row in preview["cases"]]]
    work = {**preview["work_bounds"], "logical_cases": len(cases), "task_dispatches": preview["work_bounds"]["task_dispatches"] + 1}
    vsm = next((row for row in cases if row["category"] == "vsm"), None)
    if vsm is not None:
        work["vsm_operating_points"] = vsm["max_native_operating_points"]
        work["max_native_operating_points"] -= work["vsm_operating_points"]
    preimage = dict(planner_sha256=preview["plan_fingerprint"], mission_sha256=fingerprint(draft.mission),
                    configuration=method, resource_policy=resources, cases=cases, work_bounds=work)
    return {**preview, "cases": cases, "work_bounds": work, "configuration": method,
            "gaps": [row for row in preview["gaps"] if "case_id" in row],
            "requirement_gaps": [row for row in preview["gaps"] if "case_id" not in row],
            "resources": {**preview["resources"], **resources}, "plan_fingerprint": fingerprint(preimage),
            "plan_fingerprint_input": preimage, "native_host": native["host"], "native_availability": native["gaps"]}


def probe(path, expected_sha256):
    from planeopt.fingerprint import _package_digest
    from planeopt.fw_successor_optional import optional_policy
    from planeopt.fw_successor_routine_bindings import RoutineServerSettings, model_bindings, native_bindings
    from planeopt.mvp_evaluate import _read_bound_inputs

    _, plan, root, _ = preflight.validate_plan(path, expected_sha256)
    workload, = plan["workloads"]
    models = model_bindings()
    solver = models["vsm"].get("solver", {})
    observed = dict(model_sha256=_package_digest().hex(), models_sha256=preflight.ref.digest(preflight.ref.canonical(models)),
                    vsm_sha256=solver.get("source_sha256"), vsm_source=solver.get("upstream_commit"),
                    input_matches={}, plan_matches={})
    for side, slot in workload["arms"].items():
        arm = plan["arms"][side]
        pin = preflight.transport.pinned_file
        preflight.ref.require(Path(sys.executable) == pin(root, arm["server_python"]), "Candidate probe is outside the bound venv")
        _, _, request, preview = preflight.load_slot(root, slot)
        args = request["arguments"]
        design = preflight.transport.resolved_dir(root, slot["designs_root"]) / args["design_folder"]
        catalog = preflight.transport.resolved_dir(root, slot["catalog"])
        bound = _read_bound_inputs(design, args["candidate_revision"], None, None, catalog, "auto")
        experiment = optional_policy(args["configuration"]) if side == "r" else None
        operator = RoutineServerSettings(
            pin(root, arm["stock_executable"]), preflight.ref.STOCK, pin(root, arm["flow5"]["worker"]),
            tuple(pin(root, binding) for binding in arm["flow5"]["libraries"]),
            experiments=(args["configuration"],) if experiment is not None else (), scheduler="static-v1",
        )
        native = native_bindings(operator, preview=True)
        recomputed = recompute(bound, args, preflight.RESOURCES[plan["purpose"]], operator, models, native, experiment)
        observed["input_matches"][side] = bound.hashes == workload["input_hashes"]
        observed["plan_matches"][side] = same_wire_preview(recomputed, preview)
    return observed


if __name__ == "__main__":
    print(json.dumps(probe(Path(sys.argv[1]), sys.argv[2]), sort_keys=True, allow_nan=False))
