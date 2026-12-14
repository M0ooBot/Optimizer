"""Refresh measured scores from retained native solver work without rerunning XFOIL."""

import argparse
import json
from pathlib import Path

from tools.aero29.baseline.freeze import write_json

from .run import installation_summary, installed_input, reduce_mh45


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--frozen", type=Path)
    parser.add_argument("--strips", type=Path)
    parser.add_argument("--installation", type=Path)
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
        report["scores"] = installation_summary(a, c, *installed_input(args.frozen, args.strips, args.installation))
    write_json(args.report, report)


if __name__ == "__main__":
    main()


