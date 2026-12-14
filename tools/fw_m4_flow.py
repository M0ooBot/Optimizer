"""Time and replay the M4 flow5 comparison against immutable M3 benchmark cases."""

import argparse
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import perf_counter

from planeopt.fw_successor_flow import (
    WORKER_SHA256, artifact_hashes, bracket_range, compare, matched_incidence, read_attempt,
    run_flow5, verify_angles,
)
from planeopt.fw_successor_mission import fingerprint
from planeopt.fw_successor_native import prepare_native
from tools.fw_m3_benchmark_evidence import atomic, encoded
from tools.fw_m3_publish_archive import Blobs, read_result
from tools.fw_successor_benchmark import SampleTree, system_load


def emit(data):
    print(json.dumps(data, allow_nan=False), flush=True)


def sync_directory(path):
    descriptor = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def server(args):
    emit({"ready": True})
    for line in sys.stdin:
        request = json.loads(line)
        destination = Path(request["output"])
        before = system_load()
        with SampleTree() as resources:
            start = perf_counter()
            previous = read_result(args.reference)
            mission, primary = previous["mission"], previous["mission_result"]
            bound_digest = fingerprint(primary)
            prepared = prepare_native(args.inputs / "designs/flying-wing-1", mission["revision"],
                                      catalog_dir=args.inputs / "catalog", avl_command=str(args.avl))
            prep_time = perf_counter() - start
            with Blobs(args.reference, previous["blob_index"]) as blobs, TemporaryDirectory(
                dir=destination.parent, prefix=".flow5-",
            ) as temp:
                root = Path(temp)
                native = root / "native"

                def read_case(key):
                    observation = primary["records"][key]
                    raw = blobs.fetch(previous["evidence"][observation["shared_from"] or key]["case"])
                    return json.loads(raw)

                result = run_flow5(primary, mission=mission, prepared=prepared, worker=args.worker, output=native,
                                   enabled=request["enabled"], read_case=read_case)
                if fingerprint(primary) != bound_digest:
                    raise ValueError("Flow5 changed the primary mission result")
                result.update(primary_sha256=bound_digest, input_result_sha256=sha256(
                    (args.reference / "result.json.gz").read_bytes()).hexdigest())
                stage = root / "publish"
                stage.mkdir()
                packing = perf_counter()
                if native.exists():
                    archived = stage / "native.tar.gz"
                    with tarfile.open(archived, "w:gz", compresslevel=1) as archive:
                        archive.add(native, arcname="native")
                    with archived.open("rb") as stream:
                        os.fsync(stream.fileno())
                    result["native_archive_sha256"] = sha256(archived.read_bytes()).hexdigest()
                    archive_time = perf_counter() - packing
                    cleanup = perf_counter()
                    shutil.rmtree(native)
                    cleanup_time = perf_counter() - cleanup
                else:
                    archive_time = cleanup_time = 0.
                publication = perf_counter()
                atomic(stage / "result.json", encoded(result))
                sync_directory(stage)
                stage.rename(destination)
                sync_directory(destination.parent)
                publication_time = perf_counter() - publication
        emit(dict(request=request, primary_sha256=bound_digest, counts=result["counts"],
                  checks={key: check["status"] for key, check in result["comparisons"].items()},
                  preparation_s=prep_time, archive_s=archive_time, cleanup_s=cleanup_time,
                  publication_s=publication_time, resources=resources.report(), before=before,
                  after=system_load(), process_elapsed_s=perf_counter() - start))


def measure(args):
    args.output.mkdir()
    command = [sys.executable, "-B", "-m", "tools.fw_m4_flow", "server"]
    for key in ("reference", "inputs", "avl", "worker"):
        command += [f"--{key}", str(getattr(args, key))]
    records = []

    def session(requests):
        started = perf_counter()
        with subprocess.Popen(command, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            if json.loads(process.stdout.readline()) != {"ready": True}:
                raise RuntimeError("Flow5 benchmark server failed startup")
            startup = perf_counter() - started
            for label, enabled in requests:
                payload = dict(output=str(args.output / label), enabled=enabled)
                submitted = perf_counter()
                process.stdin.write(json.dumps(payload) + "\n")
                process.stdin.flush()
                reply = process.stdout.readline()
                if not reply:
                    raise RuntimeError("Flow5 benchmark server exited before publication")
                row = dict(**json.loads(reply), label=label, client_elapsed_s=perf_counter() - submitted,
                           server_startup_s=startup)
                records.append(row)
                emit({key: row[key] for key in ("label", "client_elapsed_s", "checks")})
            process.stdin.close()
            if process.wait() != 0:
                raise RuntimeError("Flow5 benchmark server shutdown failed")

    if args.smoke:
        session([("correctness-enabled", True)])
    else:
        session([("cold-disabled", False)])
        session([("cold-enabled", True)])
        # Warm up the persistent server and retain both conditioning observations.
        requests = [("conditioning-disabled", False), ("conditioning-enabled", True)]
        for pair in range(1, 4):
            orders = (False, True) if pair % 2 else (True, False)
            requests.extend((f"warm-{pair}-{'enabled' if flag else 'disabled'}", flag) for flag in orders)
        session(requests)
    if len({row["primary_sha256"] for row in records}) != 1:
        raise ValueError("Paired benchmark inputs differ")
    provenance = dict(affinity=sorted(os.sched_getaffinity(0)), python=sys.version, platform=platform.platform(),
                      package_versions={name: version(name) for name in ("aerosandbox", "numpy", "scipy", "psutil")},
                      thread_environment={name: os.environ.get(name) for name in
                                          ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                                           "NUMBA_NUM_THREADS", "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")},
                      worker_sha256=sha256(args.worker.read_bytes()).hexdigest())
    atomic(args.output / "timing.json", encoded(dict(provenance=provenance, observations=records)))


def replay(root):
    saved = json.loads((root / "result.json").read_bytes())
    if not saved["enabled"] or not saved["comparisons"]:
        return saved
    archive_path = root / "native.tar.gz"
    if sha256(archive_path.read_bytes()).hexdigest() != saved["native_archive_sha256"]:
        raise ValueError("Flow5 native archive digest differs")
    with TemporaryDirectory() as temp, tarfile.open(archive_path) as archive:
        archive.extractall(temp, filter="data")
        for phase, observation in saved["comparisons"].items():
            folder = Path(temp) / "native" / phase
            if observation["artifacts"] != artifact_hashes(folder):
                raise ValueError(f"Flow5 artifact inventory differs for {phase}")
            if observation["status"] == "compared":
                if saved["worker_sha256"] != WORKER_SHA256:
                    raise ValueError("Saved flow5 executable differs from the qualified production worker")
                binding = observation["binding"]
                bracket = [point for point, _ in read_attempt(folder / "bracket", binding, 5)]
                verify_angles(bracket, bracket_range(binding["alpha_deg"]))
                angle = matched_incidence(bracket, binding["lift_n"])
                if bracket != observation["bracket"] or angle != observation["requested_alpha_deg"]:
                    raise ValueError(f"Flow5 bracket replay differs for {phase}")
                (point, strips), = read_attempt(folder / "direct", binding, 1)
                verify_angles([point], (angle, angle, 1))
                result = compare(folder / "direct", binding, point, strips)
                if any(observation[name] != value for name, value in result.items()):
                    raise ValueError(f"Flow5 replay differs for {phase}")
    return saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("server", "measure"):
        command = commands.add_parser(name)
        for key in ("reference", "inputs", "avl", "worker"):
            command.add_argument(f"--{key}", type=lambda value: Path(value).resolve(), required=True)
    command = commands.choices["measure"]
    command.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    command.add_argument("--smoke", action="store_true")
    commands.add_parser("replay").add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "server":
        server(args)
    elif args.action == "measure":
        measure(args)
    else:
        result = replay(args.output)
        emit(dict(status="verified", checks={key: check["status"] for key, check in result["comparisons"].items()},
                  native_invocations=0))
