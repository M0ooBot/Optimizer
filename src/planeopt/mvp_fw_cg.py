"""Resolve an installed flying-wing CG interval from the W2, W3 and W5 case matrix."""

from math import ceil, floor, isfinite, ulp


CG_MUSTS = {"static_margin_window": "W2", "pitch_trim_throw": "W3", "helix_angle": "W5"}
_STATION_SPACING_M = .0005
_BOUNDARY_TOLERANCE_M = .00005
_REPORT_PRECISION_MM = .1


def cg_interval(station_checks, low, high, root_le, *, domain):
    """Find a contiguous, model-agreed passing interval at the declared scan resolution."""
    def open_result(reason):
        return dict(status="open", reason=reason, min_mm=None, max_mm=None, width_mm=None,
                    station_mm=None, cruise_trim_deg=None, pack_cg_domain=domain,
                    scan_spacing_mm=1000 * _STATION_SPACING_M)

    if not all(map(isfinite, (low, high, root_le))) or high <= low:
        return open_result("No common installed CG interval covers all mass levels")
    evaluations = {}

    def evaluate(station):
        if station not in evaluations:
            checks, cruise = station_checks(station)
            rows = {(check, row["case"]): row
                    for check in CG_MUSTS for row in checks[check].get("cases", ())}
            if {check for check, _ in rows} != CG_MUSTS.keys():
                reason = next((checks[key]["reason"] for key in CG_MUSTS
                               if not checks[key].get("cases")), "Incomplete station case matrix")
                raise ValueError(reason)
            if evaluations and rows.keys() != next(iter(evaluations.values()))[0].keys():
                raise ValueError("The station case matrix changed within the installed CG range")
            for row in rows.values():
                if (not row.get("evidence_resolved") or row["margin"] is None
                        or not isfinite(row["margin"])):
                    raise ValueError(row["reason"])
            evaluations[station] = rows, cruise
        return evaluations[station]

    def blockers(station):
        return [(key, row) for key, row in evaluate(station)[0].items() if row["status"] != "pass"]

    def boundary(passing, blocked):
        while abs(blocked - passing) > _BOUNDARY_TOLERANCE_M:
            middle = (passing + blocked) / 2
            if blockers(middle):
                blocked = middle
            else:
                passing = middle
        inside = evaluate(passing)[0]

        def crossing(candidate):
            key, outside = candidate
            in_margin = inside[key]["margin"]
            out_margin = outside["margin"]
            return in_margin / (in_margin - out_margin)

        (check, case), row = min(blockers(blocked), key=crossing)
        return passing, dict(must=CG_MUSTS[check], case=case, reason=row["reason"],
                             adjacent_blocked_station_mm=1000 * (blocked - root_le))

    physical = dict(must=None, case=None, reason="Workbook pack travel across all mass levels")
    try:
        count = 2 * ceil((high - low) / (2 * _STATION_SPACING_M))
        stations = [low + (high - low) * i / count for i in range(count)] + [high]
        # Start with both ends and the centre so incomplete evidence stops an expensive scan.
        for station in (low, high, stations[count // 2]):
            evaluate(station)
        passing = [i for i, station in enumerate(stations) if not blockers(station)]
        if not passing:
            return open_result("No verified passing stations within the installed pack travel")
        first, last = passing[0], passing[-1]
        if len(passing) != last - first + 1:
            return open_result("The passing CG stations form disconnected intervals")
        min_x, min_governor = boundary(stations[first], stations[first - 1]) if first else (low, physical)
        max_x, max_governor = boundary(stations[last], stations[last + 1]) if last < count else (high, physical)
        # Round toward the safe interval before re-running the reported stations.
        forward = (min_x - root_le) * 1000 / _REPORT_PRECISION_MM
        aft = (max_x - root_le) * 1000 / _REPORT_PRECISION_MM
        min_mm = round(ceil(forward - ulp(forward)) * _REPORT_PRECISION_MM, 1)
        max_mm = round(floor(aft + ulp(aft)) * _REPORT_PRECISION_MM, 1)
        if min_mm >= max_mm:
            return open_result("The verified interval is narrower than the reporting precision")
        station_mm = (min_mm + max_mm) / 2
        for mm in (min_mm, max_mm, station_mm):
            if blockers(root_le + mm / 1000):
                return open_result("A reported CG station did not pass its verification run")
        _, cruise = evaluate(root_le + station_mm / 1000)
        expected = cruise.get("design_day_power_on_expected")
        if expected is None or not isfinite(expected):
            return open_result("Expected design-day powered cruise trim is unresolved at the balance station")
    except ValueError as error:
        return open_result(f"CG interval evidence is unresolved. {error}")

    return dict(status="bounded", reason="W2, W3 and W5 pass across the sampled installed CG interval",
                min_mm=min_mm, max_mm=max_mm, width_mm=round(max_mm - min_mm, 1), station_mm=station_mm,
                min_governor=min_governor, max_governor=max_governor,
                cruise_trim_deg=expected, cruise_trim_cases_deg=cruise,
                pack_cg_domain=domain, scan_spacing_mm=1000 * _STATION_SPACING_M,
                coordinate="mm aft of root leading edge", verified_station_count=len(evaluations))
