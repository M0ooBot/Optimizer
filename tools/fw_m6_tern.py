"""Recompute the controlled Tern sizing fixture and verify its saved evidence."""

import argparse
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from time import perf_counter


DESIGN = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m6/review/inputs/tern"
PARENT_SHA256 = "7d30bb3cdaa2017a35ed6ee0fa6796acebfcb970c31f82f1366533be80470627"
SIDEFORCE = {"cruise": 2.53568, "slow": 2.38568}
UNAVAILABLE = "Slow flight was outside the scope of this comparison run."


@dataclass(frozen=True)
class Trial:
    run_id: str
    revision: str
    height_mm: int
    chord_mm: int
    include_slow: bool = True


TRIALS = (
    Trial("t24-replay", "T-1", 100, 100),
    Trial("t25", "T-2", 130, 100),
    Trial("t26", "T-3", 140, 95),
    Trial("t27", "T-4", 125, 100, include_slow=False),
)


def geometry_for(baseline, trial):
    geometry = deepcopy(baseline)
    fins, wing, fixed = (geometry[key] for key in ("fins", "wing", "fixed_airframe"))
    dimensions = {"fins.height_mm": trial.height_mm, "fins.chord_mm": trial.chord_mm}
    changes = []
    for param in geometry["edit_parameters"]:
        value = dimensions[param["id"]]
        if value not in range(param["min"], param["max"] + 1, param["step"]):
            raise ValueError(f'{param["id"]}={value} is off the saved edit grid')
        changes.append({"id": param["id"], "parent_value": param["value"],
                        "value": value, "units": param["units"]})
        param["value"] = value

    height, chord = trial.height_mm / 1000, trial.chord_mm / 1000
    root_x, root_y, root_z = (fins[key] for key in ("root_le_x_m", "root_abs_y_m", "root_z_m"))
    planform, = geometry["planform"]
    for y in (-root_y, root_y):
        wing_tip = [x for x, station in zip(planform["x_m"], planform["y_m"], strict=True)
                    if station == y]
        if not wing_tip or root_x < min(wing_tip) or root_x + chord > max(wing_tip):
            raise ValueError("Fin root extends outside the wing tip")
    if fins["count"] != 2 or root_y != wing["span_m"] / 2 or fins["shape"] != "vertical rectangle":
        raise ValueError("Expected two vertical rectangular fins at the wing tips")

    area = fins["count"] * height * chord
    fin_mass = area * fins["areal_density_kg_m2"]
    mass = fixed["mass_kg"] + fin_mass
    pair_cg = (root_x + chord / 2, 0, root_z + height / 2)
    cg = [(fixed["mass_kg"] * fixed[f"cg_{axis}_m"] + fin_mass * station) / mass
          for axis, station in zip("xyz", pair_cg, strict=True)]
    quarter_chord = root_x + chord / 4
    fins.update(height_m=height, chord_m=chord, root_te_x_m=round(root_x + chord, 12),
                quarter_chord_x_m=round(quarter_chord, 12), pair_area_m2=round(area, 12),
                pair_mass_kg=round(fin_mass, 12), pair_cg_xyz_m=[round(value, 12) for value in pair_cg],
                yaw_arm_m=round(quarter_chord - cg[0], 12))
    geometry["installed"] = {"mass_kg": round(mass, 12),
                             "cg_xyz_m": [round(value, 12) for value in cg]}
    geometry["parameter_inputs"] = changes
    return geometry


def size_case(source, baseline, geometry, limit):
    case = deepcopy(source)
    condition, point = case["condition"], case["point"]
    wing, fins, installed = (geometry[key] for key in ("wing", "fins", "installed"))
    mass = installed["mass_kg"]
    cg_x = installed["cg_xyz_m"][0]
    condition.update(mass_kg=mass, cg_x_m=cg_x)
    pressure = 0.5 * condition["density_kg_m3"] * condition["speed_ms"] ** 2
    area_ratio = fins["pair_area_m2"] / wing["area_m2"]
    cn_beta = -0.004 + SIDEFORCE[case["case_id"]] * area_ratio * fins["yaw_arm_m"] / wing["span_m"]
    cd_fin = 0.012 * area_ratio
    trim = point["symmetric_trim_deg"] + 100 * (cg_x - baseline["installed"]["cg_xyz_m"][0])
    up_reserve, down_reserve = trim + 15, 15 - trim
    lift = mass * 9.80665

    width = wing["span_m"] / 4
    strip_area = width * wing["chord_m"]
    rows = []
    for index, fraction in enumerate((0.20, 0.30, 0.30, 0.20)):
        y = ((index + 0.5) * width) - wing["span_m"] / 2
        strip_lift = fraction * lift
        rows.append({"y_m": round(y, 12), "lift_n": round(strip_lift, 12),
                     "cl": round(strip_lift / (pressure * strip_area), 12), "limit": limit})
    point.update(cn_beta_per_rad=round(cn_beta, 12), cd_fin=round(cd_fin, 12),
                 drag_fin_n=round(pressure * wing["area_m2"] * cd_fin, 12),
                 symmetric_trim_deg=round(trim, 12), up_reserve_deg=round(up_reserve, 12),
                 down_reserve_deg=round(down_reserve, 12), reserve_deg=round(min(up_reserve, down_reserve), 12),
                 up_limit_deg=-15, down_limit_deg=15, lift_n=round(lift, 12))
    return case, rows


def recompute(baseline, trial):
    record = deepcopy(baseline)
    geometry = geometry_for(baseline["geometry"], trial)
    record.update(run_id=trial.run_id, revision=trial.revision, status="evaluated",
                  parent_run_id=baseline["run_id"], coverage_complete=trial.include_slow,
                  input_hashes={"parent_result_sha256": PARENT_SHA256}, geometry=geometry,
                  cases=[], series=[])
    for key in ("installed inertia", "signed roll effectiveness", "total drag"):
        record["gaps"].append({"quantity": key, "status": "unavailable",
                               "reason": "Outside the sizing equations."})
    limit = baseline["summary"]["limits"]["section_cl_max"]
    for source, table in zip(baseline["cases"], baseline["series"], strict=True):
        if source["case_id"] == "slow" and not trial.include_slow:
            condition = dict(source["condition"], mass_kg=geometry["installed"]["mass_kg"],
                             cg_x_m=geometry["installed"]["cg_xyz_m"][0])
            record["cases"].append({"case_id": "slow", "condition": condition,
                                    "support": "unavailable", "reason": UNAVAILABLE})
            record["gaps"].append({"case_id": "slow", "quantity": "operating point and strip loads",
                                   "status": "unavailable", "reason": UNAVAILABLE})
            continue
        case, rows = size_case(source, baseline["geometry"], geometry, limit)
        record["cases"].append(case)
        record["series"].append(dict(table, rows=rows))
    return record


def check_baseline(baseline, replay):
    assert replay["geometry"]["installed"] == baseline["geometry"]["installed"]
    for parent, recalculated in zip(baseline["cases"], replay["cases"], strict=True):
        assert parent["condition"] == recalculated["condition"]
        for quantity, original_value in parent["point"].items():
            assert isclose(original_value, recalculated["point"][quantity], rel_tol=0, abs_tol=5e-10), quantity
    for parent, recalculated in zip(baseline["series"], replay["series"], strict=True):
        for row, result in zip(parent["rows"], recalculated["rows"], strict=True):
            assert dict(result, cl=round(result["cl"], 5)) == row


def verify_saved(record):
    from planeopt.fw_results import EvidenceError, inspect_saved

    run_id = record["run_id"]
    inventory = inspect_saved(DESIGN, run_id, "list_results")
    assert inventory["run"]["revision"] == record["revision"]
    assert inventory["run"]["parent_run_id"] == record.get("parent_run_id")
    assert inventory["run"]["completeness"] == record.get("coverage_complete")
    assert inventory["counts"]["series"] == len(record["series"])
    assert inventory["counts"]["plots"] == len(record["series"])
    assert inventory["counts"]["gaps"] == len(record["gaps"])
    geometry = inspect_saved(DESIGN, run_id, "get_design_geometry")["geometry"]
    assert geometry["fins"] == record["geometry"]["fins"]
    assert geometry["edit_parameters"] == record["geometry"]["edit_parameters"]
    assert geometry["installed"] == record["geometry"]["installed"]
    for case in record["cases"]:
        case_id = case["case_id"]
        result = inspect_saved(DESIGN, run_id, "get_operating_point", case_id=case_id)
        assert result["case"] == case
        diagnostics = inspect_saved(DESIGN, run_id, "get_solver_diagnostics", case_id=case_id)
        assert diagnostics["diagnostics"]["stability"] == record["diagnostics"]["stability"]
        if case["support"] == "unavailable":
            assert not result["evidence_ids"] and diagnostics["gaps"][0]["status"] == "unavailable"
            try:
                inspect_saved(DESIGN, run_id, "get_spanwise_data", case_id=case_id, evidence_id=f"{case_id}.span")
            except EvidenceError:
                continue
            raise AssertionError("Unavailable case exposed strip data")
        table, = (table for table in record["series"] if table["case_id"] == case_id)
        evidence_id, = result["evidence_ids"]
        first = inspect_saved(DESIGN, run_id, "get_spanwise_data", case_id=case_id,
                              evidence_id=evidence_id, limit=2)
        last = inspect_saved(DESIGN, run_id, "get_spanwise_data", case_id=case_id,
                             evidence_id=evidence_id, limit=2, cursor=first["next_cursor"])
        assert first["rows"] + last["rows"] == table["rows"]
        assert first["total_rows"] == 4 and last["next_cursor"] is None
        assert isclose(sum(row["lift_n"] for row in table["rows"]), case["point"]["lift_n"], abs_tol=1e-10)
        plot = inspect_saved(DESIGN, run_id, "get_plot", case_id=case_id, plot_id=evidence_id)
        assert plot["format"] == "image/png" and plot["rows_plotted"] == 4
        assert plot["image_base64"].startswith("iVBORw0KGgo")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Create missing fixture files before checking them.")
    args = parser.parse_args()

    path = DESIGN / "runs/t24/result.json"
    original = path.read_bytes()
    if sha256(original).hexdigest() != PARENT_SHA256:
        parser.error("The immutable T-1 input does not match the frozen SHA-256")
    baseline = json.loads(original)

    start = perf_counter()
    records = [recompute(baseline, trial) for trial in TRIALS]
    check_baseline(baseline, records[0])
    print(f"Sizing and baseline parity: {1e3 * (perf_counter() - start):.3f} ms")
    for record in records:
        path_out = DESIGN / "runs" / record["run_id"] / "result.json"
        payload = (json.dumps(record, indent=2, allow_nan=False) + "\n").encode()
        if args.write and not path_out.exists():
            path_out.parent.mkdir(exist_ok=True)
            with path_out.open("xb") as output:
                output.write(payload)
        if path_out.read_bytes() != payload:
            parser.error(f"{path_out} differs from recomputed data")
        print(f'{record["run_id"]}  {sha256(payload).hexdigest()}')

    start = perf_counter()
    for record in (baseline, *records):
        verify_saved(record)
    assert path.read_bytes() == original
    print(f"Saved reader verification: {1e3 * (perf_counter() - start):.3f} ms")


if __name__ == "__main__":
    main()
