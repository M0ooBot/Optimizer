"""Check cached polar interpolation against actual local contour queries."""

from argparse import ArgumentParser
from pathlib import Path

from ..geometry.fixtures import CASE_IDS, adapter_geometry, load_fixture
from .analysis import emit_csv, read_rows

import numpy as np

from common import polar


def run(fixtures, results):
    audit = []
    for name in CASE_IDS:
        fixture = load_fixture(fixtures, name)
        geometry = adapter_geometry(fixture)
        rows = read_rows(results / f"controlled-{name}.jsonl.gz")
        for n in (32, 64):
            at_speed = [r for r in rows if r["case"]["speed_ms"] == 8. and r["case"]["panels_per_half"] == n
                        and r["case"]["configuration"] == "primary"]
            demand = next(r for r in at_speed if r["case"].get("demand_target") == "cl_0.05"
                          and r["case"].get("demand_supported"))
            upper = max((r for r in at_speed if r["case"]["attempt_stage"] == "scheduled"
                         and r["case"]["operating_polar_supported"]), key=lambda row: row["case"]["alpha_deg"])
            for state in (demand, upper):
                context = state["case"]
                right = [s for s in state["strips"] if s["y_m"] > 0]
                for label, target in (("historical_inboard", .08), ("competing_outer", .304),
                                      ("elevon_midpoint", float(np.mean(fixture["control_y_m"])))):
                    strip = min(right, key=lambda row: abs(row["y_m"] - target))
                    y = strip["y_m"]
                    profile = geometry.sample([y])[2][0]
                    reference = polar(profile, np.array([strip["reynolds"]]), np.array([strip["alpha_section_deg"]]))
                    exact_cl = reference["CL"][0]
                    exact_conf = reference["analysis_confidence"][0]
                    audit.append(dict(
                        variant=name, panels_per_half=n, record_id=context["record_id"],
                        geometric_alpha_deg=context["alpha_deg"], region=label, strip_station_m=y,
                        section_alpha_deg=strip["alpha_section_deg"], section_re=strip["reynolds"],
                        solved_cl=strip["cl_local"], interpolated_final_re_cl=strip["cl_at_final_re"],
                        exact_export_contour_cl=exact_cl,
                        exact_minus_interpolated_cl=exact_cl - strip["cl_at_final_re"],
                        interpolated_confidence=strip["operating_confidence"], exact_contour_confidence=exact_conf,
                    ))
    emit_csv(results / "exact-local-contour-audit.csv", audit)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    run(args.fixtures, args.results)
