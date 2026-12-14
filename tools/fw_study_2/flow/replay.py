"""Stage and replay the fixed Study 2 flow5 workloads; preserve all native output."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import signal
import subprocess
from time import perf_counter
from datetime import datetime, timezone
import xml.etree.ElementTree as ET
from zipfile import ZipFile


ARCHIVE_SHA = "bd3238733f9769fbd92164ec418fd68a2874e7c64392fe35dd6486d0a7b698f4"
REFERENCE = Path("docs/studies/fw3-issue-28/adapters/flow5-raw.zip")
PRIMARY = {
    "rectangle-thin": "f5post-control-thin-inviscid-n28-c8",
    "rectangle-thick": "f5post-control-thick-inviscid-n28-c8",
    "rectangle-thin-xfoil": "f5post-control-thin-xfoil-n28-c8",
    "rectangle-thick-xfoil": "f5repanel-control-thick-xfoil-n28-c8",
    "b19-thin": "f5post-b19-bare-thin-inviscid-n28-c8",
    "b19-thick": "f5post-b19-bare-thick-inviscid-n28-c8",
    "b19-thin-xfoil": "f5repanel-b19-bare-thin-xfoil-n28-c8",
    "b19-thick-xfoil": "f5repanel-b19-bare-thick-xfoil-n28-c8",
}
ISOLATION = ("a1", "b-mesh", "b-polar", "bad-b19", "a2")
IMPORT_ISOLATION = ("a1", "bad-import", "a2")
CHALLENGES = (*ISOLATION, "bad-import", "b19-descending")
MODEL = PRIMARY["rectangle-thick-xfoil"]
ALTERNATE = dict.fromkeys(ISOLATION, MODEL) | {
    "bad-b19": "f5post-b19-bare-thick-xfoil-n28-c8",
    "bad-import": MODEL,
    "b19-descending": PRIMARY["b19-thick-xfoil"],
}


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def input_identity(directory: Path) -> str:
    """Hash numerical inputs after removing request-local directory bindings."""
    script = ET.parse(directory / "probe.xml")
    metadata = script.find("Metadata")
    metadata.remove(metadata.find("Directories"))
    for path in script.findall("./Plane_analysis/Foil_Polar_Files/Polar_File_Name"):
        path.text = Path(path.text).name
    hashes = {
        path.relative_to(directory).as_posix(): digest(path)
        for path in (*directory.glob("*.xml"), *directory.glob("*.plr"), *(directory / "foils").glob("*.dat"))
        if path.name != "probe.xml"
    }
    hashes["probe.xml"] = hashlib.sha256(ET.tostring(script.getroot())).hexdigest()
    encoded = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def stage(archive: ZipFile, directory: Path, case: str, *, original=False) -> dict:
    stem = (PRIMARY | ALTERNATE)[case]
    directory.mkdir(parents=True)
    for entry in archive.infolist():
        path = PurePosixPath(entry.filename)
        if path.parts[0] != stem or entry.is_dir():
            continue
        if (len(path.parts) == 2 and path.suffix == ".xml") or path.parts[1:2] == ("foils",):
            relative = path.relative_to(stem)
        elif original and path.parts[1].startswith("script_"):
            relative = PurePosixPath("original", *path.parts[2:])
        else:
            continue
        if ".." in relative.parts:
            raise ValueError(f"unsafe source member {path}")
        target = directory.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(entry))
    plane_file = directory / "plane.xml"
    script_file = directory / "probe.xml"
    script = ET.parse(script_file)
    directories = script.find("./Metadata/Directories")
    for key in ("output_dir", "plane_definition_xml_dir", "plane_analysis_xml_dir"):
        directories.find(key).text = directory.as_posix()
    directories.find("foil_files_dir").text = (directory / "foils").as_posix()
    if case in ("b-mesh", "b-polar"):
        wing = ET.parse(plane_file)
        tip = wing.findall("./Plane/wing/Sections/Section")[-1]
        offset = tip.find("xOffset")
        offset.text = f"{float(offset.text) + 0.02:.12g}"
        wing.write(plane_file, encoding="utf-8", xml_declaration=True)
    if case == "b-polar":
        script.find("./foil_analysis/Batch_Analysis_Data/Batch_Range/NCrit").text = "7,7,7,7,7"
    if case == "bad-b19":
        plane_settings = script.find("Plane_analysis")
        plane_settings.remove(plane_settings.find("Foil_Polar_Files"))
        foil_source = ET.fromstring(archive.read(f"{PRIMARY['b19-thick-xfoil']}/probe.xml"))
        script.getroot().append(foil_source.find("foil_analysis"))
    if case == "bad-import":
        script.getroot().remove(script.find("foil_analysis"))
        corrupted = directory / "damaged.plr"
        corrupted.write_bytes(b"deliberately truncated plr\n")
        files = ET.SubElement(script.find("Plane_analysis"), "Foil_Polar_Files")
        ET.SubElement(files, "Polar_File_Name").text = corrupted.as_posix()
    if case == "b19-descending":
        script.find("./Plane_analysis/Plane_Analysis_Data/T12_Range").text = "8.0,0.0,-2.0"
    script.write(script_file, encoding="utf-8", xml_declaration=True)
    hashes = {
        file.relative_to(directory).as_posix(): digest(file)
        for file in sorted(directory.rglob("*"))
        if file.is_file() and "original" not in file.relative_to(directory).parts
    }
    write_json(directory / "inputs.json", {"case": case, "archive_prefix": stem, "files": hashes,
                                           "identity_sha256": input_identity(directory)})
    return hashes


def invoke(binary: Path, backend: str, directories: list[Path], root: Path) -> dict:
    env = os.environ.copy()
    env.update(OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    if os.name != "nt":
        settings = root / "qt-settings"
        settings.mkdir()
        env.update(QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=str(settings))
    if backend == "worker":
        command = [str(binary), *map(str, directories)]
    else:
        command = [str(binary), "-p", "-s", str(directories[0] / "probe.xml")]
    resource_report = root / "resource.txt"
    if os.name != "nt" and Path("/usr/bin/time").exists():
        command = ["/usr/bin/time", "-f", "%M %U %S", "-o", str(resource_report), *command]
    startup = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
               else {"start_new_session": True})
    started = datetime.now(timezone.utc).isoformat()
    begin = perf_counter()
    with (root / "process.log").open("wb") as log:
        with subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT,
                              **startup) as process:
            try:
                returncode = process.wait(timeout=420)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    process.kill()
                else:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                returncode = None
    result = {
        "backend": backend, "returncode": returncode, "started_utc": started,
        "wall_seconds": perf_counter() - begin, "command": command,
        "directories": [path.name for path in directories],
    }
    if resource_report.exists():
        fields = resource_report.read_text().splitlines()[-1].split()
        if len(fields) == 3:
            result["max_rss_kib"], result["user_seconds"], result["system_seconds"] = (
                int(fields[0]), float(fields[1]), float(fields[2])
            )
    write_json(root / "process.json", result)
    return result


def run(args) -> None:
    if digest(args.archive) != ARCHIVE_SHA:
        raise SystemExit("unexpected flow5 archive digest")
    output = args.output.resolve()
    output.mkdir()
    backend_paths = {
        mode: binary.resolve() for mode, binary in (
            ("reference", args.reference), ("worker", args.worker)
        ) if binary
    }
    if not backend_paths:
        raise SystemExit("a reference or worker executable is required")
    if args.cpus:
        cpus = {int(cpu) for cpu in args.cpus.split(",")}
        if os.name == "nt":
            import ctypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            kernel.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            if not kernel.SetProcessAffinityMask(kernel.GetCurrentProcess(), sum(1 << cpu for cpu in cpus)):
                raise OSError(ctypes.get_last_error(), "could not set CPU affinity")
        else:
            os.sched_setaffinity(0, cpus)
    provenance = {
        "archive_sha256": ARCHIVE_SHA, "host": platform.platform(), "python": platform.python_version(),
        "cpu_affinity": args.cpus, "solver_threads": 1,
        "paths": {mode: {"path": str(path), "sha256": digest(path)} for mode, path in backend_paths.items()},
        "run_mode": args.suite,
    }
    if os.name != "nt":
        libraries = {}
        for mode, path in backend_paths.items():
            capture = subprocess.run(["ldd", str(path)], capture_output=True, text=True, check=False)
            libraries[mode] = capture.stdout
        provenance["libraries"] = libraries
    write_json(output / "provenance.json", provenance)

    cases = args.case or list(PRIMARY)
    with ZipFile(args.archive) as archive:
        if args.suite == "timing":
            for repeat in range(args.repeats):
                order = list(backend_paths)
                if repeat % 2:
                    order.reverse()
                for mode in order:
                    for case in cases:
                        request = output / f"{repeat:02d}-{mode}-{case}"
                        stage(archive, request, case, original=repeat == 0)
                        invoke(backend_paths[mode], mode, [request], request)
        else:
            challenges = IMPORT_ISOLATION if args.suite == "import-isolation" else CHALLENGES
            for mode, binary in backend_paths.items():
                for case in challenges:
                    request = output / f"fresh-{mode}-{case}"
                    stage(archive, request, case)
                    invoke(binary, mode, [request], request)
                if mode == "worker":
                    sequences = [("reused-import-worker", IMPORT_ISOLATION)]
                    if args.suite == "isolation":
                        sequences.insert(0, ("reused-worker", ISOLATION))
                    for label, sequence in sequences:
                        root = output / label
                        root.mkdir()
                        for case in sequence:
                            stage(archive, root / case, case)
                        invoke(binary, mode, [root / case for case in sequence], root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--archive", type=Path, default=REFERENCE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--suite", choices=("timing", "isolation", "import-isolation"), default="timing")
    parser.add_argument("--case", choices=PRIMARY, nargs="+")
    parser.add_argument("--repeats", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--cpus", help="comma-separated logical CPUs")
    run(parser.parse_args())
