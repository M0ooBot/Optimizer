"""Add NeuralFoil profile drag to AVL on the measured Ananda AR4 wing."""

import argparse
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import platform
import subprocess
from time import perf_counter

import numpy as np

from planeopt.aero import NEURALFOIL_MODEL_SIZE
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_fw_avl import default_avl_command

from ..baseline.freeze import AVL_SHA256, write_json
from ..baseline.solvers import write_strips
from ..tunnel.predict import FOIL_FX, ananda_wing, write_csv
from .avl import StripSession
from .profiles import POLAR_ALPHA, attached_drag


ALPHAS = tuple(float(value) for value in range(-4, 21, 2))
REYNOLDS_NUMBERS = (80_000, 100_000)
CONVENTIONS = ("streamwise", "perpendicular")


def project_profile(run, convention, reynolds, polar):
    """Use the same increasing-lift inversion and drag projection as B19."""
    strips = run.strips
    np.testing.assert_allclose(strips["v_perp_ratio"], 1., atol=1e-12, rtol=0.)
    np.testing.assert_allclose(strips["re_streamwise"], reynolds, atol=1e-6, rtol=0.)
    np.testing.assert_allclose(strips["re_perp"], reynolds, atol=1e-6, rtol=0.)
    if convention == "streamwise":
        targets = strips["cl"]
        ratio = np.ones_like(targets)
    elif convention == "perpendicular":
        targets = strips["cl_norm"]
        ratio = strips["v_perp_ratio"]
    else:
        raise ValueError(f"Unknown section convention {convention}")

    angle, cd, confidence = np.asarray([
        attached_drag(target, POLAR_ALPHA, polar) for target in targets
    ]).T
    area = strips["area_m2"]
    area_ref = run.summary["s_ref_m2"]
    np.testing.assert_allclose(area.sum(), area_ref, atol=1e-12, rtol=0.)
    drag_terms = area * ratio**3 * cd / area_ref
    valid = np.isfinite(drag_terms)
    unsupported = int(np.count_nonzero(~valid))
    summary = dict(
        min_section_confidence=float(confidence[valid].min()) if valid.any() else None,
        low_confidence_strips=int(np.count_nonzero(confidence < .5)),
        unsupported_strips=unsupported,
        unsupported_area_fraction=float(area[~valid].sum() / area_ref),
        min_section_CL=float(targets.min()),
        max_section_CL=float(targets.max()),
        CD_profile=float(drag_terms.sum()) if unsupported == 0 else None,
        CD_supported_strips_only=float(drag_terms[valid].sum()),
    )
    details = dict(y_m=strips["y_m"], area_m2=area, section_CL=targets, section_alpha_deg=angle,
                   section_CD=cd, confidence=confidence, CD_profile_contribution=drag_terms)
    return summary, details


def case_fields(reynolds, alpha, solver, configuration, geometry):
    band = "stress" if alpha > 8 else "primary_attached" if alpha >= 0 else "low_angle"
    return dict(
        case=f"Ananda-{reynolds}", solver=solver, configuration=configuration,
        reynolds=reynolds, Re_MAC=reynolds, alpha_deg=alpha, model_branch="independent",
        score_band=band, model="CHK-STD-1", **geometry,
        elapsed_basis="shared-lattice AVL point; hybrid adds profile lookup; first point includes factorization",
    )


def solve_batch(reynolds, atmosphere, avl, directory):
    start = perf_counter()
    plane, _, ref, _, _ = ananda_wing(reynolds, full_size=True)
    speed = reynolds * atmosphere.mu / (atmosphere.rho * plane.c_ref)
    mach = speed / float(atmosphere.asb().speed_of_sound())
    foil = plane.wings[0].xsecs[0].airfoil
    geometry = dict(area_m2=plane.s_ref, cref_m=plane.c_ref, span_m=plane.b_ref, xref_m=ref[0],
                    speed_ms=speed, reference_xyz_m=str(ref), chordwise_panels=12, half_panels=96)
    polar_start = perf_counter()
    polar = foil.get_aero_from_neuralfoil(alpha=POLAR_ALPHA, Re=reynolds, mach=mach,
                                         model_size=NEURALFOIL_MODEL_SIZE)
    polar_setup_s = perf_counter() - polar_start

    rows = []
    raw = directory / f"raw-Ananda-{reynolds}"
    profile_files = directory / "strip-results"
    profile_files.mkdir(exist_ok=True)
    setup_start = perf_counter()
    with StripSession(raw, None, plane, atmosphere, ref, avl, 12, 96) as session:
        avl_setup_s = perf_counter() - setup_start
        elapsed_avl, elapsed_profile = 0., 0.
        for alpha in ALPHAS:
            point_start = perf_counter()
            native = case_fields(reynolds, alpha, "AVL", "native", geometry)
            hybrids = [case_fields(reynolds, alpha, "AVL+NF", convention, geometry)
                       for convention in CONVENTIONS]
            try:
                run = session.run(speed, alpha, 0., f"alpha{alpha:g}")
                if abs(run.summary["CD_viscous"]) > 1e-12:
                    raise ValueError("AVL viscous drag is already present")
                strip_file = profile_files / f"ananda-{reynolds}-alpha{alpha:g}-avl.csv"
                write_strips(strip_file, run.strips)
            except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as error:
                for row in (native, *hybrids):
                    row.update(
                        status="failed", reason=str(error), elapsed_s=perf_counter() - point_start,
                        solver_converged=False, CL_valid=False, CD_valid=False, Cm_valid=False,
                        CD_prediction_kind="inviscid" if row is native else "total",
                    )
                rows.extend((native, *hybrids))
                continue

            summary = run.summary
            avl_elapsed_s = summary["elapsed_s"]
            elapsed_avl += avl_elapsed_s
            common = dict(
                CL=summary["CL"], Cm=summary["Cm"], CD_trefftz=summary["CD_trefftz"],
                CD_nearfield=summary["CD"], CL_valid=True, Cm_valid=True, solver_converged=True,
                avl_elapsed_s=avl_elapsed_s, strip_count=summary["strip_count"],
                strip_closure_N=summary["closure_N"],
                avl_raw_case=summary["raw_case"], avl_strips=f"strip-results/{strip_file.name}",
            )
            native.update(
                **common, status="ok", CD=summary["CD"], CD_valid=True,
                CD_prediction_kind="inviscid", elapsed_s=avl_elapsed_s, profile_elapsed_s=0.,
                coupling_basis="inviscid AVL lift, induced drag and moment",
            )
            rows.append(native)
            for convention, row in zip(CONVENTIONS, hybrids, strict=True):
                profile_start = perf_counter()
                coverage, strips = project_profile(run, convention, reynolds, polar)
                profile_file = profile_files / f"ananda-{reynolds}-alpha{alpha:g}-{convention}.csv"
                write_strips(profile_file, strips)
                profile_elapsed_s = perf_counter() - profile_start
                elapsed_profile += profile_elapsed_s
                accepted = coverage["CD_profile"] is not None
                row.update(
                    **common, **coverage, status="ok" if accepted else "profile_unsupported",
                    reason="" if accepted else "A demanded AVL strip lift is outside the increasing section branch",
                    CD=summary["CD_trefftz"] + coverage["CD_profile"] if accepted else None,
                    CD_valid=accepted, CD_prediction_kind="total",
                    profile_strips=f"strip-results/{profile_file.name}", profile_elapsed_s=profile_elapsed_s,
                    elapsed_s=avl_elapsed_s + profile_elapsed_s,
                    coupling_basis="AVL lift and moment unchanged; Trefftz induced drag plus NeuralFoil profile",
                )
                rows.append(row)
    batch = dict(
        case=f"Ananda-{reynolds}", reynolds=reynolds, **geometry, section_mach=mach,
        avl_setup_before_first_point_s=avl_setup_s, polar_setup_s=polar_setup_s,
        avl_point_elapsed_s=elapsed_avl, profile_total_elapsed_s=elapsed_profile,
        batch_elapsed_s=perf_counter() - start,
    )
    return rows, batch


def main(executable, directory):
    avl = Path(executable).resolve(strict=True)
    digest = sha256(avl.read_bytes()).hexdigest()
    if digest != AVL_SHA256:
        raise ValueError("The experiment requires the pinned stock AVL 3.52 binary")
    directory.mkdir(parents=True, exist_ok=False)
    atmosphere = Atmosphere.from_pressure_temperature(101325., 293.15)
    rows, batches = [], []
    for reynolds in REYNOLDS_NUMBERS:
        new_rows, batch = solve_batch(reynolds, atmosphere, str(avl), directory)
        rows.extend(new_rows)
        batches.append(batch)
        write_csv(directory / "ananda-avl-nf.csv", rows)
        print(f"{batch['case']}: {len(new_rows)} rows in {batch['batch_elapsed_s']:.2f} s", flush=True)
    write_json(directory / "ananda-avl-nf-provenance.json", dict(
        case="Ananda CHK-STD-1 AR4, Appendix A FX 63-137", profile_file=str(FOIL_FX),
        profile_sha256=sha256(FOIL_FX.read_bytes()).hexdigest(), avl_sha256=digest,
        versions={"python": platform.python_version(), "avl": "3.52",
                  **{name: version(name) for name in ("aerosandbox", "neuralfoil", "numpy")}},
        atmosphere=atmosphere.provenance(), avl_mach=0., neuralfoil_model=NEURALFOIL_MODEL_SIZE,
        neuralfoil_section_alpha_deg=[float(POLAR_ALPHA[0]), float(POLAR_ALPHA[-1]), float(np.diff(POLAR_ALPHA)[0])],
        alpha_deg=ALPHAS, batches=batches,
        interpretation=("Numerical profile coverage uses the increasing lift branch through zero angle. "
                        "Confidence below 0.5 is reported as a diagnostic. Cases above 8 degrees are stress "
                        "probes and have no attached-flight validation. Both hybrid variants inherit native "
                        "AVL lift and moment. Section polar interpolation adds only wind-axis profile drag."),
    ))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avl", default=default_avl_command())
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    main(args.avl, args.out)
