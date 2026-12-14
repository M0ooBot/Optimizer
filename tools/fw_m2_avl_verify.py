"""Replay captured AVL validation cases and check frozen physical tolerances."""

import argparse
import csv
from math import isclose, radians
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from planeopt.fw_successor_avl import enrich_avl, transfer_body_moment
from planeopt.fw_successor_native import NativeResult, _native_strips, _totals
from planeopt.fw_successor_store import read_successor_curve, read_successor_raw, read_successor_run
from tools.fw_m2_avl_reference import replay


def read_case(directory):
    record = json.loads((directory / "record.json").read_text())
    raw = (directory / "strips.txt").read_text()
    loads = record["loads"]
    for strip, row in zip(loads["strips"], (row for _, _, rows in _native_strips(raw) for row in rows), strict=True):
        if strip["strip_id"] != row[0]:
            raise ValueError("AVL native strip IDs disagree")
        # The initial stock capture predates the field-index fix. Recover these
        # values from the labeled native file and preserve the original record.
        strip.update(cl_local=row[9], cl_normal=row[8], cd_local=row[10])
    loads["totals"]["coefficients"] = _totals((directory / "totals.txt").read_text())
    return dict(record, loads=loads, reference=replay(directory), raw_names=sorted(
        path.name for path in directory.iterdir() if path.is_file() and path.suffix != ".json"
    ))


def equivalent(left, right, location="root"):
    if isinstance(left, dict) and isinstance(right, dict) and left.keys() == right.keys():
        for key in left:
            equivalent(left[key], right[key], f"{location}.{key}")
    elif isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
        for index, (a, b) in enumerate(zip(left, right, strict=True)):
            equivalent(a, b, f"{location}[{index}]")
    elif type(left) is float and type(right) is float:
        if not isclose(left, right, rel_tol=5e-6, abs_tol=5e-5):
            raise ValueError(f"Parity mismatch at {location}: {left} versus {right}")
    elif type(left) is not type(right) or left != right:
        raise ValueError(f"Parity mismatch at {location}: {left} versus {right}")


def compare_direct(left, right):
    for name in ("condition", "state", "totals", "closure", "support", "strips"):
        equivalent(left["loads"][name], right["loads"][name], name)
    for name in ("mesh", "stability", "moment", "reference", "induced_drag"):
        equivalent(left["reference"][name], right["reference"][name], name)
    if left["raw_names"] != right["raw_names"]:
        raise ValueError("AVL raw output inventory differs")
    for name in ("requested_cases", "scheduled_tasks", "native_invocations", "operating_points", "retries",
                 "lifting_line_attempts", "trim_iterations"):
        if left["counts"][name] != right["counts"][name]:
            raise ValueError(f"Changed direct numerical work at {name}")


def coefficients(record):
    return record["loads"]["totals"]["coefficients"]


def center_share(rows):
    def center_force(row):
        left, right = sorted(float(row[key][1]) for key in ("edge_start_xyz_m", "edge_end_xyz_m"))
        fraction = max(0., min(.15, right) - max(-.15, left)) / (right - left)
        return -row["force_wind_n"][2] * fraction

    return sum(map(center_force, rows)) / sum(-row["force_wind_n"][2] for row in rows)


def check_stock(first_path, stock_path, archived):
    first = read_case(first_path)
    records = {path.name: read_case(path) for path in stock_path.iterdir() if path.is_dir()}
    compare_direct(first, records["trim-repeat"])

    trim = records["fixed-trim"]
    shifted = records["transfer"]
    trim_ref, shifted_ref = trim["reference"]["reference"], shifted["reference"]["reference"]
    force = trim["loads"]["totals"]["force_body_n"]
    equivalent(force, shifted["loads"]["totals"]["force_body_n"], "airfoil force")
    predicted = transfer_body_moment(trim["reference"]["moment"]["body_about_reference_nm"], force,
                                     trim_ref["point_geometry_m"], shifted_ref["point_geometry_m"])
    measured = shifted["reference"]["moment"]["body_about_reference_nm"]
    transfer_error = np.subtract(predicted, measured).tolist()
    if max(map(abs, transfer_error)) > shifted["reference"]["moment"]["tolerance_nm"]:
        raise ValueError("Direct reference transfer did not close")

    positive, negative = (records[f"roll-{direction}"] for direction in ("positive", "negative"))
    a, b = coefficients(positive), coefficients(negative)
    for name in ("CLtot", "CDtot", "Cmtot", "CDff", "CYtot", "Cltot", "Cntot"):
        sign = -1 if name in ("CYtot", "Cltot", "Cntot") else 1
        if abs(a[name] - sign * b[name]) > 5e-5:
            raise ValueError(f"Asymmetric mirror mismatch in {name}")
    rhs = list(reversed(negative["loads"]["strips"]))
    mirror_errors = []
    for left, right in zip(positive["loads"]["strips"], rhs, strict=True):
        for name in ("leading_edge_xyz_m", "force_body_n"):
            equivalent(left[name], (np.asarray(right[name]) * [1, -1, 1]).tolist(), name)
        mirror_errors.append(abs(left["force_body_n"][2] - right["force_body_n"][2]))
    roll_derivative = positive["reference"]["stability"]["coefficients"]["Cld02"]
    alpha = radians(a["Alpha"])
    def roll_stability(row):
        return row["Cltot"] * np.cos(alpha) + row["Cntot"] * np.sin(alpha)

    roll_slope = (roll_stability(a) - roll_stability(b)) / 8
    if roll_slope * roll_derivative <= 0:
        raise ValueError("Differential-command derivative sign disagrees with direct states")

    lift_curve = [coefficients(records[f"alpha{angle}"])["CLtot"] for angle in (3, 5, 7)]
    slope = (lift_curve[2] - lift_curve[0]) / radians(4.)
    native_slope = records["alpha5"]["reference"]["stability"]["coefficients"]["CLa"]
    if not lift_curve[0] < lift_curve[1] < lift_curve[2] or abs(slope - native_slope) > .08:
        raise ValueError("Direct lift curve disagrees with the native alpha derivative")
    coarse, fine = (records[name] for name in ("mesh6", "alpha5"))
    if coarse["reference"]["mesh"] == fine["reference"]["mesh"]:
        raise ValueError("Unequal mesh did not change the mesh identity")

    baseline = next(row for row in json.loads((archived / "p03-scorecard.json").read_text())
                    if row["case"] == "b19-bare-avl-alpha4")
    reference = records["archive-bare4"]
    archived_condition = json.loads((archived / "manifest.json").read_text())["issue_baseline"]
    match_fields = (
        (reference["loads"]["condition"]["density_kg_m3"], archived_condition["atmosphere"]["density_kg_m3"]),
        (reference["loads"]["condition"]["speed_ms"], baseline["speed_m_s"]),
        (reference["loads"]["state"]["alpha_deg"], baseline["alpha_deg"]),
        (reference["loads"]["state"]["pitch_deg"], baseline["pitch_deg"]),
        (reference["loads"]["state"]["roll_deg"], 0.),
        (reference["reference"]["reference"]["point_geometry_m"], list(map(float, baseline["xyz_ref_m"]))),
        (len(reference["loads"]["strips"]), baseline["strip_count"]),
        (reference["reference"]["reference"]["dimensions"]["area_m2"], baseline["s_ref_m2"]),
        (reference["reference"]["reference"]["dimensions"]["span_m"], baseline["b_ref_m"]),
        (reference["reference"]["reference"]["dimensions"]["chord_m"], baseline["c_ref_m"]),
        (coefficients(reference)["CDff"], baseline["CD_trefftz"]),
    )
    for actual, expected in match_fields:
        equivalent(actual, expected, "archive bound condition")
    if {surface["chordwise_panels"] for surface in reference["reference"]["mesh"]["surfaces"]} != {
        baseline["chordwise_count"]
    }:
        raise ValueError("Archived matched case uses a different chordwise mesh")
    with (archived / "b19-4deg-binned.csv").open() as stream:
        bins = list(csv.DictReader(stream))
    total = sum(float(row["Replay AVL"]) for row in bins)
    central = sum(float(row["Replay AVL"]) for row in bins
                  if float(row["left_mm"]) >= -150 and float(row["right_mm"]) <= 150)
    archived_share = central / total
    current_share = center_share(reference["loads"]["strips"])
    archive_error = abs(reference["loads"]["totals"]["lift_n"] - baseline["lift_N"])
    if archive_error > .02 or abs(archived_share - current_share) > .005:
        raise ValueError("Archived matched case exceeds frozen tolerance")
    return dict(cases={name: dict(counts=record["counts"], condition=record["loads"]["condition"],
                                  solver=record["loads"]["solver"], state=record["loads"]["state"],
                                  totals=record["loads"]["totals"], lift_coverage=len(record["loads"]["strips"]),
                                  force_closure=record["loads"]["closure"],
                                  stability=record["reference"]["stability"],
                                  moment_residual_nm=record["reference"]["moment"]["strip_residual_body_nm"])
                       for name, record in {"trim": first, **records}.items()},
                transfer_residual_nm=transfer_error, max_mirror_strip_lift_delta_n=max(mirror_errors),
                roll_direct_per_deg=roll_slope, roll_native_per_deg=roll_derivative,
                lift_curve_cl=lift_curve, lift_direct_per_rad=slope, lift_native_per_rad=native_slope,
                mesh_delta_coefficients={key: coefficients(coarse)[key] - coefficients(fine)[key]
                                         for key in ("CLtot", "CDtot", "Cmtot", "CDff")},
                matched_archive=dict(lift_error_n=archive_error, archived_center_fraction=archived_share,
                                     fresh_center_fraction=current_share))


def compare_preflight(first, stock, candidate):
    choices = dict(trim=first, **{name: stock / name for name in ("b06-trim", "roll-positive")})
    return {name: _compare_preflight(name, read_case(path), read_case(candidate / name))
            for name, path in choices.items()}


def _compare_preflight(name, stock, candidate):
    compare_direct(stock, candidate)
    return dict(case=name, stock_s=stock["counts"]["native_s"], candidate_s=candidate["counts"]["native_s"],
                strips=len(stock["loads"]["strips"]), parity=True)


def recovered(design, run_id):
    index = read_successor_run(design, run_id)
    case, = index["cases"]
    case_id = case["case_id"]
    curve, = case["curves"]
    rows = [row for page in range(len(curve["pages"]))
            for row in read_successor_curve(design, run_id, case_id, page=page)["rows"]]
    raw = {}
    for item in index["raw_artifacts"]:
        name = item["artifact_id"]
        buffer = bytearray()
        offset = 0
        while offset is not None:
            part = read_successor_raw(design, run_id, case_id, name, offset=offset)
            buffer.extend(part["data"])
            offset = part["next_offset"]
        raw[name] = bytes(buffer)
    loads = dict(case["loads"], strips=rows)
    loads["totals"]["coefficients"] = _totals(raw["totals.txt"].decode("ascii"))
    result = NativeResult(loads, raw, index["solver_counts"])
    reference = enrich_avl(SimpleNamespace(geometry=index["geometry"]), result)
    return dict(loads=loads, raw_names=sorted(raw), counts=result.counts, reference=reference)


def check_pairs(root):
    records = [row for line in (root / "measurements.jsonl").read_text().splitlines()
               if "arm" in (row := json.loads(line)) and "result" in row]
    from tools.fw_m2_avl_benchmark import ORDER

    if [(row["label"], row["arm"]) for row in records] != list(ORDER):
        raise ValueError("Incomplete or misordered AVL benchmark")
    loaded = {(row["label"], row["arm"]): recovered(root / row["arm"] / "flying-wing-1",
                                                     row["result"]["run_id"]) for row in records}
    for label in ("cold", "warm-1", "warm-2", "warm-3"):
        stock, candidate = (loaded[label, arm] for arm in ("stock", "candidate"))
        compare_direct(stock, candidate)
        if len(stock["loads"]["strips"]) != 380:
            raise ValueError("Paired raw output or strip coverage differs")
    return dict(pairs=4, strips_per_request=380, native_invocations_while_reading=0,
                samples=[dict(arm=r["arm"], label=r["label"], receipt_s=r["receipt_s"],
                              native_s=r["result"]["solver_counts"]["native_s"], resources=r["resources"])
                         for r in records])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode, paths in (("stock", ("first", "stock", "archived")),
                        ("preflight", ("first", "stock", "candidate")), ("pairs", ("root",))):
        command = sub.add_parser(mode)
        for path in paths:
            command.add_argument(path, type=Path)
    args = parser.parse_args()
    match args.mode:
        case "stock":
            result = check_stock(args.first, args.stock, args.archived)
        case "preflight":
            result = compare_preflight(args.first, args.stock, args.candidate)
        case "pairs":
            result = check_pairs(args.root)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
