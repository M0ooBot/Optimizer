"""Verify the historical controls and compare the prospective Flow5 supplement."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publication_capture import (FLOW_SCHEMA, M9, PHASES, SCHEMA, digest, mission_hash, relative_file,
                                 require)  # noqa: E402

sys.path.insert(0, str(M9 / "publication"))
import forensics as old  # noqa: E402


STUDY = "fw-m9-publication-pair-recovery-v1"
EXPECTED_PLAN = "4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea"
EXPECTED_MISSION = "934a6d512ed82e1be57368040d8f56331a1fc88231dddab4d3d5b193b4caef68"
OLD_DIAGNOSTICS = {"flow5_files", "flow5_sha256", "vsm_sha256"}
ROLE_CLOCKS = {"deck", "worker", "read"}
ROLES = {"bracket", "direct"}
FLOW_TIMERS_SHA = "13fbb2ca7e6e39f9c5e4a759f1115cb73c0feed749e1432ddf18ec8327824d63"
OBSERVATION_SOURCE_SHA = "b9c71216f7702b39d0406c5afdb4706f46757d7b88293d50f35aae1b66acdd42"
DENSE_EVIDENCE = {"strips", "strip_profile", "strip_rows"}
EXPECTED_WORK = dict(estimates_published=0, logical_cases_accounted=151, logical_cases_dispatched=134,
                     logical_cases_planned=151, native_operating_points_attempted=287,
                     native_operating_points_completed=287, native_processes_reaped=279,
                     native_processes_started=279, native_retries_started=0, native_reuses=1)


def read_sidecar(root, control, verified, expected_overlay):
    root = root.resolve(strict=True)
    outcome = control["outcome"]
    binding = outcome["forensics"]["full_flow5"]
    raw = relative_file(root, "manifest.json").read_bytes()
    manifest = json.loads(raw)
    indexed = manifest["files"]
    require(binding == dict(schema=SCHEMA, manifest_sha256=digest(raw), files=len(indexed),
                            overlay_sha256=expected_overlay)
            and manifest["schema"] == SCHEMA and manifest["historical_flow5_sha256"] == outcome["facts"]["flow5_sha256"],
            "Sidecar differs from its sealed controller binding")
    found = set()
    for path in root.rglob("*"):
        require(not path.is_symlink(), "Sidecar contains a symbolic link")
        if not path.is_dir():
            require(path.is_file(), "Unexpected sidecar file type")
            found.add(path.relative_to(root).as_posix())
    require(found == set(indexed) | {"manifest.json"}, "Sidecar file set differs from the sealed manifest")
    data = {}
    selected_avl = {f"selected_avl/{phase}/{row['worker_attempt_ordinal']}/{filename}": row["native_sha256"][filename]
                    for phase, lineage in verified["lineage"].items() for row in lineage["native_attempts"]
                    for filename in ("airplane.avl", "commands.txt")}
    require(selected_avl and selected_avl == {name: entry["sha256"] for name, entry in indexed.items()
                                             if name.startswith("selected_avl/")},
            "Selected AVL deck and command bytes differ from native lineage")
    for name, entry in indexed.items():
        payload = relative_file(root, name).read_bytes()
        require(entry == dict(bytes=len(payload), sha256=digest(payload)), "Sidecar file failed raw byte verification")
        if not name.startswith(("flow5/", "selected_avl/")):
            if name.startswith("dense/"):
                require(name == f"dense/{entry['sha256']}.json", "Dense object does not match its raw digest name")
            data[name] = json.loads(payload)
    flow, mission = data["flow5.json"], data["mission.json"]
    native = {f"flow5/{phase}/{name}": sha for phase, row in flow["comparisons"].items()
              for name, sha in row["artifacts"].items()}
    require(native and native == {name: entry["sha256"] for name, entry in indexed.items() if name.startswith("flow5/")},
            "Sidecar has missing or extra Flow5 artifacts")
    if control["result"] is not None:
        require(old.strict.canonical(control["result"]["flow5"]) == old.strict.canonical(flow),
                "Full arm Flow5 differs from its structured result")
    return flow, mission, data


def observation_summary(value):
    if isinstance(value, dict):
        return {key: observation_summary(item) for key, item in value.items() if key not in DENSE_EVIDENCE}
    if isinstance(value, list):
        return [observation_summary(item) for item in value]
    return value


def original_references(mission, data, facts):
    cases = {row["case_id"]: row for row in facts["cases"]}
    require(mission["identity"] == mission_hash(mission["identity_data"]), "Mission identity does not reproduce")
    references = {mission["identity"]: "@MISSION@"}
    owners, dense = {}, {}
    for item in mission["records_in_reference_order"]:
        case, alias = item["case_id"], item["shared_from"]
        require(case not in owners and cases[case]["source_case"] == (alias or case), "Invalid ordered source case")
        owners[case] = alias or case
        if alias is not None:
            require(set(item) == {"case_id", "shared_from"}, "Aliased case carries a dense object")
            continue
        raw = data[f"dense/{item['object']}.json"]
        require(raw["id"] == case and raw["observation_hashes"] == item["observation_hashes"]
                and set(item["observation_hashes"]) == {"full", "summary"}
                and mission_hash(raw["state"]) == item["observation_hashes"]["full"]
                and mission_hash(observation_summary(raw["state"])) == item["observation_hashes"]["summary"],
                "Dense observation failed its original identity or hash")
        for basis, sha in raw["observation_hashes"].items():
            references.setdefault(sha, f"@OBSERVATION:{case}:{basis}@")
        dense[case] = raw
    require(owners == {case: row["source_case"] for case, row in cases.items() if row["source_case"] is not None}
            and all(owner in dense for owner in owners.values()), "Sidecar does not cover the strict case evidence")
    expected_dense = {f"dense/{item['object']}.json" for item in mission["records_in_reference_order"]
                      if item["shared_from"] is None}
    require(set(data) == expected_dense | {"flow5.json", "mission.json"}, "Unexpected sidecar record")
    for case, raw in dense.items():
        require(digest(old.strict.canonical(old.strict.physical(raw, references))) == cases[case]["dense_case_sha256"],
                "Dense observation does not match its original strict fact")
    return references, owners, dense


def clocks(row):
    timings, elapsed = row["timings_s"], row["elapsed_s"]
    require(set(timings) == ROLES | {"reconstruction", "artifact_hashes"}
            and all(set(timings[role]) == ROLE_CLOCKS for role in ROLES), "Unexpected Flow5 clock fields")
    values = [timings["reconstruction"], timings["artifact_hashes"]]
    values.extend(timings[role][key] for role in ROLES for key in ROLE_CLOCKS)
    require(old.source.timed_number(elapsed) and all(old.source.timed_number(value) for value in values)
            and sum(values) <= elapsed, "Flow5 clock stages exceed their measured phase interval")
    row["elapsed_s"] = None
    row["timings_s"] = {role: dict.fromkeys(ROLE_CLOCKS) for role in ROLES} | {
        "reconstruction": None, "artifact_hashes": None}


def normalized_flow(raw, mission, owners, dense, verified):
    flow = deepcopy(raw)
    require(flow["schema"] == FLOW_SCHEMA and flow["mission_identity"] == mission["identity"]
            and set(flow["selection"]) == set(flow["comparisons"]) == set(verified["lineage"]) == PHASES,
            "Flow5 phases do not share the captured source identity")
    flow["mission_identity"] = "@MISSION@"
    for phase, selection in flow["selection"].items():
        for row in [*selection["eligible"], selection["selected"]]:
            owner = owners[row["case_id"]]
            require(row["state_id"] == dense[owner]["state"]["state_id"], "Flow5 selection lacks the original dense state")
            row["state_id"] = owner
        compared = flow["comparisons"][phase]
        binding = compared["binding"]
        source = owners[selection["selected"]["case_id"]]
        lineage = verified["lineage"][phase]
        require(source == lineage["source_case_id"] and raw["selection"][phase]["selected"] == lineage["selected"]
                and binding == lineage["comparison_binding"]
                and binding["state_id"] == dense[source]["state"]["state_id"]
                and binding["state_sha256"] == dense[source]["observation_hashes"]["full"],
                "Flow5 binding differs from its exact selected producer")
        raw_role_events = {event["work_id"]: event["at"] for event in verified["events"]
                           if event["event"] == "native_started" and event.get("method") == "flow5"}
        require(raw_role_events[f"flow5.{phase}.bracket"] < raw_role_events[f"flow5.{phase}.direct"],
                "Flow5 bracket and direct process clocks are out of order")
        binding["state_id"] = source
        binding["state_sha256"] = source
        clocks(compared)
        for role in ROLES:
            old.flow_clock(verified, phase, role)
            for filename in old.strict.FLOW_WORKER_FILES:
                compared["artifacts"][f"{role}/{filename}"] = None
    return flow


def checked_control(capture, sidecar, mode, pins, overlay_sha):
    control = old.read_control(capture, mode, *pins)
    outcome = control["outcome"]
    facts = outcome["facts"]
    require(digest(old.strict.canonical(facts)) == outcome["facts_sha256"] and facts["plan_fingerprint"] == EXPECTED_PLAN,
            "Original strict comparison facts do not reproduce")
    require(facts["work"]["actual"] == EXPECTED_WORK, "Unexpected completed B19 work counts")
    verified = old.verify_forensics(control)
    require(not verified["incomplete_channels"] and verified["vsm_bound"], "Historical forensic channel is incomplete")
    require(set(verified["workers"]) == {(phase, f"{role}/{name}") for phase in PHASES for role in ROLES
                                          for name in old.strict.FLOW_WORKER_FILES},
            "Expected exactly two Flow5 phases with two returned role payloads each")
    raw, mission, data = read_sidecar(sidecar, control, verified, overlay_sha)
    require(raw["counts"] == dict(cases=2, native_invocations=4, operating_points=12, retries=0)
            and verified["vsm"]["counts"]["native_calls"] == 17, "Unexpected completed Flow5 or VSM counts")
    require(mission["identity_data"]["mission"] == EXPECTED_MISSION, "Unexpected registered B19 mission declaration")
    geometry = [frame["event"] for frame in control["frames"] if frame["record"] == "event"
                and frame["event"].get("milestone") == "geometry"]
    require(len(geometry) == 1 and geometry[0]["observation_id"] == mission["identity_data"]["run_id"] + ":geometry"
            and geometry[0]["source_ids"] == ["geometry"], "Run ID differs from the original client geometry receipt")
    references, owners, dense = original_references(mission, data, facts)
    require(digest(old.strict.canonical(old.strict.physical(raw, references))) == facts["flow5_sha256"],
            "Original whole Flow5 digest could not be reconstructed")
    normalized = normalized_flow(raw, mission, owners, dense, verified)
    return control, verified, raw, mission, normalized


def mask_worker_json(data):
    """Mask only numeric tokens at the six source-proved top-level worker clocks."""
    number = rb"(?:[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)"
    for clock in sorted(old.source.FLOW_SECONDS):
        expression = rb'^(    "' + clock.encode() + rb'": )' + number + rb"(,?\r?)$"
        data, count = re.subn(expression, rb"\g<1>0\g<2>", data, flags=re.MULTILINE)
        require(count == 1, "Worker JSON clock does not match the registered Qt byte layout")
    return data


def compare_controls(left, right):
    first, second = left[0], right[0]
    full, sink = first["outcome"], second["outcome"]
    require(first["deployment"] == second["deployment"], "Controls use different deployment bindings")
    require(full["mode"] == old.strict.PUBLISH and full["published"] is True
            and sink["mode"] == old.strict.SINK and sink["published"] is False and sink["committed_receipt"] is None,
            "The matched pair requires one full publish and one incomplete sink")
    baseline = [{key: value for key, value in arm["facts"].items() if key not in OLD_DIAGNOSTICS} for arm in (full, sink)]
    require(old.strict.canonical(baseline[0]) == old.strict.canonical(baseline[1]),
            "Strict physical, work, native or decision facts differ")
    identities = [arm[3]["identity_data"].copy() for arm in (left, right)]
    run_ids = [identity.pop("run_id") for identity in identities]
    require(run_ids[0] != run_ids[1] and all(old.strict.RUN_PATTERN.fullmatch(run_id) for run_id in run_ids)
            and run_ids[0] == first["result"]["run_id"] and identities[0] == identities[1],
            "Mission identity inputs differ beyond the distinct request IDs")
    require(old.strict.canonical(left[4]) == old.strict.canonical(right[4]), "Flow5 has unregistered object differences")

    changed_artifacts = []
    for phase in sorted(PHASES):
        left_files, right_files = (arm[2]["comparisons"][phase]["artifacts"] for arm in (left, right))
        require(left_files.keys() == right_files.keys(), "Flow5 phase artifact shape differs")
        for name in sorted(left_files):
            if left_files[name] != right_files[name]:
                detail = old.compare_flow_file(phase, name, left[1], right[1])
                require(detail["status"] == "timings_only", "Flow5 artifact has an unregistered byte difference")
                if name.endswith("/worker.json"):
                    require(mask_worker_json(left[1]["workers"][phase, name]) ==
                            mask_worker_json(right[1]["workers"][phase, name]),
                            "Worker JSON differs in bytes outside its six clock tokens")
                changed_artifacts.append(f"{phase}/{name}")

    vsm = old.compare_vsm(left[1], right[1])
    require(vsm["status"] == "timings_only", "VSM contains an unregistered difference")
    left_ns, right_ns = (arm["publication_or_check_ns"] for arm in (full, sink))
    return dict(schema=STUDY, status="matched_registered_parity", eligible_service_timing=False,
                full_publication_ns=left_ns, sink_recheck_ns=right_ns, publication_delta_ns=left_ns - right_ns,
                strict_pair_status="matched" if full["facts"] == sink["facts"] else "rejected",
                whole_flow5_digests_reproduced=True, clock_only_flow5_files=changed_artifacts,
                vsm_clock_difference_count=len(vsm["timings"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arm in ("full", "sink"):
        parser.add_argument(f"--{arm}", required=True, type=Path)
        parser.add_argument(f"--{arm}-sidecar", required=True, type=Path)
        parser.add_argument(f"--{arm}-binding", nargs=2, required=True, metavar=("PLAN_SHA", "AUDIT_SHA"))
    parser.add_argument("--overlay-sha256", required=True)
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    try:
        source_proof = old.source.source_proof(args.git)
        require(source_proof["flow5_ids_and_log"]["sha256"] == FLOW_TIMERS_SHA,
                "Flow5 timer assignments differ from the registered source")
        observation_path = "src/planeopt/fw_results_observation.py"
        old.source.git_bytes(args.git, observation_path, OBSERVATION_SOURCE_SHA, commit=old.source.CORRECTED)
        source_proof["summary_observation"] = dict(commit=old.source.CORRECTED, path=observation_path,
                                                   sha256=OBSERVATION_SOURCE_SHA)
        left = checked_control(args.full, args.full_sidecar, old.driver.FULL, args.full_binding, args.overlay_sha256)
        right = checked_control(args.sink, args.sink_sidecar, old.driver.SINK, args.sink_binding, args.overlay_sha256)
        result = compare_controls(left, right) | {"clock_field_source_pins": source_proof}
    except old.ERRORS as error:
        result = dict(schema=STUDY, status="comparison_rejected", eligible_service_timing=False,
                      rejection=old.source.scalar(str(error)))
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return int(result["status"] != "matched_registered_parity")


if __name__ == "__main__":
    raise SystemExit(main())
