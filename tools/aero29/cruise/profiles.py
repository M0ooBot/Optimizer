"""Map AVL strip lift to exported-section NeuralFoil profile drag."""

import numpy as np

from planeopt.aero import NEURALFOIL_MODEL_SIZE

from ..baseline.w7 import local_inputs


POLAR_ALPHA = np.arange(-14., 16.01, .25)
MH45_DRAG_RE_RANGE = (60_900, 306_500)


def attached_drag(target_cl, alpha, polar):
    """Interpolate on the contiguous increasing-lift branch around zero alpha."""
    cl, cd, confidence = (np.asarray(polar[key]) for key in ("CL", "CD", "analysis_confidence"))
    valid = np.isfinite(cl) & np.isfinite(cd) & np.isfinite(confidence) & (cd > 0)
    increasing = valid[1:] & valid[:-1] & (np.diff(cl) > 0)
    center = np.searchsorted(alpha, 0.)
    start, stop = center, center
    while start > 0 and increasing[start - 1]:
        start -= 1
    while stop < len(alpha) - 1 and increasing[stop]:
        stop += 1
    if start == stop or not cl[start] <= target_cl <= cl[stop]:
        return np.nan, np.nan, np.nan
    branch = slice(start, stop + 1)
    return tuple(float(np.interp(target_cl, cl[branch], row[branch])) for row in (alpha, cd, confidence))


class ProfileModel:
    """Integrate both the main-wing and outboard strip profile terms."""

    def __init__(self, wing, bare_tip, atmosphere):
        self.wing = wing
        self.bare_tip = bare_tip
        self.atmosphere = atmosphere
        self.sound = float(atmosphere.asb().speed_of_sound())
        self._polar_groups = {}

    def evaluate(self, run, convention):
        speed = run.summary["speed_m_s"]
        strips = run.strips
        starboard = strips["y_m"] > 0
        data = {key: value[starboard] for key, value in strips.items()}
        if np.count_nonzero(starboard) * 2 != len(starboard):
            raise ValueError("Cruise polar integration requires two equal mirrored sides")
        for key in ("area_m2", "cl", "cl_norm", "re_streamwise", "re_perp"):
            if not np.allclose(strips[key][starboard], strips[key][~starboard][::-1], rtol=1e-6, atol=1e-7):
                raise ValueError(f"Cannot reuse starboard section polar for asymmetric {key}")
        if convention == "streamwise":
            section_cl = data["cl"]
            reynolds = data["re_streamwise"]
            projected_speed = np.ones(len(section_cl))
        elif convention == "perpendicular":
            section_cl = data["cl_norm"]
            reynolds = data["re_perp"]
            projected_speed = data["v_perp_ratio"]
        else:
            raise ValueError(f"Unrecognized strip convention {convention}")

        pitch = run.summary["pitch_deg"]
        groups_key = (pitch, data["y_m"].tobytes())
        if groups_key not in self._polar_groups:
            self._polar_groups[groups_key] = local_inputs(self.wing, data["y_m"], pitch).groups
        groups = self._polar_groups[groups_key]
        local = np.empty((len(section_cl), 3))
        for foil, controls, indices in groups:
            n_alpha = len(POLAR_ALPHA)
            polar = foil.get_aero_from_neuralfoil(
                alpha=np.tile(POLAR_ALPHA, len(indices)),
                Re=np.repeat(reynolds[indices], n_alpha),
                mach=np.repeat(speed / self.sound * projected_speed[indices], n_alpha),
                control_surfaces=controls,
                model_size=NEURALFOIL_MODEL_SIZE,
            )
            fields = ("CL", "CD", "analysis_confidence")
            for offset, index in enumerate(indices):
                sample = slice(offset * n_alpha, (offset + 1) * n_alpha)
                sectional = {key: np.asarray(polar[key])[sample] for key in fields}
                local[index] = attached_drag(section_cl[index], POLAR_ALPHA, sectional)
        alpha, cd, confidence = local.T
        section_area = data["area_m2"]
        # A_strip = chord_perp * span_length along a straight swept strip.
        # One speed ratio projects its sectional drag force onto the wind axis.
        q = .5 * self.atmosphere.rho * speed**2
        profile = q * section_area * cd * projected_speed**3
        main = data["y_m"] < self.bare_tip
        valid = np.isfinite(profile)
        within_mh45_re = (MH45_DRAG_RE_RANGE[0] <= reynolds) & (reynolds <= MH45_DRAG_RE_RANGE[1])
        statistics = dict(
            profile_N=profile_total(profile),
            main_profile_N=profile_total(profile[main]),
            tip_blend_fin_profile_N=profile_total(profile[~main]),
            partial_supported_profile_N=float(2 * profile[valid].sum()),
            strip_count=len(starboard),
            unsupported_strips=int(2 * np.count_nonzero(~valid)),
            unsupported_area_fraction=float(section_area[~valid].sum() / section_area.sum()),
            mh45_drag_re_outside_area_fraction=float(section_area[~within_mh45_re].sum() / section_area.sum()),
            confidence_below_half_area_fraction=float(section_area[confidence < .5].sum() / section_area.sum()),
            min_confidence=float(confidence[valid].min()) if np.any(valid) else None,
            reynolds_min=float(reynolds.min()), reynolds_max=float(reynolds.max()),
        )
        details = dict(
            y_m=data["y_m"], area_m2=section_area, main=main.astype(int),
            section_alpha_deg=alpha, section_cl=section_cl, section_cd=cd, confidence=confidence,
            reynolds=reynolds, speed_projection=projected_speed, profile_drag_per_strip_N=profile,
        )
        return statistics, details


def profile_total(profile):
    """A missing branch never silently becomes zero drag."""
    return float(2 * profile.sum()) if np.isfinite(profile).all() else None
