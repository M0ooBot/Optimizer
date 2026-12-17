"""Replay the pinned public M9 archive and emit compact historical AVL evidence."""

import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory


M9 = Path(__file__).resolve().parents[3]
ARCHIVE = "074a18d292dbc05a46b959e502d7d59861b97dae35a42f71b01782fbdc35be98"
BUILD = "e0eca184839a367ef8bb3c6cdf3c2ef05eb3a7542f8f4f1b3960c91eb88ed8e2"
HISTORY = "13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53"
REPORTS = ("run.json", "preflight/report.json", "screen-binding.json", "screen/report.json",
           "original-host-review.json", "replacement/run.json", "replacement/report.json")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def raw_digest(data):
    return sha256(data).hexdigest()


def key(pair):
    return pair["round"], pair["case"]


def collect(root, build):
    raw = {name: (root / name).read_bytes() for name in REPORTS}
    run, preflight, sources, original, overlap, repeat, recapture = (json.loads(raw[name]) for name in REPORTS)
    require(run["executable_sha256"] == {"stock": build["stock_binary_sha256"], "private": build["velocity_binary_sha256"]},
            "Archive does not bind first-build executable identities")
    libraries = {name.rsplit("/", 1)[-1]: value["sha256"] for name, value in build["runtime_libraries"].items()}
    require(len(libraries) == 9, "Incomplete registered runtime library list")
    require(set(preflight["kernel"]) == {"1", "63", "64", "65", "129", "1025"}, "Kernel tile coverage changed")
    public = {}
    for case, arms in preflight["public"].items():
        stock, private = arms["stock"], arms["private"]
        native = stock["native_evidence"]
        require(stock["output_sha256"] == private["output_sha256"] and stock["exit"] == private["exit"] == 0
                and stock["diagnostics"] == private["diagnostics"] and stock["diagnostics"]["factorizations"] == 1,
                "Public offset-deck numerical or process gate differs")
        public[case] = dict(state=native["state"], surfaces=len(native["surfaces"]), strips=native["strips"],
                            vortices=native["vortices"], cpoml_elements=sum(s["pressure_elements"] for s in native["surfaces"]),
                            input_sha256=stock["input_sha256"], common_output_sha256=stock["output_sha256"],
                            original_startup_messages=stock["diagnostics"]["line_counts"])
    flags = {key(row): row["potentially_contaminated"] for row in overlap}
    original_pairs = [row | {"potentially_contaminated": flags[(row["pair"], row["case"])]} for row in original["pairs"]]
    require(len(original_pairs) == 12 and len(flags) == 12 and original["frozen_isolated_gates_passed"]
            and original["warm_median_reduction"] >= 0.10 and min(original["case_median_reduction"].values()) >= 0.05
            and original["worst_reduction"] > -0.05 and original["max_rss_ratio"] <= 1.05,
            "Frozen original isolated gates did not pass")
    recovery = []
    for row, host in zip(recapture["attempts"], recapture["host_overlap"], strict=True):
        stock, private = row["stock"], row["private"]
        require(key(row) == key(host) and flags[key(row)] and not host["potentially_contaminated"]
                and row["initial_after_conditioning"] == (row["round"] == 0)
                and row["reduction"] > -0.05 and row["rss_ratio"] <= 1.05,
                "Recapture fails its original-flag, time, RSS or conditioning gate")
        recovery.append({k: row[k] for k in ("round", "case", "initial_after_conditioning", "reduction", "rss_ratio")}
                        | dict(stock_s=stock["seconds"], private_s=private["seconds"], stock_rss_kib=stock["rss_kib"],
                               private_rss_kib=private["rss_kib"], potentially_contaminated=False))
    require(len(recovery) == sum(flags.values()) == 3 and repeat["original_screen_report_sha256"] == raw_digest(raw["screen/report.json"]),
            "Incomplete or misbound flagged-pair recaptures")
    warm = {(row["pair"], row["case"]): row["reduction"] for row in original_pairs if row["pair"] > 0}
    require(len(warm) == 9, "Wrong original warm denominator")
    for row in recovery:
        if not row["initial_after_conditioning"]:
            warm[key(row)] = row["reduction"]
    return dict(archive_sha256=ARCHIVE, build_record_raw_sha256=BUILD, native_cpu=run["cpu"],
                archive_member_sha256={name: raw_digest(data) for name, data in raw.items()},
                executables=run["executable_sha256"], runtime_libraries=libraries, historical_harness=sources,
                recapture_harness_sha256=repeat["repeat_source_sha256"], kernel=preflight["kernel"], public_multi_control=public,
                original_pairs=original_pairs, recaptured_pairs=recovery,
                original_gate_metrics={name: original[name] for name in ("case_median_reduction", "frozen_isolated_gates_passed",
                                       "max_rss_ratio", "warm_median_reduction", "worst_reduction")},
                warm_median_with_clean_trim=median(warm.values()),
                trim_median_with_clean_trim=median(value for (_, case), value in warm.items() if case == "trim-repeat"),
                eligible_service_timing=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git", default="git")
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    raw = subprocess.check_output([args.git, "show", f"{HISTORY}:docs/studies/fw-integration/m9/rebuild/rebuild-evidence.json"],
                                  cwd=M9.parents[3])
    require(raw_digest(raw) == BUILD, "Historical build report raw Git blob differs")
    first_build = json.loads(raw)["successful_first_build"]
    native = M9 / "equivalence"
    archive = native / "screen-evidence.tar.gz"
    with archive.open("rb") as stream:
        require(file_digest(stream, "sha256").hexdigest() == ARCHIVE, "Portable native archive differs")
    with TemporaryDirectory(prefix="fw-m9-historical-proof-") as temporary:
        root = Path(temporary)
        with tarfile.open(archive, "r:gz") as bundle:
            bundle.extractall(root, filter="data")
        subprocess.run([sys.executable, "-B", str(native / "pack_evidence.py"), "--verify", str(root)],
                       check=True, stdout=sys.stderr)
        evidence = collect(root, first_build)
    if args.verify is not None:
        require(evidence == json.loads(args.verify.read_bytes()), "Public compact reproduction differs")
        print("Verified archived initial, repeat and recaptured native evidence")
    else:
        print(json.dumps(evidence, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
