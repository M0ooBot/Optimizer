"""Build the M4 worker against the hash-pinned Study 2 flow5 libraries."""

import argparse
from hashlib import sha256
from pathlib import Path
from subprocess import check_output, run

SOURCE_REVISION = "498394f34520513bb110a0d7a21c230f97ae943b"
STUDY_SOURCES = {
    "worker.cpp": "de436078b50e119d6239111cb764d687fb58ab72bd32e86f01e78ba534f9fa69",
    "CMakeLists.txt": "38a7e6d63a8ede08944235eb78305ecae8b3ea1a830dd580e3e13be43a01c8ac",
}
LIBRARIES = {
    "flow5-lib/libflow5-lib.so": "3d65efa4be4b4830cb6bd8df85d22e4d69a73ef2b7bf1e8d6bba64b5e0e8c5e0",
    "flow5-io-lib/libflow5-io-lib.so": "662e3509f0fd28200a15bf4c09b2316e2b045d63270c9cca72d4d8c23bca3b58",
    "XFoil-lib/libXFoil.so": "42904e5b307dfffc5c5f7f3204bf3f5825a91f9995d47ce144eabb08fb5660dc",
}


def verify(path, expected):
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Unpinned flow5 artifact {path}")


def build(study, source, libraries, output):
    if check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip() != SOURCE_REVISION:
        raise ValueError("Unexpected upstream flow5 revision")
    for file, digest in LIBRARIES.items():
        verify(libraries / file, digest)
    pinned = study / "tools/fw_study_2/flow"
    for file, digest in STUDY_SOURCES.items():
        verify(pinned / file, digest)
    output.mkdir()
    files = output / "src"
    files.mkdir()
    (files / "CMakeLists.txt").write_bytes((pinned / "CMakeLists.txt").read_bytes())
    code = (pinned / "worker.cpp").read_text()
    budget = 'require(foils.size() < 11, "foil budget exceeded");'
    location = '    summary["export_seconds"] = elapsed(start);'
    if code.count(budget) != 1 or code.count(location) != 1:
        raise ValueError("Cannot locate flow5 worker patch locations")
    code = code.replace(budget, budget.replace("< 11", "< 64"))
    code = code.replace(location, '#include "fw_m4_flow_mesh.inc"\n' + location)
    mesh = Path(__file__).with_name("fw_m4_flow_mesh.inc")
    (files / mesh.name).write_bytes(mesh.read_bytes())
    (files / "worker.cpp").write_text("#include <fstream>\n" + code)
    run(["cmake", "-S", files, "-B", output / "worker", "-G", "Ninja",
         f"-DFLOW5_SOURCE={source}", f"-DFLOW5_BUILD={libraries}", "-DCMAKE_BUILD_TYPE=Release"], check=True)
    run(["cmake", "--build", output / "worker", "--parallel", "2"], check=True)
    print(output / "worker/fw2_flow5_worker")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("study", "source", "libraries", "output"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    build(args.study, args.source, args.libraries, args.output)
