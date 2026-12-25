"""Export the frozen B19 wing to audit/b19-source.npz. Run once from a Study 2 tree.

    git archive a78b47fbd62a3b83396267892227eb41eb526409 | tar x -C "$STUDY2"
    cd "$STUDY2" && PYTHONPATH=src:. python -B .../audit/export_source.py "$EMPTY_DIR"

read_candidate builds the same asb.Wing that fw-flow-b/run.py reaches through load_study.
"""
from pathlib import Path
import sys

import numpy as np

from planeopt.mvp_candidate import read_candidate
from tools.aero29.baseline.freeze import SECTIONS_SHA256, sha256, unpack

bundle = unpack(Path(sys.argv[1]))
assert sha256(bundle / "sections.json") == SECTIONS_SHA256
candidate = read_candidate(bundle)
wing, = candidate.airplane.wings
bare, = candidate.bare_airplane.wings
hinges = candidate.fw_geometry.hinge_fractions
hinges = [*hinges, *[None] * (len(wing.xsecs) - len(hinges))]
np.savez_compressed(
    Path(__file__).with_name("b19-source.npz"),
    le=np.array([s.xyz_le for s in wing.xsecs], float),
    chord=np.array([s.chord for s in wing.xsecs], float),
    twist_deg=np.array([s.twist for s in wing.xsecs], float),
    contour=np.array([s.airfoil.coordinates for s in wing.xsecs], float),
    hinge=np.array([np.nan if h is None else h for h in hinges], float),
    hinge_direction=np.array(candidate.fw_geometry.hinge_direction_asb, float),
    bare_sections=len(bare.xsecs),
    reference=np.array([candidate.airplane.s_ref, candidate.airplane.c_ref, candidate.airplane.b_ref], float),
)
