"""AVL's chordwise lattice for one section, in two dimensions."""
import numpy as np


def lattice(slope, claf, n=12, small=False):
    """AVL's chordwise lattice in two dimensions: cosine spacing and CLAF as in sgutil.f CSPACER.

    small=True treats the slope as a small change, for a linear response.
    """
    step = np.pi / (4 * n + 2)
    first = (4 * np.arange(n) + 1) * step
    vortex = .5 * (1 - np.cos(first + step))
    control = .5 * (1 - np.cos(first + step + 2 * step * claf))
    turned = slope(control) if small else np.arctan(slope(control))
    influence = 1 / (2 * np.pi * (control[:, None] - vortex))
    g = np.linalg.solve(influence, np.column_stack([np.ones(n), -turned]))
    lift, moment = 2 * g.sum(0), -2 * ((vortex - .25)[:, None] * g).sum(0)
    a0 = -lift[1] / lift[0]
    return dict(zero_lift_deg=np.degrees(a0), cm0=moment[1] + a0 * moment[0], lift_slope=lift[0], dcm_dcl=moment[0] / lift[0])
