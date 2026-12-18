"""Check the documented installed Plane UI launch on the two saved B06 v2 runs."""

from argparse import ArgumentParser
from http.client import HTTPConnection
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
from time import monotonic, sleep


BASE = "/api/aircraft/flying-wing-1/optimizer/studies"
CASE = "warm-expected.cruise.pack_forward.level"
THREAD_LIMITS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS",
                 "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")
_GATE = """
import os
import sys

if sys.stdin.buffer.read(1) != b'G':
    raise SystemExit(125)
os.execv(sys.argv[1], sys.argv[1:])
"""
_EXPECT = """
import json
from pathlib import Path
import sys
from planeopt import fingerprint
from planeopt.fw_results import inspect_saved

design = Path(sys.argv[1])
model, case, *runs = sys.argv[2:]
if fingerprint._package_digest().hex() != model:
    raise SystemExit('Installed Optimizer model differs from the preparation receipt')
print(json.dumps({run: inspect_saved(design, run, 'get_operating_point', case_id=case) for run in runs}, allow_nan=False))
"""


def require(test, reason):
    if not test:
        raise ValueError(reason)


def loopback_port(output):
    for line in output.splitlines():
        if line.startswith("Study window:"):
            match = re.fullmatch(r"Study window: http://127\.0\.0\.1:(\d{1,5})/", line)
            require(match is not None and 0 < int(match[1]) <= 65535, "Installed UI did not announce a loopback address")
            return int(match[1])
    return None


def get(port, path):
    connection = HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        require(response.status == 200, f"Installed UI returned HTTP {response.status} for {path}")
        data = response.read(16 * 1024 * 1024 + 1)
        require(len(data) <= 16 * 1024 * 1024, "Unexpectedly large saved UI response")
        return data
    finally:
        connection.close()


def generation(pid):
    proc = Path("/proc") / str(pid)
    try:
        fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
        return dict(pid=pid, ppid=int(fields[1]), start_ticks=int(fields[19]), cgroup=(proc / "cgroup").read_text())
    except FileNotFoundError:
        return None


def pidfd_ready(pidfd, timeout_ms=0):
    watcher = select.poll()
    watcher.register(pidfd, select.POLLIN)
    events = watcher.poll(timeout_ms)
    require(all(mask & select.POLLIN and not mask & (select.POLLERR | select.POLLNVAL) for _, mask in events),
            "Original server pidfd exit state is indeterminate")
    return bool(events)


def stop_server(server, pidfd, original):
    sent = []
    if not pidfd_ready(pidfd):
        if generation(server.pid) == original:
            try:
                signal.pidfd_send_signal(pidfd, signal.SIGINT)
            except ProcessLookupError:
                pass
            else:
                sent.append(signal.SIGINT.name)
        else:
            require(pidfd_ready(pidfd), "Installed UI server generation changed before shutdown")
    require(pidfd_ready(pidfd, 12_000), "Original installed UI process did not exit after cooperative shutdown")
    return dict(signals_sent=sent, pidfd_exit_observed=True, server_returncode=server.wait(timeout=2))


def guarded_environment():
    require(all(os.environ.get(name) == "1" for name in THREAD_LIMITS), "Operation guard math-thread settings are missing")
    return {name: os.environ[name] for name in (*THREAD_LIMITS, "HOME", "LANG", "TMPDIR") if name in os.environ}


def write_json(file, document):
    with file.open("x", encoding="utf-8") as stream:
        json.dump(document, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")


def verify_preparation(args):
    helper = Path(__file__).with_name("ui_readback.py").resolve()
    spec = spec_from_file_location("b06_ui_readback", helper)
    readback = module_from_spec(spec)
    spec.loader.exec_module(readback)
    driver = readback.driver_at(args.driver)
    prepared = driver.decode(driver.bound_file(args.runtime / "prepare.json", args.prepare_sha256))
    runtime = driver.canonical_value(driver.bound_file(args.runtime / "ui-runtime.json", prepared["runtime_sha256"]))
    require(prepared["plane_ui_revision"] == driver.UI_REV
            and prepared["plane_ui_members_sha256"] == readback.MEMBERS_SHA256, "Prepared Plane UI revision differs")
    roster = driver.canonical_value(driver.bound_file(args.members, readback.MEMBERS_SHA256))
    site = args.runtime / "venv/lib/python3.12/site-packages"
    driver.deployed_members(site, {name: member["oid"] for name, member in roster.items()})
    cfd = site / "cfd/__init__.py"
    require(str(cfd) == runtime["cfd_origin"] and driver.package_hash(cfd.parent) == runtime["cfd_package_sha256"],
            "Installed CFD loopback backend differs from the preparation receipt")
    python = args.runtime / "venv/bin/python"
    require(driver.hash_file(python.resolve(strict=True)) == runtime["python_sha256"], "Prepared UI interpreter differs")
    return driver, prepared, str(python)


def verify_inputs(driver, args, model):
    runs = (args.baseline_run_id, args.edited_run_id)
    require(runs[0] != runs[1] and args.design.name == "flying-wing-1", "Supply the two distinct B06 saved runs")
    require(args.design.resolve(strict=True) == args.design, "Use the canonical saved design directory")
    saved_runs = {}
    for run, revision, expected in zip(runs, ("b06", "b06m7"),
                                       (args.baseline_result_sha256, args.edited_result_sha256), strict=True):
        require(driver.RUN_ID.fullmatch(run), "Invalid saved routine run ID")
        file = args.design / "runs" / run / "result.json"
        saved = driver.decode(driver.bound_file(file, expected))
        require(saved["schema"] == "fw-routine-result-v1" and saved["run_id"] == run and saved["revision"] == revision
                and saved["design_folder"] == args.design.name and saved["bindings"]["model_sha256"] == model
                and saved["engine"] == driver.ENGINE and saved["configuration"]["id"] == "stock-direct-v2"
                and saved["status"] == "completed" and saved["parent_run_id"] is None and not saved.get("investigation"),
                "Saved result differs from the independent completed v2 run")
        saved_runs[run] = dict(revision=revision, result_sha256=expected)
    return saved_runs


def run(args):
    require(sys.platform == "linux" and sys.flags.isolated and sys.dont_write_bytecode,
            "Use Linux Python with -I -B for the installed launch control")
    env = guarded_environment()
    require(args.runtime.resolve(strict=True) == args.runtime, "Use the canonical prepared UI environment")
    driver, preparation, python = verify_preparation(args)
    saved_runs = verify_inputs(driver, args, preparation["model_sha256"])
    driver.bound_file(args.launcher, args.launcher_sha256)
    require(os.access(args.launcher, os.X_OK), "The exact user launcher is not executable")
    driver.private_output(args.output, [args.runtime, args.design, args.driver.parent, args.members, args.launcher])
    args.output.mkdir(mode=0o700)
    cwd = args.output / "clean-working-directory"
    cwd.mkdir()
    launcher_work = args.output / "launcher-work"
    store = launcher_work / "study"
    with (args.output / "source-read.log").open("xb") as log:
        readback = subprocess.check_output([python, "-I", "-B", "-c", _EXPECT, str(args.design),
                                           preparation["model_sha256"], CASE, *saved_runs],
                                          cwd=cwd, env=env, stderr=log, timeout=60)
    expected = json.loads(readback)
    stdout = args.output / "server.log"
    started = monotonic()
    command = [python, "-I", "-B", "-m", "plane_ui", "--data", str(store), "--no-browser"]
    with stdout.open("xb") as log:
        server = subprocess.Popen([python, "-I", "-B", "-c", _GATE, str(args.launcher)], cwd=cwd,
                                  env={**env, "FW_K7_UI_WORK": str(launcher_work)},
                                  stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT)
        pidfd = None
        admitted = False
        try:
            original = generation(server.pid)
            pidfd = os.pidfd_open(server.pid)
            require(original is not None and original == generation(server.pid) and not pidfd_ready(pidfd)
                    and original["ppid"] == os.getpid() and original["cgroup"] == generation(os.getpid())["cgroup"],
                    "Original UI server, PID generation or operation scope differs")
            server.stdin.write(b"G")
            # A partially successful flush can admit the original child. Keep its pidfd in the cleanup path.
            admitted = True
            server.stdin.close()
            port = None
            while port is None:
                require(not pidfd_ready(pidfd) and monotonic() < started + 120, "Installed Plane UI did not open")
                port = loopback_port(stdout.read_text(encoding="utf-8"))
                if port is None:
                    sleep(.05)
            command_bytes = (Path("/proc") / str(server.pid) / "cmdline").read_bytes()
            require(generation(server.pid) == original and command_bytes.split(b"\0")[:-1] == list(map(os.fsencode, command)),
                    "Announced loopback server did not execute the installed Plane UI command")
            html = get(port, "/")
            require(b"<html" in html.lower(), "Loopback landing page did not return installed HTML")
            studies = json.loads(get(port, BASE))["studies"]
            study, = [row for row in studies if row["id"] == "b06-washout"]
            require([row["id"] for row in study["runs"]] == list(saved_runs), "Installed UI study shows different saved runs")
            for run_id, origin in saved_runs.items():
                route = f"{BASE}/b06-washout/runs/{run_id}/evidence/get_operating_point?case_id={CASE}"
                data = json.loads(get(port, route))
                require(data["run"]["run_id"] == run_id and data["run"]["revision"] == origin["revision"]
                        and data["case"]["case_id"] == CASE and data == expected[run_id],
                        "The installed saved bridge returned different case values")
                origin.update(case_id=CASE, support=data["case"]["support"], status=data["case"]["status"])
            ready_s = monotonic() - started
        finally:
            try:
                if admitted:
                    cleanup = stop_server(server, pidfd, original)
                    write_json(args.output / "cleanup-private.json", {**cleanup, "original": original})
                else:
                    server.stdin.close()
                    server.wait(timeout=12)
            finally:
                if pidfd is not None:
                    os.close(pidfd)
    require(cleanup["server_returncode"] == 0 and cleanup["signals_sent"] == ["SIGINT"]
            and cleanup["pidfd_exit_observed"] is True, "Actual SIGINT and original server exit were not verified")
    verify_inputs(driver, args, preparation["model_sha256"])
    write_json(args.output / "launch.json", dict(schema="fw-b06-installed-ui-launch-check-v1",
               plane_ui_revision=driver.UI_REV, prepare_sha256=args.prepare_sha256, launcher_sha256=args.launcher_sha256,
               model_sha256=preparation["model_sha256"], readback_s=ready_s, saved_runs=saved_runs,
               started_browser=False, **cleanup))
    print(args.output / "launch.json")


def main():
    parser = ArgumentParser(description=__doc__)
    for field in ("runtime", "design", "driver", "members", "launcher", "output"):
        parser.add_argument(f"--{field}", type=lambda value: Path(value).absolute(), required=True)
    for field in ("prepare-sha256", "launcher-sha256", "baseline-run-id", "edited-run-id", "baseline-result-sha256",
                  "edited-result-sha256"):
        parser.add_argument(f"--{field}", required=True)
    try:
        run(parser.parse_args())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Installed Plane UI launch check held. {error}\n")


if __name__ == "__main__":
    main()
