"""Freeze B19 neutral and signed elevon shape evidence without a flow calculation."""

import argparse
import hashlib
import json
from pathlib import Path

from tools.fw_study_1.fx.run import ROOT, sha256
from tools.aero29.baseline.freeze import BUNDLE, MANIFEST, verify_inputs

import aerosandbox as asb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.spatial.transform import Rotation

from common import b19_geometry
from planeopt.mvp_candidate import read_candidate
from planeopt.wingbuilder import study_to_geometry


COMMANDS = {"neutral": (0., 0.), "left_down": (5., -5.), "right_down": (-5., 5.)}


def source_frame(section, sign, offset):
    reflect = [1., sign, 1.]
    origin = study_to_geometry(section["le_mm"])*reflect + offset
    aft = study_to_geometry(section["chord_axis"])*1000*reflect
    up = study_to_geometry(section["up_axis"])*1000*reflect
    return origin, aft, up


def place(profile, origin, aft, up, chord):
    return origin + chord * (profile[:, :1]*aft + profile[:, 1:]*up)


def reconstruct(frozen, out):
    verify_inputs(frozen, json.loads(MANIFEST.read_text()))
    bundle = frozen / BUNDLE
    manifest = json.loads((bundle/"candidate.json").read_text())
    controls = json.loads((bundle/"controls.json").read_text())
    section_rows = json.loads((bundle/"sections.json").read_text())[manifest["wing_key"]]
    raw = dict(section_rows)
    candidate = read_candidate(bundle)
    geometry = b19_geometry(bundle, finned=True)
    offset = np.asarray(manifest["datum_offset_xyz_m"])
    results, plots, all_hinges = [], {}, {}
    for side_idx, (side, reflect) in enumerate((("left",-1.),("right",1.))):
        ctl_id = f"elevon_{side}"
        control = manifest["elevons"][ctl_id]
        axis = study_to_geometry(controls[ctl_id]["positive_rotation_axis"]) * 1000
        axis /= np.linalg.norm(axis)
        hinge0 = study_to_geometry(control["hinge_start_mm"]) + offset
        hinge1 = study_to_geometry(control["hinge_end_mm"]) + offset
        assert abs(np.dot(axis, (hinge1 - hinge0)/np.linalg.norm(hinge1 - hinge0))) > 1 - 1e-10
        station0, station1 = control["guide_interval_mm"]
        stations = [s for s in raw if station0 <= s <= station1]
        all_hinges[side] = dict(start_xyz_m=hinge0.tolist(), end_xyz_m=hinge1.tolist(),
                                positive_rotation_axis_asb=axis.tolist(), source_station_mm=stations)
        for station in stations:
            index = [s for s, _ in section_rows].index(station)
            section = raw[station]
            origin, aft, up = source_frame(section, reflect, offset*[1,reflect,1])
            chord = section["chord_mm"]/1000
            fraction = (station - station0)/(station1 - station0)
            hinge = hinge0 + fraction * (hinge1 - hinge0)
            source_hinge_chord = np.dot(hinge - origin, aft)/chord

            wing = candidate.airplane.wings[0]
            xsec = wing.xsecs[index]
            profile = np.asarray(xsec.airfoil.coordinates)
            skin = place(profile, origin, aft, up, chord)
            active = profile[:, 0] > source_hinge_chord
            adapter_hinge = np.interp(geometry.le[index][1], geometry.control, geometry.hinge)
            a_x, _, a_z = wing._compute_frame_of_WingXSec(index)
            reflection = [1, reflect, 1]
            origin_asb = np.asarray(xsec.xyz_le)*reflection
            adapter = place(profile, origin_asb, a_x*reflection, a_z*reflection, xsec.chord)

            te = 0.5 * (profile[0] + profile[-1])
            for name, request in COMMANDS.items():
                command = request[side_idx]
                turned = skin.copy()
                rotated = Rotation.from_rotvec(np.deg2rad(command)*axis)
                turned[active] = hinge + rotated.apply(skin[active] - hinge)
                prototype = profile if command == 0 else xsec.airfoil.add_control_surface(
                    deflection=command, hinge_point_x=adapter_hinge, modify_polars=False).coordinates
                section_xyz = place(prototype, origin_asb, a_x*reflection, a_z*reflection, xsec.chord)
                if command:
                    geometric_te_dz = np.mean((turned - skin)[[0,-1],2])
                    contour_te_dz = np.mean((section_xyz - adapter)[[0,-1],2])
                    if np.sign(geometric_te_dz) != np.sign(contour_te_dz) or np.sign(geometric_te_dz) == np.sign(command):
                        raise ValueError(f"Inconsistent signed TE travel at {side} {station} mm")
                b_geom = np.column_stack([(turned-origin) @ aft/chord, (turned-origin) @ up/chord])
                if station == stations[len(stations)//2]:
                    plots[side, name] = (prototype, b_geom, adapter_hinge)
                representations = (
                    ("frozen_straight_hinge_rotation", turned, b_geom, source_hinge_chord),
                    ("VSM_pinned_effective_angle_input_contour", adapter, profile, float(np.mean(geometry.hinge))),
                    ("VSM_deflected_contour_input", section_xyz, prototype, adapter_hinge),
                )
                for mode, points, local, hinge_chord in representations:
                    for i, (point, xz) in enumerate(zip(points, local, strict=True)):
                        results.append((mode, name, side, command, station, i, *point, *xz, *hinge, hinge_chord,
                                        (point[2] - skin[i,2])*1000, te[0]))
    columns = ["representation","command_case","side","signed_command_deg","source_station_mm","point",
               "x_m","y_m","z_m","x_over_c","z_over_c","hinge_x_m","hinge_y_m","hinge_z_m","hinge_x_over_c",
               "delta_from_frozen_neutral_z_mm","neutral_te_x_over_c"]
    pd.DataFrame(results, columns=columns).to_csv(out/"b19-elevon-contours.csv.gz", index=False,
                                                 compression={"method":"gzip","mtime":0})
    fig, axes = plt.subplots(1,2,figsize=(10.4,4.2),layout="constrained",sharey=True)
    for side, ax in zip(("left","right"),axes,strict=True):
        for name, color in zip(COMMANDS,("#4c4c4c","#0876a4","#c34537"),strict=True):
            numerical, reference, hinge = plots[side,name]
            ax.plot(*reference.T, color=color, linewidth=1.4, label=f"{name}, frozen hinge")
            ax.plot(*numerical.T, "--", color=color, linewidth=1.1,
                    label=f"{name}, 2D hinge" if name != "neutral" else None)
        ax.axvline(hinge, color="black", alpha=.25)
        ax.set(title=f"{side.title()} mid-elevon", xlabel="x / chord", xlim=(.55,1.02), ylim=(-.085,.1))
        ax.grid(alpha=.2)
    axes[0].set_ylabel("z / chord")
    axes[0].legend(fontsize=7,frameon=False)
    fig.savefig(out/"b19-elevon-contours.png",dpi=160)
    plt.close(fig)
    meta = {"geometry_sources_sha256":{name:sha256(bundle/name) for name in ("candidate.json","controls.json","sections.json")},
            "hinges":all_hinges,"command_convention":"positive trailing-edge down, frozen axis by control side",
            "raw_profiles": "Sampled section shape, no skin offset or hinge cut topology beyond the frozen export",
            "solver_conventions": "Pinned effective-angle leaves solver foil and vortex geometry unchanged. The 2D contour mode rotates the airfoil coordinates before normalization and fit, and keeps the nominal VSM vortex surfaces. No polar or force calculations.",
            "aerodynamic_states_computed":0}
    (out/"b19-elevon-geometry.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    reconstruct(args.frozen,args.output)


if __name__ == "__main__":
    main()
