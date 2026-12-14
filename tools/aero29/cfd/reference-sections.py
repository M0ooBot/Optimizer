"""Generate the measured Ananda FX 63-137 AR 4 nominal wing geometry."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator


SCALED_CHORD_MM = 76.2
ASPECT_RATIO = 4


def profile_on_cosine_grid(coordinates):
    leading_edge = np.argmin(coordinates[:, 0])
    upper = coordinates[leading_edge::-1]
    lower = coordinates[leading_edge:]
    fraction = (1 - np.cos(np.linspace(0, np.pi, 241))) / 2
    surfaces = []
    for source in (upper, lower):
        # Appendix A has slightly different x at the upper and lower TE.
        x = fraction * source[-1, 0]
        y = PchipInterpolator(source[:, 0], source[:, 1])(x)
        surfaces.append(np.column_stack((x, y)))
    profile = np.concatenate([surfaces[0][::-1], surfaces[1][1:]])
    # Put (nominal) quarter chord at the CFD datum while keeping the paper's axes.
    return profile.tolist()


def sections(coordinates, chord_mm):
    profile = profile_on_cosine_grid(coordinates)
    half_span_mm = ASPECT_RATIO * chord_mm / 2
    return {
        "wing": [
            [
                float(span_mm),
                {
                    "le_mm": [-span_mm, 0., chord_mm / 4],
                    "chord_mm": chord_mm,
                    "chord_axis": [0., 0., -1.],
                    "up_axis": [0., 1., 0.],
                    "profile": profile,
                },
            ]
            for span_mm in np.linspace(0., half_span_mm, 25)
        ]
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("coordinates", type=Path)
    parser.add_argument("sections", type=Path)
    parser.add_argument("--chord-mm", type=float, default=SCALED_CHORD_MM)
    args = parser.parse_args()
    if not args.chord_mm > 0:
        raise ValueError("Chord must be positive")
    coordinates = np.loadtxt(args.coordinates, delimiter=",", skiprows=1)
    with args.sections.open("x") as out:
        json.dump(sections(coordinates, args.chord_mm), out, allow_nan=False, separators=(",", ":"))
        out.write("\n")


if __name__ == "__main__":
    main()
