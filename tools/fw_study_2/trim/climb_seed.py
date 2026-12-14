"""Isolate the effect of the generic climb seed while keeping the original record."""

import argparse
from dataclasses import asdict
import json
from math import asin, degrees
from pathlib import Path

import numpy as np

from planeopt.mvp_flight import _forward_up
from tools.aero29.baseline.freeze import write_json

from .avl import Ledger, NoEvidence, RawAVL, aero_geometry, transfer
from .characterize import saved_records
from .equilibrium import Trim, new_cases
from .models import MeasuredDrag
from .run_trim import compare, context


class ForceSeedTrim(Trim):
    def seed(self):
        point = super().seed()
        alpha, _, thrust, _ = self.unpack(point)
        loads = self.study.installation.loads(thrust, self.case.cg)[0].sum(axis=0)
        forward, _ = _forward_up(loads, alpha)
        ratio = (forward - .5) / self.weight
        if not -1 < ratio < 1:
            raise NoEvidence("Force-based direct initial path seed is outside an admissible range")
        point[2] = degrees(asin(ratio))
        return point

    def check_state(self, point):
        super().check_state(point)
        a, pitch, _, _ = self.unpack(point)
        self.sparse.predict_drag(self.case.day, self.case.speed, self.sparse.coeff(a, pitch)["CLtot"], pitch)

    def measure(self, worker, point, **kwargs):
        result = super().measure(worker, point, **kwargs)
        direct_cl = result[-1]["total"]["CLtot"]
        self.sparse.predict_drag(self.case.day, self.case.speed, direct_cl, self.unpack(point)[1])
        return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("--frozen", "--surface", "--trim-results", "--out"):
        cli.add_argument(option, type=Path, required=True)
    args = cli.parse_args()
    _, study, archive, sparse, _ = context(args.frozen, args.surface)
    old = json.loads(args.trim_results.read_text())
    rows = {item["case"]["name"]: item for item in old["result_roster"] if "case" in item}
    ledger = Ledger(**old["ledger"])
    drag = MeasuredDrag(study, ledger)
    args.out.mkdir(parents=True)
    results = []
    with RawAVL(study, args.out / "native", sparse.reference, ledger) as solver:
        for case in new_cases(study, archive):
            if case.mode != "climb":
                continue
            updated, _, _ = ForceSeedTrim(study, sparse, drag, ledger, case).run(solver, "direct")
            results.append(dict(case=asdict(case), original=rows[case.name]["reference"],
                                supplemental=updated,
                                comparison=compare(rows[case.name]["candidate"], updated)))
        by_ref = solver.run("full-xyz-original", drag.atmospheres["warm"], 12, 6, 4)
        shifted = tuple(np.asarray(sparse.reference) + [.002, .005, -.005])
        by_cg = solver.run("full-xyz-shifted", drag.atmospheres["warm"], 12, 6, 4, cg=shifted)
        plane = study.avl.airplane
        qs = .5 * drag.atmospheres["warm"].rho * 12**2 * plane.s_ref
        f0, m0 = aero_geometry(by_ref["total"], qs, plane.c_ref, plane.b_ref)
        f1, m1 = aero_geometry(by_cg["total"], qs, plane.c_ref, plane.b_ref)
        expected = transfer(f0, m0, sparse.reference, shifted)
        moment_test = dict(reference_xyz_m=sparse.reference, shifted_xyz_m=shifted, translated_moment_nm=expected.tolist(),
                           direct_moment_nm=m1.tolist(), delta_moment_nm=(expected-m1).tolist(),
                           delta_force_n=(f0-f1).tolist())
    write_json(args.out / "climb-seed-results.json", dict(results=results, ledger=asdict(ledger),
               full_xyz_moment_rebase=moment_test,
               avl_records=saved_records(solver), profile_attempts=drag.records))


if __name__ == "__main__":
    main()
