"""Build the study's offline HTML from the committed evidence. No solvers are launched."""

import argparse
import base64
import csv
import json
from collections import defaultdict
from html import escape
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[2] / "docs/studies/fw3-issue-28"
TARGET = STUDY / "REPORT.html"

# A line style and recorded 4° solve for each representative method or variant.
BASELINES = {
    "Issue LL16": ("LL16", "16 subdivisions per interval", "#9f341b", "", 3.5),
    "Issue AVL": ("AVL", "154 strips/half × 12 chord", "#172c46", "", 3.1),
    "OpenFOAM, 438k": ("SA coarse", "438,042 cells", "#237263", "5 5", 1.9),
    "OpenFOAM, 719k": ("SA fine", "719,232 cells", "#237263", "", 2.4),
    "OpenFOAM with fins, 730k": (
        "SA finned; main-wing bands",
        "729,729 cells",
        "#697582",
        "2 5",
        1.8,
    ),
}
ADAPTERS = {
    "vsm-rib-b19-bare-n32-d0-v9.64944-a4-up": (
        "VSM rib",
        "32 strips/half, one bound vortex",
        "#983f78",
        "",
        2.1,
    ),
    "machupx-nonlinear-b19-bare-n32-d0-v9.64944-a4-up": (
        "Patched MachUpX nonlinear",
        "32 strips/half, one bound vortex",
        "#78500a",
        "",
        2.1,
    ),
    "machupx-linear-b19-bare-n32-d0-v9.64944-a4-up": (
        "Patched MachUpX linear",
        "32 strips/half, one bound vortex",
        "#78500a",
        "7 3",
        2.0,
    ),
    "flow5-thin-inviscid-b19-bare-n28-c8-v9.64944-a4-f5post": (
        "flow5 thin",
        "28 strips/half × 8 chord",
        "#315ed0",
        "4 4",
        2.0,
    ),
    "flow5-thick-xfoil-b19-bare-n28-c8-v9.64944-a4-f5repanel": (
        "flow5 thick + XFOIL",
        "28 strips/half × 8 chord",
        "#315ed0",
        "",
        2.0,
    ),
}


def csv_rows(name):
    with (STUDY / name).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def table(headers, rows, label):
    header = "".join(f'<th scope="col">{escape(value)}</th>' for value in headers)
    body = []
    for row in rows:
        assert len(row) == len(headers), row
        name, *values = row
        key = f'<th scope="row">{escape(str(name))}</th>'
        body.append(f'<tr>{key}{"".join(f"<td>{escape(str(value))}</td>" for value in values)}</tr>')
    return (
        f'<div class="table-scroll" tabindex="0" role="region" aria-label="{escape(label)}">'
        f'<table><caption>{escape(label)}</caption><thead><tr>{header}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def baseline_data():
    binned = csv_rows("baseline/b19-4deg-binned.csv")
    summary = {row["series"]: row for row in csv_rows("baseline/b19-overlay-summary.csv")}
    for name, style in BASELINES.items():
        points = [
            (float(row["left_mm"]), float(row["right_mm"]), float(row[name]))
            for row in binned
        ]
        assert abs(sum(load for _, _, load in points) - float(summary[name]["main_bands_N"])) < 1e-6
        yield style, points, tuple(
            float(summary[name][key])
            for key in ("total_N", "centre_50_percent", "centre_150_percent")
        )


def adapter_data():
    summaries = {row["id"]: row for row in csv_rows("adapters/smoke-4deg.csv")}
    binned = defaultdict(list)
    for row in csv_rows("adapters/b19-25mm-runs.csv"):
        if row["id"] in ADAPTERS:
            binned[row["id"]].append(
                (float(row["left_mm"]), float(row["right_mm"]), float(row["lift_n"]))
            )
    for name, style in ADAPTERS.items():
        summary = summaries[name]
        assert summary["status"] == "ok" and float(summary["alpha_deg"]) == 4
        assert len(binned[name]) == 38, (name, len(binned[name]))
        assert abs(sum(load for _, _, load in binned[name]) - float(summary["strip_lift_n"])) < 1e-6
        yield (
            style,
            sorted(binned[name]),
            (
                float(summary["lift_n"]),
                100 * float(summary["center_50_share"]),
                100 * float(summary["center_150_share"]),
            ),
        )


def overlay(cases):
    def x(span_mm):
        return 65 + (span_mm + 475) * 0.86

    def y(force_n):
        return 249 - force_n * 1700

    items = [
        '<svg viewBox="0 0 910 307" class="overlay" role="img" aria-labelledby="span-title span-desc">',
        '<title id="span-title">B19 lift per span band at 4°</title>',
        '<desc id="span-desc">A common scale compares ten representative traces. Lifting line has '
        'a large trough through the centre where the other traces concentrate lift. The data '
        'table following the plot records total and central lift shares.</desc>',
        f'<rect x="{x(-150):.1f}" y="35" width="{x(150) - x(-150):.1f}" height="225" fill="#e6eef0"/>',
        f'<rect x="{x(-50):.1f}" y="35" width="{x(50) - x(-50):.1f}" height="225" fill="#cddde1"/>',
        '<g fill="#3f5360" font-size="13" font-family="system-ui, sans-serif">',
        '<text x="14" y="22">Lift per band (N)</text>',
        '<text x="473.5" y="22" text-anchor="middle">Centre bands ±50 mm / ±150 mm</text>',
    ]
    for value in (0, 0.03, 0.06, 0.09, 0.12):
        items.extend(
            [
                f'<line x1="65" y1="{y(value):.1f}" x2="882" y2="{y(value):.1f}" stroke="#9babb1" '
                f'stroke-width="{1.2 if value == 0 else 0.7}"/>',
                f'<text x="54" y="{y(value) + 4:.1f}" text-anchor="end">{value:.2f}</text>',
            ]
        )
    for value in (-450, -300, -150, 0, 150, 300, 450):
        items += [
            f'<line x1="{x(value):.1f}" y1="260" x2="{x(value):.1f}" y2="267" stroke="#536871"/>',
            f'<text x="{x(value):.1f}" y="283" text-anchor="middle">{value}</text>',
        ]
    items += ['<text x="473.5" y="302" text-anchor="middle">Span station (mm)</text>', "</g>"]
    # Draw LL last so the trace stays legible where the outer curves bunch up.
    for (name, _, color, dash, width), points, _ in cases[1:] + cases[:1]:
        path = []
        for left, right, lift in points:
            path.append(f'{"M" if not path else "L"}{x(left):.2f} {y(lift):.2f}H{x(right):.2f}')
        items.append(
            f'<path d="{" ".join(path)}" fill="none" stroke="{color}" stroke-width="{width}" '
            f'stroke-dasharray="{dash}" stroke-linejoin="round"><title>{escape(name)}</title></path>'
        )
    items.append("</svg>")
    legend = []
    for (name, _, color, dash, width), _, _ in cases:
        swatch = (
            f'<svg width="33" height="11" viewBox="0 0 33 11" aria-hidden="true">'
            f'<line x1="0" x2="33" y1="6" y2="6" stroke="{color}" stroke-width="{width}" '
            f'stroke-dasharray="{dash}"/></svg>'
        )
        legend.append(f'<li>{swatch}<span>{escape(name)}</span></li>')
    return "\n".join(items) + '<ul class="legend">' + "".join(legend) + "</ul>"


def fx_table():
    refs = {
        (round(float(row["Re_MAC"]), -3), row["branch"], row["quantity"]): float(row["thesis"])
        for row in csv_rows("tunnel/ananda-4deg-numeric-crosscheck.csv")
    }
    cases = {
        "Tunnel ascending": [tuple(refs[re, "up", key] for key in ("CL", "CD", "Cm")) for re in (80000, 100000)],
        "Tunnel descending": [tuple(refs[re, "down", key] for key in ("CL", "CD", "Cm")) for re in (80000, 100000)],
    }
    study_cases = {
        "LL (true size)": {},
        "AVL (true size, inviscid)": {},
        "VSM rib": {},
        "Patched MachUpX nonlinear": {},
        "Patched MachUpX linear": {},
        "flow5 thin inviscid": {},
        "flow5 thick + XFOIL": {},
    }
    for row in csv_rows("tunnel/ananda-full-size-predictions.csv"):
        case = "LL (true size)" if row["solver"] == "LL" else "AVL (true size, inviscid)"
        study_cases[case][int(row["Re_MAC"])] = (row["CL"], row["CD"], row["Cm"])
    for row in csv_rows("adapters/followup/ananda-solves.csv"):
        label = {
            ("vsm", "rib"): "VSM rib",
            ("machupx", "nonlinear"): "Patched MachUpX nonlinear",
            ("machupx", "linear"): "Patched MachUpX linear",
            ("flow5", "thin-inviscid"): "flow5 thin inviscid",
            ("flow5", "thick-xfoil"): "flow5 thick + XFOIL",
        }[row["solver"], row["configuration"]]
        assert row["status"] == "ok", row["id"]
        study_cases[label][int(row["reynolds"])] = (row["cl"], row["cd"], row["cm"])
    for case, points in study_cases.items():
        cases[case] = [points[80000], points[100000]]

    sa = json.loads((STUDY / "cfd/fx63137-holdout-score.json").read_text(encoding="utf-8"))
    for comparison in sa["cfd_comparisons"]:
        true_scale = abs(comparison["scale_relative_to_test"] - 1) < 1e-6
        label = f'OpenFOAM SA, {"true size" if true_scale else "6/7 size"} ({comparison["cells"]:,} cells)'
        prediction = tuple(comparison["branches"]["up"][key]["cfd"] for key in ("CL", "CD", "CM"))
        cases[label] = [("", "", ""), prediction]

    rows = []
    for label, pairs in cases.items():
        values = []
        for point in pairs:
            cl, cd, cm = point
            values.extend(
                f"{float(value):.5f}" if value != "" else ""
                for value in (cl, cd if "inviscid" not in label else "", cm)
            )
        rows.append((label, *values))
    return table(
        ("Source", "80k CL", "80k CD", "80k Cm", "100k CL", "100k CD", "100k Cm"),
        rows,
        "FX 63-137 AR4 at 4° · total CD and quarter-chord Cm",
    )


def png(name):
    return "data:image/png;base64," + base64.b64encode((STUDY / name).read_bytes()).decode("ascii")


def render():
    cases = list(baseline_data()) + list(adapter_data())
    return Template((HERE / "report.html.template").read_text(encoding="utf-8")).substitute(
        b19_overlay=overlay(cases),
        b19_table=table(
            ("Solver", "Resolution", "Lift (N)", "Within ±50 mm", "Within ±150 mm"),
            (
                (name, mesh, f"{lift:.3f}", f"{inner:.2f}%", f"{centre:.2f}%")
                for (name, mesh, *_), _, (lift, inner, centre) in cases
            ),
            "B19 solver output at 4° · integral lift and central shares",
        ),
        fx_table=fx_table(),
        naca_png=png("tunnel/naca-tunnel-loading-slope.png"),
        w7_png=png("baseline/b19-w7-utilization.png"),
        cruise_png=png("cruise/b19-drag-versus-lift.png"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the checked-in HTML without writing")
    args = parser.parse_args()
    html = render()
    if args.check:
        if not TARGET.is_file() or TARGET.read_text(encoding="utf-8") != html:
            parser.exit(1, f"Generated report is stale: {TARGET}\n")
    else:
        TARGET.write_text(html, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()

