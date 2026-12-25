"""Feed the read-back check aircraft that are wrong on purpose. Writes readback-proof.csv.

usage, from the worktree root: PYTHONPATH=src:. .venv/bin/python docs/studies/tailed-tunnel/solve/prove_readback.py RUN_DIR

Each case solves an altered copy of the geometry in both codes and compares it with the unaltered JSON.
"""
import copy
import json
import shutil
import sys
from pathlib import Path

import pandas as pd

import avl_run
import flow5_deck as f5
from aircraft import SOURCE, load
from readback import GeometryMismatch, check, compare

TEST = Path(__file__).with_name("test") / "geometry.json"
MESH = f5.Mesh(span=12, chord=16, chord_spacing="TANH", core_radius_m=1e-7)
HIGH, FLAT = "high_tail_-4", "wing+tail+fin"


def surface(data, name):
    return next(s for s in data["surfaces"] if s["name"] == name)


def setup(data, name):
    return next(c for c in data["configurations"] if c["name"] == name)


def shift(name, axis, metres):
    def change(data):
        s = surface(data, name)
        for section in s["sections"]:
            section["le_m"][axis] += metres
        if s["incidence_pivot_m"]:
            s["incidence_pivot_m"][axis] += metres
    return change


def assign(find, key, value):
    return lambda data: find(data).__setitem__(key, value)


def thin_middle(data):  # thickness ratio, not thickness, taken as linear along the span
    s = surface(data, "wing_high")
    s["sections"] = [s["sections"][0], s["sections"][-1]]
    mid = {k: v for k, v in s["sections"][0].items()} | {
        "le_m": [(a + b) / 2 for a, b in zip(*(k["le_m"] for k in s["sections"]))],
        "chord_m": sum(k["chord_m"] for k in s["sections"]) / 2, "airfoil": "naca0013"}
    s["sections"].insert(1, mid)


CASES = [
    ("nothing wrong", SOURCE, HIGH, lambda data: None),
    ("nothing wrong, test aircraft", TEST, FLAT, lambda data: None),
    ("tail 5 mm aft", SOURCE, HIGH, shift("htail", 0, .005)),
    ("tail 0.5 mm aft", SOURCE, HIGH, shift("htail", 0, .0005)),
    ("tail setting with the wrong sign", SOURCE, HIGH, assign(lambda d: setup(d, HIGH)["incidence_deg"], "htail", 4)),
    ("tail setting 0.1 deg out", SOURCE, HIGH, assign(lambda d: setup(d, HIGH)["incidence_deg"], "htail", -3.9)),
    ("moment point 5 mm aft", SOURCE, HIGH, assign(lambda d: setup(d, HIGH), "moment_point_m", [.132, 0, .02794])),
    ("moment point height left at zero", SOURCE, HIGH, assign(lambda d: setup(d, HIGH), "moment_point_m", [.127, 0, 0])),
    ("wing height ignored", SOURCE, HIGH, shift("wing_high", 2, -.02794)),
    ("aerodynamic mean chord as reference", SOURCE, HIGH, assign(lambda d: d["reference"], "chord_m", .1317)),
    ("wing thickness ratio linear, 13 percent at mid semispan", SOURCE, HIGH, thin_middle),
    ("tail height ignored", TEST, FLAT, lambda data: (shift("tail", 2, -.1)(data), shift("fin", 2, -.02)(data))),
    ("fin left out", TEST, FLAT, lambda data: setup(data, FLAT)["surfaces"].remove("fin")),
    ("wing camber left out", TEST, FLAT, lambda data: [s.__setitem__("airfoil", "naca0012") for s in surface(data, "wing")["sections"]]),
]


def main(out):
    rows = []
    for k, (label, source, name, change) in enumerate(CASES):
        data = copy.deepcopy(json.loads(source.read_text()))
        change(data)
        folder = out / f"{k:02d}"
        if not (folder / "source").exists():
            (folder / "source").mkdir(parents=True)
            (folder / "source/geometry.json").write_text(json.dumps(data))
            if (source.parent / "airfoils").exists():
                shutil.copytree(source.parent / "airfoils", folder / "source/airfoils")
        plane, state = load(name, folder / "source/geometry.json", body=False)
        f5.solve(folder / "flow5", plane, state, [4.], MESH, wake=[4.])  # a wake along the stream clears the tail in every case
        avl_run.solve(folder / "avl", plane, state, 4.)
        for code, where in (("flow5", dict(flow5=folder / "flow5")), ("AVL", dict(avl=folder / "avl"))):
            table = compare(source, name, **where)
            bad = table[~table.ok]
            try:
                check(source, name, **where)
                raised = False
            except GeometryMismatch:
                raised = True
            worst = bad.loc[(bad.difference.abs() / bad.tolerance.clip(lower=1e-12)).idxmax()] if len(bad) else None
            rows.append(dict(case=label, code=code, checks=len(table), failed=len(bad), raised=raised,
                             right=raised != label.startswith("nothing"),
                             furthest_off="" if worst is None else f"{worst.surface}: {worst.quantity}",
                             expected="" if worst is None else f"{worst.expected:.5g}",
                             solved="" if worst is None else f"{worst.solved:.5g}"))
    # AVL decks with the other CLAF must fail too.
    table = compare(SOURCE, HIGH, avl=out / "00/avl", claf="one")
    rows.append(dict(case="CLAF as written where 1 was asked for", code="AVL", checks=len(table), failed=int((~table.ok).sum()),
                     raised=bool((~table.ok).any()), right=bool((~table.ok).any())))
    table = pd.DataFrame(rows)
    table.to_csv(Path(__file__).with_name("readback-proof.csv"), index=False, lineterminator="\n")
    print(table.to_string())
    assert table.right.all(), "the read-back check missed something"


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
