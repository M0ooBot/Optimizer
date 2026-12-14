"""Prepare the issue 28 OpenFOAM 14 SA recipe on frozen neutral wing sections."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def wing_rings(path):
    rows = json.loads(path.read_text())["wing"]
    half = []
    for _, row in rows:
        leading_edge = np.asarray(row["le_mm"])
        profile = np.asarray(row["profile"])
        axes = np.asarray([row["chord_axis"], row["up_axis"]])
        half.append(1e-3 * (leading_edge + row["chord_mm"] * (profile @ axes)))
    half = np.asarray(half)
    if half.shape[1] != 481 or np.any(np.diff(half[:, 0, 0]) >= 0):
        raise ValueError("Expected the frozen wing's ordered half-span and 481-point profiles")
    if not np.allclose(half[0, :, 0], 0.0, atol=1e-12, rtol=0):
        raise ValueError("Expected the first station to be on the symmetry plane")
    return np.concatenate([half[:0:-1], half * [-1, 1, 1]])


def cap_triangles(ring):
    """Close a TE–LE–TE ring by pairing its equal-count upper and lower indices."""
    half = len(ring) // 2
    indices = []
    for i in range(half):
        indices.append((i, i + 1, len(ring) - i - 1))
        if i + 1 < half:
            indices.append((i + 1, len(ring) - i - 2, len(ring) - i - 1))
    return ring[np.asarray(indices)]


def triangle_normals(triangles):
    return np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])


def loft(rings):
    a, b = rings[:-1], rings[1:]
    c, d = np.roll(b, -1, axis=1), np.roll(a, -1, axis=1)
    sides = np.concatenate(
        [np.stack(vertices, axis=-2).reshape(-1, 3, 3) for vertices in [(a, b, c), (a, c, d)]]
    )
    if triangle_normals(sides[:1])[0, 1] < 0:
        sides = sides[:, ::-1]
    caps = []
    for outward, ring in [(-1, rings[0]), (1, rings[-1])]:
        cap = cap_triangles(ring)
        if outward * triangle_normals(cap)[0, 0] < 0:
            cap = cap[:, ::-1]
        caps.append(cap)
    return np.concatenate([sides, *caps])


def write_stl(path, triangles):
    cross = triangle_normals(triangles)
    lengths = np.linalg.norm(cross, axis=1)
    volume = float((triangles[:, 0] * cross).sum() / 6)
    if np.max(abs(cross.sum(axis=0))) > 1e-8 or lengths.min() <= 0 or volume <= 0:
        raise ValueError("Expected a closed, outward-oriented loft without degenerate facets")
    data = np.zeros(len(triangles), dtype=[("normal", "<3f"), ("nodes", "<9f"), ("attr", "<u2")])
    data["normal"] = cross / lengths[:, None]
    data["nodes"] = triangles.reshape(-1, 9)
    with path.open("wb") as target:
        target.write(b"Neutral bare wing".ljust(80))
        target.write(len(triangles).to_bytes(4, "little"))
        data.tofile(target)
    return {"facets": len(triangles), "area_m2": float(lengths.sum() / 2), "volume_m3": volume}


def prepare(args):
    sys.path.insert(0, str(args.cfd_source.resolve()))
    from cfd import foam_case

    if digest(args.sections) != args.sections_sha256:
        raise ValueError(f"Unexpected hash for {args.sections}")
    rings = wing_rings(args.sections)
    args.output.mkdir()
    for folder in ("0", "constant/geometry", "system"):
        (args.output / folder).mkdir(parents=True, exist_ok=True)
    surface = args.output / "constant/geometry/wing.stl"
    loft_info = write_stl(surface, loft(rings))
    bounds = np.array(foam_case.stl_bounds(surface))
    # Include both extrema from each frozen export after rounding to STL precision.
    # This makes the historical domain and wake independent of which shape is run.
    if args.enclose:
        group = [rings, *[wing_rings(path) for path in args.enclose]]
        points = np.concatenate([item.reshape(-1, 3) for item in group]).astype(np.float32)
        bounds = (points.min(axis=0).astype(float), points.max(axis=0).astype(float))
    setup = {
        "speed_m_s": args.speed,
        "alpha_deg": args.alpha,
        "density_kg_m3": 1.1828451563007547,
        "kinematic_viscosity_m2_s": 1.5330881413253555e-5,
        "mesh": {
            "base_cell_m": args.base_cell,
            "surface_level": args.surface_level,
            "feature_level": args.surface_level + 1,
            "wake_level": 2,
            "domain_margin_spans": 2.55,
            "max_cells": args.max_cells,
        },
        "stopping": {"iteration_limit": args.iterations, "checkpoint_interval": 100},
    }
    mesh = foam_case.mesh_settings(setup, bounds)
    foam_case.make_mesh_dicts(args.output, mesh, ["wing"])
    foam_case.make_solver_dicts(args.output, setup, ["wing"])
    foam_case.dictionary(args.output, "system/decomposeParDict", "numberOfSubdomains 8;\nmethod scotch;\n")
    metadata = {
        "sections_sha256": args.sections_sha256,
        "source_sections": str(args.sections.resolve()),
        "domain_encloses": {str(path.resolve()): digest(path) for path in args.enclose},
        "stl_sha256": digest(surface),
        "foam_case_py_sha256": digest(Path(foam_case.__file__)),
        "loft": loft_info,
        "reference_area_m2": args.reference_area,
        "reference_chord_m": args.reference_chord,
        "reference_moment_point_m": [0, 0, 0],
    }
    for filename, content in (
        ("setup.json", setup), ("geometry.json", metadata), ("mesh-settings.json", mesh)
    ):
        (args.output / filename).write_text(json.dumps(content, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sections", type=Path, required=True)
    parser.add_argument("--sections-sha256", required=True)
    parser.add_argument("--enclose", type=Path, nargs="*", default=[])
    parser.add_argument("--cfd-source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--speed", type=float, required=True)
    parser.add_argument("--alpha", type=float, required=True)
    parser.add_argument("--reference-area", type=float, required=True)
    parser.add_argument("--reference-chord", type=float)
    parser.add_argument("--base-cell", type=float, default=0.105)
    parser.add_argument("--surface-level", type=int, default=5)
    parser.add_argument("--max-cells", type=int, default=2_500_000)
    parser.add_argument("--iterations", type=int, default=500)
    prepare(parser.parse_args())


if __name__ == "__main__":
    main()
