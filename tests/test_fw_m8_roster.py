"""M8 input-derived workload checks using public and disposable records."""

from collections import Counter
from copy import deepcopy
import gzip
import json
from pathlib import Path

import pytest

from tools.fw_m8.roster import (
    MissionDeclarationError,
    compare_evidence,
    enumerate_roster,
    inspect_public_export,
)


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/studies/fw-integration"
CORE_PHASES = {"static", "launch", "cruise", "fast", "grid", "roll"}
GEOMETRY_SHA256 = "a" * 64


@pytest.fixture
def public_inputs():
    m0 = STUDY / "m0"
    return tuple(json.loads((m0 / name).read_bytes()) for name in ("plan-b19.json", "plan-protocol.json"))


def by_id(inputs, **options):
    return {row.case_id: row for row in enumerate_roster(*inputs, geometry_sha256=GEOMETRY_SHA256, **options)}


def presented(row, status="supported", **extra):
    return dict(row.binding_fields(), status="gap" if row.gap else status, **extra)


def test_public_b19_independent_conditions_commands_and_prerequisites(public_inputs):
    rows = by_id(public_inputs, flow5_supported=True)
    expected_counts = {"static": 6, "cruise": 24, "grid": 9, "fast": 12, "launch": 48, "roll": 48}
    assert Counter(row.phase for row in rows.values() if row.phase in CORE_PHASES) == expected_counts

    roll = [row for row in rows.values() if row.phase == "roll"]
    assert len({row.parent_id for row in roll}) == 8
    assert {row.speed_m_s for row in roll} == {8, 10}
    assert {row.role_id for row in roll} == {"initial", "established"}
    assert {(row.pitch_offset_deg, row.sign) for row in roll if row.parent_id == roll[0].parent_id} == {
        (edge, sign) for edge in (-2, 0, 2) for sign in (-1, 1)
    }
    assert all(row.helix_target == 0.07 * row.sign for row in roll)
    assert all(row.requires == (row.parent_id, "criteria.W4") for row in roll)
    assert len(rows["criteria.W4"].requires) == 22
    assert len([row for row in rows.values() if row.gap == "coverage-mass-variation"]) == 16
    assert len([row for row in rows.values() if row.mode == "vsm-neutral-angle"]) == 9
    assert len([row for row in rows.values() if row.mode == "vsm-refinement"]) == 4
    assert rows["diagnostic.flow5.climb"].candidate_parents == (
        "warm-expected.launch.established.steady", "warm-expected.launch.initial.steady",
    )
    assert rows["diagnostic.flow5.cruise"].gap is None
    assert by_id(public_inputs)["diagnostic.flow5.cruise"].gap == "flow5-geometry-unqualified"
    assert rows["warm-expected.launch.initial.steady.path-cap"].requires == (
        "warm-expected.launch.initial.full",
    )
    assert rows["warm-expected.launch.initial.steady"].seed_id == "warm-expected.launch.initial.full"
    assert "warm-expected.launch.initial.full" not in rows["warm-expected.launch.initial.steady"].requires
    assert rows["warm-high.cruise.pack_aft.off.W12"].requires == (
        "warm-high.cruise.pack_aft.off", "warm-high.inputs.inertia.pack_aft",
    )
    assert rows["warm-high.cruise.pack_aft.off.W6"].requires == ("warm-high.cruise.pack_aft.off",)
    assert all(set(row.requires) <= rows.keys() for row in rows.values())


def test_b19_matches_saved_m3_core_record_identities(public_inputs):
    path = STUDY / "m3/expanded/requests/expanded-cold/result.json.gz"
    with gzip.open(path, "rt", encoding="utf-8") as saved:
        archive = json.load(saved)
    archived_rows = archive["mission_result"]["records"]
    expected = by_id(public_inputs)
    assert archived_rows.keys() == {key for key, row in expected.items() if row.phase in CORE_PHASES}
    for case_id, actual in archived_rows.items():
        row = expected[case_id]
        condition = actual["condition"]
        assert (actual["id"], actual["phase"], actual["mode"], actual["context"]) == (
            case_id, row.phase, row.mode, row.context_id,
        )
        assert (condition["speed_m_s"], condition["placement"]) == (row.speed_m_s, row.placement_id)
        if row.phase == "roll":
            assert actual["seed"] == archived_rows[row.parent_id]["seed"]
        else:
            assert actual["seed"] == row.seed_id
        assert (actual.get("parent"), actual.get("sign")) == (row.parent_id, row.sign)
        assert (actual["execution"] == "declared-gap") == (row.gap == "coverage-mass-variation")
        if row.phase == "roll" and actual["state"].get("band_offset_deg") is not None:
            assert actual["state"]["band_offset_deg"] == row.pitch_offset_deg


@pytest.mark.parametrize("limit", [0, 90, 90.01, -0.1, True, float("nan")])
def test_climb_angle_bounds_are_strict(public_inputs, limit):
    mission, _ = public_inputs
    mission["climb_path_limit_deg"] = limit
    with pytest.raises(MissionDeclarationError, match="climb path limit"):
        by_id(public_inputs)


@pytest.mark.parametrize("limit", [0.01, 89.99])
def test_just_inside_climb_angle_bounds(public_inputs, limit):
    mission, _ = public_inputs
    mission["climb_path_limit_deg"] = limit
    assert by_id(public_inputs)["warm-expected.launch.initial.steady"].gap is None


@pytest.mark.parametrize("fault", ["day-mass", "context", "placement", "launch", "grid", "atmospheres"])
def test_contradictory_declaration_rejected_before_enumeration(public_inputs, fault):
    mission, _ = public_inputs
    first_variation = mission["variations"][0]
    if fault == "day-mass":
        first_variation["mass_case"] = mission["primary"]["mass_case"]
    elif fault == "context":
        first_variation["id"] = mission["primary"]["id"]
    elif fault == "placement":
        first_variation["placements"].append(deepcopy(first_variation["placements"][0]))
    elif fault == "launch":
        mission["launch"].append(deepcopy(mission["launch"][0]))
    elif fault == "grid":
        mission["grid"].append(mission["grid"][0])
    else:
        first_variation["atmosphere"]["density_kg_m3"] += 0.01
    with pytest.raises(MissionDeclarationError, match="duplicate|contradictory"):
        by_id(public_inputs)


def test_missing_and_equal_speeds_remain_role_specific(public_inputs):
    mission, _ = public_inputs
    mission["launch"][0]["speed_m_s"] = mission["launch"][1]["speed_m_s"]
    rows = by_id(public_inputs)
    a = rows["warm-expected.launch.initial.off"]
    b = rows["warm-expected.launch.established.off"]
    assert a.speed_m_s == b.speed_m_s == 10
    assert a.role_id != b.role_id and a.physical_sha256 == b.physical_sha256
    mission["launch"][0]["source"] = ""
    mission["climb_path_limit_deg"] = None
    rows = by_id(public_inputs)
    assert rows[a.case_id].gap == "missing-declared-speed"
    assert rows[b.case_id].gap is None
    assert rows["warm-expected.launch.initial.off.roll.minus.low"].gap == "missing-declared-speed"
    assert rows["warm-expected.launch.established.steady"].gap == "missing-climb-path-limit"
    assert rows["warm-expected.cruise.pack_forward.level"].gap is None


def test_no_airborne_launch_and_empty_grid(public_inputs):
    mission, _ = public_inputs
    mission.update(launch=[], grid=[])
    rows = by_id(public_inputs)
    assert not {"roll", "launch", "followup", "grid"} & {row.phase for row in rows.values()}
    assert "diagnostic.flow5.climb" not in rows
    assert rows["warm-expected.static"].speed_m_s == 0
    assert rows["warm-expected.cruise.pack_forward.off"].gap is None


def test_reordering_input_and_altering_geometry_under_same_revision(public_inputs):
    mission, protocol = public_inputs
    reference = by_id(public_inputs)
    mission["launch"].reverse()
    mission["grid"].reverse()
    mission["variations"].reverse()
    mission["cruise_placements"].reverse()
    mission["primary"]["placements"].reverse()
    assert by_id(public_inputs) == reference
    changed = {row.case_id: row for row in enumerate_roster(mission, protocol, geometry_sha256="b" * 64)}
    assert changed.keys() == reference.keys()
    assert all(changed[key].input_sha256 != original.input_sha256 for key, original in reference.items())


@pytest.mark.parametrize("stage", ["preview", "dispatch", "raw", "summary", "plot"])
def test_missing_duplicate_swapped_and_stale_evidence_detected(public_inputs, stage):
    rows = by_id(public_inputs)
    IDs = [
        "warm-expected.launch.initial.off.roll.minus.low",
        "warm-expected.launch.established.off.roll.plus.high",
        "warm-expected.cruise.pack_forward.off",
        "warm-low.launch.initial.steady",
        "warm-expected.grid.grid-0.off",
    ]
    expected = [rows[key] for key in IDs]
    observed = [presented(row) for row in expected]
    assert not compare_evidence(expected, observed, stage=stage)

    observed[0]["sign"] = observed[1]["sign"]
    observed[1]["input_sha256"] = "e" * 64
    observed[1]["parent_id"] = observed[0]["parent_id"]
    observed[3]["native_attempted"] = True
    observed[4]["status"] = "shared"
    observed[4]["shared_from"] = IDs[2]
    observed.append(deepcopy(observed[0]))
    del observed[2]
    issues = compare_evidence(expected, observed, stage=stage)
    assert {(issue.case_id, issue.kind, issue.fields) for issue in issues} == {
        (IDs[0], "duplicate", ()),
        (IDs[0], "mismatched-binding", ("sign",)),
        (IDs[1], "mismatched-binding", ("input_sha256", "parent_id")),
        (IDs[2], "missing", ()),
        (IDs[3], "missing-declared-gap", ()),
        (IDs[4], "missing-shared-producer", ()),
    }


def test_incompatible_alias_missing_binding_and_unfinished_final_row(public_inputs):
    rows = by_id(public_inputs)
    a = rows["warm-expected.grid.grid-0.off"]
    b = rows["warm-expected.cruise.pack_aft.off"]
    rows = [presented(a, status="shared", shared_from=b.case_id), presented(b, status="attempted")]
    del rows[0]["speed_m_s"]
    result = compare_evidence([a, b], rows, stage="raw")
    assert {issue.kind for issue in result} == {"missing-binding", "incompatible-shared-work", "unfinished"}


def test_cyclic_alias_and_conditional_diagnostic_faults(public_inputs):
    rows = by_id(public_inputs, flow5_supported=True)
    a = rows["warm-expected.grid.grid-0.off"]
    b = rows["warm-expected.cruise.pack_forward.off"]
    cruise = rows["diagnostic.flow5.cruise"]
    climb = rows["diagnostic.flow5.climb"]
    omitted = presented(climb, status="inapplicable", native_attempted=True)
    omitted["gap"] = "declared no eligible selection"
    evidence = [presented(a, status="shared", shared_from=b.case_id),
                presented(b, status="shared", shared_from=a.case_id), presented(cruise), omitted]
    result = compare_evidence([a, b, cruise, climb], evidence, stage="raw")
    assert {(issue.case_id, issue.kind) for issue in result} == {
        (a.case_id, "cyclic-shared-work"),
        (b.case_id, "cyclic-shared-work"),
        (cruise.case_id, "missing-selected-parent"),
        (climb.case_id, "unexplained-omission"),
    }


def test_climb_target_is_bound_independent_of_trim_physics(public_inputs):
    mission, _ = public_inputs
    parent = "warm-expected.launch.initial.steady"
    prior = by_id(public_inputs)[parent]
    mission["climb_target_m_s"] += 0.5
    revised = by_id(public_inputs)[parent]
    assert prior.input_sha256 != revised.input_sha256
    assert prior.physical_sha256 == revised.physical_sha256


def test_compact_export_preflight_and_changed_geometry():
    export = ROOT / "tools/data/fw3-runtime/compact"
    geometry = export / "geometry/fw-runtime-compact"
    candidate, definition, sections = [(geometry / f"{name}.json").read_bytes()
                                       for name in ("candidate", "definition", "sections")]
    workbook = (export / "workbook.xlsx").read_bytes()
    eligible = inspect_public_export(candidate, definition, sections, workbook)
    assert eligible.eligible
    changed = json.loads(sections)
    changed["main"][0][1]["chord_mm"] += 1
    altered = inspect_public_export(candidate, definition, json.dumps(changed).encode(), workbook)
    assert not altered.eligible
    assert altered.gaps == ("sections hash does not match export",)
    assert altered.input_sha256 != eligible.input_sha256
    broken = inspect_public_export(candidate, definition, sections, b"PK\x03\x04")
    assert broken.gaps == ("workbook is missing or is not an XLSX container",)
