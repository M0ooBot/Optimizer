"""Compare the matched RPI geometry definitions at common numerical states."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np

from ..vsm.analysis import emit_csv, read_rows
from ..vsm.run import write_json
from .geometry import CONDITIONS, VARIANTS


def reduce(directory):
    raw = read_rows(directory / "rpi-C-records.jsonl.gz")
    rows, summaries = [], []
    for specimen in CONDITIONS:
        arms = {
            variant: {r["case"]["alpha_deg"]: r["case"] for r in raw
                      if r["case"]["specimen_id"] == specimen and r["case"]["variant"] == variant
                      and r["case"]["attempt_stage"] == "scheduled"}
            for variant in VARIANTS
        }
        base, stress = [arms[k] for k in VARIANTS]
        cohort = []
        for alpha in sorted(base.keys() & stress.keys()):
            a, b = base[alpha], stress[alpha]
            valid = a["numerical_state_valid"] and b["numerical_state_valid"]
            supported = a["operating_polar_supported"] and b["operating_polar_supported"]
            cohort.append(dict(
                specimen_id=specimen, alpha_deg=alpha, paired_numerical=valid, paired_operating=supported,
                nominal_cl=a.get("cl"), te_sweep_rounding_cl=b.get("cl"),
                delta_cl=b["cl"] - a["cl"] if valid else None,
                nominal_reason=a.get("failure_reason"), rounded_reason=b.get("failure_reason"),
                nominal_peak_support=a.get("supported_peak_panel_count"),
                rounded_peak_support=b.get("supported_peak_panel_count"),
            ))
        rows += cohort
        supported = [r["delta_cl"] for r in cohort if r["paired_operating"]]
        summaries.append(dict(
            specimen_id=specimen, attempted=len(cohort), paired=len(supported),
            cl_delta_range=[min(supported), max(supported)] if supported else None,
            largest_abs_cl_delta=max(np.abs(supported)) if supported else None,
        ))
    emit_csv(directory / "rpi-C-rounding-deltas.csv", rows)
    write_json(directory / "rpi-C-rounding-summary.json", dict(cases=summaries))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    reduce(parser.parse_args().directory)
