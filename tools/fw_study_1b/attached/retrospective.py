"""Direct checks at the archived B19 roots and the Neal et al. RPI states."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import perf_counter

from tools.aero29.baseline.freeze import BUNDLE, verify_inputs, write_json
from tools.aero29.sections.benchmark import write_csv
from tools.fw_study_1b.geometry.fixtures import load_fixture
from tools.fw_study_1b.rpi.geometry import CONDITIONS, VARIANTS, load_rpi_fixture
from planeopt.mvp_candidate import read_candidate
from planeopt.mvp_fw_avl import _STRIPS_PER_HALF

from .run import ATMOSPHERE, DATUM, PIN, Attached, PeakMemory, clean, environment, name_speed, run_group

ROOT_ANGLES = (0., 4., 8., 12., 14., 16., 18., 20., 22., 24.)
RPI_ANGLES = tuple(float(angle) for angle in range(0, 23, 2))


def history(args):
    verify_inputs(args.frozen_root, PIN)
    candidate = read_candidate(args.frozen_root/BUNDLE)
    baseline = json.loads(args.native_evidence.read_text(encoding="utf-8"))
    if args.method == "A":
        roots = [("LL16_w7", baseline["root_speed_ms"])]
    else:
        roots = [(row["case"], row["v_stall_m_s"]) for row in baseline["fitted"]
                 if row["factor_scale"] == 1.]
    fixture = load_fixture(args.fixtures, "base")
    fixture["geometry_sha256"] = PIN["geometry"]["sections_sha256"]
    datum = DATUM if args.method == "A" else tuple(PIN["issue_baseline"]["avl_issue_moment_reference_asb_m"])
    context = Attached(fixture, args.method, "primary", args.avl, args.out,
                       dataset="B19-historical", reference=datum, native_candidate=candidate,
                       lattice_parameter=_STRIPS_PER_HALF if args.method == "B" else None)
    result = []
    for convention, speed in roots:
        raw = run_group(context, speed, ROOT_ANGLES, args.out/name_speed(speed), scope="historical-root-direct")
        valid = [row for row in raw["states"] if row["numerical_state_valid"]]
        peak = max(valid, key=lambda row: row["lift_n"], default=None)
        attached = max((row for row in valid if row["attached_domain_supported"]),
                       key=lambda row: row["lift_n"], default=None)
        result.append(dict(method=args.method, historical_convention=convention, historical_root_speed_ms=speed,
                           outside_common_speed_range=not 7. <= speed <= 11.5,
                           moment_datum_xyz_m=datum, fit_angles_deg=ROOT_ANGLES[:2],
                           maximum_tested_aircraft_cl=peak["aircraft_cl"] if peak else None,
                           maximum_tested_aircraft_cl_alpha_deg=peak["alpha_deg"] if peak else None,
                           maximum_pointwise_attached_aircraft_cl=attached["aircraft_cl"] if attached else None,
                           direct_weight=raw["demands"][0], event=raw["events"],
                           physical_validation=False))
    return result


def rpi(args):
    result = []
    for specimen in CONDITIONS:
        for variant in VARIANTS:
            fixture = load_rpi_fixture(args.fixtures, specimen, variant)
            speed, rho, nu = (fixture[key] for key in ("speed_ms", "rho_kg_m3", "nu_m2_s"))
            if abs(ATMOSPHERE.rho-rho) > 1e-10 or abs(ATMOSPHERE.mu/ATMOSPHERE.rho-nu) > 1e-12:
                raise ValueError("RPI modeled atmosphere does not match the audited Reynolds conversion")
            fixture["case"] = f"{specimen}--{variant}"
            destination = args.out/specimen/variant
            context = Attached(fixture, args.method, "primary", args.avl, destination, dataset="RPI",
                               reference=tuple(fixture["moment_reference_xyz_m"]))
            batch = run_group(context, speed, RPI_ANGLES, destination, scope="retrospective_rpi")
            event = batch["events"]
            result.append(dict(**event, specimen_id=specimen, geometry_variant=variant,
                               local_event_alpha_deg=event.get("event_alpha_deg"),
                               eta_at_first=abs(event["station_m"])/fixture["semispan_m"]
                               if event.get("station_m") is not None else None,
                               status="bounded" if event["whole_wing_supported"] else "unresolved",
                               physical_validation=False))
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--study", choices=("history", "rpi"), required=True)
    parser.add_argument("--method", choices=("A", "B"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--avl", type=Path, default=Path("/home/m0obot/.local/bin/avl"))
    parser.add_argument("--frozen-root", type=Path)
    parser.add_argument("--native-evidence", type=Path)
    args = parser.parse_args()
    if args.study == "history" and (not args.frozen_root or not args.native_evidence):
        parser.error("Historical direct solves require --frozen-root and --native-evidence")
    args.out.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    with PeakMemory() as memory:
        results = history(args) if args.study == "history" else rpi(args)
    write_json(args.out/"retrospective.json", clean(dict(
        study=args.study, method=args.method, results=results, environment=environment(),
        sampled_peak_rss_bytes=memory.peak, elapsed_s=perf_counter()-started)))
    if args.study == "rpi":
        write_csv(args.out/"events.csv", results)


if __name__ == "__main__":
    main()
