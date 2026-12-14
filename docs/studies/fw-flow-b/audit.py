"""Replay direct states in a separate process with mesh diagnostics enabled."""
from pathlib import Path
import os
import shutil
import sys
import subprocess

root = Path(sys.argv[1]).resolve()
script = Path("/tmp/fw2-flow-build/flow5-app/flow5")
for src in sorted(root.glob("v*-direct")):
    for reference in [False, True]:
        if reference and "g48" not in src.name:
            continue
        target = root/(("ref-" if reference else "audit-")+src.name)
        target.mkdir()
        shutil.copytree(src/"foils",target/"foils")
        for path in src.glob("*.xml"):
            (target/path.name).write_text(path.read_text().replace(str(src),str(target)))
        args = [script,"-p","-s",target/"probe.xml"] if reference else [
            root/"audit/worker/fw2_flow5_worker",target]
        with (target/"log.txt").open("wb") as log:
            subprocess.run(args,env=dict(os.environ,XDG_CONFIG_HOME=str(target/"config"),
                                         FW_EXPORT_VORTICES="1"),cwd=target,stdout=log,
                           stderr=subprocess.STDOUT,check=True)
        print(target,flush=True)
