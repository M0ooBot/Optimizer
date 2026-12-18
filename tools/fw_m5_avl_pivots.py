"""Private AVL 3.52 thickness pivot experiment. Run and compare offline native evidence."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import file_digest
import difflib
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
from time import monotonic, sleep

from tools.fw_successor_benchmark import SOURCE_AVL_SHA256

FIXTURES = ("trim-repeat", "roll-positive", "roll-negative")
ORDERS = {
    "forward": (*FIXTURES, "trim-repeat", "roll-positive"),
    "reverse": (*reversed(FIXTURES), "roll-negative", "trim-repeat"),
}
TRANSITION = (("base", "fixed-trim"), ("shifted", "fixed-trim"), ("shifted", "roll-positive"),
              ("shifted", "roll-negative"), ("base", "fixed-trim"))
OUTPUTS = ("totals.txt", "stability.txt", "body.txt", "strips.txt", "cpoml.dat")
SHIFT = (.018, .007, -.012)
MARKER = "finished.run"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")


def patch_pivots(text):
    before, token, body = text.partition("      SUBROUTINE CPTHK\n")
    local, end, after = body.partition("      END ! CPTHK")
    dimension = "      DIMENSION RHS(NCMAX), WORK(NCMAX)\n"
    if not token or not end or local.count("IAPIV") != 2 or local.count(dimension) != 1:
        raise ValueError("Unrecognized AVL 3.52 CPTHK routine")
    local = local.replace("IAPIV", "ITHKPIV").replace(dimension, dimension + "      INTEGER ITHKPIV(NCMAX)\n")
    return before + token + local + end + after


def build(stock_build, output):
    output.mkdir()
    binary = stock_build / "AVL3.52rel09032025/bin"
    original, installed = binary / "avl", Path(shutil.which("avl")).resolve()
    if {digest(original), digest(installed)} != {SOURCE_AVL_SHA256}:
        raise ValueError("Original and installed AVL must match the frozen stock identity")
    log = stock_build / "avl.log"
    lines = log.read_text().splitlines()
    compile_line, = [line for line in lines if line.startswith("gfortran-16 -c ") and line.endswith("../src/aoml.f")]
    link_line, = [line for line in lines if line.startswith("gfortran-16 -o avl ")]
    unmodified = (binary / "../src/aoml.f").read_text()
    modified = patch_pivots(unmodified)
    (output / "thickness-pivots.diff").write_text("".join(difflib.unified_diff(
        unmodified.splitlines(keepends=True), modified.splitlines(keepends=True),
        fromfile="stock/src/aoml.f", tofile="private/src/aoml.f")))
    source = output / "aoml.f"
    source.write_text(modified)
    obj = output / "aoml.o"
    candidate = output / "avl"
    compile_args = shlex.split(compile_line)[:-1] + ["-I", "../src", str(source), "-o", str(obj)]
    link = shlex.split(link_line)
    link_args = [*link[:2], str(candidate), *(str(obj) if item == "aoml.o" else item for item in link[3:])]
    with (output / "build.log").open("wb") as stream:
        for cmd in (compile_args, link_args):
            subprocess.run(cmd, cwd=binary, stdout=stream, stderr=subprocess.STDOUT, check=True)
    build_inputs = {item: digest(binary / item) for item in link[3:] if item.endswith((".a", ".o"))}
    write_json(output / "build.json", dict(source_archive=digest(stock_build / "avl3.52.tgz"),
                                          build_log=digest(log), stock=digest(original),
                                          patch_source=digest(source), candidate=digest(candidate),
                                          object_sha256=digest(obj), link_inputs=build_inputs,
                                          compiler=subprocess.check_output([link[0], "--version"], text=True).splitlines()[0],
                                          commands=[compile_args, link_args], libraries=subprocess.check_output(
                                              ["ldd", candidate], text=True)))
    return original, candidate


def now():
    return datetime.now(timezone.utc).isoformat()


def snapshot(path):
    with path.open("w") as stream:
        stream.write(now() + "\n" + Path("/proc/loadavg").read_text())
        stream.write(subprocess.check_output(["ps", "-eo", "pid,psr,pcpu,rss,comm",
                                              "--sort=-pcpu"], text=True))


def fixture_input(source, output):
    output.mkdir()
    lattice = (source / "trim-repeat/airplane.avl").read_text()
    for kind in ("base", "shifted"):
        folder = output / kind
        folder.mkdir()
        if kind == "shifted":
            rows = lattice.splitlines(keepends=True)
            index = rows.index("#Xref    Yref    Zref\n") + 1
            base = list(map(float, rows[index].split()))
            rows[index] = " ".join(str(a + b) for a, b in zip(base, SHIFT, strict=True)) + "\n"
            lattice = "".join(rows)
        (folder / "airplane.avl").write_text(lattice)
    for file in sorted((source / "trim-repeat").glob("airplane.avl.af*")):
        for case in FIXTURES:
            if digest(source / case / file.name) != digest(file):
                raise ValueError(f"Archived contour differs across cases: {file.name}")
        shutil.copyfile(file, output / file.name)
    for case in FIXTURES:
        if digest(source / case / "airplane.avl") != digest(output / "base/airplane.avl"):
            raise ValueError(f"Archived lattice differs for {case}")
        shutil.copyfile(source / case / "commands.txt", output / f"{case}.txt")


def state_commands(inputs, kind, case, *, change_reference=False):
    commands = (inputs / f"{case}.txt").read_text().split("m\nmn 0\n", 1)[1].split("\nx\n", 1)[0]
    if kind == "shifted" and case.startswith("roll-"):
        sign = 1 if case == "roll-positive" else -1
        commands = commands.replace("r r 0.0", f"r r {sign * .07}")
    reference = ""
    if change_reference:
        lattice = (inputs / kind / "airplane.avl").read_text().splitlines()
        xyz = lattice[lattice.index("#Xref    Yref    Zref") + 1].split()
        reference = "re\n" + "".join(f"{axis}\n{value}\n" for axis, value in zip("xyz", xyz, strict=True)) + "\n"
    commands = "m\nmn 0\n" + commands
    return reference + "i\n" + commands + "\ni\nx\nmrf\n" + (
        f"ft totals.txt\nfsb body.txt\nst stability.txt\nfs strips.txt\ncpom\ns\n{MARKER}\n")


def run_process(root, inputs, name, binary, cpu, kind, sequence):
    folder = root / name
    folder.mkdir()
    for file in sorted(inputs.glob("airplane.avl.af*")):
        (folder / file.name).symlink_to(file)
    (folder / "airplane.avl").symlink_to(inputs / kind / "airplane.avl")
    start = now()
    profile = dict(name=name, cpu=cpu, kind=kind, binary=digest(binary), start=start, states=[])
    prefix = "plop\ng\n\noper\no\nr\n\n"
    argv = ["/usr/bin/time", "-v", "-o", "time.txt", "taskset", "-c", str(cpu), binary, "airplane.avl"]
    environment = os.environ | {name: "1" for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")}
    with (folder / "stdout.txt").open("wb") as out, (folder / "stderr.txt").open("wb") as err, (
        folder / "commands.txt"
    ).open("w") as transcript:
        process = subprocess.Popen(argv, cwd=folder, stdin=subprocess.PIPE, stdout=out, stderr=err,
                                   text=True, env=environment, start_new_session=True)

        def send(commands):
            transcript.write(commands)
            transcript.flush()
            process.stdin.write(commands)
            process.stdin.flush()

        try:
            send(prefix)
            current_kind = kind
            for index, point in enumerate(sequence, 1):
                reference_kind, case = (kind, point) if isinstance(point, str) else point
                began = monotonic()
                stage = folder / f"{index:02d}-{case}"
                stage.mkdir()
                send(state_commands(inputs, reference_kind, case, change_reference=reference_kind != current_kind))
                current_kind = reference_kind
                stop = began + 300
                marker = folder / MARKER
                # Run-file write follows the closed CPOML stream. Its terminal blank
                # line arrives before the next interactive menu waits for a command.
                while process.poll() is None and not (marker.exists() and marker.stat().st_size):
                    if monotonic() >= stop:
                        raise TimeoutError(f"AVL did not complete {case}")
                    sleep(.03)
                for filename in (*OUTPUTS, MARKER):
                    (folder / filename).replace(stage / filename)
                profile["states"].append(dict(case=case, kind=reference_kind, dir=stage.name, seconds=monotonic() - began))
            send("\nquit\n")
            profile["exit"] = process.wait(timeout=15)
        except Exception as error:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            profile.update(exit=process.wait(), failure=str(error))
        finally:
            process.stdin.close()
    profile.update(finish=now(), requested_states=list(sequence))
    write_json(folder / "run.json", profile)
    return profile


def run_many(output, inputs, jobs, cpus):
    with ThreadPoolExecutor(len(cpus)) as threads:
        for offset in range(0, len(jobs), len(cpus)):
            futures = [threads.submit(run_process, output, inputs, name, binary, cpu, kind, sequence)
                       for cpu, (name, binary, kind, sequence) in zip(cpus, jobs[offset:])]
            for future in futures:
                result = future.result()
                print(result["name"], result["exit"], flush=True)


def run(stock_build, fixtures, output, cpus):
    output.mkdir()
    snapshot(output / "host-before.txt")
    stock, private = build(stock_build, output / "build")
    fixtures_output = output / "inputs"
    fixture_input(fixtures, fixtures_output)
    fresh = [(f"fresh-{name}-{kind}-{case}", binary, kind, (case,))
             for kind in ("base", "shifted") for case in FIXTURES
             for name, binary in (("stock", stock), ("private", private))]
    run_many(output, fixtures_output, fresh, cpus)
    # Do not run gated reuse if the isolated change perturbs fresh evidence.
    for _, _, kind, (case,) in fresh[::2]:
        left, right = (output / f"fresh-{name}-{kind}-{case}" / f"01-{case}" for name in ("stock", "private"))
        if any(not (left / file).exists() or not (right / file).exists()
               or digest(left / file) != digest(right / file) for file in OUTPUTS):
            break
    else:
        reused = [(f"reused-{name}-{kind}-{order}", binary, kind, sequence)
                  for kind in ("base", "shifted") for order, sequence in ORDERS.items()
                  for name, binary in (("stock", stock), ("private", private))]
        run_many(output, fixtures_output, reused, cpus)
    snapshot(output / "host-after.txt")


def transfer(stock_build, fixtures, output, cpus):
    stock = stock_build / "AVL3.52rel09032025/bin/avl"
    private = output / "build/avl"
    metadata = json.loads((output / "build/build.json").read_text())
    if digest(stock) != metadata["stock"] or digest(private) != metadata["candidate"]:
        raise ValueError("Transfer inputs must match the original native experiment executables")
    inputs = output / "inputs"
    if digest(fixtures / "fixed-trim/airplane.avl") != digest(inputs / "base/airplane.avl"):
        raise ValueError("Archived fixed trim uses a different lattice")
    shutil.copyfile(fixtures / "fixed-trim/commands.txt", inputs / "fixed-trim.txt")
    snapshot(output / "transfer-host-before.txt")
    fresh = [(f"fresh-{name}-{kind}-fixed-trim", binary, kind, ("fixed-trim",))
             for kind in ("base", "shifted") for name, binary in (("stock", stock), ("private", private))]
    run_many(output, inputs, fresh, cpus)
    run_many(output, inputs, [(f"transition-{name}", binary, "base", TRANSITION)
                              for name, binary in (("stock", stock), ("private", private))], cpus)
    snapshot(output / "transfer-host-after.txt")

def rolling_correction(stock_build, original, output, cpus):
    output.mkdir()
    snapshot(output / "host-before.txt")
    shutil.copytree(original / "build", output / "build")
    shutil.copytree(original / "inputs", output / "inputs")
    inputs = output / "inputs"
    stock = stock_build / "AVL3.52rel09032025/bin/avl"
    private = output / "build/avl"
    metadata = json.loads((output / "build/build.json").read_text())
    if digest(stock) != metadata["stock"] or digest(private) != metadata["candidate"]:
        raise ValueError("Rolling correction requires the original verified executables")
    fresh = [(f"fresh-{name}-shifted-{case}", binary, "shifted", (case,))
             for case in ("roll-positive", "roll-negative")
             for name, binary in (("stock", stock), ("private", private))]
    run_many(output, inputs, fresh, cpus)
    for case in ("roll-positive", "roll-negative"):
        left, right = (output / f"fresh-{name}-shifted-{case}" / f"01-{case}" for name in ("stock", "private"))
        if any(not (left / file).exists() or not (right / file).exists()
               or digest(left / file) != digest(right / file) for file in OUTPUTS):
            raise ValueError("Fresh rolling parity failed")
    run_many(output, inputs, [(f"reused-{name}-shifted-{order}", binary, "shifted", sequence)
                              for order, sequence in ORDERS.items()
                              for name, binary in (("stock", stock), ("private", private))]
             + [(f"transition-{name}", binary, "base", TRANSITION)
                for name, binary in (("stock", stock), ("private", private))], cpus)
    snapshot(output / "host-after.txt")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_build", type=Path)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cpus", type=int, nargs="+", required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--transfer-only", action="store_true")
    group.add_argument("--rolling-correction", type=Path, metavar="EARLIER_OUTPUT")
    args = parser.parse_args()
    if not args.cpus or len(set(args.cpus)) != len(args.cpus) or not set(args.cpus) <= os.sched_getaffinity(0):
        parser.error("Supply unique available Linux CPUs")
    if args.rolling_correction is not None:
        rolling_correction(args.stock_build.resolve(), args.rolling_correction.resolve(),
                           args.output.resolve(), args.cpus)
    elif args.transfer_only:
        transfer(args.stock_build.resolve(), args.fixtures.resolve(), args.output.resolve(), args.cpus)
    else:
        run(args.stock_build.resolve(), args.fixtures.resolve(), args.output.resolve(), args.cpus)


if __name__ == "__main__":
    main()
