"""Rebuild stock AVL 3.52 and the frozen M5 VELSUM change from public evidence."""

import argparse
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import tarfile
from time import monotonic


HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
REPO = HERE.parents[4]
M2_ARCHIVE = STUDIES / "m2/avl-evidence.tar.gz"
M5_ARCHIVE = STUDIES / "m5-follow-up/native/velocity-evidence.tar.gz"
M2_SHA = "8049a7e626ce70a49aad25f52b572b34b3e08f01aae619cff94f274ea12a2932"
M5_SHA = "b66a7d4c110a3bc1ec9188969444cce4b11a6f225096aa31d2455ca535b5b33e"
PATCH_SHA = "0f8cd8d3a48d6e708fa43c64230f00aebababb0629fc0959b70bb0e12e7a378f"
STOCK_SOURCE_SHA = "88b7caee259879b034a4043e53a56130c987715e40288013d418e572a364d1bf"
M5_NORMALIZED_SHA = "e399d46777a3ceb52c26632b943c581b18d61ede7685391c882ae080c3647eea"
M5_SOURCE_LENGTH = 47
STOCK_COMPILER = ("GNU Fortran (Ubuntu 16-20260322-1ubuntu1) 16.0.1 20260322 "
                  "(experimental) [trunk r16-8246-g569ace1fa50]")
RELEASE = "AVL3.52rel09032025"
STAGES = {"eispack": "eis.log", "plotlib": "plot.log", "bin": "avl.log"}
TOOLS = ("gfortran-16", "cc", "as", "ld", "ar", "ranlib", "patch", "readelf", "ldd")
PACKAGES = ("binutils", "gcc-15", "gcc-16", "gfortran-16", "libc6:amd64",
            "libgfortran5:amd64", "libx11-6:amd64", "libx11-dev:amd64")
CPU_FEATURES = ("vendor_id", "model name", "cpu family", "model", "stepping", "flags")
BASE_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
STOCK_GLOBS = ("**/*.o", "**/*.a", "**/*.mod", "bin/avl")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def require(actual, expected, name):
    if actual != expected:
        raise ValueError(f"{name} differs from the pinned input: {actual!r}")


def command_output(argv):
    return subprocess.check_output(argv, env=BASE_ENV, text=True)


def member_bytes(archive, name):
    with archive.extractfile(name) as stream:
        return stream.read()


def log_commands(log):
    tools = {*TOOLS, "cp"}
    return [shlex.split(line) for line in log.decode().splitlines() if line.split()[:1]
            and line.split()[0] in tools]


def runtime_libraries(binary):
    libraries = {}
    for line in command_output(["ldd", str(binary)]).splitlines():
        line = line.strip()
        if line.startswith("linux-vdso.so.1 "):
            continue
        parts = line.split()
        path = Path(parts[2] if parts[1] == "=>" else parts[0])
        if not path.is_absolute():
            raise ValueError(f"Unresolved executable dependency: {line}")
        libraries[parts[0]] = {"path": str(path.resolve()), "sha256": digest(path)}
    if not libraries:
        raise ValueError("Expected shared runtime libraries")
    return libraries


def host_identity():
    first_cpu = Path("/proc/cpuinfo").read_text().split("\n\n", 1)[0]
    fields = dict((key.strip(), value.strip()) for key, value in
                  (line.split(":", 1) for line in first_cpu.splitlines()))
    packages = command_output(["dpkg-query", "-W", *PACKAGES])
    selectors = command_output(["gfortran-16", "-Q", "-O", "--help=target"])
    return {
        "affinity": sorted(os.sched_getaffinity(0)),
        "architecture": os.uname().machine,
        "kernel": os.uname().release,
        "cpu": {name: fields[name] for name in CPU_FEATURES},
        "fortran_target": {key: value for key, value in re.findall(
            r"^\s+(-m(?:arch|tune)=)\s+(\S+)\s*$", selectors, re.MULTILINE)},
        "packages": dict(line.split("\t", 1) for line in packages.splitlines()),
    }


def pinned_inputs(installed):
    require(digest(M2_ARCHIVE), M2_SHA, "M2 archive SHA-256")
    require(digest(M5_ARCHIVE), M5_SHA, "M5 archive SHA-256")
    with tarfile.open(M5_ARCHIVE) as archive:
        historical = json.loads(member_bytes(archive, "build/build.json"))
        patch = member_bytes(archive, "build/velsum.diff")
    require(sha256(patch).hexdigest(), PATCH_SHA, "VELSUM patch SHA-256")
    require(digest(installed), historical["stock"], "installed stock SHA-256")
    require(command_output(["gfortran-16", "--version"]).splitlines()[0],
            historical["compiler"], "GNU Fortran version")
    scripts = {}
    with tarfile.open(M2_ARCHIVE) as archive:
        source = member_bytes(archive, "build-kit/avl3.52.tgz")
        archived_stock = member_bytes(archive, f"build-kit/{RELEASE}/bin/avl")
        require(sha256(archived_stock).hexdigest(), historical["stock"], "M2 archived stock SHA-256")
        require(sha256(source).hexdigest(), historical["stock_archive"], "AVL source archive SHA-256")
        for cwd, log in STAGES.items():
            scripts[cwd] = log_commands(member_bytes(archive, f"build-kit/{log}"))
    link = scripts["bin"][-1]
    require(link[:3], ["gfortran-16", "-o", "avl"], "stock link command")
    velocity_link = historical["link"][:]
    velocity_link[2] = "avl"
    velocity_link[velocity_link.index("@RUN@/build/asetup.o")] = "asetup.o"
    require(link, velocity_link, "M2 stock and M5 link ordering")
    return historical, patch, source, scripts


def normalize_elf(binary, source_path=None):
    image = bytearray(binary.read_bytes())
    sections = command_output(["readelf", "-SW", str(binary)])
    note_offset, note_size = (int(value, 16) for value in re.search(
        r"\.note\.gnu\.build-id\s+NOTE\s+[0-9a-f]+\s+([0-9a-f]+)\s+([0-9a-f]+)", sections).groups())
    require(note_size, 36, "GNU build ID note size")
    require(struct.unpack_from("<III4s", image, note_offset), (4, 20, 3, b"GNU\x00"), "GNU build ID note")
    build_id = image[note_offset + 16:note_offset + 36].hex()
    image[note_offset + 16:note_offset + 36] = bytes(20)
    ranges = [[note_offset + 16, 20]]
    if source_path is not None:
        source_marker = os.fsencode(source_path) + b"\x00"
        require(image.count(source_marker), 1, "embedded VELSUM source path count")
        source_offset = image.index(source_marker)
        image[source_offset:source_offset + len(source_marker)] = bytes(len(source_marker))
        ranges.append([source_offset, len(source_marker) - 1])
    return {
        "build_id": build_id,
        "masked_byte_ranges": ranges,
        "sha256": sha256(image).hexdigest(),
    }


def stock_compiler(prefix):
    driver = prefix / "usr/bin/x86_64-linux-gnu-gfortran-16"
    locations = [prefix / f"usr/{folder}/gcc/x86_64-linux-gnu/16" for folder in ("libexec", "lib")]
    argv = [str(driver), *(f"-B{location}/" for location in locations)]
    require(command_output([*argv, "--version"]).splitlines()[0], STOCK_COMPILER, "stock GNU Fortran version")
    paths = {
        "driver": driver,
        "frontend": Path(command_output([*argv, "-print-prog-name=f951"]).strip()),
        "crtbeginS.o": Path(command_output([*argv, "-print-file-name=crtbeginS.o"]).strip()),
        "crtendS.o": Path(command_output([*argv, "-print-file-name=crtendS.o"]).strip()),
    }
    for name, path in paths.items():
        require(path.resolve().is_relative_to(prefix), True, f"isolated stock toolchain {name}")
    runtime = command_output([*argv, "-print-file-name=libgfortran.so"]).strip()
    require(Path(runtime).resolve(strict=True), Path("/usr/lib/x86_64-linux-gnu/libgfortran.so.5").resolve(strict=True),
            "stock link-time shared Fortran runtime")
    return argv, {name: digest(path) for name, path in paths.items()}


def build(out, installed, historical, patch, source, scripts, prefix):
    stock_driver, stock_tool_hashes = stock_compiler(prefix)
    source_name_length = M5_SOURCE_LENGTH - len(os.fsencode(out)) - len(b"//asetup.f")
    if source_name_length < 3:
        raise ValueError("Use a shorter private output path to match the historical Fortran source-path length")
    source_alias = out / ("src" + "_" * (source_name_length - 3))
    compiled_source = source_alias / "asetup.f"
    require(len(os.fsencode(compiled_source)), M5_SOURCE_LENGTH, "Fortran source-path length")
    out.mkdir(mode=0o700)
    (out / "tmp").mkdir()
    work = out / RELEASE
    elapsed_start = monotonic()
    utc_start = datetime.now(timezone.utc).isoformat()
    with tarfile.open(fileobj=io.BytesIO(source)) as archive:
        members = [member for member in archive if not Path(member.name).name.startswith("._")]
        module = f"{RELEASE}/bin/avl_heap_inc.mod"
        require([member.name for member in members if member.name.endswith(".mod")], [module],
                "prebuilt module in the release")
        archive.extractall(out, members=[member for member in members if member.name != module], filter="data")
    stock_source = work / "src/asetup.f"
    require(digest(stock_source), STOCK_SOURCE_SHA, "stock asetup.f SHA-256")
    bin_dir = work / "bin"
    for glob in STOCK_GLOBS:
        require(list(work.glob(glob)), [], f"prebuilt objects in the release ({glob})")
    execution_env = BASE_ENV | {"TMPDIR": str(out / "tmp"), "HOME": str(out)}
    with (out / "compiler.log").open("wb") as log:
        def run(argv, cwd, **options):
            log.write(f"{cwd}$ {shlex.join(argv)}\n".encode())
            log.flush()
            subprocess.run(argv, cwd=cwd, env=execution_env, check=True, stdout=log,
                           stderr=subprocess.STDOUT, **options)

        for folder, commands in scripts.items():
            for argv in commands:
                if argv[0] == "gfortran-16":
                    argv = stock_driver + argv[1:]
                run(argv, work / folder)
        stock_link_inputs = {name: digest(bin_dir / name) for name in historical["link_inputs"]}
        require(stock_link_inputs, historical["link_inputs"], "every freshly compiled stock link input")
        (out / "stock").mkdir()
        stock = out / "stock/avl"
        shutil.move(bin_dir / "avl", stock)
        stock_normalized = normalize_elf(stock)
        require(digest(stock), historical["stock"], "rebuilt stock ELF SHA-256")

        (out / "velocity").mkdir()
        source_alias.mkdir()
        (out / "velsum.diff").write_bytes(patch)
        shutil.copyfile(stock_source, compiled_source)
        run(["patch", "--batch", "--fuzz=0", str(compiled_source)], bin_dir, input=patch)
        require(digest(compiled_source), historical["source"], "patched asetup.f SHA-256")
        shutil.copyfile(compiled_source, out / "velocity/asetup.f")
        velocity_object = out / "velocity/asetup.o"
        velocity = out / "velocity/avl"
        substitutions = {"@RUN@/build/asetup.f": str(compiled_source),
                         "@RUN@/build/asetup.o": str(velocity_object), "@RUN@/build/avl": str(velocity)}
        for key in ("compile", "link"):
            run([substitutions.get(arg, arg) for arg in historical[key]], bin_dir)

    require({name: digest(bin_dir / name) for name in historical["link_inputs"]}, stock_link_inputs,
            "stock link input hashes after candidate build")
    stock_libraries = runtime_libraries(stock)
    require(runtime_libraries(velocity), stock_libraries, "stock and velocity runtime dependencies")
    require(runtime_libraries(installed), stock_libraries, "installed and rebuilt stock runtime dependencies")
    require(digest(installed), historical["stock"], "installed stock SHA-256 after rebuild")
    normalized = normalize_elf(velocity, compiled_source)
    report = {
        "utc_start": utc_start,
        "elapsed_s": round(monotonic() - elapsed_start, 3),
        "source_archive_sha256": historical["stock_archive"],
        "archives_sha256": {"m2": M2_SHA, "m5": M5_SHA},
        "patch_sha256": PATCH_SHA,
        "stock_asetup_sha256": STOCK_SOURCE_SHA,
        "excluded_upstream_module": module,
        "velocity_asetup_sha256": historical["source"],
        "toolchain": {tool: {"version": command_output([tool, "--version"]).splitlines()[0],
                              "sha256": digest(Path(shutil.which(tool, path=BASE_ENV["PATH"])))}
                      for tool in TOOLS},
        "host": host_identity(),
        "runtime_libraries": stock_libraries,
        "stock_original_build_commands_by_directory": scripts,
        "stock_relink_argv": scripts["bin"][-1],
        "stock_binary_sha256": digest(stock),
        "stock_historical_sha256": historical["stock"],
        "stock_normalized": stock_normalized,
        "stock_fortran": {"version": STOCK_COMPILER, "sha256": stock_tool_hashes},
        "stock_link_inputs_sha256": stock_link_inputs,
        "velocity_compile_argv": historical["compile"],
        "velocity_link_argv": historical["link"],
        "velocity_object_sha256": digest(velocity_object),
        "velocity_binary_sha256": digest(velocity),
        "velocity_historical_sha256": historical["private"],
        "velocity_normalized": normalized,
        "velocity_matches_historical_normalized": normalized["sha256"] == M5_NORMALIZED_SHA,
    }
    (out / "rebuild-evidence.json").write_text(json.dumps(report, indent=2) + "\n")
    require(normalized["sha256"], M5_NORMALIZED_SHA, "velocity ELF after masking M5 source path and GNU build ID")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed", type=Path, required=True, help="Read-only reference stock AVL executable")
    parser.add_argument("--stock-toolchain", type=Path, help="Private extraction of the original stock packages")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--preflight", action="store_true")
    actions.add_argument("--output", type=Path, help="New WSL-native directory outside the checkout")
    args = parser.parse_args()
    installed = args.installed.resolve(strict=True)
    historical, patch, source, scripts = pinned_inputs(installed)
    if args.preflight:
        report = {"host": host_identity(), "historical_compiler": historical["compiler"],
                  "runtime_libraries": runtime_libraries(installed)}
        if args.stock_toolchain is not None:
            _, hashes = stock_compiler(args.stock_toolchain.resolve(strict=True))
            report["stock_fortran"] = {"version": STOCK_COMPILER, "sha256": hashes}
        print(json.dumps(report, indent=2))
        return
    out = args.output.resolve()
    if out.is_relative_to(REPO) or out.is_relative_to("/mnt"):
        parser.error("Place private builds on the WSL filesystem outside the checkout")
    if len(os.sched_getaffinity(0)) != 1:
        parser.error("Bind the rebuild to the reserved logical CPU with taskset")
    if args.stock_toolchain is None:
        parser.error("Supply --stock-toolchain with the original compiler and startup objects")
    build(out, installed, historical, patch, source, scripts, args.stock_toolchain.resolve(strict=True))


if __name__ == "__main__":
    main()
