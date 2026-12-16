"""Public candidate identity controls on disposable in-memory copies."""

from copy import deepcopy
import base64
import csv
from hashlib import sha256
from io import StringIO
import json

import pytest

import check


@pytest.fixture(scope="module")
def wheel_and_source():
    source = check.tar_files(check._git("archive", check.SOURCE, "src/planeopt", "LICENSE", "pyproject.toml"))
    wheel = check.zip_files(check.blob(check.CANDIDATE, f"{check.BASE}/candidate/{check.WHEEL}"))
    return wheel, source


@pytest.fixture(scope="module")
def public():
    files, manifest = check.load_reduced()
    schemas = {name: check.decode(check.blob(check.SOURCE, f"{check.BASE}/contract/{name}"))
               for name in check.SCHEMAS}
    preview = check.capture(files, "preview03-b19-reduced")
    result = check.decode(files[f"designs/flying-wing-1/runs/{manifest['run_id']}/result.json"])
    return preview, result, schemas


def test_exact_public_candidate(capsys):
    check.main()
    audited = json.loads(capsys.readouterr().out)
    assert audited["wheel"] == {"record_files": 799, "source_files": 794, "model_sha256": check.MODEL_HASH}
    assert {key: row["cases"] for key, row in audited["direct_previews"].items()} == {"b19": 151, "b06": 159, "b06m7": 159}
    assert audited["reduced"]["schema_events"] == 996
    assert audited["reduced"]["support"] == {"direct": 130, "excluded": 16, "unresolved": 5}


@pytest.mark.parametrize(("path", "original", "replacement", "message"), [
    ("planeopt/fw_successor_routine_bindings.py", b' = "static-v1"', b' = "other-v1"', "package source differs from Git"),
    (f"{check.DIST}/METADATA", b"Requires-Dist: aerosandbox>=4.2.10", b"Requires-Dist: numpy==1.0",
     "dependency metadata differs from frozen source"),
])
def test_wheel_rejects_semantic_substitution_even_if_record_is_recomputed(wheel_and_source, path, original, replacement, message):
    wheel, source = wheel_and_source
    modified = wheel | {path: wheel[path].replace(original, replacement)}
    assert modified[path] != wheel[path]
    with pytest.raises(ValueError, match="wheel RECORD differs"):
        check.audit_wheel(modified, source)
    record = f"{check.DIST}/RECORD"
    rows = list(csv.reader(StringIO(wheel[record].decode())))
    for row in rows:
        if row[0] == path:
            encoded = base64.urlsafe_b64encode(sha256(modified[path]).digest()).rstrip(b"=").decode()
            row[1:] = [f"sha256={encoded}", str(len(modified[path]))]
    out = StringIO()
    csv.writer(out).writerows(rows)
    modified[record] = out.getvalue().encode()
    with pytest.raises(ValueError, match=message):
        check.audit_wheel(modified, source)


def test_wheel_rejects_missing_record_entry(wheel_and_source):
    wheel, source = wheel_and_source
    altered = dict(wheel)
    altered.pop("planeopt/fw_successor_routine_bindings.py")
    with pytest.raises(ValueError, match="RECORD inventory"):
        check.audit_wheel(altered, source)


@pytest.mark.parametrize("change", ["misdeclared_revision", "one_fewer_cpu", "launch_rewritten"])
def test_preview_detects_new_plan_or_physical_input(public, change):
    exchange, run, schemas = public
    request, preview, events, receipt = deepcopy(exchange)
    if change == "misdeclared_revision":
        request["arguments"]["candidate_revision"] = "b06"
        message = "stock preview identity"
    elif change == "one_fewer_cpu":
        preview["resources"]["cpu_slots"] = 7
        message = "work envelope"
    else:
        key = "warm-expected.launch.initial.off.roll.minus.low"
        for cases in (preview["cases"], preview["plan_fingerprint_input"]["cases"]):
            row = next(case for case in cases if case["case_id"] == key)
            row["condition"]["pitch_offset_deg"] = 1
        changed_plan = check.digest(check.canonical(preview["plan_fingerprint_input"]))
        preview["plan_fingerprint"] = events[1]["plan_fingerprint"] = changed_plan
        message = "plan fingerprint"
    with pytest.raises(ValueError, match=message):
        check.audit_preview((request, preview, events, receipt), schemas, "b19", check.R, run["mission"])


def test_direct_and_reduced_schemas_reject_crossed_configuration_and_unknown_argument(public):
    exchange, _, schemas = public
    request = exchange[0]
    check.validate(request, schemas, check.R, "request")
    with pytest.raises(ValueError, match="stock-direct-v1 request"):
        check.validate(request, schemas, check.D, "request")
    broken = deepcopy(request)
    broken["arguments"]["measurement_sink"] = "unregistered"
    with pytest.raises(ValueError, match="stock-reduced-v1 request"):
        check.validate(broken, schemas, check.R, "request")


@pytest.mark.parametrize(("field", "message"), [
    ("avl", "nominated stock AVL"), ("flow5", "flow5 diagnostic binding"),
    ("flow5_parent", "climb direct-parent binding"), ("vsm", "overstates support"),
    ("profile", "profile method identity"), ("memory", "resource envelope"),
    ("policy", "outside the stock paired nomination"),
])
def test_reduced_saved_run_detects_binding_changes(public, field, message):
    _, baseline, _ = public
    run = deepcopy(baseline)
    if field == "avl":
        run["bindings"]["solver"]["executable_sha256"] = "a" * 64
        run["solver_deployment"]["avl"]["sha256"] = "a" * 64
    elif field == "flow5":
        run["solver_deployment"]["flow5"]["libraries"]["libXFoil.so.1"]["sha256"] = "b" * 64
    elif field == "flow5_parent":
        run["flow5"]["comparisons"]["climb"]["binding"]["state_id"] += 1
    elif field == "vsm":
        run["vsm"]["counts"]["supported_states"] = 9
    elif field == "profile":
        policy = run["bindings"]["methods"]["profile"]["policy"]
        policy["confidence_floor"] = 0
        policy["sha256"] = check.digest(check.canonical({key: value for key, value in policy.items() if key != "sha256"}))
    elif field == "memory":
        run["work"]["resources"]["peak_sampled_process_tree_rss_bytes"] = 13 * 1024**3
    else:
        run["bindings"]["experiment"]["roll"]["command_band_deg"] = .4
    with pytest.raises(ValueError, match=message):
        check.audit_deployment(run, check.MODEL_HASH)


def test_nominated_configuration_fingerprints_include_scheduler(public):
    _, run, _ = public
    profile = run["bindings"]["methods"]["profile"]
    for arm, pin in check.CONFIGS.items():
        assert check.configuration_digest(arm, profile) == pin
        assert check.configuration_digest(arm, profile, scheduler="promoted-cg-v1") != pin


def test_duplicate_json_keys_rejected():
    with pytest.raises(ValueError, match="duplicate JSON property"):
        check.decode(b'{"case_id": "source", "case_id": "substitute"}')


def test_schema_distinguishes_booleans_from_equivalent_numeric_encodings():
    assert check.schema_matches(1.0, {"const": 1}, {}, "")
    assert not check.schema_matches(True, {"const": 1}, {}, "")
