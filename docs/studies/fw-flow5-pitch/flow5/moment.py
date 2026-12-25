"""Check what flow5's Cm and CL are, by integrating the exported panel pressures independently.

usage, from the worktree root, after solve.py:
    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/flow5/moment.py TOOL_DIR RUN_DIR

Writes moment.json and loads.csv (pressure force and moment by |y| band) beside this file.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

from solve import HERE, deck, label, launch, polar_rows, prepare
from variants import STATE, load

CASES = [dict(variant="full", mode="thick"), dict(variant="full", mode="thin"),
         dict(variant="full", mode="thick", chord=24), dict(variant="full", mode="thin", chord=24)]
CG = np.array(STATE["cg_xyz_m"])
RHO, V = STATE["density_kg_m3"], STATE["speed_m_s"]
Q = .5 * RHO * V ** 2
REF = load("full")
TIP = load("bare").le[-1, 1]


def operating_points(folder):
    """(alpha, strip table, strip index per panel, panel table) for every exported operating point."""
    found = []
    for path in (folder / f"native/{deck.PLANE}/{deck.POLAR}").glob("*.csv"):
        lines = path.read_text().splitlines()
        first = next(i for i, line in enumerate(lines) if line.startswith("y(m)")) + 1
        strips = []
        while lines[first + len(strips)].strip():
            strips.append([float(x) for x in lines[first + len(strips)].split(",") if x.strip()])
        index, panels, strip = [], [], -1
        for line in lines[first + len(strips):]:
            if line.startswith("Strip"):
                strip += 1
            elif line.count(",") == 8 and strip >= 0:
                index.append(strip)
                panels.append([float(x) for x in line.split(",")[1:]])
        found.append((float(lines[4].split(",")[0]), np.array(strips), np.array(index), np.array(panels)))
    return sorted(found, key=lambda item: item[0])


def wind(alpha):
    a = np.radians(alpha)
    return np.array([np.cos(a), 0, np.sin(a)]), np.array([-np.sin(a), 0, np.cos(a)])


def main(tool, out):
    report, loads = [], []
    for case in CASES:
        folder = out / label(case)
        for (alpha, strips, index, panels), printed in zip(operating_points(folder), polar_rows(folder), strict=True):
            drag, lift = wind(alpha)
            centre, normal, area, cp = panels[:, :3], panels[:, 3:6], panels[:, 6], panels[:, 7]
            force = -cp[:, None] * normal * area[:, None]              # N/q
            moment = np.cross(centre - CG, force)[:, 1]                # about y, nose up positive
            row = dict(case=label(case), alpha_deg=alpha,
                       Cm_flow5=printed["Cm"], Cm_integrated=moment.sum() / REF.area / REF.mac,
                       CL_far_field=printed["CL"], CL_pressure_flow5=printed["Fz_sum_wind (N)"] / Q / REF.area,
                       CL_pressure_integrated=force.sum(0) @ lift / REF.area,
                       CD_far_field=printed["CD_induced"], CD_pressure_integrated=force.sum(0) @ drag / REF.area)
            if case["mode"] == "thick":  # mesh.csv holds the trailing vortices of two-sided surfaces only
                mesh = np.loadtxt(folder / "mesh.csv", delimiter=",")
                stream = V * drag + strips[:, 12:15]                   # exported Vd already carries its half factor
                far = RHO * strips[:, 18:19] * np.cross(stream, mesh[:, 3:]) / Q
                near = np.array([np.bincount(index, force[:, k], len(strips)) for k in range(3)]).T
                nose = np.array([centre[index == i][centre[index == i][:, 0].argmin()] for i in range(len(strips))])
                row["CL_strips_circulation"] = far.sum(0) @ lift / REF.area
                # Effect on Cm if the far-field force replaced the pressure force on every strip,
                # with the difference acting at the quarter chord or at mid chord.
                for name, x in (("quarter", .25), ("mid", .5)):
                    point = nose + x * (mesh[:, :3] - nose)
                    row[f"dCm_far_minus_pressure_at_{name}_chord"] = (
                        np.cross(point - CG, far - near)[:, 1].sum() / REF.area / REF.mac)
            report.append(row)
            for band, mask in (("wing", abs(centre[:, 1]) <= TIP), ("tip", abs(centre[:, 1]) > TIP)):
                loads.append(dict(case=label(case), alpha_deg=alpha, band=band,
                                  CL=force[mask].sum(0) @ lift / REF.area, CX_body=force[mask, 0].sum() / REF.area,
                                  CZ_body=force[mask, 2].sum() / REF.area,
                                  Cm=moment[mask].sum() / REF.area / REF.mac,
                                  Cm_from_x=-((centre[mask, 0] - CG[0]) * force[mask, 2]).sum() / REF.area / REF.mac,
                                  Cm_from_z=((centre[mask, 2] - CG[2]) * force[mask, 0]).sum() / REF.area / REF.mac))

    # Move only the requested CG and see whether Cm follows the pressure force.
    shift = np.array([.01, 0, .02])
    folder = out / "full-thick-48x8-cg-shifted"
    if not folder.exists():
        prepare(folder, CASES[0], cg=tuple(CG + shift))
        launch(tool, folder)
    moved = []
    for (alpha, _, _, panels), new, old in zip(operating_points(out / label(CASES[0])), polar_rows(folder),
                                               polar_rows(out / label(CASES[0])), strict=True):
        force = (-panels[:, 7:8] * panels[:, 3:6] * panels[:, 6:7]).sum(0)
        moved.append(dict(alpha_deg=alpha, CL_change=new["CL"] - old["CL"], Cm_change=new["Cm"] - old["Cm"],
                          expected=float(np.cross(-shift, force)[1] / REF.area / REF.mac)))
    (HERE / "moment.json").write_text(json.dumps(dict(
        reference=dict(area_m2=REF.area, chord_m=REF.mac, cg_xyz_m=CG.tolist(), tip_band_from_y_m=TIP),
        points=report, cg_shift_m=shift.tolist(), cg_shift=moved), indent=1) + "\n")
    with (HERE / "loads.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, loads[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: f"{v:.6g}" if isinstance(v, float) else v for k, v in row.items()} for row in loads)
    for row in report:
        print({k: round(v, 5) if isinstance(v, float) else v for k, v in row.items()})
    for row in moved:
        print(row)


if __name__ == "__main__":
    main(*(Path(p).resolve() for p in sys.argv[1:3]))
