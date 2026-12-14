"""Export and verify the portable accumulated M2 timing evidence."""
import argparse
import gzip
from hashlib import sha256
import json
from math import fsum, isclose
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

from fw_m2_refresh_export import add, encoded, portable_record
from fw_successor_benchmark import ORDER, SOURCE_AVL_SHA256


SOURCE = "9b95875c79dab277daeb6aa4ade9e1be19733103"
FILES = {
    "tools/fw_m2_accumulated_benchmark.py": "benchmark_sha256",
    "tools/fw_successor_benchmark.py": "helper_sha256",
    "docs/studies/fw-integration/m2/accumulated-protocol.md": "protocol_sha256",
    "docs/studies/fw-integration/m0/plan-b19.json": "mission_sha256",
}
REQUIRED = dict(requested_cases=1, scheduled_tasks=1, native_invocations=1, operating_points=1,
                retries=0, lifting_line_attempts=0, trim_iterations=4)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_samples(trace):
    records = [json.loads(line, object_hook=portable_record) for line in trace.read_bytes().splitlines()]
    samples = [row for row in records if "label" in row]
    require(tuple((row["label"], row["arm"]) for row in samples) == ORDER, "Wrong request order")
    require([row["arm"] for row in records if row.get("event") == "startup"] == ["on", "off"],
            "Wrong server startup order")
    return records, samples


def export(source, measurements, target, *, files=FILES, extra_members=None):
    records, samples = load_samples(measurements / "measurements.jsonl")
    seen = {}
    with target.open("xb") as output, gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed:
        with tarfile.open(mode="w", fileobj=compressed) as archive:
            add(archive, seen, "measurements.jsonl", b"".join(map(encoded, records)))
            for name in files:
                add(archive, seen, name, (source / name).read_bytes())
            for name, path in (extra_members or {}).items():
                add(archive, seen, name, path.read_bytes())
            for sample in samples:
                prefix = Path("flying-wing-1/runs") / sample["result"]["run_id"]
                run = measurements / sample["arm"] / prefix
                require((run / "result.json").is_file(), f"Missing committed result in {prefix}")
                for path in sorted(run.rglob("*")):
                    if path.is_file():
                        data = path.read_bytes()
                        if path == run / "result.json":
                            data = encoded(json.loads(data, object_hook=portable_record))
                        add(archive, seen, (prefix / path.relative_to(run)).as_posix(), data)


def curve_rows(design, run_id, case, curve):
    from planeopt.fw_successor_store import read_successor_curve

    curve_id = curve["curve_id"]
    rows = [row for page in range(len(curve["pages"]))
            for row in read_successor_curve(design, run_id, case["case_id"], curve_id, page=page)["rows"]]
    require(len(rows) == curve["rows"], f"Incomplete curve {curve_id}")
    return rows


def max_residual(rows, field, target):
    components = zip(*(row[field] for row in rows), strict=True)
    return max(abs(fsum(values) - expected) for values, expected in zip(components, target, strict=True))


def check_vsm(reference, curves):
    require(reference["status"] == "operating_support_gap", "Unexpected VSM support")
    condition = reference["condition"]
    require(condition["speed_ms"] == 8 and not condition["fins"] and
            condition["elevon_deg"] == condition["thrust_n"] == 0, "Wrong VSM test condition")
    events = reference["events"]
    require(events["local"]["status"] == events["wing"]["status"] == "unresolved"
            and events["local"]["reason"] == "unsupported_state"
            and events["wing"]["reason"] == "sweep_endpoint", "Unjustified VSM event classification")
    counts = reference["counts"]
    require((counts["attempted_states"], counts["supported_states"], counts["native_calls"]) == (9, 4, 17)
            and counts["refinements"] == counts["xfoil_calls"] == counts["lifting_line_calls"] == 0,
            "Unexpected VSM counts")
    lift = curves["vsm-lift-curve"]
    strips = curves["vsm-strips"]
    require(len(lift) == 9 and len(strips) == 576, "Incomplete VSM evidence")
    for index, (sample, supported) in enumerate(zip(lift, (64, 64, 64, 64, 58, 56, 54, 54, 54), strict=True)):
        rows = [row for row in strips if row["sample_id"] == sample["id"]]
        require(len(rows) == 64 and sum(row["operating_supported"] for row in rows) == supported
                and sample["operating_supported"] == (supported == 64), "Wrong VSM strip support")
        previous = lift[index - 1]["id"] if index else None
        require(sample["alpha_deg"] == 2 * index and sample["continuation_parent"] == previous,
                "Wrong VSM sequence or continuation")
        for field in ("force_geometry_n", "moment_about_cg_geometry_nm"):
            require(max_residual(rows, field, sample[field]) < 1e-8, f"VSM closure failed for {field}")
    return [{key: sample[key] for key in ("alpha_deg", "cl", "lift_n", "drag_n", "pitch_nm", "coverage",
                                         "lift_to_weight", "force_residual_n", "moment_residual_nm")}
            for sample in lift]


def verify(root, baseline, *, source=SOURCE, files=FILES):
    from planeopt.fw_successor_store import read_successor_run, read_successor_raw

    records, samples = load_samples(root / "measurements.jsonl")
    manifest = records[0]
    require(manifest["schema_version"] == 1 and manifest["source_revision"] == source
            and manifest["avl_sha256"] == SOURCE_AVL_SHA256 and manifest["affinity"] == list(range(8))
            and set(manifest["math_threads"].values()) == {"1"}, "Benchmark identity changed")
    for name, field in files.items():
        require(sha256((root / name).read_bytes()).hexdigest() == manifest[field], f"Hash mismatch in {name}")
    design = root / "flying-wing-1"
    checked = []
    cruise_reference = None
    lift_reference = None
    for sample in samples:
        result = sample["result"]
        run_id = result["run_id"]
        index = read_successor_run(design, run_id)
        for key in ("bindings", "cases", "geometry", "references", "solver_counts", "status", "raw_artifacts"):
            require(index[key] == result[key], f"Client and index differ in {run_id} at {key}")
        require(all(result["solver_counts"][key] == value for key, value in REQUIRED.items()),
                f"Wrong AVL counts in {run_id}")
        enabled = sample["arm"] == "on"
        binding = index["bindings"]
        require(binding["solver"]["executable_sha256"] == manifest["avl_sha256"]
                and binding["m2"]["mission"]["sha256"] == manifest["mission_sha256"]
                and binding["m2"]["vsm_enabled"] == enabled, f"Wrong bindings in {run_id}")
        events = [entry["event"] for entry in sample["events"]]
        require(sorted(events) == sorted(["geometry", "loads", "avl", "profile"] + (["vsm"] if enabled else [])),
                f"Missing provisional events in {run_id}")
        require(result["status"] == "inconclusive" and
                result["reason_code"] == ("reference_support_gap" if enabled else "vsm_timing_control"),
                f"Wrong terminal status in {run_id}")
        cruise, low_speed = index["cases"]
        require(cruise["status"] == "completed", f"Missing cruise observation in {run_id}")
        loads = cruise["loads"]
        condition = loads["condition"]
        require(condition["fins"] and condition["speed_ms"] == 12 and condition["power_mode"] == "off"
                and condition["day"] == "warm" and condition["workbook_case"] == "pack_forward"
                and condition["mass_level"] == "expected", f"Wrong cruise condition in {run_id}")
        m1_totals = baseline["totals"]
        totals = loads["totals"]
        require(loads["state"] == baseline["state"] and loads["closure"] == baseline["closure"]
                and all(totals[key] == value for key, value in m1_totals.items() if key != "coefficients")
                and all(totals["coefficients"][key] == value
                        for key, value in m1_totals["coefficients"].items()),
                f"Cruise state differs from original and refreshed M1 in {run_id}")
        refs = index["references"]
        avl, profile, vsm = (refs[method] for method in ("avl", "profile", "vsm"))
        require(avl["status"] == profile["status"] == "complete", f"Wrong cruise references in {run_id}")
        require(profile["coverage"]["complete"] and profile["coverage"]["supported_strips"] == 380
                and profile["counts"]["xfoil_attempts"] == profile["counts"]["lifting_line_attempts"] == 0,
                f"Wrong profile coverage in {run_id}")
        curves = {curve["curve_id"]: curve_rows(design, run_id, cruise, curve) for curve in cruise["curves"]}
        native = curves["native-strips"]
        require([row["strip_id"] for row in native] == list(range(1, 381)), "Wrong native strip IDs")
        # M1 parsed CLnorm, cl and cd one column too far to the right.
        for row, key in ((native[0], "first_strip"), (native[-1], "last_strip")):
            old = baseline[key]
            corrected = {"cl_normal", "cl_local", "cd_local"}
            require(all(row[field] == value for field, value in old.items() if field not in corrected)
                    and row["cl_local"] == old["cl_normal"] and row["cd_local"] == old["cl_local"],
                    f"Native end-strip geometry or loads differ from M1 in {run_id}")
        for axes in ("body", "wind"):
            field = f"force_{axes}_n"
            require(max_residual(native, field, loads["totals"][field]) <= loads["closure"]["tolerance_n"],
                    f"AVL force closure failed in {run_id}")
        moment = avl["moment"]
        require(max_residual(curves["avl-strip-moments"], "moment_body_about_reference_nm",
                             moment["body_about_reference_nm"]) <= moment["tolerance_nm"],
                f"AVL moment closure failed in {run_id}")
        budget = profile["drag_budget"]
        require(isclose(fsum(row["profile_drag_n"] for row in curves["profile-strips"]),
                        budget["profile_drag_n"], abs_tol=1e-12)
                and isclose(budget["profile_drag_n"] + budget["trefftz_induced_drag_n"],
                            budget["total_drag_n"], abs_tol=1e-12), "Profile drag closure failed")
        comparable = (curves, profile["coverage"], budget, loads)
        if cruise_reference is None:
            cruise_reference = comparable
        require(cruise_reference == comparable, f"Cruise evidence drifted in {run_id}")
        if enabled:
            vsm_curves = {curve["curve_id"]: curve_rows(design, run_id, low_speed, curve)
                          for curve in low_speed["curves"]}
            lift = check_vsm(vsm, vsm_curves)
            if lift_reference is None:
                lift_reference = lift
            require(lift_reference == lift, f"VSM curve drifted in {run_id}")
        else:
            require(vsm["status"] == "disabled" and not low_speed.get("curves"), "Unexpected VSM control work")
        for raw in index["raw_artifacts"]:
            read_successor_raw(design, run_id, cruise["case_id"], raw["artifact_id"], length=1)
        directory = Path(index["result_path"]).parent
        for name, expected in index["bindings"]["snapshot_hashes"].items():
            require(sha256((directory / "inputs" / name).read_bytes()).hexdigest() == expected,
                    f"Input snapshot mismatch in {run_id}: {name}")
        checked.append(dict(label=sample["label"], arm=sample["arm"], run_id=run_id,
                            evidence_bytes=sum(path.stat().st_size for path in directory.rglob("*") if path.is_file()),
                            raw_artifacts=len(index["raw_artifacts"])))
    return dict(schema_version=1, source_revision=source, solver_calls=0, attempts=checked,
                cruise_profile=cruise_reference[2], vsm_curve=lift_reference)


def replay(archive, checksum, original):
    require(sha256(archive.read_bytes()).hexdigest() == checksum, "Archive checksum mismatch")
    baseline = json.loads(original.read_bytes())[0]
    with TemporaryDirectory() as root, tarfile.open(archive) as bundle:
        bundle.extractall(root, filter="data")
        return verify(Path(root), baseline)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    package = actions.add_parser("export")
    for name in ("source", "measurements", "archive"):
        package.add_argument(name, type=Path)
    check = actions.add_parser("verify")
    check.add_argument("archive", type=Path)
    check.add_argument("sha256")
    check.add_argument("original", type=Path)
    args = parser.parse_args()
    if args.action == "export":
        export(args.source, args.measurements, args.archive)
        print(sha256(args.archive.read_bytes()).hexdigest())
    else:
        print(json.dumps(replay(args.archive, args.sha256, args.original), indent=2))


if __name__ == "__main__":
    main()
