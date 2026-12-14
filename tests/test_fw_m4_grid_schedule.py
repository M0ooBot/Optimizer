import pytest

from planeopt.fw_successor_direct import GRAVITY
from planeopt.fw_successor_mission import _grid
from planeopt.fw_successor_reduction_grid import _checks, estimate_grid, select_grid_row


QUANTITIES = {
    "static_margin_window": {"static_margin_min": .02, "static_margin_max": .18, "static_margin_band": .01},
    "pitch_trim_throw": {"pitch_trim_band": .5, "trim_throw_max": 1.},
}
TRAVEL = {"elevon_right": {"min": -8., "max": 8.}, "elevon_left": {"min": -8., "max": 8.}}
GUARDS = {"warm": {"levels": {"expected": {"status": "supported", "sample": {"stall_speed_m_s": 8.}}}}}


def roster():
    return [dict(id=f"grid-{index}", phase="grid", mode="off", dispatch_gap=None,
                 condition=dict(cg_xyz_m=[.02*index, 0., .001*index], speed_m_s=12., mass_kg=1.,
                                placement=f"grid-{index}", day="warm", mass_case="expected", atmosphere={}))
            for index in range(9)]


def observation(row, estimate, margin, pitch, *, execution="dispatched"):
    lift = GRAVITY
    state = dict(status="supported", alpha_deg=0., elevator_deg=pitch,
                 avl=dict(reference=dict(dimensions=dict(area_m2=1., chord_m=1.)),
                          moment=dict(body_about_cg_nm=[0., 0., 0.]),
                          stability=dict(coefficients=dict(CLa=5., CLd01=0., Cma=-5.*margin, Cmd01=-.5))),
                 loads=dict(state=dict(q_pa=40.),
                            totals=dict(force_body_n=[-.5, 0., -lift], lift_n=lift, drag_n=.5)),
                 reduction_estimate=estimate)
    checks = _checks(margin, pitch, QUANTITIES, TRAVEL)
    for check in checks.values():
        check["assessment"] = {"pass": "pass", "open": "marginal", "fail": "fail"}[check["status"]]
    return dict(row, state=state, checks=checks, execution=execution)


def replay(outcome):
    rows = roster()
    pending = list(rows)
    records = {}
    while pending:
        row = select_grid_row(pending, rows, records, None, QUANTITIES, TRAVEL, GUARDS)
        pending.remove(row)
        estimate = estimate_grid(row, rows, records, None, QUANTITIES, TRAVEL, GUARDS)
        index = int(row["id"][-1])
        if estimate["direct"]:
            margin, pitch = outcome(index, estimate)
            records[row["id"]] = observation(row, estimate, margin, pitch)
        else:
            records[row["id"]] = dict(row, state={"reduction_estimate": estimate}, checks={}, execution="estimate-only")
    return rows, records


def test_adaptive_grid_checks_endpoints_proposal_and_leaves_safe_skips_unresolved():
    def physical(index, estimate):
        return .18-.02*index, (.02*GRAVITY/20.)*index

    rows, records = replay(physical)
    assert list(records)[:3] == ["grid-0", "grid-8", "grid-4"]
    skipped = {key for key, value in records.items() if value["execution"] == "estimate-only"}
    assert skipped
    result = _grid(rows, records, GUARDS)
    assert result["status"] == "candidate"
    assert result["proposed_station_m"] == pytest.approx(.08)
    assert all(result["cases"][key] == "unresolved" for key in skipped)


@pytest.mark.parametrize(("margin", "status"), [(.02, "inconclusive"), (-.02, "grid_blocked")])
def test_ambiguous_and_blocked_grids_check_all_stations(margin, status):
    rows, records = replay(lambda index, estimate: (margin, 0.))
    assert all(record["execution"] == "dispatched" for record in records.values())
    assert _grid(rows, records, GUARDS)["status"] == status


def test_displaced_proposal_and_interior_reversal_trigger_direct_rechecks():
    def physical(index, estimate):
        # The estimate selects station 4, where a reversal invalidates local ranking.
        if index == 4:
            return .01, 1.
        return (.1 if index == 6 else .18-.02*index), (.02*GRAVITY/20.)*index

    rows, records = replay(physical)
    assert list(records)[:3] == ["grid-0", "grid-8", "grid-4"]
    assert all(record["execution"] == "dispatched" for record in records.values())
    assert any(record["state"]["reduction_estimate"]["status"] == "withdrawn" for record in records.values())
    result = _grid(rows, records, GUARDS)
    assert result["proposed_station_m"] == pytest.approx(.12)



def test_mission_keeps_grid_ledger_order_and_batch_binding():
    import json
    from pathlib import Path

    from planeopt.fw_successor_mission import build_roster, merge_mission_batches, run_mission
    from planeopt.fw_successor_reduction import build_reduction

    fixture = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m0/plan-b19.json"
    mission = json.loads(fixture.read_text())
    rows = [row for row in build_roster(mission) if row["phase"] == "grid"]

    class Evaluator:
        def trim(self, condition, mode, initial):
            row = next(row for row in rows if row["condition"] == condition)
            return observation(row, None, .02, 0.)["state"]

    observed = []
    result = run_mission(mission, Evaluator(), scope=[row["id"] for row in rows],
                         quantities=QUANTITIES, reduction=build_reduction({"grid"}, mission),
                         observe=lambda record: observed.append(record["id"]))
    endpoints = sorted(rows, key=lambda row: row["condition"]["cg_xyz_m"][0])
    assert observed[:2] == [endpoints[0]["id"], endpoints[-1]["id"]]
    assert list(result["records"]) == [row["id"] for row in rows]
    assert all(record["state"]["reduction_estimate"] for record in result["records"].values())
    merged = merge_mission_batches(mission, [result], require_complete=False)
    assert merged["report"]["grid"] == result["report"]["grid"]
