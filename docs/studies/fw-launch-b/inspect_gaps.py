"""Post hoc lookup-window sensitivity. Preserve original missing entries."""
import json
from pathlib import Path
import sys

import numpy as np
from tools.aero29.baseline.freeze import write_json
from tools.aero29.cruise.pitch import load_study
from tools.fw_study_2.drag import run as d


def inspect(base, name):
    data = json.loads((base / name).read_text())
    _, study, _ = load_study(base / "frozen")
    gaps = []
    for c in data["cases"]:
        if "state" not in c or not c["state"]["profile"]["missing"]:
            continue
        state = c["state"]
        rows = state["profile"]["strips"]
        strips = {"y_m": np.array([r["station_y_m"] for r in rows])}
        sections = d.installed_geometry(study, {"equilibrium": state}, strips)
        for idx, row in enumerate(rows):
            if row["section_cd"] is not None:
                continue
            case = d.Case("lookup", row["geometry_id"], "b19-finned", round(row["reynolds"]))
            angles = np.arange(-7., 16.01, .25)
            points, info = d.neuralfoil(case, sections[idx][0], angles)
            usable = [p if p["status"] == "ok" and p["confidence"] >= .5 else None for p in points]
            target = row["target_cl"]
            entry = dict(state=state["id"], station=row["geometry_id"], y_m=row["station_y_m"],
                         target_cl=target, reynolds=row["reynolds"], samples=points)
            for bound in (8, 16):
                branch = d.attached_branch(angles, usable, bounds=(-7, bound))
                item = d.match_drag(target, angles, usable, branch)
                if len(branch):
                    item.update(last_deg=angles[branch[-1]], last_cl=usable[branch[-1]]["cl"])
                entry[str(bound)] = item
            assert "predicted_cd" not in entry["8"]
            gaps.append(entry)
            print(state["id"], row["geometry_id"], target, entry["8"], entry["16"])
    write_json(base / "gaps.json", gaps)


if __name__ == "__main__":
    inspect(Path(sys.argv[1]), sys.argv[2])
