"""Sample logical file sizes and reported allocation for private scratch and public runs."""

from argparse import ArgumentParser
from dataclasses import asdict, dataclass
import json
from math import isfinite
import os
from pathlib import Path
import re
import signal
from stat import S_ISDIR, S_ISREG
from threading import Event
from time import monotonic_ns, time_ns


SCHEMA = "fw-m9-disk-samples-v1"
RUN_ID = re.compile(r"fw_routine-[0-9a-f]{32}\Z")
NS = 10**9


@dataclass
class Totals:
    file_bytes: int = 0
    allocated_bytes: int | None = 0
    files: int = 0
    disappeared_entries: int = 0
    unreadable_entries: int = 0
    skipped_links_or_special: int = 0

    def merge(self, other):
        self.file_bytes += other.file_bytes
        if self.allocated_bytes is None or other.allocated_bytes is None:
            self.allocated_bytes = None
        else:
            self.allocated_bytes += other.allocated_bytes
        self.files += other.files
        self.disappeared_entries += other.disappeared_entries
        self.unreadable_entries += other.unreadable_entries
        self.skipped_links_or_special += other.skipped_links_or_special


def scan(root, *, excluded=()):
    out = Totals()
    pending = [root]
    visited = set()
    while pending:
        path = pending.pop()
        if path in excluded:
            continue
        try:
            stat = path.lstat()
            if S_ISDIR(stat.st_mode):
                with os.scandir(path) as entries:
                    pending.extend(path / entry.name for entry in entries)
            elif S_ISREG(stat.st_mode):
                if stat.st_nlink > 1:
                    key = (stat.st_dev, stat.st_ino)
                    if key in visited:
                        continue
                    visited.add(key)
                blocks = getattr(stat, "st_blocks", None)
                out.merge(Totals(file_bytes=stat.st_size, allocated_bytes=None if blocks is None else blocks * 512,
                                 files=1))
            else:
                out.skipped_links_or_special += 1
        except FileNotFoundError:
            if path != root:
                out.disappeared_entries += 1
        except OSError:
            out.unreadable_entries += 1
    return out


def add(groups):
    total = Totals()
    for group in groups:
        total.merge(group)
    return total


def clean(result):
    return result.disappeared_entries == 0 and result.unreadable_entries == 0 and result.skipped_links_or_special == 0


class DiskSampler:
    def __init__(self, scratch, capture, publication):
        self.scratch = tuple(scratch)
        self.capture = capture
        self.publication = tuple(publication)
        self.retained = {}

    def sample(self):
        stage, published = Totals(), Totals()
        observed = set()
        for runs in self.publication:
            try:
                with os.scandir(runs) as entries:
                    for entry in entries:
                        path = runs / entry.name
                        if entry.name.startswith(".fw-stage-"):
                            stage.merge(scan(path))
                        elif RUN_ID.fullmatch(entry.name):
                            try:
                                meta = (path / "result.json").lstat()
                            except FileNotFoundError:
                                published.disappeared_entries += 1
                                continue
                            stamp = (meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns)
                            if path not in self.retained or self.retained[path][0] != stamp:
                                counts = scan(path)
                                if clean(counts):
                                    self.retained[path] = (stamp, counts)
                            else:
                                counts = self.retained[path][1]
                            published.merge(counts)
                            observed.add(path)
            except FileNotFoundError:
                continue
            except OSError:
                stage.unreadable_entries += 1
                published.unreadable_entries += 1
        self.retained = {key: value for key, value in self.retained.items() if key in observed}
        groups = dict(scratch=add(scan(path) for path in self.scratch),
                      private_retained=scan(self.capture, excluded=self.scratch),
                      publication_stage=stage, public_retained=published)
        groups["combined"] = add(groups.values())
        return {key: asdict(value) for key, value in groups.items()}


def configure(args):
    scratch = tuple(path.resolve() for path in args.scratch)
    capture, publication = args.capture.resolve(), tuple(path.resolve() for path in args.publication)
    output = args.output.resolve()
    groups = (*scratch, *publication)
    duplicate_trees = any(path.is_relative_to(other) for index, path in enumerate(groups)
                          for other_index, other in enumerate(groups) if index != other_index)
    capture_overlap = any(path.is_relative_to(capture) or capture.is_relative_to(path) for path in publication)
    scratch_contains_capture = any(capture.is_relative_to(path) for path in scratch)
    output_in_tree = any(output.is_relative_to(path) for path in (capture, *groups))
    if duplicate_trees or capture_overlap or scratch_contains_capture or output_in_tree:
        raise ValueError("Sample distinct roots and place the output outside every measured tree")
    if not isfinite(args.interval) or args.interval < 5:
        raise ValueError("Disk sample interval must be at least five seconds")
    return DiskSampler(scratch, capture, publication), output


def collect(args):
    sampler, output = configure(args)
    interval = int(args.interval * NS)
    halted = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: halted.set())

    def emit(stream, row):
        stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()

    seen, peaks = 0, {}
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        origin = monotonic_ns()
        emit(stream, dict(record="header", schema=SCHEMA, interval_ns=interval, utc_origin_ns=time_ns(),
                          monotonic_origin_ns=origin, scratch_root_count=len(sampler.scratch),
                          publication_root_count=len(sampler.publication)))
        while not halted.is_set():
            started = monotonic_ns()
            groups = sampler.sample()
            finished = monotonic_ns()
            emit(stream, dict(record="sample", started_monotonic_ns=started, finished_monotonic_ns=finished, groups=groups))
            seen += 1
            for name, values in groups.items():
                peak = peaks.setdefault(name, {"file_bytes": 0, "allocated_bytes": None})
                peak["file_bytes"] = max(peak["file_bytes"], values["file_bytes"])
                if values["allocated_bytes"] is not None:
                    peak["allocated_bytes"] = max(peak["allocated_bytes"] or 0, values["allocated_bytes"])
            halted.wait(max(0., (interval - (finished - started)) / NS))
        emit(stream, dict(record="end", samples=seen, observed_peaks=peaks, finished_monotonic_ns=monotonic_ns()))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", type=Path, action="append", default=[])
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--publication", type=Path, action="append", default=[], metavar="DESIGN_RUNS")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--interval", type=float, default=30.)
    collect(parser.parse_args())


if __name__ == "__main__":
    main()
