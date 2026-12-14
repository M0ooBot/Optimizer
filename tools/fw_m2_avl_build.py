"""Build identical-stock verification, diagnostic stock and alternate link executables."""

import argparse
from hashlib import sha256
import json
import re
import shutil
from pathlib import Path
import shlex
import subprocess

from tools.fw_successor_benchmark import SOURCE_AVL_SHA256, digest


def elf_load_image(path):
    """Bind mapped section addresses, sizes and data, except the GNU build ID."""
    image = path.read_bytes()
    sections = subprocess.check_output(["readelf", "-SW", path], text=True)
    pattern = re.compile(r"^\s*\[\s*\d+\]\s+(\S+)\s+(\S+)\s+([a-f0-9]+)\s+([a-f0-9]+)\s+"
                         r"([a-f0-9]+)\s+[a-f0-9]+\s+(\S+)\s", re.M)
    return {
        name: [kind, address, length,
               None if kind == "NOBITS" else sha256(image[int(offset, 16):int(offset, 16) + int(length, 16)]).hexdigest()]
        for name, kind, address, offset, length, flags in pattern.findall(sections)
        if "A" in flags and name != ".note.gnu.build-id"
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_build", type=Path, help="Directory with avl.log and original AVL build")
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", choices=("openblas", "velsum-o3"))
    args = parser.parse_args()
    wrapper = Path(__file__).resolve().with_name("fw_m2_avl_profile.c")
    build_bin = args.stock_build.resolve() / "AVL3.52rel09032025/bin"
    link_lines = [line for line in (args.stock_build / "avl.log").read_text().splitlines()
                  if line.startswith("gfortran-16 -o avl ")]
    line, = link_lines
    command = shlex.split(line)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)

    def run(*arguments):
        subprocess.run(arguments, check=True, cwd=build_bin)

    def link(arm, additional=(), *, substitution=None):
        destination = output / arm / "avl"
        destination.parent.mkdir(exist_ok=True)
        cmd = [command[0], "-o", str(destination),
               *((substitution or {}).get(argument, argument) for argument in command[3:]), *additional]
        run(*cmd)
        return dict(path=str(destination), argv=cmd, sha256=digest(destination),
                    libraries=subprocess.check_output(["ldd", destination], text=True))

    stock = link("stock")
    installed = Path(shutil.which("avl")).resolve()
    if digest(installed) != SOURCE_AVL_SHA256:
        raise ValueError("The installed stock executable changed")
    load_image = elf_load_image(installed)
    if len(load_image) < 20 or elf_load_image(Path(stock["path"])) != load_image:
        raise ValueError("The relink did not reproduce the installed allocated ELF sections")
    stock["installed_sha256"] = SOURCE_AVL_SHA256
    stock["same_loaded_sections_except_build_id"] = load_image
    objects = [item for item in command[3:] if item.endswith((".o", ".a"))]
    identity = dict(build_log_sha256=digest(args.stock_build / "avl.log"),
                    source_sha256=digest(args.stock_build / "avl3.52.tgz"),
                    compiler=subprocess.check_output([command[0], "--version"], text=True).splitlines()[0],
                    stock=stock, link_inputs_sha256={item: digest(build_bin / item) for item in objects})
    if args.candidate == "openblas":
        openblas = Path("/usr/lib/x86_64-linux-gnu/libopenblas.so.0")
        identity["openblas_sha256"] = digest(openblas)
        identity["candidate"] = link("candidate", substitution={"matrix-lapacksubs.o": str(openblas)})
    elif args.candidate == "velsum-o3":
        source = "../src/asetup.f"
        compile_line, = [line for line in (args.stock_build / "avl.log").read_text().splitlines()
                         if line.startswith("gfortran-16 -c ") and line.endswith(source)]
        argv = shlex.split(compile_line)
        argv[argv.index("-O")] = "-O3"
        setup_object = output / "asetup-o3.o"
        run(*argv, "-o", str(setup_object))
        identity["modified_input"] = dict(source_sha256=digest(build_bin / source),
                                          argv=argv + ["-o", str(setup_object)], sha256=digest(setup_object))
        identity["candidate"] = link("candidate", substitution={"asetup.o": str(setup_object)})
    else:
        profile_object = output / "profile.o"
        run("cc", "-O2", "-c", str(wrapper), "-o", str(profile_object))
        identity["profile_source_sha256"] = digest(wrapper)
        identity["profile"] = link("profile", (str(profile_object), "-Wl,--wrap=dgetrf_", "-Wl,--wrap=dgetrs_",
                                                "-Wl,--wrap=vvor_", "-Wl,--wrap=velsum_", "-Wl,--wrap=aero_"))
    (output / ("candidate.json" if args.candidate else "profile.json")).write_text(json.dumps(identity, indent=2))


if __name__ == "__main__":
    main()
