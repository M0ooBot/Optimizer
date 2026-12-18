"""Run from the pinned Study 2 checkout with PYTHONPATH=src:. and stock AVL on PATH."""

from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
from statistics import median
import sys
from time import perf_counter
from unittest.mock import patch

from tools.aero29.baseline.freeze import sha256, unpack, write_json
from tools.fw_study_2.drag import run


ROOT = Path("docs/studies/fw-study-2")
INVENTORY = "57cfeb4a89277b092addcae9148b850a3089530c2f45c0659032281daca9ad96"


def main(out):
    if sha256(ROOT / "evidence.sha256") != INVENTORY:
        raise ValueError("Use the Study 2 checkout at a78b47fb")
    prior = json.loads((ROOT / "drag/b19-installed.json").read_text())["provenance"]
    packages = {name: version(name) for name in prior["packages"]}
    if packages != prior["packages"]:
        raise ValueError(packages)
    strips = ROOT / "trim/cruise-level-strips.csv"
    installation = ROOT / "trim/cruise-level-installation.json"
    if (sha256(strips) != prior["installed_strip_sha256"]
            or sha256(installation) != prior["installation_sha256"]):
        raise ValueError("Changed cruise inputs")
    out.mkdir(parents=True)
    started = perf_counter()
    unpack(out / "frozen")
    installed = run.installed_input(out / "frozen", strips, installation)
    blocks = [block for block in run.load_sources() if block.kind == "drag"]
    foil = run.asb.Airfoil("MH45 Fox as built", coordinates=run.np.loadtxt(
        run.SOURCES / run.GEOMETRIES["as-built"], skiprows=1))
    report = dict(strategy="B", inventory_sha256=INVENTORY, script_sha256=sha256(Path(__file__)),
                  setup_s=perf_counter()-started, python=platform.python_version(), packages=packages,
                  affinity=sorted(os.sched_getaffinity(0)), results={})
    # Reuse the exact Study 2 C preparation, matcher and timer with a fixed B policy.
    # Always retain the NeuralFoil result, including unsupported matches.
    with patch.object(run, "selection", lambda *args: "neuralfoil"), patch.object(
            run.PolarRun, "xfoil", side_effect=AssertionError("XFOIL forbidden in B")):
        for name, solve, setup, count in (("mh45", run.run_mh45, (foil, blocks), 40),
                                          ("b19", run.run_installed, installed, 190)):
            for normalized in (False, True):
                key = name + ("_common_frame" if normalized else "")
                times = []
                for trial in range(1 if normalized else 4):
                    result = solve("C", None, out / f"{key}-{trial}", *setup, normalized=normalized)
                    data = result["numeric"]
                    rows = data["points"]
                    if (data["all_native_attempts"] or len(rows) != count
                            or any(row["selection"] != "neuralfoil" for row in rows)):
                        raise AssertionError("Unexpected model or case roster")
                    if trial and rows != first:
                        raise AssertionError("Nonrepeatable predictions")
                    first = rows
                    times.append(result["wall_s"])
                entry = dict(wall_s=times, warm_median_s=median(times[1:]) if not normalized else None,
                             batches=len(data["neuralfoil_batches"]), xfoil_paths=0, points=rows)
                if name == "mh45":
                    filename = "mh45-common-frame.json" if normalized else "mh45.json"
                    reference = json.loads((ROOT / "drag" / filename).read_text())["scores"]["rows"]
                    for row, ref in zip(rows, reference, strict=True):
                        if (row["block"], row["source_sample"], row["observed_cl"], row["observed_cd"]) != (
                                ref["block"], ref["source_sample"], ref["measured_cl"], ref["observed_cd"]):
                            raise AssertionError("Mismatched source")
                        cd = row.get("predicted_cd")
                        if ref["C"]["selection"] == "neuralfoil" and cd != ref["C"]["prediction"]:
                            raise AssertionError("NeuralFoil predictions differ from shared C cases")
                        obs = row["observed_cd"]
                        row["relative_error"] = None if cd is None else (cd-obs)/obs
                        row["within_15_percent"] = None if cd is None else abs(cd-obs) <= .15*obs
                    entry["supported"] = sum("predicted_cd" in r for r in rows)
                    cruise = [r for r in rows if r["primary_cruise"]]
                    entry["cruise"] = dict(total=len(cruise), supported=sum("predicted_cd" in r for r in cruise),
                                           passed=sum(r["within_15_percent"] is True for r in cruise))
                else:
                    good = [r for r in rows if r["section_cd"] is not None]
                    entry["supported"] = len(good)
                    entry["area_fraction"] = sum(r["area_m2"] for r in good)/sum(r["area_m2"] for r in rows)
                    entry["profile_drag_n"] = sum(r["known_drag_n"] for r in good) if len(good)==count else None
                    entry["groups"] = {g: [sum(r[g] for r in good), sum(r[g] for r in rows)]
                                       for g in ("deflected", "tip_blend_or_fin")}
                report["results"][key] = entry
                print(key, {k: v for k, v in entry.items() if k != "points"}, flush=True)
    write_json(out / "results.json", report)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
