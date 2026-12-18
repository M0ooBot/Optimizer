"""Versioned evidence for the experimental FW request, with solver-free readers."""

from datetime import datetime, timezone
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from time import perf_counter
import zlib


SCHEMA = "fw-successor-evidence-v1"
KIND = "fw_successor"
STRIP_CURVE = "native-strips"
M2_CURVES = ("avl-strip-moments", "profile-strips", "vsm-lift-curve", "vsm-strips")
PAGE_ROWS = 64
MAX_PAGE_BYTES = 4 * 1024 * 1024
MAX_RAW_READ = 64 * 1024

_STRIP_UNITS = dict(
    strip_id="index", surface="name", leading_edge_xyz_m="m", edge_start_xyz_m="m",
    edge_end_xyz_m="m", area_m2="m^2", chord_m="m", span_width_m="m",
    cl_local="1", cl_normal="1", cd_local="1", force_body_n="N", force_wind_n="N",
)


class EvidenceError(ValueError):
    """Evidence metadata or data is invalid or unavailable."""


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")


def _load_json(data):
    def reject(value):
        raise EvidenceError(f"Non-finite value in evidence: {value}")

    return json.loads(data, parse_constant=reject)


def _run_dir(design, run_id):
    if (not isinstance(run_id, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", run_id)):
        raise EvidenceError("Invalid successor run ID")
    design = Path(design).resolve()
    runs = design / "runs"
    route = runs / run_id
    if runs.resolve() != runs or route.resolve() != route:
        raise EvidenceError("Run directory must be within its design and may not be a symlink")
    return design, runs, route


def _put_blob(stage, data):
    digest = sha256(data).hexdigest()
    path = stage / "objects" / digest
    if not path.exists():
        path.write_bytes(data)
    return dict(sha256=digest, stored_bytes=len(data))


def _put_curve(stage, case, loads, strips, *, curve_id=STRIP_CURVE, columns=None):
    native = columns is None
    columns = _STRIP_UNITS if native else columns
    if not isinstance(strips, list) or not strips:
        raise EvidenceError("Expected a nonempty native strip array")
    pages = []
    for first in range(0, len(strips), PAGE_ROWS):
        rows = strips[first:first + PAGE_ROWS]
        if any(not isinstance(row, dict) or not row.keys() <= columns.keys()
               or (native and row.keys() != columns.keys()) for row in rows):
            raise EvidenceError("Invalid native strip fields")
        data = _json_bytes(rows)
        if len(data) > MAX_PAGE_BYTES:
            raise EvidenceError("Native strip page exceeds the maximum size")
        pages.append(dict(first_row=first, rows=len(rows), **_put_blob(stage, gzip.compress(data, mtime=0))))
    return dict(
        curve_id=curve_id, case_id=case, rows=len(strips), page_rows=PAGE_ROWS,
        format="json+gzip", columns=columns, axes=loads.get("axes"),
        method=loads.get("method"), support=loads.get("support"),
        precision="full parsed native output" if native else "full adapter output",
        pages=pages,
    )


def _m2_references(stage, record, cases):
    from .fw_successor_m2 import VSM_CASE

    cruise = next(case for case in cases if case["case_id"] != VSM_CASE)
    low_speed = _find(cases, "case_id", VSM_CASE)
    capture = record["evidence_capture"]

    def index(case, method, curve_id, rows, axes=None):
        if not capture or not rows:
            return
        suffix_units = (
            ("_deg", "deg"), ("_ms", "m/s"), ("_m2_s", "m^2/s"), ("_m2", "m^2"),
            ("_m", "m"), ("_nm", "N m"), ("_n", "N"), ("_seconds", "s"), ("_pa", "Pa"),
        )
        fields = dict.fromkeys(field for row in rows for field in row)
        columns = {field: next((unit for suffix, unit in suffix_units if field.endswith(suffix)), None)
                   for field in fields}
        case.setdefault("curves", []).append(_put_curve(
            stage, case["case_id"], dict(method=method, axes=axes), rows, curve_id=curve_id, columns=columns,
        ))

    references = {name: dict(row) for name, row in record["references"].items()}
    avl, profile, vsm = (references[method] for method in ("avl", "profile", "vsm"))
    if moment := avl.get("moment"):
        avl["moment"] = dict(moment)
        index(cruise, "AVL", "avl-strip-moments", avl["moment"].pop("strips"), avl.get("axes"))
    index(cruise, "NeuralFoil", "profile-strips", profile.pop("strips", []))
    if samples := vsm.pop("samples", []):
        lift = [{key: value for key, value in sample.items() if key != "strips"} for sample in samples]
        strips = [dict(strip, sample_id=sample["id"]) for sample in samples for strip in sample.get("strips", [])]
        condition = vsm["condition"]
        index(low_speed, "VSM", "vsm-lift-curve", lift, condition.get("axes"))
        index(low_speed, "VSM", "vsm-strips", strips, condition.get("axes"))
    return references


def save_successor_run(design, record, *, inputs, artifacts, check, run_id, commit=None):
    """Stage records and inputs privately, then publish after the caller's final check."""
    started = perf_counter()
    design, runs, target = _run_dir(design, run_id)
    if target.exists():
        raise FileExistsError(f"Successor run already exists: {run_id}")
    if record.get("kind") != KIND or record.get("run_id") != run_id:
        raise EvidenceError("Invalid successor record identity")
    identities = [row["case_id"] for row in record["cases"]]
    if any(not isinstance(case_id, str) or not case_id for case_id in identities):
        raise EvidenceError("Successor case identifiers must be nonempty strings")
    if len(set(identities)) != len(identities):
        raise EvidenceError("Duplicate successor case identifiers")

    runs.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".fw-stage-", dir=runs) as private:
        stage = Path(private) / "run"
        (stage / "objects").mkdir(parents=True)
        if inputs is not None:
            shutil.copytree(inputs, stage / "inputs")
        cases = []
        for original in record["cases"]:
            case = dict(original)
            loads = case.get("loads")
            if loads is not None:
                summary = dict(loads)
                strips = summary.pop("strips", None)
                if strips is not None and record.get("evidence_capture", True):
                    case["curves"] = [_put_curve(stage, case["case_id"], summary, strips)]
                case["loads"] = summary
            cases.append(case)

        # M1 has one native attempt. Identify the case even when the request also has omissions.
        raw = []
        if artifacts:
            completed = [case for case in cases if case.get("loads") is not None]
            if len(completed) != 1:
                raise EvidenceError("Native artifacts require exactly one observed case")
            case_id = completed[0]["case_id"]
            for name, data in sorted(artifacts.items()):
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name) or not isinstance(data, bytes):
                    raise EvidenceError("Invalid native artifact name or content")
                raw.append(dict(artifact_id=name, case_id=case_id, **_put_blob(stage, data)))

        result = {
            **record,
            **({"references": _m2_references(stage, record, cases)} if "references" in record else {}),
            "schema": SCHEMA,
            "design_owner": design.name,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "cases": cases,
            "raw_artifacts": raw,
            "timing": {**record.get("timing", {}), "evidence_staging_s": perf_counter() - started},
        }
        result.pop("result_path", None)
        (stage / "result.json").write_bytes(_json_bytes(result))
        if target.exists():
            raise FileExistsError(f"Successor run already exists: {run_id}")
        check()
        if commit is None:
            stage.rename(target)
        else:
            commit(lambda: stage.rename(target))
    return {**result, "result_path": str(target / "result.json")}


def read_successor_run(design, run_id):
    """Read the compact evidence index without opening its numerical artifacts."""
    design, _, route = _run_dir(design, run_id)
    path = route / "result.json"
    if path.resolve() != path:
        raise EvidenceError("Symlinked successor index")
    result = _load_json(path.read_bytes())
    if (not isinstance(result, dict) or result.get("schema") != SCHEMA or result.get("kind") != KIND
            or result.get("run_id") != run_id or result.get("design_owner") != design.name):
        raise EvidenceError("Unsupported successor schema or mismatched record owner")
    return {**result, "result_path": str(path)}


def _find(rows, key, value):
    matches = [row for row in rows if row.get(key) == value]
    if len(matches) != 1:
        raise EvidenceError(f"Unknown or ambiguous {key}: {value}")
    return matches[0]


def _object_path(result, descriptor):
    digest = descriptor.get("sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise EvidenceError("Invalid artifact hash")
    path = Path(result["result_path"]).parent / "objects" / digest
    if path.resolve() != path:
        raise EvidenceError("Symlinked successor artifact")
    size = descriptor.get("stored_bytes")
    if type(size) is not int or size < 0:
        raise EvidenceError("Invalid artifact size")
    return digest, size, path


def read_successor_curve(design, run_id, case_id, curve_id=STRIP_CURVE, *, page=0, fields=None):
    """Verify and return one independently compressed page, using zero solver calls."""
    return _read_curve_page(read_successor_run(design, run_id), case_id, curve_id, page=page, fields=fields)


def _read_curve_page(result, case_id, curve_id, *, page, fields=None):
    case = _find(result["cases"], "case_id", case_id)
    curve = _find(case.get("curves", []), "curve_id", curve_id)
    pages = curve["pages"]
    if type(page) is not int or not 0 <= page < len(pages):
        raise EvidenceError("Invalid curve page")
    if curve["case_id"] != case_id or curve["format"] != "json+gzip" or curve["page_rows"] != PAGE_ROWS:
        raise EvidenceError("Curve identity or format mismatch")
    if fields is not None:
        if isinstance(fields, str):
            raise EvidenceError("Curve fields must be a sequence of field names")
        fields = tuple(fields)
        if any(field not in curve["columns"] for field in fields):
            raise EvidenceError("Unknown curve field")
    descriptor = pages[page]
    first = page * PAGE_ROWS
    count = min(curve["rows"] - first, PAGE_ROWS)
    if descriptor["first_row"] != first or descriptor["rows"] != count or count <= 0:
        raise EvidenceError("Invalid curve page range")
    digest, size, path = _object_path(result, descriptor)
    if size > MAX_PAGE_BYTES + 8192:
        raise EvidenceError("Compressed curve page exceeds the maximum size")
    try:
        with path.open("rb") as stream:
            data = stream.read(size + 1)
        if len(data) != size or sha256(data).hexdigest() != digest:
            raise EvidenceError("Curve page integrity check failed")
        with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
            decoded = stream.read(MAX_PAGE_BYTES + 1)
        if len(decoded) > MAX_PAGE_BYTES:
            raise EvidenceError("Decoded curve page exceeds the maximum size")
        rows = _load_json(decoded)
        if (not isinstance(rows, list) or len(rows) != count
                or any(not isinstance(row, dict) or not row.keys() <= curve["columns"].keys()
                       or (curve_id == STRIP_CURVE and row.keys() != curve["columns"].keys()) for row in rows)):
            raise EvidenceError("Invalid curve page rows or columns")
    except (OSError, EOFError, UnicodeError, json.JSONDecodeError, zlib.error) as error:
        raise EvidenceError(f"Curve page unavailable for {case_id}: {error}") from error
    if fields is not None:
        rows = [{field: row[field] for field in fields if field in row} for row in rows]
    return dict(
        run_id=result["run_id"], case_id=case_id, curve_id=curve_id, total_rows=curve["rows"], first_row=first,
        page=page, next_page=page + 1 if page + 1 < len(pages) else None, rows=rows,
        columns={field: unit for field, unit in curve["columns"].items() if fields is None or field in fields},
        axes=curve["axes"], method=curve["method"], support=curve["support"], precision=curve["precision"],
    )


def read_successor_raw(design, run_id, case_id, artifact_id, *, offset=0, length=MAX_RAW_READ):
    """Read a bounded excerpt and verify the complete raw artifact by streaming its hash."""
    return _read_raw_excerpt(read_successor_run(design, run_id), case_id, artifact_id, offset=offset, length=length)


def _read_raw_excerpt(result, case_id, artifact_id, *, offset, length):
    if type(offset) is not int or offset < 0 or type(length) is not int or not 1 <= length <= MAX_RAW_READ:
        raise EvidenceError("Invalid raw artifact range")
    _find(result["cases"], "case_id", case_id)
    entries = [row for row in result["raw_artifacts"] if row["case_id"] == case_id]
    descriptor = _find(entries, "artifact_id", artifact_id)
    digest, size, path = _object_path(result, descriptor)
    if offset > size:
        raise EvidenceError("Invalid raw artifact offset")
    computed = sha256()
    excerpt = bytearray()
    seen = 0
    try:
        with path.open("rb") as stream:
            while chunk := stream.read(MAX_RAW_READ):
                computed.update(chunk)
                left, right = max(0, offset - seen), min(len(chunk), offset + length - seen)
                if left < right:
                    excerpt.extend(chunk[left:right])
                seen += len(chunk)
                if seen > size:
                    raise EvidenceError("Raw artifact exceeds its declared size")
    except OSError as error:
        raise EvidenceError(f"Raw artifact unavailable for {case_id}: {error}") from error
    if seen != size or computed.hexdigest() != digest:
        raise EvidenceError("Raw artifact integrity check failed")
    return {**descriptor, "offset": offset, "next_offset": offset + length if offset + length < size else None,
            "data": bytes(excerpt)}
