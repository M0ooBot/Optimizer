"""Refresh measured scores from retained native solver work without rerunning XFOIL."""

import argparse
import json
from pathlib import Path

from tools.aero29.baseline.freeze import sha256, write_json

from .run import installation_summary, installed_input, reduce_mh45


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--frozen", type=Path)
    parser.add_argument("--strips", type=Path)
    parser.add_argument("--installation", type=Path)
    parser.add_argument("--original", type=Path, help="Compare only identical supported installed strips across frame variants")
    args = parser.parse_args()
    report = json.loads((args.run / "study.json").read_text())
    trial = max(item["trial"] for item in report["timings"])
    def load(folder):
        return json.loads((args.run / folder / "result.json").read_text())

    a, c = (load(f"trial-{trial}-{method}") for method in ("A", "C"))
    if report["profile"] == "mh45":
        report["scores"] = reduce_mh45(a, c, load("raw-control"))
    else:
        if None in (args.frozen, args.strips, args.installation):
            parser.error("Installed reduction requires --frozen, --strips and --installation")
        def verify_inputs(provenance):
            if (provenance["installed_strip_sha256"] != sha256(args.strips)
                    or provenance["installation_sha256"] != sha256(args.installation)):
                raise ValueError("Supplied B19 strip or trim context hash differs from the recorded study")
        verify_inputs(report["provenance"])
        report["scores"] = installation_summary(a, c, *installed_input(args.frozen, args.strips, args.installation))
        if args.original:
            original = json.loads((args.original / "study.json").read_text())
            verify_inputs(original["provenance"])
            old_trial = max(item["trial"] for item in original["timings"])
            old_tables = [json.loads((args.original / f"trial-{old_trial}-{method}" / "result.json").read_text())
                          for method in ("A", "C")]
            quadruples = list(zip(*(item["points"] for item in (*old_tables, a, c)), strict=True))
            common = []
            changes = {"A": [], "C": []}
            for columns in quadruples:
                ids = {row["geometry_id"] for row in columns}
                if len(ids) != 1:
                    raise ValueError("Mismatched strip identity across B19 frames")
                recorded = [row["known_drag_n"] is not None for row in columns]
                if all(recorded):
                    common.append(columns)
                for j, strategy in enumerate(("A", "C")):
                    if recorded[j] != recorded[j + 2]:
                        changes[strategy].append(dict(strip=columns[j]["geometry_id"],
                                                      original_supported=recorded[j],
                                                      normalized_supported=recorded[j + 2]))
            original_delta = sum(columns[1]["known_drag_n"] - columns[0]["known_drag_n"] for columns in common)
            corrected_delta = sum(columns[3]["known_drag_n"] - columns[2]["known_drag_n"] for columns in common)
            report["same_strip_frame_comparison"] = dict(shared_strip_count=len(common),
                total_strip_count=len(quadruples), original_C_minus_A_profile_n=original_delta,
                normalized_C_minus_A_profile_n=corrected_delta, difference_n=corrected_delta-original_delta,
                changed_support=changes)
    write_json(args.report, report)


if __name__ == "__main__":
    main()
