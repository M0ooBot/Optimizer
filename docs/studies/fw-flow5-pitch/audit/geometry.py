"""Compare the surface flow5 meshes with the B19 source at all 191 stations.

    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/audit/geometry.py NATIVE

NATIVE holds the extracted docs/studies/fw-flow-b/native.tar.gz. Writes geometry.csv and flow5-as-built.npz.
"""
import csv
import json
from pathlib import Path
import sys

import aerosandbox as asb
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from flow5_surface import build, cosine, trailing_midpoints
from planeopt.fw_successor_flow_deck import STATIONS
from variants import NOSE, frames, load

native = Path(sys.argv[1])

# 1. The reconstruction against the only mesh points flow5 exported (trailing edge, elevon 4.77 deg).
mesh = np.loadtxt(native / "audit-v12-g48-direct/mesh.csv", delimiter=",")[:, :3]
mesh = mesh[mesh[:, 1] > 0]
mine = trailing_midpoints(build(native / "v12-g48-direct", cosine(8)))
gap = np.linalg.norm(mesh[:, None] - mine[None], axis=2).min(1)
print(f"rebuilt vs exported trailing-edge midpoints: {len(mesh)} points, max distance {gap.max()*1e6:.3f} um")
assert len(mesh) == len(mine) and gap.max() < 2e-6

# 2. Neutral deck against the source. Each section is measured in its own chord axes.
x = cosine(120)
panels = build(native / "neutral-12", x, merge=False)
g = load()
axis, normal = frames(g)
inside = (x > .02) & (x < 1)    # the nose itself is compared through le_* and nose_mm


def split_camber(contour):
    z = [np.interp(x, half[:, 0], half[:, 1]) for half in (contour[NOSE::-1], contour[NOSE:])]
    return .5 * (z[0] + z[1]), z[0] - z[1]


rows, built = [], dict(le=[], chord=[], twist_deg=[], contour=[])
for i in range(len(g.le)):
    k = min(np.searchsorted(STATIONS, i, side="right") - 1, len(panels) - 1)
    inner, outer, _ = panels[k]
    edge = outer.le - inner.le
    t = np.clip((g.le[i] - inner.le)[1:] @ edge[1:] / (edge[1:] @ edge[1:]), 0, 1)
    le, te, points = (getattr(inner, n) * (1 - t) + getattr(outer, n) * t for n in ("le", "te", "points"))
    te0 = g.le[i] + g.chord[i] * g.contour[i, [0, -1]].mean(0) @ [axis[i], normal[i]]
    up = np.cross(normal[i], axis[i]) * [0, 1, 1]
    up = np.cross([1., 0, 0], up / np.linalg.norm(up))                 # untwisted section normal
    stretch = np.linalg.norm(normal[i])                                # mitre
    pitch = lambda v: np.degrees(np.arctan2(-v @ up, v[0]))
    chord, twist = np.linalg.norm(te - le), pitch(te - le)
    a = np.radians(twist)
    ex, ez = np.array([np.cos(a), *(-np.sin(a) * up[1:])]), np.array([np.sin(a), *(np.cos(a) * up[1:])])
    local = np.stack([(points - le) @ ex, (points - le) @ ez / stretch], -1) / chord
    contour = np.vstack([local[0, ::-1], local[1, 1:]])
    for name, value in zip(built, (le, chord, twist, contour)):
        built[name].append(value)
    z = [np.interp(x, half[:, 0], half[:, 1]) for half in local]
    camber, thick = .5 * (z[0] + z[1]), z[0] - z[1]
    camber0, thick0 = split_camber(g.contour[i])
    twist0 = pitch(te0 - g.le[i])
    rows.append(dict(
        station=i, sampled=int(i in STATIONS), y_m=g.le[i, 1], z_m=g.le[i, 2], chord_m=g.chord[i], twist_deg=g.twist_deg[i],
        **{f"{end}_d{n}_mm": 1e3 * v for end, d in (("le", le - g.le[i]), ("te", te - te0)) for n, v in zip("xyz", d)},
        chord_error_mm=1e3 * (chord - np.linalg.norm(te0 - g.le[i])), incidence_error_deg=twist - twist0,
        camber_error_max=np.abs(camber - camber0)[inside].max(), thickness_error_max=np.abs(thick - thick0)[inside].max(),
    ))
built = {k: np.array(v) for k, v in built.items()}
np.savez_compressed(HERE / "flow5-as-built.npz", **built)
with (HERE / "geometry.csv").open("w", newline="") as file:
    writer = csv.DictWriter(file, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: v if isinstance(v, int) else f"{v:.7g}" for k, v in r.items()} for r in rows)
for region, pick in (("sampled stations", [r for r in rows if r["sampled"]]),
                     ("wing to fin joint, 0-142", rows[:143]), ("blend and fin, 143-190", rows[143:])):
    print(region)
    for key in list(rows[0])[6:]:
        v = np.array([r[key] for r in pick])
        j = np.abs(v).argmax()
        print(f"  {key:26s} worst {v[j]:+.5f} at station {pick[j]['station']}, mean {v.mean():+.6f}")

# 3. Deflected sections: the trailing edge realignment of the translation, elevon 4.77 deg down.
deflected = build(native / "v12-g48", np.array([0., 1.]), merge=False)
command = json.loads((native / "v12-g48.json").read_text())["state"]["pitch"]
with np.load(HERE / "b19-source.npz") as data:
    hinge = data["hinge"]
print(f"trailing edge of the deflected section, elevon {command:.3f} deg, flow5 minus source (mm)")
for k, i in enumerate(STATIONS):
    if np.isfinite(hinge[i]):
        foil = asb.Airfoil("s", coordinates=g.contour[i]).add_control_surface(command, hinge[i], modify_polars=False)
        want = g.le[i] + g.chord[i] * foil.coordinates[[0, -1]].mean(0) @ [axis[i], normal[i]]
        got = deflected[k][0]
        moved = want - (g.le[i] + g.chord[i] * g.contour[i, [0, -1]].mean(0) @ [axis[i], normal[i]])
        print(f"  station {i}: error {np.round(1e3 * (got.te - want), 5)}, elevon moved it {np.round(1e3 * moved, 3)}")
        assert np.abs(got.te - want).max() < 5e-4 and moved[2] < 0
