"""Retain complete Flow5 from the historical study's post-interval hook."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess


M9 = Path(__file__).resolve().parents[1]
SCHEMA = "fw-m9-publication-sidecar-v1"
FLOW_SCHEMA = "fw-successor-flow5-v1"
SIDECAR_ENV = "FW_M9_PUBLICATION_SIDECAR"
OVERLAY_ENV = "FW_M9_PUBLICATION_OVERLAY_SHA256"
PHASES = {"climb", "cruise"}
HISTORICAL_M9 = "13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53"
PINNED = {
    "study/api_driver.py": "02ca716229aa4eaf95d0d2e037cf34342431020f0289e22a92a23ac6e7b51152",
    "transport/launch_study.py": "9d1a74060a30cc43dc9380ecb7062214488fa43a5ba04c24694beae6adc02eaf",
    "transport/launch_pilot.py": "3651a7bd88b23068a1537afbd850e904e7c9c27be0415c2bc966a75422b013e4",
    "transport/persistent_mcp.py": "9e7281225c61819363fa162bd0686c09b5e93bf5b599696a5c62424998a2d151",
    "resources/sample.py": "b1f972e15e97c276c98fdc8da5930faf1da04cebea3ba3055621bc55ea36af77",
    "original/study_sink.py": "50c0c255db25f3ebda2c313eda21bad469da7044cd98c61d72ec15ced0135138",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def runtime_bytes(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()


def mission_hash(value):
    return digest(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def relative_file(root, name):
    path = PurePosixPath(name)
    require(path.parts and not path.is_absolute() and path.as_posix() == name and ".." not in path.parts
            and "\\" not in name, "Invalid sidecar file path")
    result = root.joinpath(*path.parts)
    require(result.resolve() == result, "Sidecar file path leaves its root or traverses a symlink")
    return result


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def capture(root, strict, runtime, scratch, facts):
    """Write an exclusive sidecar. A manifest is present only after complete capture."""
    flow, mission = runtime["flow5"], runtime["mission"]
    require(flow["schema"] == FLOW_SCHEMA and set(flow["selection"]) == set(flow["comparisons"]) == PHASES
            and flow["mission_identity"] == mission["identity"] == mission_hash(mission["identity_data"]),
            "Unexpected corrected B19 Flow5 coverage or identity")
    require(root.is_absolute() and root.resolve() == root and root.parent.is_dir(), "Use a fresh local sidecar directory")
    root.mkdir(mode=0o700)
    files, inventory, ordered = {}, {}, []

    def retain(name, data, expected=None):
        raw_sha = digest(data)
        require(name not in files and (expected is None or expected == raw_sha), "Sidecar file differs from its source")
        save(relative_file(root, name), data)
        files[name] = dict(sha256=raw_sha, bytes=len(data))

    for case_id, row in mission["records"].items():
        entry = runtime["evidence"][case_id]
        alias = row.get("shared_from")
        item = dict(case_id=case_id, shared_from=alias)
        if alias is None:
            descriptor = entry["case"]
            source = strict.verified_object(scratch, descriptor, inventory)
            item.update(object=source.name, observation_hashes=row["observation_hashes"])
            name = f"dense/{source.name}.json"
            if name not in files:
                retain(name, source.read_bytes(), source.name)
        ordered.append(item)

    for phase, row in flow["comparisons"].items():
        artifacts = row["artifacts"]
        require(artifacts == facts["flow5_files"][phase], "Runtime Flow5 artifacts differ from the strict facts")
        phase_root = scratch / "flow5" / phase
        found = set()
        for path in phase_root.rglob("*"):
            require(not path.is_symlink(), "Flow5 phase contains a symbolic link")
            if not path.is_dir():
                require(path.is_file(), "Unexpected Flow5 phase file type")
                found.add(path.relative_to(phase_root).as_posix())
        require(found == set(artifacts), "Flow5 phase directory differs from its complete runtime file index")
        for artifact, raw_sha in artifacts.items():
            name = f"flow5/{phase}/{artifact}"
            retain(name, relative_file(scratch, name).read_bytes(), raw_sha)
        selected = flow["selection"][phase]["selected"]["case_id"]
        owner = mission["records"][selected].get("shared_from") or selected
        attempts = runtime["evidence"][owner]["attempts"]
        require(attempts, "Selected Flow5 producer lacks exact native attempts")
        for ordinal, attempt in attempts.items():
            require(re.fullmatch(r"[0-9]+", ordinal), "Invalid selected AVL ordinal")
            for filename in ("airplane.avl", "commands.txt"):
                descriptor = attempt["native"][filename]
                source = strict.verified_object(scratch, descriptor, inventory)
                retain(f"selected_avl/{phase}/{ordinal}/{filename}", source.read_bytes(), source.name)

    retain("flow5.json", runtime_bytes(flow))
    retain("mission.json", runtime_bytes(dict(identity=mission["identity"], identity_data=mission["identity_data"],
                                                records_in_reference_order=ordered)))
    manifest = runtime_bytes(dict(schema=SCHEMA, files=files, historical_flow5_sha256=facts["flow5_sha256"]))
    save(root / "manifest.json", manifest)
    return dict(schema=SCHEMA, manifest_sha256=digest(manifest), files=len(files))


def extend(strict, root, overlay_sha):
    """Decorate the original post-interval callable without replacing the study hook."""
    original = strict.retain_forensics

    def supplemental(record, runtime, scratch, facts, published):
        result = original(record, runtime, scratch, facts, published)
        try:
            result["full_flow5"] = capture(root, strict, runtime, scratch, facts) | {"overlay_sha256": overlay_sha}
        except (OSError, ValueError, TypeError, KeyError) as error:
            result["issues"].append({"channel": "full_flow5_sidecar", "error_type": type(error).__name__})
        return result

    strict.retain_forensics = supplemental


def verify_overlay(root, expected):
    raw = (root / "overlay-manifest.json").read_bytes()
    require(digest(raw) == expected, "Overlay manifest differs from review")
    manifest = json.loads(raw)
    require(manifest["schema"] == SCHEMA and set(manifest["files"]) == set(PINNED) | {
        "publication/publication_capture.py", "publication/study_sink.py"}, "Unexpected overlay source list")
    for name, sha in manifest["files"].items():
        require(digest(relative_file(root, name).read_bytes()) == sha
                and PINNED.get(name, sha) == sha, "Overlay file differs from its reviewed hash")


def prepare_overlay(target, reviewed_source_sha, git):
    """Write only the pinned historical scripts and narrow capture shim to a fresh local directory."""
    own_source = Path(__file__).read_bytes()
    require(digest(own_source) == reviewed_source_sha, "Supplemental capture source differs from review")
    require(target.is_absolute() and target.resolve() == target and not target.is_relative_to(M9.parents[3]),
            "Overlay must be a fresh absolute path outside the checkout")
    files = {}
    for name, expected in PINNED.items():
        source = name.replace("original/", "publication/")
        raw = subprocess.check_output([git, "show", f"{HISTORICAL_M9}:docs/studies/fw-integration/m9/{source}"])
        require(digest(raw) == expected, "Historical control source differs from registration")
        files[name] = raw
    files["publication/publication_capture.py"] = own_source
    files["publication/study_sink.py"] = b'''"""Overlay for the post-interval supplemental capture."""
import importlib.util
import os
from pathlib import Path
from publication_capture import OVERLAY_ENV, SIDECAR_ENV, extend, verify_overlay

root = Path(__file__).resolve().parents[1]
overlay_sha = os.environ[OVERLAY_ENV]
verify_overlay(root, overlay_sha)
origin = root / "original" / "study_sink.py"
spec = importlib.util.spec_from_file_location("historical_publication_sink", origin)
historical = importlib.util.module_from_spec(spec)
spec.loader.exec_module(historical)
extend(historical, Path(os.environ[SIDECAR_ENV]), overlay_sha)
STUDY_MARKER, PUBLISH, SINK = historical.STUDY_MARKER, historical.PUBLISH, historical.SINK
run_arm = historical.run_arm
'''
    target.mkdir(mode=0o700)
    for name, raw in files.items():
        save(target / name, raw)
    manifest = runtime_bytes(dict(schema=SCHEMA, files={name: digest(raw) for name, raw in sorted(files.items())}))
    save(target / "overlay-manifest.json", manifest)
    return digest(manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare-overlay", type=Path)
    mode.add_argument("--verify-overlay", type=Path)
    parser.add_argument("--reviewed-source-sha256")
    parser.add_argument("--overlay-sha256")
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    if args.prepare_overlay is not None:
        require(args.reviewed_source_sha256 and re.fullmatch(r"[0-9a-f]{64}", args.reviewed_source_sha256),
                "Supply the reviewed capture source SHA-256")
        print(prepare_overlay(args.prepare_overlay, args.reviewed_source_sha256, args.git))
    else:
        require(args.overlay_sha256 and re.fullmatch(r"[0-9a-f]{64}", args.overlay_sha256),
                "Supply the reviewed overlay manifest SHA-256")
        verify_overlay(args.verify_overlay.resolve(strict=True), args.overlay_sha256)


if __name__ == "__main__":
    main()
