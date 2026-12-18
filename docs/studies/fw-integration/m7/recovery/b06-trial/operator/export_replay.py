"""Re-export both pinned B06 geometry revisions without changing their archived inputs."""

import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from math import atan2, degrees, isclose
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic


HERE = Path(__file__).resolve().parent
VERIFIER = HERE.parent / "example" / "verify_example.py"
CONVERTER = "d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105"


def load_verifier():
    spec = spec_from_file_location("b06_example_verifier", VERIFIER)
    verifier = module_from_spec(spec)
    spec.loader.exec_module(verifier)
    return verifier


def checkout(path, expected, paths):
    command = ("/usr/bin/git", "-C", str(path))
    commit = subprocess.check_output((*command, "rev-parse", "HEAD"), text=True).strip()
    dirty = subprocess.check_output((*command, "status", "--porcelain", "--untracked-files=all", "--", *paths))
    if commit != expected or dirty:
        raise ValueError(f"Pin or source cleanliness changed at {path}")


def nominal(source):
    rows = json.loads((source / "sections.json").read_bytes())["outer_panel"]

    def incidence(frame):
        _, y, z = frame["chord_axis"]
        return -degrees(atan2(y, -z))

    return dict(root_incidence_deg=incidence(rows[0][1]), tip_incidence_deg=incidence(rows[-1][1]),
                semispan_mm=rows[-1][0], root_le_mm=rows[0][1]["le_mm"],
                root_chord_mm=rows[0][1]["chord_mm"], tip_chord_mm=rows[-1][1]["chord_mm"])


def replay(args):
    verifier = load_verifier()
    root = args.example.resolve(strict=True)
    builder = args.builder.resolve(strict=True)
    converter = args.converter.resolve(strict=True)
    output = args.output.resolve()
    edited = args.edited_parameters.resolve(strict=True)
    if output.is_relative_to(root) or output.is_relative_to(builder) or output.is_relative_to(converter):
        raise ValueError("Use a fresh output directory outside the example and both checkout trees")
    verifier.verify(root, edited)
    checkout(builder, verifier.BUILDER, ("src", "tools", "pyproject.toml", "uv.lock", "runs/winglet-b/tip/stress-combined/st_dat"))
    checkout(converter, CONVERTER, ("src", "pyproject.toml", "uv.lock"))
    workbook = root / "designs/flying-wing-1/workbook.xlsx"
    catalog = root / "catalog"
    output.mkdir(mode=0o700)
    (output / "source").mkdir()
    (output / "delivery").mkdir()
    os.chdir(builder)
    sys.path.insert(0, str(builder / "src"))
    from planeopt.fw_bundle import create_revision, export_revision

    records = {}
    for revision, parameters, washout in (("b06", root / "parameters/b06.parameters.json", 2.5),
                                          ("b06m7", edited, 3.5)):
        source = output / "source" / revision
        delivery = output / "delivery" / revision
        started = monotonic()
        create_revision(source, json.loads(parameters.read_bytes()), converter)
        export_revision(source, delivery, converter, workbook, catalog, mode="light")
        elapsed = monotonic() - started
        verifier.verify_export(delivery, revision, washout)
        candidate = json.loads((delivery / "candidate.json").read_bytes())
        shape = nominal(source)
        if not (isclose(shape["root_incidence_deg"], 0, abs_tol=1e-7)
                and isclose(shape["tip_incidence_deg"], -washout, abs_tol=1e-7)
                and isclose(shape["semispan_mm"], 452, abs_tol=1e-7)):
            raise ValueError(f"Unexpected source incidence or semispan for {revision}")
        records[revision] = dict(washout_deg=washout, elapsed_s=elapsed, nominal_outer_panel=shape,
                                 fin=candidate["tip_fin"], sections_sha256=candidate["sections_sha256"],
                                 candidate_sha256=verifier.CANDIDATES[revision])
    verifier.verify(root, edited)
    with (output / "audit.json").open("x", encoding="utf-8") as stream:
        json.dump(dict(wingbuilder_commit=verifier.BUILDER, converter_commit=CONVERTER, revisions=records),
                  stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("example", "builder", "converter", "edited-parameters", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    try:
        replay(parser.parse_args())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"B06 geometry replay held. {error}\n")


if __name__ == "__main__":
    main()
