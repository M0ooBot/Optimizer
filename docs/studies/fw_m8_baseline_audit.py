"""Read the pinned M6 checkout and print M8 baseline observations as JSON.

From the Optimizer root at 6608412a or the unchanged planning baseline, run
python -B -S /path/to/fw_m8_baseline_audit.py
after python -B -S -m tools.fw_m5_followup_manifest.
No numerical solver, data extraction to disk, or modification of saved evidence.
"""

from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
import gzip
import json
from pathlib import Path
import sys

ROOT = Path.cwd()
STUDIES = ROOT / "docs/studies/fw-integration"
RELEASE = STUDIES / "m5-follow-up/release"
REVISION = "6608412a2b4af704bde5066227737d0f7b31fdac"
# Pins are LF-normalized text blobs from REVISION. They also work in a
# Windows-created linked worktree that WSL Git cannot resolve directly.
PINS = {
    "src/planeopt/fw_successor_plan.py": "a6ea6d854352f095d3376b6fe284323df500a071993e02a1bf0720af637e80c0",
    "src/planeopt/fw_successor_roster.py": "102460e88853e23d256b353829c0eab37fb881ea1587772301e80629d554231c",
    "src/planeopt/fw_successor_vsm_work.py": "38209c19da482f5fbe2b5aeebd8609dd9c14a52c9a0cf11a653ac2b1a29d0926",
    "tools/fw_m4_public_store.py": "b3509ede200fe78a210733477591d43998778ea666c878dc91d6acdd8ddd0d95",
    "tools/fw_m3_benchmark_evidence.py": "d34141e36aa0f09b22e55dd541a1692651ded92633aa69e4c2201d10d6332af4",
    "tools/fw_m3_publish_archive.py": "16f702d51b92c657fe6d8f6cc83cd94926699cf8661d339820fe4cb4c80980a6",
    "docs/studies/fw-integration/m0/plan-b19.json": "6b30eb251df49c324a8d347178616dcf743378c135107160d801a93b55e68eea",
    "docs/studies/fw-integration/m0/plan-protocol.json": "49c60b032af259e7568862e5d1e2c7c21cdc01aa3145d8ae7a83a1977b7b73ef",
    "docs/studies/fw-integration/m5-follow-up/release/release.json": "ffdbb153846739cc2ee0a46aaf8c759a104304810558ecffb4cce3f24fe6647c",
}


def verified_inputs():
    observed = {}
    for name, expected in PINS.items():
        raw = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        observed[name] = sha256(raw).hexdigest()
        if observed[name] != expected:
            raise SystemExit(f"Baseline mismatch for {name}: {observed[name]} != {expected}")
    return observed


def saved_observations():
    from tools.fw_m4_public_store import Store

    raw = (RELEASE / "release.json").read_bytes()
    archive = json.loads(raw)
    samples = archive["campaigns"]["m5-follow-up"]["samples"]
    observations = {}
    with ExitStack() as stack:
        store = Store(RELEASE, None, archive, stack)
        for name, sample in sorted(samples.items()):
            key = sample["files"]["result.json.gz"]
            data = store.fetch(key)
            if sha256(data).hexdigest() != key:
                raise ValueError(f"Unexpected payload hash for {name}")
            result = json.loads(gzip.decompress(data))["mission_result"]
            rows = result["records"]
            flagged = []
            for case_id, record in sorted(rows.items()):
                state = record["state"]
                context = state.get("condition") or {}
                if ((state.get("thrust_n") or 0) > 0 and context.get("power_mode") == "off"
                        and context.get("thrust_n") == 0):
                    flagged.append(dict(case_id=case_id, support=state.get("status"),
                                        mode=state.get("mode"), thrust_n=state["thrust_n"]))
            observations[name] = dict(mission=result["identity_data"]["mission"], rows=len(rows),
                                      result_sha256=key, positive_with_nested_off=len(flagged),
                                      supported=sum(row["support"] == "supported" for row in flagged),
                                      cases=flagged)
    return dict(release_sha256=sha256(raw).hexdigest(), requests=len(observations),
                unique_missions=len({s["mission"] for s in observations.values()}),
                samples=observations)


def declaration_checks():
    from planeopt.fw_successor_plan import build_plan
    from planeopt.fw_successor_roster import build_roster

    fixture = json.loads((STUDIES / "m0/plan-b19.json").read_bytes())
    protocol = json.loads((STUDIES / "m0/plan-protocol.json").read_bytes())

    def observe(mission):
        try:
            build_plan(deepcopy(mission), protocol)
            plan = "accepted"
        except ValueError as exc:
            plan = f"rejected: {exc}"
        try:
            rows = build_roster(deepcopy(mission))
            roster = dict(rows=len(rows), primary_steady_gaps={
                row["id"]: row["dispatch_gap"] for row in rows
                if row["primary"] and row["mode"] == "steady"})
        except ValueError as exc:
            roster = f"rejected: {exc}"
        return dict(plan=plan, roster=roster)

    probes = {"unchanged": observe(fixture)}
    for limit in (89.99, 90, 90.01):
        probes[f"limit_{limit}"] = observe(dict(fixture, climb_path_limit_deg=limit))
    duplicate = deepcopy(fixture)
    duplicate["variations"][0].update(mass_case=fixture["primary"]["mass_case"],
                                      atmosphere=fixture["primary"]["atmosphere"])
    probes["duplicate_day_mass"] = observe(duplicate)
    duplicate = deepcopy(fixture)
    placements = duplicate["primary"]["placements"]
    placements.append(deepcopy(placements[0]))
    probes["duplicate_placement"] = observe(duplicate)
    return probes


if __name__ == "__main__":
    if not (RELEASE / "release.json").is_file():
        raise SystemExit(f"Run from the Optimizer checkout at {REVISION}")
    sys.dont_write_bytecode = True
    pins = verified_inputs()
    sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
    print(json.dumps(dict(expected_baseline=REVISION, verified_inputs_sha256_lf=pins,
                          saved=saved_observations(),
                          declarations=declaration_checks()), indent=2))
