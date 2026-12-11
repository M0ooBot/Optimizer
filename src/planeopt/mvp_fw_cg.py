"""Resolve an installed flying-wing CG interval from the W2, W3 and W5 case matrix."""

from math import ceil, floor, isfinite, ulp

from .mvp_runtime import active_runtime, map_cases, stage


CG_MUSTS = {"static_margin_window": "W2", "pitch_trim_throw": "W3", "helix_angle": "W5"}
_STATION_SPACING_M = .0005
_BOUNDARY_TOLERANCE_M = .00005
_REPORT_PRECISION_MM = .1


def cg_interval(station_checks, pack_low, pack_high, root_le, root_te, *, domain, must_ids=CG_MUSTS,
                worker_memory_bytes=256 * 1024**2, coarse_checks=None):
    """Find a connected set of passing samples within the pack and root-chord limits."""
    low, high = max(pack_low, root_le), min(pack_high, root_te)
    scan = dict(pack_cg_domain=domain, root_chord_domain_mm=[0., 1000 * (root_te - root_le)],
                common_pack_domain_mm=[1000 * (x - root_le) for x in (pack_low, pack_high)],
                scan_spacing_mm=1000 * _STATION_SPACING_M,
                boundary_tolerance_mm=1000 * _BOUNDARY_TOLERANCE_M)

    def open_result(reason):
        return dict(status="open", reason=reason, min_mm=None, max_mm=None, width_mm=None,
                    station_mm=None, cruise_trim_deg=None, **scan)

    if not all(map(isfinite, (pack_low, pack_high, root_le, root_te))) or root_te <= root_le:
        return open_result("The installed pack travel or root chord is unresolved")
    if high <= low:
        return open_result("No installed CG interval covers all mass levels within the root chord")
    evaluations = {}
    # Stations a batch stored before anyone read them. Their first read is not a reuse.
    unread = set()

    def validate(checks, cruise):
        rows = {(check, row["case"]): row
                for check in CG_MUSTS for row in checks[check].get("cases", ())}
        if {check for check, _ in rows} != CG_MUSTS.keys():
            reason = next((checks[key]["reason"] for key in CG_MUSTS
                           if not checks[key].get("cases")), "Incomplete station case matrix")
            raise ValueError(reason)
        for row in rows.values():
            if (not row.get("evidence_resolved") or row["margin"] is None
                    or not isfinite(row["margin"])):
                raise ValueError(row["reason"])
        return rows, cruise

    def solve(station):
        with stage("cg_station", cg_mm=1000 * (station - root_le)):
            try:
                return validate(*station_checks(station))
            except ValueError as error:
                return error

    def store(station, result):
        if isinstance(result, ValueError):
            raise result
        rows, _ = result
        if evaluations and rows.keys() != next(iter(evaluations.values()))[0].keys():
            raise ValueError("The station case matrix changed within the installed CG range")
        evaluations[station] = result

    def evaluate(station):
        if station not in evaluations:
            store(station, solve(station))
        elif station in unread:
            unread.discard(station)
        elif runtime := active_runtime():
            runtime.hit("cg_station")
        return evaluations[station]

    def blockers(station):
        return [(key, row) for key, row in evaluate(station)[0].items() if row["status"] != "pass"]

    def pending(candidates):
        return list(dict.fromkeys(station for station in candidates if station not in evaluations))

    def shares_batch(candidates):
        return (coarse_checks is not None and len(pending(candidates)) > 1
                and (runtime := active_runtime()) is not None and runtime.cpu_limit > 1)

    def shared_batch(candidates):
        """Solve the pending candidates in one pair batch and yield each candidate once it is stored.

        Stations are assembled in order as the caller advances, so a caller that
        stops at a blocked station leaves the later stations unassembled.
        """
        assembled = coarse_checks(pending(candidates))
        for station in candidates:
            if station not in evaluations:
                store(station, validate(*next(assembled)))
                unread.add(station)
            yield station

    def evaluate_coarse_stations(indices):
        if not (runtime := active_runtime()) or runtime.cpu_limit == 1:
            return {index: not blockers(stations[index]) for index in indices}
        candidates = [stations[index] for index in indices]
        if shares_batch(candidates):
            for _ in shared_batch(candidates):
                pass
        else:
            stations_to_solve = pending(candidates)
            results = map_cases(solve, stations_to_solve, worker_memory_bytes=worker_memory_bytes)
            for station, result in zip(stations_to_solve, results, strict=True):
                store(station, result)
                unread.add(station)
        return {index: not blockers(stations[index]) for index in indices}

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
        return passing, dict(kind="aerodynamic", limit=must_ids[check], must=must_ids[check],
                             case=case, reason=row["reason"],
                             adjacent_blocked_station_mm=1000 * (blocked - root_le))

    def physical_limit(endpoint, root_edge, pack_edge, edge_name):
        limits = []
        if abs(endpoint - root_edge) <= 1e-12:
            limits.append(edge_name)
        if abs(endpoint - pack_edge) <= 1e-12:
            limits.append("Workbook pack travel across all mass levels")
        limit = " and ".join(limits)
        return dict(kind="physical", limit=limit, must=None, case=None,
                    reason=f"{limit} limits the search domain")

    try:
        count = 2 * ceil((high - low) / (2 * _STATION_SPACING_M))
        stations = [low + (high - low) * i / count for i in range(count)] + [high]
        sampled = evaluate_coarse_stations((0, count, count // 2))
        spans = [(0, count // 2), (count // 2, count)]
        # Halve the unsampled gaps first. A coarse discontinuity or evidence gap
        # settles an open result without finishing the expensive fine scan.
        while True:
            passing = sorted(i for i, passed in sampled.items() if passed)
            if passing and any(not passed and passing[0] < i < passing[-1]
                               for i, passed in sampled.items()):
                return open_result("The passing CG stations form disconnected intervals")
            if not spans:
                break
            subdivisions = []
            midpoints = []
            for left, right in spans:
                if right - left > 1:
                    mid = (left + right) // 2
                    midpoints.append(mid)
                    subdivisions.extend(((left, mid), (mid, right)))
            sampled.update(evaluate_coarse_stations(midpoints))
            spans = subdivisions
        if not passing:
            return open_result("No verified passing stations within the installed root-chord domain")
        first, last = passing[0], passing[-1]
        min_x, min_governor = (boundary(stations[first], stations[first - 1]) if first else
                               (low, physical_limit(low, root_le, pack_low, "Root leading edge")))
        max_x, max_governor = (boundary(stations[last], stations[last + 1]) if last < count else
                               (high, physical_limit(high, root_te, pack_high, "Root trailing edge")))
        # Round toward the safe interval before re-running the reported stations.
        forward = (min_x - root_le) * 1000 / _REPORT_PRECISION_MM
        aft = (max_x - root_le) * 1000 / _REPORT_PRECISION_MM
        min_mm = round(ceil(forward - ulp(forward)) * _REPORT_PRECISION_MM, 1)
        max_mm = round(floor(aft + ulp(aft)) * _REPORT_PRECISION_MM, 1)
        if min_mm >= max_mm:
            return open_result("The verified interval is narrower than the reporting precision")
        station_mm = (min_mm + max_mm) / 2
        reported = [root_le + mm / 1000 for mm in (min_mm, max_mm, station_mm)]
        # The reported stations are independent once the grid has a connected
        # range, so their pairs can share one batch. Checking stays in order.
        for station in shared_batch(reported) if shares_batch(reported) else reported:
            if blockers(station):
                return open_result("A reported CG station did not pass its verification run")
        _, cruise = evaluate(root_le + station_mm / 1000)
        expected = cruise.get("design_day_power_on_expected")
        if expected is None or not isfinite(expected):
            return open_result("Expected design-day powered cruise trim is unresolved at the balance station")
    except ValueError as error:
        return open_result(f"CG interval evidence is unresolved. {error}")

    return dict(status="bounded", reason=f"{', '.join(must_ids.values())} pass at the sampled installed CG stations",
                min_mm=min_mm, max_mm=max_mm, width_mm=round(max_mm - min_mm, 1), station_mm=station_mm,
                min_governor=min_governor, max_governor=max_governor,
                cruise_trim_deg=expected, cruise_trim_cases_deg=cruise,
                sampling_limit="Intervals narrower than the scan spacing may be missed",
                coordinate="mm aft of root leading edge", verified_station_count=len(evaluations), **scan)
