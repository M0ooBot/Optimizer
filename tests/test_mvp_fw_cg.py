"""The reported balancing window only uses connected, verified installed stations."""

from collections import Counter
from contextlib import contextmanager, nullcontext
import os
from types import SimpleNamespace

import pytest

from planeopt import mvp_fw_study
from planeopt.mvp_fw_cg import cg_interval
from planeopt.mvp_fw_study import _LEVELS, _Study, _pitch_cases
from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime, map_process_cases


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


class _StationStudy(_Study):
    """Controlled station trims, defined at module level so a case worker can rebuild them."""

    # (phase, mass, mode, station) entries raise for that pair aft of the station.
    unavailable = ()
    open_low_mass_launch = False

    def trim_at(self, model, phase, speed, mass, cg, mode, *, seed, station):
        # Each mass track runs from z = -10 mm at x = 100 mm to +10 mm at x = 120 mm.
        assert cg == pytest.approx((cg[0], 0, cg[0] - .110))
        assert station
        assert (seed or {}).get("deflection_deg") == (mass * speed if mode == "on" else None)
        for gap_phase, gap_mass, gap_mode, after in self.unavailable:
            if (phase, mass, mode) == (gap_phase, gap_mass, gap_mode) and cg[0] > after:
                raise ValueError(f"{phase} power {mode} unavailable aft of {1000 * after:g} mm")
        # The margin follows the station so swapped station results cannot compare equal.
        row = dict(status="pass", reason="Both solvers agree", margin=round(1000 * cg[0] - 100, 6),
                   evidence_resolved=True)
        rows = {key: row for key in ("static_margin_window", "pitch_trim_throw", "helix_angle")}
        if self.open_low_mass_launch and phase == "launch" and mass == .9 and mode == "off":
            rows["static_margin_window"] = dict(status="open", reason="Low mass lift slope unavailable")
        return {"deflection_deg": mass * speed, "pid": os.getpid()}, rows


class _LateLaunchPowerGap(_StationStudy):
    unavailable = (("launch", 1.1, "on", .110),)


class _LateLaunchGap(_StationStudy):
    unavailable = (("launch", 1.1, "off", .110),)


class _LaunchGaps(_StationStudy):
    unavailable = (("launch", 1.1, "off", 0.),)
    open_low_mass_launch = True


class _UnexpectedStationGaps(_StationStudy):
    def _station_pair(self, physics, requests):
        day, phase, _, mass, cg = physics
        if (day, phase, mass, cg[0]) == ("cold", "fast", .9, .109):
            raise AssertionError("Earlier fast pair failed")
        if (day, phase, mass, cg[0]) == ("cold", "launch", 1.1, .111):
            raise AssertionError("Later launch pair failed")
        return super()._station_pair(physics, requests)


def _station_study(cls=_StationStudy):
    """Two days, a forward and an aft pack case and three mass levels at a station."""
    study = cls.__new__(cls)
    design, warm = SimpleNamespace(), SimpleNamespace()
    study.avl = SimpleNamespace(airplane=object())
    study.setup = SimpleNamespace(design_atmosphere=design, candidate=SimpleNamespace(bare_airplane=object()),
                                  quantities={}, avionics_power_w=None, study={})
    study.avl_pitch_authority = True
    study.cg_musts = mvp_fw_study.CG_MUSTS
    study.stall_levels = {day: {level: {"v_stall_ms": 7} for level in _LEVELS}
                          for day in ("cold", "warm")}
    models = {day: SimpleNamespace(atmosphere=atmosphere)
              for day, atmosphere in (("cold", design), ("warm", warm))}
    study.launch_speeds = {day: dict(zip(_LEVELS, (8, 9, 10), strict=True)) for day in models}
    cases = {"aft": SimpleNamespace(placements={"battery": (.120, 0, 0)}),
             "fore": SimpleNamespace(placements={"battery": (.100, 0, 0)})}
    study.pitch_cases = _pitch_cases(cases)
    study.trim_contexts = {
        (day, phase, case, mode): (model, phase, 14, 1, (.110, 0, 0), mode)
        for day, model in models.items() for phase, cases in study.pitch_cases.items()
        for case in cases for mode in ("off", "on")
    }
    mass_pairs = {level: (
        SimpleNamespace(cg_xyz_m=(.100, 0, -.01), mass_kg=mass),
        SimpleNamespace(cg_xyz_m=(.120, 0, .01), mass_kg=mass),
    ) for level, mass in zip(_LEVELS, (.9, 1., 1.1), strict=True)}
    return study, mass_pairs


def test_shared_coarse_batch_yields_a_passing_station_before_a_later_failure(monkeypatch):
    monkeypatch.setattr(mvp_fw_study, "_case_worker_memory", lambda *args: 1)
    study, mass_pairs = _station_study(_LateLaunchPowerGap)
    expected = study.station_checks(.109, mass_pairs)
    with pytest.raises(ValueError) as serial:
        study.station_checks(.111, mass_pairs)
    assert str(serial.value) == "cold fore launch power on [high mass]: launch power on unavailable aft of 110 mm"

    runtime = EvaluationRuntime(ComputeSettings("custom", 4, False))
    with runtime.scope():
        layer = study._coarse_station_checks((.109, .111), mass_pairs, ROOT_LE, 1)
        assert next(layer) == expected
        with pytest.raises(ValueError) as shared:
            next(layer)
    assert str(shared.value) == str(serial.value)
    # Both stations were solved in the one batch before the first was assembled.
    pair_calls = Counter(round(dict(labels)["cg_mm"], 6) for (name, labels), counts in runtime.counts.items()
                         for _ in range(counts[0]) if name == "cg_station_pair")
    assert pair_calls == {89.: 18, 91.: 18}


def test_shared_coarse_batch_reports_an_earlier_planning_gap_before_a_later_solve_gap(monkeypatch):
    monkeypatch.setattr(mvp_fw_study, "_case_worker_memory", lambda *args: 1)
    study, mass_pairs = _station_study(_LateLaunchGap)
    real_plan = study._station_plan

    def plan_with_gap(cg, tracks):
        if cg == .109:
            raise ValueError("Earlier station planning gap")
        return real_plan(cg, tracks)

    study._station_plan = plan_with_gap
    with EvaluationRuntime(ComputeSettings("custom", 4, False)).scope():
        with pytest.raises(ValueError, match="^Earlier station planning gap$"):
            list(study._coarse_station_checks((.109, .111), mass_pairs, ROOT_LE, 1))


def test_reported_cg_rechecks_inward_rounded_limits_and_trim():
    result = cg_interval(_rows, ROOT_LE + .100, ROOT_LE + .108, ROOT_LE, ROOT_LE + .320, domain={})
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
                         ROOT_LE + .100, ROOT_LE + .108, ROOT_LE, ROOT_LE + .320, domain={})
    assert result["status"] == "open"
    assert result["min_mm"] is None
    assert result["max_mm"] is None
    assert result["cruise_trim_deg"] is None
    assert reason in result["reason"]


def test_cg_window_reports_physical_pack_limit():
    result = cg_interval(lambda station: _rows(station, physical=True),
                         ROOT_LE + .100, ROOT_LE + .10787, ROOT_LE, ROOT_LE + .320, domain={})
    assert result["status"] == "bounded"
    assert result["max_mm"] == pytest.approx(107.8)
    assert result["max_governor"]["must"] is None
    assert "pack travel" in result["max_governor"]["reason"]


def test_cg_window_clips_to_physical_root_chord():
    def checks(x):
        assert ROOT_LE <= x <= ROOT_LE + .107
        return _rows(x, physical=True)

    result = cg_interval(checks, ROOT_LE + .100, ROOT_LE + .110, ROOT_LE,
                         ROOT_LE + .107, domain={})
    assert result["status"] == "bounded"
    assert result["max_mm"] == pytest.approx(107)
    assert result["max_governor"]["must"] is None
    assert result["max_governor"]["limit"] == "Root trailing edge"
    assert result["min_governor"]["must"] == "W3"
    assert result["root_chord_domain_mm"] == pytest.approx([0, 107])
    assert result["common_pack_domain_mm"] == pytest.approx([100, 110])


def test_cg_window_skips_trim_if_pack_travel_does_not_overlap_root_chord():
    result = cg_interval(None, ROOT_LE + .110, ROOT_LE + .120, ROOT_LE,
                         ROOT_LE + .107, domain={})
    assert result["status"] == "open"
    assert "within the root chord" in result["reason"]


def _stage_calls(runtime, name):
    return sum(counts[0] for (stage_name, _), counts in runtime.counts.items() if stage_name == name)


def _station_checks_task(shared, station):
    study, mass_pairs = shared
    return study.station_checks(station, mass_pairs)


def test_station_pair_chunks_balance_launch_and_share_one_session(monkeypatch):
    monkeypatch.setenv("PLANEOPT_AVL_SESSIONS", "1")
    study, mass_pairs = _station_study()
    # The initial B06 layer has 18 launch and 36 shorter pairs across three stations.
    pairs = [(None, *pair) for station in (.109, .110, .111) for pair in study._station_plan(station, mass_pairs)[0]]
    expected = study._solve_station_pairs(pairs, 1)
    sessions = []

    @contextmanager
    def session():
        contents = []
        sessions.append(contents)
        yield contents

    def invoke(fn, chunks, *, worker_memory_bytes, shared, order):
        assert [task[1] for chunk in chunks for task in chunk] == [pair[1] for pair in pairs]
        results = [None] * len(chunks)
        for index in order:
            before = len(sessions)
            results[index] = fn(shared, chunks[index])
            assert len(sessions) == before + 1
            sessions[-1].extend(task[1][1] for task in chunks[index])
        return results

    monkeypatch.setattr(EvaluationRuntime, "case_worker_capacity", lambda *args: 10)
    monkeypatch.setattr(mvp_fw_study, "avl_session_scope", session)
    monkeypatch.setattr(mvp_fw_study, "map_process_cases", invoke)
    with EvaluationRuntime(ComputeSettings("custom", 10, False)).scope():
        assert study._solve_station_pairs(pairs, 1) == expected
    assert len(sessions) == 10
    assert sum(session.count("launch") for session in sessions) == 18
    assert sum(map(len, sessions)) == 54
    costs = [sum(6 if phase == "launch" else 1 for phase in session) for session in sessions]
    assert max(costs) == 18
    assert costs == sorted(costs, reverse=True)


def test_station_pair_chunk_reports_first_unexpected_error_in_pair_order(monkeypatch):
    monkeypatch.setenv("PLANEOPT_AVL_SESSIONS", "1")
    study, mass_pairs = _station_study(_UnexpectedStationGaps)
    runtime = EvaluationRuntime(ComputeSettings("custom", 4, False))
    with runtime.scope():
        with pytest.raises(AssertionError, match="^Earlier fast pair failed") as failure:
            list(study._coarse_station_checks((.109, .111), mass_pairs, ROOT_LE, 1))
    assert "_station_pair" in str(failure.value.__cause__)
    assert any(name == "cg_station_chunk" and dict(labels).get("case_outcome") == "failed"
               for name, labels in runtime.counts)


def test_station_retrims_power_modes_and_mass_levels_at_one_installed_cg(monkeypatch):
    monkeypatch.setattr(mvp_fw_study, "_case_worker_memory", lambda *args: 1)
    study, mass_pairs = _station_study()
    checks, cruise = study.station_checks(.110, mass_pairs)
    assert len(checks["static_margin_window"]["cases"]) == 48
    assert len(checks["pitch_trim_throw"]["cases"]) == 48
    assert len(checks["helix_angle"]["cases"]) == 12
    assert cruise["design_day_power_on_expected"] == pytest.approx(14)

    # Identical forward/aft cruise physics share a solve, leaving 18 OFF→ON pairs.
    pairs, _ = study._station_plan(.110, mass_pairs)
    assert len(pairs) == 18
    runtime = EvaluationRuntime(ComputeSettings("custom", 4, False))
    with runtime.scope():
        solved = study._solve_station_pairs([(None, *pair) for pair in pairs], 1)
    assert [list(pair) for pair in solved] == [[(*physics, mode) for mode in requests] for physics, requests in pairs]
    samples = {key: value for pair in solved for key, value in pair.items()}
    assert len(samples) == 36
    assert {cg[0] for _, _, _, _, cg, _ in samples} == {.110}
    assert {speed for _, phase, speed, *_ in samples if phase == "launch"} == {8, 9, 10}
    assert {sample["pid"] for sample, _ in samples.values()}.isdisjoint({os.getpid()})
    assert _stage_calls(runtime, "trim_case") == 36
    assert 1 < runtime.peak_workers <= runtime.cpu_limit

    ordered_serial = checks, cruise
    for setting in (ComputeSettings("custom", 1, False), ComputeSettings("custom", 4, False), ComputeSettings()):
        runtime = EvaluationRuntime(setting)
        with runtime.scope():
            parallel = study.station_checks(.110, mass_pairs)
        assert parallel == ordered_serial
        assert list(parallel[1]) == list(cruise)
        assert _stage_calls(runtime, "trim_case") == 36
        assert _stage_calls(runtime, "case_batch") == int(runtime.cpu_limit > 1)
        assert runtime.peak_workers <= runtime.cpu_limit

    # A station inside a case worker re-trims its pairs in order without a nested batch.
    runtime = EvaluationRuntime(ComputeSettings("custom", 4, False))
    with runtime.scope():
        both = map_process_cases(_station_checks_task, [.110, .110], worker_memory_bytes=1,
                                 shared=(study, mass_pairs))
    assert both == [ordered_serial, ordered_serial]
    assert _stage_calls(runtime, "case_batch") == 1
    assert _stage_calls(runtime, "trim_case") == 72

    expected = [study.station_checks(x, mass_pairs) for x in (.109, .111)]
    assert expected[0] != expected[1]
    flat_runtime = EvaluationRuntime(ComputeSettings("custom", 4, False))
    with flat_runtime.scope():
        flat = list(study._coarse_station_checks((.109, .111), mass_pairs, ROOT_LE, 1))
    assert flat == expected
    assert flat_runtime.peak_workers <= flat_runtime.cpu_limit
    pair_calls, trim_calls = Counter(), Counter()
    for (stage_name, labels), counts in flat_runtime.counts.items():
        if stage_name in ("cg_station_pair", "trim_case"):
            (pair_calls if stage_name == "cg_station_pair" else trim_calls)[round(dict(labels)["cg_mm"], 6)] += counts[0]
        assert stage_name != "cg_station"
    assert pair_calls == {89.: 18, 91.: 18}
    assert trim_calls == {89.: 36, 91.: 36}
    assert _stage_calls(flat_runtime, "case_batch") == 1

    with monkeypatch.context() as context:
        context.setenv("PLANEOPT_AVL_SESSIONS", "1")
        context.setattr(EvaluationRuntime, "available_worker_memory", staticmethod(lambda: 2))
        memory_limited = EvaluationRuntime(ComputeSettings("custom", 4, False))
        with memory_limited.scope():
            limited = list(study._coarse_station_checks((.109, .111), mass_pairs, ROOT_LE, 1))
    assert limited == expected
    assert memory_limited.peak_workers <= 2
    assert _stage_calls(memory_limited, "cg_station_chunk") == 2

    study, _ = _station_study(_LaunchGaps)
    for setting in (ComputeSettings("custom", 1, False), ComputeSettings("custom", 4, False)):
        with EvaluationRuntime(setting).scope():
            with pytest.raises(ValueError, match=r"^W2 cold fore launch power off \[low mass\]: Low mass lift slope"):
                study.station_checks(.110, mass_pairs)

    with EvaluationRuntime(ComputeSettings("custom", 4, False)).scope():
        with pytest.raises(ValueError, match=r"^W2 cold fore launch power off \[low mass\]: Low mass lift slope"):
            list(study._coarse_station_checks((.109, .111), mass_pairs, ROOT_LE, 1))

    real_plan = study._station_plan

    def plan_with_gap(cg, tracks):
        if cg == .111:
            raise ValueError("Later station planning gap")
        return real_plan(cg, tracks)

    study._station_plan = plan_with_gap
    with EvaluationRuntime(ComputeSettings("custom", 4, False)).scope():
        with pytest.raises(ValueError, match="Low mass lift slope unavailable"):
            list(study._coarse_station_checks((.109, .111), mass_pairs, ROOT_LE, 1))


def test_flat_coarse_scan_keeps_first_gap_and_skips_future_layers():
    from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime

    low, high = ROOT_LE + .100, ROOT_LE + .108
    layers = []

    def coarse(stations):
        layers.append(stations)
        checks, cruise = _rows(stations[0])
        checks["pitch_trim_throw"]["cases"][0].update(
            evidence_resolved=False, status="open", reason="first station gap",
        )
        yield checks, cruise
        pytest.fail("a later station was assembled after the first unresolved evidence")

    with EvaluationRuntime(ComputeSettings("custom", 4, False)).scope():
        result = cg_interval(_rows, low, high, ROOT_LE, ROOT_LE + .320,
                             domain={}, coarse_checks=coarse)

    assert result["status"] == "open"
    assert result["reason"].endswith("first station gap")
    assert len(layers) == 1
    assert layers[0] == [low, high, (low + high) / 2]


@pytest.mark.parametrize("condition", [None, "gap", "disconnected", "physical"])
def test_flat_coarse_scan_matches_station_by_station_scan(condition):
    from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime

    def checks(station):
        return _rows(station, **({condition: True} if condition else {}))

    layers = []

    def coarse(stations):
        layers.append(len(stations))
        return map(checks, stations)

    with EvaluationRuntime(ComputeSettings("custom", 4, False)).scope():
        separate = cg_interval(checks, ROOT_LE + .100, ROOT_LE + .108, ROOT_LE, ROOT_LE + .320, domain={})
    with EvaluationRuntime(ComputeSettings("custom", 4, False)).scope():
        flat = cg_interval(checks, ROOT_LE + .100, ROOT_LE + .108, ROOT_LE, ROOT_LE + .320,
                           domain={}, coarse_checks=coarse)
    assert flat == separate
    assert layers and all(count > 1 for count in layers)


@pytest.mark.parametrize("compute", [None, ComputeSettings("custom", 4, False)])
def test_reported_stations_share_a_batch_and_are_checked_in_order(compute):
    def checks(station):
        x = 1000 * (station - ROOT_LE)
        rows, cruise = _rows(station)
        if abs(x - 102.2) < 1e-9:
            rows["pitch_trim_throw"]["cases"][0].update(status="fail", margin=-.01)
        elif abs(x - 105.8) < 1e-9:
            rows["pitch_trim_throw"]["cases"][0].update(evidence_resolved=False, status="open",
                                                        reason="later reported station gap")
        return rows, cruise

    layers = []

    def coarse(stations):
        layers.append(list(stations))
        return map(checks, stations)

    with EvaluationRuntime(compute).scope() if compute else nullcontext():
        result = cg_interval(checks, ROOT_LE + .100, ROOT_LE + .108, ROOT_LE, ROOT_LE + .320,
                             domain={}, coarse_checks=coarse)
    # The blocked forward station decides before the unresolved aft station is read.
    assert result["status"] == "open"
    assert result["reason"] == "A reported CG station did not pass its verification run"
    if compute:
        # The 104 mm balance station is a grid station that already verified.
        assert layers[-1] == [ROOT_LE + mm / 1000 for mm in (102.2, 105.8)]


def test_station_reuse_counts_match_across_schedules():
    hits = []
    for compute in (ComputeSettings("custom", 1, False), ComputeSettings("custom", 4, False)):
        runtime = EvaluationRuntime(compute)
        with runtime.scope():
            result = cg_interval(_rows, ROOT_LE + .100, ROOT_LE + .108, ROOT_LE, ROOT_LE + .320, domain={},
                                 coarse_checks=lambda stations: map(_rows, stations))
        assert result["status"] == "bounded"
        hits.append(runtime.cache_hits["cg_station"])
    # Reading a station that a shared batch stored is not a reuse. Only later reads count.
    assert hits[0] == hits[1] > 0


_TRAVEL = {side: {"min": -20., "max": 20.} for side in ("elevon_left", "elevon_right")}
_RESOLVED = dict(evidence_resolved=True, status="pass", reason="Verified", margin=1)


class _BandStudy(_Study):
    def trim_at(self, model, phase, speed, mass_kg, cg, mode, *, seed, station):
        # Controlled solver evidence exercises production bands, without depending
        # on a particular physical candidate producing coincident solver predictions.
        from planeopt.mvp_fw_checks import pitch_trim_check, static_margin_check

        x_mm = 1000 * (cg[0] - ROOT_LE)
        track_mid_mm = 110 + round((mass_kg - .9) / .1)
        assert cg[2] == pytest.approx(.010 - .001 * abs(x_mm - track_mid_mm))
        margin = .07 + (116.83 - x_mm) * .003
        pitch = -(20 / 3 - 2) + (x_mm - 105.12) * .2 if phase == "launch" else -1.
        if phase == "launch":
            pitch += (1.1 - mass_kg) * .1
        values = dict(static_margin=margin, deflection_deg=pitch)
        sample = {**values, "ll_full": {"valid": True, "meshes": [values, values]}}
        return sample, {
            "static_margin_window": static_margin_check(
                sample, dict(static_margin_min=.04, static_margin_max=.15, static_margin_band=.03)),
            "pitch_trim_throw": pitch_trim_check(
                sample, dict(pitch_trim_band=2., trim_throw_max=1 / 3), _TRAVEL),
            "helix_angle": _RESOLVED,
        }


@pytest.mark.parametrize(("compute", "authority"), [
    (None, False), (ComputeSettings("custom", 4, False), True), (ComputeSettings("custom", 4, False), False),
])
def test_recommended_cg_uses_production_w2_and_w3_limits_across_mass_levels(compute, authority, monkeypatch):
    study = _BandStudy.__new__(_BandStudy)
    # Under a multi-CPU runtime the stations share pair batches with or without AVL pitch authority.
    study.avl_pitch_authority = authority
    monkeypatch.setattr(mvp_fw_study, "_case_worker_memory", lambda *args: 1)
    study.cg_musts = {"static_margin_window": "MARGIN", "pitch_trim_throw": "TRIM", "helix_angle": "ROLL"}
    atmospheres = {day: object() for day in ("warm", "cold")}
    cases = {name: SimpleNamespace(placements={"battery": (x, 0, 0)})
             for name, x in (("aft", .120), ("fore", .100), ("mid", .110))}
    study.pitch_cases = _pitch_cases(cases)
    assert study.pitch_cases == {"launch": ("fore",), "cruise": ("fore", "mid", "aft"), "fast": ("aft",)}
    wing = SimpleNamespace(xsecs=[SimpleNamespace(xyz_le=(ROOT_LE, 0, 0))],
                           _compute_xyz_te_of_WingXSec=lambda section: (ROOT_LE + .320, 0, 0))

    def mass(case, _, level, __):
        index = _LEVELS.index(level)
        x = cases[case].placements["battery"][0] + .001 * index
        z = .010 if case == "mid" else 0.
        return SimpleNamespace(cg_xyz_m=(ROOT_LE + x, 0, z), mass_kg=.9 + .1 * index)

    study.avl = SimpleNamespace(airplane=SimpleNamespace(wings=[wing]))
    study.setup = SimpleNamespace(
        candidate=SimpleNamespace(bare_airplane=SimpleNamespace(wings=[wing])),
        mass=mass, mass_cases=tuple(cases), inputs=SimpleNamespace(cases=cases),
        design_atmosphere=atmospheres["cold"], quantities={}, avionics_power_w=None, study={},
    )
    study.trim_contexts = {
        (day, phase, case, mode): (SimpleNamespace(atmosphere=atmosphere), phase, 15, 1,
                                   (.110, 0, 0), mode)
        for day, atmosphere in atmospheres.items() for phase, applicable in study.pitch_cases.items()
        for case in applicable for mode in ("off", "on")
    }
    study.stall_levels = {day: {level: {"v_stall_ms": 8} for level in _LEVELS}
                          for day in atmospheres}
    study.launch_speeds = {day: dict.fromkeys(_LEVELS, 10) for day in atmospheres}
    study.rows = {check: [_RESOLVED] for check in (
        "static_margin_window", "pitch_trim_throw", "helix_angle",
    )}

    runtime = EvaluationRuntime(compute) if compute else None
    with runtime.scope() if runtime else nullcontext():
        window = study.recommend_cg()
    assert window["status"] == "bounded"
    assert window["common_pack_domain_mm"] == pytest.approx([102, 120])
    assert (window["min_mm"], window["max_mm"]) == pytest.approx((105.2, 116.8))
    assert window["min_governor"]["must"] == "TRIM"
    assert "high mass" in window["min_governor"]["case"]
    assert window["max_governor"]["must"] == "MARGIN"
    assert window["cruise_trim_deg"] == pytest.approx(-1)
    if runtime:
        shared = {round(dict(labels)["cg_mm"], 6) for (name, labels), counts in runtime.counts.items()
                  if name == "cg_station_pair"}
        isolated = {round(dict(labels)["cg_mm"], 6) for (name, labels), counts in runtime.counts.items()
                    if name == "cg_station"}
        # Coarse layers and the reported stations share pair batches; boundary stations run alone.
        assert len(shared) > 3 and isolated and not shared & isolated
        assert window["verified_station_count"] == len(shared | isolated)
        assert any(name == "case_batch" for name, _ in runtime.counts)
        assert runtime.peak_workers <= runtime.cpu_limit
    study.setup.mass_cases = ("fore", "aft")
    assert study.recommend_cg()["status"] == "open"


def test_finned_study_pitch_roll_and_cg_are_independent_of_reported_ll(monkeypatch):
    from types import SimpleNamespace

    from planeopt import mvp_fw_study
    from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime

    cases = {name: SimpleNamespace(placements={"battery": (x, 0., 0.)})
             for name, x in (("fore", .100), ("aft", .108))}
    quantities = dict(
        static_margin_window=dict(static_margin_min=.04, static_margin_max=.15, static_margin_band=.03),
        pitch_trim_throw=dict(elevon_throw=20., pitch_trim_band=2., trim_throw_max=1 / 3),
        control_mixing_travel={}, helix_angle=dict(wingtip_helix_min=.07),
    )
    controls = {side: SimpleNamespace(positive_direction="trailing_edge_down",
                                      min_deflection_deg=-20., max_deflection_deg=20.)
                for side in ("elevon_left", "elevon_right")}
    wing = SimpleNamespace(xsecs=[SimpleNamespace(xyz_le=(ROOT_LE, 0, 0))], symmetric=True,
                           _compute_xyz_te_of_WingXSec=lambda section: (ROOT_LE + .320, 0, 0))
    design = SimpleNamespace(temperature_k=273., rho=1.29)
    warm = SimpleNamespace(temperature_k=293., rho=1.20)
    power = [True]
    missing_avl = [False]
    diagnostic = ["agreement"]
    fast_pitch = [-5.]
    calls = []

    class TrimModel:
        def __init__(self, avl, airplane, atmosphere, installation, *, drag_airplane):
            self.airplane = airplane
            self.atmosphere = atmosphere

        def trim(self, speed, mass, cg, thrust):
            if missing_avl[0] and self.atmosphere is design and speed == 18.:
                raise ValueError("AVL case missing")
            x_mm = 1000 * (cg[0] - ROOT_LE)
            pitch = -1. if speed < 18. else fast_pitch[0]
            margin = .07 + (106.8 - x_mm) * .005
            return dict(deflection_deg=pitch, static_margin=margin, speed_ms=speed, cg_xyz_m=cg,
                        aircraft_cl=.4)

        def coefficients(self, speed, cg, alpha, pitch, *, roll, helix, cl):
            return dict(Cl=.01 * roll - helix, Cl_roll=.01)

    def ll_comparison(airplane, atmosphere, installation, sample, *, same_geometry, travel, ruled, meshes):
        assert ruled is same_geometry
        strips, = meshes
        calls.append((same_geometry, strips))
        if diagnostic[0] == "failure":
            raise FloatingPointError("Nonfinite LL strip result")
        offset = 0. if diagnostic[0] == "agreement" else 1.
        return dict(valid=True, geometry="full" if same_geometry else "bare", meshes=[dict(
            strips_per_interval=strips, valid=True, deflection_deg=sample["deflection_deg"] + 10 * offset,
            static_margin=sample["static_margin"] + offset,
        )])

    def stall(study, day, atmosphere, masses):
        evidence = dict(v_stall_ms=7., critical_station="fixture", cl_at_first_section_stall=.9)
        study.stalls[day] = evidence
        study.stall_levels[day] = dict.fromkeys(mvp_fw_study._LEVELS, evidence)
        study.launch_speeds[day] = dict.fromkeys(mvp_fw_study._LEVELS, 8.4)

    def mass(case, *_):
        x = ROOT_LE + cases[case].placements["battery"][0]
        return SimpleNamespace(mass_kg=1., cg_xyz_m=(x, 0., 0.))

    monkeypatch.setattr(mvp_fw_study, "FlyingWingAVL",
                        lambda *args: SimpleNamespace(airplane=SimpleNamespace(wings=[wing])))
    monkeypatch.setattr(mvp_fw_study, "AVLTrimModel", TrimModel)
    monkeypatch.setattr(mvp_fw_study, "ll_comparison", ll_comparison)
    monkeypatch.setattr(mvp_fw_study, "_cruise_power", lambda *args: {**args[2], "power": {}})
    monkeypatch.setattr(mvp_fw_study.ThrustInstallation, "from_motors", lambda motors: object())
    monkeypatch.setattr(mvp_fw_study._Study, "stall", stall)
    monkeypatch.setattr(mvp_fw_study._Study, "_precompute_stall", lambda *args: None)
    monkeypatch.setattr(mvp_fw_study._Study, "tip_reynolds", lambda *args: None)
    monkeypatch.setattr(mvp_fw_study._Study, "cruise", lambda *args: None)
    setup = mvp_fw_study.HandLaunchSetup(
        candidate=SimpleNamespace(
            bare_airplane=SimpleNamespace(wings=[wing]), fw_geometry=SimpleNamespace(fin_rows=(object(),)),
            manifest={"elevons": dict.fromkeys(controls, {"travel_deg": {"min": -20., "max": 20.}})},
        ),
        inputs=SimpleNamespace(cases=cases, control_travel=controls),
        mass=mass, mass_cases=tuple(cases), power=lambda _: object() if power[0] else None,
        power_ranges={}, power_gap="Installed power evidence missing", motors=(object(),), quantities=quantities,
        design_atmosphere=design, warm_atmosphere=warm, study=dict(cruise_speed_ms=12., fast_speed_ms=18.),
        launch_to_stall=1.2, avionics_power_w=SimpleNamespace(expected=0.),
    )
    baseline = mvp_fw_study.run_hand_launch(setup)
    assert baseline.checks["control_mixing_travel"]["full_roll_deg"] == 13.
    assert baseline.checks["control_mixing_travel"]["governing_deflection_deg"] == -20.
    assert baseline.checks["helix_angle"]["full_roll_deg"] == 13.
    # The fixture deliberately places fast pitch outside W3's robust band.
    assert baseline.recommended_cg["status"] == "open"
    assert "No verified passing stations" in baseline.recommended_cg["reason"]
    assert all("W4" not in row["reason"] for row in baseline.checks["helix_angle"]["cases"])

    # A fast trim near or beyond the stops holds W5 back at launch. The launch rows name that case.
    for pitch, command, status in ((-14., "caps the full-roll command at 4.00°", "fail"),
                                   (-18., "leaves no full-roll command", "fail"),
                                   (-23., "leaves no full-roll command", "fail")):
        fast_pitch[0] = pitch
        limited = mvp_fw_study.run_hand_launch(setup).checks["helix_angle"]
        assert limited["status"] == status and len(limited["cases"]) == 4
        for row in limited["cases"]:
            assert row["full_roll_limited_by"] == "warm aft fast power off"
            assert row["reason"].endswith(f". W4 {command} because of warm aft fast power off, "
                                          f"which trims at {pitch:+.2f}° with a ±2° band")
    fast_pitch[0] = -5.

    # A wider W3 requirement isolates the passing connected interval and W2's aft limit.
    quantities["pitch_trim_throw"]["trim_throw_max"] = .4
    calls.clear()
    baseline = mvp_fw_study.run_hand_launch(setup)
    # Each full mesh and the bare wing are solved once per nominal case. No interior CG LL solves.
    assert Counter(calls) == {(True, 8): 16, (True, 16): 16, (False, 8): 16}
    window = baseline.recommended_cg
    assert window["status"] == "bounded"
    assert window["min_mm"] == 100.
    assert window["max_mm"] == pytest.approx(106.7, abs=.1)
    assert window["station_mm"] == pytest.approx((window["max_mm"] + window["min_mm"]) / 2)
    assert window["cruise_trim_deg"] == -1.
    assert window["verified_station_count"] > 3

    runtime = EvaluationRuntime(ComputeSettings("custom", 1))
    with runtime.scope():
        deferred = mvp_fw_study.run_hand_launch(setup)
    assert deferred.flights == baseline.flights
    assert deferred.checks == baseline.checks
    assert deferred.recommended_cg == baseline.recommended_cg
    assert _stage_calls(runtime, "cg_launch_roll") == 4 * window["verified_station_count"]

    def ll(result):
        return result.flights["warm"]["cases"]["fore launch"]["off"]["ll_full"]

    for sensitivity in ("disagreement", "failure"):
        diagnostic[0] = sensitivity
        alternative = mvp_fw_study.run_hand_launch(setup)
        assert alternative.checks == baseline.checks
        assert alternative.recommended_cg == window
        assert ll(alternative) != ll(baseline)
    assert [m["strips_per_interval"] for m in ll(alternative)["meshes"]] == [8, 16]
    assert "Nonfinite" in ll(alternative)["meshes"][1]["reason"]

    for evidence in (power, missing_avl):
        evidence[0] = not evidence[0]
        incomplete = mvp_fw_study.run_hand_launch(setup)
        assert incomplete.checks["control_mixing_travel"]["status"] == "open"
        assert incomplete.checks["helix_angle"]["status"] == "open"
        assert incomplete.recommended_cg["status"] == "open"
        evidence[0] = not evidence[0]
