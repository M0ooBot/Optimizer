"""Put a tunnel model through the evaluator's own longitudinal model.

The wings are built by planeopt.wingbuilder.build_wing, as for a candidate. The loads come from
planeopt.mvp_flight.LongitudinalModel.loads, which runs the lifting line and adds the Munk body term.
Nothing of either is written again here. Axes: x aft, y starboard, z up, metres.
"""
import json
from pathlib import Path

import aerosandbox as asb
import numpy as np
from planeopt import aero
from planeopt.atmosphere import Atmosphere
from planeopt.fuselage import body_dict
from planeopt.mvp_flight import LongitudinalModel
from planeopt.wingbuilder import Section, build_wing

TAILED = Path(__file__).resolve().parents[1] / "tailed-tunnel"
SOURCES = (TAILED / "source/geometry.json", TAILED / "source/geometry-vtail.json")
TEMPERATURE_K = {"geometry.json": 318., "geometry-vtail.json": 288.}  # only sets the pressure that gives the report's Reynolds number
SPLIT = 4  # stations per interval of the source JSON. AeroSandbox joins thickness ratios, not thicknesses, between stations, so a
# wing given only the source stations comes out 0.2% of chord too thin in places and fails the read-back. Candidates have closely spaced stations too.
LOW_SPEED = 10.  # TN 1478 is solved this many times slower at the same Reynolds number, so nearly at Mach zero


def setups(path):
    return json.loads(Path(path).read_text())["configurations"]


def study_axes(v):
    """AeroSandbox axes to the candidate file's (-X outboard, +Y up, +Z forward)."""
    return [-v[1], v[2], -v[0]]


def turn(point, pivot, degrees):
    a = np.radians(degrees)
    x, y, z = np.subtract(point, pivot)
    return np.add(pivot, [x * np.cos(a) + z * np.sin(a), y, -x * np.sin(a) + z * np.cos(a)])


def contour(path):
    rows = [line.split() for line in path.read_text().splitlines()[1:]]
    return np.array([[float(v) for v in r] for r in rows if len(r) == 2])


def at_same_x(foil, like):
    """The contour foil at the x of like, side by side. Both run from the upper trailing edge round the nose."""
    if np.allclose(foil[:, 0], like[:, 0], atol=1e-6):
        return foil
    n, m = np.argmin(foil[:, 0]), np.argmin(like[:, 0])
    return np.column_stack([like[:, 0], np.r_[np.interp(like[:m, 0], foil[n::-1, 0], foil[n::-1, 1]),
                                              np.interp(like[m:, 0], foil[n:, 0], foil[n:, 1])]])


def stations(entry, incidence, folder, split):
    """Leading edge, trailing edge and contour at each source station, with split - 1 more between each pair."""
    s = entry["sections"]
    le = np.array([k["le_m"] for k in s], dtype=float)
    d = np.diff(le[:, 1:], axis=0)
    d /= np.linalg.norm(d, axis=1)[:, None]
    after, before = np.vstack([d, d[-1]]), np.vstack([d[0] * [1, -1], d])  # the halves meet in the plane of symmetry
    along = (after + before) / np.einsum("ij,ij->i", after + before, after)[:, None]
    t, c = np.radians([k["twist_deg"] for k in s]), np.array([k["chord_m"] for k in s])
    te = le + c[:, None] * np.column_stack([np.cos(t), np.sin(t) * along[:, 1], -np.sin(t) * along[:, 0]])
    if incidence:
        le, te = (np.array([turn(p, entry["incidence_pivot_m"], incidence) for p in e]) for e in (le, te))
    foils = [contour(folder / k["airfoil"]) for k in s]
    rows = []
    for i in range(len(s) - 1):
        a, b = foils[i], at_same_x(foils[i + 1], foils[i])  # points of equal x are joined by straight lines
        for f in np.arange(split) / split:
            chord = (1 - f) * c[i] + f * c[i + 1]
            rows.append(((1 - f) * le[i] + f * le[i + 1], (1 - f) * te[i] + f * te[i + 1],
                         ((1 - f) * c[i] * a + f * c[i + 1] * b) / chord))
    return rows + [(le[-1], te[-1], foils[-1])]


def wing(entry, name, control, incidence, folder, split):
    rows, sections = stations(entry, incidence, folder, split), []
    for k, (le, te, foil) in enumerate(rows):
        chord = np.linalg.norm(te - le)
        axis = (te - le) / chord
        up = np.cross(axis, [0, 1, 0])
        sections.append(Section(1000 * np.array(study_axes(le)), 1000 * chord, study_axes(axis),
                                study_axes(up / np.linalg.norm(up)), foil, .75 if k < len(rows) - 1 else None))
    return build_wing(name, sections, control_name=control, symmetric_control=name == "tail")


def quarter_chord_in_place(built, rows):
    """Slide the sections along the span until the quarter-chord points are right instead of the leading edges.

    A check on turned V-tails only. build_wing does not allow it, so the evaluator would never do it.
    """
    for k, (le, te, _) in enumerate(rows):
        slide = np.asarray(built._compute_xyz_of_WingXSec(k, 1, 0), dtype=float) - te
        built.xsecs[k].xyz_le = le - .25 * slide
    return built


def load(path, configuration, strips=None, split=SPLIT, compressible=False, quarter_chord=False):
    """LongitudinalModel, speed and moment point. The control is named, as the evaluator needs one, and never deflected.

    A candidate has a wing and one tail. A fin cannot be given, so it is left out.
    """
    path = Path(path)
    data = json.loads(path.read_text())
    setup, = [c for c in data["configurations"] if c["name"] == configuration]
    entries = {s["name"]: s for s in data["surfaces"]}
    names = [n for n in setup["surfaces"] if n != "fin"]
    turned = {n: (setup["incidence_deg"] or {}).get(n) or 0. for n in names}
    wings = [wing(entries[n], label, control, turned[n], path.parent, split)
             for n, (label, control) in zip(names, (("wing", "aileron"), ("tail", "ruddervator")))]
    if quarter_chord:
        wings[1] = quarter_chord_in_place(wings[1], stations(entries[names[1]], turned[names[1]], path.parent, split))
    ref, flow = data["reference"], data["flow"]
    plane = asb.Airplane(name=configuration, wings=wings, s_ref=ref["area_m2"], c_ref=ref["chord_m"], b_ref=ref["span_m"])
    bodies = ()
    if setup["body"]:
        s = data["body"]["stations"]
        loft = asb.Fuselage(name="body", xsecs=[asb.FuselageXSec(xyz_c=[k["x_m"], 0, k["z_m"]], width=k["width_m"], height=k["height_m"]) for k in s])
        bodies = (body_dict(loft, s[-1]["x_m"] - s[0]["x_m"], max(k["width_m"] for k in s), max(k["height_m"] for k in s)),)
    slower = LOW_SPEED if flow["mach"] > .1 and not compressible else 1.
    speed = flow["speed_m_s"] / slower
    air = Atmosphere.from_pressure_temperature(1e5, TEMPERATURE_K[path.name])
    air = air.with_density(air.mu / (flow["kinematic_viscosity_m2_s"] / slower))
    model = LongitudinalModel(plane, None, air, bodies, "ruddervator" if len(wings) > 1 else "aileron", strips)
    return model, speed, setup.get("moment_point_m", ref["moment_point_m"])


def solve(model, speed, moment_point, alpha, core=None):
    """Coefficients at one incidence, and the lattice that was solved."""
    kept, run = [], aero._run_ll_model

    def keep(lattice):
        kept.append(lattice)
        return run(lattice)
    aero._run_ll_model = keep
    try:
        if core is None:
            out = model.loads(speed, alpha, 0., moment_point)
        else:  # loads() has no core radius, so this check calls the solver one level down
            r = aero._run_ll(model.airplane, speed, alpha, 0., moment_point[0], model.control_name, model.spanwise_resolution,
                             z_cg=moment_point[2], y_cg=moment_point[1], atmosphere=model.atmosphere, vortex_core_radius=core)
            out = dict(lift_n=float(r["L"]), surface_pitch_nm=float(r["m_b"]), body_pitch_nm=float("nan"))
    finally:
        aero._run_ll_model = run
    lattice, = kept
    q_s = .5 * model.atmosphere.rho * speed ** 2 * model.airplane.s_ref
    c = model.airplane.c_ref
    return dict(CL=out["lift_n"] / q_s, Cm_surfaces=out["surface_pitch_nm"] / q_s / c, Cm_body=out["body_pitch_nm"] / q_s / c), lattice


def record(lattice):
    """Plain arrays of what was solved, for readback.py."""
    op, foils, index, seen = lattice.op_point, [], [], {}
    for foil in lattice.airfoils:
        key = foil.coordinates.tobytes()
        if key not in seen:
            seen[key] = len(foils)
            foils.append(foil)
        index.append(seen[key])
    # NeuralFoil sees an eight-weight fit of the normalised contour, not the contour.
    fits = [f.normalize().to_kulfan_airfoil(n_weights_per_side=8, normalize_coordinates=False).coordinates for f in foils]
    size = max(len(f.coordinates) for f in foils)
    pad = lambda a: np.vstack([a, np.full((size - len(a), 2), np.nan)])
    return dict(
        front=np.stack([lattice.front_left_vertices, lattice.front_right_vertices], 1),
        back=np.stack([lattice.back_left_vertices, lattice.back_right_vertices], 1),
        foil=np.array(index), contours=np.array([pad(f.coordinates) for f in foils]), fits=np.array(fits),
        deflections=np.array([c.deflection for panel in lattice.control_surfaces for c in panel] or [0.], dtype=float),
        reference=np.array([lattice.airplane.s_ref, lattice.airplane.c_ref, lattice.airplane.b_ref]),
        moment_point=np.array(lattice.xyz_ref, dtype=float), alpha=float(op.alpha), beta=float(op.beta), speed=float(op.velocity),
        facing=float((-lattice.local_forward_direction @ lattice.steady_freestream_direction).min()),
        viscosity=float(op.atmosphere.kinematic_viscosity()), mach=float(op.mach()), bodies=len(lattice.airplane.fuselages))
