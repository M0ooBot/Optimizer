"""Verify the installed routine's native file and effective loader bindings."""

import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys


PREFLIGHT_SHA256 = "82401fc4775f03441bb7371bf11f862b7d92874b572d3d1d7321083965f4d9d4"
LOADER_SHA256 = "fcba03dd787cec18b392b59ca1c9bde9e0dcb92af7f7cb93083f10c7a006d89f"
MODEL_SHA256 = "55ac4b422e816c5f0c37c467cea94e899af10d7b1461428e1eeb8cb7ca5c6cf3"


def verify(args):
    raw = args.stock_preflight.read_bytes()
    if sha256(raw).hexdigest() != PREFLIGHT_SHA256:
        raise ValueError("Use the approved raw stock preflight module")
    spec = spec_from_file_location("stock_loader_evidence", args.stock_preflight)
    stock = module_from_spec(spec)
    spec.loader.exec_module(stock)
    from planeopt import fingerprint
    from planeopt.fw_successor_routine_bindings import RoutineServerSettings, native_bindings
    from planeopt.fw_trial_client import server_environment

    fingerprint.require_unchanged_package()
    if fingerprint._package_digest().hex() != MODEL_SHA256:
        raise ValueError("Installed trial wheel model differs from the reviewed build")
    if [arg.name for arg in args.flow5_lib] != list(stock.LIBRARIES):
        raise ValueError("Pass native paths in the actual worker loader order")
    native = native_bindings(RoutineServerSettings(avl_path=args.avl, flow5_path=args.flow5,
                                                   flow5_libraries=tuple(args.flow5_lib)))
    worker = native["flow5"]
    paths = {"stock_avl": {"path": native["avl"]["path"]}, "flow5_worker": {"path": worker["worker"]["path"]},
             "flow5_libraries": {name: {"path": row["source"], "sha256": row["sha256"]}
                                 for name, row in worker["libraries"].items()}}
    loader = stock.verify_loader(paths, {"cwd": str(args.output.parent), "environment": server_environment()})
    loader_sha256 = sha256(stock.canonical(loader)).hexdigest()
    with args.output.open("xb") as stream:
        stream.write(stock.canonical({
            "schema": "fw-b06-live-loader-v1", "model_sha256": MODEL_SHA256, "loader_sha256": loader_sha256,
            "matches_reference": loader_sha256 == LOADER_SHA256, "observed": loader, "native": native,
        }))
    if loader_sha256 != LOADER_SHA256:
        raise ValueError("Effective loader inventory differs from the reviewed stock seal. Retain the observation.")
    print(json.dumps({"loader_sha256": loader_sha256, "mapping_counts": {key: len(group) for key, group in loader.items()}}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stock-preflight", "avl", "flow5", "output"):
        parser.add_argument(f"--{name}", required=True, type=lambda value: Path(value).absolute())
    parser.add_argument("--flow5-lib", required=True, action="append", type=lambda value: Path(value).absolute())
    args = parser.parse_args()
    if sys.platform != "linux" or not sys.flags.isolated or not sys.dont_write_bytecode:
        parser.error("Use the reviewed installed Linux Python with -I -B")
    try:
        verify(args)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"B06 loader check held. {error}\n")


if __name__ == "__main__":
    main()
