"""Summarize committed M4 comparisons and frozen M3 evidence without running a solver.

Usage: python -m tools.fw_m4_results --output RELEASE single=CAMPAIGN [combined=CAMPAIGN ...]
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
from statistics import median

from tools.fw_m3_benchmark_evidence import atomic, encoded, read_blob
from tools.fw_m4_benchmark_comparison import HELD_OUT, attempt_link, audit, measure
from tools.fw_m4_results_review import review


M3 = Path(__file__).resolve().parents[1] / (
    "docs/studies/fw-integration/m3/expanded/requests/expanded-cold"
)
EMPTY_PATCH_SHA256 = hashlib.sha256(b"").hexdigest()
ARCHIVE_PATTERN = re.compile(r"evidence-\d{3,}\.zip")
LOCAL_PATH = re.compile(r"""(?:[A-Za-z]:[\\/]|\\\\|(?<![\w/])/(?:home|mnt|tmp|var|usr|etc|opt|run|private|Users|Windows|dev|root)/)[^\s'";,<>|]*""")
LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_+-]*")
ROUTINE_ROWS = 147


def read_json(path):
    return json.loads(path.read_bytes())


def public(value):
    """Strip absolute local paths in diagnostic strings and nested data."""
    if isinstance(value, dict):
        return {key: public(item) for key, item in value.items()
                if not LOCAL_PATH.search(str(key))}
    if isinstance(value, list):
        return [public(item) for item in value]
    if isinstance(value, str):
        return LOCAL_PATH.sub("[local path]", value)
    return value


def load_committed(folder, *, sample_label=None):
    client = read_json(folder / "client.json")
    archive = (folder / "result.json.gz").read_bytes()
    if hashlib.sha256(archive).hexdigest() != client["result_sha256"]:
        raise ValueError(f"Committed result hash differs for {sample_label or 'M3 reference'}")
    if sample_label is not None and client["label"] != sample_label:
        raise ValueError(f"Client label differs for {sample_label}")
    return client, json.loads(gzip.decompress(archive))


def native_vsm(folder, result):
    key = result["vsm"]["blob"]
    source = result["blob_index"][key]
    if not ARCHIVE_PATTERN.fullmatch(source):
        raise ValueError("Unexpected VSM archive name")
    return json.loads(read_blob(folder, result["blob_index"], key))


def timing_stats(values):
    return (dict(samples=len(values), median=median(values), min=min(values), max=max(values))
            if values else None)


def tally_rows(rows):
    groups = {}
    for row in rows:
        key = row["phase"]
        group = groups.setdefault(key, dict(case_rows=0, calls=Counter(), execution=Counter(),
                                            states=Counter(), profile=Counter(), gaps={}))
        group["case_rows"] += 1
        group["calls"].update(row["counts"])
        group["execution"][row["execution"]] += 1
        group["states"][row["state"]["status"]] += 1
        coverage = row["state"].get("profile", {}).get("coverage") or {}
        if isinstance(coverage.get("supported_strips"), int):
            group["profile"]["cases_reporting_strips"] += 1
            for field in ("supported_strips", "total_strips"):
                group["profile"][field] += coverage[field]
        gap = row["state"].get("gap") or row["dispatch_gap"]
        if gap:
            group["gaps"][row["id"]] = gap
    return groups


def preparation_events(folder):
    events = []
    with (folder / "client-events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            event = json.loads(line)
            if event["event"] == "worker-prepared":
                events.append({key: event[key] for key in ("worker", "elapsed_s", "received_s", "affinity")})
    return events


def sample_record(client, result, vsm, *, arm, round_name, preparation, provenance=None):
    mission = result["mission_result"]
    rows = mission["records"]
    report = mission["report"]
    phases = tally_rows(rows.values())
    timings = {key: value for key, value in client.items() if key.endswith("_s")}
    timings.update({key: value for key, value in result.items()
                    if key in ("flow5_s", "cleanup_s", "partition_s", "verification_s")})
    return dict(
        arm=arm, round=round_name, switches=result["switches"], timing=timings, provenance=provenance,
        result_sha256=client["result_sha256"], mission_identity=mission["identity"],
        resources=client["resources"], pressure=dict(before=client["before_load"], after=client["after_load"]),
        targets=client["targets"], counts=result["counts"], phases=phases,
        scope_intervals=result["scope_intervals"], phase_intervals=result["phase_intervals"],
        critical_path=result["critical_path"], worker_preparation=preparation,
        reservation_summary=result["reservations"],
        routine_measured=result["full_routine_measured"], omitted=mission["omitted"],
        case_rows=len(rows), held_out_visible=sorted(HELD_OUT & rows.keys()),
        vsm=dict(result["vsm"], solver=vsm["solver"], events=vsm["events"]),
        flow5=result["flow5"], requirements=report["requirements"], day_guards=report["day_guards"],
        stability=report["cruise_stability"], grid=report["grid"], installation=report["installation"],
        launch_criteria=report["launch_speed_criterion"],
        case_evidence={key: attempt_link(row, result["evidence"]) for key, row in rows.items()},
        reduction_cases={
            key: dict(execution=row["execution"], estimate=row.get("reduction_estimate") or
                      row["state"].get("reduction_estimate"),
                      powered=row["state"].get("powered_prediction"),
                      status=row["state"]["status"], counts=row["counts"],
                      obligations={name: row["state"].get(name) for name in (
                          "normal_residual_n", "pitch_residual_nm", "axial_excess_n", "thrust_body_n",
                          "thrust_moment_body_nm", "signed_pitch_travel_margin_deg",
                      )}, metrics=measure(row))
            for key, row in rows.items()
            if ("reduction_estimate" in row or "reduction_estimate" in row["state"]
                or "powered_prediction" in row["state"])
        },
    )


def canonical_binding(result):
    mission = result["mission_result"]
    identity = mission["identity_data"]
    solver = identity["solver"]
    tool = solver["solver"]
    executable = tool.get("executable")
    digest = tool.get("executable_sha256")
    if executable is None or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        return identity
    return identity | {"solver": solver | {"solver": tool | {"executable": f"sha256:{digest}"}}}


def with_binding(result, binding):
    return result | {"mission_result": result["mission_result"] | {"identity_data": binding}}


def paired_evidence(first, second, *, historical=False):
    d_result, d_vsm = first
    c_result, c_vsm = second
    direct, candidate = map(canonical_binding, (d_result, c_result))
    left_model, right_model = (item["solver"].get("model_sha256") for item in (direct, candidate))
    comparison_direct = direct
    # The retained M3 installation predates the M4 solver package. Allow a
    # cross-revision numerical comparison while preserving both exact identities.
    if historical and left_model != right_model:
        comparison_direct = direct | {"solver": direct["solver"] | {"model_sha256": right_model}}
    comparison = audit(with_binding(d_result, comparison_direct), with_binding(c_result, candidate),
                       native_vsm=[d_vsm, c_vsm])
    comparison["binding_review"] = dict(
        mode="cross-revision observation" if historical and left_model != right_model else "matching binding",
        executable_identity="SHA-256",
        model_sha256=dict(direct=left_model, candidate=right_model),
        canonical_bindings=dict(direct=direct, candidate=candidate),
    )
    return comparison


def qualification_gaps(samples, expected):
    if len(samples) != 8:
        return ["Requires a cold pair and all three warm pairs"]
    reasons = []
    stamps = [row["provenance"] for row in samples]
    source_keys = ("source_revision", "source_sha256", "tracked_patch_sha256", "inputs_sha256",
                   "mission_sha256", "avl_sha256", "flow5_sha256", "workers", "threads",
                   "flow5_runtime_sha256", "python", "kernel")
    if any(any(stamp[field] != stamps[0][field] for field in source_keys) or
           set(stamp["affinity"]) != set(stamps[0]["affinity"]) for stamp in stamps[1:]):
        reasons.append("Source, fixture, binaries, or execution settings differ between samples")
    if expected and any(not sample_matches_manifest(stamp, expected) for stamp in stamps):
        reasons.append("Sample provenance differs from the frozen campaign manifest")
    if any(stamp["tracked_patch_sha256"] != EMPTY_PATCH_SHA256 or not stamp["tracked_patch_verified"]
           for stamp in stamps):
        reasons.append("Timed samples require a verified empty tracked patch")
    if any(not stamp["timing_host_conformant"] for stamp in stamps):
        reasons.append("Timing host deviates from the prescribed affinity or worker count")
    if any(not row["routine_measured"] or row["case_rows"] != 147 or row["omitted"] or
           sum(phase["execution"].get("declared-gap", 0) for phase in row["phases"].values()) != 16
           for row in samples):
        reasons.append("Routine case ledger incomplete or scope differs")
    if any(not row["vsm"]["counts"].get("native_calls") for row in samples):
        reasons.append("Required VSM evidence missing")
    signatures = [flow5_signature(row["flow5"]) for row in samples]
    if signatures[0] is None or any(signature != signatures[0] for signature in signatures):
        reasons.append("Eligible flow5 diagnostic coverage missing or changed")
    return reasons


def sample_matches_manifest(stamp, manifest):
    binding = manifest["binding"]
    by_manifest = {"mission_sha256": manifest["mission_sha256"], "avl_sha256": manifest["avl_sha256"],
                   "flow5_sha256": manifest["flow5_sha256"], "workers": manifest["workers"],
                   "source_revision": binding["source_revision"], "threads": binding["threads"],
                   "inputs_sha256": binding["fixture_sha256"],
                   "flow5_runtime_sha256": binding["flow5_runtime_sha256"],
                   "python": binding["python"], "kernel": binding["kernel"]}
    manifest_source = binding["source_protocol_sha256"]
    sample_source = stamp["source_sha256"]
    required_sources = manifest_source.keys() - {"pyproject.toml"}
    return (bool(required_sources)
            and all(path in sample_source and manifest_source[path] == sample_source[path]
                    for path in required_sources)
            and ("pyproject.toml" not in sample_source
                 or sample_source["pyproject.toml"] == manifest_source.get("pyproject.toml"))
            and set(stamp["affinity"]) == {int(cpu) for cpu in manifest["cpus"].split(",")}
            and all(stamp[field] == value for field, value in by_manifest.items()))


def flow5_signature(flow):
    required = {"climb", "cruise"}
    selection = flow.get("selection", {})
    comparisons = flow.get("comparisons", {})
    if not flow["enabled"] or set(selection) != required or set(comparisons) != required:
        return None
    signature = {}
    for mode, row in selection.items():
        selected = row.get("selected") or {}
        case_id = selected.get("case_id")
        comparison = comparisons[mode]
        invocations = comparison.get("counts", {}).get("native_invocations", 0)
        if (not isinstance(case_id, str) or not case_id or selected not in row.get("eligible", ())
                or comparison.get("case_id") != case_id or comparison.get("status") != "compared"
                or invocations != 2):
            return None
        signature[mode] = case_id
    return signature


def arm_summary(samples, planned, *, baseline, configuration=None):
    warm_labels = [label for label in planned if label.startswith("warm-")]
    warm = [samples[label] for label in warm_labels if label in samples]
    timing = timing_stats([sample["timing"]["receipt_s"] for sample in warm])
    cold = planned[0]
    result = dict(planned=planned, committed=[label for label in planned if label in samples],
                  pending=[label for label in planned if label not in samples],
                  cold_receipt_s=samples[cold]["timing"]["receipt_s"] if cold in samples else None,
                  warm_receipt_s=timing,
                  service_peak_rss_bytes=timing_stats(
                      [sample["resources"]["peak_sampled_service_tree_rss_bytes"] for sample in warm]),
                  mean_occupied_workers=timing_stats(
                      [sample["resources"]["mean_occupied_workers"] for sample in warm]))
    result["warm_timing"] = {
        field: timing_stats([sample["timing"][field] for sample in warm
                             if isinstance(sample["timing"].get(field), (int, float))])
        for field in sorted({key for sample in warm for key in sample["timing"] if key != "first_s"})
    }
    result["warm_observations"] = {
        field: dict(observed_s=timing_stats([sample["targets"][field]["observed_s"] for sample in warm
                                            if sample["targets"][field]["observed_s"] is not None]),
                    statuses=Counter(sample["targets"][field]["status"] for sample in warm))
        for field in sorted({key for sample in warm for key in sample["targets"]})
    }
    if baseline is not None and len(warm) == len(warm_labels) == 3 and all(
        f"{sample['round']}-{baseline}" in samples for sample in warm
    ):
        references = [samples[f"{sample['round']}-{baseline}"] for sample in warm]
        reference = median(sample["timing"]["receipt_s"] for sample in references)
        change = (timing["median"] / reference - 1) * 100
        result["warm_change_pct"] = change
        cold_pair = [samples[key] for key in (cold, f"cold-{baseline}") if key in samples]
        result["advancement_withheld"] = qualification_gaps([*cold_pair, *warm, *references], configuration)
        result["advancement_band"] = advancement_band(change) if not result["advancement_withheld"] else None
    return result


def advancement_band(change):
    # The architecture defines bands for regressions. A negative change is a speedup.
    if change < 0:
        return "faster"
    if change < 5:
        return "normal variation if evidence is equal"
    if change < 10:
        return "review"
    if change <= 20:
        return "investigate and justify"
    return "resolve or obtain explicit approval"


def campaign_configuration(manifest):
    binding = manifest["binding"]
    configuration = {key: manifest[key] for key in
                     ("schema", "arms", "schedule", "cpus", "workers", "mission_sha256",
                      "avl_sha256", "flow5_sha256")}
    configuration["binding"] = {key: binding[key] for key in (
        "source_revision", "memory_total_bytes", "source_protocol_sha256", "dependency_records",
        "fixture_sha256", "executable_sha256", "python", "kernel", "threads",
    )}
    configuration["binding"]["flow5_runtime_sha256"] = sorted(binding["flow5_runtime_sha256"].values())
    return configuration


def retain_pair(output, label, full, reference, sample):
    destination = f"{label}.json.gz"
    full["results"] = [reference, sample]
    data = gzip.compress(encoded(public(full)), compresslevel=4, mtime=0)
    atomic(output / destination, data)
    return dict(file=destination, sha256=hashlib.sha256(data).hexdigest())


def summarize_campaign(folder, alias, output, m3):
    manifest = read_json(folder / "comparison.json")
    if manifest["schema"] != "fw-m4-native-comparison-v2":
        raise ValueError(f"Unsupported campaign schema for {alias}")
    stamp = campaign_configuration(manifest)
    active = stamp["arms"]
    if not all(LABEL.fullmatch(part) for part in active):
        raise ValueError("Invalid campaign arm name")
    samples, summaries, missing = {}, {}, []
    # A round's direct sample can finish after its candidates. Keep only that round in memory.
    for round_name, order in stamp["schedule"]:
        if round_name not in ("cold", "warm-1", "warm-2", "warm-3"):
            raise ValueError("Invalid campaign round")
        evidence = {}
        for arm in order:
            label = f"{round_name}-{arm}"
            sample_path = folder / label
            if not (sample_path / "client.json").is_file():
                missing.append(label)
                continue
            client, result = load_committed(sample_path, sample_label=label)
            if result["schema"] != "fw-m4-expanded-benchmark-v1":
                raise ValueError(f"Unsupported result schema for {label}")
            spec = active[arm]
            if result["switches"] != spec["switches"] or result["flow5"]["enabled"] != spec["flow5"]:
                raise ValueError(f"Committed result differs from campaign arm for {label}")
            vsm = native_vsm(sample_path, result)
            evidence[arm] = result, vsm
            row = collect_sample(sample_path, client, result, vsm, arm=arm, round_name=round_name)
            row["provenance_matches_manifest"] = sample_matches_manifest(row["provenance"], stamp)
            samples[label] = row
        for arm, pair in evidence.items():
            label = f"{round_name}-{arm}"
            entry = {}
            comparisons = (("m3", m3, "M3 expanded cold"),)
            if arm != "disabled" and "disabled" in evidence:
                comparisons += (("disabled", evidence["disabled"], f"{round_name}-disabled"),)
            for reference, baseline, reference_label in comparisons:
                full = paired_evidence(baseline, pair, historical=reference == "m3")
                assessment = review(full, baseline[0], pair[0])
                entry[reference] = dict(
                    summary=assessment, binding_review=full["binding_review"], **retain_pair(output, f"{alias}-{label}-vs-{reference}", full,
                                                       reference_label, label),
                )
            summaries[label] = entry
    arms = {}
    for arm in active:
        planned = [f"{key}-{arm}" for key, names in stamp["schedule"] if arm in names]
        details = arm_summary(samples, planned, baseline="disabled" if arm != "disabled" else None,
                              configuration=stamp)
        details["release_status"] = release_status(arm, active, details, summaries)
        arms[arm] = details
    recovery = {}
    for folder_item in sorted(folder.glob("recovery-*")):
        if LABEL.fullmatch(folder_item.name) and (folder_item / "client.json").is_file():
            client, _ = load_committed(folder_item, sample_label=folder_item.name)
            recovery[folder_item.name] = {key: client[key] for key in ("receipt_s", "startup_s", "result_sha256")}
    return dict(configuration=stamp, arms=arms, samples=samples, comparisons=summaries,
                pending=missing, recovery_conditioning=recovery)


def release_status(arm, active, details, summaries):
    if not all(spec["flow5"] for spec in active.values()):
        return "diagnostic timing control only"
    if arm == "disabled":
        return "direct reference"
    comparisons = [summaries[label].get("disabled", {}).get("summary") for label in details["committed"]]
    if any(entry and entry["disqualifiers"] for entry in comparisons):
        return "disqualified by committed paired evidence"
    if details["pending"] or not comparisons or any(entry is None for entry in comparisons):
        return "comparison incomplete"
    if any(entry["review_items"] for entry in comparisons):
        return "decision and coverage review required"
    return "no automated gate finding; designer review required"


def collect_sample(folder, client, result, vsm, *, arm, round_name):
    provenance = read_json(folder / "provenance.json")
    provenance = {key: provenance[key] for key in (
        "source_revision", "source_sha256", "tracked_patch_sha256", "timing_host_conformant",
        "utc", "workers", "affinity", "avl_sha256", "flow5_sha256", "inputs_sha256",
        "mission_sha256", "threads", "flow5_runtime_sha256", "python", "kernel",
    )}
    provenance["flow5_runtime_sha256"] = sorted(provenance["flow5_runtime_sha256"].values())
    try:
        patch = gzip.decompress((folder / "tracked.patch.gz").read_bytes())
        provenance["tracked_patch_verified"] = hashlib.sha256(patch).hexdigest() == provenance["tracked_patch_sha256"]
    except (OSError, EOFError):
        provenance["tracked_patch_verified"] = False
    return sample_record(client, result, vsm, arm=arm, round_name=round_name,
                         preparation=preparation_events(folder), provenance=provenance)


def flow5_component_control(folder):
    timing_file = folder / "timing.json"
    timing_bytes = timing_file.read_bytes()
    timing = json.loads(timing_bytes)
    observations = {}
    warm = {"enabled": [], "disabled": []}
    for item in timing["observations"]:
        label = item["label"]
        if not LABEL.fullmatch(label) or label in observations:
            raise ValueError("Invalid flow5 component observation label")
        source = (folder / label / "result.json").read_bytes()
        result = json.loads(source)
        if result["primary_sha256"] != item["primary_sha256"] or result["counts"] != item["counts"]:
            raise ValueError(f"Flow5 component receipt differs from committed result for {label}")
        item = {key: value for key, value in item.items() if key != "request"}
        item["result_sha256"] = hashlib.sha256(source).hexdigest()
        item["native_archive_sha256"] = result.get("native_archive_sha256")
        observations[label] = item
        if label.startswith("warm-"):
            warm["enabled" if result["enabled"] else "disabled"].append(item["client_elapsed_s"])
    return dict(status="archival flow5 component diagnostic only",
                timing_sha256=hashlib.sha256(timing_bytes).hexdigest(), provenance=timing["provenance"],
                observations=observations,
                warm_receipt_s={key: timing_stats(values) for key, values in warm.items()})


def standalone_control(folder, alias, output, m3):
    if (folder / "timing.json").is_file():
        return flow5_component_control(folder)
    if not (folder / "client.json").is_file():
        return dict(status="pending")
    client, result = load_committed(folder)
    if result["schema"] != "fw-m4-expanded-benchmark-v1":
        raise ValueError(f"Unsupported control result schema for {alias}")
    vsm = native_vsm(folder, result)
    sample = collect_sample(folder, client, result, vsm, arm=alias, round_name="standalone")
    pair = {}
    if sample["case_rows"] == 147 and not sample["omitted"]:
        full = paired_evidence(m3, (result, vsm), historical=True)
        pair = dict(m3=dict(summary=review(full, m3[0], result),
                            **retain_pair(output, f"control-{alias}-vs-m3", full, "M3 expanded cold", alias)))
    return dict(status="standalone diagnostic only", sample=sample, comparisons=pair)


def labeled_folders(parser, arguments):
    folders = {}
    for argument in arguments:
        label, separator, folder = argument.partition("=")
        if not separator or not LABEL.fullmatch(label) or label in folders:
            parser.error("Supply unique portable LABEL=DIRECTORY arguments")
        folders[label] = Path(folder)
    return folders


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", nargs="*", metavar="LABEL=DIRECTORY")
    parser.add_argument("--control", action="append", default=[], metavar="LABEL=DIRECTORY",
                        help="Include a standalone committed M4 request as a diagnostic")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--m3", default=M3, type=Path)
    args = parser.parse_args()
    campaigns = labeled_folders(parser, args.campaign)
    controls = labeled_folders(parser, args.control)
    if not campaigns and not controls:
        parser.error("Supply at least one campaign or standalone control")
    args.output.mkdir(parents=True, exist_ok=True)
    m3_client, m3_result = load_committed(args.m3)
    m3 = m3_result, native_vsm(args.m3, m3_result)
    release = dict(schema="fw-m4-release-evidence-v1", m3=dict(
        result_sha256=m3_client["result_sha256"], mission_identity=m3_result["mission_result"]["identity"],
        purpose="Frozen correctness reference; different diagnostic scope, excluded from speed ratios",
    ), campaigns={alias: summarize_campaign(folder, alias, args.output, m3)
                  for alias, folder in campaigns.items()}, standalone_controls={
        alias: standalone_control(folder, alias, args.output, m3) for alias, folder in controls.items()
    })
    safe = public(release)
    atomic(args.output / "release-tables.json", encoded(safe) + b"\n")
    from tools.fw_m4_results_markdown import render

    atomic(args.output / "results.md", render(safe).encode())


if __name__ == "__main__":
    main()
