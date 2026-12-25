"""Solve the same aerosandbox.Airplane in the pinned AVL 3.52, with a chosen CLAF on every surface.

CLAF choices: "written" keeps AeroSandbox's 1 + 0.77 t/c, "one" sets 1 everywhere, "one on X" sets 1 on surface X only.
"""
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import aerosandbox as asb
import numpy as np
import pandas as pd

AVL = Path(os.environ.get("AVL352", "avl"))
SHA256 = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
TOTALS = {"alpha_deg": "Alpha", "CL": "CLtot", "Cm": "Cmtot", "CDi": "CDff", "CL_far": "CLff", "CY": "CYtot", "Cl": "Cltot",
          "Cn": "Cntot", "CLa": "CLa", "Cma": "Cma", "Clb": "Clb", "Cnb": "Cnb", "CYb": "CYb"}


def set_claf(deck, claf):
    blocks = re.split(r"(?m)^(?=SURFACE$)", deck)
    names = [b.splitlines()[1].strip() for b in blocks[1:]]
    if claf not in ("written", "one", *(f"one on {n}" for n in names)):
        raise ValueError(claf)
    for i, name in enumerate(names, 1):
        if claf in ("one", f"one on {name}"):
            blocks[i] = re.sub(r"(?m)^(CLAF\n).*$", r"\g<1>1.0", blocks[i])
    return "".join(blocks)


def align(airplane, strips):
    """The same aircraft with strips that line up behind each other, for AVL.

    A tail level with the wing sits among the wing's trailing vortices. If strip edges do not line up, its lift changes by
    a fifth with the strip count alone (mesh.csv). Every surface is cut at every surface's stations, and each piece gets
    equal strips, the same on all surfaces. strips is the number over the first wing's half-span.
    """
    def across(wing):  # distance from the plane of symmetry; a fin stands in one place and is left alone
        return np.array([abs(x.xyz_le[1]) for x in wing.xsecs])
    level = [w for w in airplane.wings if np.ptp(across(w)) > 0]
    breaks = np.unique(np.round(np.concatenate([across(w) for w in level]), 7))
    width = across(airplane.wings[0]).max() / strips
    wings = []
    for wing in airplane.wings:
        y, xsecs = across(wing), []
        if np.ptp(y) == 0:
            wings.append(asb.Wing(name=wing.name, symmetric=wing.symmetric, xsecs=wing.xsecs))
            place = np.array([x.xyz_le[2] for x in wing.xsecs])
        else:
            for i, (a, b) in enumerate(zip(wing.xsecs, wing.xsecs[1:])):
                if a.control_surfaces or b.control_surfaces:
                    raise ValueError("align() does not carry controls over")
                xsecs.append(a)
                for cut in breaks[(breaks > y[i] + 1e-6) & (breaks < y[i + 1] - 1e-6)]:
                    f = (cut - y[i]) / (y[i + 1] - y[i])
                    size = (1 - f) * a.chord + f * b.chord
                    nose = (1 - f) * a.xyz_le + f * b.xyz_le
                    twist = (1 - f) * a.twist + f * b.twist
                    # AVL weights a section's shape with its chord between stations, as straight-line elements do.
                    foil = a.airfoil if a.airfoil.name == b.airfoil.name else a.airfoil.blend_with_another_airfoil(
                        b.airfoil, blend_fraction=f * b.chord / size)
                    xsecs.append(asb.WingXSec(xyz_le=nose, chord=size, twist=twist, airfoil=foil))
            xsecs.append(wing.xsecs[-1])
            wings.append(asb.Wing(name=wing.name, symmetric=wing.symmetric, xsecs=xsecs))
            place = np.array([abs(x.xyz_le[1]) for x in xsecs])
        wings[-1].analysis_specific_options[asb.AVL] = dict(wing_level_spanwise_spacing=False, component=1)
        fresh = [asb.WingXSec(xyz_le=x.xyz_le, chord=x.chord, twist=x.twist, airfoil=x.airfoil) for x in wings[-1].xsecs]
        for x, step in zip(fresh, np.r_[np.diff(place), 0]):
            x.analysis_specific_options[asb.AVL] = dict(spanwise_resolution=max(1, int(np.ceil(step / width - 1e-6))),
                                                        spanwise_spacing="uniform")
        wings[-1].xsecs = fresh
    return asb.Airplane(name=airplane.name, wings=wings, fuselages=airplane.fuselages, xyz_ref=airplane.xyz_ref,
                        s_ref=airplane.s_ref, c_ref=airplane.c_ref, b_ref=airplane.b_ref)


def solve(folder, airplane, state, alpha, *, claf="written", chord=12, span=30, beta=0., mach=0., aligned=False):
    """Run one incidence, or keep a finished folder with the same deck. span is strips from root to tip, for all or by
    surface name. flow5 has no Mach correction, so AVL runs at zero unless mach says otherwise."""
    folder = Path(folder).resolve()
    fresh = folder.with_name(folder.name + ".new")
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    air = asb.Atmosphere(altitude=0)
    air.density, air.speed_of_sound = (lambda: state.density_kg_m3), (lambda: state.speed_m_s / max(mach, 1e-6))
    if aligned:
        airplane = align(airplane, span)
    run = asb.AVL(airplane=airplane, op_point=asb.OperatingPoint(air, velocity=state.speed_m_s, alpha=alpha, beta=beta),
                  xyz_ref=list(state.moment_point_m), avl_command=str(AVL))
    for wing in airplane.wings:
        if aligned:
            wing.analysis_specific_options[asb.AVL]["chordwise_resolution"] = chord
        else:
            strips = span[wing.name] if isinstance(span, dict) else span
            wing.analysis_specific_options[asb.AVL] = {"chordwise_resolution": chord, "spanwise_resolution": strips}
    deck = run.write_avl(fresh / "airplane.avl").replace(f"{fresh}/", "")
    (fresh / "airplane.avl").write_text(set_claf(deck, claf))
    keys = run._default_keystroke_file_contents() + ["x", "st totals.txt", "fn surfaces.txt", "fs strips.txt",
                                                     "fe elements.txt", "", "quit", ""]
    (fresh / "keys.txt").write_text("\n".join(keys))
    decks = [p.name for p in fresh.iterdir()]
    if (folder / "elements.txt").exists() and all(
            (folder / p).exists() and (folder / p).read_bytes() == (fresh / p).read_bytes() for p in decks):
        shutil.rmtree(fresh)
    else:
        assert sha256(AVL.read_bytes()).hexdigest() == SHA256, "not the pinned AVL"
        shutil.rmtree(folder, ignore_errors=True)
        fresh.rename(folder)
        with (folder / "log.txt").open("w") as log:
            subprocess.run([AVL.resolve(), "airplane.avl"], cwd=folder, input="\n".join(keys), text=True, stdout=log,
                           stderr=subprocess.STDOUT, timeout=600)
        if not (folder / "elements.txt").exists():
            raise RuntimeError(f"AVL failed in {folder}")
    text = (folder / "totals.txt").read_text()
    row = {k: float(re.search(rf"\b{v}\s*=\s*(\S+)", text)[1]) for k, v in TOTALS.items()}
    assert abs(row["alpha_deg"] - alpha) < 1e-4
    for line in (folder / "surfaces.txt").read_text().splitlines():
        cells = line.split(None, 10)
        if len(cells) == 11 and cells[0].isdigit():      # n Area CL CD Cm CY Cn Cl CDi CDv name
            name = cells[10].removesuffix("(YDUP)").strip()
            for key, value in (("CL", cells[2]), ("Cm", cells[4])):
                row[f"{key} {name}"] = row.get(f"{key} {name}", 0.) + float(value)
    return row


def polar(folder, airplane, state, alphas, **options):
    with ThreadPoolExecutor(5) as pool:
        return pd.DataFrame(pool.map(lambda a: solve(Path(folder) / f"a{a:g}", airplane, state, a, **options), alphas))
