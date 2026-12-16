"""Check isolated M9 VELSUM builds and replay the retained numerical evidence."""

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
import gzip
from hashlib import file_digest
from io import BytesIO
import json
from math import isfinite
import os
from pathlib import Path
import re
import shutil
import signal
from statistics import median
import subprocess
import tarfile
from time import monotonic

HERE = Path(__file__).resolve().parent
M2 = HERE.parent.parent / "m2"
M2_ARCHIVE = "8049a7e626ce70a49aad25f52b572b34b3e08f01aae619cff94f274ea12a2932"
M2_MANIFEST = "e3c8e18553a89f4317f9e02a2e5d5efc2b7948145053c6f98d93c517b6778fce"
PRIVATE_SOURCE = "4ccbb287a3864e7da5c35227814bb6d86ffe4cdf8323e8d6454affc50fc3f1a1"
COMPILER = "/usr/bin/gfortran-16"
COMPILER_VERSION = ("GNU Fortran (Ubuntu 16-20260322-1ubuntu1.1) 16.0.1 20260322 "
                    "(experimental) [trunk r16-8246-g569ace1fa50]")
FLAGS = ("-O", "-fomit-frame-pointer", "-fdefault-real-8", "-fallow-argument-mismatch")
ARCHIVED = ("trim-repeat", "roll-positive", "roll-negative")
PUBLIC = ("offset-positive", "offset-negative")
ARMS = ("stock", "private")
OUTPUTS = ("totals.txt", "body.txt", "stability.txt", "strips.txt", "cpoml.dat")
INPUTS = ("airplane.avl", "commands.txt")
STDIO = ("stdout.txt", "stderr.txt")
PUBLIC_EXTRA = ("body-derivatives.txt",)
OPTIONAL_STARTUP = {
    "Mass file  airplane.mass  open error": ("airplane.mass", "Internal mass defaults used"),
    "Run case file  airplane.run  open error": ("airplane.run", "Internal run case defaults used"),
}
FACTORS = "Factoring normalwash AIC matrix"
THREADS = dict.fromkeys(("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
                         "BLIS_NUM_THREADS", "GOTO_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                         "VECLIB_MAXIMUM_THREADS"), "1")
HOST_FILES = (
    Path("/proc/loadavg"), Path("/proc/pressure/cpu"), Path("/proc/pressure/memory"),
    Path("/proc/pressure/io"), Path("/proc/meminfo"), Path("/proc/stat"),
)
REAL = r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[EeDd][-+]?\d+)?"
TRIM = re.compile(rf"^\s*\d+(?:\s+{REAL}){{7}}\s*$")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def put(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def get(path):
    return json.loads(path.read_text(encoding="utf-8"))


def now():
    return datetime.now(timezone.utc).isoformat()


def is_input(name):
    return name in INPUTS or re.fullmatch(r"airplane\.avl\.af\d+", name)


def fixture_groups(entries):
    groups = {}
    for case in ARCHIVED:
        prefix = f"stock/{case}/"
        groups[case] = {
            name.removeprefix(prefix): row for name, row in entries.items()
            if name.startswith(prefix)
            and (is_input(name.removeprefix(prefix)) or name.removeprefix(prefix) in (*OUTPUTS, *STDIO))
        }
        require(set((*INPUTS, *STDIO, *OUTPUTS)) <= groups[case].keys(), f"Incomplete M2 manifest for {case}")
    return groups


def m2_manifest():
    path = M2 / "avl-evidence-manifest.json.gz"
    require(digest(path) == M2_MANIFEST, "M2 manifest hash differs from the pinned archive")
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)["files"]


def prepare_references(destination):
    archive = M2 / "avl-evidence.tar.gz"
    require(digest(archive) == M2_ARCHIVE, "M2 raw archive hash differs from the pinned archive")
    groups = fixture_groups(m2_manifest())
    for case in ARCHIVED:
        (destination / case).mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as bundle:
        for case, fixtures in groups.items():
            for name in fixtures:
                member = bundle.getmember(f"stock/{case}/{name}")
                with bundle.extractfile(member) as source, (destination / case / name).open("xb") as target:
                    shutil.copyfileobj(source, target)
    check_references(destination)


def check_references(destination):
    for case, fixtures in fixture_groups(m2_manifest()).items():
        observed = {file.name: digest(file) for file in (destination / case).iterdir()}
        require(observed == {name: row["sha256"] for name, row in fixtures.items()},
                f"M2 {case} raw reference parity failed")


def setup_paths(args):
    stock_source = args.build / "AVL3.52rel09032025/src/asetup.f"
    private_source = args.build / "velocity/asetup.f"
    paths = dict(stock=args.build / "stock/avl", private=args.build / "velocity/avl")
    ids = {name: digest(binary) for name, binary in paths.items()}
    require(ids == dict(stock=args.stock_sha, private=args.private_sha), "Build binary hash differs from handoff")
    require(ids["stock"] != ids["private"], "Both arms resolve to the same executable")
    stock_record = m2_manifest()["build-kit/AVL3.52rel09032025/src/asetup.f"]
    require(digest(stock_source) == stock_record["sha256"], "Stock asetup.f differs from M2 source")
    require(digest(private_source) == PRIVATE_SOURCE, "Private asetup.f differs from the M5 patched source")
    require(args.cpu in os.sched_getaffinity(0), "Selected CPU is unavailable")
    return paths, ids, stock_source, private_source


def kernel_routine(path, name):
    text = path.read_text(encoding="ascii")
    start = "      SUBROUTINE VELSUM\n"
    end = "      END ! VELSUM"
    _, found_start, remaining = text.partition(start)
    routine, found_end, _ = remaining.partition(end)
    includes = "      use avl_heap_inc\n      INCLUDE 'AVL.INC'\n"
    require(found_start and found_end and routine.startswith(includes), "Unexpected VELSUM source boundaries")
    return f"      SUBROUTINE {name}\n      USE KERNEL_STATE\n" + routine.removeprefix(includes) + end + "\n"


def run_kernel(destination, stock_source, private_source, cpu):
    destination.mkdir()
    shutil.copyfile(HERE / "kernel.f90", destination / "kernel.f90")
    stock = kernel_routine(stock_source, "VELSUM_STOCK")
    private = kernel_routine(private_source, "VELSUM_PRIVATE")
    reverse_from, reverse_to = "        DO J = 1, NVOR\n", "        DO J = NVOR, 1, -1\n"
    require(private.count(reverse_from) == 1, "Unexpected private source loop")
    reversed_source = private.replace("VELSUM_PRIVATE", "VELSUM_REVERSE").replace(reverse_from, reverse_to)
    (destination / "velsum.f").write_text(stock + private + reversed_source, encoding="ascii")
    compiler = subprocess.check_output([COMPILER, "--version"], text=True).splitlines()[0]
    require(compiler == COMPILER_VERSION, "Kernel toolchain differs from M5")
    commands = [
        [COMPILER, *FLAGS, "kernel.f90", "velsum.f", "-o", "kernel-check"],
        ["taskset", "-c", str(cpu), "./kernel-check"],
    ]
    put(destination / "protocol.json", dict(compiler=compiler, commands=commands,
                                            stock_source=digest(stock_source), private_source=digest(private_source)))
    for command, stem in zip(commands, ("compile", "kernel"), strict=True):
        with (destination / f"{stem}.stdout").open("xb") as out, (destination / f"{stem}.stderr").open("xb") as err:
            result = subprocess.run(command, cwd=destination, env=os.environ | THREADS,
                                    stdout=out, stderr=err, timeout=30)
        put(destination / f"{stem}.json", dict(exit=result.returncode))
        require(result.returncode == 0, f"{stem} exited {result.returncode}")
    (destination / "kernel-check").unlink()
    (destination / "kernel_state.mod").unlink()
    return check_kernel(destination)


def check_kernel(destination):
    for stage in ("compile", "kernel"):
        require(get(destination / f"{stage}.json") == {"exit": 0}, f"{stage} exit gate failed")
    sizes = (1, 63, 64, 65, 129, 1025)
    lines = (destination / "kernel.stdout").read_text(encoding="ascii").splitlines()
    require(len(lines) == 2 * len(sizes) + 1 and lines[-1] == "VELSUM_KERNEL_PASS", "Kernel proof incomplete")
    values = {}
    for index, size in enumerate(sizes):
        matched = re.fullmatch(r"targets=\s*(\d+) bitwise values matched per arm=\s*(\d+)", lines[2 * index])
        reverse = re.fullmatch(r"targets=\s*(\d+) reversed-order bit differences=\s*(\d+)", lines[2 * index + 1])
        expected_matched = 174 * size + (2 if size < max(sizes) else 0)
        expected_reverse = 0 if size == 1 else 144 * size
        require(matched and tuple(map(int, matched.groups())) == (size, expected_matched)
                and reverse and tuple(map(int, reverse.groups())) == (size, expected_reverse),
                f"Missing kernel coverage or order sensitivity for size {size}")
        values[str(size)] = dict(checked_per_arm=expected_matched, reversed_differences=expected_reverse)
    return values


def public_command(case):
    sign = 1 if case == PUBLIC[0] else -1
    return ("plop\ng\n\noper\no\nr\n\nm\nmn 0.035\nv 17.0\nd 1.17\ng 9.81\n\n"
            "a a 4.1\n"
            f"b b {sign * 2.2}\nr r {sign * .047}\np p {sign * -.034}\ny y {sign * .023}\n"
            f"d1 d1 {sign * 5}\nd2 d2 {sign * -3}\nd3 d3 {sign * 4}\n"
            "x\nft totals.txt\nfsb body.txt\nst stability.txt\nsb body-derivatives.txt\nmrf\nfs strips.txt\ncpom\n\nquit\n").encode("ascii")


def prepare_public(destination):
    for case in PUBLIC:
        ref = destination / case
        ref.mkdir(parents=True)
        shutil.copyfile(HERE / "public-wing.avl", ref / INPUTS[0])
        (ref / INPUTS[1]).write_bytes(public_command(case))


def host_sample(cpu):
    cpu_root = Path(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq")
    thermal = Path("/sys/class/thermal")
    files = [*HOST_FILES, cpu_root / "scaling_cur_freq", *sorted(thermal.glob("thermal_zone*/temp"))]
    values = {}
    for file in files:
        if file.is_file():
            try:
                values[str(file)] = file.read_text(encoding="ascii")
            except OSError:
                continue
    listing = subprocess.check_output(["ps", "-eo", "pid,ppid,psr,pcpu,rss,comm", "--sort=-pcpu"], text=True)
    return dict(utc=now(), proc=values, processes=listing.splitlines())


def invoke(destination, ref, binary, sha, cpu):
    destination.mkdir()
    for path in sorted(ref.iterdir()):
        if is_input(path.name):
            shutil.copyfile(path, destination / path.name)
    require(digest(binary) == sha, "AVL executable changed before invocation")
    command = ["/usr/bin/time", "-v", "-o", "time.txt", "taskset", "-c", str(cpu), str(binary), INPUTS[0]]
    put(destination / "attempt.json", dict(cpu=cpu, binary_sha256=sha, threads=THREADS,
                                           operating_points=1, native_invocations=1, retries=0))
    timed_out = False
    with (destination / INPUTS[1]).open("rb") as stdin, (destination / STDIO[0]).open("xb") as stdout, (
        destination / STDIO[1]
    ).open("xb") as stderr, (destination / "host.jsonl").open("x", encoding="utf-8") as telemetry:
        def sample():
            telemetry.write(json.dumps(host_sample(cpu)) + "\n")
            telemetry.flush()

        sample()
        start = now()
        began = monotonic()
        with subprocess.Popen(command, cwd=destination, stdin=stdin, stdout=stdout, stderr=stderr,
                              env=os.environ | THREADS | {"LC_ALL": "C"}, start_new_session=True) as process:
            try:
                while True:
                    try:
                        status = process.wait(timeout=1)
                        break
                    except subprocess.TimeoutExpired:
                        if monotonic() - began >= 180:
                            timed_out = True
                            os.killpg(process.pid, signal.SIGKILL)
                            status = process.wait()
                            break
                        sample()
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
        elapsed = monotonic() - began
        end = now()
        sample()
    put(destination / "native.json", dict(start=start, end=end, seconds=elapsed, exit=status, timeout=timed_out))
    require(digest(binary) == sha, "AVL executable changed during invocation")
    print(f"{destination.name}: exit {status}, {elapsed:.2f} s", flush=True)


def values(line, count):
    data = [float(value) for value in line.split("|", 1)[0].split()]
    require(len(data) == count and all(map(isfinite, data)), "Incomplete or invalid native numeric row")
    return data


def layout(path):
    lines = path.read_text(encoding="ascii").splitlines()
    return lines, [index for index, line in enumerate(lines) if line == "SURFACE"]


def match_number(text, key):
    match = re.search(rf"(?<!\S){re.escape(key)}\s*=\s*({REAL})(?!\S)", text)
    require(match is not None, f"Missing native value {key}")
    value = float(match[1].replace("D", "E").replace("d", "e"))
    require(isfinite(value), f"Nonfinite native value {key}")
    return value


def native_coverage(folder, case):
    totals = (folder / "totals.txt").read_text(encoding="ascii")
    count_strings = ("Surfaces", "Strips", "Vortices")
    surface_count, strip_count, vortex_count = (int(match_number(totals, name)) for name in count_strings)
    strips, strip_headers = layout(folder / "strips.txt")
    pressures, pressure_headers = layout(folder / "cpoml.dat")
    body = (folder / "body.txt").read_text(encoding="ascii")
    derivatives = (folder / "stability.txt").read_text(encoding="ascii")
    require(strips[:2] == ["STRP", "VERSION 1.0"] and pressures[:2] == ["CPOML", "VERSION 1.0"]
            and "Stability-axis derivatives" in derivatives and "Body Axes Strip Forces" in body,
            "Missing strip, CPOML or derivative format")
    require(surface_count == len(strip_headers) == len(pressure_headers) > 0, "Missing native surfaces")
    strip_geometry = []
    row_ids = []
    layouts = []
    for strip, pressure, end in zip(strip_headers, pressure_headers, [*pressure_headers[1:], len(pressures)], strict=True):
        _, chord, span, first = map(int, values(strips[strip + 2], 4))
        require(chord > 0 and span > 0 and (span, chord) == tuple(map(int, values(pressures[pressure + 3], 2)))
                and strips[strip + 1].strip() == pressures[pressure + 1].strip(), "STRP/CPOML layouts differ")
        rows = [values(line, 15) for line in strips[strip + 8:strip + 8 + span]]
        strip_geometry.extend(rows)
        ids = [int(row[0]) for row in rows]
        require(ids == list(range(first, first + span)), "Missing or unordered STRP rows")
        row_ids.extend(ids)
        grid = pressure + 8
        elements = grid + (span + 1) * (chord + 1)
        require(elements < end and pressures[grid - 1].startswith("VERTEX_GRID")
                and pressures[elements].startswith("ELEMENT_CP"), "Missing CPOML grid")
        for row in pressures[grid:elements]:
            values(row, 6)
        data = [row for row in pressures[elements + 1:end] if row.strip()]
        require(len(data) == span * chord, "Missing CPOML pressure elements")
        for row in data:
            values(row, 8)
        layouts.append(dict(surface=strips[strip + 1].strip(), strips=span, chordwise=chord,
                            pressure_elements=len(data), vertices=elements - grid))
    body_rows = [values(line, 16) for line in body.splitlines() if re.match(r"^\s*\d+\s+\S", line)]
    require(row_ids == list(range(1, strip_count + 1)) == [row[0] for row in body_rows]
            and vortex_count == sum(row["pressure_elements"] for row in layouts),
            "STRP/FSB/CPOML coverage disagrees with native totals")
    if case in PUBLIC:
        body_derivatives = (folder / PUBLIC_EXTRA[0]).read_text(encoding="ascii")
        require("Geometry-axis derivatives" in body_derivatives, "Missing public geometry-axis derivatives")
        for variable in ("u", "v", "w", "p", "q", "r", "d01", "d02", "d03"):
            for coefficient in ("CX", "CY", "CZ", "Cl", "Cm", "Cn"):
                match_number(body_derivatives, coefficient + variable)
    for variable in ("a", "b", "p", "q", "r"):
        for label in ("CL", "CY", "Cl", "Cm", "Cn"):
            match_number(derivatives, label + variable)
    controls = ("pitch", "roll") if case in ARCHIVED else ("aileron", "elevator", "rudder")
    state = {key: match_number(totals, key) for key in ("Alpha", "Beta", "pb/2V", "qc/2V", "rb/2V", *controls)}
    if case in PUBLIC:
        sign = 1 if case == PUBLIC[0] else -1
        values_requested = (4.1, sign * 2.2, sign * .047, sign * -.034, sign * .023,
                            sign * 5, sign * -3, sign * 4)
        require(list(state.values()) == list(values_requested), "Public AVL state differs from the signed deck")
        require(surface_count == 5 and strip_count == 34 and vortex_count == 206,
                "Incorrect public deck surface, strip or vortex count")
    elif case == "trim-repeat":
        require(abs(match_number(totals, "CLtot") - .413829350451) < .00001
                and match_number(totals, "Cmtot") == 0 and strip_count == 380 and vortex_count == 4560,
                "Archived trim condition or coverage differs")
    else:
        require((state["Alpha"], state["pitch"], state["roll"]) ==
                (5.0, -2.0, 4.0 if case == "roll-positive" else -4.0)
                and strip_count == 380 and vortex_count == 4560,
                "Archived signed condition or coverage differs")
    for index in range(1, len(controls) + 1):
        for label in ("CL", "CY", "Cl", "Cm", "Cn"):
            match_number(derivatives, f"{label}d{index:02d}")
    area, chord, span = values(strips[3], 3)
    deck = (folder / INPUTS[1]).read_text(encoding="ascii")
    density, speed = [float(re.search(rf"^(?:{code}) ({REAL})$", deck, re.M)[1]) for code in ("d", "v")]
    q = .5 * density * speed ** 2
    reference = values(strips[4], 3)
    strip_loads = []
    strip_moments = []
    for geometry, row in zip(strip_geometry, body_rows, strict=True):
        chord_i, area_i = geometry[4:6]
        load = [q * area_i * component for component in row[8:11]]
        local = [q * area_i * chord_i * component for component in row[11:14]]
        dx, dy, dz = [(xyz - origin) * factor for xyz, origin, factor in
                      zip(row[1:4], reference, (-1, 1, -1), strict=True)]
        fx, fy, fz = load
        arm = (dy * fz - dz * fy, dz * fx - dx * fz, dx * fy - dy * fx)
        strip_loads.append(load)
        strip_moments.append([local_axis + arm_axis for local_axis, arm_axis in zip(local, arm, strict=True)])
    return dict(state=state, surfaces=layouts, strips=strip_count, vortices=vortex_count,
                total_body_force_n=[q * area * match_number(totals, key) for key in ("CXtot", "CYtot", "CZtot")],
                total_body_moment_nm=[q * area * dimension * match_number(totals, key) for dimension, key in
                                      zip((span, chord, span), ("Cltot", "Cmtot", "Cntot"), strict=True)],
                strip_force_body_n=[sum(axis) for axis in zip(*strip_loads)],
                strip_moment_about_reference_body_nm=[sum(axis) for axis in zip(*strip_moments)])


def diagnostics(folder):
    output = (folder / STDIO[0]).read_text(encoding="ascii")
    return dict(stderr=digest(folder / STDIO[1]), factorizations=output.count(FACTORS),
                lines=[line.strip() for line in output.splitlines()
                       if re.search(r"CDCL:|warning|error|converg|singular", line, re.I)],
                trim_history=[line.strip() for line in output.splitlines() if TRIM.fullmatch(line)])


def check_case(folder, reference, sha, cpu, case):
    native = get(folder / "native.json")
    attempt = get(folder / "attempt.json")
    require(native["exit"] == 0 and not native["timeout"] and isfinite(native["seconds"]) and native["seconds"] > 0
            and attempt == dict(cpu=cpu, binary_sha256=sha, threads=THREADS, operating_points=1,
                                native_invocations=1, retries=0), f"{folder.name} failed process evidence")
    timing = (folder / "time.txt").read_text(encoding="ascii")
    rss = re.search(r"Maximum resident set size \(kbytes\): (\d+)", timing)
    require(rss and int(rss[1]) > 0 and timing.rstrip().endswith("Exit status: 0")
            and f"taskset -c {cpu} " in timing, f"{folder.name} invalid GNU time evidence")
    snapshots = [json.loads(line) for line in (folder / "host.jsonl").read_text(encoding="utf-8").splitlines()]
    require(len(snapshots) >= 2 and snapshots[0]["utc"] <= native["start"] <= native["end"] <= snapshots[-1]["utc"],
            f"{folder.name} missing host snapshots")
    inputs = {file.name: digest(file) for file in reference.iterdir() if is_input(file.name)}
    require(inputs == {file.name: digest(file) for file in folder.iterdir() if is_input(file.name)},
            f"{folder.name} inputs differ")
    outputs = (*OUTPUTS, *PUBLIC_EXTRA) if case in PUBLIC else OUTPUTS
    output_hashes = {name: digest(folder / name) for name in (*outputs, *STDIO)}
    require(all((folder / name).stat().st_size > 0 for name in outputs), f"{folder.name} missing native output")
    observed = diagnostics(folder)
    require(observed["factorizations"] == 1, f"{folder.name} did not have one AIC factorization")
    if case in ARCHIVED:
        require(all(output_hashes[name] == digest(reference / name) for name in OUTPUTS)
                and observed == diagnostics(reference), f"{folder.name} differs from M2 native evidence")
        if case == "trim-repeat":
            require(len(observed["trim_history"]) == 4, f"{folder.name} missing trim iterations")
    else:
        stdout = (folder / STDIO[0]).read_text(encoding="ascii")
        fatal_lines = [line for line in observed["lines"] if re.search(r"error|failed|singular", line, re.I)]
        require(Counter(fatal_lines) == Counter(OPTIONAL_STARTUP.keys())
                and all(not (folder / name).exists() and fallback in stdout
                        for name, fallback in OPTIONAL_STARTUP.values()),
                f"{folder.name} unexpected startup or fatal diagnostic")
        require((folder / STDIO[1]).stat().st_size == 0
                and not re.search(r"cannot trim|execute flow calculation first|data not written", stdout, re.I),
                f"{folder.name} public deck failed or emitted stderr")
    warning_counts = dict(Counter(observed.pop("lines")))
    return dict(**native, rss_kib=int(rss[1]), input_sha256=inputs, output_sha256=output_hashes,
                diagnostics=dict(**observed, line_counts=warning_counts), native_evidence=native_coverage(folder, case), host_snapshots=len(snapshots))


def check_public(root, cpu, identities):
    rows = {}
    for case in PUBLIC:
        ref = root / "reference" / case
        captured_fixture = (ref / INPUTS[0]).read_bytes().replace(b"\r\n", b"\n")
        local_fixture = (HERE / "public-wing.avl").read_bytes().replace(b"\r\n", b"\n")
        require((ref / INPUTS[1]).read_bytes() == public_command(case)
                and captured_fixture == local_fixture, "Public fixture differs")
        stock, private = [check_case(root / f"{case}-{arm}", ref, identities[arm], cpu, case) for arm in ARMS]
        require(stock["output_sha256"] == private["output_sha256"], f"{case} public raw output differs")
        require(stock["native_evidence"] == private["native_evidence"], f"{case} public native evidence differs")
        rows[case] = dict(stock=stock, private=private)
    require(rows[PUBLIC[0]]["stock"]["output_sha256"]["totals.txt"] !=
            rows[PUBLIC[1]]["stock"]["output_sha256"]["totals.txt"], "Signed public outputs unexpectedly match")
    return rows


def preflight(args, paths, ids, stock_source, private_source):
    out = args.output
    out.mkdir()
    put(out / "run.json", dict(cpu=args.cpu, executable_sha256=ids, protocol="velsum-isolated-m9-v1"))
    root = out / "preflight"
    root.mkdir()
    kernel = run_kernel(root / "kernel", stock_source, private_source, args.cpu)
    prepare_public(root / "reference")
    for index, case in enumerate(PUBLIC):
        for arm in ARMS if index == 0 else ARMS[::-1]:
            invoke(root / f"{case}-{arm}", root / "reference" / case, paths[arm], ids[arm], args.cpu)
    put(root / "report.json", dict(kernel=kernel, public=check_public(root, args.cpu, ids)))


def finalize_preflight(out):
    """Create the missing report from raw evidence without another native process."""
    run = get(out / "run.json")
    root = out / "preflight"
    report = dict(kernel=check_kernel(root / "kernel"),
                  public=check_public(root, run["cpu"], run["executable_sha256"]))
    put(root / "report.json", report)


def timeline(root, cpu, identities):
    previous_end = None
    for pair in range(4):
        for index, case in enumerate(ARCHIVED):
            for arm in ARMS if (pair + index) % 2 == 0 else ARMS[::-1]:
                ref = root / "reference" / case
                measured = check_case(root / f"{case}-{pair}-{arm}", ref, identities[arm], cpu, case)
                require(previous_end is None or measured["start"] >= previous_end, "Samples overlapped or ran out of order")
                previous_end = measured["end"]
                yield pair, case, arm, measured


def screen_report(root, cpu, identities):
    check_references(root / "reference")
    attempts = {(pair, case, arm): row for pair, case, arm, row in timeline(root, cpu, identities)}
    pairs = []
    for pair in range(4):
        for case in ARCHIVED:
            stock, private = (attempts[pair, case, arm] for arm in ARMS)
            pairs.append(dict(case=case, pair=pair, stock_s=stock["seconds"], private_s=private["seconds"],
                              stock_rss_kib=stock["rss_kib"], private_rss_kib=private["rss_kib"],
                              reduction=1 - private["seconds"] / stock["seconds"],
                              rss_ratio=private["rss_kib"] / stock["rss_kib"]))
    warmed = [row for row in pairs if row["pair"]]
    medians = {case: median(row["reduction"] for row in warmed if row["case"] == case) for case in ARCHIVED}
    overall = median(row["reduction"] for row in warmed)
    worst_reduction = min(row["reduction"] for row in pairs)
    max_rss_ratio = max(row["rss_ratio"] for row in pairs)
    passed = overall >= .10 and all(value >= .05 for value in medians.values()) and worst_reduction > -.05 and max_rss_ratio <= 1.05
    return dict(frozen_isolated_gates_passed=passed, warm_median_reduction=overall, case_median_reduction=medians,
                worst_reduction=worst_reduction, max_rss_ratio=max_rss_ratio, pairs=pairs,
                attempts=[dict(pair=pair, case=case, arm=arm, **row) for (pair, case, arm), row in attempts.items()])


def check_preflight(out, cpu, identities):
    root = out / "preflight"
    observed = dict(kernel=check_kernel(root / "kernel"), public=check_public(root, cpu, identities))
    require(observed == get(root / "report.json"), "Public preflight report differs from the raw evidence")


def screen(args, paths, ids):
    out = args.output
    require(get(out / "run.json") == dict(cpu=args.cpu, executable_sha256=ids, protocol="velsum-isolated-m9-v1"),
            "Screen binary/CPU binding differs from preflight")
    check_preflight(out, args.cpu, ids)
    root = out / "screen"
    root.mkdir()
    prepare_references(root / "reference")
    for pair in range(4):
        for index, case in enumerate(ARCHIVED):
            for arm in ARMS if (pair + index) % 2 == 0 else ARMS[::-1]:
                ref = root / "reference" / case
                destination = root / f"{case}-{pair}-{arm}"
                invoke(destination, ref, paths[arm], ids[arm], args.cpu)
                check_case(destination, ref, ids[arm], args.cpu, case)
    report = screen_report(root, args.cpu, ids)
    put(root / "report.json", report)
    summary = {key: value for key, value in report.items() if key not in ("pairs", "attempts")}
    print(json.dumps(summary, indent=2))
    require(report["frozen_isolated_gates_passed"], "Frozen isolated timing or RSS gate failed")


def inventory(root):
    return {file.relative_to(root).as_posix(): digest(file) for file in sorted(root.rglob("*"))
            if file.is_file() and file != root / "manifest.json"}


def pack(root, destination):
    """Retain all files, storing byte-identical bodies once in the portable tar."""
    root = root.resolve()
    destination = destination.resolve()
    require(not destination.is_relative_to(root), "Archive destination must be outside captured evidence")
    contents = inventory(root)
    seen = {}
    with destination.open("xb") as stream, gzip.GzipFile(
        filename="", fileobj=stream, mode="wb", mtime=0
    ) as compressed, (
        tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT)
    ) as bundle:
        for name, identity in contents.items():
            member = tarfile.TarInfo(name)
            if identity in seen:
                member.type = tarfile.LNKTYPE
                member.linkname = seen[identity]
                bundle.addfile(member)
            else:
                path = root / name
                member.size = path.stat().st_size
                with path.open("rb") as payload:
                    bundle.addfile(member, payload)
                seen[identity] = name
        manifest = json.dumps(contents, indent=2, sort_keys=True).encode() + b"\n"
        member = tarfile.TarInfo("manifest.json")
        member.size = len(manifest)
        bundle.addfile(member, BytesIO(manifest))


def main():
    parser = ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("preflight", "screen", "replay", "prepare", "finalize-preflight", "pack"):
        mode = modes.add_parser(name)
        mode.add_argument("output", type=Path)
        if name == "pack":
            mode.add_argument("archive", type=Path)
        if name in ("preflight", "screen"):
            mode.add_argument("--cpu", type=int, required=True)
            mode.add_argument("--build", type=Path, required=True)
            mode.add_argument("--stock-sha", required=True)
            mode.add_argument("--private-sha", required=True)
    args = parser.parse_args()
    args.output = args.output.resolve()
    if args.mode == "prepare":
        prepare_references(args.output)
        for case in ARCHIVED:
            ref = args.output / case
            print(case, native_coverage(ref, case), "trim iterations:", len(diagnostics(ref)["trim_history"]))
    elif args.mode == "finalize-preflight":
        finalize_preflight(args.output)
        print("Finalized existing public preflight evidence with zero native invocations.")
    elif args.mode in ("replay", "pack"):
        run = get(args.output / "run.json")
        check_preflight(args.output, run["cpu"], run["executable_sha256"])
        root = args.output / "screen"
        if root.is_dir():
            observed = screen_report(root, run["cpu"], run["executable_sha256"])
            require(observed == get(root / "report.json"), "Isolated screen report differs from the raw evidence")
        manifest = args.output / "manifest.json"
        if manifest.is_file():
            require(inventory(args.output) == get(manifest), "Evidence file hash differs from manifest")
        if args.mode == "pack":
            pack(args.output, args.archive)
        print("Replayed captured evidence with zero native invocations.")
    else:
        args.build = args.build.resolve()
        paths, ids, stock_source, private_source = setup_paths(args)
        if args.mode == "preflight":
            preflight(args, paths, ids, stock_source, private_source)
        else:
            screen(args, paths, ids)


if __name__ == "__main__":
    main()
