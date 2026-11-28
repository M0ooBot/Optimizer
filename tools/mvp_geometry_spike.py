"""Archived MVP-0 probe for geometry from pinned WingBuilder and Converter trees.

Reproduce the published numbers from commit 2e9b134. See docs/MVP_SPIKE.md.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import io
import json
from multiprocessing import get_context
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

import numpy as np

WINGBUILDER = "24c3f95405426ee9f28f1cef9e611313841f9d1c"
CONVERTER = "d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105"
PLAIN_PARENT = "aircraft/phase0_shape_study/baseline.json"
CURL_PARENT = "runs/wing-b-spar/shape/constrained/redistributed/definition.json"
CURL_STEP = "runs/winglet-stress/parent-change/wing-b/open-skins.step"
CURL_RECIPE = "runs/winglet-b/stage1/build.py"
CURL_BASELINE = "runs/winglet-b/stage1/tuning/baseline/definition.json"


def extract(repo, revision, destination, *paths):
    data = subprocess.check_output(["git", "-C", str(repo), "archive", revision, *paths])
    destination.mkdir()
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(destination, filter="data")


def intervals(stop, length, spacing, required=()):
    """Uniform stations plus every applicable geometry/control boundary."""
    count = int(np.ceil(length / spacing))
    boundaries = sorted({0.0, stop, *(value for value in required if 0 < value < stop)})
    stations = sorted({*boundaries, *np.linspace(0, stop, count + 1)})
    return [value for value, following in zip(stations, stations[1:])
            if following - value > 1e-10] + [stop]


def source_sections(root, converter, output, wing_spacing, bend_spacing):
    """Run in a separate process because both repositories install as planeopt."""
    import runpy

    import cadquery as cq

    sys.path[:0] = [str(root / "src"), str(converter / "src")]
    from airfoil_converter import geometry
    from planeopt import phase0_geometry as source
    from planeopt.phase0_evidence import _fallback_step

    baseline_dir = root / "aircraft/phase0_sd7037"
    plain = source.apply_edit(
        source.load_definition(root / PLAIN_PARENT),
        name="MVP-0 plain taper",
        wing={"tip_chord_mm": 125.0},
    )
    _fallback_step(cq, plain.wing, baseline_dir, output / "plain.step")
    _fallback_step(cq, plain.tail, baseline_dir, output / "tail.step")
    source.save_definition(plain, output / "plain-definition.json")

    # Reuse WingBuilder's own profile family and approved recipe, including the
    # keep-chord 0.4 mm blunt TE and SD7037-to-symmetric profile transition.
    recipe = runpy.run_path(str(root / CURL_RECIPE))
    curl = recipe["make"](geometry)
    reference = json.loads((root / CURL_BASELINE).read_text())
    np.testing.assert_allclose(
        [curl.f0, curl.s_tip, curl.frame(curl.s_tip).chord_mm],
        [reference["attach_fraction"], reference["length_mm"], 49.65],
        atol=0.01,
    )
    curl_definition = source.load_definition(root / CURL_PARENT)
    sharp_profile = source._profile(baseline_dir.resolve())

    def phase0_rows(surface, stop=1.0, blended=None):
        hinge = surface.hinge
        length = surface.projected_span_mm - surface.tip_span_trim_mm
        stations = intervals(stop, stop * length, wing_spacing, (
            *surface.station_fractions, hinge.start, hinge.end, .5,
            surface.rake_start or 0.0, surface.rise_start or 0.0,
        ))
        # Transform the actual straight hinge to each source section plane.
        # In the blunt Wing B case, derive endpoint heights from its blunt profiles.
        def axes(fraction):
            return source.section_frame(surface, fraction) if blended is None else blended.parent_frame(fraction)

        def profile_of(frame):
            if blended is None:
                return sharp_profile
            return np.vstack([frame.profile.upper()[::-1], frame.profile.lower()[1:]]).tolist()

        hinge_centres = []
        for fraction, chord_fraction in ((hinge.start, hinge.inboard_chord_fraction),
                                         (hinge.end, hinge.outboard_chord_fraction)):
            frame = axes(fraction)
            height = sum(source._skin_heights(profile_of(frame), chord_fraction)) / 2
            hinge_centres.append(np.asarray(frame.le) + frame.chord_mm * (
                chord_fraction * np.asarray(frame.chord_axis) + height * np.asarray(frame.up_axis)
            ))
        start, end = hinge_centres

        rows = []
        for fraction in stations:
            frame = axes(fraction)
            plane_normal = frame.span_tangent if blended is None else frame.plane_normal
            hinge_fraction = None
            # Lifting line assigns this control to the interval starting here.
            if hinge.start <= fraction < hinge.end:
                axis = end - start
                along = (frame.le - start) @ plane_normal / (axis @ plane_normal)
                hinge_fraction = float((start + along * axis - frame.le) @ frame.chord_axis / frame.chord_mm)
            rows.append([fraction * length, section_dict(frame, profile_of(frame), hinge_fraction)])
        return rows

    def section_dict(frame, profile, hinge_fraction=None):
        return dict(
            le_mm=list(frame.le), chord_mm=frame.chord_mm, chord_axis=list(frame.chord_axis),
            up_axis=list(frame.up_axis), profile=profile, hinge_fraction=hinge_fraction,
        )

    curled = phase0_rows(curl_definition.wing, stop=curl.f0, blended=curl)
    bend = intervals(curl.s_tip, curl.s_tip, bend_spacing, (
        curl.s_bend * curl.d.ramp_in,
        curl.s_bend * (1 - curl.d.ramp_out),
        curl.s_bend,
    ))
    attachment = curled[-1][0]
    for station in bend[1:]:
        frame = curl.frame(station)
        profile = np.vstack([frame.profile.upper()[::-1], frame.profile.lower()[1:]])
        curled.append([attachment + station, section_dict(frame, profile.tolist())])
    payload = {
        "plain": phase0_rows(plain.wing),
        "curl": curled,
        "tail": phase0_rows(plain.tail),
        "attachment_mm": attachment,
        "plain_hinge_margin_mm": source.hinge_fit(plain.wing, baseline_dir)[0],
        "tail_hinge_margin_mm": source.hinge_fit(plain.tail, baseline_dir)[0],
    }
    (output / "sections.json").write_text(json.dumps(payload))


def load_step_skin(step):
    import cadquery as cq

    shape = cq.importers.importStep(str(step)).val()
    skin = cq.Compound.makeCompound([face for face in shape.Faces() if face.geomType() != "PLANE"])
    if not skin.Faces() or not shape.isValid():
        raise ValueError(f"Expected valid curved STEP skin in {step}")
    return skin


def init_distance_worker(step):
    global worker_skin
    worker_skin = load_step_skin(step)


def distances_to_skin(ring, skin=None):
    import cadquery as cq
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape

    if skin is None:
        skin = worker_skin
    worst = 0.0
    for point in ring:
        vertex = cq.Vertex.makeVertex(*point)
        distance = BRepExtrema_DistShapeShape(vertex.wrapped, skin.wrapped)
        if not distance.IsDone():
            raise RuntimeError("STEP distance query failed")
        worst = max(worst, distance.Value())
    return worst


def mesh_discrepancy(wing, sections, stations, step, chord_points, subdivisions, workers):
    """Sample the analysis outer skin and query the nearest STEP skin."""
    points, _ = wing.mesh_body(
        chordwise_resolution=chord_points - 1, mesh_tips=False,
        mesh_trailing_edge=False, mesh_symmetric=False,
    )
    points = points.reshape(-1, len(sections), 3).transpose(1, 0, 2)
    native = 1000 * np.stack((-points[..., 1], points[..., 2], -points[..., 0]), axis=-1)
    source = np.array([
        section.skin_mm(xsec.airfoil.repanel(n_points_per_side=chord_points).coordinates)
        for section, xsec in zip(sections, wing.xsecs, strict=True)
    ])
    placement = np.linalg.norm(native - source, axis=-1)
    subdivision_index = np.linspace(0, len(stations) - 1, (len(stations) - 1) * subdivisions + 1)
    left = subdivision_index.astype(int).clip(max=len(stations) - 2)
    fraction = subdivision_index - left
    rings = native[left] + fraction[:, None, None] * (native[left + 1] - native[left])
    guide = np.interp(subdivision_index, np.arange(len(stations)), stations)
    if workers == 1:
        skin = load_step_skin(step)
        distances = [distances_to_skin(ring, skin) for ring in rings]
    else:
        with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn"),
                                 initializer=init_distance_worker, initargs=(step,)) as pool:
            distances = list(pool.map(distances_to_skin, rings))
    worst = int(np.argmax(distances))
    return dict(
        max_skin_distance_mm=distances[worst], guide_station_mm=float(guide[worst]),
        points=rings.shape[0] * rings.shape[1],
        max_corresponding_rib_placement_error_mm=float(placement.max()),
    )


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--source":
        root, converter, output = map(Path, sys.argv[2:5])
        source_sections(root, converter, output, *map(float, sys.argv[5:]))
        return

    import aerosandbox as asb

    from planeopt.wingbuilder import Section, build_airplane

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wingbuilder", type=Path, required=True)
    parser.add_argument("--converter", type=Path, required=True)
    parser.add_argument("--wing-spacing", type=float, default=25)
    parser.add_argument("--bend-spacing", type=float, default=5)
    parser.add_argument("--chord-points", type=int, default=21)
    parser.add_argument("--subdivisions", type=int, default=2)
    parser.add_argument("--avl-executable", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if (not np.isfinite([args.wing_spacing, args.bend_spacing]).all()
            or min(args.wing_spacing, args.bend_spacing) <= 0
            or min(args.chord_points, args.subdivisions) < 2 or args.workers < 1):
        parser.error("Spacing and workers must be positive and sample counts must be at least two")

    with TemporaryDirectory(prefix="mvp-geometry-") as tmp:
        output = Path(tmp)
        root, converter = output / "wingbuilder", output / "converter"
        extract(args.wingbuilder, WINGBUILDER, root, "src/planeopt", PLAIN_PARENT, CURL_PARENT,
                CURL_RECIPE, CURL_BASELINE, CURL_STEP, "aircraft/phase0_sd7037/curves")
        extract(args.converter, CONVERTER, converter, "src")
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--source", str(root),
                        str(converter), str(output), str(args.wing_spacing), str(args.bend_spacing)],
                       check=True)
        payload = json.loads((output / "sections.json").read_text())

        results = {}
        tail_stations, tail_rows = zip(*payload["tail"], strict=True)
        tail = [Section(**row) for row in tail_rows]
        for name, step in (("plain", output / "plain.step"), ("curl", root / CURL_STEP)):
            stations, rows = zip(*payload[name], strict=True)
            sections = [Section(**row) for row in rows]
            plane = build_airplane(name, sections, tail)
            vlm = asb.VortexLatticeMethod(
                airplane=plane, op_point=asb.OperatingPoint(velocity=12, alpha=4),
                spanwise_resolution=1, chordwise_resolution=4,
            ).run()
            ll = asb.LiftingLine(
                airplane=plane, op_point=asb.OperatingPoint(velocity=12, alpha=4),
                spanwise_resolution=1,
            ).run()
            if not all(0 < result["CL"] < 2 for result in (vlm, ll)):
                raise RuntimeError(f"Unexpected 4 degree lift coefficient for {name}")
            controlled = [index for index, section in enumerate(sections)
                          if section.hinge_fraction is not None]
            results[name] = {
                "wing_sections": len(sections), "tail_sections": len(tail),
                "aileron_station_count": len(controlled),
                "aileron_panel_extent_guide_mm": [stations[controlled[0]], stations[controlled[-1] + 1]],
                "wing": mesh_discrepancy(plane.wings[0], sections, stations, step,
                                         args.chord_points, args.subdivisions, args.workers),
                "vlm_CL": float(vlm["CL"]), "lifting_line_CL": float(ll["CL"]),
            }
            if args.avl_executable is not None:
                neutral = deepcopy(plane)
                for surface in neutral.wings:
                    surface.analysis_specific_options[asb.AVL] = {
                        "wing_level_spanwise_spacing": False, "chordwise_resolution": 4,
                    }
                    for xsec in surface.xsecs:
                        xsec.control_surfaces.clear()
                        xsec.analysis_specific_options[asb.AVL] = {"spanwise_resolution": 1}
                avl = asb.AVL(
                    airplane=neutral, op_point=asb.OperatingPoint(velocity=12, alpha=4),
                    avl_command=str(args.avl_executable.resolve()), timeout=30,
                ).run()
                results[name]["avl_CL"] = avl["CL"]
        results["tail"] = mesh_discrepancy(plane.wings[1], tail, tail_stations, output / "tail.step",
                                           args.chord_points, args.subdivisions, args.workers)
        results["winglet_attachment_mm"] = payload["attachment_mm"]
        results["plain_hinge_margin_mm"] = payload["plain_hinge_margin_mm"]
        results["tail_hinge_margin_mm"] = payload["tail_hinge_margin_mm"]
        print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
