"""Recover native stock iteration and lattice-build counts from saved logs."""

import argparse
from pathlib import Path
import re

from tools.aero29.baseline.freeze import write_json

ITERATION_HEADER = re.compile(r"^ iter d\(alpha\)", re.M)
NEWTON = re.compile(r"^\s+\d{1,2}\s+[-+]?\d+\.\d+[ED][-+]\d+", re.M)


def reduce_log(path):
    text = path.read_text(errors="replace")
    headers = list(ITERATION_HEADER.finditer(text))
    complete = [file.stem for file in sorted(path.parent.glob("*.ready"))]
    if len(complete) > len(headers):
        raise ValueError(f"Missing native iteration headers in {path}")
    runs = []
    for i, start in enumerate(headers):
        left = 0 if i == 0 else start.start()
        right = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        record = text[left:right]
        runs.append(dict(case=complete[i] if i < len(complete) else None,
                         reported_newton_rows=len(NEWTON.findall(record)),
                         normalwash_builds=record.count("Building normalwash AIC matrix"),
                         normalwash_factorizations=record.count("Factoring normalwash AIC matrix"),
                         bound_vortex_builds=record.count("Building bound-vortex velocity matrix"),
                         native_CDCL_warnings=record.count("CDCL: input CL data out of order")))
    fields = ("reported_newton_rows", "normalwash_builds", "normalwash_factorizations",
              "bound_vortex_builds", "native_CDCL_warnings")
    return dict(actions=len(runs), **{field: sum(row[field] for row in runs) for field in fields},
                verified_ready_files=len(complete), case_assignment="ordered native headers and verified reports",
                cases=runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = {directory: reduce_log(args.root / directory / "stdout.log") for directory in (
        "sparse-native", "withheld-native", "trim/candidate-native", "trim/direct-native", "cg/stock-rebased",
        "climb-seed/native", "climb-seed-02/native",
    ) if (args.root / directory / "stdout.log").is_file()}
    write_json(args.out, report)


if __name__ == "__main__":
    main()
