"""Compare pinned WingBuilder conventional-tail diagnostics through MCP."""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import mvp_geometry_spike as archive

REPO = Path(__file__).resolve().parents[1]
DESIGN = "sae-adv-2027"
REVISIONS = ("plain", "curl")


def prepare_design(design: Path, wingbuilder: Path, converter: Path) -> None:
    from planeopt.mvp_candidate import content_hash

    (design / "geometry").mkdir(parents=True)
    for name in ("workbook.xlsx", "intent.yaml"):
        shutil.copyfile(REPO / "designs" / DESIGN / name, design / name)

    with TemporaryDirectory(prefix="mvp-archive-") as scratch:
        staging = Path(scratch)
        source = staging / "wingbuilder"
        profiles = staging / "converter"
        archive.extract(
            wingbuilder, archive.WINGBUILDER, source, "src/planeopt",
            archive.PLAIN_PARENT, archive.CURL_PARENT, archive.CURL_RECIPE,
            archive.CURL_BASELINE, archive.CURL_STEP, "aircraft/phase0_sd7037/curves",
        )
        archive.extract(converter, archive.CONVERTER, profiles, "src")
        # WingBuilder and the Optimizer both import as planeopt.
        subprocess.run(
            [sys.executable, str(Path(archive.__file__).resolve()), "--source",
             str(source), str(profiles), str(staging), "25", "5"],
            check=True,
        )
        sampled = json.loads((staging / "sections.json").read_bytes())
        wing_steps = {"plain": staging / "plain.step", "curl": source / archive.CURL_STEP}
        for revision in REVISIONS:
            candidate = design / "geometry" / revision
            candidate.mkdir()
            sections = json.dumps({"wing": sampled[revision], "tail": sampled["tail"]},
                                  allow_nan=False).encode("utf-8")
            (candidate / "sections.json").write_bytes(sections)
            step_hashes = {}
            for surface, step in (("wing", wing_steps[revision]), ("tail", staging / "tail.step")):
                step_bytes = step.read_bytes()
                (candidate / f"{surface}.step").write_bytes(step_bytes)
                step_hashes[surface] = content_hash(step_bytes)
            manifest = {
                "schema_version": 1,
                "revision": revision,
                "source_revision": archive.WINGBUILDER,
                "converter_revision": archive.CONVERTER,
                "purpose": "Archived conventional-tail diagnostic",
                "sections_sha256": content_hash(sections),
                "step_sha256": step_hashes,
                "wing_key": "wing",
                "tail_key": "tail",
                "tail_type": "conventional",
                "datum_offset_xyz_m": [0, 0, 0],
            }
            (candidate / "candidate.json").write_text(
                json.dumps(manifest, indent=2) + "\n", encoding="utf-8",
            )


async def compare(designs: Path) -> Path:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "planeopt.mvp_server", "--designs-root", str(designs),
              "--catalog", str(REPO / "data" / "catalog")],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as client:
            await client.initialize()

            async def call(tool, **arguments):
                result = await client.call_tool(tool, {"design_folder": DESIGN, **arguments})
                if result.isError or result.structuredContent is None:
                    raise RuntimeError(f"{tool}: {result.content}")
                return result.structuredContent

            evaluations = []
            for revision in REVISIONS:
                result = await call("evaluate_candidate", candidate_revision=revision)
                evaluations.append(result["run_id"])
            comparison = await call("compare_candidates", evaluation_ids=evaluations)
    return Path(comparison["html"]).resolve(strict=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wingbuilder", type=Path, required=True, help="Local WingBuilder clone")
    parser.add_argument("--converter", type=Path, required=True, help="Local Airfoil Converter clone")
    parser.add_argument("--output", type=Path, required=True, help="New directory for fixtures and runs")
    args = parser.parse_args()
    output = args.output.resolve()
    wingbuilder = args.wingbuilder.resolve()
    converter = args.converter.resolve()
    if any(output.is_relative_to(repo) for repo in (wingbuilder, converter)):
        parser.error("--output must be outside both source clones")
    try:
        output.mkdir(parents=True)
    except FileExistsError:
        parser.error(f"--output already exists: {output}")
    designs = output / "designs"
    prepare_design(designs / DESIGN, wingbuilder, converter)
    print(asyncio.run(compare(designs)))


if __name__ == "__main__":
    main()
