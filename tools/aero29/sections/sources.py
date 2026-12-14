"""Parse the UIUC MH45 observations without losing their run order."""

from dataclasses import dataclass
import re

import numpy as np

from ..baseline.freeze import STUDY, sha256


SOURCES = STUDY / "sections" / "sources"
LSAT = "https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf"
SOURCE_HASHES = {
    "MH45.LFT": "5aae274f7ac10a3bb174270ebc2f76ec3a862e3c46a5d30cd613438558c367b3",
    "MH45.DRG": "37dda91233cfd15acca342bcf9ecf2957b4a7c3d59dff263ca177100fc2a744f",
    "mh45-as-built.dat": "288b6bfe500406ec4ed81fae4b438e0f40abc30fc4861cee38ca2ab8b1e7a738",
    "mh45-nominal.dat": "38ce3aae09afa6478de9584cba1a7124e3031e324f2f521630c11795580c1612",
}
GEOMETRIES = {"as-built": "mh45-as-built.dat", "nominal": "mh45-nominal.dat"}
REYNOLDS_RANGE = {"lift": (61400, 304900), "drag": (60900, 306500)}


@dataclass(frozen=True)
class Block:
    kind: str
    reynolds: int
    source_run: str
    readings: np.ndarray

    @property
    def key(self):
        return f"{self.kind}-{self.reynolds}"

    def branches(self):
        if self.kind == "drag":
            return {"ascending": np.arange(len(self.readings))}
        turn = int(np.argmax(self.readings[:, 0]))
        return {"ascending": np.arange(turn + 1), "descending": np.arange(turn + 1, len(self.readings))}


def parse_blocks(text, kind):
    if not all(header in text for header in ("Airfoil: MH45", "Builder: C. Fox", "Comment: clean")):
        raise ValueError("Expected the clean C. Fox MH45 data")
    declared = int(re.search(r"Number of Reynolds #'s:\s*(\d+)", text)[1])
    sections = re.split(r"Average Reynolds #:\s*(\d+)\s*", text)[1:]
    if len(sections) != 2 * declared:
        raise ValueError("Wrong number of Reynolds blocks")
    blocks = []
    width = {"lift": 3, "drag": 7}[kind]
    for re_value, body in zip(sections[::2], sections[1::2], strict=True):
        lines = body.splitlines()
        count_line = lines.index("Number of angles of attack:")
        count = int(lines[count_line + 1])
        first_point = count_line + 3
        values = np.array([list(map(float, row.split())) for row in lines[first_point:first_point + count]])
        match = re.fullmatch(r"Tabulated from data in file (\S+) & reduced using program Q01.00L",
                             lines[first_point + count])
        if values.shape != (count, width) or not match or not np.isfinite(values).all():
            raise ValueError(f"Invalid {kind} block at Re {re_value}")
        if kind == "drag" and not np.allclose(values[:, 2], values[:, 3:].mean(axis=1), atol=.0001, rtol=0):
            raise ValueError("Published mean drag disagrees with the wake samples")
        blocks.append(Block(kind, int(re_value), match[1], values))
    return blocks


def load_sources():
    for name, expected in SOURCE_HASHES.items():
        if sha256(SOURCES / name) != expected:
            raise ValueError(f"P01 source checksum differs for {name}")
    return [block for name, kind in (("MH45.LFT", "lift"), ("MH45.DRG", "drag"))
            for block in parse_blocks((SOURCES / name).read_text(encoding="ascii"), kind)]


def source_metadata():
    return {
        "accessed_toronto": "2026-12-13",
        "sources": {
            "MH45.LFT": "https://m-selig.ae.illinois.edu/pd/pub/lsat/vol1/MH45.LFT",
            "MH45.DRG": "https://m-selig.ae.illinois.edu/pd/pub/lsat/vol1/MH45.DRG",
            "mh45-as-built.dat": LSAT + "#page=287",
            "mh45-nominal.dat": "https://m-selig.ae.illinois.edu/ads/coord/mh45.dat",
        },
        "file_sha256": SOURCE_HASHES,
        "chapter_and_coordinates_pdf_sha256": "da6e1b71723a20c66ef6450011e42f3af26fc99147203daf2b2233ce14089de8",
        "as_built_extraction": "86 x/c, y/c pairs, 5 decimals, Appendix A first two columns of printed p. 264. "
                               "PDF text pairs arranged in contour order and cross-checked against the rendered page.",
        "tunnel": {
            "surface": "C. Fox, smooth, clean",
            "turbulence_intensity_upper_bound_fraction": .001,
            "corrections": "Published corrected coefficients and angles. Standard solid blockage, wake blockage "
                           "and streamline curvature. Lift-only wake blockage used assumed Cd 0.04.",
            "lift_column_cm": "Computed constant −0.006 for the alpha correction. No measured pitch moment.",
            "freestream_velocity_uncertainty_max_fraction": .005,
            "angle_uncertainty_deg": .08,
            "lift_uncertainty_fraction": .015,
            "drag_instrument_and_repeatability_upper_bound_fractions": [.01, .015],
            "drag_span_sampling_uncertainty_fraction": {"indicative_100k": .03, "indicative_200k_and_above": .015},
            "drag_span_sampling_scope": "Facility estimates from E374 mid-polar. At 60k, large variations prevent "
                                        "a reliable general accuracy number. P01 preserves the four recorded wakes.",
        },
    }
