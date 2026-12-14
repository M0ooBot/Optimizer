"""Freeze and unpack the original issue-28 B19 screen inputs."""

import argparse
import gzip
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import tarfile

from planeopt.mvp_candidate import candidate_input_names, read_candidate


ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "docs/studies/fw3-issue-28"
ARCHIVE = STUDY / "baseline" / "b19-frozen.tar.gz"
MANIFEST = STUDY / "baseline" / "manifest.json"
BUNDLE = Path("inputs/designs/flying-wing-1/geometry/b19")
RUN_ID = "development_screen-a2f7ff2f38ca418da9bb273e6b6df495"
SECTIONS_SHA256 = "beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267"
AVL_SHA256 = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _archive(run_dir, paths, archive):
    with archive.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w") as stream:
            for path in sorted(paths):
                member = stream.gettarinfo(str(run_dir / path), arcname=path.as_posix())
                member.mode, member.mtime, member.uid, member.gid = 0o644, 0, 0, 0
                member.uname, member.gname = "", ""
                with (run_dir / path).open("rb") as data:
                    stream.addfile(member, data)


def verify_inputs(destination, manifest):
    """Require the archived digest of every frozen input before replay."""
    for filename, expected in manifest["input_sha256"].items():
        path = destination / filename
        if not path.is_file() or sha256(path) != expected:
            raise ValueError(f"Mismatch in frozen B19 file {filename}")


def unpack(destination, archive=ARCHIVE):
    """Unpack the verified archive for replay. Returns the B19 geometry bundle."""
    data = json.loads(MANIFEST.read_text())
    if sha256(archive) != data["archive_sha256"]:
        raise ValueError("Archived B19 replay file checksum mismatch")
    destination.mkdir(parents=True, exist_ok=False)
    with tarfile.open(archive, "r:gz") as evidence:
        evidence.extractall(path=destination, filter="data")
    verify_inputs(destination, data)
    return destination / BUNDLE


def freeze(run_dir, avl):
    bundle_dir = run_dir / BUNDLE
    if sha256(bundle_dir / "sections.json") != SECTIONS_SHA256:
        raise ValueError("The B19 sections file differs from the archived issue geometry")
    if sha256(avl) != AVL_SHA256:
        raise ValueError("The AVL executable differs from the original stock WSL binary")
    candidate = read_candidate(bundle_dir)
    full, bare = candidate.airplane, candidate.bare_airplane
    run = json.loads((run_dir / "result.json").read_text())
    if run["run_id"] != RUN_ID or run["input_hashes"]["sections.json"] != SECTIONS_SHA256:
        raise ValueError("Run provenance does not match issue 28")
    paths = [p.relative_to(run_dir) for p in (run_dir / "inputs").rglob("*") if p.is_file()]
    paths += [Path("result.json"), Path("B19-screen.md")]
    required = {BUNDLE / file for file in candidate_input_names(candidate.manifest)}
    if not required <= set(paths):
        raise ValueError("Some required original candidate files are absent")
    ARCHIVE.parent.mkdir(exist_ok=True)
    _archive(run_dir, paths, ARCHIVE)
    stall = next(row for row in run["categories"] if row["id"] == "stall")["evidence"][0]["detail"]
    trims = next(row for row in run["categories"] if row["id"] == "pitch_trim")["evidence"]
    guard = run["cg_screen"]["stall_guard"]
    atmosphere = guard["atmosphere"]
    write_json(MANIFEST, {
        "schema": 1,
        "case_id": "b19-issue28-exact",
        "run_id": RUN_ID,
        "archive": ARCHIVE.name,
        "archive_sha256": sha256(ARCHIVE),
        "input_sha256": {path.as_posix(): sha256(run_dir / path) for path in sorted(paths)},
        "optimizer_commit": "d641fc2f190df79a18016d8b3f9ee35e6eea97d5",
        "wingbuilder_commit": candidate.manifest["wingbuilder_commit"],
        "wingbuilder_export_mode": candidate.manifest["export_mode"],
        "bindings": {
            "python": platform.python_version(),
            **{name: version(name) for name in ("aerosandbox", "neuralfoil", "numpy", "scipy", "matplotlib")},
            "avl": "3.52, stock WSL",
            "avl_sha256": sha256(avl),
            "openfoam": "14",
        },
        "geometry": {
            "sections_sha256": SECTIONS_SHA256,
            "axis_map_to_asb": "CAD (-z,-x,+y)/1000 plus datum_offset_xyz_m; ASB x aft, y starboard, z up",
            "datum_offset_xyz_m": candidate.manifest["datum_offset_xyz_m"],
            "bare_semispan_m": float(bare.wings[0].xsecs[-1].xyz_le[1]),
            "full_projected_semispan_m": full.b_ref / 2,
            "main_wing_reference_area_m2": bare.s_ref,
            "reference_mac_m": bare.c_ref,
            "reference_span_m": bare.b_ref,
            "main_wing_stations_per_side": len(bare.wings[0].xsecs),
            "full_wing_stations_per_side": len(full.wings[0].xsecs),
            "centre_end_guide_mm": candidate.manifest["centre_section"]["outer_station_mm"],
            "elevons_cad_mm": candidate.manifest["elevons"],
            "avl_section_hinge_fractions": candidate.fw_geometry.hinge_fractions,
            "avl_hinge_vector_asb": candidate.fw_geometry.hinge_direction_asb,
            "scope": "Uncut wing. Bare ends at fin joints. Full includes both blends/fins as one continuous wing.",
        },
        "issue_baseline": {
            "atmosphere": atmosphere,
            "kinematic_viscosity_m2_s": atmosphere["dynamic_viscosity_pa_s"] / atmosphere["density_kg_m3"],
            "speed_m_s": stall["linear_load_sample_speed_ms"],
            "mass_kg": guard["mass_kg"],
            "section_factor": stall["section_factor"],
            "angles_deg": stall["linear_load_sample_alpha_deg"],
            "sideslip_deg": 0,
            "controls_deg": stall["control_deflections_deg"],
            "avl_issue_moment_reference_asb_m": [0., 0., 0.],
            "propeller_flow": False,
            "stall_saved": {k: v for k, v in stall.items() if not k.startswith("stations_") and k != "ratios_at_stall"},
        },
        "cruise_reference": {
            "forward_grid_power_off": trims[0]["detail"],
            "forward_grid_power_on": trims[1]["detail"],
            "selected_cg": run["cg_screen"]["proposed_station"],
        },
        "holdouts": {
            "span_load_and_moment": "NACA TN 2284 swept series with AR closest to 3.5, highest positive sweep",
            "W7_loading_fit_angles_deg": [0, 4],
            "W7_check_angles_deg": [2, 6, 8],
            "cruise_check_speed_m_s": 16,
            "drag_decision_sensitivity_cd": .005,
            "drag_decision_sensitivity_at_12_m_s": {"N": .109, "aerodynamic_W": 1.31},
            "fitting_to_references": False,
        },
        "scoring": {
            "span": "Compare physical strip overlaps in N, central shares in percentage points and width-weighted load density error. Suppress shares when absolute total CL < .01.",
            "performance": "Report signed bias, MAE, maximum absolute error and sample counts with missing/failed states in coverage. Compare absolute Cd at matched CL and conditions. Separate measurement, numerics and modelling uncertainty.",
            "review_triggers": "Compare neutral point ±3% MAC and first separated region ±10% semispan. Review any decision flip with propagated uncertainty.",
            "viscous_models": "Keep each solver's native path separate from the NeuralFoil common-section-polar path.",
        },
        "source_notes": [
            "Raw issue strip table comes from b19-4deg-strips.csv; see the investigation and audit worksheets for reference conventions.",
            "The exact archived sections include the original MH45-derived contours. Replay does not require re-running Wing Builder or finding its input DAT.",
            "All nine saved CG stations remain unresolved. Use the forward grid point for fixed-reference comparisons.",
        ],
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    freezer = sub.add_parser("freeze")
    freezer.add_argument("run", type=Path)
    freezer.add_argument("avl", type=Path)
    extractor = sub.add_parser("unpack")
    extractor.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command == "freeze":
        freeze(args.run, args.avl)
    else:
        print(unpack(args.destination))
