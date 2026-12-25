"""Run stock AVL context parity controls outside the timed campaign."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from planeopt.fw_m5_pool import RequestPool
from planeopt.fw_successor_direct import DirectEvaluator
from planeopt.fw_successor_direct_avl import ATTEMPT_TRACE
from planeopt.fw_successor_profile import PRIMARY_WINDOW, SENSITIVITY_WINDOW
from planeopt.mvp_controls import AVL_CLAF_THICKNESS
from tools.fw_m3_benchmark_evidence import atomic, encoded
from tools.fw_m4_benchmark import DEFAULT_MISSION


_CASES = ("baseline", "changed-cg", "same-size-geometry", "changed-polar")
_CONTEXT = {}
_NATIVE_TRACE = []


def _init(args, revision):
    _CONTEXT.update(args=args, revision=revision, evaluators={})
    ATTEMPT_TRACE.set(_NATIVE_TRACE.append)


def _solve(label):
    args = _CONTEXT["args"]
    evaluators = _CONTEXT["evaluators"]
    _NATIVE_TRACE.clear()
    variant = label if label in ("same-size-geometry", "changed-polar") else "baseline"
    if variant not in evaluators:
        evaluator = DirectEvaluator.from_revision(
            args.inputs / "designs/flying-wing-1", _CONTEXT["revision"],
            catalog_dir=args.inputs / "catalog", avl_command=str(args.avl),
            claf=AVL_CLAF_THICKNESS,
            profile_window=SENSITIVITY_WINDOW if variant == "changed-polar" else PRIMARY_WINDOW,
        )
        if variant == "same-size-geometry":
            evaluator.session.template.airplane.wings[0].xsecs[-1].twist += .35
        evaluators[variant] = evaluator
    evaluator = evaluators[variant]
    geometry = evaluator.prepared.geometry
    air = geometry["condition"]
    cg = list(geometry["mass"]["cg_xyz_m"])
    if label == "changed-cg":
        cg[0] += .02
    condition = dict(speed_m_s=air["speed_ms"], mass_kg=geometry["mass"]["mass_kg"], cg_xyz_m=cg,
                     atmosphere={name: air[name] for name in ("pressure_pa", "temperature_k", "density_kg_m3")})
    state = evaluator.evaluate(condition, alpha_deg=5., elevator_deg=3., aileron_deg=-1.)
    observation = {name: state[name] for name in ("status", "gap", "loads", "avl", "profile")}
    avl = observation["avl"]
    counts = dict(avl["counts"])
    elapsed = counts.pop("native_s")
    observation["avl"] = dict(avl, counts=counts)
    if observation["profile"] is not None:
        observation["profile"] = {key: value for key, value in observation["profile"].items() if key != "timing_s"}
    return dict(observation_sha256=sha256(encoded(observation)).hexdigest(),
                policy_sha256=evaluator.mission_bindings["profile"]["sha256"],
                strips=len(observation["loads"]["strips"]), trace=list(_NATIVE_TRACE),
                native_s=elapsed, totals=observation["loads"]["totals"],
                cdcl_warning_count=observation["loads"]["solver"]["cdcl_warning_count"])


def run(args):
    revision = json.loads(args.mission.read_bytes())["revision"]
    evidence = {}
    for label, retained, workers, budget, order in (
        ("fresh-serial", False, 1, 2048, _CASES),
        ("retained-reverse", True, 1, 2048, tuple(reversed(_CASES))),
        ("retained-concurrent", True, 2, 4096, _CASES),
        ("retained-constrained", True, 2, 2048, tuple(reversed(_CASES))),
    ):
        with RequestPool({"solve": _solve}, _init, (args, revision), workers=workers,
                         cpu_slots=workers, memory_mib=budget, retained=retained,
                         work_dir=args.output.parent) as pool:
            jobs = {case: pool.submit(case, "solve", case, memory_mib=1792) for case in order}
            values = {case: future.result() for case, future in jobs.items()}
        evidence[label] = dict(order=order, cases=values, events=pool.events)
        atomic(args.output, encoded(evidence))

    baseline = evidence["fresh-serial"]["cases"]
    identities = set()
    for run in evidence.values():
        for case, value in run["cases"].items():
            expected = baseline[case]
            if value["observation_sha256"] != expected["observation_sha256"]:
                raise ValueError(f"Worker order or retention changed stock observation: {case}")
            start, end = value["trace"]
            identity = start["pid"], start["start_ticks"]
            if (start["event"] != "avl_start" or end["event"] != "avl_reaped" or identity in identities
                    or identity != (end["pid"], end["start_ticks"])):
                raise ValueError(f"Missing fresh process evidence for {case}")
            identities.add(identity)
    reference = baseline["baseline"]
    geometry = baseline["same-size-geometry"]
    polar = baseline["changed-polar"]
    if (reference["strips"] != geometry["strips"]
            or reference["trace"][0]["lattice_sha256"] == geometry["trace"][0]["lattice_sha256"]
            or reference["trace"][0]["lattice_sha256"] == baseline["changed-cg"]["trace"][0]["lattice_sha256"]
            or reference["policy_sha256"] == polar["policy_sha256"]
            or reference["trace"][0]["lattice_sha256"] != polar["trace"][0]["lattice_sha256"]):
        raise ValueError("CG, mesh and polar controls did not exercise their declared input changes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("inputs", "avl", "output"):
        parser.add_argument(f"--{path}", type=Path, required=True)
    parser.add_argument("--mission", type=Path, default=DEFAULT_MISSION)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
