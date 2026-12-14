"""Generate a synthetic public light positive control from the archived compact input."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import numpy as np

from planeopt.mvp_candidate import content_hash, read_candidate
from planeopt.mvp_power import catalog_parts


ARCHIVE_REVISION = "fw-runtime-compact"
REVISION = "fw-runtime-compact-light-fixture"
PINNED_HASHES = {
    "candidate.json": "b6db3d4541bcc8e87758f5350043d98b55bdc8727bea582e2e2a7a95b9a70f24",
    "workbook.xlsx": "f4854db82e78084c85cb2b638fbeb6005420da952a168bdfc7d6dcb6a6e3bcbd",
    "intent.yaml": "d90842adfbd93b114326572345cf0b84cbcf73f9cd40ba967861f2fef45dfdd7",
    "catalog": "28dbd225a8d97f9b605de5e93224285e1a9fabf893e410bac32e3cdf44fb87a6",
}
FIXTURE_NOTICE = "Synthetic numerical control. Sampled spar, fit and Converter bindings are software test evidence."
BINDINGS = ("source_revision", "sections_sha256", "definition_sha256", "wingbuilder_commit",
            "datum_offset_xyz_m", "workbook_sha256", "catalog_sha256")


def write_json(path, value):
    data = (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    path.write_bytes(data)
    return content_hash(data)


def trial_spar(geometry):
    # Keep the archived workbook's spar x/z centre and 1.02 m stock length.
    section = geometry.main_rows[geometry.centre_index][1]
    root_station = float(section.le_mm[0])
    halves = {}
    for side, sign in (("left", -1), ("right", 1)):
        halves[side] = dict(
            axis_root_mm=[sign * root_station, 4.366200560703933, -224.7601547299732],
            axis_direction=[-sign, 0., 0.], installed_length_m=.51, centre_socket_engagement_mm=35.,
            required_centre_socket_engagement_mm=30., required_full_diameter_engagement_mm=20.,
            screening=dict(status="inconclusive", issues=[], sampled_wall_margin_mm=0.,
                           sampled_start_cad_x_mm=sign * -45., sampled_end_cad_x_mm=sign * -530.),
        )
    return dict(stock="carbon-tube-6mm", stock_diameter_mm=6., channel_diameter_mm=6.4,
                installed_length_m=1.02, halves=halves, screening=dict(method="sampled_sections", status="inconclusive"))


def sampled_points(rows):
    return np.concatenate([section.skin_mm(np.asarray(section.profile)) for _, section in rows])


def sampled_fit(points):
    extents = np.ptp(points, axis=0).tolist()
    measured_axis = int(np.argmax(extents))
    values = points[:, measured_axis]
    distance = float(np.linalg.norm(points[values.argmax()] - points[values.argmin()]))
    verdict = "sampled_fit" if max(extents) <= 256 else (
        "exceeds_sampled_space_diagonal" if distance > np.sqrt(3) * 256 else "fit_not_found")
    return dict(verdict=verdict, build_volume_mm=[256] * 3, oriented_extents_mm=extents,
                sample_pair_distance_mm=distance)


def add_light_bindings(candidate, source, target, catalog_hash, workbook_hash):
    geometry = candidate.fw_geometry
    manifest = deepcopy(candidate.manifest)
    manifest.update(revision=REVISION, source_revision=REVISION, export_mode="light",
                    workbook_sha256=workbook_hash, catalog_sha256=catalog_hash, fixture_notice=FIXTURE_NOTICE)
    shutil.copyfile(source / "sections.json", target / "sections.json")
    controls = manifest["elevons"]
    definition = json.loads((source / "definition.json").read_bytes())
    definition.update(realized_controls=controls, fixture_notice=FIXTURE_NOTICE)
    manifest["definition_sha256"] = write_json(target / "definition.json", definition)
    manifest["controls_sha256"] = write_json(target / "controls.json", controls)
    converter = manifest["converter_files_sha256"] = {}
    # The reader authenticates these placeholders. They are marked as fixture files.
    for side in ("left", "right"):
        airfoils = f"outer_panel_{side}.airfoils.json"
        curve = f"outer_panel_{side}_s01.sldcrv"
        converter[airfoils] = write_json(target / airfoils, dict(side=side, fixture_notice=FIXTURE_NOTICE))
        data = f"# {FIXTURE_NOTICE} ({side})\n".encode()
        (target / curve).write_bytes(data)
        converter[curve] = content_hash(data)
    center = sampled_points(geometry.main_rows[:geometry.centre_index + 1])
    center_fit = sampled_fit(np.concatenate((center, center * [-1, 1, 1])))
    fin_fit = sampled_fit(sampled_points(geometry.fin_rows))
    analysis = {key: manifest[key] for key in BINDINGS}
    analysis.update(producer="WingBuilder", spar=trial_spar(geometry), fixture_notice=FIXTURE_NOTICE, print_fit=dict(
        method="sampled_sections_and_cap_preview",
        pieces=dict(centre_section=center_fit, tip_fin_left=fin_fit, tip_fin_right=fin_fit),
    ))
    manifest["analysis_sha256"] = write_json(target / "analysis.json", analysis)
    write_json(target / "candidate.json", manifest)


def build_fixture(archive, catalog, destination):
    source = archive / "geometry" / ARCHIVE_REVISION
    candidate = read_candidate(source)
    catalog_hash = content_hash(json.dumps(catalog_parts(catalog), sort_keys=True).encode())
    workbook_hash = content_hash((archive / "workbook.xlsx").read_bytes())
    actual = {
        "candidate.json": candidate.hashes["candidate.json"], "workbook.xlsx": workbook_hash,
        "intent.yaml": content_hash((archive / "intent.yaml").read_bytes()), "catalog": catalog_hash,
    }
    changed = [name for name, digest in actual.items() if digest != PINNED_HASHES[name]]
    if changed:
        raise ValueError(f"Use the archived compact control and matching catalog. Digests differ for {changed}")
    if destination.exists():
        raise FileExistsError(f"Fixture destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        design = Path(directory) / destination.name
        target = design / "geometry" / REVISION
        target.mkdir(parents=True)
        for name in ("intent.yaml", "workbook.xlsx"):
            shutil.copyfile(archive / name, design / name)
        add_light_bindings(candidate, source, target, catalog_hash, workbook_hash)
        light = read_candidate(target)
        if not light.light_inputs_match(workbook_hash, catalog_hash):
            raise ValueError("Generated light fixture is missing its input bindings")
        design.rename(destination)
    return destination / "geometry" / REVISION


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archived_compact_design", type=Path)
    parser.add_argument("historical_catalog", type=Path)
    parser.add_argument("destination_design", type=Path)
    args = parser.parse_args()
    print(build_fixture(args.archived_compact_design, args.historical_catalog, args.destination_design))


if __name__ == "__main__":
    main()
