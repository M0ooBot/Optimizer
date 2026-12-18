"""Read-only recovery of archived M1 loads and B19 launch observations."""

import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

from fw_m2_accumulated_replay import curve_rows, require
from planeopt.fw_successor_native import _native_strips
from planeopt.fw_successor_store import read_successor_raw, read_successor_run


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/studies"
M1_SHA256 = "7629868823e9502f09ebe31c455c20eb466bbb44d5f7212a38df82e1ae4590e2"
LAUNCH_SHA256 = {
    "combined.json": "1e6e5d231d17a08198fa29d31df2d9841e3f96162c9a870a1e2a1964ce39c0bb",
    "window-results.json": "9c7ca767529b2408e299338cf21455e5c503c1ebefbb3c2a7a99b21641f0dc5d",
    "window-roll.json": "5901647898a079f7d3b2c7afac4dfe64e11c273af1fe9a6e3873bd95aaf79df0",
    "strip-loads.csv": "c31b8a4f83a2b3c79393ca608304119ea9c9a55412242abf7602430d6bf21873",
}
COEFFICIENTS = ("cl_normal", "cl_local", "cd_local")


def recover_strips(rows, raw):
    """A missing raw table leaves all three affected coefficients unsupported."""
    if raw is None:
        return [dict(row, **dict.fromkeys(COEFFICIENTS)) for row in rows]
    native = [(surface, strip) for surface, _, strips in _native_strips(raw.decode("ascii"))
              for strip in strips]
    recovered = []
    for row, (surface, strip) in zip(rows, native, strict=True):
        require((row["surface"], row["strip_id"]) == (surface, int(strip[0]))
                and [*row["leading_edge_xyz_m"], row["chord_m"], row["area_m2"]] == strip[1:6],
                "M1 strip identity disagrees with STRP")
        recovered.append(dict(row, **dict(zip(COEFFICIENTS, strip[8:11], strict=True))))
    return recovered


def m1_archive(path):
    """Load M1 originals through the indexed store, including checksummed raw bytes."""
    with TemporaryDirectory() as directory, tarfile.open(path) as bundle:
        bundle.extractall(directory, filter="data")
        design = Path(directory) / "flying-wing-1"
        cases = []
        for source in sorted((design / "runs").iterdir()):
            run = read_successor_run(design, source.name)
            for case in run["cases"]:
                curve = next((item for item in case["curves"] if item["curve_id"] == "native-strips"), None)
                if not curve:
                    continue
                rows = curve_rows(design, source.name, case, curve)
                raw = next((item for item in run["raw_artifacts"]
                            if (item["case_id"], item["artifact_id"]) == (case["case_id"], "strips.txt")), None)
                content = None
                if raw and (source / "objects" / raw["sha256"]).is_file():
                    offset = 0
                    data = bytearray()
                    while offset is not None:
                        page = read_successor_raw(design, source.name, case["case_id"], "strips.txt", offset=offset)
                        data.extend(page["data"])
                        offset = page["next_offset"]
                    content = bytes(data)
                corrected = recover_strips(rows, content)
                cases.append(dict(run_id=source.name, case_id=case["case_id"],
                                  status="recovered" if content else "unsupported_missing_raw_strp",
                                  raw_sha256=sha256(content).hexdigest() if content else None,
                                  strips=corrected))
        return cases


def launch_archive(root):
    for name, expected in LAUNCH_SHA256.items():
        raw = (root / name).read_bytes().replace(b"\r\n", b"\n")
        require(sha256(raw).hexdigest() == expected, f"Frozen launch evidence checksum mismatch: {name}")
    spec = importlib.util.spec_from_file_location("launch_verify", root / "verify.py")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    verifier.audit()
    primary = verifier.read("combined.json")
    window = verifier.read("window-results.json")
    supplemental = verifier.read("window-roll.json")
    require(window["section_alpha_deg"] == [-7, 9], "Unexpected sensitivity lookup")

    def describe(case):
        state = case["state"]
        profile = state["profile"]
        return dict(speed_ms=case["speed_ms"], mode=case["mode"], status=case["status"],
                    state_id=state["id"], coverage=[profile["covered"], profile["total"]],
                    alpha_deg=state["alpha_deg"], pitch_deg=state["pitch_deg"], thrust_n=state["thrust_n"],
                    path_deg=case["path_deg"], axial_error_n=state.get("axial_error_n"),
                    profile_drag_n=profile["profile_n"], local_roll=case["local_roll"])

    originals = [describe(case) for case in primary["cases"]]
    airborne = {row["mode"]: row for row in originals if row["speed_ms"] == 8}
    for mode, covered in (("full", 189), ("steady-level", 188)):
        require(airborne[mode]["status"] == "unresolved" and airborne[mode]["coverage"] == [covered, 190]
                and airborne[mode]["axial_error_n"] is None
                and airborne[mode]["profile_drag_n"] is None, "Primary launch gap was filled")
    require(airborne["steady-cap"]["status"] == "numerical equilibrium"
            and airborne["steady-cap"]["coverage"] == [190, 190], "Steady climb lost independent support")
    recovered = {row["mode"]: row for row in window["recovered"]}
    full = recovered["full"]
    level = describe(dict(window["steady_level"], **supplemental))
    require(full["id"] == airborne["full"]["state_id"] and full["axial_error_n"] > 0
            and level["state_id"] != airborne["steady-level"]["state_id"]
            and level["coverage"] == [190, 190], "Sensitivity full or level evidence disagrees with the archive")
    return dict(source_sha256=LAUNCH_SHA256, primary=dict(lookup_window_deg=[-7, 8], cases=originals),
                sensitivity=dict(lookup_window_deg=window["section_alpha_deg"], full=full,
                                 off=recovered["off"], level=level),
                tolerances=dict(normal_n=.003, pitch_nm=.0003, axial_n=.01, roll_coefficient=2e-5))


def replay():
    archive = STUDY / "fw-integration/m1/benchmark-evidence.tar.gz"
    digest = sha256(archive.read_bytes()).hexdigest()
    require(digest == M1_SHA256, "Frozen M1 archive checksum mismatch")
    return dict(schema_version=1, solver_calls=0, m1_source_sha256=digest,
                m1=m1_archive(archive), launch=launch_archive(STUDY / "fw-launch-b"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(replay(), indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
