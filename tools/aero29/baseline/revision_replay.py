"""Check the exact B19 bundle against an isolated Optimizer source revision."""

import argparse
import hashlib
from importlib.metadata import version
import inspect
import json
from pathlib import Path
import textwrap
from types import MethodType

import numpy as np


ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "docs/studies/fw3-issue-28/baseline/manifest.json"


def snapshot(aero, plane, atmosphere, speed):
    """Run the historical LL model while recording the upstream force sum."""
    from aerosandbox.aerodynamics.aero_3D import lifting_line

    angle = 4.
    ll = aero._lifting_line_model(plane, speed, angle, atmosphere=atmosphere,
                                  spanwise_resolution=16, vortex_core_radius=1e-6, xyz_ref=[0., 0., 0.])
    source = textwrap.dedent(inspect.getsource(lifting_line.LiftingLine.wing_aerodynamics))
    anchor = "force_total_geometry = np.add("
    if source.count(anchor) != 1:
        raise ValueError("Pinned AeroSandbox force observation point changed")
    tap = "self.replay_forces = forces_inviscid_geometry + forces_profile_geometry\n    "
    namespace = dict(vars(lifting_line))
    exec("from __future__ import annotations\n" + source.replace(anchor, tap + anchor), namespace)
    ll.wing_aerodynamics = MethodType(namespace["wing_aerodynamics"], ll)
    forces = ll.run()
    a = np.deg2rad(angle)
    strip_lift = ll.replay_forces @ [-np.sin(a), 0., np.cos(a)]
    total = float(forces["L"])
    closure = float(strip_lift.sum() - total)
    if abs(closure) > 1e-7:
        raise ValueError("Historical LL strip forces failed closure")
    left, right = ll.front_left_vertices[:, 1], ll.front_right_vertices[:, 1]
    result = dict(angle_deg=angle, CL=float(forces["CL"]), lift_N=total, closure_N=closure)
    for radius, name in ((.05, "50"), (.15, "150")):
        fraction = np.maximum(0., np.minimum(right, radius) - np.maximum(left, -radius)) / (right - left)
        result[f"centre_{name}_lift_share"] = float(fraction @ strip_lift / total)
    return result


def check(args):
    manifest = json.loads(MANIFEST.read_text())
    wanted = manifest["geometry"]["sections_sha256"]
    with (args.bundle / "sections.json").open("rb") as sections:
        digest = hashlib.file_digest(sections, "sha256").hexdigest()
    if digest != wanted:
        raise ValueError("This is a different B19 export")
    record = {
        "optimizer_revision": args.revision,
        "source_tree_git_object": args.source_tree,
        "b19_sections_sha256": digest,
        "packages": {name: version(name) for name in ("aerosandbox", "neuralfoil", "numpy", "scipy")},
        "mode": "geometry_and_LL_4deg" if args.solve_4deg else "geometry_only",
        "ll_4deg": None,
    }
    try:
        from planeopt import aero
        from planeopt.atmosphere import Atmosphere
        from planeopt.mvp_candidate import read_candidate

        aero_path = Path(aero.__file__).resolve()
        if not aero_path.is_relative_to(args.source.resolve()):
            raise ValueError("Optimizer is loading outside the explicitly requested source directory")
        record["loaded_aero_py_sha256"] = hashlib.sha256(aero_path.read_bytes()).hexdigest()
        candidate = read_candidate(args.bundle)
        if candidate is None or getattr(candidate, "bare_airplane", None) is None:
            raise ValueError("Revision did not expose a bare flying wing from the exact B19 bundle")
        wing = candidate.bare_airplane
        record.update(
            geometry_status="accepted_exact_bundle",
            main_sections_per_half=len(wing.wings[0].xsecs),
            s_ref_m2=float(wing.s_ref), c_ref_m=float(wing.c_ref), b_ref_m=float(wing.b_ref),
        )
        if args.solve_4deg:
            issue = manifest["issue_baseline"]
            try:
                record["ll_4deg"] = snapshot(aero, wing, Atmosphere.from_provenance(issue["atmosphere"]),
                                             issue["speed_m_s"])
            except (AttributeError, TypeError, ValueError, RuntimeError) as error:
                record["ll_4deg_error"] = f"{type(error).__name__}: {error}"
    except (ImportError, AttributeError, KeyError, TypeError, ValueError) as error:
        record.update(geometry_status="bundle_not_accepted", reason=f"{type(error).__name__}: {error}")
    args.out.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--source-tree", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--solve-4deg", action="store_true")
    check(p.parse_args())
