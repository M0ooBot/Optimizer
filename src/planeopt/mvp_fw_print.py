"""Segment the sampled outer-panel envelope in its standing print orientation."""

from itertools import product
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial import ConvexHull, QhullError
from scipy.spatial.transform import Rotation

from .mvp_candidate import PENDING_FULL_CAD_EXPORT, content_hash, local_bytes

_BUILD_MM = 256.0
_QUADRANT = math.pi / 2
_DIMENSION_TOLERANCE_MM = 1e-7


def _footprint(points):
    """Minimize the side of a square enclosing the projected section outlines."""
    try:
        hull = points[ConvexHull(points).vertices]
    except QhullError:
        # A line fits most efficiently along a diagonal of the build plate.
        direction = points[np.argmax(np.linalg.norm(points - points[0], axis=1))] - points[0]
        angle = math.atan2(direction[1], direction[0]) - math.pi / 4
        return (*_extents(points, angle), angle % _QUADRANT)
    edges = np.roll(hull, -1, axis=0) - hull
    angles = np.unique(np.r_[0, np.arctan2(edges[:, 1], edges[:, 0]) % _QUADRANT, _QUADRANT])
    best = (math.inf, math.inf, 0.0)
    candidates = list(angles)
    for lo, hi in zip(angles[:-1], angles[1:], strict=True):
        a = (lo + hi) / 2
        basis_u = np.array([math.cos(a), math.sin(a)])
        basis_v = np.array([-math.sin(a), math.cos(a)])
        u, v = hull @ basis_u, hull @ basis_v
        du = hull[u.argmax()] - hull[u.argmin()]
        dv = hull[v.argmax()] - hull[v.argmin()]
        # The width and depth are each concave here with fixed support
        # points. An interior minimum of their maximum requires equality.
        cosine = du[0] - dv[1]
        sine = du[1] + dv[0]
        crossing = math.atan2(-cosine, sine) % math.pi
        if lo < crossing < hi:
            candidates.append(crossing)
    for a in candidates:
        width, depth = _extents(hull, a)
        if max(width, depth) < max(best[:2]):
            best = width, depth, a
    return best


def _extents(points, angle):
    c, s = math.cos(angle), math.sin(angle)
    return tuple(float(v) for v in np.ptp(points @ np.array([[c, -s], [s, c]]), axis=0))


def _arc_parameters(profile):
    lengths = np.r_[0, np.linalg.norm(np.diff(profile, axis=0), axis=1)].cumsum()
    return lengths / lengths[-1]


def _sampled_outlines(sections):
    profiles = [np.asarray(section.profile) for section in sections]
    if len({len(profile) for profile in profiles}) > 1:
        parameters = [_arc_parameters(profile) for profile in profiles]
        common = np.unique(np.concatenate(parameters))
        profiles = [np.column_stack([np.interp(common, p, column) for column in profile.T])
                    for p, profile in zip(parameters, profiles, strict=True)]
    return np.stack([section.skin_mm(profile) for section, profile in zip(sections, profiles, strict=True)])


def _between(stations, values, station):
    index = int(np.searchsorted(stations, station, side="right") - 1)
    if index == len(stations) - 1:
        return values[index]
    fraction = (station - stations[index]) / (stations[index + 1] - stations[index])
    return values[index] + fraction * (values[index + 1] - values[index])


def _panel_segments(rows, build_volume_mm=_BUILD_MM):
    """Greedily cut each segment at the farthest feasible guide station."""
    stations, sections = zip(*rows, strict=True)
    stations = np.asarray(stations, dtype=float)
    outlines = _sampled_outlines(sections)
    chords = np.asarray([section.chord_axis for section in sections])
    ups = np.asarray([section.up_axis for section in sections])
    segments = []
    start, tip = stations[0], stations[-1]
    while start < tip:
        root_ring = _between(stations, outlines, start)
        chord = _between(stations, chords, start)
        chord = chord / np.linalg.norm(chord)
        up = _between(stations, ups, start)
        up = up - (up @ chord) * chord
        up = up / np.linalg.norm(up)
        vertical = np.cross(chord, up)
        base = root_ring[0]

        def dimensions(end):
            interior = outlines[(stations > start) & (stations < end)]
            rings = np.concatenate([root_ring[None], interior,
                                    _between(stations, outlines, end)[None]], axis=0)
            points = rings.reshape(-1, 3) - base
            height = float(np.ptp(points @ vertical))
            width, depth, rotation = _footprint(points @ np.column_stack([chord, up]))
            return height, width, depth, rotation

        def fits(dimensions_mm):
            return max(dimensions_mm[:3]) <= build_volume_mm + _DIMENSION_TOLERANCE_MM

        end = tip
        final_dims = dimensions(end)
        if not fits(final_dims):
            lo, hi = start, tip
            if not fits(dimensions(start)):
                return segments, f"The root face at {start:.2f} mm exceeds the build plate"
            while hi - lo > 1e-6:
                mid = (lo + hi) / 2
                if fits(dimensions(mid)):
                    lo = mid
                else:
                    hi = mid
            end = lo
            if end - start <= 1e-6:
                return segments, f"No segment beyond {start:.2f} mm fits the build volume"
            final_dims = dimensions(end)
        height, width, depth, rotation = final_dims
        segments.append(dict(
            start_station_mm=float(start), end_station_mm=float(end), height_mm=height,
            footprint_width_mm=width, footprint_depth_mm=depth, plate_rotation_deg=math.degrees(rotation),
        ))
        start = end
    return segments, None


def _verified_piece_orientation(path, build_volume_mm):
    import cadquery as cq
    from OCP.Bnd import Bnd_Box, Bnd_OBB
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf

    shape = cq.importers.importStep(str(path)).val()
    solids = shape.Solids()
    if len(solids) != 1 or not shape.isValid():
        return dict(status="open", reason="Expected a valid single-solid STEP piece")
    solid = solids[0].wrapped
    obb = Bnd_OBB()
    BRepBndLib.AddOBB_s(solid, obb, False, True, False)
    bases = [np.eye(3)]
    if not obb.IsVoid():
        bases.append(np.asarray([axis.Coord() for axis in (obb.XDirection(), obb.YDirection(), obb.ZDirection())]))
    best_dimensions = None
    best_rotation = None
    for other in product((0, 30, 45, 60), repeat=3):
        for base in bases:
            rotation = Rotation.from_euler("xyz", other, degrees=True).as_matrix() @ base
            transform = gp_Trsf()
            transform.SetValues(*np.column_stack([rotation, np.zeros(3)]).ravel())
            rotated = BRepBuilderAPI_Transform(solid, transform, False).Shape()
            bounds = Bnd_Box()
            BRepBndLib.AddOptimal_s(rotated, bounds, False, False)
            box = bounds.Get()
            dims = (np.asarray(box[3:]) - box[:3]).tolist()
            if best_dimensions is None or max(dims) < max(best_dimensions):
                best_dimensions, best_rotation = dims, rotation.tolist()
            if max(dims) <= build_volume_mm + _DIMENSION_TOLERANCE_MM:
                return dict(status="pass", dimensions_mm=dims, cad_to_build_rotation=rotation.tolist())
    return dict(status="open", reason="No tested orientation fits",
                dimensions_mm=best_dimensions, cad_to_build_rotation=best_rotation)


def _piece_fit(candidate, build_volume_mm):
    # The designer splits the centre for printing. Its sampled extents are
    # reported in the native CAD frame, including the mirrored half.
    geometry = candidate.fw_geometry
    centre = np.concatenate([section.skin_mm(np.asarray(section.profile))
                             for _, section in geometry.main_rows[:geometry.centre_index + 1]])
    centre_extents = np.ptp(centre, axis=0)
    centre_extents[0] = 2 * np.abs(centre[:, 0]).max()
    pieces = {"centre_section": dict(status="information", reason="Designer splits for printing",
                                     dimensions_mm=centre_extents.tolist(),
                                     frame="WingBuilder CAD xyz, full centre, sampled section outlines")}
    for role in ("tip_fin_left", "tip_fin_right"):
        name = f"{role}.step"
        if candidate.folder is None or name not in candidate.hashes:
            reason = PENDING_FULL_CAD_EXPORT if candidate.export_mode == "light" else "Bound STEP piece unavailable"
            pieces[role] = dict(status="open", reason=reason)
            continue
        data = local_bytes(candidate.folder, name)
        if content_hash(data) != candidate.hashes[name]:
            raise ValueError(f"Candidate piece checksum changed during evaluation: {name}")
        try:
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / name
                path.write_bytes(data)
                pieces[role] = _verified_piece_orientation(path, build_volume_mm)
        except ImportError:
            pieces[role] = dict(status="open", reason="STEP orientation verification requires the cad extra")
        except (RuntimeError, ValueError) as error:
            pieces[role] = dict(status="open", reason=f"STEP orientation verification failed: {error}")
    return pieces


def flying_wing_print_fit(candidate, *, projected_span_min, projected_span_max, build_volume_mm):
    if candidate is None or candidate.fw_geometry is None:
        return None, "Sampled flying-wing geometry is unavailable for print fit", {}
    geometry = candidate.fw_geometry
    span = geometry.projected_span_m
    segments, failure = _panel_segments(geometry.main_rows[geometry.centre_index:], build_volume_mm)
    pieces = _piece_fit(candidate, build_volume_mm)
    detail = dict(projected_span_m=span, segments=segments,
                  segments_per_half=len(segments) if failure is None else None,
                  build_volume_mm=[build_volume_mm] * 3, manufactured_piece_fit=pieces)
    if candidate.export_mode == "light":
        detail["projected_span_basis"] = "WingBuilder design-law preview of the fin caps"
        detail["section_piece_screen"] = candidate.light_analysis["print_fit"]
    if not projected_span_min <= span <= projected_span_max:
        return False, f"Projected span {span:.3f} m is outside {projected_span_min:g}–{projected_span_max:g} m", detail
    if failure:
        return False, failure, detail
    segment_reason = f"Sampled outer panel fits in {len(segments)} upright segments per half"
    missing = [role for role in ("tip_fin_left", "tip_fin_right") if pieces[role]["status"] != "pass"]
    if missing:
        return None, f"{segment_reason}. CAD orientation remains open for {', '.join(missing)}", detail
    return True, f"{segment_reason}. Both capped fins fit. The designer splits the centre for printing", detail
