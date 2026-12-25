"""Give the read-back wrong aircraft. It must catch every one. Writes readback-proof.csv.

usage: PYTHONPATH=src:. .venv/bin/python docs/studies/lifting-line-tunnel/prove_readback.py WORK_DIR
"""
import copy
import json
import sys
from pathlib import Path

import pandas as pd

import model
import readback

TAIL, V = "mid_set4_tail_fin_-4_no_fillet", "vtail47_it+0"


def entry(d, name):
    return next(s for s in d["surfaces"] if s["name"] == name)


def setup(d, name):
    return next(c for c in d["configurations"] if c["name"] == name)


def move(d, name, axis, by):
    for s in entry(d, name)["sections"]:
        s["le_m"][axis] += by


def scale(d, name, by):
    for s in entry(d, name)["sections"]:
        s["chord_m"] *= by


WRONG = [
    ("nothing wrong", 0, TAIL, lambda d: None),
    ("tail setting 0.15 deg out", 0, TAIL, lambda d: setup(d, TAIL)["incidence_deg"].update(htail=.15)),
    ("wing setting 0.15 deg out", 0, TAIL, lambda d: setup(d, TAIL)["incidence_deg"].update(wing_mid=4.15)),
    ("tail 0.2 mm aft", 0, TAIL, lambda d: move(d, "htail", 0, 2e-4)),
    ("tail 0.2 mm high", 0, TAIL, lambda d: move(d, "htail", 2, 2e-4)),
    ("wing chords 0.5% long", 0, TAIL, lambda d: scale(d, "wing_mid", 1.005)),
    ("tail section 12% thick", 0, TAIL, lambda d: [s.update(airfoil="airfoils/wing678-eta075.dat") for s in entry(d, "htail")["sections"]]),
    ("wing not thickened between root and tip", 0, TAIL, lambda d: entry(d, "wing_mid")["sections"][2].update(airfoil="airfoils/wing678-eta075.dat")),
    ("tail left out", 0, TAIL, lambda d: setup(d, TAIL).update(surfaces=["wing_mid"])),
    ("moment point 0.5 mm aft", 0, TAIL, lambda d: setup(d, TAIL).update(moment_point_m=[.1275, 0, 0])),
    ("reference chord 5.185 in", 0, TAIL, lambda d: d["reference"].update(chord_m=.1317)),
    ("Reynolds number 5% low", 0, TAIL, lambda d: d["flow"].update(speed_m_s=20.235)),
    ("body 10% too large in volume", 0, TAIL, lambda d: [s.update(width_m=1.1 * s["width_m"]) for s in d["body"]["stations"]]),
    ("body left out", 0, TAIL, lambda d: setup(d, TAIL).update(body=False)),
    ("nothing wrong, V-tail", 1, V, lambda d: None),
    ("V-tail 1 deg flatter", 1, V, lambda d: entry(d, "vtail_47")["sections"][1].update(le_m=[2.10058, .4295, .60569])),
    ("the 55 deg tail instead of the 47", 1, V, lambda d: entry(d, "vtail_47").update(sections=copy.deepcopy(entry(d, "vtail_55")["sections"]))),
    ("wing washout left out", 1, V, lambda d: [s.update(twist_deg=2.5) for s in entry(d, "wing")["sections"]]),
]


def main(work):
    rows = []
    for label, source, name, change in WRONG:
        path = model.SOURCES[source]
        data = json.loads(path.read_text())
        change(data)
        folder = work / label.replace(" ", "-").replace("%", "pc")
        folder.mkdir(parents=True, exist_ok=True)
        if not (folder / "airfoils").exists():
            (folder / "airfoils").symlink_to(path.parent / "airfoils")
        (folder / path.name).write_text(json.dumps(data))
        m, speed, point = model.load(folder / path.name, name)
        loads, lattice = model.solve(m, speed, point, 4.)
        loads["body_alpha_deg"] = 4.
        table = readback.compare(path, name, model.record(lattice), loads, (.06, .035)[source])
        bad = table[~table.ok]
        rows.append(dict(aircraft=label, checks=len(table), failed=len(bad), first=bad.surface.iloc[0] + ": " + bad.quantity.iloc[0] if len(bad) else "",
                         right=bool(len(bad)) != label.startswith("nothing")))
    table = pd.DataFrame(rows)
    table.to_csv(Path(__file__).with_name("readback-proof.csv"), index=False, lineterminator="\n")
    print(table.to_string())
    assert table.right.all()


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
