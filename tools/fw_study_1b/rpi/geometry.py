"""Geometry-only reconstruction of the five Neal et al. Figure 2 planforms."""

from argparse import ArgumentParser
import csv
import gzip
import json
from pathlib import Path

import numpy as np

from ..geometry.fixtures import (
    GeometryRows, asb_plane, adapter_geometry, canonical_bytes, sha, solver_geometry_checks,
)

MEAN_CHORD = .127
SEMISPAN = .254
RE = 247_500
CONDITIONS = {
    "rpi_1_0": (1., 0., 0., 0.),
    "rpi_1_30": (1., 30., 30., 30.),
    "rpi_0269_0": (.269, 0., -8.2, -30.),
    "rpi_0269_30": (.269, 30., 23.4, 0.),
    "rpi_0269_35p8": (.269, 35.8, 30., 8.2),
}
VARIANTS = ("nominal", "te_sweep_rounding")
PAPER_SHA = "c85663d29bc2341c7d0d859622ec5ed1767aa6f28444ee49fdd8fca6aecc4cc6"
RHO = 1.1828451563007547
NU = 1.5330881413253555e-5


def naca0015():
    """Nominal symmetric four-digit thickness law with open trailing edge."""
    x = (1. - np.cos(np.linspace(0., np.pi, 241))) / 2.
    half = 5. * .15 * (.2969 * np.sqrt(x) - .1260 * x - .3516 * x**2 + .2843 * x**3 - .1015 * x**4)
    return np.c_[np.r_[x[::-1], x[1:]], np.r_[half[::-1], -half[1:]]]


def planform(specimen, variant):
    ratio, le_sweep, _, te_sweep = CONDITIONS[specimen]
    if variant == "nominal":
        c_root = 2. * MEAN_CHORD / (1. + ratio)
        c_tip = ratio * c_root
    elif variant == "te_sweep_rounding":
        dc = SEMISPAN * (np.tan(np.deg2rad(te_sweep)) - np.tan(np.deg2rad(le_sweep)))
        c_root, c_tip = MEAN_CHORD - dc / 2., MEAN_CHORD + dc / 2.
    else:
        raise ValueError(f"Unknown RPI geometry choice {variant}")
    y = np.array([0., SEMISPAN])
    chord = np.array([c_root, c_tip])
    qc = np.c_[y * np.tan(np.deg2rad(le_sweep)) + chord / 4., y, np.zeros(2)]
    return GeometryRows(y, qc, np.tile([1., 0., 0.], (2, 1)), np.tile([0., 0., 1.], (2, 1)),
                        chord, np.tile(naca0015(), (2, 1, 1)), (None, None))


def rpi_fixture(specimen, variant, paper_sha):
    nominal = planform(specimen, "nominal")
    row = planform(specimen, variant)
    taper = nominal.chord[1] / nominal.chord[0]
    mac = 2. * nominal.chord[0] / 3. * (1. + taper + taper**2) / (1. + taper)
    geo = row.payload()
    fixture = dict(
        case=specimen, geometry_variant=variant, geometry_sha256=sha(canonical_bytes(geo)), geometry=geo,
        specimen_id=specimen, source_pdf_sha256=paper_sha, validation_scope="retrospective RPI spatial diagnostic",
        axes="x aft, y right, z up, SI", mirror_assumption="reflection at wing-root plane",
        s_ref_m2=2. * SEMISPAN * MEAN_CHORD, c_ref_m=mac, b_ref_m=2. * SEMISPAN,
        semispan_m=SEMISPAN, centre_y_m=None, control_y_m=None, hinge_fraction=None,
        incidence_convention="positive nose up, nominal reported geometric model angle",
        control_command_deg=0., moment_reference_xyz_m=nominal.qc[0].tolist(),
        rho_kg_m3=RHO, nu_m2_s=NU, re_mean_chord=RE, mean_chord_m=MEAN_CHORD,
        speed_ms=RE * NU / MEAN_CHORD,
    )
    return fixture, row


def load_rpi_fixture(path, specimen, variant="nominal"):
    if specimen not in CONDITIONS or variant not in VARIANTS:
        raise ValueError(f"Unknown RPI geometry {specimen}/{variant}")
    with gzip.open(Path(path) / f"{specimen}--{variant}.json.gz", "rt", encoding="utf-8") as stream:
        fixture = json.load(stream)
    if (fixture["specimen_id"] != specimen or fixture["geometry_variant"] != variant
            or fixture["geometry_sha256"] != sha(canonical_bytes(fixture["geometry"]))):
        raise ValueError(f"RPI fixture hash mismatch for {specimen}/{variant}")
    return fixture


def ab_plane(path, specimen, variant="nominal"):
    return asb_plane(load_rpi_fixture(path, specimen, variant))


def angle(edge):
    return np.rad2deg(np.arctan2(edge[1, 0] - edge[0, 0], edge[1, 1] - edge[0, 1]))


def audit(paper, fixtures, output):
    pdf_sha = sha(paper.read_bytes())
    if pdf_sha != PAPER_SHA:
        raise ValueError("Unexpected Neal et al. source PDF")
    fixtures.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    manifest = {}
    for specimen, published in CONDITIONS.items():
        for variant in VARIANTS:
            fixture, shape = rpi_fixture(specimen, variant, pdf_sha)
            (fixtures / f"{specimen}--{variant}.json.gz").write_bytes(
                gzip.compress(canonical_bytes(fixture), compresslevel=6, mtime=0)
            )
            geo = adapter_geometry(fixture)
            result = solver_geometry_checks(shape, fixture)
            manifest[f"{specimen}--{variant}"] = dict(
                geometry_sha256=fixture["geometry_sha256"], **result,
                geometry_area_m2=shape.projected_area, s_ref_m2=geo.area,
                c_ref_m=geo.mac, b_ref_m=geo.b_ref, re_mean_chord=RE, speed_ms=fixture["speed_ms"],
                moment_reference_xyz_m=fixture["moment_reference_xyz_m"],
            )
            n = planform(specimen, "nominal")
            for y in np.linspace(0., SEMISPAN, 33):
                tip_fraction = y / SEMISPAN
                row = dict(
                    specimen=specimen, geometry_variant=variant, y_m=y, published_taper=published[0],
                    published_le_sweep_deg=published[1], published_qc_sweep_deg=published[2],
                    figure2_te_sweep_deg=published[3],
                    table1_te_sweep_deg=8.3 if specimen == "rpi_0269_35p8" else published[3],
                    reconstructed_taper=shape.chord[1] / shape.chord[0],
                    reconstructed_le_sweep_deg=angle(shape.le),
                    reconstructed_qc_sweep_deg=angle(shape.qc),
                    reconstructed_te_sweep_deg=angle(shape.te),
                    root_qc_x_m=shape.qc[0, 0], tip_le_apex_offset_m=shape.le[-1, 0],
                    tip_qc_x_m=shape.qc[-1, 0], tip_te_apex_offset_m=shape.te[-1, 0],
                    twist_deg=0.,
                )
                for name in ("le", "te", "qc"):
                    edge, base = getattr(shape, name)[:, 0], getattr(n, name)[:, 0]
                    row[f"{name}_x_m"] = np.interp(tip_fraction, [0., 1.], edge)
                    row[f"delta_{name}_x_from_nominal_mm"] = 1000. * np.interp(
                        tip_fraction, [0., 1.], edge - base,
                    )
                row["chord_m"] = row["te_x_m"] - row["le_x_m"]
                rows.append(row)
    params = dict(
        **dict(source_pdf_sha256=pdf_sha, reference_planes=manifest),
        source="Neal et al., arXiv:2308.12442, Table 1 p. 2, Figs. 1 and 2 pp. 3–4",
        chord_definition="mean geometric chord 127 mm", tip_geometry="specified planform, as-built cap/finish unknown",
        wall_idealization="mirror, omitting physical fence and wall boundary layer",
        naca_0015=dict(nominal=naca0015().tolist(), finite_te_gap_over_c=float(naca0015()[0, 1] -
                                                                          naca0015()[-1, 1])),
    )
    (output / "rpi-cases.json").write_text(json.dumps(params, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (output / "rpi-geometry-stations.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    plot_geometry(output)


def plot_geometry(output):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    import aerosandbox as asb
    from tools.aero29.sections.contour import kulfan_in_original_frame

    fig, axes = plt.subplots(2, 3, figsize=(11, 6.8), layout="constrained")
    for ax, (name, (taper, sweep, _, _)) in zip(axes.flat, CONDITIONS.items()):
        for variant, label, color, ls in (
            ("nominal", "Mean chord + taper", "#18678f", "-"),
            ("te_sweep_rounding", "Fig. 2 edge sweeps", "#a14c14", "--"),
        ):
            form = planform(name, variant)
            outline = np.vstack([form.le, form.te[::-1], form.le[:1]]) * 1000.
            ax.plot(outline[:, 1], outline[:, 0], ls=ls, color=color, label=label)
            ax.plot(form.y * 1000, form.qc[:, 0] * 1000, ls=":", color=color, alpha=.6)
        ax.grid(alpha=.2)
        ax.set(title=f"LE sweep {sweep:g}°, taper {taper:g}",
               xlabel="Span from wall (mm)", ylabel="Aft from root LE (mm)", aspect="equal")
    axes[0, 0].legend(loc="upper left", fontsize=8)
    ax = axes[1, 2]
    analytical = naca0015()
    fitted, _ = kulfan_in_original_frame(asb.Airfoil(coordinates=analytical), points_per_side=241)
    ax.plot(*analytical.T, color="#18678f", label="Nominal NACA 0015")
    ax.plot(*fitted.coordinates.T, color="#a14c14", ls="--", label="NeuralFoil contour fit")
    ax.grid(alpha=.2)
    ax.set(title="Section input and fit", xlabel="x/c", ylabel="z/c", aspect="equal")
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.85), fontsize=8)
    fig.savefig(output / "rpi-geometry.png", dpi=155, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--paper", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    audit(args.paper, args.fixtures, args.output)
