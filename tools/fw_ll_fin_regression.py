"""Reproduce issue #15 on the exported candidate A and a small wing-plus-fin."""

import argparse
import hashlib
from importlib.metadata import version
from itertools import product
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np

from planeopt import aero
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import _sections
from planeopt.mvp_controls import AVL_CLAF_THICKNESS
from planeopt.mvp_fw_avl import FlyingWingAVL
from planeopt.mvp_fw_flight import AVLTrimModel, _ruled_ll_model, ll_comparison
from planeopt.mvp_fw_geometry import flying_wing_models, read_flying_wing_geometry


def fin_blend_fixture(fins=True, *, tip_z=.065):
    contour = asb.Airfoil("naca0012")
    leading = [(0, 0, 0), (.17, .495, 0)]
    if fins:
        leading.extend([(.172, .500, 0), (.174, .505, .00025), (.21, .510, tip_z)])
    sections = [
        asb.WingXSec(xyz_le=point, chord=.16, twist=-2., airfoil=contour)
        for point in leading
    ]
    sections[0].control_surfaces = [asb.ControlSurface("elevon")]
    return asb.Airplane(wings=[asb.Wing(xsecs=sections, symmetric=True)])


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_geometry(bundle):
    manifest_file = bundle / "candidate.json"
    sections_file = bundle / "sections.json"
    manifest = json.loads(manifest_file.read_bytes())
    if digest(sections_file) != manifest["sections_sha256"]:
        raise ValueError("Candidate sections checksum mismatch")
    geometry = read_flying_wing_geometry(manifest, json.loads(sections_file.read_bytes()), _sections)
    full, bare = flying_wing_models(bundle.name, geometry, np.array(manifest["datum_offset_xyz_m"]))
    travel = {side: elevon["travel_deg"] for side, elevon in manifest["elevons"].items()}
    candidate = SimpleNamespace(airplane=full, bare_airplane=bare, fw_geometry=geometry)
    identity = dict(source_revision=manifest["source_revision"], wingbuilder_commit=manifest["wingbuilder_commit"],
                    candidate_sha256=digest(manifest_file), sections_sha256=digest(sections_file),
                    s_ref_m2=full.s_ref, mac_m=full.c_ref, span_m=full.b_ref,
                    root_le_x_m=float(full.wings[0].xsecs[0].xyz_le[0]))
    return candidate, travel, identity


def coeffs(airplane, atmosphere, cg, speed, alpha, pitch, strips, *, corrected, core, inspect=False):
    if corrected:
        model = _ruled_ll_model(airplane, speed, atmosphere, cg, alpha, pitch, strips,
                                vortex_core_radius=core)
    else:
        configured = aero.with_control_deflection(airplane, "elevon", pitch)
        model = aero._lifting_line_model(configured, speed, alpha, atmosphere=atmosphere, xyz_ref=cg,
                                        spanwise_resolution=strips, vortex_core_radius=core)
    if type(model) is not asb.LiftingLine:
        raise RuntimeError("The fin regression requires the stock AeroSandbox lifting-line solver")
    with np.errstate(divide="ignore", invalid="ignore"):
        result = model.run()
    output = {key: float(result[key]) if np.isfinite(result[key]) else None for key in ("CL", "CD", "Cm")}
    if inspect:
        projection = -model.local_forward_direction @ model.steady_freestream_direction
        reynolds = projection * speed * model.chords / model.op_point.atmosphere.kinematic_viscosity()
        invalid = np.flatnonzero(reynolds <= 0)
        output["minimum_projection"] = float(projection.min())
        output["minimum_reynolds"] = float(reynolds.min())
        output["nonpositive_reynolds_strips"] = invalid.size
        if invalid.size:
            i = int(invalid[0])
            endpoints = np.vstack((model.left_vortex_vertices, model.right_vortex_vertices))
            # The stock wake is parallel to +x. Wake distances therefore use yz.
            distances = np.linalg.norm(endpoints[:, 1:] - model.vortex_centers[i, 1:], axis=1)
            output["first_invalid_strip"] = dict(
                zero_based_index=i, interval=i // strips, projection=float(projection[i]),
                reynolds=float(reynolds[i]), area_m2=float(model.areas[i]),
                centre_xyz_m=model.vortex_centers[i].tolist(),
                nearest_wake_mm=float(1000 * distances.min()),
            )
    return output


def report(bundle, executable, mass):
    candidate, travel, identity = read_geometry(bundle)
    atmosphere = Atmosphere.from_pressure_temperature(
        Atmosphere.from_density_altitude(150).pressure_pa, 293.15,
    )
    full, bare = candidate.airplane, candidate.bare_airplane
    root_x = identity["root_le_x_m"]
    cores = (aero.LL_VORTEX_CORE_RADIUS, aero.LEGACY_LL_VORTEX_CORE_RADIUS)
    avl = FlyingWingAVL(candidate, executable, claf=AVL_CLAF_THICKNESS)
    bare_avl = FlyingWingAVL(candidate, executable, fins=False, claf=AVL_CLAF_THICKNESS)
    output = dict(
        geometry=identity, atmosphere=atmosphere.provenance(), speed_ms=12., trim_mass_kg=mass,
        elevon_travel_deg=travel, aerosandbox=version("aerosandbox"), neuralfoil=version("neuralfoil"),
        avl_executable_sha256=digest(Path(executable)), fixture=[], candidate_cases=[], trim_cases=[],
    )
    speed = output["speed_ms"]
    for (label, plane), corrected, core in product(
        (
            ("finned", fin_blend_fixture()),
            ("reduced fin cant", fin_blend_fixture(tip_z=.015)),
            ("fin off", fin_blend_fixture(fins=False)),
        ),
        (False, True), cores,
    ):
        output["fixture"].append(dict(
            geometry=label, corrected=corrected, core=core, strips=16,
            **coeffs(plane, atmosphere, [.106, 0., 0.], speed, 3., 0., 16,
                     corrected=corrected, core=core, inspect=True),
        ))

    for cg_mm, pitch, alpha in product((106, 203), (0., -5.), (1., 3., 5.)):
        cg = [root_x + cg_mm / 1000, 0., 0.]
        avl_point = avl.run(speed, atmosphere.asb(), cg, alpha=alpha, pitch=pitch)
        for strips in (8, 16):
            case = dict(cg_mm_from_root_le=cg_mm, elevon_deg=pitch, alpha_deg=alpha, strips=strips,
                        avl={key: float(avl_point[key]) for key in ("CL", "CD", "Cm", "Xnp")})
            for label, corrected in (("stock", False), ("ruled", True)):
                case[label] = coeffs(full, atmosphere, cg, speed, alpha, pitch, strips,
                                     corrected=corrected, core=cores[0], inspect=True)
            if any(case["ruled"][key] is None for key in ("CL", "CD", "Cm")):
                raise ValueError(f"Corrected candidate case is nonfinite: {case}")
            output["candidate_cases"].append(case)

    cg = [root_x + .106, 0., 0.]
    output["a_core_sensitivity"] = [
        dict(core=core, **coeffs(full, atmosphere, cg, speed, 3., 0., 16,
                                corrected=False, core=core, inspect=True))
        for core in cores
    ]
    output["a_fin_off"] = [
        dict(strips=strips, alpha_deg=alpha,
             avl={key: float(value) for key, value in bare_avl.run(
                 speed, atmosphere.asb(), cg, alpha=alpha, pitch=0.,
             ).items() if key in {"CL", "Cm", "Xnp"}},
             **coeffs(bare, atmosphere, cg, speed, alpha, 0., strips,
                      corrected=False, core=cores[0], inspect=True))
        for strips, alpha in product((8, 16), (1., 5.))
    ]

    model = AVLTrimModel(avl, full, atmosphere, None)
    # Keep both audit stations and include an interior CG for an attainable
    # comparison even if an endpoint reaches the installed stops.
    for cg_mm in (106, 185, 203):
        cg = [root_x + cg_mm / 1000, 0., 0.]
        sample = model.trim(speed, mass, cg, [])
        if not all(limit["min"] <= sample["deflection_deg"] <= limit["max"]
                   for limit in travel.values()):
            raise ValueError(f"AVL trim exceeds installed travel: {sample['deflection_deg']}")
        comparison = ll_comparison(full, atmosphere, None, sample, travel=travel, ruled=True)
        output["trim_cases"].append(dict(
            cg_mm_from_root_le=cg_mm, avl=sample,
            avl_neutral_point_from_root_le_mm=1000 * (sample["neutral_point_x_m"] - root_x),
            lifting_line=comparison,
        ))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--avl", default=shutil.which("avl"))
    parser.add_argument("--mass", type=float, default=.7, help="Common OFF reference mass in kg")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    executable = shutil.which(args.avl) if args.avl else None
    if executable is None:
        parser.error("Provide the AVL 3.52 executable with --avl")
    output = json.dumps(report(args.bundle, executable, args.mass), indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    else:
        print(output)
