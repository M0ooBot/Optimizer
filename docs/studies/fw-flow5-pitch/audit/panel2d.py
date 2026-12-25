"""Incompressible inviscid flow about one contour, and thin-airfoil theory for its camber line.

solve(): linear-strength vortex panels with a stream-function boundary condition (Drela, XFOIL, 1989),
including the source and vortex panel across a blunt trailing edge. Coordinates run from the upper
trailing edge round the nose to the lower one, chord 1 along x. Moments are about x = 0.25, nose up.

    .venv/bin/python docs/studies/fw-flow5-pitch/audit/panel2d.py     # validation
"""
import numpy as np


def _log_integrals(a, b, z):
    """Integrals over s in [0, L] of ln r and s ln r, with a = x, b = x - L in panel axes."""
    ra, rb = a * a + z * z, b * b + z * z
    la, lb = .5 * np.log(np.where(ra > 0, ra, 1)), .5 * np.log(np.where(rb > 0, rb, 1))
    with np.errstate(divide="ignore", invalid="ignore"):
        angle = np.where(np.abs(z) > 1e-14, np.arctan(a / z) - np.arctan(b / z), 0)
    first = a * la - b * lb - (a - b) + z * angle
    return first, a * first - ((.5 * ra * la - a * a / 4) - (.5 * rb * lb - b * b / 4))


def solve(contour):
    """Surface speed at the nodes for 0 and 90 deg incidence, as columns."""
    p = np.asarray(contour, float)
    n = len(p)
    d = np.diff(p, axis=0)
    length = np.linalg.norm(d, axis=1)
    t = d / length[:, None]
    rel = p[:, None] - p[None, :-1]
    along = np.einsum("ijk,jk->ij", rel, t)
    off = rel[..., 1] * t[:, 0] - rel[..., 0] * t[:, 1]
    # The vortex sheet and its nodes are exact on the panel, so clear rounding noise there.
    off[np.abs(off) < 1e-13] = 0
    i0, i1 = _log_integrals(along, along - length, off)
    m = np.zeros((n + 1, n + 1))
    m[:n, :n - 1] += (i0 - i1 / length) / (2 * np.pi)
    m[:n, 1:n] += (i1 / length) / (2 * np.pi)
    m[:n, n] = -1
    gap = p[0] - p[-1]
    width = np.linalg.norm(gap)
    rhs = np.zeros((n + 1, 2))
    rhs[:n] = np.column_stack([-p[:, 1], p[:, 0]])
    m[n, [0, n - 1]] = 1                                    # Kutta condition
    if width > 1e-9:
        out = t[-1] - t[0]
        out /= np.linalg.norm(out)                          # trailing-edge bisector, downstream
        g = gap / width
        cross, dot = abs(out[0] * g[1] - out[1] * g[0]), out @ g
        s, w = np.polynomial.legendre.leggauss(16)
        psi_source, psi_vortex = np.zeros(n), np.zeros(n)
        for sk, wk in zip(.5 * (s + 1), .5 * w * width):
            r = p - (p[-1] + sk * gap)
            # Angle from the upstream bisector, so the branch cut trails downstream.
            angle = np.arctan2(-out[0] * r[:, 1] + out[1] * r[:, 0], -(r @ out))
            psi_source += wk * angle / (2 * np.pi)
            psi_vortex += wk * np.log(np.linalg.norm(r, axis=1)) / (2 * np.pi)
        column = .5 * cross * psi_source - .5 * dot * psi_vortex
        m[:n, 0] += column
        m[:n, n - 1] -= column
    else:                                                   # coincident points: extrapolate instead
        m[n - 1] = 0
        m[n - 1, [0, 1, 2]] = 1, -2, 1
        m[n - 1, [n - 3, n - 2, n - 1]] = -1, 2, -1
        rhs[n - 1] = 0
    return np.linalg.solve(m, rhs)[:n]


def forces(contour, speed, alpha):
    """Lift and quarter-chord moment coefficients from surface pressure, alpha in radians."""
    q = speed @ [np.cos(alpha), np.sin(alpha)]
    p, d = np.asarray(contour, float), np.diff(contour, axis=0)
    q0, q1 = q[:-1], q[1:]
    mean = 1 - (q0 * q0 + q0 * q1 + q1 * q1) / 3            # exact for linear speed on a panel
    first = .5 - (q0 * q0 / 12 + q0 * q1 / 6 + q1 * q1 / 4)
    # The contour runs counter-clockwise, so the outward normal times ds is (dy, -dx).
    fx, fy = -mean * d[:, 1], mean * d[:, 0]
    arm_x = (p[:-1, 0] - .25) * mean + d[:, 0] * first
    arm_y = p[:-1, 1] * mean + d[:, 1] * first
    cm = (arm_x * -d[:, 0] + arm_y * -d[:, 1]).sum()
    return fy.sum() * np.cos(alpha) - fx.sum() * np.sin(alpha), cm


def section(contour):
    speed = solve(contour)
    lift = lambda a: forces(contour, speed, a)[0]
    lo, hi = np.radians([-12., 12.])
    for _ in range(60):
        mid = .5 * (lo + hi)
        lo, hi = (mid, hi) if lift(mid) < 0 else (lo, mid)
    a0 = .5 * (lo + hi)
    a1 = a0 + np.radians(4)
    cl, cm = forces(contour, speed, a1)
    cm0 = forces(contour, speed, a0)[1]
    return dict(zero_lift_deg=np.degrees(a0), cm0=cm0, lift_slope=cl / (a1 - a0), dcm_dcl=(cm - cm0) / cl)


def thin(slope, n=4000):
    """Zero-lift incidence and Cm of a camber line from its slope dz/dx, a function of x."""
    theta = (np.arange(n) + .5) * np.pi / n
    s = slope(.5 * (1 - np.cos(theta)))
    a0 = np.mean(s * (1 - np.cos(theta)))
    cm0 = -np.pi / 2 * np.mean(s * (np.cos(theta) - np.cos(2 * theta)))
    return dict(zero_lift_deg=np.degrees(a0), cm0=cm0, lift_slope=2 * np.pi, dcm_dcl=0.)


def karman_trefftz(n, centre, tail_deg, blunt=0.):
    """Contour and exact speeds of a Karman-Trefftz section, scaled to unit chord."""
    k = 2 - tail_deg / 180
    radius = abs(1 - centre)
    beta = np.arcsin(centre.imag / radius)
    zeta = centre + radius * np.exp(1j * (-beta + np.linspace(0, 2 * np.pi, n)))
    inner = (zeta - 1) / (zeta + 1)
    # Follow the branch continuously from the trailing edge round the contour.
    ratio = np.abs(inner) ** k * np.exp(1j * k * np.unwrap(np.angle(inner)))
    ratio[[0, -1]] = 0
    z = k * (1 + ratio) / (1 - ratio)
    left = z.real.min()
    chord = z.real.max() - left
    return np.column_stack([(z.real - left) / chord, z.imag / chord]), dict(
        k=k, radius=radius, beta=beta, centre=centre, left=left, chord=chord)


def exact(info, alpha, n=200000):
    """Lift from the exact circulation, moment by integrating the exact pressure."""
    k, r, b, c = (info[x] for x in ("k", "radius", "beta", "centre"))
    phi = -b + (np.arange(n) + .5) * 2 * np.pi / n
    zeta = c + r * np.exp(1j * phi)
    w = np.exp(-1j * alpha) - np.exp(1j * alpha) * r * r / (zeta - c) ** 2 \
        + 2j * r * np.sin(alpha + b) / (zeta - c)
    inner = (zeta - 1) / (zeta + 1)
    ratio = np.abs(inner) ** k * np.exp(1j * k * np.unwrap(np.angle(inner)))
    dz = 4 * k * k * ratio / ((1 - ratio) ** 2 * (zeta ** 2 - 1))
    z = ((k * (1 + ratio) / (1 - ratio)) - info["left"]) / info["chord"] - .25
    step = dz * 1j * (zeta - c) * 2 * np.pi / n / info["chord"]
    cm = -((1 - np.abs(w / dz) ** 2) * (np.conj(z) * step).real).sum()
    return 8 * np.pi * r * np.sin(alpha + b) / info["chord"], cm


def low_order(contour):
    """Section values from uniform source and doublet panels, the element flow5's TRIUNIFORM uses.

    Speeds come from doublet differences between panel centres. This is a two-dimensional stand-in for
    judging a chordwise mesh, not a copy of flow5's three-dimensional scheme.
    """
    p = np.asarray(contour, float)
    d = np.diff(p, axis=0)
    length = np.linalg.norm(d, axis=1)
    t = d / length[:, None]
    normal = np.column_stack([t[:, 1], -t[:, 0]])           # outward
    mid = .5 * (p[1:] + p[:-1])
    n = len(d)
    rel = mid[:, None] - p[None, :-1]
    a = np.einsum("ijk,jk->ij", rel, t)
    z = np.einsum("ijk,jk->ij", rel, normal)
    np.fill_diagonal(z, -1e-300)                            # just inside the body
    b = a - length
    turn = np.arctan2(z, b) - np.arctan2(z, a)
    doublet = -turn / (2 * np.pi)
    np.fill_diagonal(doublet, .5)
    source = (a * np.log(np.hypot(a, z)) - b * np.log(np.hypot(b, z)) + z * turn - length) / (2 * np.pi)
    tail = .5 * (p[0] + p[-1])
    away = mid - tail
    wake = np.arctan2(away[:, 1], away[:, 0])
    wake = np.where(wake < 0, wake + 2 * np.pi, wake) - np.pi
    results = []
    for wind in np.eye(2):
        sigma = -normal @ wind
        m = doublet.copy()
        # Kutta: the wake carries the doublet difference of the two trailing-edge panels.
        m[:, 0] += wake / (2 * np.pi)
        m[:, -1] -= wake / (2 * np.pi)
        mu = np.linalg.solve(m, -source @ sigma)
        s = np.r_[0, np.cumsum(length)]
        s = .5 * (s[1:] + s[:-1])
        results.append(np.gradient(mu, s, edge_order=2) * -1 + t @ wind)
    speed = np.column_stack(results)

    def load(alpha):
        cp = 1 - (speed @ [np.cos(alpha), np.sin(alpha)]) ** 2
        f = np.column_stack([-cp * d[:, 1], cp * d[:, 0]])
        return f.sum(0) @ [-np.sin(alpha), np.cos(alpha)], -(cp * ((mid[:, 0] - .25) * d[:, 0] + mid[:, 1] * d[:, 1])).sum()

    lo, hi = np.radians([-12., 12.])
    for _ in range(60):
        half = .5 * (lo + hi)
        lo, hi = (half, hi) if load(half)[0] < 0 else (lo, half)
    cl, cm = load(lo + np.radians(4))
    cm0 = load(lo)[1]
    return dict(zero_lift_deg=np.degrees(lo), cm0=cm0, lift_slope=cl / np.radians(4), dcm_dcl=(cm - cm0) / cl)


if __name__ == "__main__":
    print("Karman-Trefftz, tail angle 8 deg, about 12% thick, cambered")
    for n in (121, 241, 481):
        contour, info = karman_trefftz(n, -.09 + .05j, 8.)
        speed = solve(contour)
        for a in (0., 4.):
            mine, true = forces(contour, speed, np.radians(a)), exact(info, np.radians(a))
            print(f"  {n:4d} points alpha {a:g}: CL {mine[0]:.5f} exact {true[0]:.5f}   Cm {mine[1]:+.5f} exact {true[1]:+.5f}")
    thickness = np.ptp(contour[:, 1])
    print(f"  overall height {thickness:.4f}, exact zero-lift incidence {-np.degrees(info['beta']):.5f}, "
          f"computed {section(contour)['zero_lift_deg']:.5f}")
    print("  uniform panels:", {n: {k: round(float(v), 5) for k, v in low_order(karman_trefftz(n, -.09 + .05j, 8.)[0]).items()}
                                for n in (17, 41, 161, 481)})
    print("  vortex panels: ", {k: round(float(v), 5) for k, v in section(contour).items()})
    parabola = thin(lambda x: 4 * .02 * (1 - 2 * x))
    print(f"Thin theory, 2% parabola: {parabola['zero_lift_deg']:.5f} (exact {-np.degrees(.04):.5f}), "
          f"{parabola['cm0']:.6f} (exact {-np.pi * .02:.6f})")
