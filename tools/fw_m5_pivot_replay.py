"""Offline physical parity checks for the native pivot study."""

import argparse
from hashlib import file_digest
import gzip
import json
import re
import tarfile
from math import cos, radians, sin
from pathlib import Path

import numpy as np

from planeopt.fw_successor_avl import transfer_body_moment
from planeopt.fw_successor_native import _body_strips, _native_boundaries, _native_strips, _numbers

from tools.fw_m5_avl_pivots import FIXTURES, ORDERS, OUTPUTS, TRANSITION

Q_PA = .5 * 1.1828451563007547 * 12 ** 2
LIMITS = dict(state=.0001, force_n=.001, moment_nm=.0001,
              trefftz_n=.00001, derivative=.0001, strip_load_coefficient=.0001, pressure=.0001)


def labeled_numbers(raw):
    return {label.strip(): _numbers(values, len(values.split())) for line in raw.splitlines()
            if "|" in line and (label := line.split("|", 1)[1]).strip()
            and (values := line.split("|", 1)[0]).strip().split()[0][0] in "+-.0123456789"}


def state(folder):
    raw = {name: (folder / name).read_text() for name in OUTPUTS}
    totals = labeled_numbers(raw["totals.txt"])
    stability = labeled_numbers(raw["stability.txt"])
    if any(stability.get(key) != value for key, value in totals.items()):
        raise ValueError("AVL stability totals disagree with the captured totals")
    area, chord, span = totals["Sref, Cref, Bref"]
    alpha, p, _ = totals["Alpha, pb/2V, p'b/2V"]
    beta, q = totals["Beta, qc/2V"]
    mach, r, _ = totals["Mach, rb/2V, r'b/2V"]
    controls = raw["totals.txt"].split("CONTROL\n", 1)[1].split("DESIGN", 1)[0].splitlines()
    if controls[0].strip() != "2" or [line.split()[1] for line in controls[1:]] != ["pitch", "roll"]:
        raise ValueError("Unexpected AVL control binding")
    pitch, roll = (float(line.split()[0]) for line in controls[1:])
    cx, cl, _ = totals["CXtot, Cltot, Cl'tot"]
    cy, cm = totals["CYtot, Cmtot"]
    cz, cn, _ = totals["CZtot, Cntot, Cn'tot"]
    force = Q_PA * area * np.array([cx, cy, cz])
    moment = Q_PA * area * np.array([span * cl, chord * cm, span * cn])
    wind_force = Q_PA * area * np.array([-totals["CDtot"][0], cy, -totals["CLtot"][0]])
    trefftz = Q_PA * area * totals["Trefftz Plane: CLff, CDff, CYff, e"][1]
    derivatives = {key: value for key, value in stability.items() if key not in totals and not key.startswith("#")}
    sections = _native_strips(raw["strips.txt"])
    body = _body_strips(raw["body.txt"])
    boundaries = _native_boundaries(raw["cpoml.dat"])
    if (totals["# surfaces"], totals["# strips"], totals["# vortices"]) != ([2.], [380.], [4560.]):
        raise ValueError("Unexpected B19 native mesh")
    geometry, strips, strip_moments = [], [], []
    strip_sum = np.zeros(3)
    reference = np.asarray(totals["Xref, Yref, Zref"])
    for (name, nc, rows), (cp_name, cp_nc, vertices) in zip(sections, boundaries, strict=True):
        if (name, nc, len(rows) + 1) != (cp_name, cp_nc, len(vertices)) or nc != 12:
            raise ValueError("STRP and CPOML topology disagree")
        strip_centres = np.asarray(rows)[:, 1:4]
        if not np.allclose(strip_centres, (vertices[:-1] + vertices[1:]) / 2, atol=.00002, rtol=0):
            vertices = vertices[::-1]
            if not np.allclose(strip_centres, (vertices[:-1] + vertices[1:]) / 2, atol=.00002, rtol=0):
                raise ValueError("STRP and CPOML strip positions disagree")
        for row in rows:
            identifier = int(row[0])
            fsb = body.pop(identifier)
            quarter_chord = np.array([row[1] + row[4] / 4, row[2], row[3]])
            if not np.allclose(fsb[1:6], [*quarter_chord, *row[4:6]], atol=.00002, rtol=0):
                raise ValueError(f"STRP and FSB geometry disagree at strip {identifier}")
            strip_force = Q_PA * row[5] * np.array(fsb[8:11])
            lever = (quarter_chord - reference) * [-1, 1, -1]
            strip_moments.append(Q_PA * row[5] * row[4] * np.array(fsb[11:14]) + np.cross(lever, strip_force))
            strip_sum += strip_force
            geometry.append(row[:6])
            strips.append([*row[6:14], *fsb[8:]])
    if body or [row[0] for row in geometry] != list(range(1, 381)):
        raise ValueError("Incomplete native strip coverage")
    a = radians(alpha)
    axes = np.array([[cos(a), 0., sin(a)], [0., 1., 0.], [-sin(a), 0., cos(a)]])
    # M2 raw closure assumes zero sideslip, and the archived commands all hold beta at zero.
    if beta != 0 or max(abs(axes @ force - wind_force)) > .00005 * Q_PA * area:
        raise ValueError("Body and wind forces did not close")
    if max(abs(strip_sum - force)) > .00005 * Q_PA * area:
        raise ValueError("Strip force integration did not close")
    cp = np.asarray([_numbers(line, 8) for line in raw["cpoml.dat"].splitlines()
                     if len(line.split()) == 8 and line.split()[0][0] in "+-.0123456789"])
    return dict(state=np.asarray([alpha, beta, p, q, r, mach, pitch, roll]), force_n=force,
                wind_force_n=wind_force, moment_nm=moment, integrated_strip_moment_nm=np.sum(strip_moments, axis=0),
                trefftz_n=trefftz, derivatives=derivatives, geometry=geometry, reference=reference,
                strip_load_coefficient=np.asarray(strips), pressure=cp, pitch_residual_nm=float(moment[1]),
                lift_coefficient=totals["CLtot"][0])


def max_difference(left, right):
    return float(np.max(np.abs(np.asarray(left) - np.asarray(right))))


def compare(expected, actual, case):
    reference, candidate = state(expected), state(actual)
    if reference["geometry"] != candidate["geometry"] or not np.array_equal(reference["reference"], candidate["reference"]):
        raise ValueError("Native strip or CG identity changed")
    maxima = {name: max_difference(reference[name], candidate[name])
              for name in ("state", "force_n", "moment_nm", "trefftz_n", "strip_load_coefficient", "pressure")}
    derivatives = reference["derivatives"]
    if derivatives.keys() != candidate["derivatives"].keys():
        raise ValueError("AVL stability derivative inventory changed")
    delta = {key: max_difference(row, candidate["derivatives"][key]) for key, row in derivatives.items()}
    worst = max(delta, key=delta.get)
    maxima["derivative"] = delta[worst]
    # Capture the integrated strip pitch delta independently of the totals reference.
    strip_delta = list(candidate["integrated_strip_moment_nm"] - reference["integrated_strip_moment_nm"])
    breaches = [name for name, value in maxima.items() if value > LIMITS[name]]
    if any(abs(value) > LIMITS["moment_nm"] for value in strip_delta):
        breaches.append("integrated_strip_moment_nm")
    control_breaches = []
    if case == "trim-repeat":
        if abs(candidate["lift_coefficient"] - .413829350451) > LIMITS["state"]:
            control_breaches.append("trim_lift_target")
        if abs(candidate["pitch_residual_nm"]) > .0003:
            control_breaches.append("trim_pitch_target")
    if case.startswith("roll-"):
        sign = 1 if case == "roll-positive" else -1
        if candidate["state"][-1] != sign * 4 or candidate["state"][-2] != -2:
            control_breaches.append("signed_roll_command")
    breaches.extend(control_breaches)
    changed = [name for name in OUTPUTS if (expected / name).read_bytes() != (actual / name).read_bytes()]
    return dict(passed=not breaches, breached=breaches, maxima=maxima, changed_files=changed,
                integrated_strip_moment_delta_nm=strip_delta, worst_derivative=worst,
                condition=candidate["state"].tolist(), candidate_lift_coefficient=candidate["lift_coefficient"],
                candidate_pitch_residual_nm=candidate["pitch_residual_nm"])


def process_counts(folder, run):
    stdout, stderr, time = ((folder / name).read_text() for name in ("stdout.txt", "stderr.txt", "time.txt"))
    patterns = {
        "peak_rss_kib": r"Maximum resident set size \(kbytes\): (\d+)",
        "user_s": r"User time \(seconds\): ([0-9.]+)",
        "system_s": r"System time \(seconds\): ([0-9.]+)",
        "elapsed": r"Elapsed \(wall clock\) time \(h:mm:ss or m:ss\): ([0-9:.]+)",
    }
    timing = {name: (match[1] if (match := re.search(pattern, time)) else None)
              for name, pattern in patterns.items()}
    return dict(process_starts=1, retries=0, requested_states=len(run["requested_states"]), cpoml_captures=len(run["states"]),
                aic_factorization_messages=stdout.count("Factoring normalwash AIC matrix"),
                cdcl_warnings=stdout.count("* CDCL: input CL data out of order"),
                floating_point_notes=stderr.splitlines(), time=timing)


def reference_transfer(root):
    base, shifted = (root / f"fresh-stock-{kind}-fixed-trim/01-fixed-trim" for kind in ("base", "shifted"))
    if not base.is_dir() or not shifted.is_dir():
        return None
    left, right = state(base), state(shifted)
    if np.any(left["state"][2:5]) or np.any(right["state"][2:5]):
        return dict(passed=False, reason="Fixed-command reference transfer requires zero angular rates")
    force_delta = max_difference(left["force_n"], right["force_n"])
    total = transfer_body_moment(left["moment_nm"], left["force_n"], left["reference"], right["reference"])
    strip = transfer_body_moment(left["integrated_strip_moment_nm"], left["force_n"],
                                 left["reference"], right["reference"])
    total_delta = max_difference(total, right["moment_nm"])
    strip_delta = max_difference(strip, right["integrated_strip_moment_nm"])
    return dict(reference_delta_m=list(right["reference"] - left["reference"]),
                force_delta_n=force_delta, moment_transfer_error_nm=total_delta,
                integrated_strip_moment_transfer_error_nm=strip_delta,
                passed=force_delta <= LIMITS["force_n"] and total_delta <= LIMITS["moment_nm"]
                and strip_delta <= LIMITS["moment_nm"])

def replay(root):
    observations = {}
    paths = [*root.glob("*/run.json"), *root.glob("pitch-rate-control/*/run.json"),
             *root.glob("mixed-rate-excluded/*/run.json")]
    for path in sorted(paths):
        run = json.loads(path.read_text())
        states = []
        for point in run["states"]:
            case = point["case"]
            kind = point.get("kind", run["kind"])
            golden = f"fresh-stock-{kind}-{case}/01-{case}"
            expected = path.parent.parent / golden
            if not expected.is_dir():
                expected = root / golden
            actual = path.parent / point["dir"]
            try:
                comparison = compare(expected, actual, case)
                control = comparison["condition"]
                group = path.parent.parent.name
                if group not in {"mixed-rate-excluded", "pitch-rate-control"}:
                    requested_p = (0.07 if case == "roll-positive" else -0.07) if (
                        kind == "shifted" and case.startswith("roll-")) else 0.
                    if max_difference(control[2:5], [requested_p, 0., 0.]) > LIMITS["state"]:
                        raise ValueError("Captured body rates differ from the declared operating point")
                states.append(dict(case=case, kind=kind, **comparison))
            except (ValueError, OSError) as error:
                states.append(dict(case=case, kind=kind, passed=False, error=str(error)))
        name = path.parent.relative_to(root).as_posix()
        requested = [point if isinstance(point, list) else [run["kind"], point]
                     for point in run["requested_states"]]
        observations[name] = dict(exit=run["exit"], requested=requested,
                                  comparisons=states, counts=process_counts(path.parent, run))
    transfer = reference_transfer(root)
    return dict(limits=LIMITS, observations=observations, zero_rate_transfer=transfer,
                qualified=qualify(observations, transfer))


def qualify(observations, transfer):
    paired = [("fresh", f"{kind}-{case}", [(kind, case)]) for kind in ("base", "shifted")
              for case in (*FIXTURES, "fixed-trim")]
    paired += [("reused", f"{kind}-{order}", [(kind, case) for case in sequence])
               for kind in ("base", "shifted") for order, sequence in ORDERS.items()]
    pairs = [(f"{mode}-stock-{case}", f"{mode}-private-{case}", sequence, mode == "fresh")
             for mode, case, sequence in paired] + [("transition-stock", "transition-private", TRANSITION, False)]
    failures = []
    for stock, private, sequence, fresh in pairs:
        control, candidate = (observations.get(name, {}) for name in (stock, private))
        expected = [list(point) for point in sequence]
        if any(row.get("exit") != 0 or row.get("requested") != expected
               or [[point["kind"], point["case"]] for point in row["comparisons"]] != expected
               for row in (control, candidate)):
            failures.append(f"Missing, failed or out-of-order run: {stock} and {private}")
            continue
        if not all(row["passed"] and not row["changed_files"] for row in candidate["comparisons"]):
            failures.append(f"Private build deviated from fresh stock: {private}")
        if (control["counts"]["cdcl_warnings"] != candidate["counts"]["cdcl_warnings"]
                or control["counts"]["floating_point_notes"] != candidate["counts"]["floating_point_notes"]):
            failures.append(f"Native warnings changed: {private}")
        if not all(row["passed"] for row in control["comparisons"][:1]):
            failures.append(f"Stock first observation was not comparable: {stock}")
        elif not fresh and all(row["passed"] for row in control["comparisons"][1:]):
            failures.append(f"Stock reuse positive control failed to reproduce divergence: {stock}")
    if transfer is None or not transfer["passed"]:
        failures.append("Zero-rate reference transfer did not meet force and moment limits")
    return dict(passed=not failures, failures=failures)

def inventory(root):
    files = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            continue
        if (path.is_file() and path.name not in {"manifest.json", "parity.json"}
                and path.relative_to(root).as_posix() not in {"build/aoml.f", "build/aoml.o", "build/avl"}):
            with path.open("rb") as stream:
                files.append(dict(path=path.relative_to(root).as_posix(),
                                  sha256=file_digest(stream, "sha256").hexdigest(), bytes=path.stat().st_size))
    return files


def pack(root, archive):
    with archive.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w") as tar:
            hashes = {record["path"]: record["sha256"] for record in inventory(root)}
            first = {}
            for name in sorted([*hashes, "manifest.json", "parity.json"]):
                path = root / name
                info = tar.gettarinfo(str(path), arcname=name)
                info.uid = info.gid = info.mtime = 0
                info.uname = info.gname = ""
                info.mode = 0o644
                identity = hashes.get(name)
                if identity in first:
                    info.type = tarfile.LNKTYPE
                    info.size = 0
                    info.linkname = first[identity]
                    tar.addfile(info)
                else:
                    if identity is not None:
                        first[identity] = name
                    with path.open("rb") as stream:
                        tar.addfile(info, stream)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--pack", type=Path)
    args = parser.parse_args()
    for name, function in (("parity.json", replay), ("manifest.json", inventory)):
        path = args.root / name
        actual = function(args.root)
        encoded = json.dumps(actual, indent=2, sort_keys=True, allow_nan=False) + "\n"
        if args.verify:
            if encoded != path.read_text():
                raise ValueError(f"Captured {name} differs from replay")
        else:
            path.write_text(encoded)
    if args.pack is not None:
        pack(args.root, args.pack)


if __name__ == "__main__":
    main()
