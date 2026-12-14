"""Deterministic common-span and direction reductions shared by the verifier."""

from bisect import bisect_right
from csv import DictWriter
from gzip import open as gzip_open
import json
from math import fsum, isfinite
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs/studies/fw-study-1b"
RULES_PATH = DOCS / "compare/comparison-rules.json"
RULES = json.loads(RULES_PATH.read_text(encoding="utf-8"))
FROZEN = ROOT / "docs/studies/fw3-issue-28/baseline/manifest.json"
VARIANTS = tuple(RULES["variants"])
METHODS = tuple(RULES["methods"])
SPEEDS = tuple(RULES["speed_schedule_ms"])
BANDS = RULES["comparison_bands"]
LOWER = {key: value for key, value in RULES["demands"].items() if value is not None}
GRAVITY = 9.80665


def finite(value):
    """Return a finite real value, or None for missing and nonfinite data."""
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None


def field(record, *keys, default=None):
    for key in keys:
        if key in record and record[key] is not None and record[key] != "":
            return record[key]
    return default


def truth(value):
    return value is True or str(value).strip().lower() in {"true", "1", "within", "passes", "supported", "ok"}


def rows_from_jsonl(path):
    opener = gzip_open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if {"case", "strips"} - row.keys():
                    raise ValueError("Expected case and strips")
            except (AttributeError, ValueError) as error:
                raise ValueError(f"{path}:{line_number}: {error}") from error
            yield row["case"], row["strips"]


def write_csv(path, rows, fields=()):
    rows = list(rows)
    columns = list(dict.fromkeys([*fields, *(name for row in rows for name in row)]))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = DictWriter(stream, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def station_rules():
    block = json.loads(FROZEN.read_text(encoding="utf-8"))["geometry"]
    semispan = block["bare_semispan_m"]
    control = block["elevons_cad_mm"]["elevon_right"]["guide_interval_mm"]
    return semispan, tuple(d / 1000 for d in control)


def folded_edges(semispan, elevon):
    """Make regular physical bins and conserve exact regional split points."""
    n = RULES["folded_regular_bins"]
    edges = [semispan * i / n for i in range(n + 1)]
    for boundary in [*(semispan * k for k in RULES["extra_semispan_edges"]), *elevon]:
        if not 0 < boundary < semispan:
            raise ValueError("A regional boundary lies outside the full halfspan")
        existing = next((i for i, x in enumerate(edges) if abs(x - boundary) < 1e-12), None)
        if existing is None:
            edges.append(boundary)
        else:
            edges[existing] = boundary
    return sorted(edges)


def strip_rows(strips):
    """Accept row strips and alternate upstream column-array strips."""
    if isinstance(strips, dict):
        columns = {k: v for k, v in strips.items() if isinstance(v, (tuple, list))}
        if not columns:
            return []
        if len({len(v) for v in columns.values()}) > 1:
            raise ValueError("Strip column arrays have different row counts")
        return [dict(zip(columns, values, strict=True)) for values in zip(*columns.values(), strict=True)]
    return strips or []


def strip_values(row):
    edges = [finite(field(row, "y_lo_m", "edge_lo", "left_m")),
             finite(field(row, "y_hi_m", "edge_hi", "right_m"))]
    if None in edges or edges[0] == edges[1]:
        return None
    low, high = sorted(edges)
    lift = finite(field(row, "lift_n", "lift_N", "force_lift_n"))
    station = finite(field(row, "y_m", "y"))
    return low, high, lift, (low + high) / 2 if station is None else station


def reserve_value(row):
    """Preserve the native demand/response ratio only with a bounded compatible peak."""
    if not truth(field(row, "peak_supported", "section_peak_supported", default=False)):
        return None
    if field(row, "operating_polar_supported", "operating_point_supported", default=True) is False:
        return None
    local = finite(field(row, "cl_local", "cl_section", "cl_demand"))
    peak = finite(field(row, "cl_peak", "model_cl_max", "peak_cl"))
    peak_confidence = finite(field(row, "peak_confidence"))
    operating_confidence = finite(field(row, "operating_confidence", "polar_confidence"))
    if local is None or peak is None or peak <= 0 or any(
        value is not None and value < .5 for value in (peak_confidence, operating_confidence)
    ):
        return None
    if not field(row, "cl_convention", "coefficient_basis"):
        return None
    return local / peak


def distribute(edges, a, b, density, slots):
    """Deposit a constant wind-axis force density over a positive-span interval."""
    i = max(0, bisect_right(edges, a) - 1)
    while i < len(slots) and edges[i] < b:
        overlap = max(0., min(b, edges[i + 1]) - max(a, edges[i]))
        slots[i].append(overlap*density)
        i += 1


def folded_loads(strips, edges, lift_n, elevon):
    """Return common bins and keep native maxima and regional eligibility separate."""
    semispan = edges[-1]
    mid = fsum(elevon) / 2
    bins = [[] for _ in edges[:-1]]
    intervals = {"whole": [], "outer": [], "elevon": [], "midpoint": []}
    raw, covered, missing_lift = [], 0, 0
    for row in strip_rows(strips):
        values = strip_values(row)
        if values is None:
            missing_lift += 1
            continue
        a, b, lift, y = values
        if lift is None:
            missing_lift += 1
        else:
            raw.append(lift)
            density = lift / (b - a)
            if a < 0:
                distribute(edges, max(0., -b), min(semispan, -a), density, bins)
            if b > 0:
                distribute(edges, max(0., a), min(semispan, b), density, bins)
            covered += 1
        u = reserve_value(row)
        raw_u = finite(field(row, "utilization", "u", "model_utilization", "diagnostic_utilization"))
        event_margin = finite(field(row, "event_margin", "angle_margin_deg", "demand_margin_cl", "cl_margin"))
        behind_peak = (event_margin is not None and event_margin < 0) or truth(
            field(row, "beyond_peak", "past_section_limit", default=False))
        item = (u, raw_u, abs(y), behind_peak)
        span_lo = 0. if a <= 0 <= b else min(abs(a), abs(b))
        span_hi = max(abs(a), abs(b))
        intervals["whole"].append(item)
        if span_hi > .6 * semispan:
            intervals["outer"].append(item)
        if span_hi > elevon[0] and span_lo < elevon[1]:
            intervals["elevon"].append(item)
        if span_lo <= mid <= span_hi:
            intervals["midpoint"].append(item)

    force = [fsum(values) for values in bins]
    strip_lift = fsum(raw)
    folded = fsum(force)
    computed = finite(lift_n)
    conserved = covered > 0 and missing_lift == 0 and computed is not None and (
        abs(folded - strip_lift) <= 1e-9 and abs(folded - computed) <= RULES["numerical_closure_n"])
    summary = dict(strip_rows=covered + missing_lift, strip_lift_n=strip_lift if covered else None,
                   folded_lift_n=folded if covered else None,
                   native_strip_error_n=strip_lift-computed if covered and computed is not None else None,
                   folded_conservation_error_n=folded-strip_lift if covered else None,
                   span_loads_supported=conserved)
    for region, entries in intervals.items():
        valid = [item for item in entries if item[0] is not None]
        diagnostic = [item for item in entries if item[1] is not None]
        summary[f"{region}_strips"] = len(entries)
        summary[f"{region}_eligible_peaks"] = len(valid)
        complete = bool(valid) and len(valid) == len(entries)
        summary[f"{region}_peak_support_complete"] = complete
        # Preserve a known critical strip even if another strip makes the
        # whole region unresolved. Report post-peak C ratios without calling
        # 1-U a recovered reserve.
        if valid:
            highest = max(valid, key=lambda item: item[0])
            summary[f"{region}_supported_max_u"] = highest[0]
            summary[f"{region}_supported_max_y_m"] = highest[2]
            summary[f"{region}_max_u"] = highest[0] if complete else None
            summary[f"{region}_reserve"] = 1. - highest[0] if complete and not any(x[3] for x in entries) else None
        if diagnostic:
            original = max(diagnostic, key=lambda item: item[1])
            summary[f"{region}_native_diagnostic_max_u"] = original[1]
            summary[f"{region}_native_diagnostic_max_y_m"] = original[2]
    if conserved and abs(folded) > 1e-8:
        summary["outer_lift_share"] = fsum(v for a, v in zip(edges[:-1], force, strict=True) if a >= .6*semispan)/folded
        summary["elevon_lift_share"] = fsum(v for a, b, v in zip(edges[:-1], edges[1:], force, strict=True)
                                            if a >= elevon[0] and b <= elevon[1])/folded
    return summary, force if covered else None


def direction(lo, hi, band):
    """Return a strict sign only when the whole uncertainty interval clears the band."""
    if lo is None or hi is None:
        return "unresolved"
    if lo > hi:
        raise ValueError("Difference interval is reversed")
    if lo > band:
        return "increase"
    if hi < -band:
        return "decrease"
    if lo >= -band and hi <= band:
        return "tie"
    return "inconclusive"
