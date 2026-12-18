"""Replay a synthetic M6 release handoff without accessing live CFD records."""

import argparse
from datetime import date
from hashlib import sha256
import json
from math import isclose, isfinite, radians
from pathlib import Path
import re


REHEARSAL = (Path(__file__).resolve().parents[1]
             / "docs/studies/fw-integration/m6/cfd/rehearsal")
DISAGREEMENT_PER_RAD = .005
BETA_DEG = (-2.0, 2.0)
FIXED_FIELDS = (
    "revision", "geometry_sha256", "configuration", "mass_kg", "center_of_gravity_m",
    "reference_area_m2", "reference_span_m", "moment_reference_m", "axes",
    "atmosphere", "controls_deg", "trim_basis", "operating_point",
)
SHA256 = re.compile(r"[0-9a-f]{64}")


def _sha(data):
    return sha256(data).hexdigest()


def digest_record(record):
    """Hash a normalized JSON record independently of its file formatting."""
    return _sha(json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii"))


def _number(value):
    return type(value) in (int, float) and isfinite(value)


def _load(folder, name):
    raw = (folder / name).read_bytes()
    record = json.loads(raw)
    if record.get("synthetic") is not True:
        raise ValueError("The rehearsal accepts explicitly synthetic records only.")
    return record, raw


def _condition_gaps(expected, actual):
    return [key for key in FIXED_FIELDS if key not in actual or actual[key] != expected[key]]


def _yaw_evidence(comparison, condition):
    """Normalize both yaw moments at one fixed dimensional reference."""
    condition_sha = digest_record(condition)
    solver = comparison.get("solver", {})
    mesh = comparison.get("mesh_sha256", "")
    if (comparison.get("usable") is not True or not solver.get("build")
            or not isinstance(mesh, str) or not SHA256.fullmatch(mesh)):
        raise ValueError("The completed result lacks usable solver or mesh evidence.")
    samples = comparison.get("samples", [])
    if len(samples) != len(BETA_DEG) or tuple(row.get("beta_deg") for row in samples) != BETA_DEG:
        raise ValueError("The comparison requires one signed sample at each declared angle.")
    if any(row.get("status") != "usable" or row.get("condition_sha256") != condition_sha
           or not _number(row.get("yaw_moment_nm")) or not row.get("run_id") for row in samples):
        raise ValueError("A signed moment sample is unusable or lacks its condition binding.")
    speed = condition["operating_point"]["speed_ms"]
    density = condition["atmosphere"]["density_kg_m3"]
    area, span = condition["reference_area_m2"], condition["reference_span_m"]
    if any(not _number(value) or value <= 0 for value in (speed, density, area, span)):
        raise ValueError("The dimensional moment normalization must be positive and finite.")
    scale = .5 * density * speed**2 * area * span
    normalized = [dict(row, yaw_coefficient=row["yaw_moment_nm"] / scale) for row in samples]
    derivative = (normalized[1]["yaw_coefficient"] - normalized[0]["yaw_coefficient"]
                  ) / radians(BETA_DEG[1] - BETA_DEG[0])
    return dict(condition_sha256=condition_sha, beta_deg=list(BETA_DEG), solver=solver,
                mesh_sha256=mesh, moment_scale_nm=scale, samples=normalized, cn_beta_per_rad=derivative)


def _changed_decision(optimizer, cfd, minimum):
    discrepancy = cfd - optimizer
    changed = (optimizer >= minimum) != (cfd >= minimum)
    above_band = (
        abs(discrepancy) > DISAGREEMENT_PER_RAD
        and not isclose(abs(discrepancy), DISAGREEMENT_PER_RAD, rel_tol=0, abs_tol=1e-12)
    )
    return dict(
        optimizer_cn_beta_per_rad=optimizer, cfd_cn_beta_per_rad=cfd, minimum_per_rad=minimum,
        discrepancy_per_rad=discrepancy, disagreement_band_per_rad=DISAGREEMENT_PER_RAD,
        optimizer_margin_per_rad=optimizer - minimum, cfd_margin_per_rad=cfd - minimum,
        margin_crossed=changed, above_disagreement_band=above_band, review_required=changed or above_band,
    )


def review(folder):
    """Return a dated, repeatable assessment without writing to any input file."""
    release, original_release = _load(folder, "release.json")
    w9, original_w9 = _load(folder, "installation-w9.json")
    packet, original_packet = _load(folder, "evidence.json")
    hashes = {"release.json": _sha(original_release), "installation-w9.json": _sha(original_w9),
              "evidence.json": _sha(original_packet)}
    for key in ("release.json", "installation-w9.json"):
        if packet["source_sha256"].get(key) != hashes[key]:
            raise ValueError(f"Rehearsal input hash mismatch for {key}.")
    if w9["key"] != "W9" or release["installation_reference"]["sha256"] != hashes["installation-w9.json"]:
        raise ValueError("The release must point to the bound W9 record.")
    pending = release["comparison"]
    condition = release["fixed_condition"]
    if (pending["finding_id"], pending["status"]) != ("FW-CFD-02", "pending"):
        raise ValueError("The first release must retain the pending FW-CFD-02 comparison.")
    if not set(FIXED_FIELDS) <= condition.keys():
        raise ValueError("The release is missing a fixed comparison condition.")
    previous = date.fromisoformat(release["released_on"])
    modeled = release["modeled_W6"]
    initial = release["fin_recommendation"]
    advice = initial
    assessments, checkpoints = {}, []
    for step in packet["checkpoints"]:
        reviewed_on = date.fromisoformat(step["reviewed_on"])
        if reviewed_on < previous:
            raise ValueError("Rehearsal checkpoints must be chronological.")
        previous = reviewed_on
        key = step["evidence_id"]
        comparison = packet["evidence"][key]
        if comparison["comparison_id"] != pending["comparison_id"]:
            raise ValueError("Evidence is outside the first release's pending comparison.")
        checkpoint = dict(reviewed_on=step["reviewed_on"], evidence_id=key,
                          evidence_sha256=digest_record(comparison), model_result=modeled)
        status = comparison["status"]
        if status in ("pending", "failed"):
            checkpoint.update(review=status, usable_comparison=False, reason=comparison["reason"])
        elif status == "complete":
            gaps = _condition_gaps(condition, comparison["fixed_condition"])
            if gaps:
                checkpoint.update(review="incompatible", usable_comparison=False, mismatched_conditions=gaps)
            else:
                try:
                    evidence = _yaw_evidence(comparison, condition)
                except ValueError as error:
                    checkpoint.update(review="unusable", usable_comparison=False, reason=str(error))
                else:
                    comparison_hash = digest_record(evidence)
                    checkpoint.update(review="matched", usable_comparison=True, comparison_sha256=comparison_hash)
                    if comparison_hash in assessments:
                        checkpoint["review"] = "already_assessed"
                    else:
                        decision = _changed_decision(
                            modeled["cn_beta_per_rad"], evidence["cn_beta_per_rad"], modeled["minimum_per_rad"],
                        )
                        if decision["review_required"]:
                            advice = dict(
                                recommendation_id=initial["recommendation_id"], status="reopened",
                                direction="withheld",
                                next_check="Investigate the matched yaw discrepancy at both signs and check ±1° "
                                           "and another mesh before proposing a fin-area direction.",
                            )
                        assessments[comparison_hash] = dict(
                            assessed_on=step["reviewed_on"], finding_id=pending["finding_id"],
                            release_id=release["release_id"], comparison_id=pending["comparison_id"],
                            comparison_sha256=comparison_hash, evidence_sha256=checkpoint["evidence_sha256"],
                            decision=decision, comparison=evidence, dynamic_stability="unassessed",
                            affected_recommendation_id=initial["recommendation_id"],
                            fin_recommendation=advice, saved_modeled_W6=modeled,
                        )
        else:
            raise ValueError(f"Unsupported rehearsal evidence status: {status}")
        checkpoint.update(fin_recommendation=advice, installation_w9_sha256=hashes["installation-w9.json"])
        checkpoints.append(checkpoint)
    for name, expected in hashes.items():
        if _sha((folder / name).read_bytes()) != expected:
            raise ValueError(f"Rehearsal input changed during review: {name}")
    return dict(
        schema="m6-cfd-rehearsal-v1", synthetic=True, source_sha256=hashes, initial_release=release,
        initial_installation_W9=w9, checkpoints=checkpoints, dated_assessments=list(assessments.values()),
        final_fin_recommendation=advice, saved_modeled_W6=modeled, dynamic_stability="unassessed",
        installation_w9_sha256=hashes["installation-w9.json"], release_sha256=hashes["release.json"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Check the checked-in follow-up byte for byte")
    args = parser.parse_args()
    encoded = json.dumps(review(REHEARSAL), ensure_ascii=True, indent=2, allow_nan=False) + "\n"
    if args.verify:
        if (REHEARSAL / "follow-up.json").read_bytes() != encoded.encode("ascii"):
            parser.exit(1, "The saved synthetic follow-up differs from replay.\n")
        print("Synthetic CFD handoff matches the saved follow-up.")
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
