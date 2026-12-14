"""Compare the implemented strip geometries with the frozen section model."""

import csv
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np

from common import b19_geometry, control_geometry


def compare_at_stations(geometry, y, x_qc, z_qc, chord):
    le, te, _ = geometry.sample(np.asarray(y))
    qc = 0.75*le + 0.25*te
    frozen_chord = np.linalg.norm(te-le, axis=1)
    dq_x = np.asarray(x_qc)-qc[:, 0]
    dq_z = np.asarray(z_qc)-qc[:, 2]
    chord_error = np.asarray(chord)-frozen_chord
    return np.column_stack([qc[:, 0], qc[:, 2], frozen_chord, dq_x, dq_z,
                            np.hypot(dq_x, dq_z), chord_error])


def flow5_xml_centres(geometry, path):
    """Reconstruct the XML's quarter-chord anchors, following WingXfl and Surface."""
    model = ET.parse(path)
    rows = model.findall("./Plane/wing/Sections/Section")
    arc = np.array([float(row.findtext("y_position")) for row in rows])
    chord = np.array([float(row.findtext("Chord")) for row in rows])
    dihedral = np.deg2rad([float(row.findtext("Dihedral")) for row in rows[:-1]])
    x = np.array([float(row.findtext("xOffset")) for row in rows]) + 0.25*chord
    _, y0, z0 = map(float, model.findtext("./Plane/wing/Position").split(","))
    y_rows = y0 + np.r_[0, np.cumsum(np.diff(arc)*np.cos(dihedral))]
    z = z0 + np.r_[0, np.cumsum(np.diff(arc)*np.sin(dihedral))]
    stations = geometry.le[:, 1]
    return stations, tuple(np.interp(stations, y_rows, values) for values in (x, z, chord)), len(rows)


def export_parity(path: Path, cases, strips, bundle: Path, flow5_inputs):
    geometries = {"control": control_geometry(), "b19-bare": b19_geometry(bundle)}
    folders = {folder.name: folder for folder in flow5_inputs}
    records, summaries = [], []

    def collect(case, geometry, y, coordinates, sampling, section_count=None):
        x, z, chord = coordinates
        native = np.column_stack([y, x, z, chord]) * 1000
        differences = compare_at_stations(geometry, y, x, z, chord) * 1000
        id_fields = {k: case.get(k) for k in ("id", "solver", "geometry", "configuration", "half_panels", "stem")}
        id_fields.update(sampling=sampling, xml_section_rows=section_count)
        columns = ("y_mm", "built_qc_x_mm", "built_qc_z_mm", "built_chord_mm",
                   "frozen_qc_x_mm", "frozen_qc_z_mm", "frozen_chord_mm", "qc_x_delta_mm",
                   "qc_z_delta_mm", "qc_error_mm", "chord_delta_mm")
        for row in np.column_stack([native, differences]):
            records.append(dict(id_fields, **dict(zip(columns, row, strict=True))))
        qc_ix = int(np.argmax(differences[:, 5]))
        chord_ix = int(np.argmax(np.abs(differences[:, 6])))
        summaries.append(dict(id_fields, n_stations=len(y), max_qc_error_mm=differences[qc_ix, 5],
                              y_at_max_qc_error_mm=native[qc_ix, 0],
                              chord_delta_at_max_abs_mm=differences[chord_ix, 6],
                              y_at_max_chord_error_mm=native[chord_ix, 0]))

    for case in cases:
        geometry = geometries.get(case["geometry"])
        if (geometry is None or case["alpha_deg"] != 4 or case.get("direction", "up") != "up"
                or case.get("deflection_deg", 0) != 0):
            continue
        run_rows = [r for r in strips.get(case["id"], []) if float(r["y"]) >= 0]
        if run_rows:
            chord = "approx_chord_m" if case["solver"] == "flow5" else "chord_geom_m"
            y, x, z, c = (np.array([float(r[k]) for r in run_rows])
                          for k in ("y", "x_qc", "z_qc", chord))
            sampling = "XML-reconstructed strip centers" if case["solver"] == "flow5" else "native strip centers"
            collect(case, geometry, y, (x, z, c), sampling)
        folder = folders.get(case.get("stem"))
        if folder:
            y, coords, count = flow5_xml_centres(geometry, folder/"plane.xml")
            collect(case, geometry, y, coords, "XML reconstruction at frozen stations", count)
    for name, rows in (("geometry-parity.csv", records), ("geometry-parity-summary.csv", summaries)):
        with (path/name).open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
