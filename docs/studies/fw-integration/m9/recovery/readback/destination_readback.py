"""Read the same bounded saved series through fresh pinned MCP and Plane UI bridge processes."""

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from tarfile import open as open_tar
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[5]
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[1] / "transport")]
from readback_guard import install_interrupt_handler, run_child
import replay_storage as storage
import operate
from persistent_mcp import pinned_file, verify_installed_package

METHODS = ("archive", "chunked", "dedup", "incremental")
ATTEMPT_SHA = "8984e9db21bbd405f4079fb7bd809e9bf85e17ce47ae6df317dbc7c44f6d1b92"
PLAN_SHA = "380ae3b2435dcfd3019ce39c7f32b6c95426325f1dd1476e5a9095213e9a1ac5"
WHEEL_SHA = "07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5"
SOURCE = "de3bd999c077e7c7dbba3ab9d10bd3a967fa283a"
CLIENT_BLOB = "a43c2df07b84c79231e5626104663e9cbef6e9cb"
BLOCK_SHA = "96b2b8fa7b55306e5496f1e04945979d8302b061a2e8c0836fc5a7ee4161f864"
ARM_SHA = "64db43ae00be5b2225770fcb66d8fe8b4ee2aceffcda36ed1a9fd7ae6f249f2a"
UI = "ab64350cd9e9277579e2417f2d2068f5659f8c9e"
WINDOWS_GIT = "/mnt/c/Program Files/Git/cmd/git.exe"
LINUX_GIT = "/usr/bin/git"
DESIGN = "flying-wing-1"
CASE = "warm-expected.cruise.pack_aft.level"
EVIDENCE = CASE + ":native-strips"
LIMIT = 8
REQUEST = "get_spanwise_data"
OWNER = "C-STORAGE-READBACK"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path, expected=None):
    require(path.is_file() and not path.is_symlink() and path.resolve(strict=True) == path,
            "Expected an owned local record")
    raw = path.read_bytes()
    require(expected is None or sha256(raw).hexdigest() == expected, "Closed block or selected arm differs from review")
    return json.loads(raw)


def index_hashes(route, binding):
    paths = (route / "result.json", route / "scheduler.json")
    require(all(path.is_file() and path.resolve(strict=True) == path for path in paths),
            "Saved indexes must belong to the selected run")
    result, scheduler = (path.read_bytes() for path in paths)
    actual = {"saved_result_sha256": sha256(result).hexdigest(), "scheduler_sha256": sha256(scheduler).hexdigest()}
    require(all(actual[field] == binding[field] for field in actual), "Destination saved indexes differ from seal")
    body = json.loads(result)
    require(body["run_id"] == route.name and body["design_folder"] == DESIGN and body["status"] == "completed"
            and body["schema"] == "fw-routine-result-v1"
            and body["scheduler_evidence"] == {"file": "scheduler.json", "sha256": actual["scheduler_sha256"]}
            and CASE in body["evidence_index"], "Destination ownership, result or selected case differs")
    return actual


def select_destination(logs, scratch, attempt_record, binding):
    storage.require_scratch(scratch)
    result = read_json(logs / "block.json", BLOCK_SHA)
    outcomes = result["outcomes"]
    require(result["block"] == "C-STORAGE-02" and tuple(row["method"] for row in outcomes) == METHODS
            and all(row["status"] in {"failed", "verified_offline"} for row in outcomes),
            "Missing complete guarded block outcome")
    method = next((row["method"] for row in outcomes if row["status"] == "verified_offline"), None)
    require(method is not None, "No verified method in registered order")
    observed = read_json(logs / method / "stdout.json", ARM_SHA)
    pre = observed["durability"]["pre_rename"]
    post = observed["durability"]["post_rename"]
    require(observed["schema"] == "fw-m9-public-storage-variants-v1"
            and observed["status"] == "verified_offline" and observed["visibility"] == "renamed"
            and observed["method"] == method and observed["attempt"] == storage.ATTEMPT
            and observed["original_seal"] == binding and observed["fault"] is None
            and observed["windows_rename"]["receipt"] == "windows_process_exited_with_verified_lifecycle"
            and pre["files"]["status"] == pre["directories"]["status"] == post["status"] == "syscalls_succeeded"
            and observed["reopen"]["status"] == "byte_inventory_verified"
            and observed["reopen"]["files"] == binding["original_file_count"],
            "Selected method receipt lacks sealed durable verified reopening")
    attempt = storage.bound_json(attempt_record, ATTEMPT_SHA)
    publication = attempt["publication"]
    run = publication["run_id"]
    require(re.fullmatch(r"fw_routine-[a-f0-9]{32}", run)
            and publication["saved_result_sha256"] == binding["saved_result_sha256"]
            and publication["scheduler_sha256"] == binding["scheduler_sha256"],
            "Original attempt differs from the public seal")
    method_root = scratch / method
    storage.require_scratch(method_root)
    designs = method_root / f"variant-{storage.ATTEMPT}-{method}"
    route = storage.real_dir(designs / DESIGN / "runs" / run)
    return method, designs, route


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def check_page(mcp, ui, run):
    require(canonical(mcp) == canonical(ui), "Pinned clients returned different saved pages")
    require(mcp["run_id"] == run and mcp["case_id"] == CASE and mcp["evidence_id"] == EVIDENCE
            and mcp["first_row"] == 0 and mcp["total_rows"] >= LIMIT and len(mcp["rows"]) == LIMIT
            and mcp["reduced_display"] is False and mcp["columns"].get("y_m") == "m"
            and all(type(row.get("y_m")) in {int, float} for row in mcp["rows"]),
            "Selected page does not match its predeclared exact series")
    return {"case_id": CASE, "evidence_id": EVIDENCE, "rows": LIMIT,
            "total_rows": mcp["total_rows"], "page_sha256": sha256(canonical(mcp)).hexdigest()}


def verify_client(output, request):
    receipt = read_json(output / "receipt.json")
    require(receipt["tool"] == REQUEST and receipt["schema"] == "fw-routine-client-receipt-v1"
            and receipt["is_error"] is False and receipt["progress_received_s"] == {}
            and (output / "events.jsonl").read_bytes() == b""
            and (output / "request.json").read_bytes() == request
            and receipt["request_sha256"] == sha256(request).hexdigest(),
            "MCP saved read receipt did not bind the exact request")
    raw = (output / "response.json").read_bytes()
    require(sha256(raw).hexdigest() == receipt["response_sha256"], "MCP response bytes differ from receipt")
    return json.loads(raw)


def pinned_sources(ui_repo, output):
    client = subprocess.check_output([WINDOWS_GIT, "show", f"{SOURCE}:tools/fw_m7_client.py"], cwd=REPO, timeout=10)
    require(CLIENT_BLOB == subprocess.check_output(
        [WINDOWS_GIT, "hash-object", "--stdin"], input=client, cwd=REPO, timeout=10).decode().strip(),
        "Historical MCP client differs from the pinned Git blob")
    client_path = output / "fw_m7_client.py"
    client_path.write_bytes(client)
    entries = subprocess.check_output([LINUX_GIT, "-C", str(ui_repo), "ls-tree", "-rz", "--name-only",
                                        UI, "--", "plane_ui"], timeout=10).decode().split("\0")
    files = {name for name in entries if name.endswith(".py")}
    require({"plane_ui/__init__.py", "plane_ui/optimizer.py", "plane_ui/optimizer_results.py"} <= files,
            "Pinned Plane UI reader package is incomplete")
    archive = subprocess.check_output([LINUX_GIT, "-C", str(ui_repo), "archive", "--format=tar",
                                        UI, "--", *sorted(files)], timeout=10)
    ui_path = output / "pinned-ui"
    with open_tar(fileobj=BytesIO(archive)) as members:
        actual = [row for row in members.getmembers() if not row.isdir()]
        require({row.name for row in actual} == files and len(actual) == len(files)
                and all(row.isfile() and ".." not in PurePosixPath(row.name).parts for row in actual),
                "Pinned Plane UI source archive differs from its tracked modules")
        for row in actual:
            target = ui_path / row.name
            target.parent.mkdir(parents=True, exist_ok=True)
            with members.extractfile(row) as source, target.open("xb") as destination:
                destination.write(source.read())
    return client_path, ui_path


def run(args):
    common = storage.real_dir(args.common)
    bound = read_json(args.holder.absolute())
    require(common == operate.repository_common() and bound["owner"] == OWNER,
            "Readback requires its own shared host reservation")

    def verify_holder():
        operate.verify_holder(common, bound)

    verify_holder()
    logs, scratch, ui_repo = map(storage.real_dir, (args.block_logs, args.block_scratch, args.ui_repo))
    binding = storage.seal()
    method, designs, route = select_destination(logs, scratch, args.attempt_record.absolute(), binding)
    output = args.output.absolute()
    require(output.parent.resolve(strict=True) == output.parent and not any(
        parent == output or parent in output.parents for parent in (scratch, logs, ui_repo, REPO)),
        "Readback needs a fresh private output outside its inputs and Git")
    before = index_hashes(route, binding)
    plan = storage.bound_json(args.operator_plan, PLAN_SHA)
    arm = plan["arms"]["d"]
    require(arm["wheel"]["sha256"] == WHEEL_SHA, "Operator plan wheel differs from CANDIDATE")
    python, wheel, dependency = (pinned_file(args.operator_plan.absolute().parent, arm[key])
                                 for key in ("server_python", "wheel", "dependency_paths"))
    for name in tuple(os.environ):
        if name.startswith(("PYTHON", "LD_", "DYLD_")) or name in {"VIRTUAL_ENV", "__PYVENV_LAUNCHER__"}:
            del os.environ[name]
    verify_installed_package(python, wheel, dependency)
    output.mkdir(mode=0o700)
    client, ui = pinned_sources(ui_repo, output)
    temp = output / "tmp"
    temp.mkdir(mode=0o700)
    catalog = output / "empty-catalog"
    catalog.mkdir(mode=0o700)
    request_path = output / "request.json"
    query = {"case_id": CASE, "evidence_id": EVIDENCE, "limit": LIMIT}
    request = canonical({"name": REQUEST, "arguments": {"design_folder": DESIGN, "run_id": route.name, **query}}) + b"\n"
    request_path.write_bytes(request)
    env = dict(os.environ)
    env.update(dict(TMPDIR=str(temp), XDG_CACHE_HOME=str(temp), PYTHONDONTWRITEBYTECODE="1",
                    OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", NUMBA_NUM_THREADS="1"))
    try:
        run_child([str(python), "-I", "-B", str(client), "--server-python", str(python),
                   "--designs-root", str(designs), "--catalog", str(catalog),
                   "--request", str(request_path), "--output", str(output / "mcp"), "--client-timeout-s", "90"],
                  "mcp", output, env, verify_holder)
        run_child([str(python), "-I", "-B", str(Path(__file__).resolve()), "--ui-child",
                   str(ui), str(designs), route.name, str(output / "ui-response.json")], "ui", output, env, verify_holder)
        page = check_page(verify_client(output / "mcp", request), read_json(output / "ui-response.json"), route.name)
    finally:
        require(index_hashes(route, binding) == before, "Selected saved indexes changed during readback")
    return {"attempt": storage.ATTEMPT, "method": method, "selected_indexes": before,
            "reviewed_receipts": {"closed_block_sha256": BLOCK_SHA, "selected_arm_stdout_sha256": ARM_SHA},
            "mcp": "installed_stdin_stdout_saved_read", "plane_ui": "pinned_in_place_read_result_bridge",
            "browser": "pending", "service_delivery": "pending", **page}


def ui_child(source, designs, run_id, output):
    sys.path.insert(0, str(storage.real_dir(source)))
    from plane_ui.optimizer_results import read_result

    require(re.fullmatch(r"fw_routine-[a-f0-9]{32}", run_id), "Invalid bridge run ID")
    study = {"design": DESIGN, "runs": [{"id": run_id}]}
    query = urlencode({"case_id": CASE, "evidence_id": EVIDENCE, "limit": LIMIT})
    page = read_result(storage.real_dir(designs), study, {"id": run_id}, REQUEST, "?" + query)
    with output.open("xb") as stream:
        stream.write(canonical(page) + b"\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--ui-child", nargs=4, help="internal fresh bridge invocation")
    for name in ("common", "holder", "block-logs", "block-scratch", "attempt-record", "operator-plan", "ui-repo", "output"):
        parser.add_argument(f"--{name}", type=Path)
    args = parser.parse_args()
    try:
        if args.ui_child:
            source, designs, run_id, output = args.ui_child
            ui_child(Path(source), Path(designs), run_id, Path(output))
            return 0
        require(all(getattr(args, field) is not None for field in (
            "common", "holder", "block_logs", "block_scratch", "attempt_record", "operator_plan", "ui_repo", "output")),
            "Provide all operator paths")
        report = run(args)
        with (args.output / "summary.json").open("xb") as summary:
            summary.write(canonical(report) + b"\n")
        print(json.dumps(report, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        print(f"Readback stopped ({type(error).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    install_interrupt_handler()
    sys.exit(main())
