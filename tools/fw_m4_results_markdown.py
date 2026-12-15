"""Render the designer-facing M4 report from the release tables."""
from collections import Counter


NULL = "—"
TARGETS = ("bound_geometry", "first_aerodynamic", "preliminary_cg_stability",
           "preliminary_low_speed", "complete_routine")


def number(value, digits=2):
    return NULL if value is None else f"{value:.{digits}f}"


def value_range(stats, scale=1):
    if not stats:
        return NULL
    return (f"{number(stats['median'] / scale)} "
            f"[{number(stats['min'] / scale)}, {number(stats['max'] / scale)}]")


def table(lines, headings, rows):
    def format_row(columns):
        values = [str(item).replace("|", "\\|").replace("\n", " ") for item in columns]
        return "| " + " | ".join(values) + " |"

    lines.extend(["", format_row(headings), format_row(["---"] * len(headings))])
    lines.extend(format_row(row) for row in rows)
    lines.append("")


def target_cell(target):
    if not target or target["status"] == "unmeasured":
        return "unmeasured"
    return f"{number(target['observed_s'])}, {target['status']}"


def arm_rows(arms):
    for arm, row in arms.items():
        yield (arm, f"{len(row['committed'])}/{len(row['planned'])}",
               number(row["cold_receipt_s"]), value_range(row["warm_receipt_s"]),
               number(row.get("warm_change_pct")), value_range(row["service_peak_rss_bytes"], 2**30),
               value_range(row["mean_occupied_workers"]), row["release_status"],
               row.get("advancement_band") or NULL)


def sample_rows(samples):
    for label, sample in samples.items():
        timing = sample["timing"]
        resource = sample["resources"]
        yield (label, number(timing["receipt_s"]), number(timing["startup_s"]),
               *(target_cell(sample["targets"].get(name)) for name in TARGETS),
               number(resource["peak_sampled_service_tree_rss_bytes"] / 2**30),
               number(resource["mean_occupied_workers"]), number(resource["mean_busy_logical_cpus"]),
               number(timing["provenance_s"]), number(timing["publication_s"]))


def critical_paths(samples):
    for label, sample in samples.items():
        path = sample["critical_path"]
        gates = path.get("serial_wave_gates", ())
        timing = sample["timing"]
        intervals = {gate["wave"]: gate["end_s"] - gate["start_s"] for gate in gates}
        intervals.update({"flow5 diagnostics": timing.get("flow5_s", 0),
                          "VSM tail": path.get("vsm_tail_s", 0),
                          "evidence verification": timing.get("verification_s", 0),
                          "evidence packaging": timing.get("partition_s", 0),
                          "cleanup": timing.get("cleanup_s", 0)})
        largest = max(intervals, key=intervals.get)
        blocked_gate = max(gates, key=lambda gate: gate["queue_and_preparation_s"], default=None)
        yield (label, largest, number(intervals[largest]), number(intervals.get("roll")),
               number(path.get("vsm_tail_s")), number(timing.get("flow5_s")),
               number(timing.get("partition_s")), number(timing.get("verification_s")),
               number(timing.get("cleanup_s")), blocked_gate["wave"] if blocked_gate else NULL,
               number(blocked_gate["queue_and_preparation_s"] if blocked_gate else None))


def coverage_rows(samples):
    for label, sample in samples.items():
        for phase, row in sample["phases"].items():
            exec_tally = row["execution"]
            calls = row["calls"]
            profile = row["profile"]
            strips = (f"{profile['supported_strips']}/{profile['total_strips']}"
                      if profile.get("total_strips") else NULL)
            yield (label, phase, row["case_rows"], exec_tally.get("dispatched", 0),
                   exec_tally.get("reused", 0), exec_tally.get("declared-gap", 0),
                   exec_tally.get("estimate-only", 0), calls.get("operating_points", 0),
                   calls.get("native_invocations", 0), strips)


def summarize_labels(samples):
    for arm in sorted({sample["arm"] for sample in samples.values()}):
        first = next(label for label, result in samples.items() if result["arm"] == arm)
        yield first, samples[first]


def stability_rows(samples):
    for label, sample in samples:
        for requirement in ("W6", "W12"):
            result = sample["stability"][requirement]
            governor = result["governing"] or {}
            counts = result["counts"]
            yield (label, requirement, counts["fail"], counts["marginal"], counts["pass"],
                   counts["unresolved"], counts["conditional"],
                   governor.get("case_id", NULL), governor.get("quantity", NULL),
                   number(governor.get("margin"), 5), number(governor.get("worst_margin"), 5))


def diagnostic_rows(samples):
    for label, sample in samples:
        vsm = sample["vsm"]
        flow5 = sample["flow5"]
        checks = flow5.get("comparisons", {})
        yield (label, vsm["status"], ", ".join(f"{key} {val}" for key, val in vsm["counts"].items()),
               "enabled" if flow5["enabled"] else "disabled",
               ", ".join(f"{key} {val}" for key, val in flow5["counts"].items()),
               ", ".join(f"{key} {row['status']}" for key, row in checks.items()) or NULL,
               number(sample["timing"]["flow5_s"]))


def pair_rows(comparisons):
    for label, refs in comparisons.items():
        for reference, pair in refs.items():
            review = pair["summary"]
            misses = review["disagreement_counts"]
            cases = sum(not all(row.values()) for row in review["held_out"].values())
            yield (label, reference, misses["applicability"], misses["decision"] - review["nominal_roll_decision_rows"],
                   review["nominal_roll_decision_rows"], misses["coverage"],
                   review["numerical_outside_rows"], review["numerical_availability_rows"],
                   review["numerical_incompatible_rows"],
                   f"{cases}/7", len(review["disqualifiers"]), len(review["review_items"]),
                   f"[Cases]({pair['file']})")


def selected_findings(lines, comparisons):
    examples = {}
    for sample, refs in comparisons.items():
        for ref, pair in refs.items():
            summary = pair["summary"]
            for issue in summary["disqualifiers"]:
                key = (ref, sample.split("-", 1)[-1] if sample.startswith("cold-") else sample.split("-", 2)[-1],
                       issue.get("requirement"), issue.get("reason"))
                examples.setdefault(key, set()).add(issue.get("case_id", "whole request"))
    if examples:
        table(lines, ("Reference", "Arm", "Requirement", "Gate finding", "Cases", "Example"),
              ((ref, arm, req or NULL, reason, len(cases), min(cases))
               for (ref, arm, req, reason), cases in examples.items()))


def roll_rows(comparisons):
    for label, refs in comparisons.items():
        if "disabled" not in refs:
            continue
        roll = refs["disabled"]["summary"]["roll"]
        if not roll["nominal_estimate_only_cases"] and not roll["governing_changed"]:
            continue
        direct = roll["direct"][0] if roll["direct"] else (None, NULL)
        trial = roll["candidate"][0] if roll["candidate"] else (None, NULL)
        yield (label, roll["direct_settings"], roll["candidate_direct_settings"],
               len(roll["nominal_estimate_only_cases"]), *roll["direct_operating_points"],
               f"{direct[1]} ({number(direct[0])}°)", f"{trial[1]} ({number(trial[0])}°)",
               (roll["candidate_governor_baseline_rank"] or [NULL])[0],
               "yes" if roll["direct_governing_case_measured"] else "no")


def roll_estimator_rows(comparisons):
    for label, refs in comparisons.items():
        if "disabled" not in refs:
            continue
        estimator = refs["disabled"]["summary"]["roll"]["estimator"]
        if not estimator["cases"]:
            continue
        for metric, stats in estimator["metrics"].items():
            observed = stats["statuses"]
            selected = stats["selected_statuses"]
            yield (label, metric, number(stats["max_abs_difference"], 5), stats["case_id"] or NULL,
                   number(stats["allowance_deg"]), f"{observed.get('within', 0)} within / "
                   f"{observed.get('outside', 0)} outside", f"{selected.get('within', 0)} within / "
                   f"{selected.get('outside', 0)} outside",
                   sum(observed.get(field, 0) for field in ("missing", "added", "incompatible")))
        margin = estimator["travel_margin_error"]
        yield (label, "travel_margin_deg", number(margin["max_abs_difference"], 5),
               margin["case_id"] or NULL, NULL, NULL, NULL, NULL)


def roll_speed_rows(comparisons):
    for label, refs in comparisons.items():
        if "disabled" not in refs:
            continue
        for group in refs["disabled"]["summary"]["roll"]["estimator"]["by_speed"].values():
            governors = group["governors"]
            yield (label, group["speed_m_s"], f"{group['selected']}/{group['cases']}",
                   *(f"{governor['case_id'] or NULL} ({number(governor['margin_deg'], 5)}°)"
                     for governor in (governors["direct_matrix"], governors["estimates"], governors["candidate_direct"])),
                   "yes" if group["governor_measured"] else "no")


def experiment_rows(comparisons):
    for label, refs in comparisons.items():
        if "disabled" not in refs:
            continue
        stats = refs["disabled"]["summary"]
        for context, row in stats["variations"].items():
            yield (label, f"Variation {context}",
                   f"{len(row['seeded_cases'])}/{row['rows']} direct initial-angle seeds",
                   row["operating_points"]["direct"], row["operating_points"]["candidate"])
        if any(row["estimate"] for row in stats["grid"].values()):
            tally = Counter(row["execution"] for row in stats["grid"].values())
            estimates = Counter(row["estimate"].get("status", "unknown") for row in stats["grid"].values()
                                if row["estimate"])
            details = ", ".join(f"{count} {name}" for name, count in sorted(estimates.items()))
            yield (label, "Discrete CG", details + f"; {tally.get('estimate-only', 0)} estimate-only",
                   NULL, NULL)
        for mode, row in stats["powered"].items():
            yield (label, f"Powered {mode}",
                   ", ".join(f"{count} {name}" for name, count in sorted(row["outcomes"].items())),
                   row["calls"]["direct_operating_points"], row["calls"]["candidate_operating_points"])


def governor_rows(comparisons):
    for label, refs in comparisons.items():
        for ref, report in refs.items():
            result = report["summary"]
            for req, item in result["stability"].items():
                if not item["changed"]:
                    continue
                for key, rows in item["rankings"].items():
                    yield (label, ref, req, key, *(f"{side['rank'] or NULL} / "
                                                   f"{number((side['limiting'] or {}).get('worst_margin'), 5)}"
                                                   for side in (rows["direct"], rows["candidate"])))
            for req, item in result["requirements"].items():
                if item["governing_changed"]:
                    for case_id, rows in item["rankings"].items():
                        yield (label, ref, req, case_id,
                               *(f"{side.get('rank', NULL)} / {number(side.get('worst_margin'), 5)}"
                                 for side in (rows["direct"] or {}, rows["candidate"] or {})))


def render(release):
    lines = [
        "# M4 native comparison results", "",
        "The expanded B19 roster contains 147 case rows, including 16 declared dispatch gaps and "
        "seven held-outs. Completed requests can retain unresolved physics. The results use the "
        "original section table and uncut installation. W5, W7, P1, W9 and W10 remain open. "
        "W9 requires the installed CAD and 15 mm propeller-disc clearance after cutting.", "",
        "The frozen M3 expanded request is a cross-revision correctness reference. The package digests "
        "are retained independently and the comparison does not establish cache compatibility. "
        "Its diagnostic workload differs "
        "from the M4 routine comparison. Flow5 checks selected load points and has separate "
        "sensitivity limits. Recurring independent CFD has its own evidence and remains outside "
        "routine dispatch, timing and scoring.", "",
        "See the [release tables](release-tables.json) for content hashes, preparation, critical-path "
        "waits, pressure, reservations, case and native-attempt links, day guards, and unresolved states.",
    ]
    for alias, section in release["campaigns"].items():
        config = section["configuration"]
        samples = section["samples"]
        examples = list(summarize_labels(samples))
        comparisons = section["comparisons"]
        lines.extend(["", f"## {alias}", "",
                      f"Source revision `{config['binding']['source_revision']}`. Logical CPUs "
                      f"{config['cpus']} with {config['workers']} workers.",
                      f"{len(samples)} committed, {len(section['pending'])} pending. "
                      f"{len(section['recovery_conditioning'])} separate recovery conditioning requests."])
        deviations = [label for label, sample in samples.items()
                      if not sample["provenance"]["timing_host_conformant"]]
        if deviations:
            lines.extend(["", "Timing host deviations were recorded for " + ", ".join(deviations) + "."])
        if section["pending"]:
            lines.extend(["", "Pending samples include " + ", ".join(section["pending"]) + "."])
        table(lines, ("Arm", "Samples", "Cold s", "Warm median [range] s", "Observed warm Δ %",
                      "Warm peak sampled RSS GiB", "Mean occupied workers", "Correctness disposition",
                      "Timing band"), arm_rows(section["arms"]))
        for arm, data in section["arms"].items():
            if data.get("advancement_withheld"):
                lines.append(f"{arm} advancement band withheld. " + ". ".join(data["advancement_withheld"]) + ".")
        historical = next((refs["m3"]["binding_review"]["model_sha256"]
                           for refs in comparisons.values() if "m3" in refs), None)
        if historical:
            lines.append(f"M3 solver package `{historical['direct']}`. M4 solver package "
                         f"`{historical['candidate']}`.")
        if not samples:
            continue
        lines.append("Warm medians use the committed samples shown. Paired percentage changes require "
                     "all three warm pairs. Startup is the sampled service startup duration and can "
                     "repeat within that service. Provenance packaging is outside the receipt time.")
        table(lines, ("Sample", "Receipt s", "Startup s", "Geometry ≤10 s", "Aero ≤60 s",
                      "CG and stability ≤90 s", "Low speed ≤150 s", "Routine ≤300 s",
                      "Peak service GiB", "Workers busy", "Mean busy CPUs", "Provenance s",
                      "Result publication s"), sample_rows(samples))
        table(lines, ("Sample", "Longest measured path stage", "Stage s", "Roll wave s",
                      "VSM tail s", "Flow5 s", "Evidence packaging s", "Verification s", "Cleanup s",
                      "Largest wave wait", "Queue and preparation s"), critical_paths(samples))
        table(lines, ("Sample", "Phase", "Rows", "Dispatched", "Reused", "Declared gaps",
                      "Estimate only", "AVL states", "Native invocations", "Supported strips"),
              coverage_rows(dict(examples)))
        lines.append("Phase counts and stability below use the first committed sample per arm. "
                     "Every repeat and its case evidence appear in the release tables.")
        table(lines, ("Sample", "Check", "Fail", "Marginal", "Pass", "Unresolved", "Conditional",
                      "Governing case", "Metric", "Nominal margin", "Worst margin"),
              stability_rows(examples))
        table(lines, ("Sample", "VSM", "VSM calls", "Flow5", "Flow5 calls", "Selected outcomes", "Flow5 s"),
              diagnostic_rows(examples))
        table(lines, ("Sample", "Reference", "Applicability differences", "Decision differences", "Nominal roll replacements",
                      "Coverage differences", "Rows outside numerical tolerance", "Rows with added or missing values",
                      "Rows with incompatible values", "Held-outs with differences",
                      "Gate findings", "Review items", "Evidence"), pair_rows(comparisons))
        selected_findings(lines, comparisons)
        roll = list(roll_rows(comparisons))
        if roll:
            lines.append("Nominal selective roll schedules estimate all eligible settings and begin with "
                         "12 direct commands. Estimate-only settings stay visible. A missed governing "
                         "direct setting disqualifies the trial even when its row still has an estimate.")
            table(lines, ("Sample", "Direct settings", "Candidate direct", "Estimate only", "Direct AVL states",
                          "Candidate AVL states", "Direct governor", "Candidate governor",
                          "Candidate baseline rank", "Direct governor measured"), roll)
        estimates = list(roll_estimator_rows(comparisons))
        if estimates:
            lines.append("The estimator comparison uses the direct AVL probe at the balanced roll command for "
                         "incidence. It includes both scheduled direct checks and estimate-only settings. Raw paired "
                         "case tables retain the original top-level fields and their availability flags.")
            table(lines, ("Sample", "Estimator quantity", "Maximum absolute error °", "Case", "Tolerance °",
                          "All estimates", "Estimates selected for direct checks", "Incomparable rows"), estimates)
            table(lines, ("Sample", "Speed m/s", "Checked / total", "Disabled matrix governor",
                          "Estimated governor", "Candidate measured governor", "Disabled governor measured"),
                  roll_speed_rows(comparisons))
        changes = list(governor_rows(comparisons))
        if changes:
            table(lines, ("Sample", "Reference", "Requirement", "Changed governor",
                          "Baseline rank / worst margin", "Candidate rank / worst margin"), changes)
        experiments = list(experiment_rows(comparisons))
        if experiments:
            table(lines, ("Sample", "Work", "Observed execution", "Direct AVL states", "Candidate AVL states"),
                  experiments)
    controls = release.get("standalone_controls", {})
    if controls:
        lines.extend(["", "## Standalone controls", "",
                      "These requests provide component or correctness evidence and are outside paired timing claims."])
        table(lines, ("Control", "Status", "Case rows", "Receipt s", "Evidence"),
              ((key, row["status"], row.get("sample", {}).get("case_rows", NULL),
                number(row.get("sample", {}).get("timing", {}).get("receipt_s")),
                f"[M3 comparison]({row['comparisons']['m3']['file']})"
                if row.get("comparisons") else NULL) for key, row in controls.items()))
        components = [(label, data) for label, data in controls.items() if "observations" in data]
        if components:
            table(lines, ("Control", "Arm", "Cold s", "Warm median [range] s"),
                  ((label, arm, number(data["observations"].get(f"cold-{arm}", {}).get("client_elapsed_s")),
                    value_range(stats))
                   for label, data in components for arm, stats in data["warm_receipt_s"].items()))
    return "\n".join(lines).rstrip() + "\n"
