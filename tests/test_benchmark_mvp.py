from copy import deepcopy
import json

from tools.benchmark_mvp import audit, cg_gate_failure, compare_evidence, flight_workload


def _record():
    sample = {
        "deflection_deg": -1.,
        "ll_full": {"same_geometry": True, "meshes": [
            {"strips_per_interval": strips, "valid": False, "reason": "Elevon stop"}
            for strips in (8, 16)
        ]},
        "ll_main": {"same_geometry": False, "meshes": [
            {"strips_per_interval": 8, "valid": True, "alpha_deg": 2., "deflection_deg": -1.,
             "static_margin": .12, "normal_coefficient_residual": .002, "pitch_coefficient_residual": .01}
        ]},
    }
    modes = {"off": sample, "on": {**sample, "power": {"thrust_n": 2., "chemical_power_w": 10.}}}
    days = ("warm", "cold")
    roster = ("pack_forward launch", "pack_aft fast", "pack_forward cruise", "pack_aft cruise")
    return {
        "run_id": "sample",
        "input_hashes": {"sections.json": "test"},
        "provenance": {"model_sha256": "source", "solver_versions": {"avl": "3.52"}},
        "comparison_conditions": {"mass_cases": ["pack_aft", "pack_forward"]},
        "runtime": {"stages": [
            {"stage": "first_section_stall", "calls": 1, "labels": {"day": day, "variation": level}}
            for day in days for level in ("low", "expected", "high")
        ]},
        "flight_evidence": {
            day: {"speeds_ms": {"launch": 8.}, "cases": {case: deepcopy(modes) for case in roster}}
            for day in days
        },
        "requirements": {"W4": {"status": "passes", "full_roll_deg": 13.}},
        "recommended_cg": {"status": "bounded", "verified_station_count": 23},
    }


def test_benchmark_requires_exact_roster_meshes_and_w7_coverage():
    record = _record()
    complete = flight_workload(record)
    assert not complete["required_trim_gaps"]
    assert complete["solved_trim_cases"] == 16
    assert complete["mesh_results"] == {"valid": 16, "unresolved": 32}
    assert len(complete["w7_calls"]) == 6
    record["runtime"]["stages"].extend(
        {"stage": "cg_station", "calls": 1, "labels": {"cg_mm": station}}
        for station in (100., 105., 100.)
    )
    record["runtime"]["stages"].extend([
        {"stage": "cg_station_pair", "calls": 18, "labels": {"cg_mm": 105.}},
        {"stage": "cg_station_pair", "calls": 18, "labels": {"cg_mm": 110.}},
        {"stage": "cg_station_pair", "calls": 18, "labels": {"cg_mm": 115.}},
        {"stage": "cg_station_pair", "calls": 0, "labels": {"cg_mm": 120.}},
    ])
    record["recommended_cg"] = {"status": "open"}
    coverage = flight_workload(record)
    assert coverage["cg_stations_evaluated"] == 4
    assert coverage["cg_stations_verified"] == 0
    del record["runtime"]["stages"][0]
    warm = record["flight_evidence"]["warm"]["cases"]
    warm["pack_aft launch"] = warm.pop("pack_forward launch")
    warm["pack_aft fast"]["off"]["ll_full"]["meshes"].pop()
    gaps = flight_workload(record)["required_trim_gaps"]
    assert any("expected" in gap and "pack_forward launch" in gap for gap in gaps)
    assert any("mesh roster" in gap for gap in gaps)
    assert any("W7 requires" in gap for gap in gaps)


def test_benchmark_audit_compares_hashes_labels_and_numerical_evidence(tmp_path, capsys):
    first = _record()
    second = deepcopy(first)
    second["run_id"] = "replay"
    second["requirements"]["W4"]["full_roll_deg"] += 1e-6
    second["runtime"]["stages"][0]["exclusive_seconds"] = .4
    assert compare_evidence(first, second) == []
    second["requirements"]["W4"]["full_roll_deg"] += 1e-2
    second["requirements"]["W4"]["status"] = "open"
    second["input_hashes"]["sections.json"] = "changed"
    source = tmp_path / "original.json"
    results = tmp_path / "replay.jsonl"
    source.write_text(json.dumps(first), encoding="utf-8")
    results.write_text(json.dumps(second) + "\n" + json.dumps(first) + "\n", encoding="utf-8")
    assert audit([str(results), "--compare-to", str(source), "--require-bounded-cg"]) == 1
    compared, repeated = map(json.loads, capsys.readouterr().out.splitlines())
    assert len(compared["parity_differences"]) == 3
    assert repeated["parity_differences"] == []


def test_benchmark_counts_full_throttle_work_when_the_check_is_declared():
    record = _record()
    record["requirements"]["W3"] = {"checks": {"throttle_trim_change": {}}}
    coverage = flight_workload(record)
    assert coverage["expected_full_throttle_cases"] == 8
    assert len(coverage["required_trim_gaps"]) == 8
    for flight in record["flight_evidence"].values():
        for sample in flight["cases"].values():
            sample["full"] = {"deflection_deg": -2.}
    record["flight_evidence"]["warm"]["cases"]["pack_forward launch"]["full"] = {"reason": "Out of range"}
    coverage = flight_workload(record)
    assert coverage["recorded_full_throttle_cases"] == 8
    assert coverage["solved_full_throttle_cases"] == 7
    assert not coverage["required_trim_gaps"]


def test_benchmark_accepts_a_skipped_cross_check_only_with_its_setting(tmp_path, capsys):
    ran = _record()
    skipped = deepcopy(ran)
    reason = "Automatic setting skips it for a light export"
    for day in skipped["flight_evidence"].values():
        for pair in day["cases"].values():
            for sample in pair.values():
                sample["ll_full"] = sample["ll_main"] = {"status": "not run", "reason": reason}
    assert len(flight_workload(skipped)["required_trim_gaps"]) == 32
    skipped["pitch_cross_check"] = {"requested": "auto", "effective": "off", "reason": reason}
    coverage = flight_workload(skipped)
    assert not coverage["required_trim_gaps"]
    assert coverage["mesh_results"] == {"not run": 48}
    assert coverage["pitch_cross_check"] == skipped["pitch_cross_check"]

    assert compare_evidence(ran, skipped)
    assert compare_evidence(ran, skipped, allow_cross_check_difference=True) == []
    skipped["requirements"]["W4"]["full_roll_deg"] += 1e-2
    reference, results = tmp_path / "ran.json", tmp_path / "skipped.json"
    reference.write_text(json.dumps(ran), encoding="utf-8")
    results.write_text(json.dumps(skipped), encoding="utf-8")
    assert audit([str(results), "--compare-to", str(reference), "--allow-cross-check-difference"]) == 1
    difference, = json.loads(capsys.readouterr().out)["parity_differences"]
    assert difference.startswith("requirements.W4.full_roll_deg")


def test_benchmark_names_evidence_an_older_trial_did_not_save(tmp_path, capsys):
    current = _record() | {"trial": 1, "library_checks": {"tip_reynolds": {"status": "passes"}},
                           "primary_measure": {"expected": 7.8}}
    older = _record() | {"trial": 1}
    # Only a trial could lack it. A saved result without its library checks is a difference.
    lost = {key: value for key, value in current.items() if key not in ("trial", "library_checks")}
    paths = [tmp_path / f"{name}.json" for name in ("current", "older", "lost")]
    for path, record in zip(paths, (current, older, lost), strict=True):
        path.write_text(json.dumps(record), encoding="utf-8")
    assert audit([str(paths[0]), "--compare-to", str(paths[1])]) == 0
    assert audit([str(paths[2]), "--compare-to", str(paths[0])]) == 1
    against_older, against_lost = map(json.loads, capsys.readouterr().out.splitlines())
    assert against_older["parity_differences"] == []
    assert against_older["parity_not_recorded"] == ["library_checks", "primary_measure"]
    assert against_lost["parity_not_recorded"] == []
    assert [difference.split(":")[0] for difference in against_lost["parity_differences"]] == ["library_checks"]


def test_benchmark_build_comparison_requires_two_known_digests():
    first = _record()
    second = deepcopy(first)
    assert compare_evidence(first, second) == []
    for section in ("provenance", "comparison_conditions"):
        first[section]["avl_executable_sha256"] = "a" * 64
        second[section]["avl_executable_sha256"] = "b" * 64
    assert all("avl_executable_sha256" in diff for diff in compare_evidence(first, second))
    assert compare_evidence(first, second, allow_avl_build_difference=True) == []
    second["input_hashes"]["sections.json"] = "different"
    assert any("input_hashes" in diff for diff in compare_evidence(first, second, allow_avl_build_difference=True))
    second["provenance"]["avl_executable_sha256"] = None
    assert any("requires two identified" in diff
               for diff in compare_evidence(first, second, allow_avl_build_difference=True))


def test_benchmark_can_compare_saved_evidence_after_code_changes():
    first = _record() | {"kind": "evaluation", "solver_settings": {"fit_tolerance": 0.00002}}
    first["comparison_conditions"]["model_digest"] = "old"
    second = deepcopy(first)
    second["comparison_conditions"]["model_digest"] = "new"
    second["provenance"]["model_sha256"] = "new"
    second["provenance"]["source_git"] = {"commit": "new"}
    assert len(compare_evidence(first, second)) == 2
    assert compare_evidence(first, second, allow_model_change=True) == []

    second["solver_settings"]["fit_tolerance"] = 0.000021
    second["requirements"]["W4"]["status"] = "open"
    assert compare_evidence(first, second, allow_model_change=True) == [
        "evaluation.requirements.W4.status: 'passes' vs 'open'",
        "solver_settings.fit_tolerance: 2e-05 vs 2.1e-05",
    ]


def test_benchmark_records_cg_governors_and_gates_aerodynamic_ends(tmp_path, capsys):
    record = _record()
    physical = {"kind": "physical", "limit": "Workbook pack travel across all mass levels", "must": None, "case": None}
    aerodynamic = {"kind": "aerodynamic", "limit": "W2", "must": "W2", "case": "warm pack_aft fast power on [low mass]"}
    record["recommended_cg"].update(min_governor=physical, max_governor=aerodynamic)
    coverage = flight_workload(record)
    assert coverage["cg_governors"] == {
        "min": {"kind": "physical", "limit": physical["limit"], "case": None},
        "max": {"kind": "aerodynamic", "limit": "W2", "case": aerodynamic["case"]},
    }
    assert cg_gate_failure(coverage, bounded=True) is None
    assert cg_gate_failure(coverage, aerodynamic_ends=True) == "A CG range end is not set by an aerodynamic must"
    path = tmp_path / "physical.jsonl"
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    assert audit([str(path), "--require-bounded-cg"]) == 0
    capsys.readouterr()
    assert audit([str(path), "--require-aerodynamic-cg-ends"]) == 1
    # A bounded scan that misses only the aerodynamic-end gate still has its bounded CG.
    output = json.loads(capsys.readouterr().out)
    assert output["bounded_cg_missing"] is False
    assert output["cg_gate_failure"] == "A CG range end is not set by an aerodynamic must"
    record["recommended_cg"]["min_governor"] = {**aerodynamic, "limit": "W3", "must": "W3"}
    assert cg_gate_failure(flight_workload(record), aerodynamic_ends=True) is None
    record["recommended_cg"] = {"status": "open"}
    assert cg_gate_failure(flight_workload(record), aerodynamic_ends=True) == "No bounded CG scan"
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    assert audit([str(path), "--require-aerodynamic-cg-ends"]) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["bounded_cg_missing"] is True and output["cg_gate_failure"] == "No bounded CG scan"
