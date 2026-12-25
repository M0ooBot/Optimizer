"""Does it matter that AVL tilts normals for twist but leaves the lattice flat?

    .venv/bin/python docs/studies/fw-flow5-pitch/avl/true_twist.py

A small vortex lattice, 12 cosine chordwise panels and the 191 source stations taken in pairs. Zero
camber throughout. "flat" copies AVL: chords along x, twist and camber only in the normals, forces on
bound segments. "turned" keeps every rule but turns each chord by its twist, about the leading edge
(source) or the quarter chord (flow5). Wakes leave along x in all cases. Writes true-twist.csv.
"""
import csv
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from variants import STATE, frames, load

NC = 12
CG = np.array(STATE["cg_xyz_m"])
MIRROR = np.array([1, -1, 1])


def segment(p, a, b):
    """Velocity at p (n, 1, 3) of unit vortices from a to b (1, m, 3)."""
    r1, r2 = p - a, p - b
    cross = np.cross(r1, r2)
    size = np.einsum("...i,...i", cross, cross)
    n1, n2 = np.linalg.norm(r1, axis=2), np.linalg.norm(r2, axis=2)
    along = np.einsum("...i,...i", np.broadcast_to(b - a, r1.shape), r1 / n1[..., None] - r2 / n2[..., None])
    factor = np.where(size > 1e-20, along / np.where(size > 1e-20, size, 1), 0)
    return cross * factor[..., None] / (4 * np.pi)


def tail(p, a):
    """The same for a vortex from a to downstream infinity along x."""
    r = p - a
    n = np.linalg.norm(r, axis=2)
    size = r[..., 1] ** 2 + r[..., 2] ** 2
    factor = np.where(size > 1e-20, (1 + r[..., 0] / n) / np.where(size > 1e-20, size, 1), 0)
    return np.stack([np.zeros_like(n), -r[..., 2], r[..., 1]], -1) * factor[..., None] / (4 * np.pi)


def induced(points, front_a, front_b, back_a, back_b, last):
    """(point, ring, 3) velocities of rings and their mirror images."""
    total = 0
    for flip in (np.ones(3), MIRROR):
        p = (points * flip)[:, None]
        a, b, c, d = (v[None] for v in (front_a, front_b, back_b, back_a))
        v = segment(p, a, b) + segment(p, b, c) + segment(p, d, a)
        v += np.where(last[None, :, None], tail(p, c) - tail(p, d), segment(p, c, d))
        total = total + v * flip
    return total


def solve(g, pivot):
    """pivot None leaves the lattice flat."""
    pick = np.arange(0, len(g.le), 2)
    axis, normal = frames(g)
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    step = np.pi / (4 * NC + 2)
    first = (4 * np.arange(NC) + 1) * step
    vortex, control = (.5 * (1 - np.cos(first + k * step)) for k in (1, 3))
    flat = np.tile([1., 0, 0], (len(g.le), 1))
    direction = flat if pivot is None else axis
    origin = g.le + (0 if pivot is None else pivot) * g.chord[:, None] * (flat - axis)
    at = lambda x: (origin[pick, None] + (np.atleast_1d(x)[None, :] * g.chord[pick, None])[..., None] * direction[pick, None])
    nodes = at(np.r_[vortex, 1.])
    inner, outer = nodes[:-1], nodes[1:]
    ring = lambda v: v.reshape(-1, 3)
    fa, fb, ba, bb = ring(inner[:, :-1]), ring(outer[:, :-1]), ring(inner[:, 1:]), ring(outer[:, 1:])
    last = np.tile(np.arange(NC) == NC - 1, len(inner))
    c = at(control)
    points = ring(.5 * (c[:-1] + c[1:]))
    # The twisted section normal of each strip, the same for flat and turned lattices.
    edge = np.diff(g.le[pick], axis=0) * [0, 1, 1]
    edge /= np.linalg.norm(edge, axis=1)[:, None]
    twist = np.radians(.5 * (g.twist_deg[pick][:-1] + g.twist_deg[pick][1:]))
    up = np.cross([1., 0, 0], edge)
    n = np.repeat(np.sin(twist)[:, None] * [1., 0, 0] + np.cos(twist)[:, None] * up, NC, axis=0)
    influence = np.einsum("ijk,ik->ij", induced(points, fa, fb, ba, bb, last), n)
    middle = .5 * (fa + fb)
    at_bound = induced(middle, fa, fb, ba, bb, last)
    rows = []
    for alpha in np.radians(STATE["alpha_deg"]):
        wind = np.array([np.cos(alpha), 0, np.sin(alpha)])
        strength = np.linalg.solve(influence, -(n @ wind))
        bound = strength - np.where(np.tile(np.arange(NC) == 0, len(inner)), 0, np.roll(strength, 1))
        velocity = wind + np.einsum("ijk,j->ik", at_bound, strength)
        force = 2 * bound[:, None] * np.cross(velocity, fb - fa)
        f = 2 * force.sum(0) * [1, 0, 1] / g.area
        arm = middle - CG
        moment = 2 * (arm[:, 2] * force[:, 0] - arm[:, 0] * force[:, 2]).sum() / g.area / g.mac
        rows.append((np.degrees(alpha), -f[0] * np.sin(alpha) + f[2] * np.cos(alpha), moment))
    return rows


if __name__ == "__main__":
    out = []
    for name in ("plain", "nocamber"):
        g = load(name)
        for label, pivot in (("flat", None), ("turned about leading edge", 0.), ("turned about quarter chord", .25)):
            if name == "plain" and pivot is not None:
                continue
            rows = solve(g, pivot)
            a, cl, cm = np.array(rows).T
            slope, base = np.polyfit(cl, cm, 1)
            lift, start = np.polyfit(a, cl, 1)
            print(f"{name:9s} {label:28s} zero lift {-start / lift:+.4f} deg  Cm0 {base:+.5f}  dCm/dCL {slope:+.5f}"
                  f"  Cm at CL 0.3 {base + .3 * slope:+.5f}  CL/deg {lift:.5f}")
            out += [dict(variant=name, lattice=label, alpha_deg=x, CL=y, Cm=z) for x, y, z in rows]
    with (HERE / "true-twist.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, list(out[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: f"{v:.6g}" if isinstance(v, float) else v for k, v in r.items()} for r in out)
