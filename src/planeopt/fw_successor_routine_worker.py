"""Private protocol between the routine request and the existing Linux guardian."""

import json
import os
from pathlib import Path
from time import sleep

from .fw_successor_routine_bindings import CONFIGURATION, STATIC_SCHEDULER, check_binaries, require_scheduler
from .fw_successor_worker import read_message, write_message


def compute(directory, request):
    """Wait for the service's go-ahead before initializing numerical workers."""
    while not (directory / "dispatch.json").is_file():
        sleep(.005)
    from .fw_successor_runtime import run_routine

    native = request["native"]
    experiment = request.get("experiment")
    configuration = CONFIGURATION
    if experiment is not None:
        from .fw_successor_optional import optional_policy

        configuration = experiment["configuration"]
        if optional_policy(configuration).binding() != experiment:
            raise ValueError("Bound routine experiment differs from its reviewed policy")
    scheduler = require_scheduler(request.get("scheduler", STATIC_SCHEDULER), configuration=configuration)
    options = {"configuration": configuration, "avl_sha256": native["avl"]["sha256"]}
    if scheduler != STATIC_SCHEDULER:
        options["scheduler"] = scheduler
    check_binaries(native)
    flow = native.get("flow5")
    # Allow the reviewed libraries to take precedence over any operator-side
    # loader search path inherited by the service.
    os.environ.pop("LD_PRELOAD", None)
    os.environ.pop("LD_AUDIT", None)
    if flow:
        directories = dict.fromkeys(str(Path(item["source"]).parent) for item in flow["libraries"].values())
        os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(directories)
    else:
        os.environ.pop("LD_LIBRARY_PATH", None)
    staging = directory / "scratch"
    with (directory / "events.jsonl").open("w", encoding="utf-8", buffering=1) as stream:
        def emit(**row):
            stream.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")

        result = run_routine(
            request["mission"], request["roster"], opening=request["opening"],
            design=Path(request["design"]), catalog_dir=Path(request["catalog"]),
            avl_command=native["avl"]["path"], flow5_worker=flow["worker"]["path"] if flow else None,
            output=staging, run_id=request["run_id"], workers=request["resources"]["workers"],
            cpu_slots=request["resources"]["cpu_slots"], memory_mib=request["resources"]["worker_memory_mib"],
            deadline=request["cutoff"], stopping=(directory / "stop-save").is_file, emit=emit,
            selected=request["selected"], prior=read_message(directory, "prior.json"),
            options=options,
        )
    write_message(directory, "routine-result.json", result)
