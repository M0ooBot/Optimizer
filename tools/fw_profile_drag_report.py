"""Summarize a saved issue 30 comparison without importing any numerical solvers."""

import argparse
import csv
import json
from math import degrees
from pathlib import Path


TERMS = tuple(f"{out}{axis}" for out in ("CY", "Cl", "Cn") for axis in "bpr")
MODES = {
    "dutch_roll_damping_ratio": "Dutch roll damping",
    "roll_eigenvalue_per_s": "Roll root (1/s)",
    "spiral_eigenvalue_per_s": "Spiral root (1/s)",
    "spiral_time_to_double_s": "Spiral doubling time (s)",
}
CHECKS = ("W6", "W12")
TRIM = ("status", "gap", "alpha_deg", "elevator_deg", "pitch_residual_nm", "normal_residual_n",
        "modeled_drag_n", "profile_drag_n", "thrust_n", "electrical_power_w", "strips")


def _verdict(metrics, check):
    observation = metrics.get(check, {})
    outcome = "/".join(observation.get(k) or "unresolved" for k in ("nominal", "worst"))
    return f"conditional {outcome}" if observation.get("conditional") else outcome


def _variants(case):
    yield "baseline", case["baseline"]["trim"], case["baseline"]["metrics"]
    yield "corrected_raw", case["trim"], case["corrected_raw"]
    yield "combined", case["trim"], case["steps"].get("production", {}).get("metrics", {})


def _rows(cases):
    for key, case in sorted(cases.items()):
        for model, trim, metrics in _variants(case):
            result = dict(case=key, model=model)
            result.update({name: trim.get(name) for name in TRIM})
            moment = trim.get("profile_moment_body_nm")
            result["profile_pitch_nm"] = moment[1] if moment else None
            result["missing_strip_ids"] = " ".join(map(str, trim.get("missing") or []))
            result.update({name: metrics.get(name) for name in ("Clb", "Cnb", "Cnr", *MODES)})
            for check in CHECKS:
                data = metrics.get(check, {})
                result[f"{check}_assessment"] = ("conditional" if data.get("conditional")
                                                else data.get("assessment", "unresolved"))
                for field in ("nominal", "worst"):
                    result[f"{check}_{field}"] = data.get(field) or "unresolved"
            result["W12_failed_edges"] = ", ".join(metrics.get("failed_edges", []))
            # The corrected-raw row only scores the production trim again.
            if model != "corrected_raw":
                result.update(native_calls=trim["native_calls"], elapsed_s=trim["elapsed_s"])
            else:
                result.update(native_calls=0, elapsed_s=None)
            yield {k: f"{v:.10g}" if isinstance(v, float) else v for k, v in result.items()}


def _range(values):
    return f"{min(values):.8g} to {max(values):.8g}" if values else "—"


def _maximum(values):
    return f"{max(values):.6g}" if values else "—"


def _spread(groups):
    return [max(group) - min(group) for group in groups if len(group) >= 2]


def _convergence(cases):
    yield "## Step convergence"
    yield ""
    grids = {name: row["steps"] for case in cases.values() for name, row in case["steps"].items()}
    for label, h in sorted(grids.items(), key=lambda item: item[1]["b"]):
        yield (f"- {label.capitalize()} uses β ±{degrees(h['b']):g}°, p′b/(2V) ±{h['p']:g} "
               f"and r′b/(2V) ±{h['r']:g}.")
    yield ""
    yield ("The range covers all available signed profile increments across cases and step sizes. "
           "The spread is the largest absolute difference between two step sizes on one case. "
           "Sign changes count cases with both positive and negative increments. "
           "The last column compares finite differences of the native AVL loads to the ST derivatives.")
    yield ""
    yield "| Term | Increment range | Cases with ≥2 steps | Max spread | Sign changes | Max absolute AVL FD − ST |"
    yield "|---|---:|---:|---:|---:|---:|"
    for term in TERMS:
        groups, errors = [], []
        for case in cases.values():
            steps = case["steps"].values()
            groups.append([step["increment"][term] for step in steps if term in step["increment"]])
            raw = case.get("raw_ST", {}).get(term)
            if raw is not None:
                errors.extend(abs(step["avl_fd"][term] - raw) for step in steps if term in step["avl_fd"])
        spread = _spread(groups)
        changes = sum(min(g) < 0 < max(g) for g in groups if g)
        limits = _range([value for group in groups for value in group])
        yield f"| {term} | {limits} | {len(spread)} | {_maximum(spread)} | {changes} | {_maximum(errors)} |"
    yield ""
    yield "| Mode | Range across all steps | Cases with ≥2 steps | Max spread |"
    yield "|---|---:|---:|---:|"
    for name, label in MODES.items():
        groups = [[s["metrics"][name] for s in case["steps"].values() if s["metrics"].get(name) is not None]
                  for case in cases.values()]
        spread = _spread(groups)
        limits = _range([value for group in groups for value in group])
        yield f"| {label} | {limits} | {len(spread)} | {_maximum(spread)} |"
    yield ""
    yield "Doubling time applies only to an unstable spiral root. Empty ranges indicate unavailable data."


def _changes(cases):
    for key, case in sorted(cases.items()):
        for check in CHECKS:
            variants = [(name, _verdict(metrics, check)) for name, _, metrics in _variants(case)]
            if len({status for _, status in variants}) > 1:
                yield f"- {key} {check} " + " → ".join(f"{name} {status}" for name, status in variants)
            steps = [(name, _verdict(step["metrics"], check)) for name, step in case["steps"].items()]
            if len({status for _, status in steps}) > 1:
                yield f"- {key} {check} changes with step size. " + ", ".join(f"{k} {v}" for k, v in steps)


def _gaps(cases):
    for key, case in sorted(cases.items()):
        for label, trim in (("baseline", case["baseline"]["trim"]), ("corrected", case["trim"])):
            if trim["status"] != "supported" or trim["missing"]:
                missing = trim["missing"]
                detail = "coverage unknown" if missing is None else f"{len(missing)} missing strips"
                yield f"- {key} {label} trim. {trim['gap'] or 'Coverage gap'} ({detail})"
        if not case["steps"]:
            yield f"- {key} has no signed observations."
        for name, step in case["steps"].items():
            for sign, sample in step["unsupported"].items():
                ids = (sample.get("coverage") or {}).get("missing_strip_ids", [])
                detail = f" (strips {', '.join(map(str, ids))})" if ids else ""
                yield f"- {key} {name} {sign} {sample['reason']}{detail}"
            for check in CHECKS:
                data = step["metrics"][check]
                if data["assessment"] == "unresolved" and data.get("reason"):
                    yield f"- {key} {name} {check} {data['reason']}"


def _summary(report):
    cases = report["cases"]
    old, new = report["baseline"], report["corrected"]
    policy, solver = new["derivative_policy"], new["solver"]
    direction, modes = new["limits"]["lateral_directional"], new["limits"]["lateral_modes"]
    yield f"# {report['fixture'].upper()} cruise comparison"
    yield ""
    scope = "limited run" if report["limit"] else "full roster"
    noun = "case" if len(cases) == 1 else "cases"
    yield f"{len(cases)} {noun} ({scope}), {new['chords']} chordwise panels. See [per-case results](cases.csv)."
    yield ""
    yield (f"W6 requires Cnb ≥ {direction['cn_beta_min']:g}/rad and Clb < 0, with a ±{direction['avl_band']:.0%} band. "
           f"W12 requires Dutch roll damping ≥ {modes['dutch_roll_damping_min']:g}, a stable roll root and "
           f"spiral doubling time ≥ {modes['spiral_time_to_double_min']:g} s if unstable. "
           f"The W12 band is ±{modes['avl_band']:.0%}.")
    yield ""
    yield f"- Fixture revision `{report['fixture_revision']}`"
    for name, data in (("Baseline", old), ("Corrected", new)):
        dirty = " (local changes)" if data["dirty"] else ""
        yield f"- {name} revision `{data['revision']}`{dirty}"
    yield f"- AVL {solver['version']} executable SHA-256 `{solver['executable_sha256']}`"
    yield f"- Model `{policy['model']}` uses {policy['method']}."
    yield ""
    yield "## Verdict changes"
    yield ""
    yield "Each pair is nominal/worst under the same limits. Conditional observations cannot establish a pass."
    yield ""
    yield from list(_changes(cases)) or ["No W6 or W12 verdict changed across models or step sizes."]
    yield ""
    yield "## Support gaps"
    yield ""
    yield from list(_gaps(cases)) or ["All trims and perturbations were supported."]
    yield ""
    yield from _convergence(cases)
    yield ""
    yield "## Runtime"
    yield ""
    yield "| Run | Native calls | Process starts | Native seconds | Summed worker seconds | Wall seconds | Workers |"
    yield "|---|---:|---:|---:|---:|---:|"
    for name, data, study in (("Baseline", old, False), ("Corrected", new, False),
                              ("Corrected including step study", new, True)):
        counts = data["counts_including_step_study" if study else "native_counts"]
        duration = data["summed_worker_elapsed_including_step_study_s" if study else "summed_worker_elapsed_s"]
        wall = "—" if data is new and not study else f"{data['wall_s']:.2f}"
        yield (f"| {name} | {counts['native_invocations']} | {counts['process_starts']} | {counts['native_s']:.2f} "
               f"| {duration:.2f} | {wall} | {data['workers']} |")
    yield ""
    yield ("The corrected run shares each trim between the raw and combined checks. "
           "The CSV charges both to the combined row. Wall time was measured for the complete runs only.")


def write_report(report, output):
    if not report["cases"]:
        raise ValueError("No cruise cases")
    for name in ("limits", "fixture_inputs", "roster_sha256", "dimensions", "solver", "chords"):
        if report["baseline"][name] != report["corrected"][name]:
            raise ValueError(f"Unmatched comparison {name}")
    output.mkdir(parents=True, exist_ok=True)
    rows = list(_rows(report["cases"]))
    summary = "\n".join(_summary(report)) + "\n"
    with (output / "cases.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (output / "convergence.md").write_text(summary, encoding="utf8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    write_report(json.loads(args.comparison.read_text(encoding="utf8")), args.directory)


if __name__ == "__main__":
    main()
