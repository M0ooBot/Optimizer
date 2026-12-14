"""Evaluate frozen section points in upstream XFOIL and NeuralFoil."""

from dataclasses import dataclass
from pathlib import Path
import re
import subprocess

import numpy as np

from planeopt.reference import NEURALFOIL_MODEL_SIZE

GRID = np.arange(-7.5, 18.51, .25)
SOLVERS = ("XFOIL", "NeuralFoil")
ITERATIONS = 160
TIMEOUT_S = 15
COLUMNS = ("cl", "cd", "cm", "top_xtr", "bottom_xtr")
XFOIL_SOURCE_SHA256 = "5c0250643f52ce0e75d7338ae2504ce7907f2d49a30f921826717b8ac12ebe40"


@dataclass(frozen=True)
class Case:
    group: str
    identifier: str
    geometry: str
    reynolds: int
    mach: float = 0.
    ncrit: float = 9.


def parse_xfoil_polar(path):
    """Read a PWRT file with the upstream 6.99 transition columns."""
    if not path.is_file():
        return {}
    lines = path.read_text(encoding="ascii").splitlines()
    start = next(i + 1 for i, row in enumerate(lines) if row.strip().startswith("------"))
    values = {}
    for line in lines[start:]:
        if not line.strip():
            continue
        fields = [float(value) for value in line.split()]
        if len(fields) not in (7, 9):
            raise ValueError(f"Invalid native polar row: {line}")
        alpha, cl, cd, _, cm, top, bottom = fields[:7]
        if alpha in values:
            raise ValueError(f"Duplicate XFOIL angle {alpha}")
        if np.isfinite([cl, cd, cm, top, bottom]).all() and cd > 0.:
            values[alpha] = dict(zip(COLUMNS, (cl, cd, cm, top, bottom), strict=True))
    return values


def parse_xfoil_log(log):
    """Recover only points XFOIL marked as added to its in-memory polar."""
    values = {}
    sample = {}
    for line in log.decode("ascii", errors="replace").splitlines():
        angle_lift = re.search(r"\ba =\s*([-\d.]+)\s+CL =\s*([-\d.]+)", line)
        moments = re.search(r"\bCm =\s*([-\d.]+)\s+CD =\s*([-\d.]+)", line)
        transition = re.search(r"\bSide ([12])\s+\w+\s+transition at x/c =\s*([\d.]+)", line)
        if angle_lift:
            sample["alpha"], sample["cl"] = map(float, angle_lift.groups())
        if "Cm =" in line:
            sample.pop("cm", None)
            sample.pop("cd", None)
            if moments:
                sample["cm"], sample["cd"] = map(float, moments.groups())
        if transition:
            side, location = transition.groups()
            sample[{"1": "top_xtr", "2": "bottom_xtr"}[side]] = float(location)
        if "Point added to stored polar" in line:
            if all(key in sample for key in (*COLUMNS, "alpha")) and sample["cd"] > 0.:
                values[sample["alpha"]] = {key: sample[key] for key in COLUMNS}
            sample = {}
        if "VISCAL:  Convergence failed" in line:
            sample = {}
    return values


def write_coordinates(path, name, coordinates):
    np.savetxt(path, coordinates, header=name, comments="", fmt="%.12f")


def xfoil_pass(executable, root, case, alphas, suffix, paneling_commands):
    polar_name = f"{suffix}.pol"
    commands = "\n".join([
        "PLOP", "G F", "", "LOAD section.dat", *(command.format(direction=suffix) for command in paneling_commands), "OPER",
        f"MACH {case.mach:.8f}", f"VISC {case.reynolds}", f"ITER {ITERATIONS}",
        "VPAR", f"N {case.ncrit:g}", "XTR 1 1", "", "PACC", "", "",
        *(f"ALFA {alpha:.3f}" for alpha in alphas), "PACC", "PWRT 1", polar_name, "", "QUIT", "",
    ])
    (root / f"{suffix}.in").write_text(commands, encoding="ascii")
    try:
        result = subprocess.run([str(executable)], cwd=root, input=commands.encode("ascii"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=TIMEOUT_S)
        status = "ok" if result.returncode == 0 else f"process status {result.returncode}"
        log = result.stdout
    except subprocess.TimeoutExpired as error:
        status = f"timeout after {TIMEOUT_S}s"
        log = error.stdout or b""
    (root / f"{suffix}.log").write_bytes(log)
    try:
        native = parse_xfoil_polar(root / polar_name)
    except (ValueError, StopIteration) as error:
        native = {}
        status = f"{status}. Polar parse error {error}"
    if status == "ok" and not native:
        status = "no valid points in native polar"
    recovered = parse_xfoil_log(log) if status != "ok" else {}
    return {**recovered, **native}, status, len(recovered.keys() - native.keys())


def xfoil(executable, root, case, foil, alphas, *, paneling_commands=("PANE",)):
    root.mkdir(parents=True)
    write_coordinates(root / "section.dat", case.identifier, foil.coordinates)
    positive, pos_status, pos_recovered = xfoil_pass(
        executable, root, case, alphas[alphas >= 0.], "positive", paneling_commands,
    )
    negative, neg_status, neg_recovered = xfoil_pass(
        executable, root, case, alphas[alphas <= 0.][::-1], "negative", paneling_commands,
    )
    rows = []
    for alpha in alphas:
        table, status = (negative, neg_status) if alpha < 0. else (positive, pos_status)
        sample = table.get(float(alpha))
        point_status = "ok" if sample is not None else (
            "unconverged_or_unwritten" if status == "ok" else "pass_failed"
        )
        rows.append({"alpha_deg": float(alpha), "status": point_status, **(sample or {})})
    return rows, {"positive_pass": pos_status, "negative_pass": neg_status,
                  "console_recovered": pos_recovered + neg_recovered}


def neuralfoil(case, foil, alphas, controls=None):
    try:
        native = foil.get_aero_from_neuralfoil(
            alpha=alphas, Re=case.reynolds, mach=case.mach, n_crit=case.ncrit,
            xtr_upper=1., xtr_lower=1., model_size=NEURALFOIL_MODEL_SIZE,
            control_surfaces=controls,
        )
        columns = ("CL", "CD", "CM", "Top_Xtr", "Bot_Xtr", "analysis_confidence")
        samples = zip(*(np.asarray(native[key]) for key in columns), strict=True)
        rows = []
        for alpha, values in zip(alphas, samples, strict=True):
            finite = np.isfinite(values).all() and values[1] > 0.
            metrics = dict(zip((*COLUMNS, "confidence"), map(float, values), strict=True)) if finite else {}
            rows.append({"alpha_deg": float(alpha), "status": "ok" if finite else "invalid_result", **metrics})
        return rows, {"batch": "ok"}
    except (TypeError, KeyError, ValueError, RuntimeError, FloatingPointError, NotImplementedError) as error:
        return [{"alpha_deg": float(a), "status": "batch_failed"} for a in alphas], {"batch": str(error)}


def case_status(rows):
    return {"requested": len(rows), "valid": sum(row["status"] == "ok" for row in rows)}
