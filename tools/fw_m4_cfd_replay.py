"""Offline comparisons for the frozen M4 B19 OpenFOAM entry protocol."""
import argparse
import csv
from dataclasses import dataclass, replace
from hashlib import sha256
import io
import json
import os
from math import fsum
from pathlib import Path
from types import SimpleNamespace
import re
import subprocess

REV = "a78b47fbd62a3b83396267892227eb41eb526409"
ISSUE = "docs/studies/fw3-issue-28"
CFD = ("OpenFOAM, 438k", "OpenFOAM, 719k")
EXPECTED = (-473.70781515834216, 473.70781515834216)
PINNED = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m4/cfd/replay-inputs.json"
SECTIONS = "beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267"
BARE_STL = "5c708ce0c06976588a1e35c14e2a199bae3f46468c6ab322f2c6d22652fc37ed"
STOCK_AVL = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
SPEED = 9.649435416203673
DENSITY = 1.1828451563007547
VISCOSITY = 1.5330881413253555e-5


def verified(data, digest, name):
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {name}")
    return data


def validate_cfd(metadata):
    flow = metadata["conditions"]
    if (flow["speed_m_s"], flow["density_kg_m3"], flow["alpha_deg"],
            flow["kinematic_viscosity_m2_s"], flow.get("beta_deg", 0.)) != (
            SPEED, DENSITY, 4., VISCOSITY, 0.):
        raise ValueError("CFD flow does not match the bare B19 point")
    if (metadata["reference"]["section_sha256"] != SECTIONS
            or metadata["input_sha256"]["constant/geometry/wing.stl"] != BARE_STL):
        raise ValueError("CFD geometry does not match bare B19")
    # This archived metadata schema omits beta and controls. Zero sideslip and
    # neutral geometry are stated in the pinned case records and bound by hash.


@dataclass(frozen=True)
class Strip:
    left: float
    right: float
    lift: float


@dataclass(frozen=True)
class Curve:
    case: tuple
    strips: tuple[Strip, ...]
    coverage: tuple[float, float]

    def integrate(self, lo, hi):
        """Return force in N if strips cover the requested interval in mm."""
        if not self.coverage[0] - 1e-7 <= lo < hi <= self.coverage[1] + 1e-7:
            return None
        position = lo
        forces = []
        for strip in self.strips:
            start, stop = max(lo, strip.left), min(hi, strip.right)
            if stop <= start:
                continue
            if abs(start - position) > 1e-7 or strip.right <= strip.left:
                return None
            position = stop
            forces.append(strip.lift * (stop - start) / (strip.right - strip.left))
        return fsum(forces) if abs(position - hi) <= 1e-7 else None

    def summary(self):
        total = self.integrate(*self.coverage)
        if total is None:
            return None
        return dict(total_n=total, inner_n=self.integrate(-50, 50),
                    central_n=self.integrate(-150, 150),
                    inner_pct=None if abs(total) < 1e-8 else 100 * self.integrate(-50, 50) / total,
                    central_pct=None if abs(total) < 1e-8 else 100 * self.integrate(-150, 150) / total)


def compare(curve, references, *, historical_warning=False):
    if any(curve.case != ref.case for ref in references):
        return dict(status="incompatible")
    stats = [curve.summary(), *(ref.summary() for ref in references)]
    if any(stat is None or stat["central_pct"] is None for stat in stats):
        return dict(status="unchecked")
    result = stats[0]
    left = max(item.coverage[0] for item in (curve, *references))
    right = min(item.coverage[1] for item in (curve, *references))
    edges = [left, *range(-450, 451, 25), right]
    pairs = []
    for ref, summary in zip(references, stats[1:], strict=True):
        pairs.append(dict(lift_delta_n=result["total_n"] - summary["total_n"],
                          central_delta_pp=result["central_pct"] - summary["central_pct"],
                          inner_delta_pp=result["inner_pct"] - summary["inner_pct"],
                          common_bin_delta_n=[curve.integrate(a, b) - ref.integrate(a, b)
                                              for a, b in zip(edges, edges[1:])],
                          uncovered_n=[item.summary()["total_n"] - item.integrate(left, right)
                                       for item in (curve, ref)]))
    comparison = dict(status="compared", common_edges_mm=edges, differences=pairs)
    if historical_warning:
        if len(pairs) != 2:
            raise ValueError("Historical warning requires the two archived references")
        comparison["historical_warning"] = all(abs(row["central_delta_pp"]) > 10 for row in pairs)
    return comparison


def load_historical():
    hashes = {}
    expected = json.loads(PINNED.read_bytes())["historical"]

    def read(name):
        data = subprocess.check_output([os.environ.get("FW_CFD_GIT", "git"), "show", f"{REV}:{ISSUE}/{name}"])
        verified(data, expected[name], name)
        hashes[name] = expected[name]
        return data.decode("utf-8-sig")

    def rows(name):
        return list(csv.DictReader(io.StringIO(read(name))))

    manifest = json.loads(read("baseline/manifest.json"))["issue_baseline"]
    scorecard = json.loads(read("baseline/p03-scorecard.json"))
    read("cfd/README.md")
    if (manifest["speed_m_s"] != SPEED or manifest["atmosphere"]["density_kg_m3"] != DENSITY
            or manifest["sideslip_deg"] != 0 or manifest["controls_deg"] != {"elevon": 0.}
            or manifest["propeller_flow"] or 4. not in manifest["angles_deg"]):
        raise ValueError("Historical manifest does not match the bare B19 replay")
    case = ("B19", "bare", 4., SPEED, 0., 0., 0., DENSITY, SECTIONS)
    bins = rows("baseline/b19-4deg-binned.csv")
    historic = {label: curve_from_rows(bins, label, case, EXPECTED)
                for label in ("Replay LL16", "Replay AVL", *CFD)}
    native = {}
    metadata = {}
    for label, stem in zip(CFD, ("b19-coarse-4", "b19-fine-4"), strict=True):
        native[label] = curve_from_rows(rows(f"cfd/{stem}-strips.csv"), "lift_n", case, (-475., 475.))
        metadata[label] = json.loads(read(f"cfd/{stem}.json"))
        validate_cfd(metadata[label])
        read(f"cfd/{stem}-history.csv")
    return historic, native, metadata, scorecard, hashes


def curve_from_rows(rows, column, case, coverage):
    return Curve(case, tuple(Strip(float(row["left_mm"]), float(row["right_mm"]), float(row[column]))
                             for row in rows), coverage)


def controls(curves):
    avl = curves["Replay AVL"]
    references = tuple(curves[label] for label in CFD)
    groups = [tuple(s for s in avl.strips if a <= s.left and s.right <= b)
              for a, b in ((-150, -50), (-50, 0), (0, 50), (50, 150))]
    shift = 0.015
    deltas = {s: shift * direction / len(group)
              for group, direction in zip(groups, (1, -1, -1, 1), strict=True) for s in group}
    perturbed = replace(avl, strips=tuple(replace(s, lift=s.lift + deltas.get(s, 0)) for s in avl.strips))
    return dict(ll16=compare(curves["Replay LL16"], references, historical_warning=True),
                avl=compare(avl, references, historical_warning=True),
                self=compare(avl, (avl,)),
                finned=compare(replace(avl, case=("B19", "finned", *avl.case[2:])), references),
                wrong_speed=compare(replace(avl, case=(*avl.case[:3], 12., *avl.case[4:])), references),
                missing=compare(replace(avl, strips=avl.strips[:18] + avl.strips[19:]), references),
                redistribution_warning=compare(perturbed, references, historical_warning=True),
                redistribution_shape=compare(perturbed, (avl,)))


def recover_avl(record, artifacts):
    from planeopt.fw_successor_native import _loads, _totals

    geometry = record["geometry"]
    bindings = record["bindings"]
    condition = geometry["condition"]
    if (bindings["revision"] != "b19" or bindings["fins"] is not False
            or bindings["input_hashes"]["sections.json"] != SECTIONS
            or bindings["solver"]["executable_sha256"] != STOCK_AVL
            or condition["fins"] is not False or condition["power_mode"] != "off"
            or condition["thrust_n"] != 0. or condition["density_kg_m3"] != DENSITY
            or condition["speed_ms"] != SPEED or record["loads"]["condition"] != (condition | {"basis": "fixed controls and alpha"})):
        raise ValueError("Native AVL condition does not match bare B19")
    commands = artifacts["commands.txt"].decode("ascii")
    for key, expected in (("v", SPEED), ("d", DENSITY), ("b b", 0.)):
        values = re.findall(rf"^{key}\s+([^\s]+)$", commands, re.MULTILINE)
        if len(values) != 1 or float(values[0]) != expected:
            raise ValueError(f"Unexpected native AVL command for {key}")
    state = record["loads"]["state"]
    pressure = DENSITY * SPEED ** 2 / 2
    if abs(state["q_pa"] - pressure) > 1e-12:
        raise ValueError("Native AVL record has an inconsistent dynamic pressure")
    prepared = SimpleNamespace(geometry=geometry, bindings=bindings,
                               avl=SimpleNamespace(xyz_ref=(0., 0., 0.)))
    loads = _loads(prepared, artifacts, pressure, state["weight_n"], state["target_cl"],
                   fixed_state=dict(Alpha=4., pitch=0., roll=0.))
    coeff = _totals(artifacts["totals.txt"].decode("ascii"))
    key = ("B19", "bare", coeff["Alpha"], SPEED, coeff["pitch"], coeff["roll"],
           coeff["Beta"], DENSITY, SECTIONS)
    return key, loads["strips"]


def native_avl(directory, *, historical=False):
    from planeopt.fw_successor_avl import enrich_avl
    from planeopt.fw_successor_native import NativeResult

    arm = "m2" if historical else "current"
    hashes = json.loads(PINNED.read_bytes())[arm]
    paths = {p.name: p for p in directory.iterdir() if p.is_file()}
    if paths.keys() != hashes.keys():
        raise ValueError(f"Native AVL {arm} evidence file inventory mismatch")
    artifacts = {name: verified(path.read_bytes(), hashes[name], name) for name, path in paths.items()}
    record = json.loads(artifacts.pop("record.json"))
    stored = json.loads(artifacts.pop("reference.json"))
    reference = enrich_avl(SimpleNamespace(geometry=record["geometry"]),
                           NativeResult(record["loads"], artifacts, record["counts"]))
    checked = ("state", "condition", "reference", "mesh", "force") if historical else stored.keys()
    if any(reference[key] != stored[key] for key in checked):
        raise ValueError("AVL raw evidence did not round-trip")
    key, strips = recover_avl(record, artifacts)
    if (len(strips) != 308 or set(s["surface"] for s in strips) != {"wing left", "wing right"}
            or reference["reference"]["point_geometry_m"] != [0., 0., 0.]
            or {s["chordwise_panels"] for s in reference["mesh"]["surfaces"]} != {12}):
        raise ValueError("Native AVL case does not match the protocol")
    for raw, saved in zip(strips, record["loads"]["strips"], strict=True):
        for field in ("strip_id", "surface", "edge_start_xyz_m", "edge_end_xyz_m", "force_wind_n"):
            if raw[field] != saved[field]:
                raise ValueError(f"Raw and saved AVL strip disagree in {field}")
    spans = []
    for strip in strips:
        a, b = sorted((1000 * strip["edge_start_xyz_m"][1], 1000 * strip["edge_end_xyz_m"][1]))
        spans.append(Strip(a, b, -strip["force_wind_n"][2]))
    return Curve(key, tuple(sorted(spans, key=lambda s: s.left)), EXPECTED), reference


def report(avl=None, m2=None):
    curves, native, metadata, scorecard, hashes = load_historical()
    totals = {label: row["lift_N"] for label, row in
              ((label, next(row for row in scorecard if row["alpha_deg"] == 4
                            and row["case"] == case))
               for label, case in (("Replay LL16", "b19-bare-ll16-alpha4"),
                                   ("Replay AVL", "b19-bare-avl-alpha4")))}
    totals.update({label: row["terminal"]["lift_n"] for label, row in metadata.items()})
    summary = {k: c.summary() for k, c in curves.items()}
    native_cfd = {k: c.summary() for k, c in native.items()}
    output = dict(source_revision=REV, hashes=hashes, historical=summary, cfd_native=native_cfd,
                  historical_closure_n={k: s["total_n"] - totals[k] for k, s in summary.items()},
                  cfd_native_closure_n={k: s["total_n"] - totals[k] for k, s in native_cfd.items()},
                  cfd_grid_delta=dict(lift_pct=100 * (totals[CFD[1]] / totals[CFD[0]] - 1),
                                      central_pp=summary[CFD[1]]["central_pct"] - summary[CFD[0]]["central_pct"]),
                  controls=controls(curves))
    if avl:
        current, reference = native_avl(avl)
        output["current"] = dict(summary=current.summary(), counts=reference["counts"],
                                 closure_n=current.summary()["total_n"] + reference["force"]["wind_n"][2],
                                 hashes={p.name: sha256(p.read_bytes()).hexdigest()
                                         for p in sorted(avl.iterdir()) if p.is_file()},
                                 against_cfd=compare(current, tuple(native.values())))
        if m2:
            prior, _ = native_avl(m2, historical=True)
            output["current"]["against_m2"] = compare(current, (prior,))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--avl", type=Path)
    parser.add_argument("--m2", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(report(args.avl, args.m2), indent=2) + "\n")
