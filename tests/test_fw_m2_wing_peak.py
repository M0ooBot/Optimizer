import gzip
from hashlib import sha256
import json

from planeopt.fw_successor_vsm_events import WING_FLANK_CL, qualify_events
from tools.fw_m2_wing_peak import EVIDENCE, PROTOCOL, ROOT, variants


def test_frozen_native_fixed_polar_wing_peak():
    compressed = EVIDENCE.read_bytes()
    assert sha256(compressed).hexdigest() == "b9498d427686430c5017d69abcf8127153242b32f8c68e5aefbbf196a460bb8f"
    evidence = json.loads(gzip.decompress(compressed))
    protocol = json.loads(PROTOCOL.read_text())
    assert evidence["protocol"] == protocol
    assert evidence["solver"]["upstream_commit"] == protocol["upstream_commit"]
    assert evidence["lifting_line_calls"] == 0
    assert [track["aspect_ratio"] for track in evidence["runs"]] == protocol["aspect_ratios"]
    for track in evidence["runs"]:
        samples = track["samples"]
        assert [row["alpha_deg"] for row in samples] == protocol["angles_deg"]
        assert qualify_events(samples) == track["events"]
    ar12, ar24, positive = evidence["runs"]
    assert all(track["events"]["wing"]["status"] == "unresolved" for track in (ar12, ar24))
    bracket = positive["events"]["wing"]
    assert bracket["status"] == "bracketed"
    assert bracket["angle_bracket_deg"] == [17., 19.]
    assert bracket["peak_sample"] == "ar36:5"
    lo, peak, hi = positive["samples"][4:7]
    assert peak["cl"] - max(lo["cl"], hi["cl"]) > WING_FLANK_CL
    lower, upper = evidence["polar_angle_bounds_deg"]
    for row in (lo, peak, hi):
        assert row["gamma_converged"] and row["numerical_status"] == "converged"
        assert row["re_relative_error"] < .002
        assert max(map(abs, row["force_residual_n"])) < .001
        assert max(map(abs, row["moment_residual_nm"])) < .001
        assert row["coverage"]["supported_panels"] == row["coverage"]["panels"] == 64
        assert row["operating_supported"] and row["source_angle_supported"]
        assert lower <= row["native_work"]["min_trial_alpha_deg"] <= row["native_work"]["max_trial_alpha_deg"] <= upper
        assert all(lower <= strip["alpha_section_deg"] <= upper for strip in row["strips"])
    withdrawals = variants(positive["samples"])
    assert positive["withdrawals"] == withdrawals
    assert all(event["status"] == "unresolved" for event in withdrawals.values())
    assert withdrawals["endpoint"]["reason"] == "sweep_endpoint"
    assert withdrawals["missing_flank"]["flank_reasons"] == [None, "unsupported_state"]
    assert withdrawals["incompatible_continuation"]["flank_reasons"] == [None, "incompatible_continuation"]


def test_initial_native_mesh_order_attempt_is_retained():
    compressed = (ROOT / "wing-peak-mesh-order-attempt.json.gz").read_bytes()
    assert sha256(compressed).hexdigest() == "7b757d4f207efe0d4983bc0f1e2549509727692aa1c26e1d1d3620931c63a4c7"
    evidence = json.loads(gzip.decompress(compressed))
    for track in evidence["runs"]:
        assert qualify_events(track["samples"]) == track["events"]
        assert track["events"]["wing"]["status"] == "unresolved"
        assert all(not row["source_angle_supported"] for row in track["samples"])
