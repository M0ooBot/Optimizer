"""Shared analytic section geometry and the transform to nominal section units."""

from dataclasses import dataclass

import numpy as np

from planeopt.reference import NEURALFOIL_MODEL_SIZE


@dataclass(frozen=True)
class FoilFrame:
    raw: object
    kulfan: object
    scale: float
    rotation: float
    translation: tuple

    @classmethod
    def from_foil(cls, foil):
        transform = foil.normalize(return_dict=True)
        raw = transform["airfoil"]
        kulfan = raw.to_kulfan_airfoil(n_weights_per_side=8, normalize_coordinates=False)
        return cls(raw, kulfan, float(transform["scale_factor"]), float(transform["rotation_angle"]),
                   (float(transform["x_translation"]), float(transform["y_translation"])))

    def angles(self, input_alpha):
        return np.round(input_alpha + self.rotation, 3)

    def reynolds(self, input_re):
        return int(np.rint(input_re / self.scale))

    def to_nominal(self, sample):
        return dict(sample, cl=sample["cl"] / self.scale, cd=sample["cd"] / self.scale)

    def nominal_fit(self):
        angles = -np.radians(self.rotation)
        return self.kulfan.to_airfoil(n_coordinates_per_side=200).rotate(angle=angles).scale(
            scale_x=1. / self.scale, scale_y=1. / self.scale).translate(
            translate_x=-self.translation[0], translate_y=-self.translation[1])

    def fitted_unit_chord(self):
        return self.kulfan.to_airfoil(n_coordinates_per_side=200)

    def solve_neural(self, angles, nominal_re, mach, ncrit):
        prediction = self.kulfan.get_aero_from_neuralfoil(
            alpha=self.angles(angles), Re=self.reynolds(nominal_re), mach=mach, n_crit=ncrit,
            xtr_upper=1., xtr_lower=1., model_size=NEURALFOIL_MODEL_SIZE,
        )
        records = {}
        for i, a in enumerate(angles):
            cl, cd, confidence = (float(prediction[name][i]) for name in ("CL", "CD", "analysis_confidence"))
            if np.isfinite([cl, cd, confidence]).all() and cd > 0 and confidence >= .5:
                records[a] = self.to_nominal(dict(cl=cl, cd=cd, confidence=confidence))
        return records

