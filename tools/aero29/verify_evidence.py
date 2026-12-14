"""Verify the committed study evidence offline, without launching any solver."""

from ast import literal_eval
import csv
import hashlib
import json
import math
from html.parser import HTMLParser
from pathlib import Path
import re
import statistics
import sys
import tarfile
from urllib.parse import unquote, urlsplit

from .cfd.ananda_holdout_score import interpolate

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "docs/studies/fw3-issue-28"
B19_SECTIONS = "beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267"
ISSUE_SERIES = {
    "Issue LL16": ("LL16_N", 1.5643782, 0.0902458, 0.3732366),
    "Issue AVL": ("AVL_N", 1.8776028, 0.3423408, 0.9914150),
    "OpenFOAM, 438k": ("CFD_coarse_N", 2.1351467, 0.3503320, 1.0578003),
    "OpenFOAM, 719k": ("CFD_finer_N", 2.3354564, 0.3940560, 1.1607710),
    "OpenFOAM with fins, 730k": ("CFD_with_fins_N", 2.367, 0.3987044, 1.1520848),
}
HOLDOUT = "TN2284-45"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def near(actual, expected, tolerance, label):
    require(math.isclose(float(actual), expected, abs_tol=tolerance, rel_tol=0.0),
            f"{label}: expected {expected} ± {tolerance}, got {actual}")


def read_json(path):
    return json.loads((STUDY / path).read_text(encoding="utf-8"))


def rows(path):
    with (STUDY / path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def one(records, **fields):
    matches = [record for record in records if all(record[key] == value for key, value in fields.items())]
    require(len(matches) == 1, f"Expected one matching record for {fields}, found {len(matches)}")
    return matches[0]


def check_digest(stream, expected, label):
    require(hashlib.file_digest(stream, "sha256").hexdigest() == expected,
            f"SHA-256 mismatch: {label}")


def check_file(path, expected):
    with (STUDY / path).open("rb") as stream:
        check_digest(stream, expected, path)


def check_tar_members(archive, members):
    files = [member.name for member in archive.getmembers() if member.isfile()]
    require(len(files) == len(set(files)), f"Duplicate members in {archive.name}")
    for path, expected in members.items():
        with archive.extractfile(path) as stream:
            check_digest(stream, expected, f"{archive.name}::{path}")


def verify_hashes():
    inventory = (STUDY / "evidence.sha256").read_text(encoding="utf-8").splitlines()
    for entry in inventory:
        expected, path = entry.split("  ", 1)
        require((STUDY / path).resolve().is_relative_to(STUDY), f"Invalid inventory path: {path}")
        check_file(path, expected)

    manifest = read_json("baseline/manifest.json")
    archive_path = "baseline/" + manifest["archive"]
    check_file(archive_path, manifest["archive_sha256"])
    with tarfile.open(STUDY / archive_path) as archive:
        check_tar_members(archive, manifest["input_sha256"])
    sections = "inputs/designs/flying-wing-1/geometry/b19/sections.json"
    require(manifest["input_sha256"][sections] == manifest["geometry"]["sections_sha256"] == B19_SECTIONS,
            "Frozen B19 sections do not match the issue geometry SHA-256")

    for case in ("c4", "c5"):
        replay = read_json(f"history/{case}-w7-replay.json")
        with tarfile.open(STUDY / f"history/{case}-frozen.tar.gz") as archive:
            with archive.extractfile(replay["evaluation"] + "/archive-sha256.json") as stream:
                members = json.load(stream)
            check_tar_members(archive, members)
            for name in ("candidate.json", "sections.json", "definition.json", "workbook.xlsx"):
                path = [path for path in members if path.endswith("/" + name)]
                require(len(path) == 1 and members[path[0]] == replay["sha256"][name],
                        f"{case} replay digest for {name} differs from packaged input")

    for name, expected in read_json("sections/mh45-provenance.json")["file_sha256"].items():
        check_file(f"sections/sources/{name}", expected)
    for name, provenance in (
        ("tunnel/n64212.dat", "tunnel/naca-provenance.json"),
        ("cfd/fx63137-ananda-coordinates.csv", "tunnel/ananda-provenance.json"),
        ("cfd/fx63137-ananda-coordinates.csv", "tunnel/ananda-full-size-provenance.json"),
    ):
        check_file(name, read_json(provenance)["foil_sha256"])
    with tarfile.open(STUDY / "cruise/b19-benchmark-raw.tar.gz") as archive:
        benchmark = read_json("cruise/b19-benchmark.json")
        check_tar_members(archive, {"benchmark.jsonl": benchmark["raw_timings_sha256"]})
    return f"{len(inventory)} evidence file hashes and the source manifests"


def strip_sum(data, column, band_mm=None):
    if band_mm is None:
        return math.fsum(float(row[column]) for row in data)
    terms = []
    for row in data:
        left, right = float(row["left_mm"]), float(row["right_mm"])
        overlap = max(0.0, min(right, band_mm) - max(left, -band_mm))
        terms.append(float(row[column]) * overlap / (right - left))
    return math.fsum(terms)


def verify_b19():
    original = rows("b19-4deg-strips.csv")
    binned = rows("baseline/b19-4deg-binned.csv")
    overlay = rows("baseline/b19-overlay-summary.csv")
    semispan = read_json("baseline/manifest.json")["geometry"]["bare_semispan_m"] * 1000
    near(binned[0]["left_mm"], -semispan, 1e-8, "B19 left partial end bin")
    near(binned[-1]["right_mm"], semispan, 1e-8, "B19 right partial end bin")
    for series, (column, total, within_50, within_150) in ISSUE_SERIES.items():
        main = strip_sum(original, column)
        recorded = one(overlay, series=series)
        near(strip_sum(binned, series), main, 1e-8, series + " rebinned force")
        for source, field in ((original, column), (binned, series)):
            near(strip_sum(source, field, 50), within_50, 1e-8, series + " ±50 mm")
            near(strip_sum(source, field, 150), within_150, 1e-8, series + " ±150 mm")
        for key, expected in (
            ("main_bands_N", main), ("total_N", total), ("outside_bands_N", total - main),
            ("centre_50_percent", 100 * within_50 / total),
            ("centre_150_percent", 100 * within_150 / total),
        ):
            near(recorded[key], expected, 1e-8, f"{series} {key}")

    original_cfd = read_json("cfd/comparison.json")["replay_original_issue_strip_comparison"]
    for case, series in (("b19-coarse-4", "OpenFOAM, 438k"),
                         ("b19-fine-4", "OpenFOAM, 719k"),
                         ("b19-finned-4", "OpenFOAM with fins, 730k")):
        solve = read_json(f"cfd/{case}.json")
        compare = original_cfd[case]
        data = rows(f"cfd/{case}-strips.csv")
        column, total, within_50, within_150 = ISSUE_SERIES[series]
        require(solve["reference"]["section_sha256"] == B19_SECTIONS, case + " geometry")
        near(solve["terminal"]["lift_n"], total, 0.0005, case + " terminal force")
        near(compare["published_span_strips_sum_n"], strip_sum(original, column), 2e-6, case + " band closure")
        near(strip_sum(data, "lift_n", 50), within_50, 2e-6, case + " CFD ±50 mm")
        near(strip_sum(data, "lift_n", 150), within_150, 2e-6, case + " CFD ±150 mm")
        near(strip_sum(data, "lift_n"), solve["terminal"]["lift_n"], 2e-8, case + " CFD full force closure")

    score = read_json("baseline/p03-scorecard.json")
    ll = one(score, case="b19-bare-ll16-alpha4")
    near(ll["CL"], 0.1110690568, 1e-8, "Issue LL16 4° CL")
    for run in score:
        near(run["closure_N"], 0.0, 0.001, run["case"] + " strip force closure")
        near(run["max_mirror_lift_difference_N"], 0.0, 0.001, run["case"] + " force symmetry")
    return "B19 published strip forces, central shares and LL/AVL/CFD closure"


def verify_fx():
    measured = rows("tunnel/ananda-indexed-80k.csv") + rows("cfd/fx63137-ananda-holdout.csv")
    reference = rows("tunnel/ananda-4deg-numeric-crosscheck.csv")
    errors = {"CL": 0.0008, "CD": 0.00012, "CM": 0.00007}
    coefficients = {}
    for run in ("0433aj", "0434aj"):
        for branch in ("up", "down"):
            thesis = (row for row in measured if row["run"] == run and row["branch"] == branch)
            bracket = sorted(
                ({key: float(row[key]) for key in ("alpha_deg", *errors)} for row in thesis),
                key=lambda row: row["alpha_deg"],
            )
            expected = interpolate(*bracket, 4.0)
            coefficients[run, branch] = expected
            for key, tolerance in errors.items():
                quantity = "Cm" if key == "CM" else key
                match = one(reference, run=run, branch=branch, quantity=quantity)
                near(match["thesis"], expected[key], 1e-10, f"{run} {branch} {key} at 4 degrees")
                near(match["paper_vector"], expected[key], tolerance, f"{run} {branch} {key} vector check")

    score = read_json("cfd/fx63137-holdout-score.json")
    require(score["run"] == "0434aj", "FX CFD 100k anchor must use the corresponding thesis run")
    for case, cells, chord, expected in (
        ("fx63137-alpha-4", 666724, 0.0762, (0.793177555, 0.081651324, -0.177988856)),
        ("true-scale-fx63137-alpha-4", 1004018, 0.0889, (0.774650105, 0.079235264, -0.172631853)),
    ):
        solve = read_json(f"cfd/{case}.json")
        record = one(score["cfd_comparisons"], case=case)
        require(solve["mesh_quality"]["cells"] == record["cells"] == cells, f"{case} mesh cell count")
        near(solve["reference"]["chord_m"], chord, 1e-9, f"{case} reference chord")
        for key, target in zip(errors, expected):
            predicted = solve["terminal"][key.lower()]
            near(predicted, target, 1e-8, f"{case} terminal {key}")
            for branch in ("up", "down"):
                actual = record["branches"][branch][key]
                observed = coefficients[score["run"], branch][key]
                near(actual["experiment"], observed, 1e-10, f"{case} {branch} measured {key}")
                near(actual["cfd"], predicted, 1e-10, f"{case} {branch} predicted {key}")
                near(actual["signed_cfd_minus_experiment"], predicted - observed, 1e-10,
                     f"{case} {branch} signed error in {key}")
    return "independent FX branch interpolation and the scaled and true-scale CFD anchors"


def quarter_chord_datum(stations):
    """Area-weight the quarter chord of a locally linear planform."""
    areas, moments = [], []
    for (y0, le0, c0), (y1, le1, c1) in zip(stations, stations[1:]):
        width = y1 - y0
        q0, q1 = le0 + c0 / 4, le1 + c1 / 4
        areas.append(width * (c0 + c1) / 2)
        # Midpoint Simpson quadrature integrates the quadratic chord-times-position exactly.
        moments.append(width * (c0 * q0 + (c0 + c1) * (q0 + q1) + c1 * q1) / 6)
    return math.fsum(moments) / math.fsum(areas)


def translated_pitch(cm, cl, cd, alpha_deg, dx_over_mac):
    alpha = math.radians(alpha_deg)
    return cm + dx_over_mac * (cl * math.cos(alpha) + cd * math.sin(alpha))


def verify_naca_pitch(points, observations):
    stations = sorted(tuple(float(row[key]) for key in ("y_m", "x_le_m", "chord_m"))
                      for row in rows("tunnel/naca-geometry.csv") if row["case"] == HOLDOUT)
    x_datum = quarter_chord_datum(stations)
    measured = float(one(observations, case=HOLDOUT, quantity="dCm_dCL")["value"])
    near(measured, -0.04264, 1e-10, "TN 2284 measured 45 degree pitch slope")
    frozen = rows("tunnel/naca-predictions.csv")
    translated = rows("tunnel/naca-pitch-datum-correction.csv")
    for solver, expected, before in (
        ("LL", -0.197868004562, -0.224916199467),
        ("AVL", -0.027842743508, -0.054809378359),
    ):
        lifts, corrected, original = [], [], []
        for angle in (-2.0, 0.0, 2.0, 4.0, 6.0):
            case = dict(case=HOLDOUT, solver=solver, alpha_deg=str(angle), status="ok")
            row = one(frozen, **case)
            record = one(translated, **case)
            x_orig = literal_eval(row["xyz_ref_m"])[0]
            dx = x_datum - x_orig
            near(dx, 0.0141962454945, 1e-10, f"{solver} 45 degree pitch datum shift")
            near(record["dx_m"], dx, 1e-10, f"{solver} stored pitch datum shift")
            cm, cl, cd, mac = (float(row[key]) for key in ("Cm", "CL", "CD", "c_ref_m"))
            corrected_cm = translated_pitch(cm, cl, cd, angle, dx / mac)
            near(record["Cm_corrected"], corrected_cm, 1e-10, f"{solver} translated Cm at {angle} degrees")
            lifts.append(cl)
            corrected.append(corrected_cm)
            original.append(cm)
        observed_record = one(points, case=HOLDOUT, solver=solver, quantity="dCm_dCL")
        corrected_slope = statistics.linear_regression(lifts, corrected).slope
        original_slope = statistics.linear_regression(lifts, original).slope
        near(corrected_slope, expected, 1e-10, f"{solver} corrected 45 degree pitch slope")
        near(original_slope, before, 1e-10, f"{solver} frozen 45 degree pitch slope")
        near(observed_record["prediction"], corrected_slope, 1e-10, f"{solver} scored corrected pitch slope")
        near(observed_record["original_datum_prediction"], original_slope, 1e-10, f"{solver} scored frozen pitch slope")
        near(observed_record["error"], corrected_slope - measured, 1e-10, f"{solver} pitch slope error")


def verify_naca():
    scores = rows("tunnel/naca-errors.csv")
    points = rows("tunnel/naca-point-comparison.csv")
    observations = rows("tunnel/naca-observations.csv")
    experimental = {float(row["eta"]): float(row["value"]) for row in observations
                    if row["case"] == HOLDOUT and row["quantity"] == "dcl_chord_over_dCL_cavg"}
    stations = sorted(experimental)
    require(len(stations) == 7, "TN 2284 +45 degree measured-station count changed")
    edges = [stations[0], *[(a + b) / 2 for a, b in zip(stations, stations[1:])], stations[-1]]
    widths = [b - a for a, b in zip(edges, edges[1:])]
    for solver, expected in (("LL", 0.1759731102), ("AVL", 0.0512261043)):
        matches = sorted(
            (row for row in points if row["case"] == HOLDOUT and row["solver"] == solver
             and row["quantity"] == "span-load slope"),
            key=lambda row: float(row["eta"]),
        )
        require([float(row["eta"]) for row in matches] == stations, f"{solver} measured station coverage")
        measurements = [experimental[point] for point in stations]
        require([float(row["measurement"]) for row in matches] == measurements,
                f"{solver} score rows do not use the measured span-load values")
        residuals = [float(row["prediction"]) - value for row, value in zip(matches, measurements)]
        mae = statistics.fmean(map(abs, residuals), weights=widths)
        score = one(scores, case=HOLDOUT, solver=solver, quantity="span-load slope")
        near(mae, expected, 1e-8, f"TN 2284 {solver} fixed holdout MAE")
        near(score["MAE"], mae, 1e-10, f"TN 2284 {solver} score aggregation")
        require(score["attempted"] == score["valid"] == "7", f"{solver} holdout coverage")
    verify_naca_pitch(points, observations)
    return "swept TN 2284 holdout loading error and corrected pitch slopes"


def verify_scores_and_refusals():
    cases = rows("adapters/scorecard.csv")
    for case, reason in (
        ("vsm-perpendicular-b19-bare-n32-d0-v9.64944-a4-up", "legs cross"),
        ("machupx-nonlinear-b19-bare-n64-d0-v9.64944-a4-up", "failed to converge"),
        ("machupx-nonlinear-b19-full-n32-d0-v9.64944-a4-up", "strip bounds"),
    ):
        record = one(cases, id=case)
        require(record["status"] == "error" and reason in record["reason"] and not record["lift_n"],
                f"Refused case is missing its failure or has a reported lift: {case}")
    flow5 = "flow5-thick-xfoil-b19-bare-n28-c8-v9.64944-a4-"
    missing = one(cases, id=flow5 + "f5post")
    recovered = one(cases, id=flow5 + "f5repanel")
    require(missing["status"] == "no_operating_point" and not missing["lift_n"]
            and recovered["status"] == "ok" and float(recovered["lift_n"]) > 0,
            "flow5 XFOIL refusal and repanelled recovery must remain distinct")
    diagnostic = one(cases, id="vsm-rib-b19-full-n32-d4.86756-v12-a5.89444-up")
    require(diagnostic["solver_status"] == "ok" and diagnostic["status"] == "diagnostic_only"
            and diagnostic["final_polar_screen_passes"] == "False",
            "Unsupported finned VSM polar coverage promoted into an eligible screen")

    w7 = read_json("baseline/w7-native-fit-check.json")
    near(w7["saved_first_limit_m_s"], 9.054025123, 1e-8, "Saved W7 production first limit")
    near(w7["saved_first_y_m"], 0.08436749425, 1e-9, "Saved W7 first-limit station")
    experiments = read_json("baseline/w7-experimental.json")["predictions"]
    for method, expected in (("cl", 7.72686855), ("cl_norm", 15.46051882)):
        record = one(experiments, case=f"bare-neutral-{method}", factor_scale=1.0)
        near(record["v_stall_m_s"], expected, 1e-8, f"AVL {method} first-limit sensitivity")
        require(record["decision_status"] == "insufficient_evidence", f"W7 {method} decision scope")
    cruise = read_json("cruise/b19-cruise.json")["production_12_m_s_replay"]
    near(cruise["power"]["electrical_power_w"]["replay"], 17.413754447, 1e-6, "12 m/s production power")
    near(cruise["flight"]["drag_n"]["replay"], 0.518736233, 1e-8, "12 m/s production drag")
    for case, speed in (("c4", 7.649302799), ("c5", 8.023399797)):
        replay = read_json(f"history/{case}-w7-replay.json")
        near(replay["modeled_first_section_limit"]["v_stall_ms"], speed, 1e-8, case + " archived first limit")
    benchmark = read_json("cruise/b19-benchmark.json")
    trials = benchmark["per_trial"]
    require(benchmark["complete"] and [trial["process_state"] for trial in trials] == ["cold"] + ["warm"] * 3,
            "B19 benchmark requires one cold run and three warm runs")
    warm_median = statistics.median(trial["public_roundtrip_s"] for trial in trials[1:])
    near(benchmark["warm_median_public_roundtrip_s"], warm_median, 1e-8, "B19 warm median runtime")
    for trial in trials:
        for key, count in benchmark["issue_baseline"]["solver_calls"].items():
            require(trial["solver_calls"][key] == count, f"B19 benchmark solver calls: {key}")
    return "solver refusals, W7 bounds, cruise power, history and benchmark calls"


class HtmlLinks(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.anchors = set()
        self.links = set()
        self.feed(text)

    def handle_starttag(self, tag, attributes):
        values = dict(attributes)
        self.anchors.update(values[key] for key in ("id", "name") if values.get(key))
        self.links.update(values[key] for key in ("href", "src") if values.get(key))


def anchors(path):
    text = path.read_text(encoding="utf-8")
    values = HtmlLinks(text).anchors
    if path.suffix.lower() == ".md":
        for title in re.findall(r"^#{1,6} +(.+?)\s*$", text, re.M):
            slug = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
            count, candidate = 0, slug
            while candidate in values:
                count += 1
                candidate = f"{slug}-{count}"
            values.add(candidate)
    return values


def verify_links():
    from .report.build import render

    report = STUDY / "REPORT.html"
    require(report.read_text(encoding="utf-8") == render(), "REPORT.html differs from the report builder")
    links = [(report, href) for href in HtmlLinks(report.read_text(encoding="utf-8")).links]
    for source in STUDY.rglob("*.md"):
        text = source.read_text(encoding="utf-8")
        links.extend((source, href) for href in re.findall(r"\]\(([^()\s]+)\)", text))
    queue = rows("probe-queue.csv")
    require({row["id"] for row in queue} == {"H01", *(f"P{i:02}" for i in range(12))},
            "Probe queue is incomplete")
    for row in queue:
        require(row["status"] in {"complete", "partial"} and row["outcome"] and row["evidence"],
                f"Probe {row['id']} lacks a recorded outcome")
        links.append((STUDY / "probe-queue.csv", row["evidence"]))
    checked = set()
    for source, href in links:
        # The HTML embeds several large data URLs. Only local references are resolved.
        if href.startswith(("data:", "https:", "http:", "mailto:")):
            continue
        parsed = urlsplit(href)
        path = (source.parent / unquote(parsed.path)).resolve() if parsed.path else source
        require(path.is_relative_to(ROOT) and path.exists(), f"Broken link: {source.relative_to(ROOT)} → {href}")
        fragment = unquote(parsed.fragment)
        if fragment and path.suffix.lower() in {".html", ".md"}:
            require(fragment in anchors(path), f"Unknown anchor: {source.relative_to(ROOT)} → {href}")
        checked.add((source, path, fragment))
    return f"{len(checked)} local references and the generated HTML"


def main():
    try:
        for verify in (verify_hashes, verify_b19, verify_fx, verify_naca, verify_scores_and_refusals, verify_links):
            print("Verified", verify())
    except (ValueError, OSError, KeyError, tarfile.TarError) as error:
        print(f"Evidence verification failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
