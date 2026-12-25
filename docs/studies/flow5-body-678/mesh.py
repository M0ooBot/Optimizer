"""Closed triangle meshes of the Report 678 wing, body and tail, joined where they meet, with their wakes.

One half is meshed and mirrored. Wing and tail are nets of straight span lines, one per chordwise station, that start
exactly on the body. The body is meshed around the wing and tail roots in a plane map that keeps angles, so the
triangles stay regular on the surface.

The potential jumps by the root circulation across any sheet that closes the gap between the two halves of the wing's
wake. That sheet carries constant strength, so where it runs does not change the flow. Here it starts on the body
section at the wing's trailing edge, over the top or under the bottom, and runs along the wake direction. The body only
gets thinner behind that section, so the sheet stays clear of it. See wake().
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

import gmsh
import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.optimize import brentq
from scipy.spatial import cKDTree

SOURCE = Path(__file__).resolve().parents[1] / "tailed-tunnel" / "source" / "geometry.json"
PLAIN, UPPER, LOWER = 0, 1, 2
PARTS = ("body", "wing_mid", "htail")
WAKE_LENGTH, WAKE_PANELS, WAKE_GROWTH = 30., 5, 1.1  # chords, panels along the wake, ratio, as in the bodiless runs


@dataclass(frozen=True)
class Size:
    refine: int = 1         # 1 is 24 strips from the centre line to the tip, less those inside the body; 2 halves every strip
    chord: int = 16         # panels from nose to tail on each side, TANH spacing
    body_m: float = .009    # largest edge on the body


@dataclass
class Mesh:
    nodes: list = field(default_factory=list)
    triangles: list = field(default_factory=list)   # three nodes, outward normal by the right-hand rule
    side: list = field(default_factory=list)
    part: list = field(default_factory=list)
    edges: dict = field(default_factory=dict)       # surface name -> trailing-edge nodes from body to tip, starboard
    arcs: dict = field(default_factory=dict)        # "top", "bottom" -> body nodes from the wing's trailing edge to the centre plane


class Body:
    """Round body through the printed diameters: smooth in area ahead of the widest station, in radius behind it."""

    def __init__(self, x, r):
        self.x, self.r = np.asarray(x, dtype=float), np.asarray(r, dtype=float)
        k = self.r.argmax()
        area, radius = PchipInterpolator(self.x, self.r ** 2), PchipInterpolator(self.x, self.r)
        self.split, self.ends = self.x[k], (self.x[0], self.x[-1])
        self.radius = lambda x: np.where(np.asarray(x) < self.split, np.sqrt(np.maximum(area(np.clip(x, *self.ends)), 0)),
                                         radius(np.clip(x, *self.ends)))
        # u = integral of dl / r: (u, angle) is an angle-keeping map of the surface.
        t = np.linspace(0, np.pi, 40001)
        self._x = self.x[0] + (self.x[-1] - self.x[0]) * (1 - np.cos(t)) / 2
        rr = self.radius(self._x)
        dl = np.hypot(np.diff(self._x), np.diff(rr))
        step = dl / np.maximum((rr[1:] + rr[:-1]) / 2, 1e-9)
        self._u = np.r_[0, np.cumsum(step)]

    def u(self, x):
        return np.interp(x, self._x, self._u)

    def x_of(self, u):
        return np.interp(u, self._u, self._x)

    def point(self, u, v):
        x = self.x_of(u)
        r = self.radius(x)
        return np.stack([x, r * np.cos(v), r * np.sin(v)], -1)

    @classmethod
    def printed(cls, data):
        s = data["body"]["stations"]
        return cls([q["x_m"] for q in s], [q["width_m"] / 2 for q in s])


def tanh_stations(n, c=1.35):
    return .5 * (1 + np.tanh(c * (2 * np.arange(n + 1) / n - 1)) / np.tanh(c))


def contour(path, t):
    """Heights of the upper and lower side at the fractions t. The blunt end is closed over the last panel, as flow5 does."""
    p = np.loadtxt(path, skiprows=1)
    nose = p[:, 0].argmin()
    out = []
    for half in (p[:nose + 1][::-1], p[nose:]):
        s = np.sqrt(half[:, 0])
        z = CubicSpline(s, half[:, 1])(np.sqrt(t))
        z[0], z[-1] = 0., 0.
        out.append(z)
    return out


class Surface:
    """A wing or tail half: point(k, side, y) on the straight lines that join equal chord fractions of the sections."""

    def __init__(self, entry, incidence, folder, chord):
        t = tanh_stations(chord)
        a, pivot = np.radians(incidence), np.array(entry["incidence_pivot_m"])
        self.name, self.y = entry["name"], np.array([s["le_m"][1] for s in entry["sections"]])
        net = []
        for s in entry["sections"]:
            assert s["twist_deg"] == 0
            rows = []
            for z in contour(folder / s["airfoil"], t):
                p = np.array(s["le_m"]) + s["chord_m"] * np.column_stack([t, 0 * t, z])
                d = p - pivot
                rows.append(pivot + np.column_stack([d[:, 0] * np.cos(a) + d[:, 2] * np.sin(a), d[:, 1],
                                                     -d[:, 0] * np.sin(a) + d[:, 2] * np.cos(a)]))
            net.append(rows)
        self.net = np.array(net)  # section, side, station, xyz

    def point(self, side, k, y):
        return np.array([np.interp(y, self.y, self.net[:, side, k, c]) for c in range(3)])

    def root(self, side, k, body):
        """Spanwise position where the line leaves the body, or 0 if it never enters it."""
        def out(y):
            x, _, z = self.point(side, k, y)
            inside = body.ends[0] < x < body.ends[1]
            return np.hypot(y, z) - (float(body.radius(x)) if inside else 0.)
        if out(0.) >= 0:
            return 0.
        return brentq(out, 0., .06, xtol=1e-14)


def add(mesh, points):
    first = len(mesh.nodes)
    mesh.nodes.extend(np.atleast_2d(points))
    return np.arange(first, len(mesh.nodes))


def face(mesh, part, nodes, side=PLAIN):
    if len(set(nodes)) == 3:
        mesh.triangles.append(tuple(int(n) for n in nodes))
        mesh.side.append(side)
        mesh.part.append(PARTS.index(part))


def build_surface(mesh, surface, body, size):
    """Net of one half. Returns root nodes (side, station) and which of them lie on the body."""
    n, tip, strip = size.chord, surface.y[-1], surface.y[-1] / 24
    roots = np.array([[surface.root(s, k, body) if body else 0. for k in range(n + 1)] for s in (0, 1)])
    assert np.allclose(roots[0, [0, n]], roots[1, [0, n]])
    widest = roots.max()
    if surface.name == "htail":  # keep the printed sections as mesh lines outside the root strip
        first = .034 if body else 0.
        fixed = [y for y in surface.y if y > first + .001]
        lines, last = [first], first
        for y in fixed:
            lines += list(np.linspace(last, y, size.refine * max(1, round((y - last) / strip)) + 1)[1:])
            last = y
        inner = size.refine * max(1, round((first - np.median(roots)) / strip)) if body else 0
        spans = lambda r: np.r_[np.linspace(r, first, inner + 1)[:-1], lines]
    else:
        count = size.refine * round((tip - widest) / strip)
        spans = lambda r: np.linspace(r, tip, count + 1)
    rows = len(spans(0.))
    ids = np.empty((2, n + 1, rows), dtype=int)
    for s in (0, 1):
        for k in range(n + 1):
            if s == 1 and k in (0, n):
                ids[s, k] = ids[0, k]
            else:
                ids[s, k] = add(mesh, [surface.point(s, k, y) for y in spans(roots[s, k])])
    for j in range(rows - 1):
        for k in range(n):
            a, b, c, d = ids[0, k, j], ids[0, k + 1, j], ids[0, k + 1, j + 1], ids[0, k, j + 1]
            last = k == n - 1
            # x aft, y starboard: a, b, c runs anticlockwise seen from above.
            face(mesh, surface.name, (a, b, c), UPPER if last else PLAIN)
            face(mesh, surface.name, (a, c, d))
            a, b, c, d = ids[1, k, j], ids[1, k + 1, j], ids[1, k + 1, j + 1], ids[1, k, j + 1]
            face(mesh, surface.name, (a, c, b), LOWER if last else PLAIN)
            face(mesh, surface.name, (a, d, c))
    for k in range(n):  # flat cap at the tip
        a, b, c, d = ids[0, k, -1], ids[0, k + 1, -1], ids[1, k + 1, -1], ids[1, k, -1]
        face(mesh, surface.name, (a, b, c))
        face(mesh, surface.name, (a, c, d))
    mesh.edges[surface.name] = ids[0, n]
    return ids[:, :, 0], roots > 0


def mesh_plane(outer, holes, inside, size_at):
    """Triangles of a polygon with holes. Each line of outer is (points, fixed): gmsh may split it only if not fixed.
    inside holds open lines whose points must become nodes. Returns points and triangles."""
    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
        gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)
        gmsh.option.setNumber("Mesh.Algorithm", 6)
        gmsh.option.setNumber("Mesh.RandomFactor", 1e-9)
        gmsh.option.setNumber("General.NumThreads", 1)
        geo, tags = gmsh.model.geo, {}

        def tag(p):
            key = (round(float(p[0]), 10), round(float(p[1]), 10))
            if key not in tags:
                tags[key] = geo.addPoint(*key, 0)
            return tags[key]

        def chain(points, fixed):
            lines = []
            for p, q in zip(points, points[1:]):
                line = geo.addLine(tag(p), tag(q))
                if fixed:
                    geo.mesh.setTransfiniteCurve(line, 2)
                lines.append(line)
            return lines
        loops = [geo.addCurveLoop([line for points, fixed in ring for line in chain(points, fixed)]) for ring in [outer, *holes]]
        surface = geo.addPlaneSurface(loops)
        extra = [line for points in inside for line in chain(points, True)]
        geo.synchronize()
        if extra:
            gmsh.model.mesh.embed(1, extra, 2, surface)
        gmsh.model.mesh.setSizeCallback(lambda dim, tag, x, y, z, lc: size_at(x, y))
        gmsh.model.mesh.generate(2)
        ids, xyz, _ = gmsh.model.mesh.getNodes()
        where = {int(i): k for k, i in enumerate(ids)}
        _, tri = gmsh.model.mesh.getElementsByType(2)
        return xyz.reshape(-1, 3)[:, :2], np.array([where[int(i)] for i in tri]).reshape(-1, 3)
    finally:
        gmsh.finalize()


def build_body(mesh, body, size, wing=None, tail=None):
    """The body half outside the roots. wing and tail are (root nodes, on the body) from build_surface."""
    h, half = size.body_m, np.pi / 2
    cap = .3 * h
    front = body.u(brentq(lambda x: float(body.radius(x)) - cap, body.ends[0], body.split))
    back = body.u(brentq(lambda x: float(body.radius(x)) - cap, body.split, body.ends[1]))
    flat = lambda ids: np.array([[body.u(mesh.nodes[i][0]), np.arctan2(mesh.nodes[i][2], mesh.nodes[i][1])] for i in ids])
    known, inside, holes, ring = {}, [], [], []   # known: map position -> node already in the mesh

    def remember(ids, uv):
        for i, p in zip(ids, uv):
            known[round(float(p[0]), 10), round(float(p[1]), 10)] = int(i)
        return uv
    top, bottom = [(back, half), (front, half)], [(front, -half)]
    if wing:
        ids = np.r_[wing[0][0], wing[0][1][-2:0:-1]]  # upper side nose to tail, lower side back
        loop = remember(ids, flat(ids))
        holes.append([(np.vstack([loop, loop[:1]]), True)])
        ring.append(ids)
        u, v = loop[len(wing[0][0]) - 1]
        r = float(body.radius(body.x_of(u)))
        edge = np.linalg.norm(np.diff([mesh.nodes[i] for i in wing[0][0][-2:]], axis=0))
        for sign in (1, -1):  # node spacing on the arc grows from the root's to the body's
            length, at = r * abs(sign * half - v), [0.]
            while at[-1] < length:
                at.append(at[-1] + min(h, edge + .35 * at[-1]))
            inside.append(np.column_stack([np.full(len(at), u), v + (sign * half - v) * np.array(at) / at[-1]]))
        top, bottom = [(back, half), (u, half), (front, half)], [(front, -half), (u, -half)]
    end_nodes = None
    if tail:
        ids, on = tail
        ring += [ids[0][on[0]], ids[1][on[1]]]
        upper, lower = remember(ids[0], flat(ids[0]))[on[0]], remember(ids[1], flat(ids[1]))[on[1]]
        if on[0, :-1].all() and on[1, :-1].all():  # the root runs into the body's point: stop at its last station
            upper, lower = flat(ids[0][:-1]), flat(ids[1][:-1])
            under, over = lower[-1, 0], upper[-1, 0]
            outer = [(bottom + [(under, -half)], False), ([(under, -half), lower[-1]], False), (lower[::-1], True), (upper, True),
                     ([upper[-1], (over, half)], False), ([(over, half), *top[1:]], False), ([top[-1], bottom[0]], False)]
            end_nodes = under, over
            pierced = None
        else:  # the root comes out through the body's underside and the two tail halves meet below the point
            pierced = []
            for s, line in ((1, lower), (0, upper)):
                # The body's lowest line meets this side of the tail between two stations.
                k = int(on[s].sum()) - 1
                assert on[s, :k + 1].all() and not on[s, k + 1:].any()
                p, q = mesh.nodes[ids[s, k]] * [1, 0, 1], mesh.nodes[ids[s, k + 1]]
                gap = lambda f: (p + f * (q - p))[2] + float(body.radius((p + f * (q - p))[0]))
                x = (p + brentq(gap, 0, 1) * (q - p))[0] if gap(0) * gap(1) < 0 else p[0]
                pierced.append((float(body.u(x)), s, k))
            (exit_low, _, _), (exit_up, _, _) = pierced
            outer = [(bottom + [(exit_low, -half)], False), ([(exit_low, -half), lower[-1]], True), (lower[::-1], True), (upper, True),
                     ([upper[-1], (exit_up, -half)], True), ([(exit_up, -half), (back, -half)], False),
                     ([(back, -half), (back, half)], False), (top, False), ([top[-1], bottom[0]], False)]
    else:
        pierced = None
        outer = [(bottom + [(back, -half)], False), ([(back, -half), (back, half)], False), (top, False), ([top[-1], bottom[0]], False)]

    near = None
    if ring:
        spacing, places = [], []
        for ids in ([ring[0]] if wing else []) + ring[1 if wing else 0:]:
            p = np.array([mesh.nodes[i] for i in ids])
            d = np.linalg.norm(np.diff(p, axis=0), axis=1)
            spacing.append(np.maximum(np.r_[d, d[-1]], np.r_[d[0], d]))
            places.append(p)
        near, spacing = cKDTree(np.vstack(places)), np.concatenate(spacing)

    us, vs = np.linspace(front, back, 1201), np.linspace(-half, half, 241)
    grid = body.point(*np.meshgrid(us, vs, indexing="ij"))
    r = np.maximum(body.radius(grid[..., 0]), 1e-6)
    want = np.minimum(h, .9 * r)
    if near is not None:
        d, i = near.query(grid)
        want = np.minimum(want, spacing[i] + .35 * d)
    table, du, dv = (want / r).tolist(), us[1] - us[0], vs[1] - vs[0]

    def size_at(u, v):
        a, b = min(max((u - front) / du, 0), 1199.999), min(max((v + half) / dv, 0), 239.999)
        i, j = int(a), int(b)
        a, b = a - i, b - j
        return (table[i][j] * (1 - a) + table[i + 1][j] * a) * (1 - b) + (table[i][j + 1] * (1 - a) + table[i + 1][j + 1] * a) * b
    uv, tri = mesh_plane(outer, holes, inside, size_at)
    ids = np.empty(len(uv), dtype=int)
    for k, (a, b) in enumerate(uv):
        key = round(float(a), 10), round(float(b), 10)
        if key not in known:
            p = body.point(a, b)
            if abs(abs(b) - half) < 1e-9:
                p[1] = 0.
            known[key] = int(add(mesh, p)[0])
        ids[k] = known[key]
    for t in tri:  # (u, v) is x aft and angle up from starboard: anticlockwise there is inward here
        a, b, c = uv[t]
        turn = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        face(mesh, "body", ids[t] if turn < 0 else ids[t][::-1])
    if wing:
        for name, line in zip(("top", "bottom"), inside):
            mesh.arcs[name] = [known[round(float(a), 10), round(float(b), 10)] for a, b in line]

    def fan(u, tip, aft, half=0):
        on = np.flatnonzero((np.abs(uv[:, 0] - u) < 1e-9) & (uv[:, 1] * half >= 0))
        on = on[uv[on, 1].argsort()]
        for a, b in zip(on, on[1:]):
            face(mesh, "body", (ids[a], ids[b], tip) if aft else (ids[b], ids[a], tip))
    fan(front, int(add(mesh, [body.ends[0], 0, 0])[0]), False)
    if end_nodes:
        for u, sign in zip(end_nodes, (-1, 1)):  # the tail's thickness lies between the two
            fan(u, int(tail[0][0][-1]), True, sign)
    else:
        fan(back, int(add(mesh, [body.ends[1], 0, 0])[0]), True)
    if pierced:
        for u, s, k in pierced:
            low, a, b = known[round(u, 10), round(-half, 10)], int(tail[0][s, k]), int(tail[0][s, k + 1])
            # Closes the corner between the body's lowest line and the first station where the tail halves meet.
            runs = any((a, b) in zip(t, (*t[1:], t[0])) for t in mesh.triangles)
            face(mesh, "body", (low, b, a) if runs else (low, a, b))


def mirror(mesh):
    """Both halves in one mesh. Nodes in the centre plane are shared."""
    p = np.array(mesh.nodes)
    p[np.abs(p[:, 1]) < 1e-9, 1] = 0.
    count, centre = len(p), p[:, 1] == 0
    other = np.where(centre, np.arange(count), count + np.cumsum(~centre) - 1)
    out = Mesh(nodes=np.vstack([p, p[~centre] * [1, -1, 1]]))
    t = np.array(mesh.triangles)
    out.triangles = np.vstack([t, other[t][:, ::-1]])
    out.side, out.part = np.tile(mesh.side, 2), np.tile(mesh.part, 2)
    out.edges = {k: (np.array(v), other[np.array(v)]) for k, v in mesh.edges.items()}
    out.arcs = {k: (np.array(v), other[np.array(v)]) for k, v in mesh.arcs.items()}
    return out


def finish(mesh):
    """Drop unused nodes, check that the skin is closed, and put the forward corner of trailing-edge triangles first."""
    used = np.unique(mesh.triangles)
    new = np.full(len(mesh.nodes), -1)
    new[used] = np.arange(len(used))
    mesh.nodes, mesh.triangles = mesh.nodes[used], new[mesh.triangles]
    mesh.edges = {k: tuple(new[e] for e in v) for k, v in mesh.edges.items()}
    mesh.arcs = {k: tuple(new[e] for e in v) for k, v in mesh.arcs.items()}
    trailing = {frozenset(e) for sides in mesh.edges.values() for line in sides for e in zip(line, line[1:])}
    for i in np.flatnonzero(mesh.side):
        t = mesh.triangles[i]
        k, = [k for k in range(3) if frozenset((t[k - 2], t[k - 1])) in trailing]
        mesh.triangles[i] = np.roll(t, -k)
    directed = {}
    for i, t in enumerate(mesh.triangles):
        for k in range(3):
            edge = int(t[k - 2]), int(t[k - 1])
            if edge in directed:
                raise ValueError(f"two triangles run the same way along edge {edge} at {mesh.nodes[list(edge)]}")
            directed[edge] = i, k
    open_edges = [e for e in directed if e[::-1] not in directed]
    if open_edges:
        raise ValueError(f"{len(open_edges)} open edges, the first at {mesh.nodes[list(open_edges[0])]}")
    mesh.directed = directed
    return mesh


def build(configuration, size=Size(), body=True, source=SOURCE, shape=None):
    """Mesh of one configuration in geometry.json, without its fin. shape replaces the printed body."""
    data = json.loads(Path(source).read_text())
    setup, = [c for c in data["configurations"] if c["name"] == configuration]
    entries = {s["name"]: s for s in data["surfaces"]}
    hull = (shape or Body.printed(data)) if body and setup["body"] else None
    mesh, roots = Mesh(), {}
    for name in setup["surfaces"]:
        if name != "fin":
            surface = Surface(entries[name], setup["incidence_deg"].get(name, 0), Path(source).parent, size.chord)
            roots[name] = build_surface(mesh, surface, hull, size)
    if hull:
        build_body(mesh, hull, size, roots.get("wing_mid"), roots.get("htail"))
    mesh = finish(mirror(mesh))
    mesh.hull, mesh.size = hull, size
    return mesh


class WakeHit(ValueError):
    pass


def wake(mesh, degrees, side, chord):
    """Wake triangles by column, upper side up. The wing's root columns also carry the sheet that joins the two halves
    over the body's top or under its bottom. Returns {lower trailing-edge triangle: [corners, ...]}."""
    a = np.radians(degrees)
    end = mesh.nodes[:, 0].max() + WAKE_LENGTH * chord
    steps = np.r_[0, np.cumsum(WAKE_GROWTH ** np.arange(WAKE_PANELS))]
    steps /= steps[-1]

    ramp = .5 * mesh.size.body_m

    def lift_off(node):
        """Step away from the body that a node of the joining sheet makes behind the arc. The sheet's flat strips would
        otherwise cut the corners of the round body and leave some of its control points on the wrong side."""
        return .2 * ramp * np.array([0, node[1], node[2]]) / np.hypot(node[1], node[2])

    def sheet(p, q, off_p=0., off_q=0., steps=steps):
        """Strip behind the segment from p (port) to q (starboard), as seen with its upper side up."""
        out = []

        def at(c, f, off):
            x = (end - c[0]) * f
            return c + x * np.array([1, 0, np.tan(a)]) + off * min(1, x / ramp)
        for f, g in zip(steps, steps[1:]):
            pf, pg, qf, qg = at(p, f, off_p), at(p, g, off_p), at(q, f, off_q), at(q, g, off_q)
            out += [(qg, qf, pf), (pg, qg, pf)]
        return out
    columns = {}
    for name, sides in mesh.edges.items():
        for s, line in enumerate(sides):
            for j, (inner, outer) in enumerate(zip(line, line[1:])):
                port, starboard = (inner, outer) if s == 0 else (outer, inner)
                ends = [mesh.directed[e][0] for e in ((port, starboard), (starboard, port))]
                lower, = [i for i in ends if mesh.side[i] == LOWER]
                if name != "wing_mid" or j or not mesh.arcs:
                    panels = sheet(mesh.nodes[port], mesh.nodes[starboard])
                else:  # the root strip's inner edge steps off the body with the joining sheet
                    arc = mesh.arcs[side][s]
                    off, none = [lift_off(mesh.nodes[n]) for n in arc], np.zeros(3)
                    fine = np.r_[0, ramp / (end - mesh.nodes[arc[0], 0]), steps[1:]]
                    panels = sheet(mesh.nodes[port], mesh.nodes[starboard], *((off[0], none) if s == 0 else (none, off[0])), fine)
                    for i in range(len(arc) - 1):  # from the wing to the centre plane
                        one, two = (i + 1, i) if s == 0 else (i, i + 1)
                        panels += sheet(mesh.nodes[arc[one]], mesh.nodes[arc[two]], off[one], off[two], fine)
                columns[lower] = panels
    return columns


def check_sheet(mesh, degrees, side, chord):
    """Refuse a joining sheet that leaves a control point of the skin on its wrong side. The sheet's solid angle, seen
    from the triangles' centres, changes by about 2 pi towards the sheet's inside across the arc where it starts, as the
    sheet leaves the body almost tangentially, and by less than 2 pi between other neighbours. A centre on the wrong side
    is 4 pi off, so it breaks one of the two."""
    centre = mesh.nodes[mesh.triangles].mean(1)
    roots = []
    for s, line in enumerate(mesh.edges["wing_mid"]):
        ends = [mesh.directed[e][0] for e in ((line[0], line[1]), (line[1], line[0]))]
        roots += [i for i in ends if mesh.side[i] == LOWER]
    columns = wake(mesh, degrees, side, chord)
    corners = np.array([c for i in roots for c in columns[i]])
    angle = np.zeros(len(centre))
    for a, b, c in corners:
        a, b, c = a - centre, b - centre, c - centre
        la, lb, lc = (np.linalg.norm(v, axis=1) for v in (a, b, c))
        angle += 2 * np.arctan2(np.einsum("ij,ij->i", a, np.cross(b, c)),
                                la * lb * lc + (a * b).sum(1) * lc + (b * c).sum(1) * la + (c * a).sum(1) * lb)
    cut = {frozenset(e) for line in mesh.arcs[side] for e in zip(line, line[1:])}
    inward = -1 if side == "bottom" else 1  # the sheet's upper side faces the body under it, and away from it on top
    wrong = []
    for e, (i, _) in mesh.directed.items():
        if e[0] < e[1]:
            j, _ = mesh.directed[e[::-1]]
            behind, ahead = (i, j) if centre[i, 0] > centre[j, 0] else (j, i)
            step = inward * (angle[behind] - angle[ahead])
            if not 1 < step < 3 * np.pi if frozenset(e) in cut else abs(step) > 2 * np.pi:
                wrong.append((mesh.nodes[list(e)].mean(0).round(4).tolist(), round(float(step), 2)))
    return wrong


def clearance(mesh, degrees, side):
    """Smallest distance in the y-z plane from the wing's wake to the body behind it, and height of the wake over the
    tail as a fraction of its largest thickness. Negative means the wake runs through."""
    slope, hull = np.tan(np.radians(degrees)), mesh.hull
    line = mesh.nodes[mesh.edges["wing_mid"][0]]
    out = {}
    if hull:
        x = np.linspace(line[0, 0], hull.ends[1], 400)[1:]
        r = hull.radius(x)
        sheet = [mesh.nodes[n] for n in mesh.arcs[side][0]] + list(line)
        out["body_m"] = min((np.hypot(p[1], p[2] + slope * (x - p[0])) - r)[x > p[0] + .01].min() for p in sheet)
        # Directly behind the trailing edge the gap opens from zero; its growth per metre must not be negative.
        first = x[(x > line[0, 0]) & (x < line[0, 0] + .01)]
        out["body_near_m"] = min((np.hypot(p[1], p[2] + slope * (first - p[0])) - hull.radius(first)).min() for p in sheet)
    if "htail" in mesh.edges:
        tail = mesh.nodes[np.unique(mesh.triangles[mesh.part == PARTS.index("htail")])]
        tail = tail[(tail[:, 1] >= line[0, 1])]
        above = np.interp(tail[:, 1], line[:, 1], line[:, 2]) + slope * (tail[:, 0] - np.interp(tail[:, 1], line[:, 1], line[:, 0])) - tail[:, 2]
        below = above.max() < 0
        thickness = .09 * .0791916
        out["tail"] = np.abs(above).min() / thickness if np.ptp(np.sign(above)) == 0 else -np.abs(above).max() / thickness
        if hull and out["tail"] > 0 and (side == "bottom") != below:
            out["tail"] = -1.
    return out
