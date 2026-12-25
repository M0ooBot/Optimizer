"""Evaluate one saved flying-wing revision under one CLAF setting, without the full CG search.

    .venv/bin/python docs/studies/claf-default/evaluate.py {1,thickness} DESIGNS CATALOG AVL REVISION OUT.json [CG_MM ...]

This is evaluate_candidate's own evaluation. The CG search alone takes most of a run (18 CPU hours on B06), so it is
replaced by the production station check at the stations named, in mm aft of the root leading edge. Stations may lie
outside the battery's travel, where the CG is extrapolated along it.
"""
import json
import os
from pathlib import Path
import sys


def main():
    setting, designs, catalog, avl, revision, out, *stations = sys.argv[1:]
    from planeopt.fw_successor_routine_bindings import STOCK_AVL_SHA256
    from planeopt.mvp_candidate import content_hash
    from planeopt.mvp_controls import AVL_CLAF_ENV, avl_claf

    avl = Path(avl).resolve(strict=True)
    assert avl.name == "avl" and content_hash(avl.read_bytes()) == STOCK_AVL_SHA256
    os.environ[AVL_CLAF_ENV] = avl_claf(setting)
    os.environ["PATH"] = f"{avl.parent}{os.pathsep}{os.environ['PATH']}"
    from planeopt import mvp_fw_study
    from planeopt.mvp_evaluate import evaluate
    from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime

    def named_stations(study):
        installed = study.installed_cg()
        rows = []
        for mm in map(float, stations):
            try:
                checks, cruise = study.station_checks(installed.root_le + mm / 1000, installed.tracks)
                rows.append(dict(cg_mm=mm, checks=checks, cruise=cruise))
            except ValueError as error:
                rows.append(dict(cg_mm=mm, reason=str(error)))
        return dict(status="open", reason="CG search not run. Named stations only", min_mm=None, max_mm=None,
                    width_mm=None, station_mm=None, cruise_trim_deg=None, stations=rows, pack_cg_domain=installed.domain,
                    common_pack_domain_mm=[1000 * (x - installed.root_le)
                                           for x in (installed.pack_low, installed.pack_high)])

    mvp_fw_study._Study.recommend_cg = named_stations
    runtime = EvaluationRuntime(ComputeSettings("custom", int(os.environ.get("CLAF_WORKERS", "8")), False))
    with runtime.scope():
        record = evaluate(Path(designs) / "flying-wing-1", revision, None, None, Path(catalog), None, "auto")
    with open(out, "x") as stream:
        json.dump(record, stream, allow_nan=False)


if __name__ == "__main__":
    main()
