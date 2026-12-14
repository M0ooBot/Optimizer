"""Method C diagnostic against the retrospective RPI spatial case family."""

from argparse import ArgumentParser
import gzip
from pathlib import Path
from time import perf_counter

from ..vsm.run import DensePolarTable, Track, emit, environment, peak_rss_bytes, write_json
from .geometry import CONDITIONS, VARIANTS, adapter_geometry, load_rpi_fixture


def run(fixtures, output):
    output.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    events, results = [], []
    with gzip.open(output / "rpi-C-records.jsonl.gz", "wt", encoding="utf-8", compresslevel=5) as stream:
        for specimen in CONDITIONS:
            for variant in VARIANTS:
                case_start = perf_counter()
                fixture = load_rpi_fixture(fixtures, specimen, variant)
                table = DensePolarTable(adapter_geometry(fixture))
                prepare = perf_counter() - case_start
                track = Track(fixture, table, fixture["speed_ms"], 32, branch="published_sequence",
                              configuration=variant, primary_budget=32)
                # Keep the reported high-angle frames in view even after the
                # supported model path ends. Those states remain diagnostic.
                raw = track.scheduled(range(23), stop_on_operating_break=False)
                details = track.event(raw)
                events.append(dict(
                    specimen_id=specimen, method="C", branch="published_sequence", geometry_variant=variant,
                    alpha_interval_deg=details.get("event_alpha_bracket_deg"),
                    eta_interval=([details["event_eta"], details["event_eta"]]
                                  if details.get("whole_wing_event_supported") else None),
                    criterion="first modeled section alpha-peak passage at three-quarter chord",
                    event_eligible=details.get("whole_wing_event_supported", False),
                    reason=details.get("reason", details.get("attribution")), native_event=details,
                ))
                emit(stream, track.rows)
                results.append(dict(
                    specimen_id=specimen, geometry_variant=variant,
                    scheduled=len(raw), attempts=len(track.rows),
                    numerically_converged=sum(row["case"]["solver_converged"] for row in raw),
                    operating_screen_passes=sum(row["case"]["operating_polar_supported"] for row in raw),
                    whole_wing_peak_screen_passes=sum(row["case"]["event_eligible"] for row in raw),
                    supported_peak_panels_by_alpha=[{
                        key: row["case"].get(key) for key in (
                            "alpha_deg", "supported_peak_panel_count", "operating_polar_supported",
                            "final_table_coverage", "failure_reason",
                        )
                    } for row in raw],
                    preparation_seconds=prepare, elapsed_seconds=perf_counter() - case_start,
                ))
                print(specimen, variant, events[-1]["reason"], flush=True)
    write_json(output / "rpi-C-events.json", dict(
        events=events, reductions=results, environment=environment(),
        elapsed_seconds=perf_counter() - start, peak_rss_bytes=peak_rss_bytes(),
    ))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.fixtures, args.output)
