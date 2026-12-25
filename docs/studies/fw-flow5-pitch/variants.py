"""B19 geometry variants shared by the flow5 and AVL runs of issue 32. All elevons are neutral.

    from variants import NAMES, STATE, load
    g = load("nocamber")      # needs only numpy

A geometry is the starboard half-wing, sections ordered root to tip. Mirror it in y = 0.
Axes: x aft, y starboard, z up, metres. Twist is positive nose up, about the leading edge,
which stays at `le` for every variant.

    le         (n, 3)       leading-edge points
    chord      (n,)
    twist_deg  (n,)
    contour    (n, 481, 2)  unit-chord x, z from the upper trailing edge round the nose to the lower
    area, mac, span         reference dimensions, the same for all variants (including bare)

surface(g) places the contours in space with AeroSandbox's section frame (span axis normal to
each section in the y-z plane, mitred), the frame the source geometry is defined in.

Self-check, from the worktree root (extract docs/studies/fw-flow-b/native.tar.gz into NATIVE):

    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/variants.py NATIVE
"""
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

SOURCE = Path(__file__).with_name("audit") / "b19-source.npz"
NAMES = ("full", "bare", "nocamber", "notwist", "plain", "halfthick")
NOSE = 240  # index of the leading-edge point in every contour
# thick-inviscid.xml of the archived v12-g48 and neutral-12 cases, which are identical
STATE = dict(
    speed_m_s=12.0,
    density_kg_m3=1.1828451563007547,
    kinematic_viscosity_m2_s=1.5330881413253555e-05,
    mass_kg=0.9191957731673265,
    cg_xyz_m=(0.3064936194080153, 1.97713686571081e-20, 0.007493010164351341),
    alpha_deg=(0.0, 2.0, 4.0, 6.0, 8.0),
)


@dataclass(frozen=True)
class Geometry:
    name: str
    le: np.ndarray
    chord: np.ndarray
    twist_deg: np.ndarray
    contour: np.ndarray
    area: float
    mac: float
    span: float


def split(contour):
    """x, camber and vertical thickness from the nose to the trailing edge.

    WingBuilder samples both sides at the same x, so no interpolation is needed.
    """
    upper, lower = contour[NOSE::-1], contour[NOSE:]
    return .5 * (upper[:, 0] + lower[:, 0]), .5 * (upper[:, 1] + lower[:, 1]), upper[:, 1] - lower[:, 1]


def rebuild(contour, camber_scale=1., thickness_scale=1.):
    _, camber, thickness = split(contour)
    out = contour.copy()
    camber, half = camber * camber_scale, .5 * thickness * thickness_scale
    out[NOSE::-1, 1] = camber + half
    out[NOSE:, 1] = camber - half
    return out


def load(name="full"):
    with np.load(SOURCE) as data:
        full = Geometry("full", data["le"], data["chord"], data["twist_deg"], data["contour"],
                        *data["reference"].tolist())
        bare = int(data["bare_sections"])
    zero = np.zeros_like(full.twist_deg)
    straight = np.array([rebuild(c, camber_scale=0.) for c in full.contour])
    changes = {
        "full": {},
        "bare": dict(le=full.le[:bare], chord=full.chord[:bare], twist_deg=full.twist_deg[:bare],
                     contour=full.contour[:bare]),
        "nocamber": dict(contour=straight),
        "notwist": dict(twist_deg=zero),
        "plain": dict(contour=straight, twist_deg=zero),
        "halfthick": dict(contour=np.array([rebuild(c, thickness_scale=.5) for c in full.contour])),
    }
    return replace(full, name=name, **changes[name])


def frames(g):
    """Unit chord axis and (mitred, so not quite unit) section normal at each station."""
    step = np.diff(g.le[:, 1:], axis=0)
    step /= np.linalg.norm(step, axis=1)[:, None]
    before, after = np.vstack([step[:1], step]), np.vstack([step, step[-1:]])
    mitre = np.sqrt(2 / (np.sum(before * after, axis=1) + 1))
    y, z = ((before + after) / np.linalg.norm(before + after, axis=1)[:, None]).T
    t = np.radians(g.twist_deg)
    axis = np.column_stack([np.cos(t), np.sin(t) * z, -np.sin(t) * y])
    normal = np.column_stack([np.sin(t), -np.cos(t) * z, np.cos(t) * y]) * mitre[:, None]
    return axis, normal


def surface(g):
    """(n, 481, 3) contour points in space."""
    axis, normal = frames(g)
    local = g.contour * g.chord[:, None, None]
    return g.le[:, None] + local[..., :1] * axis[:, None] + local[..., 1:] * normal[:, None]


def check(native):
    """Prove the source arrays reproduce the decks the archived flow5 runs read."""
    import json
    from types import SimpleNamespace as NS
    import xml.etree.ElementTree as ET
    import aerosandbox as asb
    from planeopt.fw_successor_flow_deck import sections

    g = load()
    with np.load(SOURCE) as data:
        hinge = [None if np.isnan(h) else float(h) for h in data["hinge"]]
    wing = asb.Wing(symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=p, chord=c, twist=t, airfoil=asb.Airfoil("s", coordinates=f))
        for p, c, t, f in zip(g.le, g.chord, g.twist_deg, g.contour)])
    prepared = NS(full_airplane=NS(wings=[wing]), vsm_geometry=NS(hinge_fractions=hinge))
    placed = surface(g)
    for i in range(0, len(g.le), 10):
        for k in (0, 100, NOSE, 400):
            assert np.allclose(placed[i, k], wing._compute_xyz_of_WingXSec(i, *g.contour[i, k]), atol=1e-12)

    for case in ("neutral-12", "v12-g48"):
        record = json.loads((native / f"{case}.json").read_text())
        command = record.get("state", record)["pitch"]
        leading, chord, twist, profiles = sections(prepared, command)
        rows = ET.parse(native / case / "plane.xml").findall(".//Section")
        get = lambda tag: np.array([float(r.find(tag).text) for r in rows])
        length = np.r_[0, np.cumsum(np.hypot(*np.diff(leading[:, 1:], axis=0).T))]
        dihedral = np.degrees(np.arctan2(*np.diff(leading[:, 1:], axis=0).T[::-1]))
        errors = dict(
            y_position=length - get("y_position"), chord=chord - get("Chord"),
            offset=leading[:, 0] + .25 * chord * (np.cos(twist) - 1) - get("xOffset"),
            dihedral_deg=np.r_[dihedral, dihedral[-1]] - get("Dihedral"),
            twist_deg=np.degrees(twist) - get("Twist"),
            contour=np.array(profiles) - [np.loadtxt(native / case / "foils" / f"B19-s{i:02d}.dat", skiprows=1)
                                          for i in range(len(rows))])
        worst = {k: float(np.abs(v).max()) for k, v in errors.items()}
        print(f"{case:11s} elevon {command:+.3f} deg, 30 sections, largest difference:",
              ", ".join(f"{k} {v:.1e}" for k, v in worst.items()))
        assert max(worst.values()) < 2e-9
        polar = ET.parse(native / case / "thick-inviscid.xml").getroot()
        value = lambda tag: [float(x) for x in polar.find(f".//{tag}").text.split(",")]
        assert value("Fixed_Velocity") == [STATE["speed_m_s"]] and value("Density") == [STATE["density_kg_m3"]]
        assert value("Viscosity") == [STATE["kinematic_viscosity_m2_s"]] and value("CoG") == [*STATE["cg_xyz_m"]]
        assert [value(t)[0] for t in ("Reference_Area", "Reference_Chord_Length", "Reference_Span_Length")] == [
            g.area, g.mac, g.span]
    print("air state, CG and reference dimensions: exact")

    x = g.contour[:, :, 0]
    print(f"upper and lower x samples differ by at most {np.abs(x[:, NOSE::-1] - x[:, NOSE:]).max():.1e} chord")
    for name in NAMES:
        v = load(name)
        camber = np.array([split(c)[1] for c in v.contour])
        thick = np.array([split(c)[2] for c in v.contour])
        print(f"{name:10s} sections {len(v.le)}  twist {v.twist_deg.min():+.3f}..{v.twist_deg.max():+.3f} deg"
              f"  max camber {np.abs(camber).max():.5f}  max thickness {thick.max():.5f}  min {thick[:, 1:].min():.5f}")


if __name__ == "__main__":
    import sys
    check(Path(sys.argv[1]))
