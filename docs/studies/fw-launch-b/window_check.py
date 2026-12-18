"""Supplemental +9 degree section lookup on the affected 8 m/s states only."""
import json
from pathlib import Path
import sys
from math import radians, sin
from unittest.mock import patch

import numpy as np
from replay import (load_study, check, RawAVL, saved_records, Ledger, aero, drag,
                    write_json, sha256)
from tools.fw_study_2.drag.run import attached_branch, match_drag


def match_extended(cl, polar):
    rows = [polar.get(a) for a in drag.GRID]
    return match_drag(cl, drag.GRID, rows, attached_branch(drag.GRID, rows, bounds=(-7., 9.)))


def run(base):
    data = json.loads((base / "results.json").read_text())
    gaps = json.loads((base / "gaps.json").read_text())
    out = base / "extended"
    _, study, model = load_study(base / "frozen")
    mass = study.installed_cg().tracks["expected"][0]
    report = dict(script_sha256=sha256(Path(__file__)), status="post hoc section lookup sensitivity",
                  section_alpha_deg=[-7, 9], recovered=[])
    for case in data["cases"]:
        if case["mode"] not in ("off", "full"):
            continue
        state = case["state"]
        profile = 0.
        additions = []
        for r in state["profile"]["strips"]:
            value = r["known_drag_n"]
            if value is None:
                gap, = [g for g in gaps if g["state"] == state["id"] and g["station"] == r["geometry_id"]]
                match = match_extended(r["target_cl"], {p["alpha_deg"]: p for p in gap["samples"]
                                      if p["status"] == "ok" and p["confidence"] >= .5})
                value = data["rho"] * 8**2 * r["area_m2"] * match["predicted_cd"]
                additions.append(dict(id=r["geometry_id"], drag_n=value, **match))
            profile += value
        total = profile + state["induced_n"]
        axial = state["forward_n"] - total - data["weight_n"]*sin(radians(case["path_deg"]))
        report["recovered"].append(dict(id=state["id"], mode=case["mode"], profile_n=profile,
                                        drag_n=total, axial_error_n=axial, added=additions))
    with RawAVL(study, out / "avl", mass.cg_xyz_m, Ledger()) as worker:
        report["steady_level"] = check(study, model, worker, mass, 8, "steady-level", 0, .8, out)
    report["native"] = saved_records(worker)
    write_json(out / "results.json", report)
    print(report["recovered"], report["steady_level"]["status"])


if __name__ == "__main__":
    with patch.object(aero, "_lifting_line_model", side_effect=AssertionError("Lifting line retired")), \
            patch.object(drag, "GRID", np.arange(-7., 9.01, .25)), patch.object(drag, "matched", match_extended):
        run(Path(sys.argv[1]))
