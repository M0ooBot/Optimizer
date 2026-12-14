"""Opt-in C1 geometry preparation trial for the section stall polar finish."""

from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version

import aerosandbox as asb
import aerosandbox.numpy as asb_np
import numpy as np

from . import aero
from .atmosphere import STANDARD_ATMOSPHERE


_VERIFIED_VERSIONS = ("4.2.10", "0.3.3")
_NORMALIZATION_ARGS = (("return_dict", True),)
_FIT_ARGS = (
    ("n_weights_per_side", 8), ("N1", 0.5), ("N2", 1.0),
    ("normalize_coordinates", False), ("use_leading_edge_modification", True),
)
_CONTROL_FIELDS = {"name", "symmetric", "deflection", "hinge_point", "trailing_edge", "analysis_specific_options"}


@dataclass(frozen=True)
class _PreparedFoil:
    delta_alpha: float
    x_translation: float
    y_translation: float
    scale: float
    lower_weights: tuple
    upper_weights: tuple
    leading_edge_weight: float
    te_thickness: float
    n1: float
    n2: float

    @classmethod
    def from_airfoil(cls, foil):
        normalized = foil.normalize(**dict(_NORMALIZATION_ARGS))
        fitted = normalized["airfoil"].to_kulfan_airfoil(**dict(_FIT_ARGS))
        return cls(
            normalized["rotation_angle"], normalized["x_translation"], normalized["y_translation"],
            normalized["scale_factor"], tuple(fitted.lower_weights), tuple(fitted.upper_weights),
            fitted.leading_edge_weight, fitted.TE_thickness, fitted.N1, fitted.N2,
        )

    def evaluate(self, name, *, alpha, Re, **options):
        fitted = asb.KulfanAirfoil(
            name=name, lower_weights=np.array(self.lower_weights), upper_weights=np.array(self.upper_weights),
            leading_edge_weight=self.leading_edge_weight, TE_thickness=self.te_thickness, N1=self.n1, N2=self.n2,
        )
        # Apply the pinned Airfoil convention for the original quarter-chord.
        dx = -self.x_translation + 0.25 * (1 / self.scale * asb_np.cosd(self.delta_alpha)) - 0.25
        dy = -self.y_translation + 0.25 * (1 / self.scale * asb_np.sind(-self.delta_alpha))
        result = fitted.get_aero_from_neuralfoil(alpha=alpha + self.delta_alpha, Re=Re / self.scale, **options)
        result["CM"] = result["CM"] + (-result["CL"] * dx + result["CD"] * dy)
        return result


class _PreparationCache:
    def __init__(self):
        try:
            neuralfoil_version = version("neuralfoil")
        except PackageNotFoundError:
            neuralfoil_version = None
        self.versions = (asb.__version__, neuralfoil_version)
        self.prepared = {}
        self.hits = 0
        self.stock_calls = 0

    def evaluate(self, foil, *, alpha, Re, control_surfaces=None, **options):
        if self.versions != _VERIFIED_VERSIONS or not _ordinary_airfoil(foil, control_surfaces):
            self.stock_calls += 1
            return foil.get_aero_from_neuralfoil(alpha=alpha, Re=Re, control_surfaces=control_surfaces, **options)

        coordinates = foil.coordinates
        key = (type(foil), foil.name, coordinates.shape, coordinates.dtype.str, coordinates.tobytes(),
               _NORMALIZATION_ARGS, _FIT_ARGS, self.versions)
        prepared = self.prepared.get(key)
        if prepared is None:
            prepared = _PreparedFoil.from_airfoil(foil)
            self.prepared[key] = prepared
        else:
            self.hits += 1
        return prepared.evaluate(foil.name, alpha=alpha, Re=Re, control_surfaces=control_surfaces, **options)


def _ordinary_airfoil(foil, control_surfaces):
    return (
        type(foil) is asb.Airfoil and vars(foil).keys() == {"name", "coordinates"}
        and type(foil.name) is str and type(foil.coordinates) is np.ndarray
        and foil.coordinates.dtype.type in (np.float32, np.float64)
        and (control_surfaces is None or (type(control_surfaces) is list and all(
            type(surface) is asb.ControlSurface and vars(surface).keys() == _CONTROL_FIELDS
            and not surface.analysis_specific_options
            for surface in control_surfaces
        )))
    )


def probe_stall_airfoil_preparation(
    airplane, weight_n, *, atmosphere=STANDARD_ATMOSPHERE, section_factor=aero.MVP_SECTION_FACTOR,
    spanwise_resolution=None, control_deflections=None,
):
    """Return a stock-format stall result and preparation counts for one explicit trial."""
    loading = aero._prepare_stall_loading(
        airplane, weight_n, atmosphere, section_factor, spanwise_resolution, control_deflections,
    )
    cache = _PreparationCache()
    result = aero._stall_from_loading(loading, evaluate=cache.evaluate)
    return result, {"preparations": len(cache.prepared), "hits": cache.hits, "stock_calls": cache.stock_calls}
