"""The reported balancing window only uses connected, verified installed stations."""

import pytest

from planeopt.mvp_fw_cg import cg_interval


ROOT_LE = .020


def _rows(station, *, gap=False, disconnected=False, physical=False):
    x = 1000 * (station - ROOT_LE)
    checks = {}
    margins = {
        "static_margin_window": 1 if physical else min(x - 100, 105.83 - x),
        "pitch_trim_throw": x - 102.12,
        "helix_angle": abs(x - 104) - .35 if disconnected else 1,
    }
    for check, margin in margins.items():
        resolved = not (gap and check == "pitch_trim_throw" and abs(x - 104) < .45)
        checks[check] = {"cases": [dict(
            status="pass" if margin >= 0 and resolved else "open",
            evidence_resolved=resolved, case=f"cold {check} power on [high mass]",
            reason="Both solvers agree" if resolved else "Independent comparison outside band",
            margin=margin,
        )]}
    return checks, {"design_day_power_on_expected": (x - 100) / 2}


def test_reported_cg_rechecks_inward_rounded_limits_and_trim():
    result = cg_interval(_rows, ROOT_LE + .100, ROOT_LE + .108, ROOT_LE, domain={})
    assert result["status"] == "bounded"
    assert (result["min_mm"], result["max_mm"], result["width_mm"]) == pytest.approx((102.2, 105.8, 3.6))
    assert result["min_governor"]["must"] == "W3"
    assert result["max_governor"]["must"] == "W2"
    assert result["station_mm"] == pytest.approx(104)
    assert result["cruise_trim_deg"] == pytest.approx(2)


@pytest.mark.parametrize("condition, reason", [
    ("gap", "Independent comparison outside band"),
    ("disconnected", "disconnected intervals"),
])
def test_cg_window_rejects_unresolved_or_disconnected_evidence(condition, reason):
    result = cg_interval(lambda station: _rows(station, **{condition: True}),
                         ROOT_LE + .100, ROOT_LE + .108, ROOT_LE, domain={})
    assert result["status"] == "open"
    assert result["min_mm"] is None
    assert result["max_mm"] is None
    assert result["cruise_trim_deg"] is None
    assert reason in result["reason"]


def test_cg_window_reports_physical_pack_limit():
    result = cg_interval(lambda station: _rows(station, physical=True),
                         ROOT_LE + .100, ROOT_LE + .10787, ROOT_LE, domain={})
    assert result["status"] == "bounded"
    assert result["max_mm"] == pytest.approx(107.8)
    assert result["max_governor"]["must"] is None
    assert "pack travel" in result["max_governor"]["reason"]


def test_station_retrims_power_modes_and_mass_levels_at_one_installed_cg():
    from types import SimpleNamespace

    from planeopt.mvp_fw_study import _LEVELS, _PITCH_CASES, _Study

    study = _Study.__new__(_Study)
    design, warm = SimpleNamespace(), SimpleNamespace()
    study.setup = SimpleNamespace(design_atmosphere=design)
    study.stall_levels = {day: {level: {"v_stall_ms": 7} for level in _LEVELS}
                          for day in ("cold", "warm")}
    models = {day: SimpleNamespace(atmosphere=atmosphere)
              for day, atmosphere in (("cold", design), ("warm", warm))}
    study.launch_speeds = {day: dict(zip(_LEVELS, (8, 9, 10), strict=True)) for day in models}
    study.trim_contexts = {
        (day, phase, case, mode): (model, phase, 14, 1, (.110, 0, 0), mode)
        for day, model in models.items() for phase, cases in _PITCH_CASES.items()
        for case in cases for mode in ("off", "on")
    }
    mass_pairs = {level: (
        SimpleNamespace(cg_xyz_m=(.100, 0, -.01), mass_kg=mass),
        SimpleNamespace(cg_xyz_m=(.120, 0, .01), mass_kg=mass),
    ) for level, mass in zip(_LEVELS, (.9, 1., 1.1), strict=True)}
    recorded = []

    def trim_at(model, phase, speed, mass, cg, mode, *, seed, station):
        assert cg == pytest.approx((.110, 0, 0))
        assert station
        assert (seed is not None) == (mode == "on")
        recorded.append((model, phase, speed, mass, mode))
        row = dict(status="pass", reason="Both solvers agree", margin=1, evidence_resolved=True)
        return {"deflection_deg": mass * speed}, {key: row for key in (
            "static_margin_window", "pitch_trim_throw", "helix_angle",
        )}

    study.trim_at = trim_at
    checks, cruise = study.station_checks(.110, mass_pairs)
    assert len(recorded) == 36  # Identical forward/aft cruiser physics are shared at this station.
    assert {speed for _, phase, speed, _, _ in recorded if phase == "launch"} == {8, 9, 10}
    assert len(checks["static_margin_window"]["cases"]) == 48
    assert len(checks["pitch_trim_throw"]["cases"]) == 48
    assert len(checks["helix_angle"]["cases"]) == 12
    assert cruise["design_day_power_on_expected"] == pytest.approx(14)
