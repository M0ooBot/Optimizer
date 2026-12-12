"""Verify the shared inputs and bytes of a light search and full finalist export."""

from .mvp_candidate import FW_STEP_ROLES, content_hash, local_bytes, read_candidate
from .mvp_fw_evidence import _source_mismatch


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
