"""Project the four sealed compact native screen records without local paths or telemetry."""

import argparse
from hashlib import sha256
import json
from pathlib import Path


PINS = {
    "report": ("screen/report.json", "9986b2edc2a719278c98af9be300e7e103e1d934b14de7c24808bdbd83b2343e"),
    "observer_close": ("screen/observer.json", "606463d2b6825f1128008630818da706361ab9c15bf85571b7a503480cf4e54c"),
    "screen_review": ("screen-review.json", "402afffd6ab6aea3b44981180b25ee51a7f00217b39d9f4fdcc96b7a04c8a795"),
    "reference_manifest": ("reference/manifest.json", "c97c6753fc53c7a6f8b17fb8d47ea524da32e1629c9526989cfb34a09e5416e5"),
}
TOOL = "82918575452bb96f035585de64bb810cba43bd6b"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def project(root):
    records = {}
    hashes = {}
    for key, (name, expected) in PINS.items():
        raw = (root / name).read_bytes()
        hashes[key] = sha256(raw).hexdigest()
        require(hashes[key] == expected, f"{key} differs from its raw evidence binding")
        records[key] = json.loads(raw)
    report = records["report"]
    observer = records["observer_close"]
    review = records["screen_review"]
    manifest = records["reference_manifest"]
    require(report["schema"] == "fw-m9-direct-native-equivalence-v1"
            and manifest["schema"] == "fw-m9-stock-direct-native-decks-v1"
            and report["mode"] == manifest["mode"] == "screen"
            and report["status"] == "exact_native_match" and report["eligible_service_timing"] is False
            and review["tool_revision"] == TOOL and report["wings"] == review["wings"] == manifest["wings"],
            "Unexpected disposition, tool or workload binding")
    require(report["manifest_sha256"] == review["manifest_sha256"] == hashes["reference_manifest"]
            and observer["report_sha256"] == hashes["report"] and observer["status"] == "tracked_processes_absent"
            and review["stock_attempts"] == 20 and review["total_fresh_processes"] == 40,
            "Review or observer does not bind the completed screen")
    roles = {wing: {case: role for role, case in item["screen_roles"].items()} for wing, item in manifest["wings"].items()}
    pairs = []
    for index, (observed, reference) in enumerate(zip(report["pairs"], manifest["cases"], strict=True)):
        require(all(observed[key] == reference[key] for key in ("wing", "case", "ordinal"))
                and reference["exit"] == 0 and reference["returned"] and reference["status"] == "returned"
                and observed["order"] == (["d", "ad"] if index % 2 == 0 else ["ad", "d"]),
                "Individual pair differs from the preregistered captured attempt")
        rss = observed["peak_rss_kib"]
        require(rss["d"] > 0 and 100 * rss["ad"] <= 105 * rss["d"], "Individual pair exceeds the RSS gate")
        pairs.append(dict(wing=observed["wing"], case=observed["case"], ordinal=observed["ordinal"],
                          role=roles[observed["wing"]][observed["case"]], order=observed["order"],
                          peak_rss_kib=rss, historical_retry=reference["retry"],
                          historical_stock_seconds=reference["historical_process_s"],
                          exact_native_match=True))
    require(len(pairs) == 20, "Incomplete screen denominator")
    libraries = {name.rsplit("/", 1)[-1]: digest for name, digest in report["runtime_libraries"].items()}
    require(len(libraries) == len(report["runtime_libraries"]) == 9, "Runtime library identities are not unique")
    return dict(tool_revision=TOOL, raw_sha256=hashes, source=manifest["wings"], executables=report["executables"],
                runtime_libraries=libraries, mode="screen", status=report["status"], eligible_service_timing=False,
                pairs=pairs, observer=dict(cpu=observer["observer_cpu"], status=observer["status"],
                                           retained_samples_sha256=observer["samples_sha256"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("local_root", type=Path, help="Private WSL operator output root for the completed screen")
    parser.add_argument("--verify", type=Path, help="Check an existing public projection")
    args = parser.parse_args()
    result = project(args.local_root)
    if args.verify is not None:
        require(result == json.loads(args.verify.read_bytes()), "Public projection does not match the sealed metadata")
        print("Verified 20 exact native pairs and observer close")
    else:
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
