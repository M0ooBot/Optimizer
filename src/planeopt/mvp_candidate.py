"""Read a revision of sampled WingBuilder geometry into the aircraft datum."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from .mvp_fw_geometry import FlyingWingGeometry, flying_wing_models, read_flying_wing_geometry

import aerosandbox as asb
import numpy as np

from .reference import wing_reference
from .wingbuilder import Section, build_wing


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def local_bytes(folder, name):
    path = folder / name
    if (Path(name).name != name or PureWindowsPath(name).name != name
            or ":" in name or path.resolve().parent != folder.resolve()):
        raise ValueError(f"Input lies outside the revision: {name}")
    return path.read_bytes()


FW_STEP_ROLES = frozenset({
    "airframe", "centre_section", "outer_panel_left", "outer_panel_right",
    "tip_fin_left", "tip_fin_right", "elevon_left", "elevon_right",
})
_CONVERTER_FILE = re.compile(r"outer_panel_(left|right)([._-][a-z0-9_.-]+)?\.(sldcrv|airfoils\.json)")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_LIGHT_INPUTS = ("workbook_sha256", "catalog_sha256")
_LIGHT_BINDINGS = (*_LIGHT_INPUTS, "analysis_sha256", "controls_sha256")
_CAD_BINDINGS = frozenset({"step_sha256", "spar_sha256", "envelope_sha256", "checks_sha256"})
PENDING_FULL_CAD_EXPORT = "Pending full CAD export"


def _fw_file_hashes(manifest):
    hashes = {"definition.json": manifest.get("definition_sha256")}
    if "export_mode" in manifest:
        if manifest["export_mode"] != "light":
            raise ValueError("Unsupported flying-wing export mode")
        if _CAD_BINDINGS.intersection(manifest):
            raise ValueError("Light flying-wing candidate advertises full CAD artifacts")
        for key in _LIGHT_BINDINGS:
            value = manifest.get(key)
            if not isinstance(value, str) or not _SHA256.fullmatch(value):
                raise ValueError(f"Invalid light flying-wing {key}")
        hashes["analysis.json"] = manifest.get("analysis_sha256")
        hashes["controls.json"] = manifest.get("controls_sha256")
    elif any(key in manifest for key in _LIGHT_BINDINGS):
        raise ValueError("Light flying-wing bindings need export_mode 'light'")
    steps = manifest.get("step_sha256", {})
    if not isinstance(steps, dict) or not steps.keys() <= FW_STEP_ROLES | {"wing"}:
        raise ValueError("Invalid flying-wing STEP roles")
    hashes.update({f"{role}.step": digest for role, digest in steps.items()})
    converter = manifest.get("converter_files_sha256", {})
    if (not isinstance(converter, dict) or not all(_CONVERTER_FILE.fullmatch(name) for name in converter)
            or ("converter_files_sha256" in manifest and not converter)):
        raise ValueError("Invalid flying-wing Converter filenames")
    if manifest.get("export_mode") == "light":
        for side in ("left", "right"):
            prefix = f"outer_panel_{side}"
            if f"{prefix}.airfoils.json" not in converter or not any(
                    name.startswith(prefix) and name.endswith(".sldcrv") for name in converter):
                raise ValueError(f"Light candidate is missing the {side} Converter files")
    hashes.update(converter)
    if "spar_sha256" in manifest:
        hashes["spar.json"] = manifest["spar_sha256"]
    if "envelope_sha256" in manifest:
        hashes["envelope-result.json"] = manifest["envelope_sha256"]
    if "checks_sha256" in manifest:
        hashes["checks.json"] = manifest["checks_sha256"]
    return hashes


def candidate_input_names(manifest):
    """Names required by the manifest, including artifacts reached by reference."""
    files = {"candidate.json", "sections.json"}
    if manifest.get("tail_type") == "none":
        hashed = _fw_file_hashes(manifest)
        files.update(hashed)
        if "spar.json" in hashed:
            files.add("spar-result.json")
    else:
        files.update(f"{role}.step" for role in ("wing", "tail")
                     if manifest.get("step_sha256", {}).get(role) is not None)
    return files


def _bound_bytes(folder, name, expected, hashes):
    if not isinstance(expected, str) or not _SHA256.fullmatch(expected):
        raise ValueError(f"Invalid checksum for {name}")
    try:
        data = local_bytes(folder, name)
    except FileNotFoundError as error:
        raise ValueError(f"Candidate advertises missing artifact {name}") from error
    if content_hash(data) != expected:
        raise ValueError(f"Candidate artifact checksum mismatch: {name}")
    hashes[name] = expected
    return data


@dataclass
class Candidate:
    revision: str
    manifest: dict
    hashes: dict[str, str]
    airplane: asb.Airplane
    spar: dict | None
    fidelity: dict
    bare_airplane: asb.Airplane | None = None
    fw_geometry: FlyingWingGeometry | None = None
    envelope: dict | None = None
    folder: Path | None = None
    light_analysis: dict | None = None

    @property
    def export_mode(self):
        return self.manifest.get("export_mode", "full")

    def light_inputs_match(self, workbook_sha256, catalog_sha256):
        return self.light_analysis is not None and (
            workbook_sha256, catalog_sha256
        ) == tuple(self.manifest[key] for key in _LIGHT_INPUTS)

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
    if m.get("schema_version") != 1:
        raise ValueError(f"Candidate {folder.name!r} has schema version {m.get('schema_version')!r}; expected 1")
    if m.get("revision") != folder.name:
        raise ValueError(f"The candidate folder's name must match its manifest's revision. Folder {folder.name!r} "
                         f"holds revision {m.get('revision')!r}")
    section_bytes = local_bytes(folder, "sections.json")
    digest = content_hash(section_bytes)
    if m.get("sections_sha256") != digest:
        raise ValueError("Candidate sections checksum mismatch")
    sections = json.loads(section_bytes)
    if m.get("tail_type") not in ("conventional", "v_tail", "none") or not m.get("source_revision"):
        raise ValueError("Candidate needs a source revision and supported tail type")
    if "export_mode" in m and m["tail_type"] != "none":
        raise ValueError("Light export is supported only for flying-wing candidates")
    offset = np.asarray(m["datum_offset_xyz_m"], dtype=float)
    if offset.shape != (3,) or not np.isfinite(offset).all() or abs(offset[1]) > 1e-9:
        raise ValueError("Expected a finite centreline aircraft datum translation")
    wings = []
    hashes = {"candidate.json": content_hash(manifest_bytes), "sections.json": digest}
    if m["tail_type"] == "none":
        return _read_flying_wing(folder, m, sections, offset, hashes)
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
                    from .mvp_runtime import active_runtime
                    runtime = active_runtime()
                    if runtime is not None:
                        workers = min(workers, runtime.cpu_limit)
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


def _read_flying_wing(folder, manifest, sections, offset, hashes):
    if ("tail_key" in manifest or not isinstance(manifest.get("source_revision"), str)
            or not isinstance(manifest.get("wingbuilder_commit"), str)
            or not re.fullmatch(r"[0-9a-f]{40}", manifest["wingbuilder_commit"])):
        raise ValueError("Flying-wing revision needs a WingBuilder commit and no tail key")
    mass = manifest.get("mass_geometry")
    if (not isinstance(mass, dict) or any(not isinstance(mass.get(field), dict)
            or set(mass[field]) != {"wing_spar"} for field in
            ("spar_lengths_m", "spar_stock_ids", "spar_linear_mass_kg_m"))):
        raise ValueError("Flying-wing spar mass geometry must describe wing_spar only")
    evidence = {}
    light = manifest.get("export_mode") == "light"
    for name, expected in _fw_file_hashes(manifest).items():
        data = _bound_bytes(folder, name, expected, hashes)
        if (name in ("analysis.json", "spar.json", "envelope-result.json", "checks.json")
                or light and name in ("definition.json", "controls.json")):
            evidence[name] = json.loads(data)
    spar = None
    reference = evidence.get("spar.json")
    if "spar.json" in evidence:
        if not isinstance(reference, dict):
            raise ValueError("Invalid flying-wing spar reference")
        spar = json.loads(_bound_bytes(folder, "spar-result.json", reference.get("artifact_sha256"), hashes))
        # The reference itself belongs to the chain of custody for the original result.
        for field in ("sections_sha256", "source_revision"):
            if reference.get(field) != manifest[field]:
                raise ValueError("Spar reference belongs to a different candidate revision")
    geometry = read_flying_wing_geometry(manifest, sections, _sections)
    analysis = evidence.get("analysis.json")
    if light:
        from .mvp_fw_evidence import validate_light_analysis

        if not isinstance(analysis, dict) or analysis.get("producer") != "WingBuilder":
            raise ValueError("Light analysis does not identify the WingBuilder producer")
        for key in (*_LIGHT_INPUTS, "sections_sha256", "definition_sha256", "source_revision",
                    "wingbuilder_commit", "datum_offset_xyz_m"):
            if analysis.get(key) != manifest[key]:
                raise ValueError(f"Light analysis disagrees with the candidate {key}")
        definition, controls = evidence["definition.json"], evidence["controls.json"]
        if (not isinstance(definition, dict) or not isinstance(controls, dict)
                or controls.keys() != manifest["elevons"].keys() or definition.get("realized_controls") != controls):
            raise ValueError("Light controls disagree with the exported definition")
        validate_light_analysis(analysis, manifest, geometry, definition)
    full, bare = flying_wing_models(folder.name, geometry, offset)
    fidelity = {}
    for name, rows in (("wing", geometry.main_rows), ("fin", geometry.fin_rows)):
        guide = [station for station, _ in rows]
        fidelity[name] = dict(
            stations=len(rows), max_guide_interval_mm=float(max(np.diff(guide))),
            status="cannot assess", reason="Bundle contains no bound WingBuilder loft-to-law measurement",
        )
        if light:
            fidelity[name].update(status="open", reason=PENDING_FULL_CAD_EXPORT)
    if "checks.json" in evidence:
        checks = evidence["checks.json"]
        report = checks.get("cad") if isinstance(checks, dict) else None
        if not isinstance(report, dict):
            raise ValueError("Bound WingBuilder export has no CAD report")
        for key, label in (("centre_skin_fidelity", "centre"), ("skin_fidelity", "outer wing and open fin")):
            measurement = report.get(key)
            if not isinstance(measurement, dict):
                raise ValueError(f"Missing bound WingBuilder loft-to-law measurement for {label}")
            maximum, limit = measurement.get("maximum_sample_error_mm"), measurement.get("limit_mm")
            count = measurement.get("sampled_stations")
            if not (type(maximum) in (float, int) and type(limit) in (float, int)
                    and 0 <= maximum <= limit <= 0.012 and limit > 0 and type(count) is int and count > 0):
                raise ValueError(f"Invalid bound WingBuilder loft-to-law measurement for {label}")
        for surface, keys in (("wing", ("centre_skin_fidelity", "skin_fidelity")), ("fin", ("skin_fidelity",))):
            upstream = {key: report[key] for key in keys}
            maximum = max(row["maximum_sample_error_mm"] for row in upstream.values())
            fidelity[surface].update(status="measured at export", measurements=upstream,
                                     reason=f"WingBuilder loft to law, {maximum:.6g} mm maximum "
                                            "across the reported surfaces (0.012 mm gate)")
    return Candidate(folder.name, manifest, hashes, full, spar, fidelity, bare, geometry,
                     evidence.get("envelope-result.json"), folder, light_analysis=analysis)


def spar_verdict(candidate, workbook_sha256=None, *, catalog_sha256=None, include_detail=False):
    """Read every verdict from the original candidate-specific WingBuilder result."""
    if candidate is not None and candidate.export_mode == "light":
        detail = {}
        reason = PENDING_FULL_CAD_EXPORT
        if candidate.light_inputs_match(workbook_sha256, catalog_sha256):
            from .mvp_fw_evidence import SECTION_SPAR_SCREEN_SUMMARIES

            spar = candidate.light_analysis["spar"]
            detail["section_spar_screen"] = spar
            reason += f". {SECTION_SPAR_SCREEN_SUMMARIES[spar['screening']['status']]}"
        result = None, reason
        return (*result, detail) if include_detail else result
    if candidate is None or candidate.spar is None:
        result = None, "WingBuilder straight-spar evidence is missing for this revision"
        return (*result, {}) if include_detail else result
    if candidate.manifest.get("tail_type") == "none":
        from .mvp_fw_evidence import flying_wing_spar_verdict

        result = flying_wing_spar_verdict(candidate, workbook_sha256)
        return result if include_detail else result[:2]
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


def envelope_verdict(candidate, workbook_sha256, catalog_sha256, *, propeller_disc_clearance_min=15,
                     part_gap_min=None, equipment_skin_clearance_min=None, inputs=None, catalog=None):
    from .mvp_fw_evidence import flying_wing_envelope_verdict

    return flying_wing_envelope_verdict(
        candidate, workbook_sha256, catalog_sha256, propeller_disc_clearance_min=propeller_disc_clearance_min,
        part_gap_min=part_gap_min, equipment_skin_clearance_min=equipment_skin_clearance_min,
        inputs=inputs, catalog=catalog,
    )


def print_fit(candidate, *, projected_span_min=1.00, projected_span_max=1.20, build_volume_mm=256):
    from .mvp_fw_print import flying_wing_print_fit

    return flying_wing_print_fit(
        candidate, projected_span_min=projected_span_min, projected_span_max=projected_span_max,
        build_volume_mm=build_volume_mm,
    )
