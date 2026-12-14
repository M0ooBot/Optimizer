"""Make a controlled neutral-wing sweep change from a frozen WingBuilder export."""

import argparse
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import math

from planeopt.mvp_candidate import _sections
from planeopt.mvp_fw_geometry import flying_wing_models, read_flying_wing_geometry

from tools.aero29.history.replay_w7 import digest


def sweep_sections(sections, manifest, delta_tangent):
    """Translate whole constant-y sections and carry the fin with its root."""
    if not math.isfinite(delta_tangent):
        raise ValueError("Sweep tangent change must be finite")
    sections = deepcopy(sections)
    manifest = deepcopy(manifest)
    wing = sections[manifest["wing_key"]]
    tip_fin = manifest["tip_fin"]
    fin = sections[tip_fin["sections_key"]]
    centre_mm = manifest["centre_section"]["outer_station_mm"]

    def update(coordinates):
        outer_span_mm = max(0., abs(coordinates[0]) - centre_mm)
        # Study CAD coordinates are (span-left, up, forward) in millimetres.
        coordinates[2] -= delta_tangent * outer_span_mm

    for _, section in wing:
        update(section["le_mm"])
    joint = tip_fin["joint_plane_right"]["point_mm"]
    original_forward_mm = joint[2]
    update(joint)
    fin_translation = joint[2] - original_forward_mm
    for _, section in fin:
        section["le_mm"][2] += fin_translation
    for elevon in manifest["elevons"].values():
        for end in ("start", "end"):
            update(elevon[f"hinge_{end}_mm"])
    return sections, manifest


def load_sweep(bundle, delta_tangent):
    sections_path = bundle / "sections.json"
    manifest = json.loads((bundle / "candidate.json").read_bytes())
    if digest(sections_path) != manifest["sections_sha256"]:
        raise ValueError("Source sections.json does not match the frozen manifest")
    return sweep_sections(json.loads(sections_path.read_bytes()), manifest, delta_tangent)


def swept_candidate(candidate, delta_tangent):
    sections, manifest = load_sweep(candidate.folder, delta_tangent)
    geometry = read_flying_wing_geometry(manifest, sections, _sections)
    revision = f"{candidate.revision}-sweep-only"
    full, bare = flying_wing_models(revision, geometry, manifest["datum_offset_xyz_m"])
    return replace(candidate, revision=revision, bare_airplane=bare, airplane=full, fw_geometry=geometry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--delta-tangent", type=float, default=-0.14)
    args = parser.parse_args()
    sections, manifest = load_sweep(args.bundle, args.delta_tangent)
    # Apply the same joint, hinge and profile checks as the production bundle reader.
    read_flying_wing_geometry(manifest, sections, _sections)
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / "sections.json"
    path.write_text(json.dumps(sections, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    metadata = {
        "source_revision": manifest["source_revision"],
        "source_sections_sha256": manifest["sections_sha256"],
        "swept_sections_sha256": digest(path),
        "delta_outer_le_tangent": args.delta_tangent,
        "wing_key": manifest["wing_key"],
        "centre_section": manifest["centre_section"],
        "tip_fin": manifest["tip_fin"],
        "elevons": manifest["elevons"],
        "datum_offset_xyz_m": manifest["datum_offset_xyz_m"],
    }
    (args.output / "study-geometry.json").write_text(
        json.dumps(metadata, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
