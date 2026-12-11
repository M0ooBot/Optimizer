"""Verify the detailed STEP evidence behind catalog geometry and approvals."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path


DEFAULT_CATALOG = Path(__file__).resolve().parents[1] / "data" / "catalog"
SERVO_DERIVATION = "tools/derive_servo_geometry.py"
PART_DERIVATION = "tools/validate_catalog_geometry.py"


def checked_source(entry, catalog):
    """Ensure the local original is the reviewed file for this exact catalog variant."""
    source = entry.get("geometry_source") or {}
    if not source.get("file") or not source.get("sha256"):
        raise ValueError("The catalog entry needs a detailed STEP source and SHA-256")
    if not entry.get("maker") or not entry.get("part_number") or (
        source.get("maker"), source.get("part_number")
    ) != (entry["maker"], entry["part_number"]):
        raise ValueError("STEP source identity disagrees with the catalog maker or part number")
    if not source.get("identity_basis") or not (source.get("url") or source.get("supplied")):
        raise ValueError("STEP source needs its origin and exact-variant identity evidence")
    catalog = catalog.resolve()
    path = (catalog / source["file"]).resolve()
    part_dir = catalog / "sources" / entry["id"]
    if not path.is_relative_to(part_dir) or path.suffix.lower() not in (".step", ".stp"):
        raise ValueError(f"STEP source must be inside sources/{entry['id']}")
    if not path.is_file():
        raise ValueError(f"The reviewed STEP source is missing at {path}")
    original = path.read_bytes()
    if hashlib.sha256(original).hexdigest() != source["sha256"]:
        raise ValueError("STEP source SHA-256 disagrees with the catalog record")
    if not original.lstrip().startswith(b"ISO-10303-21;"):
        raise ValueError("The source is not a readable ISO 10303 STEP exchange file")
    return path


def _shaft_axis(compound, selector):
    """Measure a reviewed cylindrical feature aligned with a signed file axis."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder

    from tools.derive_servo_geometry import DIGITS, _bounds

    direction = selector["direction"]
    if (len(direction) != 3 or sum(map(abs, direction)) != 1
            or any(v not in (-1, 0, 1) for v in direction)):
        raise ValueError("Reviewed cylinder direction must name one signed STEP axis")
    axis_index = next(i for i, v in enumerate(direction) if v)
    radius = selector["diameter_mm"] / 2
    through = selector["through_mm"]
    matching = []
    for face in compound.Faces():
        surface = BRepAdaptor_Surface(face.wrapped)
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        cylinder = surface.Cylinder()
        axis = cylinder.Axis()
        point = axis.Location().Coord()
        if (abs(cylinder.Radius() - radius) > 1e-6
                or abs(abs(axis.Direction().Coord()[axis_index]) - 1) > 1e-9
                or any(abs(point[i] - through[i]) > 1e-6 for i in range(3) if i != axis_index)):
            continue
        matching.append((_bounds(face), point, cylinder.Radius()))
    if not matching:
        raise ValueError("The STEP contains no cylindrical face matching the reviewed shaft or hub datum")
    low = min(bounds[0][axis_index] for bounds, _, _ in matching)
    high = max(bounds[1][axis_index] for bounds, _, _ in matching)
    centre = [round(coordinate, DIGITS) + 0. for coordinate in matching[0][1]]
    base, tip = centre.copy(), centre.copy()
    if direction[axis_index] < 0:
        low, high = high, low
    base[axis_index], tip[axis_index] = round(low, DIGITS) + 0., round(high, DIGITS) + 0.
    return dict(base=base, tip=tip, direction=direction, radius=round(matching[0][2], DIGITS))


def _swept_diameter(compound, hub):
    """Bound the deployed assembly's diameter around the reviewed hub axis."""
    from tools.derive_servo_geometry import DIGITS, _bounds

    base, tip = hub["base"], hub["tip"]
    transverse = [i for i, value in enumerate(hub["direction"]) if value == 0]
    steps = 16
    support = max(
        abs(extreme[i] - base[i])
        for step in range(steps)
        for extreme in _bounds(compound.rotate(tuple(base), tuple(tip), step * 90 / steps))
        for i in transverse
    )
    # Rotated AABBs measure support uniformly around the axis. Inflate by the
    # worst angle to the nearest measured direction to enclose every point.
    # Use the rounded recorded hub axis to mount the clearance bound. Allow
    # the largest displacement of a point rotated about the unrounded axis.
    axis_rounding = math.sqrt(2) * .5 * 10**-DIGITS
    diameter = 2 * (support / math.cos(math.pi / (4 * steps)) + 2 * axis_rounding)
    return math.ceil(diameter * 10**DIGITS) / 10**DIGITS


def _measure_part(path, entry):
    import cadquery as cq

    from tools.derive_servo_geometry import DIGITS, _bounds, _rounded

    solids = cq.importers.importStep(str(path)).solids().vals()
    if not solids or not all(solid.isValid() for solid in solids):
        raise ValueError("The STEP has no valid solid assembly")
    compound = cq.Compound.makeCompound(solids)
    faces = compound.Faces()
    if len(solids) == 1 and len(faces) == 6 and all(face.geomType() == "PLANE" for face in faces):
        raise ValueError("A six-face envelope box does not establish detailed part geometry")
    bounds = _bounds(compound)
    envelope = _rounded(bounds)
    span = [round(b - a, DIGITS) for a, b in zip(envelope["min"], envelope["max"], strict=True)]
    result = dict(units="mm", envelope=envelope, dimensions_xyz=span,
                  source_axes=[[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]],
                  solid_count=len(solids), face_count=len(faces))
    feature = {"motor": "output_shaft", "propeller": "hub_axis"}.get(entry["kind"])
    if feature:
        selector = entry["geometry_source"].get(feature)
        if selector is None:
            raise ValueError(f"The review must identify the STEP {feature}")
        result[feature] = _shaft_axis(compound, selector)
    if entry["kind"] == "propeller" and entry["geometry_source"].get("deployed_assembly") is True:
        hub = result["hub_axis"]
        result["swept_diameter_mm"] = _swept_diameter(compound, hub)
        axis_index = next(i for i, value in enumerate(hub["direction"]) if value)
        low, high = sorted(bound[axis_index] * hub["direction"][axis_index] for bound in bounds)
        scale = 10**DIGITS
        result["swept_axial_limits_mm"] = [math.floor(low * scale) / scale, math.ceil(high * scale) / scale]
    return result


def derive_geometry(entry, catalog):
    path = checked_source(entry, catalog)
    derivation = entry["geometry_source"].get("derivation")
    if derivation == SERVO_DERIVATION and (entry["maker"], entry["part_number"]) == ("Tower Pro", "SG90"):
        from tools.derive_servo_geometry import measure

        return measure(path)
    if derivation == PART_DERIVATION:
        return _measure_part(path, entry)
    raise ValueError("No supported offline derivation is specified for this catalog entry")


def validate_entry(entry, catalog):
    if not (stored := entry.get("geometry_mm")) or not stored.get("frame"):
        raise ValueError("The catalog needs regenerated geometry and a named installation frame")
    measured = derive_geometry(entry, catalog)
    if entry["kind"] == "propeller" and entry.get("approval") == "approved" and "swept_diameter_mm" not in measured:
        raise ValueError("Propeller approval requires the STEP assembly with blades at the flight position")
    if measured != {key: value for key, value in stored.items() if key != "frame"}:
        raise ValueError("Stored numeric geometry disagrees with the reviewed STEP source")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--part", action="append", help="Also validate this proposed catalog part ID")
    parser.add_argument("--derive", metavar="PART_ID", help="Print the regenerated numeric geometry for this part")
    args = parser.parse_args()
    entries = {path.stem: json.loads(path.read_bytes()) for path in sorted(args.catalog.glob("*.json"))}
    selected = ({args.derive} if args.derive else set(args.part or ()) |
                {name for name, entry in entries.items() if entry.get("approval") == "approved"})
    for name in sorted(selected):
        try:
            entry = entries[name]
            if name != entry["id"]:
                raise ValueError("Catalog filename and part ID disagree")
            if args.derive:
                print(json.dumps(derive_geometry(entry, args.catalog), indent=2))
            else:
                validate_entry(entry, args.catalog)
                print(f"{name} geometry verified")
        except (KeyError, OSError, ValueError, RuntimeError, ImportError) as error:
            parser.exit(1, f"{name}: {error}\n")


if __name__ == "__main__":
    main()
