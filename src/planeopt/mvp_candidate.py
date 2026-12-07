"""Read a revision of sampled WingBuilder geometry into the aircraft datum."""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

import aerosandbox as asb
import numpy as np

from .reference import wing_reference
from .wingbuilder import Section, build_wing


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def local_bytes(folder, name):
    path = folder / name
    if path.resolve().parent != folder.resolve():
        raise ValueError(f"Input lies outside the revision: {name}")
    return path.read_bytes()


@dataclass
class Candidate:
    revision: str
    manifest: dict
    hashes: dict[str, str]
    airplane: asb.Airplane
    spar: dict | None
    fidelity: dict

    def planform(self):
        outlines = []
        for wing in self.airplane.wings:
            le = [np.asarray(s.xyz_le) for s in wing.xsecs]
            te = [np.asarray(wing._compute_xyz_of_WingXSec(i, 1, 0)) for i in range(len(le))]
            right = le + te[::-1] + le[:1]
            for side in (-1, 1):
                outlines.append(dict(surface=f"{wing.name} {'left' if side < 0 else 'right'}",
                                     x_m=[float(p[0]) for p in right],
                                     y_m=[float(side * p[1]) for p in right]))
        return outlines


def _sections(rows):
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("Expected at least two ordered section samples")
    sections = []
    last_station = -math.inf
    for station, raw in rows:
        if not math.isfinite(station) or station <= last_station:
            raise ValueError("Guide stations must be finite and strictly increasing")
        last_station = station
        section = Section(**raw)
        if not math.isfinite(section.chord_mm) or section.chord_mm <= 0:
            raise ValueError("Invalid section chord")
        for vector in (section.le_mm, section.chord_axis, section.up_axis):
            if np.shape(vector) != (3,) or not np.isfinite(vector).all():
                raise ValueError("Section frame must contain finite xyz vectors")
        basis = np.asarray([section.chord_axis, section.up_axis])
        if not np.allclose(basis @ basis.T, np.eye(2), atol=1e-5):
            raise ValueError("Section directions must be orthonormal")
        profile = np.asarray(section.profile)
        if profile.ndim != 2 or profile.shape[1] != 2 or len(profile) < 5 or not np.isfinite(profile).all():
            raise ValueError("Expected finite airfoil contour coordinates")
        sections.append(section)
    return sections


def has_candidate(folder: Path) -> bool:
    """Reserve the literal pending name for evaluations before a geometry export."""
    if folder.name == "pending":
        if (folder / "candidate.json").exists():
            raise ValueError("The revision name 'pending' is reserved")
        return False
    if not folder.is_dir():
        raise ValueError(f"Unknown candidate revision {folder.name!r}")
    if not (folder / "candidate.json").is_file():
        raise ValueError(f"Candidate revision {folder.name!r} is missing candidate.json")
    return True


def read_candidate(folder: Path) -> Candidate | None:
    if not has_candidate(folder):
        return None
    manifest_bytes = local_bytes(folder, "candidate.json")
    m = json.loads(manifest_bytes)
    if m.get("schema_version") != 1 or m.get("revision") != folder.name:
        raise ValueError("Candidate schema or revision mismatch")
    section_bytes = local_bytes(folder, "sections.json")
    digest = content_hash(section_bytes)
    if m.get("sections_sha256") != digest:
        raise ValueError("Candidate sections checksum mismatch")
    sections = json.loads(section_bytes)
    if m.get("tail_type") not in ("conventional", "v_tail") or not m.get("source_revision"):
        raise ValueError("Candidate needs a source revision and supported tail type")
    offset = np.asarray(m["datum_offset_xyz_m"], dtype=float)
    if offset.shape != (3,) or not np.isfinite(offset).all() or abs(offset[1]) > 1e-9:
        raise ValueError("Expected a finite centreline aircraft datum translation")
    wings = []
    hashes = {"candidate.json": content_hash(manifest_bytes), "sections.json": digest}
    fidelity = {}
    for name, key, control in (("wing", m["wing_key"], "aileron"),
                               ("tail", m["tail_key"], "ruddervator" if m["tail_type"] == "v_tail" else "elevator")):
        rows = sections[key]
        sampled = _sections(rows)
        guide_mm = [row[0] for row in rows]
        wing = build_wing(name, sampled, control_name=control,
                          symmetric_control=name == "tail")
        fidelity[name] = {
            "stations": len(rows), "max_guide_interval_mm": float(max(np.diff(guide_mm))),
            "status": "cannot assess", "reason": "Source STEP skin unavailable",
        }
        digest_step = m.get("step_sha256", {}).get(name)
        if digest_step is not None:
            from tempfile import TemporaryDirectory
            from .mvp_loft import mesh_discrepancy

            step_name = f"{name}.step"
            step = local_bytes(folder, step_name)
            if content_hash(step) != digest_step:
                raise ValueError(f"{name} STEP checksum mismatch")
            hashes[step_name] = digest_step
            try:
                # Query the hashed bytes, before translating to the aircraft datum.
                with TemporaryDirectory() as tmp:
                    path = Path(tmp) / step_name
                    path.write_bytes(step)
                    workers = min(4, os.cpu_count() or 1) if len(sampled) >= 40 else 1
                    measurement = mesh_discrepancy(wing, sampled, guide_mm, path, 21, 2, workers)
                fidelity[name].update(measurement, status="measured", chord_points_per_side=21,
                                      intervals_per_station_pair=2)
                del fidelity[name]["reason"]
            except ImportError:
                fidelity[name]["reason"] = "STEP measurement requires the cad extra"
        for xsec in wing.xsecs:
            xsec.xyz_le = np.asarray(xsec.xyz_le) + offset
        wings.append(wing)
    plane = asb.Airplane(name=folder.name, wings=wings, **wing_reference(wings[0]))
    spar = None
    if (folder / "spar.json").is_file():
        evidence = local_bytes(folder, "spar.json")
        hashes["spar.json"] = content_hash(evidence)
        reference = json.loads(evidence)
        if reference.get("sections_sha256") != digest or reference.get("source_revision") != m["source_revision"]:
            raise ValueError("Spar evidence belongs to a different candidate revision")
        if reference.get("artifact_sha256"):
            artifact = local_bytes(folder, "spar-result.json")
            original_hash = content_hash(artifact)
            if original_hash != reference["artifact_sha256"]:
                raise ValueError("Original spar result checksum mismatch")
            hashes["spar-result.json"] = original_hash
            spar = json.loads(artifact)
            if (spar.get("sections_sha256") != digest or
                    spar.get("source_revision") != m["source_revision"]):
                raise ValueError("Original spar result belongs to a different candidate revision")
    return Candidate(folder.name, m, hashes, plane, spar, fidelity)


def spar_verdict(candidate):
    """Read every verdict from the original candidate-specific WingBuilder result."""
    if candidate is None or candidate.spar is None:
        return None, "WingBuilder straight-spar evidence is missing for this revision"
    source = candidate.spar
    if source.get("producer") != "WingBuilder":
        return None, "Source artifact does not identify the WingBuilder checker"
    names = ("straight", "through_all_joints", "tip_engagement", "wall_clearance", "print_height")
    checks = source.get("checks", {})
    for key in names:
        if checks.get(key) is False:
            return False, f"WingBuilder spar check failed: {key}"
    if not all(checks.get(key) is True for key in names):
        return None, "WingBuilder spar checks are incomplete"
    geometry = candidate.manifest.get("mass_geometry", {})
    # Both structural spars are installed components in the trial workbook.
    locations = ("wing_spar", "tail_spar")
    for key in locations:
        item = source.get("spars", {}).get(key, {})
        length = geometry.get("spar_lengths_m", {}).get(key)
        stock = geometry.get("spar_stock_ids", {}).get(key)
        if (not stock or stock != item.get("stock") or not isinstance(length, (int, float))
                or isinstance(length, bool) or not math.isfinite(length) or length <= 0
                or length != item.get("installed_length_m")
                or key not in geometry.get("spar_linear_mass_kg_m", {})):
            return None, f"Checked {key} stock or installed length does not match the mass model"
    return True, "WingBuilder straight-spar checks passed for the installed tube stocks and lengths"
