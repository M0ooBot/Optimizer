"""Check the tunnel wings of the issue #28 study against their reports, as solved, and rerun corrected decks.

    PYTHONPATH=src:. .venv/bin/python docs/studies/tunnel-geometry-audit/audit.py AVL WORK [FLOW5_TOOL]

AVL is the pinned 3.52 executable. WORK must not exist. FLOW5_TOOL is the output of fw-flow5-pitch/flow5/build.sh;
without it the flow5 rows are left out. Writes checks.csv, reruns.csv and reruns-fx.csv beside this file.

The printed numbers below were read from the page images of NACA TN 2284 (Hopkins, 1951) and AIAA 2012-3026.
"""

import csv
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
STUDY = "7ee65fea58c91c74c5b9592afe211769bf32a6ea:docs/studies/fw3-issue-28/"
FT = 0.3048
ALPHAS = (-6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14)

# TN 2284 fig. 2 table: model, b/2, S/2, tip chord, root chord, MAC (ft, ft2); table II: Reynolds number.
PRINTED = {
    0: ("E", 2.17, 2.73, 1.078, 1.487, 1.294, 1.49e6),
    35: ("D", 2.40, 3.39, 1.281, 1.843, 1.579, 1.82e6),
    45: ("C", 2.59, 3.96, 1.300, 2.088, 1.725, 1.99e6),
    -30: ("D", 2.53, 3.74, 1.359, 1.907, 1.648, 1.90e6),
    -40: ("C", 2.76, 4.46, 1.381, 2.190, 1.795, 2.01e6),
}
# The same table, unswept rows: b/2, root chord and tip chord of the model each swept wing is made from.
UNSWEPT = {"E": (2.17, 1.487, 1.078), "D": (2.71, 1.587, 1.078), "C": (3.33, 1.587, 0.949)}
# Fig. 6, A = 3.4, aerodynamic centre in percent MAC, read here at 500 dpi. dCm/dCL = 0.25 - ac.
AC = {0: 22.6, 35: 25.6, 45: 29.3, -30: 26.5, -40: 27.9}


def archived(path):
    return subprocess.run(["git", "show", STUDY + path], cwd=HERE, capture_output=True, check=True).stdout


def table(path):
    return list(csv.DictReader(io.StringIO(archived(path).decode())))


# ---------------------------------------------------------------- the wing the report describes


def section():
    """NACA 64(1)-212 as archived (UIUC file): x stations with upper and lower ordinates."""
    points = np.array(
        [line.split() for line in archived("tunnel/n64212.dat").decode().splitlines()[2:] if line.strip()], float
    )
    return points[:26], points[26:]


def outline(sweep, tip_aft=0.6, extra=0.0):
    """Fig. 2: unswept planform with its second-degree tip, in (x aft of the quarter-chord line, distance along it)."""
    span, root, tip = UNSWEPT[PRINTED[sweep][0]]
    taper, end = (root - tip) / span, span + extra
    sides, t = [], np.linspace(0, 1, 401)[:, None]
    for fraction, run in ((-0.25, 0.4 * tip), (0.75, -tip_aft * tip)):

        def edge(s):
            return np.array([fraction * (root - taper * s), s])  # noqa: B023

        a, b = edge(end - 0.2 * tip), edge(end)
        sides.append(np.vstack([edge(-1.5), (1 - t) ** 2 * a + 2 * t * (1 - t) * b + t * t * (b + [run, 0])]))
    return np.vstack([sides[0], sides[1][::-1]]), root


def crossing(polygon, y):
    a, b = polygon, np.roll(polygon, -1, 0)
    hit = (a[:, 1] > y) != (b[:, 1] > y)
    a, b = a[hit], b[hit]
    x = a[:, 0] + (y - a[:, 1]) * (b - a)[:, 0] / (b - a)[:, 1]
    return x.min(), x.max()


def turned(points, sweep, root, back=False):
    """Rotation about the point at 38% of the unswept root chord, which is 13% behind the quarter-chord line."""
    a = np.radians(-sweep if back else sweep)
    pivot = np.array([0.13 * root, 0])
    return (points - pivot) @ np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) + pivot


def report_wing(sweep, section_rule="held", **tip):
    """Streamwise stations and contours (metres; unit chord) of the report's wing, cut from the surface.

    The report puts the section perpendicular to the quarter-chord line, so each streamwise cut crosses sections of
    different chord. It does not say how the rounded tip is shaped in thickness. section_rule sets that:
    'held' keeps the last full streamwise section to the tip, 'cut' shrinks the normal section with the rounded
    planform and cuts that surface, 'scaled' is the archive's shortcut everywhere, ordinates times cos(sweep).
    """
    flat, root = outline(sweep, **tip)
    wing = turned(flat, sweep, root)
    end = wing[:, 1].max()
    corner = min(turned(flat[[1]], sweep, root)[0, 1], turned(flat[[-2]], sweep, root)[0, 1])
    y = np.r_[np.linspace(0, 0.98 * corner, 5), corner + (end - corner) * np.sin(np.linspace(0, 0.5 * np.pi, 16))]
    y[-1] = end * 0.9995
    upper, lower = section()
    x = 0.5 * (1 - np.cos(np.linspace(0, np.pi, 61)))
    rows, contours = [], []
    for station in y:
        le, te = crossing(wing, station)
        faces = []
        for ordinates in (upper, lower):
            if section_rule == "scaled":
                z = np.interp(x, *ordinates.T) * np.cos(np.radians(sweep))
            else:
                line = turned(np.column_stack([le + x * (te - le), np.full(len(x), station)]), sweep, root, back=True)
                z = []
                for position, along in line:
                    a, b = crossing(flat, min(along, flat[:, 1].max() - 1e-9))
                    z.append((b - a) * np.interp((position - a) / (b - a), *ordinates.T) / (te - le))
            faces.append(np.array(z))
        rows.append((le, station, te - le))
        if section_rule == "held" and station > corner:
            contours.append(contours[-1])
        else:
            contours.append(np.vstack([np.column_stack([x, faces[0]])[::-1], np.column_stack([x, faces[1]])[1:]]))
    rows = np.array(rows)
    rows[:, 0] -= rows[0, 0]
    return FT * rows, contours


# ---------------------------------------------------------------- measures of any station list


def thickness_camber(contour):
    nose = int(np.argmin(contour[:, 0]))
    x = np.linspace(0.001, 0.999, 999) * (contour[[0, -1], 0].mean() - contour[nose, 0]) + contour[nose, 0]
    top, bottom = np.interp(x, *contour[nose::-1].T), np.interp(x, *contour[nose:].T)
    return float((top - bottom).max()), float(0.5 * (top + bottom)[np.argmax(abs(top + bottom))])


def planform(rows, contours):
    """Integrals of the piecewise linear planform, one side."""
    y = np.unique(np.r_[np.linspace(0, rows[-1, 1], 20001), rows[:, 1]])
    le, chord = np.interp(y, rows[:, 1], rows[:, 0]), np.interp(y, rows[:, 1], rows[:, 2])
    area = np.trapezoid(chord, y)
    tc, camber = thickness_camber(contours[0])
    return dict(
        half_area_m2=area,
        semispan_m=rows[-1, 1],
        root_chord_m=rows[0, 2],
        quarter_chord_centroid_m=np.trapezoid((le + 0.25 * chord) * chord, y) / area,
        mean_square_chord_m=np.trapezoid(chord**2, y) / area,
        le_sweep_deg=np.degrees(np.arctan2(rows[1, 0] - rows[0, 0], rows[1, 1] - rows[0, 1])),
        root_t_c=tc,
        root_camber=camber,
    )


def printed_trapezoid(sweep):
    """Quarter-MAC position behind the root leading edge, two ways, both from the report's own numbers (m).

    The table's b/2 equals the furthest tip point, but its tip chord and MAC belong to the shorter trapezoid whose
    area equals the wing's (fig. 2, area I = area II). 'equal area' uses that trapezoid; 'table b/2' stretches it.
    """
    _, semispan, half_area, tip, root, mac, _ = PRINTED[sweep]
    span, chord, end = UNSWEPT[PRINTED[sweep][0]]
    taper, a = (chord - end) / span, np.radians(sweep)
    le = np.tan(a + np.arctan(0.25 * taper))
    out = {}
    for name, width in (("equal area", 2 * half_area / (root + tip)), ("table b/2", semispan)):
        y = width / 3 * (root + 2 * tip) / (root + tip)
        out[name] = FT * (le * y + 0.25 * mac)
    return out


# ---------------------------------------------------------------- AVL


def read_deck(folder):
    """Reference values and the starboard stations AVL is given, with the contours in its AFIL files."""
    text = (folder / "wing.avl").read_text()
    lines = [line for line in text.splitlines() if line.strip()]

    def after(tag):
        return [float(v) for v in lines[next(i for i, s in enumerate(lines) if s.startswith(tag)) + 1].split()[:3]]

    surface = text.split("SURFACE")[1]
    rows, contours, claf, ainc, z = [], [], [], [], []
    for block in surface.split("SECTION")[1:]:
        numbers = [s for s in block.splitlines() if s.strip() and not s.startswith("#")]
        le_x, le_y, le_z, chord, angle = (float(v) for v in numbers[0].split()[:5])
        rows.append((le_x, le_y, chord))
        z.append(le_z)
        ainc.append(angle)
        claf.append(float(re.search(r"CLAF\s+(\S+)", block)[1]))
        contours.append(np.loadtxt(folder / re.search(r"AFIL\s+(\S+)", block)[1], skiprows=1))
    return dict(
        s=after("#Sref")[0],
        c=after("#Sref")[1],
        b=after("#Sref")[2],
        ref=after("#Xref"),
        symmetry=after("#IYsym"),
        rows=np.array(rows),
        contours=contours,
        claf=claf,
        ainc=ainc,
        z=z,
        surfaces=text.count("SURFACE"),
        chordwise=int(re.search(r"#Nchordwise.*\n(\d+)", text)[1]),
    )


def write_deck(folder, rows, contours, reference, claf):
    """Full-span deck: 12 cosine chordwise panels and 96 spanwise panels a side, as in the archive."""
    folder.mkdir(parents=True)
    count = np.maximum(1, np.round(96 * np.diff(rows[:, 1]) / rows[-1, 1]).astype(int))
    area, chord, span, x_ref = reference
    text = f"{folder.name}\n0.0\n0 0 0.0\n{area} {chord} {span}\n{x_ref} 0.0 0.0\n0.0\n"
    text += "SURFACE\nwing\n12 1.0\nYDUPLICATE\n0.0\n"
    for i, ((x, y, c), contour) in enumerate(zip(rows, contours, strict=True)):
        np.savetxt(folder / f"wing.avl.af{i}", contour, fmt="%.7f", header="cut", comments="")
        factor = 1 + 0.77 * thickness_camber(contour)[0] if claf == "deck" else 1.0
        text += f"SECTION\n{x:.8f} {y:.8f} 0.0 {c:.8f} 0.0 {count[min(i, len(count) - 1)]} 0.0\n"
        text += f"AFIL\nwing.avl.af{i}\nCLAF\n{factor}\n"
    (folder / "wing.avl").write_text(text)


def solve(avl, folder, mach=0.0, alphas=ALPHAS):
    keys = "plop\ng\n\nload wing.avl\noper\n"
    if mach:
        keys += f"m\nmn {mach}\n\n"
    for angle in alphas:
        keys += f"a a {angle}\nx\nft\nft{angle}.txt\n"
    run = subprocess.run([avl], input=keys + "\nquit\n", cwd=folder, text=True, capture_output=True, timeout=600)
    (folder / "log.txt").write_text(run.stdout)
    rows = []
    for angle in alphas:
        output = (folder / f"ft{angle}.txt").read_text()
        rows.append(
            [angle] + [float(re.search(name + r"\s*=\s*(\S+)", output)[1]) for name in ("CLtot", "CDtot", "Cmtot")]
        )
    return np.array(rows).T


def moved(result, dx, dz=0.0):
    """Moment about a point dx further aft and dz higher, in chords. Forces from wind to body axes; nose up positive."""
    alpha, cl, cd, cm = result
    a = np.radians(alpha)
    return cm + dx * (cl * np.cos(a) + cd * np.sin(a)) - dz * (cd * np.cos(a) - cl * np.sin(a))


def slopes(alpha, cl, cm):
    fit = (alpha >= -2) & (alpha <= 6)
    return np.polyfit(alpha[fit], cl[fit], 1)[0], np.polyfit(cl[fit], cm[fit], 1)[0]


# ---------------------------------------------------------------- flow5


def flow5_request(source, folder, viscous_off=False):
    """An archived request, limited to what the audited worker accepts: relative names, inviscid, five angles."""
    folder.mkdir(parents=True)
    shutil.copytree(source / "foils", folder / "foils")
    shutil.copy(source / "plane.xml", folder)
    polar = next(p for p in source.glob("*.xml") if p.stem not in ("plane", "probe"))
    text = polar.read_text()
    if viscous_off:
        text = text.replace("<Is_Viscous_Analysis>true", "<Is_Viscous_Analysis>false")
    (folder / polar.name).write_text(text)
    foils = "".join(f"<Foil_File_Name>{p.name}</Foil_File_Name>" for p in sorted((folder / "foils").iterdir()))
    angles = "0,8,2" if viscous_off else "-2,6,2"
    (folder / "probe.xml").write_text(
        f"<xflscript version='1.0'><Plane_analysis><Foil_Dat_Files>{foils}</Foil_Dat_Files><Plane_Definition_Files>"
        f"<Plane_File_Name>plane.xml</Plane_File_Name></Plane_Definition_Files><Plane_Analysis_Files><Analysis_File_Name>"
        f"{polar.name}</Analysis_File_Name></Plane_Analysis_Files><Plane_Analysis_Data><T12_Range>{angles}</T12_Range>"
        f"</Plane_Analysis_Data></Plane_analysis></xflscript>"
    )


def flow5_deck(folder, rows, contours, x_ref):
    """Put another wing with the same number of stations into a prepared request."""
    tree = ET.parse(folder / "plane.xml")
    parts = tree.getroot().findall(".//Section")
    for part, (x, y, c), contour in zip(parts, rows, contours, strict=True):
        part.find("y_position").text, part.find("Chord").text, part.find("xOffset").text = (
            f"{v:.12g}" for v in (y, c, x)
        )
        name = part.find("Right_Side_FoilName").text
        np.savetxt(folder / "foils" / f"{name}.dat", contour, fmt="%.9f", header=name, comments="")
    tree.write(folder / "plane.xml")
    polar = next(p for p in folder.glob("*.xml") if p.stem not in ("plane", "probe"))
    polar.write_text(re.sub(r"<CoG>[^<]*", f"<CoG>{x_ref},0.0,0.0", polar.read_text()))


def flow5(tool, folder):
    env = dict(os.environ, XDG_CONFIG_HOME=str(folder / "config"), FW_EXPORT_DOUBLETS="1")
    for line in (tool / "env.sh").read_text().splitlines():
        env.update(item.split("=", 1) for item in line.removeprefix("export ").split())
    with (folder / "log.txt").open("wb") as log:
        subprocess.run(
            [tool / "worker-audit/build/fw2_flow5_worker", folder],
            cwd=folder,
            env=env,
            check=True,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    lines = next((folder / "native").glob("*/*.csv")).read_text().splitlines()
    head = next(i for i, line in enumerate(lines) if line.lstrip().startswith("Ctrl"))
    names = [name.strip() for name in lines[head].split(",")]
    data = [
        dict(zip(names, map(float, filter(str.strip, line.split(","))), strict=False))
        for line in lines[head + 1 :]
        if line.strip()
    ]
    # A refused mesh is still exported, without operating points.
    return (
        np.array([[p["α (°)"], p["CL"], p["CD_induced"], p["Cm"]] for p in data]).T if data else None,
        np.loadtxt(folder / "doublets.csv", delimiter=",", usecols=range(11)),
    )


def mesh_measures(mesh):
    """Planform, thickness and camber of the starboard wing from the triangles flow5 solved."""
    side, points = mesh[:, 0], mesh[:, 2:].reshape(-1, 3, 3)
    keep = (side == 1) & (points[:, :, 1].mean(1) > 0)
    flat = points[keep][:, :, :2]
    u, v = flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0]
    top, bottom = (np.unique(points[(side == s)].reshape(-1, 3).round(9), axis=0) for s in (1, -1))
    y = np.unique(top[top[:, 1] >= -1e-9, 1].round(7))
    rows = np.array(
        [(row[:, 0].min(), value, np.ptp(row[:, 0])) for value in y for row in [top[abs(top[:, 1] - value) < 1e-6]]]
    )
    faces = [face[abs(face[:, 1] - y[0]) < 1e-6] for face in (top, bottom)]
    faces = [face[np.argsort(face[:, 0])][:, [0, 2]] / rows[0, 2] for face in faces]
    contour = np.vstack([faces[0][::-1], faces[1][1:]])
    return dict(planform(rows, [contour]), triangle_half_area_m2=0.5 * abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum())


# ---------------------------------------------------------------- the audit


def main():
    avl, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    tool = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else None
    work.mkdir()
    for name in ("naca", "ananda"):
        with tarfile.open(fileobj=io.BytesIO(archived(f"tunnel/{name}-raw.tar.gz"))) as archive:
            archive.extractall(work / name, filter="data")
    zipfile.ZipFile(io.BytesIO(archived("adapters/sweeps/native-logs-and-inputs.zip"))).extractall(
        work / "flow5-archive"
    )
    datum = {row["case"]: row for row in table("tunnel/naca-pitch-datum-correction.csv")}
    readings = list(csv.DictReader((HERE / "readings.csv").open()))
    checks, reruns, waiting, pool = [], [], [], ThreadPoolExecutor(6)

    def check(case, quantity, printed, source, report, avl_value, flow5_value="", note=""):
        def number(v):
            return f"{v:.5g}" if isinstance(v, (float, np.floating)) else v

        checks.append(
            dict(
                case=case,
                quantity=quantity,
                printed=number(printed),
                source=source,
                report_wing=number(report),
                avl_solved=number(avl_value),
                flow5_solved=number(flow5_value),
                note=note,
            )
        )

    def score(sweep, case, method, geometry, moment_point, result, shift, x_ref):
        if hasattr(result, "result"):
            result = result.result()
        alpha, cl, _, _ = result
        cm = moved(result, shift)
        lift, pitch = slopes(alpha, cl, cm)
        marks = [r for r in readings if r["case"] == case]
        seen = np.array([(float(r["CL"]), float(r["Cm"])) for r in marks]).reshape(-1, 2)
        old = np.array([r["in_archive"] == "yes" for r in marks])
        covered = len(seen) and cl[0] <= seen[:, 0].min() and cl[-1] >= seen[:, 0].max()
        error = np.interp(seen[:, 0], cl, cm) - seen[:, 1] if covered else None
        reruns.append(
            dict(
                case=case,
                method=method,
                geometry=geometry,
                moment_point=moment_point,
                x_ref_m=f"{x_ref:.6f}",
                dCL_dalpha=f"{lift:.5f}",
                dCm_dCL=f"{pitch:.5f}",
                dCm_dCL_error=f"{pitch - 0.25 + AC[sweep] / 100:.5f}",
                Cm_at_CL_0p3=f"{np.interp(0.3, cl, cm):.5f}",
                mean_Cm_error="" if error is None else f"{error[old].mean():.4f}",
                mean_abs_Cm_error="" if error is None else f"{abs(error[old]).mean():.4f}",
                mean_abs_Cm_error_all_marks="" if error is None else f"{abs(error).mean():.4f}",
            )
        )

    for sweep in (0, 35, 45, -30, -40):
        case = f"TN2284-forward{-sweep}" if sweep < 0 else f"TN2284-{sweep:02d}"
        model, semispan, half_area, tip, root, mac, reynolds = PRINTED[sweep]
        reference = (2 * half_area * FT**2, mac * FT, 2 * semispan * FT)
        rows, contours = report_wing(sweep)
        wing = planform(rows, contours)
        point = printed_trapezoid(sweep)
        if sweep >= 0:
            folder = work / f"naca/naca-models/{case}-avl"
            deck = read_deck(folder)
            solved = planform(deck["rows"], deck["contours"])
            x_used = float(datum[case]["x_corrected_m"])
            mesh = {}
            if tool:
                request = work / f"flow5/{case}-archived"
                flow5_request(work / f"flow5-archive/naca-broad-audited/flow5-{case}-thick-inviscid", request)
                result, triangles = flow5(tool, request)
                mesh = mesh_measures(triangles)
                if result is not None:
                    waiting.append((sweep, case, "flow5 thick 28x8", "archived", "archived", result, 0.0, x_used))

            def get(key):
                return mesh.get(key, "")

            check(case, "Sref_m2", reference[0], "fig. 2 table, 2 x S/2", 2 * wing["half_area_m2"], deck["s"])
            check(
                case,
                "Cref_m",
                reference[1],
                "fig. 2 table, MAC",
                wing["mean_square_chord_m"],
                deck["c"],
                note="the printed MAC is that of the equal-area trapezoid, not of the rounded outline",
            )
            check(case, "Bref_m", reference[2], "fig. 2 table, 2 x b/2", 2 * wing["semispan_m"], deck["b"])
            check(
                case,
                "half_area_m2",
                half_area * FT**2,
                "fig. 2 table",
                wing["half_area_m2"],
                solved["half_area_m2"],
                get("half_area_m2"),
            )
            check(
                case,
                "tip_extent_m",
                semispan * FT,
                "fig. 2 table, b/2",
                wing["semispan_m"],
                solved["semispan_m"],
                get("semispan_m"),
                "last cut of the report wing is at 99.95% of its tip",
            )
            check(
                case,
                "root_chord_m",
                root * FT,
                "fig. 2 table",
                wing["root_chord_m"],
                solved["root_chord_m"],
                get("root_chord_m"),
            )
            check(
                case,
                "le_sweep_deg",
                "",
                "fig. 2 construction",
                wing["le_sweep_deg"],
                solved["le_sweep_deg"],
                get("le_sweep_deg"),
            )
            check(
                case,
                "root_t_c",
                "",
                "64(1)-212 normal to the c/4 line, p. 4",
                wing["root_t_c"],
                solved["root_t_c"],
                get("root_t_c"),
                "flow5 with 8 chordwise panels does not sample the thickest point",
            )
            check(case, "root_camber", "", "same", wing["root_camber"], solved["root_camber"], get("root_camber"))
            check(case, "twist_deg", "none mentioned", "p. 4", 0.0, max(map(abs, deck["ainc"])), 0.0 if mesh else "")
            check(
                case,
                "moment_x_m",
                "25% MAC, position not printed",
                "p. 3",
                point["equal area"],
                x_used,
                x_used if mesh else "",
                f"with the table's b/2 instead: {point['table b/2']:.5f}",
            )
            check(case, "moment_z_m", "not stated", "", 0.0, deck["ref"][2], 0.0 if mesh else "")
            check(
                case,
                "surfaces_and_IYsym",
                "half model on a floor turntable",
                "p. 4, fig. 1",
                "mirrored",
                f"{deck['surfaces']} surfaces, IYsym {deck['symmetry'][0]:.0f}",
            )
            check(case, "Reynolds_MAC", reynolds, "table II", "", "inviscid", "inviscid")
            for claf in ("deck", "1"):
                target = work / f"avl/{case}-archived-{claf}"
                shutil.copytree(folder, target)
                if claf == "1":
                    path = target / "wing.avl"
                    path.write_text(re.sub(r"(?m)^(CLAF\n).*$", r"\g<1>1.0", path.read_text()))
                shift = (x_used - deck["ref"][0]) / deck["c"]
                waiting.append(
                    (
                        sweep,
                        case,
                        f"AVL CLAF {claf}",
                        "archived",
                        "archived",
                        pool.submit(solve, avl, target),
                        shift,
                        x_used,
                    )
                )
        steps = [("corrected", rows, contours, 0.0)]
        if sweep >= 0:
            steps += [
                ("corrected outline, archived section rule", *report_wing(sweep, "scaled"), 0.0),
                ("corrected, tip cut from shrunk sections", *report_wing(sweep, "cut"), 0.0),
                ("corrected, Mach 0.165", rows, contours, 0.165),
            ]
        for label, r, c, mach in steps:
            for claf in ("deck", "1"):
                target = work / f"avl/{case}-{label.replace(' ', '-').replace(',', '')}-{claf}"
                x_ref = point["equal area"]
                write_deck(target, r, c, (*reference, x_ref), claf)
                result = pool.submit(solve, avl, target, mach)
                waiting.append((sweep, case, f"AVL CLAF {claf}", label, "equal-area trapezoid", result, 0.0, x_ref))
                if label == "corrected":
                    for other, x in (
                        ("centroid of c/4 over the real outline", wing["quarter_chord_centroid_m"]),
                        ("trapezoid stretched to the table's b/2", point["table b/2"]),
                    ):
                        waiting.append(
                            (sweep, case, f"AVL CLAF {claf}", label, other, result, (x - x_ref) / reference[1], x)
                        )
        if tool and sweep in (0, 35):
            wanted = deck["rows"][:, 1] * rows[-1, 1] / deck["rows"][-1, 1]
            near = [int(np.argmin(abs(rows[:, 1] - y))) for y in wanted]
            r = np.column_stack([np.interp(wanted, rows[:, 1], rows[:, i]) for i in range(3)])
            r[:, 1] = wanted
            for label, _, c, _ in steps[:3]:
                request = work / f"flow5/{case}-{label.replace(' ', '-').replace(',', '')}"
                flow5_request(work / f"flow5-archive/naca-broad-audited/flow5-{case}-thick-inviscid", request)
                flow5_deck(request, r, [c[i] for i in near], point["equal area"])
                result, triangles = flow5(tool, request)
                waiting.append(
                    (sweep, case, "flow5 thick 28x8", label, "equal-area trapezoid", result, 0.0, point["equal area"])
                )
                print("flow5 mesh", case, label, mesh_measures(triangles)["half_area_m2"])

    for item in waiting:
        score(*item)
    fx_rows = fx(avl, work, tool, check)
    for name, rows in (("checks.csv", checks), ("reruns.csv", reruns), ("reruns-fx.csv", fx_rows)):
        with (HERE / name).open("w", newline="") as stream:
            writer = csv.DictWriter(stream, rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        for row in rows:
            print(*row.values(), sep=" | ")


def fx(avl, work, tool, check):
    """UIUC FX 63-137 wing: rectangular, aspect ratio 4, moment at the quarter chord."""
    folder = work / "ananda/ananda-models/Ananda-80000-avl"
    deck = read_deck(folder)
    solved = planform(deck["rows"], deck["contours"])
    thesis = np.array([[float(v) for v in row.values()] for row in table("cfd/fx63137-ananda-coordinates.csv")])
    tc, camber = thickness_camber(thesis)
    mesh = {}
    if tool:
        request = work / "flow5/FX-archived"
        flow5_request(work / "flow5-archive/fx-broad-run/flow5-fx-re80000-thick-xfoil", request, viscous_off=True)
        result, triangles = flow5(tool, request)
        mesh = mesh_measures(triangles)
        print("flow5 FX", result)
    c = deck["c"]

    def ratio(key, power=1):
        return mesh[key] / 0.0889**power if mesh else ""

    check("FX 63-137", "aspect_ratio", 4.0, "AIAA 2012-3026 p. 5, fig. 9", 4.0, deck["b"] ** 2 / deck["s"])
    check("FX 63-137", "taper_ratio", 1.0, "fig. 9 caption", 1.0, deck["rows"][-1, 2] / deck["rows"][0, 2])
    check("FX 63-137", "semispan_over_c", 2.0, "from aspect ratio", 2.0, solved["semispan_m"] / c, ratio("semispan_m"))
    check(
        "FX 63-137",
        "half_area_over_c2",
        2.0,
        "from aspect ratio",
        2.0,
        solved["half_area_m2"] / c**2,
        ratio("half_area_m2", 2),
    )
    check("FX 63-137", "t_c", "", "thesis appendix A, archived copy", tc, solved["root_t_c"], mesh.get("root_t_c", ""))
    check("FX 63-137", "camber", "", "same", camber, solved["root_camber"], mesh.get("root_camber", ""))
    check(
        "FX 63-137",
        "te_gap_over_c",
        "",
        "same",
        float(np.hypot(*(thesis[0] - thesis[-1]))),
        float(np.hypot(*(deck["contours"][0][0] - deck["contours"][0][-1]))),
        "merged" if mesh else "",
    )
    check(
        "FX 63-137",
        "moment_x_over_c",
        "quarter chord",
        "p. 2 and fig. 7",
        0.25,
        deck["ref"][0] / c,
        0.25 if mesh else "",
    )
    check("FX 63-137", "moment_z_over_c", "not stated", "", "", deck["ref"][2] / c, 0.0 if mesh else "")
    check("FX 63-137", "chord_m", "", "not in the paper", "", deck["c"], 0.0889, "no effect without viscosity")
    # AVL takes the mean line as half the sum of the ordinates at equal x. The tested contour ends in a blunt base
    # that leans forward, so near the edge that rule mixes points from different places along the mean line.
    # Appendix A lists the two sides in pairs; their midpoints are the mean line.
    nose = int(np.argmin(thesis[:, 0]))
    top, bottom = thesis[nose::-1], thesis[nose:]
    middle, half = 0.5 * (top + bottom), 0.5 * np.hypot(*(top - bottom).T)
    paired = np.vstack(
        [(middle + np.column_stack([0 * half, half]))[::-1], (middle - np.column_stack([0 * half, half]))[1:]]
    )
    seen = [
        row
        for row in table("companion/fx-points.csv")
        if row["phase"] == "attached"
        and row["solver"] == "AVL"
        and row["reference_branch"] == "up"
        and row["comparison"] == "fixed alpha"
    ]
    wanted, angles = (0, 2, 4, 6, 8), (-10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12)
    results = []
    for label, contour in (("archived", None), ("mean line from paired points", paired)):
        for claf in ("deck", "1"):
            target = work / f"avl/FX-{label.replace(' ', '-')}-{claf}"
            if contour is None:
                shutil.copytree(folder, target)
                if claf == "1":
                    path = target / "wing.avl"
                    path.write_text(re.sub(r"(?m)^(CLAF\n).*$", r"\g<1>1.0", path.read_text()))
            else:
                write_deck(
                    target,
                    np.array([[0, 0, 0.0889], [0, 0.1778, 0.0889]]),
                    [contour, contour],
                    (4 * 0.0889**2, 0.0889, 0.3556, 0.25 * 0.0889),
                    claf,
                )
            results.append((f"AVL CLAF {claf}", label, solve(avl, target, alphas=angles)))
    if tool:
        results.append(("flow5 thick 28x8", "archived", result))
        request = work / "flow5/FX-paired"
        flow5_request(work / "flow5-archive/fx-broad-run/flow5-fx-re80000-thick-xfoil", request, viscous_off=True)
        name = next((request / "foils").iterdir())
        np.savetxt(name, paired, fmt="%.9f", header=name.stem, comments="")
        results.append(("flow5 thick 28x8", "mean line from paired points", flow5(tool, request)[0]))
    rows = []
    for reynolds in ("80000", "100000"):
        lift, pitch = (
            np.array([float(r["observed"]) for r in seen if (r["reynolds"], r["quantity"]) == (reynolds, q)])
            for q in ("CL", "Cm")
        )
        rows.append(
            dict(
                reynolds=reynolds,
                method="measured",
                contour="",
                CL_at_4deg=f"{lift[2]:.4f}",
                Cm_at_4deg=f"{pitch[2]:.4f}",
                dCm_dCL=f"{np.polyfit(lift, pitch, 1)[0]:.4f}",
                mean_Cm_error_same_alpha="",
                mean_Cm_error_same_CL="",
            )
        )
        for method, label, (alpha, cl, _, cm) in results:
            pick = np.isin(alpha, wanted)
            matched = np.mean(np.interp(lift, cl, cm) - pitch) if cl[0] <= lift.min() else None
            rows.append(
                dict(
                    reynolds=reynolds,
                    method=method,
                    contour=label,
                    CL_at_4deg=f"{cl[alpha == 4][0]:.4f}",
                    Cm_at_4deg=f"{cm[alpha == 4][0]:.4f}",
                    dCm_dCL=f"{np.polyfit(cl[pick], cm[pick], 1)[0]:.4f}",
                    mean_Cm_error_same_alpha=f"{np.mean(cm[pick] - pitch):.4f}",
                    mean_Cm_error_same_CL="" if matched is None else f"{matched:.4f}",
                )
            )
    # The sting axis height is not printed. Mid-thickness at the quarter chord is the likely place for it.
    height = np.interp(0.25, *middle.T)
    change = moved(results[0][2], 0.0, height) - results[0][2][3]
    print(
        f"FX: moment axis {height:.4f}c above the chord line changes AVL Cm by",
        dict(zip(angles, change.round(4).tolist(), strict=False)),
    )
    return rows


if __name__ == "__main__":
    main()
