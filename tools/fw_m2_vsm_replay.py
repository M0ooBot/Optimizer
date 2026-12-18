"""Verify the frozen M2 VSM observations without running a solver."""

import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from planeopt.fw_successor_vsm_events import qualify_events

ROOT = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m2"
ARCHIVES = {
    "vsm-pilot.json.gz": "6faca8a5de55fc4d8403a1a051ab419cc01bbc2592106ee237c80168ac49bb2a",
    "vsm-reference.json.gz": "9f0595f2451efe48c94ef0d55e990899d98817de609f2bf9336ab0e57eeb30fc",
    "vsm-fine-reference.json.gz": "8fe334c22441c12943f08319df8fa2d739d2b73c04391299ad2db0d664018d20",
    "vsm-soft-reference.json.gz": "77df09c74edce7637e142ba8932bf91825d9ef8f03b4bc2aed22a00c1cb8bad9",
}


def require(test, message):
    if not test:
        raise ValueError(message)


def main():
    records = {}
    for name, digest in ARCHIVES.items():
        data = (ROOT / name).read_bytes()
        require(sha256(data).hexdigest() == digest, f"Unexpected artifact digest for {name}")
        records[name] = json.loads(gzip.decompress(data))
        record = records[name]
        for sweep in [*record["runs"], *record["held_out"].values()]:
            require(qualify_events(sweep["samples"]) == sweep["events"], f"Event replay differs for {name}")
    ref = records["vsm-reference.json.gz"]
    runs = ref["runs"]
    primary = runs[0]
    require(len(runs) == 4, "Expected four isolated B19 runs")
    for run in runs:
        require([row["alpha_deg"] for row in run["samples"]] == records["vsm-reference.json.gz"]["requested_angles_deg"],
                "Missing B19 angle")
        require(run["counts"]["supported_states"] == 4, "Unexpected B19 operating coverage")
        require(run["status"] == "operating_support_gap", "B19 support gap lost")
        require(all(run["events"][name]["status"] == "unresolved" for name in ("local", "wing")),
                "Unsupported B19 event accepted")
    failed = ref["injected_gap"]["samples"]
    require(failed[1]["failure_reason"] == "solver_numerical_error" and failed[2]["initialization"] == "zero_gamma",
            "Numerical failure or restart lost")
    require("incompatible_continuation" in ref["branch_checks"]["mixed_events"]["link_gap_reasons"],
            "Mixed continuation histories accepted")
    held_out = ref["held_out"]["naca4412_0.27_narrow"]
    require(held_out["events"]["local"]["angle_bracket_deg"] == [16., 16.5], "Expected supported real section passage")
    wing = held_out["events"]["wing"]
    index = next(i for i, s in enumerate(held_out["samples"]) if s["id"] == wing["candidate"])
    endpoint = qualify_events(held_out["samples"][:index + 1])
    require(endpoint["wing"]["reason"] == "sweep_endpoint", "Wing endpoint incorrectly bracketed")
    require(wing["reason"] == "missing_or_incompatible_flank", "Missing wing flank incorrectly bracketed")
    timings = [run["timing_s"]["total"] for run in runs]
    print(json.dumps(dict(states=primary["counts"], seconds=timings, warm_median_seconds=median(timings[1:]),
                          supported_local=held_out["events"]["local"]["angle_bracket_deg"],
                          endpoint=endpoint["wing"], missing_flank=wing), indent=2))


if __name__ == "__main__":
    main()
