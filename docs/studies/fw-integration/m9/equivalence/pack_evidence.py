"""Redact executable path tokens in a copy of the raw GNU time capture."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re
import shutil
import tempfile

from repeat_pairs import overlaps, repeat_report
from verify import ARCHIVED, ARMS, check_preflight, digest, get, inventory, pack, put, screen_report


TIME_COMMAND = re.compile(
    rb'(\tCommand being timed: "taskset -c \d+ )(/[^\r\n"]+)( airplane\.avl"\r?\n)'
)


def copy_evidence(raw, portable, include_screen, replacement):
    shutil.copyfile(raw / "run.json", portable / "run.json")
    shutil.copytree(raw / "preflight", portable / "preflight")
    if include_screen:
        shutil.copytree(raw / "screen", portable / "screen")
    if replacement:
        shutil.copytree(replacement, portable / "replacement")


def verify_attempt_count(root, expected):
    actual = {entry.name for entry in root.iterdir() if entry.is_dir()}
    if actual != set(expected):
        raise ValueError(f"Unexpected or incomplete attempt directories in {root.name}")


def portable_paths(root):
    substitutions = {}
    for timed in sorted(root.glob("*/*/time.txt")):
        data = timed.read_bytes()
        role = timed.parent.name.rsplit("-", 1)[-1]
        match = TIME_COMMAND.match(data)
        executable_suffix = {"stock": b"/stock/avl", "private": b"/velocity/avl"}[role]
        if match is None or not match[2].endswith(executable_suffix):
            raise ValueError(f"Unexpected command record in {timed.relative_to(root)}")
        replacement = f"@{role.upper()}@/avl".encode("ascii")
        normalized = data[:match.start(2)] + replacement + data[match.end(2):]
        substitutions[timed.relative_to(root).as_posix()] = dict(
            original_sha256=sha256(data).hexdigest(), portable_sha256=sha256(normalized).hexdigest(),
            change="GNU time command executable path token",
        )
        timed.write_bytes(normalized)
    return substitutions


def fixture_line_endings(root):
    fixtures = ("preflight/reference/offset-positive/airplane.avl", "preflight/kernel/kernel.f90")
    records = {}
    for name in fixtures:
        raw = (root / name).read_bytes()
        canonical = raw.replace(b"\r\n", b"\n")
        records[name] = dict(raw_sha256=sha256(raw).hexdigest(), lf_sha256=sha256(canonical).hexdigest(),
                             crlf_lines=raw.count(b"\r\n"), lf_lines=raw.count(b"\n") - raw.count(b"\r\n"))
    return records


def check_screen_source(source, expected):
    if digest(source) != expected:
        raise ValueError("Source differs from the harness bytes observed before the screen")


def check_replacement_binding(root, replacement, substitutions=None):
    run = get(replacement / "run.json")
    screen = root / "screen"
    if run["original"] != get(root / "run.json") or run["original_screen_report_sha256"] != digest(screen / "report.json"):
        raise ValueError("Replacement refers to a different original screen")
    expected = {f"{case}-{pair}-{arm}" for pair, case in run["ordered"] for arm in ARMS}
    if expected != set(run["original_attempts_sha256"]):
        raise ValueError("Replacement is missing an original attempt binding")
    for name in sorted(expected):
        observed = inventory(screen / name)
        if substitutions is not None:
            sub = substitutions[f"screen/{name}/time.txt"]
            if observed["time.txt"] != sub["portable_sha256"]:
                raise ValueError("Original portable time file differs")
            observed["time.txt"] = sub["original_sha256"]
        if observed != run["original_attempts_sha256"][name]:
            raise ValueError(f"Replacement refers to a different original attempt: {name}")


def verify_portable(root, check_manifest=True):
    if check_manifest and get(root / "manifest.json") != inventory(root):
        raise ValueError("Portable archive differs from its file manifest")
    substitutions = get(root / "path-substitutions.json")
    archive_timing = {path.relative_to(root).as_posix(): digest(path) for path in root.glob("*/*/time.txt")}
    if archive_timing != {name: row["portable_sha256"] for name, row in substitutions.items()}:
        raise ValueError("Timing path substitution inventory differs")
    if fixture_line_endings(root) != get(root / "fixture-line-endings.json"):
        raise ValueError("Archived input line-ending identity differs")
    run = get(root / "run.json")
    check_preflight(root, run["cpu"], run["executable_sha256"])
    verify_attempt_count(root / "preflight", ("reference", "kernel",
                         *(f"offset-{sign}-{arm}" for sign in ("positive", "negative") for arm in ARMS)))
    screen = root / "screen"
    recaptured = root / "replacement"
    if screen.is_dir():
        verify_attempt_count(screen, ("reference",
                             *(f"{case}-{pair}-{arm}" for case in ARCHIVED for pair in range(4) for arm in ARMS)))
        binding = get(root / "screen-binding.json")
        check_screen_source(root / "executed-screen-harness.py", binding["source_sha256"])
        if screen_report(screen, run["cpu"], run["executable_sha256"]) != get(screen / "report.json"):
            raise ValueError("Portable copy differs from the recorded screen report")
        ordered = [(pair, case) for pair in range(4) for case in ARCHIVED]
        if overlaps(screen, run["cpu"], ordered) != get(root / "original-host-review.json"):
            raise ValueError("Portable screen differs from the host overlap review")
    elif recaptured.is_dir():
        raise ValueError("Replacement evidence requires the original screen")
    if recaptured.is_dir():
        replacement_run = get(recaptured / "run.json")
        ordered = replacement_run["ordered"]
        verify_attempt_count(recaptured, ("reference",
                             *(f"{case}-{pair}-{arm}" for pair, case in ordered for arm in ARMS)))
        check_screen_source(root / "executed-replacement-driver.py", replacement_run["repeat_source_sha256"])
        check_screen_source(root / "executed-screen-harness.py", replacement_run["invoke_source_sha256"])
        check_replacement_binding(root, recaptured, substitutions)
        if repeat_report(recaptured) != get(recaptured / "report.json"):
            raise ValueError("Portable copy differs from the replacement pair report")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--replacement", type=Path)
    parser.add_argument("--screen-source", type=Path)
    parser.add_argument("--screen-source-sha256")
    parser.add_argument("--screen-source-commit")
    parser.add_argument("--screen-gate-commit")
    args = parser.parse_args()
    if args.verify:
        if args.archive is not None:
            parser.error("Use one unpacked evidence path for --verify")
        verify_portable(args.raw)
        print("Replayed portable provenance, native evidence and timing reports with zero native invocations.")
        return
    if args.archive is None:
        parser.error("Archive destination required")
    include_screen = not args.preflight_only
    if include_screen and not all((args.screen_source, args.screen_source_sha256,
                                   args.screen_source_commit, args.screen_gate_commit)):
        parser.error("The screen requires its executed source, observed SHA-256, source commit and frozen gate commit")
    raw = args.raw.resolve()
    archive = args.archive.resolve()
    replacement = args.replacement.resolve() if args.replacement else None
    if replacement and not include_screen:
        parser.error("Replacement evidence requires the full original screen")
    if archive.is_relative_to(raw) or (replacement and archive.is_relative_to(replacement)):
        raise ValueError("Portable archive must be outside the original evidence directory")
    if replacement:
        check_replacement_binding(raw, replacement)
    with tempfile.TemporaryDirectory(prefix="fw-m9-equivalence-portable-", dir=raw.parent) as external:
        root = Path(external)
        copy_evidence(raw, root, include_screen, replacement)
        replacements = portable_paths(root)
        expected_count = 28 if include_screen else 4
        if replacement:
            recaptured = root / "replacement"
            expected_count += len(get(recaptured / "run.json")["ordered"]) * 2
            shutil.copyfile(Path(__file__).with_name("repeat_pairs.py"), root / "executed-replacement-driver.py")
        if len(replacements) != expected_count:
            raise ValueError(f"Expected {expected_count} complete attempts")
        put(root / "path-substitutions.json", replacements)
        put(root / "fixture-line-endings.json", fixture_line_endings(root))
        run = get(root / "run.json")
        if include_screen:
            check_screen_source(args.screen_source, args.screen_source_sha256)
            shutil.copyfile(args.screen_source, root / "executed-screen-harness.py")
            put(root / "screen-binding.json", dict(source_sha256=args.screen_source_sha256,
                                                  source_commit=args.screen_source_commit,
                                                  gate_commit=args.screen_gate_commit))
            pairs = [(pair, case) for pair in range(4) for case in ARCHIVED]
            put(root / "original-host-review.json", overlaps(root / "screen", run["cpu"], pairs))
        verify_portable(root, check_manifest=False)
        pack(root, archive)


if __name__ == "__main__":
    main()
