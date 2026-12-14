"""Build the study's offline HTML from the committed evidence. No solvers are launched."""

import argparse
import base64
import csv
import json
from collections import defaultdict
from hashlib import sha256
from html import escape
from math import isclose, isfinite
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


FX_REYNOLDS = (80000, 100000)
FX_DIMENSIONS = (0.0889, 0.3556, 0.03161284)
FX_QUANTITIES = ("CL", "CD", "Cm")
FX_BRANCHES = {"up": "Tunnel ascending", "down": "Tunnel descending"}
FX_RUNS = {"0433aj": (80000, 80001.7), "0434aj": (100000, 100001.3)}
FX_BASELINE_CASES = {
    "LL": "LL (true size)",
    "AVL": "AVL (true size, inviscid)",
}
FX_ADAPTER_CASES = {
    ("vsm", "rib"): "VSM rib",
    ("machupx", "nonlinear"): "Patched MachUpX nonlinear",
    ("machupx", "linear"): "Patched MachUpX linear",
    ("flow5", "thin-inviscid"): "flow5 thin inviscid",
    ("flow5", "thick-xfoil"): "flow5 thick + XFOIL",
}
FX_CFD_CASES = {
    "fx63137-alpha-4": ("6/7 size", 6 / 7, 100000),
    "true-scale-fx63137-alpha-4": ("true size", 1, 100000),
    "true-scale-re80-fx63137-alpha-4": ("true size", 1, 80000),
}


def unique_fx(records, key, value):
    if key in records:
        raise ValueError(f"Duplicate FX reference or solution: {key}")
    records[key] = value


def fx_number(value):
    result = float(value)
    if not isfinite(result):
        raise ValueError(f"Non-finite FX value: {value}")
    return result


def fx_dimensions(chord, span, area, scale=1):
    inputs = tuple(map(fx_number, (chord, span, area)))
    test_chord, test_span, test_area = FX_DIMENSIONS
    expected = (scale * test_chord, scale * test_span, scale**2 * test_area)
    if not all(isclose(a, b, abs_tol=1e-9) for a, b in zip(inputs, expected)):
        raise ValueError(f"FX dimensions do not match scale {scale}: {inputs}")


def fx_reynolds(value, valid=FX_REYNOLDS):
    actual = fx_number(value)
    for re in valid:
        if abs(actual - re) <= 0.01:
            return re
    raise ValueError(f"Unexpected FX simulation Reynolds number: {value}")


def fx_references():
    values = {}
    for row in csv_rows("tunnel/ananda-4deg-numeric-crosscheck.csv"):
        run, branch, quantity = row["run"], row["branch"], row["quantity"]
        if run not in FX_RUNS or branch not in FX_BRANCHES or quantity not in FX_QUANTITIES:
            raise ValueError(f"Unexpected FX measurement identity: {(run, branch, quantity)}")
        re, measured_re = FX_RUNS[run]
        if float(row["alpha_deg"]) != 4 or float(row["Re_MAC"]) != measured_re:
            raise ValueError(f"FX measurement condition differs from the indexed run: {row}")
        unique_fx(values, (branch, re, quantity), fx_number(row["thesis"]))
    return values


def fx_prediction(row, quantities, inviscid):
    status = row["status"].strip()
    if status == "ok":
        return tuple(
            "" if inviscid and index == 1 else fx_number(row[key])
            for index, key in enumerate(quantities)
        )
    if not status:
        raise ValueError(f"FX solver result has no status: {row}")
    return (f"Unscored ({status})", "", "")


def fx_solver_predictions():
    results = {}
    for row in csv_rows("tunnel/ananda-full-size-predictions.csv"):
        solver = row["solver"]
        re = fx_reynolds(row["Re_MAC"])
        if (solver not in FX_BASELINE_CASES or row["model"] != "CHK-STD-1"
                or row["case"] != f"Ananda-{re}-full-size" or float(row["alpha_deg"]) != 4):
            raise ValueError(f"Unexpected FX baseline case: {row}")
        if row["status"] == "ok":
            fx_dimensions(row["c_ref_m"], row["b_ref_m"], row["s_ref_m2"])
            if json.loads(row["xyz_ref_m"]) != [0.022225, 0.0, 0.0]:
                raise ValueError(f"Unexpected FX baseline moment datum: {row['xyz_ref_m']}")
        unique_fx(
            results,
            (FX_BASELINE_CASES[solver], re),
            fx_prediction(row, FX_QUANTITIES, inviscid=solver == "AVL"),
        )

    contour = sha256((STUDY / "cfd/fx63137-ananda-coordinates.csv").read_bytes()).hexdigest()
    for row in csv_rows("adapters/followup/ananda-solves.csv"):
        solver = (row["solver"], row["configuration"])
        re = fx_reynolds(row["reynolds"])
        if (solver not in FX_ADAPTER_CASES or row["comparison"] != "retrospective"
                or float(row["alpha_deg"]) != 4
                or row["source_profile_sha256"] != contour):
            raise ValueError(f"Unexpected FX adapter case: {row}")
        if row["status"] == "ok":
            fx_dimensions(row["chord_m"], row["span_m"], row["area_m2"])
            if not isclose(float(row["quarter_chord_m"]), 0.022225):
                raise ValueError(f"Unexpected FX adapter moment datum: {row['quarter_chord_m']}")
        unique_fx(
            results,
            (FX_ADAPTER_CASES[solver], re),
            fx_prediction(row, ("cl", "cd", "cm"), inviscid=solver == ("flow5", "thin-inviscid")),
        )
    return results


def fx_cfd_score(score, references, rows, mesh):
    if score["run"] not in FX_RUNS:
        raise ValueError(f"Unexpected measured run in FX CFD score: {score['run']}")
    nominal_re, measured_re = FX_RUNS[score["run"]]
    if fx_number(score["re_experiment"]) != measured_re:
        raise ValueError("The Reynolds number in the FX CFD score differs from its measured run")
    for comparison in score["cfd_comparisons"]:
        name = comparison["case"]
        if name not in FX_CFD_CASES:
            raise ValueError(f"Unexpected scored FX CFD case: {name}")
        size, scale, expected_re = FX_CFD_CASES[name]
        data = json.loads((STUDY / "cfd" / f"{name}.json").read_text(encoding="utf-8"))
        conditions, geometry = data["conditions"], data["reference"]
        chord = geometry["chord_m"]
        span = 2 * geometry["semispan_m"]
        fx_dimensions(chord, span, geometry["area_m2"], scale)
        re = fx_reynolds(conditions["speed_m_s"] * chord / conditions["kinematic_viscosity_m2_s"])
        if (
            data["case"] != name or conditions["alpha_deg"] != 4
            or re != nominal_re or re != expected_re
            or not data["openfoam"].startswith("14-")
            or not isclose(comparison["reynolds"], re, abs_tol=0.01)
            or not isclose(comparison["chord_m"], chord)
            or not isclose(comparison["span_m"], span)
            or not isclose(comparison["scale_relative_to_test"], scale)
            or comparison["cells"] != data["mesh_quality"]["cells"]
        ):
            raise ValueError(f"FX CFD score and reduced case metadata differ: {name}")
        values = tuple(fx_number(data["terminal"][key.lower()]) for key in FX_QUANTITIES)
        for branch in FX_BRANCHES:
            for key, value in zip(FX_QUANTITIES, values):
                scored = comparison["branches"][branch][key.upper()]
                if not isclose(scored["cfd"], value) or not isclose(
                    scored["experiment"], references[branch, re, key], abs_tol=1e-8
                ):
                    raise ValueError(f"FX CFD coefficient or reference mismatch: {(name, branch, key)}")
        grid = data["input_sha256"]["constant/polyMesh/points"]
        if comparison.get("point_grid_sha256", grid) != grid:
            raise ValueError(f"FX CFD score and reduced-case mesh hashes differ: {name}")
        settings = (
            grid,
            data["input_sha256"]["constant/geometry/wing.stl"],
            comparison["cells"],
            conditions["kinematic_viscosity_m2_s"],
            conditions["density_kg_m3"],
        )
        if mesh.setdefault(size, settings) != settings:
            raise ValueError(f"FX CFD cases grouped at {size} do not share mesh, geometry and fluid")
        unique_fx(rows, (size, re), (f"OpenFOAM SA, {size} ({comparison['cells']:,} cells)", values))


def fx_cfd_predictions(references):
    score_dir = STUDY / "cfd"
    scores = [score_dir / "fx63137-holdout-score.json"]
    adjacent_re = score_dir / "fx63137-re80-holdout-score.json"
    if adjacent_re.is_file():
        scores.append(adjacent_re)
    rows, mesh = {}, {}
    for path in scores:
        fx_cfd_score(json.loads(path.read_text(encoding="utf-8")), references, rows, mesh)
    return rows


def fx_table(references, cfd):
    predictions = fx_solver_predictions()
    rows = []
    missing = ("Missing", "", "")
    unscored = ("No recorded solve", "", "")

    def format_row(label, points):
        values = [f"{item:.5f}" if isinstance(item, float) else item for point in points for item in point]
        return (label, *values)

    for branch, label in FX_BRANCHES.items():
        rows.append(format_row(label, (
            tuple(references[branch, re, key] for key in FX_QUANTITIES)
            for re in FX_REYNOLDS
        )))
    for label in (*FX_BASELINE_CASES.values(), *FX_ADAPTER_CASES.values()):
        rows.append(format_row(label, (
            predictions.get((label, re), missing) for re in FX_REYNOLDS
        )))
    for size in ("6/7 size", "true size"):
        case = [cfd[size, re] for re in FX_REYNOLDS if (size, re) in cfd]
        if case:
            label, _ = case[0]
            rows.append(format_row(label, (
                cfd.get((size, re), (label, unscored))[1] for re in FX_REYNOLDS
            )))
        else:
            rows.append(format_row(f"OpenFOAM SA, {size}", (unscored, unscored)))
    return table(
        ("Source", "80k CL", "80k CD", "80k Cm", "100k CL", "100k CD", "100k Cm"),
        rows,
        "FX 63-137 AR4 at 4° · total CD and quarter-chord Cm",
    )


def fx_same_grid_note(references, cfd):
    keys = tuple(("true size", re) for re in FX_REYNOLDS)
    if not all(key in cfd for key in keys):
        return ""
    (_, low), (_, high) = (cfd[key] for key in keys)
    model_delta = high[0] - low[0]
    up, down = (references[branch, 80000, "CL"] for branch in FX_BRANCHES)
    errors = sorted((low[0] - up, low[0] - down))
    observed_up = references["up", 100000, "CL"] - up
    observed_down = references["down", 100000, "CL"] - down
    fraction = model_delta / ((observed_up + observed_down) / 2)
    return (
        '<p>On the identical true-size mesh, changing speed from Re 80k to 100k changed '
        f'SA lift from {low[0]:.4f} to {high[0]:.4f} CL '
        f'(<strong>{model_delta:+.4f}</strong> compared with measured changes of '
        f'<strong>{observed_up:+.4f} ascending and {observed_down:+.4f} descending</strong>), '
        f'about {fraction:.0%} of the measured lift rise. '
        f'The 80k SA result exceeds measured CL by {errors[0]:.3f}–{errors[1]:.3f}. '
        '<a href="cfd/fx63137-re80-holdout-score.json">80k scores and same-grid comparison</a></p>'
    )


def coarse_neutral_point():
    directory = STUDY / "cfd"
    comparisons = json.loads((directory / "comparison.json").read_text(encoding="utf-8"))
    coarse = comparisons.get("finned_b19_coarse_neutral_pitch_secant")
    if not coarse:
        return ""
    avl = json.loads((directory / "b19-finned-12ms-avl.json").read_text(encoding="utf-8"))
    reference = avl["neutral_pitch_secant"]
    key = "neutral_point_body_normal_force_aft_m"
    np_mm = coarse[key] * 1000
    fine = comparisons["finned_b19_neutral_pitch_secant"]
    shift_mm = abs(fine[key] - coarse[key]) * 1000
    delta_mac = (
        coarse["static_margin_body_normal_force"] - reference["static_margin_body_normal_force"]
    ) * 100
    return (
        f"The 588,775-cell SA secant gives {np_mm:.3f} mm, "
        f"{shift_mm:.3f} mm from the original grid and {abs(delta_mac):.2f}% MAC "
        f"{'aft' if delta_mac > 0 else 'forward'} of AVL. Both neutral-point differences "
        "are inside the 3% MAC review band."
    )


def companion_table():
    methods = {
        ("AVL", "inviscid"): "AVL",
        ("LL", "native"): "Lifting line (LL)",
        ("VSM", "rib"): "VSM rib",
        ("MachUpX", "nonlinear"): "Patched MachUpX nonlinear",
        ("MachUpX", "linear"): "Patched MachUpX linear",
        ("flow5", "thick-xfoil"): "flow5 thick + XFOIL",
        ("flow5", "thin-inviscid"): "flow5 thin inviscid",
        ("AVL+NF", "streamwise"): "AVL Trefftz + NeuralFoil",
    }
    quantities = (("fixed alpha", "CL"), ("matched CL", "CD"), ("fixed alpha", "Cm"))
    scores = {}
    for row in csv_rows("companion/fx-attached-overview.csv"):
        method = row["solver"], row["configuration"]
        if method in methods:
            key = method, (row["comparison"], row["quantity"]), fx_reynolds(row["reynolds"])
            unique_fx(scores, key, row)

    def pair(method, quantity):
        values = []
        for re in FX_REYNOLDS:
            row = scores[method, quantity, re]
            valid, attempted = int(row["valid"]), int(row["attempted"])
            if valid:
                error = f'{fx_number(row["MAE"]):.5f}'
                values.append(f"{error} ({valid}/{attempted})" if valid < attempted else error)
            else:
                values.append("—")
        return " / ".join(values)

    return table(
        ("Method", "CL at fixed angle", "Total CD at matched lift", "Cm at fixed angle"),
        ((label, *(pair(method, quantity) for quantity in quantities)) for method, label in methods.items()),
        "FX 63-137 attached sweep · mean absolute error at Re 80k / 100k",
    )


def png(name):
    return "data:image/png;base64," + base64.b64encode((STUDY / name).read_bytes()).decode("ascii")


def render():
    cases = list(baseline_data()) + list(adapter_data())
    reference = fx_references()
    sa = fx_cfd_predictions(reference)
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
        fx_table=fx_table(reference, sa),
        companion_table=companion_table(),
        companion_png=png("companion/fx-companion.png"),
        fx_same_grid=fx_same_grid_note(reference, sa),
        coarse_neutral_point=coarse_neutral_point(),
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
