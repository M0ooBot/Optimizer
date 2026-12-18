"""Emit an input-only manifest for proposed, separately authorized CFD work."""
import argparse
import gzip
from hashlib import sha256
import json
from math import cos, radians, sin
from pathlib import Path

from tools.fw_m4_cfd_dynamics import M3

REFERENCE = dict(area_m2=.25576847416923915, chord_m=.291101177674866, span_m=1.294000000134966)
BASELINE_STL_SHA256 = "d77c8a58e9ae1686a2eb9ed9973d4d03a51c2edf69253183f5c9d388c4f31e2a"


def flow_cad(speed, alpha, beta):
    """Relative airflow in CAD axes (left, up, forward). Angles are degrees."""
    alpha, beta = radians(alpha), radians(beta)
    return [speed * sin(beta), speed * cos(beta) * sin(alpha), -speed * cos(beta) * cos(alpha)]


def requests():
    raw = M3.read_bytes()
    rows = json.loads(gzip.decompress(raw))["mission_result"]["records"]
    groups = [
        ("directional-first", "warm-high.cruise.pack_aft.off", [0, -2, 2]),
        ("directional-repeat", "warm-high.cruise.pack_aft.off", [-1, 1]),
        ("directional-second-grid", "warm-high.cruise.pack_aft.off", [0, -2, 2]),
        ("directional-near-limit", "cold-low.cruise.pack_forward.level", [0, -2, 2]),
        ("pitch-power-off", "warm-expected.cruise.pack_forward.off", [0]),
        ("pitch-level-power", "warm-expected.cruise.pack_forward.level", [0]),
    ]
    output = {}
    for group, case, betas in groups:
        row = rows[case]
        state, condition = row["state"], row["condition"]
        x, y, z = condition["cg_xyz_m"]
        atmosphere = condition["atmosphere"]
        alpha, speed = state["alpha_deg"], condition["speed_m_s"]
        if state["aileron_deg"] != 0 or speed != 12:
            raise ValueError(f"Unexpected baseline trim for {case}")
        output[group] = dict(optimizer_case=case, geometry="B19 full-span uncut finned",
                             geometry_status="actual deflected watertight surface required",
                             alpha_deg=alpha, speed_m_s=speed, symmetric_deg=state["elevator_deg"],
                             differential_deg=state["aileron_deg"], reference=REFERENCE,
                             reference_point_cad_m=[-y, z, -x], mass_kg=condition["mass_kg"],
                             density_kg_m3=atmosphere["density_kg_m3"],
                             kinematic_viscosity_m2_s=atmosphere["dynamic_viscosity_pa_s"] /
                             atmosphere["density_kg_m3"],
                             cfd_propulsion="none", optimizer_thrust_n=state["thrust_n"],
                             optimizer_thrust_moment_body_nm=state["thrust_moment_body_nm"],
                             points=[dict(beta_deg=b, flow_cad_m_s=flow_cad(speed, alpha, b)) for b in betas])
    return dict(status="proposal_only", source_result_sha256=sha256(raw).hexdigest(),
                neutral_stl_sha256=BASELINE_STL_SHA256, cases=output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(requests(), indent=2) + "\n")
