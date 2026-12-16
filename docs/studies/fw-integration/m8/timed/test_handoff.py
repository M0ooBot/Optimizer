"""Positive portable handoff replay and in-memory counterfactuals."""

from copy import deepcopy
from gzip import compress, decompress

import pytest

import handoff


@pytest.fixture(scope="module")
def sealed():
    return (*handoff.load(), handoff.reference_bytes())


def test_portable_inputs_and_attribution_for_all_eight_receipts(sealed):
    replay = handoff.audit(*sealed)
    assert replay["portable_input_files"] == 4
    assert replay["observed_pairs"] == 4
    assert not replay["saved_bodies_present"] and not replay["eligible_timing_claim"]
    attempts = replay["attempts"]
    assert len(attempts) == 8
    assert {row["saved_original_file_count"] for row in attempts.values()} == {2795, 2056}
    assert min(row["staging_share_of_response"] for row in attempts.values()) == pytest.approx(.5523598745)
    assert max(row["staging_share_of_response"] for row in attempts.values()) == pytest.approx(.5738086161)
    assert [row["staging_share_of_observed_difference"] for row in replay["pairs"].values()] == pytest.approx(
        [.5657514194, .5451214628, .5374845217, .5034150379])


def rebound_request(manifest, files, *_):
    name = "d/request.json.gz"
    request = decompress(files[name]).replace(b'"cpu_limit": 8', b'"cpu_limit": 7')
    assert request != decompress(files[name])
    files[name] = compress(request, mtime=0)
    sha = handoff.candidate.digest
    manifest["files"][name] = dict(bytes=len(request), gzip_bytes=len(files[name]),
                                  sha256=sha(request), gzip_sha256=sha(files[name]))


def wrong_published_scheduler(manifest, files, *_):
    manifest["attempts"][0]["saved_scheduler_sha256"] = manifest["attempts"][2]["saved_scheduler_sha256"]


def wrong_audit_anchor(manifest, *_):
    manifest["capture_index_sha256"] = "a" * 64


def reuse_returned_result(manifest, files, attribution, report, *_):
    copied = report["attempts"][0]["artifact_sha256"]["result"]
    manifest["attempts"][1]["returned_result_sha256"] = copied
    attribution["attempts"][1]["artifacts"]["result"]["sha256"] = copied
    report["attempts"][1]["artifact_sha256"]["result"] = copied


def move_client_commit(manifest, files, attribution, *_):
    row = attribution["attempts"][0]["timeline"]
    row["client_commit_event_receipt_s"] += 1.
    row["client_commit_to_structured_response_s"] -= 1.


def move_staging_outside_server_envelope(manifest, files, attribution, *_):
    attribution["attempts"][0]["saved"][handoff.STAGING] += 3.
    attribution["pairs"][0]["r_minus_d_server_evidence_staging_s"] -= 3.


def move_reap_interval(manifest, files, attribution, *_):
    attribution["attempts"][0]["timeline"]["client_to_actual_last_process_reap_bound_s"] = [1700., 1701.]


def swap_pair_order(manifest, files, attribution, *_):
    attribution["pairs"][0]["order"].reverse()


@pytest.mark.parametrize(("mutate", "message"), [
    (rebound_request, "does not equal the pinned M7 bytes"),
    (wrong_published_scheduler, "manifest attempt hashes differ"),
    (wrong_audit_anchor, "sealed campaign manifest linkage differs"),
    (reuse_returned_result, "captures lack distinct exact identities"),
    (move_client_commit, "client commit clock differs"),
    (move_staging_outside_server_envelope, "staging or commit chronology differs"),
    (move_reap_interval, "last-reap lower bound differs"),
    (swap_pair_order, "paired receipt binding differs"),
])
def test_reject_disposable_artifact_and_clock_changes(sealed, mutate, message):
    *evidence, reference = sealed
    changed = deepcopy(evidence)
    mutate(*changed)
    with pytest.raises(ValueError, match=message):
        handoff.audit(*changed, reference)
