"""Cross-check the public M7 B06 setup without running exporters or solvers."""

from copy import deepcopy
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[6]))
replay = import_module("docs.studies.fw-integration.m8.edit.replay")
installation = import_module("docs.studies.fw-integration.m8.recovery.variants.installation")

from tools.fw_m8.binding import B06_REV
from tools.fw_m8.mass import compare_mission, reconstruct_model
from tools.fw_m8.physics import require

M7 = "2c30a3386c0da3609745c14ddb6ab31a73325de7:docs/studies/fw-integration/m7/workflow"
CONVERTER = "d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105"
PARAMETERS = "designs/fw1-b/b06.parameters.json"
RUNS = {
    "b06": "fw_routine-d6b177fec7bf4d29ae81308391a91271",
    "b06m7": "fw_routine-97904e23974c4a659b8ec654941d6b83",
}
GEOMETRY_FRAME = "geometry: x aft, y right, z up"
CAD_WARNINGS = {"W9-unresolved", "final_cad_clearance_pending"}
LOCKED_SOURCE_FIELDS = ("workbook", "catalog", "intent")


def load_public():
    arms, _ = replay.load()
    params = json.loads(replay.git_blob(f"{B06_REV}:{PARAMETERS}"))
    rebind = json.loads(replay.git_blob(f"{M7}/rebind-b06.json"))
    audit = replay.git_blob(f"{M7}/b06-reconstruction.json")
    require(rebind["source_commit"] == B06_REV and rebind["native_calls"] == 0
            and rebind["source_geometry_audit_sha256"] == sha256(audit).hexdigest()
            and rebind["source_geometry_audit"] == json.loads(audit), "reconstruction source or digest differs")
    browser = json.loads(replay.git_blob(f"{M7}/b06/ui/readback.json"))
    return arms, params, rebind, browser


def check_editable_definition(parameters, definition, washout):
    """Check all source knobs, allowing only exporter-added profile digests."""
    expected = deepcopy(parameters)
    require(expected["wing"]["washout_deg"] == 2.5, "historical editable washout differs")
    expected["wing"]["washout_deg"] = washout
    actual = {key: value for key, value in deepcopy(definition).items()
              if key not in {"realized_controls", "source_definition_sha256"}}
    profiles = [actual["centre"]["profile"], *actual["wing"]["profiles"]]
    for entry in profiles:
        entry["profile"].pop("sha256")
    require(actual == expected, "editable source inputs differ beyond the prescribed washout")


def check_arm(source, request, result, record, audit):
    revision = source.revision
    args, mission = request["arguments"], result["mission"]
    declaration = args["mission_declaration"]
    require(result["revision"] == args["candidate_revision"] == record["revision"] == declaration["revision"] == revision
            and result["run_id"] == RUNS[revision] and result["parent_run_id"] is None
            and result["status"] == "completed", "wrong saved aircraft or targeted recheck substituted")
    require(result["engine"] == args["engine"] == "fw-successor-routine-v1"
            and result["configuration"]["id"] == args["configuration"] == record["method"] == "stock-direct-v1"
            and result["mission_declaration"] == declaration, "historical request and recorded method differ")
    fingerprint = result.get("plan_fingerprint")
    require(isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-f]{64}", fingerprint),
            "saved plan fingerprint is not a SHA-256 digest")

    model = reconstruct_model(source.geometry, source.workbook, source.catalog)
    source_hashes = dict(model.bindings, intent=sha256(source.members[f"{source.design}/intent.yaml"]).hexdigest())
    input_hashes = {name: sha256(raw).hexdigest() for name, raw in source.geometry.items()}
    input_hashes.update({"workbook.xlsx": source_hashes["workbook"], "catalog": source_hashes["catalog"],
                         "intent.yaml": source_hashes["intent"]})
    declared_hashes = result["input_hashes"]
    bound_hashes = result["bindings"]["input_hashes"]
    for name, digest in input_hashes.items():
        require(declared_hashes.get(name) == digest, f"saved input digest differs for {name}")
        require(bound_hashes.get(name) == digest, f"saved bindings input digest differs for {name}")
    sections = input_hashes["sections.json"]
    require(record["input_sha256"] == mission["source_hashes"] == source_hashes
            and sections == record["sections_sha256"]
            and sections == audit["section_sha256"]["replay" if revision == "b06" else "variant"],
            "rebind source inputs differ")
    geometry = json.loads(source.geometry["sections.json"])
    key = "parent" if revision == "b06" else "variant"
    fin = audit["coupled_fin"]
    require(json.loads(source.geometry["candidate.json"])["tip_fin"] == fin[f"{key}_joint"]
            and len(geometry["fin_right"]) == fin[f"{key}_fin_sections"], "coupled fin export differs")

    mass_check = compare_mission(model, mission)
    endpoints = {row["id"]: row for row in mission["primary"]["placements"]}
    endpoints = [endpoints[mission[name]] for name in ("forward", "aft")]
    require(record["forward_and_aft"] == endpoints and record["reference"] == mission["reference"]
            and record["grid_placement_ids"] == mission["grid"]
            and record["expected_atmosphere"] == mission["primary"]["atmosphere"]
            and record["logical_case_count"] == len(result["mission_result"]["records"]),
            "historical rebind and saved derived properties differ")
    observed = mission["installation"]
    pinned = record["uncut_installation"]
    require(observed["frame"] == mission["reference"]["coordinates"] == GEOMETRY_FRAME,
            "installation is outside the declared geometry frame")
    reference = dict(installation.registered_fields(pinned), reference=record["reference"])
    installation.verify_installation(observed, reference, model)
    require(observed == pinned == result["geometry"]["installation"], "installation copies disagree")
    require({row["id"] for row in result["warnings"] if row.get("requirement") == "W9"} == CAD_WARNINGS,
            "saved W9 warnings differ")
    return mass_check


def check_browser(browser, parent):
    selected = browser["views"]["parent-powered"]
    require((selected["run_id"], selected["parent_run_id"], selected["case_id"])
            == (parent["run_id"], None, "warm-expected.cruise.pack_forward.level"),
            "historical Plane UI selection differs")
    require(browser["installation"] == parent["mission"]["installation"], "Plane UI installation differs")
    assertions = browser["installation_browser_assertions"]
    require(assertions["coordinates_checked_against_saved_values"] is True
            and assertions["heading"] == "Installation · W9 open"
            and assertions["model"] == "uncut" and assertions["cutout_state"] == "unresolved"
            and assertions["required_disc_clearance_mm"] == 15
            and assertions["displayed_interference"] == ["possible_overlap", "separate_at_root_chord"]
            and {row["id"] for row in selected["warning_evidence"] if row.get("criterion") == "W9"} == CAD_WARNINGS,
            "historical Plane UI installation assertions or warnings differ")
    return assertions["station_strings_captured"]


def check_setup(arms, parameters, rebind, browser):
    parent, edit = arms
    audit = rebind["source_geometry_audit"]
    require((audit["parameter"], audit["parent_value"], audit["revised_value"]) == ("wing.washout_deg", 2.5, 3.5)
            and audit["wingbuilder_commit"] == replay.BUILDER and audit["converter_commit"] == CONVERTER
            and audit["section_sha256"]["historical"] == audit["section_sha256"]["replay"],
            "historical reconstruction parameters or exporter pins differ")
    angles, joints = replay.geometry_pair(parent[0], edit[0])
    placement_counts = {}
    for (source, request, result), key, washout in zip(arms, ("parent", "variant"), (2.5, 3.5), strict=True):
        record = rebind[key]
        definition = json.loads(source.geometry["definition.json"])
        require(record["washout_deg"] == definition["wing"]["washout_deg"] == washout, "wrong rebound washout")
        check_editable_definition(parameters, definition, washout)
        placement_counts[source.revision] = check_arm(source, request, result, record, audit)
    a, b = (item[2] for item in arms)
    require({**a["mission_declaration"], "revision": "b06m7"} == b["mission_declaration"]
            and a["configuration"] == b["configuration"]
            and all(a["mission"]["source_hashes"][key] == b["mission"]["source_hashes"][key]
                    for key in LOCKED_SOURCE_FIELDS), "frozen mission, method or installation inputs changed")
    require(a["mission"]["source_hashes"]["candidate_manifest"] != b["mission"]["source_hashes"]["candidate_manifest"]
            and a["input_hashes"]["sections.json"] != b["input_hashes"]["sections.json"]
            and a["plan_fingerprint"] != b["plan_fingerprint"], "edit reuses parent identity")
    return {
        "configuration": a["configuration"]["id"],
        "run_ids": RUNS,
        "installation": a["mission"]["installation"],
        "sampled_panel_root_and_fin_joint_incidence_deg": angles,
        "sampled_fin_joint_semispan_m": joints,
        "mass_placement_checks": placement_counts,
        "historical_parent_ui_coordinate_assertion_passed": True,
        "historical_parent_ui_station_strings_captured": check_browser(browser, a),
    }


if __name__ == "__main__":
    print(json.dumps(check_setup(*load_public()), indent=2, allow_nan=False))
