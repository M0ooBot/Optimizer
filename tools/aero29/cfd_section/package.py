"""Package the native inputs and selected solver outputs needed to audit a result."""

import argparse
import gzip
import json
from pathlib import Path
import tarfile


def selected(case, final):
    files = [case / name for name in ("mh45-c-grid-input.dat", "run.json", "log.checkMesh")]
    files.extend(sorted(case.glob("log.foamRun*")))
    if (case / "run-segments.json").exists():
        files.append(case / "run-segments.json")
    dictionaries = [case / name for name in ("0", "system", "constant", "postProcessing")]
    for directory in (*dictionaries, *sorted(case.glob("initial-system*"))):
        files.extend(sorted(path for path in directory.rglob("*") if path.is_file()
                            and "polyMesh" not in path.parts))
    for name in ("wallShearStress", "yPlus", "gammaInt", "ReThetat"):
        field = case / str(final) / name
        if field.exists():
            files.append(field)
    if not any(path.name == "wallShearStress" for path in files):
        raise ValueError(f"Missing terminal wall shear in {case}")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("case", type=Path, nargs="+")
    args = parser.parse_args()
    with args.output.open("wb") as file, gzip.GzipFile(filename="", mode="wb", fileobj=file, mtime=0) as zipped:
        with tarfile.open(mode="w", fileobj=zipped) as archive:
            for case in sorted(args.case):
                run = json.loads((case / "run.json").read_text())
                final = run["setup"]["stopping"]["iteration_limit"]
                for path in selected(case, final):
                    name = f"{case.name}/{path.relative_to(case).as_posix()}"
                    info = tarfile.TarInfo(name)
                    info.size = path.stat().st_size
                    with path.open("rb") as source:
                        archive.addfile(info, source)


if __name__ == "__main__":
    main()
