"""Common attached-demand polars with trusted-stencil and peak checks."""

from dataclasses import dataclass

import aerosandbox as asb
import numpy as np

ALPHAS = np.linspace(-22., 32., 217)
FINE = np.linspace(-.25, .25, 11)
RE_FACTORS = np.array([.72, .84, .96, 1.08, 1.20, 1.36, 1.50])
CONFIDENCE = .50
PEAK_TIE = 1e-8
BATCH = 4096
ZERO_ANGLE = int(np.searchsorted(ALPHAS, 0.))


@dataclass
class Fits:
    """Neutral original-frame inputs and one normalized fit per distinct strip."""

    upper_weights: np.ndarray
    lower_weights: np.ndarray
    leading_edge_weight: np.ndarray
    TE_thickness: np.ndarray
    thickness: np.ndarray
    rotation: np.ndarray
    scale: np.ndarray
    coordinates: np.ndarray
    stations: np.ndarray

    def evaluate(self, index, alpha, re):
        index, alpha, re = (np.ravel(item) for item in np.broadcast_arrays(index, alpha, re))
        shape = len(index), 2
        output = np.full(shape, np.nan)
        valid = np.flatnonzero(np.isfinite(alpha) & np.isfinite(re) & (re > 0.))
        for start in range(0, len(valid), BATCH):
            selected = valid[start:start+BATCH]
            ids = index[selected]
            foil = asb.KulfanAirfoil(
                upper_weights=self.upper_weights[ids].T, lower_weights=self.lower_weights[ids].T,
                leading_edge_weight=self.leading_edge_weight[ids], TE_thickness=self.TE_thickness[ids],
            )
            # The AeroSandbox polar accepts vectorized Kulfan weights. Its
            # geometric thickness helper expects a single foil, so supply the
            # same per-foil thickness values from the scalar fitted objects.
            foil.max_thickness = lambda: self.thickness[ids]
            native = foil.get_aero_from_neuralfoil(
                alpha[selected]+self.rotation[ids], re[selected]/self.scale[ids],
                mach=0., n_crit=9., xtr_upper=1., xtr_lower=1., model_size="large",
            )
            output[selected, 0] = native["CL"]
            output[selected, 1] = native["analysis_confidence"]
        return output

    def index(self, y):
        # Keep side-dependent Re and angle while sharing the mirrored contour fit.
        station = np.abs(y)
        hi = np.minimum(np.searchsorted(self.stations, station), len(self.stations)-1)
        lo = np.maximum(hi-1, 0)
        ids = np.where(abs(self.stations[lo]-station) < abs(self.stations[hi]-station), lo, hi)
        if not np.allclose(self.stations[ids], station, atol=1e-7, rtol=0.):
            raise ValueError("Strip stations differ from the mirrored fit lattice")
        return ids


def prepare_fits(wing, y):
    sections = wing.xsecs
    y_export = np.array([item.xyz_le[1] for item in sections])
    points = np.array([item.airfoil.coordinates for item in sections])
    stations = np.sort(y[y > 0.])
    if not len(stations) or len(stations)*2 != len(y) or not np.allclose(
        np.sort(np.abs(y[y < 0.])), stations, atol=1e-7, rtol=0.,
    ):
        raise ValueError("The attached case requires a neutral mirrored bare-wing strip lattice")
    if stations[0] < y_export[0] or stations[-1] > y_export[-1]:
        raise ValueError("A strip falls outside the exported section support")
    flat = points.reshape(len(sections), -1)
    coords = np.column_stack([np.interp(stations, y_export, column) for column in flat.T])
    coords = coords.reshape(len(stations), *points.shape[1:])
    descriptors = []
    for profile in coords:
        original = asb.Airfoil("matched export", coordinates=profile)
        transform = original.normalize(return_dict=True)
        fit = transform["airfoil"].to_kulfan_airfoil(n_weights_per_side=8, normalize_coordinates=False)
        descriptors.append((fit.upper_weights, fit.lower_weights, fit.leading_edge_weight,
                            fit.TE_thickness, fit.max_thickness(), transform["rotation_angle"],
                            transform["scale_factor"]))
    values = [np.array(value) for value in zip(*descriptors, strict=True)]
    return Fits(*values, coords, stations)


class SectionGrid:
    """A's per-strip log-Re table or B's exact streamwise section grid."""

    def __init__(self, fits, reference_re, *, interpolate_re):
        self.fits = fits
        self.interpolate_re = interpolate_re
        self.reference_re = np.array(reference_re)
        if not np.isfinite(self.reference_re).all() or np.any(self.reference_re <= 0.):
            raise ValueError("A strip lacks positive reference Reynolds number")
        self.factors = RE_FACTORS if interpolate_re else np.array([1.])
        self.log_factors = np.log(self.factors)
        n = len(reference_re)
        shape = n, len(self.factors), len(ALPHAS)
        values = self.fits.evaluate(np.arange(n)[:, None, None], ALPHAS[None, None, :],
                                    self.reference_re[:, None, None]*self.factors[None, :, None])
        self.values = values.reshape(*shape, 2)

    def at_re(self, ids, re):
        valid = np.isfinite(re) & (re > 0.)
        if not self.interpolate_re:
            covered = valid & np.isclose(re, self.reference_re[ids], atol=1e-6, rtol=1e-10)
            data = self.values[ids, 0].copy()
        else:
            ratio = np.log(np.where(valid, re, self.reference_re[ids])/self.reference_re[ids])
            low, high = self.log_factors[[0, -1]]
            covered = valid & (ratio >= low-1e-12) & (ratio <= high+1e-12)
            query = np.clip(ratio, low, high)
            raw_hi = np.searchsorted(self.log_factors, query, side="left")
            hi = np.minimum(raw_hi, len(self.log_factors)-1)
            lo = np.maximum(hi-1, 0)
            exact = np.abs(self.log_factors[hi]-query) <= 1e-12
            lo = np.where(exact, hi, lo)
            width = self.log_factors[hi]-self.log_factors[lo]
            blend = np.divide(query-self.log_factors[lo], width,
                              out=np.zeros_like(query), where=width != 0.)
            a, b = self.values[ids, lo], self.values[ids, hi]
            data = np.empty_like(a)
            data[:, :, 0] = a[:, :, 0]*(1.-blend[:, None])+b[:, :, 0]*blend[:, None]
            # A low-confidence flanking knot cannot be hidden by interpolation.
            data[:, :, 1] = np.minimum(a[:, :, 1], b[:, :, 1])
        data[~covered] = np.nan
        return data, covered


def sampled_peak(alpha, points):
    lift, confidence = points.T
    valid = np.isfinite(lift)
    if not valid.any():
        return None, "missing_polar"
    i = int(np.argmax(np.where(valid, lift, -np.inf)))
    if lift[i] <= 0.:
        return i, "nonpositive_peak"
    if np.count_nonzero(valid & (np.abs(lift-lift[i]) <= PEAK_TIE)) != 1:
        return i, "ambiguous_peak"
    if not 0 < i < len(alpha)-1:
        return i, "endpoint_peak"
    if not valid[i-1:i+2].all():
        return i, "missing_peak_flank"
    if (not np.isfinite(confidence[i-1:i+2]).all()) or np.min(confidence[i-1:i+2]) < CONFIDENCE:
        return i, "peak_or_flank_confidence"
    if lift[i] <= max(lift[i-1], lift[i+1]):
        return i, "unbounded_peak"
    return i, "ok"


def positive_branch_path(alpha, confidence, peak_index):
    if peak_index <= ZERO_ANGLE:
        return "peak_outside_positive_branch"
    if not ALPHAS[0] <= alpha <= ALPHAS[-1]:
        return "angle_outside_grid"
    j = int(np.searchsorted(ALPHAS, alpha))
    lo, hi = min(j-1, ZERO_ANGLE), max(j, peak_index)
    stencil = confidence[max(0, lo):hi+1]
    if not np.isfinite(stencil).all():
        return "missing_confidence_on_branch"
    if np.min(stencil) < CONFIDENCE:
        return "low_confidence_on_branch"
    return "ok"


def assess(grid, y, reynolds, angles):
    ids = grid.fits.index(y)
    oflow = np.asarray(angles)
    values, covered = grid.at_re(ids, reynolds)
    coarse = [sampled_peak(ALPHAS, polar) for polar in values]
    interior = np.array([i for i, (_, status) in enumerate(coarse) if status == "ok"], dtype=int)
    coarse_a = np.array([ALPHAS[coarse[i][0]] for i in interior])
    refined_alpha = coarse_a[:, None]+FINE[None, :]
    refined = grid.fits.evaluate(ids[interior, None], refined_alpha, reynolds[interior, None]).reshape(
        len(interior), len(FINE), 2)
    query = grid.fits.evaluate(ids[:, None], oflow[:, None]+[-.25, 0., .25], reynolds[:, None]).reshape(len(y), 3, 2)
    records = []
    for i, (imax, status) in enumerate(coarse):
        output = dict(peak_supported=False, operating_polar_supported=False, peak_reason=status,
                      reynolds_table_covered=bool(covered[i]), cl_peak=None, alpha_peak_deg=None,
                      peak_confidence=None, operating_confidence=None)
        if not covered[i]:
            output["peak_reason"] = "re_outside_grid"
        if imax is not None:
            cl, conf = values[i, imax]
            output.update(sampled_cl_peak=float(cl), sampled_alpha_peak_deg=float(ALPHAS[imax]),
                          sampled_peak_confidence=float(conf) if np.isfinite(conf) else None)
        if np.isfinite(query[i, 1]).all():
            output.update(operating_confidence=float(query[i, 1, 1]), polar_cl_at_operating_angle=float(query[i, 1, 0]))
        records.append(output)
    for i, alpha_points, points in zip(interior, refined_alpha, refined, strict=True):
        output = records[i]
        loc, status = sampled_peak(alpha_points, points)
        output["peak_reason"] = "refined_"+status if status != "ok" else "ok"
        if status != "ok":
            continue
        output.update(peak_supported=True, cl_peak=float(points[loc, 0]), alpha_peak_deg=float(alpha_points[loc]),
                      peak_confidence=float(points[loc, 1]),
                      peak_bracket_deg=[float(alpha_points[loc-1]), float(alpha_points[loc+1])])
    for i, output in enumerate(records):
        imax, _ = coarse[i]
        trial = query[i]
        alpha = oflow[i]
        status = "peak_unresolved"
        if not np.isfinite(trial).all() or not np.isfinite(alpha):
            status = "operating_angle_missing"
        elif not ALPHAS[0]+.25 <= alpha <= ALPHAS[-1]-.25:
            status = "operating_angle_outside_grid"
        elif np.min(trial[:, 1]) < CONFIDENCE:
            status = "operating_confidence"
        elif not np.all(np.diff(trial[:, 0]) > 0.):
            status = "operating_angle_not_on_rising_polar"
        elif output["peak_supported"]:
            status = positive_branch_path(alpha, values[i, :, 1], imax)
            if status == "ok" and alpha >= output["alpha_peak_deg"]:
                status = "operating_angle_at_or_after_peak"
        output.update(operating_reason=status, operating_polar_supported=status == "ok")
    return records
