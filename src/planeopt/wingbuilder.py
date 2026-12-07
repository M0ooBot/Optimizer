"""Convert sampled WingBuilder half-surfaces to native AeroSandbox geometry.

This spike uses the offline Phase 0 coordinate convention and accepts sampled
sections so the two repositories' identically named packages stay isolated.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import aerosandbox as asb
import numpy as np

from .reference import wing_reference


def study_to_geometry(point_mm: Sequence[float]) -> np.ndarray:
    """Map WingBuilder axes (-X outboard, +Y up, +Z forward) to ASB metres."""
    x, y, z = point_mm
    return np.array([-z, -x, y]) / 1000


@dataclass(frozen=True)
class Section:
    le_mm: Sequence[float]
    chord_mm: float
    chord_axis: Sequence[float]
    up_axis: Sequence[float]
    profile: Sequence[Sequence[float]]
    # The solver applies this hinge to the interval starting at this station.
    # The last station of a control span is a boundary and has no active hinge.
    hinge_fraction: float | None = None

    def skin_mm(self, profile: np.ndarray) -> np.ndarray:
        """Place normalized profile coordinates using the source section frame."""
        return self.chord_mm * (
            np.outer(profile[:, 0], self.chord_axis) + np.outer(profile[:, 1], self.up_axis)
        ) + self.le_mm


def build_wing(
    name: str,
    sections: Sequence[Section],
    *,
    control_name: str,
    symmetric_control: bool,
) -> asb.Wing:
    """Represent a centreline-rooted half-surface as one continuous mirrored wing."""
    if len(sections) < 2:
        raise ValueError("A surface needs at least two stations")
    if sections[0].le_mm[0] != 0:
        raise ValueError("The mirrored surface must start on the centreline")
    xsecs = []
    for section in sections:
        if section.hinge_fraction is not None and not 0 < section.hinge_fraction < 1:
            raise ValueError("Hinge fraction must lie inside the chord")
        xsecs.append(asb.WingXSec(
            xyz_le=study_to_geometry(section.le_mm),
            chord=section.chord_mm / 1000,
            airfoil=asb.Airfoil(name, coordinates=np.asarray(section.profile)),
            control_surfaces=[] if section.hinge_fraction is None else [
                asb.ControlSurface(
                    name=control_name,
                    symmetric=symmetric_control,
                    hinge_point=section.hinge_fraction,
                ),
            ],
        ))
    wing = asb.Wing(name=name, xsecs=xsecs, symmetric=True)

    # AeroSandbox determines the untwisted section plane from neighbouring
    # leading edges. Project the source chord onto that plane to fit twist.
    for index, (section, xsec) in enumerate(zip(sections, xsecs, strict=True)):
        aft, _, up = wing._compute_frame_of_WingXSec(index)
        up = up / np.linalg.norm(up)
        chord_axis = study_to_geometry(section.chord_axis)
        xsec.twist = np.degrees(np.arctan2(-chord_axis @ up, chord_axis @ aft))
    return wing


def build_airplane(
    name: str, wing_sections: Sequence[Section], tail_sections: Sequence[Section],
) -> asb.Airplane:
    """Build the conventional Phase 0 aircraft with aileron and elevator."""
    wing = build_wing("wing", wing_sections, control_name="aileron", symmetric_control=False)
    tail = build_wing("tail", tail_sections, control_name="elevator", symmetric_control=True)
    return asb.Airplane(name=name, wings=[wing, tail], **wing_reference(wing))
