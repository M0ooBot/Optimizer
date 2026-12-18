"""Publish and replay the supplemental M6 cold B19 constrained request."""

import argparse
from collections import Counter
from contextlib import ExitStack
import gzip
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from tools import fw_m4_benchmark as m4, fw_m4_public as public, fw_m5_benchmark as m5
from tools.fw_m3_benchmark_evidence import encoded
from tools.fw_m4_public_redact import Redaction
from tools.fw_m4_public_store import REFERENCE, Store, child
from tools.fw_m5_gates import frozen_outcomes
from tools.fw_m5_report import trace_resources

LABEL = "pressure-cold"
SCHEMA = "fw-m6-pressure-release-v1"
REVISION = "e0b8e9a0ac319bd0de7e3bff5228bb0f85ae5764"
MISSION = "6b30eb251df49c324a8d347178616dcf743378c135107160d801a93b55e68eea"
NOMINAL_REVISION = "4b82da0111121c573bc40477b3a13f21ed8573a7"
NOMINAL_LABEL = "cold-promoted-stock"
# Canonical SHA-256 maps of the source members selected by each frozen M5 harness.
# The pressure extraction omitted docs/studies/fw-integration/m3/vsm-protocol.json.
# It is an M3 standalone input, and every retained pressure member matches REVISION.
SOURCE_MEMBERS = "e835a41fe110c78339f1af0a45aeddbe47cf6df9d152b28f2cf3ad0ddc82ddb3"
NOMINAL_SOURCE_MEMBERS = "d771e789ed6ac66f431eee231d42771fc8feda6f2edbe9f5c8187d0487bd7b90"
MODEL_SHA256 = "4639c538851e226a67e94b6a1a7570fdb9993c39d65065b47bdc1e476da1c59e"
NOMINAL_MODEL_SHA256 = "d1380a5cb403fd447dc7bee720176a819d40fff39afb55d1e7fde525c142e6fd"
FIXTURE_INPUTS = "5023be2ade9f23f0dd918107316c95bc15111363792b79df310ca83c0de4c06d"
CPUS = [14, 15, 16, 17]
WORKERS = 2
MEMORY = 4096
ARM = m5.followup_arms()[m5.PROMOTED_STOCK]


def expected_request(label, cpus, memory):
    return argparse.Namespace(label=label, switches=ARM["switches"], avl_sha256=m4.SOURCE_AVL_SHA256,
                              scheduler=m5.scheduler_settings(ARM, cpu_slots=len(cpus),
                                                              memory_mib=memory, retained=True))


def check_provenance(folder, stamp, result, expected, cpus, workers):
    settings = dict(schema="fw-m4-expanded-provenance-v1", mission_sha256=MISSION,
                    avl_sha256=m4.SOURCE_AVL_SHA256,
                    flow5_enabled=True, flow5_sha256=m4.FLOW5_WORKER_SHA256,
                    affinity=cpus, workers=workers, scheduler=expected.scheduler, switches=expected.switches,
                    threads=dict.fromkeys(m4.THREAD_LIMITS, "1"), source_status=[])
    changed = [key for key, value in settings.items() if stamp.get(key) != value]
    if public.digest(encoded(stamp["inputs_sha256"])) != FIXTURE_INPUTS:
        changed.append("inputs_sha256")
    if changed or gzip.decompress((folder / "tracked.patch.gz").read_bytes()):
        raise ValueError(f"Request provenance differs from the protocol ({', '.join(changed) or 'tracked patch'})")
    solver = result["mission_result"]["identity_data"]["solver"]
    flow5 = result["flow5"]
    if (solver["chordwise_panels"] != 12 or not flow5["enabled"]
            or ("worker_sha256" in flow5 and flow5["worker_sha256"] != m4.FLOW5_WORKER_SHA256)
            or flow5["mission_identity"] != result["mission_result"]["identity"]):
        raise ValueError("Committed solver or flow5 binding differs from the protocol")
    for item in flow5["comparisons"].values():
        row = result["mission_result"]["records"][item["case_id"]]
        binding = item.get("binding")
        if binding is None and item["status"] == "unresolved" and not item["counts"]["native_invocations"]:
            continue
        binding = binding or {}
        if (binding.get("case_id") != item["case_id"] or binding.get("state_id") != row["state"].get("state_id")
                or binding.get("state_sha256") != row["observation_hashes"]["full"]):
            raise ValueError("Flow5 evidence does not bind to the committed AVL observation")


def check_source(folder, result, stamp, sample, *, nominal=False):
    hashes = stamp["source_sha256"].copy()
    if sample is not None:
        for name, (original, portable) in sample["source_changes"].items():
            if hashes.get(name) != portable:
                raise ValueError("Portable source redaction does not match provenance")
            hashes[name] = original
    revision = NOMINAL_REVISION if nominal else REVISION
    source_pin = NOMINAL_SOURCE_MEMBERS if nominal else SOURCE_MEMBERS
    if stamp["source_revision"] != revision or public.digest(encoded(hashes)) != source_pin:
        raise ValueError("Request source differs from the frozen LF archive")
    expected_model = NOMINAL_MODEL_SHA256 if nominal else MODEL_SHA256
    solver = result["mission_result"]["identity_data"]["solver"]
    if solver.get("model_sha256") != expected_model:
        raise ValueError("Request model fingerprint differs from the frozen LF package")
    members = public.source_members(lambda name: child(folder, name).read_bytes(), stamp)
    mission = m4.DEFAULT_MISSION.relative_to(public.ROOT).as_posix()
    if json.loads(members[mission]) != result["mission"]:
        raise ValueError("Committed mission differs from the frozen source declaration")


def load(folder, *, label=LABEL, cpus=CPUS, workers=WORKERS, memory=MEMORY):
    expected = expected_request(label, cpus, memory)
    client = m5.validate_sample(folder, expected=expected)
    result = m4.read_result(folder, client)
    stamp = m4.read_json(folder / "provenance.json")
    check_provenance(folder, stamp, result, expected, cpus, workers)
    return result, client, stamp


def read_vsm(folder, result):
    return json.loads(m4.read_blob(folder, result["blob_index"], result["vsm"]["blob"]))


def report(folder, result, client, stamp):
    records = result["mission_result"]["records"]
    outcomes = result["mission_result"]["report"]
    trace = m4.read_json(folder / "worker-trace.json")
    flow = result["flow5"]["comparisons"]
    normalized = result | {"flow5": result["flow5"] | {"comparisons": {
        phase: {"pitch_discrepancy": False} | row for phase, row in flow.items()
    }}}
    vsm = read_vsm(folder, result)
    return dict(
        label=LABEL, arm=m5.PROMOTED_STOCK, result_sha256=client["result_sha256"],
        mission_identity=result["mission_result"]["identity"],
        model_sha256=result["mission_result"]["identity_data"]["solver"]["model_sha256"],
        bindings={key: stamp[key] for key in (
            "source_revision", "mission_sha256", "inputs_sha256", "avl_sha256", "flow5_sha256",
            "flow5_runtime_sha256", "threads", "workers", "affinity", "scheduler", "switches")},
        admission_is_os_limit=False, protocol_nice=15,
        protocol_only_controls=["cold server", "Linux output filesystem", "process nice"],
        receipt_s=client["receipt_s"], first_s=client["first_s"], stages=client["stages"],
        observed_pool_worker_processes=len({event["worker_pid"] for event in trace["events"]
                                             if event["event"] == "pool_finish"}),
        targets=client["targets"], resources=client["resources"] | trace_resources(trace),
        host_pressure={"before": client["before_load"], "after": client["after_load"]},
        counts={"mission": result["counts"], "vsm": result["vsm"]["counts"], "flow5": result["flow5"]["counts"]},
        coverage={
            "case_count": len(records), "phase_counts": dict(Counter(row["phase"] for row in records.values())),
            "execution_counts": dict(Counter(row["execution"] for row in records.values())),
            "status_counts": dict(Counter(row["state"]["status"] for row in records.values())),
            "grid": outcomes["grid"]["counts"],
            "vsm_states": len(vsm["samples"]),
            "vsm_operating_supported": sum(bool(row["operating_supported"]) for row in vsm["samples"]),
            "flow5": {phase: {key: row.get(key) for key in (
                "case_id", "status", "pitch_discrepancy", "axial_tolerance_crossed", "reason")}
                for phase, row in flow.items()},
            "frozen_outcomes": frozen_outcomes(normalized, vsm),
        },
    )


def read_manifest(release):
    manifest = public.read_json(child(release, "release.json"))
    if manifest.get("schema") != SCHEMA or set(manifest) != {
        "schema", "reference", "chunks", "objects", "sample", "report",
    }:
        raise ValueError("Unsupported constrained request release")
    return manifest


def checked_materialize(store, sample, target, python):
    public.materialize(store, sample, target)
    result, client, stamp = load(target)
    check_source(target, result, stamp, sample)
    replay = public.full_replay(target, python)
    if replay != sample["replay"]:
        raise ValueError("Portable replay differs from the committed original replay")
    return report(target, result, client, stamp)


def check_original(store, raw):
    sample = store.manifest["sample"]
    result, _, stamp = load(raw)
    check_source(raw, result, stamp, None)
    flow, zips, files = public.archive_files(raw, result)
    if (files | zips | flow.keys() != sample["original"].keys()
            or result["blob_index"] != sample["original_blobs"]
            or result["mission_result"]["identity"] != sample["mission_identities"][0]
            or any(public.file_digest(child(raw, name)) != key for name, key in sample["original"].items())):
        raise ValueError("Original request differs from the release inventory")


def publish(raw, release, reference, python):
    if raw.is_relative_to(release) or release.is_relative_to(raw):
        raise ValueError("Original request and release directories must be separate")
    if release.exists():
        raise FileExistsError("Release directory already exists")
    result, _, stamp = load(raw)
    check_source(raw, result, stamp, None)
    release.parent.mkdir(parents=True, exist_ok=True)
    manifest = dict(schema=SCHEMA, reference=public.file_digest(reference / "release.json") if reference else None,
                    chunks={}, objects={})
    with TemporaryDirectory(prefix=".pressure-", dir=release.parent) as scratch:
        staged = Path(scratch) / "release"
        (staged / "chunks").mkdir(parents=True)
        with ExitStack() as stack:
            store = Store(staged, reference, manifest, stack)
            sample, redaction = public.capture(raw, store, python)
            store.flush()
            public.verify_redactions(store, sample, redaction)
            summary = checked_materialize(store, sample, Path(scratch) / LABEL, python)
            redaction.require_no_paths(encoded({"sample": sample, "report": summary}))
            manifest.update(sample=sample, report=summary)
            check_original(store, raw)
            store.commit()
        staged.rename(release)
    return summary


def verify(release, reference, python, *, original=None, output=None):
    if output is not None:
        if output.exists() or output.is_relative_to(release) or release.is_relative_to(output):
            raise ValueError("Materialization requires a new directory separate from the release")
        output.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        store = Store(release, reference, read_manifest(release), stack)
        store.verify()
        if original is not None:
            check_original(store, original)
        scratch = stack.enter_context(TemporaryDirectory(prefix="pressure-replay-", dir=output.parent if output else None))
        target = Path(scratch) / LABEL
        summary = checked_materialize(store, store.manifest["sample"], target, python)
        if encoded(summary) != encoded(store.manifest["report"]):
            raise ValueError("Portable report differs from verified evidence")
        if output is not None:
            target.rename(output)
        return summary


def case_work(result, case_id, row):
    evidence = result["evidence"][case_id]
    return dict(execution=row["execution"], shared_from=row.get("shared_from"),
                counts={key: value for key, value in row["counts"].items() if value and not key.endswith("_s")},
                archived_attempts=len(evidence["attempts"]), missing_native_attempts=len(evidence["missing_native"]))


def case_work_comparison(nominal, constrained):
    first, second = (run["mission_result"]["records"] for run in (nominal, constrained))
    if first.keys() != second.keys():
        raise ValueError("Case work comparison requires matching mission inventories")
    changes = {}
    for case_id in sorted(first):
        before = case_work(nominal, case_id, first[case_id])
        after = case_work(constrained, case_id, second[case_id])
        changed = {key: {"nominal": value, "constrained": after[key]}
                   for key, value in before.items() if value != after[key]}
        if changed:
            changes[case_id] = changed
    return dict(case_count=len(first), changed_case_count=len(changes), changes=changes)


def unresolved_cases(result):
    return {case_id: dict(status=row["state"]["status"], execution=row["execution"], reason=row["state"].get("gap"))
            for case_id, row in result["mission_result"]["records"].items() if row["state"]["status"] != "supported"}


def comparison_inputs(nominal, constrained):
    reports = []
    for run in (nominal, constrained):
        # Source and stock AVL executable digests are checked before replay.
        mission = run["mission_result"]
        identity = mission["identity_data"]
        solver = identity["solver"]
        common = solver | {"model_sha256": None, "solver": solver["solver"] | {"executable": None}}
        reports.append(run | {"mission_result": mission | {"identity_data": identity | {"solver": common}}})
    if (reports[0]["mission_result"]["identity_data"]["solver"]
            != reports[1]["mission_result"]["identity_data"]["solver"]):
        raise ValueError("Verified revisions carry different physical solver or policy bindings")
    return reports


def compare(release, reference, python, nominal):
    base, baseline, stamp = load(nominal, label=NOMINAL_LABEL, cpus=list(range(8)), workers=5, memory=12288)
    check_source(nominal, base, stamp, None, nominal=True)
    nominal_events = [json.loads(line) for line in (nominal / "client-events.jsonl").read_bytes().splitlines()]
    public.check_receipts(base, public.read_json(nominal / "client.json"), nominal_events,
                          public.read_json(nominal / "work-reservations.json"))
    base_replay = public.full_replay(nominal, python)
    with TemporaryDirectory(prefix="pressure-compare-") as scratch:
        pressure = Path(scratch) / LABEL
        report = verify(release, reference, python, output=pressure)
        candidate = m4.read_result(pressure)
        pair = m5.audit_results(comparison_inputs(base, candidate),
                                [read_vsm(nominal, base), read_vsm(pressure, candidate)], experiment=m5.M5_FOLLOWUP)
        redaction = Redaction(stamp)
        redaction.observe(pair)
        return redaction.value(dict(
            schema="fw-m6-pressure-comparison-v1",
            comparison="cross-revision diagnostic",
            timing_comparison=False,
            comparison_only_fields=["solver.model_sha256", "solver.solver.executable"],
            nominal={"label": NOMINAL_LABEL, "result_sha256": baseline["result_sha256"],
                     "source_revision": stamp["source_revision"], "model_sha256": NOMINAL_MODEL_SHA256,
                     "receipt_s": baseline["receipt_s"], "first_s": baseline["first_s"],
                     "targets": baseline["targets"], "replay": base_replay,
                     "counts": {"mission": base["counts"], "vsm": base["vsm"]["counts"], "flow5": base["flow5"]["counts"]},
                     "unresolved_cases": unresolved_cases(base)},
            constrained={"label": LABEL, "result_sha256": report["result_sha256"],
                         "original_result_sha256": read_manifest(release)["sample"]["original"]["result.json.gz"],
                         "source_revision": report["bindings"]["source_revision"], "model_sha256": MODEL_SHA256,
                         "receipt_s": report["receipt_s"], "first_s": report["first_s"], "targets": report["targets"],
                         "counts": report["counts"], "unresolved_cases": unresolved_cases(candidate)},
            release_sha256=public.file_digest(release / "release.json"),
            case_work=case_work_comparison(base, candidate),
            review=pair["review"], disagreements=pair["disagreements"], requirements=pair["requirements"],
            roll=pair["roll"], vsm=pair["vsm"], flow5=pair["flow5"],
        ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default=sys.executable, help="Python used for frozen offline replay")
    references = parser.add_mutually_exclusive_group()
    references.add_argument("--reference", type=Path, default=public.ROOT / REFERENCE)
    references.add_argument("--no-reference", action="store_true")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("publish").add_argument("raw", type=Path)
    commands.add_parser("verify").add_argument("--original", type=Path)
    commands.add_parser("materialize")
    commands.add_parser("compare")
    for command in commands.choices.values():
        command.add_argument("release", type=Path)
    commands.choices["materialize"].add_argument("output", type=Path)
    commands.choices["compare"].add_argument("nominal", type=Path)
    args = parser.parse_args()
    release = args.release.resolve()
    reference = None if args.no_reference else args.reference.resolve()
    if args.action == "publish":
        summary = publish(args.raw.resolve(), release, reference, args.python)
    elif args.action == "compare":
        summary = compare(release, reference, args.python, args.nominal.resolve())
    elif args.action == "materialize":
        summary = verify(release, reference, args.python, output=args.output.resolve())
    else:
        summary = verify(release, reference, args.python, original=args.original)
    print(json.dumps(summary, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
