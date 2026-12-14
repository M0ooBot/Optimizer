"""NeuralFoil-backed section tables shared by the VSM and MachUpX experiments."""

import numpy as np
from scipy.interpolate import RegularGridInterpolator

from common import ALPHA_POLAR, polar, span_nodes

RE_GRID = np.geomspace(35_000, 550_000, 13)
A_GRID = np.deg2rad(ALPHA_POLAR)
COL = ("CL", "CD", "CM", "analysis_confidence")


class PolarTable:
    def __init__(self, geometry, command=0.0, re_grid=RE_GRID):
        self.re_grid = np.asarray(re_grid, dtype=float)
        self.y = span_nodes(geometry, 12) if geometry.control else geometry.le[:, 1]
        sample = geometry.sample(self.y)[2]
        self.command = command
        self.flap = geometry.control is not None and command != 0.0
        self.query_clips = 0
        self.tables = []
        alpha, re = np.meshgrid(ALPHA_POLAR, self.re_grid)
        for flapped in ([False, True] if self.flap else [False]):
            values = []
            for profile in sample:
                data = polar(profile, re.ravel(), alpha.ravel(),
                             flap=command if flapped else 0.0,
                             hinge=np.mean(geometry.hinge) if flapped else 0.64)
                values.append(np.column_stack([data[key] for key in COL]).reshape(alpha.shape + (4,)))
            self.tables.append(RegularGridInterpolator(
                (self.y, np.log(self.re_grid), A_GRID), np.asarray(values), bounds_error=True,
            ))

    def _points(self, y, re, alpha):
        y, re, alpha = np.broadcast_arrays(np.abs(y), re, alpha)
        if not all(np.all(np.isfinite(values)) for values in (y, re, alpha)):
            raise ValueError("Nonfinite polar lookup")
        # Keep iterative trial states finite and record any clipping in that solve.
        outside = (re < self.re_grid[0]) | (re > self.re_grid[-1]) | (alpha < A_GRID[0]) | (alpha > A_GRID[-1])
        self.query_clips += int(np.count_nonzero(outside))
        return np.stack([np.clip(y, self.y[0], self.y[-1]),
                         np.log(np.clip(re, self.re_grid[0], self.re_grid[-1])),
                         np.clip(alpha, A_GRID[0], A_GRID[-1])], axis=-1)

    def values(self, y, re, alpha, flapped=False):
        points = self._points(y, re, alpha)
        values = self.tables[0](points)
        if self.flap and np.any(flapped):
            values = np.where(np.asarray(flapped)[..., None], self.tables[1](points), values)
        return values

    def per_panel(self, y, re, flapped):
        return self.values(y[:, None], re[:, None], A_GRID[None, :], flapped[:, None])

    def mach_airfoil(self, y):
        def make_coefficient(index):
            def get(alpha=0.0, Rey=1e6, trailing_flap_deflection=0.0, **kwargs):
                values = self.values(y, Rey, alpha, np.abs(trailing_flap_deflection) > 1e-8)
                result = values[..., index]
                return result.item() if np.ndim(result) == 0 else result
            return get
        return {"type": "functional", "CL": make_coefficient(0),
                "CD": make_coefficient(1), "Cm": make_coefficient(2)}
