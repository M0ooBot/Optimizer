"""Reduce the saved runs to the side-by-side numbers in results.json. Runs no solver.

    .venv/bin/python docs/studies/claf-default/compare.py OUT ROOTS ARCHIVE

OUT holds evaluate.py's records and run.py's replies as <design>-<kind>-<setting>.json. ROOTS/<design>/designs holds
the runs that those replies name. ARCHIVE is the folder that tools.fw_successor_fixtures writes.
"""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SETTINGS = ("thickness", "1")
KEEP = ("status", "reason", "margin", "case", "static_margin", "deflection_deg", "full_roll_deg", "Cn_beta_per_rad",
        "Cl_beta_per_rad", "expected_status", "v_stall_ms", "duration_s")


def evaluation(record):
    flight, lateral = {}, {}
    for day, evidence in record["flight_evidence"].items():
        for case, modes in evidence["cases"].items():
            for mode in ("off", "on", "full"):
                sample = modes.get(mode) or {}
                flight[f"{day} {case} {mode}"] = {key: sample.get(key) for key in (
                    "speed_ms", "aircraft_cl", "alpha_deg", "deflection_deg", "static_margin")}
    for w6, w12 in zip(record["requirements"]["W6"]["cases"], record["requirements"]["W12"]["cases"], strict=True):
        assert w6["case"] == w12["case"]
        modes = w12["expected"]
        lateral[w6["case"]] = dict(
            Cn_beta=w6["Cn_beta_per_rad"], Cl_beta=w6["Cl_beta_per_rad"], W6=w6["status"], W12=w12["status"],
            W12_failures=modes["failures"], dutch_roll_damping=modes["dutch_roll_damping_ratio"],
            roll_time_constant_s=modes["roll_time_constant_s"], spiral_time_to_double_s=modes["spiral_time_to_double_s"])
    return dict(
        claf=record["provenance"]["model_settings"]["avl"]["claf"], source=record["provenance"]["source_git"],
        avl_sha256=record["provenance"]["avl_executable_sha256"],
        requirements={name: {key: row[key] for key in KEEP if key in row} | dict(
            cases=Counter(case["status"] for case in row.get("cases", ())))
            for name, row in record["requirements"].items()},
        W10_screens={name: {key: row.get(key) for key in ("status", "value", "limit")}
                     for name, row in record["requirements"]["W10"]["screens"].items()},
        library_checks={name: row["status"] for name, row in record["library_checks"].items()},
        flight=flight, lateral=lateral,
        battery_travel_mm=record["recommended_cg"].get("common_pack_domain_mm"),
        stations=[dict(cg_mm=row["cg_mm"], reason=row.get("reason"), checks={
            name: {key: check[key] for key in KEEP if key in check} for name, check in row.get("checks", {}).items()})
            for row in record["recommended_cg"].get("stations", ())],
    )


def screen(record):
    evidence = {f"{item['requirement_id'] or '-'} {item['criterion']} {item['case_id']}": dict(
        outcome=item["outcome"], reason=(item["row"] or {}).get("reason"))
        for category in record["categories"] for item in category["evidence"]}
    grid = [dict(station_mm=row["station_mm"], outcome=row["raw_outcome"], static_margin=row["sample"]["static_margin"],
                 deflection_deg=row["sample"]["deflection_deg"], alpha_deg=row["sample"]["alpha_deg"])
            for row in record["cg_screen"]["grid"]]
    return dict(run_id=record["run_id"], cg_status=record["cg_screen"]["status"], evidence=evidence, grid=grid)


def routine(record):
    cases, verdicts = {}, defaultdict(Counter)
    for key, row in record["mission_result"]["records"].items():
        checks = row["checks"]
        for name, check in checks.items():
            if name.startswith("W"):
                verdicts[name][check["assessment"]] += 1
        if row["phase"] == "cruise" and "W6" in checks:
            cases[key] = dict(
                alpha_deg=row["state"]["alpha_deg"], elevon_deg=row["state"]["elevator_deg"],
                static_margin=checks["W2"].get("static_margin"),
                W6=checks["W6"]["assessment"], W12=checks["W12"]["assessment"],
                Cn_beta=checks["W6"]["evidence"]["Cn_beta_per_rad"], Cl_beta=checks["W6"]["evidence"]["Cl_beta_per_rad"],
                dutch_roll_damping=checks["W12"]["evidence"]["expected"]["dutch_roll_damping_ratio"])
    return dict(run_id=record["run_id"], solver=record["bindings"]["solver"], verdicts=verdicts, cruise=cases)


def crossing(points, index, target):
    """Interpolate where a value reaches its target, or return None if it never does between the stations."""
    stations = sorted(points)
    for a, b in zip(stations, stations[1:]):
        first, second = points[a][index], points[b][index]
        if (first - target) * (second - target) <= 0 and first != second:
            return a + (b - a) * (target - first) / (second - first)
    return None


def cg_range(path, *, banded):
    """Intersect the W2 and W3 limits over every condition. Static margin falls and elevon rises as CG moves aft.

    A limit that no solved station meets is put at the end of the stations, so an empty range stays empty.
    """
    curves = defaultdict(dict)
    with path.open() as stream:
        for row in csv.DictReader(stream):
            curves[row["claf"], row["day"], row["phase"], row["mass"]][float(row["cg_mm"])] = (
                float(row["static_margin"]), float(row["elevon_deg"]))
    margin_band, elevon_band = (.03, 2.) if banded else (0., 0.)
    margins, elevon = (.04 + margin_band, .15 - margin_band), 20 / 3 - elevon_band
    result = {}
    for setting in SETTINGS:
        lows, highs = [], []
        for (claf, *case), points in curves.items():
            if claf != setting:
                continue
            first, last = min(points), max(points)
            name = " ".join(case)
            for index, target, sign, limits, rule in (
                (0, margins[1], 1, lows, "W2 maximum"), (0, margins[0], 1, highs, "W2 minimum"),
                (1, -elevon, -1, lows, "W3 up elevon"), (1, elevon, -1, highs, "W3 down elevon"),
            ):
                x = crossing(points, index, target)
                if x is None:
                    # sign * value falls with CG. Every station is on one side of the target.
                    above = sign * points[first][index] > sign * target
                    if above == (limits is highs):
                        continue
                    x = last if limits is lows else first
                    rule += ", missed at every station"
                limits.append((x, f"{rule}, {name}"))
        low = max(lows, default=(first, "none within the stations"))
        high = min(highs, default=(last, "none within the stations"))
        result[setting] = dict(low_mm=round(low[0], 1), low_limit=low[1], high_mm=round(high[0], 1), high_limit=high[1],
                               exists=low[0] < high[0])
    low, high = max(result[s]["low_mm"] for s in SETTINGS), min(result[s]["high_mm"] for s in SETTINGS)
    return dict(result, both=dict(low_mm=low, high_mm=high) if low < high else None)


if __name__ == "__main__":
    out, roots, archive = map(Path, sys.argv[1:])

    def read(design, kind, setting):
        return json.loads((out / f"{design}-{kind}-{setting}.json").read_text())

    def saved(design, kind, setting):
        run = read(design, kind, setting)["run_id"]
        return json.loads((roots / design / "designs/flying-wing-1/runs" / run / "result.json").read_text())

    result = {}
    for design in ("b06", "b19"):
        result[design] = dict(evaluation={s: evaluation(read(design, "evaluate", s)) for s in SETTINGS},
                              cg_power_off={
                                  name: cg_range(HERE / f"{design}-cg.csv", banded=banded)
                                  for name, banded in (("with_bands", True), ("nominal", False))})
    result["b06"]["routine"] = {s: routine(saved("b06", "routine", s)) for s in SETTINGS}
    result["b19"]["screen"] = {s: screen(saved("b19", "screen", s)) for s in SETTINGS}
    archived = screen(json.loads((archive / "frozen-b19/result.json").read_text()))
    assert archived | dict(run_id=None) == result["b19"]["screen"]["thickness"] | dict(run_id=None)
    (HERE / "results.json").write_text(json.dumps(result, indent=1, allow_nan=False) + "\n")
