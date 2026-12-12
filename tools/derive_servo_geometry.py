"""Measure a servo STEP once and print its simplified catalog geometry.

Usage: python tools/derive_servo_geometry.py data/catalog/sources/sg90/SG90.STEP [--check data/catalog/sg90.json]

Nothing reads the STEP at evaluation time. This script turns it into plain
numbers in the servo's own frame (the STEP's axes, millimetres), which the
catalog entry stores and WingBuilder's fit check reads:

- envelope: the tight box around every solid in the file;
- output_shaft: the cylindrical face that reaches the top of the envelope
  (the splined output), its axis, radius and length;
- case: the main body box. Its width and length are read on a 1 mm slab at
  the case bottom, its top on a 0.5 mm slab at the end opposite the shaft,
  above the tabs (the gear tower sits over the shaft end);
- mounting_tabs: their thickness on 0.5 mm slabs at both tips of the length
  axis, their width beside the case at that height;
- gear_tower: what lies between the case top and the shaft base.

The servo's axes come from the file and are checked here: the shaft must run
along +y, the tabs must reach furthest along z, and the case must be centred
on the origin.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import cadquery as cq
from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.GeomAbs import GeomAbs_Cylinder

DIGITS = 4


def _bounds(shape):
    box = Bnd_Box()
    box.SetGap(0.)
    BRepBndLib.AddOptimal_s(shape.wrapped, box, False, False)
    values = box.Get()
    return [list(values[:3]), list(values[3:])]


def _slab(solid, low, high):
    """Bounds of the solid inside an axis-aligned slab given by two corners."""
    size = [b - a for a, b in zip(low, high)]
    probe = cq.Solid.makeBox(*size, cq.Vector(*low))
    return _bounds(solid.intersect(probe))


def _rounded(bounds):
    return {"min": [round(v, DIGITS) + 0. for v in bounds[0]], "max": [round(v, DIGITS) + 0. for v in bounds[1]]}


def measure(path: Path) -> dict:
    solids = cq.importers.importStep(str(path)).solids().vals()
    if not solids or not all(solid.isValid() for solid in solids):
        raise ValueError(f"{path} has no valid solids")
    body = solids[0].fuse(*solids[1:]).clean() if len(solids) > 1 else solids[0]
    (x0, y0, z0), (x1, y1, z1) = envelope = _bounds(body)
    big = 10 * max(x1 - x0, y1 - y0, z1 - z0)

    shafts = []
    for face in body.Faces():
        surface = BRepAdaptor_Surface(face.wrapped)
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        (_, fy0, _), (_, fy1, _) = _bounds(face)
        if abs(fy1 - y1) < 1e-6:
            cylinder = surface.Cylinder()
            axis = cylinder.Axis()
            shafts.append((cylinder.Radius(), axis.Location().Coord(), axis.Direction().Coord(), fy0, fy1))
    if not shafts:
        raise ValueError("No cylindrical face reaches the top of the envelope: no output shaft found")
    radius, location, direction, shaft_base, shaft_tip = max(shafts)
    if abs(abs(direction[1]) - 1) > 1e-9:
        raise ValueError("The output shaft does not run along the file's y axis")
    shaft_x, shaft_z = location[0], location[2]

    # Tab thickness at the tips, then their width beside the case at that height
    # (the tips are rounded in plan, and the cable stubs lie below the tabs).
    tips = [_slab(body, (-big, -big, z0), (big, big, z0 + .5)), _slab(body, (-big, -big, z1 - .5), (big, big, z1))]
    tab_bottom, tab_top = min(tip[0][1] for tip in tips), max(tip[1][1] for tip in tips)
    bottom = _slab(body, (-big, y0, -big), (big, y0 + 1., big))
    case_z0, case_z1 = bottom[0][2], bottom[1][2]
    beside = [_slab(body, (-big, tab_bottom, z0), (big, tab_top, case_z0)),
              _slab(body, (-big, tab_bottom, case_z1), (big, tab_top, z1))]
    tabs = [[min(side[0][0] for side in beside), tab_bottom, z0],
            [max(side[1][0] for side in beside), tab_top, z1]]
    # The tower sits over the shaft end; read the case top at the other end.
    far = (case_z0, case_z0 + .5) if shaft_z > 0 else (case_z1 - .5, case_z1)
    top = _slab(body, (-big, tab_top + 1e-3, far[0]), (big, big, far[1]))
    case = [[bottom[0][0], y0, case_z0], [bottom[1][0], top[1][1], case_z1]]
    tower = _slab(body, (-big, case[1][1] + 1e-3, -big), (big, shaft_base - 1e-3, big))
    tower[0][1], tower[1][1] = case[1][1], shaft_base

    centre = [(a + b) / 2 for a, b in zip(*case)]
    if max(map(abs, centre)) > 1e-6:
        raise ValueError(f"The file's origin is not the case centre: {centre}")
    if not (z1 - z0 > case_z1 - case_z0 and tab_bottom > y0 and tab_top < case[1][1]):
        raise ValueError("The mounting tabs are not the longest feature along z inside the case height")
    parts = [case, tabs, tower, [[shaft_x - radius, shaft_base, shaft_z - radius],
                                 [shaft_x + radius, shaft_tip, shaft_z + radius]]]
    covered = [[min(p[0][i] for p in parts) for i in range(3)], [max(p[1][i] for p in parts) for i in range(3)]]
    if any(abs(a - b) > 1e-6 for a, b in zip(sum(covered, []), sum(envelope, []))):
        raise ValueError(f"The named features {covered} do not span the envelope {envelope}")

    return {
        "units": "mm",
        "envelope": _rounded(envelope),
        "case": _rounded(case),
        "mounting_tabs": _rounded(tabs),
        "gear_tower": _rounded(tower),
        "output_shaft": {
            "base": [round(shaft_x, DIGITS) + 0., round(shaft_base, DIGITS) + 0., round(shaft_z, DIGITS) + 0.],
            "tip": [round(shaft_x, DIGITS) + 0., round(shaft_tip, DIGITS) + 0., round(shaft_z, DIGITS) + 0.],
            "direction": [0., 1., 0.],
            "radius": round(radius, DIGITS),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", type=Path)
    parser.add_argument("--check", type=Path, help="catalog entry whose geometry_mm and source must match")
    args = parser.parse_args()
    geometry = measure(args.step)
    digest = hashlib.sha256(args.step.read_bytes()).hexdigest()
    print(json.dumps({"sha256": digest, "geometry_mm": geometry}, indent=2))
    if args.check:
        entry = json.loads(args.check.read_text(encoding="utf-8"))
        stored = {key: value for key, value in entry["geometry_mm"].items() if key != "frame"}
        if stored != geometry or entry["geometry_source"]["sha256"] != digest:
            raise SystemExit(f"{args.check} disagrees with {args.step}")
        print(f"{args.check} matches {args.step}")


if __name__ == "__main__":
    main()
