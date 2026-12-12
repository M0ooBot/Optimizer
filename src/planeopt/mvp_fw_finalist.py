"""Tie a full finalist export to the light revision that was searched."""

import json

from .mvp_candidate import FW_STEP_ROLES, content_hash, local_bytes, read_candidate
from .mvp_fw_evidence import _source_mismatch

# The literal light_revision that declares a full export without a light search.
NO_LIGHT_REVISION = "none"
# Manifest fields that a light and a full export of one WingBuilder source have in common.
_LINEAGE = ("source_revision", "definition_sha256", "sections_sha256")
# A reply repeats the names of unverified light revisions, so only this many are listed beside their count.
_LISTED_REVISIONS = 10


def light_manifests(geometry):
    """Return the bytes of every light flying-wing manifest in a geometry folder, by revision."""
    found = {}
    for folder in sorted(path for path in geometry.iterdir() if path.is_dir()):
        if folder.resolve().parent != geometry.resolve() or not (folder / "candidate.json").is_file():
            continue
        data = local_bytes(folder, "candidate.json")
        try:
            manifest = json.loads(data)
        except ValueError:
            continue  # Evaluating that revision reports its broken manifest.
        if isinstance(manifest, dict) and manifest.get("export_mode") == "light":
            found[folder.name] = data
    return found


def _listed(names):
    more = len(names) - _LISTED_REVISIONS
    return ", ".join(names[:_LISTED_REVISIONS]) + (f" and {more} more" if more > 0 else "")


def finalist_match(geometry, full, light_revision, *, workbook_sha256, catalog_sha256):
    """State which light revision a full export finalises, or that nobody verified it.

    A named light revision must match, or this raises. Without one, light
    revisions in the geometry folder leave the match unverified, which keeps the
    candidate ineligible. `NO_LIGHT_REVISION` declares that the export was never
    searched light. Light revisions from the same source contradict that.
    """
    if light_revision not in (None, NO_LIGHT_REVISION):
        report = verify_finalist(geometry / light_revision, geometry / full.revision,
                                 workbook_sha256=workbook_sha256, catalog_sha256=catalog_sha256)
        return dict(status="verified", reason=f"Same definition, sections, controls and Converter files as light "
                                              f"revision {light_revision!r}", **report)
    searched = {name: json.loads(data) for name, data in light_manifests(geometry).items()}
    related = [name for name, manifest in searched.items()
               if any(key in full.manifest and manifest.get(key) == full.manifest[key] for key in _LINEAGE)]
    if light_revision == NO_LIGHT_REVISION:
        if related:
            raise ValueError(f"{full.revision!r} shares its source, definition or sections with light revision "
                             f"{_listed(related)}. Name the one it finalises as light_revision")
        return dict(status="no light revision", reason="Declared as a full export without a light search")
    if searched:
        names = related or list(searched)
        return dict(status="not verified", light_revisions=names[:_LISTED_REVISIONS], light_revision_count=len(names),
                    reason=f"Finalist match not verified. Evaluate again with light_revision set to the light revision "
                           f"this export finalises ({_listed(names)}), or to "
                           f"{NO_LIGHT_REVISION!r} if it was never searched light")
    return dict(status="no light revision", reason="Full export. The design has no light revision to match")


def verify_finalist(light_folder, full_folder, *, workbook_sha256, catalog_sha256):
    light = read_candidate(light_folder)
    full = read_candidate(full_folder)
    if light is None or light.export_mode != "light":
        raise ValueError("The search revision must be a light flying-wing export")
    if full is None or full.manifest["tail_type"] != "none" or full.export_mode != "full":
        raise ValueError("The finalist revision must be a full flying-wing export")
    if not light.light_inputs_match(workbook_sha256, catalog_sha256):
        raise ValueError("The light revision was exported with a different workbook or catalog")
    if (not FW_STEP_ROLES <= full.manifest.get("step_sha256", {}).keys()
            or not isinstance(full.spar, dict) or not isinstance(full.envelope, dict)):
        raise ValueError("The full revision is missing required CAD artifacts")
    for source in (full.spar, full.envelope):
        mismatch = _source_mismatch(full, source, workbook_sha256)
        if mismatch:
            raise ValueError(mismatch)
    if full.envelope.get("catalog_sha256") != catalog_sha256:
        raise ValueError("The full revision was exported with a different catalog")

    before, after = light.manifest, full.manifest
    for key in ("schema_version", "source_revision", "datum_offset_xyz_m", "wing_key", "centre_section", "elevons",
                "study", "converter_files_sha256"):
        if before.get(key) != after.get(key):
            raise ValueError(f"Light and full revisions disagree on {key}")
    for key in ("sections_key", "joint_plane_right"):
        if before["tip_fin"][key] != after["tip_fin"][key]:
            raise ValueError(f"Light and full revisions disagree on tip_fin.{key}")
    if before["tip_fin"]["cap"]["id"] != after["tip_fin"]["cap"]["id"]:
        raise ValueError("Light and full revisions disagree on the fin cap identity")
    for key in ("spar_stock_ids", "spar_linear_mass_kg_m", "stations_xyz_m"):
        if before["mass_geometry"].get(key) != after["mass_geometry"].get(key):
            raise ValueError(f"Light and full revisions disagree on mass_geometry.{key}")

    files = ("definition.json", "sections.json", *sorted(before["converter_files_sha256"]))
    shared = {}
    for name in files:
        if light.hashes[name] != full.hashes[name]:
            raise ValueError(f"Light and full revisions have different bytes for {name}")
        shared[name] = light.hashes[name]
    # Older full manifests leave the separate controls file unlisted. Exact
    # equality to the bound light file authenticates its bytes as well.
    try:
        full_controls = local_bytes(full_folder, "controls.json")
    except FileNotFoundError as error:
        raise ValueError("The full revision is missing controls.json") from error
    if content_hash(full_controls) != light.hashes["controls.json"]:
        raise ValueError("Light and full revisions have different bytes for controls.json")
    shared["controls.json"] = light.hashes["controls.json"]
    return dict(light_revision=light.revision, full_revision=full.revision, source_revision=before["source_revision"],
                workbook_sha256=workbook_sha256, catalog_sha256=catalog_sha256, shared_artifact_hashes=shared,
                wingbuilder_commits={"light": before["wingbuilder_commit"], "full": after["wingbuilder_commit"]})
