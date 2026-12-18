"""Reproduce issue 30 on the archived B06 wing, keeping both source trees untouched.

Run with python -m tools.fw_profile_drag_comparison --help. Only the B06 pin is
staged. A separate interpreter imports the unmodified baseline from its own tree.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]
BASELINE = "37fd7dceab75f22e316408363d03e052ad3a37ad"
METRICS = ("dutch_roll_damping_ratio", "roll_eigenvalue_per_s", "spiral_eigenvalue_per_s",
           "spiral_time_to_double_s")
TRIM = ("status", "gap", "alpha_deg", "elevator_deg", "pitch_residual_nm", "normal_residual_n",
        "modeled_drag_n", "thrust_n", "electrical_power_w")


def _write(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf8")


def _git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


def _stage(directory):
    from tools.fw_successor_fixtures import MANIFEST, archive_revision, read_json, verify_pin

    pin, = (pin for pin in read_json(MANIFEST)["sources"] if pin["id"] == "b06")
    directory.mkdir(exist_ok=True, parents=True)
    checkout = directory / pin["id"]
    if not checkout.exists():
        archive_revision(pin, directory)
    verify_pin(pin, checkout)
    return pin["revision"]


def _metrics(checks, values):
    metrics = {name: values.get(name) for name in ("Clb", "Cnb", "Cnr")}
    for name in ("W6", "W12"):
        check = checks.get(name, {})
        evidence = check.get("evidence", {})
        metrics[name] = dict(assessment=check.get("assessment", "unresolved"),
                             conditional=check.get("conditional", False),
                             nominal=evidence.get("expected_status"), worst=evidence.get("worst_status"))
        if name == "W12":
            expected = evidence.get("expected", {})
            metrics.update({key: expected.get(key) for key in METRICS})
            metrics["failed_edges"] = [f"{item['derivative']} {item['relative_change']:+.0%}"
                                        for item in evidence.get("sensitivity", ()) if item["status"] == "fail"]
        if metrics[name]["assessment"] == "unresolved":
            metrics[name]["reason"] = check.get("reason")
    return metrics


def _trim(row):
    state = row["state"]
    profile = state.get("profile") or {}
    coverage = profile.get("coverage", {})
    result = {k: state.get(k) for k in TRIM}
    result.update(profile_drag_n=profile.get("drag_budget", {}).get("profile_drag_n"),
                  profile_moment_body_nm=profile.get("moment_body_about_cg_nm"),
                  strips=coverage.get("total_strips"), missing=coverage.get("missing_strip_ids"),
                  native_calls=row["counts"].get("operating_points", 0),
                  elapsed_s=row["elapsed_s"])
    return result


def _steps(evaluator, batch, row, quantities, third):
    from planeopt.fw_successor_derivatives import derivative_policy, linearize
    from planeopt.fw_successor_mission import _cruise_stability

    def inertia(condition):
        return condition["inertia_kg_m2"]

    state = row["state"]
    raw = _cruise_stability(row, state, quantities, None, inertia, raw_diagnostic=True)
    coefficients = state.get("avl", {}).get("stability", {}).get("coefficients", {})
    result = dict(corrected_raw=_metrics(raw, coefficients), steps={})
    primary = row.get("profile_derivatives")
    if not primary:
        return result
    result["raw_ST"] = primary["raw"]
    settings = {"production": primary["binding"]["policy"], "large": derivative_policy(beta_deg=.5, rate=.010)}
    if third:
        settings["interior"] = derivative_policy(beta_deg=.375, rate=.0075)
    for name, policy in settings.items():
        begin = perf_counter()
        if name == "production":
            evidence, checks = primary, row["checks"]
        else:
            evidence = linearize(evaluator, row["condition"], state, policy=policy, identity=batch["identity"],
                                 trim_sha256=row["observation_hashes"]["full"], producer=row["id"])
            checks = _cruise_stability(row, state, quantities, None, inertia, evidence)
        step = dict(steps=policy["steps"], increment=evidence["increment"],
                    avl_fd=evidence["avl_fd"], counts=evidence["counts"],
                    metrics=_metrics(checks, evidence["combined"]),
                    unsupported={key: dict(reason=sign["reason"], coverage=sign.get("coverage"))
                                 for key, sign in evidence["signs"].items() if sign["reason"]})
        if name != "production":
            step["elapsed_s"] = perf_counter() - begin
        result["steps"][name] = step
    return result


def _measure(offset, *, fixture, avl, baseline, third, limit, chords):
    from planeopt import fw_successor_direct
    from planeopt.fw_successor_mission import build_roster, fingerprint, run_mission
    from planeopt.fw_successor_routine_declaration import mission_from_revision
    from planeopt.mvp_evaluate import _read_bound_inputs

    root = Path(fw_successor_direct.__file__).resolve().parents[2]
    revision = _git(root, "rev-parse", "HEAD")
    dirty = bool(_git(root, "status", "--porcelain", "--", "src/planeopt"))
    if baseline and (revision != BASELINE or dirty):
        raise ValueError("A clean baseline checkout at " + BASELINE + " is required")
    design, catalog = fixture / "designs/fw1-b/flying-wing-1", fixture / "data/catalog"
    bound = _read_bound_inputs(design, "b06", None, None, catalog, "auto")
    mission = mission_from_revision(bound, "b06", None)
    quantities = mission["quantities"]
    roster = [row for row in build_roster(mission) if row["phase"] == "cruise"][:limit][offset:offset + 2]
    if roster[0]["mode"] != "off" or len(roster) == 2 and roster[1]["seed"] != roster[0]["id"]:
        raise ValueError("Expected consecutive power-off and level cruise cases")
    start = perf_counter()
    with fw_successor_direct.DirectEvaluator.from_revision(
        design, "b06", catalog_dir=catalog, avl_command=str(avl), chords=chords,
    ) as evaluator:
        binding = evaluator.mission_bindings
        solver = {key: value for key, value in binding["solver"].items() if key != "executable"}
        batch = run_mission(mission, evaluator, scope=[r["id"] for r in roster], routine=True,
                            quantities=quantities, inertia=lambda condition: condition["inertia_kg_m2"])
        elapsed = perf_counter() - start
        native_counts = evaluator.counts
        cases = {}
        for key, row in batch["records"].items():
            state = row["state"]
            if state.get("loads"):
                solver["version"] = state["loads"]["solver"]["avl_version"]
            result = dict(trim=_trim(row))
            if baseline:
                values = state.get("avl", {}).get("stability", {}).get("coefficients", {})
                result["metrics"] = _metrics(row["checks"], values)
            else:
                result.update(_steps(evaluator, batch, row, quantities, third))
            cases[key] = result
        return dict(revision=revision, dirty=dirty, model_sha256=binding["model_sha256"],
                    profile=binding["profile"], derivative_policy=binding.get("profile_derivatives"),
                    solver=solver, cases=cases, roster_sha256=fingerprint(roster), chords=chords,
                    fixture_inputs=mission["source_hashes"], dimensions=mission["reference"],
                    limits={k: quantities[k] for k in ("lateral_directional", "lateral_modes")},
                    native_counts=native_counts, elapsed_s=elapsed, counts_including_step_study=evaluator.counts,
                    elapsed_including_step_study_s=perf_counter()-start)


def _run(args, *, baseline):
    from planeopt.fw_successor_mission import build_roster, fingerprint
    from planeopt.fw_successor_routine_declaration import mission_from_revision
    from planeopt.mvp_evaluate import _read_bound_inputs

    fixture = args.fixtures.resolve() / "b06"
    bound = _read_bound_inputs(fixture / "designs/fw1-b/flying-wing-1", "b06", None, None,
                               fixture / "data/catalog", "auto")
    mission = mission_from_revision(bound, "b06", None)
    roster = [row for row in build_roster(mission) if row["phase"] == "cruise"][:args.limit]
    measure = partial(_measure, fixture=fixture, avl=args.avl.resolve(), baseline=baseline, third=args.third,
                      limit=args.limit, chords=args.chords)
    start = perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(measure, range(0, len(roster), 2)))
    result = results[0].copy()
    result.update(wall_s=perf_counter() - start, workers=args.workers, roster_sha256=fingerprint(roster),
                  cases={key: case for item in results for key, case in item["cases"].items()})
    for name in ("native_counts", "counts_including_step_study"):
        result[name] = {key: sum(item[name][key] for item in results) for key in result[name]}
    for name in ("elapsed_s", "elapsed_including_step_study_s"):
        result["summed_worker_" + name] = sum(item[name] for item in results)
        del result[name]
    for name in ("revision", "model_sha256", "limits", "fixture_inputs", "dimensions", "solver", "derivative_policy"):
        if any(item[name] != result[name] for item in results):
            raise ValueError(f"Changed {name} during measurement")
    return result


def _compare(old, new):
    for key in ("limits", "fixture_inputs", "roster_sha256", "dimensions", "solver", "chords"):
        if old[key] != new[key]:
            raise ValueError(f"Unmatched comparison {key}")
    if old["cases"].keys() != new["cases"].keys():
        raise ValueError("Cruise rosters differ")
    cases = {}
    for key, row in new["cases"].items():
        cases[key] = dict(baseline=old["cases"][key], **row)
    return dict(cases=cases,
                **{name: {k: v for k, v in run.items() if k != "cases"}
                   for name, run in (("baseline", old), ("corrected", new))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="Clean worktree at " + BASELINE)
    parser.add_argument("--fixtures", type=Path, required=True, help="Parent directory for the B06 archive")
    parser.add_argument("--avl", type=Path, required=True, help="Stock AVL 3.52 executable")
    parser.add_argument("--output", type=Path, required=True, help="Portable JSON report")
    parser.add_argument("--limit", type=int, help="Smoke test only, first N cruise rows")
    parser.add_argument("--chords", type=int, default=12, help="Chordwise panels (12 in production)")
    parser.add_argument("--workers", type=int, default=1, help="Process pool for independent off/level pairs")
    parser.add_argument("--reuse-baseline", type=Path, help="Prior --baseline-only JSON with matching inputs")
    parser.add_argument("--third", action="store_true", help="Also use 0.375 degrees and normalized rates 0.0075")
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[variable] = "1"
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    fixture, baseline, avl = args.fixtures.resolve(), args.baseline.resolve(), args.avl.resolve(strict=True)
    if args.worker:
        _write(args.output, _run(args, baseline=True))
        return
    pin = _stage(fixture)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "baseline.json"
        command = [sys.executable, "-B", str(Path(__file__).resolve()), "--worker", "--baseline", str(baseline),
                   "--workers", str(args.workers), "--chords", str(args.chords),
                   "--fixtures", str(fixture), "--avl", str(avl), "--output", str(path)]
        if args.limit:
            command.extend(["--limit", str(args.limit)])
        if args.reuse_baseline:
            old = json.loads(args.reuse_baseline.read_text(encoding="utf8"))
            if old["revision"] != BASELINE or old["dirty"] or old["fixture_revision"] != pin:
                raise ValueError("Unmatched baseline revision")
        else:
            subprocess.run(command, cwd=baseline, env=dict(os.environ, PYTHONPATH=str(baseline / "src")), check=True)
            old = json.loads(path.read_text(encoding="utf8"))
    if args.baseline_only:
        report = old
    else:
        current = _run(args, baseline=False)
        report = _compare(old, current)
    _write(args.output, dict(report, fixture_revision=pin, fixture="b06", limit=args.limit))


if __name__ == "__main__":
    main()
