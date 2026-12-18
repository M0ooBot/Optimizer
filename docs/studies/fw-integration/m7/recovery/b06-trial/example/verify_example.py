"""Verify the unpacked FW1 B example inputs without importing either exporter."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path


BUILDER = "06946dcab3d137175d2a87506b2701c41cf45dd1"
WORKBOOK = "937e65bfa54eb0bcdd8c8ce2026ab02ba48097291d56019d429c2674b6421812"
INTENT = "68b6d88d2a02881855e626bd41e98c430791bf553d0c0ab2217af9a18602374b"
CATALOG = "3252acebc563197adb109905ea525fe79d7193e844fbd093ec0099d16ec48264"
PARENT_PARAMETERS = "00d20a864418c5bbc3f2ded1b32b6196de42a83e86a2269a02906e34be54f901"
CANDIDATES = {
    "b06": "a27f20f31ffdd8af9959c35631270acd795d107455a33374903351dfe0a6773d",
    "b06m7": "21d8beed746cb1a0e9c0ffd08dba0422a607bb23b3bed1c50e696d578c846d45",
}
MISSIONS = {
    "b06": "5ea0de848b43cfed644aa94ebdc27e76525d005935bd33741074bf6b164ff153",
    "b06m7": "ac1e004bbdee7ab31e5df0e24cd83e86b84c4d201faad614be272e562fe6ea58",
}


def checked_bytes(path, expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or linked input {path}")
    data = path.read_bytes()
    actual = sha256(data).hexdigest()
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch at {path}\n  expected {expected}\n  actual   {actual}")
    return data


def verify_export(folder, revision, washout):
    candidate = json.loads(checked_bytes(folder / "candidate.json", CANDIDATES[revision]))
    if (candidate["revision"], candidate["source_revision"], candidate["export_mode"],
        candidate["wingbuilder_commit"], candidate["workbook_sha256"], candidate["catalog_sha256"]) != (
        revision, revision, "light", BUILDER, WORKBOOK, CATALOG
    ):
        raise ValueError(f"Incorrect revision or input binding at {folder}")
    files = {name: candidate[f"{name.removesuffix('.json')}_sha256"] for name in
             ("analysis.json", "controls.json", "definition.json", "sections.json")}
    files.update(candidate["converter_files_sha256"])
    if {file.name for file in folder.iterdir()} != {"candidate.json", *files}:
        raise ValueError(f"Export file list differs from candidate.json at {folder}")
    for name, expected in files.items():
        data = checked_bytes(folder / name, expected)
        if name == "definition.json" and json.loads(data)["wing"]["washout_deg"] != washout:
            raise ValueError(f"Incorrect exported washout at {folder}")


def verify(root, edited_parameters):
    design = root / "designs" / "flying-wing-1"
    checked_bytes(design / "workbook.xlsx", WORKBOOK)
    checked_bytes(design / "intent.yaml", INTENT)
    parts = {}
    for path in sorted((root / "catalog").glob("*.json")):
        part = json.loads(path.read_bytes())
        if path.is_symlink() or path.stem != part["id"]:
            raise ValueError(f"Incorrect catalog identity at {path}")
        parts[part["id"]] = part
    if sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest() != CATALOG:
        raise ValueError("Catalog fingerprint differs from the one bound to both exports")

    parent = json.loads(checked_bytes(root / "parameters" / "b06.parameters.json", PARENT_PARAMETERS))
    parent["wing"]["washout_deg"] = 3.5
    edited = json.loads(edited_parameters.read_bytes())
    if json.dumps(edited, sort_keys=True) != json.dumps(parent, sort_keys=True):
        raise ValueError("Expected only wing.washout_deg to change from 2.5 to 3.5")
    for revision, washout in (("b06", 2.5), ("b06m7", 3.5)):
        checked_bytes(root / "mission" / f"{revision}.json", MISSIONS[revision])
        verify_export(design / "geometry" / revision, revision, washout)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Path to the unpacked b06-example directory")
    parser.add_argument("--edited-parameters", type=Path, help="Check a designer-edited parameter file")
    args = parser.parse_args()
    edited = args.edited_parameters or args.root / "parameters" / "b06m7.parameters.json"
    try:
        verify(args.root, edited)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"B06 example verification failed. {error}\n")
    print("Verified b06 (2.5°), b06m7 (3.5°), both mission declarations and their shared bound inputs.")


if __name__ == "__main__":
    main()
