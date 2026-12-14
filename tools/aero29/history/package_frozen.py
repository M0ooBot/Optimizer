"""Package the frozen historical inputs and aerodynamic replay evidence."""

import argparse
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import tarfile

from tools.aero29.history.replay_w7 import digest


def json_bytes(data):
    return (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()


def selected(source, fields):
    return {field: source[field] for field in fields.split()}


def replay_record(original, original_sha256):
    result = selected(original, "run_id revision input_hashes solver_settings")
    result["original_result_sha256"] = original_sha256
    result["provenance"] = selected(
        original["provenance"], "model_sha256 source_git solver_versions reference_dimensions avl_executable_sha256",
    )
    result["comparison_conditions"] = selected(original["comparison_conditions"], "atmospheres")
    result["mass_cases"] = {
        case: selected(data, "mass_kg cg_xyz_m") for case, data in original["mass_cases"].items()
    }
    w7 = original["requirements"]["W7"]
    warm = {key: value for key, value in w7["checks"]["stall_speed"].items() if key != "cases"}
    result["requirements"] = {"W7": {"status": w7["status"], "checks": {"stall_speed": warm}}}
    result["flight_evidence"] = {}
    for day, conditions in original["flight_evidence"].items():
        saved = conditions["cases"]["pack_forward launch"]
        result["flight_evidence"][day] = {"cases": {"pack_forward launch": {
            state: selected(saved[state], "speed_ms mass_kg alpha_deg deflection_deg cg_xyz_m aircraft_cl")
            for state in ("off", "on") if saved.get(state)
        }}}
    return result


def frozen_inputs(root, run, original):
    allowed = {".json", ".yaml", ".xlsx", ".sldcrv"}
    files = {}
    for path in sorted((root / "inputs").rglob("*")):
        if not path.is_file():
            continue
        if path.is_symlink() or path.suffix not in allowed:
            raise ValueError(f"Unexpected frozen input: {path}")
        data = path.read_bytes()
        source_hash = original["input_hashes"].get(path.name)
        if source_hash is not None and hashlib.sha256(data).hexdigest() != source_hash:
            raise ValueError(f"Original input digest mismatch: {path}")
        if path.suffix in {".json", ".yaml", ".sldcrv"} and any(
            prefix in data.lower() for prefix in (b"/home/", b"/mnt/c/", b"c:\\users\\", b"c:/users/")
        ):
            raise ValueError(f"Private host path in frozen input: {path}")
        files[f"{run}/{path.relative_to(root).as_posix()}"] = data
    return files


def selected_predictor(archive_root, estimate_names):
    estimates = {}
    for estimate in estimate_names:
        path = archive_root / "est" / f"{estimate}.json"
        original = json.loads(path.read_bytes())
        data = original.get("est", original)
        estimates[estimate] = {
            "original_sha256": digest(path),
            "coarse_lifting_line": data["ll"],
            "coarse_avl": selected(data, "Vs_warm stall_at elevon_frac CLstall"),
            "launch_trim": data["trim"]["launch"],
        }
        if "w7" in original:
            estimates[estimate]["wing_stall_probe"] = original["w7"]
    return {
        "method": (
            "Hand predictor used sampled centre and outer sections, a coarse AeroSandbox lifting line, "
            "a 0/4-degree load fit at 10 m/s, sparse NeuralFoil maximum lift estimates and simple "
            "Reynolds iteration. A separate coarse AVL estimate was also retained."
        ),
        "script_sha256": {name: digest(archive_root / "scripts" / name)
                          for name in ("est.py", "est2.py", "w7probe.py")},
        "estimates": estimates,
        "design_record_commit": "f08c72a1342ac28b6b4448071838767e129aeb7d",
    }


def package(root, predictor_root, estimate_names, output):
    result_path = root / "result.json"
    original = json.loads(result_path.read_bytes())
    run = original["run_id"]
    files = frozen_inputs(root, run, original)
    files[f"{run}/result.json"] = json_bytes(replay_record(original, digest(result_path)))
    files[f"{run}/predictor-provenance.json"] = json_bytes(selected_predictor(predictor_root, estimate_names))
    files[f"{run}/archive-sha256.json"] = json_bytes({
        name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())
    })
    with output.open("wb") as stream, gzip.GzipFile(fileobj=stream, filename="", mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT) as archive:
            for name, data in sorted(files.items()):
                item = tarfile.TarInfo(name)
                item.size = len(data)
                item.mode = 0o644
                archive.addfile(item, BytesIO(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("predictor_archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--estimates", nargs="+", required=True)
    args = parser.parse_args()
    package(args.archive, args.predictor_archive, args.estimates, args.output)


if __name__ == "__main__":
    main()
