"""Upwash from the walls of a 60 in circular closed throat, found by solving for sources on the wall.

Independent of Report 547 (square-tunnel chart) and of Report 416. Lifting line in the plane of the tunnel axis.
usage: .venv/bin/python wall_upwash.py
"""
import numpy as np

R, S = 30.0, 150.0
C = np.pi * R**2


def horseshoe(p, y1, y2, z0, x0=0.0):
    """Velocity at points p from a unit horseshoe: bound at x0 from y1 to y2, legs to +infinity in x."""
    def segment(a, b):
        r1, r2 = p - a, p - b
        c = np.cross(r1, r2)
        n1, n2 = np.linalg.norm(r1, axis=1), np.linalg.norm(r2, axis=1)
        k = ((b - a) * (r1 / n1[:, None] - r2 / n2[:, None])).sum(1) / np.maximum((c**2).sum(1), 1e-12)
        return c * k[:, None] / (4 * np.pi)

    def leg(a, sign):
        r = p - a
        n = np.linalg.norm(r, axis=1)
        h2 = r[:, 1]**2 + r[:, 2]**2
        k = (1 + r[:, 0] / n) / np.maximum(h2, 1e-12) / (4 * np.pi)
        return sign * np.c_[0 * k, -r[:, 2] * k, r[:, 1] * k]

    a, b = np.array([x0, y1, z0]), np.array([x0, y2, z0])
    # circulation runs in along the leg at y1, across y1 to y2, out along the leg at y2
    return segment(a, b) + leg(b, 1.0) - leg(a, 1.0)


def solve(span=30.0, z0=0.0, loading="elliptic", nc=48, na=150, up=5.0, down=9.0):
    edges = np.linspace(-up * R, down * R, na + 1)
    xm, dx = (edges[1:] + edges[:-1]) / 2, np.diff(edges)
    th = (np.arange(nc) + 0.5) * 2 * np.pi / nc
    X, T = np.meshgrid(xm, th, indexing="ij")
    A = np.outer(dx, np.full(nc, 2 * np.pi * R / nc)).ravel()
    pts = np.c_[X.ravel(), R * np.cos(T.ravel()), R * np.sin(T.ravel())]
    nrm = np.c_[0 * X.ravel(), np.cos(T.ravel()), np.sin(T.ravel())]
    # wing
    m = 24
    t = np.linspace(0, np.pi, m + 1)
    y = -span / 2 * np.cos(t)
    ym = (y[1:] + y[:-1]) / 2
    g = np.sqrt(1 - (2 * ym / span)**2) if loading == "elliptic" else np.ones(m)
    wing = lambda p: sum(gi * horseshoe(p, a, b, z0) for gi, a, b in zip(g, y[:-1], y[1:]))
    # CL S = 2 integral(Gamma dy) / V
    cls = 2 * (g * np.diff(y)).sum()
    # Upwash is odd in z, even in y: use theta in (0, pi/2)
    q = nc // 4
    keep = [i * nc + j for i in range(na) for j in range(q)]
    P, N = pts[keep], nrm[keep]
    M = np.zeros((len(keep), len(keep)))
    for sy, sz, sign in ((1, 1, 1), (-1, 1, 1), (1, -1, -1), (-1, -1, -1)):
        Q = P * np.array([1, sy, sz])
        d = P[:, None, :] - Q[None, :, :]
        r3 = (d**2).sum(2)**1.5
        same = r3 < 1e-9
        r3[same] = 1
        k = (d * N[:, None, :]).sum(2) / r3 / (4 * np.pi) * A[keep][None, :]
        k[same] = 0
        M += sign * k
    # Self term: a wall source gives -1/2 just inside, plus the share of its own curved patch
    h, w = dx[0], 2 * np.pi * R / nc
    M[np.diag_indices(len(keep))] += -0.5 + 2 * h * np.arcsinh(w / h) / (8 * np.pi * R)
    rhs = -(wing(P) * N).sum(1)
    s = np.linalg.solve(M, rhs)

    def upwash_deg_per_CL(q_pts):
        q_pts = np.atleast_2d(np.asarray(q_pts, float))
        w = np.zeros(len(q_pts))
        for sy, sz, sign in ((1, 1, 1), (-1, 1, 1), (1, -1, -1), (-1, -1, -1)):
            Q = P * np.array([1, sy, sz])
            d = q_pts[:, None, :] - Q[None, :, :]
            w += sign * ((d[:, :, 2] / (d**2).sum(2)**1.5) * (s * A[keep])[None, :]).sum(1) / (4 * np.pi)
        return np.degrees(w * S / cls)
    return upwash_deg_per_CL


if __name__ == "__main__":
    for grid in ((32, 100), (48, 150), (64, 200)):
        f = solve(nc=grid[0], na=grid[1])
        line = f([[x, 0, 0] for x in (0, 2.5, 5, 12.8, 14.1, 60, 90)])
        print(grid, "centre-line upwash, deg per CL, at x = 0, 2.5, 5, 12.8, 14.1, 60, 90 in:", np.round(line, 4))
    f = solve(nc=64, na=200)
    yw = np.linspace(0, 14.9, 40)
    cw = 6.667 - 3.334 * yw / 15
    gw = np.sqrt(1 - (yw / 15)**2)
    yt = np.linspace(0, 5.5, 30)
    ct = np.sqrt(1 - (yt / 5.51)**2)
    wing = (f(np.c_[0 * yw, yw, 0 * yw]) * gw).sum() / gw.sum()
    print("theory, 0.125 S/C:", round(np.degrees(.125 * S / C), 4))
    print("lift-weighted upwash at the wing quarter chord:", round(wing, 4))
    for z in (0.0, 1.1, 3.0):
        for x in (12.8, 14.1):
            tail = (f(np.c_[0 * yt + x, yt, 0 * yt + z]) * ct).sum() / ct.sum()
            print(f"tail at x = {x}, z = {z}: {tail:.4f}, extra over the wing {tail - wing:.4f}, extra over the published 0.380 {tail - .380:.4f}")
    k = (f([[2.5, 0, 0]]) - f([[0, 0, 0]]))[0]
    print("extra at the wing three-quarter chord (2.5 in aft):", round(k, 4))
    g = solve(nc=64, na=200, loading="uniform", span=30 * .85)
    print("uniform loading on 0.85 span: wing centre, tail 12.8:", np.round(g([[0, 0, 0], [12.8, 0, 0]]), 4))
