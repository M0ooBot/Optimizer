"""Recompute public B06 parent and washout-variant bindings without a solver."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from planeopt.fw_successor_routine_plan import plan_routine
from planeopt.mvp_evaluate import _read_bound_inputs
from tools.fw_m7_workflow import B06_COMMIT, screen_request, verify_staged_b06


def resolve(root, revision):
    design = root / "designs/flying-wing-1"
    bound = _read_bound_inputs(design, revision, None, None, root / "catalog", "auto")
    request = screen_request(revision, True, 5)
    plan = plan_routine(bound, revision, declaration=request["arguments"]["mission_declaration"],
                        workers=5, memory_mib=8192, flow5_available=False, vsm_available=True)
    mission = plan.mission
    definition = json.loads((design / "geometry" / revision / "definition.json").read_bytes())
    primary = mission["primary"]
    station_ids = [mission["forward"], mission["aft"]]
    places = {row["id"]: row for row in primary["placements"]}
    return dict(
        revision=revision, washout_deg=definition["wing"]["washout_deg"],
        solver_free_plan_sha256=plan.preview["plan_fingerprint"], sections_sha256=bound.hashes["sections.json"],
        input_sha256=mission["source_hashes"], method="stock-direct-v1", uncut_installation=mission["installation"],
        forward_and_aft=[places[key] for key in station_ids],
        expected_atmosphere=primary["atmosphere"], reference=mission["reference"],
        grid_placement_ids=mission["grid"], logical_case_count=len(plan.roster),
        flow5_geometry_qualified=mission["flow5_geometry_qualified"],
        cruise_speed_m_s=mission["cruise"]["speed_m_s"], fast_speed_m_s=mission["fast"]["speed_m_s"],
        launch_speed_m_s=[point["speed_m_s"] for point in mission["launch"]],
        low_speed_m_s=mission["low_speed"]["speed_m_s"],
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("b06_stage", type=Path)
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    root = args.b06_stage.resolve(strict=True)
    verify_staged_b06(args.git, root)
    geometry = root / "reconstruction-b06m7/audit.json"
    audit_bytes = geometry.read_bytes()
    original = resolve(root, "b06")
    variant = resolve(root, "b06m7")
    if (original["input_sha256"]["candidate_manifest"] == variant["input_sha256"]["candidate_manifest"]
            or original["sections_sha256"] == variant["sections_sha256"]
            or any(original["input_sha256"][key] != variant["input_sha256"][key]
                   for key in ("workbook", "intent", "catalog"))):
        raise ValueError("Unexpected B06 parent or variant source binding")
    print(json.dumps(dict(
        schema="fw-m7-b06-rebind-v1", source_commit=B06_COMMIT, planning_workers=5, planning_memory_mib=8192,
        native_calls=0, source_geometry_audit_sha256=sha256(audit_bytes).hexdigest(),
        source_geometry_audit=json.loads(audit_bytes), parent=original, variant=variant,
    ), indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
