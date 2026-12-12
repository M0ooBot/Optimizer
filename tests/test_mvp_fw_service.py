"""Public evaluation and saved-run coverage for the flying-wing design."""

import asyncio
import json
import shutil
from datetime import timedelta
from itertools import count
from pathlib import Path

import pytest
import yaml

from planeopt.mvp_candidate import FW_STEP_ROLES, candidate_input_names, content_hash
from planeopt import fingerprint, mvp_evaluate, mvp_fw_study
from planeopt.mvp_evaluate import evaluate, parse_requirements
from planeopt.mvp_fw_avl import default_avl_command
from planeopt.mvp_power import catalog_parts
from planeopt.mvp_server import compare, comparison_summary, save_run, snapshot_inputs, stall_speed_pair
from test_fw_bundle_contract import EXAMPLE
from test_mvp_fw_candidate import (
    _bound_evidence, _clear_installation, _light_and_finalist, _light_evidence, _pair_row, _part_clearances,
)
from test_mvp_service import CATALOG, REPO, assert_server_source, design as sae_design, server_parameters


@pytest.fixture
def fw_design(tmp_path):
    folder = tmp_path / "flying-wing-1"
    (folder / "geometry").mkdir(parents=True)
    for name in ("intent.yaml", "workbook.xlsx"):
        shutil.copy2(REPO / "designs" / folder.name / name, folder / name)
    shutil.copytree(EXAMPLE, folder / "geometry" / EXAMPLE.name)
    return folder


def test_pending_selects_workbook_cases_and_keeps_screen_open(fw_design):
    result = evaluate(fw_design, "pending", ["pack_aft"], None, CATALOG)
    assert set(result["mass_cases"]) == {"pack_aft"}
    assert result["departure"] == "hand_launch"
    assert result["requirements"]["W10"]["status"] == "open"
    assert result["primary_measure"]["eligibility"] == "open"
    assert result["primary_measure"]["expected"] is None
    assert result["recommended_cg"]["min_mm"] is None
    assert "payload" not in result
    days = result["comparison_conditions"]["atmospheres"]
    assert days["design_day"]["temperature_k"] == pytest.approx(273.15)
    assert days["warm_day"]["temperature_k"] == pytest.approx(293.15)
    with pytest.raises(ValueError, match="Select distinct mass cases"):
        evaluate(fw_design, "pending", ["loaded"], None, CATALOG)


def test_hand_launch_records_default_avl_from_local_bin(fw_design, tmp_path, monkeypatch):
    from planeopt import mvp_evaluate

    home = tmp_path / "home"
    executable = home / ".local" / "bin" / "avl"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"first build")
    which = shutil.which
    hand_launch = mvp_evaluate._evaluate_hand_launch
    commands = []

    def find_command(command, *args, **kwargs):
        if command == "avl":
            return None
        if command == str(executable):
            return str(executable) if executable.is_file() else None
        return which(command, *args, **kwargs)

    def avl_banner(path, mtime_ns, size):
        assert Path(path) == executable.resolve()
        return "3.52"

    def record_command(*args, avl_command, **kwargs):
        commands.append(avl_command)
        return hand_launch(*args, avl_command=avl_command, **kwargs)

    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(shutil, "which", find_command)
    monkeypatch.setattr(fingerprint, "_avl_version", avl_banner)
    monkeypatch.setattr(mvp_evaluate, "_evaluate_hand_launch", record_command)
    first = evaluate(fw_design, "pending", None, None, CATALOG)
    executable.write_bytes(b"second build")
    second = evaluate(fw_design, "pending", None, None, CATALOG)
    executable.unlink()
    absent = evaluate(fw_design, "pending", None, None, CATALOG)

    assert commands == [str(executable.resolve()), str(executable.resolve()), ""]
    for section in ("provenance", "comparison_conditions"):
        assert first[section]["solver_versions"]["avl"] == second[section]["solver_versions"]["avl"] == "3.52"
        assert first[section]["avl_executable_sha256"] == content_hash(b"first build")
        assert second[section]["avl_executable_sha256"] == content_hash(b"second build")
        assert absent[section]["solver_versions"]["avl"] is None
        assert absent[section]["avl_executable_sha256"] is None


def test_installed_receiver_takes_its_catalog_mass(fw_design, tmp_path):
    result = evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)
    receiver = next(part for part in result["mass_cases"]["pack_forward"]["components"]
                    if part["component_id"] == "receiver")
    assert receiver["mass_kg"] == catalog_parts(CATALOG)["modalai-m0184"]["mass_kg"]["expected"]
    assert receiver["source"] == "Catalog modalai-m0184"

    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    entry = json.loads((catalog / "modalai-m0184.json").read_bytes())
    del entry["mass_kg"]
    (catalog / "modalai-m0184.json").write_text(json.dumps(entry), encoding="utf-8")
    mass = evaluate(fw_design, "pending", ["pack_forward"], None, catalog)["mass_cases"]["pack_forward"]
    assert mass["mass_kg"] is None
    assert "receiver: mass inputs" in mass["missing"]


def test_folding_only_intent_refuses_a_fixed_propeller(fw_design):
    from openpyxl import load_workbook

    book = load_workbook(fw_design / "workbook.xlsx")
    sheet = book["Parts"]
    header = [cell.value for cell in sheet[1]]
    prop_row = next(row for row in sheet.iter_rows(min_row=3) if row[header.index("component_id")].value == "prop")
    prop_row[header.index("catalog_id")].value = "apc-8x4e"
    book.save(fw_design / "workbook.xlsx")
    with pytest.raises(ValueError, match="only folding propellers, and prop uses 'apc-8x4e'"):
        evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)

    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    assert intent["configuration"].pop("folding_propellers_only") is True
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    assert evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)["departure"] == "hand_launch"

    intent["configuration"]["folding_propellers_only"] = "yes"
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    with pytest.raises(ValueError, match="must be true or false"):
        evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)


def _set_workbook_part(folder, component, **cells):
    from openpyxl import load_workbook

    book = load_workbook(folder / "workbook.xlsx")
    sheet = book["Parts"]
    header = [cell.value for cell in sheet[1]]
    row = next(row for row in sheet.iter_rows(min_row=3) if row[header.index("component_id")].value == component)
    for column, value in cells.items():
        row[header.index(column)].value = value
    book.save(folder / "workbook.xlsx")


def test_power_set_rules_name_a_part_of_the_wrong_kind_first(fw_design):
    _set_workbook_part(fw_design, "prop", catalog_id="sg90")
    with pytest.raises(ValueError, match="^Catalog lacks propeller 'sg90' for prop; the catalog lists it as a servo$"):
        evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)
    _set_workbook_part(fw_design, "prop", catalog_id="aero-naut-camcarbon-8x4-folding")
    _set_workbook_part(fw_design, "motor", catalog_id="aero-naut-camcarbon-9x6-folding")
    with pytest.raises(ValueError, match="^Catalog lacks motor 'aero-naut-camcarbon-9x6-folding' for motor"):
        evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)


def test_allowed_motor_intent_refuses_another_catalog_motor(fw_design):
    intent = yaml.safe_load((fw_design / "intent.yaml").read_bytes())
    assert intent["configuration"]["allowed_motors"] == ["tmotor-mn2806-evo-650"]
    assert evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)["departure"] == "hand_launch"

    _set_workbook_part(fw_design, "motor", catalog_id="cobra-2808-30")
    with pytest.raises(ValueError, match=(r"allows only the motors \['tmotor-mn2806-evo-650'\], "
                                          "and motor uses 'cobra-2808-30'")):
        evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)

    path = fw_design / "intent.yaml"
    for allowed, message in ((["cobra-2808-30", "kde2315xf-965"], None), ([], "nonempty list"),
                             ("kde2315xf-965", "nonempty list"), ([" "], "nonempty list")):
        intent["configuration"]["allowed_motors"] = allowed
        path.write_text(yaml.safe_dump(intent), encoding="utf-8")
        if message is None:
            assert evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)["departure"] == "hand_launch"
        else:
            with pytest.raises(ValueError, match=message):
                evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)
    del intent["configuration"]["allowed_motors"]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    assert evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)["departure"] == "hand_launch"


def test_propeller_table_policy_comes_from_the_intent(fw_design):
    from planeopt.mvp_evaluate import propeller_table_policy

    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    assert propeller_table_policy(intent) == "hold_top_re"
    assert propeller_table_policy(yaml.safe_load((REPO / "designs" / "sae-adv-2027" / "intent.yaml").read_bytes())) == "refuse"
    intent["configuration"]["propeller_table_above_range"] = "extrapolate"
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    with pytest.raises(ValueError, match="propeller_table_above_range must be one of"):
        evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)


def test_study_names_the_checks_that_read_held_propeller_coefficients():
    from types import SimpleNamespace

    from planeopt.mvp_fw_study import HandLaunchResult, _Study

    held = dict(status="held", data="wind-tunnel runs", table_key="uiuc_ancf_9x6", rpm=10800., re_75=9.2e4,
                rpm_beyond_data=4757., re_beyond_data=3.6e4, j_beyond_data=0.)
    extrapolated = held | dict(status="extrapolated", rpm=6500., rpm_beyond_data=457.)
    measured = {"power": {"propeller_table": {"status": "measured"}}}
    out = HandLaunchResult(flights={"warm": {"cases": {
        "pack_aft fast": {"off": {}, "on": {"power": {"propeller_table": held}}, "full": {"reason": "failed"}},
        "pack_aft cruise": {"off": {}, "on": measured, "full": {"power": {"propeller_table": extrapolated}}},
    }}}, checks={
        "static_margin_window": {"status": "pass", "cases": [
            {"case": f"warm pack_aft {phase} power {mode}"} for phase in ("cruise", "fast") for mode in ("off", "on")
        ]},
        "throttle_trim_change": {"status": "pass", "cases": [{"case": "warm pack_aft cruise"},
                                                             {"case": "warm pack_aft fast"}]},
        "hand_launch_screen": {"status": "open", "cases": [
            {"case": "warm", "screens": {"thrust_to_weight": {"static_power": {"propeller_table": held}},
                                         "climb_rate": {"full_power": {"propeller_table": held}}}},
        ]},
        "cruise_endurance": {"status": "pass", "cases": [
            {"case": "warm pack_forward cruise", "trim": {"power": {"propeller_table": {"status": "measured"}}}},
        ]},
    })
    study = SimpleNamespace(out=out, setup=SimpleNamespace(requirement_ids={
        "hand_launch_screen": "W10", "static_margin_window": "W2", "throttle_trim_change": "W3"}),
                            power=SimpleNamespace(table_above_range="hold_top_re"))
    _Study._report_held_coefficients(study)
    points = out.checks["hand_launch_screen"]["propeller_table_held"]
    assert [point["evidence"] for point in points] == ["screens.thrust_to_weight.static_power",
                                                       "screens.climb_rate.full_power"]
    assert points[0]["case"] == "warm" and points[0]["rpm_beyond_data"] == 4757.
    assert points[0]["status"] == "held" and points[0]["data"] == "wind-tunnel runs"
    assert "propeller_table_held" not in out.checks["cruise_endurance"]
    # Trim checks are traced through the powered trims they were judged from.
    margin, = out.checks["static_margin_window"]["propeller_table_held"]
    assert margin["case"] == "warm pack_aft fast power on"
    assert margin["evidence"] == "flight_evidence.warm.cases.pack_aft fast.on.power"
    change, = out.checks["throttle_trim_change"]["propeller_table_held"]
    assert change["case"] == "warm pack_aft cruise" and change["status"] == "extrapolated"
    assert out.tracked["propeller_table_hold"]["checks"].keys() == {
        "hand_launch_screen", "static_margin_window", "throttle_trim_change", "recommended_cg"}
    assert out.not_checked[-1].endswith(
        "in W2 static_margin_window, W3 throttle_trim_change, W10 hand_launch_screen, the recommended CG")

    untouched = HandLaunchResult(checks={"cruise_endurance": {"status": "pass", "cases": []}})
    study.out = untouched
    _Study._report_held_coefficients(study)
    assert untouched.tracked == {} and untouched.not_checked == []


def test_w1_print_fit_uses_the_intent_span_cap(fw_design, monkeypatch):
    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    intent["requirements"] = [item for item in intent["requirements"] if item["check"] == "print_fit"]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    _bound_evidence(fw_design / "geometry" / EXAMPLE.name)
    limits = {}
    real = mvp_evaluate.print_fit

    def recording_print_fit(candidate, **kwargs):
        limits.update(kwargs)
        return real(candidate, **kwargs)

    monkeypatch.setattr(mvp_evaluate, "print_fit", recording_print_fit)
    result = evaluate(fw_design, EXAMPLE.name, None, None, CATALOG)
    assert limits == {"projected_span_min": 1.0, "projected_span_max": 1.3, "build_volume_mm": 256}
    assert result["requirements"]["W1"]["status"] == "open"


@pytest.mark.parametrize("kind", ["Must", "musts", None])
def test_unknown_requirement_type_is_refused(fw_design, kind):
    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    w6, = (item for item in intent["requirements"] if item["id"] == "W6")
    w6["type"] = kind
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    with pytest.raises(ValueError, match=f"Requirement 'W6' has unknown type {kind!r}; use one of 'must'"):
        evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)


def _lateral_modes_row(folder, monkeypatch):
    """Evaluate W12 with AVL, the example geometry and this folder's workbook.

    The stall estimate, lifting-line diagnostics and CG scan do not feed W12 and are replaced.
    """
    if not default_avl_command():
        pytest.skip("AVL executable unavailable")
    monkeypatch.setattr(mvp_fw_study, "wing_stall", lambda *args, **kwargs: dict(
        v_stall_ms=7.5, cl_at_first_section_stall=1., critical_semispan_fraction=.3,
        critical_station={"airfoil": "controlled section"}, critical_y=.15, elevon_section_lift_fraction=.65))
    monkeypatch.setattr(mvp_fw_study, "ll_comparison", lambda *args, same_geometry, meshes, **kwargs: dict(
        valid=False, same_geometry=same_geometry, meshes=[
            dict(strips_per_interval=strips, valid=False, reason="Not run") for strips in meshes]))
    monkeypatch.setattr(mvp_fw_study, "span_loading", lambda *args: {})
    monkeypatch.setattr(mvp_fw_study, "ll_elevon_roll", lambda *args: {})
    monkeypatch.setattr(mvp_fw_study._Study, "recommend_cg", lambda self: dict(status="open", reason="Not scanned"))
    path = folder / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    intent["requirements"] = [item for item in intent["requirements"] if item["id"] in ("W7", "W12")]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    workbook_sha256 = content_hash((folder / "workbook.xlsx").read_bytes())
    _bound_evidence(folder / "geometry" / EXAMPLE.name,
                    edit_spar=lambda source: source.update(workbook_sha256=workbook_sha256))
    result = evaluate(folder, EXAMPLE.name, None, None, CATALOG)
    return result["requirements"]["W12"], result["mass_cases"]


def test_shipped_workbook_gets_a_resolved_lateral_modes_verdict(fw_design, monkeypatch):
    verdict, masses = _lateral_modes_row(fw_design, monkeypatch)
    assert len(verdict["cases"]) == 4
    for case in verdict["cases"]:
        assert case["expected_status"] in ("pass", "fail"), case["reason"]
        asymmetry = case["inertia_asymmetry"]
        assert max(asymmetry["Ixy_ratio"], asymmetry["Iyz_ratio"]) < 1e-6
    assert all(abs(mass["cg_xyz_m"][1]) < 1e-9 for mass in masses.values())


def test_gross_lateral_imbalance_leaves_the_lateral_modes_open(fw_design, monkeypatch):
    _set_workbook_part(fw_design, "installation_hardware", station_x=.40, station_y=.20)
    verdict, _ = _lateral_modes_row(fw_design, monkeypatch)
    assert verdict["status"] == "open"
    assert all("off-centre mass" in case["reason"] for case in verdict["cases"])


def test_pending_sae_accepts_subset_without_energy(sae_design):
    path = sae_design / "intent.yaml"
    spec = yaml.safe_load(path.read_bytes())
    spec["requirements"] = [req for req in spec["requirements"] if req["check"] == "spar"]
    path.write_text(yaml.safe_dump(spec), encoding="utf-8")
    result = evaluate(sae_design, "pending", None, None, CATALOG)
    assert list(result["requirements"]) == ["R8"]
    assert result["requirements"]["R8"]["status"] == "cannot assess"


def test_pending_hand_launch_uses_declared_requirement_and_measure_ids(fw_design):
    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    ids = {"W10": "launch-decision", "P1": "low-speed-objective"}
    intent["requirements"] = [{**item, "id": ids[item["id"]]}
                              for item in intent["requirements"] if item["id"] in ids]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    result = evaluate(fw_design, "pending", ["pack_forward"], None, CATALOG)
    assert list(result["requirements"]) == ["launch-decision"]
    assert result["requirements"]["launch-decision"]["status"] == "open"
    assert result["primary_measure"]["id"] == "low-speed-objective"
    assert result["primary_measure"]["eligibility_reason"] == "Some required mass cases are unselected"


def test_hand_launch_record_carries_the_envelope_not_checked_items(fw_design):
    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    intent["requirements"] = [item for item in intent["requirements"] if item["check"] == "envelope_fit"]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    items = ["servo horn and pushrod path (the horn exits the skin by design)", "servo cable beyond the case exit"]
    workbook_sha256 = content_hash((fw_design / "workbook.xlsx").read_bytes())
    catalog_sha256 = content_hash(json.dumps(catalog_parts(CATALOG), sort_keys=True).encode())

    def edit_envelope(source):
        _clear_installation(source)
        source.update(workbook_sha256=workbook_sha256, catalog_sha256=catalog_sha256, not_checked=items)

    _bound_evidence(fw_design / "geometry" / EXAMPLE.name, edit_envelope=edit_envelope,
                    edit_spar=lambda source: source.update(workbook_sha256=workbook_sha256))
    result = evaluate(fw_design, EXAMPLE.name, None, None, CATALOG)
    assert result["departure"] == "hand_launch"
    assert result["requirements"]["W9"]["status"] == "open"
    assert "provisional" in result["requirements"]["W9"]["reason"]
    assert result["not_checked"] == items


def test_light_candidate_snapshot_and_evaluation_keep_physical_checks_open(fw_design, tmp_path):
    intent_path = fw_design / "intent.yaml"
    intent = yaml.safe_load(intent_path.read_bytes())
    intent["requirements"] = [item for item in intent["requirements"] if item["id"] in {"W1", "W8", "W9"}]
    intent_path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    folder = fw_design / "geometry" / EXAMPLE.name
    _light_evidence(folder, content_hash((fw_design / "workbook.xlsx").read_bytes()),
                    content_hash(json.dumps(catalog_parts(CATALOG), sort_keys=True).encode()))
    local, parts = snapshot_inputs(fw_design, EXAMPLE.name, CATALOG, tmp_path / "snapshot")
    result = evaluate(local, EXAMPLE.name, None, None, parts)
    assert result["export_mode"] == "light"
    for name in ("analysis.json", "controls.json", "outer_panel_right_s01.sldcrv", "outer_panel_left.airfoils.json"):
        assert result["input_hashes"][name] == content_hash((folder / name).read_bytes())
    assert all(result["requirements"][key]["status"] == "open" for key in ("W1", "W8", "W9"))
    assert result["requirements"]["W8"]["section_spar_screen"]["screening"]["status"] == "no_issue_found"
    assert result["geometry_fidelity"]["wing"]["status"] == "open"
    assert result["recommended_cg"]["flight_release_status"] == "pending"
    assert "Flight estimates use section-derived spar mass" in result["not_checked"][0]
    mass = next(part for part in result["mass_cases"]["pack_forward"]["components"]
                if part["component_id"] == "wing_spar")
    assert mass["mass_kg"] > 0
    assert mass["station_xyz_m"] is not None
    assert "section estimate" in mass["source"]


@pytest.mark.parametrize(("gap", "status", "release"), [(-3.5, "fails", "blocked"), (10., "open", "pending")])
def test_light_part_gap_decides_w9_and_eligibility(fw_design, gap, status, release):
    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    intent["requirements"] = [item for item in intent["requirements"] if item["id"] == "W9"]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    _light_evidence(fw_design / "geometry" / EXAMPLE.name, content_hash((fw_design / "workbook.xlsx").read_bytes()),
                    content_hash(json.dumps(catalog_parts(CATALOG), sort_keys=True).encode()),
                    part_clearances=_part_clearances({("esc", "pack"): gap}, light=True))
    result = evaluate(fw_design, EXAMPLE.name, None, None, CATALOG)
    w9 = result["requirements"]["W9"]
    assert w9["status"] == status and w9["part_gap_min_mm"] == 10
    assert ("esc to pack -3.5 mm" in w9["reason"]) == (status == "fails")
    assert result["recommended_cg"]["flight_release_status"] == release
    assert result["recommended_cg"]["flight_release_blockers"] == ["W9"]


@pytest.mark.parametrize("light", [False, True])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), 10**400], ids=["nan", "inf", "huge"])
@pytest.mark.parametrize("field", ["gap_mm", "required_mm", "pack_station_xyz_m", "block", "catalog_geometry"])
def test_non_finite_part_clearance_numbers_do_not_lose_the_run(fw_design, field, bad, light):
    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    intent["requirements"] = [item for item in intent["requirements"] if item["id"] == "W9"]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    hashes = dict(workbook_sha256=content_hash((fw_design / "workbook.xlsx").read_bytes()),
                  catalog_sha256=content_hash(json.dumps(catalog_parts(CATALOG), sort_keys=True).encode()))
    block = _part_clearances({("esc", "receiver"): -3.5}, light=light)
    if field == "block":
        block["required_mm"] = bad
    elif field != "catalog_geometry":
        _pair_row(block, "esc", "pack")[field] = [bad] * 3 if field == "pack_station_xyz_m" else bad

    def edit_envelope(source):
        _clear_installation(source)
        source.update(hashes, part_clearances=block)
        if field == "catalog_geometry":
            source["catalog_geometry"] = {"esc": {"catalog_id": "x", "basis": bad}}

    folder = fw_design / "geometry" / EXAMPLE.name
    if light:
        _light_evidence(folder, *hashes.values(), part_clearances=block)
    else:
        _bound_evidence(folder, edit_envelope=edit_envelope,
                        edit_spar=lambda source: source.update(workbook_sha256=hashes["workbook_sha256"]))
    record = save_run(fw_design, evaluate(fw_design, EXAMPLE.name, None, None, CATALOG), "evaluation")
    saved = json.loads((fw_design / "runs" / record["run_id"] / "result.json").read_bytes())
    w9 = saved["requirements"]["W9"]
    assert w9["status"] == "fails" and "esc to receiver -3.5 mm" in w9["reason"]


def test_w9_minimums_come_from_the_intent_and_frozen_intents_still_parse(fw_design):
    disc = {"propeller_disc_clearance_min": 15}
    intent = yaml.safe_load((fw_design / "intent.yaml").read_bytes())
    assert parse_requirements(intent)[1]["envelope_fit"] == {
        **disc, "part_gap_min": 10, "equipment_skin_clearance_min": 10}
    w9 = next(item for item in intent["requirements"] if item["id"] == "W9")
    w9["numbers"]["part_gap_min"] = {"value": 10, "unit": "m"}
    with pytest.raises(ValueError, match="part_gap_min must be a finite value in mm"):
        parse_requirements(intent)
    for name in ("compact", "compact-aero-cg"):
        frozen = yaml.safe_load((REPO / "tools/data/fw3-runtime" / name / "intent.yaml").read_bytes())
        assert parse_requirements(frozen)[1]["envelope_fit"] == disc


def test_light_mcp_summary_includes_the_sampled_print_screen(fw_design):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    path = fw_design / "intent.yaml"
    spec = yaml.safe_load(path.read_bytes())
    spec["requirements"] = [item for item in spec["requirements"] if item["id"] == "W1"]
    path.write_text(yaml.safe_dump(spec), encoding="utf-8")
    _light_evidence(fw_design / "geometry" / EXAMPLE.name,
                    content_hash((fw_design / "workbook.xlsx").read_bytes()),
                    content_hash(json.dumps(catalog_parts(CATALOG), sort_keys=True).encode()))

    async def exercise():
        parameters = server_parameters(
            "--designs-root", str(fw_design.parent), "--catalog", str(CATALOG),
            env={"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
        )
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=45)) as client:
                await client.initialize()
                response = await client.call_tool("evaluate_candidate", {
                    "design_folder": fw_design.name, "candidate_revision": EXAMPLE.name,
                })
                assert not response.isError, response.content
                return response.structuredContent["requirements"]["W1"]

    row = asyncio.run(exercise())
    assert row["status"] == "open" and row["segments_per_half"] == 2
    assert row["section_piece_screen"]["pieces"]["tip_fin_left"]["verdict"] == "sampled_fit"
    assert "segments" not in row


def _searched_design(fw_design, monkeypatch):
    """A light revision and its finalist, in a study whose only must is a controlled W1 that passes."""
    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    intent["requirements"] = [item for item in intent["requirements"]
                              if item["check"] in ("print_fit", "stall_speed_measure")]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    monkeypatch.setattr(mvp_evaluate, "print_fit", lambda *args, **kwargs: (True, "Controlled fit", {}))
    monkeypatch.setattr(mvp_fw_study, "run_hand_launch", lambda setup, *, avl_command: mvp_fw_study.HandLaunchResult())
    geometry = fw_design / "geometry"
    _light_and_finalist(geometry / EXAMPLE.name, geometry / "finalist",
                        content_hash((fw_design / "workbook.xlsx").read_bytes()),
                        content_hash(json.dumps(catalog_parts(CATALOG), sort_keys=True).encode()))
    return geometry


def test_a_finalist_is_eligible_only_with_a_verified_light_revision(fw_design, tmp_path, monkeypatch):
    geometry = _searched_design(fw_design, monkeypatch)

    def run(revision, light_revision, name):
        """Evaluate a frozen snapshot, as the server does."""
        local, parts = snapshot_inputs(fw_design, revision, CATALOG, tmp_path / name, light_revision)
        return evaluate(local, revision, None, None, parts, light_revision)

    verified = run("finalist", EXAMPLE.name, "verified")
    assert verified["export_mode"] == "full"
    match = verified["finalist_match"]
    assert (match["status"], match["light_revision"]) == ("verified", EXAMPLE.name)
    assert {"definition.json", "sections.json", "controls.json"} < match["shared_artifact_hashes"].keys()
    assert verified["primary_measure"]["eligibility"] == "eligible"

    # Without the light revision the gap is stated wherever the agent looks, and nothing is eligible.
    unverified = run("finalist", None, "unverified")
    assert unverified["finalist_match"]["status"] == "not verified"
    assert unverified["finalist_match"]["light_revisions"] == [EXAMPLE.name]
    assert unverified["primary_measure"]["eligibility"] == "open"
    assert unverified["primary_measure"]["blockers"] == ["finalist_match"]
    assert unverified["recommended_cg"]["flight_release_status"] == "pending"
    reason = unverified["finalist_match"]["reason"]
    assert reason in unverified["not_checked"] and f"light_revision set to" in reason and EXAMPLE.name in reason
    # A replay of the saved inputs reaches the same answer.
    assert [path.name for path in (tmp_path / "unverified" / "designs" / fw_design.name / "geometry" / EXAMPLE.name
                                   ).iterdir()] == ["candidate.json"]

    light = run(EXAMPLE.name, None, "light")
    assert light["export_mode"] == "light" and "finalist_match" not in light
    assert light["primary_measure"]["eligibility"] == "open"
    with pytest.raises(ValueError, match="light_revision applies only to a full flying-wing export"):
        run(EXAMPLE.name, EXAMPLE.name, "misused")

    # A related light revision contradicts the declaration that there was none.
    with pytest.raises(ValueError, match=f"shares its source.*{EXAMPLE.name}"):
        run("finalist", "none", "contradicted")
    for name in ("finalist", EXAMPLE.name):
        assert (geometry / name).is_dir()


def test_an_unverified_finalist_lists_ten_light_revisions_and_their_count(fw_design, monkeypatch):
    geometry = _searched_design(fw_design, monkeypatch)
    manifest = json.loads((geometry / EXAMPLE.name / "candidate.json").read_bytes())
    names = [EXAMPLE.name, *(f"light-{index:02}" for index in range(24))]
    for name in names[1:]:
        (geometry / name).mkdir()
        (geometry / name / "candidate.json").write_text(json.dumps({**manifest, "revision": name}), encoding="utf-8")
    result = evaluate(fw_design, "finalist", None, None, CATALOG)
    match = result["finalist_match"]
    assert match["light_revisions"] == sorted(names)[:10] and match["light_revision_count"] == 25
    assert f"({', '.join(sorted(names)[:10])} and 15 more)" in match["reason"]
    assert match["reason"] in result["not_checked"]
    assert sorted(names)[10] not in json.dumps(result)
    with pytest.raises(ValueError, match=r"shares its source.* and 15 more\. Name the one"):
        evaluate(fw_design, "finalist", None, None, CATALOG, "none")


def test_a_renamed_light_revision_names_its_folder_and_its_manifest_revision(fw_design, monkeypatch):
    geometry = _searched_design(fw_design, monkeypatch)
    (geometry / EXAMPLE.name).rename(geometry / "renamed")
    with pytest.raises(ValueError, match=f"name must match its manifest's revision. Folder 'renamed' "
                                         f"holds revision '{EXAMPLE.name}'"):
        evaluate(fw_design, "finalist", None, None, CATALOG, "renamed")


def test_a_finalist_that_differs_from_its_light_revision_is_refused_before_any_solve(fw_design, tmp_path, monkeypatch):
    geometry = _searched_design(fw_design, monkeypatch)
    solved = []
    monkeypatch.setattr(mvp_fw_study, "run_hand_launch", lambda *args, **kwargs: solved.append(args))
    snapshots = count()
    full = geometry / "finalist"
    original = {path.name: path.read_bytes() for path in full.iterdir()}

    def refused(message, revision=EXAMPLE.name):
        snapshot = tmp_path / str(next(snapshots))
        with pytest.raises(ValueError, match=message):
            local, parts = snapshot_inputs(fw_design, full.name, CATALOG, snapshot, revision)
            evaluate(local, full.name, None, None, parts, revision)
        for name, data in original.items():
            (full / name).write_bytes(data)

    def update(**fields):
        manifest = json.loads((full / "candidate.json").read_bytes())
        (full / "candidate.json").write_text(json.dumps({**manifest, **fields}), encoding="utf-8")

    (full / "controls.json").write_bytes(b"{}")
    refused("different bytes for controls.json")
    name = "outer_panel_right_s01.sldcrv"
    (full / name).write_bytes(b"changed")
    manifest = json.loads(original["candidate.json"])
    update(converter_files_sha256={**manifest["converter_files_sha256"], name: content_hash(b"changed")})
    refused("disagree on converter_files_sha256")
    (full / "definition.json").write_bytes(b'{"changed": true}')
    update(definition_sha256=content_hash(b'{"changed": true}'))
    refused("different bytes for definition.json")
    refused("must be a light flying-wing export", full.name)
    refused("Unknown candidate revision 'missing'", "missing")
    assert not solved


def test_a_full_export_without_a_light_search_stays_allowed_and_labelled(fw_design, monkeypatch):
    geometry = _searched_design(fw_design, monkeypatch)
    # A light revision of another source does not show which candidate this export finalises.
    folder = geometry / EXAMPLE.name
    manifest = json.loads((folder / "candidate.json").read_bytes())
    manifest.update(source_revision="other", definition_sha256="0" * 64, sections_sha256="0" * 64)
    (folder / "candidate.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert evaluate(fw_design, "finalist", None, None, CATALOG)["finalist_match"]["status"] == "not verified"
    declared = evaluate(fw_design, "finalist", None, None, CATALOG, "none")
    assert declared["finalist_match"] == dict(status="no light revision",
                                              reason="Declared as a full export without a light search")
    assert declared["primary_measure"]["eligibility"] == "eligible"

    shutil.rmtree(folder)
    alone = evaluate(fw_design, "finalist", None, None, CATALOG)
    assert alone["finalist_match"]["status"] == "no light revision"
    assert alone["library_checks"]["finalist_match"]["status"] == "passes"
    assert alone["primary_measure"]["eligibility"] == "eligible"


def test_comparison_labels_light_candidates_and_their_estimated_spar(fw_design, monkeypatch):
    _searched_design(fw_design, monkeypatch)
    ids = [save_run(fw_design, evaluate(fw_design, name, None, None, CATALOG), "evaluation")["run_id"]
           for name in (EXAMPLE.name, "finalist")]
    record = compare(fw_design, ids)
    reply = comparison_summary(record, fw_design / "runs" / record["run_id"] / "result.json")
    light, full = reply["candidates"]
    assert (light["export_mode"], light["evaluation_id"]) == ("light", ids[0])
    assert "recommended CG" in light["export_note"] and "estimated from sampled sections" in light["export_note"]
    assert full["export_mode"] == "full" and "export_note" not in full
    assert full["finalist_match"]["status"] == "not verified"
    assert full["not_checked"] == [full["finalist_match"]["reason"]]
    assert any("section-derived spar mass" in gap for gap in light["not_checked"])
    html = Path(record["html"]).read_text(encoding="utf-8")
    assert "<strong>Light</strong><small>Light export. The recommended CG" in html
    assert html.count("Uses the section-estimated spar") == 1
    assert "<strong>Finalist match not verified." in html


@pytest.mark.parametrize("stale_input", ["workbook.xlsx", "catalog"])
def test_light_evaluation_rejects_stale_installation_inputs(fw_design, stale_input):
    workbook = content_hash((fw_design / "workbook.xlsx").read_bytes())
    catalog = content_hash(json.dumps(catalog_parts(CATALOG), sort_keys=True).encode())
    _light_evidence(fw_design / "geometry" / EXAMPLE.name,
                    "0" * 64 if stale_input == "workbook.xlsx" else workbook,
                    "0" * 64 if stale_input == "catalog" else catalog)
    with pytest.raises(ValueError, match=f"Light candidate {stale_input} binding is stale"):
        evaluate(fw_design, EXAMPLE.name, None, None, CATALOG)


def test_stall_pair_requires_eligibility_and_orders_lower_range_first():
    first = dict(revision="one", primary_measure=dict(eligibility="eligible", low=7., expected=7.2, high=7.4))
    second = dict(revision="two", primary_measure=dict(eligibility="eligible", low=7.5, expected=7.6, high=7.7))
    assert stall_speed_pair(first, second)["winner"] == "one"
    second["primary_measure"]["low"] = 7.3
    pair = stall_speed_pair(first, second)
    assert pair["winner"] is None and pair["status"] == "overlap"
    assert pair["expected_order"] == ["one", "two"]
    second["primary_measure"]["eligibility"] = "open"
    assert stall_speed_pair(first, second)["status"] == "cannot assess"


def test_snapshot_rejects_installation_edited_during_capture(fw_design, tmp_path, monkeypatch):
    from planeopt import mvp_candidate

    read = mvp_candidate.local_bytes
    workbook = fw_design / "workbook.xlsx"

    def concurrent_edit(folder, name):
        if name == "candidate.json":
            workbook.write_bytes(workbook.read_bytes() + b"updated")
        return read(folder, name)

    monkeypatch.setattr(mvp_candidate, "local_bytes", concurrent_edit)
    with pytest.raises(ValueError, match="input changed during snapshot: workbook.xlsx"):
        snapshot_inputs(fw_design, EXAMPLE.name, CATALOG, tmp_path / "snapshot")


def test_mcp_routes_cad_stdout_to_diagnostics(fw_design, caplog):
    pytest.importorskip("mcp")
    pytest.importorskip("cadquery")
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    path = fw_design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    intent["requirements"] = [item for item in intent["requirements"] if item["check"] == "print_fit"]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    _bound_evidence(fw_design / "geometry" / EXAMPLE.name)

    async def exercise():
        parameters = server_parameters(
            "--designs-root", str(fw_design.parent), "--catalog", str(CATALOG),
            env={"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
        )
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=45)) as client:
                await client.initialize()
                response = await client.call_tool("evaluate_candidate", {
                    "design_folder": fw_design.name, "candidate_revision": EXAMPLE.name,
                    "include_detail": True,
                })
                assert not response.isError, response.content
                assert response.structuredContent["requirements"]["W1"]["status"] == "open"
                assert_server_source(response.structuredContent)

    asyncio.run(exercise())
    assert "Failed to parse JSONRPC message" not in caplog.text


@pytest.mark.slow
def test_hand_launch_candidate_through_mcp(fw_design, tmp_path, caplog):
    pytest.importorskip("mcp")
    cq = pytest.importorskip("cadquery")
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    # Test-only approval allows the provisional airframe to exercise its installed pusher.
    catalog = tmp_path / "approved-parts"
    shutil.copytree(CATALOG, catalog)
    for path in catalog.glob("*.json"):
        entry = json.loads(path.read_bytes())
        entry["approval"] = "approved"
        path.write_text(json.dumps(entry), encoding="utf-8")
    workbook_sha256 = content_hash((fw_design / "workbook.xlsx").read_bytes())
    catalog_sha256 = content_hash(json.dumps(catalog_parts(catalog), sort_keys=True).encode())
    # Synthetic single-solid STEP bodies exercise real CAD I/O. The spar and
    # envelope results remain illustrative evidence used to test byte binding.
    solid = tmp_path / "test-solid.step"
    cq.exporters.export(cq.Workplane().box(100, 80, 20), str(solid))
    step_bytes = dict.fromkeys(FW_STEP_ROLES, solid.read_bytes())

    def edit_envelope(source):
        _clear_installation(source)
        source.update(workbook_sha256=workbook_sha256, catalog_sha256=catalog_sha256)

    _bound_evidence(fw_design / "geometry" / EXAMPLE.name, edit_envelope=edit_envelope, step_bytes=step_bytes,
                    edit_spar=lambda source: source.update(workbook_sha256=workbook_sha256))

    async def exercise(designs_root, catalog_dir, *, check_pending=False):
        parameters = server_parameters(
            "--designs-root", str(designs_root), "--catalog", str(catalog_dir),
            env={"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
        )
        async with stdio_client(parameters) as (reader, writer):
            # Transport deadline for the full solver and replay regression. Performance is benchmarked separately.
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(minutes=90)) as client:
                await client.initialize()

                async def call(tool, **arguments):
                    response = await client.call_tool(tool, {"design_folder": fw_design.name, **arguments})
                    assert not response.isError, response.content
                    return response.structuredContent

                candidate = await call("evaluate_candidate", candidate_revision=EXAMPLE.name, include_detail=True)
                assert_server_source(candidate)
                if check_pending:
                    pending = await call("evaluate_candidate", candidate_revision="pending")
                    assert pending["primary_measure"]["eligibility"] == "open"
                return candidate

    candidate = asyncio.run(exercise(fw_design.parent, catalog, check_pending=True))
    assert "Failed to parse JSONRPC message" not in caplog.text
    assert set(candidate["mass_cases"]) == {"pack_forward", "pack_aft"}
    assert all(case["mass_kg"] > 0 and case["cg_xyz_m"] is not None for case in candidate["mass_cases"].values())
    assert candidate["requirements"]["W1"]["segments_per_half"] == 2
    assert candidate["requirements"]["W8"]["status"] == "passes"
    assert candidate["requirements"]["W9"]["status"] == "open"
    assert candidate["requirements"]["W8"]["wing_spar"]["halves"]["right"]["full_diameter_stock_engagement_mm"] > 0
    assert candidate["requirements"]["W10"]["status"] == "open"
    assert candidate["primary_measure"]["expected"] > 0
    assert candidate["primary_measure"]["eligibility"] != "eligible"
    flight = candidate["flight_evidence"]
    assert set(flight) == {"warm", "cold"}
    assert flight["warm"]["density_kg_m3"] < flight["cold"]["density_kg_m3"]
    assert candidate["requirements"]["W11"]["reason"]
    assert candidate["plots"]["section_lift"]
    tracked = candidate["tracked"]
    assert tracked["pitch_authority"]["solver"] == "full-geometry AVL"
    assert tracked["pitch_authority"]["lifting_line"] == "diagnostic comparison on reported flight cases"
    assert [mesh["strips_per_interval"] for mesh in
            flight["warm"]["cases"]["pack_forward launch"]["off"]["ll_full"]["meshes"]] == [8, 16]
    roll = tracked["ll_elevon_roll"]
    assert set(roll) == {f"{day} {case} cruise" for day in flight for case in candidate["mass_cases"]}
    for tag, diagnostic in roll.items():
        assert diagnostic["status"] == "resolved"
        assert diagnostic["Cl_roll_per_deg"] < 0.
        assert diagnostic["samples"][0]["Cl"] > diagnostic["samples"][2]["Cl"]
        assert tracked["I24"][tag]["elevon_yaw"]["solver"] == "AVL"
    run = fw_design / "runs" / candidate["run_id"]
    frozen = run / "inputs" / "designs" / fw_design.name / "geometry" / EXAMPLE.name
    manifest = json.loads((frozen / "candidate.json").read_bytes())
    assert {path.name for path in frozen.iterdir()} == candidate_input_names(manifest)
    for path in frozen.iterdir():
        assert content_hash(path.read_bytes()) == candidate["input_hashes"][path.name]

    # The immutable snapshot can be replayed after its live input is removed.
    source = fw_design / "geometry" / EXAMPLE.name / "candidate.json"
    source.rename(source.with_suffix(".json.bak"))
    replay_inputs = tmp_path / "replay-inputs"
    shutil.copytree(run / "inputs", replay_inputs)
    replay = asyncio.run(exercise(replay_inputs / "designs", replay_inputs / "catalog"))
    assert replay["input_hashes"] == candidate["input_hashes"]
    assert {key: value["status"] for key, value in replay["requirements"].items()} == {
        key: value["status"] for key, value in candidate["requirements"].items()
    }
    assert replay["tracked"]["pitch_authority"] == tracked["pitch_authority"]
    assert replay["requirements"]["W4"] == candidate["requirements"]["W4"]
    assert replay["recommended_cg"] == candidate["recommended_cg"]
    for level in ("low", "expected", "high"):
        assert replay["primary_measure"][level] == pytest.approx(candidate["primary_measure"][level])
    for tag, diagnostic in roll.items():
        replay_roll = replay["tracked"]["ll_elevon_roll"][tag]
        assert replay_roll["status"] == diagnostic["status"]
        assert replay_roll["Cl_roll_per_deg"] == pytest.approx(diagnostic["Cl_roll_per_deg"])

    # Distinct revision labels are sufficient here: order must remain open
    # even with a complete stall range when the required evidence is incomplete.
    second = save_run(fw_design, {**candidate, "revision": "second"}, "evaluation")
    compared = compare(fw_design, [candidate["run_id"], second["run_id"]])
    assert compared["primary_comparisons"][0]["winner"] is None
    html = Path(compared["html"]).read_text(encoding="utf-8")
    assert "Stall speed (m/s)" in html and "Recommended CG" in html


def test_missing_installed_catalog_keeps_power_checks_open(fw_design, tmp_path):
    missing = tmp_path / "empty-catalog"
    missing.mkdir()
    result = evaluate(fw_design, EXAMPLE.name, ["pack_forward"], None, missing)
    assert all(key in result["requirements"] for key in ("W7", "W10", "W11"))
    assert result["requirements"]["W10"]["status"] == "open"
    assert result["requirements"]["W11"]["status"] == "open"
    assert result["requirements"]["W8"]["status"] == result["requirements"]["W9"]["status"] == "open"
    assert any("Catalog lacks motor" in detail for detail in result["not_checked"])
    assert result["primary_measure"]["eligibility"] != "eligible"
