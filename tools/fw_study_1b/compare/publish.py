"""Assemble the ready Study 1B raw artifacts into the offline recomputation plan."""

from argparse import ArgumentParser
import json

from .core import DOCS, ROOT, SPEEDS, VARIANTS
from . import reduce as b19
from . import historical
from tools.fw_study_1b.measurements import reduce as empirical, drawing_reduce
from tools.fw_study_1b.measurements.rpi import reduce_rpi

BASE="e5315509e90fca25a7b00b40b761a79d5dc65e8e"


def build_paths():
    raw=DOCS/"attached"
    required_ab=[(variant,resolution,8.) for variant in VARIANTS for resolution in ("primary","secondary")]
    required_ab.extend(("base","primary",speed) for speed in SPEEDS if speed!=8.)
    paths=[]
    for method in ("A", "B"):
        expected=[]
        for variant,resolution,speed in required_ab:
            slug=f"{speed:.8f}".rstrip("0").rstrip(".")
            expected.append(raw/"states"/method/variant/resolution/f"v-{slug}"/"states.jsonl.gz")
        paths.extend(sorted(expected))
    paths.extend(sorted(DOCS/"vsm"/f"controlled-{name}.jsonl.gz" for name in VARIANTS))
    missing=[path.relative_to(ROOT).as_posix() for path in paths if not path.is_file()]
    if missing:
        raise ValueError(f"Incomplete controlled B19 acquisition: {len(missing)} missing planned files; first is {missing[0]}")
    return dict(
        b19=dict(states=paths,events=[raw/"A-events.csv",raw/"B-events.csv",DOCS/"vsm/controlled-events.json"],
                 refusals=[raw/"b-secondary-target192-refusal.json"],tables=DOCS/"compare/results"),
        historical_w7=dict(fit=historical.FIT,probes=historical.DIRECT,tables=historical.OUT),
        measurements=dict(native_s8036=DOCS/"measurements/s8036-native/native-s8036.csv",
                          tables=DOCS/"measurements/summary"),
        drawing=dict(native=DOCS/"measurements/drawing-native/drawing-native.csv",
                     vsm=DOCS/"vsm/s8036-drawing/drawing-C-scores.csv",tables=DOCS/"measurements/drawing-summary"),
        rpi=dict(observations=DOCS/"RPI.csv",model_events=[raw/"rpi/events.csv",DOCS/"rpi/rpi-C-events.json"],
                 table=DOCS/"measurements/rpi-intervals.csv"),
    )


def publish(plots):
    plan=build_paths()
    def encode(value):
        return value.relative_to(ROOT).as_posix()
    main=plan["b19"]
    spatial=plan["rpi"]
    archive=plan["historical_w7"]
    historical.reduce(archive["fit"],archive["probes"],archive["tables"],plots=plots)
    real=plan["measurements"]
    raster=plan["drawing"]
    empirical.reduce(real["native_s8036"],real["tables"],plots=plots)
    drawing_reduce.reduce(real["tables"]/"s8036-points.csv",raster["native"],raster["vsm"],raster["tables"])
    if plots:
        drawing_reduce.plot(raster["tables"],real["tables"]/"s8036-pair-directions.csv")
    reduce_rpi(spatial["observations"],spatial["model_events"],spatial["table"])
    b19.reduce(main["states"],main["events"],main["tables"],plots=plots,refused_files=main["refusals"])
    manifest=DOCS/"compare/recompute.json"
    manifest.write_text(json.dumps(dict(pinned_base=BASE,**plan),default=encode,indent=2)+"\n",encoding="utf-8")
    print(f"Published deterministic score/reduction manifest for {len(main['states'])} raw B19 files.")


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--plots",action="store_true")
    args=parser.parse_args()
    publish(args.plots)


if __name__=="__main__":
    main()
