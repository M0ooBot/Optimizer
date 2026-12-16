"""Build the recurring M4 CFD comparison without running solvers."""
import argparse
from collections import Counter
from contextlib import ExitStack
from datetime import date
import gzip
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import tarfile

from tools.fw_m4_benchmark_comparison import (
    DECLARATION, HELD_OUT, METRICS, decisions, delta, finite_number, flow5_audit,
    margins, measure, project, roll_governors,
)

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/studies/fw-integration"
CFD = STUDY / "m4/cfd"
M3 = STUDY / "m3/expanded/requests/expanded-cold"
FROZEN = "ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf"
M3_RESULT = "ccd86166cf73b3f2db4f7e6ad73121416a4df3f15e831eb22c29165d8d8310a7"
M3_RELEASE = "6c4237e7efa24b1dcc1ad46b9599b3315a731a4e15223fcdba273124991fc3ae"
ENTRY = "aabc4fddf861416c794e5dd37e722adcf83b7c46"
ENTRY_HASHES = {
    "avl-bare4.tar.gz": "c225d20dfc9666de42aa639d5b0294cd74d363d18236482410e589da896d7b14",
    "span-results.json": "88cf6b2e1bb3a0badacbb802333d3a172715b8a5d02d2ac53473205ad5bdc5a9",
    "replay-inputs.json": "989abfbf46c0a20aebe6c4528afb25acd7583804ea262060f65e34c36bfad9fe",
    "dynamics-results.json": "17d6219bcce7a88e919574b49d02ad621a5ae1ae797a08b921a245e1363251ea",
    "proposed-states.json": "b6d3f764c6f0cf5c95cc23baaf7865cf39bcb840e4ca7d4eb62f47b3d677a3f4",
}
REVIEWED_BARE_REVISION = "608769b07e63153b27e574436b63942ca8b8d9f2"
# The fixed-state M2 recipe bypasses these mission- and reporting-only modules.
MISSION_ONLY = {
    "fw_successor_mission.py", "fw_successor_reduction.py", "fw_successor_reduction_grid.py",
    "fw_successor_reduction_powered.py", "fw_successor_reduction_variations.py",
    "fw_successor_stability_view.py",
}
BARE_METHOD_SHA = "7e08e69cfed6c18e9a0c87e56413b41ec75614b849eee949dea5041f6db17b10"
PHYSICAL = ("alpha_deg", "elevator_deg", "aileron_deg", "pitch_deg", "gamma_deg", "throttle",
            "thrust_n", "thrust_body_n", "thrust_moment_body_nm", "target_cl", "band_offset_deg",
            "required_roll_deg", "available_roll_range_deg", "diagnostic_common_roll_deg")
VERIFIED_PHYSICAL = ("alpha_deg", "elevator_deg", "aileron_deg", "pitch_deg", "gamma_deg",
                     "throttle", "thrust_n", "thrust_body_n", "thrust_moment_body_nm", "required_roll_deg")
LOADS = ("force_body_n", "modeled_force_body_n", "modeled_drag_n", "parent_lift_n",
         "normal_residual_n", "pitch_residual_nm", "axial_excess_n", "roll_residual")
DECLARATION_FIELDS = tuple(field for field in DECLARATION if field != "dispatch_gap")
METHOD_FIELDS = ("inputs_sha256", "mission_sha256", "avl_sha256")


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(value):
    return digest(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def read(path, expected=None):
    data = path.read_bytes()
    if expected is not None and digest(data) != expected:
        raise ValueError(f"Hash mismatch for {path.name}")
    return data


def read_json(path, expected=None):
    return json.loads(read(path, expected))


def link(path, output):
    return Path(os.path.relpath(path.resolve(), output.resolve())).as_posix()


def tar_members(data):
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            if member.isfile():
                name = member.name.removeprefix("./")
                if name in files:
                    raise ValueError(f"Duplicate source archive member {name}")
                files[name] = archive.extractfile(member).read()
    return files


def source_hashes(folder, filename):
    return {name: digest(data) for name, data in tar_members(read(folder / filename)).items()}


def signed_changes(before, after):
    changes = {}
    for key, value in after.items():
        base = before.get(key)
        if finite_number(base) and finite_number(value):
            changes[key] = value - base
        elif (isinstance(base, list) and isinstance(value, list) and len(base) == len(value)
              and all(map(finite_number, [*base, *value]))):
            changes[key] = [new - old for old, new in zip(base, value)]
    return changes


def build_entry(output):
    sources = {name: read(CFD / name, value) for name, value in ENTRY_HASHES.items()}
    bare = tar_members(sources["avl-bare4.tar.gz"])
    span = json.loads(sources["span-results.json"])
    pins = json.loads(sources["replay-inputs.json"])
    hashes = {name: digest(data) for name, data in bare.items()}
    if hashes != pins["current"] or hashes != span["current"]["hashes"] or span["hashes"] != pins["historical"]:
        raise ValueError("Bare case input and result hashes disagree")
    ref, record = (json.loads(bare[name]) for name in ("reference.json", "record.json"))
    dynamics = json.loads(sources["dynamics-results.json"])
    if dynamics["m3_result_sha256"] != M3_RESULT:
        raise ValueError("Independent W12 calculation has a different M3 input")
    current, grids = span["current"]["summary"], span["cfd_native"]
    previous_delta = span["current"]["against_m2"]["differences"][0]
    if any(previous_delta[key] != 0 for key in ("lift_delta_n", "central_delta_pp", "inner_delta_pp")):
        raise ValueError("Bare AVL case differs from the previously reviewed native point")
    return dict(
        revision=ENTRY, paths={name: link(CFD / name, output) for name in ENTRY_HASHES},
        sha256=ENTRY_HASHES, older_cfd_revision=span["source_revision"],
        bare=dict(condition=ref["condition"], state=ref["state"], beta_deg=0., reference=ref["reference"],
                  lattice_sha256=ref["mesh"]["lattice_sha256"], cfd_geometry="bare neutral uncut",
                  solver=project(ref["solver"], ("method", "avl_version", "executable_sha256", "versions")),
                  fixture=record["bindings"]["input_hashes"], current=current, grids=grids,
                  difference_from_cfd={lab: signed_changes(series, current) for lab, series in grids.items()},
                  fine_minus_coarse=span["cfd_grid_delta"], closure_n=span["current"]["closure_n"],
                  difference_from_m2=previous_delta, raw_sha256=hashes, cfd_sha256=pins["historical"],
                  status="compared, absolute lift discrepancy and numerical sensitivity remain open",
                  thresholds=dict(avl_repeat_lift_n=.00010, avl_repeat_share_pp=.02, historical_warning_pp=10)),
        independent_dynamics=dynamics["stability"], entry_trim=dynamics["trim"],
    )


def load_m3(output):
    release = read_json(M3 / "release.json", M3_RELEASE)
    client = read_json(M3 / "client.json", release["files_sha256"]["client.json"])
    if client["result_sha256"] != M3_RESULT:
        raise ValueError("Frozen M3 receipt hash differs")
    result = json.loads(gzip.decompress(read(M3 / "result.json.gz", M3_RESULT)))
    provenance = read_json(M3 / "provenance.json", release["files_sha256"]["provenance.json"])
    return result, provenance, dict(
        publication_revision=FROZEN, source_revision=provenance["source_revision"],
        result_sha256=M3_RESULT, path=link(M3 / "result.json.gz", output), release=link(M3 / "release.json", output),
    )


def validate_basics(run, stamp, patch, frozen, provenance, label):
    if (run["schema"] != "fw-m4-expanded-benchmark-v1" or stamp["schema"] != "fw-m4-expanded-provenance-v1"
            or run["mission"] != frozen["mission"] or patch or stamp["source_status"]
            or digest(patch) != stamp["tracked_patch_sha256"]
            or any(stamp[key] != provenance[key] for key in METHOD_FIELDS)):
        raise ValueError(f"Incompatible campaign binding or changed source tree for {label}")


def matches_project_metadata(data, expected):
    # Git may check out the pinned text file as CRLF. Require an exact digest
    # after converting those line endings only. Source archive members stay exact.
    return digest(data) == expected or (
        b"\r\n" in data and digest(data.replace(b"\r\n", b"\n")) == expected)


def sample_metadata(stamp, client, sources):
    return dict(
        result_sha256=client["result_sha256"], source_revision=stamp["source_revision"],
        source_hashes=sources, tracked_patch_sha256=stamp["tracked_patch_sha256"],
        mission_sha256=stamp["mission_sha256"], avl_sha256=stamp["avl_sha256"],
        flow5_sha256=stamp["flow5_sha256"], receipt_s=client["receipt_s"],
    )


def load_sample(folder, name, manifest, provenance, frozen, output):
    client = read_json(folder / "client.json")
    result = json.loads(gzip.decompress(read(folder / "result.json.gz", client["result_sha256"])))
    prov_raw = read(folder / "provenance.json")
    stamp = json.loads(prov_raw)
    patch = gzip.decompress(read(folder / "tracked.patch.gz"))
    validate_basics(result, stamp, patch, frozen, provenance, folder.name)
    binding, arm = manifest["binding"], manifest["arms"][name]
    if (client["label"] != folder.name or stamp["source_revision"] != binding["source_revision"]
            or stamp["inputs_sha256"] != binding["fixture_sha256"]
            or stamp["switches"] != arm["switches"] or result["switches"] != arm["switches"]
            or stamp["flow5_enabled"] != arm["flow5"] or result["flow5"]["enabled"] != arm["flow5"]
            or stamp["flow5_sha256"] != manifest["flow5_sha256"]
            or stamp["flow5_runtime_sha256"] != binding["flow5_runtime_sha256"]
            or stamp["mission_sha256"] != manifest["mission_sha256"] or stamp["avl_sha256"] != manifest["avl_sha256"]
            or stamp["affinity"] != sorted(map(int, manifest["cpus"].split(",")))
            or stamp["workers"] != manifest["workers"] or stamp["threads"] != binding["threads"]):
        raise ValueError(f"Receipt differs from frozen comparison for {folder.name}")
    sources = source_hashes(folder, "source.tar.gz")
    m4_sources = source_hashes(folder, "m4-source.tar.gz")
    if (sources | m4_sources != stamp["source_sha256"] or sources.keys() & m4_sources.keys()
            or any(stamp["source_sha256"].get(key) != value for key, value in
                   binding["source_protocol_sha256"].items() if key != "pyproject.toml")
            or not matches_project_metadata((ROOT / "pyproject.toml").read_bytes(),
                                            binding["source_protocol_sha256"]["pyproject.toml"])):
        raise ValueError(f"Conflicting archived source hashes in {folder.name}")
    return result, sample_metadata(stamp, client, stamp["source_sha256"]) | dict(
        path=link(folder / "result.json.gz", output), provenance=link(folder / "provenance.json", output),
        provenance_sha256=digest(prov_raw),
    )


def public_source(stack, root, name, provenance, frozen, output):
    from tools.fw_m4_public import check_binding, read_manifest, safe_label
    from tools.fw_m4_public_store import Store

    release_name = safe_label(name)
    publication = read_manifest(root)
    store = Store(root, M3, publication, stack)
    campaign = publication["campaigns"][release_name]
    manifest_key = campaign["metadata"]["comparison.json"]["public"]
    index = link(root / "release.json", output)

    def fetch(label, _name):
        if label not in campaign["samples"]:
            return None
        item = campaign["samples"][label]
        files = item["files"]
        client = check_binding(store, campaign, label, item)
        stamp = json.loads(store.fetch(files["provenance.json"]))
        run = json.loads(gzip.decompress(store.fetch(files["result.json.gz"])))
        patch = gzip.decompress(store.fetch(files["tracked.patch.gz"]))
        validate_basics(run, stamp, patch, frozen, provenance, label)
        source_hashes = dict(stamp["source_sha256"])
        for key, (old, new) in item["source_changes"].items():
            if source_hashes[key] != new:
                raise ValueError(f"Public source transform differs for {label}: {key}")
            source_hashes[key] = old
        return run, sample_metadata(stamp, client, source_hashes) | dict(
            path=index, publication=release_name, sample=label,
            original_result_sha256=item["original"]["result.json.gz"], provenance_sha256=files["provenance.json"],
        )

    return json.loads(store.fetch(manifest_key)), index, manifest_key, fetch


def solver_identity(run, *, cross_revision=False):
    identity = run["mission_result"]["identity_data"]
    solver = dict(identity["solver"])
    if cross_revision:
        # The package fingerprint includes implementation code. Both receipts
        # retain it, but an observational cross-revision comparison can differ.
        solver.pop("model_sha256")
    solver["solver"] = {key: value for key, value in solver["solver"].items() if key != "executable"}
    return project(identity, ("mission", "quantities", "day_stall")) | {"solver": solver}


def bare_reuse(run, source, entry):
    solver = solver_identity(run)["solver"]
    bare = entry["bare"]
    method_files = {name: value for name, value in source["source_hashes"].items()
                    if name.startswith("src/planeopt/") and Path(name).name not in MISSION_ONLY}
    method_hash = fingerprint(method_files)
    verified = (
        method_hash == BARE_METHOD_SHA and source["source_revision"] == REVIEWED_BARE_REVISION
        and solver["input_hashes"] == bare["fixture"] and solver["revision"] == "b19"
        and solver["chordwise_panels"] == 12 and solver["native_session_policy"] == "fresh per state"
        and all(solver["solver"][key] == bare["solver"][key]
                for key in ("method", "executable_sha256", "versions"))
    )
    return dict(
        status="reused unchanged" if verified else "unresolved binding", fixed_path_method_sha256=method_hash,
        entry_reference_sha256=bare["raw_sha256"]["reference.json"], review_revision=entry["revision"],
        selection="Same bare, neutral, uncut, power-off B19 point as M4 entry",
        decision="The absolute lift discrepancy and mesh sensitivity remain open",
    )


def cfd_status(row):
    if row["phase"] == "static":
        return "inapplicable to matched flight CFD, static installed propulsion"
    if row["dispatch_gap"]:
        return "unchecked, no operating point in the frozen roster"
    return "missing finned match"


def case_values(run, row):
    state = row["state"]
    estimate = state.get("reduction_estimate", row.get("reduction_estimate", {})) or {}
    physical = dict(condition=row["condition"], mode=row["mode"], parent=row.get("parent"),
                    sign=row.get("sign"), edge=row.get("edge"), operating_point=project(state, PHYSICAL),
                    estimated_point=project(estimate, PHYSICAL),
                    state_verified=row["execution"] in ("dispatched", "reused"))
    check = margins(row)
    for key in ("W6", "W12"):
        if key not in row["checks"]:
            continue
        evidence = row["checks"][key].get("evidence", {})
        if key == "W6":
            cn, cl = evidence.get("Cn_beta_per_rad"), evidence.get("Cl_beta_per_rad")
            if cn is not None and cl is not None:
                check[key] |= {"yaw_to_min_per_rad": cn - .04, "roll_to_zero_per_rad": -cl}
        else:
            value = evidence.get("expected", {}).get("dutch_roll_damping_ratio")
            if value is not None:
                check[key]["dutch_damping_to_min"] = value - .08
    numbers = measure(row) | project(state, LOADS)
    total, thrust = state.get("moment_body_nm"), state.get("thrust_moment_body_nm")
    if total and thrust:
        numbers["aero_pitch_nm"] = total[1] - thrust[1]
    if "lift_n" in numbers and row["condition"].get("mass_kg"):
        numbers["lift_over_weight"] = numbers["lift_n"] / (9.80665 * row["condition"]["mass_kg"])
    return dict(
        state=physical, metrics=numbers, margins=check, decisions=decisions(row),
        roll_margin_deg=state.get("travel_margin_deg"), execution=row["execution"],
        shared_from=row.get("shared_from"), observation_sha256=row["observation_hashes"]["full"],
        parent_observation_sha256=state.get("parent_state_sha256"),
        evidence_blob=run["evidence"].get(row["id"], {}).get("case"), cfd_status=cfd_status(row),
    )


def inventory(run, frozen):
    from planeopt.fw_successor_stability import summarize_cruise_stability

    report = run["mission_result"]
    rows, reference = report["records"], frozen["mission_result"]["records"]
    if (report["identity_data"]["mission"] != fingerprint(run["mission"])
            or report["identity"] != fingerprint(report["identity_data"])):
        raise ValueError("Invalid mission or method fingerprint")
    if (report["omitted"] or len(rows) != 147 or rows.keys() != reference.keys()
            or set(run["scope"]) != set(rows) or not HELD_OUT <= rows.keys()):
        raise ValueError("Incomplete or altered frozen mission roster")
    for key, row in rows.items():
        if key != row["id"] or project(row, DECLARATION_FIELDS) != project(reference[key], DECLARATION_FIELDS):
            raise ValueError(f"Different physical declaration for {key}")
        if row["observation_hashes"]["summary"] != fingerprint(row["state"]):
            raise ValueError(f"Observation hash mismatch for {key}")
    return rows, {key: case_values(run, row) for key, row in rows.items()}, summarize_cruise_stability(rows.values())


def compare_values(before, after):
    prior, current = before["metrics"], after["metrics"]
    observed = (before["state"], after["state"])
    verified = all(state["state_verified"] for state in observed)
    identifiers = ("condition", "mode", "parent", "sign", "edge")
    physical = [project(state, identifiers) | project(state["operating_point"], VERIFIED_PHYSICAL)
                for state in observed]
    return dict(
        state_status=("unverified" if not verified else
                      "unchanged" if physical[0] == physical[1] else "changed"),
        metrics_delta=signed_changes(prior, current),
        bands={key: delta(key, prior.get(key), current.get(key)) for key in sorted(prior.keys() | current.keys())
               if key in METRICS},
        margins_delta={key: signed_changes(before["margins"].get(key, {}), values)
                       for key, values in after["margins"].items()},
        roll_margin_delta_deg=signed_changes({"roll": before["roll_margin_deg"]},
                                            {"roll": after["roll_margin_deg"]}).get("roll"),
        decision_changed=before["decisions"] != after["decisions"],
    )


def comparison(left, right, baseline, current):
    from planeopt.fw_successor_stability import compare_cruise_stability

    changes = {key: compare_values(value, current[1][key]) for key, value in baseline[1].items()}
    before, after = [run["mission_result"]["report"] for run in (left, right)]
    req_fields = ("assessment", "governing_case", "governing_direct_setting", "tested_settings", "requested_settings")
    requirements = {key: [project(item["requirements"].get(key, {}), req_fields) for item in (before, after)]
                    for key in sorted(before["requirements"].keys() | after["requirements"].keys())}
    grid_fields = ("status", "guard", "proposed_station_m", "conditional_station_m")
    return dict(
        cases=changes, changed_states=dict(Counter(row["state_status"] for row in changes.values())),
        held_out={key: dict(state_status=changes[key]["state_status"],
                            decision_changed=changes[key]["decision_changed"],
                            bands={metric: values["status"] for metric, values in changes[key]["bands"].items()})
                  for key in sorted(HELD_OUT)},
        cases_with_band_issues=[key for key, row in changes.items()
                               if any(value["status"] != "within" for value in row["bands"].values())],
        cases_with_changed_decisions=[key for key, row in changes.items() if row["decision_changed"]],
        requirements=requirements,
        requirements_changed={key: pair for key, pair in requirements.items() if pair[0] != pair[1]},
        grid=[project(item["grid"], grid_fields) for item in (before, after)],
        day_guards=[item["day_guards"] for item in (before, after)],
        launch=[project(item, ("launch_speed_criterion", "launch_throttle_pitch_change_deg",
                               "throttle_change_gaps")) for item in (before, after)],
        signed_roll=roll_governors(left["mission_result"], right["mission_result"]),
        stability=compare_cruise_stability(baseline[2], current[2]),
    )


def dynamics_review(rows, entry):
    from tools.fw_m4_cfd_dynamics import cruise_analysis

    cruise = [row for row in rows.values() if row["phase"] == "cruise"]
    output = {}
    for case, previous in entry["independent_dynamics"].items():
        row = rows[case]
        evidence = row["checks"].get("W12", {}).get("evidence", {})
        if not evidence.get("expected") or row["execution"] not in ("dispatched", "reused"):
            output[case] = dict(status="unresolved optimizer evidence", dynamic_match="missing")
            continue
        if evidence == previous["inputs"]:
            check = previous
            status = "independent entry reconstruction reused on identical inputs"
        else:
            try:
                check = cruise_analysis(row, cruise)
            except (KeyError, ValueError, ArithmeticError) as error:
                output[case] = dict(status="unresolved numerical reconstruction", detail=str(error),
                                    dynamic_match="missing")
                continue
            status = "independently reconstructed from current saved derivatives and inertia"
        output[case] = dict(
            status=status, dynamic_match="missing", W12_assessment=row["checks"]["W12"]["assessment"],
            roots_per_s=check["results"]["roots"], damping=check["results"]["damping"],
            delta_damping=check["results"]["damping"] - previous["results"]["damping"],
            spiral_per_s=check["results"]["spiral_per_s"], roll_tau_s=check["results"]["roll_tau_s"],
            max_root_delta_per_s=check["max_root_delta_per_s"], inputs_sha256=fingerprint(evidence),
        )
    return output


def arm_review(run, source, frozen, entry, current, reference, *, candidate_avl_sha256=None):
    identity = solver_identity(run)
    solver = identity["solver"]
    comparison_identity = solver_identity(run, cross_revision=True)
    historical_identity = solver_identity(frozen, cross_revision=True)
    if candidate_avl_sha256 is not None:
        executable = comparison_identity["solver"]["solver"]
        if executable["executable_sha256"] != candidate_avl_sha256 or source["avl_sha256"] != candidate_avl_sha256:
            raise ValueError("The recurring review candidate binary differs from its campaign pin")
        # Keep the real candidate hash for the bare-evidence reuse check below.
        executable["executable_sha256"] = historical_identity["solver"]["solver"]["executable_sha256"]
    if (not solver["fins"] or solver["chordwise_panels"] != 12 or solver["installation"]["model"] != "uncut"
            or comparison_identity != historical_identity):
        raise ValueError("Mission solver, geometry, atmosphere or scoring-policy binding differs from frozen M3")
    rows, values, stability = current
    bare = bare_reuse(run, source, entry)
    coverage = Counter(value["cfd_status"] for value in values.values())
    cfd_matches = int(bare["status"] == "reused unchanged")
    return dict(
        source={key: value for key, value in source.items() if key != "source_hashes"},
        switches=run["switches"], bare=bare, optimizer_cases=values,
        model_sha256=solver["model_sha256"],
        counts=dict(optimizer_reviewed=len(rows), optimizer_unverified=sum(
            not value["state"]["state_verified"] for value in values.values()),
                    held_out_reviewed=len(HELD_OUT), finned_cfd_missing=coverage["missing finned match"],
                    cfd_cases_reviewed=cfd_matches, cfd_cases_reused=cfd_matches,
                    cfd_independent_dynamic_matches=0, new_solves=0),
        cfd_status_counts=dict(coverage),
        optimizer_phase_counts=dict(Counter(row["phase"] for row in rows.values())),
        stability={key: project(result, ("assessment", "counts", "governing")) for key, result in stability.items()},
        independent_dynamics=dynamics_review(rows, entry),
        flow5_separate=flow5_audit(run, run)["direct"],
        current_direct_vs_m3=comparison(frozen, run, reference, current),
    )


OPEN_FINDINGS = (
    ("Bare load and grid sensitivity", "CFD workbench", "Absolute lift and load-model interpretation",
     "Inspect independent final wall sections and numerical sensitivity."),
    ("W6 steady finned sideslip", "CFD workbench", "Yaw margin to .040/rad and negative rolling slope",
     "Start with warm-high aft OFF at its actual trim, beta 0 degrees and +/-2 degrees. Inspect bias before "
     "the second perturbation size and alternate grid."),
    ("W12 independent dynamic support", "Optimizer development", "Dutch-roll damping margin to .080",
     "Retain original assessments and seek rate derivatives and inertia from independent dynamic evidence."),
    ("Finned deflected cruise pitch", "CFD workbench", "Actual lift/weight and common-CG pitch balance",
     "Start with a warm expected forward power-off deflected snapshot. Treat level power and thrust separately."),
    ("Symmetric and signed control response", "CFD workbench", "Control sign, available travel and roll governor",
     "Seek actual deflected pitch and two signed differential commands if the decision changes."),
    ("Launch at 8 and 10 m/s", "CFD workbench", "Aerodynamic loading, powered balance, stall and release",
     "Match uncut finned geometry and the actual control and atmosphere at each launch speed."),
    ("FX transfer", "CFD workbench", "Absolute pitch, total drag and transition interpretation",
     "Retain the archived measured comparator and investigate matched lift and tunnel/transition effects."),
    ("Parent geometry", "Optimizer development", "Candidate order and potential model exploitation",
     "Compare candidate and parent when an actual geometry pair is selected. This campaign keeps B19 fixed."),
)


def build_review(campaign, round_name, checkpoint, output, reviewed_on, public_campaign=None):
    frozen, provenance, frozen_source = load_m3(output)
    with ExitStack() as stack:
        if public_campaign:
            manifest, index, manifest_hash, fetch = public_source(
                stack, campaign, public_campaign, provenance, frozen, output)
        else:
            manifest_file = campaign / "comparison.json"
            raw = read(manifest_file)
            manifest, index, manifest_hash = json.loads(raw), link(manifest_file, output), digest(raw)

            def fetch(label, name):
                folder = campaign / label
                if (folder / "client.json").is_file():
                    return load_sample(folder, name, manifest, provenance, frozen, output)
                return None

        return review_campaign(manifest, index, manifest_hash, fetch, frozen, frozen_source,
                               round_name, checkpoint, output, reviewed_on)


def review_campaign(manifest, index, manifest_hash, fetch, frozen, frozen_source,
                    round_name, checkpoint, output, reviewed_on):
    order = dict(manifest["schedule"])[round_name]
    if (manifest["schema"] != "fw-m4-native-comparison-v2" or set(order) != manifest["arms"].keys()
            or len(order) != len(set(order)) or manifest["arms"]["disabled"]["switches"]):
        raise ValueError("Invalid paired comparison campaign")
    entry = build_entry(output)
    reference = inventory(frozen, frozen)
    loaded, arms, pending = {}, {}, {}
    for name in order:
        sample = fetch(f"{round_name}-{name}", name)
        if sample is None:
            pending[name] = "No committed sample receipt"
            continue
        run, source = sample
        loaded[name] = run, source, inventory(run, frozen)
    if "disabled" in loaded:
        direct, _, direct_inventory = loaded["disabled"]
        for name, (run, source, current) in loaded.items():
            arm = arm_review(run, source, frozen, entry, current, reference)
            if name != "disabled":
                if solver_identity(run) != solver_identity(direct):
                    raise ValueError(f"Incompatible disabled and {name} method settings")
                arm["approximation_vs_current_direct"] = comparison(direct, run, direct_inventory, current)
                arm["arm_vs_m3"] = arm.pop("current_direct_vs_m3")
                arm["flow5_separate"] = flow5_audit(direct, run)
            arms[name] = arm
    else:
        pending |= {name: "Awaiting same-round direct control" for name in loaded}
    return dict(
        schema="fw-m4-recurring-crosscheck-v1", reviewed_on=reviewed_on, checkpoint=checkpoint,
        round=round_name, candidate="B19", parent=None,
        selection="Frozen single-candidate mission and signed roll matrix, with seven withheld cases",
        source_revision=manifest["binding"]["source_revision"], campaign=index, campaign_sha256=manifest_hash,
        frozen=frozen_source, previous_review=entry, frozen_values=reference[1], frozen_holdouts=sorted(HELD_OUT),
        mission_method=solver_identity(frozen)["solver"], arms=arms, pending=pending,
        m3_comparison_scope="Cross-revision numerical observation. Package digests are distinct from physical matching.",
        reviewed_unique_bare_cases=int(any(arm["counts"]["cfd_cases_reviewed"] for arm in arms.values())),
        reviewed_unique_finned_optimizer_cases=sum(
            cfd_status(row) == "missing finned match" for row in reference[0].values()) if arms else 0,
        compatible_finned_cfd_cases=0, ranking="Single geometry. Aircraft candidate order is inapplicable.",
        optimizer_comparison_bands=METRICS | {"electrical_power_relative": .05},
        cfd_protocol=link(CFD / "PROTOCOL.md", output), entry_report=link(CFD / "README.md", output),
        proposals=link(CFD / "PREPARATION.md", output),
        open_findings=[dict(finding=finding, owner=owner, decision_impact=impact, next_check=check)
                       for finding, owner, impact, check in OPEN_FINDINGS],
    )


def markdown(review, json_name):
    entry = review["previous_review"]
    lines = [
        f"# M4 recurring CFD comparison / {review['checkpoint']} / {review['round']}",
        "",
        f"{review['reviewed_on']} / {review['candidate']} / source {review['source_revision']}",
        "",
        f"Frozen M3 publication {review['frozen']['publication_revision']}. "
        f"[Numeric case tables]({json_name}) / [Campaign]({review['campaign']}) / "
        f"[Frozen M3 result]({review['frozen']['path']}) / [M4 entry]({review['entry_report']}) / "
        f"[Physical protocol and comparison bands]({review['cfd_protocol']})",
        "",
        "Every arm uses the same B19 geometry and frozen mission. Parent and candidate ranking are inapplicable. "
        "W9 remains open. The M3 comparison uses paired numerical observations across package revisions.",
        "",
        "| Arm | Optimizer reviewed / unverified | Held-out reviewed | Missing finned CFD | Bare CFD case reused | W6 / W12 failed |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, arm in review["arms"].items():
        count, stability = arm["counts"], arm["stability"]
        lines.append(f"| [{name}]({arm['source']['path']}) | {count['optimizer_reviewed']} / "
                     f"{count['optimizer_unverified']} | {count['held_out_reviewed']} | "
                     f"{count['finned_cfd_missing']} | {count['cfd_cases_reused']} | "
                     f"{stability['W6']['counts'].get('fail', 0)} / {stability['W12']['counts'].get('fail', 0)} |")
    if review["pending"]:
        lines += ["", "Pending receipts or pairs", ""] + [
            f"- **{name}**. {reason}." for name, reason in review["pending"].items()]
    lines += ["", "## CFD coverage", ""]
    if review["reviewed_unique_bare_cases"]:
        lines += [
            "One unique bare 4-degree power-off point on two grids carries forward with unchanged "
            "physical inputs, method and evidence hashes. Reuse covers that fixed reference.",
            "",
            "| Grid | AVL minus CFD lift (N) | AVL minus CFD +/-50 mm (pp) | AVL minus CFD +/-150 mm (pp) |",
            "| --- | ---: | ---: | ---: |",
        ]
        for label, changes in entry["bare"]["difference_from_cfd"].items():
            lines.append(f"| {label} | {changes['total_n']:+.6f} | {changes['inner_pct']:+.4f} | "
                         f"{changes['central_pct']:+.4f} |")
        grid = entry["bare"]["fine_minus_coarse"]
        lines += ["", f"CFD fine relative to coarse changes lift by {grid['lift_pct']:+.2f}% and the "
                  f"central share by {grid['central_pp']:+.2f} points. The bare AVL repeat differs "
                  "from M2 by zero in the recorded native totals and shares. Absolute lift and numerical "
                  "support remain open. The 10-point threshold applies to the historical warning replay."]
    else:
        lines.append("The entry bare evidence is linked. This checkpoint has no qualified reuse.")
    lines += [
        "",
        "The archived neutral finned 12 m/s pitch sweep is incompatible with the actual deflected states. "
        "Finned sideslip, cruise pitch, signed roll, symmetric pitch response and 8/10 m/s launch remain "
        "uncovered. W12 numerical reconstructions are reported by arm. Independent dynamic matches remain zero.",
        "",
        "[Native span and coarse/fine metrics](" + entry["paths"]["span-results.json"] + ") / "
        "[Independent entry dynamics](" + entry["paths"]["dynamics-results.json"] + ")",
    ]
    if review["arms"]:
        lines += [
            "", "## Optimizer changes", "",
            "The table counts raw differences. Band issues include missing direct values, and decision "
            "and requirement differences include estimate-only coverage changes in selective roll. "
            "Use the paired comparison report for each arm to assess missed aircraft decisions, "
            "governing cases and the impact of direct coverage. The campaign records those reports "
            "as audit files by round and arm.",
            "",
            "| Comparison | Changed / unverified states | Cases with band issues | Cases with changed decisions | Changed requirement summaries |",
            "| --- | ---: | ---: | ---: | --- |",
        ]
        for name, arm in review["arms"].items():
            comparisons = [("Current direct vs frozen M3", arm["current_direct_vs_m3"])] if name == "disabled" else [
                (f"{name} vs current direct", arm["approximation_vs_current_direct"]),
                (f"{name} vs frozen M3", arm["arm_vs_m3"]),
            ]
            for label, values in comparisons:
                states = values["changed_states"]
                requirements = ", ".join(values["requirements_changed"]) or "None"
                lines.append(f"| {label} | {states.get('changed', 0)} / {states.get('unverified', 0)} | "
                             f"{len(values['cases_with_band_issues'])} | {len(values['cases_with_changed_decisions'])} | "
                             f"{requirements} |")
        lines += [
            "", "### Priority CFD gaps", "",
            "| Arm / case | Incidence (deg) | Elevon (deg) | Lift/weight | Aero pitch (N m) | W6 yaw margin (/rad) | W12 damping margin |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        priority_cases = list(entry["independent_dynamics"]) + list(entry["entry_trim"])

        def formatted(value):
            return f"{value:+.5f}" if finite_number(value) else "Missing"

        for name, arm in review["arms"].items():
            for key in priority_cases:
                row = arm["optimizer_cases"][key]
                metrics, checks = row["metrics"], row["margins"]
                values = [formatted(metrics.get(field)) for field in
                          ("alpha_deg", "elevator_deg", "lift_over_weight", "aero_pitch_nm")]
                values.extend((formatted(checks.get("W6", {}).get("yaw_to_min_per_rad")),
                               formatted(checks.get("W12", {}).get("dutch_damping_to_min"))))
                lines.append(f"| {name} / {key} | " + " | ".join(values) + " |")
        lines += ["", "The numeric case tables retain signed control, load and margin changes, governor "
                  "identity, direct coverage and the seven frozen holdouts. flow5 is recorded separately "
                  "as an induced-drag and pitch check."]
    lines += ["", "## Open findings", "", "| Finding | Owner | Decision affected | Next check |",
              "| --- | --- | --- | --- |"]
    lines.extend("| {finding} | {owner} | {decision_impact} | {next_check} |".format(**item)
                 for item in review["open_findings"])
    lines += ["", f"[Input-only CFD proposals and cost estimates]({review['proposals']})", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--public-campaign", help="Read this campaign from a portable publication store")
    parser.add_argument("--checkpoint", required=True, help="Checkpoint name such as separate or combined")
    parser.add_argument("--round", default="cold", choices=("cold", "warm-1", "warm-2", "warm-3"))
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    review = build_review(args.campaign, args.round, args.checkpoint, args.output, args.date.isoformat(),
                          public_campaign=args.public_campaign)
    args.output.mkdir(parents=True, exist_ok=True)
    json_name = "recurring.json"
    (args.output / json_name).write_text(json.dumps(review, indent=2, allow_nan=False) + "\n", encoding="utf8")
    (args.output / "recurring.md").write_text(markdown(review, json_name), encoding="utf8")


if __name__ == "__main__":
    main()
