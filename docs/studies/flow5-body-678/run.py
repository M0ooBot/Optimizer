"""Solve a joined mesh in flow5 and read back loads. Lift and moment come from every triangle, body included."""
import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

import numpy as np

import mesh as M

TOOL = Path(os.environ.get("FLOW5_TOOL", "flow5-7.58"))         # output of fw-flow5-pitch/flow5/build.sh
WORKER = Path(os.environ.get("BODY_WORKER", "body_worker"))      # output of worker/build.sh
POLAR = """<?xml version="1.0" encoding="UTF-8"?>
<xflPlanePolar version="1.0">
 <Units><length_unit_to_meter>1</length_unit_to_meter><area_unit_to_m2>1</area_unit_to_m2><mass_unit_to_kg>1</mass_unit_to_kg>
  <speed_unit_to_ms>1</speed_unit_to_ms><inertia_unit_to_kgm2>1</inertia_unit_to_kgm2></Units>
 <Polar><Polar_Name>inviscid</Polar_Name><Plane_Name>aircraft</Plane_Name><Type>FIXEDSPEEDPOLAR</Type><Method>TRIUNIFORM</Method>
  <Include_Fuse_Moments>true</Include_Fuse_Moments><Thin_Surfaces>false</Thin_Surfaces><Ground_Effect>false</Ground_Effect>
  <Use_plane_inertia>false</Use_plane_inertia><Fixed_Velocity>1</Fixed_Velocity>
  <Reference_Dimensions><Reference_Dimensions>CUSTOM</Reference_Dimensions><Reference_Area>1</Reference_Area>
   <Reference_Chord_Length>1</Reference_Chord_Length><Reference_Span_Length>1</Reference_Span_Length></Reference_Dimensions>
  <Fluid><Density>1</Density><Viscosity>1e-6</Viscosity></Fluid>
  <Viscous_Analysis><Is_Viscous_Analysis>false</Is_Viscous_Analysis><From_CL>false</From_CL></Viscous_Analysis>
  <Inertia><Mass>1</Mass><CoG>0,0,0</CoG></Inertia></Polar>
</xflPlanePolar>
"""


def write(folder, mesh, states, side="bottom", chord=.127):
    """states: (wake direction, incidence) pairs, both in degrees from the body axis."""
    count = len(mesh.triangles)
    opposite, near = np.full(count, -1), np.full((count, 3), -1)
    for edge, (i, k) in mesh.directed.items():
        near[i, k] = mesh.directed[edge[::-1]][0]
    trailing = {e for sides in mesh.edges.values() for line in sides for e in zip(line, line[1:])}
    cut = {e for line in mesh.arcs.get(side, ()) for e in zip(line, line[1:])}
    for a, b in trailing | cut:
        (i, k), (j, m) = mesh.directed[a, b], mesh.directed[b, a]
        near[i, k] = near[j, m] = -1
        if (a, b) in trailing:
            assert k == m == 0 and {mesh.side[i], mesh.side[j]} == {M.UPPER, M.LOWER}
            opposite[i], opposite[j] = j, i
    folder = Path(folder)
    folder.mkdir(parents=True)
    (folder / "polar.xml").write_text(POLAR)
    with (folder / "mesh.bin").open("wb") as f:
        np.array([len(mesh.nodes), count], np.int32).tofile(f)
        mesh.nodes.astype(np.float64).tofile(f)
        np.column_stack([mesh.triangles, mesh.side, opposite, mesh.part]).astype(np.int32).tofile(f)
        near.astype(np.int32).tofile(f)
    groups = {}
    for w, a in states:
        groups.setdefault(round(float(w), 6), []).append(float(a))
    with (folder / "wake.bin").open("wb") as f:
        np.array([len(groups)], np.int32).tofile(f)
        for w, alphas in groups.items():
            columns = M.wake(mesh, w, side, chord) if mesh.edges else {}
            corners = np.array([c for panels in columns.values() for c in panels]).reshape(-1, 9)
            np.array([w]).tofile(f)
            np.array([len(corners), len(alphas)], np.int32).tofile(f)
            np.array(alphas).tofile(f)
            np.array([i for i, panels in columns.items() for _ in panels], np.int32).tofile(f)
            corners.astype(np.float64).tofile(f)
    (folder / "request.json").write_text(json.dumps(dict(side=side, states=[[float(w), float(a)] for w, a in states])) + "\n")


def run(folder):
    env = dict(os.environ, XDG_CONFIG_HOME=str(folder / "config"))
    for line in (TOOL / "env.sh").read_text().splitlines():
        env.update(item.split("=", 1) for item in line.removeprefix("export ").split())
    done = subprocess.run([WORKER.resolve(), folder.resolve()], env=env, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"{folder.name}: exit {done.returncode} {done.stderr[-400:]}")


def solve(folder, mesh, states, side="bottom", chord=.127):
    """Solve, or keep a finished folder that has the same input."""
    folder = Path(folder)
    fresh = folder.with_name(folder.name + ".new")
    shutil.rmtree(fresh, ignore_errors=True)
    write(fresh, mesh, states, side, chord)
    names = ("mesh.bin", "wake.bin", "polar.xml", "request.json")
    if (folder / "solved.bin").exists() and all((folder / n).read_bytes() == (fresh / n).read_bytes() for n in names):
        shutil.rmtree(fresh)
    else:
        shutil.rmtree(folder, ignore_errors=True)
        fresh.rename(folder)
        run(folder)
    return folder


def read(folder):
    """Solved triangles: corners, normals, areas; then (wake, incidence) and potential and Cp per state."""
    with (Path(folder) / "solved.bin").open("rb") as f:
        count, points = np.fromfile(f, np.int32, 2)
        rows = np.fromfile(f, np.float64, 13 * count).reshape(count, 13)
        states = np.fromfile(f, np.float64, 2 * points).reshape(points, 2)
        values = np.fromfile(f, np.float64, 2 * points * count).reshape(points, count, 2)
    return rows[:, :9].reshape(-1, 3, 3), rows[:, 9:12], rows[:, 12], states, values[..., 0], values[..., 1]


def velocities(corners, normal, near, potential, rows):
    """Surface velocity that flow5's stencil gives on some triangles: the slope of the plane through a triangle's
    potential and its three neighbours', each unfolded about the shared edge. potential[row, 0] is the triangle's own."""
    out = np.empty((len(rows), 3))
    centre = corners.mean(1)
    for r, i in enumerate(rows):
        n, x = normal[i], corners[i, 1] - corners[i, 0]
        x = x / np.linalg.norm(x)
        y = np.cross(n, x)
        points = [np.zeros(3)]
        for k, j in enumerate(near[r]):
            a, b = corners[i, k - 2], corners[i, k - 1]
            d, axis = centre[j] - a, (b - a) / np.linalg.norm(b - a)
            along = d @ axis
            away = np.linalg.norm(d - along * axis)      # distance from the edge, kept when unfolding
            outward = np.cross(axis, n)
            points.append(a + along * axis + away * outward - centre[i])
        p = np.array(points)
        fit = np.linalg.lstsq(np.column_stack([np.ones(4), p @ x, p @ y]), potential[r], rcond=None)[0]
        out[r] = -4 * np.pi * (fit[1] * x + fit[2] * y)
    return out


def mend(mesh, side, corners, normal, states, mu, cp):
    """Pressures beside the cut in the potential. flow5 only sees two neighbours there, or reads the jump as a velocity.
    The jump is known, so the third neighbour can be used once it is taken off."""
    upper = {}
    for s, line in enumerate(mesh.edges["wing_mid"]):
        ends = [mesh.directed[d][0] for d in ((line[0], line[1]), (line[1], line[0]))]
        up, = [i for i in ends if mesh.side[i] == M.UPPER]
        low, = [i for i in ends if mesh.side[i] == M.LOWER]
        upper[s] = mu[:, up] - mu[:, low]
    jumps = {}  # triangle -> {edge: potential to add to the neighbour's}
    for s, line in enumerate(mesh.arcs[side]):
        for e in zip(line, line[1:]):
            (i, k), (j, m) = mesh.directed[e], mesh.directed[e[::-1]]
            ahead, behind = ((i, k), (j, m)) if corners[i].mean(0)[0] < corners[j].mean(0)[0] else ((j, m), (i, k))
            # Outside the sheet the potential is that of the other side of the wing's wake.
            sign = 1 if side == "bottom" else -1
            jumps.setdefault(ahead[0], {})[ahead[1]] = sign * -upper[s]
            jumps.setdefault(behind[0], {})[behind[1]] = sign * upper[s]
    rows = sorted(jumps)
    near = np.array([[mesh.directed[int(mesh.triangles[i][k - 1]), int(mesh.triangles[i][k - 2])][0] for k in range(3)] for i in rows])
    cp = cp.copy()
    for p, (_, alpha) in enumerate(states):
        values = np.array([[mu[p, i], *(mu[p, j] + jumps[i].get(k, np.zeros(len(mu)))[p] for k, j in enumerate(near[r]))] for r, i in enumerate(rows)])
        a = np.radians(alpha)
        wind = np.array([np.cos(a), 0, np.sin(a)])
        speed = wind - (normal[rows] @ wind)[:, None] * normal[rows] + velocities(corners, normal, near, values, rows)
        cp[p, rows] = 1 - (speed ** 2).sum(1)
    return cp


def loads(folder, mesh, moment_point, area=.096774, chord=.127, mended=True):
    """One dict per state. CL from pressures and from the circulation shed into the wake (CL_wake, body span included)."""
    corners, normal, size, states, mu, cp = read(folder)
    side = json.loads((Path(folder) / "request.json").read_text())["side"]
    if mended and mesh.arcs:
        cp = mend(mesh, side, corners, normal, states, mu, cp)
    centre = corners.mean(1)
    out = []
    for (w, alpha), potential, pressure in zip(states, mu, cp):
        a = np.radians(alpha)
        lift, wind = np.array([-np.sin(a), 0, np.cos(a)]), np.array([np.cos(a), 0, np.sin(a)])
        force = -(pressure * size)[:, None] * normal
        moment = np.cross(centre - np.asarray(moment_point), force)
        row = dict(wake_deg=w, alpha_deg=alpha, CL=force.sum(0) @ lift / area, CD=force.sum(0) @ wind / area, Cm=moment[:, 1].sum() / area / chord)
        for k, name in enumerate(M.PARTS):
            row[f"CL_{name}"] = force[mesh.part == k].sum(0) @ lift / area
            row[f"Cm_{name}"] = moment[mesh.part == k, 1].sum() / area / chord
        strips = []  # (start, end, circulation) from port to starboard, all in the plane of the trailing edges
        for name, sides in mesh.edges.items():
            for s, line in enumerate(sides):
                for j, e in enumerate(zip(line, line[1:])):
                    ends = [mesh.directed[d][0] for d in (e, e[::-1])]
                    up, = [i for i in ends if mesh.side[i] == M.UPPER]
                    low, = [i for i in ends if mesh.side[i] == M.LOWER]
                    lines = [e]
                    if name == "wing_mid" and j == 0 and mesh.arcs:  # the root circulation carries on to the centre plane
                        arc = mesh.arcs[side][s]
                        lines += [(n, m) for m, n in zip(arc, arc[1:])]
                    strips += [(*mesh.nodes[list(m if s == 0 else m[::-1])], 4 * np.pi * (potential[low] - potential[up])) for m in lines]
        row |= dict(CL_wake=0., CDi=0.)
        if strips:
            row["CL_wake"], row["CDi"] = far_field(strips, np.radians(w), wind, lift, area)
        out.append(row)
    return out


def far_field(strips, wake, wind, lift, area):
    """Lift and drag of the shed circulation from the flow far behind, in the plane square to the wake."""
    start, end, strength = (np.array(v) for v in zip(*strips))
    up = np.array([-np.sin(wake), 0, np.cos(wake)])
    flat = lambda p: np.column_stack([p[:, 1], p @ up])
    a, b = flat(start), flat(end)
    middle = (a + b) / 2
    speed = np.zeros_like(middle)
    for ends, sign in ((a, -1), (b, 1)):
        d = middle[:, None] - ends[None]
        speed += np.einsum("ijk,ij->ik", np.stack([-d[..., 1], d[..., 0]], -1), sign * strength[None] / (4 * np.pi) / (d ** 2).sum(-1))
    local = wind + speed[:, :1] * [0, 1, 0] + speed[:, 1:] * up
    force = 2 * (strength[:, None] * np.cross(local, end - start)).sum(0) / area
    return force @ lift, force @ wind


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
