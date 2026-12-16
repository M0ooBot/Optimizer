"""Run and replay the isolated fresh-process VELSUM experiment."""

from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
import difflib
import json
from math import isfinite
import os
from pathlib import Path
import re
import shlex
import shutil
from statistics import median
import subprocess
from time import monotonic

from tools.fw_m5_avl_pivots import FIXTURES, OUTPUTS, digest, snapshot, write_json
from tools.fw_successor_benchmark import SOURCE_AVL_SHA256

THREADS = dict.fromkeys(("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"), "1")
INPUTS = ("airplane.avl", "commands.txt")
CPU = 16
FACTORS = "Factoring normalwash AIC matrix"


def patch(source):
    before, start, routine = source.partition("      SUBROUTINE VELSUM\n")
    if not start:
        raise ValueError("Missing VELSUM")
    declaration, opening, loops = routine.partition("      DO I = 1, NVOR\n")
    obsolete, end, body = loops.partition("C--- velocity contribution from body sources and doublets\n")
    if not opening or not end or obsolete.count("WC_GAM(K,I,J)") != 4:
        raise ValueError("Unexpected VELSUM source")
    channels = (
        ("VC", "VV", "", "GAM(J)"),
        ("VC_U", "VV_U", "NUMAX", "GAM_U(J,N)"),
        ("VC_D", "VV_D", "NCONTROL", "GAM_D(J,N)"),
        ("VC_G", "VV_G", "NDESIGN", "GAM_G(J,N)"),
    )
    lines = [
        "C     Visit J in ascending order for every target and channel.",
        "      DO IB = 1, NVOR, 64",
        "        IEND = MIN(IB+63,NVOR)",
    ]
    for accumulating in (False, True):
        depth = 8
        if accumulating:
            lines.append("        DO J = 1, NVOR")
            depth += 2
        lines.extend((" " * depth + "DO I = IB, IEND", " " * (depth + 2) + "DO K = 1, 3"))
        depth += 4
        indent = " " * depth
        if accumulating:
            lines.extend((indent + "AC = WC_GAM(K,I,J)", indent + "AV = WV_GAM(K,I,J)"))
        for control, vortex, count, circulation in channels:
            channel_indent = indent
            index = "K,I"
            if count:
                lines.append(indent + f"DO N = 1, {count}")
                channel_indent += "  "
                index += ",N"
            for name, coefficient in ((control, "AC"), (vortex, "AV")):
                target = f"{name}({index})"
                value = f"{target} + {coefficient}*{circulation}" if accumulating else "0.0"
                lines.append(channel_indent + f"{target} = {value}")
            if count:
                lines.append(indent + "ENDDO")
        for level in range(depth - 2, 6, -2):
            lines.append(" " * level + "ENDDO")
    lines.append("      ENDDO")
    if any(len(line) > 72 for line in lines):
        raise ValueError("Generated fixed-format line exceeds 72 characters")
    return before + start + declaration + "\n".join(lines) + "\n" + opening + "        DO K = 1, 3\n" + end + body


def build(stock_build, output):
    output.mkdir()
    bin_dir = stock_build / "AVL3.52rel09032025/bin"
    stock = bin_dir / "avl"
    installed = Path(shutil.which("avl")).resolve()
    if digest(stock) != SOURCE_AVL_SHA256 or digest(installed) != SOURCE_AVL_SHA256:
        raise ValueError("Unexpected stock executable")
    log = stock_build / "avl.log"
    commands = log.read_text().splitlines()
    compile_line, = (line for line in commands if line.startswith("gfortran-16 -c ") and line.endswith("../src/asetup.f"))
    link_line, = (line for line in commands if line.startswith("gfortran-16 -o avl "))
    original = (bin_dir / "../src/asetup.f").read_text()
    modified = patch(original)
    src, obj, candidate = (output / name for name in ("asetup.f", "asetup.o", "avl"))
    src.write_text(modified)
    (output / "velsum.diff").write_text("".join(difflib.unified_diff(
        original.splitlines(keepends=True), modified.splitlines(keepends=True),
        fromfile="stock/src/asetup.f", tofile="private/src/asetup.f")))
    compile_cmd = shlex.split(compile_line)[:-1] + ["-I", "../src", str(src), "-o", str(obj)]
    link_cmd = shlex.split(link_line)
    link_inputs = {item: digest(bin_dir / item) for item in link_cmd[3:] if item.endswith((".o", ".a"))}
    index = link_cmd.index("asetup.o")
    link_cmd[index] = str(obj)
    link_cmd[2] = str(candidate)
    with (output / "compiler.log").open("wb") as stream:
        for command in (compile_cmd, link_cmd):
            subprocess.run(command, cwd=bin_dir, stdout=stream, stderr=subprocess.STDOUT, check=True)
    write_json(output / "build.json", dict(
        stock=digest(stock), private=digest(candidate), source=digest(src), object=digest(obj),
        stock_archive=digest(stock_build / "avl3.52.tgz"), stock_build_log=digest(log), link_inputs=link_inputs,
        compile=compile_cmd, link=link_cmd, compiler=subprocess.check_output(
            [compile_cmd[0], "--version"], text=True).splitlines()[0],
        libraries=subprocess.check_output(["ldd", candidate], text=True),
    ))
    return stock, candidate


def diagnostics(folder):
    output = (folder / "stdout.txt").read_text()
    lines = [line.strip() for line in output.splitlines()
             if re.search(r"CDCL:|warning|error|converg|singular", line, re.IGNORECASE)]
    return dict(stderr=digest(folder / "stderr.txt"), lines=lines, factorizations=output.count(FACTORS))


def invoke(folder, reference, binary, cpu):
    folder.mkdir()
    for name in (*INPUTS, *(p.name for p in reference.glob("airplane.avl.af*"))):
        shutil.copyfile(reference / name, folder / name)
    snapshot(folder / "host-before.txt")
    command = ["/usr/bin/time", "-v", "-o", "time.txt", "taskset", "-c", str(cpu), str(binary), "airplane.avl"]
    start = datetime.now(timezone.utc).isoformat()
    began = monotonic()
    with (folder / "commands.txt").open("rb") as stdin, (folder / "stdout.txt").open("wb") as stdout, (
        folder / "stderr.txt"
    ).open("wb") as stderr:
        result = subprocess.run(command, stdin=stdin, stdout=stdout, stderr=stderr, cwd=folder,
                                env=os.environ | THREADS)
    elapsed = monotonic() - began
    snapshot(folder / "host-after.txt")
    write_json(folder / "run.json", dict(start=start, elapsed=elapsed, exit=result.returncode,
                                        binary=digest(binary), cpu=cpu, threads=THREADS))
    return check_case(folder, reference, digest(binary))


def check_case(folder, reference, expected_binary):
    record = json.loads((folder / "run.json").read_text())
    for name in (*INPUTS, *OUTPUTS, *(p.name for p in reference.glob("airplane.avl.af*"))):
        if digest(folder / name) != digest(reference / name):
            raise ValueError(f"{folder.name} differs from the archived {name}")
    observed = diagnostics(folder)
    if (record["exit"] != 0 or record["binary"] != expected_binary or observed["factorizations"] != 1
            or observed != diagnostics(reference) or record["threads"] != THREADS):
        raise ValueError(f"{folder.name} failed process, factorization or diagnostic parity")
    timing = (folder / "time.txt").read_text()
    rss = re.search(r"Maximum resident set size \(kbytes\): (\d+)", timing)
    command = re.search(r'Command being timed: "taskset -c 16 (\S+/avl) airplane\.avl"', timing)
    elapsed = record["elapsed"]
    if (record["cpu"] != CPU or not command or not rss or int(rss[1]) <= 0
            or not isfinite(elapsed) or elapsed <= 0 or not timing.rstrip().endswith("Exit status: 0")):
        raise ValueError(f"{folder.name} has invalid CPU, elapsed, memory or native exit evidence")
    return dict(seconds=elapsed, rss_kib=int(rss[1]), cpu=record["cpu"])


def order(pair):
    return ("stock", "private") if pair % 2 == 0 else ("private", "stock")


def sample(root, case, pair, arm):
    return root / f"{case}-{pair}-{arm}"


def replay(root):
    metadata = json.loads((root / "build/build.json").read_text())
    if metadata["stock"] != SOURCE_AVL_SHA256:
        raise ValueError("Wrong stock binary in evidence")
    previous_end = None
    for pair in range(4):
        for case in FIXTURES:
            for arm in order(pair):
                captured = json.loads((sample(root, case, pair, arm) / "run.json").read_text())
                start = datetime.fromisoformat(captured["start"])
                if previous_end is not None and start < previous_end:
                    raise ValueError(f"Out-of-order or overlapping VELSUM sample: {case}, {pair}, {arm}")
                previous_end = start + timedelta(seconds=captured["elapsed"])
    rows = []
    for case in FIXTURES:
        reference = root / "reference" / case
        for pair in range(4):
            stock, private = (check_case(sample(root, case, pair, arm), reference, metadata[arm])
                              for arm in ("stock", "private"))
            rows.append(dict(case=case, pair=pair, stock=stock, private=private,
                             reduction=1 - private["seconds"] / stock["seconds"],
                             rss_ratio=private["rss_kib"] / stock["rss_kib"]))
    warm = [row for row in rows if row["pair"]]
    by_case = {case: median(row["reduction"] for row in warm if row["case"] == case) for case in FIXTURES}
    overall = median(row["reduction"] for row in warm)
    eligible = (overall >= .10 and min(by_case.values()) >= .05
                and min(row["reduction"] for row in rows) > -.05
                and max(row["rss_ratio"] for row in rows) <= 1.05)
    return dict(eligible=eligible, warm_median=overall, case_medians=by_case, rows=rows)


def run(stock_build, fixtures, output, cpu):
    output.mkdir()
    binaries = dict(zip(("stock", "private"), build(stock_build, output / "build"), strict=True))
    for case in FIXTURES:
        ref = output / "reference" / case
        ref.mkdir(parents=True)
        archived = fixtures / case
        for name in (*INPUTS, *OUTPUTS, "stdout.txt", "stderr.txt", *(p.name for p in archived.glob("airplane.avl.af*"))):
            shutil.copyfile(archived / name, ref / name)
    for pair in range(4):
        for case in FIXTURES:
            ref = output / "reference" / case
            for arm in order(pair):
                folder = sample(output, case, pair, arm)
                measured = invoke(folder, ref, binaries[arm], cpu)
                print(folder.name, measured, flush=True)
    report = replay(output)
    write_json(output / "report.json", report)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    run_args = modes.add_parser("run")
    run_args.add_argument("stock_build", type=Path)
    run_args.add_argument("fixtures", type=Path)
    run_args.add_argument("output", type=Path)
    run_args.add_argument("--cpu", type=int, choices=(CPU,), default=CPU)
    replay_args = modes.add_parser("replay")
    replay_args.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.mode == "run":
        run(args.stock_build.resolve(), args.fixtures.resolve(), args.output.resolve(), args.cpu)
    else:
        print(json.dumps(replay(args.output), indent=2))
