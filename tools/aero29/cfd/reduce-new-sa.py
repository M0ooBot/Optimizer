"""Reintegrate prepared historical and reference cases with recorded references."""

import argparse
import json
from pathlib import Path

from tools.aero29.cfd.sa_reduce import reduce_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--name-prefix", default="")
    args = parser.parse_args()
    for case in args.cases:
        geometry = json.loads((case / "geometry.json").read_text())
        if case.name.startswith("c4-"):
            semispan = 0.526
        elif case.name.startswith("c5-"):
            semispan = 0.5116
        elif case.name.startswith("fx63137-"):
            semispan = 2 * geometry["reference_chord_m"]
        else:
            raise ValueError(f"No measurement reference for {case.name}")
        # Use C4's archived power-off CG for all historical geometries. The
        # validation wing was exported with the quarter-chord at the origin.
        moment = (0., 0.0003793806966396749, -0.18036526445045903)
        if case.name.startswith("fx63137-"):
            moment = (0., 0., 0.)
        reduce_case(argparse.Namespace(
            case=case,
            name=f"{args.name_prefix}{case.name}",
            output=args.output,
            area=geometry["reference_area_m2"],
            chord=geometry["reference_chord_m"],
            semispan=semispan,
            sections_sha256=geometry["sections_sha256"],
            moment_point=moment,
            bin_width=0.025,
            yplus=None,
        ))


if __name__ == "__main__":
    main()
