"""Neutral bare-wing Vortex Step Method geometry and NeuralFoil tables."""

from hashlib import sha256

import aerosandbox as asb
import numpy as np
from scipy.interpolate import RegularGridInterpolator

from .atmosphere import Atmosphere
from .mvp_flight import GRAVITY
from .wingbuilder import study_to_geometry

HALF_PANELS = 32
POLAR_HALF_INTERVALS = 12
ANGLE_DEG = np.arange(-440, 641) / 20
ANGLE_RAD = np.deg2rad(ANGLE_DEG)
REYNOLDS = np.geomspace(35000, 550000, 13)
POLAR_COLUMNS = ("CL", "CD", "CM", "analysis_confidence")


def _stations(stops, count):
    lengths = np.diff(stops)
    if not len(lengths) or len(lengths) > count or not np.all(lengths > 0.):
        raise ValueError("VSM station allocation cannot preserve all required geometry boundaries")
    ideal = lengths / sum(lengths) * count
    allocations = np.maximum(1, np.rint(ideal).astype(int))
    while sum(allocations) < count:
        allocations[np.argmax(ideal - allocations)] += 1
    while sum(allocations) > count:
        index = np.argmax(np.where(allocations > 1, allocations - ideal, -np.inf))
        allocations[index] -= 1
    return np.concatenate([*[np.linspace(lo, hi, n + 1)[:-1]
                             for lo, hi, n in zip(stops[:-1], stops[1:], allocations, strict=True)], stops[-1:]])


def _coordinates(wing, export):
    if export is None:
        leading, trailing = (np.array([wing._compute_xyz_of_WingXSec(i, x_nondim=x, z_nondim=0)
                                       for i in range(len(wing.xsecs))]) for x in (0, 1))
        return leading, trailing, [s.airfoil.coordinates for s in wing.xsecs], leading[[0, -1], 1]
    sections = [s for _, s in export.main_rows]
    leading = np.array([study_to_geometry(s.le_mm) for s in sections])
    trailing = leading + np.array([study_to_geometry(s.chord_axis) * s.chord_mm for s in sections])
    offset = np.asarray(wing.xsecs[0].xyz_le) - leading[0]
    leading += offset
    trailing += offset
    ends = [0, export.centre_index, len(sections) - 1]
    active = [s.hinge_fraction is not None for s in sections]
    ends.extend(i for i in range(1, len(active)) if active[i] != active[i - 1])
    return leading, trailing, [s.profile for s in sections], np.unique(leading[ends, 1])


class BareWing:
    def __init__(self, prepared, speed_ms):
        airplane = prepared.vsm_airplane
        wing, = airplane.wings
        leading, trailing, profiles, stops = _coordinates(wing, prepared.vsm_geometry)
        self.origin_y = float(leading[0, 1])
        self.y = leading[:, 1] - self.origin_y
        if not wing.symmetric or self.y[0] != 0 or np.any(np.diff(self.y) <= 0):
            raise ValueError("VSM requires a symmetric, single-valued bare wing")
        self.profiles = list(map(np.asarray, profiles))
        self.polar_y = _stations(stops - self.origin_y, POLAR_HALF_INTERVALS)
        mesh = _stations(stops - self.origin_y, HALF_PANELS)
        def full_span(points):
            half = np.column_stack([np.interp(mesh, self.y, points[:, col]) for col in range(3)])
            mirrored = half[1:].copy()
            mirrored[:, 1] = 2 * self.origin_y - mirrored[:, 1]
            return np.concatenate((half[::-1], mirrored))
        self.leading, self.trailing = full_span(leading), full_span(trailing)
        self.area = float(airplane.s_ref)
        self.chord = float(airplane.c_ref)
        self.span = float(2 * self.y[-1])
        provenance = prepared.geometry["condition"]
        atmosphere = Atmosphere.from_provenance(provenance)
        self.rho, self.mu = atmosphere.rho, atmosphere.mu
        self.reference = tuple(prepared.geometry["mass"]["cg_xyz_m"])
        self.speed = speed_ms
        self.q = .5 * self.rho * speed_ms**2
        self.weight = prepared.geometry["mass"]["mass_kg"] * GRAVITY
        self.condition = dict(phase="low-speed diagnostic", speed_ms=speed_ms, fins=False, elevon_deg=0.,
                              thrust_n=0., day=provenance["day"], mass_level=provenance["mass_level"],
                              workbook_case=provenance["workbook_case"], **atmosphere.provenance(),
                              freestream_mach=float(speed_ms / atmosphere.asb().speed_of_sound()),
                              mass_kg=prepared.geometry["mass"]["mass_kg"], weight_n=self.weight,
                              moment_reference_xyz_m=self.reference, area_m2=self.area,
                              chord_m=self.chord, mesh_span_m=self.span, q_pa=self.q,
                              axis="exported wing datum; geometry x aft, y right, z up")

    def profile(self, station):
        hi = min(np.searchsorted(self.y, station, side="right"), len(self.y) - 1)
        lo = hi - 1
        a, b = self.profiles[lo], self.profiles[hi]
        if station == self.y[lo] or np.array_equal(a, b):
            return a
        if station == self.y[hi]:
            return b
        f = (station - self.y[lo]) / (self.y[hi] - self.y[lo])
        if a.shape == b.shape:
            return (1 - f) * a + f * b
        return asb.Airfoil(coordinates=a).blend_with_another_airfoil(
            asb.Airfoil(coordinates=b), blend_fraction=float(f)).coordinates


def neuralfoil(profile, re, alpha):
    data = asb.Airfoil("VSM neutral section", coordinates=profile).get_aero_from_neuralfoil(
        alpha=alpha, Re=re, mach=0., model_size="large", n_crit=9., xtr_upper=1., xtr_lower=1.,
        control_surfaces=(),
    )
    return np.column_stack([data[key] for key in POLAR_COLUMNS])


class PolarTable:
    def __init__(self, wing, check_cutoff):
        self.y = wing.polar_y
        re, alpha = np.meshgrid(REYNOLDS, ANGLE_DEG, indexing="ij")
        tables = {}
        station_digests = []
        for station in self.y:
            check_cutoff()
            contour = wing.profile(station)
            digest = sha256(np.asarray(contour, dtype="<f8").tobytes()).hexdigest()
            if digest not in tables:
                values = neuralfoil(contour, re.ravel(), alpha.ravel())
                if not np.isfinite(values).all():
                    raise ArithmeticError("Nonfinite NeuralFoil table")
                tables[digest] = values.reshape(*re.shape, len(POLAR_COLUMNS))
            station_digests.append(digest)
        self.calls = len(tables)
        self.samples = int(re.size * self.calls)
        self.metadata = dict(model="NeuralFoil large through AeroSandbox, incompressible", n_crit=9.,
                             xtr_upper=1., xtr_lower=1., confidence_floor=.5,
                             reynolds_grid=REYNOLDS.tolist(), alpha_grid_deg=ANGLE_DEG.tolist(),
                             representative_stations_m=self.y.tolist(), contour_sha256=station_digests,
                             coefficient_columns=POLAR_COLUMNS)
        self.interpolation = RegularGridInterpolator(
            (self.y, np.log(REYNOLDS), ANGLE_RAD), np.asarray([tables[digest] for digest in station_digests]),
        )

    def __call__(self, y, re, alpha):
        y, re, alpha = np.broadcast_arrays(y, re, alpha)
        return self.interpolation(np.stack([y, np.log(re), alpha], axis=-1))
