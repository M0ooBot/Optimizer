"""End-to-end M1 gate: fixed-design evaluation produces a complete, plausible artifact.

Bands from docs/VALIDATION_ANCHORS.md (real-aircraft data), slightly widened so the
test checks plausibility, not calibration.
"""

import json

import pytest


@pytest.mark.slow
def test_run_writes_artifacts(sample_aircraft, sample_mission, tmp_path):
    from planeopt import solve

    result, run_dir = solve.run(sample_aircraft, sample_mission, runs_root=tmp_path)

    assert (run_dir / "run.json").exists()
    assert (run_dir / "report.html").exists()
    assert (run_dir / "figures" / "power_curves.png").exists()

    data = json.loads((run_dir / "run.json").read_text())
    assert data["objective"] == "endurance"
    assert "M1" in data["status"]

    # mass plausibility
    m = data["masses"]
    assert 1.4 < m["auw_kg"] < 2.6
    assert 0.30 < m["x_cg_m"] < 0.60
    assert 30 < m["wing_loading_g_dm2"] < 80

    # performance plausibility (wide bands pending real-aircraft anchors)
    best = data["performance"]["best"]
    assert 8 < best["L_over_D"] < 26
    assert 15 < best["P_elec_w"] < 100  # anchors: ~25-90 W class band
    assert 0.4 < data["performance"]["wh_per_km_airspeed"] < 2.0  # anchors: 0.8-1.5
    assert 15 < best["objective_value"] < 180  # minutes
    assert 0.15 < best["eta_chain"] < 0.75
    assert abs(best["deflection_deg"]) < 8  # trim well inside throws

    # printed structure fraction of AUW (anchors: 43-52% for full-PLA builds;
    # here pod+wing+tail printed mass over AUW, wide band)
    printed = (
        sum(v["mass_kg"] for k, v in m["components"].items() if k.startswith("printed_"))
        + m["components"]["pod"]["mass_kg"]
    )
    assert 0.30 < printed / m["auw_kg"] < 0.60
    # every component carries its STATION as well as its mass — the run artifact
    # is where "what goes where" is answered, and it used to record only mass
    assert all(
        isinstance(v["station_mm"], float) and -200 < v["station_mm"] < 2000
        for v in m["components"].values()
    )

    # constraint plumbing
    c = data["constraints"]
    assert best["V_ms"] >= c["v_min_ms"] - 1e-9
    assert 5 < 1000 * 0 + data["diagnostics"]["stall_detail"]["v_stall_ms"] < 12
    assert isinstance(c["stall_ok"], bool) and isinstance(c["sm_in_range"], bool)


@pytest.mark.slow
def test_legacy_gust_filter_uses_its_log_fit(sample_aircraft, sample_mission, tmp_path):
    from math import log

    from planeopt import aero, solve
    from planeopt.atmosphere import STANDARD_ATMOSPHERE

    result, run_dir = solve.run(
        sample_aircraft, sample_mission, runs_root=tmp_path, v_sweep=(10.4, 10.5, 1.0),
    )
    data = json.loads((run_dir / "run.json").read_text())
    # This real trim falls between the old gust cap and the tighter Schrenk
    # station cap. Only the legacy filter considers it legal.
    assert data["diagnostics"]["candidates_source"] == "legal"
    point = result.performance["best"]
    plane = sample_aircraft.geometry()
    weight = data["masses"]["auw_kg"] * solve.G
    fit = aero.clmax_log_fit(plane.wings[0].xsecs[0].airfoil)
    expected_stall = aero.critical_stall_speed(plane, weight, fit)
    re_at_stall = STANDARD_ATMOSPHERE.reynolds(expected_stall["v_stall_ms"], plane.c_ref)
    expected_cl = 0.9 * (fit[0] + fit[1] * log(re_at_stall))
    assert data["diagnostics"]["stall_detail"]["cl_max_3d"] == pytest.approx(expected_cl)
    schrenk = aero.critical_stall_speed(plane, weight)
    assert 0.7 * schrenk["cl_at_first_section_stall"] < point["CL"] <= 0.7 * expected_cl


@pytest.mark.slow
def test_report_rerender_roundtrip(sample_aircraft, sample_mission, tmp_path):
    from planeopt import solve
    from planeopt.report import assemble, html as html_mod

    _, run_dir = solve.run(sample_aircraft, sample_mission, runs_root=tmp_path)
    reloaded = assemble.load(run_dir)
    rendered = html_mod.render(reloaded, run_dir)
    assert "vtail_sample" in rendered
    assert "base64" in rendered  # figures embedded


def test_propulsion_solver_sane(sample_aircraft):
    """Prop solve: more thrust at same V costs more power; efficiencies bounded."""
    from planeopt import propulsion

    pt = sample_aircraft.powertrain()
    lo = propulsion.solve(12.0, 1.0, pt)
    hi = propulsion.solve(12.0, 3.0, pt)
    assert hi["P_elec_w"] > lo["P_elec_w"] > 0
    for r in (lo, hi):
        assert 0 < r["eta_prop"] <= 0.9
        assert 0 < r["eta_motor"] <= 1.0
        assert 0 < r["J"] < 1.0


@pytest.mark.solve
def test_m3_optimize_smoke(sample_aircraft, sample_mission, tmp_path):
    """M3 gate (reduced): full-vehicle NLP converges with trim/SM/spar/balance
    constraints; champion is plausible; artifacts complete."""
    from planeopt import solve

    result, run_dir = solve.optimize(
        sample_aircraft, sample_mission, runs_root=tmp_path, multistart=1, flatness=False
    )
    opt = result.performance["optimization"]
    champ = opt["champion"]
    eps = 1e-6  # IPOPT bound slack
    assert 1.5 - eps <= champ["dv"]["span"] <= 3.0 + eps  # config bounds
    assert champ["objective_value"] > 60
    # the SAME tolerance the run now reports itself against (solve.py); a number
    # enforced here and unreported there is how a 53% disagreement shipped
    # unmentioned in the 2026-08-06 smoke battery
    assert abs(opt["nlp_vs_reeval_gap"]) < (
        solve.NLP_REEVAL_GAP_FRAC * champ["objective_value"]
    )
    assert opt["shadow_price_obj_per_gram"] < 0  # more mass never helps endurance

    # M3 physics: trim inside throws, SM inside the window, ballast never negative
    assert abs(champ["deflection_deg"]) <= 5.5 + 1e-3
    lo, hi = 0.08, 0.15
    assert lo - 1e-3 <= champ["static_margin"] <= hi + 1e-3
    assert champ["dv"]["ballast_kg"] >= -eps
    # spar stays a buildable tube
    assert champ["dv"]["spar_wall_center"] <= champ["dv"]["spar_od_center"] / 2 * 0.45 + eps
    assert (run_dir / "report.html").exists()
