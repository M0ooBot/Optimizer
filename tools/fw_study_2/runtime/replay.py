"""Replay the same B19 AVL states with independent XFOIL work on CPU."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from math import isfinite
import os
from pathlib import Path
import re
import subprocess
import tarfile
from threading import Event, Thread
from time import perf_counter

from .development import digest, monitor, record, utc_now

ARCHIVE_SHA256 = "ccfa2516fb2f7260a30f7f2fc0b43a3ebfe3d1535b9e9166ba70687d481f9f11"
XFOIL_SHA256 = "36627bb10154fb3f96151890dd33ac688dec9631386c0e00c9b8463e580c4cb5"
XFOIL_REPLAY_RECOVERY_SHA256 = "28cb7ffa81ba30fe372d6f6a83f35a0c95df0b9ea119d4ba22d55d5f4da042bd"
PREFIX = "full_exported-avl-pitch4.8676/"
ALPHAS = (0, 2, 4, 6, 8, 10)
SECTION_FILES = ("wing.avl.af3", "wing.avl.af80", "wing.avl.af130")
EXTENDED_SECTION_FILES = (*SECTION_FILES, "wing.avl.af45", "wing.avl.af185")
POLAR_REYNOLDS = (75_000, 150_000, 300_000)
POLAR_ANGLES = (-2, 0, 2, 4, 6, 8)
MACH = .035
PITCH = 4.86756


def modify_incidence(deck):
    rows = deck.splitlines()
    changed = 0
    for index, row in enumerate(rows):
        if row.strip() == "SECTION":
            data_index = index + 2
            data = rows[data_index].split()
            if .20 < abs(float(data[1])) <= .46:
                data[4] = f"{float(data[4]) + .75:.8f}"
                rows[data_index] = " ".join(data)
                changed += 1
    if changed == 0:
        raise ValueError("No affected B19 sections")
    return "\n".join(rows) + "\n", changed


def prepare(archive, deck_folder):
    if digest(archive) != ARCHIVE_SHA256:
        raise ValueError("Archive differs from frozen P06 source")
    deck_folder.mkdir()
    with tarfile.open(archive) as bundle:
        for member in bundle.getmembers():
            if member.isreg() and member.name.startswith(PREFIX + "wing.avl.af"):
                content = bundle.extractfile(member).read()
                (deck_folder / Path(member.name).name).write_bytes(content)
        original = bundle.extractfile(PREFIX + "wing.avl").read().decode("ascii")
    lines = []
    for line in original.splitlines():
        if "/wing.avl.af" in line:
            line = Path(line).name
            if not (deck_folder / line).is_file():
                raise ValueError(f"Missing airfoil {line}")
        lines.append(line)
    deck = "\n".join(lines) + "\n"
    changed_deck, changed_sections = modify_incidence(deck)
    for name, content in (("A.avl", deck), ("B.avl", changed_deck)):
        (deck_folder / name).write_text(content, encoding="ascii")
    files = {path.name: digest(path) for path in sorted(deck_folder.iterdir()) if path.is_file()}
    manifest = dict(archive_sha256=ARCHIVE_SHA256, changed_incidence_deg=.75,
                    changed_section_count=changed_sections, sha256=files,
                    solver_parameters=dict(speed_ms=12., density=1.1828451563007547, mach=MACH, pitch_deg=PITCH,
                                           roll_deg=0., alpha_deg=list(ALPHAS)),
                    polar_sections=SECTION_FILES, polar_reynolds=POLAR_REYNOLDS, polar_angles=POLAR_ANGLES,
                    xfoil_sha256=XFOIL_SHA256)
    (deck_folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def collect_matrix_log(log):
    result = dict(device_init=[], matrix_writes=[], matrix_preparations=[], products=[])
    for row in log.splitlines():
        if not row.strip():
            continue
        tag, *fields = row.split()
        if tag == "STUDY2_ERROR":
            raise ValueError(row)
        if tag == "STUDY2_MATRIX_WRITE":
            at, generation = fields
            result["matrix_writes"].append(dict(at_s=float(at), generation=int(generation)))
        if tag == "STUDY2_CUDA_INIT":
            start, end, version = fields
            result["device_init"].append(dict(start_s=float(start), end_s=float(end), cublas_version=int(version)))
        if tag == "STUDY2_MATRIX":
            generation, vortices, start, packed, end, uploaded = fields
            result["matrix_preparations"].append(dict(generation=int(generation), vortices=int(vortices),
                                                       start_s=float(start), packed_s=float(packed), end_s=float(end),
                                                       uploaded_bytes=int(uploaded)))
        if tag == "STUDY2_PRODUCTS":
            gpu, generation, rhs, start, uploaded_at, synced_at, end, uploaded, downloaded = fields
            result["products"].append(dict(gpu=bool(int(gpu)), generation=int(generation), rhs_count=int(rhs),
                                           start_s=float(start), uploaded_s=float(uploaded_at),
                                           synchronized_s=float(synced_at), end_s=float(end),
                                           uploaded_bytes=int(uploaded), downloaded_bytes=int(downloaded)))
    return result


def command_block(name, geometry, angles, *, load=False):
    commands = [f"load {geometry}.avl"] if load else ["plop", "g", ""]
    commands.extend(("oper", "m", f"mn {MACH}", "v 12", "d 1.1828451563007547", "g 9.81", "",
                     "b b 0", "r r 0", "p p 0", "y y 0", f"d1 d1 {PITCH}", "d2 d2 0", "mrf"))
    for index, alpha in enumerate(angles):
        setting = "a c 50" if alpha is None else f"a a {alpha}"
        commands.extend((setting, "x", f"ft {name}-{index}.tot", f"st {name}-{index}.stb"))
    return [*commands, ""]


def load_forces(file):
    if not file.is_file():
        return None
    data = {}
    for line in file.read_text().splitlines():
        if "|" in line:
            raw, field = line.split("|", 1)
            data[field.strip()] = [float(value) for value in raw.split()]
    controls = file.read_text().split("CONTROL\n", 1)[1].split("DESIGN\n", 1)[0].splitlines()
    data["controls"] = {item[1]: float(item[0]) for line in controls[1:] if (item := line.split())}
    if not {"CLtot", "CDtot", "CXtot, Cltot, Cl'tot", "CYtot, Cmtot", "# vortices"} <= data.keys():
        raise ValueError(f"Incomplete forces in {file}")
    if not all(isfinite(value) for key, values in data.items() if key != "controls" for value in values):
        raise ValueError(f"Nonfinite forces in {file}")
    return data


def avl_replay(executable, backend, frozen, results, blocks, *, workers=4):
    results.mkdir()
    manifest = json.loads((frozen / "manifest.json").read_text())
    for name, expected in manifest["sha256"].items():
        source = frozen / name
        if digest(source) != expected:
            raise ValueError(f"Deck member changed: {name}")
        # Symlinks keep each request's immutable model identical without copying 382 separate inputs.
        (results / name).symlink_to(source)
    commands = []
    for index, (name, geometry, angles) in enumerate(blocks):
        commands.extend(command_block(name, geometry, angles, load=index > 0))
    command_bytes = ("\n".join([*commands, "quit", ""])).encode("ascii")
    (results / "avl.in").write_bytes(command_bytes)
    env = dict(os.environ, OPENBLAS_NUM_THREADS=str(workers), OMP_NUM_THREADS=str(workers),
               FW_STUDY2_AVL_BACKEND=backend, GFORTRAN_UNBUFFERED_ALL="1")
    start = perf_counter()
    # stdout is drained continuously and the first native output is timestamped at receipt.
    with (results / "avl.out").open("wb") as out, (results / "avl.err").open("wb") as error:
        with subprocess.Popen([str(executable), blocks[0][1] + ".avl"], cwd=results, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=error) as process:
            launched = perf_counter()
            process.stdin.write(command_bytes)
            process.stdin.close()
            receipts, visible_lift = [], []
            for line in process.stdout:
                if b"Run case:" in line:
                    receipts.append(perf_counter())
                if match := re.search(rb"\bCLtot\s*=\s*([-+]?\d+\.\d+)", line):
                    visible_lift.append(dict(at_s=perf_counter(), cl=float(match[1])))
                out.write(line)
            status = process.wait()
    ended = perf_counter()
    native = (results / "avl.out").read_text(errors="replace")
    telemetry = collect_matrix_log((results / "avl.err").read_text().strip()) if (results / "avl.err").stat().st_size else {}
    force_rows = []
    for name, geometry, angles in blocks:
        for index, alpha in enumerate(angles):
            forces = load_forces(results / f"{name}-{index}.tot")
            derivatives = load_stability(results / f"{name}-{index}.stb")
            available = forces is not None and derivatives is not None and status == 0
            state = dict(key=f"{name}-{index}", geometry=geometry, alpha_deg=alpha, forces=forces,
                         derivatives=derivatives, status="ok" if available else "unavailable")
            force_rows.append(state)
    iterations = len(re.findall(r"^\s+\d{1,2}\s+[-+]?\d+\.\d+[ED][-+]\d+", native, re.MULTILINE))
    return dict(start_s=start, launched_s=launched, end_s=ended, native_run_case_receipts_s=receipts,
                native_lift_receipts=visible_lift,
                native_iteration_rows=iterations, avl_states=force_rows,
                factorization_count=native.count("Factoring normalwash"), process_status=status,
                refused_states=native.count("Cannot trim."), **telemetry)


def load_stability(file):
    if not file.is_file():
        return None
    data = file.read_text().split("Stability-axis derivatives...", 1)[1]
    derivatives = {}
    for line in data.splitlines():
        if "|" in line:
            raw, label = line.split("|", 1)
            derivatives[label.strip()] = [float(value) for value in raw.split()]
    if not any(label.endswith("CLa, CLb") for label in derivatives):
        raise ValueError(f"Missing stability derivatives in {file}")
    if not all(isfinite(value) for values in derivatives.values() for value in values):
        raise ValueError(f"Nonfinite stability derivatives in {file}")
    return derivatives


def section_polars(executable, decks, output, sections=SECTION_FILES):
    from types import SimpleNamespace

    import numpy as np
    from tools.aero29.sections.solvers import Case, xfoil

    if digest(executable) not in {XFOIL_SHA256, XFOIL_REPLAY_RECOVERY_SHA256}:
        raise ValueError("XFOIL binary differs from either preregistered build")
    start = perf_counter()
    cases = []
    for section in sections:
        foil = SimpleNamespace(coordinates=np.loadtxt(decks / section, skiprows=1))
        for reynolds in POLAR_REYNOLDS:
            case = Case("B19", f"{section}-{reynolds}", section, reynolds, MACH)
            case_start = perf_counter()
            rows, meta = xfoil(executable, output / case.identifier, case, foil, np.asarray(POLAR_ANGLES))
            cases.append(dict(foil=section, reynolds=reynolds, start_s=case_start, end_s=perf_counter(),
                              rows=rows, **meta))
    return dict(start_s=start, end_s=perf_counter(), cases=cases)


def write(destination, data):
    with destination.open("x", encoding="utf-8") as stream:
        record(stream, **data)


def suite(avl, xfoil, decks, output, sections=SECTION_FILES):
    output.mkdir()
    stop = Event()
    sampler = Thread(target=monitor, args=(output / "memory.jsonl", stop, .20), daemon=True)
    sampler.start()
    # The coordinating thread and Python worker infer one thread for each math pool.
    # Only the AVL subprocess overrides this to the same four CPUs in both modes.
    startup = dict(utc=utc_now(), avl_sha256=digest(avl), xfoil_sha256=digest(xfoil),
                   roster_sha256=digest(decks / "manifest.json"), affinity=sorted(os.sched_getaffinity(0)),
                   polar_sections=sections, avl_blas_threads=4, polar_worker_count=1, python_math_threads=1)
    try:
        with (output / "trials.jsonl").open("x", encoding="utf-8") as stream:
            record(stream, event="suite", **startup)
            with ThreadPoolExecutor(max_workers=2) as executor:
                for repeat, order in enumerate((("cpu", "gpu"), ("gpu", "cpu"), ("cpu", "gpu"), ("gpu", "cpu"))):
                    for backend in order:
                        name = f"{repeat}-{backend}"
                        trial = output / name
                        trial.mkdir()
                        submitted = perf_counter()
                        submitted_at = utc_now()
                        avl_future = executor.submit(avl_replay, avl, backend, decks, trial / "avl",
                                                     (("A", "A", ALPHAS),))
                        polar_future = executor.submit(section_polars, xfoil, decks, trial / "polars", sections)
                        avl_result = avl_future.result()
                        polar_result = polar_future.result()
                        write(trial / "result.json", dict(avl=avl_result, polars=polar_result))
                        published = perf_counter()
                        record(stream, event="trial", name=name, backend=backend, submitted_utc=submitted_at,
                               published_utc=utc_now(), submit_s=submitted, publish_s=published,
                               wall_s=published - submitted, process_state="cold" if repeat == 0 else "warm",
                               avl=avl_result, polars=polar_result)
                        print(f"{name}: {published - submitted:.3f} s", flush=True)
    finally:
        stop.set()
        sampler.join()


def recovery(avl, stock, decks, output):
    output.mkdir()
    cases = [
        ("stock-a", stock, "stock", (("A", "A", (4,)),)),
        ("stock-b", stock, "stock", (("B", "B", (4,)),)),
        *((f"{mode}-{name}", avl, mode, blocks)
          for mode in ("cpu", "gpu") for name, blocks in (
              ("fresh-a", (("A", "A", (4,)),)), ("fresh-b", (("B", "B", (4,)),)),
              ("aba", (("A", "A", (4,)), ("B", "B", (4,)), ("A-return", "A", (4,)))),
              ("failed", (("A", "A", (4, None, 4)),)),
          )),
    ]
    with (output / "replays.jsonl").open("x", encoding="utf-8") as stream:
        for key, executable, backend, blocks in cases:
            started = perf_counter()
            result = avl_replay(executable, backend, decks, output / key, blocks)
            record(stream, name=key, backend=backend, started_s=started, completed_s=perf_counter(), **result)
            print(key, result["process_status"], [row["status"] for row in result["avl_states"]], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    prepare_parser = commands.add_parser("prepare")
    prepare_parser.add_argument("archive", type=lambda value: Path(value).resolve(strict=True))
    prepare_parser.add_argument("decks", type=lambda value: Path(value).resolve())
    for name, participant in (("suite", "xfoil"), ("recovery", "stock")):
        run_parser = commands.add_parser(name)
        for argument in ("avl", participant, "decks"):
            run_parser.add_argument(argument, type=lambda value: Path(value).resolve(strict=True))
        run_parser.add_argument("output", type=lambda value: Path(value).resolve())
        if name == "suite":
            run_parser.add_argument("--extended-polars", action="store_true")
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.archive, args.decks)
    elif args.action == "suite":
        suite(args.avl, args.xfoil, args.decks, args.output,
              EXTENDED_SECTION_FILES if args.extended_polars else SECTION_FILES)
    else:
        recovery(args.avl, args.stock, args.decks, args.output)


if __name__ == "__main__":
    main()
