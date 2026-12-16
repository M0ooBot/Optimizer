"""Replay the published B19 R client and candidate D previews from exact Git objects."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence import CANDIDATE, MODEL, SOURCE, WHEEL, git_bytes, load_values, require, signed_trace, verify_mission_observations
from measure import attempt_report, object_sha


BASE = "docs/studies/fw-integration/m7/"
REDUCED = BASE + "workflow/b19/reduced/"
REDUCED_SHA = "5e8d53f760757e8fba08b0832a5abcd0fcca8e96fb1fad2f7f7dda2cc14370ee"
REDUCED_MANIFEST = "4ea7ea56a6b443b683a6cc4fe300f055397a273044ad772586f71a2797d1e149"
PREVIEW_SHA = "159307ff0d25b3fff3587ab2845522d4a286467517c69591300b6f9d233095a6"
PREVIEWS = {
    "b19": "4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea",
    "b06": "31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4",
    "b06m7": "37f887e9bf9731fee0c56980b3b59ce090ea767dca8041161c8cdb11a1fa7ec2",
}
R_B19_PLAN = "f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925"
OBSERVATION_SUMMARY_SHA = "b9c71216f7702b39d0406c5afdb4706f46757d7b88293d50f35aae1b66acdd42"


def candidate_observation_summary(git):
    path = "src/planeopt/fw_results_observation.py"
    source = git_bytes(git, path, OBSERVATION_SUMMARY_SHA, commit=SOURCE)
    module = {}
    exec(compile(source, f"{SOURCE}:{path}", "exec"), module)
    return module["observation_summary"]


def reference_members(git):
    manifest = json.loads(git_bytes(git, REDUCED + "manifest.json", REDUCED_MANIFEST))
    archive = git_bytes(git, REDUCED + "b19-reduced-comparison.zip", REDUCED_SHA)
    with ZipFile(BytesIO(archive)) as bundle:
        require(len(bundle.namelist()) == len(set(bundle.namelist()))
                and set(bundle.namelist()) == manifest["files"].keys(), "Reduced reference member inventory differs")
        data = {name: bundle.read(name) for name in bundle.namelist()}
        require(all(len(raw) == manifest["files"][name]["length"]
                    and sha256(raw).hexdigest() == manifest["files"][name]["sha256"] for name, raw in data.items()),
                "Reduced reference member bytes differ from the published manifest")
    return data, manifest


def reduced_reference(git):
    data, manifest = reference_members(git)
    client = {name: data[f"reduced03-b19/{name}"] for name in
              ("request.json", "response.json", "events.jsonl", "receipt.json")}
    request, result, receipt = (json.loads(client[name + ".json"]) for name in ("request", "response", "receipt"))
    preview = json.loads(data["preview03-b19-reduced/response.json"])
    events = [json.loads(row) for row in client["events.jsonl"].splitlines()]
    saved = json.loads(data[next(name for name in data if name.endswith("/result.json"))])
    scheduler = json.loads(data[next(name for name in data if name.endswith("/scheduler.json"))])
    require(all(receipt[name + "_sha256"] == sha256(client[source + ".json"]).hexdigest()
                for name, source in (("request", "request"), ("response", "response")))
            and receipt["routine_experiments"] == ["stock-reduced-v1"]
            and len(events) == 996 and preview["plan_fingerprint"] == R_B19_PLAN
            and saved["bindings"]["model_sha256"] == result["bindings"]["model_sha256"] == MODEL
            and saved["run_id"] == result["run_id"] == manifest["run_id"]
            and result["work"] == saved["work"] and result["cases"] == saved["cases"],
            "Archive client, saved result or physics binding differs from the published R run")
    report = attempt_report(events, request, preview, result, client_receipt=receipt)
    estimates = signed_trace(saved, scheduler, events)
    observations = verify_mission_observations(saved, events, candidate_observation_summary(git))
    require(report["status"] == "completed" and estimates["published"] == estimates["retracted"] == 168
            and estimates["finalized"] == 0 and report["work"]["native_processes_started"] == 182,
            "Published R estimates or native activity did not reconcile")
    return dict(candidate_commit=CANDIDATE, installed_wheel_sha256=WHEEL, archive_sha256=REDUCED_SHA,
                manifest_sha256=REDUCED_MANIFEST, verified_members=len(data), events=len(events),
                clock=report["clock_basis"], status=report["status"], complete_cg_s=report["observations_s"]["complete_cg"],
                committed_event_s=report["commit_event_s"], structured_receipt_s=report["final_response_s"],
                campaign_eligible=False, work=report["work"], external_work_by_method=report["external_work_by_method"],
                estimates=estimates, observations=observations, full_precision_extraction_sha256=object_sha(load_values(saved)),
                archive_scope=manifest["scope"])


def direct_previews(git):
    raw = git_bytes(git, BASE + "candidate/stock-previews.tar.gz", PREVIEW_SHA)
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as bundle:
        previews = {revision: json.load(bundle.extractfile(f"candidate-{revision}/response.json"))
                    for revision in PREVIEWS}
    require(all(preview["plan_fingerprint"] == PREVIEWS[rev] for rev, preview in previews.items()),
            "Published direct preview differs from handoff")
    return {revision: dict(plan_fingerprint=preview["plan_fingerprint"], cases=len(preview["cases"]),
                           methods=preview["methods"]["methods_used"]) for revision, preview in previews.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    print(json.dumps(dict(stock_direct_previews=direct_previews(args.git), stock_reduced_b19=reduced_reference(args.git)),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
