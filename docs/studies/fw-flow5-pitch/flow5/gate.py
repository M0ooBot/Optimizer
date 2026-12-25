"""Rerun archived flow5 inputs with this build and compare every exported number.

usage: python gate.py TOOL_DIR ARCHIVE_DIR OUT_DIR   (ARCHIVE_DIR = extracted fw-flow-b/native.tar.gz)
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

CASES = ["v12-g48", "v12-g48-direct", "neutral-12", "v8-g48"]
KEEP = ["CL", "CD_induced", "Cm"]


def polar(folder):
    lines = (folder / "native/b19-full/thick-inviscid.csv").read_text().splitlines()
    head = next(i for i, line in enumerate(lines) if line.lstrip().startswith("Ctrl"))
    names = [name.strip() for name in lines[head].split(",")]
    return [dict(zip(names, (cell.strip() for cell in line.split(",")))) for line in lines[head + 1:] if line.strip()]


def main(tool, archive, out):
    env = dict(os.environ)
    for line in (tool / "env.sh").read_text().splitlines():
        env.update(item.split("=", 1) for item in line.removeprefix("export ").split())
    report = []
    for case in CASES:
        run = out / case
        shutil.copytree(archive / case, run, ignore=shutil.ignore_patterns("native", "worker.json", "log.txt", "config"))
        with (run / "log.txt").open("wb") as log:
            subprocess.run([tool / "worker/build/fw2_flow5_worker", run], cwd=run, check=True, stdout=log,
                           stderr=subprocess.STDOUT, env=dict(env, XDG_CONFIG_HOME=str(run / "config")))
        new, old = polar(run), polar(archive / case)
        assert len(new) == len(old)
        meta = [json.loads((folder / case / "worker.json").read_text())["triangles"] for folder in (out, archive)]
        for a, b in zip(new, old, strict=True):
            differ = {k: [a[k], b[k]] for k in b if a[k] != b[k]}
            report.append(dict(case=case, alpha=b["α (°)"], triangles=meta,
                               **{k: [a[k], b[k]] for k in KEEP}, identical=all(a[k] == b[k] for k in KEEP),
                               other_differences=differ))
            print(case, b["α (°)"], {k: (a[k], b[k]) for k in KEEP}, "differ:", list(differ))
    return report


if __name__ == "__main__":
    tool, archive, out = (Path(p).resolve() for p in sys.argv[1:4])
    out.mkdir(parents=True)
    rows = main(tool, archive, out)
    (Path(__file__).parent / "gate.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    print("GATE", "PASS" if all(row["identical"] for row in rows) else "FAIL")
