"""Repeat the W7 calculation using the frozen input to a historical evaluation."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import read_candidate
from planeopt.mvp_fw_checks import wing_stall


def audit_stations(y, ratios, tip, midpoint):
    """Record the competing peaks and the remaining control reserve."""
    y = np.asarray(y)
    ratios = np.asarray(ratios)
    right = y >= 0
    y, ratios = y[right], ratios[right]
    order = np.argsort(y)
    y, ratios = y[order], ratios[order]

    def peak(mask):
        j = np.flatnonzero(mask)[np.argmax(ratios[mask])]
        return {
            "eta": float(y[j] / tip),
            "y_m": float(y[j]),
            "utilization": float(ratios[j]),
        }

    inboard = peak(y / tip <= 0.6)
    outboard = peak(y / tip > 0.6)
    midpoint_ratio = float(np.interp(midpoint, y, ratios))
    return {
        "inboard_peak": inboard,
        "outboard_peak": outboard,
        "inboard_minus_outboard": inboard["utilization"] - outboard["utilization"],
        "outboard_last_tenth": peak(y / tip >= 0.9),
        "elevon_midpoint_utilization": midpoint_ratio,
        "elevon_midpoint_reserve": 1 - midpoint_ratio,
    }


def hinge_interval(candidate):
    wing = candidate.bare_airplane.wings[0]
    positions = [
        float(section.xyz_le[1])
        for section, fraction in zip(wing.xsecs, candidate.fw_geometry.hinge_fractions, strict=True)
        if fraction is not None
    ]
    return min(positions), max(positions)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Frozen evaluation run directory")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    frozen = args.archive
    result_path = frozen / "result.json"
    result = json.loads(result_path.read_bytes())
    folder = frozen / "inputs" / "designs" / "flying-wing-1" / "geometry" / result["revision"]
    candidate = read_candidate(folder)
    if candidate is None:
        raise ValueError(f"Cannot read archived candidate at {folder}")
    warm = result["requirements"]["W7"]["checks"]["stall_speed"]
    atmosphere = Atmosphere.from_provenance(result["comparison_conditions"]["atmospheres"]["warm_day"])
    # W7 computes with the heaviest expected mass among the recorded mass cases.
    mass = max(case["mass_kg"] for case in result["mass_cases"].values())
    plane = candidate.bare_airplane
    interval = hinge_interval(candidate)
    tip = float(plane.wings[0].xsecs[-1].xyz_le[1])
    replay = wing_stall(plane, mass, atmosphere, interval, section_factor=warm["section_factor"])
    differences = {}
    for field in ("v_stall_ms", "critical_semispan_fraction", "elevon_section_lift_fraction",
                  "cl_at_first_section_stall", "linear_load_sample_cl", "ratios_at_stall",
                  "stations_y", "stations_cl_max"):
        differences[field] = float(np.max(np.abs(np.asarray(replay[field]) - np.asarray(warm[field]))))
    if max(differences.values()) > 1e-5:
        raise ValueError(f"Warm W7 replay differs from archive: {differences}")
    output = {
        "evaluation": result["run_id"],
        "optimizer_commit": result["provenance"]["source_git"]["commit"],
        "wingbuilder_commit": candidate.manifest["wingbuilder_commit"],
        "source_revision": candidate.manifest["source_revision"],
        "versions": result["provenance"]["solver_versions"],
        "sha256": {
            label: digest(path) for label, path in (
                ("candidate.json", folder / "candidate.json"),
                ("sections.json", folder / "sections.json"), ("definition.json", folder / "definition.json"),
                ("workbook.xlsx", folder.parent.parent / "workbook.xlsx"),
            )
        },
        "mass_kg": mass,
        "atmosphere": atmosphere.provenance(),
        "reference": result["provenance"]["reference_dimensions"],
        "full_w7_status": result["requirements"]["W7"]["status"],
        "reported_expected_speed_margin_ms": warm["expected_margin"],
        "replay_minus_archive_max_absolute": differences,
        "modeled_first_section_limit": {
            field: replay[field] for field in (
                "v_stall_ms", "critical_semispan_fraction", "critical_y",
                "cl_at_first_section_stall", "section_factor", "linear_load_sample_alpha_deg",
                "linear_load_sample_cl", "linear_load_sample_speed_ms", "spanwise_resolution",
            )
        },
        "station_audit": audit_stations(replay["stations_y"], replay["ratios_at_stall"], tip,
                                        replay["elevon_mid_y_m"]),
        "saved_launch": {},
    }
    output["sha256"]["result.json"] = result.get("original_result_sha256", digest(result_path))
    if "original_result_sha256" in result:
        output["sha256"]["bundled_replay_record.json"] = digest(result_path)
    for day, conditions in result["flight_evidence"].items():
        launch = conditions["cases"]["pack_forward launch"]
        output["saved_launch"][day] = {
            state: {
                field: launch[state][field] for field in
                ("speed_ms", "alpha_deg", "deflection_deg", "cg_xyz_m", "aircraft_cl")
            }
            for state in ("off", "on") if launch.get(state)
        }
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
