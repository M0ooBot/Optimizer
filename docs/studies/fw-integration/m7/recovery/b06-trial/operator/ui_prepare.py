"""Prepare a separate offline UI interpreter from the trial wheel and admitted UI add-ons."""

from argparse import ArgumentParser
import base64
import csv
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


OLD_RUNTIME_SHA = "f3af5f0be99c25fa0f98e1714f8660b314ebdf8d1f377d43480066cf1ad19d06"
PYTHON_SHA = "f7c6210eb40fadcd3c2889dddd24a15fc2c9f926aec5a03bf9da66e12d581526"
BROWSER_SHA = "ee7f52a6d49f1b01cd3d67d32dc93effc737d5cf8bd3036b3144a7720891e9a9"
GREENLET_HEADER_NAME = "greenlet-3.5.6.data/headers/greenlet.h"
GREENLET_HEADER_SHA = "b33e69611490a9e7603add80320c4b65d4e33bea9caff24cbe0884251f48009f"
ADDONS = {
    "playwright-1.66.0.dist-info": ("c362bd986957546bda50fc1b40fbc642ab8ed4f6764e351c22526319f1c02627",
                                  ("playwright", "playwright-1.66.0.dist-info")),
    "greenlet-3.5.6.dist-info": ("5971269a77a3a3465d9f9e23a9a20841ce2a9d771658e5d57f65be2f0953a016",
                                ("greenlet", "greenlet-3.5.6.dist-info")),
}


def wrapper():
    path = Path(__file__).with_name("ui_readback.py").resolve()
    spec = spec_from_file_location("b06_ui_readback", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def trees(module, root, *, bytecode=False):
    result = {}
    device = root.stat().st_dev
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if not bytecode and ("__pycache__" in relative.parts or path.suffix == ".pyc"):
            continue
        info = path.lstat()
        module.require(info.st_dev == device, f"Package or browser crosses filesystem boundaries at {path}")
        if stat.S_ISDIR(info.st_mode):
            result[relative.as_posix() + "/"] = None
        else:
            module.require(stat.S_ISREG(info.st_mode), f"Unexpected link or special file in runtime at {path}")
            result[relative.as_posix()] = module.digest(path)
    return result


def copy_exact(module, source, target, *, sealed=None):
    before = trees(module, source) if sealed is None else sealed
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    copied = trees(module, target)
    module.require(copied == before, f"Copied package bytes differ for {source.name}")
    return before


def verify_distribution(module, site, metadata, record_hash, roots, *, relocated=None):
    relocated = relocated or {}
    record_name = f"{metadata}/RECORD"
    record = site / record_name
    module.require(module.digest(record) == record_hash, f"Historical {metadata} RECORD changed")
    seen = set()
    with record.open(encoding="utf-8", newline="") as stream:
        for name, fingerprint, length in csv.reader(stream):
            relative = Path(name)
            module.require(len(relative.parts) >= 2 and (relative.parts[0] in roots or name in relocated)
                           and ".." not in relative.parts and relative.as_posix() == name and name not in seen,
                           f"Unexpected {metadata} wheel member")
            seen.add(name)
            if name == record_name:
                module.require(not fingerprint and not length, "RECORD self-entry is invalid")
                continue
            path = relocated.get(name, site / name)
            digest64 = base64.urlsafe_b64encode(bytes.fromhex(module.digest(path))).decode().rstrip("=")
            module.require(fingerprint == f"sha256={digest64}" and path.stat().st_size == int(length),
                           f"Historical wheel member changed at {name}")
    observed = {f"{name}/{path}" for name in roots for path, value in trees(module, site / name).items()
                if value is not None}
    module.require(observed.isdisjoint(relocated) and observed | relocated.keys() == seen,
                   f"Unexpected {metadata} distribution payload")


_PROBE = """
from importlib import metadata, util
import json
from pathlib import Path
import sys
import sysconfig
from planeopt import fingerprint

print(json.dumps(dict(site=sysconfig.get_path('purelib'), model_sha256=fingerprint._package_digest().hex(),
                      python=str(Path(sys.executable).resolve()), prefix=sys.prefix,
                      playwright_version=metadata.version('playwright'), greenlet_version=metadata.version('greenlet'),
                      cfd_origin=util.find_spec('cfd').origin, playwright_origin=util.find_spec('playwright').origin,
                      planeopt_origin=util.find_spec('planeopt').origin, plane_ui_origin=util.find_spec('plane_ui').origin,
                      isolated=sys.flags.isolated, dont_write_bytecode=sys.dont_write_bytecode,
                      loaded=sorted(name for name in sys.modules if name.split('.')[0] in ('cfd','playwright','plane_ui')))))
"""


def prepare(args):
    module = wrapper()
    module.require(sys.platform == "linux" and sys.flags.isolated and sys.dont_write_bytecode,
                   "Use isolated Linux Python with -I -B")
    driver = module.driver_at(args.driver)
    members = module.verified_ui_payload(driver, args)
    old = driver.canonical_value(driver.bound_file(args.historical_runtime, OLD_RUNTIME_SHA))
    build_file = args.service_build / "build.json"
    build = driver.decode(driver.bound_file(build_file, args.service_build_sha256))
    python = (args.service_build / "venv" / "bin" / "python").resolve(strict=True)
    module.require(module.digest(python) == build["python_sha256"] == old["python_sha256"] == PYTHON_SHA,
                   "Service and admitted UI runtime do not share the pinned real interpreter")
    wheel = args.service_build / "dist" / build["wheel"]
    driver.bound_file(wheel, build["wheel_sha256"])
    service_venv = args.service_build / "venv"
    service_site = service_venv / "lib" / "python3.12" / "site-packages"
    old_site = Path(old["cfd_origin"]).parent.parent
    chromium = Path(old["chromium"])
    module.require(service_site.resolve(strict=True) == service_site and old_site.resolve(strict=True) == old_site,
                   "A source site-packages directory is redirected")
    module.require(Path(old["playwright_origin"]).parent.parent == old_site,
                   "Historical UI packages have different roots")
    driver.private_output(args.output, [args.service_build, args.historical_runtime.parent, old_site, chromium.parent,
                                       args.driver.parent, args.ui, args.build, args.members, args.greenlet_header])
    module.require(args.output.parent.stat().st_dev == service_site.stat().st_dev,
                   "Prepare the UI runtime on the same private ext4 filesystem as the trial service")
    module.require(driver.digest(driver.encode(trees(module, chromium.parent, bytecode=True))) == BROWSER_SHA,
                   "Admitted Chromium browser tree differs")
    module.require(module.digest(chromium) == old["chromium_sha256"], "Admitted Chromium executable differs")
    module.require(module.digest(args.greenlet_header) == GREENLET_HEADER_SHA,
                   "The retained wheel RECORD's Greenlet header differs")
    for metadata, (record_hash, roots) in ADDONS.items():
        relocated = {GREENLET_HEADER_NAME: args.greenlet_header} if metadata.startswith("greenlet-") else None
        verify_distribution(module, old_site, metadata, record_hash, roots, relocated=relocated)
    for name in ("cfd", "playwright"):
        module.require(driver.package_hash(old_site / name) == old[f"{name}_package_sha256"],
                       f"Admitted {name} package bytes differ")

    args.output.mkdir(mode=0o700)
    venv = args.output / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "bin" / "python").symlink_to(python)
    cfg = venv / "pyvenv.cfg"
    shutil.copyfile(service_venv / "pyvenv.cfg", cfg)
    site = venv / "lib" / "python3.12" / "site-packages"
    site.parent.mkdir(parents=True)
    service_tree = copy_exact(module, service_site, site)
    for name in ("cfd", *(part for _, roots in ADDONS.values() for part in roots)):
        copy_exact(module, old_site / name, site / name)
    header = site / GREENLET_HEADER_NAME
    header.parent.mkdir(parents=True)
    shutil.copyfile(args.greenlet_header, header)
    module.require(module.digest(header) == GREENLET_HEADER_SHA, "The copied Greenlet header differs")
    copy_exact(module, args.ui / "plane_ui", site / "plane_ui")
    driver.deployed_members(site, members)

    env = {name: os.environ[name] for name in ("HOME", "LANG", "TMPDIR") if name in os.environ}
    probe = json.loads(subprocess.check_output([str(venv / "bin" / "python"), "-I", "-B", "-c", _PROBE],
                                               cwd=args.output, env=env, timeout=30))
    module.require(probe["site"] == str(site) and probe["prefix"] == str(venv) and probe["python"] == str(python)
                   and probe["model_sha256"] == build["model_sha256"] and probe["playwright_version"] == "1.66.0"
                   and probe["greenlet_version"] == "3.5.6" and probe["isolated"] and probe["dont_write_bytecode"]
                   and not probe["loaded"] and probe["planeopt_origin"] == str(site / "planeopt" / "__init__.py")
                   and probe["plane_ui_origin"] == str(site / "plane_ui" / "__init__.py"),
                   "New UI environment does not resolve the reviewed service model and dependency versions")
    runtime = dict(old)
    for name in ("cfd", "playwright"):
        origin = site / name / "__init__.py"
        module.require(probe[f"{name}_origin"] == str(origin)
                       and driver.package_hash(origin.parent) == old[f"{name}_package_sha256"],
                       f"New {name} import origin or package bytes changed")
        runtime[f"{name}_origin"] = str(origin)
    driver.write_new(args.output / "ui-runtime.json", runtime)
    driver.write_new(args.output / "prepare.json", dict(
        schema="fw-b06-trial-ui-runtime-preparation-v1", service_build_sha256=args.service_build_sha256,
        service_source_commit=build["source_commit"], wheel_sha256=build["wheel_sha256"],
        model_sha256=build["model_sha256"], runtime_sha256=module.digest(args.output / "ui-runtime.json"),
        plane_ui_revision=driver.UI_REV, plane_ui_members_sha256=module.MEMBERS_SHA256,
        greenlet_header_sha256=GREENLET_HEADER_SHA,
        browser_inventory_sha256=BROWSER_SHA, venv_configuration_sha256=module.digest(cfg),
        service_site_payload_sha256=driver.digest(driver.encode(service_tree)),
        ui_site_payload_sha256=driver.digest(driver.encode(trees(module, site))),
        historical_runtime_sha256=OLD_RUNTIME_SHA, probe=probe,
    ))
    print(args.output / "prepare.json")


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("driver", "historical-runtime", "service-build", "ui", "build", "members", "greenlet-header", "output"):
        parser.add_argument(f"--{name}", type=lambda path: Path(path).absolute(), required=True)
    parser.add_argument("--service-build-sha256", required=True)
    try:
        prepare(parser.parse_args())
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"UI preparation held. {error}\n")


if __name__ == "__main__":
    main()
