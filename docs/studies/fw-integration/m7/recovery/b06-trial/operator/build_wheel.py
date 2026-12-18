"""Build and verify the clean installed B06 trial wheel offline."""

import argparse
import base64
from configparser import ConfigParser
import csv
from hashlib import file_digest, sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
from zipfile import ZipFile


PYTHON_SHA = "f7c6210eb40fadcd3c2889dddd24a15fc2c9f926aec5a03bf9da66e12d581526"
CORE_REQUIREMENTS_SHA = "dc533a700e874573387ce50cba022233d7789342493dc23e75a98c6dce7881a5"
VSM_REQUIREMENTS_SHA = "728cfcc3742c6b5141cfd9bea65913ebd465de196f40c608aab0d202020d5bf1"
VSM_RECORD_SHA = "1731d0b3dfd91ebe8811a0b015f923bc8a28111af782cc9b176892b3212b0e4d"
TOP = {"src", "pyproject.toml", "uv.lock", "README.md", "LICENSE"}
VSM_ROOTS = {"VSM", "vsm-2.3.0.dist-info"}
THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS",
           "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "RAYON_NUM_THREADS")
EXPECTED_MISSING_VSM = ("odfpy", "scikit-learn", "screeninfo", "surfplanadapter")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def check_pin(path, expected):
    require(digest(path) == expected, f"SHA-256 differs from the pin for {path}")


def safe_name(name):
    path = PurePosixPath(name)
    require(not path.is_absolute() and path.as_posix() == name
            and path.parts and ".." not in path.parts and "\\" not in name,
            f"Unsafe archive member {name!r}")
    return path


def unpack(archive, commit, target):
    with tarfile.open(archive, "r:") as source:
        entries = source.getmembers()
        require(source.pax_headers.get("comment") == commit, "The archive commit comment differs")
        names = set()
        for entry in entries:
            name = safe_name(entry.name)
            require(name not in names and name.parts[0] in TOP and (entry.isfile() or entry.isdir()),
                    f"Unexpected source archive member {entry.name}")
            names.add(name)
        require({path.parts[0] for path in names} == TOP, "The source archive has an incomplete root roster")
        source.extractall(target, members=entries, filter="data")


def record_rows(raw, record_name):
    rows = {}
    for name, value, length in csv.reader(io.StringIO(raw.decode("utf-8"), newline="")):
        safe_name(name)
        require(name not in rows, f"Duplicate member in RECORD {name}")
        rows[name] = value, length
    require(rows.get(record_name) == ("", ""), "RECORD must have one unhashed self-entry")
    return rows


def verify_row(raw, row, name):
    encoded = base64.urlsafe_b64encode(sha256(raw).digest()).decode("ascii").rstrip("=")
    require(row == (f"sha256={encoded}", str(len(raw))), f"RECORD does not authenticate {name}")


def verify_wheel(path, source):
    with ZipFile(path) as wheel:
        names = [info.filename for info in wheel.infolist() if not info.is_dir()]
        require(len(names) == len(set(names)), "The wheel contains duplicate names")
        record_name, = [name for name in names if name.endswith(".dist-info/RECORD")]
        rows = record_rows(wheel.read(record_name), record_name)
        require(set(names) == rows.keys(), "Wheel membership differs from RECORD")
        distribution = record_name.removesuffix("RECORD")
        require(wheel.read(distribution + "licenses/LICENSE") == (source / "LICENSE").read_bytes(),
                "Wheel license differs from the approved source")
        metadata = wheel.read(distribution + "METADATA")
        boundaries = [(metadata.index(mark), len(mark)) for mark in (b"\r\n\r\n", b"\n\n") if mark in metadata]
        split, length = min(boundaries)
        require(metadata[split + length:] == (source / "README.md").read_bytes(),
                "Wheel description differs from the approved README")
        scripts = ConfigParser()
        scripts.read_string(wheel.read(distribution + "entry_points.txt").decode("utf-8"))
        require(dict(scripts["console_scripts"]) == {
            "planeopt": "planeopt.cli:main", "planeopt-fw": "planeopt.fw_trial_client:main",
        }, "Wheel entry points differ from the approved stock and trial commands")
        package = source / "src" / "planeopt"
        expected = {(file.relative_to(package)).as_posix() for file in package.rglob("*") if file.is_file()}
        observed = {name.removeprefix("planeopt/") for name in names if name.startswith("planeopt/")}
        require(observed == expected, "Wheel package membership differs from the approved archive")
        for name in names:
            if name != record_name:
                raw = wheel.read(name)
                verify_row(raw, rows[name], name)
                if name.startswith("planeopt/"):
                    require(raw == (source / "src" / name).read_bytes(), f"Wheel contains different source bytes: {name}")
    return len(names), len(expected)


def copy_vsm(old_site, new_site):
    name = "vsm-2.3.0.dist-info/RECORD"
    raw = (old_site / name).read_bytes()
    require(sha256(raw).hexdigest() == VSM_RECORD_SHA, "The reference VSM RECORD differs from the pin")
    rows = record_rows(raw, name)
    for relative, row in rows.items():
        file = old_site / relative
        require(safe_name(relative).parts[0] in VSM_ROOTS and file.resolve() == file and file.is_file(),
                f"Unexpected VSM member {relative}")
        if relative != name:
            verify_row(file.read_bytes(), row, relative)
    for root in VSM_ROOTS:
        files = (old_site / root).rglob("*")
        observed = {file.relative_to(old_site).as_posix() for file in files
                    if file.is_file() and "__pycache__" not in file.relative_to(old_site).parts}
        require(observed == {relative for relative in rows if relative.startswith(root + "/")},
                f"Unaccounted VSM files in {root}")
    for relative in rows:
        target = new_site / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        require(not target.exists(), f"The fresh venv already contains {relative}")
        shutil.copyfile(old_site / relative, target)


def verify_install(wheel, site):
    root = site / "planeopt"
    require(root.resolve() == root and root.is_dir(), "Fresh installed package directory could not be bound")
    with ZipFile(wheel) as archive:
        expected = {name for name in archive.namelist() if name.startswith("planeopt/") and not name.endswith("/")}
        observed = {file.relative_to(site).as_posix() for file in root.rglob("*") if file.is_file()}
        require(expected == observed, "Installed package membership differs from the wheel")
        for name in expected:
            file = site / name
            require(file.resolve() == file and file.read_bytes() == archive.read(name),
                    f"Installed module differs from wheel: {name}")


PROBE = """
import json
from pathlib import Path
import sys
import sysconfig
import mcp, planeopt
from VSM.core.WingGeometry import Wing
from VSM.core.BodyAerodynamics import BodyAerodynamics
from VSM.core.Solver import Solver
from planeopt import fingerprint
from hashlib import sha256
from importlib import metadata
from packaging.requirements import Requirement
from planeopt.fw_successor_routine_bindings import RoutineServerSettings, model_bindings, native_bindings
site = Path(sysconfig.get_path('purelib')).resolve()
for module in (mcp, planeopt):
    if not Path(module.__file__).resolve().is_relative_to(site):
        raise RuntimeError(f'Imported {module.__name__} outside the installed runtime')
models = model_bindings()
model_sha = sha256(json.dumps(models, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
if model_sha != '12851acb60715828259a9e9b99255f26e982ba5e421d56bb307887c1f54b5edd':
    raise RuntimeError('Installed model bindings differ from the stock reference')
missing = []
for dist in metadata.distributions(path=[str(site)]):
    for item in dist.requires or ():
        req = Requirement(item)
        if req.marker is not None and not req.marker.evaluate({"extra": ""}):
            continue
        try:
            version = metadata.version(req.name)
        except metadata.PackageNotFoundError:
            missing.append(("missing", dist.name.lower(), req.name.lower()))
        else:
            if req.specifier and not req.specifier.contains(version, prereleases=True):
                missing.append(("incompatible", dist.name.lower(), req.name.lower()))
expected = [("missing", "vsm", name) for name in ("odfpy", "scikit-learn", "screeninfo", "surfplanadapter")]
if sorted(missing) != expected:
    raise RuntimeError(f'Installed dependency gaps differ from the reference: {missing}')
fingerprint.require_unchanged_package()
paths = list(map(Path, sys.argv[1:]))
native = native_bindings(RoutineServerSettings(paths[0], flow5_path=paths[1], flow5_libraries=tuple(paths[2:])))
print(json.dumps(dict(model_sha256=fingerprint._package_digest().hex(), model_bindings=models,
                      native=native, dependency_gaps=missing, package=str(Path(planeopt.__file__).resolve()), site=str(site),
                      interpreter=sys.version), sort_keys=True))
"""


def build_cpu_limit():
    mask = sorted(os.sched_getaffinity(0))
    group = Path("/proc/self/cgroup").read_text().strip()
    require(mask == list(range(8)) and group.startswith("0::/") and "\n" not in group,
            "Build requires the reviewed 0–7 Linux affinity and unified cgroup")
    path = Path("/sys/fs/cgroup") / group.removeprefix("0::/")
    quota, period = (path / "cpu.max").read_text().split()
    require(quota.isdecimal() and period.isdecimal() and int(quota) == int(period) > 0,
            "Build requires an effective 100% workload CPU quota")
    return {"affinity": mask, "quota_us": int(quota), "period_us": int(period)}


def build(args):
    cpu = build_cpu_limit()
    os.umask(0o077)
    check_pin(args.archive, args.archive_sha256)
    check_pin(args.python, PYTHON_SHA)
    check_pin(args.vsm_requirements, VSM_REQUIREMENTS_SHA)
    args.output.mkdir(mode=0o700)
    source = args.output / "source"
    source.mkdir()
    unpack(args.archive, args.commit, source)
    env = {key: value for key, value in os.environ.items() if key not in {
        "PYTHONPATH", "PYTHONHOME", "LD_PRELOAD", "LD_AUDIT", "LD_LIBRARY_PATH", "VIRTUAL_ENV",
    } and not key.startswith("UV_")}
    env.update(dict.fromkeys(THREADS, "1"), UV_OFFLINE="1", UV_NO_CONFIG="1", UV_PYTHON_DOWNLOADS="never",
               UV_CONCURRENT_BUILDS="1", UV_CONCURRENT_DOWNLOADS="1", UV_CONCURRENT_INSTALLS="1",
               PYTHONDONTWRITEBYTECODE="1")
    if args.uv_cache is not None:
        env["UV_CACHE_DIR"] = str(args.uv_cache.resolve(strict=True))
    with (args.output / "build.log").open("xb") as log:
        def command(executable, *flags, cwd=args.output, capture=False, check=True):
            return subprocess.run([str(executable), *map(str, flags)], cwd=cwd, env=env, check=check,
                                  stdout=subprocess.PIPE if capture else log, stderr=log)

        version = command(args.uv, "--version", capture=True).stdout.decode().strip()
        require(version.split()[:2] == ["uv", "0.12.17"], "The build requires the pinned uv version")
        wheels = []
        for name in ("dist", "rebuild"):
            out = args.output / name
            out.mkdir()
            command(args.uv, "build", "--wheel", "--offline", "--python", args.python,
                    "--out-dir", out, cwd=source)
            wheel, = out.glob("*.whl")
            wheels.append(wheel)
        wheel, repeated = wheels
        wheel_sha = digest(wheel)
        check_pin(repeated, wheel_sha)
        wheel_count, package_count = verify_wheel(wheel, source)

        requirements = args.output / "requirements.txt"
        requirements.write_bytes(command(args.uv, "export", "--frozen", "--no-dev", "--no-emit-project",
                                         "--extra", "mcp", "--offline", "--no-header", cwd=source,
                                         capture=True).stdout)
        check_pin(requirements, CORE_REQUIREMENTS_SHA)
        venv = args.output / "venv"
        command(args.uv, "venv", "--offline", "--python", args.python, venv)
        python = venv / "bin" / "python"
        command(args.uv, "pip", "sync", "--offline", "--require-hashes", "--only-binary", ":all:",
                "--link-mode", "copy", "--python", python, requirements)
        command(args.uv, "pip", "install", "--offline", "--no-deps", "--link-mode", "copy",
                "--python", python, wheel)
        command(args.uv, "pip", "check", "--offline", "--python", python)
        command(args.uv, "pip", "install", "--offline", "--require-hashes", "--no-deps", "--only-binary",
                ":all:", "--link-mode", "copy", "--python", python, "-r", args.vsm_requirements)
        site = Path(command(python, "-I", "-B", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))",
                            capture=True).stdout.decode().strip()).resolve()
        require(site.is_relative_to(venv), "The installed site-packages path is outside the fresh venv")
        verify_install(wheel, site)
        copy_vsm(args.reference_site, site)
        check = command(args.uv, "pip", "check", "--offline", "--python", python, capture=True, check=False)
        probe = json.loads(command(python, "-I", "-B", "-c", PROBE,
                                   args.avl, args.flow5, *args.flow5_lib, capture=True).stdout)
        command(venv / "bin" / "planeopt-fw", "--help")
        command(venv / "bin" / "planeopt", "fw-compare", "--help")
    report = {"source_commit": args.commit, "archive_sha256": args.archive_sha256, "wheel": wheel.name,
              "wheel_sha256": wheel_sha, "wheel_files": wheel_count, "package_files": package_count,
              "uv": version, "uv_sha256": digest(args.uv), "python_sha256": PYTHON_SHA, "cpu": cpu,
              "stock_known_vsm_distribution_gaps": EXPECTED_MISSING_VSM,
              "vsm_dependency_check_returncode": check.returncode, **probe}
    (args.output / "build.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(args.output / "build.json", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "output", "uv", "python", "reference-site", "vsm-requirements", "avl", "flow5"):
        parser.add_argument(f"--{name}", type=lambda value: Path(value).absolute(), required=True)
    parser.add_argument("--uv-cache", type=Path)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--flow5-lib", type=lambda value: Path(value).absolute(), action="append", required=True)
    args = parser.parse_args()
    if len(args.flow5_lib) != 3:
        parser.error("Provide the three pinned Flow5 libraries")
    try:
        build(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"build-wheel: {error}\n")


if __name__ == "__main__":
    main()
