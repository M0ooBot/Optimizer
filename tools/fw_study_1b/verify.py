"""Offline integrity, exclusion and deterministic numerical summary checks for Study 1B."""

from argparse import ArgumentParser
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools.aero29 import verify_evidence as original
from tools.fw_study_1 import verify as study1
from tools.fw_study_1b.compare.core import DOCS, METHODS, ROOT, SPEEDS, VARIANTS
from tools.fw_study_1b.compare import historical, reduce as b19
from tools.fw_study_1b.compare.publish import build_paths
from tools.fw_study_1b.measurements import reduce as empirical
from tools.fw_study_1b.measurements import drawing_reduce as drawing
from tools.fw_study_1b.measurements.rpi import LOCATION_RESOLUTION_SEMISPAN, SHAPES, reduce_rpi


BASE = "e5315509e90fca25a7b00b40b761a79d5dc65e8e"
SOURCE = ROOT/"tools/fw_study_1b"
INVENTORY = DOCS/"evidence.sha256"
MANIFEST = DOCS/"compare/recompute.json"
PINS = {
    "docs/studies/fw-study-1/evidence.sha256": "476eefcfc574c4c70275d52c9a4163e22d5765464492767ef8506a9851efb7a5",
    "docs/studies/fw-study-1b/BRIEF.md": "00e2bd4af4e2bba9ba38b7ed6045b7347512d1320226c2b0a315ff1fec601b67",
    "docs/studies/fw-study-1b/PROTOCOL.md": "429e61ffc18d5e977cd95d7ae32996032e076e9ac4f6577d3041174928128cf2",
    "docs/studies/fw-study-1b/CASES.csv": "99c097c9744131ba3c8068a56da3f51ed9e21dff83c9d1eb70f0baf0b83f3dc4",
    "docs/studies/fw-study-1b/compare/comparison-rules.json": "caf5a0c7b5762c0604c88e4980bdd47a385480b95625c38ac4a698deaef1619a",
    "docs/studies/fw-study-1b/RPI.csv": "a7a1dd54205539436a69712513c8e28ac4a9871bf6feaa2edbd0b4cc4ea575ab",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def source(path):
    relative = Path(path)
    safe = (ROOT/relative).resolve()
    require(not relative.is_absolute() and safe.is_relative_to(ROOT),f"Unsafe evidence path {path}")
    require(safe.exists(),f"Missing evidence {path}")
    return safe


def pin_base():
    for rel,sha in PINS.items():
        require(study1.digest(source(rel))==sha,f"Frozen input SHA-256 mismatch: {rel}")
    git=shutil.which("git")
    if git and (ROOT/".git").exists():
        probe=subprocess.run([git,"merge-base","--is-ancestor",BASE,"HEAD"],cwd=ROOT,
                             capture_output=True,check=False)
        require(probe.returncode==0,f"Checkout does not descend from pinned Study 1 {BASE}")
    require(original.main()==0,"The original issue 28 verifier failed")
    # Invoke the read-only checks directly. Study 1's CLI owns a separate --write.
    old=study1.verify_frozen()
    entries=study1.evidence_files()
    expected=study1.build_inventory(entries)
    linked=study1.verify_links()
    require(study1.INVENTORY.read_text(encoding="utf-8")==expected,"Frozen Study 1 inventory differs")
    print(f"Verified {len(entries)} Study 1 file hashes and {linked} local links. Original study verified {old}.")
    return BASE


def files():
    with patch.multiple(study1,DOCUMENTS=DOCS,SOURCE=SOURCE,INVENTORY=INVENTORY):
        return study1.evidence_files()


def links():
    with patch.object(study1,"DOCUMENTS",DOCS):
        return study1.verify_links()


def compare_tables(generated,published):
    expected=sorted(generated.glob("*.csv"))
    require(bool(expected),f"No recomputed tables in {generated.name}")
    for table in expected:
        counterpart=published/table.name
        require(counterpart.is_file(),f"Missing table {counterpart.relative_to(ROOT)}")
        require(study1.digest(table)==study1.digest(counterpart),
                f"Recomputed table differs from {counterpart.relative_to(ROOT)}")
    return len(expected)


def assert_empirical_exclusions(out):
    points=empirical.csv_rows(out/"s8036-points.csv")
    require(all(r["matched"] == "True" or not r["residual"] for r in points),
            "An excluded S8036 state has an error value")
    require(all(r["matched"] == "False" or (r["observation"] and r["prediction_supported"]=="True") for r in points),
            "A S8036 residual is missing observation or solver support")
    evidence=empirical.csv_rows(out/"s8036-direction-scores.csv")
    require(all(int(r["opportunities"])==40 and int(r["independent_experimental_families"])==1
                for r in evidence if r["scope"]=="individual"),"S8036 directional opportunities are miscounted")
    require(all(r["physical_reliability"]=="unresolved_total_measurement_uncertainty" for r in evidence),
            "A S8036 result claims physical reliability despite unresolved uncertainty")
    peaks=empirical.csv_rows(out/"fx-peak-gates.csv")
    require(all(r["bounded_pair"]=="True" or (not r["CL_relative_error"] and not r["alpha_error_deg"]
                                              and not r["sampled_targets_met"]) for r in peaks),
            "An unbounded FX peak was assigned a pass or error")


def assert_b19_exclusions(out):
    hist=json.loads((DOCS/"geometry/cases.json").read_text(encoding="utf-8-sig"))
    cases=empirical.csv_rows(out/"b19-cases.csv")
    require(all(row["w7_eligible"]=="False" for row in cases),"A Study 1B case has changed W7 eligibility")
    require(all(row["geometry_sha256"]==hist["cases"][row["variant"]]["geometry_sha256"]
                for row in cases if row["scope"]=="common" and row["geometry_sha256"]),
            "Common B19 geometry hash differs from its audited fixture")
    matches=empirical.csv_rows(out/"b19-matched-demands.csv")
    require(all(r["target"]!="weight" or r["qualified_match"]!="True" or r["match_type"]=="direct" for r in matches),
            "An interpolated weight state is eligible")
    require(all(r["numerical_match"]!="True" or abs(float(r["demand_residual_n"])) <= .01 + 1e-8
                for r in matches),"A matched demand exceeds its force residual tolerance")
    required={(method,variant,b19.speed_key(speed),target) for method in METHODS for variant in VARIANTS
              for speed in SPEEDS for target in (("cl_0.05","cl_0.10","weight") if speed==8. else ("weight",))}
    seen={(r["method"],r["variant"],b19.speed_key(float(r["speed_ms"])),r["target"]) for r in matches}
    require(required <= seen,"A frozen B19 method, variant, speed and target is missing from the report")
    decisions=empirical.csv_rows(out/"b19-decision-table.csv")
    require(all(r["physical_validation"]=="unavailable" and r["disposition"] in {"diagnostic only","unresolved"}
                for r in decisions),"A numerical B19 result has been promoted")
    failures=empirical.csv_rows(out/"b19-failures.csv")
    require(sum(r["failure_scope"]=="matched_demand" for r in failures) ==
            sum(r["qualified_match"]!="True" for r in matches),"A matched demand refusal is absent from the failure inventory")


def recompute(check):
    """Run only pure reductions, with solver outputs already frozen on disk."""
    require(check.get("pinned_base")==BASE,"Recompute plan base does not match the frozen revision")
    expected_states=[p.relative_to(ROOT).as_posix() for p in build_paths()["b19"]["states"]]
    require(check["b19"]["states"]==expected_states,"Recompute plan omits or changes common B19 raw inputs")
    total=0
    with TemporaryDirectory(prefix="fw-study-1b-verify-") as path:
        work=Path(path)
        legacy=check["historical_w7"]
        w7=work/"historical_w7"
        historical.reduce(source(legacy["fit"]),source(legacy["probes"]),w7)
        total+=compare_tables(w7,source(legacy["tables"]))
        measurements=check["measurements"]
        measured=work/"measured"
        empirical.reduce(source(measurements["native_s8036"]),measured)
        assert_empirical_exclusions(measured)
        total+=compare_tables(measured,source(measurements["tables"]))
        raster=check["drawing"]
        raster_out=work/"drawing"
        drawing.reduce(measured/"s8036-points.csv",source(raster["native"]),source(raster["vsm"]),raster_out)
        total+=compare_tables(raster_out,source(raster["tables"]))
        numerical=check["b19"]
        numbers=work/"b19"
        b19.reduce([source(p) for p in numerical["states"]],[source(p) for p in numerical["events"]],numbers,
                   refused_files=[source(p) for p in numerical["refusals"]])
        assert_b19_exclusions(numbers)
        total+=compare_tables(numbers,source(numerical["tables"]))
        spatial=check["rpi"]
        rpi_out=work/"rpi"
        rpi_out.mkdir()
        published=source(spatial["table"])
        reduce_rpi(source(spatial["observations"]),[source(p) for p in spatial["model_events"]],rpi_out/published.name)
        censored=empirical.csv_rows(rpi_out/published.name)
        expected={(r["specimen_id"],method) for r in empirical.csv_rows(source(spatial["observations"]))
                  for method in METHODS}
        require(len(censored)==len(expected)==15 and {(r["specimen_id"],r["method"]) for r in censored}==expected,
                "The published RPI specimen/method roster changed")
        require(all(int(r["model_attempts"])==len(SHAPES) and
                    all(int(r[f"{shape}_incidence_states"])>0 for shape in SHAPES) for r in censored),
                "One or more RPI geometries are missing attempted incidence states")
        require(all(r["observation_left_or_right_censored"]!="True" or
                    (not r.get("descriptive_angle_offset_to_observed_interval_deg") and
                     not r.get("descriptive_eta_offset_to_reported_interval"))
                    for r in censored),"A censored RPI observation was assigned an interval error")
        require(all(r["physical_station_threshold_eligible"]=="False" and
                    (r["observed_location_resolution_pass"]=="False" or
                     0<=float(r["observed_location_interval_width_eta"])<=LOCATION_RESOLUTION_SEMISPAN)
                    for r in censored),"RPI location resolution or physical threshold gate was bypassed")
        total+=compare_tables(rpi_out,published.parent)
    return total


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true",help="Write the new inventory after verified file and table checks")
    args=parser.parse_args()
    try:
        pin_base()
        total=recompute(json.loads(MANIFEST.read_text(encoding="utf-8-sig")))
        linked=links()
        entries=files()
        expected=study1.build_inventory(entries)
        if args.write:
            with TemporaryDirectory(prefix=".inventory-",dir=INVENTORY.parent) as directory:
                temporary=Path(directory)/INVENTORY.name
                temporary.write_text(expected,encoding="utf-8",newline="\n")
                temporary.replace(INVENTORY)
        else:
            actual=INVENTORY.read_text(encoding="utf-8")
            different=set(expected.splitlines()).symmetric_difference(actual.splitlines())
            require(actual==expected,"Study 1B inventory differs: "+next(iter(sorted(different)),"order or formatting"))
        print(f"Verified {len(entries)} Study 1B files, {linked} local links and {total} recomputed tables.")
    except (OSError, ValueError, KeyError, TypeError, EOFError) as error:
        print(f"Study 1B evidence verification failed: {error}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
