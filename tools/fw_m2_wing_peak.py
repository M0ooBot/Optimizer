"""Run or replay the frozen M2 native fixed-polar wing lift peak control."""

import argparse
from copy import deepcopy
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
from types import SimpleNamespace

from planeopt.fw_successor_vsm_events import qualify_events

ROOT = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m2"
PROTOCOL = ROOT / "wing-peak-protocol.json"
EVIDENCE = ROOT / "wing-peak-reference.json.gz"


def variants(samples):
    """Withdraw one prerequisite at a time from the archived native track."""
    peak_id = qualify_events(samples)["wing"].get("peak_sample")
    if peak_id is None:
        return {}
    index = next(i for i, row in enumerate(samples) if row["id"] == peak_id)
    missing = deepcopy(samples)
    missing[index + 1]["operating_supported"] = False
    incompatible = deepcopy(samples)
    incompatible[index + 1]["continuation_parent"] = None
    return {
        "endpoint": qualify_events(samples[:index + 1])["wing"],
        "missing_flank": qualify_events(missing)["wing"],
        "incompatible_continuation": qualify_events(incompatible)["wing"],
    }


def run(upstream, protocol, *, reverse_mesh=False):
    import numpy as np

    from planeopt.fw_successor_vsm import _NativeSweep, _solver_identity, _track
    from planeopt.fw_successor_vsm_polar import HALF_PANELS

    raw = (upstream / protocol["polar_path"]).read_bytes()
    if sha256(raw).hexdigest() != protocol["polar_sha256"]:
        raise ValueError("Unexpected verification polar digest")
    identity = _solver_identity()
    if identity["upstream_commit"] != protocol["upstream_commit"]:
        raise ValueError("Unexpected VSM commit")
    polar = np.loadtxt(io.BytesIO(raw), delimiter=",")
    bounds = polar[[0, -1], 0].tolist()

    def fixed_table(station, reynolds, alpha):
        _, _, alpha = np.broadcast_arrays(station, reynolds, alpha)
        angle = np.rad2deg(alpha)
        columns = [np.interp(angle, polar[:, 0], values) for values in polar[:, 1:].T]
        # The fourth column is a source-domain indicator. End values outside the
        # source table allow numerical evaluation and cannot qualify a sample.
        return np.stack([*columns, (angle >= bounds[0]) & (angle <= bounds[1])], axis=-1)

    runs = []
    for ar in protocol["aspect_ratios"]:
        chord = protocol["chord_m"]
        span = ar * chord
        y = np.linspace(span / 2, -span / 2, 2 * HALF_PANELS + 1)
        if reverse_mesh:
            y = y[::-1]
        zeros = np.zeros_like(y)
        rho = protocol["density_kg_m3"]
        speed = protocol["speed_ms"]
        wing = SimpleNamespace(leading=np.column_stack([zeros, y, zeros]),
                               trailing=np.column_stack([zeros + chord, y, zeros]),
                               reference=protocol["reference_xyz_m"], origin_y=0.,
                               area=span * chord, chord=chord, rho=rho, speed=speed,
                               mu=protocol["dynamic_viscosity_pa_s"], q=.5 * rho * speed**2,
                               weight=protocol["reference_weight_n"])
        samples = _track(_NativeSweep(wing, fixed_table, None), protocol["angles_deg"], history=f"ar{ar}")
        for row in samples:
            work = row.get("native_work", {})
            lo, hi = work.get("min_trial_alpha_deg"), work.get("max_trial_alpha_deg")
            supported = (lo is not None and hi is not None and bounds[0] <= lo <= hi <= bounds[1]
                         and all(bounds[0] <= strip["alpha_section_deg"] <= bounds[1] for strip in row["strips"]))
            row["source_angle_supported"] = supported
            if not supported:
                row["operating_supported"] = False
                if row.get("numerical_status") == "converged":
                    row["failure_reason"] = "fixed_polar_source_angle_gap"
        runs.append(dict(aspect_ratio=ar, area_m2=wing.area, samples=samples,
                         events=qualify_events(samples), withdrawals=variants(samples)))
    return dict(protocol=protocol, solver=identity, polar=polar.tolist(), polar_angle_bounds_deg=bounds,
                lifting_line_calls=0, runs=runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path)
    parser.add_argument("--evidence", type=Path, default=EVIDENCE)
    parser.add_argument("--reverse-mesh", action="store_true", help="Reproduce the initial mesh-order attempt")
    args = parser.parse_args()
    if args.reverse_mesh and (not args.upstream or args.evidence == EVIDENCE):
        parser.error("--reverse-mesh requires --upstream and a separate --evidence path")
    if args.upstream:
        result = run(args.upstream, json.loads(PROTOCOL.read_text()), reverse_mesh=args.reverse_mesh)
        data = json.dumps(result, sort_keys=True, allow_nan=False).encode()
        args.evidence.write_bytes(gzip.compress(data, mtime=0))
    else:
        result = json.loads(gzip.decompress(args.evidence.read_bytes()))
        if result["protocol"] != json.loads(PROTOCOL.read_text()):
            raise ValueError("Archived protocol differs from the frozen protocol")
        for track in result["runs"]:
            samples = track["samples"]
            if qualify_events(samples) != track["events"] or variants(samples) != track["withdrawals"]:
                raise ValueError(f"Event replay differs for aspect ratio {track['aspect_ratio']}")
    for track in result["runs"]:
        print(track["aspect_ratio"], track["events"]["wing"], track["withdrawals"])


if __name__ == "__main__":
    main()
